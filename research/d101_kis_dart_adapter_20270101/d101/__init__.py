# -*- coding: utf-8 -*-
"""d101 — KRX(pykrx) 없이 가치 표와 시장 수급을 만드는 독립 어댑터 (2027-01-01 · D101 · 준비물, 운영 미연결)

네트워크를 쓰지 않는다: 받은 표(DataFrame)를 넣으면 KRX 와 같은 꼴의 표를 돌려준다. 수집은 기존 수집기(kis_flows.py · shadow_kis_valuation.py · DART 수집기)의 몫이다."""
from .conventions import KRX_COLS, krx_round, per, pbr, per_share
from .valuation import build_anchor, build_valuation, carry, dart_per_share, dart_refresh, event_factor, roll, snap_factor, write_valuation_csv
from .flows import KRX_DETAIL, aggregate_flows, coverage, full_days, to_investor_rows, turnover_coverage

__all__ = ["KRX_COLS", "krx_round", "per", "pbr", "per_share", "build_anchor", "build_valuation", "carry", "dart_per_share", "dart_refresh",
           "event_factor", "roll", "snap_factor", "write_valuation_csv", "KRX_DETAIL", "aggregate_flows", "coverage", "full_days", "to_investor_rows", "turnover_coverage"]
