-- kr_events_10y 스키마 정본 초안 v1.2 (2026-12-28 · 빈칸 여섯 보완: 맨 아래 '빈칸 여섯 보완' 묶음 + 표 안의 ①~⑥ 표시) — 설명은 SCHEMA.md(§9), 시험은 test_schema.py
--   v1.1 (2026-12-27) 비평 반영: '비평 반영' 묶음 · 바꾸기 전 판은 raw/schema_v1_1_before_gaps.sql
--   v1.2 는 있던 표에 칸을 더하지 않는다(자리 맞춰 넣는 INSERT 가 그대로 듣게) — 새 정보는 새 표 여섯(뺀 이유 사전 · 깃발 사전 · 깃발 · 묶음 숫자 · 받기 기록 · API 줄)에.
--   (v1.2 비평 반영 · 2026-12-28) 맨 아래 '비평 반영(v1.2)' 묶음: 트리거 4 · 살펴볼 보기 5 + 보기 v_event_val 한 곳 고침 — critic_schema_v12.md · SCHEMA.md §9-5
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
  source      TEXT NOT NULL CHECK(source IN ('dart_list','seibro','kind','dart_doc','dart_api')),  -- ③ dart_doc = 원문 받기 · dart_api = 구조화 API 받기(받은 낱낱은 fetch_log)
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
-- ④ 여기 sha256 은 '풀어서 읽은 글'의 해시다(파일럿이 그렇게 넣었다). 받은 zip 바이트 그대로의 해시는 fetch_log.raw_sha256(raw_kind='zip')에,
--    같은 (접수번호, fetched_at) 으로 적는다. zip 해시가 없는 원문 기록은 보기 v_doc_no_zip 에 뜬다.
CREATE TABLE filing_doc(
  rcept_no   TEXT NOT NULL,
  fetched_at TEXT NOT NULL CHECK(fetched_at GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', fetched_at, '+0 days') IS fetched_at),
  status     TEXT NOT NULL,             -- '000' / '014'(첨부정정은 원문이 안 온다) …
  sha256     TEXT NOT NULL DEFAULT '' CHECK(sha256 = '' OR (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*')),  -- ④ 소문자 16진수 64자만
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
  src        TEXT NOT NULL CHECK(src IN ('doc','api_latest','api_self')),  -- api_latest = 마지막 정정본 값 → 사건 조건 금지
                                        -- ② api_self = 구조화 API 가 '이 접수번호'를 단 줄로 돌려준 값(= 그 공시 자신의 값). 근거(api_row)가 있어야만 들어간다.
                                        --    값의 출처일 뿐이다 — 'api_self 값이 있는 사건만' 고르면 나중에 정정 안 된 것만 고르는 셈(미래를 보고 고름). 사건에는 v_event_val 로만 붙인다.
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
  dup_group          TEXT NOT NULL DEFAULT '',   -- 같은 회사·같은 날 묶음. ⑤ 묶음을 합친 규모는 event_group_fact 에 묶음당 한 번만(사건 행마다 적지 않는다)
  excl_reason        TEXT NOT NULL DEFAULT '',   -- ⑥ excl_reason_dict 에 있는 값만(사건일까지 알 수 있던 것만). ① 빼지 않고 표시만 할 것은 event_flag 에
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
-- (v1.2 ②) 이 보기는 그대로 둔다 — 원문에서 직접 읽은 값만, 파서 판마다 한 줄(원문 대조용). api_self 는 여기 안 나온다.
--          '원공시 시점 값 한 줄'(원문 우선 · 없으면 api_self)은 아래 v_event_val 을 쓴다.
CREATE VIEW v_event_fact AS
  SELECT e.event_id, e.rule_ver, e.entry_basis, x.parser_ver, x.seq, x.axis, x.field, x.val_num, x.val_text, x.flag,
         (e.entry_basis = 'clock' AND x.created_at > e.known_at) AS late
  FROM event e JOIN filing_fact x ON x.rcept_no = e.root_rcept_no AND x.src = 'doc';

-- 실행 기록이 말한 새 행 수와 실제 들어간 행 수(다르면 중간에 끊긴 실행)
-- (v1.2 ③) 받기 실행(dart_doc · dart_api)은 받기 기록(fetch_log) 행 수와 견준다
CREATE VIEW v_run_check AS
  SELECT r.run_id, r.source, r.n_new,
         CASE WHEN r.source = 'dart_list' THEN (SELECT count(*) FROM filing f WHERE f.run_id = r.run_id)
              WHEN r.source IN ('dart_doc','dart_api') THEN (SELECT count(*) FROM fetch_log g WHERE g.run_id = r.run_id)
              ELSE (SELECT count(*) FROM lockup_row k WHERE k.run_id = r.run_id) END AS n_rows
  FROM ledger_run r;

-- 같은 주체·같은 종류·같은 날 사건이 둘 이상인데 묶음(dup_group)·뺀 이유가 비어 있는 것 = 이중 집계 의심
CREATE VIEW v_event_dup_suspect AS
  SELECT rule_ver, event_kind, subject_corp_code, event_dt, count(*) AS n, count(DISTINCT root_rcept_no) AS n_roots
  FROM event WHERE excl_reason = '' AND dup_group = ''
  GROUP BY rule_ver, event_kind, subject_corp_code, event_dt HAVING count(*) > 1;

-- ═════════════════════════════════════════════════════════════════════════════════════════════
-- 빈칸 여섯 보완(v1.2 · 2026-12-28) — 파일럿 두 축이 찾은 빈칸(RESULT.md §2). 설명 SCHEMA.md §9 · 시험 test_schema.py [G-빈칸]
--   ① 사건 깃발            → event_flag_dict · event_flag · v_event_flag_cond · v_event_flag_hindsight
--   ② 'API 값 = 그 공시 값' → filing_fact.src 'api_self' + 근거 api_row · v_event_val · v_event_val_cover · v_api_self_mismatch · v_api_self_superseded
--   ③ 받기 실행            → ledger_run.source 'dart_doc'·'dart_api' + fetch_log · v_run_check
--   ④ 원문 zip 바이트 해시  → fetch_log.raw_sha256(raw_kind='zip') · v_doc_no_zip · filing_doc.sha256 16진수 검사
--   ⑤ 같은 날 묶음의 합친 규모 → event_group_fact · v_event_group_val · v_event_group_check
--   ⑥ 뺀 이유 사전          → excl_reason_dict + event 트리거
-- 있던 표에는 칸을 더하지 않았다(v1.1 파일럿 적재 코드·시험의 자리 맞춘 INSERT 가 그대로 듣는다).
-- ═════════════════════════════════════════════════════════════════════════════════════════════

-- ───────── ⑥ 뺀 이유 사전 — event.excl_reason 은 여기 있는 값만 들어간다(fact_field 와 같은 방식 · 오타 막기)
--   kind: drop = 사건이 아니거나 표본 밖(사건일까지 알 수 있던 것만) · merge = 같은 묶음(dup_group)의 대표 사건에 합쳐 센 것
--         pipeline = 우리 쪽 사정(못 받음·못 읽음·규칙이 못 가림 — 풀리면 새 rule_ver 로 다시 만든다)
--   새 값은 여기에 먼저 INSERT 한다. 사건일 뒤에 알게 된 일(뒤에 정정·철회됨 등)은 뺀 이유가 될 수 없다 — event_flag 의 after_event_dt 깃발로만.
CREATE TABLE excl_reason_dict(
  reason TEXT PRIMARY KEY CHECK(length(reason) > 0 AND reason NOT GLOB '*[^a-z0-9_:]*'),
  kind   TEXT NOT NULL CHECK(kind IN ('drop','merge','pipeline')),
  note   TEXT NOT NULL CHECK(length(note) > 0)
) STRICT, WITHOUT ROWID;

-- ───────── ① 사건 깃발 사전 + 깃발 — 빼지 않고 표시만 하는 것(재계약 의심 · 30일 안 재공시 · 같은 날 동반 …)
--   timing: by_event_dt = 사건일(같은 날 포함)까지 공시된 것만으로 아는 것 → 조건으로 쓸 수 있다
--           after_event_dt = 사건일 뒤에야 아는 것 → 조건 금지(보고·점검용). 사전의 timing 은 고칠 수 없다(덧붙이기 전용)
CREATE TABLE event_flag_dict(
  flag   TEXT PRIMARY KEY CHECK(length(flag) > 0 AND flag NOT GLOB '*[^a-z0-9_]*'),
  timing TEXT NOT NULL CHECK(timing IN ('by_event_dt','after_event_dt')),
  note   TEXT NOT NULL CHECK(length(note) > 0)
) STRICT, WITHOUT ROWID;

--   한 행 = 사건 × 깃발 × 깃발 규칙 판 × 근거 줄. state: 1 = 섰다 · 0 = 봤는데 아니다 · 행 없음 = 안 봤다(없음 ≠ 미확인)
CREATE TABLE event_flag(
  event_id      TEXT NOT NULL,
  rule_ver      TEXT NOT NULL,
  flag          TEXT NOT NULL,
  flag_ver      TEXT NOT NULL CHECK(length(flag_ver) > 0),     -- 깃발 규칙 판(잣대가 바뀌면 새 판 행)
  seq           INTEGER NOT NULL DEFAULT 0 CHECK(seq >= 0),    -- 근거가 여럿이면 줄 번호
  state         INTEGER NOT NULL CHECK(state IN (0,1)),
  evid_rcept_no TEXT NOT NULL DEFAULT '',                      -- 근거 공시('' = 없음). 사전의 timing 과 날짜 방향이 안 맞으면 거부
  val_num       REAL,
  val_text      TEXT,
  created_at    TEXT NOT NULL CHECK(created_at GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', created_at, '+0 days') IS created_at),
  PRIMARY KEY(event_id, rule_ver, flag, flag_ver, seq),
  CHECK(state = 1 OR (seq = 0 AND evid_rcept_no = '' AND val_num IS NULL AND val_text IS NULL))   -- '아니다'는 한 줄 · 근거 없음
) STRICT, WITHOUT ROWID;
CREATE INDEX ix_event_flag ON event_flag(rule_ver, flag, flag_ver, state);

-- ───────── ⑤ 같은 날 묶음(dup_group)을 합친 규모 — 묶음 × 칸마다 한 행(사건 행마다 적지 않는다 → 두 번 세지지 않는다)
--   더할지(합쳐 한 사건) 따로 셀지(각자 한 사건)는 사전등록이 정한다. 합친 규모를 적으려면 그 묶음에서 '세는 사건'이 딱 하나여야 한다.
CREATE TABLE event_group_fact(
  rule_ver   TEXT NOT NULL CHECK(length(rule_ver) > 0),
  dup_group  TEXT NOT NULL CHECK(length(dup_group) > 0),
  calc_ver   TEXT NOT NULL CHECK(length(calc_ver) > 0),        -- 합치는 규칙 판
  axis       TEXT NOT NULL,
  field      TEXT NOT NULL,                                    -- fact_field 에 있는 칸
  how        TEXT NOT NULL CHECK(how IN ('sum','max','ratio_of_sums')),
  val_num    REAL NOT NULL,
  n_members  INTEGER NOT NULL CHECK(n_members >= 2),           -- 합친 사건 수(세는 사건 1 + 합쳐진 사건들)
  created_at TEXT NOT NULL CHECK(created_at GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', created_at, '+0 days') IS created_at),
  PRIMARY KEY(rule_ver, dup_group, calc_ver, axis, field)
) STRICT, WITHOUT ROWID;

-- ───────── ③④ 받기 기록 — 한 행 = 원문 또는 구조화 API 를 한 번 받은 것(받기 실행 ledger_run 에 딸린다)
--   raw_sha256 = 받은 바이트 그대로의 sha256. raw_kind 가 해시의 대상을 말한다:
--     zip = DART 원문 zip 바이트 그대로 · json = API 응답 본문 바이트 그대로 · resaved = 받은 뒤 다시 저장한 파일(원 바이트가 아니다 — 12/27 파일럿 저장본)
CREATE TABLE fetch_log(
  what       TEXT NOT NULL CHECK(what IN ('doc','api')),
  target     TEXT NOT NULL,                                    -- doc: 접수번호 14자리 · api: 'API이름:회사코드 8자리'
  fetched_at TEXT NOT NULL CHECK(fetched_at GLOB '20[0-9][0-9]-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', fetched_at, '+0 days') IS fetched_at),
  status     TEXT NOT NULL CHECK(length(status) > 0),          -- '000' / '013'(자료 없음) / '014'(파일 없음) …
  raw_sha256 TEXT NOT NULL DEFAULT '' CHECK(raw_sha256 = '' OR (length(raw_sha256) = 64 AND raw_sha256 NOT GLOB '*[^0-9a-f]*')),
  raw_bytes  INTEGER NOT NULL DEFAULT 0 CHECK(raw_bytes >= 0),
  raw_kind   TEXT NOT NULL DEFAULT '' CHECK(raw_kind IN ('','zip','json','resaved')),
  run_id     TEXT NOT NULL,
  PRIMARY KEY(what, target, fetched_at),
  CHECK((raw_sha256 = '') = (raw_kind = '')),
  CHECK((raw_sha256 = '') = (raw_bytes = 0)),
  CHECK(status <> '000' OR raw_sha256 <> ''),                              -- 받았으면 해시
  CHECK(what <> 'doc' OR (length(target) = 14 AND target NOT GLOB '*[^0-9]*')),
  CHECK(what <> 'doc' OR ((status = '000') = (raw_sha256 <> ''))),         -- 원문: 못 받았으면 빈 값
  CHECK(what <> 'doc' OR raw_kind IN ('','zip','resaved')),
  CHECK(what <> 'api' OR target GLOB '?*:[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]'),
  CHECK(what <> 'api' OR raw_kind IN ('','json','resaved'))
) STRICT, WITHOUT ROWID;
CREATE INDEX ix_fetch_log_run ON fetch_log(run_id);

-- ───────── ② 구조화 API 응답 안의 한 줄 = 그 줄이 달고 온 접수번호(원장에 없는 번호도 적는다 — 2015년분 등)
--   api_self 값의 근거: 'API 가 이 접수번호를 단 줄을 돌려줬다'는 기록. 응답 전체의 해시는 fetch_log 에 있다.
CREATE TABLE api_row(
  target     TEXT NOT NULL,                                    -- fetch_log(what='api') 의 target
  fetched_at TEXT NOT NULL,
  seq        INTEGER NOT NULL CHECK(seq >= 0),                 -- 응답 list 안의 순서
  rcept_no   TEXT NOT NULL CHECK(length(rcept_no) = 14 AND rcept_no NOT GLOB '*[^0-9]*'),
  PRIMARY KEY(target, fetched_at, seq)
) STRICT, WITHOUT ROWID;
CREATE INDEX ix_api_row_rno ON api_row(rcept_no);

-- ═════════ 잠금 셋(새 표 여섯)
CREATE TRIGGER excl_reason_dict_no_update BEFORE UPDATE ON excl_reason_dict BEGIN SELECT RAISE(ABORT, 'append-only: excl_reason_dict UPDATE'); END;
CREATE TRIGGER excl_reason_dict_no_delete BEFORE DELETE ON excl_reason_dict BEGIN SELECT RAISE(ABORT, 'append-only: excl_reason_dict DELETE'); END;
CREATE TRIGGER excl_reason_dict_no_dup    BEFORE INSERT ON excl_reason_dict
  WHEN EXISTS(SELECT 1 FROM excl_reason_dict WHERE reason = NEW.reason)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: excl_reason_dict'); END;

CREATE TRIGGER event_flag_dict_no_update BEFORE UPDATE ON event_flag_dict BEGIN SELECT RAISE(ABORT, 'append-only: event_flag_dict UPDATE'); END;
CREATE TRIGGER event_flag_dict_no_delete BEFORE DELETE ON event_flag_dict BEGIN SELECT RAISE(ABORT, 'append-only: event_flag_dict DELETE'); END;
CREATE TRIGGER event_flag_dict_no_dup    BEFORE INSERT ON event_flag_dict
  WHEN EXISTS(SELECT 1 FROM event_flag_dict WHERE flag = NEW.flag)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: event_flag_dict'); END;

CREATE TRIGGER event_flag_no_update   BEFORE UPDATE ON event_flag   BEGIN SELECT RAISE(ABORT, 'append-only: event_flag UPDATE'); END;
CREATE TRIGGER event_flag_no_delete   BEFORE DELETE ON event_flag   BEGIN SELECT RAISE(ABORT, 'append-only: event_flag DELETE'); END;
CREATE TRIGGER event_flag_no_dup      BEFORE INSERT ON event_flag
  WHEN EXISTS(SELECT 1 FROM event_flag WHERE event_id = NEW.event_id AND rule_ver = NEW.rule_ver AND flag = NEW.flag AND flag_ver = NEW.flag_ver AND seq = NEW.seq)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: event_flag'); END;

CREATE TRIGGER event_group_fact_no_update BEFORE UPDATE ON event_group_fact BEGIN SELECT RAISE(ABORT, 'append-only: event_group_fact UPDATE'); END;
CREATE TRIGGER event_group_fact_no_delete BEFORE DELETE ON event_group_fact BEGIN SELECT RAISE(ABORT, 'append-only: event_group_fact DELETE'); END;
CREATE TRIGGER event_group_fact_no_dup    BEFORE INSERT ON event_group_fact
  WHEN EXISTS(SELECT 1 FROM event_group_fact WHERE rule_ver = NEW.rule_ver AND dup_group = NEW.dup_group AND calc_ver = NEW.calc_ver AND axis = NEW.axis AND field = NEW.field)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: event_group_fact'); END;

CREATE TRIGGER fetch_log_no_update    BEFORE UPDATE ON fetch_log    BEGIN SELECT RAISE(ABORT, 'append-only: fetch_log UPDATE'); END;
CREATE TRIGGER fetch_log_no_delete    BEFORE DELETE ON fetch_log    BEGIN SELECT RAISE(ABORT, 'append-only: fetch_log DELETE'); END;
CREATE TRIGGER fetch_log_no_dup       BEFORE INSERT ON fetch_log
  WHEN EXISTS(SELECT 1 FROM fetch_log WHERE what = NEW.what AND target = NEW.target AND fetched_at = NEW.fetched_at)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: fetch_log'); END;

CREATE TRIGGER api_row_no_update      BEFORE UPDATE ON api_row      BEGIN SELECT RAISE(ABORT, 'append-only: api_row UPDATE'); END;
CREATE TRIGGER api_row_no_delete      BEFORE DELETE ON api_row      BEGIN SELECT RAISE(ABORT, 'append-only: api_row DELETE'); END;
CREATE TRIGGER api_row_no_dup         BEFORE INSERT ON api_row
  WHEN EXISTS(SELECT 1 FROM api_row WHERE target = NEW.target AND fetched_at = NEW.fetched_at AND seq = NEW.seq)
  BEGIN SELECT RAISE(ABORT, 'duplicate key: api_row'); END;

-- ═════════ ⑥ 뺀 이유는 사전에 있는 값만 · 합쳐진 사건은 묶음이 있어야 한다
CREATE TRIGGER event_excl_in_dict BEFORE INSERT ON event
  WHEN NEW.excl_reason <> '' AND NOT EXISTS(SELECT 1 FROM excl_reason_dict WHERE reason = NEW.excl_reason)
  BEGIN SELECT RAISE(ABORT, 'unknown excl_reason (add it to excl_reason_dict first): event'); END;

CREATE TRIGGER event_merge_needs_group BEFORE INSERT ON event
  WHEN NEW.dup_group = '' AND EXISTS(SELECT 1 FROM excl_reason_dict WHERE reason = NEW.excl_reason AND kind = 'merge')
  BEGIN SELECT RAISE(ABORT, 'merged event needs a dup_group: event'); END;

-- 뒤에야 아는 일은 뺀 이유가 될 수 없다: after_event_dt 깃발과 같은 이름은 양쪽 사전에 같이 못 들어간다
CREATE TRIGGER excl_reason_dict_not_hindsight BEFORE INSERT ON excl_reason_dict
  WHEN EXISTS(SELECT 1 FROM event_flag_dict WHERE flag = NEW.reason AND timing = 'after_event_dt')
  BEGIN SELECT RAISE(ABORT, 'an after_event_dt flag cannot be an excl_reason: excl_reason_dict'); END;

CREATE TRIGGER event_flag_dict_not_excl BEFORE INSERT ON event_flag_dict
  WHEN NEW.timing = 'after_event_dt' AND EXISTS(SELECT 1 FROM excl_reason_dict WHERE reason = NEW.flag)
  BEGIN SELECT RAISE(ABORT, 'an excl_reason cannot be an after_event_dt flag: event_flag_dict'); END;

-- ═════════ ① 깃발: 사건·사전이 있어야 하고, 같은 깃발을 '섰다'와 '아니다'로 같이 못 넣고, 근거 공시의 날짜 방향이 사전과 맞아야 한다
CREATE TRIGGER event_flag_needs_parent BEFORE INSERT ON event_flag
  WHEN NOT EXISTS(SELECT 1 FROM event WHERE event_id = NEW.event_id AND rule_ver = NEW.rule_ver)
    OR NOT EXISTS(SELECT 1 FROM event_flag_dict WHERE flag = NEW.flag)
  BEGIN SELECT RAISE(ABORT, 'no parent event or unknown flag: event_flag'); END;

CREATE TRIGGER event_flag_one_state BEFORE INSERT ON event_flag
  WHEN EXISTS(SELECT 1 FROM event_flag WHERE event_id = NEW.event_id AND rule_ver = NEW.rule_ver AND flag = NEW.flag AND flag_ver = NEW.flag_ver AND state <> NEW.state)
  BEGIN SELECT RAISE(ABORT, 'flag already recorded the other way: event_flag'); END;

CREATE TRIGGER event_flag_evid_exists BEFORE INSERT ON event_flag
  WHEN NEW.evid_rcept_no <> '' AND NOT EXISTS(SELECT 1 FROM filing WHERE rcept_no = NEW.evid_rcept_no)
  BEGIN SELECT RAISE(ABORT, 'no evidence filing: event_flag'); END;

CREATE TRIGGER event_flag_evid_not_later BEFORE INSERT ON event_flag
  WHEN NEW.evid_rcept_no <> ''
   AND (SELECT timing FROM event_flag_dict WHERE flag = NEW.flag) = 'by_event_dt'
   AND (SELECT min(rcept_dt) FROM filing WHERE rcept_no = NEW.evid_rcept_no)
     > (SELECT event_dt FROM event WHERE event_id = NEW.event_id AND rule_ver = NEW.rule_ver)
  BEGIN SELECT RAISE(ABORT, 'by_event_dt flag cites a filing after the event date: event_flag'); END;

CREATE TRIGGER event_flag_evid_is_later BEFORE INSERT ON event_flag
  WHEN NEW.evid_rcept_no <> ''
   AND (SELECT timing FROM event_flag_dict WHERE flag = NEW.flag) = 'after_event_dt'
   AND (SELECT min(rcept_dt) FROM filing WHERE rcept_no = NEW.evid_rcept_no)
    <= (SELECT event_dt FROM event WHERE event_id = NEW.event_id AND rule_ver = NEW.rule_ver)
  BEGIN SELECT RAISE(ABORT, 'after_event_dt flag cites a filing not after the event date: event_flag'); END;

-- ═════════ ⑤ 묶음 숫자: 칸은 사전에 · 합친 사건 수가 실제 묶음과 같아야 · 세는 사건은 딱 하나 · 합친 뒤에는 그 묶음에 사건을 더 못 넣는다
CREATE TRIGGER event_group_fact_field BEFORE INSERT ON event_group_fact
  WHEN NOT EXISTS(SELECT 1 FROM fact_field WHERE axis = NEW.axis AND field = NEW.field)
  BEGIN SELECT RAISE(ABORT, 'unknown field: event_group_fact'); END;

CREATE TRIGGER event_group_fact_members BEFORE INSERT ON event_group_fact
  WHEN NEW.n_members <> (SELECT count(*) FROM event m LEFT JOIN excl_reason_dict d ON d.reason = m.excl_reason
                         WHERE m.rule_ver = NEW.rule_ver AND m.dup_group = NEW.dup_group
                           AND (m.excl_reason = '' OR d.kind = 'merge'))
  BEGIN SELECT RAISE(ABORT, 'n_members does not match the group (counted + merged events): event_group_fact'); END;

CREATE TRIGGER event_group_fact_one_counted BEFORE INSERT ON event_group_fact
  WHEN 1 <> (SELECT count(*) FROM event m WHERE m.rule_ver = NEW.rule_ver AND m.dup_group = NEW.dup_group AND m.excl_reason = '')
  BEGIN SELECT RAISE(ABORT, 'combined size needs exactly one counted event in the group (else it is counted twice): event_group_fact'); END;

CREATE TRIGGER event_group_closed BEFORE INSERT ON event
  WHEN NEW.dup_group <> ''
   AND EXISTS(SELECT 1 FROM event_group_fact g WHERE g.rule_ver = NEW.rule_ver AND g.dup_group = NEW.dup_group)
  BEGIN SELECT RAISE(ABORT, 'group already has a combined size (use a new rule_ver): event'); END;

-- ═════════ ③④ 받기 기록: 맞는 종류의 받기 실행 · 실행 시각 안 · 원문이면 원장에 그 공시가 있어야 한다
CREATE TRIGGER fetch_log_needs_run BEFORE INSERT ON fetch_log
  WHEN NOT EXISTS(SELECT 1 FROM ledger_run r WHERE r.run_id = NEW.run_id
                  AND r.source = CASE NEW.what WHEN 'doc' THEN 'dart_doc' ELSE 'dart_api' END
                  AND NEW.fetched_at >= r.started_at AND NEW.fetched_at <= r.finished_at)
  BEGIN SELECT RAISE(ABORT, 'no matching run: fetch_log (run_id / source / clock)'); END;

CREATE TRIGGER fetch_log_needs_filing BEFORE INSERT ON fetch_log
  WHEN NEW.what = 'doc' AND NOT EXISTS(SELECT 1 FROM filing WHERE rcept_no = NEW.target)
  BEGIN SELECT RAISE(ABORT, 'no parent filing: fetch_log'); END;

CREATE TRIGGER api_row_needs_fetch BEFORE INSERT ON api_row
  WHEN NOT EXISTS(SELECT 1 FROM fetch_log g WHERE g.what = 'api' AND g.target = NEW.target AND g.fetched_at = NEW.fetched_at AND g.status = '000')
  BEGIN SELECT RAISE(ABORT, 'no parent API fetch (status 000): api_row'); END;

-- ═════════ ② api_self 는 근거가 있어야만: 그 회사로 부른 API 응답에 '이 접수번호'를 단 줄이 있었고, 값은 그 응답을 받은 뒤에 만들어졌다
--   (12/27 파일럿 저장본에서: API 를 부른 회사코드 ≠ 원장 회사코드 0/2,780[실측 12/28] · 그 줄의 값이 그 접수번호 원문 값과 다른 것 0/165[check_trust §3])
CREATE TRIGGER filing_fact_api_self BEFORE INSERT ON filing_fact
  WHEN NEW.src = 'api_self'
   AND NOT EXISTS(SELECT 1 FROM api_row a JOIN filing f ON f.rcept_no = a.rcept_no
                  WHERE a.rcept_no = NEW.rcept_no AND a.fetched_at <= NEW.created_at
                    AND substr(a.target, -8) = f.corp_code)
  BEGIN SELECT RAISE(ABORT, 'api_self needs an API row that carried this very rcept_no: filing_fact'); END;

-- ═════════ 보는 창(v1.2)
-- ② 사건에 붙는 '원공시 시점 값' — 사건 × 줄 × 칸마다 딱 한 줄. 뿌리 접수번호 밑의 값만: 원문(doc)이 있으면 원문, 없으면 api_self.
--    같은 출처에 파서 판이 여럿이면 가장 늦게 만든 것(시각이 같으면 판 이름이 큰 것). api_latest 와 정정본 값은 절대 안 나온다.
--    출처·파서 판 칸을 일부러 안 보여 준다 — 출처는 조건이 아니다(위 src 주석).
--    late = 1: clock 사건인데 값을 만든 시각이 known_at 보다 늦다.
--    (비평 C4 · 12/28) clock 사건은 '제때(known_at 까지) 만든 값'이 뒤에 만든 값보다 먼저다 — 제때 값이 하나라도 있으면 late=0 인 그 값이 나온다.
--      고치기 전에는 뒤에 받은 원문이 제때 받은 api_self 를 가려 late=1 이 됐다. 원문을 뒤에 받는 것은 '정정이 붙어 먹힌 원공시'라서,
--      'late=0 만' 고르면 나중에 정정 안 된 사건만 남았다(미래를 보고 고름). 되감기분(assumed_next_day)은 그대로다.
--    (비평 · 12/28) made_at 으로 잘라도 판이 고정되지 않는다 — 보기가 이미 한 줄을 골랐기 때문에, 자르면 옛 값으로 돌아가지 않고 그 사건이 빠진다.
--      판을 고정하려면 DB 사본을 고정한다. made_at 은 점검용이다(원문과 API 를 다른 때 받으면 출처를 짐작하게 해 준다 — 조건으로 쓰지 않는다).
CREATE VIEW v_event_val AS
  SELECT e.event_id, e.rule_ver, e.entry_basis, x.seq, x.axis, x.field, x.val_num, x.val_text, x.flag,
         x.created_at AS made_at,
         (e.entry_basis = 'clock' AND x.created_at > e.known_at) AS late
  FROM event e JOIN filing_fact x ON x.rcept_no = e.root_rcept_no AND x.src IN ('doc','api_self')
  WHERE NOT EXISTS(SELECT 1 FROM filing_fact y
                   WHERE y.rcept_no = x.rcept_no AND y.seq = x.seq AND y.axis = x.axis AND y.field = x.field
                     AND y.src IN ('doc','api_self')
                     AND (   (e.entry_basis = 'clock' AND y.created_at <= e.known_at AND x.created_at > e.known_at)
                          OR (    (e.entry_basis <> 'clock' OR (y.created_at <= e.known_at) = (x.created_at <= e.known_at))
                              AND (   (y.src = 'doc' AND x.src = 'api_self')
                                   OR (y.src = x.src AND (y.created_at > x.created_at
                                                          OR (y.created_at = x.created_at AND y.parser_ver > x.parser_ver)))))));

-- ② 칸마다 깨끗한 사건(excl_reason='')이 값을 어디서 얻었나. n_none > 0 이면 '값이 있는 사건만' 고르는 순간 고른 표본이 된다
--    (api_self 만 있으면 정정 안 붙은 쪽으로, 원문만 있으면 원문을 받은 쪽으로 쏠린다) — 사전등록 전에 0 으로 만들거나 그 칸을 조건에서 뺀다.
CREATE VIEW v_event_val_cover AS
  WITH ev AS (SELECT event_id, rule_ver, event_kind, root_rcept_no FROM event WHERE excl_reason = ''),
       fld AS (SELECT DISTINCT ev.rule_ver, ev.event_kind, x.axis, x.field
               FROM ev JOIN filing_fact x ON x.rcept_no = ev.root_rcept_no AND x.src IN ('doc','api_self'))
  -- (+d.axis · +d.field: 칸 색인 대신 접수번호 열쇠로 찾게 한다 — 안 그러면 사건마다 그 칸의 모든 행을 훑어 40초가 걸린다[실측 12/28])
  SELECT fld.rule_ver, fld.event_kind, fld.axis, fld.field, count(*) AS n_events,
         sum(EXISTS(SELECT 1 FROM filing_fact d WHERE d.rcept_no = ev.root_rcept_no AND +d.axis = fld.axis AND +d.field = fld.field AND d.src = 'doc')) AS n_doc,
         sum(NOT EXISTS(SELECT 1 FROM filing_fact d WHERE d.rcept_no = ev.root_rcept_no AND +d.axis = fld.axis AND +d.field = fld.field AND d.src = 'doc')
             AND EXISTS(SELECT 1 FROM filing_fact a WHERE a.rcept_no = ev.root_rcept_no AND +a.axis = fld.axis AND +a.field = fld.field AND a.src = 'api_self')) AS n_api_only,
         sum(NOT EXISTS(SELECT 1 FROM filing_fact z WHERE z.rcept_no = ev.root_rcept_no AND +z.axis = fld.axis AND +z.field = fld.field AND z.src IN ('doc','api_self'))) AS n_none
  FROM fld JOIN ev ON ev.rule_ver = fld.rule_ver AND ev.event_kind = fld.event_kind
  GROUP BY fld.rule_ver, fld.event_kind, fld.axis, fld.field;

-- ② 같은 공시에 원문 값과 api_self 값이 둘 다 있는데 다르다(글 칸 제외) = 'API 줄의 값 = 그 공시의 값'이라는 전제가 깨진 곳
CREATE VIEW v_api_self_mismatch AS
  SELECT a.rcept_no, a.seq, a.axis, a.field, d.parser_ver AS doc_parser, a.parser_ver AS api_parser,
         d.val_num AS doc_num, a.val_num AS api_num, d.val_text AS doc_text, a.val_text AS api_text
  FROM filing_fact a
  JOIN filing_fact d ON d.rcept_no = a.rcept_no AND d.seq = a.seq AND d.axis = a.axis AND d.field = a.field AND d.src = 'doc'
  JOIN fact_field f ON f.axis = a.axis AND f.field = a.field
  WHERE a.src = 'api_self' AND f.unit <> '글'
    AND (a.val_num IS NOT d.val_num OR a.val_text IS NOT d.val_text);

-- ② api_self 값을 만들기 전에 이미 그 공시를 가리키는 정정·연장·철회 연결이 있었다 = 연결이 틀렸거나, API 가 번호를 안 바꾼 것([첨부정정] 등) — 살펴볼 것
CREATE VIEW v_api_self_superseded AS
  SELECT DISTINCT x.rcept_no, l.from_rcept_no, l.link_kind, l.rule_ver
  FROM filing_fact x
  JOIN filing_link l ON l.to_rcept_no = x.rcept_no AND l.link_kind IN ('amends','extends','withdraws')
  WHERE x.src = 'api_self'
    AND (SELECT min(rcept_dt) FROM filing WHERE rcept_no = l.from_rcept_no) < date(x.created_at, '+9 hours');

-- ① 조건으로 써도 되는 깃발(by_event_dt)만. late = 1: clock 사건인데 깃발을 known_at 뒤에 만들었다(사건과 같은 시각으로 넣어야 0)
CREATE VIEW v_event_flag_cond AS
  SELECT g.event_id, g.rule_ver, g.flag, g.flag_ver, g.seq, g.state, g.evid_rcept_no, g.val_num, g.val_text,
         (e.entry_basis = 'clock' AND g.created_at > e.known_at) AS late
  FROM event_flag g
  JOIN event_flag_dict d ON d.flag = g.flag AND d.timing = 'by_event_dt'
  JOIN event e ON e.event_id = g.event_id AND e.rule_ver = g.rule_ver;

-- ① 사건일 뒤에야 아는 깃발(after_event_dt) — 조건 금지. 보고·점검에만 쓴다(이름을 일부러 이렇게 붙였다)
CREATE VIEW v_event_flag_hindsight AS
  SELECT g.event_id, g.rule_ver, g.flag, g.flag_ver, g.seq, g.state, g.evid_rcept_no, g.val_num, g.val_text
  FROM event_flag g
  JOIN event_flag_dict d ON d.flag = g.flag AND d.timing = 'after_event_dt';

-- ⑤ 묶음의 합친 규모를 그 묶음의 '세는 사건' 하나에만 붙여 보여 준다(묶음당 한 줄 → 더해도 한 번만 세진다)
CREATE VIEW v_event_group_val AS
  SELECT e.event_id, e.rule_ver, g.dup_group, g.calc_ver, g.axis, g.field, g.how, g.val_num, g.n_members,
         (e.entry_basis = 'clock' AND g.created_at > e.known_at) AS late
  FROM event_group_fact g
  JOIN event e ON e.rule_ver = g.rule_ver AND e.dup_group = g.dup_group AND e.excl_reason = '';

-- ⑤ 적어 둔 합친 규모 vs 묶음 사건들의 원공시 시점 값(v_event_val) 합 — how='sum' 인데 다르거나 n_with_val < n_members 면 살펴볼 것
CREATE VIEW v_event_group_check AS
  SELECT g.rule_ver, g.dup_group, g.calc_ver, g.axis, g.field, g.how, g.val_num, g.n_members,
         (SELECT count(DISTINCT m.event_id) FROM event m
            LEFT JOIN excl_reason_dict d ON d.reason = m.excl_reason
            JOIN v_event_val v ON v.event_id = m.event_id AND v.rule_ver = m.rule_ver AND v.axis = g.axis AND v.field = g.field
          WHERE m.rule_ver = g.rule_ver AND m.dup_group = g.dup_group AND (m.excl_reason = '' OR d.kind = 'merge')) AS n_with_val,
         (SELECT sum(v.val_num) FROM event m
            LEFT JOIN excl_reason_dict d ON d.reason = m.excl_reason
            JOIN v_event_val v ON v.event_id = m.event_id AND v.rule_ver = m.rule_ver AND v.axis = g.axis AND v.field = g.field
          WHERE m.rule_ver = g.rule_ver AND m.dup_group = g.dup_group AND (m.excl_reason = '' OR d.kind = 'merge')) AS members_sum
  FROM event_group_fact g;

-- ④ 원문을 받았다(000)는 기록은 있는데 zip 바이트 해시(fetch_log · raw_kind='zip' · 같은 접수번호·같은 시각)가 없는 것
CREATE VIEW v_doc_no_zip AS
  SELECT d.rcept_no, d.fetched_at
  FROM filing_doc d
  WHERE d.status = '000'
    AND NOT EXISTS(SELECT 1 FROM fetch_log g WHERE g.what = 'doc' AND g.target = d.rcept_no AND g.fetched_at = d.fetched_at AND g.raw_kind = 'zip');

-- ═════════ 사전의 첫 값(v1.2) — 덧붙이기 전용이라 고치지 못한다. 새 값은 INSERT 로 더한다
-- ⑥ 뺀 이유: 앞 여섯은 12/27 파일럿 DB(pilot_trust.db · pilot_retire.db)에 실제로 들어 있던 값, 뒤 아홉은 파일럿 코드·SCHEMA.md 에 이름이 있던 값(0행)
INSERT INTO excl_reason_dict(reason, kind, note) VALUES
  ('konex',                      'drop',     '공시 때 코넥스(rm 의 넥 · 옆 거래소공시에서 빌린 값 포함) — 파일럿 신탁 15 · 소각 50'),
  ('same_day_dup',               'merge',    '같은 회사·같은 날 둘째 건부터 — 중복이 아니라 별개 결정이다(대표 사건에 합쳐 셈 · 합친 규모는 event_group_fact) — 신탁 17 · 소각 8'),
  ('renewal_suspect',            'drop',     '재계약 의심을 뺀 엄격판(trust_v1_strict)에서만 — 135. 본 수집에서는 빼지 말고 event_flag 로 표시'),
  ('rcps',                       'drop',     '상환(전환)우선주 상환 — 소각 53'),
  ('pref_treasury',              'drop',     '우선주 자기주식만 소각(보통주 칸 빔) — 소각 14'),
  ('other_kind:unknown_common',  'pipeline', '보통주 소각인데 규칙이 종류를 못 가림(근거 문구 없음) — 소각 3 · 눈으로는 보통 소각'),
  ('other_kind:capital_reduction', 'drop',   '감자(자본금 감소) 소각 — 파일럿 0행'),
  ('pre_window_amend',           'drop',     '원공시가 창(2016-01) 앞이라 색인에 없는 정정 — 파일럿 0행 · 시험 K19'),
  ('sub_listed_dup',             'drop',     '지주사가 다시 낸 줄인데 자회사가 상장 — 자회사 본인 공시와 겹침(SCHEMA §4) — 파일럿 0행'),
  ('withdraw_title',             'drop',     '제목에 (철회) — 파일럿 0행'),
  ('mkt_unknown',                'pipeline', '공시 때 시장을 못 채움 — 파일럿 0행'),
  ('amount_unread',              'pipeline', '금액을 못 읽음 — 파일럿 0행'),
  ('not_fetched',                'pipeline', '원문을 아직 안 받음 — 파일럿 0행'),
  ('no_doc',                     'pipeline', '원문이 안 온다(014 등) — 파일럿 0행'),
  ('parse_fail',                 'pipeline', '원문은 있는데 핵심 칸을 못 읽음 — 파일럿 0행');

-- ① 깃발: 파일럿·재검이 센 것들. 잣대(±10일 · 30일 등)는 flag_ver 가 말한다 — 사전등록이 다시 정한다
INSERT INTO event_flag_dict(flag, timing, note) VALUES
  ('renewal_suspect',    'by_event_dt',    '같은 회사·같은 중개업자의 앞 계약이 이 계약 시작일 가까이에서 끝난다 — 사건일 전에 공시된 끝 날짜만 본다(신탁 135)'),
  ('refile_prev_30d',    'by_event_dt',    '같은 회사가 앞 30일 안에 같은 종류를 이미 냈다 — 앞을 본다(소각 파일럿의 refile_30d · 25)'),
  ('same_day_k41',       'by_event_dt',    '같은 회사가 같은 날 낸 K41 8종 주요사항보고서(B) 원공시가 있다 — val_text 에 종류 · 근거 칸에 그 공시(소각 466)'),
  ('doc_says_extension', 'by_event_dt',    '뿌리 원문(목적·기타 참고사항)에 스스로 연장이라고 적었다 — 원문을 읽은 사건만 0/1 을 적는다(신탁 재검 11)'),
  ('amended_same_day',   'by_event_dt',    '사건일 당일에 정정이 붙었다 — 같은 날이라 뒤 정보가 아니다. 어느 값이 먼저인지는 모른다(접수 시각 없음 · 소각 깨끗한 사건 8, 그중 7 은 같은 날 정정만 — 12/28 호환 시험에서 갈림)'),
  ('refiled_next_30d',   'after_event_dt', '사건일 뒤 30일 안에 같은 회사가 같은 종류를 다시 냈다 — 사건일 뒤 정보'),
  ('amended_later',      'after_event_dt', '사건일 뒤(다음 날부터)에 정정·연장·철회가 붙었다 — 사건일 뒤 정보(소각 깨끗한 사건 173 · 12/27 보고의 180 은 같은 날 정정만 붙은 7 을 더한 값)');

-- ═════════ 비평 반영(v1.2 · 2026-12-28) — 뚫어 본 재현 critic_schema_v12_probe.py · 결과 critic_schema_v12.md · 시험 test_schema.py [G-비평]
--   표·칸은 그대로다. 더한 것: 트리거 4 · 보기 5. 고친 것: 보기 v_event_val 한 곳(그 자리에 '비평 C4' 표시).
--   C1·C3·C7 은 거부(트리거), C2·C5·C6·C8 은 살펴볼 보기다 — 보기는 막지 않고 보여 주기만 한다.

-- C1 ① 깃발은 사건을 안 뒤에, 그리고 근거 공시를 본 뒤에 만든 것이어야 한다.
--    (뚫린 길: clock 사건에서, 같은 날이지만 known_at 뒤에 처음 본 공시를 근거로 달고 만든 시각을 known_at 으로 적으면 late=0 으로 조건용 보기에 섰다)
CREATE TRIGGER event_flag_clock BEFORE INSERT ON event_flag
  WHEN NEW.created_at < (SELECT known_at FROM event WHERE event_id = NEW.event_id AND rule_ver = NEW.rule_ver)
    OR (NEW.evid_rcept_no <> '' AND NEW.created_at < (SELECT min(first_seen_at) FROM filing WHERE rcept_no = NEW.evid_rcept_no))
  BEGIN SELECT RAISE(ABORT, 'flag made before the event was known or before its evidence filing was seen: event_flag'); END;

-- C2 ① 조건용 깃발을 사건 × 깃발 × 깃발 규칙 판마다 한 줄로 — 근거가 여러 줄이어도 사건이 불어나지 않는다.
--    (v_event_flag_cond 는 근거 줄마다 한 줄이다: 소각 '같은 날 K41 동반' 은 깨끗한 사건 466건에 490줄[실측 12/28] — 사건에 그대로 붙이면 24줄 더 세진다)
--    state = 한 줄이라도 섰으면 1 · n_evid = 선 줄 수 · late = 한 줄이라도 늦으면 1. flag_ver 는 꼭 지정한다(판이 둘이면 판마다 한 줄).
CREATE VIEW v_event_flag_cond_one AS
  SELECT event_id, rule_ver, flag, flag_ver, max(state) AS state, sum(state) AS n_evid, max(late) AS late
  FROM v_event_flag_cond GROUP BY event_id, rule_ver, flag, flag_ver;

-- C3 ③④ 같은 받기(같은 접수번호 · 같은 시각)를 두 표가 다르게 말하지 못한다 — 한쪽은 받았다(000), 다른 쪽은 못 받았다
CREATE TRIGGER fetch_log_agrees_doc BEFORE INSERT ON fetch_log
  WHEN NEW.what = 'doc'
   AND EXISTS(SELECT 1 FROM filing_doc d WHERE d.rcept_no = NEW.target AND d.fetched_at = NEW.fetched_at
              AND (d.status = '000') <> (NEW.status = '000'))
  BEGIN SELECT RAISE(ABORT, 'fetch_log and filing_doc disagree on whether this fetch succeeded: fetch_log'); END;

CREATE TRIGGER filing_doc_agrees_fetch BEFORE INSERT ON filing_doc
  WHEN EXISTS(SELECT 1 FROM fetch_log g WHERE g.what = 'doc' AND g.target = NEW.rcept_no AND g.fetched_at = NEW.fetched_at
              AND (g.status = '000') <> (NEW.status = '000'))
  BEGIN SELECT RAISE(ABORT, 'fetch_log and filing_doc disagree on whether this fetch succeeded: filing_doc'); END;

-- C5 ② 살펴볼 것: api_self 값을 만든 때에는 이미, 같은 대상의 더 새 응답에서 그 접수번호 줄이 사라져 있었다.
--    옛 응답을 다시 읽은 것이면 괜찮다(그 값은 그 공시 자신의 값). 더 새 응답(정정본 번호 줄)의 값을 뿌리 밑에 넣은 것이면 마지막 정정본 값이다 —
--    어느 응답에서 읽은 값인지 DB 는 모르므로 막지 않고 보여 준다. evid_fetched_at = 그 번호가 있던 마지막 응답 · newer_fetched_at = 그 번호가 빠진 첫 응답.
CREATE VIEW v_api_self_stale AS
  SELECT x.rcept_no, x.parser_ver, a.target, max(a.fetched_at) AS evid_fetched_at, min(g.fetched_at) AS newer_fetched_at
  FROM filing_fact x
  JOIN api_row a ON a.rcept_no = x.rcept_no AND a.fetched_at <= x.created_at
  JOIN fetch_log g ON g.what = 'api' AND g.target = a.target AND g.status = '000'
                  AND g.fetched_at > a.fetched_at AND g.fetched_at <= x.created_at
  WHERE x.src = 'api_self'
    AND NOT EXISTS(SELECT 1 FROM api_row b WHERE b.target = g.target AND b.fetched_at = g.fetched_at AND b.rcept_no = x.rcept_no)
  GROUP BY x.rcept_no, x.parser_ver, a.target;

-- C6 ④ 살펴볼 것: 같은 것을 다시 받았더니 바이트 해시가 달라졌다(번호는 그대로인데 내용이 바뀜 — [첨부정정] 등. 다시 저장한 파일끼리는 저장 방식만 달라도 뜬다)
CREATE VIEW v_fetch_hash_changed AS
  SELECT what, target, raw_kind, count(DISTINCT raw_sha256) AS n_hashes, min(fetched_at) AS first_at, max(fetched_at) AS last_at
  FROM fetch_log WHERE status = '000' AND raw_sha256 <> ''
  GROUP BY what, target, raw_kind HAVING count(DISTINCT raw_sha256) > 1;

--      살펴볼 것: 서로 다른 대상이 같은 해시를 달고 있다(해시를 잘못 붙였거나 같은 파일을 두 번 적은 것)
CREATE VIEW v_fetch_hash_shared AS
  SELECT what, raw_kind, raw_sha256, count(DISTINCT target) AS n_targets, min(target) AS target_a, max(target) AS target_b
  FROM fetch_log WHERE status = '000' AND raw_sha256 <> ''
  GROUP BY what, raw_kind, raw_sha256 HAVING count(DISTINCT target) > 1;

-- C7 ⑤ 묶음(dup_group)은 같은 판 · 같은 종류 · 같은 주체 · 같은 날의 사건만 담는다.
--    (뚫린 길: 이름표가 자유 글자라 다른 회사·다른 날 사건을 '합쳐진 사건'으로 넣어 지우고, 그 규모를 남의 묶음에 더할 수 있었다. 파일럿 두 축에서 어긴 묶음 0[실측])
CREATE TRIGGER event_group_same_key BEFORE INSERT ON event
  WHEN NEW.dup_group <> ''
   AND EXISTS(SELECT 1 FROM event m WHERE m.rule_ver = NEW.rule_ver AND m.dup_group = NEW.dup_group
              AND (m.subject_corp_code <> NEW.subject_corp_code OR m.event_dt <> NEW.event_dt OR m.event_kind <> NEW.event_kind))
  BEGIN SELECT RAISE(ABORT, 'dup_group mixes subject, date or kind: event'); END;

-- C8 ⑤ 살펴볼 것(묶음이 있는 판·종류·주체·날마다): 대표 없는 합침(합쳐진 사건은 있는데 묶음 안 '세는 사건'이 하나가 아니다)
--    · 그날 묶음이 둘 이상 · 묶음 밖(dup_group 빈 값)에 따로 선 깨끗한 사건. v_event_dup_suspect 는 묶음이 빈 사건만 봐서 이 셋을 못 본다.
--    (파일럿 신탁 엄격판에 1건[실측 12/28]: 대표가 재계약 의심으로 빠졌는데 같은 날 둘째 건은 '합쳐진 사건'으로 남아 둘 다 안 세진다)
CREATE VIEW v_event_group_suspect AS
  SELECT e.rule_ver, e.event_kind, e.subject_corp_code, e.event_dt,
         count(*) AS n_events,
         count(DISTINCT CASE WHEN e.dup_group <> '' THEN e.dup_group END) AS n_groups,
         sum(e.excl_reason = '' AND e.dup_group <> '') AS n_counted_in_group,
         sum(e.excl_reason = '' AND e.dup_group = '')  AS n_counted_outside,
         sum(coalesce(d.kind, '') = 'merge')           AS n_merged
  FROM event e LEFT JOIN excl_reason_dict d ON d.reason = e.excl_reason
  GROUP BY e.rule_ver, e.event_kind, e.subject_corp_code, e.event_dt
  HAVING count(DISTINCT CASE WHEN e.dup_group <> '' THEN e.dup_group END) > 0
     AND (   (sum(coalesce(d.kind, '') = 'merge') > 0 AND sum(e.excl_reason = '' AND e.dup_group <> '') <> 1)
          OR count(DISTINCT CASE WHEN e.dup_group <> '' THEN e.dup_group END) > 1
          OR sum(e.excl_reason = '' AND e.dup_group = '') > 0);
