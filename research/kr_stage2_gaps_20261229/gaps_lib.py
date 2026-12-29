# -*- coding: utf-8 -*-
"""gaps_lib.py — stage2 누락 구멍 셋을 재는 공용 도구 (2026-12-29 · 연구 전용)

외부 호출 0(proc_lib 이 requests 를 막는다) · 모든 DB 는 mode=ro · raw_main.db 는 열지 않는다 · 주가·수익 칸을 읽지 않는다.
'실제 통과' = history.db 의 stage2_filtered 에 남은 행(그날 정말 통과해 적재된 것). 공시는 색인(kr_events_pilot.db 의 사본 atlas_cache.db · 종류 B·I·D · 2026-12-24 까지).
"""
import json, re, sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "kr_stage2_procedural_20261229"))
from proc_lib import A, REPO, S, SPAC, bad_kinds, bisect, gap, level, load, ro, shift, ticker_map, window  # noqa: E402,F401


def flat(nm):
    """공백·가운뎃점류를 모두 뺀 제목"""
    return A.squash(nm)


def actual():
    """실제 통과 행 [(run, 시장, 종목, 이름, 등급)] — 점수·가격 칸은 읽지 않는다"""
    h = ro(REPO / "history.db")
    r = [(str(a), b.lower(), str(c).zfill(6), d, e) for a, b, c, d, e in h.execute("SELECT run_id, market, ticker, name, risk_level FROM stage2_filtered")]
    h.close()
    return r


def cands():
    """1단계 후보(30점 이상) [(run, 시장, 종목, 이름)]"""
    h = ro(REPO / "history.db")
    r = [(str(a), b.lower(), str(c).zfill(6), d) for a, b, c, d in h.execute("SELECT run_id, market, ticker, name FROM stage1_oversold WHERE composite_score>=30")]
    h.close()
    return r


def stage3_keys():
    h = ro(REPO / "history.db")
    r = {(str(a), str(b).zfill(6)) for a, b in h.execute("SELECT run_id, ticker FROM stage3_final")}
    h.close()
    return r


def model_keys(table, mid):
    """그 모델 표에 '있었는지'만(점수·순위는 읽지 않는다)"""
    h = ro(REPO / "history.db")
    r = {(str(a), str(b).zfill(6)) for a, b in h.execute(f"SELECT run_id, ticker FROM {table} WHERE model_id=?", (mid,))}
    h.close()
    return r
