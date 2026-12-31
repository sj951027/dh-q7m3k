# -*- coding: utf-8 -*-
"""본계산. 쓰는 법: s1_main.py prep | check | calib | sim | sum | adds
prep = 순위표(수익 요약 없음) · check = 기준 규칙이 K63 값과 같은지 · calib = 날짜를 섞은 시세로 구간 눈금 · sim = 세 축 모의 · sum = 집계와 결론(판단) · adds = 물타기 한 번의 성적(참고)."""
import sys
sys.dont_write_bytecode = True
import itertools
import json
import time

import numpy as np
import pandas as pd

import lib_ps as P

RB, S = P.RB, P.START
NPZ = P.CACHE / "L"
JUDGE = ("v30 대리", "lv_e 대리")
RAND = tuple(f"무작위{i}" for i in range(5))
MODELS = JUDGE + ("mom_a",) + RAND
OFFS = tuple(range(0, 40, 5))
Q95, QADJ = (2.5, 97.5), (100 * .05 / 16 / 2, 100 - 100 * .05 / 16 / 2)


def grid():
    """이름 → (축, 규칙, 기준 이름, 종목 수, 주 칸인가). 이름 끝 '@-90' = 폐지 종목 끝값 −90%."""
    G = {}
    A = lambda name, ax, R, base, main=False: G.__setitem__(name, (ax, R, base, R["n"], main))
    for n in (5, 10, 20):
        b = f"1회 n{n}"; A(b, "분할", P.rule(n), None)
        for m, g in itertools.product((2, 3), (5, 1, 10)):
            if g == 5 or n == 10:
                A(f"{m}회 간격{g} n{n}", "분할", P.rule(n, split=m, gap=g), b, n == 10 and g == 5)
    for n in (3, 5, 10):
        b = f"무제한 n{n}"; A(b, "상한", P.rule(n), None)
        for c in (.10, .15, .20):
            A(f"상한{c:.0%} n{n}", "상한", P.rule(n, cap=c), b, n == 5); A(f"상시{c:.0%} n{n}", "상한", P.rule(n, cap=c, trim=True), b)
    W = {"브레이크ON": dict(lv=P.LV_ON, limit=.10), "초과허용 한도10%": dict(lv=P.LV_DEEP, limit=.10), "초과허용 한도없음": dict(lv=P.LV_DEEP)}
    for n in (5, 10, 20):
        b = f"물타기없음 n{n}"; A(b, "물타기", P.rule(n, f=.7), None); A(f"처음부터100% n{n}", "물타기", P.rule(n), b)
        for w, kw in W.items():
            A(f"{w} n{n}", "물타기", P.rule(n, f=.7, **kw), b, n == 10)
    b = "물타기없음 n10"
    for w, kw in W.items():
        A(f"{w} 고루 n10", "물타기", P.rule(10, f=.7, spread=True, **kw), b); A(f"{w} 크기1배 n10", "물타기", P.rule(10, f=.7, unit=1.0, **kw), b)
    A("브레이크ON 종목비중10% n10", "물타기", P.rule(10, f=.7, lv=P.LV_ON, poscap=.10), b)
    A("물타기없음 n10@-90", "물타기", P.rule(10, f=.7), None)
    for w, kw in W.items():
        A(f"{w} n10@-90", "물타기", P.rule(10, f=.7, **kw), "물타기없음 n10@-90")
    return G


def prep():
    P.CACHE.mkdir(parents=True, exist_ok=True); t0 = time.time()
    f, market, ix, dl, bad = RB.panel_L(); r, buy, sell, nerr, err, last = RB.market_arrays(f, dl); T, X = RB.scores_L(f, market); n = len(r)
    r90 = r.copy(); gone = [j for j in np.flatnonzero(dl) if last[j] + 1 < n]
    for j in gone:
        r90[last[j] + 1, j] = -.90
    for i, k in enumerate(RAND):
        g = np.random.default_rng(500 + i); T[k] = np.full((n, RB.DEPTH), -1, np.int32)
        for t in range(S, n):
            u = np.flatnonzero(X["U"][t]); T[k][t, :min(len(u), RB.DEPTH)] = g.permutation(u)[:RB.DEPTH]
    dates = np.array(f["close"].index); I = ix.pivot_table(index="date", columns="series", values="close").reindex(dates).ffill().pct_change().fillna(0)
    P.save(NPZ, r=r, r90=r90, buy=buy, sell=sell, dates=dates, tick=np.array(f["close"].columns), U=X["U"], ew=RB.bench(r, X["U"], last), idx=I[["KOSPI", "KOSDAQ"]].mean(axis=1).values, **{"T_" + k: v for k, v in T.items()})
    info = dict(종목=int(r.shape[1]), 폐지종목=int(dl.sum()), 끝값바꾼종목=len(gone), 뺀종목=bad, 첫날=dates[S], 끝날=dates[-1], 거래일=n - S, 오류칸=nerr); P.dump(info, "out_prep.json"); print(info, f"{time.time()-t0:.0f}s")


def check():
    """K63 out_L_cells.csv 의 '전량 · 40일'과 견준다(시작 날 다섯 = K63 과 같게)."""
    k63 = pd.read_csv(P.HERE.parent / "rebalance_buffer_20261231" / "out_L_cells.csv"); k63 = k63[(k63.rule == "전량") & (k63.k == 40)].set_index(["model", "N", "cost"])
    jobs = [(m, str(n), P.rule(n), int(o * 40 / 5), c) for m, n, c, o in itertools.product(("v30 대리", "lv_e 대리", "mom_a"), (5, 10, 20), (0.0, .0035, .005, .01), range(5))]; A = {}
    for (m, n, o, c), ret, expo, trn, log, nadd in P.run_all(NPZ, jobs):
        x = ret[S:]; A.setdefault((m, int(n), c), []).append(((np.exp(np.log1p(x).mean() * 252) - 1) * 100, RB.mdd(x), trn * 100))
    D = [[abs(np.mean([v[i] for v in vs]) - k63.loc[key, c]) for i, c in enumerate(("연수익", "MDD", "회전율"))] for key, vs in A.items()]
    o = dict(칸수=len(D), 최대차=dict(zip(("연수익", "MDD", "회전율"), np.max(D, 0)))); P.dump(o, "out_check.json"); print(o); assert np.max(D) < 1e-3


def months(d, how="month"):
    return np.array([x[:6] if how == "month" else x[:4] + "Q" + str((int(x[4:6]) - 1) // 3) for x in d])


def matched(ret, expo, ret0, expo0):
    """규칙과, 투자 비중 평균을 맞춘 기준(시작 날마다). 돌려줌: 로그 수익 둘."""
    k = expo.mean(1, keepdims=True) / expo0.mean(1, keepdims=True); return np.log1p(ret), np.log1p(ret0 * k), k[:, 0]


CAL = {"3회 분할": ("3회 간격5 n10", "1회 n10"), "상한10%": ("상한10% n5", "무제한 n5"), "브레이크ON": ("브레이크ON n10", "물타기없음 n10"), "초과허용 한도없음": ("초과허용 한도없음 n10", "물타기없음 n10")}


def _cal(s):
    G = grid(); Z = P._G; n = len(Z["r"]); g = np.random.default_rng(9000 + s); pm = np.r_[np.arange(S), S + g.permutation(n - S)]; r, b, se = Z["r"][pm], Z["buy"][pm], Z["sell"][pm]
    T = np.full((n, RB.DEPTH), -1, np.int32); cols = np.flatnonzero(np.isfinite(r).all(0) & (Z["U"][S:].mean(0) > .5))
    for t in range(S, n, 40):
        T[t] = g.permutation(cols)[:RB.DEPTH]
    out = {}
    run = lambda nm: P.simulate(r, b, se, T, G[nm][1], 0, P.MAIN)[:2]; C = {nm: run(nm) for nm in {x for v in CAL.values() for x in v}}
    for k, (a, b0) in CAL.items():
        x, y, _ = matched(C[a][0][None, S:], C[a][1][None, S:], C[b0][0][None, S:], C[b0][1][None, S:]); out[k] = (x - y)[0]
    return out


def calib(reps=200):
    from concurrent.futures import ProcessPoolExecutor
    d = P.load(NPZ)["dates"][S:]
    with ProcessPoolExecutor(6, initializer=P._init, initargs=(str(NPZ),)) as ex:
        R = list(ex.map(_cal, range(reps), chunksize=2))
    out = {}
    for how in ("month", "quarter"):
        bt = RB.Boot(months(d, how), k=2000); out[how] = {}
        for k in CAL:
            D = np.array([x[k] for x in R]); ci = np.array([bt.mean_ann(x) for x in D]); m = D.mean(1) * 25200; c = m - m.mean(); lo, hi = ci[:, 0] - m.mean(), ci[:, 1] - m.mean(); h = np.where(c > 0, c - lo, hi - c)
            out[how][k] = dict(평균=m.mean(), 표준편차=m.std(), 가운데맞춘헛잡음=float(((lo > 0) | (hi < 0)).mean()), 폭배수=float(max(1, np.percentile(np.abs(c) / h, 95))))
    worst = {h: max(v["가운데맞춘헛잡음"] for v in out[h].values()) for h in out}; ok = [h for h in ("month", "quarter") if worst[h] <= .07]
    out["고른블록"] = ok[0] if ok else "quarter"; out["배수"] = 1.0 if ok else max(v["폭배수"] for v in out["quarter"].values()); out["벌수"] = reps; P.dump(out, "out_calib.json"); print(json.dumps(out, ensure_ascii=False, indent=1, default=float))


class MddBoot:
    """달을 다시 뽑아 이어 붙인 경로의 MDD. 달마다 (합 · 앞에서부터 최고 · 최저 · 안쪽 낙폭)만 있으면 이어 붙일 수 있다."""

    def __init__(self, keys, k=2000, seed=RB.SEED):
        self.u, g = np.unique(keys, return_inverse=True); self.ix = [np.flatnonzero(g == i) for i in range(len(self.u))]; self.draw = np.random.default_rng(seed).integers(0, len(self.u), (k, len(self.u)))

    def path(self, lg):
        """lg = 시작 날 × 일 로그 수익 → 시작 날 평균 MDD(%) k 개."""
        Q = []
        for ix in self.ix:
            c = np.cumsum(lg[:, ix], 1); pk = np.maximum(0, np.maximum.accumulate(c, 1)); Q.append((c[:, -1], np.maximum(0, c.max(1)), c.min(1), (c - pk).min(1)))
        s, M, m, D = (np.array([q[i] for q in Q]) for i in range(4)); k = len(self.draw); cur = np.zeros((k, lg.shape[0])); peak = np.zeros_like(cur); dd = np.zeros_like(cur)
        for b in range(self.draw.shape[1]):
            i = self.draw[:, b]; dd = np.minimum(dd, np.minimum(D[i], cur + m[i] - peak)); peak = np.maximum(peak, cur + M[i]); cur = cur + s[i]
        return ((np.exp(dd) - 1) * 100).mean(1)


def mddl(lg):
    return float(np.mean([RB.mdd(np.expm1(x)) for x in lg]))


def worst_draws(logs, dates, kboot=2000):
    """산 달을 다시 뽑은 '시작 날 평균 최악 기여' — 모든 규칙이 같은 달 뽑기(짝 비교)."""
    um = np.unique([x[:6] for x in dates[S:]]); mn = np.zeros((len(logs), len(um)))
    for i, L in enumerate(logs):
        np.minimum.at(mn[i], np.searchsorted(um, [dates[x[0]][:6] for x in L]), np.array([x[3] for x in L]) * 100)
    dr = np.random.default_rng(RB.SEED).integers(0, len(um), (kboot, len(um))); return mn[:, dr].min(2).mean(0)


def worst_stats(logs, w):
    """단일 종목 기여(%p): 시작 날마다 최솟값의 평균 · 전체 최솟값 · 하위 1% 평균 · 구간."""
    c = [np.array([x[3] for x in L]) * 100 for L in logs]; allc = np.concatenate(c); k = max(1, int(len(allc) * .01)); q = np.percentile(w, Q95)
    return dict(최악기여=float(np.mean([x.min() for x in c])), 최악기여전체=float(allc.min()), 하위1퍼=float(np.sort(allc)[:k].mean()), 최악하=float(q[0]), 최악상=float(q[1]), 최대비중=float(np.mean([max(x[4] for x in L) for L in logs]) * 100), 거래수=len(allc), 물타기한종목비율=float(np.mean([x[5] > 0 for L in logs for x in L]) * 100))


def sim():
    """모의만 — 결과를 목록마다 저장소 밖에 둔다."""
    import pickle
    t0 = time.time(); G = grid(); mains = [k for k, v in G.items() if v[4]]; bases = {G[k][2] for k in mains}
    jobs = [(m, k, G[k][1], o, P.MAIN) for m, k, o in itertools.product(MODELS, G, OFFS)] + [(m, k, G[k][1], o, c) for m, k, o, c in itertools.product(JUDGE, sorted(set(mains) | bases), OFFS, (0.0, .0035, .01))]; A = {}
    for (m, k, o, c), ret, expo, trn, log, nadd in P.run_all(NPZ, jobs, work=10):
        A.setdefault("무작위" if m in RAND else m, {}).setdefault((k, c), []).append((m, o, ret[S:], expo[S:], trn, log, nadd))
    for m, a in A.items():
        X = {}
        for key, v in a.items():
            v.sort(key=lambda x: x[:2]); X[key] = dict(ret=np.array([x[2] for x in v]), expo=np.array([x[3] for x in v]), trn=np.mean([x[4] for x in v]) * 100, logs=[x[5] for x in v], nadd=np.mean([x[6] for x in v]))
        pickle.dump(X, open(P.CACHE / f"sim_{m}.pkl", "wb"))
    print("모의", len(jobs), f"{time.time()-t0:.0f}s")


def _sum(m, tag="sim", G=None):
    import pickle
    G = G or grid(); dates = P.load(NPZ)["dates"]; d = dates[S:]; half = d < "20210101"; cal = json.loads((P.HERE / "out_calib.json").read_text(encoding="utf-8")); wide = cal["배수"]; X = pickle.load(open(P.CACHE / f"{tag}_{m}.pkl", "rb"))
    bt = RB.Boot(months(d, cal["고른블록"]), k=10000); mb = MddBoot(months(d, cal["고른블록"])); yrs = len(d) / 252; rows, D, mc, wd = [], [], {}, {}
    ci = lambda x, q=Q95: [float(x.mean() * 25200 + (c - x.mean() * 25200) * wide) for c in bt.mean_ann(x, q)]
    for (k, c), x in X.items():
        ax, R, base, n, mainf = G[k]; lg = np.log1p(x["ret"]); L = lg.mean(0); q = bt.mean_ann(L); mc[(k, c)] = mb.path(lg); qm = np.percentile(mc[(k, c)], Q95); wd[(k, c)] = worst_draws(x["logs"], dates)
        rows.append(dict(model=m, 축=ax, 규칙=k, N=n, cost=c, 주칸=mainf, 연복리=float((np.exp(L.mean() * 252) - 1) * 100), 연복리하=(np.exp(q[0] / 100) - 1) * 100, 연복리상=(np.exp(q[1] / 100) - 1) * 100, MDD=mddl(lg), MDD하=qm[0], MDD상=qm[1], 투자비중=float(x["expo"].mean() * 100), 회전율=x["trn"], 연물타기=x["nadd"] / yrs, **worst_stats(x["logs"], wd[(k, c)])))
    for (k, c), x in X.items():
        ax, R, base, n, mainf = G[k]
        if base is None:
            continue
        b = X[(base, c)]; l1, l0, kk = matched(x["ret"], x["expo"], b["ret"], b["expo"]); y = (l1 - l0).mean(0); raw = (np.log1p(x["ret"]) - np.log1p(b["ret"])).mean(0); lo, hi = ci(y); la, ha = ci(y, QADJ); rl, rh = ci(raw)
        dq = np.percentile(mb.path(l1) - mb.path(l0), Q95); rm = np.percentile(mc[(k, c)] - mc[(base, c)], Q95); wr = np.percentile(wd[(k, c)] / wd[(base, c)], Q95)
        D.append(dict(model=m, 축=ax, 규칙=k, 기준=base, N=n, cost=c, 주칸=mainf, 이득=float(y.mean() * 25200), 하=lo, 상=hi, 하보정=la, 상보정=ha, 앞반=float(y[half].mean() * 25200), 뒤반=float(y[~half].mean() * 25200), 방어=mddl(l1) - mddl(l0), 방어하=dq[0], 방어상=dq[1],
                      날것차=float(raw.mean() * 25200), 날것하=rl, 날것상=rh, 날것MDD차=mddl(np.log1p(x["ret"])) - mddl(np.log1p(b["ret"])), 날것MDD하=rm[0], 날것MDD상=rm[1], 노출배수=float(kk.mean()), 최악배수하=wr[0], 최악배수상=wr[1]))
    return rows, D


def summ():
    from concurrent.futures import ProcessPoolExecutor
    t0 = time.time(); G = grid(); Z = P.load(NPZ)
    with ProcessPoolExecutor(4) as ex:
        R = list(ex.map(_sum, JUDGE + ("mom_a", "무작위")))
    C, D = pd.DataFrame(sum([x[0] for x in R], [])), pd.DataFrame(sum([x[1] for x in R], []))
    C.round(4).to_csv(P.HERE / "out_cells.csv", index=False, encoding="utf-8", lineterminator="\n"); D.round(4).to_csv(P.HERE / "out_diff.csv", index=False, encoding="utf-8", lineterminator="\n")
    J = verdict(C, D, G); J["견줄것"] = {nm: dict(연복리=float((np.exp(np.log1p(v).mean() * 252) - 1) * 100), MDD=RB.mdd(v)) for nm, v in (("유니버스 동일가중", Z["ew"][S:]), ("지수반반", Z["idx"][S:]))}
    P.dump(J, "out_verdict.json"); print(J["축결론"], J["전체"], J["견줄것"], f"{time.time()-t0:.0f}s")


def verdict(C, D, G):
    """DESIGN §5 그대로."""
    c = C[C.cost == P.MAIN].set_index(["model", "규칙"]); d = D[D.cost == P.MAIN].set_index(["model", "규칙"]); out = {}; lab = {}
    for ax in ("분할", "상한", "물타기"):
        arms = [k for k, v in G.items() if v[0] == ax and v[4]]; res = {}
        for k in arms:
            n = G[k][3]; nb = [x for x in ((3, 10) if ax == "상한" else (5, 20))]; t = {}
            for m in JUDGE:
                x = d.loc[(m, k)]; o = d.loc[(JUDGE[1 - JUDGE.index(m)], k)]; w = c.loc[(m, k), "최악기여"] / c.loc[(m, G[k][2]), "최악기여"]
                a = x.하보정 > 0 or (x.방어하 > 0 and x.이득 >= 0); nbv = [float(d.loc[(m, k.replace(f"n{n}", f"n{q}")), "이득"]) for q in nb]
                t[m] = dict(이득=x.이득, 구간95=[x.하, x.상], 구간보정=[x.하보정, x.상보정], 방어=x.방어, 방어95=[x.방어하, x.방어상], A=bool(a), B=bool(o.이득 > 0), C=bool(x.앞반 > 0 and x.뒤반 > 0), 앞뒤=[x.앞반, x.뒤반], D=all(v > 0 for v in nbv), 이웃=nbv, E=bool(w <= 1.5), 최악기여배수=float(w))
                t[m]["전부"] = all(t[m][z] for z in "ABCDE")
            res[k] = t
        cells = [t[m] for t in res.values() for m in JUDGE]
        if any(z["전부"] for z in cells):
            L = "채택 후보"
        elif all(z["구간95"][1] < 1.0 and z["방어"] < 2.0 for z in cells):
            L = "닫음"
        elif not any(all(t[m]["이득"] > 0 and t[m]["방어"] > 0 for m in JUDGE) for t in res.values()):
            L = "유지"
        else:
            L = "보류"
        out[ax] = res; lab[ax] = L
    v = list(lab.values()); out["축결론"] = lab; out["전체"] = "채택 후보" if "채택 후보" in v else "보류" if "보류" in v else "닫음" if all(x == "닫음" for x in v) else "유지"
    return out


def adds():
    """기준 계좌(70% · 10종목)의 보유 종목이 선에 처음 닿은 다음 날 종가 → 교체일. 같은 기간 유니버스 동일가중과 견준다."""
    Z = P.load(NPZ); r, ew, dates = Z["r"], Z["ew"], Z["dates"]; lr = np.log1p(ew); cs = np.r_[0, np.cumsum(lr)]; rng = np.random.default_rng(RB.SEED); out = []
    groups = {"v30 대리": ("v30 대리",), "lv_e 대리": ("lv_e 대리",), "mom_a": ("mom_a",), "무작위": RAND}; jobs = [(m, "b", P.rule(10, f=.7), o, P.MAIN) for m in MODELS for o in OFFS]; LG = {}
    for (m, _, o, _), ret, expo, trn, log, nadd in P.run_all(NPZ, jobs):
        LG.setdefault(m, []).extend(log)
    for g, ms in groups.items():
        E = {"−5~−10%": [], "−15%": [], "−25%": [], "(견줌) 보유 10일째 아무 종목": []}; npos = 0
        for m in ms:
            for t0, t1, j, *_ in LG[m]:
                npos += 1; end = min(t1, t0 + 40)
                if end - t0 < 40:
                    continue
                cum = np.cumprod(1 + r[t0 + 1:end + 1, j]); last = 40 - P.MIN_LEFT - 1
                hit = {"−5~−10%": np.flatnonzero((cum[:last] <= .95) & (cum[:last] >= .90)), "−15%": np.flatnonzero(cum[:last] <= .85), "−25%": np.flatnonzero(cum[:last] <= .75), "(견줌) 보유 10일째 아무 종목": np.array([9])}
                for k, h in hit.items():
                    if len(h) and Z["buy"][t0 + 1 + h[0] + 1, j]:
                        i = h[0] + 1; t = t0 + 1 + i; fwd = cum[-1] / cum[i] - 1 - P.MAIN; mk = np.exp(cs[end + 1] - cs[t + 1]) - 1; E[k].append((dates[t][:6], fwd * 100, (fwd - mk) * 100, end - t))
        for k, v in E.items():
            mo = np.array([x[0] for x in v]); a = np.array([x[1] for x in v]); e = np.array([x[2] for x in v]); um, gi = np.unique(mo, return_inverse=True); dr = rng.integers(0, len(um), (2000, len(um))); cnt = np.bincount(gi).astype(float)[dr].sum(1)
            q = lambda z: np.percentile(np.bincount(gi, weights=z)[dr].sum(1) / cnt, Q95)
            out.append(dict(목록=g, 선=k, 건수=len(v), 닿은비율=len(v) / npos * 100, 남은날=np.mean([x[3] for x in v]), 수익=a.mean(), 수익하=q(a)[0], 수익상=q(a)[1], 중앙=np.median(a), 시장대비=e.mean(), 시장하=q(e)[0], 시장상=q(e)[1], 하위5퍼=np.percentile(a, 5)))
    o = pd.DataFrame(out).round(3); o.to_csv(P.HERE / "out_adds.csv", index=False, encoding="utf-8", lineterminator="\n"); print(o.to_string())


if __name__ == "__main__":
    {"prep": prep, "check": check, "calib": calib, "sim": sim, "sum": summ, "adds": adds}[sys.argv[1]]()
