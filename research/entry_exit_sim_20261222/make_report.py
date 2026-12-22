# -*- coding: utf-8 -*-
"""out/*.csv → research/RESEARCH_entry_exit_sim_20261222.md (표는 산출물에서 그대로 옮긴다 — 손으로 옮겨 적지 않는다).
실행: python -X utf8 research/entry_exit_sim_20261222/make_report.py"""
import json
from pathlib import Path
import pandas as pd

HERE = Path(__file__).resolve().parent; OUT = HERE / "out"
NE = {"EB": "익일 종가(기준)", "E0": "당일 종가(참고)", "E1": "익일 시가", "E2": "시가 −1% 지정가", "E3": "+2.5% 추격 방지"}
NX = {"X10": "10일", "X20": "20일", "X40": "40일", "X60": "60일", "XS7": "손절 −7%", "XS10": "손절 −10%", "XT5": "+5% 절반 + 추적 −5%", "XT7": "+5% 절반 + 추적 −7%"}
A = pd.read_csv(OUT / "account_300.csv"); B = pd.read_csv(OUT / "account_600.csv"); S = pd.read_csv(OUT / "account_600_slots10.csv")
T = pd.read_csv(OUT / "trade_level.csv"); J = pd.read_csv(OUT / "judge.csv"); C = pd.read_csv(OUT / "account_300_random_pool.csv")
C50 = pd.read_csv(OUT / "account_300_cost50.csv"); C100 = pd.read_csv(OUT / "account_300_cost100.csv")
M = json.load(open(OUT / "meta.json", encoding="utf-8"))


def f(x, d=1, sign=False):
    if x != x:
        return "—"
    return f"{x:+.{d}f}" if sign else f"{x:.{d}f}"


def nm(r):
    return f"{NE[r.진입]} × {NX[r.출구]}"


def ci(r, a="lo", b="hi"):
    return "—" if r[a] != r[a] else f"[{r[a]:+.1f}, {r[b]:+.1f}]"


L = []
base = A[(A.진입 == "EB") & (A.출구 == "X40")].iloc[0]
cand = A[A.진입 != "E0"].copy()
top = cand.sort_values("calmar", ascending=False).head(4)
top3 = [r for _, r in top.iterrows() if not (r.진입 == "EB" and r.출구 == "X40")][:3]

# ---- 표 1: 계좌 300만
L.append("| 진입 × 출구 | 연환산 % (씨앗 10~90%) | MDD % | 연환산÷MDD | 회전율(배/년) | 거래 수/년 | 거래 승률 % | 달 승률 % | 거래당 평균 % | 기준 대비 연환산 차 %p [95%] | 앞 · 뒤 |")
L.append("|---|---|---|---|---|---|---|---|---|---|---|")
for _, r in A.iterrows():
    star = " **(기준)**" if (r.진입 == "EB" and r.출구 == "X40") else ""
    L.append(f"| {nm(r)}{star} | {f(r.cagr,1,True)} ({f(r.cagr_p10,0,True)}~{f(r.cagr_p90,0,True)}) | {f(r.mdd,0)} | {f(r.calmar,2,True)} | {f(r.turn,1)} | {f(r.ntr,0)} | {f(r.win,0)} | {f(r.mwin,0)} | {f(r.avg_tr,2,True)} | {f(r['diff'],1,True)} {ci(r)} | {f(r.front,1,True)} · {f(r.back,1,True)} |")
t1 = "\n".join(L); L = []

# ---- 표 2: 600만 · 자리 10 · 비용 감도 · 무작위 대조
L.append("| 진입 × 출구 | 600만 연환산 · MDD | 600만 차 [95%] | 자리 10(600만) 연환산 · MDD | 자리 10 차 [95%] | 비용 0.50% 차 | 비용 1.00% 차 | 무작위 종목 연환산 · 차 [95%] |")
L.append("|---|---|---|---|---|---|---|---|")
for k, r in A.iterrows():
    b = B.iloc[k]; s = S.iloc[k]; c = C.iloc[k]; a5 = C50.iloc[k]; a1 = C100.iloc[k]
    L.append(f"| {nm(r)} | {f(b.cagr,1,True)} · {f(b.mdd,0)} | {f(b['diff'],1,True)} {ci(b)} | {f(s.cagr,1,True)} · {f(s.mdd,0)} | {f(s['diff'],1,True)} {ci(s)} | {f(a5['diff'],1,True)} | {f(a1['diff'],1,True)} | {f(c.cagr,1,True)} · {f(c['diff'],1,True)} {ci(c)} |")
t2 = "\n".join(L); L = []

# ---- 표 3: 거래 단위
L.append("| 진입 × 출구 | 체결률 % | 거래당 수익 % [95%] | 평균 보유일 | 거래 승률 % | 자리당 수익 %(미체결 = 0) | 기준 대비 %p [95%] | 앞 · 뒤 |")
L.append("|---|---|---|---|---|---|---|---|")
for _, r in T.iterrows():
    L.append(f"| {nm(r)} | {f(r.체결률,1)} | {f(r.거래당수익,2,True)} [{r.하한:+.2f}, {r.상한:+.2f}] | {f(r.평균보유일,1)} | {f(r.거래승률,0)} | {f(r.자리당수익_미체결0,2,True)} | {f(r.기준대비,2,True)} [{r.기준대비하한:+.2f}, {r.기준대비상한:+.2f}] | {f(r.앞,2,True)} · {f(r.뒤,2,True)} |")
t3 = "\n".join(L); L = []

# ---- 표 4: 조건
L.append("| 진입 × 출구 | 차 %p [95%] | c1 하단>0(300·600) | c2 최고선 넘음 | c3 앞·뒤 + | c4 연환산÷MDD > 기준 | c5 비용 0.5·1.0 에서도 + | 추천 |")
L.append("|---|---|---|---|---|---|---|---|")
o = lambda v: "○" if v else "✕"
for _, r in J[~J.참고열].iterrows():
    L.append(f"| {nm(r)} | {f(r['diff'],1,True)} {ci(r)} | {o(r.c1)} | {o(r.c2)} | {o(r.c3)} | {o(r.c4)} | {o(r.c5)} | {'추천' if r.추천 else '아님'} |")
t4 = "\n".join(L); L = []

L.append("| 순위 | 진입 × 출구 | 연환산 % | MDD % | 연환산÷MDD | 회전율 | 거래 승률 · 달 승률 % | 기준 대비 차 %p [95%] | 앞 · 뒤 | 비용 0.5% · 1.0% 에서 차 |")
L.append("|---|---|---|---|---|---|---|---|---|---|")
for n_, r in enumerate(top3, 1):
    j = J[(J.진입 == r.진입) & (J.출구 == r.출구)].iloc[0]
    L.append(f"| {n_} | {nm(r)} | {f(r.cagr,1,True)} | {f(r.mdd,0)} | {f(r.calmar,2,True)} | {f(r.turn,1)} | {f(r.win,0)} · {f(r.mwin,0)} | {f(r['diff'],1,True)} {ci(r)} | {f(r.front,1,True)} · {f(r.back,1,True)} | {f(j.diff_cost50,1,True)} · {f(j.diff_cost100,1,True)} |")
L.append(f"| (기준) | {nm(base)} | {f(base.cagr,1,True)} | {f(base.mdd,0)} | {f(base.calmar,2,True)} | {f(base.turn,1)} | {f(base.win,0)} · {f(base.mwin,0)} | — | — | — |")
t5 = "\n".join(L)

body = (HERE / "report_body.md").read_text(encoding="utf-8")
rep = M["재현확인"]
subs = {"{{T1}}": t1, "{{T2}}": t2, "{{T3}}": t3, "{{T4}}": t4, "{{T5}}": t5,
        "{{LINE300}}": f"{M['최고선_300']:+.1f}", "{{LINE600}}": f"{M['최고선_600']:+.1f}", "{{LINE10}}": f"{M['최고선_자리10']:+.1f}",
        "{{KS_CAGR}}": f"{M['코스피_연환산']:+.1f}", "{{KS_MDD}}": f"{M['코스피_MDD']:.0f}",
        "{{NDAYS}}": str(M["신호일_매일"]), "{{NGRID}}": str(M["격자_신호일"]), "{{NOS}}": f"{M['과매도_중앙']:.0f}",
        "{{P0}}": M["기간"][0], "{{P1}}": M["기간"][1], "{{NM}}": str(M["달수"]), "{{NQ}}": str(M["분기수"]),
        "{{K50}}": f"{rep['K50_시초가빼기종가']:+.3f} [{rep['K50_하한']:+.3f}, {rep['K50_상한']:+.3f}]",
        "{{H2040}}": f"{rep['h20빼기h40_거래당']:+.2f} [{rep['h20빼기h40_하한']:+.2f}, {rep['h20빼기h40_상한']:+.2f}]",
        "{{OS40}}": f"{rep['os40']:+.2f}", "{{OS20}}": f"{rep['os20']:+.2f}", "{{NPASS}}": str(M["추천수"]),
        "{{BASE_CAGR}}": f"{base.cagr:+.1f}", "{{BASE_MDD}}": f"{base.mdd:.0f}", "{{BASE_P10}}": f"{base.cagr_p10:+.0f}", "{{BASE_P90}}": f"{base.cagr_p90:+.0f}",
        "{{RND_BASE}}": f"{C[(C.진입=='EB')&(C.출구=='X40')].cagr.iloc[0]:+.1f}",
        "{{S10_BASE}}": f"{S[(S.진입=='EB')&(S.출구=='X40')].cagr.iloc[0]:+.1f}", "{{S10_MDD}}": f"{S[(S.진입=='EB')&(S.출구=='X40')].mdd.iloc[0]:.0f}"}
for k, v in subs.items():
    assert k in body, k
    body = body.replace(k, v)
assert "{{" not in body, body[body.index("{{"):][:40]
(HERE.parent / "RESEARCH_entry_exit_sim_20261222.md").write_text(body, encoding="utf-8")
print("ok", len(body))
