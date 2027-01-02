# -*- coding: utf-8 -*-
"""국면 스위치 A(진입 −5% / 해제 0%) 11년 대리 — 돈 잣대 정면 대결 (2027-01-02).

설계·값·지표·판정 규칙은 같은 폴더 PREREGISTER.md 에 결과 전에 잠갔다. 이 파일은 그 글을 그대로 계산한다.
읽기 전용(mode=ro, `ohlcv_10y.db` 하나만) · 쓰는 곳은 이 폴더의 out/ 뿐 · CUTOFF 를 넘는 날짜가 있으면 assert 로 멈춘다.

실행:  PYTHONIOENCODING=utf-8 python research/regime_switch_a_money_20270102/switch_money.py
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))            # research/ 를 경로에
from lib import tenyr                            # noqa: E402  (정리 유니버스 · 월 블록 부트스트랩 — 복사 금지)

# ── 잠근 값(PREREGISTER §1~§5) ─────────────────────────────────────────────
CUTOFF = "20261103"                  # 이 날짜를 넘는 자료는 읽지 않는다
EVAL_START = "20160104"
SPLIT = tenyr.SPLIT                  # "20210101"
LOOKBACK = 20
TH_IN = -0.05                        # 진입(둘 다): 코스피 R20 ≤ −5%
EXIT = {"CUR": -0.05, "A": 0.0}      # 해제: 현행 = R20 > −5% · A = R20 ≥ 0%
H = tenyr.H                          # 40거래일 보유
STEP_MAIN = tenyr.STEP               # 5거래일 격자(주)
STEP_REF = 1                         # 매일(참고 — 운영 모의 계좌의 주기)
START = tenyr.START                  # 130
MIN_OK = tenyr.MIN_OK                # 300
Q = 0.20                             # 바구니 = 하위 20%
VOL_WIN = 60; VOL_MIN = 40           # 저변동 대리 = 60일 일수익 표준편차(최소 40일)
STALE_DAYS = 20                      # 참고 집계: 최근 60일 중 거래량 0 인 날이 20일을 넘는 저변동 종목 수
PENNY = 1000
COSTS = (0.0025, 0.0050, 0.0080)     # 왕복 비용
COST_MAIN = 0.0050
STRATS = ("CUR", "A", "OS", "LV")    # 현행 스위치 · A 히스테리시스 · 과매도 고정 · 저변동 고정
BOOT_K = tenyr.K                     # 2,000
OUT = HERE / "out"


# ── 자료 → 계산용 배열 ─────────────────────────────────────────────────────
class Data:
    """cu(종가 DataFrame: 날짜×종목) · vu(거래량) · ks(코스피 종가 Series) 만 받아 파생값을 만든다. 전부 t 일까지의 값."""

    def __init__(self, cu, vu, ks):
        self.dates = [str(d) for d in cu.index]
        self.N = len(self.dates)
        self.tick = list(cu.columns)
        self.CU = cu.values.astype(float)
        self.VU = vu.reindex(index=cu.index, columns=cu.columns).fillna(0).values.astype(float)
        self.PF = cu.ffill().values.astype(float)                       # 평가용: 값이 빈 날은 마지막 종가 유지(모든 종목)
        self.R20 = (cu / cu.shift(LOOKBACK) - 1).values
        self.V60 = cu.pct_change(fill_method=None).rolling(VOL_WIN, min_periods=VOL_MIN).std().values
        self.Z60 = pd.DataFrame(self.VU == 0).astype(float).rolling(VOL_WIN, min_periods=1).sum().values   # 최근 60행 중 거래량 0 인 날 수
        self.PEN = (cu < PENNY).fillna(True).values
        ks = ks.astype(float).sort_index()
        ks.index = [str(d) for d in ks.index]
        self.ks = ks
        self.ks_r20 = ks / ks.shift(LOOKBACK) - 1


def switch_states(ks_r20):
    """코스피 자체 달력 위에서 날짜별 켜짐(1)/꺼짐(0). 자료 첫날부터 굴린다. R20 이 없으면 어제 상태 유지(첫날 꺼짐)."""
    out = {}
    for name, ex in EXIT.items():
        cur, arr = 0, []
        for v in ks_r20.values:
            if v == v:
                if cur == 0 and v <= TH_IN:
                    cur = 1
                elif cur == 1:
                    if name == "CUR":
                        if v > ex:                 # 현행: R20 > −5% 면 꺼짐 (= 매일 R20 ≤ −5% 인지와 같다)
                            cur = 0
                    elif v >= ex:                  # A: R20 ≥ 0% 면 꺼짐
                        cur = 0
            arr.append(cur)
        out[name] = pd.Series(arr, index=ks_r20.index)
    return pd.DataFrame(out)


def baskets(D, i):
    """신호일 i 의 (과매도 집합, 저변동 집합, 자격 종목 수). i 일까지의 값만 쓴다. 자격 < MIN_OK 면 None."""
    r = D.R20[i]; v = D.V60[i]
    ok = ~np.isnan(r) & ~np.isnan(v) & (D.VU[i] > 0) & ~D.PEN[i] & ~np.isnan(D.CU[i])
    if ok.sum() < MIN_OK:
        return None
    os_ = ok & (r <= np.quantile(r[ok], Q))
    lv = ok & (v <= np.quantile(v[ok], Q))
    return os_, lv, int(ok.sum())


def simulate(D, S, step, basket_fn=baskets):
    """한 주기(step)에 대해 네 전략의 (비용 전 일별 가치 경로, 매매 기록, 신호 기록)을 만든다.

    계좌 = H/step 개의 칸. k 번째 신호일(i = START + k·step)은 칸 k mod (H/step) 의 것이다.
    신호일 i 에 바구니를 고르고 i+1 종가에 그 칸 전체를 새 바구니(동일가중)로 바꾼다. 다음 교체는 40거래일 뒤.
    비용은 교체 때마다 '바뀐 비중'에만: τ = 0.5 × Σ|새 비중 − 옛 비중(그날 종가로 불어난 값)|, 칸 가치에 (1 − c·τ) 를 곱한다.
    반환: gross[strat] = (칸 수 × N) 비용 전 칸 가치, trades[strat] = [(칸, 매매일 위치, τ, 상계 없는 τ)], sig = 신호 기록."""
    n_sub = H // step
    N = D.N
    assert set(D.dates[LOOKBACK:]) <= set(S.index), "종목 달력의 날짜가 지수 달력에 없다(PREREGISTER §2)"
    st_on = {m: S[m].reindex(D.dates).fillna(0).astype(int).values for m in EXIT}
    gross = {s: np.ones((n_sub, N)) for s in STRATS}
    trades = {s: [] for s in STRATS}
    hold = {s: [None] * n_sub for s in STRATS}        # 칸별 (종목 위치 배열, 진입일 위치, 진입 비중)
    sig = []
    for k, i in enumerate(range(START, N - 1, step)):
        b = basket_fn(D, i)
        assert b is not None, f"자격 종목 < {MIN_OK} 인 신호일 {D.dates[i]} — 멈추고 보고(PREREGISTER §2)"
        os_, lv, n_ok = b
        e = i + 1
        can = (D.VU[e] > 0) & ~np.isnan(D.CU[e])       # 매수일에 거래가 있는 종목만 실제로 산다
        pick = {"OS": os_ & can, "LV": lv & can}
        stuck_e = (D.VU[e] == 0) | np.isnan(D.CU[e])   # 그날 거래가 없는 종목(팔 수 없었을 것)
        j = k % n_sub
        row = {"i": i, "date": D.dates[i], "entry": D.dates[e], "sub": j, "n_ok": n_ok,
               "n_os": int(pick["OS"].sum()), "n_lv": int(pick["LV"].sum()),
               "n_lv_stale": int((pick["LV"] & (D.Z60[i] > STALE_DAYS)).sum()),
               "on_CUR": int(st_on["CUR"][i]), "on_A": int(st_on["A"][i])}
        for s in STRATS:
            kind = s if s in ("OS", "LV") else ("OS" if st_on[s][i] == 1 else "LV")
            idx = np.flatnonzero(pick[kind])
            assert len(idx) > 0, "빈 바구니"
            w_new = np.zeros(len(D.tick)); w_new[idx] = 1.0 / len(idx)
            g = gross[s][j]
            old = hold[s][j]
            if old is None:
                w_old = np.zeros(len(D.tick)); base = 1.0; tau_full = 0.5
            else:
                oidx, oe, ow = old
                val = ow * D.PF[e, oidx] / D.PF[oe, oidx]          # 옛 바구니의 매매일 가치(진입 때 1)
                base = g[oe] * val.sum()                            # 매매일 종가의 칸 가치(비용 전)
                w_old = np.zeros(len(D.tick)); w_old[oidx] = val / val.sum()
                tau_full = 1.0
            tau = 0.5 * float(np.abs(w_new - w_old).sum())
            trades[s].append((j, e, tau, tau_full))
            g[e] = base
            end = min(N - 1, e + H)                                 # 다음 교체일(또는 자료 끝)까지 새 바구니로 평가
            rel = D.PF[e + 1:end + 1][:, idx] / D.PF[e, idx]        # (일수 × 종목)
            g[e + 1:end + 1] = base * (rel * w_new[idx]).sum(1)
            if end < N - 1:
                g[end + 1:] = g[end]                                # 자리 채움(다음 교체가 덮어쓴다)
            hold[s][j] = (idx, e, w_new[idx])
            row[f"kind_{s}"] = kind; row[f"tau_{s}"] = round(tau, 6)
            row[f"stuck_{s}"] = round(float(w_old[stuck_e].sum()), 6)   # 옛 바구니 중 그날 거래가 없던 비중
        sig.append(row)
    return gross, trades, sig


def net_nav(gross, trades, cost, netting=True):
    """비용 전 칸 가치에 매매 비용을 곱해 계좌 일별 가치(칸 평균)를 만든다. 비용은 매매일 종가의 가치부터 빠진다."""
    n_sub, N = gross.shape
    f = np.ones((n_sub, N))
    for j, e, tau, tau_full in trades:
        f[j, e:] *= (1.0 - cost * (tau if netting else tau_full))
    return (gross * f).mean(0)


# ── 지표 ───────────────────────────────────────────────────────────────────
def window_masks(dates):
    d = np.array(dates)
    ev = d >= EVAL_START
    return {"all": ev, "front": ev & (d < SPLIT), "back": ev & (d >= SPLIT)}


def metrics(nav, dates, msk):
    """msk 구간의 일수익(구간 첫날 수익 = 전날 종가 대비)으로 누적·연환산·샤프·최대낙폭·최악 연도. (표시값 dict, 원값 dict, 일수익)."""
    idx = np.flatnonzero(msk)
    r = nav[idx] / nav[idx - 1] - 1
    n = len(r)
    tot = float(np.prod(1 + r) - 1)
    path = np.concatenate([[1.0], np.cumprod(1 + r)])
    mdd = float((path / np.maximum.accumulate(path) - 1).min())
    yrs = pd.Series(r, index=[dates[i][:4] for i in idx]).groupby(level=0).apply(lambda x: float(np.prod(1 + x) - 1))
    wy = str(yrs.idxmin())
    sh = float(r.mean() / r.std(ddof=1) * np.sqrt(252))
    raw = {"total": tot, "sharpe": sh, "mdd": mdd, "worst": float(yrs[wy])}
    shown = {"days": int(n), "total_pct": round(tot * 100, 2), "cagr_pct": round(((1 + tot) ** (252 / n) - 1) * 100, 2),
             "sharpe": round(sh, 3), "mdd_pct": round(mdd * 100, 2), "worst_year": wy, "worst_year_pct": round(float(yrs[wy]) * 100, 2),
             "by_year_pct": {str(y): round(float(v) * 100, 2) for y, v in yrs.items()}}
    return shown, raw, r


def sharpe_diff_ci(ra, rb, months, k=BOOT_K):
    """월 블록 부트스트랩(같은 달을 두 수열에 같이 뽑는다) — 샤프 차(a − b)의 95% 구간."""
    um = np.unique(months)
    by = {u: np.flatnonzero(months == u) for u in um}
    out = []
    for _ in range(k):
        ix = np.concatenate([by[u] for u in tenyr.rng.choice(um, len(um))])
        a, b = ra[ix], rb[ix]
        out.append(a.mean() / a.std(ddof=1) * np.sqrt(252) - b.mean() / b.std(ddof=1) * np.sqrt(252))
    return float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))


def compare(navs, dates, a="A", b="CUR"):
    """a − b: 일별 로그수익 차의 연환산(%p) + 월 블록 95% 구간 · 샤프 차 + 구간 · 분기 블록 구간 · 지표 차. 전체/앞/뒤.
    'raw' 는 반올림 전 값(판정은 이것으로). 표시값은 원값의 차를 낸 뒤 반올림."""
    out = {}
    for h, msk in window_masks(dates).items():
        ma, wa, ra = metrics(navs[a], dates, msk)
        mb, wb, rb = metrics(navs[b], dates, msk)
        d = np.log1p(ra) - np.log1p(rb)
        ix = np.flatnonzero(msk)
        months = np.array([dates[i][:6] for i in ix])
        quarters = np.array([dates[i][:4] + "Q" + str((int(dates[i][4:6]) - 1) // 3 + 1) for i in ix])
        lo, hi = tenyr.block_ci(d, months)                       # ① 수익 차(월 블록)
        slo, shi = sharpe_diff_ci(ra, rb, months)                # ② 샤프 차(월 블록)
        qlo, qhi = tenyr.block_ci(d, quarters)                   # ③ 수익 차(분기 블록)
        ann = float(d.mean()) * 252 * 100
        bym = pd.Series(d).groupby(months).sum()
        top = bym.idxmax() if ann > 0 else bym.idxmin()          # 차이 방향으로 가장 크게 기여한 달
        ann_ex = float(d[months != top].mean()) * 252 * 100
        raw = {"d_ann": ann, "ci_lo": lo * 252 * 100, "ci_hi": hi * 252 * 100, "q_lo": qlo * 252 * 100, "q_hi": qhi * 252 * 100,
               "d_sharpe": wa["sharpe"] - wb["sharpe"], "d_mdd": (wa["mdd"] - wb["mdd"]) * 100, "d_worst": (wa["worst"] - wb["worst"]) * 100}
        out[h] = {"d_ann_pct": round(ann, 3), "d_ci": [round(raw["ci_lo"], 3), round(raw["ci_hi"], 3)],
                  "d_ci_quarter_block": [round(raw["q_lo"], 3), round(raw["q_hi"], 3)],
                  "d_sharpe": round(raw["d_sharpe"], 3), "d_sharpe_ci": [round(slo, 3), round(shi, 3)],
                  "d_mdd_pct": round(raw["d_mdd"], 2), "d_worst_year_pct": round(raw["d_worst"], 2),
                  "worst_year_a": ma["worst_year"], "worst_year_b": mb["worst_year"],
                  "d_total_pct": round((wa["total"] - wb["total"]) * 100, 2), "months": int(len(np.unique(months))),
                  "top_month": str(top), "d_ann_ex_top_month_pct": round(ann_ex, 3), "raw": raw}
    return out


def judge(res_main, res_ref):
    """PREREGISTER §5 — 반올림 전 값으로 비교. res[cost]['A_vs_CUR'][half]['raw']."""
    R = {c: {h: res_main[c]["A_vs_CUR"][h]["raw"] for h in ("all", "front", "back")} for c in res_main}
    m = R[COST_MAIN]
    k1 = m["front"]["d_ann"] > 0 and m["back"]["d_ann"] > 0                               # 앞·뒤 절반 모두 A 가 높다
    k2 = m["all"]["ci_lo"] > 0 and m["all"]["q_lo"] > 0                                   # 전체 95% 하한 > 0 (월 블록 · 분기 블록 둘 다)
    k3 = all(R[x]["all"]["d_ann"] > 0 for x in COSTS)                                     # 세 비용 모두 같은 방향
    k4 = m["front"]["d_sharpe"] > 0 and m["back"]["d_sharpe"] > 0                         # 샤프도 두 절반 모두
    k5 = m["all"]["d_mdd"] >= 0 and m["all"]["d_worst"] >= 0                              # 최대낙폭·최악 연도가 나빠지지 않음
    k6 = res_ref[COST_MAIN]["A_vs_CUR"]["all"]["raw"]["d_ann"] > 0                        # 매일 주기에서도 전체 A − 현행 > 0
    if k1 and k2 and k3 and k4 and k5 and k6:
        verdict, tag = "교체 가치 있음(새 모의 계좌 후보)", "여섯 조건 모두 통과"
    else:
        verdict = "현행 유지"
        if m["all"]["ci_hi"] < 0:
            tag = "A 가 나쁨"
        elif k1 and k3:
            tag = "기움(A 쪽) — 방향은 같으나 교체 근거 부족"
        elif m["front"]["d_ann"] < 0 and m["back"]["d_ann"] < 0:
            tag = "기움(현행 쪽)"
        else:
            tag = "못 가림"
    g = R[0.0]["all"]
    if g["ci_lo"] > 0:
        sentence = "늦게 풀림이 이득(바구니 차이 하한 > 0)"
    elif g["ci_hi"] < 0:
        sentence = "비용 절약 < 반등 놓침 손실" if m["all"]["d_ann"] < 0 else "바구니 손실을 비용 절약이 메움"
    else:
        sentence = "바구니 차이를 못 가림(늦게 풀림의 득실 불명)"
    ce = m["all"]["d_ann"] - g["d_ann"]
    sentence += " · 비용은 A 가 더 씀" if ce < 0 else " · 비용은 A 가 덜 씀" if ce > 0 else " · 비용 같음"
    return {"verdict": verdict, "tag": tag, "sentence": sentence,
            "conditions": {"k1_both_halves_return": bool(k1), "k2_ci_lower_above_0_month_and_quarter": bool(k2), "k3_all_costs_same_sign": bool(k3),
                           "k4_both_halves_sharpe": bool(k4), "k5_mdd_worstyear_not_worse": bool(k5), "k6_daily_cadence_same_sign": bool(k6)},
            "decomp_all_pct_per_year": {"gross_diff": round(g["d_ann"], 3), "gross_ci": [round(g["ci_lo"], 3), round(g["ci_hi"], 3)],
                                        "cost_effect": round(ce, 3), "net_diff": round(m["all"]["d_ann"], 3)}}


def episodes(ev):
    """두 스위치가 다른 바구니를 고른 신호일의 '연속 구간' 수(전체·앞·뒤 — 구간의 첫 신호일로 배정)."""
    diff = (ev.kind_CUR != ev.kind_A).values
    starts = [ev.date.values[t] for t in range(len(diff)) if diff[t] and (t == 0 or not diff[t - 1])]
    return {"all": len(starts), "front": int(sum(d < SPLIT for d in starts)), "back": int(sum(d >= SPLIT for d in starts))}


def run_step(D, S, step):
    """한 주기의 전 지표. 부트스트랩 호출 순서: 비용 0 → 0.25 → 0.50 → 0.80, 비용마다 전체 → 앞 → 뒤, 구간마다 ① 수익 차(월) → ② 샤프 차(월) → ③ 수익 차(분기).
    그 뒤 참고 '상계 없음'(비용 0.50% · 교체마다 τ=1): 전체 → 앞 → 뒤 같은 순서."""
    gross, trades, sig = simulate(D, S, step)
    masks = window_masks(D.dates)
    ev0 = int(np.flatnonzero(masks["all"])[0])
    n_sub = H // step
    started = [min(t[1] for t in trades["CUR"] if t[0] == jj) for jj in range(n_sub)]
    assert max(started) < ev0, "평가 시작일 전에 모든 칸이 차 있어야 한다"
    res, navs_out = {}, {}
    for cost in (0.0,) + COSTS:
        navs = {s: net_nav(gross[s], trades[s], cost) for s in STRATS}
        met = {s: {h: metrics(navs[s], D.dates, m)[0] for h, m in masks.items()} for s in STRATS}
        for s in STRATS:                                   # 회전율(연 · 한쪽) = 매수일이 구간 안인 교체의 Στ ÷ 칸 수 ÷ (구간 거래일 ÷ 252)
            for h, m in masks.items():
                tv = sum(t[2] for t in trades[s] if m[t[1]])
                met[s][h]["turnover_per_year"] = round(float(tv / n_sub / (m.sum() / 252)), 3)
        res[cost] = {"metrics": met, "A_vs_CUR": compare(navs, D.dates)}
        navs_out[cost] = navs
    nn = {s: net_nav(gross[s], trades[s], COST_MAIN, netting=False) for s in ("A", "CUR")}
    no_netting = {h: {k: v for k, v in c.items() if k != "raw"} for h, c in compare(nn, D.dates).items()}
    sg = pd.DataFrame(sig)
    ev = sg[sg.date >= EVAL_START]
    info = {"signals": int(len(sg)), "signals_eval": int(len(ev)),
            "os_days_CUR": int((ev.kind_CUR == "OS").sum()), "os_days_A": int((ev.kind_A == "OS").sum()),
            "differ_days": int((ev.kind_CUR != ev.kind_A).sum()),
            "differ_days_front": int(((ev.kind_CUR != ev.kind_A) & (ev.date < SPLIT)).sum()),
            "differ_days_back": int(((ev.kind_CUR != ev.kind_A) & (ev.date >= SPLIT)).sum()),
            "differ_episodes": episodes(ev),
            "kind_changes_CUR": int((ev.kind_CUR != ev.kind_CUR.shift()).sum() - 1), "kind_changes_A": int((ev.kind_A != ev.kind_A.shift()).sum() - 1),
            "stuck_weight_mean": {s: round(float(ev[f"stuck_{s}"].mean()), 5) for s in STRATS},
            "lv_stale_share_mean": round(float((ev.n_lv_stale / ev.n_lv).mean()), 5)}
    return res, navs_out, sg, info, no_netting


FW_COLS = ["date", "month", "half", "os40", "lv40"]


def differ_day_forward(D, sg):
    """참고(판정에 안 씀 · 사후 설명): 두 스위치가 다른 쪽을 고른 신호일(평가 창 안 · 40일 뒤 종가가 자료 안)에
    과매도·저변동 바구니(매수일에 살 수 있는 종목 · 동일가중)의 40일 수익(i+1 종가 → i+41 종가, 비용 없음)."""
    rows = []
    for r in sg.itertuples():
        if r.kind_CUR == r.kind_A or r.i + 1 + H > D.N - 1 or r.date < EVAL_START:
            continue
        b = baskets(D, r.i); e = r.i + 1
        can = (D.VU[e] > 0) & ~np.isnan(D.CU[e])
        f = D.PF[e + H] / D.PF[e] - 1
        rows.append({"date": r.date, "month": r.date[:6], "half": "front" if r.date < SPLIT else "back",
                     "os40": float(f[b[0] & can].mean()) * 100, "lv40": float(f[b[1] & can].mean()) * 100})
    return pd.DataFrame(rows, columns=FW_COLS)


def forward_reference(fw):
    """전체 → 앞 → 뒤. 줄 수가 2 미만인 구간은 구간 계산을 건너뛴다(난수도 쓰지 않는다)."""
    ref = {}
    for h, sub in (("all", fw), ("front", fw[fw.half == "front"]), ("back", fw[fw.half == "back"])):
        if len(sub) >= 2:
            d = sub.os40 - sub.lv40; lo, hi = tenyr.block_ci(d, sub.month)
            ref[h] = {"n": int(len(sub)), "months": int(sub.month.nunique()), "os40": round(float(sub.os40.mean()), 2), "lv40": round(float(sub.lv40.mean()), 2),
                      "os_minus_lv": round(float(d.mean()), 2), "ci": [round(lo, 2), round(hi, 2)], "pos_share": round(float((d > 0).mean()), 3)}
        else:
            ref[h] = {"n": int(len(sub))}
    return ref


def strip_raw(res):
    return {f"{c:.4f}": {"metrics": r["metrics"], "A_vs_CUR": {h: {k: v for k, v in x.items() if k != "raw"} for h, x in r["A_vs_CUR"].items()}}
            for c, r in res.items()}


def compute(D):
    """전 계산(저장 없음) → (요약 dict, {label: (navs, sg)}, S). 부트스트랩 순서: 주 주기 → 참고 4번 → 참고 주기."""
    tenyr.reset_rng()
    S = switch_states(D.ks_r20)
    assert (S["CUR"].values == (D.ks_r20 <= TH_IN).astype(int).values).all(), "현행 스위치 = 매일 R20 ≤ −5%"
    summ = {"cutoff": CUTOFF, "eval_start": EVAL_START, "split": SPLIT, "stock_first": D.dates[0], "stock_last": D.dates[-1],
            "index_first": D.ks.index.min(), "index_last": D.ks.index.max(), "universe": len(D.tick), "costs": list(COSTS), "cost_main": COST_MAIN}
    allres, keep = {}, {}
    for label, step in (("main_step5", STEP_MAIN), ("ref_step1", STEP_REF)):
        res, navs, sg, info, no_netting = run_step(D, S, step)
        allres[label] = res; keep[label] = (navs, sg)
        summ[label] = {"info": info, "by_cost": strip_raw(res), "no_netting_reference_cost_main": no_netting}
        if label == "main_step5":
            fw = differ_day_forward(D, sg); keep["fw"] = fw
            summ["differ_days_forward_reference"] = forward_reference(fw)
    summ["judge"] = judge(allres["main_step5"], allres["ref_step1"])
    days = S.reindex(D.dates)[np.array(D.dates) >= EVAL_START]
    summ["state_days"] = {"eval_days": int(len(days)), "on_CUR": int(days["CUR"].sum()), "on_A": int(days["A"].sum())}
    return summ, keep, S


def load():
    assert "OHLCV_10Y_DB" not in os.environ, "DB 경로를 환경변수로 바꾸지 않는다"
    P = tenyr.load_panel(verbose=False)
    assert max(str(d) for d in P.dates) <= CUTOFF, "마감일 초과(종목)"
    assert max(str(d) for d in P.ks.index) <= CUTOFF, "마감일 초과(지수)"
    return Data(P.cu, P.vu, P.ks)


def main():
    OUT.mkdir(exist_ok=True)
    D = load()
    summ, keep, S = compute(D)
    summ["db"] = Path(tenyr.DB).name
    (OUT / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    for label in ("main_step5", "ref_step1"):
        navs, sg = keep[label]
        sg.to_csv(OUT / f"signals_{label}.csv", index=False, encoding="utf-8")
        nav = pd.DataFrame({f"{s}_c{int(round(c * 10000)):03d}": navs[c][s] for c in navs for s in STRATS}, index=D.dates)
        nav["on_CUR"] = S["CUR"].reindex(D.dates).values; nav["on_A"] = S["A"].reindex(D.dates).values
        nav["ks_r20"] = D.ks_r20.reindex(D.dates).values
        nav[nav.index >= "20151201"].round(8).to_csv(OUT / f"nav_{label}.csv", encoding="utf-8")
    keep["fw"].to_csv(OUT / "differ_days_forward.csv", index=False, encoding="utf-8")

    print(f"종목 {D.dates[0]}~{D.dates[-1]} · 지수 ~{D.ks.index.max()} · 유니버스 {len(D.tick)} · 평가일 {summ['state_days']}")
    for label in ("main_step5", "ref_step1"):
        print(f"\n==== {label} · {summ[label]['info']}")
        for c, r in summ[label]["by_cost"].items():
            print(f" -- 왕복 비용 {float(c) * 100:.2f}%")
            for h in ("all", "front", "back"):
                for s in STRATS:
                    x = r["metrics"][s][h]
                    print(f"   [{h:5s}] {s:3s} 누적 {x['total_pct']:+8.2f}% · 연 {x['cagr_pct']:+6.2f}% · 샤프 {x['sharpe']:.3f} · 낙폭 {x['mdd_pct']:7.2f}% · "
                          f"최악 {x['worst_year']} {x['worst_year_pct']:+.2f}% · 회전 {x['turnover_per_year']:.2f}/년")
                v = r["A_vs_CUR"][h]
                print(f"   [{h:5s}] A−현행: 연 {v['d_ann_pct']:+.3f}%p 월{v['d_ci']} 분기{v['d_ci_quarter_block']} · 샤프 {v['d_sharpe']:+.3f} {v['d_sharpe_ci']} · "
                      f"낙폭 {v['d_mdd_pct']:+.2f} · 최악연도 {v['d_worst_year_pct']:+.2f} · 가장 큰 달({v['top_month']}) 빼면 {v['d_ann_ex_top_month_pct']:+.3f}")
        print(" 상계 없음(참고):", {h: (v["d_ann_pct"], v["d_ci"]) for h, v in summ[label]["no_netting_reference_cost_main"].items()})
    print("\n참고(두 스위치가 갈린 신호일 40일):", json.dumps(summ["differ_days_forward_reference"], ensure_ascii=False))
    print("판정:", json.dumps(summ["judge"], ensure_ascii=False))


if __name__ == "__main__":
    main()
