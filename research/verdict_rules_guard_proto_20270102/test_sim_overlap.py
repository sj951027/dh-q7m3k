# -*- coding: utf-8 -*-
"""겹친 창의 과대기각 — 작은 벌수로 방향만 확인한다(본 수치는 results/sim_overlap.json)."""
import numpy as np
import pytest

import perm_check as pc
import sim_overlap as so

SIMS, REPS = 300, 999


@pytest.fixture(scope="module")
def rates():
    return {k: so.scenario(k, SIMS, REPS, 1) for k in ("A 안 겹침", "B 겹침", "C 장세 운")}


def test_non_overlapping_windows_are_near_nominal(rates):
    assert rates["A 안 겹침"][1]["날짜 구간이 0 을 벗어남(양쪽)"] < .13


def test_overlapping_windows_over_reject(rates):
    b = rates["B 겹침"][1]
    assert b["날짜 구간이 0 을 벗어남(양쪽)"] > .30                                   # 명목 5%
    assert b["지금 규칙 '유의' /1"] > .10                                             # 명목 2.5%


def test_permutation_keeps_its_size_under_overlap(rates):
    b = rates["B 겹침"][1]
    assert b["자리바꿈 p ≤ 0.05/1"] < .05 + 3.5 * np.sqrt(.05 * .95 / SIMS)
    assert all(b[f"지금 규칙 + 관문 /{d}"] <= min(b[f"지금 규칙 '유의' /{d}"], b[f"자리바꿈 p ≤ 0.05/{d}"]) for d in so.DENOMS)


def test_permutation_does_not_protect_against_regime_luck(rates):
    """한계를 못 박아 둔다 — 그 장세에서만 맞은 점수는 자리바꿈을 쉽게 통과한다."""
    assert rates["C 장세 운"][1]["자리바꿈 p ≤ 0.05/1"] > .15


def test_runs_are_reproducible_and_independent_of_workers():
    assert (so.scenario("B 겹침", 8, 99, 1)[0] == so.scenario("B 겹침", 8, 99, 2)[0]).all()


def test_simulated_p_equals_main_tool():
    d = pc.make_synthetic(3, n_names=40)
    p = pc.tail_stats(pc.observed(d).mean(), pc.permuted_pooled(d, 500))["p_upper"]
    assert p == pc.permutation_test(d, 500).p_upper


def test_combined_t_rate_counts_groups():
    r, n = so.combined_rate(np.random.default_rng(0).normal(0, .09, 20_001), 2)
    assert n == 10_000 and r == pytest.approx(.05, abs=.01)
