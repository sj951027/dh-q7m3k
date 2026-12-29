# -*- coding: utf-8 -*-
"""0. 구간 눈금 맞추기(DESIGN §4) — 무작위 점수만 쓴다. 실제 od_c·er60 점수의 수익은 여기서 계산하지 않는다.
쓰는 법: s0_calib.py S|L   → out_s0_<판>.json (방법 고르기) · 무작위 바구니의 분포(자리바꿈 백분위용)는 임시 폴더."""
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from scipy.signal import lfilter
from scipy.stats import rankdata

import lib_od as O

REP, START, WORK = 400, 252, 7
KEEP = {"빠른 난수(od_c 만큼)": .25, "느린 난수(er60 만큼)": .55}


def prep(kind):
    D = O.build(kind); f20, f40 = O.fwd(D, 20), O.fwd(D, 40); A = []
    for i in range(START, f20["last"]):
        row = []
        for m in (True, False):
            j = np.flatnonzero(D["sel"][i] & (D["kospi"] == m)); y = f20["ic"][i, j]; ok = np.isfinite(y); ry = None
            if ok.sum() >= 20:
                ry = rankdata(y[ok]); ry = (ry - ry.mean()) / ry.std()
            b = f40["bk"][i, j] if i < f40["last"] else None
            all_ = np.flatnonzero(D["rng"][i] & (D["kospi"] == m)); base = np.nanmean(f40["bk"][i, all_]) if b is not None and np.isfinite(f40["bk"][i, all_]).any() else np.nan
            row.append((j, ok, ry, b, base))
        A.append(row)
    return D["dates"], D["od"].shape, A, f20["last"], f40["last"]


def noise(shape, phi, seed):
    r = np.random.default_rng(seed); e = r.standard_normal((shape[0] - START + 60, shape[1]), dtype=np.float32)
    return lfilter([1.0], [1.0, -phi], e, axis=0)[60:]


def keep5(Z, A):
    L = [set(np.concatenate([j[np.argsort(-Z[a][j])[:10]] for j, *_ in A[a]])) for a in range(0, len(A) - 5, 1)]
    return np.mean([len(L[a] & L[a + 5]) / max(1, len(L[a])) for a in range(0, len(L) - 5, 7)])


def one(arg):
    seed, phi = arg; Z = noise(SH, phi, seed); ic = np.full(len(AA), np.nan); bk = ic.copy()
    for a, row in enumerate(AA):
        c, b_ = [], []
        for j, ok, ry, b, base in row:
            z = Z[a][j]
            if ry is not None:
                rx = np.argsort(np.argsort(z[ok])).astype(float); c.append(((rx - rx.mean()) / rx.std() * ry).mean())
            if b is not None:
                y = b[np.argsort(-z)[:10]]
                if np.isfinite(y).any():
                    b_.append(np.nanmean(y) - base)
        if len(c) == 2:
            ic[a] = np.mean(c)
        if len(b_) == 2:
            bk[a] = np.mean(b_)
    G = O.groups(DT, np.arange(START, START + len(AA))); r = {}
    for n, v in (("ic20", ic), ("bk40", bk)):
        M = dict(O.METHODS, **{"iid": lambda v, G: O.boot_iid(v, 1000), "주 블록": lambda v, G: O.boot_block(v, G["week"], 1000)})
        r[n] = dict(mean=float(np.nanmean(v)), ci={k: tuple(map(float, f(v, G))) for k, f in M.items()})
    return r


def init(kind):
    global DT, SH, AA
    DT, SH, AA, *_ = prep(kind)


if __name__ == "__main__":
    kind = sys.argv[1]; init(kind); out = dict(panel=kind, rep=REP, scores={}); phis = {}
    for n, k in KEEP.items():                                  # 유지율이 맞는 이어짐 정도를 찾는다(수익 안 씀)
        lo, hi = .5, .999
        for _ in range(9):
            p = (lo + hi) / 2; lo, hi = (p, hi) if keep5(noise(SH, p, 99), AA) < k else (lo, p)
        phis[n] = (lo + hi) / 2
    with ProcessPoolExecutor(WORK, initializer=init, initargs=(kind,)) as ex:
        for q, (n, p) in enumerate(phis.items()):
            R = list(ex.map(one, [(1000 * (q + 1) + s, p) for s in range(REP)], chunksize=5)); d = {}
            for v in ("ic20", "bk40"):
                d[v] = {m: dict(false=float(np.mean([r[v]["ci"][m][0] > 0 or r[v]["ci"][m][1] < 0 for r in R])), width=float(np.mean([r[v]["ci"][m][1] - r[v]["ci"][m][0] for r in R]))) for m in R[0][v]["ci"]}
                d[v]["무작위 평균값"] = dict(mean=float(np.mean([r[v]["mean"] for r in R])), sd=float(np.std([r[v]["mean"] for r in R])), q=[float(x) for x in np.percentile([r[v]["mean"] for r in R], [2.5, 50, 97.5])])
            out["scores"][n] = dict(phi=p, **d)
    worst = {m: max(out["scores"][n][v][m]["false"] for n in phis for v in ("ic20", "bk40")) for m in O.METHODS}
    width = {m: np.mean([out["scores"][n][v][m]["width"] / out["scores"][n][v]["연도 묶음 t"]["width"] for n in phis for v in ("ic20", "bk40")]) for m in O.METHODS}
    good = [m for m in O.METHODS if worst[m] <= .07]; out["worst_false"] = worst; out["rel_width"] = width
    out["chosen"] = min(good, key=lambda m: width[m]) if good else min(worst, key=worst.get)
    O.dump(out, f"out_s0_{kind}.json")
    print(kind, "고른 방법:", out["chosen"]); print(" 최악 헛잡음", {k: round(v, 3) for k, v in worst.items()}); print(" 폭(연도=1)", {k: round(float(v), 2) for k, v in width.items()})
    for n in phis:
        print(" ", n, round(phis[n], 3), {v: {m: x.get("false") for m, x in out["scores"][n][v].items() if "false" in x} for v in ("ic20", "bk40")}, {v: out["scores"][n][v]["무작위 평균값"] for v in ("ic20", "bk40")})
