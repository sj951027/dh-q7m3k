# -*- coding: utf-8 -*-
"""국면 스위치 정면 대결 (2027-01-02) — 기준선(코스피 R20 ≤ −5%) vs A 히스테리시스 · B 추세+변동성 · C 시장 폭.

설계·값·지표·판정 규칙은 같은 폴더 PREREGISTER.md 에 결과 전에 잠갔다. 이 파일은 그 글을 그대로 계산한다.
읽기 전용(mode=ro) · 쓰는 곳은 이 폴더의 out/ 뿐 · 마감일 CUTOFF 를 넘는 날짜는 읽지 않는다(넘으면 assert 로 멈춤).

실행:  PYTHONIOENCODING=utf-8 python research/regime_switch_duel_20270102/duel.py
"""
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))            # research/ 를 경로에
from lib import tenyr                            # noqa: E402  (정리 유니버스 · SPLIT · MIN_OK — 복사 금지)

# ── 잠근 값(PREREGISTER §1~§4) ─────────────────────────────────────────────
CUTOFF = "20261103"                  # 이 날짜를 넘는 자료는 읽지 않는다
EVAL_START = "20160104"
SPLIT = tenyr.SPLIT                  # "20210101"
LOOKBACK = 20; TH_DOWN = -0.05       # 기준선 = regime_ad.TH_DOWN
A_EXIT = 0.0                         # A: R20 ≥ 0% 면 해제
B_MA = 200; B_RV = 20; B_WIN = 252; B_Q = 0.80
C_MA = 60; C_TH = 0.30; C_MIN = tenyr.MIN_OK
ZZ = 0.15                            # 지그재그 15%
WHIP = 10                            # 10거래일 안 재전환
LATE = 20                            # 저점 뒤 20거래일 = '늦게 풀림'
DATA = Path(tenyr.DB).resolve().parent
OUT = HERE / "out"


def ro(path):
    return sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)


def load_kospi():
    """10년 DB index_daily + 그 뒤는 운영 market_daily 의 date <= CUTOFF 행만(쿼리 조건)."""
    con = ro(tenyr.DB)
    h = pd.read_sql("SELECT date, close FROM index_daily WHERE series='KOSPI' AND date <= ? ORDER BY date", con, params=(CUTOFF,))
    con.close()
    h["date"] = h["date"].astype(str)
    last10 = h["date"].max()
    con = ro(DATA / "ohlcv.db")
    c = pd.read_sql("SELECT date, close FROM market_daily WHERE series='KOSPI' AND date > ? AND date <= ? ORDER BY date",
                    con, params=(last10, CUTOFF))
    con.close()
    c["date"] = c["date"].astype(str)
    s = pd.concat([h, c]).drop_duplicates("date", keep="last").set_index("date")["close"].astype(float).sort_index()
    assert all(len(d) == 8 and d.isdigit() for d in s.index), "날짜 형식"
    assert s.index.max() <= CUTOFF, "마감일 초과(지수)"
    return s, last10


def breadth_series():
    """정리 유니버스에서 종가 > MA60 인 종목 비율(그날 거래 있음 · 동전주 아님 · 60일 종가 다 있음)."""
    P = tenyr.load_panel(verbose=False)
    assert max(P.dates) <= CUTOFF, "마감일 초과(종목)"
    cu = P.cu
    ma = cu.rolling(C_MA, min_periods=C_MA).mean()
    valid = cu.notna().values & (P.VU > 0) & (~P.PEN) & ma.notna().values
    above = (cu.values > ma.values) & valid
    n = valid.sum(1)
    b = np.where(n >= C_MIN, above.sum(1) / np.maximum(n, 1), np.nan)
    return pd.Series(b, index=[str(d) for d in P.dates]), pd.Series(n, index=[str(d) for d in P.dates])


def states(ks, breadth):
    """날짜별 켜짐(1)/꺼짐(0). 전부 t 일 종가까지만 쓴다."""
    r20 = ks / ks.shift(LOOKBACK) - 1
    base = (r20 <= TH_DOWN).astype(int)
    a, cur = [], 0
    for v in r20.values:                                   # 자료 첫날부터 굴린다
        if v == v:
            if cur == 0 and v <= TH_DOWN:
                cur = 1
            elif cur == 1 and v >= A_EXIT:
                cur = 0
        a.append(cur)
    a = pd.Series(a, index=ks.index)
    ma = ks.rolling(B_MA, min_periods=B_MA).mean()
    rv = np.log(ks / ks.shift(1)).rolling(B_RV, min_periods=B_RV).std()
    thr = rv.shift(1).rolling(B_WIN, min_periods=B_WIN).quantile(B_Q)      # 직전 252일(t−252…t−1)
    b = ((ks < ma) & (rv >= thr)).astype(int)
    br = breadth.reindex(ks.index)
    c = (br <= C_TH).astype(int)                            # NaN(자료 없음·유효 300 미만) → 꺼짐
    return pd.DataFrame({"close": ks, "r20": r20, "ma200": ma, "rv20": rv, "rv_thr": thr, "breadth": br,
                         "base": base, "A": a, "B": b, "C": c})


def zigzag(px, th=ZZ):
    """15% 지그재그 전환점 [(위치, 'H'|'L', 확정?)]. 마지막 점은 진행 중(확정 False)."""
    n = len(px); hi = lo = 0; trend = None; piv = []
    for i in range(1, n):
        if trend is None:
            if px[i] > px[hi]: hi = i
            if px[i] < px[lo]: lo = i
            if px[i] <= px[hi] * (1 - th):
                trend = "down"; piv.append((hi, "H", True)); lo = i
            elif px[i] >= px[lo] * (1 + th):
                trend = "up"; piv.append((lo, "L", True)); hi = i
        elif trend == "down":
            if px[i] < px[lo]: lo = i
            elif px[i] >= px[lo] * (1 + th):
                piv.append((lo, "L", True)); trend = "up"; hi = i
        else:
            if px[i] > px[hi]: hi = i
            elif px[i] <= px[hi] * (1 - th):
                piv.append((hi, "H", True)); trend = "down"; lo = i
    if trend == "down": piv.append((lo, "L", False))
    elif trend == "up": piv.append((hi, "H", False))
    return piv


def legs_of(px):
    """하락 구간(고점~저점) · 상승 구간(저점 다음 날~고점). 첫 전환점 앞과 마지막 전환점 뒤는 어느 쪽도 아님."""
    piv = zigzag(px); out = []
    for (i0, k0, _), (i1, k1, ok) in zip(piv[:-1], piv[1:]):
        if k0 == "H" and k1 == "L":
            out.append({"kind": "down", "start": i0, "end": i1, "confirmed": ok})
        elif k0 == "L" and k1 == "H":
            out.append({"kind": "up", "start": i0 + 1, "end": i1, "trough": i0, "confirmed": ok})
    return out


def evaluate(df, names, label):
    """df = 평가 창(날짜 오름차순). 지표 전부를 전체/앞/뒤로."""
    dates = list(df.index); px = df["close"].values; n = len(df)
    half = np.array(["front" if d < SPLIT else "back" for d in dates])
    legs = legs_of(px)
    up = np.zeros(n, bool); late = np.zeros(n, bool)
    for L in legs:
        if L["kind"] == "up":
            up[L["start"]:L["end"] + 1] = True
            late[L["start"]:min(L["end"], L["trough"] + LATE) + 1] = True
    res = {"window": label, "start": dates[0], "end": dates[-1], "days": n,
           "days_front": int((half == "front").sum()), "days_back": int((half == "back").sum()),
           "up_days": {"all": int(up.sum()), "front": int((up & (half == "front")).sum()), "back": int((up & (half == "back")).sum())},
           "legs": [{"kind": L["kind"], "start": dates[L["start"]], "end": dates[L["end"]], "confirmed": bool(L["confirmed"]),
                     "move_pct": round((px[L["end"]] / px[L["start"] - (1 if L["kind"] == "up" else 0)] - 1) * 100, 2),
                     "days": int(L["end"] - L["start"] + 1)} for L in legs],
           "models": {}}
    base = df["base"].values
    ep_rows = []
    for m in names:
        s = df[m].values
        sw = [i for i in range(1, n) if s[i] != s[i - 1]]
        whip = [(k + 1 < len(sw)) and (sw[k + 1] - sw[k] <= WHIP) for k in range(len(sw))]
        eps = []
        for L in legs:
            if L["kind"] != "down":
                continue
            p, q = L["start"], L["end"]
            on = np.flatnonzero(s[p:q + 1] == 1)
            tot = px[q] / px[p] - 1
            if len(on):
                i = p + int(on[0]); delay = int(on[0]); dd = px[i] / px[p] - 1; rem = px[q] / px[i] - 1; adate = dates[i]
            else:
                delay = None; dd = tot; rem = None; adate = None
            e = {"model": m, "window": label, "half": half[p], "peak": dates[p], "trough": dates[q], "confirmed": bool(L["confirmed"]),
                 "total_pct": round(tot * 100, 2), "alarm": adate, "delay_days": delay, "dd_at_alarm_pct": round(dd * 100, 2),
                 "remaining_pct": None if rem is None else round(rem * 100, 2),
                 "on_share_in_leg": round(float((s[p:q + 1] == 1).mean()), 3), "leg_days": int(q - p + 1)}
            eps.append(e); ep_rows.append(e)
        spells = []; run = 0
        for v in s:
            if v == 1: run += 1
            elif run: spells.append(run); run = 0
        if run: spells.append(run)
        out = {}
        for h in ("all", "front", "back"):
            msk = np.ones(n, bool) if h == "all" else (half == h)
            nd = int(msk.sum())
            swh = [k for k, i in enumerate(sw) if msk[i]]
            nsw = len(swh); nwh = int(sum(whip[k] for k in swh))
            eh = [e for e in eps if h == "all" or e["half"] == h]
            dds = [abs(e["dd_at_alarm_pct"]) for e in eh]
            delays = [e["delay_days"] for e in eh if e["delay_days"] is not None]
            u = up & msk
            out[h] = {"days": nd, "switches": nsw, "switches_per_year": round(nsw / nd * 252, 2) if nd else None,
                      "whipsaw_n": nwh, "whipsaw_ratio": round(nwh / nsw, 3) if nsw else None,
                      "W_whipsaw_per_year": round(nwh / nd * 252, 2) if nd else None,
                      "episodes": len(eh), "no_alarm": int(sum(e["delay_days"] is None for e in eh)),
                      "delay_mean": round(float(np.mean(delays)), 1) if delays else None,
                      "delay_median": float(np.median(delays)) if delays else None,
                      "D_dd_at_alarm_mean_abs_pct": round(float(np.mean(dds)), 2) if dds else None,
                      "up_days": int(u.sum()), "up_on_days": int((s[u] == 1).sum()),
                      "F_up_on_share": round(float((s[u] == 1).mean()), 4) if u.sum() else None,
                      "up_on_late_days": int((s[u & late] == 1).sum()), "up_on_pure_days": int((s[u & ~late] == 1).sum()),
                      "on_share": round(float((s[msk] == 1).mean()), 4),
                      "base_on_kept": round(float((s[msk & (base == 1)] == 1).mean()), 3) if (msk & (base == 1)).sum() else None}
        out["spell_mean_days"] = round(float(np.mean(spells)), 1) if spells else None
        out["spells"] = len(spells)
        res["models"][m] = out
    return res, ep_rows


def judge(res, cands):
    """PREREGISTER §4 — 두 절반 모두 W·D·F 가 기준선 이하이고 절반마다 한 축은 확실히 좋을 때만 '교체 후보'."""
    out = {}
    b = res["models"]["base"]
    for m in cands:
        c = res["models"][m]; per = {}; ok = True
        for h in ("front", "back"):
            cmp_ = {}
            for ax, key in (("W", "W_whipsaw_per_year"), ("D", "D_dd_at_alarm_mean_abs_pct"), ("F", "F_up_on_share")):
                x, y = c[h][key], b[h][key]
                cmp_[ax] = None if (x is None or y is None) else ("better" if x < y else "same" if x == y else "worse")
            per[h] = cmp_
            v = list(cmp_.values())
            if None in v or "worse" in v or "better" not in v:
                ok = False
        flip = [ax for ax in "WDF" if per["front"][ax] and per["back"][ax] and {per["front"][ax], per["back"][ax]} == {"better", "worse"}]
        tag = "교체 후보" if ok else ("기각 · 엇갈림(" + ",".join(flip) + ")" if flip else "기각 · 맞바꿈")
        out[m] = {"front": per["front"], "back": per["back"], "verdict": tag}
    out["conclusion"] = "교체 후보 있음" if any(v["verdict"] == "교체 후보" for v in out.values()) else "현행 유지"
    return out


def main():
    OUT.mkdir(exist_ok=True)
    ks, last10 = load_kospi()
    breadth, nvalid = breadth_series()
    S = states(ks, breadth)
    assert S.index.max() <= CUTOFF
    end_main = min(last10, breadth.dropna().index.max())
    main_df = S[(S.index >= EVAL_START) & (S.index <= end_main)]
    aux_df = S[(S.index >= EVAL_START) & (S.index <= CUTOFF)]
    assert main_df[["ma200", "rv_thr"]].notna().all().all(), "준비 구간 부족"
    miss = int(main_df["breadth"].isna().sum())
    r_main, ep_main = evaluate(main_df, ["base", "A", "B", "C"], "main")
    r_aux, ep_aux = evaluate(aux_df, ["base", "A", "B"], "aux")
    j_main = judge(r_main, ["A", "B", "C"])
    j_aux = judge(r_aux, ["A", "B"])
    summ = {"cutoff": CUTOFF, "eval_start": EVAL_START, "split": SPLIT, "index_first": ks.index.min(), "index_last": ks.index.max(),
            "ohlcv_10y_last": last10, "breadth_missing_days_in_main": miss,
            "breadth_valid_n_min_in_main": int(nvalid.reindex(main_df.index).min()),
            "main": r_main, "aux": r_aux, "judge_main": j_main, "judge_aux_reference_only": j_aux}
    (OUT / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    S[S.index >= EVAL_START].round(6).to_csv(OUT / "states.csv", encoding="utf-8")
    pd.DataFrame(ep_main + ep_aux).to_csv(OUT / "episodes.csv", index=False, encoding="utf-8")
    pd.DataFrame([dict(window=w, **L) for w, r in (("main", r_main), ("aux", r_aux)) for L in r["legs"]]).to_csv(OUT / "legs.csv", index=False, encoding="utf-8")

    for r, j in ((r_main, j_main), (r_aux, j_aux)):
        print(f"\n== 창 {r['window']}: {r['start']}~{r['end']} · {r['days']}일(앞 {r['days_front']} · 뒤 {r['days_back']}) · 상승 구간 일수 {r['up_days']}")
        for L in r["legs"]:
            print(f"   {L['kind']:4s} {L['start']}~{L['end']} {L['move_pct']:+7.2f}% {L['days']}일 {'' if L['confirmed'] else '(진행 중)'}")
        for h in ("all", "front", "back"):
            print(f" [{h}]  모델 | 전환/년 | 10일내 재전환 비율(n) | W 재전환/년 | 구간 n·무경보 | 지연 평균/중앙 | D 첫경보 누적하락 | F 상승 오경보(늦게 풀림+순수) | 켜짐 비율 | 기준선 날 유지")
            for m, v in r["models"].items():
                x = v[h]
                print(f"   {m:5s}| {x['switches_per_year']:6} | {x['whipsaw_ratio']} ({x['whipsaw_n']}/{x['switches']}) | {x['W_whipsaw_per_year']:5} | "
                      f"{x['episodes']}·{x['no_alarm']} | {x['delay_mean']}/{x['delay_median']} | {x['D_dd_at_alarm_mean_abs_pct']} | "
                      f"{x['F_up_on_share']} ({x['up_on_late_days']}+{x['up_on_pure_days']}/{x['up_days']}) | {x['on_share']} | {x['base_on_kept']}")
        print(" 판정:", json.dumps(j, ensure_ascii=False))
    print("\n하락 구간별(주 창):")
    for e in ep_main:
        print(f"   {e['model']:5s} {e['half']:5s} {e['peak']}~{e['trough']} 전체 {e['total_pct']:+.1f}% · 경보 {e['alarm']} 지연 {e['delay_days']} · 그때 {e['dd_at_alarm_pct']:+.1f}% · 남은 {e['remaining_pct']} · 구간 켜짐 {e['on_share_in_leg']}")
    print(f"\n폭 자료 없는 날(주 창) {miss} · 유효 종목 최소 {summ['breadth_valid_n_min_in_main']} · 지수 {ks.index.min()}~{ks.index.max()} · 10년 DB 끝 {last10}")


if __name__ == "__main__":
    main()
