# -*- coding: utf-8 -*-
"""REPORT.md 의 표를 산출 CSV 에서 뽑는다(손으로 옮기지 않으려고). 사용: python -X utf8 -B report_tables.py → out/tables.md"""
import pandas as pd
from pathlib import Path
O = Path(__file__).resolve().parent / "out"; rd = lambda n: pd.read_csv(O / n, encoding="utf-8-sig"); f = lambda x: f"{x:+.2f}".replace("-", "−"); ci = lambda a, b: f"[{f(a)}, {f(b)}]"; p1 = lambda x: f"{x:+.1f}".replace("-", "−"); L = []
def tab(h, rows): L.append("| " + " | ".join(h) + " |"); L.append("|" + "---|" * len(h)); L.extend("| " + " | ".join(map(str, r)) + " |" for r in rows); L.append("")
F = rd("s1_false_rate.csv"); n1 = F[F.가짜 == "N1"].pivot(index="방법", columns="구간", values="헛잡음") * 100; n2 = F[F.가짜 == "N2"].pivot(index="방법", columns="구간", values="헛잡음") * 100; n3 = F[F.가짜 == "N3"].pivot(index="방법", columns="구간", values="헛잡음") * 100
L.append("T1"); tab(["방법", "전체", "앞반", "뒷반", "새 기간", "5억+", "N3 최악"], [[m] + [f"{n1.loc[m, c]:.1f}" for c in ("전체", "앞반", "뒷반", "새 기간", "5억+")] + [f"{n3.loc[m].max():.1f}"] for m in ["월 블록(기준)", "분기 블록", "연도 블록", "Newey-West 20", "비겹침 40일", "연도 묶음 t", "Newey-West 20 fixed-b", "Newey-West 40 fixed-b"]])
R = rd("s1_p29_recalc.csv"); L.append("T2"); rows = []
for s in ("전체", "앞반", "뒷반", "새 기간", "5억+", "5억+ 새 기간"):
    x = R[R.구간 == s].set_index("방법"); y = x.iloc[0]; rows.append([s, f(y.평균)] + [ci(x.loc[m, "하단"], x.loc[m, "상단"]) for m in ("월 블록(기준)", "연도 묶음 t", "Newey-West 20 fixed-b", "Newey-West 40 fixed-b", "가짜 임계값(NW20)")] + [f"{int(y.비겹침_유의한시작점)}/8", f"{y.p_가짜N1:.4f}"])
tab(["구간", "평균", "월 블록(옛 방법)", "**연도 묶음 t(고른 방법)**", "NW20 보정", "NW40 보정", "가짜 임계값", "비겹침 유의", "가짜 p"], rows)
B = rd("s2_baskets_162.csv"); A = rd("s2_account_sim.csv")
def row(k, r, n, h, m):
    b = B[(B.바닥억 == k) & (B.시장 == m) & (B.순위 == r) & (B.N == n) & (B.보유 == h)].iloc[0]; g = lambda c, z=r, q=n: A[(A.바닥억 == k) & (A.시장 == m) & (A.순위 == z) & (A.N == q) & (A.보유 == h) & (abs(A.비용 - c) < 1e-6)].iloc[0]; a, c, d = g(.35), g(.5), g(.5, "같은 바닥 전체", 0)
    pv = "—" if pd.isna(b.p_가짜) else f"{b.p_가짜:.3f}"; return [f(b.초과), ci(b["연도 묶음 t_하단"], b["연도 묶음 t_상단"]), pv, f(b.비용50), f(b.코스피), p1(a.연수익_중앙), f"{p1(c.연수익_중앙)} ({p1(c.연수익_최저)}~{p1(c.연수익_최고)})", p1(d.연수익_중앙), f"{p1(c.낙폭_중앙)} / {p1(c.낙폭_최악)}", f"{c.회전율*100:.0f}%"]
H = ["초과(%p)", "연도 묶음 t 95%", "가짜 p", "바구니 순수익", "같은 날 코스피", "계좌 연수익 0.35%", "계좌 연수익 0.50%(최저~최고)", "같은 바닥 전체", "최대낙폭 중앙/최악", "연 회전율"]
L.append("T3"); tab(["순위", "N", "보유"] + H, [[r, n, h] + row(5, r, n, h, "전체") for r in ("sue", "sue+저변동") for n in (10, 20, 30) for h in (20, 40, 60)])
L.append("T4"); tab(["순위", "거래대금", "시장"] + H, [[r, f"{k}억+", m] + row(k, r, 20, 40, m) for r in ("sue", "sue+저변동") for k in (5, 10, 30) for m in ("전체", "코스피", "코스닥")])
Q = rd("s2_liquidity_bands.csv"); L.append("T5"); tab(["거래대금", "하루 좋아짐 종목", "초과(%p)", "연도 묶음 t 95%", "중앙값끼리"], [[q.구간, f"{q.좋아짐종목:.0f}", f(q.평균), ci(q._asdict().get("연도 묶음 t_하단", Q.loc[q.Index, "연도 묶음 t_하단"]), Q.loc[q.Index, "연도 묶음 t_상단"]), f(q.중앙값차)] for q in Q.itertuples()])
Z = rd("s3_combos.csv"); L.append("T6"); tab(["비교", "평균(%p)", "연도 묶음 t 95%", "앞반", "뒷반", "가짜 평균", "가짜 p"], [[z.항목, f(z.평균), ci(Z.loc[z.Index, "연도 묶음 t_하단"], Z.loc[z.Index, "연도 묶음 t_상단"]), f(z.앞반), f(z.뒷반), "—" if pd.isna(z.가짜평균) else f(z.가짜평균), "—" if pd.isna(z.p_가짜) else f"{z.p_가짜:.3f}"] for z in Z.itertuples()])
P = rd("s4_periods.csv"); L.append("T7"); rows = []
for s in P.계열.unique(): x = P[P.계열 == s].set_index("구간"); rows.append([s] + [f"{f(x.loc[q, '평균'])} {ci(x.loc[q, '연도 묶음 t_하단'], x.loc[q, '연도 묶음 t_상단'])}" for q in ("전체", "앞반", "뒷반", "새 기간")])
tab(["계열", "전체", "앞반 2016~20", "뒷반 2021~26", "새 기간 ~2023-08"], rows); Y = rd("s4_years.csv"); ys = [str(y) for y in range(2016, 2027)]; L.append("T8"); tab(["계열"] + [y[2:] for y in ys] + ["양인 해", "한 해 뺀 최저"], [[r["계열"]] + [f(r[y]) for y in ys] + [r["양인해"], f"{f(r['한해뺀_최저'])}({int(r['최저일때_뺀해'])})"] for _, r in Y.iterrows()])
W = pd.read_csv(O / "s4_account_years.csv", encoding="utf-8-sig", index_col=0); L.append("T9"); tab(["계좌(비용 0.50%)"] + [str(y)[2:] for y in W.index], [[c] + [p1(v) for v in W[c]] for c in ("대표 중앙", "같은 바닥 전체 중앙", "코스피", "코스닥")])
(O / "tables.md").write_text("\n".join(L), encoding="utf-8"); print("\n".join(L))
