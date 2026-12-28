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

# ══ G-빈칸. 빈칸 여섯 보완(v1.2 · 2026-12-28 — RESULT.md §2 의 ①~⑥)
# 위의 [G] 본문 조각(G1~G6)과 이름이 겹치지 않게 번호에 빈칸 번호를 넣는다(G①1 …). 빈칸마다 '되는 것'과 '막혀야 하는 것'.
print("[G-빈칸] 빈칸 여섯 보완(v1.2)")
R, A_, P_, B_ = "20250310800123", "20250426800777", "20250220800001", "20250310000555"   # 원공시 · 뒤의 정정 · 앞 공시 · 같은 날 B 공시
E1 = R + ":00111111#0"
EVD = EV.replace("entry_basis,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)", "entry_basis,created_at,dup_group,excl_reason) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)")
FLG = "INSERT INTO event_flag(event_id,rule_ver,flag,flag_ver,seq,state,evid_rcept_no,val_num,val_text,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)"
FL = "INSERT INTO fetch_log(what,target,fetched_at,status,raw_sha256,raw_bytes,raw_kind,run_id) VALUES(?,?,?,?,?,?,?,?)"
FF = "INSERT INTO filing_fact VALUES(?,?,?,?,?,?,?,?,?,?)"          # v1.1 과 같은 열 칸 — 자리 맞춘 INSERT 가 그대로 듣는다
GF = "INSERT INTO event_group_fact(rule_ver,dup_group,calc_ver,axis,field,how,val_num,n_members,created_at) VALUES(?,?,?,?,?,?,?,?,?)"
H = "ab" * 32
API1 = "tsstkAqTrctrCnsDecsn:00111111"


def ev_row(rno, rule="e1", dt="2025-03-10", at=T, basis="assumed_next_day"):
    return (rno + ":00111111#0", rule, "retire", rno, "00111111", "00111111", dt, at, basis, at)


# ── 새 표 여섯도 덧붙이기 전용
c = fresh()
for t in ["excl_reason_dict", "event_flag_dict", "event_flag", "event_group_fact", "fetch_log", "api_row"]:
    n = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name=?", (t,))}
    ok(f"G0 잠금 셋 있음(새 표): {t}", {f"{t}_no_update", f"{t}_no_delete", f"{t}_no_dup"} <= n)
ok("G0b 있던 표의 칸 수는 v1.1 그대로(자리 맞춘 INSERT 가 듣는다)",
   {t: len(c.execute(f"PRAGMA table_info({t})").fetchall()) for t in ("ledger_run", "filing", "filing_class", "filing_link", "filing_doc", "fact_field", "filing_fact", "event")}
   == {"ledger_run": 10, "filing": 12, "filing_class": 15, "filing_link": 7, "filing_doc": 5, "fact_field": 4, "filing_fact": 10, "event": 14})

# ── ⑥ 뺀 이유 사전
print("  ⑥ 뺀 이유 사전")
c = fresh()
filing(c)
filing(c, rno="20250311800001", dt="2025-03-11")
must_pass("G⑥1 사전에 있는 뺀 이유(konex)는 들어간다", lambda: c.execute(EVX, ev_row(R) + ("konex",)))
must_fail("G⑥2 사전에 없는 값(오타 konnex) 거부", lambda: c.execute(EVX, ev_row(R, "e2") + ("konnex",)), "unknown excl_reason")
must_fail("G⑥3 빈칸만 든 값도 거부", lambda: c.execute(EVX, ev_row(R, "e2") + ("  ",)), "unknown excl_reason")
must_fail("G⑥4 OR IGNORE 로도 사전에 없는 값을 조용히 못 버린다", lambda: c.execute(
    EVX.replace("INSERT", "INSERT OR IGNORE"), ev_row(R, "e2") + ("typo",)), "unknown excl_reason")
must_pass("G⑥5 뺀 이유가 없는 사건(빈 값)은 그대로 들어간다", lambda: c.execute(EV, ev_row("20250311800001", dt="2025-03-11")))
c.execute("INSERT INTO excl_reason_dict VALUES('spac_merger','drop','스팩 합병 상대')")
must_pass("G⑥6 새 값을 사전에 먼저 넣으면 그 뒤에는 들어간다", lambda: c.execute(EVX, ev_row(R, "e3") + ("spac_merger",)))
must_fail("G⑥7 사전 고쳐 쓰기 거부", lambda: c.execute("UPDATE excl_reason_dict SET kind='drop' WHERE reason='same_day_dup'"), "append-only: excl_reason_dict UPDATE")
must_fail("G⑥8 사전에서 지우기 거부", lambda: c.execute("DELETE FROM excl_reason_dict WHERE reason='konex'"), "append-only: excl_reason_dict DELETE")
must_fail("G⑥9 같은 이름 다시 등록 = 오류", lambda: c.execute("INSERT INTO excl_reason_dict VALUES('konex','drop','x')"), "duplicate key: excl_reason_dict")
must_fail("G⑥10 사전의 이름 꼴(대문자·빈칸) 거부", lambda: c.execute("INSERT INTO excl_reason_dict VALUES('Bad Reason','drop','x')"), "CHECK")
must_fail("G⑥11 사전의 종류는 drop/merge/pipeline 뿐", lambda: c.execute("INSERT INTO excl_reason_dict VALUES('later_withdrawn','later','x')"), "CHECK")
must_fail("G⑥12 뒤에야 아는 일(after_event_dt 깃발 이름)은 뺀 이유로 등록 못 한다",
          lambda: c.execute("INSERT INTO excl_reason_dict VALUES('amended_later','drop','x')"), "after_event_dt flag cannot be an excl_reason")
must_fail("G⑥13 합쳐진 사건(same_day_dup)은 묶음(dup_group)이 있어야 한다", lambda: c.execute(EVX, ev_row(R, "e4") + ("same_day_dup",)), "merged event needs a dup_group")
ok("G⑥14 파일럿이 실제로 쓴 여섯 값이 사전의 첫 값에 있다",
   {"konex", "same_day_dup", "renewal_suspect", "rcps", "pref_treasury", "other_kind:unknown_common"}
   <= {r[0] for r in c.execute("SELECT reason FROM excl_reason_dict")})

# ── ① 사건 깃발
print("  ① 사건 깃발")
c = fresh()
filing(c)                                                                      # 뿌리(2025-03-10)
filing(c, rno=P_, dt="2025-02-20")                                             # 앞 공시
filing(c, rno=A_, dt="2025-04-26", title="[기재정정]주식소각결정")              # 뒤의 정정
filing(c, rno=B_, ty="B", title="주요사항보고서(자기주식취득결정)")             # 같은 날 동반
c.execute(EV, ev_row(R))
must_pass("G①1 재계약 의심 깃발(섰다 · 근거 = 앞 공시)", lambda: c.execute(FLG, (E1, "e1", "renewal_suspect", "f1", 0, 1, P_, None, None, T)))
must_fail("G①2 사전에 없는 깃발(오타) 거부", lambda: c.execute(FLG, (E1, "e1", "renewl_suspect", "f1", 0, 1, "", None, None, T)), "unknown flag")
must_fail("G①3 없는 사건의 깃발 거부", lambda: c.execute(FLG, (R + ":00111111#9", "e1", "renewal_suspect", "f1", 0, 1, "", None, None, T)), "no parent event")
must_pass("G①4 '봤는데 아니다'(state 0)도 한 줄로 남긴다 — 행 없음(안 봤다)과 갈린다", lambda: c.execute(FLG, (E1, "e1", "refile_prev_30d", "f1", 0, 0, "", None, None, T)))
must_pass("G①5 같은 날 공시는 by_event_dt 깃발의 근거가 된다(같은 날 동반)", lambda: c.execute(FLG, (E1, "e1", "same_day_k41", "f1", 1, 1, B_, None, "자기주식취득결정", T)))
must_fail("G①6 같은 깃발을 '섰다'와 '아니다'로 같이 못 넣는다", lambda: c.execute(FLG, (E1, "e1", "same_day_k41", "f1", 0, 0, "", None, None, T)), "flag already recorded the other way")
must_fail("G①7 by_event_dt 깃발이 사건일 뒤 공시를 근거로 들면 거부", lambda: c.execute(FLG, (E1, "e1", "renewal_suspect", "f1", 1, 1, A_, None, None, T)), "by_event_dt flag cites a filing after the event date")
must_pass("G①8 after_event_dt 깃발(뒤에 정정)은 뒤 공시를 근거로 들어간다", lambda: c.execute(FLG, (E1, "e1", "amended_later", "f1", 0, 1, A_, None, None, T)))
must_fail("G①9 after_event_dt 깃발이 앞 공시를 근거로 들면 거부", lambda: c.execute(FLG, (E1, "e1", "refiled_next_30d", "f1", 0, 1, P_, None, None, T)), "after_event_dt flag cites a filing not after the event date")
must_fail("G①10 같은 날 공시도 '뒤'가 아니다 — after_event_dt 근거로 거부", lambda: c.execute(FLG, (E1, "e1", "refiled_next_30d", "f1", 0, 1, B_, None, None, T)), "after_event_dt flag cites a filing not after the event date")
filing(c, rno="20250310800777", title="[기재정정]주식소각결정")                 # 사건일 당일의 정정
must_pass("G①10b 같은 날 정정은 by_event_dt 깃발(amended_same_day)로 담는다", lambda: c.execute(FLG, (E1, "e1", "amended_same_day", "f1", 0, 1, "20250310800777", None, None, T)))
must_fail("G①10c 같은 날 정정을 '뒤에 정정'(after_event_dt)의 근거로 들면 거부", lambda: c.execute(FLG, (E1, "e1", "amended_later", "f1", 1, 1, "20250310800777", None, None, T)), "after_event_dt flag cites a filing not after the event date")
must_fail("G①11 원장에 없는 근거 공시 거부", lambda: c.execute(FLG, (E1, "e1", "renewal_suspect", "f1", 2, 1, "20990101800001", None, None, T)), "no evidence filing")
must_fail("G①12 '아니다' 줄에는 근거를 못 단다", lambda: c.execute(FLG, (E1, "e1", "doc_says_extension", "f1", 0, 0, P_, None, None, T)), "CHECK")
ok("G①13 조건용 보기(v_event_flag_cond)에는 사건일까지 알 수 있던 깃발만",
   {r[0] for r in c.execute("SELECT flag FROM v_event_flag_cond")} == {"renewal_suspect", "refile_prev_30d", "same_day_k41", "amended_same_day"})
ok("G①14 사건일 뒤 정보는 hindsight 보기에만 뜬다",
   {r[0] for r in c.execute("SELECT flag FROM v_event_flag_hindsight")} == {"amended_later"})
ok("G①15 30일 안 재공시는 두 방향이 따로 등록돼 있다(앞 = by_event_dt · 뒤 = after_event_dt)",
   dict(c.execute("SELECT flag, timing FROM event_flag_dict WHERE flag LIKE 'refile%'").fetchall())
   == {"refile_prev_30d": "by_event_dt", "refiled_next_30d": "after_event_dt"})
must_fail("G①16 사전의 timing 은 못 고친다(뒤 정보를 조건용으로 바꿔치기 금지)",
          lambda: c.execute("UPDATE event_flag_dict SET timing='by_event_dt' WHERE flag='amended_later'"), "append-only: event_flag_dict UPDATE")
must_fail("G①17 뺀 이유로 쓰는 이름을 after_event_dt 깃발로 등록 못 한다",
          lambda: c.execute("INSERT INTO event_flag_dict VALUES('konex','after_event_dt','x')"), "an excl_reason cannot be an after_event_dt flag")
must_fail("G①18 깃발 고쳐 쓰기 거부", lambda: c.execute("UPDATE event_flag SET state=0"), "append-only: event_flag UPDATE")
must_pass("G①19 깃발 잣대가 바뀌면 새 판(flag_ver) 행으로 — 옛 판과 답이 달라도 된다", lambda: c.execute(FLG, (E1, "e1", "renewal_suspect", "f2", 0, 0, "", None, None, T)))
filing(c, rno="20261229800005", dt="2026-12-29", seen="2026-12-29T11:10:30Z", mode="live", run="lv1")
EL = "20261229800005:00111111#0"
c.execute(EV, ev_row("20261229800005", dt="2026-12-29", at="2026-12-29T11:10:30Z", basis="clock"))
c.execute(FLG, (EL, "e1", "refile_prev_30d", "f1", 0, 0, "", None, None, "2026-12-29T11:10:30Z"))
c.execute(FLG, (EL, "e1", "renewal_suspect", "f1", 0, 0, "", None, None, "2026-12-30T05:00:00Z"))
ok("G①20 clock 사건: 사건과 같은 시각의 깃발은 late=0 · known_at 뒤에 만든 깃발은 late=1",
   dict(c.execute("SELECT flag, late FROM v_event_flag_cond WHERE event_id=?", (EL,)).fetchall()) == {"refile_prev_30d": 0, "renewal_suspect": 1})

# ── ③ 받기 실행 + ④ 원문 zip 바이트 해시
print("  ③ 받기 실행 · ④ zip 해시")
c = fresh()
filing(c)
filing(c, rno="20250311800001", dt="2025-03-11")
must_pass("G③1 원문 받기 실행(dart_doc)을 실행 기록에 적는다", lambda: c.execute(
    "INSERT INTO ledger_run VALUES('doc1','2026-12-27T10:00:00Z','2026-12-27T10:30:00Z','backfill','dart_doc','소각 원공시',2,2,0,2)"))
must_pass("G③2 구조화 API 받기 실행(dart_api)을 실행 기록에 적는다", lambda: c.execute(
    "INSERT INTO ledger_run VALUES('api1','2026-12-27T10:00:00Z','2026-12-27T10:30:00Z','backfill','dart_api','신탁 회사',1,1,0,1)"))
must_fail("G③3 모르는 실행 종류 거부", lambda: c.execute(
    "INSERT INTO ledger_run VALUES('x1','2026-12-27T10:00:00Z','2026-12-27T10:30:00Z','backfill','dart_xml','s',1,1,0,1)"), "CHECK")
must_pass("G④1 원문 받기 기록 + zip 바이트 해시(소문자 16진수 64자)", lambda: c.execute(FL, ("doc", R, "2026-12-27T10:05:00Z", "000", H, 12345, "zip", "doc1")))
must_fail("G③4 원문 받기 기록은 목록 실행(dart_list)에 못 붙는다", lambda: c.execute(FL, ("doc", R, "2026-12-27T09:05:00Z", "000", H, 1, "zip", "bf1")), "no matching run: fetch_log")
must_fail("G③5 API 받기 기록을 원문 실행에 붙이면 거부", lambda: c.execute(FL, ("api", API1, "2026-12-27T10:05:00Z", "000", H, 1, "json", "doc1")), "no matching run: fetch_log")
must_fail("G③6 실행 시각 밖의 받기 기록 거부", lambda: c.execute(FL, ("doc", R, "2026-12-27T11:00:00Z", "000", H, 1, "zip", "doc1")), "no matching run: fetch_log")
must_fail("G③7 원장에 없는 공시의 원문 받기 기록 거부", lambda: c.execute(FL, ("doc", "20990101800001", "2026-12-27T10:05:00Z", "000", H, 1, "zip", "doc1")), "no parent filing: fetch_log")
must_fail("G③8 원장(filing) 행은 받기 실행에 못 붙는다", lambda: filing(c, rno="20250312800001", dt="2025-03-12", seen="2026-12-27T10:05:00Z", run="doc1"), "no matching run")
must_fail("G③9 같은 받기 기록 다시 넣기 = 오류", lambda: c.execute(FL, ("doc", R, "2026-12-27T10:05:00Z", "000", H, 12345, "zip", "doc1")), "duplicate key: fetch_log")
must_fail("G③10 받기 기록 고쳐 쓰기 거부", lambda: c.execute("UPDATE fetch_log SET status='014'"), "append-only: fetch_log UPDATE")
ok("G③11 실행 대조 보기: 원문 실행은 말한 2 ≠ 받기 기록 1(끊긴 실행이 보인다)",
   c.execute("SELECT n_new, n_rows FROM v_run_check WHERE run_id='doc1'").fetchone() == (2, 1))
must_pass("G④2 못 받은 원문(014)은 빈 해시로 적는다", lambda: c.execute(FL, ("doc", "20250311800001", "2026-12-27T10:06:00Z", "014", "", 0, "", "doc1")))
ok("G③12 받기 기록 둘을 넣으면 실행 대조가 맞는다(2 = 2)",
   c.execute("SELECT n_new = n_rows FROM v_run_check WHERE run_id='doc1'").fetchone() == (1,))
T7 = "2026-12-27T10:07:00Z"
must_fail("G④3 해시에 16진수가 아닌 글자 거부", lambda: c.execute(FL, ("doc", R, T7, "000", "g" * 64, 1, "zip", "doc1")), "CHECK")
must_fail("G④4 대문자 해시 거부(같은 바이트가 두 꼴로 적히지 않게)", lambda: c.execute(FL, ("doc", R, T7, "000", "AB" * 32, 1, "zip", "doc1")), "CHECK")
must_fail("G④5 길이 63 해시 거부", lambda: c.execute(FL, ("doc", R, T7, "000", "a" * 63, 1, "zip", "doc1")), "CHECK")
must_fail("G④6 받았다(000)면서 해시가 비면 거부", lambda: c.execute(FL, ("doc", R, T7, "000", "", 0, "", "doc1")), "CHECK")
must_fail("G④7 못 받은 원문(014)에 해시를 달면 거부", lambda: c.execute(FL, ("doc", R, T7, "014", H, 1, "zip", "doc1")), "CHECK")
must_fail("G④8 해시는 있는데 무엇의 해시인지(raw_kind) 비면 거부", lambda: c.execute(FL, ("doc", R, T7, "000", H, 1, "", "doc1")), "CHECK")
must_fail("G④9 원문 받기에 raw_kind='json' 거부", lambda: c.execute(FL, ("doc", R, T7, "000", H, 1, "json", "doc1")), "CHECK")
must_fail("G④10 원문 기록(filing_doc)의 해시도 16진수만", lambda: c.execute("INSERT INTO filing_doc VALUES(?,?,'000',?,10)", (R, T7, "z" * 64)), "CHECK")
c.execute("INSERT INTO filing_doc VALUES(?,'2026-12-27T10:05:00Z','000',?,999)", (R, "cd" * 32))            # 풀어 읽은 글의 해시 + 같은 시각의 zip 기록 있음
filing(c, rno="20250313800001", dt="2025-03-13")
c.execute(FL, ("doc", "20250313800001", "2026-12-27T10:08:00Z", "000", H, 5, "resaved", "doc1"))             # 다시 저장한 파일의 해시
c.execute("INSERT INTO filing_doc VALUES('20250313800001','2026-12-27T10:08:00Z','000',?,5)", ("cd" * 32,))
ok("G④11 zip 해시가 없는 원문 기록만 v_doc_no_zip 에 뜬다(다시 저장한 파일의 해시는 zip 으로 안 친다)",
   c.execute("SELECT rcept_no FROM v_doc_no_zip").fetchall() == [("20250313800001",)])

# ── ② api_self — 값의 출처일 뿐, 근거(api_row)가 있어야 하고 사건에는 v_event_val 로만 붙는다
print("  ② api_self")
c = fresh()
filing(c)                                                                      # 원공시 R
filing(c, rno=A_, dt="2025-04-26", title="[기재정정]주식소각결정")              # 뒤의 정정
filing(c, rno="20250311800001", dt="2025-03-11")                               # R2
filing(c, rno="20250312800001", dt="2025-03-12")                               # R4 (API 값만)
filing(c, rno="20250313800001", dt="2025-03-13")                               # R3 (값 없음)
c.execute("INSERT INTO fact_field VALUES('retire','retire_shares','주','')")
c.execute("INSERT INTO ledger_run VALUES('api1','2026-12-27T10:00:00Z','2026-12-27T10:30:00Z','backfill','dart_api','회사 2',2,2,0,2)")
TF, TV = "2026-12-27T10:05:00Z", "2026-12-27T10:10:00Z"
c.execute(FL, ("api", API1, TF, "000", H, 100, "json", "api1"))
must_fail("G②1 근거(API 가 이 접수번호를 돌려줬다는 기록) 없이 api_self 거부", lambda: c.execute(
    FF, (R, "a1", "api_self", 0, "retire", "retire_shares", 1000000, None, "", TV)), "api_self needs an API row")
must_fail("G②2 받은 기록(fetch_log)이 없는 API 줄 거부", lambda: c.execute(
    "INSERT INTO api_row VALUES(?,?,0,?)", (API1, "2026-12-27T10:06:00Z", R)), "no parent API fetch")
c.execute("INSERT INTO api_row VALUES(?,?,0,?)", (API1, TF, R))
must_pass("G②3 근거가 있으면 api_self 가 들어간다", lambda: c.execute(FF, (R, "a1", "api_self", 0, "retire", "retire_shares", 1000000, None, "", TV)))
must_fail("G②4 API 가 돌려준 접수번호가 다른 공시면 거부(정정본 밑에 못 넣는다)", lambda: c.execute(
    FF, (A_, "a1", "api_self", 0, "retire", "retire_shares", 900000, None, "", TV)), "api_self needs an API row")
must_fail("G②5 응답을 받기 전 시각으로 만든 값 거부", lambda: c.execute(
    FF, (R, "a0", "api_self", 0, "retire", "retire_shares", 1000000, None, "", "2026-12-27T10:00:00Z")), "api_self needs an API row")
c.execute(FL, ("api", "tsstkAqTrctrCnsDecsn:00222222", TF, "000", H, 100, "json", "api1"))
c.execute("INSERT INTO api_row VALUES('tsstkAqTrctrCnsDecsn:00222222',?,0,'20250311800001')", (TF,))
must_fail("G②6 다른 회사로 부른 응답의 줄은 근거가 못 된다", lambda: c.execute(
    FF, ("20250311800001", "a1", "api_self", 0, "retire", "retire_shares", 5, None, "", TV)), "api_self needs an API row")
must_fail("G②7 모르는 출처 값(api_orig) 거부", lambda: c.execute(FF, (R, "a9", "api_orig", 0, "retire", "retire_shares", 1, None, "", TV)), "CHECK")
T2 = "2026-12-27T10:20:00Z"
c.execute(EV, ev_row(R, at=T2))
ok("G②8 v_event_fact 는 그대로 원문 값만 — api_self 는 안 나온다", c.execute("SELECT count(*) FROM v_event_fact").fetchone() == (0,))
ok("G②9 v_event_val 은 원문이 없으면 뿌리의 api_self 값을 붙인다", c.execute("SELECT val_num FROM v_event_val WHERE event_id=?", (E1,)).fetchall() == [(1000000.0,)])
c.execute(FF, (R, "a1", "api_latest", 0, "retire", "retire_shares", 900000, None, "", TV))
ok("G②10 api_latest(마지막 정정본 값)는 v_event_val 에 안 나온다", c.execute("SELECT val_num FROM v_event_val WHERE event_id=?", (E1,)).fetchall() == [(1000000.0,)])
c.execute(FF, (R, "p1", "doc", 0, "retire", "retire_shares", 1000001, None, "", T))
ok("G②11 원문이 있으면 원문이 이긴다 — 여전히 한 줄(두 번 세지지 않는다)", c.execute("SELECT val_num FROM v_event_val WHERE event_id=?", (E1,)).fetchall() == [(1000001.0,)])
ok("G②12 v_event_fact 에는 원문 값 한 줄만(api_self·api_latest 없음)", c.execute("SELECT val_num FROM v_event_fact WHERE event_id=?", (E1,)).fetchall() == [(1000001.0,)])
ok("G②13 원문 값과 api_self 값이 다르면 대조 보기에 뜬다", c.execute("SELECT doc_num, api_num FROM v_api_self_mismatch").fetchall() == [(1000001.0, 1000000.0)])
ok("G②14 v_event_val 에는 출처·파서 판 칸이 없다(출처를 조건으로 못 쓰게)",
   not ({r[1] for r in c.execute("PRAGMA table_info(v_event_val)")} & {"src", "parser_ver"}))
c.execute("INSERT INTO api_row VALUES(?,?,1,?)", (API1, TF, A_))
c.execute(FF, (A_, "a1", "api_self", 0, "retire", "retire_shares", 900000, None, "", TV))
ok("G②15 정정본 밑의 api_self 값은 원공시 사건에 안 붙는다", c.execute("SELECT val_num FROM v_event_val WHERE event_id=?", (E1,)).fetchall() == [(1000001.0,)])
c.execute("INSERT INTO api_row VALUES(?,?,2,'20250312800001')", (API1, TF))
c.execute(FF, ("20250312800001", "a1", "api_self", 0, "retire", "retire_shares", 5, None, "", TV))
c.execute(EV, ev_row("20250312800001", dt="2025-03-12", at=T2))
c.execute(EV, ev_row("20250313800001", dt="2025-03-13", at=T2))
ok("G②16 덮는 보기: 깨끗한 사건 3 = 원문 1 · api_self 만 1 · 값 없음 1(값 있는 사건만 고르면 고른 표본)",
   c.execute("SELECT n_events, n_doc, n_api_only, n_none FROM v_event_val_cover WHERE rule_ver='e1' AND field='retire_shares'").fetchall() == [(3, 1, 1, 1)])
c.execute("INSERT INTO filing_link VALUES(?,'amends',?,'x',1,'L1',?)", (A_, R, T))
ok("G②17 api_self 를 만들기 전에 이미 정정 연결이 붙은 공시는 살펴볼 보기에 뜬다",
   c.execute("SELECT rcept_no, from_rcept_no FROM v_api_self_superseded").fetchall() == [(R, A_)])
filing(c, rno="20261229800005", dt="2026-12-29", seen="2026-12-29T11:10:30Z", mode="live", run="lv1")
c.execute("INSERT INTO ledger_run VALUES('api2','2026-12-29T11:11:00Z','2026-12-29T11:20:00Z','live','dart_api','today',1,1,0,1)")
c.execute(FL, ("api", API1, "2026-12-29T11:12:00Z", "000", H, 100, "json", "api2"))
c.execute("INSERT INTO api_row VALUES(?,'2026-12-29T11:12:00Z',0,'20261229800005')", (API1,))
c.execute(FF, ("20261229800005", "a1", "api_self", 0, "retire", "retire_shares", 7, None, "", "2026-12-29T11:13:00Z"))
c.execute(EV, ("20261229800005:00111111#0", "e1", "retire", "20261229800005", "00111111", "00111111", "2026-12-29", "2026-12-29T11:10:30Z", "clock", "2026-12-29T11:14:00Z"))
ok("G②18 clock 사건: known_at 뒤에 받은 api_self 값은 late=1",
   c.execute("SELECT val_num, late FROM v_event_val WHERE event_id='20261229800005:00111111#0'").fetchall() == [(7.0, 1)])

# ── ⑤ 같은 날 별개 결정 둘을 합친 규모 — 묶음에 한 번만
print("  ⑤ 묶음의 합친 규모")
c = fresh()
R2, R3 = "20250310800124", "20250310800125"
filing(c)
filing(c, rno=R2)
filing(c, rno=R3)
c.execute("INSERT INTO fact_field VALUES('retire','retire_shares','주','')")
c.execute(FF, (R, "p1", "doc", 0, "retire", "retire_shares", 900000, None, "", T))
c.execute(FF, (R2, "p1", "doc", 0, "retire", "retire_shares", 8990000, None, "", T))
c.execute(EVD, ev_row(R) + ("g1", ""))                       # 세는 사건
c.execute(EVD, ev_row(R2) + ("g1", "same_day_dup"))          # 합쳐진 사건
must_fail("G⑤1 합친 사건 수가 실제 묶음(2)과 다르면 거부", lambda: c.execute(GF, ("e1", "g1", "c1", "retire", "retire_shares", "sum", 9890000, 3, T)), "n_members does not match the group")
must_fail("G⑤2 사전에 없는 칸 거부", lambda: c.execute(GF, ("e1", "g1", "c1", "retire", "retire_share", "sum", 9890000, 2, T)), "unknown field: event_group_fact")
must_fail("G⑤3 없는 묶음 거부", lambda: c.execute(GF, ("e1", "nope", "c1", "retire", "retire_shares", "sum", 1, 2, T)), ": event_group_fact")
must_pass("G⑤4 묶음의 합친 규모를 묶음에 한 번 적는다(90만 + 899만)", lambda: c.execute(GF, ("e1", "g1", "c1", "retire", "retire_shares", "sum", 9890000, 2, T)))
ok("G⑤5 보기에서 합친 규모는 '세는 사건' 하나에만 붙는다(묶음당 한 줄)",
   c.execute("SELECT event_id, val_num FROM v_event_group_val WHERE rule_ver='e1'").fetchall() == [(E1, 9890000.0)])
ok("G⑤6 사건들에 걸쳐 더해도 한 번만 세진다(989만 — 두 배가 아니다)",
   c.execute("SELECT sum(val_num) FROM v_event_group_val WHERE rule_ver='e1' AND field='retire_shares'").fetchone() == (9890000.0,))
must_fail("G⑤7 같은 묶음·같은 칸을 다시 적으면 오류", lambda: c.execute(GF, ("e1", "g1", "c1", "retire", "retire_shares", "sum", 1, 2, T)), "duplicate key: event_group_fact")
must_fail("G⑤8 합친 규모를 적은 묶음에는 사건을 더 못 넣는다", lambda: c.execute(EVD, ev_row(R3) + ("g1", "same_day_dup")), "group already has a combined size")
ok("G⑤9 대조 보기: 적은 값 = 묶음 사건들의 원공시 시점 값 합(둘 다 값 있음)",
   c.execute("SELECT n_with_val, members_sum = val_num FROM v_event_group_check WHERE rule_ver='e1'").fetchall() == [(2, 1)])
c.execute(EVD, ev_row(R, "e2") + ("g1", ""))                 # 규칙 e2: 둘 다 따로 세기로 한 묶음
c.execute(EVD, ev_row(R2, "e2") + ("g1", ""))
must_fail("G⑤10 세는 사건이 둘인 묶음(따로 세는 것)에 합친 규모를 적으면 거부 — 두 번 세진다",
          lambda: c.execute(GF, ("e2", "g1", "c1", "retire", "retire_shares", "sum", 9890000, 2, T)), "exactly one counted event")
c.execute(EVD, ev_row(R, "e3") + ("g1", ""))                 # 규칙 e3: 셋째는 다른 까닭(상환우선주)으로 빠진 것
c.execute(EVD, ev_row(R2, "e3") + ("g1", "same_day_dup"))
c.execute(EVD, ev_row(R3, "e3") + ("g1", "rcps"))
must_fail("G⑤11 빠진(drop) 사건은 합친 사건 수에 못 넣는다(3 거부)", lambda: c.execute(GF, ("e3", "g1", "c1", "retire", "retire_shares", "sum", 9890000, 3, T)), "n_members does not match the group")
must_pass("G⑤12 세는 사건 1 + 합쳐진 사건 1 = 2 로는 들어간다", lambda: c.execute(GF, ("e3", "g1", "c1", "retire", "retire_shares", "sum", 9890000, 2, T)))
must_fail("G⑤13 묶음 숫자 고쳐 쓰기 거부", lambda: c.execute("UPDATE event_group_fact SET val_num=1"), "append-only: event_group_fact UPDATE")
ok("G⑤14 묶음이 빈 사건은 합친 규모 보기에 안 나온다(자기 값은 v_event_val 에)",
   c.execute("SELECT count(*) FROM v_event_group_val WHERE rule_ver='e2'").fetchone() == (0,))

# ══ G-비평. 비평 반영(v1.2 · 2026-12-28) — 뚫어 본 재현은 critic_schema_v12_probe.py(A 번호), 결과는 critic_schema_v12.md
# 두 가지를 본다: (가) 비평이 더한 장치(schema.sql 맨 아래 C1~C8)  (나) 변이 시험에서 살아남은 장치 — 빼도 위의 시험이 못 잡던 것.
print("[G-비평] 비평 반영(v1.2)")
LV, LV2 = "20261229800005", "20261229800009"
ELV = LV + ":00111111#0"

# ── ① 깃발
print("  ① 깃발")
c = fresh()
filing(c)
filing(c, rno=B_, ty="B", title="주요사항보고서(자기주식취득결정)")
filing(c, rno="20250310000556", ty="B", title="주요사항보고서(자기주식처분결정)")
c.execute(EV, ev_row(R))
filing(c, rno=LV, dt="2026-12-29", seen="2026-12-29T11:10:30Z", mode="live", run="lv1")
filing(c, rno=LV2, dt="2026-12-29", seen="2026-12-29T11:11:50Z", mode="live", run="lv1", title="[기재정정]주식소각결정")   # 같은 날 · 사건을 안 뒤에 처음 봄
c.execute(EV, ev_row(LV, dt="2026-12-29", at="2026-12-29T11:10:30Z", basis="clock"))
must_fail("Z①1 clock 사건: known_at 뒤에 처음 본 같은 날 공시를 근거로 달면서 만든 시각을 known_at 으로 적으면 거부(A①6)",
          lambda: c.execute(FLG, (ELV, "e1", "amended_same_day", "f1", 0, 1, LV2, None, None, "2026-12-29T11:10:30Z")), "before its evidence filing was seen")
must_fail("Z①2 깃발 만든 시각이 사건을 안 시각(known_at)보다 이르면 거부(A①7)",
          lambda: c.execute(FLG, (ELV, "e1", "refile_prev_30d", "f1", 0, 0, "", None, None, "2026-12-29T11:10:29Z")), "flag made before the event was known")
must_pass("Z①3 근거를 본 시각으로 적으면 들어간다", lambda: c.execute(FLG, (ELV, "e1", "amended_same_day", "f1", 0, 1, LV2, None, None, "2026-12-29T11:11:50Z")))
ok("Z①4 그 깃발은 late=1 로 뜬다(known_at 뒤에 안 것) — 줄 보기 · 한 줄 보기 모두",
   (c.execute("SELECT late FROM v_event_flag_cond WHERE event_id=?", (ELV,)).fetchall(),
    c.execute("SELECT state, n_evid, late FROM v_event_flag_cond_one WHERE event_id=?", (ELV,)).fetchall()) == ([(1,)], [(1, 1, 1)]))
c.execute(FLG, (E1, "e1", "same_day_k41", "f1", 0, 1, B_, None, "자기주식취득결정", T))
c.execute(FLG, (E1, "e1", "same_day_k41", "f1", 1, 1, "20250310000556", None, "자기주식처분결정", T))
c.execute(FLG, (E1, "e1", "refile_prev_30d", "f1", 0, 0, "", None, None, T))
ok("Z①5 근거가 두 줄인 깃발: 줄 보기는 2줄 · 한 줄 보기(v_event_flag_cond_one)는 1줄 · 근거 2(A①8)",
   (c.execute("SELECT count(*) FROM v_event_flag_cond WHERE event_id=? AND flag='same_day_k41'", (E1,)).fetchone(),
    c.execute("SELECT state, n_evid, late FROM v_event_flag_cond_one WHERE event_id=? AND flag='same_day_k41'", (E1,)).fetchall()) == ((2,), [(1, 2, 0)]))
ok("Z①6 한 줄 보기: '봤는데 아니다'는 state 0 · 근거 0",
   c.execute("SELECT state, n_evid FROM v_event_flag_cond_one WHERE event_id=? AND flag='refile_prev_30d'", (E1,)).fetchall() == [(0, 0)])
must_fail("Z①7 state 는 0/1 뿐(2 거부)", lambda: c.execute(FLG, (E1, "e1", "renewal_suspect", "f1", 0, 2, "", None, None, T)), "CHECK")
must_fail("Z①8 깃발 규칙 판(flag_ver) 빈 값 거부", lambda: c.execute(FLG, (E1, "e1", "renewal_suspect", "", 0, 1, "", None, None, T)), "CHECK")
must_fail("Z①9 근거 줄 번호 음수 거부", lambda: c.execute(FLG, (E1, "e1", "renewal_suspect", "f1", -1, 1, "", None, None, T)), "CHECK")
must_fail("Z①10 사전: timing 은 by_event_dt / after_event_dt 뿐", lambda: c.execute("INSERT INTO event_flag_dict VALUES('x_flag','sometime','x')"), "CHECK")
must_fail("Z①11 사전: 깃발 이름 꼴(대문자·빈칸) 거부", lambda: c.execute("INSERT INTO event_flag_dict VALUES('Bad Flag','by_event_dt','x')"), "CHECK")
must_fail("Z①12 사전: 설명 빈 값 거부", lambda: c.execute("INSERT INTO event_flag_dict VALUES('x_flag','by_event_dt','')"), "CHECK")
must_fail("Z①13 같은 깃발 줄을 OR REPLACE 로 못 덮는다(A①2)", lambda: c.execute(
    FLG.replace("INSERT", "INSERT OR REPLACE"), (E1, "e1", "same_day_k41", "f1", 0, 1, "", None, "바꿈", T)), "duplicate key: event_flag")
must_fail("Z①14 깃발 사전을 OR REPLACE 로 못 덮는다(timing 바꿔치기 — A①4)",
          lambda: c.execute("INSERT OR REPLACE INTO event_flag_dict VALUES('amended_later','by_event_dt','x')"), "duplicate key: event_flag_dict")
must_fail("Z①15 깃발 지우기 거부", lambda: c.execute("DELETE FROM event_flag"), "append-only: event_flag DELETE")
must_fail("Z①16 깃발 사전에서 지우기 거부", lambda: c.execute("DELETE FROM event_flag_dict WHERE flag='amended_later'"), "append-only: event_flag_dict DELETE")

# ── ⑥ 뺀 이유 사전
print("  ⑥ 뺀 이유 사전")
c = fresh()
ok("Z⑥1 사전의 첫 값: 뺀 이유 15개 · 깃발 7개가 이름 그대로 있다",
   ({r[0] for r in c.execute("SELECT reason FROM excl_reason_dict")},
    {r[0] for r in c.execute("SELECT flag FROM event_flag_dict")})
   == ({"konex", "same_day_dup", "renewal_suspect", "rcps", "pref_treasury", "other_kind:unknown_common", "other_kind:capital_reduction",
        "pre_window_amend", "sub_listed_dup", "withdraw_title", "mkt_unknown", "amount_unread", "not_fetched", "no_doc", "parse_fail"},
       {"renewal_suspect", "refile_prev_30d", "same_day_k41", "doc_says_extension", "amended_same_day", "refiled_next_30d", "amended_later"}))
must_fail("Z⑥2 사전: 설명 빈 값 거부", lambda: c.execute("INSERT INTO excl_reason_dict VALUES('x_reason','drop','')"), "CHECK")
must_pass("Z⑥3 '그때 알 수 있던' 깃발(by_event_dt)의 이름은 뺀 이유로도 등록할 수 있다(renewal_suspect 가 그 꼴) — 막히는 것은 뒤 정보 깃발뿐",
          lambda: c.execute("INSERT INTO excl_reason_dict VALUES('refile_prev_30d','drop','앞 30일 안 재공시를 빼는 판')"))

# ── ③ 받기 실행 · ④ 해시
print("  ③ 받기 실행 · ④ 해시")
c = fresh()
R5, R6, R7 = "20250311800001", "20250312800001", "20250313800001"
filing(c)
filing(c, rno=R5, dt="2025-03-11")
filing(c, rno=R6, dt="2025-03-12")
filing(c, rno=R7, dt="2025-03-13")
c.execute("INSERT INTO ledger_run VALUES('doc1','2026-12-27T10:00:00Z','2026-12-27T10:30:00Z','backfill','dart_doc','s',2,2,0,2)")
c.execute("INSERT INTO ledger_run VALUES('api1','2026-12-27T10:00:00Z','2026-12-27T10:30:00Z','backfill','dart_api','s',2,2,0,2)")
TA, TB, TC = "2026-12-27T10:05:00Z", "2026-12-27T10:06:00Z", "2026-12-27T10:07:00Z"
H2, H3, H4, H5 = "cd" * 32, "ef" * 32, "ee" * 32, "aa" * 32
must_fail("Z④1 API 받기도 받았다(000)면 해시가 있어야 한다", lambda: c.execute(FL, ("api", API1, TA, "000", "", 0, "", "api1")), "CHECK")
must_fail("Z④2 해시는 있는데 크기 0 거부", lambda: c.execute(FL, ("doc", R, TA, "000", H, 0, "zip", "doc1")), "CHECK")
must_fail("Z④3 크기 음수 거부", lambda: c.execute(FL, ("doc", R, TA, "000", H, -5, "zip", "doc1")), "CHECK")
must_fail("Z④4 API 받기에 raw_kind='zip' 거부", lambda: c.execute(FL, ("api", API1, TA, "000", H, 5, "zip", "api1")), "CHECK")
must_fail("Z③1 what 은 doc / api 뿐", lambda: c.execute(FL, ("pdf", "x", TA, "000", H, 5, "json", "api1")), "CHECK")
must_fail("Z③2 status 빈 값 거부", lambda: c.execute(FL, ("api", API1, TA, "", "", 0, "", "api1")), "CHECK")
must_fail("Z③3 API 대상 꼴('이름:회사코드 8자리') 거부", lambda: c.execute(FL, ("api", "tsstkAqTrctrCnsDecsn:0011", TA, "000", H, 5, "json", "api1")), "CHECK")
c.execute(FL, ("doc", R, TA, "000", H, 5, "zip", "doc1"))
must_fail("Z③4 같은 받기를 fetch_log 는 받았다(000) · filing_doc 은 못 받았다(014)고 못 적는다(A③6)",
          lambda: c.execute("INSERT INTO filing_doc VALUES(?,?,'014','',0)", (R, TA)), "disagree on whether this fetch succeeded: filing_doc")
c.execute("INSERT INTO filing_doc VALUES(?,?,'014','',0)", (R5, TB))
must_fail("Z③5 거꾸로 순서도 거부(filing_doc 못 받음 → fetch_log 받음)",
          lambda: c.execute(FL, ("doc", R5, TB, "000", H3, 5, "zip", "doc1")), "disagree on whether this fetch succeeded: fetch_log")
must_pass("Z③6 두 표가 같은 말이면 들어간다(못 받음 · 못 받음)", lambda: c.execute(FL, ("doc", R5, TB, "014", "", 0, "", "doc1")))
c.execute(FL, ("doc", R, TC, "000", H2, 6, "zip", "doc1"))                  # R 을 다시 받았더니 zip 해시가 다르다
c.execute(FL, ("doc", R6, TA, "000", H3, 7, "zip", "doc1"))                 # R6: zip 해시와 다시 저장한 파일 해시 — 대상이 달라 견주지 않는다
c.execute(FL, ("doc", R6, TB, "000", H4, 7, "resaved", "doc1"))
ok("Z④5 다시 받아 zip 해시가 달라진 공시만 v_fetch_hash_changed 에 뜬다(A④5 · zip 과 다시 저장한 파일은 안 견준다)",
   c.execute("SELECT target, raw_kind, n_hashes FROM v_fetch_hash_changed").fetchall() == [(R, "zip", 2)])
c.execute(FL, ("doc", R7, TA, "000", H, 5, "zip", "doc1"))                  # R7 이 R 의 첫 해시와 같은 값을 달았다
c.execute(FL, ("api", "tsstkAqTrctrCnsDecsn:00444444", TA, "013", H5, 30, "json", "api1"))     # 자료 없음 응답 둘은 본문이 같다(정상)
c.execute(FL, ("api", "tsstkAqTrctrCnsDecsn:00555555", TA, "013", H5, 30, "json", "api1"))
ok("Z④6 서로 다른 공시가 같은 zip 해시를 달면 v_fetch_hash_shared 에 뜬다(A④6 · 자료 없음 응답끼리는 안 뜬다)",
   c.execute("SELECT what, n_targets, target_a, target_b FROM v_fetch_hash_shared").fetchall() == [("doc", 2, R, R7)])
c.execute("INSERT INTO filing_doc VALUES(?,?,'000',?,9)", (R, TB, H4))       # R 의 원문 기록(TB) — zip 받기 기록은 TA·TC 에만 있다
ok("Z④7 v_doc_no_zip: 다른 시각의 zip 해시는 그 받기의 것이 아니다 · 못 받은 기록(014)은 안 뜬다",
   c.execute("SELECT rcept_no, fetched_at FROM v_doc_no_zip").fetchall() == [(R, TB)])
c.execute(FL, ("api", API1, TA, "000", H, 9, "json", "api1"))
must_fail("Z②1 API 줄 번호 음수 거부", lambda: c.execute("INSERT INTO api_row VALUES(?,?,-1,?)", (API1, TA, R)), "CHECK")
must_fail("Z②2 API 줄의 접수번호 꼴(13자리) 거부", lambda: c.execute("INSERT INTO api_row VALUES(?,?,0,'2025031080012')", (API1, TA)), "CHECK")
must_fail("Z②3 자료 없음(013) 응답에는 API 줄을 못 단다", lambda: c.execute(
    "INSERT INTO api_row VALUES('tsstkAqTrctrCnsDecsn:00444444',?,0,?)", (TA, R)), "no parent API fetch")
c.execute("INSERT INTO api_row VALUES(?,?,0,?)", (API1, TA, R))
must_fail("Z②4 API 줄 고쳐 쓰기 거부", lambda: c.execute("UPDATE api_row SET rcept_no=?", (R5,)), "append-only: api_row UPDATE")
must_fail("Z②5 API 줄을 OR REPLACE 로 못 덮는다", lambda: c.execute("INSERT OR REPLACE INTO api_row VALUES(?,?,0,?)", (API1, TA, R5)), "duplicate key: api_row")
must_fail("Z②6 API 줄 지우기 거부", lambda: c.execute("DELETE FROM api_row"), "append-only: api_row DELETE")
must_fail("Z③7 받기 기록 지우기 거부", lambda: c.execute("DELETE FROM fetch_log"), "append-only: fetch_log DELETE")

# ── ② api_self · v_event_val
print("  ② api_self")
c = fresh()
filing(c)                                                                      # 원공시 R
filing(c, rno=A_, dt="2025-04-26", title="[기재정정]주식소각결정")              # 뒤의 정정
filing(c, rno=R6, dt="2025-03-12")                                             # 코넥스라 빠질 사건(값 없음)
for fld, unit in (("retire_shares", "주"), ("purpose", "글"), ("retire_dt", "날짜")):
    c.execute("INSERT INTO fact_field VALUES('retire',?,?,'')", (fld, unit))
c.execute("INSERT INTO ledger_run VALUES('api1','2026-12-27T10:00:00Z','2026-12-27T10:30:00Z','backfill','dart_api','s',1,1,0,1)")
c.execute("INSERT INTO ledger_run VALUES('api2','2026-12-28T10:00:00Z','2026-12-28T10:30:00Z','backfill','dart_api','s',1,1,0,1)")
c.execute("INSERT INTO ledger_run VALUES('apiL','2026-12-29T11:10:00Z','2026-12-29T11:30:00Z','live','dart_api','today',1,1,0,1)")
TF, TV = "2026-12-27T10:05:00Z", "2026-12-27T10:10:00Z"
c.execute(FL, ("api", API1, TF, "000", H, 100, "json", "api1"))
c.execute("INSERT INTO api_row VALUES(?,?,0,?)", (API1, TF, R))
c.execute(FF, (R, "p1", "doc", 0, "retire", "retire_shares", 1000000, None, "", TV))
c.execute(FF, (R, "p2", "doc", 0, "retire", "retire_shares", 1000001, None, "", "2026-12-27T10:20:00Z"))
c.execute(EV, ev_row(R, at="2026-12-27T10:25:00Z"))
ok("Z②7 같은 출처에 파서 판이 둘이면 늦게 만든 판 한 줄만 붙는다",
   c.execute("SELECT val_num FROM v_event_val WHERE event_id=?", (E1,)).fetchall() == [(1000001.0,)])
c.execute(FF, (A_, "p1", "doc", 0, "retire", "retire_shares", 900000, None, "", TV))
c.execute("INSERT INTO filing_link VALUES(?,'amends',?,'x',1,'L1',?)", (A_, R, T))
ok("Z②8 정정 연결이 있어도 정정본 값은 원공시 사건에 안 붙는다(A②3) — v_event_val 한 줄 · v_event_fact 는 뿌리의 두 판뿐",
   (c.execute("SELECT val_num FROM v_event_val WHERE event_id=?", (E1,)).fetchall(),
    sorted(c.execute("SELECT val_num FROM v_event_fact WHERE event_id=?", (E1,)).fetchall())) == ([(1000001.0,)], [(1000000.0,), (1000001.0,)]))
c.execute(EVX, ev_row(R6, dt="2025-03-12") + ("konex",))
ok("Z②9 덮는 보기는 깨끗한 사건만 센다(빠진 사건의 값 없음은 안 센다)",
   c.execute("SELECT n_events, n_doc, n_api_only, n_none FROM v_event_val_cover WHERE rule_ver='e1' AND field='retire_shares'").fetchall() == [(1, 1, 0, 0)])
c.execute(FF, (R, "p2", "doc", 0, "retire", "purpose", None, "주주가치 제고", "", TV))
c.execute(FF, (R, "a1", "api_self", 0, "retire", "purpose", None, "주주가치제고", "", TV))
c.execute(FF, (R, "p2", "doc", 0, "retire", "retire_dt", None, "2025-04-01", "", TV))
c.execute(FF, (R, "a1", "api_self", 0, "retire", "retire_dt", None, "2025-04-02", "", TV))
ok("Z②10 대조 보기: 글 칸은 달라도 안 뜨고, 날짜 칸은 글자가 다르면 뜬다",
   c.execute("SELECT field, doc_text, api_text FROM v_api_self_mismatch").fetchall() == [("retire_dt", "2025-04-01", "2025-04-02")])
filing(c, rno="20261229800007", dt="2026-12-29", seen="2026-12-29T11:10:30Z", mode="live", run="lv1", title="[기재정정]주식소각결정")
c.execute("INSERT INTO filing_link VALUES('20261229800007','amends',?,'x',1,'L1','2026-12-29T11:11:00Z')", (R,))
ok("Z②11 살펴볼 보기(superseded): api_self 를 만든 날보다 뒤에 붙은 정정은 안 뜬다 — 그 전에 이미 있던 정정만",
   c.execute("SELECT rcept_no, from_rcept_no FROM v_api_self_superseded").fetchall() == [(R, A_)])
filing(c, rno=LV, dt="2026-12-29", seen="2026-12-29T11:10:30Z", mode="live", run="lv1")
c.execute(FL, ("api", API1, "2026-12-29T11:12:00Z", "000", H3, 100, "json", "apiL"))
c.execute("INSERT INTO api_row VALUES(?,'2026-12-29T11:12:00Z',0,?)", (API1, LV))
c.execute(FF, (LV, "a1", "api_self", 0, "retire", "retire_shares", 7, None, "", "2026-12-29T11:13:00Z"))      # 제때 받은 값
c.execute(EV, ev_row(LV, dt="2026-12-29", at="2026-12-29T11:14:00Z", basis="clock"))
c.execute(FF, (LV, "p1", "doc", 0, "retire", "retire_shares", 8, None, "", "2027-01-20T05:00:00Z"))          # 뒤에(정정이 붙어) 받은 원문
ok("Z②12 clock 사건: 제때 받은 값이 있으면 뒤에 받은 원문이 그것을 가리지 않는다 — 한 줄 · late=0(A②7)",
   c.execute("SELECT val_num, late FROM v_event_val WHERE event_id=?", (ELV,)).fetchall() == [(7.0, 0)])
c.execute(FL, ("api", API1, "2026-12-28T10:05:00Z", "000", H2, 100, "json", "api2"))                          # 더 새 응답: R 줄이 없고 정정본 줄만
c.execute("INSERT INTO api_row VALUES(?,'2026-12-28T10:05:00Z',0,?)", (API1, A_))
c.execute(FF, (R, "a2", "api_self", 0, "retire", "retire_shares", 900000, None, "", "2026-12-28T10:10:00Z"))
ok("Z②13 더 새 응답에서 그 번호 줄이 사라진 뒤에 만든 api_self 만 v_api_self_stale 에 뜬다(A②4) — 앞서 만든 값·더 옛 응답에 없던 번호는 안 뜬다",
   c.execute("SELECT rcept_no, parser_ver, evid_fetched_at, newer_fetched_at FROM v_api_self_stale").fetchall() == [(R, "a2", TF, "2026-12-28T10:05:00Z")])

# ── ⑤ 묶음
print("  ⑤ 묶음")
c = fresh()
R2, R3, R4, OC = "20250310800124", "20250310800125", "20250310800126", "20250310800900"
filing(c)
filing(c, rno=R2)
filing(c, rno=R3)
filing(c, rno=R4)
filing(c, rno=OC, corp="00222222")
filing(c, rno=R5, dt="2025-03-11")
c.execute("INSERT INTO fact_field VALUES('retire','retire_shares','주','')")
for rno, v in ((R, 900000), (R2, 8990000), (R3, 50)):
    c.execute(FF, (rno, "p1", "doc", 0, "retire", "retire_shares", v, None, "", T))
c.execute(EVD, ev_row(R) + ("g1", ""))                        # 세는 사건
c.execute(EVD, ev_row(R2) + ("g1", "same_day_dup"))           # 합쳐진 사건
c.execute(EVD, ev_row(R3) + ("g1", "rcps"))                   # 빠진 사건(값 50)
must_fail("Z⑤1 다른 회사 사건을 같은 묶음에 못 넣는다(A⑤3)", lambda: c.execute(
    EVD, (OC + ":00222222#0", "e1", "retire", OC, "00222222", "00222222", "2025-03-10", T, "assumed_next_day", T, "g1", "same_day_dup")), "dup_group mixes subject, date or kind")
must_fail("Z⑤2 다른 날 사건을 같은 묶음에 못 넣는다", lambda: c.execute(EVD, ev_row(R5, dt="2025-03-11") + ("g1", "same_day_dup")), "dup_group mixes subject, date or kind")
must_fail("Z⑤3 다른 종류 사건을 같은 묶음에 못 넣는다", lambda: c.execute(
    EVD, (R4 + ":00111111#0", "e1", "trust_sign", R4, "00111111", "00111111", "2025-03-10", T, "assumed_next_day", T, "g1", "same_day_dup")), "dup_group mixes subject, date or kind")
c.execute(EVD, ev_row(R5, dt="2025-03-11") + ("solo", ""))    # 사건이 하나뿐인 묶음
must_fail("Z⑤4 사건이 하나뿐인 묶음에는 합친 규모를 못 적는다(n_members 1)", lambda: c.execute(GF, ("e1", "solo", "c1", "retire", "retire_shares", "sum", 1, 1, T)), "CHECK")
must_fail("Z⑤5 how 는 sum / max / ratio_of_sums 뿐", lambda: c.execute(GF, ("e1", "g1", "c1", "retire", "retire_shares", "avg", 1, 2, T)), "CHECK")
must_fail("Z⑤6 합치는 규칙 판(calc_ver) 빈 값 거부", lambda: c.execute(GF, ("e1", "g1", "", "retire", "retire_shares", "sum", 1, 2, T)), "CHECK")
c.execute(GF, ("e1", "g1", "c1", "retire", "retire_shares", "sum", 9890000, 2, T))
must_fail("Z⑤7 합친 뒤에는 그 묶음에 '세는 사건'도 더 못 넣는다", lambda: c.execute(EVD, ev_row(R4) + ("g1", "")), "group already has a combined size")
ok("Z⑤8 대조 보기는 빠진(drop) 사건의 값을 세지도 더하지도 않는다 — 값 있는 사건 2 · 합 989만",
   c.execute("SELECT n_with_val, members_sum FROM v_event_group_check WHERE rule_ver='e1'").fetchall() == [(2, 9890000.0)])
filing(c, rno=LV, dt="2026-12-29", seen="2026-12-29T11:10:30Z", mode="live", run="lv1")
filing(c, rno=LV2, dt="2026-12-29", seen="2026-12-29T11:11:50Z", mode="live", run="lv1")
c.execute(EVD, ev_row(LV, dt="2026-12-29", at="2026-12-29T11:11:55Z", basis="clock") + ("gl", ""))
c.execute(EVD, ev_row(LV2, dt="2026-12-29", at="2026-12-29T11:11:55Z", basis="clock") + ("gl", "same_day_dup"))
c.execute(GF, ("e1", "gl", "c1", "retire", "retire_shares", "sum", 5, 2, "2026-12-30T05:00:00Z"))
ok("Z⑤9 clock 사건: known_at 뒤에 만든 묶음 숫자는 late=1",
   c.execute("SELECT late FROM v_event_group_val WHERE dup_group='gl'").fetchall() == [(1,)])
c.execute(EVD, ev_row(R, "o1") + ("g1", "renewal_suspect"))   # o1: 대표가 다른 까닭으로 빠졌는데 둘째는 '합쳐진 사건'으로 남음(파일럿 신탁 엄격판의 1건과 같은 꼴)
c.execute(EVD, ev_row(R2, "o1") + ("g1", "same_day_dup"))
c.execute(EVD, ev_row(R, "s1") + ("g1", ""))                  # s1: 같은 날 묶음 이름이 둘
c.execute(EVD, ev_row(R2, "s1") + ("g2", ""))
c.execute(EVD, ev_row(R, "u1") + ("g1", ""))                  # u1: 묶음 밖에 깨끗한 사건이 따로
c.execute(EVD, ev_row(R2, "u1") + ("g1", "same_day_dup"))
c.execute(EV, ev_row(R3, "u1"))
c.execute(EVD, ev_row(R, "n1") + ("g1", ""))                  # n1: 따로 세는 묶음(둘 다 세는 사건) — 정상
c.execute(EVD, ev_row(R2, "n1") + ("g1", ""))
ok("Z⑤10 살펴볼 보기(v_event_group_suspect): 대표 없는 합침 · 묶음 둘 · 묶음 밖 깨끗한 사건만 뜬다(A⑤4·A⑤5·A⑤7) — 정상 묶음(e1·n1)은 안 뜬다",
   c.execute("SELECT rule_ver, n_events, n_groups, n_counted_in_group, n_counted_outside, n_merged FROM v_event_group_suspect "
             "WHERE event_dt='2025-03-10' ORDER BY rule_ver").fetchall()
   == [("o1", 2, 1, 0, 0, 1), ("s1", 2, 2, 2, 0, 0), ("u1", 3, 1, 1, 1, 1)])
must_fail("Z⑤11 묶음 숫자 지우기 거부", lambda: c.execute("DELETE FROM event_group_fact"), "append-only: event_group_fact DELETE")
# ══ G-비평 끝

print()
print(f"결과: 통과 {len(PASS)} / 전체 {len(PASS) + len(FAIL)}" + ("" if not FAIL else "  실패: " + ", ".join(FAIL)))
sys.exit(1 if FAIL else 0)
