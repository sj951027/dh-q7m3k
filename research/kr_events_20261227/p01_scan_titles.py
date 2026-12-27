# -*- coding: utf-8 -*-
"""p01_scan_titles.py — 10년치 공시 '제목 색인' 파일럿 (2016-01 ~ 2026-12 · 거래소공시 I · 주요사항보고 B · 지분공시 D)

무엇: list.json 을 달 단위·회사 지정 없이(상폐 회사 포함 — corp_cls 로 거르지 않는다) 훑어 제목·접수일·회사만 저장.
      숫자·본문은 받지 않는다. 수익률 계산 없음.
저장: research/kr_events_20261227/kr_events_pilot.db (git 제외) — filing_index · scan_done
안전: kr_dart(합산 속도 제한·호출 기록·020 이면 멈춤·배치 시간 거부) · 끝난 (종류, 달)은 건너뜀(이어 받기).
사용: python -X utf8 research/kr_events_20261227/p01_scan_titles.py [--status] [--types I,B,D] [--from 201601] [--to 202612]
"""
import argparse, os, sqlite3, sys, threading, queue, time
from datetime import date, datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault("KR_DART_TAG", "p01_scan_titles")
os.environ.setdefault("KR_DART_BUDGET", "13000")
import kr_dart

DB = os.path.join(HERE, "kr_events_pilot.db")


def ensure(con):
    con.executescript("""
    CREATE TABLE IF NOT EXISTS filing_index(
        rcept_no TEXT PRIMARY KEY, pblntf_ty TEXT NOT NULL, corp_code TEXT NOT NULL, corp_name TEXT, stock_code TEXT,
        corp_cls TEXT, report_nm TEXT NOT NULL, rcept_dt TEXT NOT NULL CHECK(length(rcept_dt)=8), flr_nm TEXT, rm TEXT,
        first_seen_at TEXT NOT NULL, seen_mode TEXT NOT NULL DEFAULT 'backfill');
    CREATE TABLE IF NOT EXISTS scan_done(pblntf_ty TEXT, bgn TEXT, end TEXT, total_count INTEGER, pages INTEGER, rows INTEGER,
        dup INTEGER, fetched_at TEXT, PRIMARY KEY(pblntf_ty, bgn));
    CREATE INDEX IF NOT EXISTS ix_fi_dt ON filing_index(rcept_dt);
    CREATE INDEX IF NOT EXISTS ix_fi_corp ON filing_index(corp_code, rcept_dt);
    """)


def months(frm, to):
    y, m = int(frm[:4]), int(frm[4:6])
    ty, tm = int(to[:4]), int(to[4:6])
    today = date.today()
    while (y, m) <= (ty, tm) and (y, m) <= (today.year, today.month):
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        end = min(date(ny, nm, 1).toordinal() - 1, today.toordinal())
        yield date(y, m, 1).strftime("%Y%m%d"), date.fromordinal(end).strftime("%Y%m%d")
        y, m = ny, nm


def fetch_month(ty, bgn, end):
    rows, page, total, pages = [], 1, None, None
    while True:
        js = kr_dart.api("list", bgn_de=bgn, end_de=end, pblntf_ty=ty, last_reprt_at="N", page_no=page, page_count=100,
                         sort="date", sort_mth="asc")
        st = str(js.get("status"))
        if st == "013":
            return rows, 0, 0
        if st != "000":
            raise RuntimeError("status %s %s (%s %s p%d)" % (st, js.get("message"), ty, bgn, page))
        rows.extend(js.get("list", []))
        total, pages = int(js.get("total_count") or 0), int(js.get("total_page") or 1)
        if page >= pages:
            return rows, total, pages
        page += 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true"); ap.add_argument("--types", default="B,I,D")
    ap.add_argument("--from", dest="frm", default="201601"); ap.add_argument("--to", default="202612")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    con = sqlite3.connect(DB); ensure(con)
    if a.status:
        for r in con.execute("SELECT pblntf_ty, COUNT(*), MIN(rcept_dt), MAX(rcept_dt) FROM filing_index GROUP BY 1"): print(r)
        print("끝난 (종류, 달):", con.execute("SELECT pblntf_ty, COUNT(*), SUM(pages), SUM(total_count), SUM(rows), SUM(dup) FROM scan_done GROUP BY 1").fetchall())
        return 0
    done = {(t, b) for t, b in con.execute("SELECT pblntf_ty, bgn FROM scan_done")}
    tasks = [(t, b, e) for t in a.types.split(",") for b, e in months(a.frm, a.to) if (t, b) not in done]
    print("할 일 %d (종류×달)" % len(tasks), flush=True)
    q, res = queue.Queue(), queue.Queue()
    for t in tasks: q.put(t)
    stop = threading.Event()

    def work():
        while not stop.is_set():
            try: t = q.get_nowait()
            except queue.Empty: return
            try:
                rows, total, pages = fetch_month(*t)
                res.put((t, rows, total, pages, None))
            except Exception as e:      # 예산·020·연결 — 전체를 멈춘다
                res.put((t, None, 0, 0, e)); stop.set(); return

    th = [threading.Thread(target=work, daemon=True) for _ in range(a.workers)]
    for x in th: x.start()
    n_done, t0 = 0, time.time()
    while n_done < len(tasks):
        try: (ty, bgn, end), rows, total, pages, err = res.get(timeout=5)
        except queue.Empty:
            if not any(x.is_alive() for x in th) and res.empty(): break
            continue
        if err is not None:
            print("멈춤:", ty, bgn, repr(err)[:200], flush=True); break
        seen = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        before = con.total_changes
        con.executemany("INSERT OR IGNORE INTO filing_index(rcept_no,pblntf_ty,corp_code,corp_name,stock_code,corp_cls,report_nm,rcept_dt,flr_nm,rm,first_seen_at)"
                        " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        [(r["rcept_no"], ty, r["corp_code"], r.get("corp_name"), (r.get("stock_code") or "").strip(), r.get("corp_cls"),
                          r["report_nm"], r["rcept_dt"], r.get("flr_nm"), r.get("rm"), seen) for r in rows])
        ins = con.total_changes - before
        con.execute("INSERT OR REPLACE INTO scan_done VALUES(?,?,?,?,?,?,?,?)", (ty, bgn, end, total, pages, len(rows), len(rows) - ins, seen))
        con.commit(); n_done += 1
        if n_done % 10 == 0 or n_done == len(tasks):
            print("%d/%d  %s %s  rows=%d total=%d  호출=%d  %.0fs" % (n_done, len(tasks), ty, bgn, len(rows), total, kr_dart.used(), time.time() - t0), flush=True)
    print("끝. 호출 %d · 오늘 합계 %d · %.0f초" % (kr_dart.used(), kr_dart.day_total(), time.time() - t0), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
