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


# ── 독립 검토 뒤 덧붙인 시험 ──
def test_scenarios_are_what_the_document_says():
    """D 의 진짜 순위 상관은 0.05 근처, C 의 창별 효과는 평균 0 · 표준편차 0.09 근처."""
    from unittest.mock import patch
    real, got = pc.make_synthetic, []
    def spy(seed, **kw): got.append((seed[1], kw.get("effect", 0.0))); return real(seed, n_names=8, **kw)
    with patch.object(pc, "make_synthetic", spy), patch.object(pc, "permuted_pooled", lambda *a, **k: np.zeros(3)):
        for i in range(400): so.one(i, "C 장세 운", 3)
        so.one(0, "B 겹침", 3); so.one(0, "D 진짜 효과", 3)
    c = np.array([e for k, e in got if k == 2]) * .9
    assert abs(c.mean()) < .015 and .08 < c.std() < .10
    assert [e for k, e in got if k == 1] == [0.0] and [e for k, e in got if k == 3][0] * .9 == pytest.approx(.05)
    m = [pc.observed(real([1, i], **so.SCEN["D 진짜 효과"], effect=.05 / .9)).mean() for i in range(400)]
    assert np.mean(m) == pytest.approx(.048, abs=.011)


def test_columns_are_distinct(rates):
    b = rates["B 겹침"][1]
    assert b["날짜 구간이 0 을 벗어남(양쪽)"] != b["주블록 구간이 0 을 벗어남(양쪽)"]
    assert b["자리바꿈 p ≤ 0.05/28"] < b["자리바꿈 p ≤ 0.05/1"]


def test_shuffle_seeds_do_not_repeat():
    s = {int(np.random.SeedSequence([7, c, i]).generate_state(1)[0]) for c in range(4) for i in range(2000)}
    assert len(s) == 8000
    a, b = so.one(1, "B 겹침", 99), so.one(1, "B 겹침", 99); assert a == b


def test_saved_result_meets_the_locked_conditions():
    import json
    from pathlib import Path
    r = json.loads((Path(__file__).parent / "results" / "sim_overlap.json").read_text(encoding="utf-8")); s = r["scenarios"]
    two, sig, perm = "날짜 구간이 0 을 벗어남(양쪽)", "지금 규칙 '유의' /1", "자리바꿈 p ≤ 0.05/1"
    assert r["sims"] == 2000 and r["perm_reps"] == 10_000
    assert .04 <= s["A 안 겹침"][two] <= .09 and s["B 겹침"][two] >= .30 and .15 <= s["B 겹침"][sig] <= .40 and s["B 겹침"][perm] <= .061
    assert all(.035 <= v["rate"] <= .065 for v in r["combined_C"].values()) and all(r["checks"].values())
