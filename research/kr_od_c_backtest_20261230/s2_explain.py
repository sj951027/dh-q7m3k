# -*- coding: utf-8 -*-
"""2. 결과를 본 뒤 더한 설명용(권고에 안 씀) — ① 점수 10칸별 40일 수익: 순위 상관은 양인데 상위 20 은 왜 못 이기나
② 저장된 stage1_oversold 와 상위 20 대조(수익 없음, S 만) ③ 무작위 상위 20 과 비교한 자리. 쓰는 법: s2_explain.py S|L"""
import json
import sys

import numpy as np
import pandas as pd

import lib_od as O

kind = sys.argv[1]; D = O.build(kind); k = D["kospi"]; f = O.fwd(D, 40); out = {}
rows = []
for i in range(252, f["last"]):
    for m in (True, False):
        j = np.flatnonzero(D["sel"][i] & (k == m)); y = f["bk"][i, j]; ok = np.isfinite(y); s = D["od"][i, j]
        if ok.sum() < 20:
            continue
        b = np.nanmean(f["bk"][i, D["rng"][i] & (k == m)]); q = np.ceil(O._pct(s[ok], True) * 10).clip(1, 10); g = pd.Series(y[ok]).groupby(q)
        rows.append(pd.DataFrame(dict(mean=g.mean() - b, med=g.median(), sd=g.std(), big=g.apply(lambda x: (x >= 30).mean()), bad=g.apply(lambda x: (x <= -20).mean()))).assign(i=i, m=m))
Z = pd.concat(rows).reset_index(names="q"); t = Z.groupby("q")[["mean", "med", "sd", "big", "bad"]].mean()
out["10칸(1=점수 낮음 · 10=높음) h40"] = {int(a): {c: float(r[c]) for c in t} for a, r in t.iterrows()}
c = json.loads((O.HERE / f"out_s0_{kind}.json").read_text(encoding="utf-8")); r = json.loads((O.HERE / f"out_s1_{kind}.json").read_text(encoding="utf-8"))
x = r["basket"]["40"]["od−범위(비용 전)"]["mean"]
out["무작위 상위 20 대비 z(h40 od−범위)"] = {n: (x - v["bk40"]["무작위 평균값"]["mean"]) / v["bk40"]["무작위 평균값"]["sd"] for n, v in c["scores"].items()}
if kind == "S":
    h = O.ro(O.REPO / "history.db"); s1 = pd.read_sql("SELECT run_id, ticker, oversold_score s FROM stage1_oversold WHERE run_id<=?", h, params=(O.LOCK,)); s1["ticker"] = s1.ticker.astype(str).str.zfill(6)
    col = {a: b for b, a in enumerate(D["tick"])}; di = {a: b for b, a in enumerate(D["dates"])}; T = O.tops(D, D["od"]); ov, miss, agree = [], [], []
    for d, g in s1.drop_duplicates(["run_id", "ticker"], keep="last").groupby("run_id"):
        if d not in di:
            continue
        i = di[d]; g = g[g.ticker.isin(col)]; j = g.ticker.map(col).values; a = np.zeros(len(col), bool); a[j[(g.s < 40).values]] = True; seen = np.zeros(len(col), bool); seen[j] = True
        L = [z for z in T[i].ravel() if z >= 0]; ov.append(np.mean([a[z] for z in L])); miss.append(np.mean([not seen[z] for z in L])); w = D["U1"][i] & seen; agree.append(np.mean((D["os"][i, w] < 40) == a[w]))
    out["저장된 stage1 대조"] = dict(runs=len(ov), 상위20이_저장분에서도_40미만=float(np.mean(ov)), 최악일=float(np.min(ov)), 저장분에_없음=float(np.mean(miss)), 전체_40점_안팎_일치=float(np.mean(agree)))
# ④ (보고서 검토 뒤 더함) 순위 상관이 어디서 나오나 · 칸별 재료 값 · 순위로 고른 몫(er60 > 0 종목 평균 대비)
from scipy.stats import rankdata  # noqa: E402
C = pd.DataFrame(D["close"]); amt = C * D["vol"]; mat = {"sma20d %": ((C / C.rolling(20).mean() - 1) * 100).values, "amtx": (amt.rolling(20, min_periods=10).mean() / amt.rolling(120, min_periods=60).mean()).values}
lr = np.log(C).diff(); mat["er60"] = (lr.rolling(60).sum() / lr.abs().rolling(60).sum()).values
f20 = O.fwd(D, 20); T_ = O.tops(D, D["od"]); part = {n: [] for n in ("전체", "아래 20% 뺌", "위 절반")}; pick, md = [], []
sp = lambda a, b: np.corrcoef(rankdata(a), rankdata(b))[0, 1]
for i in range(252, f20["last"]):
    v = {n: [] for n in part}; g = []
    for q, m in enumerate((True, False)):
        j = np.flatnonzero(D["sel"][i] & (k == m)); s = D["od"][i, j]
        if len(j) >= 20:
            c10 = np.ceil(O._pct(s, True) * 10).clip(1, 10); md.append(pd.DataFrame({n: pd.Series(x[i, j]).groupby(c10).median() for n, x in mat.items()}))
        y = f20["ic"][i, j]; pc = O._pct(s, True)
        for n, lo in zip(part, (0, .2, .5)):
            z = np.isfinite(y) & (pc > lo)
            if z.sum() >= 20:
                v[n].append(sp(s[z], y[z]))
        if i < f["last"]:
            t = T_[i, q]; t = t[t >= 0]; g.append(np.nanmean(f["bk"][i, t]) - np.nanmean(f["bk"][i, j]))
    for n in part:
        part[n].append(np.mean(v[n]) if len(v[n]) == 2 else np.nan)
    if g:
        pick.append(np.mean(g))
ci = lambda v: (float(np.nanmean(v)), *map(float, O.METHODS["120일 묶음 t"](np.array(v), O.groups(D["dates"], np.arange(252, 252 + len(v))))))
out["h20 순위 상관을 나눠 보면"] = {n: ci(v) for n, v in part.items()}
out["h40 상위 20 − er60>0 종목 평균(비용 전)"] = ci(pick)
m_ = pd.concat(md).groupby(level=0).mean(); out["칸별 재료(날짜별 중앙값의 평균)"] = {int(a): {c: float(r[c]) for c in m_} for a, r in m_.iterrows()}
# ⑤ (닫기 기록 때 더함) 점수 아래 20% 의 h40 범위 대비 — 해마다 약했나
lw = Z[Z.q <= 2].groupby(["i", "m"])["mean"].mean().groupby("i").mean(); y_ = np.array([D["dates"][i][:4] for i in lw.index])
out["아래 20% h40 범위 대비(비용 전)"] = dict(전체=[float(lw.mean()), *map(float, O.METHODS["120일 묶음 t"](lw.values, O.groups(D["dates"], lw.index.values)))], 연도={a: float(b) for a, b in lw.groupby(y_).mean().items()})
O.dump(out, f"out_s2_{kind}.json")
print(kind); print(t.round(3).to_string()); print({a: b for a, b in out.items() if not a.startswith("10칸")})
