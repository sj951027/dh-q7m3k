# -*- coding: utf-8 -*-
"""schema_compat_check.py — schema.sql v1.2 가 12/27 파일럿 자료를 그대로 받는가 (2026-12-28)

하는 일(전부 메모리 DB · 파일을 쓰지 않는다 · DART 등 바깥 호출 0 · 시세 DB 를 열지 않는다 · 수익률 없음):
  [가] pilot_trust.db · pilot_retire.db(읽기 전용)의 모든 표 행을 표 의존 순서대로 v1.2 에 다시 넣는다
       — 자리 맞춘 INSERT(파일럿 적재 코드와 같은 꼴). 거부된 행을 표별로 세고, 들어간 내용이 원본과 같은지 견준다. 목표 = 거부 0.
  [나] 두 축을 한 DB 에 같이 넣어 본다(키가 부딪히는지).
  [다] 옮겨 보기 — v1.2 의 새 표 여섯에 파일럿 자료를 실제로 담아 본다(빈칸 ①~⑥ 이 메워졌는지):
       ②③ 저장해 둔 구조화 API 응답(raw/trust/api_*.json) → 받기 실행 · fetch_log · api_row → api_latest 값을 api_self 로 다시 넣기
            → v_event_val 이 깨끗한 사건 몇 건에 금액을 붙이나(v1.1 의 v_event_fact 는 684/2,740)
       ③④ 저장해 둔 원문(raw/*/doc_*.json) → 받기 실행 · fetch_log(다시 저장한 파일의 해시) → v_run_check · v_doc_no_zip
       ①   깃발: 신탁 재계약 의심(엄격판에서 옮김) · 소각 30일 안 재공시 / 같은 날 K41 동반 / 뒤에 정정(out_pilot_retire.json 에서)
       ⑤   같은 날 묶음의 합친 규모(신탁 계약 금액 · 소각 보통주 수) → v_event_group_val · v_event_group_check
     ※ [다]는 '칸이 실제 자료를 받는다'는 확인일 뿐이다. 더할지·뺄지·어떤 잣대를 쓸지는 사전등록이 정한다.

실행: python -X utf8 schema_compat_check.py        (kr_dart · pilot_*.py 를 import 하지 않는다)
"""
import hashlib
import json
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SQL = (HERE / "schema.sql").read_text(encoding="utf-8")
ORDER = ["ledger_run", "filing", "filing_obs", "filing_class", "filing_link", "filing_doc", "fact_field",
         "filing_fact", "filing_text", "lockup_row", "event", "fetch_queue"]          # 부모 먼저
PILOTS = [("trust", HERE / "pilot_trust.db"), ("retire", HERE / "pilot_retire.db")]
EXPECT = {"trust": {"filing": 5167, "filing_fact": 37480, "event": 5544},              # pilot_trust.md §9 · pilot_retire.md [넘겨받음]
          "retire": {"filing": 1952, "filing_fact": 20822, "event": 1602}}
API = "tsstkAqTrctrCnsDecsn"
FAIL = []


def ro(p):
    return sqlite3.connect("file:%s?mode=ro" % p.as_posix(), uri=True)


def fresh():
    c = sqlite3.connect(":memory:")
    c.executescript(SQL)
    return c


def utc(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def cols(c, t):
    return [r[1] for r in c.execute("PRAGMA table_info(%s)" % t)]


def say(*a):
    print(*a)


_LAP = [time.time()]


def lap(label):
    now = time.time()
    print("  (%s %.1f초)" % (label, now - _LAP[0]))
    _LAP[0] = now


def check(name, cond, note=""):
    if not cond:
        FAIL.append(name)
    say(("  맞음 " if cond else "  어긋남 ") + name + ((" — " + str(note)) if note else ""))


def load(src, dst, tag, skip_same=False):
    """src 의 모든 표를 dst 에 자리 맞춰 넣는다. 돌려주는 것: {표: (원본 행, 넣은 행, 거부, 같아서 건너뜀)}, 거부 사유 Counter."""
    out, why = {}, Counter()
    for t in ORDER:
        sc, dc = cols(src, t), cols(dst, t)
        if sc != dc:
            FAIL.append("%s:%s 칸이 다르다" % (tag, t))
            say("  어긋남 칸 목록이 다르다:", t, sc, dc)
        rows = src.execute("SELECT * FROM %s" % t).fetchall()
        ok = rej = same = 0
        q = "INSERT INTO %s VALUES(%s)" % (t, ",".join("?" * len(dc)))               # 자리 맞춘 INSERT — 파일럿 적재 코드와 같은 꼴
        for r in rows:
            try:
                dst.execute(q, r)
                ok += 1
            except sqlite3.Error as e:
                if skip_same and "duplicate key" in str(e) and dst.execute(
                        "SELECT count(*) FROM (SELECT * FROM %s INTERSECT SELECT %s)" % (t, ",".join("?" * len(dc))), r).fetchone()[0] == 1:
                    same += 1
                    continue
                rej += 1
                why["%s: %s" % (t, str(e)[:110])] += 1
        out[t] = (len(rows), ok, rej, same)
    dst.commit()
    return out, why


def same_content(src, dst, t):
    a = set(src.execute("SELECT * FROM %s" % t).fetchall())
    b = set(dst.execute("SELECT * FROM %s" % t).fetchall())
    return len(a - b), len(b - a)


# ════════════════════════════════════════════════════════════════ [가] 축마다 따로
t0 = time.time()
say("sqlite", sqlite3.sqlite_version, "· schema.sql", len(SQL.encode("utf-8")), "바이트 ·", SQL.splitlines()[0][:60])
say()
say("[가] 파일럿 DB → v1.2 다시 넣기(축마다 새 메모리 DB · 자리 맞춘 INSERT)")
DST = {}
TOTAL = Counter()
REJ_ALL = 0
for tag, path in PILOTS:
    src = ro(path)
    dst = fresh()
    res, why = load(src, dst, tag)
    DST[tag] = (src, dst)
    say("  ── %s (%s · %d 바이트)" % (tag, path.name, path.stat().st_size))
    say("     %-13s %8s %8s %6s  %s" % ("표", "원본", "넣음", "거부", "내용(원본에만 / v1.2 에만)"))
    for t in ORDER:
        n, ok, rej, _ = res[t]
        d1, d2 = same_content(src, dst, t)
        say("     %-13s %8d %8d %6d  %d / %d" % (t, n, ok, rej, d1, d2))
        TOTAL[t] += ok
        REJ_ALL += rej
        if rej or d1 or d2 or n != ok:
            FAIL.append("%s:%s" % (tag, t))
    for k, v in why.items():
        say("     거부 사유:", v, "건 —", k)
    for t, n in EXPECT[tag].items():
        check("%s %s 행 수가 12/27 보고와 같다(%d)" % (tag, t, n), res[t][0] == n and res[t][1] == n, res[t][:2])
    # 보기도 12/27 과 같은 답을 주는가
    q = lambda s, a=(): dst.execute(s, a).fetchall()
    rc = q("SELECT n_new, n_rows FROM v_run_check")
    check("%s v_run_check: 말한 새 행 = 실제 행" % tag, all(a == b for a, b in rc), rc)
    check("%s v_event_dup_suspect 0" % tag, q("SELECT count(*) FROM v_event_dup_suspect")[0][0] == 0)
    say("     깨끗한 사건(규칙 판별):", q("SELECT rule_ver, count(*) FROM event WHERE excl_reason='' GROUP BY 1"))
    say("     뺀 이유(사전의 종류별):", q("SELECT d.kind, e.excl_reason, count(*) FROM event e JOIN excl_reason_dict d ON d.reason=e.excl_reason GROUP BY 1,2 ORDER BY 1,2"))
    check("%s 뺀 이유가 전부 사전에 있다" % tag,
          q("SELECT count(*) FROM event e WHERE excl_reason<>'' AND NOT EXISTS(SELECT 1 FROM excl_reason_dict d WHERE d.reason=e.excl_reason)")[0][0] == 0)
say()
say("  [가] 합계: filing %d · filing_fact %d · event %d · 거부된 행 %d" % (TOTAL["filing"], TOTAL["filing_fact"], TOTAL["event"], REJ_ALL))
check("[가] 12/27 파일럿 합계와 같다(filing 7,119 · fact 58,302 · event 7,146)",
      (TOTAL["filing"], TOTAL["filing_fact"], TOTAL["event"]) == (7119, 58302, 7146))
check("[가] 거부된 행 0", REJ_ALL == 0, REJ_ALL)
lap("가")

# ════════════════════════════════════════════════════════════════ [나] 두 축을 한 DB 에
say()
say("[나] 두 축을 한 DB 에 같이 넣기")
both = fresh()
rej_b = 0
for tag, path in PILOTS:
    res, why = load(DST[tag][0], both, tag + "+", skip_same=True)
    rej = sum(v[2] for v in res.values())
    same = sum(v[3] for v in res.values())
    rej_b += rej
    say("  %s: 넣음 %d · 거부 %d · 이미 같은 행이 있어 건너뜀 %d" % (tag, sum(v[1] for v in res.values()), rej, same))
    for k, v in why.items():
        say("     거부 사유:", v, "건 —", k)
check("[나] 한 DB 에 같이 넣어도 거부 0", rej_b == 0, rej_b)
say("  한 DB 의 행 수:", {t: both.execute("SELECT count(*) FROM %s" % t).fetchone()[0] for t in ("ledger_run", "filing", "filing_fact", "event")})
both.close()
lap("나")

# ════════════════════════════════════════════════════════════════ [다] 옮겨 보기(새 표 여섯)
say()
say("[다] 옮겨 보기 — 새 표에 파일럿 자료를 실제로 담는다(메모리 DB · 파일럿 DB 는 그대로)")
NOW = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
FL = "INSERT INTO fetch_log(what,target,fetched_at,status,raw_sha256,raw_bytes,raw_kind,run_id) VALUES(?,?,?,?,?,?,?,?)"
FLG = "INSERT INTO event_flag(event_id,rule_ver,flag,flag_ver,seq,state,evid_rcept_no,val_num,val_text,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)"
GF = "INSERT INTO event_group_fact(rule_ver,dup_group,calc_ver,axis,field,how,val_num,n_members,created_at) VALUES(?,?,?,?,?,?,?,?,?)"


def put(dst, sql, args, bag):
    try:
        dst.execute(sql, args)
        bag["ok"] += 1
        return True
    except sqlite3.Error as e:
        bag["거부: " + str(e)[:100]] += 1
        return False


def doc_fetch_rows(tag, dst, raw_dir, n_calls):
    """④ 저장해 둔 원문 파일 → 받기 실행 1줄 + fetch_log. 저장본은 zip 이 아니라 다시 저장한 JSON 이라 raw_kind='resaved'."""
    docs = dst.execute("SELECT rcept_no, fetched_at, status FROM filing_doc ORDER BY fetched_at").fetchall()
    run = "pilot_%s_doc_20261227" % tag
    dst.execute("INSERT INTO ledger_run VALUES(?,?,?,?,?,?,?,?,?,?)",
                (run, docs[0][1], docs[-1][1], "backfill", "dart_doc", "12/27 파일럿이 받아 둔 원문 저장본(옮김)", len(docs), len(docs), 0, n_calls))
    bag = Counter()
    nofile = 0
    for rno, at, st in docs:
        f = raw_dir / ("doc_%s.json" % rno)
        if st == "000" and f.exists():
            b = f.read_bytes()
            put(dst, FL, ("doc", rno, at, st, hashlib.sha256(b).hexdigest(), len(b), "resaved", run), bag)
        else:
            nofile += (st == "000")
            put(dst, FL, ("doc", rno, at, st if st != "000" else "NOFILE", "", 0, "", run), bag)
    dst.commit()
    say("  ③④ %s 원문 받기 기록: %s · 저장본이 없는 것 %d" % (tag, dict(bag), nofile))
    check("%s 원문 받기 실행: 말한 수 = 받기 기록 수(v_run_check)" % tag,
          dst.execute("SELECT n_new = n_rows FROM v_run_check WHERE run_id=?", (run,)).fetchone() == (1,))
    n000 = dst.execute("SELECT count(*) FROM filing_doc WHERE status='000'").fetchone()[0]
    nz = dst.execute("SELECT count(*) FROM v_doc_no_zip").fetchone()[0]
    say("     v_doc_no_zip(zip 바이트 해시가 없는 원문 기록): %d / 받은 원문 %d — 12/27 저장본에는 zip 바이트가 없다(수집기가 안 남김)" % (nz, n000))
    check("%s 다시 저장한 파일의 해시는 zip 해시로 안 친다(전부 v_doc_no_zip 에 뜬다)" % tag, nz == n000)
    return bag


# ──────────────── 신탁
src, dst = DST["trust"]
q = lambda s, a=(): dst.execute(s, a).fetchall()
say("  ── 신탁(trust)")
before = q("SELECT e.rule_ver, count(DISTINCT e.event_id) FROM event e JOIN v_event_fact x ON x.event_id=e.event_id AND x.rule_ver=e.rule_ver "
           "WHERE e.excl_reason='' AND x.field='ctr_prc' GROUP BY 1")
say("  ② 옮기기 전 — 깨끗한 사건 중 금액이 붙는 것: v_event_fact", before,
    "· v_event_val", q("SELECT e.rule_ver, count(DISTINCT e.event_id) FROM event e JOIN v_event_val x ON x.event_id=e.event_id AND x.rule_ver=e.rule_ver "
                       "WHERE e.excl_reason='' AND x.field='ctr_prc' GROUP BY 1"))
check("② 옮기기 전 v_event_fact 는 12/27 과 같이 684/2,740 에만 금액을 붙인다", dict(before).get("trust_v1") == 684, before)

# ②③ 저장해 둔 구조화 API 응답 → 받기 실행 · fetch_log · api_row
files = sorted((HERE / "raw" / "trust").glob("api_*.json"))
meta = []
for f in files:
    b = f.read_bytes()
    j = json.loads(b.decode("utf-8"))
    meta.append((f.name[4:12], utc(f.stat().st_mtime), str(j.get("status")), hashlib.sha256(b).hexdigest(), len(b), [str(r["rcept_no"]) for r in (j.get("list") or [])]))
ats = sorted(m[1] for m in meta)
RUN_API = "pilot_trust_api_20261227"
dst.execute("INSERT INTO ledger_run VALUES(?,?,?,?,?,?,?,?,?,?)",
            (RUN_API, ats[0], ats[-1], "backfill", "dart_api", "%s 회사당 1회 — 12/27 파일럿 저장본(옮김 · 앞 실측에서 옮겨 쓴 21곳 포함)" % API, len(meta), len(meta), 0, 999))
bag_f, bag_r = Counter(), Counter()
for cc, at, st, sha, nb, rnos in meta:
    put(dst, FL, ("api", "%s:%s" % (API, cc), at, st, sha, nb, "resaved", RUN_API), bag_f)
    for i, rno in enumerate(rnos):
        put(dst, "INSERT INTO api_row VALUES(?,?,?,?)", ("%s:%s" % (API, cc), at, i, rno), bag_r)
dst.commit()
say("  ③ API 받기 기록:", dict(bag_f), "· 상태", dict(Counter(m[2] for m in meta)), "· API 줄(api_row):", dict(bag_r))
check("③ API 받기 실행: 말한 수 = 받기 기록 수(v_run_check)", q("SELECT n_new = n_rows FROM v_run_check WHERE run_id=?", (RUN_API,)) == [(1,)])
say("     api_row 접수번호 %d개 중 원장에 있는 것 %d · 없는 것 %d(2015년 접수분 — 근거 줄로는 남는다)" % (
    q("SELECT count(DISTINCT rcept_no) FROM api_row")[0][0],
    q("SELECT count(DISTINCT a.rcept_no) FROM api_row a JOIN filing f ON f.rcept_no=a.rcept_no")[0][0],
    q("SELECT count(DISTINCT a.rcept_no) FROM api_row a WHERE NOT EXISTS(SELECT 1 FROM filing f WHERE f.rcept_no=a.rcept_no)")[0][0]))

# ② api_latest 로 넣었던 값(파일럿은 API 가 돌려준 접수번호 밑에 넣었다)을 api_self 로 다시 넣는다 — 근거가 안 맞으면 DB 가 거부한다
bag = Counter()
rows = q("SELECT rcept_no, parser_ver, seq, axis, field, val_num, val_text, flag, created_at FROM filing_fact WHERE src='api_latest'")
for rno, pv, seq, ax, fld, vn, vt, flag, at in rows:
    put(dst, "INSERT INTO filing_fact VALUES(?,?,?,?,?,?,?,?,?,?)", (rno, pv, "api_self", seq, ax, fld, vn, vt, "", at), bag)
dst.commit()
say("  ② api_latest %d행 → api_self 로 다시 넣기: %s  (옛 깃발: %s)" % (len(rows), dict(bag), dict(Counter(r[7] or "(빈 값)" for r in rows))))
check("② api_self 로 옮길 때 거부 0(전부 '그 회사로 부른 응답에 그 접수번호 줄이 있었다'는 근거가 있다)", bag["ok"] == len(rows), dict(bag))
lap("api_self 옮기기")
after = dict(q("SELECT e.rule_ver, count(DISTINCT e.event_id) FROM event e JOIN v_event_val x ON x.event_id=e.event_id AND x.rule_ver=e.rule_ver "
               "WHERE e.excl_reason='' AND x.field='ctr_prc' GROUP BY 1"))
clean = dict(q("SELECT rule_ver, count(*) FROM event WHERE excl_reason='' GROUP BY 1"))
say("  ② 옮긴 뒤 — 깨끗한 사건 중 v_event_val 로 금액이 붙는 것:", after, "/ 깨끗한 사건", clean)
check("② v_event_val 이 깨끗한 사건 전부(2,740)에 원공시 시점 금액을 붙인다", after.get("trust_v1") == clean.get("trust_v1") == 2740, after)
check("② v_event_fact 는 그대로(원문 값만 · 684)", dict(q(
    "SELECT e.rule_ver, count(DISTINCT e.event_id) FROM event e JOIN v_event_fact x ON x.event_id=e.event_id AND x.rule_ver=e.rule_ver "
    "WHERE e.excl_reason='' AND x.field='ctr_prc' GROUP BY 1")).get("trust_v1") == 684)
n_all, n_key = q("SELECT count(*), count(DISTINCT event_id || '|' || rule_ver || '|' || axis || '|' || field || '|' || seq) FROM v_event_val")[0]
check("② v_event_val 은 사건 × 칸마다 한 줄(겹침 0)", n_all == n_key, (n_all, n_key))
lap("v_event_val")
check("② 뿌리가 정정·연장인 사건에 값이 붙은 것 0",
      q("SELECT count(*) FROM event e JOIN filing_class c ON c.rcept_no=e.root_rcept_no WHERE c.prefix_kind IN ('기재정정','첨부정정','연장결정')")[0][0] == 0)
say("     v_event_val_cover(trust_v1 · 칸 / 깨끗한 사건 / 원문 / api_self 만 / 값 없음):")
for r in q("SELECT field, n_events, n_doc, n_api_only, n_none FROM v_event_val_cover WHERE rule_ver='trust_v1' ORDER BY field"):
    say("       %-20s %5d %5d %5d %5d%s" % (r + ("" if r[4] == 0 else "   ← 값 있는 사건만 고르면 고른 표본",)))
lap("v_event_val_cover")
mm = q("SELECT field, count(*), count(DISTINCT rcept_no) FROM v_api_self_mismatch GROUP BY 1 ORDER BY 1")
both_src = q("SELECT count(DISTINCT a.rcept_no) FROM filing_fact a JOIN filing_fact d ON d.rcept_no=a.rcept_no AND d.field=a.field AND d.src='doc' WHERE a.src='api_self'")[0][0]
say("     v_api_self_mismatch(원문 값 ≠ api_self 값 · 글 칸 제외) — 둘 다 있는 공시 %d건 중: %s" % (both_src, mm or "0건"))
for r in q("SELECT m.field, m.rcept_no, c.prefix_kind, m.doc_num, m.api_num, m.doc_text, m.api_text FROM v_api_self_mismatch m "
           "JOIN filing_class c ON c.rcept_no=m.rcept_no ORDER BY m.field, m.rcept_no LIMIT 12"):
    say("       ", r)
mm_root = q("SELECT count(DISTINCT m.rcept_no) FROM v_api_self_mismatch m JOIN event e ON e.root_rcept_no=m.rcept_no WHERE m.field IN ('ctr_prc','ctr_pd_bgd','ctr_pd_edd','bddd')")[0][0]
check("② 사건 뿌리에서 금액·기간·결의일의 원문 값 ≠ api_self 값인 것 0", mm_root == 0, mm_root)
sup = q("SELECT s.link_kind, c.prefix_kind, count(DISTINCT s.rcept_no) FROM v_api_self_superseded s JOIN filing_class c ON c.rcept_no=s.from_rcept_no GROUP BY 1,2")
say("     v_api_self_superseded(api_self 가 있는데 이미 정정·연장 연결이 가리키는 공시 · 연결 종류 / 가리킨 쪽 머리표 / 건수):", sup or "0건")

doc_fetch_rows("trust", dst, HERE / "raw" / "trust", 782)
lap("신탁 원문 받기 기록")

# ① 재계약 의심: 엄격판(trust_v1_strict)의 뺀 이유로 담았던 것을 trust_v1 사건의 깃발로
bag = Counter()
for eid, st in q("SELECT a.event_id, (b.excl_reason='renewal_suspect') FROM event a JOIN event b ON b.event_id=a.event_id AND b.rule_ver='trust_v1_strict' "
                 "WHERE a.rule_ver='trust_v1' AND a.excl_reason=''"):
    put(dst, FLG, (eid, "trust_v1", "renewal_suspect", "pm10d_same_broker_v1", 0, int(st), "", None, None, NOW), bag)
dst.commit()
fl = dict(q("SELECT state, count(*) FROM v_event_flag_cond WHERE rule_ver='trust_v1' AND flag='renewal_suspect' GROUP BY 1"))
say("  ① 재계약 의심 깃발:", dict(bag), "· 섰다/아니다 =", fl)
check("① 재계약 의심 135 · 아니다 2,605 — 규칙 판을 하나 더 만들지 않고 담긴다", fl == {1: 135, 0: 2605}, fl)
check("① 깃발로 거른 수 = 엄격판 깨끗한 사건 수(2,605)", q(
    "SELECT count(*) FROM event e WHERE e.rule_ver='trust_v1' AND e.excl_reason='' AND NOT EXISTS("
    "SELECT 1 FROM v_event_flag_cond g WHERE g.event_id=e.event_id AND g.rule_ver=e.rule_ver AND g.flag='renewal_suspect' AND g.state=1)")[0][0] == 2605)


def group_facts(dst, rule, axis, field, label):
    """⑤ 묶음마다 '세는 사건 + 합쳐진 사건'의 원공시 시점 값(v_event_val)을 더해 event_group_fact 에 한 번 적는다."""
    q = lambda s, a=(): dst.execute(s, a).fetchall()
    bag = Counter()
    groups = q("SELECT dup_group, count(*), sum(excl_reason='') FROM event WHERE rule_ver=? AND dup_group<>'' GROUP BY 1", (rule,))
    for g, n_all, n_cnt in groups:
        mem = q("SELECT m.event_id, (SELECT v.val_num FROM v_event_val v WHERE v.event_id=m.event_id AND v.rule_ver=m.rule_ver AND v.field=?) "
                "FROM event m LEFT JOIN excl_reason_dict d ON d.reason=m.excl_reason "
                "WHERE m.rule_ver=? AND m.dup_group=? AND (m.excl_reason='' OR d.kind='merge')", (field, rule, g))
        if n_cnt != 1:
            bag["건너뜀: 세는 사건이 %d" % n_cnt] += 1
            continue
        if any(v is None for _, v in mem):
            bag["건너뜀: 값 없는 사건"] += 1
            continue
        put(dst, GF, (rule, g, "sum_v1", axis, field, "sum", sum(v for _, v in mem), len(mem), NOW), bag)
    dst.commit()
    n_g = q("SELECT count(*) FROM event_group_fact WHERE rule_ver=?", (rule,))[0][0]
    rows = q("SELECT count(*), count(DISTINCT dup_group), count(DISTINCT event_id) FROM v_event_group_val WHERE rule_ver=?", (rule,))[0]
    chk = q("SELECT count(*), sum(n_with_val = n_members), sum(members_sum = val_num) FROM v_event_group_check WHERE rule_ver=?", (rule,))[0]
    own = q("SELECT sum(v.val_num) FROM v_event_group_val g JOIN v_event_val v ON v.event_id=g.event_id AND v.rule_ver=g.rule_ver AND v.field=g.field WHERE g.rule_ver=?", (rule,))[0][0]
    tot = q("SELECT sum(val_num) FROM v_event_group_val WHERE rule_ver=?", (rule,))[0][0]
    bigger = q("SELECT count(*) FROM event_group_fact g WHERE g.rule_ver=? AND EXISTS(SELECT 1 FROM event m JOIN v_event_val v ON v.event_id=m.event_id AND v.rule_ver=m.rule_ver AND v.field=g.field "
               "JOIN event k ON k.rule_ver=g.rule_ver AND k.dup_group=g.dup_group AND k.excl_reason='' JOIN v_event_val kv ON kv.event_id=k.event_id AND kv.rule_ver=k.rule_ver AND kv.field=g.field "
               "WHERE m.rule_ver=g.rule_ver AND m.dup_group=g.dup_group AND m.excl_reason<>'' AND v.val_num > kv.val_num)", (rule,))[0][0]
    say("  ⑤ %s 묶음 %d개(사건 %d): %s" % (label, len(groups), sum(g[1] for g in groups), dict(bag)))
    say("     event_group_fact %d행 · 보기 v_event_group_val %s(행 / 묶음 / 사건) · 대조 %s(행 / 값 다 있음 / 합이 같음)" % (n_g, rows, chk))
    say("     세는 사건 자기 값의 합 %s → 묶음을 합친 값의 합 %s (%.2f배) · 뺀 쪽이 더 큰 묶음 %d" % (format(own, ","), format(tot, ","), tot / own if own else 0, bigger))
    check("⑤ %s: 묶음당 한 줄 — 합친 규모가 세는 사건 하나에만 붙는다" % label, rows[0] == rows[1] == rows[2] == n_g, rows)
    check("⑤ %s: 적은 합 = 묶음 사건들의 원공시 시점 값 합" % label, chk[0] == chk[1] == chk[2] == n_g, chk)
    one = q("SELECT dup_group FROM event_group_fact WHERE rule_ver=? LIMIT 1", (rule,))
    if one:
        try:
            dst.execute("INSERT INTO event SELECT event_id || '9', rule_ver, event_kind, root_rcept_no, root_corp_code, subject_corp_code, subject_stock_code, subject_code_src, "
                        "event_dt, known_at, entry_basis, dup_group, '', created_at FROM event WHERE rule_ver=? AND dup_group=? LIMIT 1", (rule, one[0][0]))
            check("⑤ %s: 합친 뒤에는 그 묶음에 세는 사건을 더 못 넣는다" % label, False, "들어가 버렸다")
            dst.rollback()
        except sqlite3.Error as e:
            check("⑤ %s: 합친 뒤에는 그 묶음에 세는 사건을 더 못 넣는다" % label, "group already has a combined size" in str(e), str(e)[:60])
    return n_g


group_facts(dst, "trust_v1", "buyback", "ctr_prc", "신탁 계약 금액")
lap("신탁 깃발·묶음")

# ──────────────── 소각
src, dst = DST["retire"]
q = lambda s, a=(): dst.execute(s, a).fetchall()
say("  ── 소각(retire)")
doc_fetch_rows("retire", dst, HERE / "raw" / "retire", 1788)
ev = json.loads((HERE / "out_pilot_retire.json").read_text(encoding="utf-8"))["events"]     # 수익률 없음 — 사건 목록과 표시만
have = {r[0] for r in q("SELECT event_id FROM event WHERE rule_ver='retire_r1'")}
dt_of = dict(q("SELECT rcept_no, min(rcept_dt) FROM filing GROUP BY 1"))
later = defaultdict(list)
for frm, to in q("SELECT from_rcept_no, to_rcept_no FROM filing_link WHERE link_kind IN ('amends','withdraws') AND to_rcept_no<>''"):
    later[to].append(frm)
bag = Counter()
same_day_amend = 0
for e in ev:
    eid = "%s:%s#0" % (e["rcept_no"], e["corp_code"])
    if eid not in have:
        bag["사건 없음"] += 1
        continue
    # 30일 안 재공시 — 파일럿은 '앞 공시에서 30일 안'(앞을 본다)으로 셌다 → by_event_dt
    put(dst, FLG, (eid, "retire_r1", "refile_prev_30d", "gap_prev_le30_v1", 0, int(bool(e["refile_30d"])), "", e["gap_prev"] if e["refile_30d"] else None, None, NOW), bag)
    # 같은 날 K41 8종 동반 — 근거 공시(B)는 이 파일럿 원장에 없어 종류 이름만 적는다
    if e["k41"]:
        for i, k in enumerate(e["k41"]):
            put(dst, FLG, (eid, "retire_r1", "same_day_k41", "k41_8kinds_v1", i, 1, "", None, k, NOW), bag)
    else:
        put(dst, FLG, (eid, "retire_r1", "same_day_k41", "k41_8kinds_v1", 0, 0, "", None, None, NOW), bag)
    # 정정이 붙었나 — 사건일 '뒤'(다음 날부터)의 정정은 뒤 정보(after_event_dt), 사건일 '당일'의 정정은 같은 날 정보(by_event_dt). 근거 = 그 정정 공시
    am = later.get(e["rcept_no"], [])
    am_later = sorted(a for a in am if dt_of[a] > dt_of[e["rcept_no"]])
    am_same = sorted(a for a in am if dt_of[a] == dt_of[e["rcept_no"]])
    same_day_amend += len(am_same)
    if am_later:
        for i, a in enumerate(am_later):
            put(dst, FLG, (eid, "retire_r1", "amended_later", "link_amends_v1", i, 1, a, None, None, NOW), bag)
    else:
        put(dst, FLG, (eid, "retire_r1", "amended_later", "link_amends_v1", 0, 0, "", None, None, NOW), bag)
    if am_same:
        for i, a in enumerate(am_same):
            put(dst, FLG, (eid, "retire_r1", "amended_same_day", "link_amends_v1", i, 1, a, None, None, NOW), bag)
    else:
        put(dst, FLG, (eid, "retire_r1", "amended_same_day", "link_amends_v1", 0, 0, "", None, None, NOW), bag)
dst.commit()
say("  ① 소각 깃발 넣기:", dict(bag), "· 같은 날 정정 연결", same_day_amend)
c1 = q("SELECT flag, count(DISTINCT g.event_id) FROM v_event_flag_cond g JOIN event e ON e.event_id=g.event_id AND e.rule_ver=g.rule_ver "
       "WHERE e.excl_reason='' AND g.state=1 GROUP BY 1 ORDER BY 1")
c2 = q("SELECT flag, count(DISTINCT g.event_id) FROM v_event_flag_hindsight g JOIN event e ON e.event_id=g.event_id AND e.rule_ver=g.rule_ver "
       "WHERE e.excl_reason='' AND g.state=1 GROUP BY 1 ORDER BY 1")
either = q("SELECT count(*) FROM event e WHERE e.rule_ver='retire_r1' AND e.excl_reason='' AND EXISTS(SELECT 1 FROM event_flag g WHERE g.event_id=e.event_id "
           "AND g.rule_ver=e.rule_ver AND g.flag IN ('amended_later','amended_same_day') AND g.state=1)")[0][0]
only_same = q("SELECT count(*) FROM event e WHERE e.rule_ver='retire_r1' AND e.excl_reason='' "
              "AND EXISTS(SELECT 1 FROM event_flag g WHERE g.event_id=e.event_id AND g.rule_ver=e.rule_ver AND g.flag='amended_same_day' AND g.state=1) "
              "AND NOT EXISTS(SELECT 1 FROM event_flag g WHERE g.event_id=e.event_id AND g.rule_ver=e.rule_ver AND g.flag='amended_later' AND g.state=1)")[0][0]
say("     깨끗한 사건 중 섰다 — 조건용 보기:", c1, "· 뒤 정보 보기:", c2, "· 정정이 하나라도(뒤 또는 같은 날):", either, "· 같은 날 정정만:", only_same)
check("① 깨끗한 사건 1,474 중 30일 안 재공시 25 · 같은 날 K41 동반 466 (12/27 보고와 같다)",
      dict(c1).get("refile_prev_30d") == 25 and dict(c1).get("same_day_k41") == 466, c1)
check("① 12/27 보고의 '뒤에 정정 180' = 정정이 하나라도 붙은 깨끗한 사건 수(뒤 %d + 같은 날만 %d)" % (dict(c2).get("amended_later", 0), only_same),
      either == 180 and dict(c2).get("amended_later", 0) + only_same == 180, either)
check("① 뒤 정보 깃발(amended_later)은 뒤 정보 보기에만 뜬다(조건용 보기에 없다)", set(dict(c2)) == {"amended_later"} and "amended_later" not in dict(c1), c2)
try:
    eid, a = q("SELECT g.event_id, g.evid_rcept_no FROM event_flag g WHERE g.flag='amended_later' AND g.state=1 LIMIT 1")[0]
    dst.execute(FLG, (eid, "retire_r1", "refile_prev_30d", "probe", 0, 1, a, None, None, NOW))
    check("① 실제 자료: 뒤의 정정 공시를 by_event_dt 깃발의 근거로 들면 거부", False, "들어가 버렸다")
    dst.rollback()
except sqlite3.Error as e:
    check("① 실제 자료: 뒤의 정정 공시를 by_event_dt 깃발의 근거로 들면 거부", "by_event_dt flag cites a filing after" in str(e), str(e)[:70])
group_facts(dst, "retire_r1", "retire", "n_ostk", "소각 보통주 수")
lap("소각 깃발·묶음")

for tag in DST:
    DST[tag][1].rollback()
    DST[tag][1].close()
    DST[tag][0].close()
say()
say("걸린 시간 %.1f초 · 파일 쓰기 0 · 바깥 호출 0 · 시세 DB 안 엶" % (time.time() - t0))
say("결과: [가] 거부된 행 %d · 어긋난 확인 %d%s" % (REJ_ALL, len(FAIL), ("  → " + ", ".join(FAIL)) if FAIL else ""))
sys.exit(1 if (FAIL or REJ_ALL) else 0)
