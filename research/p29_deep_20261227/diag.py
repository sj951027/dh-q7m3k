# -*- coding: utf-8 -*-
"""결과를 본 뒤 더한 점검(사후 — 기준·라벨에는 안 쓴다). 사용: python -X utf8 -B diag.py <cache>
대표 조합의 거래대금 구성 · 거래대금 구간을 맞춘 초과 · 쉬는 달 · 2024년까지 자른 계좌 · 실제로 다른 종목 수"""
import sys
from core import *

P = panel(sys.argv[1]); G, J = P.elig.shape; F = P.f40.astype(float); band = lambda a: np.digitize(a, [10, 30]); sh = []; mv = []; pos = []; mon = {}; raw = []; prev = None; ov = []
with np.errstate(invalid="ignore"): pool = P.elig & (P.vp <= .30) & (P.amt >= 5)
for g in range(G):
    c = np.flatnonzero(pool[g] & ~np.isnan(P.sue[g])); ok = len(c) >= 20; mon.setdefault(P.d[g][4:6], []).append(ok)
    if not ok: continue
    k = c[np.argsort(-P.sue[g, c], kind="stable")[:20]]; b = band(P.amt[g, k]); sh.append(np.bincount(b, minlength=3) / 20); raw.append(P.amt[g, k].min())
    if g >= 8 and prev is not None and g - 8 in prev: ov.append(np.isin(k, prev[g - 8]).mean())
    prev = {**(prev or {}), g: k}
    if np.isnan(F[g]).all(): continue
    q = np.flatnonzero(pool[g]); m = {u: F[g, q[band(P.amt[g, q]) == u]].mean() for u in range(3)}; mv.append(np.mean([F[g, j] - m[u] for j, u in zip(k, b)]) * 100); pos.append(g)
R = {}; R["대표 20종목의 거래대금 구성(5~10·10~30·30억+)"] = np.round(np.mean(sh, 0), 3).tolist(); I_ = intervals(mv, P.I[pos], P.d[pos])
R["거래대금 구간을 맞춘 대표 초과"] = dict(평균=round(float(np.mean(mv)), 3), **{m: [round(float(x), 2) for x in I_[m]] for m in ("분기 블록", "연도 묶음 t", "Newey-West 20")}); R["가장 한산한 종목의 거래대금(억) 중앙"] = round(float(np.median(raw)), 1); R["40거래일 뒤에도 남는 종목 비율"] = round(float(np.mean(ov)), 3)
R["살 종목이 있는 신호일 비율(달별)"] = {m: round(float(np.mean(v)), 2) for m, v in sorted(mon.items())}
z = pd.read_csv(OUT / "s2_prime_daily.csv", index_col=0); z.index = z.index.astype(str)
def st(x): n = np.r_[1, np.cumprod(1 + x.values)]; return [round(float((n[-1] ** (245 / (len(x) - 1)) - 1) * 100), 1), round(float((n / np.maximum.accumulate(n) - 1).min() * 100), 1)]
for nm, w in (("전체", z), ("2024년까지", z[z.index <= "20241231"]), ("2025년부터", z[z.index > "20241231"])):
    a = np.array([st(w[c]) for c in w if c.startswith("20|")]); b = np.array([st(w[c]) for c in w if c.startswith("0|")]); R[f"계좌 {nm} [연수익, 최대낙폭] 비용0.50"] = {"대표 중앙": np.median(a, 0).round(1).tolist(), "대표 최저~최고 연수익": [a[:, 0].min(), a[:, 0].max()], "같은 바닥 중앙": np.median(b, 0).round(1).tolist(), "코스피": st(w["코스피"]), "코스닥": st(w["코스닥"])}
R["대표가 같은 바닥을 이긴 시작점"] = f'{sum(st(z["20|%d" % s])[0] > st(z["0|%d" % s])[0] for s in range(8))}/8'
# 쉬는 동안(살 종목이 없어 10거래일 넘게 현금)의 몫 — 바닥도 같이 쉬게 하거나, 쉬는 자리를 바닥으로 채우거나(드나드는 비용 한 번 0.50%)
W = []; cg = lambda r: (np.prod(1 + r) ** (245 / (len(r) - 1)) - 1) * 100
for s in range(8):
    p, q, k = z[f"20|{s}"].values, z[f"0|{s}"].values, z["코스피"].values; run = np.zeros(len(p), bool); fee = np.zeros(len(p)); a = 0
    while a < len(p):
        b = a
        while b < len(p) and p[b] == 0: b += 1
        if b - a >= 10: run[a:b] = True; fee[a] = .005
        a = max(b, a + 1)
    W.append([cg(p), cg(q), cg(np.where(run, 0, q)), cg(np.where(run, (1 + q) * (1 - fee) - 1, p)), cg(k), run.mean() * 100])
W = np.array(W); R["쉬는 몫(비용0.50 연수익 · 시작점 8개)"] = {n: dict(중앙=round(float(np.median(W[:, c])), 2), 평균=round(float(W[:, c].mean()), 2), 최저=round(float(W[:, c].min()), 2), 최고=round(float(W[:, c].max()), 2)) for c, n in enumerate(("대표", "같은 바닥", "같은 바닥(대표가 쉴 때 같이 쉼)", "대표 + 쉴 때 바닥으로 채움", "코스피", "쉰 날 %"))}
cut = (z.index <= "20241231").sum(); Z4 = []
for s in range(8):
    p, q = z[f"20|{s}"].values[:cut], z[f"0|{s}"].values[:cut]; run = np.zeros(cut, bool); fee = np.zeros(cut); a = 0
    while a < cut:
        b = a
        while b < cut and p[b] == 0: b += 1
        if b - a >= 10: run[a:b] = True; fee[a] = .005
        a = max(b, a + 1)
    x = np.where(run, (1 + q) * (1 - fee) - 1, p); n = np.cumprod(1 + x); Z4.append([cg(x), (n / np.maximum.accumulate(np.r_[1, n])[1:] - 1).min() * 100])
R["2024년까지: 채운 대표 [연수익 중앙·최저·최고]"] = [round(float(x), 2) for x in (np.median(np.array(Z4)[:, 0]), np.min(np.array(Z4)[:, 0]), np.max(np.array(Z4)[:, 0]))]; R["2024년까지: 채운 대표가 코스피를 이긴 시작점"] = int((np.array(Z4)[:, 0] > cg(z["코스피"].values[:cut])).sum())
R["시작점 가운데 이긴 수"] = {"대표 > 같이 쉰 바닥": int((W[:, 0] > W[:, 2]).sum()), "채운 대표 > 바닥": int((W[:, 3] > W[:, 1]).sum()), "채운 대표 > 코스피": int((W[:, 3] > W[:, 4]).sum())}
import pickle
v, i, d = pickle.load(open(Path(sys.argv[1]) / "real.pkl", "rb"))["전체"]; g = (i - START) // STEP; e = np.full(g.max() - g.min() + 1, np.nan); e[g - g.min()] = v - v.mean(); R["원 P29 계열의 이어짐(1·4·8칸 상관)"] = [round(float(np.nanmean(e[l:] * e[:-l]) / np.nanmean(e * e)), 2) for l in (1, 4, 8)]
y = {}                                                                                  # 5억 미만 / 5억 이상의 해별 sue 효과(정의 나)
for g in range(G):
    if np.isnan(F[g]).all(): continue
    for nm, m in (("5억 미만", P.amt[g] < 5), ("5억+", P.amt[g] >= 5)):
        b = P.elig[g] & (P.vp[g] <= .3) & m; f = b & ~np.isnan(P.sue[g])
        if f.sum() < 20: continue
        t = f & (P.sue[g] >= np.quantile(P.sue[g][f], .7)); y.setdefault(nm, {}).setdefault(P.d[g][:4], []).append((F[g][t].mean() - F[g][b & ~t].mean()) * 100)
R["해별 sue 효과"] = {k: {a: round(float(np.mean(b)), 2) for a, b in w.items()} for k, w in y.items()}
c = pd.read_csv(OUT / "s3_combos.csv", encoding="utf-8-sig").dropna(subset=["가짜평균"]); R["결합에서 가짜 평균을 뺀 값"] = {r["항목"]: [round(r["평균"] - r["가짜평균"], 2), round(r["연도 묶음 t_하단"] - r["가짜평균"], 2), round(r["연도 묶음 t_상단"] - r["가짜평균"], 2)] for _, r in c.iterrows()}
json.dump(R, open(OUT / "s5_posthoc_diag.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1); print(json.dumps(R, ensure_ascii=False, indent=1))
