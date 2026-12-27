# -*- coding: utf-8 -*-
"""§3 lv_e·v30 대리와의 겹침·상관·결합. 사용: python -X utf8 -B ortho.py <run|fake|sum> <cache> [조각 벌]   (40일 · 거래대금 5억+ · 20종목)"""
import glob, sys
from core import *

mode, cache = sys.argv[1], Path(sys.argv[2]); P = panel(cache); G, J = P.elig.shape; F40 = P.f40.astype(float); GD = [g for g in range(G) if not np.isnan(F40[g]).all()]; kos = P.kospi
with np.errstate(invalid="ignore"):
    liq = P.elig & (P.amt >= 5); stab = liq & (P.vp <= .30); uL = liq & (P.osc >= 40) & (P.osc <= 70) & ~np.isnan(P.vol21); uV = liq & (P.osc >= 40) & ~P.knife
uO = np.zeros((G, J), bool)
for g in range(G): uO[g] = liq[g] & (P.r20[g] <= np.quantile(P.r20[g][P.elig[g]], .20))                       # 공식 대리: 자격 전체의 하위 20% 가운데 5억+
SIDE = (kos, ~kos)


def mpct(x, m):
    """시장별 백분위(NaN 은 0.5)."""
    o = np.full(J, np.nan)
    for s in SIDE: a = m & s; o[a] = pd.Series(x[a]).rank(pct=True).fillna(.5).values
    return o


sL = np.full((G, J), np.nan); sV = sL.copy()
for g in GD: sL[g] = mpct(-P.vol21[g], uL[g]) + mpct(P.roe[g], uL[g]) + mpct(-P.turn[g], uL[g]); sV[g] = mpct(P.v30s[g] + P.amt[g] * 0, uV[g])
TIE = -np.argsort(np.argsort(P.T)) * 1e-9                                                                       # 동점은 종목코드 순


def top(s, m):
    """시장별 상위 10(모자라면 있는 만큼)."""
    r = []
    for q in SIDE:
        c = np.flatnonzero(m & q & ~np.isnan(s)); r.append(c[np.argsort(-(s[c] + TIE[c]), kind="stable")[:10]])
    return np.concatenate(r)


L0 = {g: top(sL[g], uL[g]) for g in GD}; V0 = {g: top(sV[g], uV[g]) for g in GD}


def lists(sue):
    """날마다 결합 목록. 새 실적이 하나도 없는 때(2월 중순~3월)는 결합 = 원래 대리."""
    R = {}
    for g in GD:
        s = sue[g]; f = ~np.isnan(s); q = {}; c = np.flatnonzero(stab[g] & f); q["P29"] = c[np.argsort(-s[c], kind="stable")[:20]] if len(c) >= 20 else None
        for nm, u, sc, b, k in (("lv_e", uL[g], sL[g], L0[g], 3), ("v30", uV[g], sV[g], V0[g], 1)):
            a = u & f; q[nm] = b; r = mpct(s, u); q[nm + "+랭크"] = top(sc / k + r, u)
            if a.sum() >= 20: hi, lo = np.quantile(s[a], [.7, .3]); z = np.where(f, s, 0); q[nm + "+sue상위만"] = top(sc, a & (z >= hi)); q[nm + "−sue하위"] = top(sc, u & ~(a & (z <= lo)))
            else: q[nm + "+sue상위만"] = q[nm + "−sue하위"] = b
        a = uO[g] & f; o = np.flatnonzero(uO[g]); q["과매도"] = o
        if a.sum() >= 20: hi, lo = np.quantile(s[a], [.7, .3]); z = np.where(f, s, 0); q["과매도+sue상위만"] = np.flatnonzero(a & (z >= hi)); q["과매도−sue하위"] = np.flatnonzero(uO[g] & ~(a & (z <= lo)))
        else: q["과매도+sue상위만"] = q["과매도−sue하위"] = o
        R[g] = q
    return R


def rets(R):
    nm = list(R[GD[0]]); return pd.DataFrame({n: [np.nan if R[g][n] is None or len(R[g][n]) == 0 else F40[g, R[g][n]].mean() * 100 for g in GD] for n in nm}, index=GD)


COMB = [("lv_e+랭크", "lv_e"), ("lv_e+sue상위만", "lv_e"), ("lv_e−sue하위", "lv_e"), ("v30+랭크", "v30"), ("v30+sue상위만", "v30"), ("v30−sue하위", "v30"), ("과매도+sue상위만", "과매도"), ("과매도−sue하위", "과매도")]
if mode == "fake":
    rng = np.random.default_rng([41, int(sys.argv[3])]); W = []
    for _ in range(int(sys.argv[4])): r = rets(lists(P.sue[:, rng.permutation(J)])); W.append({a: (r[a] - r[b]).mean() for a, b in COMB})
    pd.DataFrame(W).to_pickle(cache / f"or_fake_{sys.argv[3]}.pkl")
elif mode == "run":
    R = lists(P.sue); r = rets(R); r["전체 5억+"] = [F40[g][liq[g]].mean() * 100 for g in GD]; r["안정 5억+"] = [F40[g][stab[g]].mean() * 100 for g in GD]; r["d"] = P.d[GD]; r["i"] = P.I[GD]; r["ks20"] = P.ks20[GD]; r.to_pickle(cache / "or_ret.pkl"); ov = []
    for g in GD:
        p = R[g]["P29"]
        if p is None: continue
        n = liq[g].sum(); w = dict(g=g, d=P.d[g])
        for nm, s in (("lv_e 대리 상위20", R[g]["lv_e"]), ("lv_e 대리 유니버스", np.flatnonzero(uL[g])), ("v30 대리 상위20", R[g]["v30"]), ("v30 대리 유니버스", np.flatnonzero(uV[g])), ("과매도 하위20%", np.flatnonzero(uO[g]))): w[nm] = np.isin(p, s).mean(); w[nm + "|우연"] = len(s) / n; w[nm + "|안정안우연"] = np.isin(np.flatnonzero(stab[g]), s).mean()
        for nm, u, sc in (("lv_e 점수", uL[g], sL[g]), ("v30 점수", uV[g], sV[g]), ("20일 수익", liq[g], P.r20[g]), ("저변동", liq[g], -P.vp[g]), ("거래대금", liq[g], P.amt[g]), ("120일 수익", liq[g], P.r120[g])):
            m = u & ~np.isnan(P.sue[g]) & ~np.isnan(sc); w["순위상관|" + nm] = pd.Series(P.sue[g][m]).rank().corr(pd.Series(sc[m]).rank())
        ov.append(w)
    pd.DataFrame(ov).to_pickle(cache / "or_overlap.pkl"); fm = []                                                    # 종목 단위 다변량(같은 날 순위 회귀 · 백분위 0~1)
    for g in GD:
        for dom, u in (("안정30%", P.elig[g] & (P.vp[g] <= .3)), ("안정30%·5억+", stab[g]), ("5억+ 전체", liq[g])):
            m = u & ~np.isnan(P.sue[g]) & ~np.isnan(P.r120[g])
            if m.sum() < 60: continue
            X = np.column_stack([np.ones(m.sum())] + [pd.Series(x[m]).rank(pct=True).values - .5 for x in (P.sue[g], P.vp[g], P.amt[g], P.r20[g], P.r120[g])]); y = F40[g][m] * 100
            fm.append(dict(범위=dom, i=P.I[g], d=P.d[g], sue단독=np.linalg.lstsq(X[:, :2], y, rcond=None)[0][1], **dict(zip(("sue", "변동성", "거래대금", "20일수익", "120일수익"), np.linalg.lstsq(X, y, rcond=None)[0][1:])), R2=0))
    pd.DataFrame(fm).to_pickle(cache / "or_fm.pkl")
else:
    ch = json.load(open(OUT / "s1_chosen.json", encoding="utf-8"))["chosen"]; r = pd.read_pickle(cache / "or_ret.pkl"); F = pd.concat([pd.read_pickle(x) for x in glob.glob(str(cache / "or_fake_*.pkl"))]); MM = ("월 블록(기준)", "분기 블록", "연도 묶음 t", "Newey-West 20", "Newey-West 40 fixed-b")
    r["P29+lv_e 반반"] = (r["P29"] + r["lv_e"]) / 2; r["P29+v30 반반"] = (r["P29"] + r["v30"]) / 2; r["P29+과매도 반반"] = (r["P29"] + r["과매도"]) / 2; rows = []

    def row(name, x, fake=None, cells=None):
        ok = ~x.isna().values; v = x.values[ok]; I_ = intervals(v, r.i.values[ok], r.d.values[ok]); w = dict(항목=name, 날=len(v), 평균=v.mean(), 앞반=v[r.d.values[ok] < SPLIT].mean(), 뒷반=v[r.d.values[ok] >= SPLIT].mean())
        for m in MM: w[m + "_하단"], w[m + "_상단"] = I_[m]
        if fake is not None: a = F[fake]; w.update(가짜평균=a.mean(), 가짜표준편차=a.std(), p_가짜=(1 + (np.abs(a - a.mean()) >= abs(v.mean() - a.mean())).sum()) / (1 + len(a)))
        rows.append(w)
    for n in ("P29", "lv_e", "v30", "과매도", "안정 5억+"): row(n + " − 5억+ 전체", r[n] - r["전체 5억+"])
    for a, b in COMB: row(f"{a} − {b}", r[a] - r[b], a)
    for a, b in (("P29+lv_e 반반", "lv_e"), ("P29+v30 반반", "v30"), ("P29+과매도 반반", "과매도"), ("P29", "lv_e"), ("P29", "v30")): row(f"{a} − {b}", r[a] - r[b])
    Z = pd.DataFrame(rows); Z.to_csv(OUT / "s3_combos.csv", index=False, float_format="%.4f", encoding="utf-8-sig"); pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40); print("고른 방법:", ch); print(Z.round(2).to_string(index=False))
    O = pd.read_pickle(cache / "or_overlap.pkl").drop(columns=["g", "d"]).mean(); ex = r[["P29", "lv_e", "v30", "과매도", "안정 5억+"]].sub(r["전체 5억+"], axis=0); C = ex.corr(); q = ex.dropna(); g = (r.i.loc[q.index].values - START) // STEP; al = []
    for ys, xs in (("P29", ["lv_e"]), ("P29", ["v30"]), ("P29", ["과매도"]), ("P29", ["lv_e", "v30"]), ("P29", ["안정 5억+"]), ("P29", ["안정 5억+", "lv_e", "v30", "과매도"])):
        X = np.column_stack([np.ones(len(q))] + [q[c] for c in xs]); b = np.linalg.lstsq(X, q[ys], rcond=None)[0]; e = q[ys].values - X @ b; Xi = np.linalg.inv(X.T @ X); T = g.max() - g.min() + 1; U = np.zeros((T, X.shape[1])); U[g - g.min()] = X * e[:, None]; S = U.T @ U
        for l in range(1, 21): k = (1 - l / 21) * (U[l:].T @ U[:-l]); S += k + k.T
        s = np.sqrt((Xi @ S @ Xi)[0, 0]); al.append(dict(종속=ys, 설명=" + ".join(xs), 날=len(q), 알파=b[0], NW20_하단=b[0] - 1.96 * s, NW20_상단=b[0] + 1.96 * s, 기울기=" ".join(f"{x:+.2f}" for x in b[1:]), R2=1 - e.var() / q[ys].var(ddof=0)))
    al = pd.DataFrame(al); al.to_csv(OUT / "s3_alpha.csv", index=False, float_format="%.4f", encoding="utf-8-sig"); C.to_csv(OUT / "s3_corr.csv", float_format="%.3f", encoding="utf-8-sig"); O.rename("평균").to_csv(OUT / "s3_overlap.csv", float_format="%.4f", encoding="utf-8-sig")
    print(O.round(3).to_string()); print(C.round(2).to_string()); print(al.round(2).to_string(index=False)); fm = pd.read_pickle(cache / "or_fm.pkl"); t = []
    for dom, w in fm.groupby("범위"):
        for c in ("sue단독", "sue", "변동성", "거래대금", "20일수익", "120일수익"): I_ = intervals(w[c].values, w.i.values, w.d.values); t.append(dict(범위=dom, 변수=c, 날=len(w), 계수=w[c].mean(), **{f"{m}_{a}": I_[m][b] for m in MM[1:4] for a, b in (("하단", 0), ("상단", 1))}))
    t = pd.DataFrame(t); t.to_csv(OUT / "s3_rank_regression.csv", index=False, float_format="%.4f", encoding="utf-8-sig"); print(t.round(2).to_string(index=False))
