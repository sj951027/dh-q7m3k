# -*- coding: utf-8 -*-
"""critic_schema_v12_probe.py — schema.sql v1.2(빈칸 여섯 보완)를 깨 보는 비평 (2026-12-28)

세 가지를 한다(전부 메모리 DB · 파일을 쓰지 않는다 · 바깥 호출 0 · 시세 DB 를 열지 않는다 · 수익률 없음):
  mut     변이 시험 — 보완 장치(트리거·CHECK·보기·사전 첫 값)를 하나씩 빼거나 무르게 한 스키마로 test_schema.py 를 돌려
          시험이 그 변이를 잡는지 본다. 못 잡으면 '살아남음'(헛돌거나 빠진 시험).
  attack  뚫기 — 빈칸 ①~⑥ 마다 공격. [막힘] 오류로 거부 · [뚫림] 들어가고 아무 데도 안 뜬다 · [보임] 들어가지만 살펴볼 보기에 뜬다
          · [버려짐] 오류 없이 버려진다(행은 안 들어감) · [설계] 일부러 받는 것.
  real    파일럿 DB(읽기 전용)로 본 실제 크기 — 묶음·깃발 줄 수.

실행:  python -X utf8 critic_schema_v12_probe.py [mut|attack|real|all] [--received]
  --received  = 비평이 고치기 전(넘겨받은 그대로)의 schema.sql · test_schema.py 로 돌린다.
                지금 파일에서 '비평 반영' 묶음을 떼고 고친 보기 한 곳을 되돌려 만든다 — sha256 이 넘겨받은 값과 같아야만 돈다.
kr_dart · pilot_*.py 를 import 하지 않는다.
"""
import contextlib
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))


def rd(name):
    with open(os.path.join(HERE, name), encoding="utf-8", newline="") as f:
        return f.read()


def sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


RECEIVED_SQL_SHA = "75b839778f16cb5efea72a314449861ffdc048c18700ac11fa40dfc936ce5ab9"     # 넘겨받은 schema.sql (12/28 06:29)
RECEIVED_TEST_SHA = "2608f74938417b0eebee6a21f4eefa4b326086fd09e8109cdcf76841dfb528e9"    # 넘겨받은 test_schema.py
HEAD_LINE = ("--   (v1.2 비평 반영 · 2026-12-28) 맨 아래 '비평 반영(v1.2)' 묶음: 트리거 4 · 살펴볼 보기 5 + 보기 v_event_val 한 곳 고침"
             " — critic_schema_v12.md · SCHEMA.md §9-5\n")
MARK_SQL = "\n-- ═════════ 비평 반영(v1.2 · 2026-12-28)"
MARK_TEST_A, MARK_TEST_B = "# ══ G-비평.", "# ══ G-비평 끝\n\n"
VAL_A, VAL_B = "-- ② 사건에 붙는 '원공시 시점 값'", "-- ② 칸마다 깨끗한 사건(excl_reason='')이 값을 어디서 얻었나."
RECEIVED_VAL_BLOCK = """-- ② 사건에 붙는 '원공시 시점 값' — 사건 × 줄 × 칸마다 딱 한 줄. 뿌리 접수번호 밑의 값만: 원문(doc)이 있으면 원문, 없으면 api_self.
--    같은 출처에 파서 판이 여럿이면 가장 늦게 만든 것(시각이 같으면 판 이름이 큰 것). api_latest 와 정정본 값은 절대 안 나온다.
--    출처·파서 판 칸을 일부러 안 보여 준다 — 출처는 조건이 아니다(위 src 주석). 고정하려면 made_at 으로 자른다.
--    late = 1: clock 사건인데 값을 만든 시각이 known_at 보다 늦다.
CREATE VIEW v_event_val AS
  SELECT e.event_id, e.rule_ver, e.entry_basis, x.seq, x.axis, x.field, x.val_num, x.val_text, x.flag,
         x.created_at AS made_at,
         (e.entry_basis = 'clock' AND x.created_at > e.known_at) AS late
  FROM event e JOIN filing_fact x ON x.rcept_no = e.root_rcept_no AND x.src IN ('doc','api_self')
  WHERE NOT EXISTS(SELECT 1 FROM filing_fact y
                   WHERE y.rcept_no = x.rcept_no AND y.seq = x.seq AND y.axis = x.axis AND y.field = x.field
                     AND y.src IN ('doc','api_self')
                     AND (   (y.src = 'doc' AND x.src = 'api_self')
                          OR (y.src = x.src AND (y.created_at > x.created_at
                                                 OR (y.created_at = x.created_at AND y.parser_ver > x.parser_ver)))));

"""


def received(sql_now, test_now):
    """지금 파일에서 비평이 더한 것을 떼어 '넘겨받은 그대로'를 되만든다. 해시가 다르면 멈춘다."""
    s = sql_now
    if sha(s) != RECEIVED_SQL_SHA:
        assert s.count(HEAD_LINE) == 1
        s = s.replace(HEAD_LINE, "")
        i = s.index(MARK_SQL)
        s = s[:i]
        a, b = s.index(VAL_A), s.index(VAL_B)
        s = s[:a] + RECEIVED_VAL_BLOCK + s[b:]
    t = test_now
    if sha(t) != RECEIVED_TEST_SHA:
        a, b = t.index(MARK_TEST_A), t.index(MARK_TEST_B) + len(MARK_TEST_B)
        t = t[:a] + t[b:]
    assert sha(s) == RECEIVED_SQL_SHA, "넘겨받은 schema.sql 을 되만들지 못했다: " + sha(s)
    assert sha(t) == RECEIVED_TEST_SHA, "넘겨받은 test_schema.py 를 되만들지 못했다: " + sha(t)
    return s, t


ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
WHAT = ARGS[0] if ARGS else "all"
SQL_NOW, TEST_NOW = rd("schema.sql"), rd("test_schema.py")
USE_RECEIVED = "--received" in sys.argv
SQL, TEST = received(SQL_NOW, TEST_NOW) if USE_RECEIVED else (SQL_NOW, TEST_NOW)
FIXED = MARK_SQL in SQL            # 비평 반영 묶음이 든 판인가
print("sqlite", sqlite3.sqlite_version, "· 대상:", "넘겨받은 그대로(비평 전)" if not FIXED else "비평 반영 뒤",
      "· schema sha256", sha(SQL)[:12], "· test sha256", sha(TEST)[:12])

# ════════════════════════════════════════════════════════════════ 1. 변이 시험
SQL_LINE = 'SQL = open(os.path.join(HERE, "schema.sql"), encoding="utf-8").read()'


def run_tests(sql, test_src=None):
    """test_schema.py 를 주어진 스키마 글로 돌린다(파일은 안 건드린다). → (통과 목록, 실패 목록, 중간에 멈춘 까닭)"""
    src = (test_src or TEST)
    assert src.count(SQL_LINE) == 1
    src = src.replace(SQL_LINE, "SQL = __SQL__")
    g = {"__name__": "__mut__", "__file__": os.path.join(HERE, "test_schema.py"), "__SQL__": sql}
    crash = None
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            exec(compile(src, "test_schema.py", "exec"), g)
    except SystemExit:
        pass
    except Exception as e:                       # 준비 단계가 멈춤 = 그 변이가 드러났다
        crash = "%s: %s" % (type(e).__name__, str(e)[:70])
    return g.get("PASS", []), g.get("FAIL", []), crash


def rep(old, new, nth=None, n=1):
    def f(s):
        k = s.count(old)
        if nth is None:
            assert k == n, "변이 자리 수가 다르다(%d ≠ %d): %r" % (k, n, old[:60])
            return s.replace(old, new)
        assert k >= nth, "변이 자리가 없다: %r" % old[:60]
        parts = s.split(old)
        return old.join(parts[:nth]) + new + old.join(parts[nth:])
    return f


def many(*fs):
    def f(s):
        for x in fs:
            s = x(s)
        return s
    return f


def neuter(name):
    """트리거 이름은 남기고 몸통을 빈 문장으로(아무것도 막지 않는다)."""
    def f(s):
        m = re.search(r"CREATE TRIGGER %s\b.*?END;" % re.escape(name), s, re.S)
        assert m, "트리거가 없다: " + name
        body = re.sub(r"BEGIN SELECT RAISE\(ABORT, '[^']*'\); END;", "BEGIN SELECT 1; END;", m.group(0))
        assert body != m.group(0)
        return s[:m.start()] + body + s[m.end():]
    return f


GAP_OF = [("excl_reason_dict", "⑥"), ("event_excl", "⑥"), ("event_merge", "⑥"), ("event_flag_dict_not_excl", "⑥"),
          ("event_flag", "①"), ("event_group", "⑤"), ("fetch_log_agrees", "③④"), ("filing_doc_agrees", "③④"),
          ("fetch_log", "③④"), ("api_row", "②"), ("filing_fact_api_self", "②")]


def gap_of(name):
    for k, g in GAP_OF:
        if name.startswith(k):
            return g
    return "?"


def mutations(sql):
    M = []
    v12 = sql[sql.index("빈칸 여섯 보완(v1.2 · 2026-12-28) — 파일럿 두 축이 찾은 빈칸"):]
    for name in re.findall(r"CREATE TRIGGER (\w+)", v12):
        kind = "잠금" if re.search(r"_no_(update|delete|dup)$", name) else "규칙"
        M.append(("T:" + name, gap_of(name), "트리거 %s 를 헛돌게(%s)" % (name, kind), neuter(name)))
    add = lambda i, g, d, f: M.append((i, g, d, f))
    # ── 있던 표의 CHECK 3곳 + 있던 보기 1곳
    add("C:run_source", "③", "ledger_run.source 에서 dart_doc·dart_api 빼기", rep(",'dart_doc','dart_api'))", "))"))
    add("C:doc_sha_hex", "④", "filing_doc.sha256 16진수 검사 빼기", rep(" AND sha256 NOT GLOB '*[^0-9a-f]*')", ")"))
    add("C:fact_src", "②", "filing_fact.src 에서 api_self 빼기", rep("src IN ('doc','api_latest','api_self'))", "src IN ('doc','api_latest'))"))
    add("V:run_check", "③", "v_run_check 의 받기 실행 줄 빼기",
        rep("              WHEN r.source IN ('dart_doc','dart_api') THEN (SELECT count(*) FROM fetch_log g WHERE g.run_id = r.run_id)\n", ""))
    # ── ⑥ 사전
    add("C:excl_reason_fmt", "⑥", "뺀 이유 이름 꼴 검사 빼기", rep(" CHECK(length(reason) > 0 AND reason NOT GLOB '*[^a-z0-9_:]*')", ""))
    add("C:excl_kind", "⑥", "뺀 이유 종류 검사 빼기", rep(" CHECK(kind IN ('drop','merge','pipeline'))", ""))
    add("C:excl_note", "⑥", "뺀 이유 설명 빈 값 허용", rep("note   TEXT NOT NULL CHECK(length(note) > 0)", "note   TEXT NOT NULL", nth=1))
    add("S:same_day_dup_drop", "⑥", "첫 값 same_day_dup 의 종류 merge→drop", rep("('same_day_dup',               'merge',", "('same_day_dup',               'drop',"))
    add("S:rcps_merge", "⑥", "첫 값 rcps 의 종류 drop→merge", rep("('rcps',                       'drop',", "('rcps',                       'merge',"))
    add("S:konex_gone", "⑥", "첫 값 konex 이름 바꾸기(파일럿이 쓴 값)", rep("('konex',                      'drop',", "('konexx',                     'drop',"))
    add("S:no_doc_gone", "⑥", "첫 값 no_doc 이름 바꾸기(파일럿 0행 값)", rep("('no_doc',                     'pipeline',", "('no_docx',                    'pipeline',"))
    add("L:hindsight_any", "⑥", "뺀 이유 등록 막이를 '뒤 정보 깃발'이 아니라 모든 깃발 이름으로 넓히기",
        rep("WHERE flag = NEW.reason AND timing = 'after_event_dt')", "WHERE flag = NEW.reason)"))
    # ── ① 깃발
    add("C:flag_name_fmt", "①", "깃발 이름 꼴 검사 빼기", rep(" CHECK(length(flag) > 0 AND flag NOT GLOB '*[^a-z0-9_]*')", ""))
    add("C:flag_timing", "①", "깃발 timing 검사 빼기", rep(" CHECK(timing IN ('by_event_dt','after_event_dt'))", ""))
    add("C:flag_note", "①", "깃발 설명 빈 값 허용", rep("note   TEXT NOT NULL CHECK(length(note) > 0)", "note   TEXT NOT NULL", nth=2))
    add("C:flag_ver_len", "①", "flag_ver 빈 값 허용", rep("flag_ver      TEXT NOT NULL CHECK(length(flag_ver) > 0),", "flag_ver      TEXT NOT NULL,"))
    add("C:flag_seq", "①", "깃발 seq 음수 허용", rep("seq           INTEGER NOT NULL DEFAULT 0 CHECK(seq >= 0),", "seq           INTEGER NOT NULL DEFAULT 0,"))
    add("C:flag_state", "①", "깃발 state 0/1 검사 빼기", rep("state         INTEGER NOT NULL CHECK(state IN (0,1)),", "state         INTEGER NOT NULL,"))
    add("C:flag_no_evid_on_0", "①", "'아니다' 줄에 근거를 달 수 있게", rep(",\n  CHECK(state = 1 OR (seq = 0 AND evid_rcept_no = '' AND val_num IS NULL AND val_text IS NULL))", ""))
    add("L:evid_is_later_lt", "①", "뒤 정보 근거: 같은 날도 '뒤'로 치기(<= → <)", rep("    <= (SELECT event_dt FROM event", "    < (SELECT event_dt FROM event"))
    add("L:evid_not_later_ge", "①", "by_event_dt 근거: 같은 날도 막기(> → >=)",
        rep("     > (SELECT event_dt FROM event WHERE event_id = NEW.event_id AND rule_ver = NEW.rule_ver)\n  BEGIN SELECT RAISE(ABORT, 'by_event_dt",
            "     >= (SELECT event_dt FROM event WHERE event_id = NEW.event_id AND rule_ver = NEW.rule_ver)\n  BEGIN SELECT RAISE(ABORT, 'by_event_dt"))
    add("V:cond_all", "①", "조건용 보기에서 by_event_dt 거름 빼기(뒤 정보도 뜬다)", rep(" AND d.timing = 'by_event_dt'", ""))
    add("V:hind_all", "①", "뒤 정보 보기에서 거름 빼기", rep(" AND d.timing = 'after_event_dt';", ";"))
    add("V:cond_late", "①", "조건용 보기의 late 를 늘 0", rep("(e.entry_basis = 'clock' AND g.created_at > e.known_at) AS late\n  FROM event_flag g", "0 AS late\n  FROM event_flag g"))
    for fl, a, b in [("renewal_suspect", "by_event_dt", "after_event_dt"), ("refile_prev_30d", "by_event_dt", "after_event_dt"),
                     ("same_day_k41", "by_event_dt", "after_event_dt"), ("doc_says_extension", "by_event_dt", "after_event_dt"),
                     ("amended_same_day", "by_event_dt", "after_event_dt"), ("refiled_next_30d", "after_event_dt", "by_event_dt"),
                     ("amended_later", "after_event_dt", "by_event_dt")]:
        pad = lambda t: ("'%s'," % t).ljust(17)
        add("S:timing:" + fl, "①", "첫 값 %s 의 timing 뒤집기(%s→%s)" % (fl, a, b),
            rep(("('%s'," % fl).ljust(23) + pad(a), ("('%s'," % fl).ljust(23) + pad(b)))
    # ── ③④ 받기 기록
    add("C:fl_what", "③", "fetch_log.what 검사 빼기", rep(" CHECK(what IN ('doc','api')),", ","))
    add("C:fl_status_len", "③", "fetch_log.status 빈 값 허용", rep(" CHECK(length(status) > 0),", ","))
    add("C:fl_sha_all", "④", "raw_sha256 꼴 검사 통째로 빼기", rep(" CHECK(raw_sha256 = '' OR (length(raw_sha256) = 64 AND raw_sha256 NOT GLOB '*[^0-9a-f]*')),", ","))
    add("C:fl_sha_hex", "④", "raw_sha256 16진수 검사만 빼기", rep(" AND raw_sha256 NOT GLOB '*[^0-9a-f]*'))", "))"))
    add("C:fl_sha_len", "④", "raw_sha256 길이 검사만 빼기", rep("(length(raw_sha256) = 64 AND raw_sha256 NOT GLOB", "(raw_sha256 NOT GLOB"))
    add("C:fl_bytes", "④", "raw_bytes 음수 허용", rep(" CHECK(raw_bytes >= 0),", ","))
    add("C:fl_kind", "④", "raw_kind 값 검사 빼기", rep(" CHECK(raw_kind IN ('','zip','json','resaved')),", ","))
    add("C:fl_sha_kind", "④", "해시↔대상(raw_kind) 짝 검사 빼기", rep("  CHECK((raw_sha256 = '') = (raw_kind = '')),\n", ""))
    add("C:fl_sha_bytes", "④", "해시↔크기 짝 검사 빼기", rep("  CHECK((raw_sha256 = '') = (raw_bytes = 0)),\n", ""))
    add("C:fl_000_hash", "④", "'받았으면 해시'(공통) 빼기", rep("  CHECK(status <> '000' OR raw_sha256 <> ''),", ""))
    add("C:fl_doc_target", "③", "원문 대상 = 접수번호 14자리 검사 빼기", rep("  CHECK(what <> 'doc' OR (length(target) = 14 AND target NOT GLOB '*[^0-9]*')),\n", ""))
    add("C:fl_doc_hash", "④", "원문: 받음↔해시 짝 검사 빼기", rep("  CHECK(what <> 'doc' OR ((status = '000') = (raw_sha256 <> ''))),", ""))
    add("C:fl_doc_kind", "④", "원문 raw_kind 검사 빼기", rep("  CHECK(what <> 'doc' OR raw_kind IN ('','zip','resaved')),\n", ""))
    add("C:fl_api_target", "③", "API 대상 꼴 검사 빼기", rep("  CHECK(what <> 'api' OR target GLOB '?*:[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]'),\n", ""))
    add("C:fl_api_kind", "④", "API raw_kind 검사 빼기", rep(",\n  CHECK(what <> 'api' OR raw_kind IN ('','json','resaved'))\n", "\n"))
    add("L:fl_run_source", "③", "받기 기록: 실행 종류 대조 빼기", rep("                  AND r.source = CASE NEW.what WHEN 'doc' THEN 'dart_doc' ELSE 'dart_api' END\n", ""))
    add("L:fl_run_clock", "③", "받기 기록: 실행 시각 대조 빼기", rep("                  AND NEW.fetched_at >= r.started_at AND NEW.fetched_at <= r.finished_at)\n  BEGIN SELECT RAISE(ABORT, 'no matching run: fetch_log",
                                                                 ")\n  BEGIN SELECT RAISE(ABORT, 'no matching run: fetch_log"))
    add("V:no_zip_kind", "④", "v_doc_no_zip: zip 이 아닌 해시도 zip 으로 치기", rep(" AND g.raw_kind = 'zip');", ");"))
    add("V:no_zip_time", "④", "v_doc_no_zip: 시각이 달라도 같은 받기로 치기", rep(" AND g.fetched_at = d.fetched_at AND g.raw_kind = 'zip'", " AND g.raw_kind = 'zip'"))
    add("V:no_zip_status", "④", "v_doc_no_zip: 못 받은 기록도 띄우기", rep("  WHERE d.status = '000'\n    AND NOT EXISTS(SELECT 1 FROM fetch_log g WHERE g.what = 'doc'", "  WHERE NOT EXISTS(SELECT 1 FROM fetch_log g WHERE g.what = 'doc'"))
    # ── ② api_self
    add("C:api_row_seq", "②", "api_row.seq 음수 허용", rep("seq        INTEGER NOT NULL CHECK(seq >= 0),                 -- 응답", "seq        INTEGER NOT NULL,                 -- 응답"))
    add("C:api_row_rno", "②", "api_row 접수번호 꼴 검사 빼기", rep("rcept_no   TEXT NOT NULL CHECK(length(rcept_no) = 14 AND rcept_no NOT GLOB '*[^0-9]*'),\n  PRIMARY KEY(target, fetched_at, seq)", "rcept_no   TEXT NOT NULL,\n  PRIMARY KEY(target, fetched_at, seq)"))
    add("L:api_row_013", "②", "자료 없음(013) 응답에도 API 줄 허용", rep(" AND g.fetched_at = NEW.fetched_at AND g.status = '000')", " AND g.fetched_at = NEW.fetched_at)"))
    add("L:self_clock", "②", "api_self: '응답 뒤에 만든 값' 검사 빼기", rep(" AND a.fetched_at <= NEW.created_at\n", "\n"))
    add("L:self_corp", "②", "api_self: 회사 대조 빼기", rep("\n                    AND substr(a.target, -8) = f.corp_code)", ")"))
    add("L:self_any_row", "②", "api_self: 그 회사의 아무 API 줄이나 근거로", rep("WHERE a.rcept_no = NEW.rcept_no AND a.fetched_at", "WHERE a.fetched_at"))
    add("V:fact_api_self", "②", "v_event_fact 에 api_self 섞기", rep("AND x.src = 'doc';", "AND x.src IN ('doc','api_self');"))
    add("V:val_api_latest", "②", "v_event_val 에 api_latest 넣기",
        rep("JOIN filing_fact x ON x.rcept_no = e.root_rcept_no AND x.src IN ('doc','api_self')\n  WHERE NOT EXISTS",
            "JOIN filing_fact x ON x.rcept_no = e.root_rcept_no AND x.src IN ('doc','api_self','api_latest')\n  WHERE NOT EXISTS"))
    add("V:val_no_doc_first", "②", "v_event_val: 원문 우선 빼기(두 줄이 된다)", rep("(y.src = 'doc' AND x.src = 'api_self')", "0"))
    add("V:val_no_latest", "②", "v_event_val: '가장 늦은 판' 고르기 빼기", many(rep("(y.created_at > x.created_at\n", "(0\n"), rep("(y.created_at = x.created_at AND y.parser_ver > x.parser_ver)", "0")))
    add("V:val_src_col", "②", "v_event_val 에 출처 칸 보이기", rep("x.created_at AS made_at,", "x.created_at AS made_at, x.src AS src,"))
    add("V:val_late", "②", "v_event_val 의 late 를 늘 0", rep("(e.entry_basis = 'clock' AND x.created_at > e.known_at) AS late\n  FROM event e JOIN filing_fact x ON x.rcept_no = e.root_rcept_no AND x.src IN ('doc','api_self')",
                                                         "0 AS late\n  FROM event e JOIN filing_fact x ON x.rcept_no = e.root_rcept_no AND x.src IN ('doc','api_self')"))
    add("V:val_follow_amend", "②", "v_event_val: 정정 연결을 따라 정정본 값도 붙이기",
        rep("JOIN filing_fact x ON x.rcept_no = e.root_rcept_no AND x.src IN ('doc','api_self')\n  WHERE NOT EXISTS",
            "JOIN filing_fact x ON (x.rcept_no = e.root_rcept_no OR x.rcept_no IN (SELECT l.from_rcept_no FROM filing_link l WHERE l.to_rcept_no = e.root_rcept_no AND l.link_kind = 'amends')) "
            "AND x.src IN ('doc','api_self')\n  WHERE NOT EXISTS"))
    add("V:cover_all_events", "②", "v_event_val_cover: 뺀 사건도 세기", rep("FROM event WHERE excl_reason = ''),\n       fld", "FROM event),\n       fld"))
    add("V:cover_api_only", "②", "v_event_val_cover: 'api_self 만' 을 'api_self 있음'으로",
        rep("sum(NOT EXISTS(SELECT 1 FROM filing_fact d WHERE d.rcept_no = ev.root_rcept_no AND +d.axis = fld.axis AND +d.field = fld.field AND d.src = 'doc')\n             AND EXISTS(", "sum(EXISTS("))
    add("V:mismatch_text", "②", "v_api_self_mismatch: 글 칸도 넣기", rep("WHERE a.src = 'api_self' AND f.unit <> '글'", "WHERE a.src = 'api_self'"))
    add("V:mismatch_num_only", "②", "v_api_self_mismatch: 숫자만 견주기", rep("(a.val_num IS NOT d.val_num OR a.val_text IS NOT d.val_text)", "(a.val_num IS NOT d.val_num)"))
    add("V:superseded_date", "②", "v_api_self_superseded: 날짜 조건 빼기", rep("\n    AND (SELECT min(rcept_dt) FROM filing WHERE rcept_no = l.from_rcept_no) < date(x.created_at, '+9 hours');", ";"))
    # ── ⑤ 묶음
    add("C:grp_rule_len", "⑤", "event_group_fact.rule_ver 빈 값 허용", rep("rule_ver   TEXT NOT NULL CHECK(length(rule_ver) > 0),", "rule_ver   TEXT NOT NULL,"))
    add("C:grp_name_len", "⑤", "event_group_fact.dup_group 빈 값 허용", rep("dup_group  TEXT NOT NULL CHECK(length(dup_group) > 0),", "dup_group  TEXT NOT NULL,"))
    add("C:grp_calc_len", "⑤", "calc_ver 빈 값 허용", rep("calc_ver   TEXT NOT NULL CHECK(length(calc_ver) > 0),", "calc_ver   TEXT NOT NULL,"))
    add("C:grp_how", "⑤", "how 값 검사 빼기", rep(" CHECK(how IN ('sum','max','ratio_of_sums')),", ","))
    add("C:grp_n_members", "⑤", "n_members >= 2 검사 빼기", rep(" CHECK(n_members >= 2),", ","))
    add("L:grp_members_all", "⑤", "합친 사건 수에 빠진(drop) 사건도 세기",
        rep("AND (m.excl_reason = '' OR d.kind = 'merge'))\n  BEGIN SELECT RAISE(ABORT, 'n_members", "AND 1)\n  BEGIN SELECT RAISE(ABORT, 'n_members"))
    add("L:grp_closed_merged_only", "⑤", "묶음 닫기: 합쳐진 사건만 막고 세는 사건은 받기",
        rep("WHEN NEW.dup_group <> ''\n   AND EXISTS(SELECT 1 FROM event_group_fact g", "WHEN NEW.dup_group <> '' AND NEW.excl_reason <> ''\n   AND EXISTS(SELECT 1 FROM event_group_fact g"))
    add("L:grp_closed_counted_only", "⑤", "묶음 닫기: 세는 사건만 막고 합쳐진 사건은 받기",
        rep("WHEN NEW.dup_group <> ''\n   AND EXISTS(SELECT 1 FROM event_group_fact g", "WHEN NEW.dup_group <> '' AND NEW.excl_reason = ''\n   AND EXISTS(SELECT 1 FROM event_group_fact g"))
    add("V:grp_val_all", "⑤", "v_event_group_val: 묶음의 모든 사건에 붙이기(겹쳐 세짐)", rep(" AND e.dup_group = g.dup_group AND e.excl_reason = '';", " AND e.dup_group = g.dup_group;"))
    add("V:grp_val_late", "⑤", "v_event_group_val 의 late 를 늘 0", rep("(e.entry_basis = 'clock' AND g.created_at > e.known_at) AS late\n  FROM event_group_fact g", "0 AS late\n  FROM event_group_fact g"))
    add("V:grp_check_all", "⑤", "v_event_group_check: 빠진(drop) 사건의 값도 더하기", rep("AND (m.excl_reason = '' OR d.kind = 'merge')) AS members_sum", "AND 1) AS members_sum"))
    add("V:grp_check_n", "⑤", "v_event_group_check: n_with_val 에 빠진 사건도 세기", rep("AND (m.excl_reason = '' OR d.kind = 'merge')) AS n_with_val", "AND 1) AS n_with_val"))
    if FIXED:   # ── 비평이 더한 장치
        add("Z:flag_clock_known", "①", "(비평) 깃발 시각 ≥ known_at 검사 빼기",
            rep("WHEN NEW.created_at < (SELECT known_at FROM event WHERE event_id = NEW.event_id AND rule_ver = NEW.rule_ver)\n    OR (", "WHEN ("))
        add("Z:flag_clock_evid", "①", "(비평) 깃발 시각 ≥ 근거 공시를 본 시각 검사 빼기",
            rep("\n    OR (NEW.evid_rcept_no <> '' AND NEW.created_at < (SELECT min(first_seen_at) FROM filing WHERE rcept_no = NEW.evid_rcept_no))", ""))
        add("Z:cond_one_group", "①", "(비평) 한 줄 보기에서 묶기 빼기(근거 줄마다 한 줄)",
            rep("  FROM v_event_flag_cond GROUP BY event_id, rule_ver, flag, flag_ver;", "  FROM v_event_flag_cond GROUP BY event_id, rule_ver, flag, flag_ver, seq;"))
        add("Z:val_ontime", "②", "(비평) v_event_val: '제때 만든 값 먼저' 빼기",
            many(rep("(e.entry_basis = 'clock' AND y.created_at <= e.known_at AND x.created_at > e.known_at)", "0"),
                 rep("(e.entry_basis <> 'clock' OR (y.created_at <= e.known_at) = (x.created_at <= e.known_at))", "1")))
        add("Z:stale_newer", "②", "(비평) v_api_self_stale: '더 새 응답' 조건 빼기", rep(" AND g.fetched_at > a.fetched_at AND g.fetched_at <= x.created_at", " AND g.fetched_at <= x.created_at"))
        add("Z:hash_changed_kind", "④", "(비평) v_fetch_hash_changed: 대상 종류를 안 가르기", rep("GROUP BY what, target, raw_kind HAVING", "GROUP BY what, target HAVING"))
        add("Z:hash_shared_status", "④", "(비평) v_fetch_hash_shared: 못 받은 것도 넣기", rep("FROM fetch_log WHERE status = '000' AND raw_sha256 <> ''\n  GROUP BY what, raw_kind, raw_sha256", "FROM fetch_log WHERE raw_sha256 <> ''\n  GROUP BY what, raw_kind, raw_sha256"))
        add("Z:grp_key_subject", "⑤", "(비평) 묶음: 주체 대조 빼기", rep("(m.subject_corp_code <> NEW.subject_corp_code OR m.event_dt", "(m.event_dt"))
        add("Z:grp_key_date", "⑤", "(비평) 묶음: 날짜 대조 빼기", rep(" OR m.event_dt <> NEW.event_dt OR", " OR"))
        add("Z:grp_key_kind", "⑤", "(비평) 묶음: 종류 대조 빼기", rep(" OR m.event_kind <> NEW.event_kind))", "))"))
        add("Z:suspect_orphan", "⑤", "(비평) v_event_group_suspect: 대표 없는 합침 조건 빼기", rep("(sum(coalesce(d.kind, '') = 'merge') > 0 AND sum(e.excl_reason = '' AND e.dup_group <> '') <> 1)", "0"))
        add("Z:suspect_split", "⑤", "(비평) v_event_group_suspect: 묶음 둘 조건 빼기", rep("\n          OR count(DISTINCT CASE WHEN e.dup_group <> '' THEN e.dup_group END) > 1", ""))
        add("Z:suspect_outside", "⑤", "(비평) v_event_group_suspect: 묶음 밖 깨끗한 사건 조건 빼기", rep("\n          OR sum(e.excl_reason = '' AND e.dup_group = '') > 0", ""))
    return M


# 빼도 결과가 달라지지 않는 변이 — 같은 것을 다른 장치가 또 막고 있다(시험으로는 가를 수 없다). 까닭을 적어 둔다.
EQUIV = {
    "C:fl_kind": "원문·API 따로 둔 raw_kind 검사 둘이 같은 값을 다 막는다(what 이 doc/api 뿐이라)",
    "C:fl_doc_target": "원문 대상은 원장에 있는 접수번호여야 하고(fetch_log_needs_filing) 원장 접수번호는 14자리 숫자다",
    "C:grp_rule_len": "빈 rule_ver 의 사건은 있을 수 없어 '합친 사건 수' 대조(event_group_fact_members)에서 걸린다",
    "C:grp_name_len": "묶음 이름이 빈 사건은 합쳐진 사건이 될 수 없어 n_members >= 2 와 사건 수 대조에서 걸린다",
}


def do_mut():
    print()
    print("== 1. 변이 시험 — 장치를 하나씩 뺀 스키마로 test_schema.py 를 돌린다")
    P, F, crash = run_tests(SQL)
    print("  변이 없음: 통과 %d / 전체 %d%s" % (len(P), len(P) + len(F), (" · 멈춤 " + crash) if crash else ""))
    assert not F and not crash, "변이 전에 이미 실패가 있다"
    base_total = len(P)
    M = mutations(SQL)
    seen, surv, equiv, by_gap = set(), [], [], Counter()
    for mid, gap, desc, fn in M:
        assert mid not in seen
        seen.add(mid)
        mut = fn(SQL)
        assert mut != SQL, mid
        try:
            sqlite3.connect(":memory:").executescript(mut)
        except sqlite3.Error as e:                # 첫 값을 넣다가 다른 장치에 걸렸다 = 스키마를 올리는 순간 드러난다
            by_gap[(gap, True)] += 1
            print("  [잡힘]     %-28s %-3s %s — 스키마가 안 올라간다: %s" % (mid, gap, desc, str(e)[:70]))
            continue
        P, F, crash = run_tests(mut)
        caught = bool(F or crash)
        if not caught and mid in EQUIV:
            equiv.append((mid, gap, desc))
            print("  [겹친 검사] %-28s %-3s %s — %s" % (mid, gap, desc, EQUIV[mid]))
            continue
        by_gap[(gap, caught)] += 1
        if caught:
            how = ("멈춤 " + crash) if crash else ("%d개: %s" % (len(F), ", ".join(x.split(" ")[0] for x in F[:4])))
            print("  [잡힘]     %-28s %-3s %s — %s" % (mid, gap, desc, how))
        else:
            surv.append((mid, gap, desc))
            print("  [살아남음] %-28s %-3s %s" % (mid, gap, desc))
    print()
    print("  변이 %d개 · 잡힘 %d · 살아남음 %d · 겹친 검사(빼도 다른 장치가 같은 것을 막아 결과가 같다) %d (시험 %d항목)"
          % (len(seen), sum(v for (g, c), v in by_gap.items() if c), len(surv), len(equiv), base_total))
    print("  빈칸별(잡힘/전체):", {g: "%d/%d" % (by_gap[(g, True)], by_gap[(g, True)] + by_gap[(g, False)]) for g in sorted({g for g, _ in by_gap})})
    for s in surv:
        print("   살아남음:", s[0], "—", s[1], s[2])


# ════════════════════════════════════════════════════════════════ 2. 뚫기
T = "2026-12-27T10:00:00Z"
R, A_, P_, B_, S_, O_ = "20250310800123", "20250426800777", "20250220800001", "20250310000555", "20250310800777", "20250310800900"
R2, R3 = "20250310800124", "20250310800125"
L1, L2 = "20261229800005", "20261229800009"
F_COLS = "(rcept_no,corp_code,pblntf_ty,stock_code_seen,corp_name_seen,corp_cls_seen,report_nm_seen,rm_seen,rcept_dt,first_seen_at,seen_mode,run_id)"
EV = ("INSERT INTO event(event_id,rule_ver,event_kind,root_rcept_no,root_corp_code,subject_corp_code,event_dt,known_at,entry_basis,created_at,dup_group,excl_reason) "
      "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)")
FLG = "INSERT INTO event_flag(event_id,rule_ver,flag,flag_ver,seq,state,evid_rcept_no,val_num,val_text,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)"
FL = "INSERT INTO fetch_log(what,target,fetched_at,status,raw_sha256,raw_bytes,raw_kind,run_id) VALUES(?,?,?,?,?,?,?,?)"
FF = "INSERT INTO filing_fact VALUES(?,?,?,?,?,?,?,?,?,?)"
GF = "INSERT INTO event_group_fact(rule_ver,dup_group,calc_ver,axis,field,how,val_num,n_members,created_at) VALUES(?,?,?,?,?,?,?,?,?)"
H1, H2 = "ab" * 32, "cd" * 32
API = "tsstkAqTrctrCnsDecsn:00111111"


def base():
    c = sqlite3.connect(":memory:")
    c.executescript(SQL)
    for r in [("bf1", "2026-12-27T09:00:00Z", "2026-12-27T09:40:00Z", "backfill", "dart_list"),
              ("lv1", "2026-12-29T11:10:00Z", "2026-12-29T11:12:00Z", "live", "dart_list"),
              ("doc1", "2026-12-27T10:00:00Z", "2026-12-27T10:30:00Z", "backfill", "dart_doc"),
              ("api1", "2026-12-27T10:00:00Z", "2026-12-27T10:30:00Z", "backfill", "dart_api"),
              ("api2", "2026-12-28T10:00:00Z", "2026-12-28T10:30:00Z", "backfill", "dart_api"),
              ("apiL", "2026-12-29T11:10:00Z", "2026-12-29T11:30:00Z", "live", "dart_api")]:
        c.execute("INSERT INTO ledger_run VALUES(?,?,?,?,?,'s',1,1,0,1)", r)
    c.execute("INSERT INTO fact_field VALUES('retire','retire_shares','주','')")
    return c


def fil(c, rno=R, corp="00111111", ty="I", title="주식소각결정", dt="2025-03-10", seen="2026-12-27T09:05:34Z", mode="backfill", run="bf1"):
    c.execute("INSERT INTO filing%s VALUES(?,?,?,?,?,?,?,?,?,?,?,?)" % F_COLS, (rno, corp, ty, "005930", "가", "Y", title, "유", dt, seen, mode, run))


def ev(c, rno=R, rule="e1", dt="2025-03-10", at=T, basis="assumed_next_day", grp="", excl="", corp="00111111", n=0, kind="retire", verb="INSERT"):
    c.execute(EV.replace("INSERT", verb, 1), ("%s:%s#%d" % (rno, corp, n), rule, kind, rno, corp, corp, dt, at, basis, at, grp, excl))
    return "%s:%s#%d" % (rno, corp, n)


def blocked(fn):
    try:
        fn()
    except sqlite3.Error as e:
        return str(e)
    return None


def has_view(c, name):
    return c.execute("SELECT count(*) FROM sqlite_master WHERE type='view' AND name=?", (name,)).fetchone()[0] == 1


RES = []


def attack(aid, gap, desc):
    def deco(fn):
        try:
            verdict, note = fn()
        except Exception as e:                   # 공격 준비가 막혔다 = 그 길이 닫혔다
            verdict, note = "막힘", "%s: %s" % (type(e).__name__, str(e)[:90])
        RES.append((aid, gap, verdict))
        print("  [%s] %s %s — %s" % (verdict, aid, desc, note))
        return fn
    return deco


def all_blocked(msgs):
    return all(m is not None for m in msgs)


def do_attack():
    print()
    print("== 2. 뚫기(메모리 DB)")
    q = lambda c, s, a=(): c.execute(s, a).fetchall()

    # ───────────── ① 사건 깃발
    print(" ① 사건 깃발")

    @attack("A①1", "①", "사건일 뒤 공시를 근거로 '그때 알 수 있던' 깃발(by_event_dt)을 세우기")
    def _():
        c = base(); fil(c); fil(c, A_, dt="2025-04-26", title="[기재정정]주식소각결정"); e = ev(c)
        m = blocked(lambda: c.execute(FLG, (e, "e1", "renewal_suspect", "f1", 0, 1, A_, None, None, T)))
        return ("막힘", m) if m else ("뚫림", "들어갔다")

    @attack("A①2", "①", "같은 사건·같은 깃발·같은 판·같은 줄을 두 번(그냥 / OR REPLACE / OR IGNORE)")
    def _():
        c = base(); fil(c); e = ev(c)
        c.execute(FLG, (e, "e1", "renewal_suspect", "f1", 0, 1, "", None, None, T))
        ms = [blocked(lambda v=v: c.execute(FLG.replace("INSERT", v, 1), (e, "e1", "renewal_suspect", "f1", 0, 1, "", 9, None, T)))
              for v in ("INSERT", "INSERT OR REPLACE", "INSERT OR IGNORE")]
        n = q(c, "SELECT count(*), max(val_num) FROM event_flag")[0]
        return ("막힘", "셋 다 오류 · 행 %d" % n[0]) if all_blocked(ms) and n == (1, None) else ("뚫림", str(ms))

    @attack("A①3", "①", "'섰다'를 '아니다'로 덮기(OR REPLACE) · 다른 줄 번호로 '아니다' 넣기")
    def _():
        c = base(); fil(c); e = ev(c)
        c.execute(FLG, (e, "e1", "renewal_suspect", "f1", 0, 1, "", None, None, T))
        ms = [blocked(lambda: c.execute(FLG.replace("INSERT", "INSERT OR REPLACE", 1), (e, "e1", "renewal_suspect", "f1", 0, 0, "", None, None, T))),
              blocked(lambda: c.execute(FLG, (e, "e1", "renewal_suspect", "f1", 1, 0, "", None, None, T)))]
        return ("막힘", ms[0]) if all_blocked(ms) else ("뚫림", str(ms))

    @attack("A①4", "①", "사전의 timing 을 바꿔치기(UPDATE / DELETE / OR REPLACE)해 뒤 정보를 조건용으로")
    def _():
        c = base()
        ms = [blocked(lambda: c.execute("UPDATE event_flag_dict SET timing='by_event_dt' WHERE flag='amended_later'")),
              blocked(lambda: c.execute("DELETE FROM event_flag_dict WHERE flag='amended_later'")),
              blocked(lambda: c.execute("INSERT OR REPLACE INTO event_flag_dict VALUES('amended_later','by_event_dt','x')"))]
        t = q(c, "SELECT timing FROM event_flag_dict WHERE flag='amended_later'")
        return ("막힘", "셋 다 오류 · timing 그대로") if all_blocked(ms) and t == [("after_event_dt",)] else ("뚫림", str(ms))

    @attack("A①5", "①", "뒤 정보를 새 이름으로 by_event_dt 등록하고 근거 없이 세우기")
    def _():
        c = base(); fil(c); e = ev(c)
        m = blocked(lambda: (c.execute("INSERT INTO event_flag_dict VALUES('amended_later_v2','by_event_dt','뒤에 정정이 붙었다')"),
                             c.execute(FLG, (e, "e1", "amended_later_v2", "f1", 0, 1, "", None, None, T))))
        n = q(c, "SELECT count(*) FROM v_event_flag_cond WHERE flag='amended_later_v2'")[0][0]
        return ("막힘", m) if m else ("뚫림", "조건용 보기에 %d줄 — 사전에 적는 timing 은 등록하는 쪽 말을 믿는다" % n)

    @attack("A①6", "①", "clock 사건: 같은 날이지만 known_at 뒤에 처음 본 공시를 근거로, 만든 시각을 known_at 으로 적기")
    def _():
        c = base()
        fil(c, L1, dt="2026-12-29", seen="2026-12-29T11:10:30Z", mode="live", run="lv1")
        fil(c, L2, dt="2026-12-29", seen="2026-12-29T11:11:50Z", mode="live", run="lv1", title="[기재정정]주식소각결정")
        e = ev(c, L1, dt="2026-12-29", at="2026-12-29T11:10:30Z", basis="clock")
        m = blocked(lambda: c.execute(FLG, (e, "e1", "amended_same_day", "f1", 0, 1, L2, None, None, "2026-12-29T11:10:30Z")))
        if m:
            return "막힘", m
        return "뚫림", "조건용 보기 late = %s (known_at 11:10:30 · 근거를 본 시각 11:11:50)" % q(c, "SELECT late FROM v_event_flag_cond")[0][0]

    @attack("A①7", "①", "깃발 만든 시각을 사건을 안 시각(known_at)보다 이르게 적기")
    def _():
        c = base()
        fil(c, L1, dt="2026-12-29", seen="2026-12-29T11:10:30Z", mode="live", run="lv1")
        e = ev(c, L1, dt="2026-12-29", at="2026-12-29T11:10:30Z", basis="clock")
        m = blocked(lambda: c.execute(FLG, (e, "e1", "refile_prev_30d", "f1", 0, 1, "", None, None, "2026-12-29T09:00:00Z")))
        return ("막힘", m) if m else ("뚫림", "들어갔다 · late = %s" % q(c, "SELECT late FROM v_event_flag_cond")[0][0])

    @attack("A①8", "①", "근거가 두 줄인 깃발을 조건용 보기로 사건에 붙이면 사건이 두 번 세지나")
    def _():
        c = base(); fil(c); fil(c, B_, ty="B", title="주요사항보고서(자기주식취득결정)"); fil(c, "20250310000556", ty="B", title="주요사항보고서(자기주식처분결정)"); e = ev(c)
        c.execute(FLG, (e, "e1", "same_day_k41", "f1", 0, 1, B_, None, "취득", T))
        c.execute(FLG, (e, "e1", "same_day_k41", "f1", 1, 1, "20250310000556", None, "처분", T))
        n = q(c, "SELECT count(*) FROM event x JOIN v_event_flag_cond g ON g.event_id=x.event_id AND g.rule_ver=x.rule_ver WHERE g.flag='same_day_k41' AND g.state=1")[0][0]
        if has_view(c, "v_event_flag_cond_one"):
            n1 = q(c, "SELECT count(*), max(n_evid) FROM event x JOIN v_event_flag_cond_one g ON g.event_id=x.event_id AND g.rule_ver=x.rule_ver WHERE g.flag='same_day_k41' AND g.state=1")[0]
            return "보임", "줄 보기로는 %d줄 · 한 줄 보기 v_event_flag_cond_one 로는 %d줄(근거 %d)" % (n, n1[0], n1[1])
        return ("뚫림", "사건 1건이 %d줄 — 한 줄짜리 보기가 없다" % n) if n > 1 else ("막힘", "1줄")

    @attack("A①9", "①", "다른 회사의 공시를 근거로 달기")
    def _():
        c = base(); fil(c); fil(c, O_, corp="00222222", ty="B", title="주요사항보고서(자기주식취득결정)"); e = ev(c)
        m = blocked(lambda: c.execute(FLG, (e, "e1", "same_day_k41", "f1", 0, 1, O_, None, None, T)))
        return ("막힘", m) if m else ("뚫림", "들어갔다 — 근거 공시의 회사는 보지 않는다")

    @attack("A①10", "①", "뒤 정보 깃발(amended_later)이 조건용 보기에 뜨나 · 같은 날 공시를 '뒤' 근거로")
    def _():
        c = base(); fil(c); fil(c, A_, dt="2025-04-26", title="[기재정정]주식소각결정"); fil(c, S_, title="[기재정정]주식소각결정"); e = ev(c)
        c.execute(FLG, (e, "e1", "amended_later", "f1", 0, 1, A_, None, None, T))
        n = q(c, "SELECT count(*) FROM v_event_flag_cond")[0][0]
        m = blocked(lambda: c.execute(FLG, (e, "e1", "amended_later", "f1", 1, 1, S_, None, None, T)))
        return ("막힘", "조건용 보기 0줄 · 같은 날 근거는 거부") if n == 0 and m else ("뚫림", "조건용 보기 %d줄 / %s" % (n, m))

    @attack("A①11", "①", "깃발 규칙 판 둘(f1 섰다 · f2 아니다) — 판을 안 가리고 보면 한 사건이 두 답")
    def _():
        c = base(); fil(c); e = ev(c)
        c.execute(FLG, (e, "e1", "renewal_suspect", "f1", 0, 1, "", None, None, T))
        c.execute(FLG, (e, "e1", "renewal_suspect", "f2", 0, 0, "", None, None, T))
        r = q(c, "SELECT group_concat(state) FROM v_event_flag_cond WHERE flag='renewal_suspect'")[0][0]
        return "설계", "보기에 state %s 두 줄 — flag_ver 를 꼭 지정해야 한다(rule_ver 와 같은 약속)" % r

    # ───────────── ② api_self
    print(" ② api_self")

    def api_fetch(c, at="2026-12-27T10:05:00Z", run="api1", rows=(R,), target=API, status="000"):
        c.execute(FL, ("api", target, at, status, H1, 100, "json", run))
        for i, r in enumerate(rows):
            c.execute("INSERT INTO api_row VALUES(?,?,?,?)", (target, at, i, r))

    TV = "2026-12-27T10:10:00Z"

    @attack("A②1", "②", "근거 없이 api_self 넣기(그냥 / OR REPLACE / OR IGNORE)")
    def _():
        c = base(); fil(c)
        ms = [blocked(lambda v=v: c.execute(FF.replace("INSERT", v, 1), (R, "a1", "api_self", 0, "retire", "retire_shares", 1, None, "", TV)))
              for v in ("INSERT", "INSERT OR REPLACE", "INSERT OR IGNORE")]
        n = q(c, "SELECT count(*) FROM filing_fact")[0][0]
        return ("막힘", "셋 다 오류 · 행 0") if all_blocked(ms) and n == 0 else ("뚫림", str(ms))

    @attack("A②2", "②", "API 가 정정본 번호만 돌려줬는데 그 값(마지막 정정본 값)을 뿌리 밑에 api_self 로")
    def _():
        c = base(); fil(c); fil(c, A_, dt="2025-04-26", title="[기재정정]주식소각결정")
        api_fetch(c, rows=(A_,))
        m = blocked(lambda: c.execute(FF, (R, "a1", "api_self", 0, "retire", "retire_shares", 900000, None, "", TV)))
        return ("막힘", m) if m else ("뚫림", "들어갔다")

    @attack("A②3", "②", "정정본 번호 밑의 api_self·원문 값이 원공시 사건에 붙나(정정 연결이 있어도)")
    def _():
        c = base(); fil(c); fil(c, A_, dt="2025-04-26", title="[기재정정]주식소각결정")
        api_fetch(c, rows=(A_,))
        c.execute(FF, (A_, "a1", "api_self", 0, "retire", "retire_shares", 900000, None, "", TV))
        c.execute(FF, (A_, "p1", "doc", 0, "retire", "retire_shares", 900000, None, "", TV))
        c.execute("INSERT INTO filing_link VALUES(?,'amends',?,'x',1,'L1',?)", (A_, R, T))
        e = ev(c)
        n = (q(c, "SELECT count(*) FROM v_event_val WHERE event_id=?", (e,))[0][0], q(c, "SELECT count(*) FROM v_event_fact WHERE event_id=?", (e,))[0][0])
        m = blocked(lambda: ev(c, A_, dt="2025-04-26"))
        return ("막힘", "v_event_val %d줄 · v_event_fact %d줄 · 정정본을 뿌리로 한 깨끗한 사건은 거부" % n) if n == (0, 0) and m else ("뚫림", "%s / %s" % (n, m))

    @attack("A②4", "②", "옛 응답(정정 전 · 뿌리 번호 줄)을 근거 삼아, 정정 뒤 응답의 값을 뿌리 밑에 새 파서 판으로")
    def _():
        c = base(); fil(c); fil(c, A_, dt="2025-04-26", title="[기재정정]주식소각결정")
        api_fetch(c, rows=(R,))
        c.execute(FF, (R, "a1", "api_self", 0, "retire", "retire_shares", 1000000, None, "", TV))
        api_fetch(c, at="2026-12-28T10:05:00Z", run="api2", rows=(A_,))                     # 더 새 응답에는 뿌리 번호 줄이 없다
        m = blocked(lambda: c.execute(FF, (R, "a2", "api_self", 0, "retire", "retire_shares", 900000, None, "", "2026-12-28T10:10:00Z")))
        if m:
            return "막힘", m
        e = ev(c)
        v = q(c, "SELECT val_num FROM v_event_val WHERE event_id=?", (e,))
        if has_view(c, "v_api_self_stale"):
            s = q(c, "SELECT rcept_no, parser_ver FROM v_api_self_stale")
            return "보임", "사건에 붙는 값 %s · 살펴볼 보기 v_api_self_stale 에 %s" % (v, s)
        return "뚫림", "들어갔고 사건에 붙는 값이 %s (정정본 값) — 어느 응답의 값인지 DB 는 모른다" % v

    @attack("A②5", "②", "다른 API(공시 목록 등)의 응답 줄을 근거로 삼기")
    def _():
        c = base(); fil(c)
        api_fetch(c, target="list:00111111", rows=(R,))
        m = blocked(lambda: c.execute(FF, (R, "a1", "api_self", 0, "retire", "retire_shares", 900000, None, "", TV)))
        return ("막힘", m) if m else ("뚫림", "들어갔다 — 대상 이름(API 이름)은 러너가 적는 글이라 구조화 API 인지 못 가린다")

    @attack("A②6", "②", "api_self 를 응답을 받기 전 시각으로 · 자료 없음(013) 응답에 API 줄 달기 · 다른 회사 응답")
    def _():
        c = base(); fil(c)
        api_fetch(c, rows=(R,))
        ms = [blocked(lambda: c.execute(FF, (R, "a0", "api_self", 0, "retire", "retire_shares", 1, None, "", "2026-12-27T10:04:59Z")))]
        c.execute(FL, ("api", "x:00111111", "2026-12-27T10:06:00Z", "013", "", 0, "", "api1"))
        ms.append(blocked(lambda: c.execute("INSERT INTO api_row VALUES('x:00111111','2026-12-27T10:06:00Z',0,?)", (R,))))
        fil(c, R2)
        api_fetch(c, at="2026-12-27T10:07:00Z", target="tsstkAqTrctrCnsDecsn:00222222", rows=(R2,))
        ms.append(blocked(lambda: c.execute(FF, (R2, "a1", "api_self", 0, "retire", "retire_shares", 1, None, "", TV))))
        return ("막힘", "셋 다 오류") if all_blocked(ms) else ("뚫림", str(ms))

    @attack("A②7", "②", "clock 사건: 제때 받은 api_self 값이 있는데 뒤에(정정이 붙어) 원문을 받으면 late=1 이 돼 'late=0 만' 에서 빠지나")
    def _():
        c = base()
        fil(c, L1, dt="2026-12-29", seen="2026-12-29T11:10:30Z", mode="live", run="lv1")
        api_fetch(c, at="2026-12-29T11:12:00Z", run="apiL", rows=(L1,))
        c.execute(FF, (L1, "a1", "api_self", 0, "retire", "retire_shares", 7, None, "", "2026-12-29T11:13:00Z"))
        e = ev(c, L1, dt="2026-12-29", at="2026-12-29T11:14:00Z", basis="clock")
        before = q(c, "SELECT val_num, late FROM v_event_val WHERE event_id=?", (e,))
        c.execute(FF, (L1, "p1", "doc", 0, "retire", "retire_shares", 7, None, "", "2027-01-20T05:00:00Z"))     # 뒤에 정정이 붙어 원공시 원문을 받았다
        after = q(c, "SELECT val_num, late FROM v_event_val WHERE event_id=?", (e,))
        n0 = q(c, "SELECT count(*) FROM v_event_val WHERE event_id=? AND late=0", (e,))[0][0]
        return ("막힘", "원문을 받은 뒤에도 %s — 제때 값이 남는다" % after) if n0 == 1 else \
               ("뚫림", "받기 전 %s → 받은 뒤 %s · 'late=0 만' 에 %d줄 — 나중에 정정된 사건만 빠진다(미래를 보고 고름)" % (before, after, n0))

    @attack("A②8", "②", "문서 말대로 made_at 으로 잘라 판을 고정하기(뒤에 원문 값이 더해진 사건)")
    def _():
        c = base(); fil(c); api_fetch(c, rows=(R,))
        c.execute(FF, (R, "a1", "api_self", 0, "retire", "retire_shares", 1000000, None, "", TV))
        e = ev(c)
        c.execute(FF, (R, "p1", "doc", 0, "retire", "retire_shares", 1000000, None, "", "2027-01-20T05:00:00Z"))
        n = q(c, "SELECT count(*) FROM v_event_val WHERE event_id=? AND made_at <= '2026-12-31T00:00:00Z'", (e,))[0][0]
        if n == 1:
            return "막힘", "1줄"
        if FIXED:
            return "설계", "%d줄 — 보기로는 판을 고정할 수 없다. '고정하려면 made_at 으로 자른다'던 문서 말을 고쳤다(DB 사본을 고정한다)" % n
        return "뚫림", "%d줄 — 자르면 옛 값으로 돌아가지 않고 그 사건이 통째로 빠진다(보기는 이미 가장 늦은 값을 골랐다). 문서 말이 틀렸다" % n

    @attack("A②9", "②", "api_self 행의 flag 칸에 출처 표시(rcept_eq_orig)를 적어 v_event_val 로 새기")
    def _():
        c = base(); fil(c); api_fetch(c, rows=(R,))
        m = blocked(lambda: c.execute(FF, (R, "a1", "api_self", 0, "retire", "retire_shares", 1, None, "rcept_eq_orig", TV)))
        e = ev(c)
        return ("막힘", m) if m else ("뚫림", "v_event_val.flag = %s — 출처가 flag 칸으로 샌다(문서 약점 18 에 적혀 있다)" % q(c, "SELECT flag FROM v_event_val WHERE event_id=?", (e,))[0][0])

    @attack("A②10", "②", "옛 받기 기록에 API 줄을 나중에 덧붙여 근거 만들기")
    def _():
        c = base(); fil(c); fil(c, R2)
        api_fetch(c, rows=(R,))
        m = blocked(lambda: (c.execute("INSERT INTO api_row VALUES(?,?,7,?)", (API, "2026-12-27T10:05:00Z", R2)),
                             c.execute(FF, (R2, "a1", "api_self", 0, "retire", "retire_shares", 5, None, "", TV))))
        return ("막힘", m) if m else ("뚫림", "들어갔다 — DB 는 응답을 읽지 못한다(문서 약점 20)")

    @attack("A②11", "②", "이미 정정 연결이 가리키는 뿌리에 api_self 넣기(API 가 번호를 안 바꾼 경우)")
    def _():
        c = base(); fil(c); fil(c, A_, dt="2025-04-26", title="[첨부정정]주식소각결정")
        c.execute("INSERT INTO filing_link VALUES(?,'amends',?,'x',1,'L1',?)", (A_, R, T))
        api_fetch(c, rows=(R,))
        m = blocked(lambda: c.execute(FF, (R, "a1", "api_self", 0, "retire", "retire_shares", 1, None, "", TV)))
        if m:
            return "막힘", m
        return "보임", "들어가지만 v_api_self_superseded 에 %s" % q(c, "SELECT rcept_no, from_rcept_no FROM v_api_self_superseded")

    # ───────────── ③ 받기 실행
    print(" ③ 받기 실행")

    @attack("A③1", "③", "받기 실행(dart_doc · dart_api)으로 원장 행 넣기")
    def _():
        c = base()
        ms = [blocked(lambda r=r: fil(c, seen="2026-12-27T10:05:00Z", run=r)) for r in ("doc1", "api1")]
        return ("막힘", ms[0]) if all_blocked(ms) else ("뚫림", str(ms))

    @attack("A③2", "③", "실행 기록 없는 받기 기록(그냥 / OR IGNORE) · 실행 시각 밖")
    def _():
        c = base(); fil(c)
        ms = [blocked(lambda v=v: c.execute(FL.replace("INSERT", v, 1), ("doc", R, "2026-12-27T10:05:00Z", "000", H1, 5, "zip", "none"))) for v in ("INSERT", "INSERT OR IGNORE")]
        ms.append(blocked(lambda: c.execute(FL, ("doc", R, "2026-12-27T10:31:00Z", "000", H1, 5, "zip", "doc1"))))
        return ("막힘", ms[0]) if all_blocked(ms) else ("뚫림", str(ms))

    @attack("A③3", "③", "받기 기록을 다른 종류 실행에 붙이기(원문→목록 실행 · 원문→API 실행 · API→원문 실행)")
    def _():
        c = base(); fil(c)
        ms = [blocked(lambda: c.execute(FL, ("doc", R, "2026-12-27T09:05:00Z", "000", H1, 5, "zip", "bf1"))),
              blocked(lambda: c.execute(FL, ("doc", R, "2026-12-27T10:05:00Z", "000", H1, 5, "zip", "api1"))),
              blocked(lambda: c.execute(FL, ("api", API, "2026-12-27T10:05:00Z", "000", H1, 5, "json", "doc1")))]
        return ("막힘", ms[0]) if all_blocked(ms) else ("뚫림", str(ms))

    @attack("A③4", "③", "받기 실행·받기 기록 없이 원문 기록(filing_doc)만 넣기")
    def _():
        c = base(); fil(c)
        m = blocked(lambda: c.execute("INSERT INTO filing_doc VALUES(?,?,'000',?,10)", (R, T, H2)))
        if m:
            return "막힘", m
        return "보임", "들어간다(12/27 파일럿이 이 꼴이라 일부러 받는다) · v_doc_no_zip 에 %d줄" % q(c, "SELECT count(*) FROM v_doc_no_zip")[0][0]

    @attack("A③5", "③", "보호예수 줄을 받기 실행에 붙이기")
    def _():
        c = base()
        m = blocked(lambda: c.execute("INSERT INTO lockup_row(src,row_hash,row_key,short_code,first_seen_at,seen_mode,run_id) VALUES('kind',?,?,'005930','2026-12-27T10:05:00Z','backfill','doc1')", ("a" * 64, "k" * 64)))
        return ("막힘", m) if m else ("뚫림", "들어갔다")

    @attack("A③6", "③④", "같은 받기를 두 표가 다르게 말하기: fetch_log 는 받았다(000) · filing_doc 은 못 받았다(014) — 두 순서 모두")
    def _():
        c = base(); fil(c); fil(c, R2)
        c.execute(FL, ("doc", R, "2026-12-27T10:05:00Z", "000", H1, 5, "zip", "doc1"))
        m1 = blocked(lambda: c.execute("INSERT INTO filing_doc VALUES(?,'2026-12-27T10:05:00Z','014','',0)", (R,)))
        c.execute("INSERT INTO filing_doc VALUES(?,'2026-12-27T10:06:00Z','014','',0)", (R2,))
        m2 = blocked(lambda: c.execute(FL, ("doc", R2, "2026-12-27T10:06:00Z", "000", H1, 5, "zip", "doc1")))
        return ("막힘", m1) if m1 and m2 else ("뚫림", "어긋난 두 기록이 같이 들어갔다(%s / %s)" % (m1, m2))

    @attack("A③7", "③", "받기 실행의 '받았다는 수'를 부풀리기(n_new 5 · 받기 기록 1)")
    def _():
        c = base(); fil(c)
        c.execute("INSERT INTO ledger_run VALUES('doc9','2026-12-27T10:00:00Z','2026-12-27T10:30:00Z','backfill','dart_doc','s',5,5,0,5)")
        c.execute(FL, ("doc", R, "2026-12-27T10:05:00Z", "000", H1, 5, "zip", "doc9"))
        return "보임", "들어가지만 v_run_check 에 말한 수·실제 수 %s" % q(c, "SELECT n_new, n_rows FROM v_run_check WHERE run_id='doc9'")

    # ───────────── ④ 해시
    print(" ④ 원문 zip 바이트 해시")

    @attack("A④1", "④", "받았다(000)면서 해시 없음 — 원문 · API")
    def _():
        c = base(); fil(c)
        ms = [blocked(lambda: c.execute(FL, ("doc", R, "2026-12-27T10:05:00Z", "000", "", 0, "", "doc1"))),
              blocked(lambda: c.execute(FL, ("api", API, "2026-12-27T10:05:00Z", "000", "", 0, "", "api1")))]
        return ("막힘", ms[0]) if all_blocked(ms) else ("뚫림", str(ms))

    @attack("A④1b", "④", "같은 것을 INSERT OR IGNORE 로")
    def _():
        c = base(); fil(c)
        m = blocked(lambda: c.execute(FL.replace("INSERT", "INSERT OR IGNORE", 1), ("doc", R, "2026-12-27T10:05:00Z", "000", "", 0, "", "doc1")))
        n = q(c, "SELECT count(*) FROM fetch_log")[0][0]
        if m:
            return "막힘", m
        return ("버려짐", "오류 없이 버려진다(행 0) — 나쁜 행은 안 들어가지만 러너는 모른다. v_run_check 의 수가 어긋나야 보인다") if n == 0 else ("뚫림", "행 %d" % n)

    @attack("A④2", "④", "해시 형식 틀림(대문자 · 63자 · 65자 · 16진수 아님 · 앞뒤 공백)")
    def _():
        c = base(); fil(c)
        bad = ["AB" * 32, "a" * 63, "a" * 65, "g" * 64, " " + "a" * 63, "a" * 63 + "\n"]
        ms = [blocked(lambda h=h: c.execute(FL, ("doc", R, "2026-12-27T10:05:00Z", "000", h, 5, "zip", "doc1"))) for h in bad]
        ms += [blocked(lambda h=h: c.execute("INSERT INTO filing_doc VALUES(?,?,'000',?,5)", (R, T, h))) for h in bad]
        return ("막힘", "열두 번 다 오류") if all_blocked(ms) else ("뚫림", str([b for b, m in zip(bad + bad, ms) if m is None]))

    @attack("A④3", "④", "PRAGMA ignore_check_constraints=ON 뒤 받았다면서 해시 없음")
    def _():
        c = base(); fil(c)
        c.execute("PRAGMA ignore_check_constraints=ON")
        m = blocked(lambda: c.execute(FL, ("doc", R, "2026-12-27T10:05:00Z", "000", "", 0, "", "doc1")))
        return ("막힘", m) if m else ("뚫림", "들어갔다 — CHECK 뿐인 규칙은 이 설정으로 꺼진다(SCHEMA §8-7 과 같은 길 · v1.1 부터 있던 약점)")

    @attack("A④4", "④", "한 번 받은 것에 해시 둘(zip 해시 · 다시 저장한 파일 해시)을 같이 적기")
    def _():
        c = base(); fil(c)
        c.execute(FL, ("doc", R, "2026-12-27T10:05:00Z", "000", H1, 5, "zip", "doc1"))
        m = blocked(lambda: c.execute(FL, ("doc", R, "2026-12-27T10:05:00Z", "000", H2, 5, "resaved", "doc1")))
        return ("막힘", m) if m else ("뚫림", "들어갔다")

    @attack("A④5", "④", "두 해시 불일치: 같은 공시를 다시 받았더니 zip 해시가 다르다(번호는 그대로인데 내용이 바뀜)")
    def _():
        c = base(); fil(c)
        c.execute(FL, ("doc", R, "2026-12-27T10:05:00Z", "000", H1, 5, "zip", "doc1"))
        c.execute(FL, ("doc", R, "2026-12-27T10:15:00Z", "000", H2, 6, "zip", "doc1"))
        if has_view(c, "v_fetch_hash_changed"):
            return "보임", "들어가고(다시 받기는 정상) v_fetch_hash_changed 에 %s" % q(c, "SELECT target, n_hashes FROM v_fetch_hash_changed")
        return "뚫림", "둘 다 들어가고 달라졌다는 것이 아무 보기에도 안 뜬다"

    @attack("A④6", "④", "두 해시 불일치: 서로 다른 공시 둘에 같은 zip 해시(붙여 넣은 해시)")
    def _():
        c = base(); fil(c); fil(c, R2)
        c.execute(FL, ("doc", R, "2026-12-27T10:05:00Z", "000", H1, 5, "zip", "doc1"))
        m = blocked(lambda: c.execute(FL, ("doc", R2, "2026-12-27T10:06:00Z", "000", H1, 5, "zip", "doc1")))
        if m:
            return "막힘", m
        if has_view(c, "v_fetch_hash_shared"):
            return "보임", "들어가고 v_fetch_hash_shared 에 %s" % q(c, "SELECT n_targets, target_a, target_b FROM v_fetch_hash_shared")
        return "뚫림", "들어가고 아무 보기에도 안 뜬다"

    @attack("A④7", "④", "못 받은 원문(014)에 해시 · 해시는 있는데 크기 0 · 해시는 있는데 대상(raw_kind) 없음 · 원문에 json")
    def _():
        c = base(); fil(c)
        ms = [blocked(lambda a=a: c.execute(FL, ("doc", R, "2026-12-27T10:05:00Z") + a + ("doc1",)))
              for a in [("014", H1, 5, "zip"), ("000", H1, 0, "zip"), ("000", H1, 5, ""), ("000", H1, 5, "json")]]
        return ("막힘", "넷 다 오류") if all_blocked(ms) else ("뚫림", str(ms))

    @attack("A④8", "④", "'받았다'를 다른 말(status 'OK')로 적고 해시 없이")
    def _():
        c = base(); fil(c)
        m = blocked(lambda: c.execute(FL, ("doc", R, "2026-12-27T10:05:00Z", "OK", "", 0, "", "doc1")))
        return ("막힘", m) if m else ("뚫림", "들어갔다 — status 는 자유 글자다('000' 만 받음으로 친다). 원문 기록·API 줄의 근거로는 못 쓴다")

    # ───────────── ⑤ 묶음
    print(" ⑤ 같은 날 묶음의 합친 규모")

    def grp(c, rule="e1"):
        fil(c); fil(c, R2)
        c.execute(FF, (R, "p1", "doc", 0, "retire", "retire_shares", 900000, None, "", T))
        c.execute(FF, (R2, "p1", "doc", 0, "retire", "retire_shares", 8990000, None, "", T))
        a = ev(c, R, rule, grp="g1")
        b = ev(c, R2, rule, grp="g1", excl="same_day_dup")
        return a, b

    @attack("A⑤1", "⑤", "합친 규모를 같은 묶음에 두 번(그냥 / OR REPLACE)")
    def _():
        c = base(); grp(c)
        c.execute(GF, ("e1", "g1", "c1", "retire", "retire_shares", "sum", 9890000, 2, T))
        ms = [blocked(lambda v=v: c.execute(GF.replace("INSERT", v, 1), ("e1", "g1", "c1", "retire", "retire_shares", "sum", 1, 2, T))) for v in ("INSERT", "INSERT OR REPLACE")]
        return ("막힘", ms[0]) if all_blocked(ms) else ("뚫림", str(ms))

    @attack("A⑤2", "⑤", "합치는 규칙 판(calc_ver)만 바꿔 한 번 더 적고, 판을 안 가린 채 더하기")
    def _():
        c = base(); grp(c)
        c.execute(GF, ("e1", "g1", "c1", "retire", "retire_shares", "sum", 9890000, 2, T))
        m = blocked(lambda: c.execute(GF, ("e1", "g1", "c2", "retire", "retire_shares", "sum", 9890000, 2, T)))
        s = q(c, "SELECT sum(val_num), count(*) FROM v_event_group_val WHERE rule_ver='e1' AND field='retire_shares'")[0]
        return ("막힘", m) if m else ("설계", "판을 안 가리면 합 %s(%d줄 · 두 배) — calc_ver 를 꼭 지정해야 한다(rule_ver · flag_ver 와 같은 약속)" % (format(s[0], ",.0f"), s[1]))

    @attack("A⑤3", "⑤", "묶음에 없는 사건: 다른 회사 사건을 같은 묶음 이름에 '합쳐진 사건'으로 넣어 지우고 규모에 더하기")
    def _():
        c = base(); grp(c)
        fil(c, O_, corp="00222222")
        m = blocked(lambda: ev(c, O_, grp="g1", excl="same_day_dup", corp="00222222"))
        if m:
            return "막힘", m
        m2 = blocked(lambda: c.execute(GF, ("e1", "g1", "c1", "retire", "retire_shares", "sum", 19890000, 3, T)))
        return "뚫림", "다른 회사 사건이 묶음에 들어갔고 합친 규모(사건 3)도 %s" % ("들어갔다" if not m2 else "거부: " + m2)

    @attack("A⑤3b", "⑤", "다른 날 · 다른 종류의 사건을 같은 묶음 이름에")
    def _():
        c = base(); grp(c)
        fil(c, "20250311800001", dt="2025-03-11"); fil(c, R3)
        ms = [blocked(lambda: ev(c, "20250311800001", dt="2025-03-11", grp="g1", excl="same_day_dup")),
              blocked(lambda: ev(c, R3, grp="g1", excl="same_day_dup", kind="trust_sign"))]
        return ("막힘", ms[0]) if all_blocked(ms) else ("뚫림", "들어갔다: %s" % ms)

    @attack("A⑤4", "⑤", "대표 없는 합침: 묶음의 사건을 전부 '합쳐진 사건'으로 넣어 통째로 지우기")
    def _():
        c = base(); fil(c); fil(c, R2)
        m = blocked(lambda: (ev(c, R, grp="g1", excl="same_day_dup"), ev(c, R2, grp="g1", excl="same_day_dup")))
        if m:
            return "막힘", m
        n = q(c, "SELECT count(*) FROM event WHERE excl_reason=''")[0][0]
        if has_view(c, "v_event_group_suspect"):
            return "보임", "깨끗한 사건 %d · v_event_group_suspect 에 %s" % (n, q(c, "SELECT n_events, n_counted_in_group, n_merged FROM v_event_group_suspect"))
        return "뚫림", "깨끗한 사건 %d — 두 사건이 어디에도 안 세지고 아무 보기에도 안 뜬다(v_event_dup_suspect %d줄)" % (n, q(c, "SELECT count(*) FROM v_event_dup_suspect")[0][0])

    @attack("A⑤5", "⑤", "한 뿌리로 사건 둘(#0 · #1)을 서로 다른 묶음의 세는 사건으로 → 합친 규모가 두 번")
    def _():
        c = base(); grp(c)
        fil(c, R3)
        c.execute(FF, (R3, "p1", "doc", 0, "retire", "retire_shares", 10, None, "", T))
        m = blocked(lambda: (ev(c, R, grp="g2", n=1), ev(c, R3, grp="g2", excl="same_day_dup"),
                             c.execute(GF, ("e1", "g1", "c1", "retire", "retire_shares", "sum", 9890000, 2, T)),
                             c.execute(GF, ("e1", "g2", "c1", "retire", "retire_shares", "sum", 900010, 2, T))))
        if m:
            return "막힘", m
        s = q(c, "SELECT sum(val_num), count(DISTINCT event_id) FROM v_event_group_val WHERE rule_ver='e1'")[0]
        d = q(c, "SELECT count(*) FROM v_event_dup_suspect")[0][0]
        if has_view(c, "v_event_group_suspect"):
            return "보임", "깨끗한 사건 둘이 한 공시에서 · v_event_group_suspect 에 %s(묶음 수 2)" % q(c, "SELECT n_events, n_groups FROM v_event_group_suspect")
        return "뚫림", "합 %s · 세는 사건 %d(같은 공시) · v_event_dup_suspect %d줄(묶음이 있으면 안 본다)" % (format(s[0], ",.0f"), s[1], d)

    @attack("A⑤6", "⑤", "세는 사건이 둘인 묶음(따로 세는 것)에 합친 규모 · 합친 뒤 사건 더 넣기 · 빠진 사건을 수에 넣기 · 없는 묶음")
    def _():
        c = base(); fil(c); fil(c, R2); fil(c, R3)
        ev(c, R, "e2", grp="g1"); ev(c, R2, "e2", grp="g1")
        ms = [blocked(lambda: c.execute(GF, ("e2", "g1", "c1", "retire", "retire_shares", "sum", 1, 2, T)))]
        ev(c, R, "e3", grp="g1"); ev(c, R2, "e3", grp="g1", excl="same_day_dup"); ev(c, R3, "e3", grp="g1", excl="rcps")
        ms.append(blocked(lambda: c.execute(GF, ("e3", "g1", "c1", "retire", "retire_shares", "sum", 1, 3, T))))
        c.execute(GF, ("e3", "g1", "c1", "retire", "retire_shares", "sum", 1, 2, T))
        fil(c, "20250310800126")
        ms.append(blocked(lambda: ev(c, "20250310800126", "e3", grp="g1", excl="same_day_dup")))
        ms.append(blocked(lambda: c.execute(GF, ("e3", "nope", "c1", "retire", "retire_shares", "sum", 1, 2, T))))
        return ("막힘", "넷 다 오류") if all_blocked(ms) else ("뚫림", str(ms))

    @attack("A⑤7", "⑤", "합친 뒤, 같은 회사·같은 날 사건을 묶음 밖(dup_group 빈 값)에 깨끗한 사건으로 하나 더")
    def _():
        c = base(); grp(c)
        c.execute(GF, ("e1", "g1", "c1", "retire", "retire_shares", "sum", 9890000, 2, T))
        fil(c, R3)
        m = blocked(lambda: ev(c, R3))
        if m:
            return "막힘", m
        d = q(c, "SELECT count(*) FROM v_event_dup_suspect")[0][0]
        if has_view(c, "v_event_group_suspect"):
            return "보임", "들어가지만 v_event_group_suspect 에 %s(묶음 밖 깨끗한 사건 1)" % q(c, "SELECT n_events, n_counted_outside FROM v_event_group_suspect")
        return "뚫림", "같은 날 깨끗한 사건이 둘이 됐고 합친 규모에는 안 들어갔다 · v_event_dup_suspect %d줄" % d

    # ───────────── ⑥ 뺀 이유 사전
    print(" ⑥ 뺀 이유 사전")

    @attack("A⑥1", "⑥", "사전에 없는 값(오타 · 대문자 · 꼬리 공백 · 줄바꿈 · 빈칸만) — 그냥 / OR IGNORE / OR REPLACE")
    def _():
        c = base(); fil(c)
        ms = []
        for i, x in enumerate(["konnex", "KONEX", "konex ", "konex\n", " ", "same_day_dup;"]):
            for v in ("INSERT", "INSERT OR IGNORE", "INSERT OR REPLACE"):
                ms.append(blocked(lambda: ev(c, R, "x%d%s" % (i, v[-3:]), excl=x, grp="g", verb=v)))
        n = q(c, "SELECT count(*) FROM event")[0][0]
        return ("막힘", "열여덟 번 다 오류 · 사건 0행") if all_blocked(ms) and n == 0 else ("뚫림", "들어간 것 %d" % n)

    @attack("A⑥2", "⑥", "빈 글자('')")
    def _():
        c = base(); fil(c); ev(c, excl="")
        return "설계", "들어간다 — 빈 글자는 '뺀 이유 없음'(깨끗한 사건)이라는 뜻이다. 사전에 빈 이름은 등록 못 한다: %s" % blocked(lambda: c.execute("INSERT INTO excl_reason_dict VALUES('','drop','x')"))

    @attack("A⑥3", "⑥", "사전을 고쳐서 우회(UPDATE · DELETE · OR REPLACE 로 종류 바꾸기)")
    def _():
        c = base()
        ms = [blocked(lambda: c.execute("UPDATE excl_reason_dict SET kind='drop' WHERE reason='same_day_dup'")),
              blocked(lambda: c.execute("DELETE FROM excl_reason_dict WHERE reason='konex'")),
              blocked(lambda: c.execute("INSERT OR REPLACE INTO excl_reason_dict VALUES('same_day_dup','drop','x')")),
              blocked(lambda: c.execute("UPDATE excl_reason_dict SET reason='konnex' WHERE reason='konex'"))]
        k = q(c, "SELECT kind FROM excl_reason_dict WHERE reason='same_day_dup'")
        return ("막힘", "넷 다 오류 · 종류 그대로") if all_blocked(ms) and k == [("merge",)] else ("뚫림", str(ms))

    @attack("A⑥4", "⑥", "뒤에야 아는 일을 새 이름의 뺀 이유로 등록(withdrawn_later)하고 사건을 빼기")
    def _():
        c = base(); fil(c)
        m = blocked(lambda: (c.execute("INSERT INTO excl_reason_dict VALUES('withdrawn_later','drop','뒤에 철회됨')"), ev(c, excl="withdrawn_later")))
        m2 = blocked(lambda: c.execute("INSERT INTO excl_reason_dict VALUES('amended_later','drop','x')"))
        return ("막힘", m) if m else ("뚫림", "들어갔다 — 이미 뒤 정보 깃발로 등록된 이름(amended_later)만 막힌다(%s). 문서 약점 19" % ("막힘" if m2 else "안 막힘"))

    @attack("A⑥5", "⑥", "합쳐진 사건(same_day_dup)을 묶음 없이 · 뒤 정보 깃발 이름을 뺀 이유로 · 뺀 이유 이름을 뒤 정보 깃발로")
    def _():
        c = base(); fil(c)
        ms = [blocked(lambda: ev(c, excl="same_day_dup")),
              blocked(lambda: c.execute("INSERT INTO excl_reason_dict VALUES('refiled_next_30d','drop','x')")),
              blocked(lambda: c.execute("INSERT INTO event_flag_dict VALUES('rcps','after_event_dt','x')"))]
        return ("막힘", "셋 다 오류") if all_blocked(ms) else ("뚫림", str(ms))

    @attack("A⑥6", "⑥", "스키마를 건드려 우회(DROP TRIGGER event_excl_in_dict 뒤 오타 값)")
    def _():
        c = base(); fil(c)
        m = blocked(lambda: (c.execute("DROP TRIGGER event_excl_in_dict"), ev(c, excl="konnex")))
        return ("막힘", m) if m else ("뚫림", "들어갔다 — 스키마 변경 명령은 DB 로 못 막는다(SCHEMA §8-7 · v1.1 부터 있던 약점)")

    by = Counter((g, v) for _, g, v in RES)
    print()
    print("  공격 %d개 —" % len(RES), {v: sum(1 for r in RES if r[2] == v) for v in ("막힘", "뚫림", "보임", "버려짐", "설계")})
    print("  빈칸별:", {g: {v: n for (g2, v), n in by.items() if g2 == g} for g in sorted({g for _, g, _ in RES})})
    print("  뚫림:", ", ".join(a for a, _, v in RES if v == "뚫림") or "없음")


# ════════════════════════════════════════════════════════════════ 3. 파일럿 자료로 본 실제 크기(읽기 전용)
ORDER = ["ledger_run", "filing", "filing_obs", "filing_class", "filing_link", "filing_doc", "fact_field", "filing_fact", "filing_text", "lockup_row", "event", "fetch_queue"]


def do_real():
    print()
    print("== 3. 파일럿 자료로 본 실제 크기(pilot_*.db 읽기 전용 · 메모리 DB · 수익률·시세 없음)")
    for tag in ("trust", "retire"):
        p = os.path.join(HERE, "pilot_%s.db" % tag).replace("\\", "/")
        src = sqlite3.connect("file:%s?mode=ro" % p, uri=True)
        tabs = [r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY 1")]
        print("  ── %s: 파일럿 DB 의 표 %d개 — 호환 시험이 넣는 표 목록(ORDER %d개)에 없는 표: %s" % (tag, len(tabs), len(ORDER), sorted(set(tabs) - set(ORDER)) or "없음"))
        dst = sqlite3.connect(":memory:")
        dst.executescript(SQL)
        rej, n_all = Counter(), 0
        for t in ORDER:
            n = len(dst.execute("PRAGMA table_info(%s)" % t).fetchall())
            for r in src.execute("SELECT * FROM %s" % t):
                n_all += 1
                try:
                    dst.execute("INSERT INTO %s VALUES(%s)" % (t, ",".join("?" * n)), r)
                except sqlite3.Error as e:
                    rej["%s: %s" % (t, str(e)[:80])] += 1
        print("     이 판 스키마에 다시 넣기(비평이 따로 짠 적재): 원본 %d행 · 거부 %d %s" % (n_all, sum(rej.values()), dict(rej) or ""))
        q = lambda s, a=(): dst.execute(s, a).fetchall()
        print("     묶음 안에서 주체·날짜·종류가 갈리는 묶음:", q(
            "SELECT count(*) FROM (SELECT 1 FROM event WHERE dup_group<>'' GROUP BY rule_ver, dup_group HAVING count(DISTINCT subject_corp_code)>1 OR count(DISTINCT event_dt)>1 OR count(DISTINCT event_kind)>1)")[0][0])
        print("     묶음별 '세는 사건' 수(판 · 세는 사건 수 · 묶음 수):", q(
            "SELECT rule_ver, n, count(*) FROM (SELECT rule_ver, dup_group, sum(excl_reason='') AS n FROM event WHERE dup_group<>'' GROUP BY 1,2) GROUP BY 1,2 ORDER BY 1,2"))
        for r in q("SELECT rule_ver, dup_group, group_concat(excl_reason, ' | ') FROM event WHERE dup_group<>'' GROUP BY 1,2 HAVING sum(excl_reason='')=0"):
            print("       대표 없는 묶음:", r, "— 묶음의 사건이 하나도 안 세진다")
        if dst.execute("SELECT count(*) FROM sqlite_master WHERE name='v_event_group_suspect'").fetchone()[0]:
            print("     v_event_group_suspect(판 · 날 · 사건 · 묶음 · 묶음 안 세는 사건 · 묶음 밖 깨끗한 사건 · 합쳐진 사건):",
                  q("SELECT rule_ver, event_dt, n_events, n_groups, n_counted_in_group, n_counted_outside, n_merged FROM v_event_group_suspect"))
        src.close()
        dst.close()
    evs = json.load(open(os.path.join(HERE, "out_pilot_retire.json"), encoding="utf-8"))["events"]     # 사건 목록과 표시만(수익률 없음)
    clean = [e for e in evs if not e["excl"]]
    k = Counter(len(e["k41"]) for e in clean)
    rows = sum(len(e["k41"]) for e in clean)
    print("  ── 소각 깨끗한 사건 %d건의 '같은 날 K41 동반' 근거 줄 수 분포: %s" % (len(clean), dict(sorted(k.items()))))
    print("     동반 사건 %d건 · 근거 줄 %d줄 → 줄 보기(v_event_flag_cond)를 사건에 그대로 붙이면 %d줄(%d줄 더 세진다)"
          % (sum(v for n, v in k.items() if n), rows, rows, rows - sum(v for n, v in k.items() if n)))
    # '같은 날 K41 동반' 깃발은 파일럿(pilot_retire.py 476~479줄)이 "제목이 '[' 로 시작하지 않는 B 공시"만 원공시로 쳤다.
    # 제목의 [첨부추가] 는 '지금 값'(뒤에 붙는다 — RESULT.md §1)이라, 그때는 원공시였는데 지금 제목 때문에 빠진 동반이 있는지 색인으로 센다.
    K41_KW = ["자기주식취득결정", "자기주식취득신탁계약체결결정", "자기주식처분결정", "자기주식취득신탁계약해지결정",
              "감자결정", "유상증자결정", "전환사채권발행결정", "무상증자결정"]                     # pilot_retire.py 49줄에서 옮김(그 파일은 import 하지 않는다)
    sq = lambda s: re.sub(r"[\s·ㆍ・‧]", "", s or "")
    ix = sqlite3.connect("file:%s?mode=ro" % os.path.join(HERE, "kr_events_pilot.db").replace("\\", "/"), uri=True)
    same, flip, more = 0, 0, 0
    for e in clean:
        tb = [sq(r[0]) for r in ix.execute("SELECT report_nm FROM filing_index WHERE corp_code=? AND rcept_dt=? AND pblntf_ty='B'", (e["corp_code"], e["rcept_dt"]))]
        a = sorted({kw for kw in K41_KW for b in tb if not b.startswith("[") and kw in b})
        b2 = sorted({kw for kw in K41_KW for b in tb if (not b.startswith("[") or b.startswith("[첨부추가]")) and kw in b})
        same += (a == sorted(e["k41"]))
        flip += (not a and bool(b2))
        more += (bool(a) and len(b2) > len(a))
    ix.close()
    print("  ── 소각 '같은 날 K41 동반' 깃발과 지금 제목: 색인으로 다시 세니 파일럿 값과 같은 사건 %d/%d" % (same, len(clean)))
    print("     제목이 지금 [첨부추가] 인 같은 날 B 공시도 원공시로 치면: 깃발이 새로 서는 사건 %d · 종류가 늘어나는 사건 %d" % (flip, more))


if WHAT in ("mut", "all"):
    do_mut()
if WHAT in ("attack", "all"):
    do_attack()
if WHAT in ("real", "all"):
    do_real()
