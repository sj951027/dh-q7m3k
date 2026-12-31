# -*- coding: utf-8 -*-
"""본계산. 쓰는 법: s1_main.py prep | calib | L | R
prep  = 순위표 만들기(수익 요약 없음) · calib = 무작위 점수로 구간 눈금(실제 점수의 수익은 안 봄) · L = 11년 대리(판단) · R = 실제 목록(참고)."""
import itertools
import sys
import time

import numpy as np
import pandas as pd

import lib_rb as B


def prep():
    B.CACHE.mkdir(parents=True, exist_ok=True); t0 = time.time()
    f, market, ix, dl, bad = B.panel_L(); r, buy, sell, nerr, err, last = B.market_arrays(f, dl); T, X = B.scores_L(f, market)
    dates = np.array(f["close"].index); I = ix.pivot_table(index="date", columns="series", values="close").reindex(dates).ffill().pct_change().fillna(0)
    np.savez(B.CACHE / "L.npz", r=r, buy=buy, sell=sell, dates=dates, tick=np.array(f["close"].columns), err=err, last=last, dl=dl, ew=B.bench(r, X["U"], last), ewlow=B.bench(r, X["low"], last), ewos=B.bench(r, X["a30"], last),
             idx=I[["KOSPI", "KOSDAQ"]].mean(axis=1).values, low=X["low"], a30=X["a30"], **{"T_" + k: v for k, v in T.items()}, **{"P_" + k: X["a30"] if k.startswith("v30") else X["low"] for k in T})
    info = dict(종목=int(r.shape[1]), 폐지종목=int(dl.sum()), 뺀종목=bad, 첫날=dates[B.START], 끝날=dates[-1], 오류칸=nerr,
                하루후보중앙={"v30 대리": float(np.median(X["a30"][B.START:].sum(1))), "저변동·모멘텀": float(np.median(X["low"][B.START:].sum(1)))},
                목록이100개못채운날={k: int((v[B.START:, -1] < 0).sum()) for k, v in T.items()})
    B.dump(info, "out_prep.json"); print(info, f"{time.time()-t0:.0f}s")


def months(d, how="month"):
    return np.array([x[:6] if how == "month" else x[:4] + "Q" + str((int(x[4:6]) - 1) // 3) if how == "quarter" else pd.Timestamp(x).strftime("%G%V") for x in d])


def calib(reps=200):
    """무작위 점수(하루 자기상관 0.95) — 비용 전 '버퍼×3 − 맞춤'이 0 을 벗어나는 비율. 시작 날 하나."""
    z = np.load(B.CACHE / "L.npz", allow_pickle=True); low = z["low"]; S = B.START; TT = {}; rng = np.random.default_rng(1)
    out = {}; d = z["dates"][S:]
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(12, initializer=B._init, initargs=(str(B.CACHE / "L.npz"),)) as ex:
        D = np.array(list(ex.map(_cal, range(reps), chunksize=4)))
    for how in ("month", "quarter"):
        b = B.Boot(months(d, how)); ci = np.array([b.mean_ann(x) for x in D]); m = D.mean(1) * 25200; h = (ci[:, 1] - ci[:, 0]) / 2
        need = np.percentile(np.abs(m - m.mean()) / h, 95)
        out[how] = dict(헛잡음=float(((ci[:, 0] > 0) | (ci[:, 1] < 0)).mean()), 평균=float(m.mean()), 표준편차=float(m.std()), 폭절반=float(h.mean()), 폭배수=float(max(1, need)), 가운데맞춘헛잡음=float((np.abs(m - m.mean()) > h).mean()))
    ok = [h for h in ("month", "quarter") if out[h]["헛잡음"] <= .07]; out["고른블록"] = ok[0] if ok else "quarter"; out["배수"] = 1.0 if ok else out["quarter"]["폭배수"]; out["벌수"] = reps
    B.dump(out, "out_calib.json"); print(out)


def _cal(s):
    from scipy.signal import lfilter
    low = B._G["low"]; e = np.random.default_rng(1000 + s).standard_normal(low.shape, dtype=np.float32); Z = lfilter([1.0], [1.0, -.95], e, axis=0)
    T = B.order(np.where(low, Z, np.nan)); G = B._G; x = [np.log1p(B.simulate(G["r"], G["buy"], G["sell"], T, 10, m, 20, 0, 0.0)[0][B.START:]) for m in (3, 1)]
    return x[0] - x[1]


def summarize(R, d, block, wide, ks, models, tag, bench):
    """칸마다 한 줄 + 짝 차이."""
    n0 = len(d); boot = B.Boot(months(d, block)); half = d < "20210101"; A = {}
    for a, ret, trn, fee, tot, why, hd in R:
        A.setdefault(a[:4] + (a[5],), []).append((ret[-n0:], trn, fee, tot, why, hd))
    rows, L = [], {}
    for key, v in A.items():
        X = np.array([x[0] for x in v]); lg = np.log1p(X); L[key] = lg.mean(0); cagr = (np.exp(lg.mean(1) * 252) - 1) * 100; q = boot.mean_ann(L[key]); sh = boot.sharpe(X)
        w = np.array([x[4] for x in v]).sum(0)
        rows.append(dict(model=key[0], N=key[1], rule=key[2], k=key[3], cost=key[4], 회전율=np.mean([x[1] for x in v]) * 100, 연비용=np.mean([x[2] for x in v]) * 100, 비용합=np.mean([x[3] for x in v]) * 100,
                         연수익=cagr.mean(), 연수익하=(np.exp(q[0] / 100) - 1) * 100, 연수익상=(np.exp(q[1] / 100) - 1) * 100, 시작날최저=cagr.min(), 시작날최고=cagr.max(), MDD=np.mean([B.mdd(x) for x in X]), 최악MDD=min(B.mdd(x) for x in X),
                         샤프=np.mean([B.sharpe(x) for x in X]), 샤프하=np.percentile(sh, 2.5), 샤프상=np.percentile(sh, 97.5), 보유일=np.nanmean([x[5] for x in v]), 점검보유=int(w[2]), 청산=int(w[0]), 목록이탈청산=int(w[1])))
    D = []
    ci = lambda x, q=(2.5, 97.5): [float(x.mean() * 25200 + (c - x.mean() * 25200) * wide) for c in boot.mean_ann(x, q)]
    for (m, n, rule, k, c), x in L.items():
        for base, bk in (("맞춤", (m, n, "맞춤", k, c)), ("전량", (m, n, "전량", k, c)), ("전량40", (m, n, "전량", 40, c))):
            if bk not in L or bk == (m, n, rule, k, c):
                continue
            y = x - L[bk]; lo, hi = ci(y); l2, h2 = ci(y, (5 / 6, 100 - 5 / 6))
            D.append(dict(model=m, N=n, rule=rule, k=k, cost=c, base=base, 차=float(y.mean() * 25200), 하=lo, 상=hi, 하98=l2, 상98=h2, 앞반=float(y[half].mean() * 25200) if half.any() else None, 뒤반=float(y[~half].mean() * 25200)))
        for nm, bv in bench.items():
            y = x - np.log1p(bv); lo, hi = ci(y); D.append(dict(model=m, N=n, rule=rule, k=k, cost=c, base=nm, 차=float(y.mean() * 25200), 하=lo, 상=hi))
    bm = {nm: dict(연수익=float((np.exp(np.log1p(v).mean() * 252) - 1) * 100), MDD=B.mdd(v), 샤프=B.sharpe(v)) for nm, v in bench.items()}
    pd.DataFrame(rows).round(4).to_csv(B.HERE / f"out_{tag}_cells.csv", index=False, encoding="utf-8", lineterminator="\n"); pd.DataFrame(D).round(4).to_csv(B.HERE / f"out_{tag}_diff.csv", index=False, encoding="utf-8", lineterminator="\n")
    B.dump(bm, f"out_{tag}_bench.json"); return pd.DataFrame(rows), pd.DataFrame(D), bm


def main_L():
    t0 = time.time(); p = str(B.CACHE / "L.npz"); z = np.load(p, allow_pickle=True); S = B.START; cal = __import__("json").loads((B.HERE / "out_calib.json").read_text(encoding="utf-8"))
    models = ("v30 대리", "lv_e 대리", "mom_a")
    jobs = [(m, n, r, k, int(o * k / B.NOFF), c, S) for m, n, r, k, o, c in itertools.product(models, B.NS, B.RULES, B.KS, range(B.NOFF), B.COSTS)]
    R = B.run_all(p, jobs); print("모의", len(R), f"{time.time()-t0:.0f}s")
    C, D, bm = summarize(R, z["dates"][S:], cal["고른블록"], cal["배수"], B.KS, models, "L", {"동일가중": z["ew"][S:], "과매도40+ 동일가중": z["ewos"][S:], "저변동 문 동일가중": z["ewlow"][S:], "지수반반": z["idx"][S:]})
    J = verdict(C, D); B.dump(J, "out_L_verdict.json"); print(bm); print(__import__("json").dumps(J, ensure_ascii=False, indent=1, default=str)); print(f"{time.time()-t0:.0f}s")


def verdict(C, D):
    """DESIGN §5 그대로."""
    out = {}
    for m in C.model.unique():
        c = C[(C.model == m) & (C.cost == B.MAIN) & (C.N == 10)].set_index(["rule", "k"]); d = D[(D.model == m) & (D.cost == B.MAIN) & (D.N == 10)]; g = lambda rule, k, b: d[(d.rule == rule) & (d.k == k) & (d.base == b)].iloc[0]
        p = g("버퍼×3", 20, "맞춤"); nb = [g(r, k, "맞춤").차 for r in ("버퍼×2", "버퍼×3", "버퍼×5") for k in (5, 10, 20)]; e = g("버퍼×3", 20, "전량40"); f = g("버퍼×3", 20, "동일가중"); dm = c.loc[("버퍼×3", 20), "MDD"] - c.loc[("맞춤", 20), "MDD"]
        t = dict(주칸차=p.차, 주칸95=[p.하, p.상], 주칸98=[p.하98, p.상98], A=p.하98 > 0, B=sum(x > 0 for x in nb) >= 7, B_수=sum(x > 0 for x in nb), C=p.앞반 > 0 and p.뒤반 > 0, 앞반=p.앞반, 뒤반=p.뒤반, D=dm > -2, MDD차=dm, E=e.차 > 0, E_차=e.차, E95=[e.하, e.상], F=f.차 >= 0, F_차=f.차, F95=[f.하, f.상])
        t["전부"] = all(t[x] for x in "ABCDEF"); t["점값어긋남"] = not (p.차 > 0 and t["E"] and t["F"]); out[m] = t
    out["결론"] = "채택 후보" if any(v["전부"] for v in out.values()) else "닫음" if all(v["점값어긋남"] for v in out.values()) else "보류"
    return out


def main_R():
    """실제 동결 목록 — 점수 run_id < 20261104, 시세 ≤ 20261103. 다섯 달이라 참고만."""
    o = B.ro(B.DATA / "ohlcv.db"); px = pd.read_sql("SELECT ticker,date,open,high,low,close,volume FROM daily_ohlcv WHERE date>='20260501' AND date<=? AND close>0", o, params=(B.LOCK,)); o.close(); assert px.date.max() <= B.LOCK
    f = {c: B.piv(px, c) for c in ("open", "high", "low", "close", "volume")}; r, buy, sell, nerr, err, last = B.market_arrays(f, None); dates = np.array(f["close"].index); tick = {t: i for i, t in enumerate(f["close"].columns)}
    h = B.ro(B.REPO / "history.db"); Q = {"v30": "SELECT run_id,ticker,final_score_v3 s FROM v3_scores WHERE model_id='v30' AND run_id<'20261104' AND final_score_v3>-900", "lv_e": "SELECT run_id,ticker,lowvol_score s FROM lowvol_scores WHERE model_id='lv_e' AND run_id<'20261104' AND lowvol_score IS NOT NULL",
                                          "mom_a": "SELECT run_id,ticker,lowvol_score s FROM lowvol_scores WHERE model_id='mom_a' AND run_id<'20261104' AND lowvol_score IS NOT NULL"}
    Ts, Ps, firsts = {}, {}, []
    for m, q in Q.items():
        s = pd.read_sql(q, h); s["run_id"] = s.run_id.astype(str); assert s.run_id.max() < "20261104"; s["j"] = s.ticker.astype(str).map(tick); s = s.dropna(subset=["j"]).sort_values(["run_id", "s", "ticker"], ascending=[True, False, True])
        T = np.full((len(dates), B.DEPTH), -1, np.int32); g = {k: v.j.values.astype(int) for k, v in s.groupby("run_id")}; cur = None; P = np.zeros((len(dates), len(tick)), bool)
        for i, d in enumerate(dates):
            cur = g.get(d, cur)
            if cur is not None:
                T[i, :len(cur[:B.DEPTH])] = cur[:B.DEPTH]; P[i, cur] = True
        Ts[m] = T; Ps[m] = P; firsts.append(min(g))
    h.close(); start = int(np.searchsorted(dates, max(firsts + ["20260606"]))); p = B.CACHE / "R.npz"; np.savez(p, r=r, buy=buy, sell=sell, dates=dates, **{"T_" + k: v for k, v in Ts.items()}, **{"P_" + k: v for k, v in Ps.items()})
    jobs = [(m, n, ru, k, int(q * k / B.NOFF), c, start) for m, n, ru, k, q, c in itertools.product(Ts, B.NS, B.RULES, (5, 10, 20), range(B.NOFF), (0.0, B.MAIN, 0.01))]
    U = (f["close"].values >= 1000) & (np.nan_to_num(f["volume"].values) > 0); R = B.run_all(str(p), jobs); C, D, bm = summarize(R, dates[start:], "week", 1.0, (5, 10, 20), list(Ts), "R", {"동일가중": B.bench(r, U, last, start=start)[start:]})
    # 대리와 실제 목록이 얼마나 같은가(같은 날 상위 10·50 겹침)
    z = np.load(B.CACHE / "L.npz", allow_pickle=True); Ld = {d: i for i, d in enumerate(z["dates"])}; lt = z["tick"]; rt = np.array(f["close"].columns); ov = {}
    for a, b in (("v30", "v30 대리"), ("lv_e", "lv_e 대리"), ("mom_a", "mom_a")):
        for n in (10, 50):
            w = [len(set(rt[x[x >= 0]]) & set(lt[y[y >= 0]])) / n for i, d in enumerate(dates) if i >= start and d in Ld for x, y in [(Ts[a][i, :n], z["T_" + b][Ld[d], :n])]]; ov[f"{a} 상위{n}"] = float(np.mean(w))
    B.dump(dict(첫날=dates[start], 끝날=dates[-1], 거래일=len(dates) - start, 오류칸=nerr, 대리겹침=ov, bench=bm), "out_R_info.json"); print(dates[start], dates[-1], len(dates) - start, ov, bm)


if __name__ == "__main__":
    {"prep": prep, "calib": calib, "L": main_L, "R": main_R}[sys.argv[1]]()
