# -*- coding: utf-8 -*-
"""수급 어댑터 — 지어낸 값으로만"""
import pandas as pd

import pytest

from d101 import aggregate_flows, coverage, to_investor_rows, turnover_coverage
from d101.flows import FOREIGN, MERGED

PARTS = ["secfirm", "insu", "trust", "prveq", "bank", "pension"]


def row(t, d, person, foreign, inst, parts):
    r = {"ticker": t, "date": d}
    for n, v in zip(["person", "foreign", "inst", *PARTS], [person, foreign, inst, *parts]):
        r[f"{n}_net_val"], r[f"{n}_net_qty"] = v, v * 10
    return r


F = pd.DataFrame([row("000010", "20261001", -30, 10, 15, [1, 2, 3, 4, 0, 4]), row("000020", "20261001", 5, -5, 0, [0, 0, 0, 0, 0, 0]),
                  row("000030", "20261001", 7, 1, -9, [-9, 0, 0, 0, 0, 0]), row("000010", "20261002", 1, 1, -2, [-2, 0, 0, 0, 0, 0])])
M = {"000010": "KOSPI", "000020": "KOSPI", "000030": "KOSDAQ"}


def val(a, m, d, inv, c="net_val"):
    return a[(a.market == m) & (a.date == d) & (a.investor == inv)][c].iloc[0]


def test_sum_unit_and_residuals():
    a = aggregate_flows(F, M)
    assert val(a, "KOSPI", "20261001", "개인") == -25e6 and val(a, "KOSPI", "20261001", FOREIGN) == 5e6
    assert val(a, "KOSPI", "20261001", "기타금융") == 1e6                    # 15 − 14
    assert val(a, "KOSPI", "20261001", "기타법인") == 5e6                    # −(−25 + 5 + 15)
    assert val(a, "KOSPI", "20261001", "개인", "net_qty") == -250
    assert (a.groupby(["market", "date"]).net_val.sum() == 0).all()           # 시장 전체 합은 0
    assert set(a.investor) == set(MERGED) and a.attrs["bad_dates"] == []


def test_unmapped_ticker_is_reported():
    a = aggregate_flows(F, {k: v for k, v in M.items() if k != "000020"})
    assert a.attrs["unmapped"] == ["000020"] and val(a, "KOSPI", "20261001", "개인") == -30e6


def test_hole_drops_the_day_not_silently_zero():
    f = F.copy()
    f.loc[0, "pension_net_val"] = None
    a = aggregate_flows(f, M)
    assert a.attrs["bad_dates"] == ["20261001"] and set(a.date) == {"20261002"}


def test_duplicate_rows_refused():
    with pytest.raises(ValueError):
        aggregate_flows(pd.concat([F, F.iloc[:1]]), M)


def test_turnover_coverage_sees_big_missing_ticker():
    p = pd.DataFrame({"ticker": ["000010", "000020", "000030"], "date": "20261002", "close": [100, 900, 50], "volume": [10, 10, 10]})
    c = turnover_coverage(F, p, M)                       # 10/02 에는 000010 만 있다
    assert c[("KOSPI", "20261002")] == pytest.approx(0.1) and c[("KOSDAQ", "20261002")] == 0


def test_coverage():
    assert coverage(F, "20261002", "20261001") == 1 / 3 and coverage(F, "20261001", "20260930") == 0.0


def test_rows_fit_investor_daily_and_do_not_reuse_foreign_name():
    r = to_investor_rows(aggregate_flows(F, M), "2026-10-02 21:00:00")
    assert all(len(x) == 12 for x in r)
    assert "외국인" not in {x[2] for x in r} and {x[9] for x in r if x[2] == FOREIGN} == {1}
    assert all(x[3] is None and x[4] is None and isinstance(x[5], int) for x in r)
