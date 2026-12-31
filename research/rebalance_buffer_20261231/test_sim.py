# -*- coding: utf-8 -*-
"""계좌 모의를 손으로 계산한 작은 예와 맞춘다."""
import numpy as np

import lib_rb as B


def base(days=8, m=6):
    return np.zeros((days, m)), np.ones((days, m), bool), np.ones((days, m), bool), np.full((days, B.DEPTH), -1, np.int32)


def put(T, t, L):
    T[t] = -1; T[t, :len(L)] = L


def test_match_vs_buffer():
    r, b, s, T = base()
    for t in range(8):
        put(T, t, [0, 1, 2, 3, 4, 5] if t < 2 else [2, 0, 3, 1, 4, 5])       # 2일째부터 1번이 4위로
    x = B.simulate(r, b, s, T, 2, 1, 2, 0, .01, start=0)                      # 맞춤: 1 → 2 한 번 교체
    y = B.simulate(r, b, s, T, 2, 2, 2, 0, .01, start=0)                      # 버퍼×2: 4위까지 유지 → 교체 없음
    z = B.simulate(r, b, s, T, 2, 0, 2, 0, .01, start=0)                      # 전량: 점검 때마다 전부
    v = .5 / 1.005; assert np.isclose(y[1].sum(), v) and np.isclose(y[2].sum(), v * .01)
    a2 = v * .995 / 1.005; assert np.isclose(x[1].sum(), v + (v + a2) / 2 / (2 * v)) and x[3][0] == 1 and y[3][0] == 0
    assert z[1].sum() > x[1].sum() > y[1].sum() and np.count_nonzero(z[1]) == 4


def test_return_timing():
    r, b, s, T = base(); T[:, 0] = 0; r[1, 0] = .5; r[2, 0] = .10            # 신호 0일 · 매매 1일 종가 → 1일 수익은 못 받는다
    x = B.simulate(r, b, s, T, 1, 1, 5, 0, 0.0, start=0)[0]; assert np.isclose(x[1], 0) and np.isclose(x[2], .10)


def test_blocked_sell_and_buy():
    r, b, s, T = base(); put(T, 0, [0]); [put(T, t, [1]) for t in range(1, 8)]; s[3, 0] = False; r[4, 0] = -.2
    x = B.simulate(r, b, s, T, 1, 1, 2, 0, 0.0, start=0)[0]; assert np.isclose(x[4], -.2)                  # 못 팔아 하락을 맞는다
    r, b, s, T = base(); T[:, 0] = 0; b[1, 0] = False; r[2, 0] = .1; r[4, 0] = .1
    x = B.simulate(r, b, s, T, 1, 1, 2, 0, 0.0, start=0)[0]; assert np.isclose(x[2], 0) and np.isclose(x[4], .1)   # 못 산 자리는 다음 점검까지 현금


def test_left_list_is_sold():
    r, b, s, T = base(); put(T, 0, [0, 1]); [put(T, t, [1, 2]) for t in range(1, 8)]
    x = B.simulate(r, b, s, T, 1, 5, 2, 0, 0.0, start=0); assert x[3][0] == 1 and x[3][1] == 1            # 버퍼를 넓혀도 목록에서 사라지면 판다


def test_conserve_and_order():
    g = np.random.default_rng(0); r = g.normal(0, .02, (300, 40)); b = g.random(r.shape) > .05; s = g.random(r.shape) > .05
    T = B.order(g.random(r.shape)); assert (T[:, 0] >= 0).all()
    for m in (0, 1, 3):
        a, c = (B.simulate(r, b, s, T, 5, m, 5, 1, k, start=0) for k in (0.0, .01)); assert a[2].sum() == 0 and np.isclose(c[2].sum(), c[1].sum() * .01)
        assert np.isclose(np.log1p(a[0]).sum() - np.log1p(c[0]).sum(), c[2].sum(), rtol=.05)               # 비용 차 = 회전율 × 비용
    assert B.order(np.array([[1., 2., 2., np.nan]]), np.array([[0., 0., 5., 9.]]))[0, :4].tolist() == [2, 1, 0, -1]


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); print("통과", k)
