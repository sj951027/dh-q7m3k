# -*- coding: utf-8 -*-
"""계좌 모의를 손으로 계산한 작은 예와 맞춘다."""
import sys
sys.dont_write_bytecode = True
import numpy as np

import lib_ps as P

D = P.RB.DEPTH


def base(days=60, m=4, L=(0, 1)):
    T = np.full((days, D), -1, np.int32); T[:, :len(L)] = L; return np.zeros((days, m)), np.ones((days, m), bool), np.ones((days, m), bool), T


def nav(x):
    return np.cumprod(1 + x[0])


def test_split():
    r, b, s, T = base(); r[3, 0] = .10                                        # 1일에 절반, 6일에 절반
    x = P.simulate(r, b, s, T, P.rule(1, split=2, gap=5), 0, 0.0, start=0); assert np.isclose(nav(x)[5], 1.05) and np.isclose(x[1][5], .55 / 1.05) and np.isclose(x[1][6], 1.0)
    y = P.simulate(r, b, s, T, P.rule(1), 0, 0.0, start=0); assert np.isclose(nav(y)[5], 1.10)
    z = P.simulate(r * 0, b, s, T, P.rule(1, split=3, gap=5), 0, .01, start=0); assert np.isclose(nav(z)[20], 1 / 1.005)             # 나눠 사도 수수료 합은 같다


def test_cap():
    r, b, s, T = base(L=(0, 1)); x = P.simulate(r, b, s, T, P.rule(2, cap=.10), 0, 0.0, start=0); assert np.isclose(x[1][10], .20)      # 두 종목 × 10%, 나머지 현금
    r[2, 0] = 1.0; x = P.simulate(r, b, s, T, P.rule(2, cap=.10, trim=True), 0, 0.0, start=0); n5 = 1.1
    assert np.isclose(x[1][2], .30 / 1.1) and np.isclose(x[1][6], (.11 + .10) / n5)                                                     # 5일 점검 → 6일에 10% 로 깎음


def test_brake_and_deep():
    r, b, s, T = base(L=(0,)); r[2, 0] = -.07; r[5, 0] = -.10; r[8, 0] = .20                                                             # −7% → −16.3% → 회복
    on = P.simulate(r, b, s, T, P.rule(1, f=.5, lv=P.LV_ON, limit=.10), 0, 0.0, start=0); assert on[4] == 1
    n2 = 1 - .035; add = min(.25, .10 * n2); v = (.465 + add) * .9; assert np.isclose(nav(on)[5], n2 - (.465 + add) * .1) and np.isclose(nav(on)[8], nav(on)[7] + v * .2)
    deep = P.simulate(r, b, s, T, P.rule(1, f=.5, lv=P.LV_DEEP), 0, 0.0, start=0); assert deep[4] == 2 and np.isclose(nav(deep)[8], n2 - .0715 + ((.465 + .25) * .9 + .25) * .2)
    r2 = np.zeros_like(r); r2[2, 0] = -.12; assert P.simulate(r2, b, s, T, P.rule(1, f=.5, lv=P.LV_ON, limit=.10), 0, 0.0, start=0)[4] == 0      # 한 번에 −12% 면 브레이크
    assert P.simulate(r2, b, s, T, P.rule(1, f=.5, lv=P.LV_DEEP), 0, 0.0, start=0)[4] == 1
    r3 = np.zeros_like(r); r3[33, 0] = -.07; assert P.simulate(r3, b, s, T, P.rule(1, f=.5, lv=P.LV_ON), 0, 0.0, start=0)[4] == 0               # 교체 10일 안쪽이면 안 산다


def test_spread_same_money():
    r, b, s, T = base(L=(0, 1)); r[2, 0] = -.07; R = dict(f=.5, lv=P.LV_ON)
    a, c = (P.simulate(r, b, s, T, P.rule(2, spread=z, **R), 0, 0.0, start=0) for z in (False, True)); assert np.isclose(a[1][10], c[1][10]) and a[4] == c[4] == 1


def test_books_balance():
    g = np.random.default_rng(3); r = g.normal(0, .03, (400, 30)); b, s = g.random(r.shape) > .05, g.random(r.shape) > .05; T = np.array([g.permutation(30) for _ in range(400)]); T = np.hstack([T, np.full((400, D - 30), -1)])
    for R in (P.rule(5), P.rule(5, split=3), P.rule(5, cap=.1, trim=True), P.rule(5, f=.7, lv=P.LV_DEEP), P.rule(5, f=.7, lv=P.LV_ON, limit=.1, spread=True)):
        x = P.simulate(r, b, s, T, R, 0, .005, start=0); assert np.isclose(sum(v[3] for v in x[3]), x[0].sum()) and (x[1] <= 1 + 1e-9).all()      # 종목 기여의 합 = 계좌 일수익의 합 · 빚 없음


def test_mdd_boot():
    import s1_main as M
    lg = np.random.default_rng(0).normal(0, .01, (2, 90)); mb = M.MddBoot(np.repeat(["a", "b", "c"], 30), k=5); q = mb.path(lg)
    for i, dr in enumerate(mb.draw):
        o = np.concatenate([np.arange(30) + 30 * z for z in dr]); assert np.isclose(q[i], np.mean([P.RB.mdd(np.expm1(x[o])) for x in lg]))


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); print("통과", k)
