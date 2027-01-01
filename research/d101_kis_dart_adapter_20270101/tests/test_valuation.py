# -*- coding: utf-8 -*-
"""가치 어댑터 — 지어낸 값으로만(DB 없음)"""
import numpy as np
import pandas as pd
import pytest

from d101 import KRX_COLS, build_anchor, build_valuation, carry, dart_per_share, dart_refresh, event_factor, krx_round, pbr, per, per_share, roll, snap_factor, write_valuation_csv


def krx(rows):
    return pd.DataFrame(rows, columns=["ticker", "market", "date", "bps", "eps", "div"])


def one(t, tk):
    return t.set_index("ticker").loc[tk]


def test_round_half_up():
    assert krx_round(0.125) == 0.13 and krx_round(0.375) == 0.38      # 파이썬 기본 반올림은 0.12 · 0.38
    assert krx_round(1.005) == 1.01 and np.isnan(krx_round(np.nan))


def test_ratio_conventions():
    assert pbr(10000, 20000) == 0.5 and per(10000, 800) == 12.5
    assert per(10000, 0) == 0 and pbr(10000, 0) == 0                     # 적자·자본잠식 = 0
    assert np.isnan(pbr(np.nan, 5000)) and np.isnan(pbr(0, 5000)) and np.isnan(per(10000, np.nan))   # 모르는 것은 0 이 아니다


def test_loss_and_impairment_become_zero():
    assert per_share(-500.0) == 0 and per_share(0.4) == 0 and per_share(499.5) == 500 and np.isnan(per_share(np.nan))


@pytest.mark.parametrize("saved,now,want", [
    (209, 1045, 5.0),          # 5주 → 1주 병합
    (50000, 10000, 0.2),       # 1주 → 5주 분할
    (201, 1010, 5.0),          # 싼 주식의 1원 반올림
    (10000, 5000, 0.5),        # 1:1 무상증자(거래정지 없음)
    (10000, 7692, 10 / 13),    # 30% 무상증자
    (10000, 9700, 1.0),        # 배당락 정도는 사건이 아니다
])
def test_event_factor(saved, now, want):
    k, _ = event_factor(saved, now)
    assert k == pytest.approx(want, rel=2e-3)


def test_event_factor_missing_close():
    k, why = event_factor([np.nan, 0], [5000, 5000])
    assert list(k) == [1.0, 1.0] and set(why) == {"종가 없음"}


def test_snap_leaves_odd_ratio():
    assert snap_factor(1.476) == pytest.approx(1.476) and snap_factor(4.98) == 5.0


def base():
    a = build_anchor(krx([("000010", "KOSPI", "20260831", 10000, 1000, 2.0), ("000020", "KOSDAQ", "20260831", 5000, 0, 0.0), ("000030", "KOSDAQ", "20260831", 0, 0, 0.0)]),
                     {"000010": 8000, "000020": 6000, "000030": 700})
    return a


def test_anchor_dividend_without_close():
    a = build_anchor(krx([("000010", "KOSPI", "20260831", 10000, 1000, 2.0), ("000020", "KOSPI", "20260831", 10000, 1000, 0.0)]), {})
    assert np.isnan(a.dps[0]) and a.dps[1] == 0                                  # 배당 0 은 종가를 몰라도 0


def test_carry_same_day_reproduces_krx():
    t = build_valuation(base()[["ticker", "market"]], carry(base()), {"000010": 8000, "000020": 6000, "000030": 700})
    r = one(t, "000010")
    assert (r.PBR, r.PER, r.DIV, r.BPS, r.EPS) == (0.8, 8.0, 2.0, 10000, 1000)
    assert one(t, "000020").PER == 0 and one(t, "000020").PBR == 1.2       # 적자
    assert one(t, "000030").PBR == 0                                       # 자본잠식


def test_carry_split_scales_every_per_share_value():
    t = build_valuation(base()[["ticker", "market"]], carry(base(), {"000010": 5.0}), {"000010": 40000, "000020": 6000, "000030": 700})
    r = one(t, "000010")
    assert (r.PBR, r.PER, r.DIV, r.BPS, r.EPS, r.src) == (0.8, 8.0, 2.0, 50000, 5000, "이월+배수")
    assert one(t, "000020").src == "이월"


def test_roll_applies_split_once_and_moves_reference():
    a = roll(base(), {"000010": 40000, "000020": 6000, "000030": 700}, {"000010": 41000, "000020": 6100, "000030": 710}, "20260901").set_index("ticker")
    assert a.bps["000010"] == 50000 and a.ref_close["000010"] == 41000 and a.src["000010"] == "이월+배수"
    b = roll(a.reset_index(), {"000010": 41000, "000020": 6100, "000030": 710}, {"000010": 42000, "000020": 6000, "000030": 700}, "20260902").set_index("ticker")
    assert b.bps["000010"] == 50000 and b.src["000010"] == "이월+배수" and b.ref_date["000010"] == "20260902"       # 두 번 곱하지 않는다
    c = roll(base(), {"000020": 6000}, {"000010": 9000, "000020": 6100}, "20260901").set_index("ticker")
    assert c.ref_close["000010"] == 8000 and c.ref_date["000010"] == "20260831"                                    # 다시 못 받은 종목은 기준을 그대로 둔다


def test_new_listing_spac_and_optional_fill():
    u = pd.DataFrame({"ticker": ["000010", "999990"], "market": ["KOSPI", "KOSDAQ"]})
    px = {"000010": 8000, "999990": 2000}
    r = one(build_valuation(u, carry(base()), px), "999990")
    assert (r.PBR, r.PER, r.DIV, r.BPS, r.src) == (0, 0, 0, 0, "없음(0)")          # 기본 = KRX 처럼 미산출 0
    e = pd.DataFrame({"ticker": ["999990", "000010"], "bps": [1000, 1], "eps": [-5, 1], "src": "KIS"})
    t = build_valuation(u, carry(base()), px, extra=e)
    assert (one(t, "999990").PBR, one(t, "999990").EPS, one(t, "999990").src) == (2.0, 0, "KIS")
    assert one(t, "000010").BPS == 10000                                   # 이미 아는 종목은 덮지 않는다


def test_missing_close_is_nan_not_zero_and_backup():
    u = base()[["ticker", "market"]]
    r = one(build_valuation(u, carry(base()), {}), "000010")
    assert np.isnan(r.PBR) and np.isnan(r.DIV) and r.close_src == "없음"
    r = one(build_valuation(u, carry(base()), {}, close_backup={"000010": 8000}), "000010")
    assert r.PBR == 0.8 and r.close_src == "시세표"


def test_dart_cold():
    d = pd.DataFrame({"ticker": ["000010", "000020", "000040"], "equity": [1e9, -5e8, 1e9], "net_income": [-1e8, 1e8, 1e8]})
    t = dart_per_share(d, {"000010": 1e5, "000020": 1e5, "000040": 0}).set_index("ticker")
    assert t.bps["000010"] == 10000 and t.eps["000010"] == 0 and t.bps["000020"] == 0 and np.isnan(t.bps["000040"])


def test_dart_refresh_ratio_and_unusable():
    f = lambda e, n: pd.DataFrame({"ticker": ["000010", "000030"], "equity": e, "net_income": n})
    a = dart_refresh(base(), f([1e9, 1e9], [1e8, 1e8]), f([1.2e9, 1e9], [1.5e8, 1e8])).set_index("ticker")
    assert a.bps["000010"] == 12000 and a.eps["000010"] == 1500 and a.src["000010"] == "새 보고서"       # 유효 주식수 10만
    assert a.src["000030"] == "새 보고서 못 씀" and a.bps["000030"] == 0                                # KRX BPS 가 0 이던 종목
    assert a.src["000020"] == "이월"
    b = dart_refresh(base(), f([1e9, 1e9], [1e8, 1e8]), f([1.2e9, 1e9], [1.5e8, 1e8]), {"000010": 2.0}).set_index("ticker")
    assert b.bps["000010"] == 6000


def test_csv_same_shape_as_fetch_valuation(tmp_path):
    u = pd.DataFrame({"ticker": [f"{i:06d}" for i in range(10, 40)], "market": ["KOSPI", "KOSDAQ"] * 15})
    k = krx([(t, m, "20260831", 1000, 100, 1.0) for t, m in u.itertuples(index=False)])
    px = dict.fromkeys(u.ticker, 900)
    t = build_valuation(u, carry(build_anchor(k, px)), px)
    fs = write_valuation_csv(t, "20991231", tmp_path)
    assert sorted(f.name for f in fs) == ["valuation_kosdaq_20991231.csv", "valuation_kospi_20991231.csv"]
    assert fs[0].read_bytes()[:3] == b"\xef\xbb\xbf"
    r = pd.read_csv(fs[0], dtype={"ticker": str}, encoding="utf-8-sig")
    assert list(r.columns) == KRX_COLS and len(r) == 15 and r.BPS.dtype == "int64" and r.ticker.iloc[0] == "000010"


def test_csv_refuses_empty_market(tmp_path):
    u = base()[["ticker", "market"]]
    with pytest.raises(ValueError):
        write_valuation_csv(build_valuation(u, carry(base()), {}), "20991231", tmp_path)
    assert list(tmp_path.iterdir()) == []
