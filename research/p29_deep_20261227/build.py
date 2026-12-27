# -*- coding: utf-8 -*-
"""자료판 한 번 만들기 → <cache>/panel.npz. 격자 날(G) × 종목(J): 자격 · 60일 변동성 백분위 · 거래대금 · sue · 앞으로 20/40/60일 수익 · 대리 점수들.
사용: python -X utf8 -B build.py <cache>   (수익 요약은 찍지 않는다)"""
import sys, time
from core import *

t0 = time.time(); cache = sys.argv[1]; M = load_raw(cache); N, J = M.C.shape; C = pd.DataFrame(M.C); V = pd.DataFrame(M.Vraw); Hi = pd.DataFrame(M.high); Lo = pd.DataFrame(M.low); Op = pd.DataFrame(M.open)
I = np.array([i for i in range(START, N - 2, STEP) if M.date[i] >= A0]); G = len(I); ret = C.pct_change(fill_method=None)
vol60 = ret.rolling(60, min_periods=40).std().values[I]; vol21 = ret.rolling(21, min_periods=8).std().values[I]; amt = M.AMT[I]; r20 = M.R20[I]; r120 = (C / C.shift(120) - 1).values[I]
elig = (M.V[I] > 0) & (M.C[I] >= 1000) & ~np.isnan(r20) & ~np.isnan(vol60); vp = np.vstack([pct(vol60[g], elig[g]) for g in range(G)])

# 앞으로의 수익(비용 전) — i+1 에 못 사면 0(현금)
L, bad, _ = growth(M); cb = np.cumsum(bad, 0); fwd = {}; notbuy = np.zeros((G, J), bool); cnt = {}
nxt = np.full((N + 1, J), N); live = (M.V > 0) & ~np.isnan(M.C)
for i in range(N - 1, -1, -1): nxt[i] = np.where(live[i], i, nxt[i + 1])
with np.errstate(invalid="ignore"): lock = (M.high == M.low) & (M.V > 0) & (M.C / C.ffill().shift(1).values - 1 >= .29)
for h in HS:
    F = np.full((G, J), np.nan, np.float32); nb = nh = nr = 0
    for g, i in enumerate(I):
        e, x = i + 1, i + 1 + h
        if x >= N: continue
        buy = (M.V[e] > 0) & ~np.isnan(M.C[e]) & ~lock[e]; notbuy[g] = ~buy; halt = (M.V[x] == 0) & ~np.isnan(M.C[x]); to = np.where(halt, nxt[x], x); dead = halt & (to >= N); to = np.minimum(to, N - 1)
        f = np.exp(L[to, np.arange(J)] - L[e]) - 1; f[dead] = -.9; f[~buy] = 0; F[g] = f; s = elig[g] & (vp[g] <= .3); nb += int((cb[to, np.arange(J)] - cb[e])[s].sum()); nh += int((halt & s).sum()); nr += int(s.sum())
    fwd[h] = F; cnt[h] = (nr, nh, nb)
print("안정 30% 칸에서 (전체, 만기일 정지, 깨진 상승 0 처리):", cnt)
ks = M.ks; kq = M.kq; ix = {f"k{h}": np.array([ks[i + 1 + h] / ks[i + 1] - 1 if i + 1 + h < N else np.nan for i in I]) for h in HS}

# 실적: sue·나이(p29 그대로) + 최근 네 분기 합·전년 합·자본총계(접수일에 알 수 있는 것만)
E = p29.new_table(M)[0]; S, A = p29.spread(M, E)
Q = common.earnings(M).sort_values(["j", "year", "reprt_ord"]).copy(); Q["q"] = Q.year * 4 + Q.reprt_ord; g4 = Q.groupby("j")
okq = (Q.q - g4.q.shift(3)) == 3; Q["ttm"] = (Q.q_op + g4.q_op.shift(1) + g4.q_op.shift(2) + g4.q_op.shift(3)).where(okq); Q["ttmp"] = (Q.q_op_prev + g4.q_op_prev.shift(1) + g4.q_op_prev.shift(2) + g4.q_op_prev.shift(3)).where(okq)
Q["kn4"] = pd.concat([Q.pos, g4.pos.shift(1), g4.pos.shift(2), g4.pos.shift(3)], axis=1).max(axis=1); Q["qy"] = np.where(Q.q_op_prev != 0, (Q.q_op - Q.q_op_prev) / Q.q_op_prev.abs() * 100, np.nan)
fin = {k: np.full((G, J), np.nan, np.float64) for k in ("ttm", "ttmp", "equity", "qy")}
for j, w in Q.groupby("j"):
    p = np.where(np.isnan(w.ttm.values), w.pos.values, w.kn4.values); o = np.argsort(p, kind="stable"); best = -1
    for a in o:                                                                            # 공개된 것 중 가장 늦은 분기 · 250거래일까지만
        if w.q.values[a] < best: continue
        best = w.q.values[a]; s = np.searchsorted(I, p[a]); b = np.searchsorted(I, p[a] + 250);
        for k in fin: fin[k][s:, j] = np.nan; fin[k][s:b, j] = w[k].values[a]
eq = np.where(fin["equity"] > 0, fin["equity"], np.nan); roe = fin["ttm"] / eq; turn = amt * 1e8 / eq

# 운영 과매도 점수(screener_fdr_v2_6.calculate_oversold_score) — 가격만
d = C.diff(); gain = d.where(d > 0, 0).rolling(14).mean(); loss = (-d.where(d < 0, 0)).rolling(14).mean(); rsi = (100 - 100 / (1 + gain / loss.replace(0, np.nan))).round(1)
mid = C.rolling(20).mean(); sd = C.rolling(20).std(); rng_ = 4 * sd; bb = ((C - (mid - 2 * sd)) / rng_ * 100).where(rng_ > 0, 50).round(1); hi52 = Hi.rolling(252, min_periods=50).max(); dd = ((C - hi52) / hi52 * 100).round(1)
r1m = ((C / C.shift(21) - 1) * 100).round(1); r1w = ((C / C.shift(5) - 1) * 100).round(1); vma = V.rolling(20).mean(); va = (V / vma.where(vma > 0)).round(2); lo14 = Lo.rolling(14).min(); hi14 = Hi.rolling(14).max(); st = (100 * (C - lo14) / (hi14 - lo14).replace(0, np.nan)).round(1)
z = lambda x: x.fillna(0).values
osc = np.round(z(((50 - rsi) * 1.5).clip(0, 30)) + z(((50 - bb) * .4).clip(0, 20)) + z((dd.abs() * .4).clip(0, 20)) + z((r1m.abs() * .5).clip(upper=15).where(r1m < 0)) + z(((va - 1) * 5).clip(0, 10)) + z(((30 - st) * .25).clip(0, 5)), 1)[I]
sma5 = C.rolling(5).mean(); low5 = Lo.rolling(5).min(); knife = ((C <= low5 * 1.01) & (sma5 < mid) & ((C > Op).rolling(5).sum() == 0)).values[I]
v5p = V.shift(1).rolling(5).mean(); rev = np.clip(((C >= sma5) * 4 + (C >= Lo.shift(5).rolling(5).min() * 1.03) * 4 + ((C > Op) & (V > v5p * 1.2) & (v5p > 0)) * 4 + (r1w.fillna(0) > r1m.fillna(0) / 4) * 3).values, 0, 15)[I]
ay = fin["ttm"] - fin["ttmp"]; qy = fin["qy"]; qual = (qy > 10) * 5 + ((qy > 0) & (qy <= 10)) * 2 + (ay > 0) * 3; ayp = np.where(fin["ttmp"] != 0, ay / np.abs(fin["ttmp"]) * 100, np.nan)
turnp = np.select([(ayp < -5) & (qy > 10), (ayp > 5) & (qy > 0), (ayp > 20) & (qy < -10), (ayp < 0) & (qy < 0)], [12, 6, -15, -10], 0) + (qy > 20) * 5     # stage3 classify_pattern × EARN_TURN(연간 자리는 최근 네 분기)
v30s = qual + np.clip(turnp, -15, 20) + rev + np.clip(osc * .25, 0, 20); kospi = M.kospi
np.savez(Path(cache) / "panel.npz", I=I, d=M.date[I], elig=elig, vp=vp.astype(np.float32), vol21=vol21, amt=amt, r20=r20, r120=r120, sue=S[I], age=A[I], f20=fwd[20], f40=fwd[40], f60=fwd[60], notbuy=notbuy, osc=osc, knife=knife, roe=roe, turn=turn, v30s=v30s, kospi=kospi, ks20=M.ks20[I], T=M.T, **ix)
np.savez(Path(cache) / "daily.npz", r=np.diff(L, axis=0, prepend=L[:1]).astype(np.float32), ks=ks, kq=kq, D=M.date, can=((M.V > 0) & ~np.isnan(M.C) & ~lock), I=I)
print(f"격자 {G}날 {M.date[I[0]]}~{M.date[I[-1]]} · 종목 {J} · 자격 하루 평균 {elig.sum(1).mean():.0f} · 과매도 40~70 {((osc >= 40) & (osc <= 70) & elig).sum(1).mean():.0f} · ROE 자리 채움 {np.isfinite(roe[elig]).mean():.0%} · {time.time()-t0:.0f}s")
