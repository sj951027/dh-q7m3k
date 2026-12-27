# -*- coding: utf-8 -*-
"""가짜 자료로 95% 구간이 0 을 얼마나 놓치나(목표 5%) — 라벨 규칙은 안 바꾸고 읽는 데만 쓴다. 진짜 값은 찍지 않는다.
p29·p55a: 종목의 실적 이력을 통째로 다른 종목에 붙인다(종목 안 이어짐은 지킨다). p55b: 같은 날 대조에서 무작위로 뽑은 종목을 사건으로 친다.
사용: python -X utf8 placebo.py <p29|p55a|p55b> --cache <폴더> [--reps 60]"""
import argparse
import common
from common import *
import p29, p55a, p55b


def fast_ci(v, b):
    """tenyr.block_ci 와 같은 추첨(씨앗 7) — 합과 개수로 한꺼번에."""
    rng = np.random.default_rng(tenyr.SEED); u, ix = np.unique(b, return_inverse=True); s = np.bincount(ix, v); n = np.bincount(ix); W = np.array([rng.choice(len(u), len(u)) for _ in range(tenyr.K)]); m = s[W].sum(1) / n[W].sum(1); return np.percentile(m, [2.5, 97.5])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("what", choices=("p29", "p55a", "p55b")); ap.add_argument("--cache", required=True); ap.add_argument("--reps", type=int, default=60); a = ap.parse_args(); M = load(a.cache); rng = np.random.default_rng(11); cnt = {}; w = []
    if a.what == "p29": R = p29.day_rows(M); E0 = p29.new_table(M)[0]
    elif a.what == "p55a": R = p55a.days(M); E0 = earnings(M, "avail_dt")
    else: G = p55b.grid(M, H); allev = p55b.halts(M); ev = allev[allev.clean].reset_index(drop=True)
    for r in range(a.reps):
        if a.what == "p55b": T = p55b.collect(M, G, ev, H, rng=rng, allev=allev)[0]; v = (T.e - T.c).values
        else:
            E = E0.copy(); E["j"] = rng.permutation(len(M.T))[E.j.values]
            T = p29.test(R, *p29.spread(M, E), a="20160501") if a.what == "p29" else p55a.test(R, p55a.known(M, E, "q_op")); v = (T.d40 if a.what == "p29" else T["diff"]).values
        d = T.d.values; mo = np.array([x[:6] for x in d]); q = np.array([quarter(x) for x in d]); w.append(v.mean())
        if r == 0: x, y = fast_ci(v, mo), ci(v, mo); assert np.allclose(x, y, atol=1e-9), (x, y)
        for nm, g in (("전체", d > "0"), ("앞반", d < SPLIT), ("뒷반", d >= SPLIT), ("새 기간", d <= "20230831")):
            for bn, b in (("월", mo), ("분기", q)): lo, hi = fast_ci(v[g], b[g]); c = cnt.setdefault((nm, bn), [0, 0]); c[0] += lo > 0; c[1] += hi < 0
    print(f"{a.what} 가짜 {a.reps}벌 · 평균의 평균 {np.mean(w):+.3f} · 표준편차 {np.std(w):.3f}%p"); print(" · ".join(f"{k[0]}/{k[1]} 블록: 하단>0 {c[0]/a.reps:.0%} · 상단<0 {c[1]/a.reps:.0%}" for k, c in cnt.items()))
