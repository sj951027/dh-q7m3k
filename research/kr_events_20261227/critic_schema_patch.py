# -*- coding: utf-8 -*-
"""스키마 비평 뒤 schema.sql 고치기(한 번만 돈다 — 이미 고쳤으면 멈춘다).
실행: PYTHONIOENCODING=utf-8 python -X utf8 critic_schema_patch.py"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
P = os.path.join(HERE, "schema.sql")
s = open(P, encoding="utf-8").read()
if "v1.1" in s:
    print("이미 고쳐져 있다"); sys.exit(0)


def rep(old, new, n=1):
    global s
    if s.count(old) != n:
        raise SystemExit(f"못 찾음/여러 개({s.count(old)}): {old[:60]}")
    s = s.replace(old, new)


rep("-- kr_events_10y 스키마 정본 초안 v1 (2026-12-27)", "-- kr_events_10y 스키마 정본 초안 v1.1 (2026-12-27 · 비평 반영: 아래 '비평 반영' 묶음)")

# 분류: 머리표 원문(둘 이상 붙는 30건 — 색인 실측)
rep("  suffix_raw    TEXT NOT NULL DEFAULT '',   -- '(철회)'",
    "  prefix_raw    TEXT NOT NULL DEFAULT '',   -- 머리표 원문 전부(예: '[정정명령부과][기재정정]' — 둘 이상 30건 실측). prefix_kind 는 첫 머리표\n"
    "  suffix_raw    TEXT NOT NULL DEFAULT '',   -- '(철회)'")

# 원문 받기: 성공이면 해시가 있어야
rep("  PRIMARY KEY(rcept_no, fetched_at)\n) STRICT, WITHOUT ROWID;",
    "  PRIMARY KEY(rcept_no, fetched_at),\n  CHECK((status = '000') = (sha256 <> ''))   -- 받았으면 해시, 못 받았으면 빈 값\n) STRICT, WITHOUT ROWID;")

# 보호예수: 변하지 않는 칸만의 열쇠
rep("  short_code     TEXT NOT NULL,         -- 단축코드(영문 섞임 허용)",
    "  row_key        TEXT NOT NULL CHECK(length(row_key) = 64),    -- '지금' 값(이름·시장·총발행주식수·발행형태)을 뺀 칸만의 sha256 — 같은 줄을 다시 받았는지 가르는 열쇠\n"
    "  short_code     TEXT NOT NULL,         -- 단축코드(영문 섞임 허용)")
rep("CREATE INDEX ix_lockup_code ON lockup_row(short_code, return_dt);",
    "CREATE INDEX ix_lockup_code ON lockup_row(short_code, return_dt);\nCREATE INDEX ix_lockup_key  ON lockup_row(src, row_key);")

# 사건: event_id 꼴 강제 + 종목코드 출처
rep("  subject_stock_code TEXT NOT NULL DEFAULT '',\n",
    "  subject_stock_code TEXT NOT NULL DEFAULT '',\n"
    "  subject_code_src   TEXT NOT NULL DEFAULT '' CHECK(subject_code_src IN ('','seen','doc','listing_hist','name_match')),  -- 'seen' = 목록의 지금 값(그때 코드라는 보장 없음)\n")
rep("  PRIMARY KEY(event_id, rule_ver)\n) STRICT, WITHOUT ROWID;",
    "  PRIMARY KEY(event_id, rule_ver),\n"
    "  CHECK(substr(event_id, 1, length(root_rcept_no) + length(root_corp_code) + 2) = root_rcept_no || ':' || root_corp_code || '#'\n"
    "        AND length(event_id) > length(root_rcept_no) + length(root_corp_code) + 2\n"
    "        AND substr(event_id, length(root_rcept_no) + length(root_corp_code) + 3) NOT GLOB '*[^0-9]*'),  -- 아무 글자 id 로 같은 뿌리를 또 넣지 못한다\n"
    "  CHECK((subject_stock_code = '') = (subject_code_src = ''))\n"
    ") STRICT, WITHOUT ROWID;")

# 원장 형식: live 는 접수 당일·다음 날에 본 것만
rep("    AND NEW.seen_mode IN ('backfill','baseline','live','lagged')\n",
    "    AND NEW.seen_mode IN ('backfill','baseline','live','lagged')\n"
    "    AND (NEW.seen_mode <> 'live' OR julianday(date(NEW.first_seen_at, '+9 hours')) - julianday(NEW.rcept_dt) <= 1)  -- 더 늦게 봤으면 lagged\n")

# 실행 시계: 시작~끝 사이
rep("                  AND NEW.first_seen_at >= r.started_at\n",
    "                  AND NEW.first_seen_at >= r.started_at AND NEW.first_seen_at <= r.finished_at\n"
    "                  AND r.source = 'dart_list'\n")

# 최신 분류 보기: 동률이면 rule_ver 큰 쪽 하나만
rep("""  WHERE c.created_at = (SELECT max(c2.created_at) FROM filing_class c2
                        WHERE c2.rcept_no = c.rcept_no AND c2.corp_code = c.corp_code);""",
    """  WHERE NOT EXISTS(SELECT 1 FROM filing_class c2
                   WHERE c2.rcept_no = c.rcept_no AND c2.corp_code = c.corp_code
                     AND (c2.created_at > c.created_at OR (c2.created_at = c.created_at AND c2.rule_ver > c.rule_ver)));
-- 주의: 공시마다 '가장 늦은 판'이라 판이 섞일 수 있다. 사건 수를 셀 때는 rule_ver 를 직접 지정한다.""")

s += """
-- ═════════ 비평 반영(v1.1 · 2026-12-27) — 재현은 critic_schema_probe.py, 시험은 test_schema.py [K]
-- 한 접수번호 = 한 회사(색인 909,317행에서 두 회사 0건 실측). 딸린 표가 접수번호만으로 붙으므로
-- 두 회사가 들어오면 숫자가 두 배로 세진다 → 조용히 받지 않고 오류로 드러낸다
CREATE TRIGGER filing_one_corp BEFORE INSERT ON filing
  WHEN EXISTS(SELECT 1 FROM filing WHERE rcept_no = NEW.rcept_no AND corp_code <> NEW.corp_code)
  BEGIN SELECT RAISE(ABORT, 'second corp for one rcept_no: filing'); END;

-- 정정·철회·연장은 (공시, 종류, 규칙 판)마다 한 줄 — '확정 1건'을 두 번, 또는 '못 찾음'과 같이 넣지 못한다
CREATE TRIGGER filing_link_one_target BEFORE INSERT ON filing_link
  WHEN NEW.link_kind IN ('amends','withdraws','extends')
   AND EXISTS(SELECT 1 FROM filing_link WHERE from_rcept_no = NEW.from_rcept_no AND link_kind = NEW.link_kind AND rule_ver = NEW.rule_ver)
  BEGIN SELECT RAISE(ABORT, 'second target for one amendment: filing_link'); END;

-- 예고도 과거만 가리킨다 · same_event 는 큰 번호 → 작은 번호 한 방향만(양방향 두 줄 금지)
CREATE TRIGGER filing_link_points_back2 BEFORE INSERT ON filing_link
  WHEN NEW.to_rcept_no <> ''
   AND (   (NEW.link_kind = 'pre_notice'
            AND (SELECT min(rcept_dt) FROM filing WHERE rcept_no = NEW.to_rcept_no)
              > (SELECT min(rcept_dt) FROM filing WHERE rcept_no = NEW.from_rcept_no))
        OR (NEW.link_kind = 'same_event' AND NEW.from_rcept_no < NEW.to_rcept_no))
  BEGIN SELECT RAISE(ABORT, 'link points forward: filing_link'); END;

-- 보호예수 줄·다시 본 기록도 실행 기록이 있어야 한다
CREATE TRIGGER lockup_row_needs_run BEFORE INSERT ON lockup_row
  WHEN NOT EXISTS(SELECT 1 FROM ledger_run r WHERE r.run_id = NEW.run_id
                  AND r.source IN ('seibro','kind')
                  AND NEW.first_seen_at >= r.started_at AND NEW.first_seen_at <= r.finished_at
                  AND ((r.mode = 'backfill') = (NEW.seen_mode = 'backfill')))
  BEGIN SELECT RAISE(ABORT, 'no matching run: lockup_row (run_id / source / clock / mode)'); END;

CREATE TRIGGER filing_obs_needs_run BEFORE INSERT ON filing_obs
  WHEN NOT EXISTS(SELECT 1 FROM ledger_run r WHERE r.run_id = NEW.run_id AND NEW.seen_at >= r.started_at)
  BEGIN SELECT RAISE(ABORT, 'no matching run: filing_obs'); END;

-- 정정본을 뿌리로 한 사건은 뺀 이유(excl_reason)를 적어야만 들어간다
CREATE TRIGGER event_root_not_amend BEFORE INSERT ON event
  WHEN NEW.excl_reason = ''
   AND (   EXISTS(SELECT 1 FROM filing_link l WHERE l.from_rcept_no = NEW.root_rcept_no AND l.link_kind = 'amends')
        OR EXISTS(SELECT 1 FROM filing_class c WHERE c.rcept_no = NEW.root_rcept_no AND c.corp_code = NEW.root_corp_code
                  AND c.prefix_kind IN ('기재정정','첨부정정','정정명령부과')))
  BEGIN SELECT RAISE(ABORT, 'root is an amendment (set excl_reason): event'); END;

-- 사건에 붙여도 되는 숫자: 뿌리 접수번호 밑의 원문 값만(api_latest·정정본 값 제외).
-- late = 1 이면 그 숫자를 만든 시각이 known_at 보다 늦다 — clock 사건의 조건으로 쓰면 미래 참조
CREATE VIEW v_event_fact AS
  SELECT e.event_id, e.rule_ver, e.entry_basis, x.parser_ver, x.seq, x.axis, x.field, x.val_num, x.val_text, x.flag,
         (e.entry_basis = 'clock' AND x.created_at > e.known_at) AS late
  FROM event e JOIN filing_fact x ON x.rcept_no = e.root_rcept_no AND x.src = 'doc';

-- 실행 기록이 말한 새 행 수와 실제 들어간 행 수(다르면 중간에 끊긴 실행)
CREATE VIEW v_run_check AS
  SELECT r.run_id, r.source, r.n_new,
         CASE WHEN r.source = 'dart_list' THEN (SELECT count(*) FROM filing f WHERE f.run_id = r.run_id)
              ELSE (SELECT count(*) FROM lockup_row k WHERE k.run_id = r.run_id) END AS n_rows
  FROM ledger_run r;

-- 같은 주체·같은 종류·같은 날 사건이 둘 이상인데 묶음(dup_group)·뺀 이유가 비어 있는 것 = 이중 집계 의심
CREATE VIEW v_event_dup_suspect AS
  SELECT rule_ver, event_kind, subject_corp_code, event_dt, count(*) AS n, count(DISTINCT root_rcept_no) AS n_roots
  FROM event WHERE excl_reason = '' AND dup_group = ''
  GROUP BY rule_ver, event_kind, subject_corp_code, event_dt HAVING count(*) > 1;
"""
open(P, "w", encoding="utf-8", newline="\n").write(s)
print("고침")
