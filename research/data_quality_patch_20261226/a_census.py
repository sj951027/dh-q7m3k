# -*- coding: utf-8 -*-
"""A. 저장된 행 전수 — 연간/분기 영업이익 자리에 '영업외손익'이 들어간 행·종목·run 수, 저장된 계정 id 전부. (수익 안 봄)"""
import pandas as pd
from common08 import *

h = history(); q = lambda s: pd.read_sql(s, h)
s = q("SELECT run_id, market, ticker, name, annual_op_account_id a, annual_op_account_nm an, ocf_account_id o, ocf_account_nm onm, q_op_account_id q, q_op_account_nm qn FROM stage3_final")
A, Q = s.a.eq(NON), s.q.eq(NON); E = A | Q
print(f"stage3_final {len(s):,}행 · run {s.run_id.nunique()} ({s.run_id.min()}~{s.run_id.max()})")
for lab, m in (("연간", A), ("분기", Q), ("하나라도", E), ("둘 다", A & Q)):
    print(f"  {lab}: {m.sum():,}행 · {s[m].ticker.nunique()}종목 · run {s[m].run_id.nunique()} · {m.mean():.2%}")
bm = s.assign(월=s.run_id.str[:6], 연간=A, 분기=Q, 하나라도=E).groupby("월").agg(전체행=("ticker", "size"), 연간=("연간", "sum"), 분기=("분기", "sum"), 하나라도=("하나라도", "sum"))
bm["종목"] = s[E].groupby(s.run_id.str[:6]).ticker.nunique(); bm["비율%"] = (bm.하나라도 / bm.전체행 * 100).round(2)
bm.to_csv(OUT / "a_by_month.csv", encoding="utf-8-sig"); print(bm.to_string())
no = sorted(set(s.run_id) - set(s[E].run_id)); print("  오독 행이 없는 run:", no, [int((s.run_id == r).sum()) for r in no])
L = s.run_id.max(); l = s[s.run_id == L]
print(f"최신 run {L}: 전체 {len(l)} · 연간 {A[l.index].sum()} · 분기 {Q[l.index].sum()} · 하나라도 {E[l.index].sum()}행({l[E[l.index]].ticker.nunique()}종목) · 시장별 {l[E[l.index]].market.value_counts().to_dict()}")
rows = []
for kind, i, n in (("연간 영업이익", "a", "an"), ("분기 영업이익", "q", "qn"), ("영업현금흐름", "o", "onm")):
    for k, g in s.groupby(s[i].fillna("(없음)")):
        rows.append(dict(칸=kind, 계정id=k, 행=len(g), 종목=g.ticker.nunique(), 이름들=" / ".join(g[n].dropna().value_counts().index[:15])))
d = pd.DataFrame(rows).sort_values(["칸", "행"], ascending=[True, False]); d.to_csv(OUT / "a_account_ids.csv", index=False, encoding="utf-8-sig")
print(d.assign(이름들=d.이름들.str[:90]).to_string(index=False))
for i, n in (("a", "an"), ("q", "qn")):
    x = s[s[i].ne(NON) & s[n].notna()]; nm = x[n].str.replace(" ", "")
    bad = ~nm.str.contains("영업(?:이익|손실|손익|순손익)") | nm.str.contains("영업외|계속|중단|법인세|귀속")
    print(f"  {'연간' if i == 'a' else '분기'}: 영업외손익이 아닌데 이름이 영업이익 꼴이 아닌 행 {int(bad.sum())}", x[bad][n].value_counts().to_dict())
v = q("SELECT run_id, ticker, market, model_id FROM v3_scores WHERE model_id IN ('v30','v32a')")
m = v.merge(s.assign(E=E, A=A, Q=Q)[["run_id", "ticker", "market", "E"]], on=["run_id", "ticker", "market"], how="left")
for k, g in m.groupby("model_id"): print(f"v3_scores {k}: {int(g.E.eq(True).sum()):,}/{len(g):,}행 · {g[g.E.eq(True)].ticker.nunique()}종목 · stage3 짝 없음 {g.E.isna().sum()}")
t = s[E].groupby("ticker").agg(name=("name", "last"), 행=("run_id", "size"), 첫=("run_id", "min"), 끝=("run_id", "max")); t["연간"] = A[E].groupby(s[E].ticker).sum(); t["분기"] = Q[E].groupby(s[E].ticker).sum()
t.sort_values("행", ascending=False).to_csv(OUT / "a_tickers.csv", encoding="utf-8-sig")
