# -*- coding: utf-8 -*-
"""1. 본계산(DESIGN §3~§6) — od_c·er60 의 순위 상관과 상위 20 바구니. 쓰는 법: s1_main.py S|X|L"""
import json
import sys

import numpy as np
import pandas as pd
from scipy.stats import rankdata

import lib_od as O

kind = sys.argv[1]; START = 252
D = O.build(kind); dates = D["dates"]; k = D["kospi"]; n = len(dates)
cal = "L" if kind == "L" else "S"; CH = json.loads((O.HERE / f"out_s0_{cal}.json").read_text(encoding="utf-8"))["chosen"]
T = {"od": O.tops(D, D["od"]), "er": O.tops(D, D["er"])}
ix = D["ix"].values; ma = D["ix"].rolling(20).mean().values; up20 = ix > ma            # 코스피 · 코스닥 20일선 위


def ci(v, i):
    """평균 · iid · 주 블록 · 눈금 맞춘 구간 · 나머지 후보."""
    v = np.asarray(v, float); ok = np.isfinite(v)
    if ok.sum() < 5:
        return dict(n=int(ok.sum()), mean=None)
    G = O.groups(dates, i); r = dict(n=int(ok.sum()), mean=float(np.nanmean(v)), pos=float((v[ok] > 0).mean()), iid=O.boot_iid(v), week=O.boot_block(v, G["week"]))
    r["week_pos"] = float((pd.Series(v[ok]).groupby(G["week"][ok]).mean() > 0).mean())
    for m, f in O.METHODS.items():
        try:
            r[m] = f(v, G) if m != "분기 블록" else O.boot_block(v, G["quarter"])
        except Exception:
            r[m] = (np.nan, np.nan)
    r["cal"] = r[CH]; return r


def spear(a, b):
    ra, rb = rankdata(a), rankdata(b); return np.corrcoef(ra, rb)[0, 1]


def nm(x):
    x = np.asarray(x, float); return float(np.nanmean(x)) if np.isfinite(x).any() else np.nan


rows, picks = [], []
for h in sorted(set(O.HS_IC + O.HS_BK)):
    f = O.fwd(D, h)
    for i in range(START, f["last"]):
        r = dict(h=h, i=i, date=dates[i])
        for q, m in enumerate((True, False)):
            a = "kp" if m else "kq"; j = np.flatnonzero(D["sel"][i] & (k == m)); y = f["ic"][i, j]; ok = np.isfinite(y)
            if ok.sum() >= 20:
                r[f"ic_od_{a}"] = spear(D["od"][i, j[ok]], y[ok]); r[f"ic_er_{a}"] = spear(D["er"][i, j[ok]], y[ok]); r[f"nic_{a}"] = int(ok.sum())
            if h in O.HS_BK:
                r[f"rng_{a}"] = nm(f["bk"][i, D["rng"][i] & (k == m)]); r[f"mkt_{a}"] = nm(f["bk"][i, D["U1"][i] & (k == m)]); r[f"idx_{a}"] = (ix[i + 1 + h, q] / ix[i + 1, q] - 1) * 100
                r[f"up_{a}"] = bool(up20[i, q])
                for w, M in (("mkt", D["U1"]), ("rng", D["rng"])):               # 감도용 잣대 — 바구니와 같은 처리(검토 지적 뒤 고침)
                    c_ = np.flatnonzero(M[i] & (k == m)); g_ = f["bk"][i, c_]; r[f"{w}_{a}_all"] = nm(f["bk_all"][i, c_]); r[f"{w}_{a}_d90"] = nm(np.where(f["ended"][i, c_] & D["delisted"][c_], np.minimum(g_, -90), g_))
                for s in ("od", "er"):
                    t = T[s][i, q]; t = t[t >= 0]; g = f["bk"][i, t]; r[f"{s}_{a}"] = nm(g); r[f"{s}_{a}_all"] = nm(f["bk_all"][i, t]); r[f"{s}_{a}_med"] = float(np.nanmedian(g)) if np.isfinite(g).any() else np.nan
                    r[f"{s}_{a}_nb"] = int(f["nobuy"][i, t].sum()); r[f"{s}_{a}_up"] = int(f["up"][i, t].sum()); e = f["ended"][i, t]; r[f"{s}_{a}_end"] = int(e.sum())
                    z = np.where(e & D["delisted"][t], np.minimum(g, -90), g); r[f"{s}_{a}_d90"] = nm(z)
                    if s == "od" and h == 40:
                        picks += [(i, D["tick"][c], float(x)) for c, x in zip(t, g) if np.isfinite(x)]
        rows.append(r)
R = pd.DataFrame(rows)
two = lambda d, c: (d[f"{c}_kp"] + d[f"{c}_kq"]) / 2                                  # 두 시장 반반(둘 다 있는 앵커만)
for c in ("ic_od", "ic_er", "rng", "mkt", "idx", "od", "er", "od_med", "er_med"):
    if f"{c}_kp" in R:
        R[c] = two(R, c)
for c in ("od", "er", "mkt", "rng"):
    for x in ("med", "all", "d90") if c in ("od", "er") else ("all", "d90"):
        R[f"{c}_{x}"] = (R[f"{c}_kp_{x}"] + R[f"{c}_kq_{x}"]) / 2
R["ic_d"] = R.ic_od - R.ic_er
out = dict(panel=kind, method=CH, start=dates[START], end=dates[-1], lock=O.LOCK, ic={}, basket={}, keep={}, counts={}, sens={}, year={}, regime={}, half={}, conc={})
S = {}
for h in O.HS_IC:
    d = R[R.h == h]; out["ic"][h] = {c: ci(d[c], d.i.values) for c in ("ic_od", "ic_er", "ic_d", "ic_od_kp", "ic_od_kq", "ic_er_kp", "ic_er_kq")}
    for a in ("kp", "kq"):
        out["ic"][h][f"ic_d_{a}"] = ci(d[f"ic_od_{a}"] - d[f"ic_er_{a}"], d.i.values)
    out["ic"][h]["last_anchor"] = d.date.max(); out["ic"][h]["n_names"] = [float(d.nic_kp.median()), float(d.nic_kq.median())]


def series(d, a="", cost=O.COST, x=""):
    """바구니 값들. a='' 은 두 시장 반반, '_kp'·'_kq' 는 한 시장."""
    o, e = d[f"od{a}{x}"], d[f"er{a}{x}"]; m, g, z = d[f"mkt{a}{x}"], d[f"rng{a}{x}"], d[f"idx{a}"]
    return {"od 수익(비용 뒤)": o - cost, "er 수익(비용 뒤)": e - cost, "시장 수익": m, "지수 수익": z, "범위 수익": g, "od−시장(비용 뒤)": o - cost - m, "od−지수(비용 뒤)": o - cost - z,
            "od−범위(비용 뒤)": o - cost - g, "od−범위(비용 전)": o - g, "er−시장(비용 뒤)": e - cost - m, "er−범위(비용 전)": e - g, "od−er": o - e, "범위−시장": g - m}


for h in O.HS_BK:
    d = R[R.h == h]; iv = d.i.values; b = {c: ci(v, iv) for c, v in series(d).items()}
    for a in ("_kp", "_kq"):
        b[a[1:]] = {c: ci(v, iv) for c, v in series(d, a).items()}
    b["종목 중앙값(od)"] = nm(d.od_med); b["손익분기 왕복 비용(시장 대비)"] = nm(d.od - d.mkt); b["손익분기 왕복 비용(범위 대비)"] = nm(d.od - d.rng); b["last_anchor"] = d.date.max(); b["last_exit"] = dates[int(d.i.max()) + 1 + h]
    out["basket"][h] = b
    w = {"비용 0.5%": series(d, cost=O.COST2), "자료 오류 칸도 둠": series(d, x="_all"), "폐지 −90%": series(d, x="_d90")}
    out["sens"][h] = {nme: {c: ci(v[c], iv) for c in ("od−시장(비용 뒤)", "od−범위(비용 전)", "od−er")} for nme, v in w.items()}
    if kind != "L":
        z = np.array([dates[i + 1 + h] <= "20260911" for i in iv]); u = series(d[z]); out["sens"][h]["파는 날 ≤ 9/11"] = {c: ci(u[c], iv[z]) for c in ("od−시장(비용 뒤)", "od−범위(비용 전)", "od−er")}
    out["counts"][h] = {f"{s}_{x}": int(d[f"{s}_kp_{x}"].sum() + d[f"{s}_kq_{x}"].sum()) for s in ("od", "er") for x in ("nb", "up", "end")} | dict(slots=int(20 * len(d)))
if kind != "L":
    d = R[R.h == 20]; z = np.array([dates[i + 21] <= "20260911" for i in d.i]); out["sens"]["ic20 파는 날 ≤ 9/11"] = {c: ci(d[c][z], d.i.values[z]) for c in ("ic_od", "ic_er", "ic_d")}

for s in ("od", "er"):
    L = [set(t.ravel()) - {-1} for t in T[s]]
    out["keep"][s] = {h: float(np.mean([len(L[i] & L[i + h]) / max(1, len(L[i])) for i in range(START, n - h)])) for h in (1, 5, 20, 40, 60)}
out["keep"]["od∩er 겹침"] = float(np.mean([len((set(a.ravel()) & set(b.ravel())) - {-1}) / 20 for a, b in zip(T["od"][START:], T["er"][START:])]))

# 나눠 보기 — 설명용
d20, d40 = R[R.h == 20].set_index("i"), R[R.h == 40].set_index("i"); s40 = pd.DataFrame(series(d40))
base = pd.DataFrame(dict(date=d20.date, ic=d20.ic_od, icd=d20.ic_d)).join(s40[["od−시장(비용 뒤)", "od−지수(비용 뒤)", "od−범위(비용 전)", "od−er", "od 수익(비용 뒤)"]]); base["y"] = base.date.str[:4]
agg = lambda g: {"앵커": int(len(g)), "h20 IC": nm(g.ic), "h20 짝 차": nm(g.icd), **{c: nm(g[c]) for c in s40.columns if c in g}}
out["year"] = {y: agg(g) for y, g in base.groupby("y")}
cut = "20210101" if kind == "L" else dates[(START + O.fwd(D, 40)["last"]) // 2]
for nme, z in (("앞", base.date < cut), ("뒤", base.date >= cut)):
    g = base[z]; out["half"][nme] = {c: ci(g[c], g.index.values) for c in ("ic", "icd", "od−시장(비용 뒤)", "od−범위(비용 전)", "od−er")} | {"from": g.date.min(), "to": g.date.max()}
for a, q in (("kp", 0), ("kq", 1)):
    v = pd.DataFrame(series(d40, "_" + a)); w = pd.DataFrame(dict(ic=d20[f"ic_od_{a}"], icd=d20[f"ic_od_{a}"] - d20[f"ic_er_{a}"])).join(v)
    for nme, z in (("20일선 위", up20[w.index, q]), ("20일선 아래", ~up20[w.index, q])):
        g = w[z]; out["regime"][("코스피 " if q == 0 else "코스닥 ") + nme] = {c: ci(g[c], g.index.values) for c in ("ic", "icd", "od−시장(비용 뒤)", "od−지수(비용 뒤)", "od−범위(비용 전)", "od−er", "od 수익(비용 뒤)")}
u = up20[base.index]
for nme, z in (("둘 다 위", u[:, 0] & u[:, 1]), ("코스피만 위", u[:, 0] & ~u[:, 1]), ("코스닥만 위", ~u[:, 0] & u[:, 1]), ("둘 다 아래", ~u[:, 0] & ~u[:, 1])):
    out["regime"][nme] = agg(base[z])

p = pd.DataFrame(picks, columns=["i", "t", "g"]); g = p.g.sort_values(ascending=False); c1 = int(len(g) * .01)
out["conc"] = dict(picks=len(p), names=int(p.t.nunique()), mean=float(p.g.mean()), median=float(p.g.median()), win=float((p.g > 0).mean()), p5=float(p.g.quantile(.05)), p95=float(p.g.quantile(.95)), big30=float((p.g >= 30).mean()), loss20=float((p.g <= -20).mean()),
                   mean_wo_top1pct=float(g.iloc[c1:].mean()), top_names=p.groupby("t").g.agg(["size", "sum"]).sort_values("sum", ascending=False).head(5).reset_index().values.tolist())
out["amt21_med"] = float(np.nanmedian([D["amt21"][i, t[t >= 0]] for i, t in enumerate(T["od"]) if i >= START and (t >= 0).all()]))
O.dump(out, f"out_s1_{kind}.json")
R.drop(columns=[c for c in R if c.endswith(("_nb", "_up", "_end"))]).to_csv(O.HERE / f"out_s1_{kind}_anchors.csv", index=False, float_format="%.5f")
with open(O.HERE / "join_runs.log", "a", encoding="utf-8") as fh:
    fh.write(f"{pd.Timestamp.now():%Y-%m-%d %H:%M:%S} s1_main {kind} · 앵커 h20 {len(d20)} · h40 {len(d40)} · 마지막 파는 날 {max(b['last_exit'] for b in out['basket'].values())}\n")
sh = lambda r: f"{r['mean']:+.3f} iid[{r['iid'][0]:+.3f},{r['iid'][1]:+.3f}] 주[{r['week'][0]:+.3f},{r['week'][1]:+.3f}] 눈금[{r['cal'][0]:+.3f},{r['cal'][1]:+.3f}] n{r['n']}"
print("##", kind, CH, out["start"], out["end"])
for h in O.HS_IC:
    print(" h", h, *(f"\n    {c}: {sh(out['ic'][h][c])}" for c in ("ic_od", "ic_er", "ic_d", "ic_od_kp", "ic_od_kq")))
for h in O.HS_BK:
    print(" 바구니 h", h, *(f"\n    {c}: {sh(v)}" for c, v in out["basket"][h].items() if isinstance(v, dict) and "mean" in v))
