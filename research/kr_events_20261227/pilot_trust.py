# -*- coding: utf-8 -*-
"""pilot_trust.py — 자사주 신탁계약 체결 10년 파일럿 (kr_events_20261227 · 2026-12-27)

수익률·주가는 계산하지 않는다(시세 DB 를 열지 않는다). 운영 코드·운영 DB 무변경. 쓰는 곳은 이 폴더뿐.
색인(kr_events_pilot.db)은 mode=ro. DART 는 kr_dart 로만(tag pilot_trust · 예산 1900).

쓰는 법(한 명령이 9분을 넘지 않게 나눠 돌린다 — 받은 것은 raw/trust/ 에 있어 다시 안 부른다):
    python pilot_trust.py api      # 회사당 1회 tsstkAqTrctrCnsDecsn
    python pilot_trust.py doc      # 사슬에 먹힌 원공시의 원본 원문(2016~2022 먼저) + 파서 확인 표본
    python pilot_trust.py build    # pilot_trust.db 적재 + 집계 → out_pilot_trust.json (호출 0)
"""
import hashlib
import json
import os
import random
import re
import shutil
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["KR_DART_TAG"] = "pilot_trust"
os.environ["KR_DART_BUDGET"] = "1900"
import kr_dart  # noqa: E402

RAW = HERE / "raw" / "trust"
RAW.mkdir(parents=True, exist_ok=True)
OLD_RAW = [HERE / "raw" / "probe_buyback_struct", HERE / "raw" / "verify_buyback_struct"]
IDX = HERE / "kr_events_pilot.db"
DB = HERE / "pilot_trust.db"
OUT = HERE / "out_pilot_trust.json"
API = "tsstkAqTrctrCnsDecsn"
BGN, END = "20150101", "20261231"
TITLE = "자기주식취득신탁계약체결결정"
RULE = "trust_v1"
PARSER = "trust_doc_v1"
K41_LO, K41_HI = "20230626", "20261110"
TIME_LIMIT = 8 * 60
CHECK_N = 120          # 파서 확인 표본(API 에 원공시 번호가 그대로 있는 것 — 원문 값 = API 값인지)
SEED = 20261227


def norm(nm):
    return re.sub(r"[\s·ㆍ]+", "", nm or "")


def prefix_of(nm):
    """머리표 전부와 첫 머리표 종류."""
    n = norm(nm)
    m = re.match(r"((?:\[[^\]]+\])+)", n)
    raw = m.group(1) if m else ""
    first = re.match(r"\[([^\]]+)\]", raw).group(1) if raw else ""
    body = n[len(raw):]
    if not raw:
        kind = "orig"
    elif first in ("기재정정", "첨부정정", "첨부추가", "연장결정", "정정명령부과"):
        kind = first
    else:
        kind = "기타"
    return kind, raw, body


def load_index():
    con = sqlite3.connect("file:%s?mode=ro" % IDX.as_posix(), uri=True)
    rows = con.execute(
        "SELECT rcept_no, pblntf_ty, corp_code, corp_name, stock_code, corp_cls, report_nm, rcept_dt, rm, first_seen_at, seen_mode "
        "FROM filing_index WHERE report_nm LIKE '%신탁%' ORDER BY rcept_dt, rcept_no").fetchall()
    ev = []
    for r in rows:
        if TITLE not in norm(r[6]):
            continue
        kind, praw, body = prefix_of(r[6])
        ev.append(dict(rcept_no=r[0], ty=r[1], corp_code=r[2], corp_name=r[3] or "", stock_code=r[4] or "", corp_cls=r[5] or "",
                       report_nm=r[6], rcept_dt=r[7], rm=r[8] or "", first_seen_at=r[9], seen_mode=r[10],
                       kind=kind, prefix_raw=praw, body=body))
    return con, ev


def main_set(ev):
    """이 축의 본체: 주요사항보고서(B) 이고 몸통이 정확히 '주요사항보고서(자기주식취득신탁계약체결결정)'."""
    return [e for e in ev if e["ty"] == "B" and e["body"] == "주요사항보고서(%s)" % TITLE]


def api_cached(cc):
    f = RAW / ("api_%s.json" % cc)
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    for d in OLD_RAW:                       # 앞 실측·검증에서 이미 받은 것(같은 인자)은 다시 안 부른다
        g = d / ("%s_%s.json" % (API, cc))
        if g.exists():
            shutil.copyfile(g, f)
            return json.loads(f.read_text(encoding="utf-8"))
    return None


def doc_cached(rno):
    f = RAW / ("doc_%s.json" % rno)
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    for d in OLD_RAW:
        g = d / ("doc_%s.json" % rno)
        if g.exists():
            shutil.copyfile(g, f)
            return json.loads(f.read_text(encoding="utf-8"))
    return None


def api_rows_all(ccs):
    """{cc: [행…]} — 받은 것만."""
    out = {}
    for cc in ccs:
        js = api_cached(cc)
        if js is None:
            continue
        out[cc] = js.get("list") or []
    return out


def cmd_api():
    con, ev = load_index()
    ms = main_set(ev)
    ccs = sorted({e["corp_code"] for e in ms})
    t0 = time.time()
    called = reused = 0
    stat = Counter()
    for cc in ccs:
        js = api_cached(cc)
        if js is not None:
            reused += 1
            stat[str(js.get("status"))] += 1
            continue
        if time.time() - t0 > TIME_LIMIT:
            print("시간 한도 — 이어서 다시 돌린다")
            break
        try:
            js = kr_dart.api(API, corp_code=cc, bgn_de=BGN, end_de=END)
        except kr_dart.BudgetError as e:
            print("BUDGET:", e)
            break
        (RAW / ("api_%s.json" % cc)).write_text(json.dumps(js, ensure_ascii=False), encoding="utf-8")
        called += 1
        stat[str(js.get("status"))] += 1
    have = sum(1 for cc in ccs if (RAW / ("api_%s.json" % cc)).exists())
    print("회사 %d · 있음 %d · 이번 호출 %d · 재사용 %d · status %s · %.0f초 · tag 누계 %d" % (
        len(ccs), have, called, reused, dict(stat), time.time() - t0, kr_dart.used()))


def doc_targets():
    con, ev = load_index()
    ms = main_set(ev)
    ccs = sorted({e["corp_code"] for e in ms})
    rows = api_rows_all(ccs)
    api_rno = {str(r.get("rcept_no")) for lst in rows.values() for r in lst}
    origs = [e for e in ms if e["kind"] == "orig"]
    eaten = [e for e in origs if e["rcept_no"] not in api_rno and e["corp_code"] in rows]
    eaten.sort(key=lambda e: (0 if e["rcept_dt"][:4] <= "2022" else 1, e["rcept_no"]))
    kept = sorted((e for e in origs if e["rcept_no"] in api_rno), key=lambda e: e["rcept_no"])
    rng = random.Random(SEED)
    check = rng.sample(kept, min(CHECK_N, len(kept)))
    attach = [e for e in ms if e["kind"] == "첨부추가"]                                   # 제목만 바뀐 원공시일 수 있다 — 원문으로 가른다
    amend_mid = [e for e in ms if e["kind"] == "기재정정" and e["rcept_no"] not in api_rno]   # 사슬 중간의 정정(연결용 값)
    return eaten, check, attach, amend_mid, len(ccs), len(rows)


def cmd_doc():
    eaten, check, attach, amend_mid, n_cc, n_have = doc_targets()
    if n_have < n_cc:
        print("구조화 API 가 아직 덜 왔다(%d/%d) — api 부터" % (n_have, n_cc))
        return
    t0 = time.time()
    called = reused = empty = 0
    stop = False
    for label, lst in (("eaten", eaten), ("check", check), ("attach", attach), ("amend_mid", amend_mid)):
        for e in lst:
            rno = e["rcept_no"]
            if doc_cached(rno) is not None:
                reused += 1
                continue
            if time.time() - t0 > TIME_LIMIT:
                print("시간 한도 — 이어서 다시 돌린다")
                stop = True
                break
            try:
                files = kr_dart.document(rno)
            except kr_dart.BudgetError as ex:
                print("BUDGET:", ex)
                stop = True
                break
            if not files:
                files = {"__empty__": "1"}
                empty += 1
            (RAW / ("doc_%s.json" % rno)).write_text(json.dumps(files, ensure_ascii=False), encoding="utf-8")
            called += 1
        if stop:
            break
    left_e = sum(1 for e in eaten if not (RAW / ("doc_%s.json" % e["rcept_no"])).exists())
    left_c = sum(1 for e in check if not (RAW / ("doc_%s.json" % e["rcept_no"])).exists())
    for label, lst in (("첨부추가", attach), ("사슬 중간 기재정정", amend_mid)):
        print("%s %d(남음 %d)" % (label, len(lst), sum(1 for e in lst if not (RAW / ("doc_%s.json" % e["rcept_no"])).exists())))
    print("먹힌 원공시 %d(남음 %d) · 확인 표본 %d(남음 %d) · 이번 호출 %d(빈 것 %d) · 재사용 %d · %.0f초 · tag 누계 %d" % (
        len(eaten), left_e, len(check), left_c, called, empty, reused, time.time() - t0, kr_dart.used()))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "api":
        cmd_api()
    elif cmd == "doc":
        cmd_doc()
    elif cmd == "build":
        import pilot_trust_build
        pilot_trust_build.main()
    else:
        print(__doc__)
