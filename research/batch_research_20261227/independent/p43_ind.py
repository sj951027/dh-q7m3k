# -*- coding: utf-8 -*-
"""P43 독립 재계산 — 코어 밖 52주 고점 근접 깃발과 wu·ld_a 목록의 겹침(개수·비율만 · 수익 계산 없음).
SPEC.md §5 만 보고 새로 짬. 읽기 전용. 실행: OMP_NUM_THREADS=1 python -X utf8 p43_ind.py [wu|ld|all]"""
import os
for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_k] = "1"
import sqlite3, sys, time, warnings
from multiprocessing import Pool
from pathlib import Path
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO)); sys.path.insert(0, str(REPO / "research"))
from lib import tenyr
SP = Path(r"C:/Users/SAMSUNG/AppData/Local/Temp/claude/s/010207700276/scratchpad")
BAD = {"052670", "084440"}; END = "20260911"


def load():
    z = np.load(SP / "px10y.npz"); D = z["D"].astype(str); T = z["T"].astype(str)
    assert D[-1] <= END
    meta = pd.read_pickle(SP / "meta.pkl").set_index("ticker").reindex(T)
    mk = meta.market.values; nm = meta.name.fillna("").values
    keep = np.array([(t not in BAD) and tenyr._is_universe(t, m, n) for t, m, n in zip(T, mk, nm)])
    C = z["close"][:, keep]; C = np.where(C > 0, C, np.nan); V = z["volume"][:, keep]
    return dict(D=D, T=T[keep], mk=mk[keep].astype(str), C=C, V=V, kospi=z["kospi"], kosdaq=z["kosdaq"])


def flag_frame(P, days):
    """days(행 번호)마다 가드·코어·U·깃발 불리언 행."""
    C, V = P["C"], P["V"]
    r = np.full_like(C, np.nan); r[1:] = C[1:] / C[:-1] - 1
    vol60 = pd.DataFrame(r).rolling(60, min_periods=45).std().values[days]; del r
    amt = pd.DataFrame(C * V).rolling(20, min_periods=15).mean().values[days]
    hi = pd.DataFrame(C).rolling(252, min_periods=200).max().values[days]
    out = {}
    for k, i in enumerate(days):
        g = (C[i] >= 1000) & (V[i] > 0) & (amt[k] >= 5e8) & np.isfinite(vol60[k])
        pr = pd.Series(np.where(g, vol60[k], np.nan)).rank(pct=True).values
        core = g & (pr <= 0.30); u = g & ~core
        near = np.where(u, C[i] / hi[k], np.nan); fin = np.isfinite(near)
        fl = fin & (near >= np.nanquantile(near[fin], 0.80)) if fin.any() else np.zeros_like(u)
        out[P["D"][i]] = (g, core, u, fl)
    return out


def tally(lists, F, pos):
    """lists: {날: [종목]} → 날별 개수."""
    rows = []
    for d, L in lists.items():
        g, core, u, fl = F[d]; j = [pos[t] for t in L if t in pos]
        ng, nc, nu, nf = (int(a[j].sum()) for a in (g, core, u, fl))
        rows.append(dict(d=d, n=len(L), out_uni=len(L) - len(j), out=len(L) - ng, core=nc, u_no=nu - nf, hit=nf, inU=nu, inG=ng,
                         F=int(fl.sum()), U=int(u.sum()), G=int(g.sum())))
    return pd.DataFrame(rows)


def report(name, R):
    n, hit = R.n.sum(), R.hit.sum()
    eU = (R.inU * R.F / R.U).sum(); eG = (R.inG * R.F / R.G).sum()
    share = hit / n * 100; mU = hit / eU if eU > 0 else np.nan; mG = hit / eG if eG > 0 else np.nan
    lab = "많이 겹침" if share >= 50 else ("거의 따로" if hit == 0 or mU < 1.5 else "일부 겹침")   # 겹침 0 이면 배수가 0/0 이어도 거의 따로(선택)
    ds = R.hit / R.n * 100
    print(f"{name:22s} 날 {len(R):3d} 목록 {n:5d} 겹침 {hit:4d} 깃발비율 {share:6.2f}% 깃발중목록 {hit/R.F.sum()*100:5.2f}% "
          f"배수U {mU:5.3f} 배수G {mG:5.3f} | 밖 {R.out.sum()/n*100:5.1f} (유니버스밖 {R.out_uni.sum()}) 코어 {R.core.sum()/n*100:5.1f} "
          f"깃발아님 {R.u_no.sum()/n*100:5.1f} 깃발 {share:5.1f} | 날별 중앙 {ds.median():.1f} 범위 {ds.min():.1f}~{ds.max():.1f} | {lab}", flush=True)


def wu(P):
    con = sqlite3.connect(f"{(REPO/'history.db').as_uri()}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
    w = pd.read_sql("SELECT model_id, run_id, market, ticker, wu_rank FROM wu_scores WHERE run_id<='20260911' AND wu_rank IS NOT NULL", con); con.close()
    di = {d: i for i, d in enumerate(P["D"])}; runs = sorted(w.run_id.unique())
    print("시세 날짜에 없는 run:", [r for r in runs if r not in di])
    runs = [r for r in runs if r in di]; w = w[w.run_id.isin(runs)]
    F = flag_frame(P, [di[r] for r in runs]); pos = {t: k for k, t in enumerate(P["T"])}
    print("깃발/날 중앙", np.median([f[3].sum() for f in F.values()]), "U", np.median([f[2].sum() for f in F.values()]), "가드", np.median([f[0].sum() for f in F.values()]))
    for asc in (True, False):
        print("== 동률은 종목코드", "오름차순(주)" if asc else "내림차순(민감도)")
        s = w.sort_values(["model_id", "run_id", "wu_rank", "ticker"], ascending=[True, True, True, asc])
        for m, g in s.groupby("model_id"):
            report(f"{m} 통합50", tally({d: x.ticker.tolist()[:50] for d, x in g.groupby("run_id", sort=True)}, F, pos))
            t = g.groupby(["run_id", "market"], sort=False).head(10)
            for mk in (None, "KOSPI", "KOSDAQ"):
                q = t if mk is None else t[t.market == mk]
                report(f"{m} 시장별10 {mk or '합'}", tally({d: x.ticker.tolist() for d, x in q.groupby("run_id", sort=True)}, F, pos))
    print("sv_b 행(~9/11):", int((w.model_id == "sv_b").sum()))


_P = None
def _init():
    global _P
    _P = load()


def _anchor(i):
    import lead_observe as lo
    s = slice(i - lo.LOOKBACK, i + 1); C, V = _P["C"][s], _P["V"][s]
    p = dict(dates=_P["D"][s], tick=_P["T"], close=C, vol=V, shares=np.full_like(C, np.nan),
             susp=(~(V > 0)).astype(float), mk=_P["mk"],
             kospi=pd.Series(_P["kospi"][s]).ffill().values, kosdaq=pd.Series(_P["kosdaq"][s]).ffill().values)
    a, b, m = lo.select(p, lo.compute(p), lo.LOOKBACK)
    return _P["D"][i], [r["ticker"] for r in a], [r["ticker"] for r in b], m["cap_applied"], m["n_universe"]


def ld(P):
    D = P["D"]; first = [i for i in range(len(D)) if i == 0 or D[i][:6] != D[i - 1][:6]]
    A = [i for i in first if i >= 330 and "20160601" <= D[i] <= END]
    t0 = time.time()
    with Pool(2, initializer=_init) as pool:
        res = pool.map(_anchor, A, chunksize=4)
    print(f"앵커 {len(A)} ({D[A[0]]}~{D[A[-1]]}) · {time.time()-t0:.0f}s · 그룹상한 적용 {sum(r[3] for r in res)} · 목록 길이 {set(len(r[1]) for r in res)} {set(len(r[2]) for r in res)} · 유니버스 중앙 {np.median([r[4] for r in res])}")
    F = flag_frame(P, A); pos = {t: k for k, t in enumerate(P["T"])}
    for nm, k in (("ld_a 20", 1), ("ld_ctl_amt 20", 2)):
        R = tally({r[0]: r[k] for r in res}, F, pos); report(nm, R)
        report(nm + " ~2020", R[R.d < "20210101"]); report(nm + " 2021~", R[R.d >= "20210101"])


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    P = load(); print("정리 유니버스", len(P["T"]))
    if what in ("wu", "all"): wu(P)
    if what in ("ld", "all"): ld(P)
