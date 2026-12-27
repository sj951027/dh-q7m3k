# -*- coding: utf-8 -*-
"""스키마 비평 — (1) 색인으로 칸 가정 확인(읽기 전용) (2) schema.sql 을 깨 보는 공격.
실행: PYTHONIOENCODING=utf-8 python -X utf8 critic_schema_probe.py
DART·시세·운영 DB 를 열지 않는다. 임시 DB 는 메모리."""
import os
import sqlite3

HERE = os.path.dirname(os.path.abspath(__file__))
import sys
# 기본 = 고치기 전 판(raw/schema_v1_before_critic.sql) — 뚫리는 것을 재현. 고친 판은 인자로 schema.sql
SQL = open(os.path.join(HERE, sys.argv[1] if len(sys.argv) > 1 else "raw/schema_v1_before_critic.sql"), encoding="utf-8").read()

print("== 1. 색인 확인 (mode=ro)")
p = os.path.join(HERE, "kr_events_pilot.db").replace("\\", "/")
ix = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
q = lambda s: ix.execute(s).fetchall()
print("행 수·종류별:", q("SELECT pblntf_ty, count(*) FROM filing_index GROUP BY 1"))
print("scan_done 종류별 달 수:", q("SELECT pblntf_ty, count(*) FROM scan_done GROUP BY 1"))
print("한 접수번호에 회사 둘 이상:", q("SELECT count(*) FROM (SELECT rcept_no FROM filing_index GROUP BY rcept_no HAVING count(DISTINCT corp_code)>1)"))
print("한 접수번호에 종류 둘 이상:", q("SELECT count(*) FROM (SELECT rcept_no FROM filing_index GROUP BY rcept_no HAVING count(DISTINCT pblntf_ty)>1)"))
print("corp_cls 값:", q("SELECT corp_cls, count(*) FROM filing_index GROUP BY 1"))
print("종목코드 꼴(길이, 숫자만 여부):", q("SELECT length(stock_code), stock_code NOT GLOB '*[^0-9]*', stock_code NOT GLOB '*[^0-9A-Z]*', count(*) FROM filing_index GROUP BY 1,2,3"))
print("접수번호 꼴 위반:", q("SELECT count(*) FROM filing_index WHERE length(rcept_no)<>14 OR rcept_no GLOB '*[^0-9]*'"))
print("회사코드 꼴 위반:", q("SELECT count(*) FROM filing_index WHERE length(corp_code)<>8 OR corp_code GLOB '*[^0-9]*'"))
print("rcept_dt 꼴 표본:", q("SELECT rcept_dt FROM filing_index LIMIT 2"))
print("머리표 종류([..] 로 시작):")
rows = q("SELECT report_nm FROM filing_index WHERE ltrim(report_nm) LIKE '[%'")
from collections import Counter
import re
c1, c2 = Counter(), Counter()
for (t,) in rows:
    m = re.match(r"\s*((?:\[[^\]]*\]\s*)+)", t)
    pre = re.findall(r"\[([^\]]*)\]", m.group(1)) if m else []
    c1[pre[0] if pre else "?"] += 1
    if len(pre) > 1:
        c2["+".join(pre)] += 1
print("  첫 머리표:", c1.most_common(12))
print("  머리표 둘 이상:", sum(c2.values()), c2.most_common(8))
print("빈 제목:", q("SELECT count(*) FROM filing_index WHERE report_nm IS NULL OR length(report_nm)=0"))
cols = [r[1] for r in ix.execute("PRAGMA table_info(filing_index)")]
print("색인 칸:", cols)
ix.close()

print()
print("== 2. 공격 (메모리 DB)")


def fresh():
    c = sqlite3.connect(":memory:")
    c.executescript(SQL)
    c.execute("INSERT INTO ledger_run VALUES('bf1','2026-12-27T09:00:00Z','2026-12-27T09:40:00Z','backfill','dart_list','I',3,3,0,1)")
    c.execute("INSERT INTO ledger_run VALUES('lv1','2026-12-29T11:10:00Z','2026-12-29T11:12:00Z','live','dart_list','today',1,1,0,1)")
    return c


F = "INSERT INTO filing(rcept_no,corp_code,pblntf_ty,stock_code_seen,corp_name_seen,corp_cls_seen,report_nm_seen,rm_seen,rcept_dt,first_seen_at,seen_mode,run_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)"


def fil(c, rno="20250310800123", corp="00111111", dt="2025-03-10", seen="2026-12-27T09:05:34Z", mode="backfill", run="bf1", title="주식소각결정"):
    c.execute(F, (rno, corp, "I", "005930", "가", "Y", title, "유", dt, seen, mode, run))


def attack(name, fn):
    try:
        r = fn()
        print(f"  [뚫림] {name}" + (f" → {r}" if r is not None else ""))
    except sqlite3.Error as e:
        print(f"  [막힘] {name} — {e}")


T = "2026-12-27T10:00:00Z"
EV = "INSERT INTO event(event_id,rule_ver,event_kind,root_rcept_no,root_corp_code,subject_corp_code,event_dt,known_at,entry_basis,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)"
CL = "INSERT INTO filing_class(rcept_no,corp_code,rule_ver,title_norm,axis,event_kind,prefix_kind,is_sub_filing,is_voluntary,is_withdraw,mkt_then,mkt_src,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)"

# 1 옛 공시를 live 로
c = fresh()
attack("X1 2019년 공시를 live 실행이 'live' 로 넣기(clock 표본에 옛 사건)", lambda: fil(c, rno="20190310800001", dt="2019-03-10", seen="2026-12-29T11:10:30Z", mode="live", run="lv1"))
# 2 실행이 끝난 지 한참 뒤 시각
attack("X2 실행 종료(12/27 09:40) 뒤 이틀 지난 first_seen_at", lambda: fil(c, rno="20250311800001", dt="2025-03-11", seen="2026-12-29T00:00:00Z"))
# 3 같은 뿌리로 사건 두 번(event_id 만 다르게)
c = fresh(); fil(c)
c.execute(EV, ("20250310800123:00111111#0", "e1", "retire", "20250310800123", "00111111", "00111111", "2025-03-10", T, "assumed_next_day", T))
attack("X3 event_id 를 아무 글자로 바꿔 같은 뿌리 사건을 한 번 더", lambda: c.execute(EV, ("zzz", "e1", "retire", "20250310800123", "00111111", "00111111", "2025-03-10", T, "assumed_next_day", T)))
# 4 최신 분류 보기 동률
c = fresh(); fil(c)
c.execute(CL, ("20250310800123", "00111111", "r1", "주식소각결정", "retire", "retire", "orig", 0, 0, 0, "Y", "rcept_no", T))
c.execute(CL, ("20250310800123", "00111111", "r2", "주식소각결정", "retire", "retire", "orig", 0, 0, 0, "Y", "rcept_no", T))
attack("X4 두 규칙 판이 같은 created_at → v_orig_candidates 행 수", lambda: c.execute("SELECT count(*) FROM v_orig_candidates").fetchone())
# 5 한 정정이 원공시 둘을 각각 '확정 1건'으로
c = fresh(); fil(c); fil(c, rno="20250311800001", dt="2025-03-11"); fil(c, rno="20250426800777", dt="2025-04-26", title="[기재정정]주식소각결정")
c.execute("INSERT INTO filing_link VALUES('20250426800777','amends','20250310800123','x',1,'L1',?)", (T,))
attack("X5 같은 정정·같은 규칙 판에서 다른 원공시를 또 '후보 1건'으로", lambda: c.execute("INSERT INTO filing_link VALUES('20250426800777','amends','20250311800001','x',1,'L1',?)", (T,)))
attack("X5b 같은 판에서 '못 찾음(0)' 줄도 같이", lambda: c.execute("INSERT INTO filing_link VALUES('20250426800777','amends','','x',0,'L1',?)", (T,)))
attack("X5c same_event 를 양방향으로 두 줄", lambda: (c.execute("INSERT INTO filing_link VALUES('20250310800123','same_event','20250311800001','x',1,'L1',?)", (T,)), c.execute("INSERT INTO filing_link VALUES('20250311800001','same_event','20250310800123','x',1,'L1',?)", (T,)))[0] and None)
attack("X5d 본공시가 뒤의 공시를 예고(pre_notice)로 가리킴", lambda: c.execute("INSERT INTO filing_link VALUES('20250310800123','pre_notice','20250426800777','x',1,'L1',?)", (T,)) and None)
# 6 두 회사 접수번호 + 숫자 조인
c = fresh(); fil(c); fil(c, corp="00222222")
c.execute("INSERT INTO fact_field VALUES('retire','retire_shares','주','')")
c.execute("INSERT INTO filing_fact VALUES('20250310800123','p1','doc',0,'retire','retire_shares',100,NULL,'',?)", (T,))
attack("X6 두 회사 접수번호: filing JOIN filing_fact 의 합(참값 100)", lambda: c.execute("SELECT sum(val_num) FROM filing f JOIN filing_fact x ON x.rcept_no=f.rcept_no").fetchone())
# 7 보호예수: 없는 run · dart 실행
c = fresh()
attack("X7 보호예수 줄에 없는 run_id", lambda: c.execute("INSERT INTO lockup_row(src,row_hash,short_code,first_seen_at,seen_mode,run_id) VALUES('kind',?, '005930','2026-12-27T09:05:34Z','backfill','없음')", ("a" * 64,)) and None)
attack("X7b 같은 보호예수 줄, '지금' 값(이름)만 달라 해시가 다름 → 두 줄", lambda: c.execute("INSERT INTO lockup_row(src,row_hash,short_code,first_seen_at,seen_mode,run_id) VALUES('kind',?, '005930','2026-12-27T09:05:34Z','backfill','bf1')", ("b" * 64,)) and c.execute("SELECT count(*) FROM lockup_row").fetchone())
attack("X7c filing_obs 에 없는 run_id", lambda: (fil(c), c.execute("INSERT INTO filing_obs VALUES('20250310800123','00111111','rm','유','유정',?, '없음')", (T,)))[0])
# 8 CHECK 끄기
c = fresh(); fil(c)
c.execute("PRAGMA ignore_check_constraints=ON")
attack("X8 PRAGMA ignore_check_constraints=ON 뒤 후보 2건 억지 연결", lambda: (fil(c, rno="20250426800777", dt="2025-04-26"), c.execute("INSERT INTO filing_link VALUES('20250426800777','amends','20250310800123','x',2,'L1',?)", (T,)))[0])
attack("X8b 같은 상태에서 entry_basis 에 아무 값", lambda: c.execute(EV, ("20250310800123:00111111#0", "e1", "retire", "20250310800123", "00111111", "00111111", "2025-03-10", T, "whatever", T)) and None)
# 9 DROP
c = fresh(); fil(c)
attack("X9 DROP TRIGGER 뒤 UPDATE", lambda: (c.execute("DROP TRIGGER filing_no_update"), c.execute("UPDATE filing SET first_seen_at='2020-01-01T00:00:00Z'"))[0] and None)
attack("X9b ALTER TABLE ADD COLUMN", lambda: c.execute("ALTER TABLE filing ADD COLUMN amount REAL") and None)
# 10 원문 받기: 성공인데 해시 없음
c = fresh(); fil(c)
attack("X10 status 000 인데 sha256 빈 값", lambda: c.execute("INSERT INTO filing_doc VALUES('20250310800123',?, '000','',0)", (T,)) and None)
# 11 정정본을 사건 뿌리로
c = fresh(); fil(c); fil(c, rno="20250426800777", dt="2025-04-26", title="[기재정정]주식소각결정")
c.execute("INSERT INTO filing_link VALUES('20250426800777','amends','20250310800123','x',1,'L1',?)", (T,))
attack("X11 정정본을 뿌리로 사건 만들기", lambda: c.execute(EV, ("20250426800777:00111111#0", "e1", "retire", "20250426800777", "00111111", "00111111", "2025-04-26", T, "assumed_next_day", T)) and None)
# 12 실행 기록의 n_new 와 실제 넣은 행 수
c = fresh(); fil(c)
attack("X12 ledger_run.n_new=3 인데 실제 1행 — DB 가 알려 주나", lambda: c.execute("SELECT r.n_new, (SELECT count(*) FROM filing f WHERE f.run_id=r.run_id) FROM ledger_run r WHERE run_id='bf1'").fetchone())
# 13 api_latest 값이 원공시 번호 밑에
c = fresh(); fil(c)
c.execute("INSERT INTO fact_field VALUES('retire','retire_shares','주','')")
attack("X13 api_latest 값을 원공시 번호 밑에 넣기", lambda: c.execute("INSERT INTO filing_fact VALUES('20250310800123','p1','api_latest',0,'retire','retire_shares',90,NULL,'',?)", (T,)) and None)
# 14 live 사건인데 숫자가 known_at 뒤에 만들어짐
c = fresh(); fil(c, rno="20261229800005", dt="2026-12-29", seen="2026-12-29T11:10:30Z", mode="live", run="lv1")
c.execute("INSERT INTO fact_field VALUES('retire','retire_shares','주','')")
c.execute("INSERT INTO filing_fact VALUES('20261229800005','p1','doc',0,'retire','retire_shares',90,NULL,'',?)", ("2026-12-30T05:00:00Z",))
attack("X14 clock 사건의 known_at(12/29 11:10) < 숫자 만든 시각(12/30)", lambda: c.execute(EV, ("20261229800005:00111111#0", "e1", "retire", "20261229800005", "00111111", "00111111", "2026-12-29", "2026-12-29T11:10:30Z", "clock", "2026-12-30T06:00:00Z")) and None)
