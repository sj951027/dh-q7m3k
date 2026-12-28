# -*- coding: utf-8 -*-
"""collect_main.py — kr_events 본 수집: 원문(document.xml) 받기만 한다 (연구용 · 2026-12-28)

받는 것
  trust_a  : 신탁 체결 뿌리(원공시·첨부추가) 가운데 원문이 없는 것 — 기타 참고사항에서 '연장' 가르기
  trust_b  : 신탁 연장결정 가운데 구조화 API 값도 원문도 없는 것(사슬 중간)
  trust_c  : 원공시를 못 이은 신탁 [첨부정정] 3건(신탁 사전등록 초안 결정 3 이 같이 받자고 적은 것)
  supply   : 단일판매·공급계약 '체결' 원공시(자기 회사 · 정정 아님 · 거래소공시 I). 코넥스(그때 rm '넥')는 맨 뒤.
             순서는 접수번호 해시(고정) — 중간에 멈춰도 받은 것이 전 기간에 고루 퍼진다.

지키는 것
  * 시세 DB 를 열지 않는다. 수익률 계산 없음. 색인·파일럿 DB 는 mode=ro. 쓰는 곳은 raw_main.db 하나(git 제외).
  * 하루 상한(KST 달력일) = DAY_LIMIT×(1−RESERVE) − 오늘 배치 몫 어림. calls.log 의 오늘 합계로 잰다.
  * 체크포인트 = raw_main.db 의 doc 행. 한 건마다 저장 뒤 확정하고, 다시 돌리면 없는 것만 받는다.
  * 연결 실패·서버 오류(800·900 등)는 '자료 없음'으로 적지 않는다 — try_log 에만 남기고 다음 실행이 다시 받는다.
  * 020 이면 STOP_020 을 세우고 끝. 잇단 실패 20건이면 끝. --until 시각이면 끝. STOP_MAIN 파일이 생겨도 끝.

쓰는 법:
  python -X utf8 collect_main.py --plan                          # 호출 0 — 남은 수와 상한만
  python -X utf8 collect_main.py --run --until 23:45 --batch-calls 4000 [--limit N] [--axes trust_c,trust_a,trust_b,supply]
"""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pilot_trust as pt  # noqa: E402  (제목 가르기를 그대로 쓴다 — 받기 함수는 부르지 않는다)

os.environ["KR_DART_TAG"] = "main_20261228"
os.environ["KR_DART_BUDGET"] = "1000000"          # 상한은 아래 DAY_CAP 하나로 잰다
import kr_dart  # noqa: E402

STORE = HERE / "raw_main.db"
IDX = HERE / "kr_events_pilot.db"
STOP_MAIN = HERE / "STOP_MAIN"
DAY_LIMIT = 40000      # 실측 세 번: 10/03 39,970 · 12/12 약 39,366 에서 020
RESERVE = 0.60         # 사용자 조건(12/28): 한도의 60% 이상 남긴다
DOTS = "ㆍ·・･‧∙•.․"
WORKERS = 4
TERMINAL = {"000", "013", "014"}      # 받음 · 자료 없음 · 파일 없음

_loglock = threading.Lock()


def supply_kind(nm):
    """'orig' = 자기 회사 체결 원공시. 제목이 지금 [첨부추가]인 것도 원공시로 본다(첨부가 뒤에 붙으며 제목만 바뀜 — 12/27 신탁 90/90).
    '기타 경영사항(…체결 진행사항)' 같은 안내는 몸통이 달라 빠진다."""
    t = re.sub("[%s]" % re.escape(DOTS), "", re.sub(r"\s+", "", nm or ""))
    m = re.match(r"((?:\[[^\]]+\])*)(.*)$", t)
    if m.group(1) not in ("", "[첨부추가]"):
        return None
    tail = re.match(r"단일판매공급계약체결((?:\(.*\))?)$", m.group(2))      # 뒤에 계약 이름을 괄호로 붙인 원공시가 7건 있다
    if not tail or re.search(r"자회사|종속회사|변경계약|진행사항", tail.group(1)):
        return None
    return "orig"


def have_docs():
    """이미 원문이 있는 접수번호 — 12/27 에 폴더로 받은 것."""
    have = set()
    for d in ("trust", "check_trust", "probe_buyback_struct", "verify_buyback_struct", "supply", "verify_supply"):
        p = HERE / "raw" / d
        if not p.is_dir():
            continue
        for f in p.iterdir():
            m = re.fullmatch(r"(?:doc_)?(20\d{12})\.json", f.name)
            if m and f.stat().st_size > 200:
                have.add(m.group(1))
    return have


def targets():
    con, ev = pt.load_index()
    ms = pt.main_set(ev)
    rows = pt.api_rows_all(sorted({e["corp_code"] for e in ms}))
    api_rno = {str(r.get("rcept_no")) for lst in rows.values() for r in lst}
    out = {"trust_a": sorted(e["rcept_no"] for e in ms if e["kind"] in ("orig", "첨부추가")),
           "trust_b": sorted(e["rcept_no"] for e in ms if e["kind"] == "연장결정" and e["rcept_no"] not in api_rno)}
    out["trust_c"] = ["20160602000163", "20170203000135", "20210910000343"]
    main, konex = [], []
    for rn, nm, rm in con.execute("SELECT rcept_no, report_nm, rm FROM filing_index "
                                  "WHERE pblntf_ty='I' AND report_nm LIKE '%공급계약%'"):
        if supply_kind(nm) == "orig":
            (konex if "넥" in (rm or "") else main).append(rn)
    con.close()
    h = lambda r: hashlib.sha1(r.encode()).hexdigest()
    out["supply"] = sorted(main, key=h) + sorted(konex, key=h)
    return out


def open_store():
    con = sqlite3.connect(STORE, timeout=60)
    con.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS doc(rcept_no TEXT PRIMARY KEY, axis TEXT NOT NULL, status TEXT NOT NULL,
        zip BLOB, zip_sha256 TEXT, zip_bytes INTEGER, fetched_at TEXT NOT NULL, run_id TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS try_log(rcept_no TEXT, axis TEXT, status TEXT, at TEXT, run_id TEXT);
    CREATE TABLE IF NOT EXISTS run(run_id TEXT PRIMARY KEY, started_at TEXT, ended_at TEXT, day_cap INTEGER,
        batch_calls INTEGER, until TEXT, calls INTEGER, saved INTEGER, failed INTEGER, stop_reason TEXT);
    CREATE TRIGGER IF NOT EXISTS doc_no_update BEFORE UPDATE ON doc BEGIN SELECT RAISE(ABORT,'append-only'); END;
    CREATE TRIGGER IF NOT EXISTS doc_no_delete BEFORE DELETE ON doc BEGIN SELECT RAISE(ABORT,'append-only'); END;
    """)
    return con


def log_call(rno, status, n=None):
    p = {"rcept_no": rno}
    if n is not None:
        p["bytes"] = n
    with _loglock:
        kr_dart._log("document", p, status)


def fetch(rno):
    """(status, zip 바이트 또는 None). 키가 든 주소는 어디에도 적지 않는다."""
    import requests
    if kr_dart.STOP.exists():
        return "STOPPED", None
    kr_dart._rate_wait()
    try:
        r = requests.get(kr_dart.BASE + "document.xml", params={"crtfc_key": kr_dart._load_key(), "rcept_no": rno}, timeout=40)
        body = r.content
        http = r.status_code
    except Exception as e:
        st = "REQUEST_ERROR:" + type(e).__name__
        log_call(rno, st)
        return st, None
    if body[:2] == b"PK":
        import io
        import zipfile
        try:
            with zipfile.ZipFile(io.BytesIO(body)) as z:
                bad = z.testzip()
                ok = bad is None and len(z.namelist()) > 0
        except Exception:      # BadZipFile 말고 zlib.error 도 난다 — 깨진 것은 저장하지 않고 다음에 다시 받는다
            ok = False
        st = "000" if ok else "BADZIP"
        log_call(rno, st, len(body))
        return st, (body if ok else None)
    m = re.search(rb"<status>(\d+)</status>", body[:2000])
    st = m.group(1).decode() if m else "HTTP%s" % http
    log_call(rno, st)
    if st == "020":
        kr_dart.STOP.write_text(datetime.now().isoformat(), encoding="utf-8")
    return st, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--until", default="23:45")
    ap.add_argument("--batch-calls", type=int, default=4000, help="오늘 운영 배치가 쓴 호출 어림(넉넉히) — 주말이면 0")
    ap.add_argument("--axes", default="trust_c,trust_a,trust_b,supply")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    if a.plan == a.run:
        ap.error("--plan 과 --run 중 하나")
    day_total_cap = int(DAY_LIMIT * (1 - RESERVE))
    cap = day_total_cap - a.batch_calls
    T = targets()
    have = have_docs()
    con = open_store()
    done = {r[0] for r in con.execute("SELECT rcept_no FROM doc")}
    used = kr_dart._counts_file()[0]
    print("한도 %d(실측) · 남길 몫 %d%% · 하루 총 상한 %d · 배치 몫 %d · 이 도구 상한 %d · 오늘 이 도구가 쓴 것 %d · 더 쓸 수 있는 것 %d" % (
        DAY_LIMIT, RESERVE * 100, day_total_cap, a.batch_calls, cap, used, max(0, cap - used)))
    todo = []
    for ax in a.axes.split(","):
        left = [r for r in T[ax] if r not in have and r not in done]
        print("%-8s 대상 %6d · 12/27 에 받음 %5d · raw_main 에 있음 %6d · 남음 %6d" % (
            ax, len(T[ax]), sum(r in have for r in T[ax]), sum(r in done for r in T[ax]), len(left)))
        todo += [(ax, r) for r in left]
    if a.plan:
        return 0
    if a.limit:
        todo = todo[:a.limit]
    if kr_dart._in_batch_window():
        print("배치 시간(평일 19:55~22:40) — 부르지 않는다"); return 2
    if kr_dart.STOP.exists() or STOP_MAIN.exists():
        print("STOP 파일이 있다"); return 2
    hh, mm = map(int, a.until.split(":"))
    end = datetime.now().replace(hour=hh, minute=mm, second=0, microsecond=0)
    if end <= datetime.now():
        print("--until 이 이미 지났다"); return 2
    import msvcrt                         # 두 벌이 같이 돌면 상한이 두 배가 된다 — 하나만
    lk = open(HERE / "raw" / "collect_main.lock", "a+")
    try:
        lk.seek(0); msvcrt.locking(lk.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        print("다른 수집이 돌고 있다"); return 2
    kr_dart._load_key()
    t0 = time.time()
    rid = datetime.now().strftime("%Y%m%d_%H%M%S")
    con.execute("INSERT INTO run VALUES(?,?,NULL,?,?,?,0,0,0,NULL)",
                (rid, datetime.now().isoformat(timespec="seconds"), cap, a.batch_calls, a.until)); con.commit()
    calls = saved = failed = streak = 0
    reason = "done"
    it = iter(todo)
    pend = {}
    ex = ThreadPoolExecutor(WORKERS)

    def why_stop():
        if kr_dart.STOP.exists(): return "020"
        if STOP_MAIN.exists(): return "STOP_MAIN"
        if datetime.now() >= end: return "until"
        if kr_dart._in_batch_window(): return "batch_window"
        if used + calls + len(pend) >= cap: return "day_cap"
        if streak >= 20: return "fail_streak"
        return None

    halted = False
    while True:
        while not halted and len(pend) < WORKERS * 2:
            w = why_stop()
            if w:
                reason, halted = w, True
                break
            nx = next(it, None)
            if nx is None:
                halted = True
                break
            pend[ex.submit(fetch, nx[1])] = nx
        if not pend:
            break
        fin, _ = wait(list(pend), return_when=FIRST_COMPLETED)
        for f in fin:
            ax, rno = pend.pop(f)
            try:
                st, body = f.result()
            except Exception as e:      # 한 건의 예외로 전체가 끊기지 않게
                st, body = "EXC:" + type(e).__name__, None
            now = datetime.now().isoformat(timespec="seconds")
            if st == "STOPPED":
                continue
            calls += 1
            if st in TERMINAL:
                con.execute("INSERT INTO doc VALUES(?,?,?,?,?,?,?,?)",
                            (rno, ax, st, body, hashlib.sha256(body).hexdigest() if body else None,
                             len(body) if body else 0, now, rid))
                saved += 1; streak = 0
            else:
                con.execute("INSERT INTO try_log VALUES(?,?,?,?,?)", (rno, ax, st, now, rid))
                failed += 1; streak += 1
            con.commit()
            if calls % 100 == 0:        # 같은 도구를 쓰는 다른 스크립트의 호출도 상한에 넣는다
                used = max(used, kr_dart._counts_file()[0] - calls)
            if calls % 500 == 0:
                print("%s · 호출 %d · 저장 %d · 실패 %d · 지금 %s · 분당 %.0f · 오늘 합계 %d/%d" % (
                    now[11:], calls, saved, failed, ax, calls / (time.time() - t0) * 60, used + calls, cap), flush=True)
    ex.shutdown()
    con.execute("UPDATE run SET ended_at=?, calls=?, saved=?, failed=?, stop_reason=? WHERE run_id=?",
                (datetime.now().isoformat(timespec="seconds"), calls, saved, failed, reason, rid)); con.commit()
    print("끝 %s · 까닭 %s · 호출 %d · 저장 %d · 실패 %d · %.0f초" % (
        datetime.now().strftime("%H:%M:%S"), reason, calls, saved, failed, time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
