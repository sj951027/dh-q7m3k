# -*- coding: utf-8 -*-
"""A. 저장된 행 전수(20260523~최신 run) — 영업외손익이 영업이익 자리에 든 행·종목, 12/24 뒤 늘어난 만큼, 최근 run 별 종목, 저장된 계정 id 전부와 이름 꼴. 수익은 읽지 않는다."""
import pandas as pd
from i8_common import *

h = history(); q = lambda s: pd.read_sql(s, h)
s = q("SELECT run_id, market, ticker, name, annual_op_account_id a, annual_op_account_nm an, ocf_account_id o, ocf_account_nm onm, q_op_account_id q, q_op_account_nm qn, q_period, q_source_api api FROM stage3_final")
A, Q = s.a.eq(NON), s.q.eq(NON); s["E"] = E = A | Q
v = q("SELECT run_id, ticker, market, model_id FROM v3_scores WHERE model_id IN ('v30','v32a')").merge(s[["run_id", "ticker", "market", "E"]], on=["run_id", "ticker", "market"], how="left")
rows = []
for lab, f in (("~20261224", lambda r: r <= "20261224"), ("20261225~", lambda r: r > "20261224"), ("전체", lambda r: r > "")):
    k, kv = f(s.run_id), f(v.run_id)
    d = dict(범위=lab, run=s[k].run_id.nunique(), 전체행=int(k.sum()))
    for n, m in (("연간", A), ("분기", Q), ("하나라도", E), ("둘다", A & Q)): d[n + "_행"], d[n + "_종목"] = int((k & m).sum()), s[k & m].ticker.nunique()
    for md in ("v30", "v32a"):
        g = v[kv & v.model_id.eq(md)]; d[md + "_점수행"], d[md + "_오독행"], d[md + "_오독종목"] = len(g), int(g.E.eq(True).sum()), g[g.E.eq(True)].ticker.nunique()
    rows.append(d)
T = pd.DataFrame(rows).set_index("범위"); T.to_csv(OUT / "a_totals.csv", encoding="utf-8-sig"); print(T.T.to_string())
print("비율(하나라도):", f"{E.mean():.2%}", "· run 마다 최소/최대", s.groupby("run_id").E.mean().agg(["min", "max"]).round(4).to_dict(), "· 오독이 없는 run", int((s.groupby("run_id").E.sum() == 0).sum()))
print("12/24 까지 한 번도 안 걸렸다가 그 뒤 새로 걸린 종목:", sorted(set(s[E & (s.run_id > "20261224")].ticker) - set(s[E & (s.run_id <= "20261224")].ticker)) or "없음")
print("영업외손익 말고 v3_scores 에 stage3 짝이 없는 행:", v[v.E.isna()].groupby(["model_id", "run_id"]).size().to_dict())
print("오독 분기 행의 보고서·API:", s[Q].groupby(["q_period", "api"]).size().to_dict())

out = []
for r in RUNS4:
    l = s[s.run_id.eq(r)]; x = l[l.E]
    print(f"\nrun {r}: {len(l)}행 · 오독 {len(x)} (연간 {int(A[l.index].sum())} · 분기 {int(Q[l.index].sum())}) · {x.market.value_counts().to_dict()}")
    print("  ", " · ".join(f"{n}({t})" for t, n in sorted(zip(x.ticker, x["name"]))))
    out.append(x.assign(연간=A[x.index], 분기=Q[x.index])[["run_id", "market", "ticker", "name", "연간", "분기"]])
pd.concat(out).to_csv(OUT / "a_recent_runs.csv", index=False, encoding="utf-8-sig")

ids = []
for kind, i, n in (("연간 영업이익", "a", "an"), ("분기 영업이익", "q", "qn"), ("영업현금흐름", "o", "onm")):
    for k, g in s.groupby(s[i].fillna("(id 없음)")): ids.append(dict(칸=kind, 계정id=k, 행=len(g), 이름없는행=int(g[n].isna().sum()), 종목=g.ticker.nunique(), 이름들=" / ".join(g[n].dropna().value_counts().index)))
d = pd.DataFrame(ids).sort_values(["칸", "행"], ascending=[True, False]); d.to_csv(OUT / "a_account_ids.csv", index=False, encoding="utf-8-sig")
print("\n저장된 계정 id 전부(이름은 앞 70자):"); print(d.assign(이름들=d.이름들.str[:70]).to_string(index=False))
print("\n이름 꼴이 이상한 행(영업외손익 id 는 뺌):")
for lab, i, n, good, bad in (("연간", "a", "an", "영업(?:이익|손실|손익|순손익)", "영업외|계속|중단|법인세|귀속|이익률|총이익|전이익"), ("분기", "q", "qn", "영업(?:이익|손실|손익|순손익)", "영업외|계속|중단|법인세|귀속|이익률|총이익|전이익"),
                             ("현금흐름", "o", "onm", "영업활동|영업에서|영업으로", "투자|재무활동|자산.?부채|이자|법인세|운전자본|조정|계속|중단|창출된")):
    x = s[s[i].ne(NON) & s[n].notna()]; nm = x[n].str.replace(r"\s", "", regex=True); w = x[~nm.str.contains(good) | nm.str.contains(bad)]
    print(f"  {lab}: {len(w)}행 · {w.ticker.nunique()}종목", w.groupby([i, n]).size().to_dict())
x = s[s.o.notna() & s.o.ne("ifrs-full_CashFlowsFromUsedInOperatingActivities")]; print("현금흐름 id 가 표준과 다른 종목:", x.groupby(["ticker", "name", "o", "onm"]).size().to_dict())
odd = {v0 for c in ("a", "q", "o") for v0 in s[c].dropna().unique() if v0 != v0.strip()}; print("앞뒤 공백이 있는 id:", odd or "없음")
print("이름으로 집힌 행(id 가 EXACT 도 NON 도 아님):", s[s.a.notna() & ~s.a.isin([NON, *EXACT])].groupby(["ticker", "name", "an"]).size().to_dict(), s[s.qn.notna() & ~s.q.isin([NON, *EXACT])].assign(q=lambda z: z.q.fillna("(id 없음)")).groupby(["api", "q", "qn"]).size().to_dict())
