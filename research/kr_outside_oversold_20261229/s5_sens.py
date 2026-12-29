# -*- coding: utf-8 -*-
"""안 A 감도 — 결과를 본 뒤(검토 지적으로) 더한 것. s4 와 같은 바구니에서 ① 사는 날 거래 없는 칸 ② 보유 중 하루 32% 넘게 움직인 칸을 뺀다. 파는 날 ≤ 2026-09-11."""
import numpy as np
import pandas as pd
from scipy import stats

import lib_oo as L

nm = L.names(); P = L.load(L.RETURN_END); assert P.dates[-1] == L.RETURN_END
F = L.features(P); OS = L.oversold(P); U1, U2, U2g = L.universe(P, F, nm); mkt = pd.Series({t: L.norm_mkt(m) for t, m in P.market.items()}); M = np.array([mkt[t] == "KOSPI" for t in P.tick])
Cl = P["close"].values; Cf = P["close"].ffill().values; V = np.nan_to_num(P["volume"].values); J = P["close"].pct_change(fill_method=None).abs().values
rows = []; cnt = dict(cells=0, no_entry=0, jump=0, u1=0, u1_jump=0, u1_no_entry=0)
for i in range(252, P.N - 41, 5):
    d = P.dates[i]; uni = U2g.columns[U2g.loc[d]]; os_ = OS.loc[d].reindex(uni); inn = uni[((os_ >= 40) & (os_ < 70)).values]
    f = (Cf[i + 41] / np.where(Cl[i + 1] > 0, Cl[i + 1], np.nan) - 1) * 100; noent = V[i + 1] <= 0; jmp = np.nan_to_num(J[i + 2:i + 42]).max(0) > .32
    g = np.where(noent | jmp, np.nan, f); u = U1.loc[d].values; cnt["u1"] += int(u.sum()); cnt["u1_jump"] += int((u & jmp).sum()); cnt["u1_no_entry"] += int((u & noent).sum()); r = {}
    for k, idx in (("A", uni), ("In", inn)):
        t = L.top(L.score_a(F, d, idx, mkt), mkt); j = np.array([P.col[x] for x in t]); cnt["cells"] += len(j); cnt["no_entry"] += int(noent[j].sum()); cnt["jump"] += int(jmp[j].sum())
        r[k] = np.mean([np.nanmean(g[j[M[j] == z]]) for z in (True, False)]); r["x" + k] = np.mean([np.nanmean(g[j[M[j] == z]]) - np.nanmean(g[u & (M == z)]) for z in (True, False)]) - .5
    rows.append(dict(coh=(i - 252) // 40, delta=r["A"] - r["In"], xA=r["xA"], xIn=r["xIn"]))
R = pd.DataFrame(rows); out = dict(note="결과를 본 뒤 더한 감도", anchors=len(R), counts=cnt)
for k in ("delta", "xA", "xIn"):
    g = R.groupby("coh")[k].mean(); q = stats.t.ppf(.975, len(g) - 1) * g.std(ddof=1) / np.sqrt(len(g)); out[k] = dict(mean=float(R[k].mean()), coh_mean=float(g.mean()), lo=float(g.mean() - q), hi=float(g.mean() + q))
L.dump(out, "out_s5.json")
with open(L.HERE / "join_runs.log", "a", encoding="utf-8") as fh:
    fh.write(f"{pd.Timestamp.now():%Y-%m-%d %H:%M:%S} s5_sens 실행(결과 본 뒤 감도) · 신호일 {len(R)}\n")
print(out)
