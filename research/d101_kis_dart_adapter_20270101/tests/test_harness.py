# -*- coding: utf-8 -*-
"""검수 틀 자체 — 경계(네트워크·날짜·파일)와 오차 계산 · 마지막 묶음만 저장된 DB 를 읽는다(없으면 건너뜀)"""
import ast
import json
import socket

import numpy as np
import pytest

from harness import guard
from harness.reconcile import GATES, err_stats, find_events, passed

ROOT = guard.HERE


def test_network_is_blocked():
    with pytest.raises(guard.NetworkBlocked):
        socket.create_connection(("127.0.0.1", 9))
    with pytest.raises(guard.NetworkBlocked):
        socket.socket().connect(("127.0.0.1", 9))


def test_no_network_library_imported():
    bad = {"requests", "urllib", "http", "pykrx", "FinanceDataReader", "aiohttp", "httpx", "kis_flows", "krx_public", "dart_events"}
    for p in [*ROOT.glob("d101/*.py"), *ROOT.glob("harness/*.py")]:
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else []
            assert not {m.split(".")[0] for m in mods} & bad, p.name


@pytest.mark.parametrize("name", ["history.db", "large_verdict_status.md", "leaderboard.json"])
def test_forbidden_files(name):
    with pytest.raises(PermissionError):
        guard.connect(guard.ROOT / name)


@pytest.mark.parametrize("f,a", [(guard.krx_valuation, ("20261101", "20261104")), (guard.kis_flows, ("20261229", "20261230")), (guard.ohlcv, ("20261104", "20261104")),
                                 (guard.krx_market_flows, ("20261104", "20261230")), (guard.shadow_pair, ("20261228",))])
def test_window_is_closed(f, a):
    with pytest.raises(PermissionError):
        f(*a)


def test_err_stats():
    s = err_stats([100, 102, np.nan, 0, 5], [100, 100, 100, 100, 0])
    assert s["n"] == 4 and s["missing"] == 2 and s["within_1pct"] == 0.25 and s["abs"]["max"] == 2       # KRX 0 은 안 세고, 못 낸 칸은 틀린 것으로 센다


def test_find_events():
    k = np.array([5.0] * 8 + [1.0] * 8)
    vol = np.array([10] * 5 + [0] * 3 + [10] * 8)
    assert find_events(k, vol) == [(8, 5.0, True)]
    late = np.array([1.0] * 4 + [.5] * 6 + [1.0] * 6)                  # 수정종가가 4번째 날부터만 고쳐져 있다(끊긴 행) · 진짜 사건은 10번째 날
    br = np.zeros(16, bool); br[4] = True
    assert find_events(late, np.ones(16), br) == [(10, .5, False)]
    dim = np.array([5.13] * 8 + [1.0] * 8)
    assert find_events(dim, np.ones(16), pb=np.full(16, .2))[0][1] == 5.0 and find_events(dim, np.ones(16), pb=np.full(16, 5.))[0][1] == 5.13
    spike = np.ones(12); spike[5] = 1.25
    assert find_events(spike, np.ones(12)) == []                       # 하루 튄 값은 사건이 아니다


def test_gate_direction():
    assert passed([.99, ">=", .99]) and not passed([.98, ">=", .99]) and passed([0, "<=", .01]) and not passed([None, ">=", .9])


def test_gates_match_spec():
    s = (ROOT / "SPEC.md").read_text(encoding="utf-8")
    for w in ("PBR 차이 0.01 이하 99% 이상", "각각 99% 이상", "각각 0.5% 이하", "95% 이상이라야", "중앙 1% 이하 · 상관 0.99 이상 · 부호 다른 날 2% 이하"):
        assert w in s
    assert (GATES["pbr_ok"], GATES["per_ok"], GATES["carry_1pct"], GATES["flag_diff"], GATES["dart_1pct"], GATES["kis_1pct"], GATES["flow_med"], GATES["flow_corr"], GATES["flow_sign"], GATES["missing"]) == (.99, .98, .99, .005, .95, .95, .01, .99, .02, .005)


data = pytest.mark.skipif(not guard.have_data(), reason="저장된 DB 가 없는 환경")


@data
def test_db_is_read_only():
    with pytest.raises(Exception):
        guard.connect(guard.OHLCV).execute("CREATE TABLE d101_x(a)")


@data
def test_one_real_day_formula():
    """실제 하루(8/31): 어댑터 산식이 KRX 값을 되살리는지 — 기준선은 SPEC ① 그대로"""
    from d101 import pbr
    v = guard.krx_valuation("20260831", "20260831").merge(guard.kis_flows("20260831", "20260831")[["ticker", "close"]], on="ticker")
    v = v[v.bps > 0]
    assert len(v) > 2000 and ((pbr(v.close, v.bps) - v.pbr).abs() <= .0101).mean() > .95


@data
def test_saved_result_has_every_gate():
    p = ROOT / "out" / "reconcile.json"
    if not p.exists():
        pytest.skip("아직 검수를 돌리지 않음")
    R = json.loads(p.read_text(encoding="utf-8"))
    assert sum(len(R[s]["gates"]) for s in R) == 2 + 2 + 3 + 4 + 1 + 2 + 60
