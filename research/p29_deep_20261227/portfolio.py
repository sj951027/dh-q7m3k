# -*- coding: utf-8 -*-
"""§2 실전 바구니(상위 10/20/30). 사용: python -X utf8 -B portfolio.py <basket|fake|nav|liq|sum> <cache> [조각 벌]
  basket 162 조합의 날별 초과(같은 바닥 대비)와 절대 수익 · nav 계좌 모의(비용 0.35/0.50) · liq 거래대금 구간별 sue 효과 · fake 가짜 sue 로 같은 162 조합 · sum 표로 모음"""
import glob, itertools, sys
from core import *

mode, cache = sys.argv[1], Path(sys.argv[2])
P = panel(cache); G, J = P.elig.shape; stable = P.elig & (P.vp <= .30); mk = {"전체": np.ones(J, bool), "코스피": P.kospi, "코스닥": ~P.kospi}
with np.errstate(invalid="ignore"): base = {(f, m): stable & (P.amt >= f) & mk[m] for f in FLOORS for m in MKTS}
FW = {h: getattr(P, f"f{h}").astype(float) for h in HS}; done = {h: ~np.isnan(FW[h]).all(1) for h in HS}; SEL = list(itertools.product(FLOORS, MKTS, RANKS)); PRIME = (5, "전체", "sue", 20, 40)


def ranked(sue, control=False):
    """(바닥, 시장, 순위) → 날마다 점수 순으로 줄 세운 후보 위치 최대 30개와 후보 수. control = 변동성만."""
    out = {}
    for f, m in base:
        pool = base[f, m]
        for g in range(G):
            c = np.flatnonzero(pool[g] & ~np.isnan(sue[g])); n = len(c)
            if n < 10: continue
            s = sue[g, c]; v = P.vp[g, c]
            if control: out[f, m, "변동성만", g] = (c[np.argsort(v, kind="stable")[:30]], n); continue
            rs = s.argsort(kind="stable").argsort() / n; rv = (-v).argsort(kind="stable").argsort() / n
            out[f, m, "sue", g] = (c[np.argsort(-s, kind="stable")[:30]], n); out[f, m, "sue+저변동", g] = (c[np.argsort(-(rs + rv), kind="stable")[:30]], n)
    return out


POOLM = {(f, m, h): np.array([FW[h][g][base[f, m][g]].mean() if done[h][g] and base[f, m][g].any() else np.nan for g in range(G)]) for f, m in base for h in HS}


def excess(O):
    """조합별 G 길이의 초과(%p) · 후보가 N 보다 적으면 NaN."""
    E = {}
    for (f, m, r, g), (c, n) in O.items():
        for h in HS:
            if not done[h][g]: continue
            x = FW[h][g, c]; cs = np.cumsum(x)
            for N in NS:
                if n >= N: E.setdefault((f, m, r, N, h), np.full(G, np.nan))[g] = (cs[N - 1] / N - POOLM[f, m, h][g]) * 100
    return E


key = lambda k: "|".join(map(str, k))
if mode == "basket":
    O = ranked(P.sue); O.update(ranked(P.sue, True)); E = excess(O); pd.DataFrame({key(k): v for k, v in E.items()}, index=P.d).to_pickle(cache / "pf_excess.pkl"); rows = []
    for k, v in E.items():
        f, m, r, N, h = k; ok = ~np.isnan(v); a = [(FW[h][g, O[f, m, r, g][0][:N]], O[f, m, r, g]) for g in np.flatnonzero(ok)]; gr = np.array([x.mean() for x, _ in a]) * 100; ix = getattr(P, f"k{h}")[ok] * 100
        pk = [(g, O[f, m, r, g][0][:N]) for g in np.flatnonzero(ok)]
        rows.append(dict(바닥억=f, 시장=m, 순위=r, N=N, 보유=h, 날=int(ok.sum()), 후보수=np.mean([n for _, (_, n) in a]), 비용전수익=gr.mean(), 비용35=gr.mean() - .35, 비용50=gr.mean() - .5, 같은바닥=POOLM[f, m, h][ok].mean() * 100, 코스피=ix.mean(), 코스피대비_비용50=gr.mean() - .5 - ix.mean(), 양수날=(gr > .5).mean(),
                         종목중앙_초과=np.mean([np.median(FW[h][g, c]) - np.median(FW[h][g][base[f, m][g]]) for g, c in pk]) * 100, 못산비율=np.mean([P.notbuy[g, c].mean() for g, c in pk]), sue음수비율=np.mean([(P.sue[g, c] <= 0).mean() for g, c in pk]), 거래대금중앙억=np.median(np.concatenate([P.amt[g, c] for g, c in pk]))))
    pd.DataFrame(rows).to_pickle(cache / "pf_basket.pkl")
elif mode == "fake":
    sh, n = int(sys.argv[3]), int(sys.argv[4]); rng = np.random.default_rng([31, sh]); W = []
    for _ in range(n):
        E = excess(ranked(P.sue[:, rng.permutation(J)])); r = {}
        for k, v in E.items():
            ok = ~np.isnan(v)
            if ok.sum() >= 100: x = v[ok]; r[key(k)] = x.mean(); r["t|" + key(k)] = x.mean() / nw_se(x, (P.I[ok] - START) // STEP, 20)
        v = E.get((5, "전체", "sue", 20, 40))
        for nm in PERIODS: q = ~np.isnan(v) & pmask(P.d, nm); r["대표|" + nm] = v[q].mean()
        W.append(r)
    pd.DataFrame(W).to_pickle(cache / f"pf_fake_{sh}.pkl")
elif mode == "nav":                                                                  # daily.npz 의 r 은 로그 수익이라 expm1 로 바꿔 쓴다(첫 판은 안 바꿔 대표 연수익이 7%p 쯤 낮게 나왔다)
    z = np.load(cache / "daily.npz"); R, can, D = np.expm1(z["r"].astype(float)), z["can"], z["D"]; O = ranked(P.sue); O.update(ranked(P.sue, True)); i0, i1 = P.I[0] + 1, len(D) - 1; yrs = (i1 - i0) / 245

    def sim(targets, h, s):
        """targets(g) → 종목 배열 또는 None(현금) · 자리마다 1/N. 갈아타는 날 종가에 목표 비중으로, 못 사고파는 종목은 그대로 둔다. → 비용 전 하루 수익, 하루 매매 비율(사고판 금액/자산)."""
        w = {}; T = i1 - i0 + 1; ret = np.zeros(T); trd = np.zeros(T); inv = np.zeros(T); st = h // STEP; reb = {P.I[g] + 1: g for g in range(s, G, st)}
        for t in range(i0, i1 + 1):
            if w:
                k = np.fromiter(w, int); a = np.fromiter(w.values(), float); x = a * (1 + R[t, k]); tot = 1 - a.sum() + x.sum(); ret[t - i0] = tot - 1; x /= tot; w = dict(zip(k, x)); inv[t - i0] = x.sum()
            if t in reb:
                c = targets(reb[t]); new = {} if c is None else {int(j): 1 / len(c) for j in c if can[t, j]}; stuck = {j: a for j, a in w.items() if not can[t, j] and live[t, j]}
                room = 1 - sum(stuck.values()); new = {j: a * room for j, a in new.items() if j not in stuck}; new.update(stuck); trd[t - i0] = sum(abs(new.get(j, 0) - w.get(j, 0)) for j in set(new) | set(w)); w = new
        return ret, trd, inv
    live = common.load(cache).C[: len(D)]; live = ~np.isnan(live)                      # 시세가 끝난(상폐) 종목은 마지막 가격으로 정리

    def stat(r):
        n = np.cumprod(1 + r); pk = np.maximum.accumulate(np.r_[1, n]); return (n[-1] ** (1 / yrs) - 1) * 100, ((np.r_[1, n] / pk) - 1).min() * 100, r.std() * np.sqrt(245) * 100

    want = int(sys.argv[3]); jobs = [(k, h) for k in list(SEL) + [(5, "전체", "변동성만"), (10, "전체", "변동성만")] for h in HS]; rows = []; keep = {}
    for k, h in [x for a, x in enumerate(jobs) if a % 9 == want]:
        f, m, r = k
        for N in list(NS) + ([0] if r == "sue" else []):                               # N=0 = 같은 바닥 전체(같은 규칙·비용)
            tg = (lambda g: np.flatnonzero(base[f, m][g])) if N == 0 else (lambda g: O[f, m, r, g][0][:N] if (f, m, r, g) in O and O[f, m, r, g][1] >= N else None)
            for s in range(h // STEP):
                a, b, v = sim(tg, h, s)
                for c in (0, .0035, .0050):
                    x = (1 + a) * (1 - b * c / 2) - 1; g_, d_, q_ = stat(x); rows.append(dict(바닥억=f, 시장=m, 순위="같은 바닥 전체" if N == 0 else r, N=N, 보유=h, 시작=s, 비용=c * 100, 연수익=g_, 최대낙폭=d_, 연변동성=q_, 연회전율=b.sum() / 2 / yrs, 투자비중=v.mean()))
                    if (f, m, h) == (5, "전체", 40) and c == .005 and (N == 0 or (r == "sue" and N == 20)): keep[f"{N}|{s}"] = x
    pd.DataFrame(rows).to_pickle(cache / f"pf_nav_{want}.pkl")
    if keep: keep["코스피"] = np.r_[0, z["ks"][i0 + 1:i1 + 1] / z["ks"][i0:i1] - 1]; keep["코스닥"] = np.r_[0, z["kq"][i0 + 1:i1 + 1] / z["kq"][i0:i1] - 1]; pd.DataFrame(keep, index=D[i0:i1 + 1]).to_pickle(cache / f"pf_navd_{want}.pkl")
elif mode == "liq":
    rows = []; ser = {}; bands = [(0, 1), (1, 5), (5, 10), (10, 30), (30, 1e9), (0, 1e9), (5, 1e9)]
    for lo, hi in bands:
        v = np.full(G, np.nan); md = v.copy(); sh = []; sl = []
        for g in range(G):
            if not done[40][g]: continue
            with np.errstate(invalid="ignore"): b = stable[g] & (P.amt[g] >= lo) & (P.amt[g] < hi)
            f = b & ~np.isnan(P.sue[g])
            if f.sum() < 20: continue
            top = f & (P.sue[g] >= np.quantile(P.sue[g][f], .7)); rest = b & ~top; x = FW[40][g]; v[g] = (x[top].mean() - x[rest].mean()) * 100; md[g] = (np.median(x[top]) - np.median(x[rest])) * 100; sh.append(top.sum()); sl.append(np.median(P.sue[g][top]))
        nm = f"{lo}~{hi if hi < 1e8 else ''}억"; ser[nm] = v; ok = ~np.isnan(v); I_ = intervals(v[ok], P.I[ok], P.d[ok]); rows.append(dict(구간=nm, 날=ok.sum(), 좋아짐종목=np.mean(sh), 좋아짐_sue중앙=np.mean(sl), 평균=v[ok].mean(), 중앙값차=md[ok].mean(), **{f"{m}_{a}": I_[m][b] for m in ("분기 블록", "연도 묶음 t", "Newey-West 20", "Newey-West 40 fixed-b") for a, b in (("하단", 0), ("상단", 1))}))
    pd.DataFrame(rows).to_csv(OUT / "s2_liquidity_bands.csv", index=False, float_format="%.4f", encoding="utf-8-sig"); print(pd.DataFrame(rows).round(2).to_string())
else:
    ch = json.load(open(OUT / "s1_chosen.json", encoding="utf-8"))["chosen"]; B = pd.read_pickle(cache / "pf_basket.pkl"); X = pd.read_pickle(cache / "pf_excess.pkl"); F = pd.concat([pd.read_pickle(x) for x in glob.glob(str(cache / "pf_fake_*.pkl"))]); out = []; g = (P.I - START) // STEP
    for r in B.itertuples():
        k = key((r.바닥억, r.시장, r.순위, r.N, r.보유)); v = X[k].values; ok = ~np.isnan(v); x = v[ok]; I_ = intervals(x, P.I[ok], P.d[ok]); t = x.mean() / nw_se(x, g[ok], 20); d = dict(초과=x.mean(), t_NW20=t)
        for m in ("월 블록(기준)", "분기 블록", "연도 묶음 t", "Newey-West 20", "Newey-West 40 fixed-b"): d[m + "_하단"], d[m + "_상단"] = I_[m]
        if k in F: a = F[k].dropna(); c = np.quantile(np.abs(F["t|" + k].dropna()), .95); s = nw_se(x, g[ok], 20); d.update(p_가짜=(1 + (np.abs(a - a.mean()) >= abs(x.mean() - a.mean())).sum()) / (1 + len(a)), 가짜평균=a.mean(), 가짜표준편차=a.std(), 가짜임계_하단=x.mean() - c * s, 가짜임계_상단=x.mean() + c * s)
        out.append(d)
    B = pd.concat([B, pd.DataFrame(out)], axis=1); B.to_csv(OUT / "s2_baskets_162.csv", index=False, float_format="%.4f", encoding="utf-8-sig"); C = B[B.순위 != "변동성만"]; big = C[C.날 >= 100]
    mt = F[[c for c in F if c.startswith("t|")]]; use = [("t|" + key((r.바닥억, r.시장, r.순위, r.N, r.보유))) for r in big.itertuples()]; use = [u for u in use if u in mt]; mx = mt[use].max(axis=1); best = big.loc[big.t_NW20.idxmax()]; pm = (1 + (mx >= best.t_NW20).sum()) / (1 + len(mx))
    json.dump(dict(조합=len(C), 날100이상=len(big), 양=int((big.초과 > 0).sum()), p05=int((big.p_가짜 < .05).sum()), 최고=best.to_dict(), 최고_t=float(best.t_NW20), 최고_고른탓뺀_p=float(pm), 가짜최고_t_중앙=float(mx.median()), 가짜최고_t_95=float(mx.quantile(.95)), 가짜벌=len(F)), open(OUT / "s2_max.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)
    V = pd.concat([pd.read_pickle(x) for x in glob.glob(str(cache / "pf_nav_*.pkl"))]); a = V.groupby(["바닥억", "시장", "순위", "N", "보유", "비용"]).agg(연수익_중앙=("연수익", "median"), 연수익_최저=("연수익", "min"), 연수익_최고=("연수익", "max"), 낙폭_중앙=("최대낙폭", "median"), 낙폭_최악=("최대낙폭", "min"), 변동성=("연변동성", "median"), 회전율=("연회전율", "median"), 투자비중=("투자비중", "median")).reset_index()
    a.to_csv(OUT / "s2_account_sim.csv", index=False, float_format="%.3f", encoding="utf-8-sig"); d = pd.concat([pd.read_pickle(x) for x in glob.glob(str(cache / "pf_navd_*.pkl"))], axis=1); d = d.loc[:, ~d.columns.duplicated()]; d.to_csv(OUT / "s2_prime_daily.csv", float_format="%.6f", encoding="utf-8-sig"); print("지수:", {c: [round(q, 1) for q in ((np.prod(1 + d[c]) ** (245 / (len(d) - 1)) - 1) * 100, ((1 + d[c]).cumprod() / (1 + d[c]).cumprod().cummax() - 1).min() * 100)] for c in ("코스피", "코스닥")})
    pd.set_option("display.width", 260); pd.set_option("display.max_columns", 40); s = B[(B.바닥억 == 5) & (B.시장 == "전체") | (B.N == 20) & (B.보유 == 40)]
    print("고른 방법:", ch); print(s[["바닥억", "시장", "순위", "N", "보유", "날", "후보수", "비용50", "같은바닥", "코스피", "초과", "종목중앙_초과", "분기 블록_하단", "분기 블록_상단", "연도 묶음 t_하단", "연도 묶음 t_상단", "Newey-West 20_하단", "가짜임계_하단", "가짜임계_상단", "p_가짜"]].round(2).to_string(index=False))
    print(open(OUT / "s2_max.json", encoding="utf-8").read()); q = a[(a.바닥억 == 5) & (a.시장 == "전체") | (a.N.isin([0, 20])) & (a.보유 == 40)]; print(q[q.비용 > 0].round(1).to_string(index=False))
