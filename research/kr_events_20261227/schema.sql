-- kr_events_10y 스키마 정본 초안 v1.1 (2026-12-27 · 비평 반영: 아래 '비평 반영' 묶음) — 설명은 SCHEMA.md, 시험은 test_schema.py
-- 운영 DB 와 다른 파일(kr_events_10y.db)에만 올린다. SQLite 3.37+ (STRICT).
-- 규칙: fetch_queue 를 뺀 모든 표는 덧붙이기 전용(UPDATE/DELETE 거부 · 같은 키 다시 넣기 = 오류).
-- 시각 = UTC 'YYYY-MM-DDTHH:MM:SSZ' · 날짜 = 'YYYY-MM-DD'(KST 달력일).

PRAGMA foreign_keys = ON;

-- ───────── 1. 실행 기록 (실행 1회 = 1행 · 원장 행보다 먼저 넣는다)
CREATE TABLE ledger_run(
  run_id      TEXT PRIMARY KEY CHECK(length(run_id) > 0),
  started_at  TEXT NOT NULL CHECK(started_at  GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', started_at, '+0 days') IS started_at),
  finished_at TEXT NOT NULL CHECK(finished_at GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', finished_at, '+0 days') IS finished_at),
  mode        TEXT NOT NULL CHECK(mode IN ('backfill','live')),
  source      TEXT NOT NULL CHECK(source IN ('dart_list','seibro','kind')),
  scope       TEXT NOT NULL,            -- 예: 'I 2016-01-01~2016-01-31'
  n_selected  INTEGER NOT NULL CHECK(n_selected >= 0),
  n_new       INTEGER NOT NULL CHECK(n_new >= 0),
  n_existing  INTEGER NOT NULL CHECK(n_existing >= 0),
  n_calls     INTEGER NOT NULL DEFAULT 0 CHECK(n_calls >= 0),
  CHECK(n_selected = n_new + n_existing),
  CHECK(finished_at >= started_at)
) STRICT;

-- ───────── 2. 원장: 목록에서 본 그대로. 한 행 = 접수번호 × 회사. 숫자·분류 칸 없음
CREATE TABLE filing(
  rcept_no        TEXT NOT NULL CHECK(length(rcept_no) = 14 AND rcept_no NOT GLOB '*[^0-9]*'),
  corp_code       TEXT NOT NULL CHECK(length(corp_code) = 8 AND corp_code NOT GLOB '*[^0-9]*'),
  pblntf_ty       TEXT NOT NULL CHECK(pblntf_ty IN ('B','I','D','C')),
  stock_code_seen TEXT NOT NULL DEFAULT '' CHECK(stock_code_seen = '' OR (length(stock_code_seen) = 6 AND stock_code_seen NOT GLOB '*[^0-9A-Z]*')),
  corp_name_seen  TEXT NOT NULL,        -- 처음 본 때의 이름('지금' 값 — 조건 금지)
  corp_cls_seen   TEXT NOT NULL CHECK(corp_cls_seen IN ('Y','K','N','E')),  -- '지금' 값 — 조건 금지
  report_nm_seen  TEXT NOT NULL CHECK(length(report_nm_seen) > 0),          -- 받은 제목 그대로(꼬리 공백 포함)
  rm_seen         TEXT NOT NULL DEFAULT '',  -- 받은 그대로. '정'은 되감기분에서 조건 금지
  rcept_dt        TEXT NOT NULL CHECK(rcept_dt GLOB '[12][0-9][0-9][0-9]-[01][0-9]-[0-3][0-9]' AND date(rcept_dt, '+0 days') = rcept_dt),
  first_seen_at   TEXT NOT NULL CHECK(first_seen_at GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', first_seen_at, '+0 days') IS first_seen_at),
  seen_mode       TEXT NOT NULL CHECK(seen_mode IN ('backfill','baseline','live','lagged')),
  run_id          TEXT NOT NULL,
  PRIMARY KEY(rcept_no, corp_code),
  CHECK(date(first_seen_at, '+9 hours') >= rcept_dt)   -- 접수일(KST)보다 먼저 볼 수 없다
) STRICT, WITHOUT ROWID;
CREATE INDEX ix_filing_corp_dt ON filing(corp_code, rcept_dt);
CREATE INDEX ix_filing_dt_ty   ON filing(rcept_dt, pblntf_ty);
CREATE INDEX ix_filing_run     ON filing(run_id);

-- ───────── 3. 뒤에 다시 봤더니 제목·rm·종목코드가 달라져 있었다는 기록(원장은 안 고친다)
CREATE TABLE filing_obs(
  rcept_no  TEXT NOT NULL,
  corp_code TEXT NOT NULL,
  what      TEXT NOT NULL CHECK(what IN ('report_nm','rm','stock_code','corp_name','corp_cls','gone','note')),
  old_val   TEXT NOT NULL,
  new_val   TEXT NOT NULL,
  seen_at   TEXT NOT NULL CHECK(seen_at GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', seen_at, '+0 days') IS seen_at),
  run_id    TEXT NOT NULL,
  PRIMARY KEY(rcept_no, corp_code, what, seen_at)
) STRICT, WITHOUT ROWID;

-- ───────── 4. 분류(딸린 표): 제목 규칙 버전마다 새 행. 원장에는 분류가 없다
CREATE TABLE filing_class(
  rcept_no      TEXT NOT NULL,
  corp_code     TEXT NOT NULL,
  rule_ver      TEXT NOT NULL CHECK(length(rule_ver) > 0),
  title_norm    TEXT NOT NULL,          -- 공백·가운뎃점 지우고 머리표·꼬리표 뗀 몸통
  axis          TEXT NOT NULL,          -- retire/supply/capex/insider/valueup/cb/buyback/none
  event_kind    TEXT NOT NULL,          -- retire, supply_sign, supply_cancel, cb_issue, cb_refix … / none
  prefix_kind   TEXT NOT NULL CHECK(prefix_kind IN ('orig','기재정정','첨부정정','첨부추가','연장결정','정정명령부과','기타')),
  prefix_raw    TEXT NOT NULL DEFAULT '',   -- 머리표 원문 전부(예: '[정정명령부과][기재정정]' — 둘 이상 30건 실측). prefix_kind 는 첫 머리표
  suffix_raw    TEXT NOT NULL DEFAULT '',   -- '(철회)'·'(상환전환우선주)' 등 꼬리 원문
  is_sub_filing INTEGER NOT NULL CHECK(is_sub_filing IN (0,1)),  -- 자회사·종속회사의 주요경영사항
  is_voluntary  INTEGER NOT NULL CHECK(is_voluntary IN (0,1)),   -- (자율공시)
  is_withdraw   INTEGER NOT NULL CHECK(is_withdraw IN (0,1)),    -- 철회·중단
  mkt_then      TEXT NOT NULL DEFAULT '' CHECK(mkt_then IN ('','Y','K','N')),  -- 공시 때 시장
  mkt_src       TEXT NOT NULL DEFAULT '' CHECK(mkt_src IN ('','rcept_no','rm','doc')),
  created_at    TEXT NOT NULL CHECK(created_at GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', created_at, '+0 days') IS created_at),
  PRIMARY KEY(rcept_no, corp_code, rule_ver)
) STRICT, WITHOUT ROWID;
CREATE INDEX ix_class_kind ON filing_class(rule_ver, axis, event_kind, prefix_kind);

-- ───────── 5. 연결: 정정·철회·해지·연장·후속·예고·같은 사건(B↔I)·지주사 줄
CREATE TABLE filing_link(
  from_rcept_no TEXT NOT NULL,          -- 뒤에 나온 공시(정정본·해지 등)
  link_kind     TEXT NOT NULL CHECK(link_kind IN ('amends','withdraws','terminates','extends','follows','pre_notice','same_event','sub_mirror')),
  to_rcept_no   TEXT NOT NULL DEFAULT '',   -- 가리키는 원공시. '' = 못 찾음(창 밖·후보 여럿)
  method        TEXT NOT NULL,          -- first_submit_dt / submit_dt_field / chain_walk / amount_broker_enddt / same_day_title / name_match
  n_candidates  INTEGER NOT NULL CHECK(n_candidates >= 0),   -- 0 = 창 밖, 1 = 확정, 2+ = 애매
  rule_ver      TEXT NOT NULL CHECK(length(rule_ver) > 0),
  created_at    TEXT NOT NULL CHECK(created_at GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', created_at, '+0 days') IS created_at),
  PRIMARY KEY(from_rcept_no, link_kind, to_rcept_no, rule_ver),
  CHECK(from_rcept_no <> to_rcept_no),
  CHECK((to_rcept_no <> '') = (n_candidates = 1))   -- 억지로 잇지 않는다
) STRICT, WITHOUT ROWID;
CREATE INDEX ix_link_to ON filing_link(to_rcept_no, link_kind);

-- ───────── 6. 원문 받은 기록(본문 자체는 raw/ 파일 — DB 에는 해시만)
CREATE TABLE filing_doc(
  rcept_no   TEXT NOT NULL,
  fetched_at TEXT NOT NULL CHECK(fetched_at GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', fetched_at, '+0 days') IS fetched_at),
  status     TEXT NOT NULL,             -- '000' / '014'(첨부정정은 원문이 안 온다) …
  sha256     TEXT NOT NULL DEFAULT '' CHECK(sha256 = '' OR length(sha256) = 64),
  bytes      INTEGER NOT NULL DEFAULT 0 CHECK(bytes >= 0),
  PRIMARY KEY(rcept_no, fetched_at),
  CHECK((status = '000') = (sha256 <> ''))   -- 받았으면 해시, 못 받았으면 빈 값
) STRICT, WITHOUT ROWID;

-- ───────── 7. 숫자 칸 사전 + 숫자(모든 축 공용 · 세로형)
CREATE TABLE fact_field(
  axis  TEXT NOT NULL,
  field TEXT NOT NULL,
  unit  TEXT NOT NULL,                  -- 원/주/%/날짜/글
  note  TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(axis, field)
) STRICT, WITHOUT ROWID;

CREATE TABLE filing_fact(
  rcept_no   TEXT NOT NULL,             -- 값이 적혀 있던 바로 그 공시(정정본 값은 정정본 번호 밑에만)
  parser_ver TEXT NOT NULL CHECK(length(parser_ver) > 0),
  src        TEXT NOT NULL CHECK(src IN ('doc','api_latest')),  -- api_latest = 마지막 정정본 값 → 사건 조건 금지
  seq        INTEGER NOT NULL DEFAULT 0 CHECK(seq >= 0),         -- 회차·줄 번호(내부자 변동 줄, CB 회차)
  axis       TEXT NOT NULL,
  field      TEXT NOT NULL,
  val_num    REAL,
  val_text   TEXT,
  flag       TEXT NOT NULL DEFAULT '',  -- sum_mismatch / price_freeform / outlier / sub_equity …
  created_at TEXT NOT NULL CHECK(created_at GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', created_at, '+0 days') IS created_at),
  PRIMARY KEY(rcept_no, parser_ver, src, seq, field),
  CHECK(val_num IS NOT NULL OR val_text IS NOT NULL)
) STRICT, WITHOUT ROWID;
CREATE INDEX ix_fact_field ON filing_fact(axis, field, parser_ver);

-- ───────── 8. 본문 발췌·요약·LLM 센서 값(한 공시에 여러 조각)
CREATE TABLE filing_text(
  rcept_no   TEXT NOT NULL,
  kind       TEXT NOT NULL CHECK(kind IN ('snippet','summary','llm_value')),
  maker_ver  TEXT NOT NULL CHECK(length(maker_ver) > 0),   -- 파서·모델·프롬프트 판
  seq        INTEGER NOT NULL CHECK(seq >= 0),
  part       TEXT NOT NULL DEFAULT '',  -- 어느 항목인지(예: '주요 내용', '투자목적')
  body       TEXT NOT NULL CHECK(length(body) > 0),
  created_at TEXT NOT NULL CHECK(created_at GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', created_at, '+0 days') IS created_at),
  PRIMARY KEY(rcept_no, kind, maker_ver, seq)
) STRICT, WITHOUT ROWID;

-- ───────── 9. 보호예수(접수번호가 없어 따로 · 받은 줄 그대로)
CREATE TABLE lockup_row(
  src            TEXT NOT NULL CHECK(src IN ('seibro_return','seibro_reg','kind')),
  row_hash       TEXT NOT NULL CHECK(length(row_hash) = 64),   -- 받은 줄 전체의 sha256
  row_key        TEXT NOT NULL CHECK(length(row_key) = 64),    -- '지금' 값(이름·시장·총발행주식수·발행형태)을 뺀 칸만의 sha256 — 같은 줄을 다시 받았는지 가르는 열쇠
  short_code     TEXT NOT NULL,         -- 단축코드(영문 섞임 허용)
  stock_kind     TEXT NOT NULL DEFAULT '',
  reason         TEXT NOT NULL DEFAULT '',
  reg_dt         TEXT CHECK(reg_dt    IS NULL OR (reg_dt    GLOB '[12][0-9][0-9][0-9]-[01][0-9]-[0-3][0-9]' AND date(reg_dt, '+0 days') = reg_dt)),
  return_dt      TEXT CHECK(return_dt IS NULL OR (return_dt GLOB '[12][0-9][0-9][0-9]-[01][0-9]-[0-3][0-9]' AND date(return_dt, '+0 days') = return_dt)),
  qty            INTEGER,
  remain_qty     INTEGER,
  mkt_seen       TEXT NOT NULL DEFAULT '',   -- '지금' 값 — 거름 금지
  issued_qty_seen INTEGER,                   -- '지금' 값 — 분모 금지
  name_seen      TEXT NOT NULL DEFAULT '',
  first_seen_at  TEXT NOT NULL CHECK(first_seen_at GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', first_seen_at, '+0 days') IS first_seen_at),
  seen_mode      TEXT NOT NULL CHECK(seen_mode IN ('backfill','baseline','live','lagged')),
  run_id         TEXT NOT NULL,
  PRIMARY KEY(src, row_hash)
) STRICT, WITHOUT ROWID;
CREATE INDEX ix_lockup_code ON lockup_row(short_code, return_dt);
CREATE INDEX ix_lockup_key  ON lockup_row(src, row_key);

-- ───────── 10. 사건(파생 · 규칙 판마다 새로 덧붙임 · 수익률 계산은 이 표만 읽는다 · 지금은 DART 공시 사건만)
CREATE TABLE event(
  event_id           TEXT NOT NULL,     -- root_rcept_no || ':' || root_corp_code || '#' || seq
  rule_ver           TEXT NOT NULL CHECK(length(rule_ver) > 0),
  event_kind         TEXT NOT NULL,
  root_rcept_no      TEXT NOT NULL,     -- 사건의 뿌리 = 원공시
  root_corp_code     TEXT NOT NULL,
  subject_corp_code  TEXT NOT NULL,     -- 사건의 주체(자회사 건이면 자회사)
  subject_stock_code TEXT NOT NULL DEFAULT '',
  subject_code_src   TEXT NOT NULL DEFAULT '' CHECK(subject_code_src IN ('','seen','doc','listing_hist','name_match')),  -- 'seen' = 목록의 지금 값(그때 코드라는 보장 없음)
  event_dt           TEXT NOT NULL CHECK(event_dt GLOB '[12][0-9][0-9][0-9]-[01][0-9]-[0-3][0-9]' AND date(event_dt, '+0 days') = event_dt),  -- = 뿌리의 rcept_dt
  known_at           TEXT NOT NULL CHECK(known_at GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', known_at, '+0 days') IS known_at),
  entry_basis        TEXT NOT NULL CHECK(entry_basis IN ('assumed_next_day','clock')),
  dup_group          TEXT NOT NULL DEFAULT '',   -- 같은 회사·같은 날 묶음
  excl_reason        TEXT NOT NULL DEFAULT '',   -- pre_window_amend / sub_listed_dup / rcps … (사건일까지 알 수 있던 것만)
  created_at         TEXT NOT NULL CHECK(created_at GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', created_at, '+0 days') IS created_at),
  PRIMARY KEY(event_id, rule_ver),
  CHECK(substr(event_id, 1, length(root_rcept_no) + length(root_corp_code) + 2) = root_rcept_no || ':' || root_corp_code || '#'
        AND length(event_id) > length(root_rcept_no) + length(root_corp_code) + 2
        AND substr(event_id, length(root_rcept_no) + length(root_corp_code) + 3) NOT GLOB '*[^0-9]*'),  -- 아무 글자 id 로 같은 뿌리를 또 넣지 못한다
  CHECK((subject_stock_code = '') = (subject_code_src = ''))
) STRICT, WITHOUT ROWID;
CREATE INDEX ix_event_kind_dt ON event(rule_ver, event_kind, event_dt);
CREATE INDEX ix_event_subject ON event(subject_corp_code, event_dt);

-- ───────── 11. 원문 받기 대기열 — 고쳐 쓰는 유일한 표(원장 아님)
CREATE TABLE fetch_queue(
  rcept_no  TEXT PRIMARY KEY,
  why       TEXT NOT NULL DEFAULT '',
  state     TEXT NOT NULL DEFAULT 'todo' CHECK(state IN ('todo','done','fail','skip')),
  tries     INTEGER NOT NULL DEFAULT 0,
  last_err  TEXT NOT NULL DEFAULT '',
  queued_at TEXT NOT NULL
) STRICT;

-- ═════════ 잠금 셋: 수정 거부 · 삭제 거부 · 같은 키 다시 넣기 거부
-- (같은 키 트리거가 있어야 INSERT OR REPLACE / OR IGNORE 로도 조용히 덮거나 버리지 못한다)
CREATE TRIGGER ledger_run_no_update   BEFORE UPDATE ON ledger_run   BEGIN SELECT RAISE(ABORT, 'append-only: ledger_run UPDATE'); END;
CREATE TRIGGER ledger_run_no_delete   BEFORE DELETE ON ledger_run   BEGIN SELECT RAISE(ABORT, 'append-only: ledger_run DELETE'); END;
CREATE TRIGGER ledger_run_no_dup      BEFORE INSERT ON ledger_run
  WHEN EXISTS(SELECT 1 FROM ledger_run WHERE run_id = NEW.run_id)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: ledger_run'); END;

CREATE TRIGGER filing_no_update       BEFORE UPDATE ON filing       BEGIN SELECT RAISE(ABORT, 'append-only: filing UPDATE'); END;
CREATE TRIGGER filing_no_delete       BEFORE DELETE ON filing       BEGIN SELECT RAISE(ABORT, 'append-only: filing DELETE'); END;
CREATE TRIGGER filing_no_dup          BEFORE INSERT ON filing
  WHEN EXISTS(SELECT 1 FROM filing WHERE rcept_no = NEW.rcept_no AND corp_code = NEW.corp_code)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: filing'); END;

CREATE TRIGGER filing_obs_no_update   BEFORE UPDATE ON filing_obs   BEGIN SELECT RAISE(ABORT, 'append-only: filing_obs UPDATE'); END;
CREATE TRIGGER filing_obs_no_delete   BEFORE DELETE ON filing_obs   BEGIN SELECT RAISE(ABORT, 'append-only: filing_obs DELETE'); END;
CREATE TRIGGER filing_obs_no_dup      BEFORE INSERT ON filing_obs
  WHEN EXISTS(SELECT 1 FROM filing_obs WHERE rcept_no = NEW.rcept_no AND corp_code = NEW.corp_code AND what = NEW.what AND seen_at = NEW.seen_at)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: filing_obs'); END;

CREATE TRIGGER filing_class_no_update BEFORE UPDATE ON filing_class BEGIN SELECT RAISE(ABORT, 'append-only: filing_class UPDATE'); END;
CREATE TRIGGER filing_class_no_delete BEFORE DELETE ON filing_class BEGIN SELECT RAISE(ABORT, 'append-only: filing_class DELETE'); END;
CREATE TRIGGER filing_class_no_dup    BEFORE INSERT ON filing_class
  WHEN EXISTS(SELECT 1 FROM filing_class WHERE rcept_no = NEW.rcept_no AND corp_code = NEW.corp_code AND rule_ver = NEW.rule_ver)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: filing_class'); END;

CREATE TRIGGER filing_link_no_update  BEFORE UPDATE ON filing_link  BEGIN SELECT RAISE(ABORT, 'append-only: filing_link UPDATE'); END;
CREATE TRIGGER filing_link_no_delete  BEFORE DELETE ON filing_link  BEGIN SELECT RAISE(ABORT, 'append-only: filing_link DELETE'); END;
CREATE TRIGGER filing_link_no_dup     BEFORE INSERT ON filing_link
  WHEN EXISTS(SELECT 1 FROM filing_link WHERE from_rcept_no = NEW.from_rcept_no AND link_kind = NEW.link_kind AND to_rcept_no = NEW.to_rcept_no AND rule_ver = NEW.rule_ver)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: filing_link'); END;

CREATE TRIGGER filing_doc_no_update   BEFORE UPDATE ON filing_doc   BEGIN SELECT RAISE(ABORT, 'append-only: filing_doc UPDATE'); END;
CREATE TRIGGER filing_doc_no_delete   BEFORE DELETE ON filing_doc   BEGIN SELECT RAISE(ABORT, 'append-only: filing_doc DELETE'); END;
CREATE TRIGGER filing_doc_no_dup      BEFORE INSERT ON filing_doc
  WHEN EXISTS(SELECT 1 FROM filing_doc WHERE rcept_no = NEW.rcept_no AND fetched_at = NEW.fetched_at)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: filing_doc'); END;

CREATE TRIGGER fact_field_no_update   BEFORE UPDATE ON fact_field   BEGIN SELECT RAISE(ABORT, 'append-only: fact_field UPDATE'); END;
CREATE TRIGGER fact_field_no_delete   BEFORE DELETE ON fact_field   BEGIN SELECT RAISE(ABORT, 'append-only: fact_field DELETE'); END;
CREATE TRIGGER fact_field_no_dup      BEFORE INSERT ON fact_field
  WHEN EXISTS(SELECT 1 FROM fact_field WHERE axis = NEW.axis AND field = NEW.field)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: fact_field'); END;

CREATE TRIGGER filing_fact_no_update  BEFORE UPDATE ON filing_fact  BEGIN SELECT RAISE(ABORT, 'append-only: filing_fact UPDATE'); END;
CREATE TRIGGER filing_fact_no_delete  BEFORE DELETE ON filing_fact  BEGIN SELECT RAISE(ABORT, 'append-only: filing_fact DELETE'); END;
CREATE TRIGGER filing_fact_no_dup     BEFORE INSERT ON filing_fact
  WHEN EXISTS(SELECT 1 FROM filing_fact WHERE rcept_no = NEW.rcept_no AND parser_ver = NEW.parser_ver AND src = NEW.src AND seq = NEW.seq AND field = NEW.field)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: filing_fact'); END;

CREATE TRIGGER filing_text_no_update  BEFORE UPDATE ON filing_text  BEGIN SELECT RAISE(ABORT, 'append-only: filing_text UPDATE'); END;
CREATE TRIGGER filing_text_no_delete  BEFORE DELETE ON filing_text  BEGIN SELECT RAISE(ABORT, 'append-only: filing_text DELETE'); END;
CREATE TRIGGER filing_text_no_dup     BEFORE INSERT ON filing_text
  WHEN EXISTS(SELECT 1 FROM filing_text WHERE rcept_no = NEW.rcept_no AND kind = NEW.kind AND maker_ver = NEW.maker_ver AND seq = NEW.seq)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: filing_text'); END;

CREATE TRIGGER lockup_row_no_update   BEFORE UPDATE ON lockup_row   BEGIN SELECT RAISE(ABORT, 'append-only: lockup_row UPDATE'); END;
CREATE TRIGGER lockup_row_no_delete   BEFORE DELETE ON lockup_row   BEGIN SELECT RAISE(ABORT, 'append-only: lockup_row DELETE'); END;
CREATE TRIGGER lockup_row_no_dup      BEFORE INSERT ON lockup_row
  WHEN EXISTS(SELECT 1 FROM lockup_row WHERE src = NEW.src AND row_hash = NEW.row_hash)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: lockup_row'); END;

CREATE TRIGGER event_no_update        BEFORE UPDATE ON event        BEGIN SELECT RAISE(ABORT, 'append-only: event UPDATE'); END;
CREATE TRIGGER event_no_delete        BEFORE DELETE ON event        BEGIN SELECT RAISE(ABORT, 'append-only: event DELETE'); END;
CREATE TRIGGER event_no_dup           BEFORE INSERT ON event
  WHEN EXISTS(SELECT 1 FROM event WHERE event_id = NEW.event_id AND rule_ver = NEW.rule_ver)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: event'); END;

-- ═════════ 원장 형식 검사(트리거판) — CHECK 는 INSERT OR IGNORE 가 조용히 버리므로 원장만 한 번 더
CREATE TRIGGER filing_fmt BEFORE INSERT ON filing
  WHEN NOT (
        length(NEW.rcept_no) = 14 AND NEW.rcept_no NOT GLOB '*[^0-9]*'
    AND length(NEW.corp_code) = 8 AND NEW.corp_code NOT GLOB '*[^0-9]*'
    AND NEW.rcept_dt GLOB '[12][0-9][0-9][0-9]-[01][0-9]-[0-3][0-9]' AND date(NEW.rcept_dt, '+0 days') IS NEW.rcept_dt
    AND NEW.first_seen_at GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z'
    AND strftime('%Y-%m-%dT%H:%M:%SZ', NEW.first_seen_at, '+0 days') IS NEW.first_seen_at
    AND date(NEW.first_seen_at, '+9 hours') >= NEW.rcept_dt
    AND NEW.seen_mode IN ('backfill','baseline','live','lagged')
    AND (NEW.seen_mode <> 'live' OR julianday(date(NEW.first_seen_at, '+9 hours')) - julianday(NEW.rcept_dt) <= 1)  -- 더 늦게 봤으면 lagged
    AND NEW.pblntf_ty IN ('B','I','D','C')
  )
  BEGIN SELECT RAISE(ABORT, 'bad format: filing'); END;

-- ═════════ 부모 확인(PRAGMA foreign_keys 가 꺼져 있어도 듣도록 트리거로)
CREATE TRIGGER filing_needs_run BEFORE INSERT ON filing
  WHEN NOT EXISTS(SELECT 1 FROM ledger_run r WHERE r.run_id = NEW.run_id
                  AND NEW.first_seen_at >= r.started_at AND NEW.first_seen_at <= r.finished_at
                  AND r.source = 'dart_list'
                  AND ((r.mode = 'backfill') = (NEW.seen_mode = 'backfill')))
  BEGIN SELECT RAISE(ABORT, 'no matching run: filing (run_id / clock / mode)'); END;

CREATE TRIGGER filing_obs_needs_filing BEFORE INSERT ON filing_obs
  WHEN NOT EXISTS(SELECT 1 FROM filing WHERE rcept_no = NEW.rcept_no AND corp_code = NEW.corp_code)
  BEGIN SELECT RAISE(ABORT, 'no parent filing: filing_obs'); END;

CREATE TRIGGER filing_class_needs_filing BEFORE INSERT ON filing_class
  WHEN NOT EXISTS(SELECT 1 FROM filing WHERE rcept_no = NEW.rcept_no AND corp_code = NEW.corp_code)
  BEGIN SELECT RAISE(ABORT, 'no parent filing: filing_class'); END;

CREATE TRIGGER filing_link_needs_filing BEFORE INSERT ON filing_link
  WHEN NOT EXISTS(SELECT 1 FROM filing WHERE rcept_no = NEW.from_rcept_no)
    OR (NEW.to_rcept_no <> '' AND NOT EXISTS(SELECT 1 FROM filing WHERE rcept_no = NEW.to_rcept_no))
  BEGIN SELECT RAISE(ABORT, 'no parent filing: filing_link'); END;

-- 정정·철회·해지·연장은 과거(같은 날 포함)의 공시만 가리킬 수 있다
CREATE TRIGGER filing_link_points_back BEFORE INSERT ON filing_link
  WHEN NEW.to_rcept_no <> '' AND NEW.link_kind IN ('amends','withdraws','terminates','extends','follows')
   AND (SELECT min(rcept_dt) FROM filing WHERE rcept_no = NEW.to_rcept_no)
     > (SELECT min(rcept_dt) FROM filing WHERE rcept_no = NEW.from_rcept_no)
  BEGIN SELECT RAISE(ABORT, 'link points forward: filing_link'); END;

CREATE TRIGGER filing_doc_needs_filing BEFORE INSERT ON filing_doc
  WHEN NOT EXISTS(SELECT 1 FROM filing WHERE rcept_no = NEW.rcept_no)
  BEGIN SELECT RAISE(ABORT, 'no parent filing: filing_doc'); END;

CREATE TRIGGER filing_fact_needs_parent BEFORE INSERT ON filing_fact
  WHEN NOT EXISTS(SELECT 1 FROM filing WHERE rcept_no = NEW.rcept_no)
    OR NOT EXISTS(SELECT 1 FROM fact_field WHERE axis = NEW.axis AND field = NEW.field)
  BEGIN SELECT RAISE(ABORT, 'no parent filing or unknown field: filing_fact'); END;

CREATE TRIGGER filing_text_needs_filing BEFORE INSERT ON filing_text
  WHEN NOT EXISTS(SELECT 1 FROM filing WHERE rcept_no = NEW.rcept_no)
  BEGIN SELECT RAISE(ABORT, 'no parent filing: filing_text'); END;

-- 사건: 뿌리 공시가 있어야 하고, 사건일 = 뿌리 접수일, 진입 기준은 뿌리를 본 방식으로 정해진다
CREATE TRIGGER event_needs_root BEFORE INSERT ON event
  WHEN NOT EXISTS(SELECT 1 FROM filing f WHERE f.rcept_no = NEW.root_rcept_no AND f.corp_code = NEW.root_corp_code
                  AND f.rcept_dt = NEW.event_dt)
  BEGIN SELECT RAISE(ABORT, 'no root filing or event_dt <> rcept_dt: event'); END;

CREATE TRIGGER event_entry_basis BEFORE INSERT ON event
  WHEN EXISTS(SELECT 1 FROM filing f WHERE f.rcept_no = NEW.root_rcept_no AND f.corp_code = NEW.root_corp_code
              AND (   (f.seen_mode IN ('backfill','baseline') AND NEW.entry_basis <> 'assumed_next_day')
                   OR (f.seen_mode IN ('live','lagged')       AND NEW.entry_basis <> 'clock')
                   OR NEW.known_at < f.first_seen_at))
  BEGIN SELECT RAISE(ABORT, 'entry_basis/known_at does not match how the root filing was seen: event'); END;

-- ═════════ 보는 창
-- 가장 최근 규칙 판의 분류
CREATE VIEW v_class_latest AS
  SELECT c.* FROM filing_class c
  WHERE NOT EXISTS(SELECT 1 FROM filing_class c2
                   WHERE c2.rcept_no = c.rcept_no AND c2.corp_code = c.corp_code
                     AND (c2.created_at > c.created_at OR (c2.created_at = c.created_at AND c2.rule_ver > c.rule_ver)));
-- 주의: 공시마다 '가장 늦은 판'이라 판이 섞일 수 있다. 사건 수를 셀 때는 rule_ver 를 직접 지정한다.

-- 원공시 후보(기본 사건 수) — 정정·자회사 줄·분류 없음 제외. [첨부추가]는 별개 사건일 수 있어 남긴다
CREATE VIEW v_orig_candidates AS
  SELECT f.rcept_no, f.corp_code, f.pblntf_ty, f.rcept_dt, f.first_seen_at, f.seen_mode,
         c.rule_ver, c.axis, c.event_kind, c.prefix_kind, c.is_voluntary, c.is_withdraw, c.mkt_then
  FROM filing f JOIN v_class_latest c ON c.rcept_no = f.rcept_no AND c.corp_code = f.corp_code
  WHERE c.prefix_kind IN ('orig','첨부추가') AND c.is_sub_filing = 0 AND c.event_kind <> 'none';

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
