# -*- coding: utf-8 -*-
"""2·3. 세 안의 중복·겹침·회전·집중도·담을 수 있는 금액. 신호일 끝 2026-11-03 · 앞날 수익 없음."""
import numpy as np
import pandas as pd

import lib_oo as L

nm = L.names(); sec = L.sectors()
P = L.load(L.FEATURE_END); assert P.dates[-1] <= L.FEATURE_END
F = L.features(P); OS = L.oversold(P); U1, U2, U2g = L.universe(P, F, nm)
mkt = pd.Series({t: L.norm_mkt(m) for t, m in P.market.items()})
con = L.hist()

# ld_a 재료(그룹 상한 없이): beta60 · 신고가 뒤 경과일
o = L.ro(L.DATA / "ohlcv.db")
ix = pd.read_sql("SELECT series,date,close FROM market_daily", o).pivot_table(index="date", columns="series", values="close", aggfunc="last")
kcol = {"KOSPI": next(c for c in ix.columns if c.upper() in ("KS11", "KOSPI")), "KOSDAQ": next(c for c in ix.columns if c.upper() in ("KQ11", "KOSDAQ"))}
ir = ix.reindex(P.dates).pct_change(fill_method=None)
r = P["close"].pct_change(fill_method=None)
beta = {}
for m, c in kcol.items():
    y = r[[t for t in P.tick if mkt[t] == m]]; x = ir[c]
    X = pd.DataFrame(np.where(y.notna(), x.values[:, None], np.nan), index=y.index, columns=y.columns)
    roll = lambda z: z.rolling(60, min_periods=40).mean()
    beta[m] = (roll(X * y) - roll(X) * roll(y)) / (roll(X * X) - roll(X) ** 2)
beta = pd.concat(beta.values(), axis=1).reindex(columns=P.tick)
hi = P["close"] >= 0.999 * P["close"].rolling(252, min_periods=120).max()
pos = pd.DataFrame(np.where(hi, np.arange(P.N)[:, None], np.nan), index=hi.index, columns=hi.columns).ffill()
dsh = (np.arange(P.N)[:, None] - pos).clip(upper=330).fillna(330)

svb = pd.read_sql("SELECT run_id, ticker, wu_score s FROM wu_scores WHERE model_id='sv_b' AND run_id<=?", con, params=(L.FEATURE_END,))
real = pd.read_sql("SELECT run_id, market, ticker, lowvol_score s FROM lowvol_scores WHERE model_id='lv_e' AND run_id BETWEEN '20260605' AND ?", con, params=(L.FEATURE_END,))
v30 = pd.read_sql("SELECT run_id, market, ticker, final_score_v3 s FROM v3_scores WHERE model_id='v30' AND run_id BETWEEN '20260606' AND ? AND final_score_v3>-999", con, params=(L.FEATURE_END,))
val = pd.read_sql("SELECT ticker,date,bps,eps FROM valuation_daily WHERE date<=?", o, params=(L.FEATURE_END,))
val["roe"] = val.eps / val.bps.where(val.bps > 0) * 100
ROE = {d: g.set_index("ticker").roe for d, g in val.groupby("date")}
rtop = lambda D, d: set(D[D.run_id == d].sort_values(["s", "ticker"], ascending=[False, True]).groupby("market").head(L.TOPN).ticker)


def corr(a, b):
    k = a.index.intersection(b.index); d = pd.DataFrame({"a": a[k], "b": b[k], "m": mkt.reindex(k)})
    v = [g.a.rank().corr(g.b.rank()) for _, g in d.groupby("m") if len(g) >= 30]
    return float(np.mean(v)) if v else np.nan


def ov(a, b):
    return len(set(a) & set(b)) / len(a) if len(a) else np.nan


grid = list(range(252, P.N, 5)); daily = P.dates
COR, OV, OVF, LISTS, META = [], [], [], {k: {} for k in "ABC"}, []
for i in grid:
    d = P.dates[i]; uni = U2g.columns[U2g.loc[d]]; os_ = OS.loc[d].reindex(uni); out = uni[(os_ < L.DOOR_LO).values]
    roe = ROE.get(d); S = {"A0": L.score_a(F, d, uni, mkt), "B": L.score_b(F, d, out, mkt, sec), "C": L.score_c(F, d, out, mkt)}
    if roe is not None:
        S["A"] = L.score_a(F, d, uni, mkt, roe)
    M = L.olds(F, d, uni, mkt); M["ld_a"] = L.ranksum([(beta.loc[d], True), (dsh.loc[d], False)], uni)
    g = svb[svb.run_id == d]
    if len(g):
        M["sv_b"] = g.set_index("ticker").s
    S["A0"] = S["A0"]; tops = {k: L.top(x, mkt) for k, x in S.items()}
    for k, x in S.items():
        for n, y in M.items():
            y2 = y[y.index.isin(x.index)]
            COR.append((d, k, n, corr(x, y))); OV.append((d, k, n, ov(tops[k], L.top(y2, mkt)))); OVF.append((d, k, n, ov(tops[k], L.top(y[y.index.isin(uni)], mkt))))
    for a, b in (("A0", "B"), ("A0", "C"), ("B", "C")):
        OV.append((d, a, b, ov(tops[a], tops[b])))
    if roe is not None:
        OV.append((d, "A", "A0", ov(tops["A"], tops["A0"])))
    for k in tops:
        for n, D in (("실제 lv_e", real), ("실제 v30", v30)):
            z = rtop(D, d)
            if z:
                OV.append((d, k, n, ov(tops[k], z)))
    for k in tops:
        t = tops[k]; am = F["amt21"].loc[d, t]; se = pd.Series([sec.get(x, "?") for x in t]).value_counts(normalize=True)
        META.append(dict(date=d, k=k, n=len(t), nrange=len(S[k]), out40=float((OS.loc[d, t] < L.DOOR_LO).mean()), outdoor=float((~((OS.loc[d, t] >= 40) & (OS.loc[d, t] < 70))).mean()),
                         amt=am.median(), amt10=am.quantile(.1), mcap=F["mcap"].loc[d, t].median(), secmax=se.iloc[0], sec=se.index[0], secna=float(sum(sec.get(x, "?") == "?" for x in t) / len(t)),
                         lv60=F["lv60"].loc[d, t].median()))
        LISTS.setdefault(k, {})[i] = t
C = pd.DataFrame(COR, columns=["d", "k", "n", "v"]); V = pd.DataFrame(OV, columns=["d", "k", "n", "v"]); W = pd.DataFrame(OVF, columns=["d", "k", "n", "v"]); T = pd.DataFrame(META)
res = {"anchors": len(grid), "first": P.dates[grid[0]], "last": P.dates[grid[-1]], "dup": {}, "lists": {}}
for k in ("A0", "A", "B", "C"):
    row = {}
    for n in V[V.k == k].n.unique():
        c = C[(C.k == k) & (C.n == n)].v.dropna(); a = V[(V.k == k) & (V.n == n)].v; f = W[(W.k == k) & (W.n == n)].v
        cm, om = (float(c.median()) if len(c) else None), max(float(a.mean()), float(f.mean()) if len(f) else 0)
        lab = "-" if cm is None else ("중복" if (cm >= .70 or om >= .30) else "주의" if (cm >= .50 or om >= .15) else "다름")
        row[n] = dict(n=len(a), corr_med=cm, corr_q10=float(c.quantile(.1)) if len(c) else None, corr_q90=float(c.quantile(.9)) if len(c) else None, top_same_range=float(a.mean()), top_full=float(f.mean()) if len(f) else None, label=lab)
    res["dup"][k] = row
    t = T[T.k == k]; Lk = LISTS[k]; idx = sorted(Lk)
    keep = lambda h: [ov(Lk[i], Lk[i + h]) for i in idx if i + h in Lk]
    uniq = len(set(x for i in idx for x in Lk[i]))
    res["lists"][k] = dict(anchors=len(t), range_med=float(t.nrange.median()), list_n_min=int(t.n.min()), outside_score_door=float(t.outdoor.mean()), below40=float(t.out40.mean()), keep5=float(np.mean(keep(5))), keep20=float(np.mean(keep(20))), keep40=float(np.mean(keep(40))),
                           uniq=uniq, amt_med=float(t.amt.median()), amt_p10_med=float(t.amt10.median()), cap1pct_med_manwon=float(t.amt.median() * 1e8 * .01 / 1e4), cap1pct_p10_manwon=float(t.amt10.median() * 1e8 * .01 / 1e4),
                           mcap_med=float(t.mcap.median()), secmax_mean=float(t.secmax.mean()), secmax_max=float(t.secmax.max()), sec_top=t.sec.value_counts().head(4).to_dict(), sec_na=float(t.secna.mean()), lv60_med=float(t.lv60.median()))
L.dump(res, "out_s2.json"); T.to_csv(L.HERE / "out_s2_lists.csv", index=False, encoding="utf-8")
print(res["anchors"], res["first"], res["last"])
for k in res["dup"]:
    print("##", k, {a: (round(b, 3) if isinstance(b, float) else b) for a, b in res["lists"][k].items()})
    for n, x in res["dup"][k].items():
        print("   ", n, {a: (round(b, 3) if isinstance(b, float) else b) for a, b in x.items()})
