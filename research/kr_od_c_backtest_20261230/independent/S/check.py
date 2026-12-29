# -*- coding: utf-8 -*-
"""손 대조(다른 길): 앵커 셋을 종목별 SQL·스크리너 원본 함수(소스에서 떼어 실행)로 다시 계산해 calc.py 와 비교 + 배치가 남긴 stage1 점수와 대조."""
import ast, json, math, os, pickle, sqlite3, sys
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np, pandas as pd
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent; REPO = HERE.parents[3]; DATA = REPO.parent / "dh-q7m3k-data"
S = pickle.load(open(Path(os.environ["SCR"]) / "S_state.pkl", "rb"))
IC = pd.read_csv(HERE / "ic_anchors.csv", dtype={"date": str}); B = pd.read_csv(HERE / "basket_anchors.csv", dtype={"date": str})
src = (REPO / "screener_fdr_v2_6.py").read_text(encoding="utf-8")
want = {"calculate_rsi", "calculate_bollinger_bands", "calculate_stochastic", "calculate_accumulation_score", "calculate_volume_metrics", "calculate_trend_reversal", "analyze_ticker", "calculate_oversold_score"}
ns = dict(np=np, pd=pd)
exec(compile(ast.Module([n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name in want], []), "scr", "exec"), ns)
def ro(p):
    c = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True); c.execute("PRAGMA query_only=ON"); return c
con = ro(DATA / "ohlcv.db")
cal = [r[0] for r in con.execute("SELECT DISTINCT date FROM daily_ohlcv WHERE date<='20261103' ORDER BY 1")]
IDX = {(s, d): c for s, d, c in con.execute("SELECT series,date,close FROM market_daily WHERE date<='20261103'")}
tk = list(S["tk"]); univ_any = S["U1"].any(0)
assert cal == [str(x) for x in S["cal"]]
def prow(q):  # percentile 높을수록 1, 동점 평균 — 직접 셈
    return [(sum(y < x for y in q) + (sum(y == x for y in q) + 1) / 2) / len(q) for x in q]
def spear(a, b): return np.corrcoef(prow(a), prow(b))[0, 1]
for day in ("20240905", "20250616", "20260803"):
    t = cal.index(day); lo = cal[max(0, t - 260)]; hi = cal[min(len(cal) - 1, t + 61)]
    recs = {"KOSPI": [], "KOSDAQ": []}; os_diff = 0; os_n = 0; bench = {"KOSPI": [], "KOSDAQ": []}
    for j, k in enumerate(tk):
        if not univ_any[j]: continue
        rows = con.execute("SELECT date,open,high,low,close,volume,is_suspended,market FROM daily_ohlcv WHERE ticker=? AND date>=? AND date<=? AND close>0 ORDER BY date", (k, lo, hi)).fetchall()
        by = {r[0]: r for r in rows}
        if day not in by or by[day][5] == 0 or by[day][4] < 1000: continue
        past = [r for r in rows if r[0] <= day]
        f = (datetime.strptime(day, "%Y%m%d") - timedelta(days=400)).strftime("%Y%m%d")
        lv = [r for r in past if r[6] == 0 and r[0] >= f]
        score = None
        if len(lv) >= 50:
            df = pd.DataFrame([r[1:6] for r in lv], columns=["Open", "High", "Low", "Close", "Volume"], index=pd.to_datetime([r[0] for r in lv]))
            ns["_get_prices"] = lambda *a, _d=df: _d
            out = ns["analyze_ticker"](k, {}, None, "", "")
            if out is not None: score = ns["calculate_oversold_score"](out); os_n += 1; os_diff += abs(score - S["OS"][t, j]) > 1e-9
        mkt = by[day][7]
        cl = [r[4] for r in past]; am = [r[4] * r[5] for r in past]
        e, x20, x40 = cal[t + 1], cal[t + 21], cal[t + 41]
        def fwd(xd, h, lim, absol):
            if e not in by or xd not in by: return None
            p = by[e][4]; seq = [by[d][4] for d in cal[t + 1:t + 2 + h]]
            js = [b / a - 1 for a, b in zip(seq, seq[1:])]
            return None if max(abs(q) if absol else q for q in js) > lim else seq[-1] / p - 1
        f40 = None
        if e in by and by[e][5] > 0 and not (by[e][2] == by[e][3] and by[e][4] / by[day][4] - 1 >= .29):
            f40 = fwd(x40, 40, .35, False)
            if x40 not in by:
                print("  파는 날 종가 없음", k); q = [r for r in rows if e <= r[0] <= x40]; f40 = q[-1][4] / q[0][4] - 1
        if f40 is not None: bench[mkt].append(f40)
        if score is None or score >= 40 or len(cl) < 61: continue
        rr = [b / a - 1 for a, b in zip(cl, cl[1:])]
        if sum(am[-21:]) / 21 < 5e8 or np.std(rr[-21:], ddof=1) < .003 or np.mean([abs(q) < 1e-9 for q in rr[-63:]]) > .5 or max(abs(q) for q in rr[-21:]) > .30: continue
        lg = [math.log(1 + q) for q in rr[-60:]]; er = sum(lg) / sum(abs(q) for q in lg)
        if er <= 0: continue
        recs[mkt].append(dict(k=k, er=er, am=(sum(am[-20:]) / 20) / (sum(am[-120:]) / len(am[-120:])), sm=cl[-1] / (sum(cl[-20:]) / 20) - 1, f20=fwd(x20, 20, .32, True), f40=f40))
    ico = []; ice = []; bo = []; be = []; mk = []; ix = []; n = []
    for m, r in recs.items():
        pe = prow([q["er"] for q in r]); pa = prow([-q["am"] for q in r]); ps = prow([-q["sm"] for q in r])
        sc = [round(a + b + c, 12) for a, b, c in zip(pe, pa, ps)]; n.append(len(r))
        g = [i for i, q in enumerate(r) if q["f20"] is not None]
        ico.append(spear([sc[i] for i in g], [r[i]["f20"] for i in g])); ice.append(spear([pe[i] for i in g], [r[i]["f20"] for i in g]))
        for s, dst in ((sc, bo), (pe, be)):
            tp = sorted(range(len(r)), key=lambda i: (-s[i], r[i]["k"]))[:10]; dst.append(np.mean([r[i]["f40"] for i in tp if r[i]["f40"] is not None]))
        mk.append(np.mean(bench[m])); ix.append(IDX[m, cal[t + 41]] / IDX[m, cal[t + 1]] - 1)
    a = IC[(IC.h == 20) & (IC.date == day)].iloc[0]; b = B[(B.h == 40) & (B.date == day)].iloc[0]
    print(day, "점수 비교", os_n, "불일치", os_diff, "| od 범위 수", n, "calc", [int((S["OD"][t] & np.array([True] * len(tk))).sum())])
    for nme, v, w in (("ic_od", np.mean(ico), a.od), ("ic_er", np.mean(ice), a.er), ("b_od", np.mean(bo), b.od), ("b_er", np.mean(be), b.er), ("b_mkt", np.mean(mk), b.mkt), ("b_idx", np.mean(ix), b.idx)):
        print(f"   {nme:6s} 손 {v:.6f}  calc {w:.6f}  차 {v-w:+.1e}")
# 배치가 남긴 점수와 대조
h = ro(REPO / "history.db"); cols = [r[1] for r in h.execute("PRAGMA table_info(stage1_oversold)")]
print([c for c in cols if "score" in c or c in ("run_id", "ticker", "date", "market")])
sc = "oversold_score"
d = pd.read_sql(f"SELECT run_id,ticker,{sc} s FROM stage1_oversold WHERE run_id<='20261103' AND run_id>='20260601'", h); d["run_id"] = d.run_id.astype(str)
ci = {c: i for i, c in enumerate(cal)}; ti = {k: i for i, k in enumerate(tk)}
d = d[d.run_id.isin(ci) & d.ticker.isin(ti)]; d["my"] = [S["OS"][ci[r], ti[k]] for r, k in zip(d.run_id, d.ticker)]; d = d.dropna()
e = (d.s - d.my).abs(); print("stage1 대조 n", len(d), "일수", d.run_id.nunique(), "|차|≤0.1", (e <= .1001).mean(), "중앙", e.median(), "99%", e.quantile(.99), "40 문 일치", ((d.s < 40) == (d.my < 40)).mean())
# 보조: 한 시장만 20종목 넘는 앵커
for hh, g in IC.groupby("h"):
    z = g[g.od.isna()]; print(hh, z[["date", "n_KOSPI", "n_KOSDAQ"]].values.tolist(), "있는 시장만 평균", round(g[["od_KOSPI", "od_KOSDAQ"]].mean(axis=1).mean(), 4))
print("바구니 빈칸", B.isna().sum().sum(), "od 상위10 미달", sum(len(v) < 10 for v in S["top"]["od"].values()))
for hh, g in B.groupby("h"): print(hh, "연도별 od_mkt_net %", (100 * g.groupby(g.date.str[:4]).od_mkt_net.mean()).round(3).to_dict())
