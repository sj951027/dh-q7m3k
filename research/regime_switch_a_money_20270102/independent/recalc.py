# -*- coding: utf-8 -*-
"""독립 재계산 - PREREGISTER.md 만 읽고 처음부터 다시 짠 것.

원본(switch_money.py / audit_truncate.py / out/)은 보지 않았다.
자료 읽기·유니버스만 research/lib/tenyr.load_panel() 을 쓴다.
보유는 '칸별 종목 수량(주식 수) 행렬'로 들고 하루씩 굴린다.
"""
import os
import sys
import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))          # research/
from lib import tenyr                              # noqa: E402

CUTOFF = "20261103"
EVAL_START = "20160104"
SPLIT = tenyr.SPLIT                                # "20210101"
GRID_START = tenyr.START                           # 130
Q = 0.20
MIN_ELIG = 300
HOLD = 40
ON_LINE = -0.05
OFF_LINE_A = 0.0
COSTS = [0.0, 0.0025, 0.0050, 0.0080]
JUDGE_COST = 0.0050
STRATS = ["current", "A", "fixed_oversold", "fixed_lowvol"]
SEGS = ["all", "front", "back"]
NBOOT = tenyr.K


# ----------------------------------------------------------------------------- 자료
def load():
    assert "OHLCV_10Y_DB" not in os.environ, "DB 경로 환경변수가 설정돼 있다 - 멈춤"
    P = tenyr.load_panel(verbose=False)
    dates = [str(d) for d in P.cu.index]
    ksd = [str(d) for d in P.ks.index]
    assert max(dates) <= CUTOFF, f"종목 날짜가 마감일을 넘는다: {max(dates)}"
    assert max(ksd) <= CUTOFF, f"지수 날짜가 마감일을 넘는다: {max(ksd)}"
    close = P.cu.values.astype(float)                       # 종가(<=0 은 NaN)
    vol = P.vu.fillna(0).values.astype(float)               # 거래량(없으면 0)
    held_px = P.cu.ffill().values.astype(float)             # 모든 종목 마지막 종가 유지
    ks = pd.Series(P.ks.values.astype(float), index=ksd)
    return dates, close, vol, held_px, ks


# ----------------------------------------------------------------------------- 스위치
def switch_states(ks):
    """코스피 자체 달력에서 두 스위치 상태를 굴린다. 돌려주는 것: DataFrame(index=지수 날짜)."""
    c = ks.values
    n = len(c)
    cur = np.zeros(n, bool)
    a = np.zeros(n, bool)
    r20 = np.full(n, np.nan)
    s_cur = False
    s_a = False
    for t in range(n):
        if t >= 20 and not np.isnan(c[t]) and not np.isnan(c[t - 20]) and c[t - 20] != 0:
            r = c[t] / c[t - 20] - 1.0
            r20[t] = r
            # 현행
            if not s_cur:
                if r <= ON_LINE:
                    s_cur = True
            else:
                if r > ON_LINE:
                    s_cur = False
            # A
            if not s_a:
                if r <= ON_LINE:
                    s_a = True
            else:
                if r >= OFF_LINE_A:
                    s_a = False
        cur[t] = s_cur
        a[t] = s_a
    return pd.DataFrame({"current": cur, "A": a, "r20": r20}, index=ks.index)


def states_on_stock_calendar(dates, sw):
    pos = {d: k for k, d in enumerate(sw.index)}
    n = len(dates)
    cur = np.zeros(n, bool)
    a = np.zeros(n, bool)
    for i, d in enumerate(dates):
        if d in pos:
            cur[i] = sw["current"].values[pos[d]]
            a[i] = sw["A"].values[pos[d]]
        else:
            assert i < 20, f"종목 달력 {d}(위치 {i})가 지수 달력에 없다 - 멈춤"
    return cur, a


# ----------------------------------------------------------------------------- 바구니
def build_baskets(close, vol, N):
    """위치 130..N-2 의 모든 날에 대해 과매도·저변동 바구니와 실제 매수 집합."""
    with np.errstate(invalid="ignore", divide="ignore"):
        dret = np.full_like(close, np.nan)
        dret[1:] = close[1:] / close[:-1] - 1.0
    out = {}
    for i in range(GRID_START, N - 1):
        c = close[i]
        with np.errstate(invalid="ignore", divide="ignore"):
            r20 = c / close[i - 20] - 1.0
        w = dret[i - 59:i + 1]
        ok = ~np.isnan(w)
        cnt = ok.sum(axis=0)
        ws = np.where(ok, w, 0.0)
        with np.errstate(invalid="ignore", divide="ignore"):
            mu = ws.sum(axis=0) / cnt
            dev = np.where(ok, w - mu, 0.0)
            sd = np.sqrt((dev * dev).sum(axis=0) / (cnt - 1))
        sd[cnt < 40] = np.nan
        with np.errstate(invalid="ignore"):
            elig = (~np.isnan(c)) & (vol[i] > 0) & (c >= 1000) & (~np.isnan(r20)) & (~np.isnan(sd))
        ne = int(elig.sum())
        if ne < MIN_ELIG:
            raise SystemExit(f"자격 종목 {ne} < {MIN_ELIG} (위치 {i}) - 멈춤")
        thr_r = np.quantile(r20[elig], Q)
        thr_v = np.quantile(sd[elig], Q)
        with np.errstate(invalid="ignore"):
            os_b = elig & (r20 <= thr_r)
            lv_b = elig & (sd <= thr_v)
        can = (~np.isnan(close[i + 1])) & (vol[i + 1] > 0)
        zero60 = (vol[i - 59:i + 1] == 0).sum(axis=0)
        out[i] = dict(
            n_elig=ne,
            os_n=int(os_b.sum()), lv_n=int(lv_b.sum()),
            os_buy=np.flatnonzero(os_b & can), lv_buy=np.flatnonzero(lv_b & can),
            lv_halted_share=float((zero60[lv_b] > 20).mean()),
        )
    return out


# ----------------------------------------------------------------------------- 계좌
def simulate(step, nslots, dates, close, vol, held_px, baskets, st_cur, st_a):
    """네 전략을 한 번에 굴린다. 수량 행렬 H[(전략,칸), 종목]. 비용 0 기준 칸 가치 G 와 교체 기록."""
    N = len(dates)
    T = close.shape[1]
    sig = list(range(GRID_START, N - 1, step))
    buy_of = {i + 1: k for k, i in enumerate(sig)}
    px = np.nan_to_num(held_px, nan=0.0)
    nS = len(STRATS)
    H = np.zeros((nS * nslots, T))
    started = np.zeros(nS * nslots, bool)
    G = np.ones((N, nS, nslots))
    events = {s: [] for s in STRATS}          # (매수일 위치, 칸, tau, 고른 쪽, 종목 수, 옛 바구니 무거래 비중, 첫 매수?)
    for d in range(N):
        vals = H @ px[d]
        vals[~started] = 1.0
        G[d] = vals.reshape(nS, nslots)
        if d not in buy_of:
            continue
        k = buy_of[d]
        i = sig[k]
        slot = k % nslots
        B = baskets[i]
        notrade = (np.isnan(close[d])) | (vol[d] <= 0)
        for si, s in enumerate(STRATS):
            if s == "current":
                on = bool(st_cur[i])
            elif s == "A":
                on = bool(st_a[i])
            elif s == "fixed_oversold":
                on = True
            else:
                on = False
            idx = B["os_buy"] if on else B["lv_buy"]
            assert len(idx) > 0, f"살 종목이 없다 (위치 {i})"
            row = si * nslots + slot
            v = vals[row]
            neww = np.zeros(T)
            neww[idx] = 1.0 / len(idx)
            if started[row]:
                oldw = H[row] * px[d] / v
                tau = 0.5 * np.abs(neww - oldw).sum()
                stale = float(oldw[notrade].sum())
                first = False
            else:
                tau = 0.5
                stale = float("nan")
                first = True
            H[row] = 0.0
            H[row, idx] = v * neww[idx] / px[d, idx]
            started[row] = True
            events[s].append((d, slot, float(tau), "os" if on else "lv", int(len(idx)), stale, first))
    return sig, G, events


def nav_with_cost(G_s, ev, c, nslots, no_offset=False):
    """G_s: [N, nslots] 비용 0 칸 가치. 교체일부터 (1 - c*tau) 를 곱한다."""
    F = np.ones_like(G_s)
    for (d, slot, tau, _side, _n, _st, first) in ev:
        t = tau
        if no_offset:
            t = 0.5 if first else 1.0
        F[d, slot] *= (1.0 - c * t)
    M = np.cumprod(F, axis=0)
    return (G_s * M).mean(axis=1)


# ----------------------------------------------------------------------------- 지표
def seg_bounds(dates):
    d = np.array(dates)
    a_all = int(np.argmax(d >= EVAL_START))
    a_back = int(np.argmax(d >= SPLIT))
    last = len(d) - 1
    return {"all": (a_all, last), "front": (a_all, a_back - 1), "back": (a_back, last)}


def sharpe(r):
    sd = r.std(ddof=1)
    return float(r.mean() / sd * np.sqrt(252.0)) if sd > 0 else float("nan")


def metrics(nav, dates, a, b, ev, nslots):
    base = nav[a - 1]
    path = nav[a:b + 1] / base
    n = b - a + 1
    r = nav[a:b + 1] / nav[a - 1:b] - 1.0
    total = float(path[-1] - 1.0)
    cagr = float((1.0 + total) ** (252.0 / n) - 1.0)
    full = np.concatenate([[1.0], path])
    mdd = float((full / np.maximum.accumulate(full) - 1.0).min())
    yrs = [dates[j][:4] for j in range(a, b + 1)]
    yr_ret = {}
    prev = 1.0
    for j, y in enumerate(yrs):
        if j == len(yrs) - 1 or yrs[j + 1] != y:
            yr_ret[y] = float(path[j] / prev - 1.0)
            prev = path[j]
    wy = min(yr_ret, key=lambda y: yr_ret[y])
    tau_sum = sum(e[2] for e in ev if a <= e[0] <= b)
    turn = float(tau_sum / nslots / (n / 252.0))
    return dict(total=total, cagr=cagr, sharpe=sharpe(r), mdd=mdd, worst_year=wy, worst=yr_ret[wy],
                turnover=turn, n_days=n, years=yr_ret), r


def boot_sharpe_diff(ra, rc, labels):
    um = np.unique(labels)
    ga = {u: ra[labels == u] for u in um}
    gc = {u: rc[labels == u] for u in um}
    out = []
    for _ in range(NBOOT):
        pick = tenyr.rng.choice(um, len(um))
        xa = np.concatenate([ga[u] for u in pick])
        xc = np.concatenate([gc[u] for u in pick])
        out.append(sharpe(xa) - sharpe(xc))
    return float(np.nanpercentile(out, 2.5)), float(np.nanpercentile(out, 97.5))


def a_minus_current(mA, rA, mC, rC, dates, a, b):
    lab_m = np.array([dates[j][:6] for j in range(a, b + 1)])
    lab_q = np.array([dates[j][:4] + "Q" + str((int(dates[j][4:6]) - 1) // 3 + 1) for j in range(a, b + 1)])
    d = np.log1p(rA) - np.log1p(rC)
    point = float(d.mean() * 252.0 * 100.0)
    lo, hi = tenyr.block_ci(d, lab_m)                       # (1) 수익 차 - 월
    slo, shi = boot_sharpe_diff(rA, rC, lab_m)              # (2) 샤프 차 - 월
    qlo, qhi = tenyr.block_ci(d, lab_q)                     # (3) 수익 차 - 분기
    # 차이 방향으로 가장 크게 기여한 달 하나를 뺀 값
    ms = pd.Series(d).groupby(lab_m).sum()
    sgn = np.sign(d.sum())
    if sgn == 0:
        drop_m, ex = None, point
    else:
        drop_m = str((ms * sgn).idxmax())
        keep = lab_m != drop_m
        ex = float(d[keep].mean() * 252.0 * 100.0)
    return dict(
        diff_pp=point, ci_month=[lo * 25200.0, hi * 25200.0], ci_quarter=[qlo * 25200.0, qhi * 25200.0],
        sharpe_diff=mA["sharpe"] - mC["sharpe"], sharpe_ci_month=[slo, shi],
        mdd_diff_pp=(mA["mdd"] - mC["mdd"]) * 100.0, worst_year_diff_pp=(mA["worst"] - mC["worst"]) * 100.0,
        worst_year_A=mA["worst_year"], worst_year_current=mC["worst_year"],
        drop_month=drop_m, diff_pp_ex_top_month=ex,
        total_diff_pp=(mA["total"] - mC["total"]) * 100.0,
    )


def rnd_metrics(m):
    return dict(total_pct=round(m["total"] * 100, 2), cagr_pct=round(m["cagr"] * 100, 2), sharpe=round(m["sharpe"], 3),
                mdd_pct=round(m["mdd"] * 100, 2), worst_year=m["worst_year"], worst_year_pct=round(m["worst"] * 100, 2),
                turnover_per_year=round(m["turnover"], 3), n_days=m["n_days"],
                year_returns_pct={y: round(v * 100, 2) for y, v in m["years"].items()})


def rnd_diff(x):
    return dict(diff_pp=round(x["diff_pp"], 3), ci_month=[round(v, 3) for v in x["ci_month"]],
                ci_quarter=[round(v, 3) for v in x["ci_quarter"]],
                sharpe_diff=round(x["sharpe_diff"], 3), sharpe_ci_month=[round(v, 3) for v in x["sharpe_ci_month"]],
                mdd_diff_pp=round(x["mdd_diff_pp"], 2), worst_year_diff_pp=round(x["worst_year_diff_pp"], 2),
                worst_year_A=x["worst_year_A"], worst_year_current=x["worst_year_current"],
                drop_month=x["drop_month"], diff_pp_ex_top_month=round(x["diff_pp_ex_top_month"], 3),
                total_diff_pp=round(x["total_diff_pp"], 2))


def count_runs(flags):
    runs = 0
    prev = False
    for f in flags:
        if f and not prev:
            runs += 1
        prev = bool(f)
    return runs


# ----------------------------------------------------------------------------- 한 주기
def run_cadence(name, step, nslots, dates, close, vol, held_px, baskets, st_cur, st_a, segs):
    N = len(dates)
    sig, G, events = simulate(step, nslots, dates, close, vol, held_px, baskets, st_cur, st_a)
    a_all = segs["all"][0]
    for s in STRATS:
        firsts = [e[0] for e in events[s] if e[6]]
        assert len(firsts) == nslots and max(firsts) < a_all, f"{name}: 평가 시작 전에 모든 칸이 차지 않았다"
    res = {"n_signal_days": len(sig), "n_slots": nslots, "costs": {}}
    raw = {"costs": {}}
    for c in COSTS:
        key = f"{c * 100:.2f}%"
        navs = {s: nav_with_cost(G[:, si, :], events[s], c, nslots) for si, s in enumerate(STRATS)}
        res["costs"][key] = {}
        raw["costs"][key] = {}
        for seg in SEGS:
            a, b = segs[seg]
            mm, rr = {}, {}
            for s in STRATS:
                mm[s], rr[s] = metrics(navs[s], dates, a, b, events[s], nslots)
            amc = a_minus_current(mm["A"], rr["A"], mm["current"], rr["current"], dates, a, b)
            res["costs"][key][seg] = {"strategies": {s: rnd_metrics(mm[s]) for s in STRATS}, "A_minus_current": rnd_diff(amc)}
            raw["costs"][key][seg] = {"A_minus_current": amc,
                                      "strategies": {s: {k: v for k, v in mm[s].items() if k != "years"} for s in STRATS}}
    # 상계 없음 (비용 0.50%, tau=1, 첫 매수 0.5)
    res["no_offset_0.50%"] = {}
    raw["no_offset_0.50%"] = {}
    navA = nav_with_cost(G[:, 1, :], events["A"], JUDGE_COST, nslots, no_offset=True)
    navC = nav_with_cost(G[:, 0, :], events["current"], JUDGE_COST, nslots, no_offset=True)
    for seg in SEGS:
        a, b = segs[seg]
        mA, rA = metrics(navA, dates, a, b, events["A"], nslots)
        mC, rC = metrics(navC, dates, a, b, events["current"], nslots)
        amc = a_minus_current(mA, rA, mC, rC, dates, a, b)
        res["no_offset_0.50%"][seg] = rnd_diff(amc)
        raw["no_offset_0.50%"][seg] = amc
    # 비용 효과
    res["cost_effect_pp"] = {}
    raw["cost_effect_pp"] = {}
    for seg in SEGS:
        ce = raw["costs"]["0.50%"][seg]["A_minus_current"]["diff_pp"] - raw["costs"]["0.00%"][seg]["A_minus_current"]["diff_pp"]
        raw["cost_effect_pp"][seg] = ce
        res["cost_effect_pp"][seg] = round(ce, 3)
    # 두 스위치가 갈린 신호일
    diff_flag = [bool(st_cur[i] != st_a[i]) for i in sig]
    res["differ"] = {}
    for seg in SEGS:
        a, b = segs[seg]
        fl = [f for f, i in zip(diff_flag, sig) if a <= i <= b]
        res["differ"][seg] = {"signal_days_in_segment": len(fl), "differ_signal_days": int(sum(fl)), "runs": count_runs(fl)}
    res["differ"]["whole_data_incl_warmup"] = {"differ_signal_days": int(sum(diff_flag)), "runs": count_runs(diff_flag)}
    # 옛 바구니 중 무거래 비중 평균 (평가 창 안 교체)
    res["stale_old_weight_mean_pct"] = {}
    for s in STRATS:
        v = [e[5] for e in events[s] if (not e[6]) and e[0] >= a_all]
        res["stale_old_weight_mean_pct"][s] = round(float(np.mean(v)) * 100, 3)
    res["picks_in_eval"] = {s: {"os": sum(1 for e in events[s] if e[0] >= a_all and e[3] == "os"),
                                "lv": sum(1 for e in events[s] if e[0] >= a_all and e[3] == "lv")} for s in STRATS}
    return res, raw, sig


def ref4(sig, dates, held_px, baskets, st_cur, st_a, segs):
    N = len(dates)
    out = {}
    for seg in SEGS:
        a, b = segs[seg]
        rows = []
        for i in sig:
            if not (a <= i <= b) or st_cur[i] == st_a[i] or i + 1 + HOLD > N - 1:
                continue
            B = baskets[i]
            f = {}
            for side in ("os", "lv"):
                idx = B[side + "_buy"]
                f[side] = float((held_px[i + 1 + HOLD, idx] / held_px[i + 1, idx] - 1.0).mean() * 100.0)
            rows.append((dates[i][:6], f["os"], f["lv"]))
        o = {"n": len(rows)}
        if len(rows) >= 2:
            mon = np.array([r[0] for r in rows])
            osv = np.array([r[1] for r in rows])
            lvv = np.array([r[2] for r in rows])
            lo1, hi1 = tenyr.block_ci(osv, mon)
            lo2, hi2 = tenyr.block_ci(lvv, mon)
            o.update(oversold_40d_pct=round(float(osv.mean()), 3), oversold_ci=[round(lo1, 3), round(hi1, 3)],
                     lowvol_40d_pct=round(float(lvv.mean()), 3), lowvol_ci=[round(lo2, 3), round(hi2, 3)],
                     os_minus_lv_pp=round(float(osv.mean() - lvv.mean()), 3), n_months=int(len(np.unique(mon))))
        elif len(rows) == 1:
            o.update(oversold_40d_pct=round(rows[0][1], 3), lowvol_40d_pct=round(rows[0][2], 3))
        out[seg] = o
    return out


# ----------------------------------------------------------------------------- 본체
def main():
    tenyr.reset_rng()
    dates, close, vol, held_px, ks = load()
    N = len(dates)
    sw = switch_states(ks)
    st_cur, st_a = states_on_stock_calendar(dates, sw)
    segs = seg_bounds(dates)
    baskets = build_baskets(close, vol, N)

    main_res, main_raw, main_sig = run_cadence("main", tenyr.STEP, HOLD // tenyr.STEP, dates, close, vol, held_px,
                                               baskets, st_cur, st_a, segs)
    r4 = ref4(main_sig, dates, held_px, baskets, st_cur, st_a, segs)
    ref_res, ref_raw, _ = run_cadence("reference_daily", 1, HOLD, dates, close, vol, held_px,
                                      baskets, st_cur, st_a, segs)

    # 켜짐 일수 (평가 창 · 종목 달력)
    on_days = {}
    for seg in SEGS:
        a, b = segs[seg]
        on_days[seg] = {"days": b - a + 1, "current_on": int(st_cur[a:b + 1].sum()), "A_on": int(st_a[a:b + 1].sum())}
    ksd = np.array(list(sw.index))
    mk = (ksd >= EVAL_START) & (ksd <= dates[-1])
    on_days["kospi_calendar_all"] = {"days": int(mk.sum()), "current_on": int(sw["current"].values[mk].sum()),
                                     "A_on": int(sw["A"].values[mk].sum())}

    # 저변동 바구니 중 오래 정지된 종목 비율 (주 격자 · 평가 창)
    a_all = segs["all"][0]
    hs = [baskets[i]["lv_halted_share"] for i in main_sig if i >= a_all]
    elig = [baskets[i]["n_elig"] for i in range(GRID_START, N - 1)]

    # ---- 판정 (주 주기 · 0.50% · 반올림 전)
    J = main_raw["costs"]["0.50%"]
    d_all = J["all"]["A_minus_current"]
    d_f = J["front"]["A_minus_current"]
    d_b = J["back"]["A_minus_current"]
    sA = J["all"]["strategies"]["A"]
    sC = J["all"]["strategies"]["current"]
    k1 = bool(d_f["diff_pp"] > 0 and d_b["diff_pp"] > 0)
    k2 = bool(d_all["ci_month"][0] > 0 and d_all["ci_quarter"][0] > 0)
    k3 = bool(all(main_raw["costs"][k]["all"]["A_minus_current"]["diff_pp"] > 0 for k in ("0.25%", "0.50%", "0.80%")))
    k4 = bool(d_f["sharpe_diff"] > 0 and d_b["sharpe_diff"] > 0)
    k5 = bool(sA["mdd"] >= sC["mdd"] and sA["worst"] >= sC["worst"])
    k6 = bool(ref_raw["costs"]["0.50%"]["all"]["A_minus_current"]["diff_pp"] > 0)
    conds = dict(k1=k1, k2=k2, k3=k3, k4=k4, k5=k5, k6=k6)
    if all(conds.values()):
        verdict, tag = "교체 가치 있음(새 모의 계좌 후보)", None
    else:
        verdict = "현행 유지"
        if d_all["ci_month"][1] < 0:
            tag = "A 가 나쁨"
        elif k1 and k3:
            tag = "기움(A 쪽) — 방향은 같으나 교체 근거 부족"
        elif d_f["diff_pp"] < 0 and d_b["diff_pp"] < 0:
            tag = "기움(현행 쪽)"
        else:
            tag = "못 가림"
    z = main_raw["costs"]["0.00%"]["all"]["A_minus_current"]
    lo0, hi0 = z["ci_month"]
    if hi0 < 0:
        sent = "비용 절약 < 반등 놓침 손실" if d_all["diff_pp"] < 0 else "바구니 손실을 비용 절약이 메움"
        case = "나"
    elif lo0 > 0:
        sent, case = "늦게 풀림이 이득", "다"
    else:
        sent, case = "바구니 차이를 못 가림(늦게 풀림의 득실 불명)", "가"
    ce = main_raw["cost_effect_pp"]["all"]
    cost_word = "비용은 A 가 더 씀" if ce < 0 else ("비용은 A 가 덜 씀" if ce > 0 else "")
    n_events = main_res["differ"]["all"]["runs"]
    conclusion = sent + (" · " + cost_word if cost_word else "")
    if n_events < 10:
        conclusion += f" · 사건 {n_events} 개"

    out = {
        "meta": {
            "stock_first": dates[0], "stock_last": dates[-1], "kospi_last": str(sw.index[-1]), "n_days": N,
            "n_tickers": int(close.shape[1]), "eval_first": dates[segs["all"][0]], "front_last": dates[segs["front"][1]],
            "back_first": dates[segs["back"][0]], "min_eligible": int(min(elig)), "max_eligible": int(max(elig)),
            "seed": tenyr.SEED, "n_boot": NBOOT, "cutoff": CUTOFF,
            "sign_convention": "mdd/worst_year 는 음수(%)로 적음 · 차이 = A - 현행 · diff_pp = 일별 로그수익 차 평균 x 252 x 100",
        },
        "main_5day_8slots": main_res,
        "reference_daily_40slots": ref_res,
        "ref4_differ_days_forward_main_grid": r4,
        "on_days_eval_window": on_days,
        "lowvol_halted_share_mean_pct_main_grid": round(float(np.mean(hs)) * 100, 3),
        "judgement": {"conditions": conds, "verdict": verdict, "tag": tag, "conclusion_case": case,
                      "conclusion_sentence": conclusion, "cost_effect_pp_all": round(ce, 3),
                      "basket_diff_cost0_all_pp": round(z["diff_pp"], 3),
                      "basket_diff_cost0_ci_month": [round(lo0, 3), round(hi0, 3)], "events_runs_all": n_events},
        "unrounded": {"main_5day_8slots": main_raw, "reference_daily_40slots": ref_raw},
    }
    (HERE / "recalc_out.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

    print("자료:", out["meta"])
    print("판정:", conds, verdict, tag)
    print("결론:", conclusion)
    for cad, R in (("main", main_res), ("ref", ref_res)):
        for ck in R["costs"]:
            for seg in SEGS:
                x = R["costs"][ck][seg]
                print(cad, ck, seg, json.dumps(x["A_minus_current"], ensure_ascii=False))
                for s in STRATS:
                    m = dict(x["strategies"][s]); m.pop("year_returns_pct")
                    print("    ", s, json.dumps(m, ensure_ascii=False))
        print(cad, "no_offset", json.dumps(R["no_offset_0.50%"], ensure_ascii=False))
        print(cad, "cost_effect", R["cost_effect_pp"], "differ", R["differ"], "stale", R["stale_old_weight_mean_pct"], R["picks_in_eval"])
    print("ref4", json.dumps(r4, ensure_ascii=False))
    print("on_days", on_days)


if __name__ == "__main__":
    main()
