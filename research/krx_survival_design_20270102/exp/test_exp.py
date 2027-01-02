# -*- coding: utf-8 -*-
"""python -m pytest -q test_exp.py — 손으로 만든 값으로 계산 규칙만 시험한다(DB·네트워크 없음)."""
import numpy as np
import pandas as pd
import pytest

import anchor_guard as A
import common as C
import dart_refit as R


def test_num():
    assert [R.num(x) for x in ("1,234", "(1,234)", "△5", "-7", "-", "", None, "1,118원")] == [1234, -1234, -5, -7, None, None, None, 1118]


def L(**k):
    return {"rcept_no": "20260310000001", "stlm_dt": "2025-12-31", **k}


def test_shares_total_row_and_fallback():
    a = [L(se="보통주", istc_totqy="100", tesstk_co="10"), L(se="우선주", istc_totqy="20", tesstk_co="-"), L(se="합계", istc_totqy="120", tesstk_co="10"), L(se="비고", istc_totqy="-", tesstk_co="-")]
    s = R.shares({"status": "000", "list": a})
    assert (s["issued"], s["treasury"], s["issued_c"], s["treasury_c"]) == (120, 10, 100, 10)
    a[2]["istc_totqy"] = "-"
    s = R.shares({"status": "000", "list": a})
    assert (s["issued"], s["treasury"]) == (120, 10)
    assert R.shares({"status": "000", "list": [L(se="합계", istc_totqy="1", tesstk_co="0", rcept_no="20261104000001")]}) is None


def test_alot_order():
    a = [L(se="(별도)주당순이익(원)", stock_knd="-", thstrm="7"), L(se="(연결)주당순이익(원)", stock_knd="-", thstrm="5")]
    assert R.alot({"status": "000", "list": a}) == (5, "(연결)주당순이익")
    a[1]["thstrm"] = "-"
    assert R.alot({"status": "000", "list": a}) == (7, "(별도)주당순이익")


def test_factor():
    e0 = pd.DataFrame({"event_type": [], "rcept_dt": []})
    assert R.factor(500, 100, e0, "20251231")[0] == 5
    assert R.factor(20, 100, e0, "20251231")[0] == pytest.approx(.2)
    assert R.factor(130, 100, e0, "20251231")[0] == 1
    b = pd.DataFrame({"event_type": ["bonus"], "rcept_dt": ["20260201"]})
    assert R.factor(130, 100, b, "20251231")[0] == pytest.approx(1.3)
    assert R.factor(130, 100, pd.concat([b, pd.DataFrame({"event_type": ["paid_in"], "rcept_dt": ["20260301"]})]), "20251231")[0] == 1


def test_err_counts_missing_as_miss():
    e = C.err([100, np.nan, 102, 5], [100, 50, 100, 0])
    assert (e["n"], e["missing"], e["hit"]) == (3, 1, 1) and e["within_1pct"] == pytest.approx(1 / 3, abs=1e-5)


def test_won():
    assert list(C.won([1.5, -3, 2.49])) == [2, 0, 2] and np.isnan(C.won([np.nan])[0])


def test_need_n():
    t = pd.DataFrame({"ticker": list("abcd"), "cap_r": [1, 2, 3, np.nan], "tv_r": [9, 1, 2, np.nan], "new": [False, False, False, True]})
    u = ("cap_r", "tv_r", "new")
    assert A.need_n(t, {"a", "b", "d"}, u) == 2
    assert A.need_n(t, {"a", "b", "c"}, u) == 0
    assert A.need_n(t, set("abcd"), u) == float("inf")
    assert A.need_n(t, {"a", "b", "c"}, u[:2]) == float("inf")


def test_range_guard():
    with pytest.raises(PermissionError):
        C.sql(C.OHLCV, "", "20261103", "20261104")
    with pytest.raises(PermissionError):
        C.connect("history.db")


def test_par_split():
    a = "정정전 1주당 가액 (원) 100 200 <b>구분</b> 병합전 병합후 1주당 가액 (원) 100 500 신주권교부예정일 - 신주권상장예정일 2026-05-26"
    assert R.par_split(a) == (pytest.approx(.2), "20260526")
    assert R.par_split("없음") == (None, None)
