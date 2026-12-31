# -*- coding: utf-8 -*-
"""dna.py 점검 — 꾸민 자료와 반복문 대조. 진짜 자료의 재료-사건 관계는 찍지 않는다.
  1 경로(최고·최저·끝 수익)가 반복문과 같다(폐지 종목 포함)   2 재료는 D−1 뒤 자료를 잘라도 같다(미래 참조 없음)
  3 실적은 공개일 전에 안 보인다   4 기대 배수: 전부 깃발이면 정확히 1   5 뒤섞은 이름표 배수의 평균 ≈ 1   6 심은 효과를 찾는다"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dna

rng = np.random.default_rng(1); n, m = 800, 360
r = rng.normal(.0008, .035, (n, m)).clip(-.29, .29); C = 5000 * np.exp(np.cumsum(np.log1p(r), 0)); C = C.clip(1200, None)
V = rng.lognormal(12, .6, (n, m)); V[rng.random((n, m)) < .002] = 0
dl = np.zeros(m, bool); dl[:20] = True; C[700:, :10] = np.nan; V[700:, :10] = 0
D = dict(dates=np.array([d.strftime("%Y%m%d") for d in pd.bdate_range("2020-01-01", periods=n)]), tick=np.array([f"{i:06d}" for i in range(m)]), C=C, V=V, Hi=C * 1.01, Lo=C * .99, dl=dl, name=np.array([""] * m))
E = pd.DataFrame([dict(ticker=f"{i:06d}", year=2020 + k // 4, reprt_ord=k % 4 + 1, q_op=rng.normal(), q_op_prev=rng.normal(), equity=rng.lognormal(20, 1), avail_dt=D["dates"][60 + 62 * k + i % 7]) for i in range(m) for k in range(11)])
F = dna.features(D, E); P = dna.paths(D)

# 1
bad = 0
for _ in range(400):
    d, j = rng.integers(0, n - dna.H), rng.integers(0, m); c = pd.Series(C[:, j]); c = c.ffill() if dl[j] else c
    if not np.isfinite(P["r"][d, j]): continue
    w = c.values[d + 1:d + 1 + dna.H] / C[d, j] - 1
    bad += not (np.isclose(P["mfe"][d, j], w.max()) and np.isclose(P["mae"][d, j], w.min()) and np.isclose(P["r"][d, j], w[-1] - dna.COST))
assert bad == 0; assert np.isfinite(P["r"][650, 0]); print("1 경로 OK")
# 2
for cut in (400, 555, 690):
    D2 = {k: (v[:cut + 1] if k in ("C", "V", "Hi", "Lo", "dates") else v) for k, v in D.items()}; F2 = dna.features(D2, E[E.avail_dt <= D["dates"][cut]])
    for k in F: assert np.allclose(np.asarray(F[k][cut], float), np.asarray(F2[k][cut], float), equal_nan=True), (k, cut)
print("2 자르기 OK")
# 3
one = E[(E.ticker == "000030")].iloc[:1]; f1 = dna.fin(D, one); i = int(np.searchsorted(D["dates"], one.avail_dt.iloc[0])); assert f1["st"][i - 1, 30] == 0 and f1["st"][i, 30] > 0 and f1["st"][i + 90, 30] == 0; print("3 공개일 OK")
# 4~6: 기간을 꾸민 자료에 맞춰 연다
dna.EXP_END = "20991231"; dna.tenyr.MIN_OK = 50
G = dna.grid(D, F, P, "E"); av = G["U"]; e = dna.expect(G["up"], av); assert np.isclose((e * av).sum(), G["up"].sum()); e = dna.expect(G["up"], av, G["vq"]); assert np.isclose(e.sum(), G["up"].sum()); print("4 기대 합 OK · 급등 칸", int(G["up"].sum()))
pl = dna.perm_lifts(G, ["nh↑", "turn"], 300); print("5 뒤섞은 배수 평균", pl.mean(0).round(3)); assert abs(pl.mean() - 1) < .05
G["st"] = np.where(G["up"] & (rng.random(G["U"].shape) < .5), 1, np.where(G["U"], 3, 0)); x = dna.measure(G, "turn"); p = dna.perm_lifts(G, ["turn"], 300); print("6 심은 효과 배수", round(x["배수"], 2), "뒤섞기 최대", p.max().round(2)); assert x["배수"] > p.max()
print("전부 통과")
