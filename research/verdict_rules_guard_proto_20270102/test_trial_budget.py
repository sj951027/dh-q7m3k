# -*- coding: utf-8 -*-
"""trial_budget.py — 감사 보고서 표 재현 · 경계값."""
import json
import math

import numpy as np
import pytest

import trial_budget as tb


@pytest.mark.parametrize("n,z", [(1, 0), (2, .52), (4, 1.05), (8, 1.46), (15, 1.77), (28, 2.05), (69, 2.40), (275, 2.87)])
def test_expected_max_z_table(n, z):
    assert tb.expected_max_z(n) == pytest.approx(z, abs=.006)          # 28 은 2.0448 — 보고서의 2.05 와 반올림 한 끗 차이


def test_expected_max_z_is_monotone_and_non_negative():
    v = [tb.expected_max_z(x) for x in np.linspace(1, 40, 400)]
    assert v[0] == 0 and (np.diff(v) > 0).all()
    with pytest.raises(ValueError): tb.expected_max_z(.99)
    with pytest.raises(ValueError): tb.expected_max_z(float("nan"))


def test_expected_max_z_against_simulation():
    """어림식이 실제 최댓값 평균에서 크게 벗어나지 않는다."""
    m = np.random.default_rng(0).standard_normal((40_000, 28)).max(1).mean()
    assert tb.expected_max_z(28) == pytest.approx(m, abs=.05)


# 감사 보고서 §3-4: (효과, N_eff 4·15·28 의 창 수, 연수, 창 길이)
AUDIT = [(.198, (1.5, 2.4, 2.8), (.2, .4, .5), 40), (.099, (6.0, 9.6, 11.3), (1.0, 1.5, 1.8), 40), (.05, (24, 38, 44), (3.8, 6.0, 7.1), 40),
         (.059, (17, 27, 32), (2.7, 4.3, 5.1), 40), (.03, (66, 105, 123), (10.5, 16.8, 19.6), 40),
         (.222, (1.2, 1.9, 2.2), (.3, .5, .5), 60), (.111, (4.8, 7.7, 9.0), (1.1, 1.8, 2.1), 60), (.05, (24, 38, 44), (5.7, 9.1, 10.6), 60)]


@pytest.mark.parametrize("mu,gs,ys,days", AUDIT)
def test_audit_table_3_4(mu, gs, ys, days):
    for n, g, y in zip((4, 15, 28), gs, ys):
        got = tb.windows_audit(mu, .09, n)
        assert got == pytest.approx(g, abs=.051) if g < 13 else g - 1 < got <= g + .51   # 보고서는 큰 창 수를 올려 적었다(65.47 → 66)
        assert tb.years(got, days) == pytest.approx(y, abs=.1)


def test_n_effective():
    assert tb.n_effective(28, .5) == pytest.approx(14.5) and tb.n_effective(28, .8) == pytest.approx(6.4)
    assert tb.n_effective(1, .9) == 1 and tb.n_effective(28) == 28
    c = lambda a, b: [[1, .83, a], [.83, 1, b], [a, b, 1]]
    assert [round(tb.n_effective_matrix(c(x, x)), 1) for x in (0, .5, .8)] == [2.1, 1.7, 1.3]        # 감사 보고서 §4
    assert tb.n_effective_matrix(np.eye(5)) == pytest.approx(5)
    for bad in ([[1, 2], [2, 1]], [[1, .5], [.1, 1]], [[2, 0], [0, 1]]):
        with pytest.raises(ValueError): tb.n_effective_matrix(bad)


def test_windows_t_is_smallest_that_reaches_power():
    for mu, n in ((.099, 28), (.05, 4), (.198, 1)):
        g = tb.windows_t(mu, .09, n)
        assert tb.t_power(g, mu, .09, .05 / n) >= .8 and (g == 2 or tb.t_power(g - 1, mu, .09, .05 / n) < .8)
    assert tb.windows_t(10, .01, 1) == 2
    assert tb.windows_t(1e-4, .09, 28, cap=1000) is None


def test_t_power_against_simulation():
    rng = np.random.default_rng(1); g, mu, s, a = 8, .1, .09, .05
    x = mu + s * rng.standard_normal((100_000, g)); t = x.mean(1) / (x.std(1, ddof=1) / math.sqrt(g))
    from scipy.stats import t as td
    assert tb.t_power(g, mu, s, a) == pytest.approx((t > td.isf(a, g - 1)).mean(), abs=.006)


def test_plan_halves_effect_and_counts_this_trial():
    p = tb.plan(.198, .09, 27)
    assert p["mu"] == pytest.approx(.099) and p["N"] == 28 and p["G"] == 12 and p["G_raw"] == pytest.approx(11.3, abs=.05)
    assert p["years"] == pytest.approx(12 * 40 / 250)
    assert tb.plan(.198, .09, 27, new_trials=3)["N"] == 30


def test_three_year_edge_is_strict():
    """3년 = 180거래일 창이면 딱 창 k 개 — 같으면 초과가 아니다. 창은 올림해서 센다."""
    p = tb.plan(.2, .09, 27, window_days=40)
    exact = p["G"] * 40 / 250
    assert tb.plan(.2, .09, 27, max_years=exact)["verdict"] != "기록만"
    assert tb.plan(.2, .09, 27, max_years=exact - .001)["verdict"] == "기록만"
    q = next(tb.plan(e, .09, 27) for e in np.linspace(.2, .1, 4000) if 18.75 >= tb.plan(e, .09, 27)["G_raw"] > 18.05)
    assert tb.years(q["G_raw"], 40) <= 3 < q["years"] and q["verdict"] == "기록만"     # 18.x 창 = 2.9x년이지만 창은 19개가 필요


def test_verdict_words_and_report():
    weak, mid, strong = tb.plan(.06, .09, 28), tb.plan(.18, .09, 28), tb.plan(.6, .09, 28)
    assert weak["verdict"] == "기록만" and "기록만" in tb.report(weak) and "3년 초과" in tb.report(weak)
    assert mid["verdict"] in ("경계", "등록 검토") and strong["verdict"] == "등록 검토" and "허락이 아니다" in tb.report(strong)
    assert all(p["years_t"] >= p["years"] for p in (weak, mid, strong))
    assert mid["sigma_flips"] == (len({s["over"] for s in mid["sensitivity"]}) == 2)


@pytest.mark.parametrize("kw", [dict(dev_effect=0), dict(dev_effect=-.1), dict(dev_effect=float("nan")), dict(sigma_w=0), dict(prior_trials=-1), dict(new_trials=0),
                                dict(rho=1.1), dict(shrink=0), dict(window_days=40, horizon=60)])
def test_bad_input_is_refused(kw):
    with pytest.raises(ValueError): tb.plan(**{**dict(dev_effect=.1, sigma_w=.09, prior_trials=28), **kw})


def test_sigma_from_two_windows_is_nearly_useless():
    s, (lo, hi) = tb.sigma_from_windows([.1235, -.0052])
    assert s == pytest.approx(.091, abs=.0005) and lo == pytest.approx(.0406, abs=.0005) and hi > 2.8
    for bad in ([.1], [.1, .1], [.1, float("nan")]):
        with pytest.raises(ValueError): tb.sigma_from_windows(bad)


def test_annual_budget():
    assert tb.annual_budget(.021) == 4 and tb.annual_budget(.1) == 1 and tb.annual_budget(.154) == 0 and tb.annual_budget(.02) == 5
    for bad in (0, 1.1):
        with pytest.raises(ValueError): tb.annual_budget(bad)


def test_cli(capsys):
    assert tb.main(["--dev-effect", ".1", "--window-values", ".1235,-.0052", "--prior-trials", "28", "--false-rate", ".021"]) == 0
    o = capsys.readouterr().out
    assert "95% 구간" in o and "연 등록 예산: 4건" in o
    tb.main(["--dev-effect", ".1", "--sigma-w", ".09", "--prior-trials", "28", "--json"])
    assert json.loads(capsys.readouterr().out)["N"] == 29
    with pytest.raises(SystemExit): tb.main(["--dev-effect", ".1", "--sigma-w", ".09"])            # 누적 시행 수는 꼭 넣는다
