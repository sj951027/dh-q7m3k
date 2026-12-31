# -*- coding: utf-8 -*-
"""감도(결과를 본 뒤 더함 · 결론 규칙에 안 씀): 폐지 종목 끝값 −50·−90% · 끝 날 2026-09-11 · 해마다의 차 · 이웃 종목 수 · 거래정지로 묶인 자리."""
import itertools
import sys

import numpy as np

import lib_rb as B
from s1_main import months

MOD = ("v30 대리", "lv_e 대리", "mom_a"); CELL = (("맞춤", 20), ("버퍼×3", 20), ("전량", 40), ("버퍼×3", 40), ("맞춤", 40))


def run(tag, path, d, end=None):
    jobs = [(m, 10, r, k, int(o * k / B.NOFF), B.MAIN, B.START) for m, (r, k), o in itertools.product(MOD, CELL, range(B.NOFF))]; L = {}
    for a, ret, *_ in B.run_all(path, jobs, 4):
        L.setdefault((a[0], a[2], a[4 - 1]), []).append(np.log1p(ret[B.START:]))
    ok = d <= (end or B.LOCK); bt = B.Boot(months(d[ok])); out = {}
    for m in MOD:
        g = {c: np.mean(L[(m,) + c], 0)[ok] for c in CELL}
        for n, x in (("버퍼×3−맞춤 k20", g[CELL[1]] - g[CELL[0]]), ("버퍼×3−맞춤 k40", g[CELL[3]] - g[CELL[4]]), ("버퍼×3 k20 − 전량 k40", g[CELL[1]] - g[CELL[2]])):
            out[f"{m} | {n}"] = [round(float(x.mean() * 25200), 2)] + [round(v, 2) for v in bt.mean_ann(x)]
        if tag == "기본":
            out[f"{m} | 해마다 버퍼×3−맞춤 k20"] = {y: round(float(x_.sum() * 100), 2) for y in np.unique([q[:4] for q in d]) for x_ in [(g[CELL[1]] - g[CELL[0]])[np.array([q[:4] == y for q in d])]]}
    return out


def near(path, d):
    """주 칸(20일 · 버퍼×3 − 맞춤)을 이웃 종목 수로 옮기면."""
    NN = (5, 6, 8, 10, 12, 15, 20, 30); jobs = [(m, n, r, 20, o * 4, B.MAIN, B.START) for m in MOD for n in NN for r in ("맞춤", "버퍼×3") for o in range(B.NOFF)]; L = {}
    for a, ret, *_ in B.run_all(path, jobs, 6):
        L.setdefault(a[:3], []).append(np.log1p(ret[B.START:]))
    bt = B.Boot(months(d)); g = lambda m, n: np.mean(L[m, n, "버퍼×3"], 0) - np.mean(L[m, n, "맞춤"], 0)
    return {f"{m} | {n}종목": [round(float(g(m, n).mean() * 25200), 2)] + [round(v, 2) for v in bt.mean_ann(g(m, n))] for m in MOD for n in NN}


def stuck(z, m, n=10, k=20):
    """팔려고 했지만 거래가 없어 못 판 자리의 비율(%) — 맞춤, 첫 시작 날."""
    T, buy, sell = z["T_" + m], z["buy"], z["sell"]; held, want, buys, w, tot = set(), set(), None, 0, 0
    for t in range(B.START, len(T)):
        out = {j for j in want & held if sell[t, j]}; held -= out; want -= out
        if buys is not None:
            held |= {j for j in [j for j in buys if j not in held][:n - len(held)] if buy[t, j]}; buys = None
        w += len(want & held); tot += len(held)
        if (t - B.START) % k == 0:
            top = [int(j) for j in T[t][:n] if j >= 0]; want = held - set(top); buys = [j for j in top if j not in held]
    return round(w / tot * 100, 1)


if __name__ == "__main__":
    z = dict(np.load(B.CACHE / "L.npz", allow_pickle=True)); d = z["dates"][B.START:]; n = len(z["r"]); out = {"기본": run("기본", str(B.CACHE / "L.npz"), d), "끝 20260911": run("e", str(B.CACHE / "L.npz"), d, "20260911")}
    ended = np.flatnonzero(z["dl"] & (z["last"] < n - 1)); out["시세가 끝난 폐지 종목 수"] = int(len(ended))
    for h in (.5, .9):
        r = z["r"].copy(); r[z["last"][ended], ended] = (1 + r[z["last"][ended], ended]) * (1 - h) - 1; p = B.CACHE / f"L_h{int(h*100)}.npz"; np.savez(p, **{k: v for k, v in z.items() if k in ("buy", "sell") or k.startswith("T_")}, r=r); out[f"폐지 끝값 −{int(h*100)}%"] = run("h", str(p), d)
    out["이웃 종목 수"] = near(str(B.CACHE / "L.npz"), d); out["못 팔고 묶인 자리 %"] = {m: stuck(z, m) for m in MOD}
    B.dump(out, "out_sens.json")
    for k, v in out.items():
        print(k, v if not isinstance(v, dict) else ""); [print("   ", a, b) for a, b in v.items()] if isinstance(v, dict) else None
