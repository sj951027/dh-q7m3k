# -*- coding: utf-8 -*-
"""1. 모집단 비교 · 문이 자르는 비율 · 대표 10종목 + 과매도 점수 재현 점검. 앞날 수익·지난 수익률 출력 없음."""
import numpy as np
import pandas as pd

import lib_oo as L

nm = L.names(); sec = L.sectors()
P = L.load(L.RUN); F = L.features(P, level_only=True); OS = L.oversold(P)
U1h, U2h, U2gh = L.universe(P, F, nm)
mkt = pd.Series({t: L.norm_mkt(m) for t, m in P.market.items()})
con = L.hist(); out = {}

# ── 재현 점검: 저장된 과매도 점수와 비교 ──
S1 = pd.read_sql('SELECT run_id, market, ticker, name, oversold_score os, composite_score cs, "amt_avg_1m_억" amt FROM stage1_oversold', con)
S1["ticker"] = S1.ticker.astype(str).str.zfill(6); S1["run_id"] = S1.run_id.astype(str)
in_d = S1[S1.run_id.isin(P.didx) & S1.ticker.isin(P.col)].copy()
in_d["re"] = [OS.values[P.didx[r], P.col[t]] for r, t in zip(in_d.run_id, in_d.ticker)]
z = in_d.dropna(subset=["re"])
door = lambda x: (x >= L.DOOR_LO) & (x < L.DOOR_HI)
z = z.assign(same=(door(z.os) == door(z.re)), d=(z.os - z.re).abs())
early = z[z.run_id <= L.RETURN_END]
out["repro"] = dict(rows=len(z), runs=z.run_id.nunique(), door_match=z.same.mean(), exact01=(z.d <= 0.1).mean(), door_match_to_0911=early.same.mean(),
                    exact01_to_0911=(early.d <= 0.1).mean(), worst_runs=z.groupby("run_id").same.mean().sort_values().head(5).to_dict(),
                    missing=len(in_d) - len(z), not_in_px=int((S1.run_id.isin(P.didx)).sum() - len(in_d)), nontrading_runs=sorted(set(S1.run_id) - set(P.didx)))
# U1 재현 점검(최근일)
s = S1[S1.run_id == L.RUN].drop_duplicates("ticker").set_index("ticker")
u1h = set(U1h.columns[U1h.loc[L.RUN]])
out["u1_check"] = dict(stage1=len(s), rebuilt=len(u1h), both=len(u1h & set(s.index)), only_stage1=sorted(set(s.index) - u1h)[:20], n_only_stage1=len(set(s.index) - u1h),
                       n_only_rebuilt=len(u1h - set(s.index)), only_rebuilt=sorted(u1h - set(s.index))[:20])

# ── 최근일 모집단 ──
d = L.RUN
T = s[["market", "name", "os", "cs", "amt"]].copy(); T["m"] = T.market.str.upper()
for k in ("mcap", "lv60", "lv20", "rv21", "to20"):
    T[k] = F[k].loc[d].reindex(T.index)
g = lambda k: F[k].loc[d].reindex(T.index)
T["u2"] = T.amt >= L.LIQ
HALT = P["is_suspended"].fillna(0).gt(0) | P["volume"].fillna(0).le(0)
T["halt"] = HALT.loc[d].reindex(T.index).fillna(True).astype(bool)
out["halted_in_U1"] = dict(n=int(T.halt.sum()), amt5=int((T.halt & T.u2).sum()))
T["u2g"] = T.u2 & ~T.halt & (g("rv21") >= 0.003) & (g("flat63") <= 0.5) & (g("jump21") <= 0.30)
T["label_door"] = T.os >= np.where(T.m == "KOSPI", 50, 45)
T["score_door"] = door(T.os)
s2 = set(pd.read_sql("SELECT ticker FROM stage2_filtered WHERE run_id=?", con, params=(d,)).ticker.astype(str).str.zfill(6))
s3 = set(pd.read_sql("SELECT ticker FROM stage3_final WHERE run_id=?", con, params=(d,)).ticker.astype(str).str.zfill(6))
lve = set(pd.read_sql("SELECT ticker FROM lowvol_scores WHERE run_id=? AND model_id='lv_e'", con, params=(d,)).ticker.astype(str).str.zfill(6))
T["real_door"] = T.index.isin(lve)
raw = pd.read_sql("SELECT market, COUNT(*) n, SUM(is_suspended) susp FROM (SELECT market,date,is_suspended FROM daily_ohlcv UNION ALL SELECT market,date,is_suspended FROM daily_ohlcv_extra) WHERE date=? GROUP BY 1", L.ro(L.DATA / "ohlcv.db"), params=(d,))
out["raw_listing"] = raw.to_dict("records")
fun = {}
for m, x in list(T.groupby("m")) + [("합계", T)]:
    a = x
    seq = [("U1 전 종목(정리)", a), ("종합 30점 이상", a[a.cs >= 30])]
    b = a[(a.cs >= 30) & a.index.isin(s2)]; seq.append(("공시 위험 통과(2단계)", b))
    c = b[b.index.isin(s3)]; seq.append(("과매도 40점 이상(3단계)", c))
    e = c[c.os < 70]; seq.append(("과매도 70점 미만", e)); e2 = e[e.amt >= L.LIQ]; seq.append(("거래대금 5억 이상", e2)); seq.append(("lv_e 채점 행", a[a.real_door]))
    fun[m] = {k: len(v) for k, v in seq}
out["funnel"] = fun


def desc(x):
    q = lambda c, p: float(x[c].quantile(p)) if len(x) else None
    return dict(n=len(x), mcap_q25=q("mcap", .25), mcap_med=q("mcap", .5), mcap_q75=q("mcap", .75), amt_q25=q("amt", .25), amt_med=q("amt", .5), amt_q75=q("amt", .75),
                amt_ge5=float((x.amt >= 5).mean()) if len(x) else None, mcap_ge1jo=int((x.mcap >= 1e4).sum()), mcap_na=int(x.mcap.isna().sum()),
                lv60_med=q("lv60", .5), lv20_med=q("lv20", .5), to20_med=q("to20", .5))


pop = {}
for m, x in [("합계", T)] + list(T.groupby("m")):
    pop[m] = {"전 종목": desc(x), "이름표 문 통과(50/45)": desc(x[x.label_door]), "이름표 문 밖": desc(x[~x.label_door]), "점수 문 통과(40~70)": desc(x[x.score_door]),
              "점수 문 밖": desc(x[~x.score_door]), "점수 문 아래(<40)": desc(x[x.os < 40]), "실제 lv_e 채점": desc(x[x.real_door])}
out["population"] = pop


def cut_table(Tx, doors, base="u2g"):
    res = {}
    B = Tx[Tx[base]]
    for m, x in [("합계", B)] + list(B.groupby("m")):
        r = {"n": len(x), "기준(전체)": {k: float((~x[k]).mean()) for k in doors}}
        for c in ("lv60", "lv20", "to20"):
            for p in (.10, .20):
                q = x[c].groupby(x.m).rank(pct=True, ascending=True) <= p
                r[f"{c} 하위{int(p*100)}%"] = dict(n=int(q.sum()), **{k: float((~x[k])[q].mean()) for k in doors})
        both = (x.lv60.groupby(x.m).rank(pct=True) <= .2) & (x.to20.groupby(x.m).rank(pct=True) <= .2)
        r["lv60·to20 둘 다 하위20%"] = dict(n=int(both.sum()), **{k: float((~x[k])[both].mean()) for k in doors})
        res[m] = r
    return res


out["cut_latest"] = cut_table(T, ["label_door", "score_door", "real_door"])

# ── 문별 평균 순위: 상위권 안의 이유(점수 미달 / 70 이상 / 점수는 되나 다른 문) ──
B = T[T.u2g].copy()
lo = (B.lv60.groupby(B.m).rank(pct=True) <= .2) & (B.to20.groupby(B.m).rank(pct=True) <= .2)
x = B[lo]
out["why_cut"] = dict(n=len(x), lt40=int((x.os < 40).sum()), ge70=int((x.os >= 70).sum()), in_score_not_real=int((x.score_door & ~x.real_door).sum()),
                      of_which_composite=int((x.score_door & ~x.real_door & (x.cs < 30)).sum()), real=int(x.real_door.sum()), os_med=float(x.os.median()), os_q90=float(x.os.quantile(.9)))

# ── 모든 run 에서의 비율(재현된 점수 아님 — 저장된 stage1 점수) ──
rows = []
for rid, x in S1[S1.run_id.isin(P.didx)].groupby("run_id"):
    x = x.drop_duplicates("ticker").set_index("ticker"); x["m"] = x.market.str.upper()
    for k in ("lv60", "lv20", "to20", "rv21", "flat63", "jump21"):
        x[k] = F[k].loc[rid].reindex(x.index)
    b = x[(x.amt >= L.LIQ) & ~HALT.loc[rid].reindex(x.index).fillna(True).astype(bool) & (x.rv21 >= .003) & (x.flat63 <= .5) & (x.jump21 <= .3)]
    if len(x) < 1500:
        continue
    out_ = ~door(b.os); lab = ~(b.os >= np.where(b.m == "KOSPI", 50, 45)); rk = lambda c: b[c].groupby(b.m).rank(pct=True)
    A = (rk("lv60") <= .2) & (rk("to20") <= .2)
    rows.append(dict(run=rid, n=len(b), base=out_.mean(), lv60=out_[rk("lv60") <= .2].mean(), lv20=out_[rk("lv20") <= .2].mean(), to20=out_[rk("to20") <= .2].mean(), both=out_[A].mean(),
                     base_lab=lab.mean(), lv60_lab=lab[rk("lv60") <= .2].mean(), lv20_lab=lab[rk("lv20") <= .2].mean(), to20_lab=lab[rk("to20") <= .2].mean(), both_lab=lab[A].mean()))
R = pd.DataFrame(rows)
out["cut_all_runs"] = dict(runs=len(R), first=R.run.min(), last=R.run.max(), **{c: dict(med=float(R[c].median()), lo=float(R[c].quantile(.1)), hi=float(R[c].quantile(.9))) for c in R.columns[2:]},
                           share_lv60_above_base=float((R.lv60 > R.base).mean()), share_to20_above_base=float((R.to20 > R.base).mean()), share_both_above_base=float((R.both > R.base).mean()),
                           paired={k: dict(mean=float((R[k] - R[b]).mean()), med=float((R[k] - R[b]).median()), above=float((R[k] > R[b]).mean())) for b, ks in (("base", ("lv60", "lv20", "to20", "both")), ("base_lab", ("lv60_lab", "lv20_lab", "to20_lab", "both_lab"))) for k in ks},
                           by_month={m: {k: float(g[k].median()) for k in ("base", "lv60", "base_lab", "lv60_lab")} | {"n": len(g)} for m, g in R.groupby(R.run.str[:6])})

# ── 대표 10종목: 안 A(ROE 포함) 순위에서 문 밖인 시장별 상위 5 ──
v = pd.read_sql("SELECT ticker,bps,eps FROM valuation_daily WHERE date=?", L.ro(L.DATA / "ohlcv.db"), params=(d,)).set_index("ticker")
roe = (v.eps / v.bps.where(v.bps > 0) * 100)
sa = L.score_a(F, d, B.index, mkt, roe); B["A"] = sa; B["A_rank"] = B.groupby("m").A.rank(ascending=False, method="min"); B["roe"] = roe.reindex(B.index)
ex = B[~B.real_door].sort_values(["m", "A_rank"]).groupby("m").head(5)
out["examples"] = [dict(시장=r.m, 코드=t, 종목=r["name"], 업종=sec.get(t, "?"), A순위=int(r.A_rank), 과매도=r.os, lv60_pct=r.lv60 * 100, lv20_pct=r.lv20 * 100, to20_pct=r.to20 * 100, 시총억=r.mcap, 거래대금억=r.amt, ROE=r.roe) for t, r in ex.iterrows()]
topA = L.top(sa, mkt, 10); top50 = L.top(sa, mkt, 50)
out["A_latest"] = dict(top20_outside=float(np.mean([t not in lve for t in topA])), top100_outside=float(np.mean([t not in lve for t in top50])), roe_cov=float(B.roe.notna().mean()),
                       n_by_mkt=B.groupby("m").size().to_dict())
L.dump(out, "out_s1.json")
R.to_csv(L.HERE / "out_s1_runs.csv", index=False, encoding="utf-8")
print({k: out[k] for k in ( "halted_in_U1", "why_cut", "cut_all_runs", "A_latest")})
