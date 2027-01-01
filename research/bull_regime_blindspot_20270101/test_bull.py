# -*- coding: utf-8 -*-
"""꾸민 자료로 식을 확인한다(실제 수익은 안 쓴다)."""
import lib_bull as B
import numpy as np
import pandas as pd


def test_bulls_and_phases():
    v = np.r_[np.linspace(130, 100, 31), np.linspace(101, 160, 100), np.linspace(159, 120, 40), np.linspace(121, 150, 20)]
    b = B.bulls(v); lo, c, hi, e, g = b[0]; assert lo == 30 and np.isclose(g, .6) and v[c] >= 120 > v[c - 1] and hi == 130 and v[e] <= 128 < v[e - 1]
    ph, ep, rt, r20, K = B.phases(v); assert set(ph[lo:c]) == {"초기"} and ph[hi + 1] == "그 밖" and rt[hi + 1] == 0 and rt[e] == -1 and rt[c - 1] == -1 and len(K) == 1
    i = np.arange(c, hi + 1); assert ((ph[i] == "과열") == (r20[i] > .05)).all()


def test_realtime_state_has_no_future():
    g = np.random.default_rng(1); v = 100 * np.exp(np.cumsum(g.normal(.0005, .015, 2500)))
    full = B.phases(v, B.UP, False)[2] >= 0
    for t in range(300, 2500, 97):
        assert (B.phases(v[:t], B.UP, False)[2] >= 0)[-1] == full[t - 1]


def test_brinson_identity():
    g = np.random.default_rng(0); n, m, k = 50, 300, 6; lab = g.integers(-1, k, (n, m)); x = g.normal(0, .1, (n, m)); wu = (lab >= 0) * 1.0; wl = (g.random((n, m)) < .05) * (lab >= 0) * 1.0
    a, b, exc, al, se = B.brinson(lab, x, wu, wl, k); ru = (x * wu).sum(1) / wu.sum(1); rl = (x * wl).sum(1) / wl.sum(1)
    assert np.allclose(al.sum(1) + se.sum(1), rl - ru) and np.allclose(a.sum(1), 1) and np.allclose(b.sum(1), 1) and np.allclose((a * exc).sum(1), 0)


def frame(c, v=None):
    i = pd.Index([f"2024{k:04d}" for k in range(len(c))]); return dict(close=pd.DataFrame(c, index=i), volume=pd.DataFrame(np.ones(c.shape) if v is None else v, index=i))


def test_forward_timing_and_errors():
    c = np.full((60, 3), 100.0); c[2:, 0] = 110; c[43:, 1] = 200; c[10:, 2] = np.nan; f = frame(c); info = dict(dl=np.array([False, False, True]))
    g, hit = B.forward(f, info, 40); assert np.isclose(g[0, 0], .10) and np.isclose(g[1, 0], 0)                      # t+1 종가에 산다
    assert np.isclose(g[1, 1], 0) and np.isclose(g[2, 1], 1) and hit[2, 1] and not hit[1, 1] and np.isclose(g[0, 2], 0)   # 만기 날까지의 튐만 오류 · 폐지는 마지막 가격


def test_features_causal():
    g = np.random.default_rng(2); c = np.round(1000 * np.exp(np.cumsum(g.normal(0, .02, (300, 5)), 0))); info = dict(market=np.array(["KOSPI"] * 5)); f = frame(c, g.integers(1, 99, c.shape).astype(float))
    A = B.features(f, info); P = B.features({k: x.iloc[:200] for k, x in f.items()}, info); assert all(np.allclose(A[k][:200], P[k], equal_nan=True) for k in ("vol", "amt", "trade", "adj"))


def test_bins_ci_label():
    u = np.ones((3, 500), bool); cap = np.tile(np.arange(500.0), (3, 1)); cap[:, 0] = np.nan; s = B.size_bin(cap, u, "KOSPI"); assert [(s[0] == k).sum() for k in range(5)] == [10, 90, 200, 199, 1]
    assert [(B.qbin(cap, u & np.isfinite(cap))[0] == k).sum() for k in range(-1, 5)] == [1, 99, 100, 100, 100, 100]
    q = np.repeat(np.arange(20).astype(str), 5); x = np.random.default_rng(3).normal(1, .1, (100, 1)); m, lo, hi = B.ci(x, q); assert lo[0] < 1 < hi[0] and hi[0] - lo[0] < .1
    e = [(9, 1.), (9, 2.), (9, -1.), (9, 1.)]; L = lambda a, lo, p, x: B.label(a, 1, lo, p, x, 9)
    assert L(.4, .1, .04, e) == "빈틈 확인" and L(.4, -.1, .04, e) == L(.4, .1, .2, e) == "빈틈 기움" and L(.6, .1, .04, e) == "" and L(.4, .1, .04, e[1:]) == "비었지만 손해 아님"      # 셋이면 셋 다
    assert L(.4, .1, .04, [(9, 1.), (9, 1.), (7, 1.)]) == "빈틈 기움" and L(.4, .1, .04, [(9, 1.)]) == "비었지만 손해 아님"
    assert B.tick_size(np.array([4995., 12000., 60000., 60000.]), np.array([1, 1, 0, 1], bool), np.zeros(4, bool)).tolist() == [5, 50, 100, 100] and B.tick_size(np.array([250000.]), np.array([True]), np.array([True]))[0] == 500


def test_clean_cap_and_shift():
    u = np.ones((1, 400), bool); cap = np.arange(400.0)[None] + 1; am = np.full((1, 400), 4); am[0, 395:] = 0; c = B.clean_cap(cap, u, am); assert np.isnan(c[0, 395:]).all() and np.isfinite(c[0, :395]).all()
    x = np.zeros(200); x[50:80] = 1; m = np.zeros(200, bool); m[50:80] = True; assert B.shift_p(x, m)[0] < .01 and B.shift_p(-x, m)[0] == 1


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); print("통과", k)
