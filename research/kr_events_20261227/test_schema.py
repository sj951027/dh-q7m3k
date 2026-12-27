# -*- coding: utf-8 -*-
"""schema.sql 시험 — 메모리 sqlite 에 올리고 규칙이 실제로 듣는지 본다.
실행: PYTHONIOENCODING=utf-8 python -X utf8 test_schema.py
DART·시세·운영 DB 를 열지 않는다(파일도 쓰지 않는다)."""
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SQL = open(os.path.join(HERE, "schema.sql"), encoding="utf-8").read()

PASS, FAIL = [], []


def fresh():
    c = sqlite3.connect(":memory:")
    c.executescript(SQL)
    c.execute(
        "INSERT INTO ledger_run VALUES('bf1','2026-12-27T09:00:00Z','2026-12-27T09:40:00Z','backfill','dart_list','I 2025-03',3,3,0,1)"
    )
    c.execute(
        "INSERT INTO ledger_run VALUES('lv1','2026-12-29T11:10:00Z','2026-12-29T11:12:00Z','live','dart_list','today',1,1,0,1)"
    )
    return c


F_COLS = "(rcept_no,corp_code,pblntf_ty,stock_code_seen,corp_name_seen,corp_cls_seen,report_nm_seen,rm_seen,rcept_dt,first_seen_at,seen_mode,run_id)"


def filing(c, rno="20250310800123", corp="00111111", ty="I", title="주식소각결정 ", dt="2025-03-10",
           seen="2026-12-27T09:05:34Z", mode="backfill", run="bf1", verb="INSERT"):
    c.execute(
        f"{verb} INTO filing{F_COLS} VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (rno, corp, ty, "005930", "가나다", "Y", title, "유", dt, seen, mode, run),
    )


def ok(name, cond, note=""):
    (PASS if cond else FAIL).append(name)
    print(("  통과 " if cond else "  실패 ") + name + ((" — " + note) if note else ""))


def must_fail(name, fn, needle):
    try:
        fn()
    except sqlite3.Error as e:
        ok(name, needle in str(e), f"{type(e).__name__}: {e}")
    else:
        ok(name, False, "오류가 나지 않았다")


def must_pass(name, fn):
    try:
        fn()
    except sqlite3.Error as e:
        ok(name, False, f"{type(e).__name__}: {e}")
    else:
        ok(name, True)


print("sqlite", sqlite3.sqlite_version)

# ── A. 원장 UPDATE·DELETE 가 막힌다
print("[A] 덧붙이기 전용")
c = fresh()
filing(c)
must_fail("A1 원장 UPDATE 거부", lambda: c.execute("UPDATE filing SET report_nm_seen='x'"), "append-only: filing UPDATE")
must_fail("A2 원장 DELETE 거부", lambda: c.execute("DELETE FROM filing"), "append-only: filing DELETE")
ok("A3 거부 뒤 행이 그대로", c.execute("SELECT report_nm_seen FROM filing").fetchall() == [("주식소각결정 ",)])
for t in ["ledger_run", "filing_obs", "filing_class", "filing_link", "filing_doc", "fact_field", "filing_fact",
          "filing_text", "lockup_row", "event"]:
    col = c.execute(f"SELECT name FROM pragma_table_info('{t}') LIMIT 1").fetchone()[0]
    n = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name=?", (t,))}
    ok(f"A4 잠금 셋 있음: {t}", {f"{t}_no_update", f"{t}_no_delete", f"{t}_no_dup"} <= n)
c.execute("INSERT INTO ledger_run VALUES('kd1','2026-12-27T09:00:00Z','2026-12-27T09:40:00Z','backfill','kind','2016~2026',1,1,0,1)")
c.execute("INSERT INTO lockup_row(src,row_hash,row_key,short_code,first_seen_at,seen_mode,run_id) VALUES('kind',?,?, '005930','2026-12-27T09:05:34Z','backfill','kd1')", ("a" * 64, "k" * 64))
must_fail("A5 보호예수 UPDATE 거부", lambda: c.execute("UPDATE lockup_row SET qty=1"), "append-only")
must_fail("A6 실행 기록 DELETE 거부", lambda: c.execute("DELETE FROM ledger_run"), "append-only")
c.execute("INSERT INTO fetch_queue(rcept_no,queued_at) VALUES('20250310800123','2026-12-27T09:06:00Z')")
must_pass("A7 대기열만은 고쳐 쓸 수 있다", lambda: c.execute("UPDATE fetch_queue SET state='done', tries=1"))

# ── B. 같은 접수번호×회사 중복 INSERT 가 오류로 드러난다
print("[B] 중복")
c = fresh()
filing(c)
must_fail("B1 같은 접수번호×회사 다시 넣기 = 오류", lambda: filing(c, title="다른 제목"), "duplicate key: filing")
must_fail("B2 INSERT OR IGNORE 로도 조용히 못 버린다", lambda: filing(c, title="다른 제목", verb="INSERT OR IGNORE"), "duplicate key: filing")
must_fail("B3 INSERT OR REPLACE 로도 못 덮는다", lambda: filing(c, title="다른 제목", seen="2026-12-27T09:06:00Z", verb="INSERT OR REPLACE"), "duplicate key: filing")
ok("B4 처음 본 값이 남아 있다", c.execute("SELECT report_nm_seen, first_seen_at FROM filing").fetchall() == [("주식소각결정 ", "2026-12-27T09:05:34Z")])
must_pass("B5 같은 회사·같은 날 다른 접수번호는 따로 들어간다", lambda: filing(c, rno="20250310800124"))

# ── C. 날짜·시각 형식
print("[C] 형식")
c = fresh()
must_fail("C1 접수일 YYYYMMDD 거부", lambda: filing(c, dt="20250310"), "bad format: filing")
must_fail("C2 없는 날짜(2월 31일) 거부", lambda: filing(c, dt="2025-02-31"), "bad format: filing")
must_fail("C3 시각에 Z 없음 거부", lambda: filing(c, seen="2026-12-27T09:05:34"), "bad format: filing")
must_fail("C4 시각이 KST 꼴(+09:00) 거부", lambda: filing(c, seen="2026-12-27T18:05:34+09:00"), ": filing")
must_fail("C5 시각 자리에 날짜만 거부(실행 시계 대조에서 먼저 걸림)", lambda: filing(c, seen="2026-12-27"), ": filing")
must_fail("C5b 없는 날의 시각(2월 31일 09시) 거부", lambda: filing(c, rno="20260227800001", dt="2026-02-27", seen="2027-02-31T09:05:34Z"), ": filing")
must_fail("C6 접수번호 13자리 거부", lambda: filing(c, rno="2025031080012"), "bad format: filing")
must_fail("C7 접수일보다 먼저 봤다(시계 거꾸로) 거부", lambda: filing(c, dt="2026-12-29"), "bad format: filing")
must_fail("C8 형식 위반은 INSERT OR IGNORE 로도 오류", lambda: filing(c, dt="20250310", verb="INSERT OR IGNORE"), "bad format: filing")
c.execute("INSERT INTO ledger_run VALUES('lv0','2026-12-27T23:00:00Z','2026-12-27T23:01:00Z','live','dart_list','t',1,1,0,1)")
must_pass("C9 KST 12/28 08:00 에 본 12/28 접수분은 통과(UTC 날짜는 12/27)",
          lambda: filing(c, rno="20261228800001", dt="2026-12-28", seen="2026-12-27T23:00:30Z", mode="live", run="lv0"))
must_pass("C10 접수번호 날짜 ≠ 접수일도 받는다(색인 실측 7,839건)",
          lambda: filing(c, rno="20160106000442", ty="B", dt="2016-01-07"))
must_fail("C11 실행 기록: 고른 수 ≠ 새 것 + 있던 것 거부",
          lambda: c.execute("INSERT INTO ledger_run VALUES('x','2026-12-27T09:00:00Z','2026-12-27T09:01:00Z','backfill','dart_list','s',5,3,1,1)"), "CHECK")
must_fail("C12 되감기 실행에 live 행을 섞지 못한다", lambda: filing(c, rno="20250311800001", dt="2025-03-11", mode="live"), "no matching run")
must_fail("C13 없는 run_id 거부", lambda: filing(c, rno="20250311800002", dt="2025-03-11", run="none"), "no matching run")

# ── D. 정정 공시가 원공시를 가리킨다
print("[D] 정정·연결")
c = fresh()
filing(c, rno="20250310800123", dt="2025-03-10")                                   # 원공시
filing(c, rno="20250426800777", dt="2025-04-26", title="[기재정정]주식소각결정")    # 정정
must_pass("D1 정정도 자기 접수번호로 원장에 따로 들어간다", lambda: None)
T = "2026-12-27T10:00:00Z"
must_pass("D2 정정 → 원공시 연결(후보 1건)", lambda: c.execute(
    "INSERT INTO filing_link VALUES('20250426800777','amends','20250310800123','first_submit_dt',1,'L1',?)", (T,)))
r = c.execute("""SELECT o.rcept_no, o.report_nm_seen FROM filing_link l JOIN filing o ON o.rcept_no=l.to_rcept_no
                 WHERE l.from_rcept_no='20250426800777' AND l.link_kind='amends'""").fetchall()
ok("D3 연결을 따라가면 원공시가 나온다", r == [("20250310800123", "주식소각결정 ")])
must_fail("D4 원공시가 정정을 가리키는 거꾸로 연결 거부", lambda: c.execute(
    "INSERT INTO filing_link VALUES('20250310800123','amends','20250426800777','x',1,'L1',?)", (T,)), "link points forward")
must_fail("D5 원장에 없는 공시를 가리키면 거부", lambda: c.execute(
    "INSERT INTO filing_link VALUES('20250426800777','amends','20140101800001','x',1,'L2',?)", (T,)), "no parent filing")
must_pass("D6 못 찾음(창 밖 원공시)은 빈 값 + 후보 0", lambda: c.execute(
    "INSERT INTO filing_link VALUES('20250426800777','amends','','first_submit_dt',0,'L2',?)", (T,)))
must_fail("D7 후보가 둘인데 하나로 억지 연결 거부", lambda: c.execute(
    "INSERT INTO filing_link VALUES('20250426800777','amends','20250310800123','x',2,'L3',?)", (T,)), "CHECK")
must_fail("D8 자기 자신 가리키기 거부", lambda: c.execute(
    "INSERT INTO filing_link VALUES('20250426800777','amends','20250426800777','x',1,'L3',?)", (T,)), "CHECK")
c.execute("INSERT INTO fact_field VALUES('retire','retire_shares','주','소각할 주식 수(보통주)')")
c.execute("INSERT INTO filing_fact VALUES('20250310800123','p1','doc',0,'retire','retire_shares',1000000,NULL,'',?)", (T,))
c.execute("INSERT INTO filing_fact VALUES('20250426800777','p1','doc',0,'retire','retire_shares',900000,NULL,'',?)", (T,))
ok("D9 정정 뒤 값은 정정본 밑에만 — 원공시 값이 그대로",
   c.execute("SELECT val_num FROM filing_fact WHERE rcept_no='20250310800123'").fetchone() == (1000000.0,))
must_fail("D10 사전에 없는 칸 이름(오타) 거부", lambda: c.execute(
    "INSERT INTO filing_fact VALUES('20250310800123','p1','doc',0,'retire','retire_share',1,NULL,'',?)", (T,)), "unknown field")
must_pass("D11 파서를 고치면 새 판 행으로 덧붙는다", lambda: c.execute(
    "INSERT INTO filing_fact VALUES('20250310800123','p2','doc',0,'retire','retire_shares',1000001,NULL,'',?)", ("2026-12-28T01:00:00Z",)))
ok("D12 옛 판·새 판이 같이 남는다", c.execute("SELECT count(*) FROM filing_fact WHERE rcept_no='20250310800123'").fetchone() == (2,))

# ── E. 한 접수번호 = 한 회사(색인 909,317행에서 두 회사 0건 — 실측). 두 번째 회사는 오류로 드러난다
print("[E] 두 회사")
c = fresh()
filing(c, corp="00111111")
must_fail("E1 같은 접수번호 · 다른 회사 = 오류(딸린 표가 접수번호만으로 붙어 숫자가 두 배가 된다)",
          lambda: filing(c, corp="00222222"), "second corp for one rcept_no")
ok("E2 행 1 · 접수번호 1", c.execute("SELECT count(*), count(DISTINCT rcept_no) FROM filing").fetchone() == (1, 1))
must_fail("E3 OR IGNORE 로도 두 번째 회사를 조용히 못 넣는다", lambda: filing(c, corp="00222222", verb="INSERT OR IGNORE"), "second corp for one rcept_no")
filing(c, rno="20250310800999", corp="00333333", title="신규시설투자등(자회사의주요경영사항)")
must_pass("E4 지주사 줄 ↔ 자회사 본인 공시(접수번호가 다름)를 sub_mirror 로 잇는다", lambda: c.execute(
    "INSERT INTO filing_link VALUES('20250310800999','sub_mirror','20250310800123','same_day_title',1,'L1','2026-12-27T10:00:00Z')"))

# ── F. 분류는 규칙 버전이 달라지면 새 행
print("[F] 분류")
c = fresh()
filing(c)
CL = "INSERT INTO filing_class(rcept_no,corp_code,rule_ver,title_norm,axis,event_kind,prefix_kind,is_sub_filing,is_voluntary,is_withdraw,mkt_then,mkt_src,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)"
c.execute(CL, ("20250310800123", "00111111", "r1", "주식소각결정", "retire", "retire", "orig", 0, 0, 0, "Y", "rcept_no", "2026-12-27T10:00:00Z"))
must_pass("F1 규칙 r2 는 새 행으로 덧붙는다", lambda: c.execute(
    CL, ("20250310800123", "00111111", "r2", "주식소각결정", "retire", "retire_rcps", "orig", 0, 0, 0, "Y", "rcept_no", "2026-12-28T10:00:00Z")))
ok("F2 r1·r2 둘 다 남는다", c.execute("SELECT group_concat(rule_ver) FROM (SELECT rule_ver FROM filing_class ORDER BY rule_ver)").fetchone() == ("r1,r2",))
must_fail("F3 같은 규칙 판을 다시 넣으면 오류", lambda: c.execute(
    CL, ("20250310800123", "00111111", "r1", "x", "retire", "none", "orig", 0, 0, 0, "", "", "2026-12-29T10:00:00Z")), "duplicate key: filing_class")
must_fail("F4 분류 고쳐 쓰기 거부", lambda: c.execute("UPDATE filing_class SET event_kind='none' WHERE rule_ver='r1'"), "append-only")
ok("F5 최신 판 보기는 r2", c.execute("SELECT rule_ver, event_kind FROM v_class_latest").fetchall() == [("r2", "retire_rcps")])
must_fail("F6 원장에 없는 공시의 분류 거부", lambda: c.execute(
    CL, ("20250310800123", "00999999", "r1", "x", "retire", "retire", "orig", 0, 0, 0, "", "", "2026-12-27T10:00:00Z")), "no parent filing")
must_fail("F7 모르는 머리표 거부", lambda: c.execute(
    CL, ("20250310800123", "00111111", "r3", "x", "retire", "retire", "정정", 0, 0, 0, "", "", "2026-12-27T10:00:00Z")), "CHECK")
ok("F8 원장에는 분류·숫자 칸이 없다", not ({r[1] for r in c.execute("PRAGMA table_info(filing)")} & {"axis", "event_kind", "prefix_kind", "amount", "title_norm"}))

# ── G. 딸린 본문 표에 한 공시 여러 조각
print("[G] 본문 조각")
c = fresh()
filing(c)
TX = "INSERT INTO filing_text(rcept_no,kind,maker_ver,seq,part,body,created_at) VALUES(?,?,?,?,?,?,?)"
for i, b in enumerate(["조각 0", "조각 1", "조각 2"]):
    c.execute(TX, ("20250310800123", "snippet", "p1", i, "주요 내용", b, "2026-12-27T10:00:00Z"))
c.execute(TX, ("20250310800123", "llm_value", "m1/prompt3", 0, "주요 내용", "수치 목표 있음", "2026-12-27T11:00:00Z"))
ok("G1 한 공시에 조각 3 + LLM 값 1", c.execute("SELECT count(*) FROM filing_text WHERE rcept_no='20250310800123'").fetchone() == (4,))
must_fail("G2 같은 조각 번호 다시 넣기 = 오류", lambda: c.execute(TX, ("20250310800123", "snippet", "p1", 1, "", "덮기", "2026-12-27T12:00:00Z")), "duplicate key: filing_text")
must_pass("G3 모델 판이 바뀌면 새 행", lambda: c.execute(TX, ("20250310800123", "llm_value", "m2/prompt3", 0, "주요 내용", "수치 목표 없음", "2026-12-28T11:00:00Z")))
must_fail("G4 본문 조각 수정 거부", lambda: c.execute("UPDATE filing_text SET body='x'"), "append-only")
must_fail("G5 원장에 없는 공시의 본문 거부", lambda: c.execute(TX, ("20990101800001", "snippet", "p1", 0, "", "x", "2026-12-27T10:00:00Z")), "no parent filing")
ok("G6 원장 행 수는 그대로 1(본문이 원장을 불리지 않는다)", c.execute("SELECT count(*) FROM filing").fetchone() == (1,))

# ── H. 진입 기준(되감기분 = 접수일 다음 거래일 가정 / 실시간분 = 우리 시계)
print("[H] 사건·진입 기준")
c = fresh()
filing(c)                                                                                   # 되감기
filing(c, rno="20261229800005", dt="2026-12-29", seen="2026-12-29T11:10:30Z", mode="live", run="lv1")  # 실시간
EV = "INSERT INTO event(event_id,rule_ver,event_kind,root_rcept_no,root_corp_code,subject_corp_code,event_dt,known_at,entry_basis,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)"
must_pass("H1 되감기분 사건 = assumed_next_day", lambda: c.execute(
    EV, ("20250310800123:00111111#0", "e1", "retire", "20250310800123", "00111111", "00111111", "2025-03-10", "2026-12-27T10:00:00Z", "assumed_next_day", "2026-12-27T10:00:00Z")))
must_fail("H2 되감기분에 clock(우리 시계) 기준을 붙이면 거부", lambda: c.execute(
    EV, ("20250310800123:00111111#0", "e2", "retire", "20250310800123", "00111111", "00111111", "2025-03-10", "2026-12-27T10:00:00Z", "clock", "2026-12-27T10:00:00Z")), "entry_basis")
must_pass("H3 실시간분 사건 = clock", lambda: c.execute(
    EV, ("20261229800005:00111111#0", "e1", "retire", "20261229800005", "00111111", "00111111", "2026-12-29", "2026-12-29T11:10:30Z", "clock", "2026-12-29T11:11:00Z")))
must_fail("H4 실시간분에 가정 기준을 붙이면 거부", lambda: c.execute(
    EV, ("20261229800005:00111111#0", "e2", "retire", "20261229800005", "00111111", "00111111", "2026-12-29", "2026-12-29T11:10:30Z", "assumed_next_day", "2026-12-29T11:11:00Z")), "entry_basis")
must_fail("H5 known_at 이 처음 본 시각보다 이르면 거부", lambda: c.execute(
    EV, ("20261229800005:00111111#0", "e3", "retire", "20261229800005", "00111111", "00111111", "2026-12-29", "2026-12-29T09:00:00Z", "clock", "2026-12-29T11:11:00Z")), "entry_basis")
must_fail("H6 사건일 ≠ 뿌리 접수일 거부(결의일·계약일을 사건일로 못 쓴다)", lambda: c.execute(
    EV, ("20250310800123:00111111#0", "e4", "retire", "20250310800123", "00111111", "00111111", "2025-03-07", "2026-12-27T10:00:00Z", "assumed_next_day", "2026-12-27T10:00:00Z")), "event_dt")
must_pass("H7 사건 규칙 판이 바뀌면 새 행", lambda: c.execute(
    EV, ("20250310800123:00111111#0", "e5", "retire", "20250310800123", "00111111", "00111111", "2025-03-10", "2026-12-28T10:00:00Z", "assumed_next_day", "2026-12-28T10:00:00Z")))
must_fail("H8 사건 삭제 거부", lambda: c.execute("DELETE FROM event"), "append-only")

# ── K. 비평 반영(v1.1) — 재현 스크립트 critic_schema_probe.py 의 X 번호
print("[K] 비평 반영")
c = fresh()
T = "2026-12-27T10:00:00Z"
must_fail("K1 옛 공시(2019)를 'live' 로 못 넣는다(X1)", lambda: filing(
    c, rno="20190310800001", dt="2019-03-10", seen="2026-12-29T11:10:30Z", mode="live", run="lv1"), "bad format: filing")
must_pass("K2 같은 것을 'lagged' 로는 받는다", lambda: filing(
    c, rno="20190310800001", dt="2019-03-10", seen="2026-12-29T11:10:30Z", mode="lagged", run="lv1"))
must_fail("K3 실행이 끝난 뒤의 시각은 거부(X2)", lambda: filing(c, rno="20250311800001", dt="2025-03-11", seen="2026-12-29T00:00:00Z"), "no matching run")
filing(c)
must_fail("K4 event_id 가 뿌리와 안 맞으면 거부(X3)", lambda: c.execute(
    EV, ("zzz", "e1", "retire", "20250310800123", "00111111", "00111111", "2025-03-10", T, "assumed_next_day", T)), "CHECK")
c.execute(CL, ("20250310800123", "00111111", "r1", "주식소각결정", "retire", "retire", "orig", 0, 0, 0, "Y", "rcept_no", T))
c.execute(CL, ("20250310800123", "00111111", "r2", "주식소각결정", "retire", "retire", "orig", 0, 0, 0, "Y", "rcept_no", T))
ok("K5 두 판이 같은 시각이어도 최신 보기는 한 행(X4)", c.execute("SELECT count(*), max(rule_ver) FROM v_orig_candidates").fetchone() == (1, "r2"))
filing(c, rno="20250311800001", dt="2025-03-11")
filing(c, rno="20250426800777", dt="2025-04-26", title="[기재정정]주식소각결정")
c.execute("INSERT INTO filing_link VALUES('20250426800777','amends','20250310800123','x',1,'L1',?)", (T,))
must_fail("K6 한 정정이 같은 판에서 원공시 둘을 못 가리킨다(X5)", lambda: c.execute(
    "INSERT INTO filing_link VALUES('20250426800777','amends','20250311800001','x',1,'L1',?)", (T,)), "second target")
must_fail("K7 '확정'과 '못 찾음'을 같은 판에 같이 못 넣는다(X5b)", lambda: c.execute(
    "INSERT INTO filing_link VALUES('20250426800777','amends','','x',0,'L1',?)", (T,)), "second target")
must_pass("K8 규칙 판이 바뀌면 다시 이을 수 있다", lambda: c.execute(
    "INSERT INTO filing_link VALUES('20250426800777','amends','20250311800001','x',1,'L2',?)", (T,)))
must_fail("K9 same_event 는 큰 번호 → 작은 번호만(X5c)", lambda: c.execute(
    "INSERT INTO filing_link VALUES('20250310800123','same_event','20250311800001','x',1,'L1',?)", (T,)), "link points forward")
must_pass("K10 same_event 바른 방향", lambda: c.execute(
    "INSERT INTO filing_link VALUES('20250311800001','same_event','20250310800123','x',1,'L1',?)", (T,)))
must_fail("K11 예고(pre_notice)가 뒤의 공시를 가리키면 거부(X5d)", lambda: c.execute(
    "INSERT INTO filing_link VALUES('20250310800123','pre_notice','20250426800777','x',1,'L1',?)", (T,)), "link points forward")
must_fail("K12 보호예수 줄: 없는 run 거부(X7)", lambda: c.execute(
    "INSERT INTO lockup_row(src,row_hash,row_key,short_code,first_seen_at,seen_mode,run_id) VALUES('kind',?,?,'005930','2026-12-27T09:05:34Z','backfill','none')", ("a" * 64, "k" * 64)), "no matching run")
must_fail("K13 보호예수 줄: DART 실행에 못 붙는다", lambda: c.execute(
    "INSERT INTO lockup_row(src,row_hash,row_key,short_code,first_seen_at,seen_mode,run_id) VALUES('kind',?,?,'005930','2026-12-27T09:05:34Z','backfill','bf1')", ("a" * 64, "k" * 64)), "no matching run")
c.execute("INSERT INTO ledger_run VALUES('sb1','2026-12-27T09:00:00Z','2026-12-27T09:40:00Z','backfill','seibro','2016',2,2,0,1)")
LK = "INSERT INTO lockup_row(src,row_hash,row_key,short_code,name_seen,first_seen_at,seen_mode,run_id) VALUES('seibro_return',?,?,'005930',?,'2026-12-27T09:05:34Z','backfill','sb1')"
c.execute(LK, ("a" * 64, "k" * 64, "옛이름"))
c.execute(LK, ("b" * 64, "k" * 64, "새이름"))
ok("K14 '지금' 값만 바뀐 같은 줄은 row_key 로 한 줄로 센다(X7b)",
   c.execute("SELECT count(*), count(DISTINCT row_key) FROM lockup_row").fetchone() == (2, 1))
must_fail("K15 다시 본 기록(filing_obs): 없는 run 거부(X7c)", lambda: c.execute(
    "INSERT INTO filing_obs VALUES('20250310800123','00111111','rm','유','유정',?,'none')", (T,)), "no matching run")
must_fail("K16 원문: 받았다(000)면서 해시가 비면 거부(X10)", lambda: c.execute(
    "INSERT INTO filing_doc VALUES('20250310800123',?,'000','',0)", (T,)), "CHECK")
must_pass("K17 원문: 못 받음(014)은 빈 해시", lambda: c.execute("INSERT INTO filing_doc VALUES('20250426800777',?,'014','',0)", (T,)))
must_fail("K18 정정본을 뿌리로 한 사건은 뺀 이유 없이는 거부(X11 — 연결로 앎)", lambda: c.execute(
    EV, ("20250426800777:00111111#0", "e1", "retire", "20250426800777", "00111111", "00111111", "2025-04-26", T, "assumed_next_day", T)), "root is an amendment")
EVX = EV.replace("entry_basis,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)", "entry_basis,created_at,excl_reason) VALUES(?,?,?,?,?,?,?,?,?,?,?)")
must_pass("K19 뺀 이유를 적으면 들어간다(창 밖 원공시의 정정)", lambda: c.execute(
    EVX, ("20250426800777:00111111#0", "e1", "retire", "20250426800777", "00111111", "00111111", "2025-04-26", T, "assumed_next_day", T, "pre_window_amend")))
filing(c, rno="20250501800001", dt="2025-05-01", title="[기재정정]주식소각결정")
c.execute(CL, ("20250501800001", "00111111", "r1", "주식소각결정", "retire", "retire", "기재정정", 0, 0, 0, "Y", "rcept_no", T))
must_fail("K20 연결이 없어도 분류가 정정이면 거부", lambda: c.execute(
    EV, ("20250501800001:00111111#0", "e1", "retire", "20250501800001", "00111111", "00111111", "2025-05-01", T, "assumed_next_day", T)), "root is an amendment")
c.execute("INSERT INTO fact_field VALUES('retire','retire_shares','주','')")
c.execute("INSERT INTO filing_fact VALUES('20250310800123','p1','doc',0,'retire','retire_shares',1000000,NULL,'',?)", (T,))
c.execute("INSERT INTO filing_fact VALUES('20250310800123','p1','api_latest',0,'retire','retire_shares',900000,NULL,'',?)", (T,))
c.execute("INSERT INTO filing_fact VALUES('20250426800777','p1','doc',0,'retire','retire_shares',900000,NULL,'',?)", (T,))
c.execute(EV, ("20250310800123:00111111#0", "e1", "retire", "20250310800123", "00111111", "00111111", "2025-03-10", T, "assumed_next_day", T))
ok("K21 사건용 숫자 보기에는 원공시 원문 값만(api_latest·정정본 값 없음 — X13)",
   c.execute("SELECT val_num FROM v_event_fact WHERE event_id='20250310800123:00111111#0'").fetchall() == [(1000000.0,)])
filing(c, rno="20261229800005", dt="2026-12-29", seen="2026-12-29T11:10:30Z", mode="live", run="lv1")
c.execute("INSERT INTO filing_fact VALUES('20261229800005','p1','doc',0,'retire','retire_shares',5,NULL,'',?)", ("2026-12-30T05:00:00Z",))
c.execute(EV, ("20261229800005:00111111#0", "e1", "retire", "20261229800005", "00111111", "00111111", "2026-12-29", "2026-12-29T11:10:30Z", "clock", "2026-12-30T06:00:00Z"))
ok("K22 clock 사건: known_at 뒤에 만든 숫자는 late=1 로 표시(X14)",
   c.execute("SELECT late FROM v_event_fact WHERE event_id='20261229800005:00111111#0'").fetchall() == [(1,)])
ok("K23 실행 기록 대조 보기: 말한 새 행 3 ≠ 실제(X12)",
   c.execute("SELECT n_new <> n_rows FROM v_run_check WHERE run_id='bf1'").fetchone() == (1,))
c.execute(EV, ("20250311800001:00111111#0", "e1", "retire", "20250311800001", "00111111", "00111111", "2025-03-11", T, "assumed_next_day", T))
c.execute(EV, ("20250311800001:00111111#1", "e1", "retire", "20250311800001", "00111111", "00111111", "2025-03-11", T, "assumed_next_day", T))
ok("K24 같은 주체·종류·날 사건 둘(묶음 없음)은 의심 보기에 뜬다",
   c.execute("SELECT n FROM v_event_dup_suspect WHERE event_dt='2025-03-11'").fetchall() == [(2,)])
must_fail("K25 종목코드를 적으면 출처도 적어야 한다", lambda: c.execute(
    EV.replace("subject_corp_code,", "subject_corp_code,subject_stock_code,").replace("VALUES(?,", "VALUES(?,?,"),
    ("20250311800001:00111111#2", "e1", "retire", "20250311800001", "00111111", "00111111", "005930", "2025-03-11", T, "assumed_next_day", T)), "CHECK")
ok("K26 분류에 머리표 원문 칸이 있다(둘 이상 붙는 30건)", "prefix_raw" in {r[1] for r in c.execute("PRAGMA table_info(filing_class)")})

print()
print(f"결과: 통과 {len(PASS)} / 전체 {len(PASS) + len(FAIL)}" + ("" if not FAIL else "  실패: " + ", ".join(FAIL)))
sys.exit(1 if FAIL else 0)
