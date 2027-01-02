# -*- coding: utf-8 -*-
"""perm_check.py — 합성 자료 시험. 실행: python -X utf8 -m pytest research/verdict_rules_guard_proto_20270102"""
import itertools
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy.stats import spearmanr

import perm_check as pc


def small(seed=1, **kw):
    return pc.make_synthetic(seed, **{**dict(n_names=30, n_anchor=6, horizon=5), **kw})


def to_frame(d, strata=False):
    rows = []
    for p in d.panels:
        for i, a in enumerate(d.anchors):
            for j, t in enumerate(p.tickers):
                rows.append(dict(anchor=a, market=p.market, ticker=t, score=p.score[i, j], ret=p.ret[i, j], **({"stratum": j % 3} if strata else {})))
    return pd.DataFrame(rows)


# ── 순위 상관 ──
def test_spearman_matches_scipy_with_ties_and_gaps():
    rng = np.random.default_rng(0)
    x, y = np.round(rng.normal(size=(40, 25)), 1), np.round(rng.normal(size=(40, 25)), 1)
    x[rng.random(x.shape) < .2] = np.nan; y[rng.random(y.shape) < .2] = np.nan
    for got, a, b in zip(pc.spearman_rows(x, y), x, y):
        ok = np.isfinite(a) & np.isfinite(b)
        assert got == pytest.approx(spearmanr(a[ok], b[ok])[0], abs=1e-12)


def test_minimum_pairs_and_unique_values():
    v = np.arange(8.0)[None]
    assert np.isfinite(pc.spearman_rows(v, v)[0])
    assert np.isnan(pc.spearman_rows(v[:, :7], v[:, :7])[0])                       # 7쌍
    assert np.isnan(pc.spearman_rows(np.array([[0, 0, 0, 0, 1, 1, 1, 1.]]), v)[0])  # 값 2종류
    assert np.isfinite(pc.spearman_rows(np.array([[0, 0, 0, 2, 1, 1, 1, 1.]]), v)[0])


# ── 뒤섞기 ──
def test_maps_are_permutations_inside_strata_and_extend():
    p = small().panels[0]
    p = pc.Panel(p.market, p.tickers, p.score, p.ret, strata=np.arange(30) % 4)
    m = pc.make_maps(p, 300)
    assert (np.sort(m, 1) == np.arange(30)).all()
    st = np.unique(p.strata, return_inverse=True)[1]
    assert (st[m] == st).all()
    assert (pc.make_maps(p, 100) == m[:100]).all()                                  # 횟수를 늘리면 앞부분은 그대로


def test_maps_are_uniform_not_biased():
    p = pc.Panel("X", list("abcd"), np.zeros((1, 4)), np.zeros((1, 4)))
    _, n = np.unique(pc.make_maps(p, 24_000), axis=0, return_counts=True)
    assert len(n) == 24 and ((n - 1000) ** 2 / 1000).sum() < 49.7                   # χ²(23) 0.1% 문턱


def test_same_seed_same_answer_other_seed_differs():
    d = small()
    a, b, c = (pc.permutation_test(d, 400, seed=s) for s in (5, 5, 6))
    assert a == b and a.null_q != c.null_q


def test_answer_does_not_depend_on_chunk_ticker_or_market_order():
    d = small(missing=.1)
    o = np.random.default_rng(3).permutation(30)
    q = pc.WindowData(d.anchors, [pc.Panel(p.market, [p.tickers[i] for i in o], p.score[:, o], p.ret[:, o]) for p in d.panels[::-1]])
    a, b, c = pc.permutation_test(d, 300), pc.permutation_test(d, 300, chunk=7), pc.permutation_test(q, 300)
    assert a == b
    assert a.p_upper == c.p_upper and a.mean == pytest.approx(c.mean, abs=1e-14) and a.null_q == pytest.approx(c.null_q, abs=1e-12)


def test_fast_path_equals_exact_path(monkeypatch):
    d = small()
    fast, _ = pc.permuted_anchor_ic(d, 200)
    pooled = pc.permuted_pooled(d, 200)
    monkeypatch.setattr(pc, "_complete", lambda _: False)
    slow, _ = pc.permuted_anchor_ic(d, 200)
    assert np.allclose(fast, slow, atol=1e-12) and np.allclose(pooled, slow.mean(1), atol=1e-12)


def test_exact_path_against_plain_loop():
    d = small(missing=.25)
    got, _ = pc.permuted_anchor_ic(d, 5)
    for r, t in itertools.product(range(5), range(6)):
        ics = []
        for p in d.panels:
            y = p.ret[t][pc.make_maps(p, 5)[r]]; ok = np.isfinite(p.score[t]) & np.isfinite(y)
            ics.append(spearmanr(p.score[t][ok], y[ok])[0])
        assert got[r, t] == pytest.approx(np.mean(ics), abs=1e-12)


def test_p_value_close_to_full_enumeration():
    """8종목·시장 하나면 40,320가지를 전부 세어 참 p 를 안다."""
    rng = np.random.default_rng(4); s = rng.normal(size=(2, 8)); y = .5 * s + rng.normal(size=(2, 8))
    d = pc.WindowData(["20300102", "20300103"], [pc.Panel("X", list("abcdefgh"), s, y)])
    allp = np.array(list(itertools.permutations(range(8))))
    u, v = pc._unit_ranks(s), pc._unit_ranks(y)
    dist = sum(v[t][allp] @ u[t] for t in range(2)) / 2
    true = (dist >= pc.observed(d).mean() - pc.TIE).mean()
    r = pc.permutation_test(d, 20_000)
    assert r.p_upper == pytest.approx(true, abs=4 * np.sqrt(true * (1 - true) / 20_000) + 1e-4)


# ── p 값 경계 ──
def test_p_is_never_zero_and_counts_ties():
    t = pc.tail_stats(1.0, np.zeros(9_999))
    assert t["p_upper"] == 1 / 10_000 and t["p_lower"] == 1.0 and t["percentile"] == 100
    t = pc.tail_stats(0.0, np.zeros(99))
    assert t["p_upper"] == t["p_lower"] == 1.0 and t["percentile"] == 50


def test_failed_shuffles_count_against():
    t = pc.tail_stats(1.0, np.r_[np.zeros(90), np.full(9, np.nan)])
    assert t["p_upper"] == pytest.approx(10 / 100) and t["percentile"] == 100


def test_mc_interval_of_zero_hits():
    lo, hi = pc.mc_interval(0, 2000)
    assert lo == 0 and hi == pytest.approx(1 - .025 ** (1 / 2000))
    assert pc.mc_interval(2000, 2000)[1] == 1


def test_perfect_score_and_sign():
    d = small()
    for p in d.panels: p.score = p.ret.copy()
    r = pc.permutation_test(d, 500)
    assert r.mean == pytest.approx(1) and r.p_upper == 1 / 501 and r.p_lower == 1
    for p in d.panels: p.score = -p.ret
    r = pc.permutation_test(d, 500)
    assert r.p_lower == 1 / 501 and r.p_upper == 1


# ── 짝 · 빈 앵커 · 층 ──
def test_pair_of_identical_models_is_all_ties():
    d = small(missing=.1)
    for p in d.panels: p.score_b = p.score.copy()
    r = pc.permutation_test(d, 200)
    assert r.pair and r.mean == 0 and r.p_upper == r.p_lower == 1 and r.percentile == 50


def test_pair_uses_same_shuffle_for_both_models():
    d, e = small(1), small(2)
    for p, q in zip(d.panels, e.panels): p.score_b = q.score
    both, _ = pc.permuted_anchor_ic(d, 50)
    a = pc.WindowData(d.anchors, [pc.Panel(p.market, p.tickers, p.score, p.ret) for p in d.panels])
    b = pc.WindowData(d.anchors, [pc.Panel(p.market, p.tickers, p.score_b, p.ret) for p in d.panels])
    assert np.allclose(both, pc.permuted_anchor_ic(a, 50)[0] - pc.permuted_anchor_ic(b, 50)[0])
    assert np.allclose(both.mean(1), pc.permuted_pooled(d, 50))


def test_unfinished_anchor_is_left_out_on_both_sides():
    d = small(); cut = small()
    for p in d.panels: p.ret[-1] = np.nan
    cut = pc.WindowData(cut.anchors[:-1], [pc.Panel(p.market, p.tickers, p.score[:-1], p.ret[:-1]) for p in cut.panels])
    a, b = pc.permutation_test(d, 200), pc.permutation_test(cut, 200)
    assert (a.n_anchors, a.n_empty) == (5, 1) and a.p_upper == b.p_upper and a.null_q == pytest.approx(b.null_q)
    assert a.per_anchor[-1]["ic"] is None and a.per_anchor[-1]["p_upper"] is None


def test_all_empty_gives_no_answer_and_gate_blocks():
    d = small()
    for p in d.panels: p.ret[:] = np.nan
    r = pc.permutation_test(d, 50)
    assert r.p_upper is None and pc.gate("유의", r, 1)["label"] == "기움" and pc.gate("판정불가", r, 1)["label"] == "판정불가"
    pc.report(r, pc.gate("유의", r, 1))


def test_singleton_strata_cannot_move():
    d = small()
    for p in d.panels: p.strata = np.array([str(i) for i in range(30)])
    r = pc.permutation_test(d, 50)
    assert r.fixed_share == 1 and r.p_upper == 1 and "제자리" in pc.report(r)


def test_strata_change_answer_when_trait_drives_it():
    """점수와 수익이 둘 다 '시총'을 따라가면 전체 뒤섞기는 통과, 시총 층 안 뒤섞기는 통과 못 한다."""
    rng = np.random.default_rng(8); g = np.repeat(np.arange(5), 24); f = lambda: g * 2.0 + rng.normal(size=(6, 120))
    p = lambda st: pc.WindowData(small().anchors, [pc.Panel("X", [f"{i:03d}" for i in range(120)], s, y, strata=st)])
    s, y = f(), f()
    assert pc.permutation_test(p(None), 2000).p_upper < .001 < .05 < pc.permutation_test(p(g), 2000).p_upper


# ── 관문 ──
def fake(p, reps=10_000):
    return pc.PermResult(reps, 1, 20, 0, .1, 99., p, 1 - p, (p * .9, p * 1.1), (0, 0, 0), .01, 0, False, False)


@pytest.mark.parametrize("label", ["기움", "노이즈", "역작동(유의 아님)", "역작동(유의)", "판정불가"])
def test_gate_never_raises_or_touches_other_labels(label):
    for p in (.0001, .9):
        assert pc.gate(label, fake(p), 7)["label"] == label


def test_gate_threshold_edges():
    assert pc.gate("유의", fake(.05), 1)["status"] == "통과"
    assert pc.gate("유의", fake(.0501), 1)["label"] == "기움"
    assert pc.gate("유의", fake(.05 / 28), 28)["status"] == "통과"
    assert pc.gate("유의", fake(.0018), 28)["status"] == "미통과"                    # 0.05/28 = 0.001786
    assert pc.gate("유의", fake(.0001, 9_999), 1)["status"] == "횟수 미달"
    assert pc.gate("유의", fake(.0001), 600)["status"] == "분해능 부족"
    assert pc.gate("유의", fake(.05), 1)["borderline"] and not pc.gate("유의", fake(.001), 1)["borderline"]
    for bad in (dict(denom=0), dict(denom=1, alpha=0)):
        with pytest.raises(ValueError): pc.gate("유의", fake(.01), **bad)


@pytest.mark.parametrize("denom", [1, 7, 11, 28, 69, 500])
def test_reps_needed_is_minimal(denom):
    r = pc.reps_needed(denom)
    assert 1 / (r + 1) <= .05 / denom < 1 / r


# ── 입력 방어 ──
def test_from_frame_round_trip_and_errors():
    d = small(); f = to_frame(d, strata=True)
    e = pc.from_frame(f.sample(frac=1, random_state=0))
    for p, q in zip(sorted(d.panels, key=lambda z: z.market), e.panels):
        assert p.tickers == q.tickers and np.allclose(p.score, q.score) and set(q.strata) == {"0", "1", "2"}
    with pytest.raises(ValueError): pc.from_frame(pd.concat([f, f.iloc[:1]]))
    with pytest.raises(ValueError): pc.from_frame(f.drop(columns="ret"))
    g = f.copy(); g.loc[0, "stratum"] = 2
    with pytest.raises(ValueError): pc.from_frame(g)
    g = f.copy(); g.loc[0, "ret"] = np.inf
    with pytest.raises(ValueError): pc.from_frame(g)


def test_cli_csv_and_json(tmp_path, capsys):
    f = tmp_path / "p.csv"; to_frame(small()).to_csv(f, index=False)
    assert pc.main(["--csv", str(f), "--reps", "200", "--label", "유의", "--denom", "3", "--json"]) == 0
    o = json.loads(capsys.readouterr().out)
    assert o["gate"]["status"] == "횟수 미달" and len(o["result"]["per_anchor"]) == 6
    with pytest.raises(SystemExit): pc.main(["--csv", str(f), "--label", "유의"])


# ── 지금 규칙 재구현 ──
def test_legacy_label_matches_repo_code():
    """저장소의 공용 계산(research/lib/verdict_core.py)과 라벨·구간이 같은가 — 불러올 수 없으면 건너뛴다."""
    root = str(Path(__file__).resolve().parents[2])
    if root not in sys.path: sys.path.insert(0, root)
    vc = pytest.importorskip("research.lib.verdict_core")
    rng = np.random.default_rng(2); seen = set()
    for i in range(36):
        days = pc.business_days(20, "2030-01-02"); ic = pd.Series(rng.normal((i % 9 - 4) * .03, .06, 20), index=days); dn = [1, 7, 28][i % 3]
        s = vc.summary(ic, [dn]); mine = pc.legacy_label(ic.to_numpy(), days, dn)
        assert mine["label"] == vc.label_rules(s, [dn])[0]
        assert mine["ci"] == pytest.approx(s["ci"], abs=1e-12) and mine["bonf"] == pytest.approx(s["bonf"][dn], abs=1e-12)
        assert mine["week_ci"] == pytest.approx(s["wb"][:2], abs=1e-12) and mine["week_pos"] == s["wpos"]
        seen.add(mine["label"])
    assert {"유의", "노이즈", "기움", "역작동(유의)"} <= seen


def test_legacy_label_conditions():
    days = pc.business_days(20); up = np.full(20, .1) + np.linspace(-.01, .01, 20)
    assert pc.legacy_label(up, days)["label"] == "유의"
    assert pc.legacy_label(up, days, rep_ok=False)["label"] == pc.legacy_label(up, days, pair_ok=False)["label"] == "기움"
    assert pc.legacy_label(up[:3], days[:3])["miss"] == ["주블록 산출 불가"] and pc.legacy_label([np.nan] * 20, days)["label"] == "판정불가"
    assert list(pc.week_ids(["20261230", "20270101", "20270103", "20270104"])) == [pc.week_ids(["20261228"])[0]] * 3 + [pc.week_ids(["20270104"])[0]]
