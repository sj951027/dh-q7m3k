# -*- coding: utf-8 -*-
"""§1 통계 눈금 맞추기.
  prep <cache>                     원 P29 날별 자료를 임시 폴더에(p29.day_rows 그대로) + 재현 확인
  fake <cache> <N1|N2> <조각> <벌>   가짜 실적 시계열 → 방법별 0 벗어남
  gauss <cache> <벌>                진짜 시계열의 이어짐을 흉내 낸 난수
  sum <cache>                      모아서 표 + 고른 방법 + P29 다시 계산"""
import glob, pickle, sys
from core import *

mode, cache = sys.argv[1], Path(sys.argv[2]); SAMPLES = ("전체", "앞반", "뒷반", "새 기간", "5억+", "5억+ 새 기간")


def series(R, S, inv):
    """원 식 그대로(안정 30% 안 새 실적 상위 30% − 나머지): 전체와 5억+ 두 줄 · 새 실적 20종목 미만인 날은 NaN."""
    o = np.full((2, len(R)), np.nan)
    for a, (i, k, x, m5) in enumerate(R):
        s0 = S[i, inv[k]]
        for b, g in enumerate((None, m5)):
            s, y = (s0, x) if g is None else (s0[g], x[g]); f = ~np.isnan(s)
            if f.sum() < 20: continue
            with np.errstate(invalid="ignore"): hi = s >= np.quantile(s[f], .70)
            n = hi.sum(); t = y[hi].sum(); o[b, a] = t / n - (y.sum() - t) / (len(y) - n)
    return o


def split(o, ii, dd):
    for nm in SAMPLES:
        v = o[1 if "5억" in nm else 0]; m = ~np.isnan(v) & pmask(dd, nm.replace("5억+", "").strip() or "전체"); yield nm, v[m], ii[m], dd[m]


def load():
    R, S, strata = pickle.load(open(cache / "cal.pkl", "rb")); return R, S, strata, np.array([r[0] for r in R]), pickle.load(open(cache / "cal_d.pkl", "rb"))


if mode == "prep":
    M = load_raw(cache); D = [r for r in p29.day_rows(M) if r.d >= A0]; S = p29.spread(M, p29.new_table(M)[0])[0]
    with np.errstate(invalid="ignore"): R = [(r.i, r.k[r.st], r.x40[r.st].astype(float), (r.amt >= 5)[r.st]) for r in D]
    ra = pd.DataFrame(M.AMT).rank(axis=1, pct=True).mean().values; rv = pd.DataFrame(M.C).pct_change(fill_method=None).rolling(60, min_periods=40).std().rank(axis=1, pct=True).mean().values
    q = lambda x: np.digitize(np.nan_to_num(x, nan=-1), np.nanquantile(x, [1 / 3, 2 / 3])); strata = M.kospi * 9 + q(ra) * 3 + q(rv)
    dd = np.array([r.d for r in D]); pickle.dump((R, S, strata), open(cache / "cal.pkl", "wb")); pickle.dump(dd, open(cache / "cal_d.pkl", "wb"))
    o = series(R, S, np.arange(S.shape[1])); T = pd.read_csv(SRC / "out" / "p29_days.csv"); m = ~np.isnan(o[0]); assert (np.array([r[0] for r in R])[m] == T.i.values).all()
    print("원 산출과 날별 최대 어긋남", np.abs(o[0][m] - T.d40.values).max(), "· 날", m.sum(), "· 5억+ 평균", round(np.nanmean(o[1]), 4))
elif mode == "fake":
    kind, sh, n = sys.argv[3], int(sys.argv[4]), int(sys.argv[5]); R, S, st, ii, dd = load(); rng = np.random.default_rng([11, sh, kind == "N2"]); J = S.shape[1]; rows = []
    for r in range(n):
        if kind == "N1": inv = rng.permutation(J)
        else:
            inv = np.arange(J)
            for u in np.unique(st): w = np.flatnonzero(st == u); inv[w] = rng.permutation(w)
        for nm, v, i, d in split(series(R, S, inv), ii, dd):
            z = rejects(intervals(v, i, d)); rows.append(dict(sample=nm, mean=v.mean(), t20=v.mean() / nw_se(v, (i - START) // STEP, 20), se_m=np.nan, **{f"{k}|{s}": x[a] for k, x in z.items() for a, s in enumerate("+-")}))
    pd.DataFrame(rows).to_pickle(cache / f"fake_{kind}_{sh}.pkl")
elif mode == "gauss":
    R, S, st, ii, dd = load(); o = series(R, S, np.arange(S.shape[1])); rng = np.random.default_rng(23); rows = []; n = int(sys.argv[3])
    for nm in ("전체", "앞반", "뒷반", "5억+"):
        v, i, d = [x[1:] for x in split(o, ii, dd) if x[0] == nm][0]; g = (i - START) // STEP; g0 = g - g.min(); T = g0.max() + 1; e = np.full(T, np.nan); e[g0] = v - v.mean(); L = 26
        c = np.array([np.nanmean(e[l:] * e[:T - l]) for l in range(L + 1)]); u = np.arange(L + 1) / L; w = np.where(u <= .5, 1 - 6 * u ** 2 + 6 * u ** 3, 2 * (1 - u) ** 3); c = np.r_[c * w, np.zeros(T - L - 1)] if T > L + 1 else (c * w)[:T]
        ev, U = np.linalg.eigh(c[np.abs(np.subtract.outer(np.arange(T), np.arange(T)))]); B = U * np.sqrt(np.maximum(ev, 0))
        for _ in range(n):
            x = (B @ rng.standard_normal(T))[g0]; z = rejects(intervals(x, i, d)); rows.append(dict(sample=nm, mean=x.mean(), **{f"{k}|{s}": q[a] for k, q in z.items() for a, s in enumerate("+-")}))
        print(nm, "이어짐(간격 1·4·8·12·20칸)", [round(float(c[l] / c[0]), 2) for l in (1, 4, 8, 12, 20)])
    pd.DataFrame(rows).to_pickle(cache / "fake_N3_0.pkl")
else:
    R, S, st, ii, dd = load(); real = {nm: (v, i, d) for nm, v, i, d in split(series(R, S, np.arange(S.shape[1])), ii, dd)}; F = {k: pd.concat([pd.read_pickle(f) for f in glob.glob(str(cache / f"fake_{k}_*.pkl"))]) for k in ("N1", "N2", "N3")}
    pickle.dump(real, open(cache / "real.pkl", "wb")); meth = MAIN + EXTRA; tab = []
    for k, f in F.items():
        for nm, w in f.groupby("sample"):
            for m in meth: tab.append(dict(가짜=k, 구간=nm, 방법=m, 벌=len(w), 헛잡음=w[m + "|+"].mean() + w[m + "|-"].mean(), 하단위=w[m + "|+"].mean(), 상단아래=w[m + "|-"].mean(), 가짜평균=w["mean"].mean(), 가짜표준편차=w["mean"].std()))
    T = pd.DataFrame(tab); T.to_csv(OUT / "s1_false_rate.csv", index=False, float_format="%.4f", encoding="utf-8-sig"); P = T.pivot_table(index="방법", columns=["가짜", "구간"], values="헛잡음").reindex(meth); pd.set_option("display.width", 250); print((P * 100).round(1).to_string())
    core_ = P["N1"][["전체"]].join(P["N1"][["앞반", "뒷반", "새 기간", "5억+"]].max(axis=1).rename("최악")).join(P["N3"].max(axis=1).rename("N3최악"))
    ok = core_[(core_["전체"] <= .06) & (core_["최악"] <= .075) & (core_["N3최악"] <= .075)].index.tolist(); res = []; w0 = {}
    for nm, (v, i, d) in real.items():
        I_ = intervals(v, i, d); a = F["N1"][F["N1"]["sample"] == nm]; b = F["N2"][F["N2"]["sample"] == nm]; s = nw_se(v, (i - START) // STEP, 20); c = np.quantile(np.abs(a.t20), .95); I_["가짜 임계값(NW20)"] = (v.mean() - c * s, v.mean() + c * s)
        I_["비겹침(시작점 8개 평균)"] = tuple(np.mean([x[:2] for x in I_["_시작점"]], axis=0)); po = [x[2] for x in I_["_시작점"]]
        p1 = (1 + (np.abs(a["mean"]) >= abs(v.mean())).sum()) / (1 + len(a)); p2 = (1 + (np.abs(b["mean"] - b["mean"].mean()) >= abs(v.mean() - b["mean"].mean())).sum()) / (1 + len(b))
        for m, x in I_.items():
            if m[0] != "_": res.append(dict(구간=nm, n=len(v), 평균=v.mean(), 방법=m, 하단=x[0], 상단=x[1], 유의=bool(x[0] > 0), 골라짐=m in ok, p_가짜N1=p1, p_가짜N2=p2, N1표준편차=a["mean"].std(), N2평균=b["mean"].mean(), N2표준편차=b["mean"].std(), 비겹침_p중앙=np.median(po), 비겹침_p최대=max(po), 비겹침_유의한시작점=sum(x[0] > 0 for x in I_["_시작점"])))
    Z = pd.DataFrame(res); Z.to_csv(OUT / "s1_p29_recalc.csv", index=False, float_format="%.4f", encoding="utf-8-sig"); wid = Z[Z["구간"] == "전체"].assign(w=lambda x: x["상단"] - x["하단"]).set_index("방법").w; ch = min([m for m in ok if m in wid.index], key=lambda m: wid[m]) if ok else "가짜 임계값(NW20)"
    print("규칙 통과:", ok, "→ 고른 방법:", ch); json.dump(dict(passed=ok, chosen=ch), open(OUT / "s1_chosen.json", "w", encoding="utf-8"), ensure_ascii=False)
    for nm in SAMPLES:
        x = Z[Z["구간"] == nm]; y = x.iloc[0]; print(f"\n{nm} n={y.n} 평균 {y['평균']:+.3f} · 가짜 p {y.p_가짜N1:.4f}/{y.p_가짜N2:.4f} · N1 sd {y.N1표준편차:.3f} · N2 평균 {y.N2평균:+.3f} sd {y.N2표준편차:.3f} · 비겹침 시작점 8개: p 중앙 {y.비겹침_p중앙:.3f} 최대 {y.비겹침_p최대:.3f} 유의 {y.비겹침_유의한시작점}/8"); print("  " + " | ".join(f"{r.방법} [{r.하단:+.2f}, {r.상단:+.2f}]" for r in x.itertuples()))
