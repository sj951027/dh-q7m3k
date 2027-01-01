-- 정규화 스키마(SQLite) — 시제품. 운영 DB(history.db·ohlcv.db)가 아니라 별도 파일 kr_filings.db 를 전제로 한다.
-- 해석된 행은 고치지 않는다(실패로 남은 행만 다시 받은 결과로 바꾼다 · 짝짓기 칸 chain_*·duplicate_* 는 다시 계산할 때 덮어쓴다). 같은 공시를 새 판 파서로 다시 읽으면 parser_ver 가 다른 행이 생긴다. 원본 행은 지우지 않는다.

-- 목록에서 본 공시 전부(본문을 받지 않은 것도). 호출·실패·밀린 것을 여기서 센다.
CREATE TABLE IF NOT EXISTS filing(
  rcept_no TEXT NOT NULL, parser_ver TEXT NOT NULL,
  rcept_dt TEXT NOT NULL,            -- 목록의 접수일
  available_date TEXT NOT NULL,      -- max(접수일, 접수번호 날짜). 접수 시각이 없으므로 '다음 거래일부터' 쓴다
  corp_code TEXT, stock_code TEXT, corp_cls TEXT, report_nm TEXT NOT NULL,
  kind TEXT NOT NULL,                -- INSIDER·MAJOR_HOLDER·PAID_IN·CB·BW·EB·REPRICE·CONVERSION·WITHDRAWAL_NOTICE …
  correction TEXT NOT NULL,          -- ''·CONTENT·ATTACHMENT·ORDER·TERMS
  subsidiary INTEGER NOT NULL,       -- 1 = 종속·자회사 것(모회사 희석 아님)
  status TEXT NOT NULL CHECK(status IN('PARSED','SKIPPED','FAILED')),
  error TEXT, doc_sha256 TEXT, fetched_at TEXT,
  PRIMARY KEY(rcept_no, parser_ver));

-- Form 4 의 머리(신고인·지위·보유)
CREATE TABLE IF NOT EXISTS insider_report(
  rcept_no TEXT NOT NULL, parser_ver TEXT NOT NULL, form TEXT NOT NULL CHECK(form IN('D002','D001')),
  filing_date TEXT NOT NULL, corp_code TEXT NOT NULL, stock_code TEXT, shares_outstanding INTEGER,
  person_key TEXT NOT NULL,          -- 이름+생년월일(사업자번호)의 지문. 이름은 저장하지 않는다
  reporter_type TEXT, report_kind TEXT, registered_officer TEXT, officer_title TEXT, retired_date TEXT,
  main_shareholder TEXT, issuer_relation TEXT, purpose TEXT, base_date TEXT,
  holding_before INTEGER, holding_after INTEGER, net_delta INTEGER, holding_pct REAL, codes TEXT,
  is_correction INTEGER NOT NULL, orig_first_filed TEXT, chain_id TEXT, chain_status TEXT,
  link_review INTEGER, link_warnings TEXT,   -- 사슬을 이은 뒤의 확인 필요 여부·까닭(해석 때의 needs_review 와 따로)
  parse_status TEXT NOT NULL, warnings TEXT,
  PRIMARY KEY(rcept_no, parser_ver));

-- Form 4 의 거래 줄
CREATE TABLE IF NOT EXISTS insider_tx(
  tx_id TEXT NOT NULL, parser_ver TEXT NOT NULL, rcept_no TEXT NOT NULL, seq INTEGER NOT NULL, form TEXT NOT NULL,
  available_date TEXT NOT NULL, corp_code TEXT NOT NULL, person_key TEXT, reason_label TEXT, econ_class TEXT NOT NULL,
  event_date TEXT, event_date_basis TEXT NOT NULL CHECK(event_date_basis IN('SETTLEMENT','TRADE','EVENT')),
  security TEXT, is_stock INTEGER NOT NULL, qty_before INTEGER, qty_delta INTEGER, qty_after INTEGER,
  unit_price REAL,
  conversion_price REAL,             -- 주식이 아닌 증권의 행사(전환)가액 — 낸 돈이 아니다
  trade_plan_date TEXT, is_open_market_buy INTEGER NOT NULL, needs_review INTEGER NOT NULL,
  duplicate_of TEXT,                 -- 같은 거래가 D002 에도 있으면 그 tx_id
  duplicate_known_from TEXT,         -- 그 D002 를 알게 된 날. 과거 시점 합계에서는 이 날짜 이후에만 뺀다
  duplicate_status TEXT,             -- NULL 아직 안 맞춰 봄 · NONE 짝 없음 · MATCHED · DAILY_SUM · UNRESOLVED · NO_CALENDAR(모름 — 합계 전에 확인)
  flags TEXT, PRIMARY KEY(tx_id, parser_ver));

-- 424B5 에 대응: 발행 결정·정정·철회·가격 조정·전환청구. 한 공시에 회차가 여럿이면 seq 로 나눈다
CREATE TABLE IF NOT EXISTS dilution_event(
  rcept_no TEXT NOT NULL, parser_ver TEXT NOT NULL, seq INTEGER NOT NULL, filing_date TEXT NOT NULL,
  corp_code TEXT, instrument TEXT, action TEXT NOT NULL, series INTEGER, is_new_dilution INTEGER NOT NULL,
  allotment_method TEXT, new_shares INTEGER, new_shares_other INTEGER, shares_before INTEGER,
  dilution_pct REAL, dilution_pct_reported REAL, price REAL, prev_price REAL, floor_price REAL,
  proceeds_total INTEGER, fund_use TEXT, payment_date TEXT, board_date TEXT, listing_date TEXT, effective_date TEXT,
  convertible_before INTEGER, convertible_after INTEGER, potential_share_delta INTEGER, remaining_principal INTEGER,
  reprice_cause TEXT, planned_shares_withdrawn INTEGER, allottee_key TEXT,
  is_correction INTEGER NOT NULL, orig_first_filed TEXT, withdraws_first_filed TEXT, withdraws_count INTEGER, chain_id TEXT, chain_status TEXT,
  link_review INTEGER, link_warnings TEXT,   -- 사슬을 이은 뒤의 확인 필요 여부·까닭(해석 때의 needs_review 와 따로)
  needs_review INTEGER NOT NULL, parse_status TEXT NOT NULL, warnings TEXT,
  PRIMARY KEY(rcept_no, parser_ver, seq));

CREATE INDEX IF NOT EXISTS ix_itx ON insider_tx(corp_code, event_date);
CREATE INDEX IF NOT EXISTS ix_dil ON dilution_event(corp_code, filing_date);
