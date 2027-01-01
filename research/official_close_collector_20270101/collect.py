# -*- coding: utf-8 -*-
"""정규장 공식 종가 수집기 — 받아서(sources) 가리고(guard) 별도 DB 에 쌓는다(store). 점수·운영 DB·배치와 이어진 곳이 없다.

  python -X utf8 collect.py --db <새 DB 경로> --tickers tickers.csv            # 칸: ticker[,market]
  python -X utf8 collect.py --db <DB> --report                                 # 격리·다툼·배수 기록 보기(네트워크 없음)
  python -X utf8 collect.py --db <DB> --release 123456 20270105 "공시로 확인"        # 그날의 점프 격리를 사람이 푼다(다음 실행부터)
  python -X utf8 collect.py --db <DB> --adjust 123456 20270105 0.98 "무상증자 공시"  # link_unclear 로 막힌 종목에 배수를 사람이 적는다(날짜 앞의 값 × 배수)

종료코드: 0 정상 · 1 못 받은 종목이 있음(야후만 못 받은 것 포함) · 2 하루 전체가 의심스러움(장외 가격 혼입) · 3 거절당하거나 연달아 실패해 중단
  · 4 잘못된 인자나 예상 못 한 오류
한 번에 받는 종목은 기본 30개까지다(--max). 요청은 순차이고 사이를 1초 쉰다(--pause).
"""
import argparse
import csv
import re
import sys
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guard  # noqa: E402
import sources  # noqa: E402
import store  # noqa: E402

LOOKBACK = 90           # 달력일 — 적어도 이만큼은 겹쳐 받아 이미 쌓인 값과 잇는다
OVERLAP = 30            # 이을 수 있는 마지막 날보다 이만큼 더 앞부터
GAP_DAYS = 365          # 아직 안 풀린 격리를 이만큼 앞까지 다시 받아 본다
MAX_FAILS = 5           # 연달아 이만큼 실패하면 멈춘다


def kst_now():
    return datetime.now(timezone(timedelta(hours=9))).replace(tzinfo=None)


def window_start(con, ticker, today, since=None):
    """받기 시작할 날. 이을 수 있는 날(시가가 있는 날)과 안 풀린 격리까지 창이 저절로 길어진다 — 긴 정지나 끊긴 자리를 지나쳐 버리지 않게."""
    ago = lambda day, k: (day - timedelta(days=k)).strftime("%Y%m%d")
    starts = [since or ago(today, LOOKBACK)]
    anchor, gap = store.anchor_date(con, ticker), store.oldest_gap(con, ticker, ago(today, GAP_DAYS))
    if anchor:
        starts += [ago(today, LOOKBACK), ago(datetime.strptime(anchor, "%Y%m%d"), OVERLAP)]
    return min(starts + ([gap] if gap else []))


def fetch(http, ticker, market, start, end, use_yahoo=True):
    """(야후 표, 네이버 표, 기준가, 안 된 것들). 네이버 일봉이 안 되면 예외 — 검문 못 한 야후 값은 쓰지 않는다. 야후·기준가는 안 돼도 이어 간다."""
    n, notes = sources.naver(http, ticker, start, end), {}
    y, base = sources._frame({}), {}
    for name, want, call in (("yahoo", use_yahoo, lambda: sources.yahoo(http, ticker, start, end, market)),
                             ("base", end >= guard.AFTER_MARKET and len(n), lambda: sources.naver_base(http, ticker))):
        if not want:
            continue
        try:
            got = call()
        except sources.Blocked:
            raise
        except sources.SourceError as e:
            notes[name] = str(e)
            continue
        y, base = (got, base) if name == "yahoo" else (y, got)
    return y, n, base, notes


def run(con, tickers, http, now=None, since=None, log=print):
    """tickers = [(종목코드, 시장)]. 종료코드와 요약을 돌려준다. 다 받은 뒤에 쌓는다 — 하루 전체 점검이 종목을 모아야 되기 때문이다."""
    now = now or kst_now()
    at, today = now.strftime("%Y%m%d_%H%M%S"), now.strftime("%Y%m%d")
    prev = con.execute("SELECT max(run_at) FROM runs").fetchone()[0]
    if prev and at <= prev:
        raise ValueError(f"실행 시각이 지난 실행({prev})보다 앞이거나 같습니다")      # 배수의 적용 순서가 시각으로 정해진다
    with con:
        con.execute("INSERT INTO runs(run_at, tickers, note) VALUES(?,?,'도는 중이거나 도중에 죽음')", (at, len(tickers)))
    judged, days, failed, no_yahoo, stopped, streak, y_streak = {}, {}, [], [], "", 0, 0
    for ticker, market in tickers:
        try:
            y, n, base, notes = fetch(http, ticker, market, window_start(con, ticker, now, since), today, y_streak < MAX_FAILS)
            if n.empty:
                raise sources.SourceError(f"naver {ticker}: 봉이 없음")
        except sources.Blocked as e:
            stopped = str(e)
            break
        except sources.SourceError as e:
            failed.append(ticker)
            streak += 1
            log(f"  못 받음 {ticker}: {e}")
            if streak >= MAX_FAILS:
                stopped = f"연달아 {streak}종목 실패"
                break
            continue
        streak = 0
        for m in notes.values():
            log(f"  {ticker}: {m}")
        if "yahoo" in notes or y_streak >= MAX_FAILS:
            no_yahoo.append(ticker)
            y_streak += 1
            if y_streak == MAX_FAILS:
                log(f"  야후가 연달아 {MAX_FAILS}종목 안 됨 — 이번 실행에서는 더 묻지 않는다")
        else:
            y_streak = 0
        judged[ticker] = guard.judge(y, n, base, now, store.released(con, ticker))
        days[ticker] = {r.date for r in judged[ticker] if r.reason != "not_trading_day"}
    suspect = guard.contaminated_days(judged)
    calendar = guard.market_calendar(days)
    newest = max((d for s in days.values() for d in s), default="")
    new = held = 0
    for ticker, rows in judged.items():
        for r in rows:
            # 도중에 멈춘 실행은 종목이 모자라 하루 점검을 믿을 수 없다 → 마지막 날은 다음 실행에 맡긴다
            if r.ok and r.level == "range" and (r.date in suspect or (stopped and r.date == newest)):
                r.ok, r.reason = False, "after_hours_suspect" if r.date in suspect else "unfinished"
        rows += [guard.Row(d, False, "missing_both") for d in guard.missing_days(days[ticker], calendar)]
        a, b, state = store.merge(con, ticker, rows, at)
        new, held = new + a, held + b
        if state in ("unclear", "adjusted"):
            log(f"  {ticker}: " + ("쌓인 값과 이을 수 없음 → 새 봉 모두 격리(--adjust 로 배수를 적으면 풀린다)" if state == "unclear" else "수정주가 배수 변경을 기록"))
    for d, (same, m) in sorted(suspect.items()):
        log(f"  ⚠ {d}: 야후 = 네이버 종가가 {same}/{m}종목 — 야후에도 장외 가격이 섞였을 수 있어 격리")
    if len(judged) < guard.SAME_MIN:
        log(f"  ({guard.SAME_MIN}종목보다 적어 '하루 전체가 장외 가격' 점검은 돌지 않았다)")
    note = " · ".join(filter(None, [stopped, f"야후 못 받음 {len(no_yahoo)}" if no_yahoo else ""]))
    with con:
        con.execute("UPDATE runs SET failed=?, accepted=?, quarantined=?, requests=?, note=? WHERE run_at=?", (len(failed), new, held, http.count, note, at))
    code = 3 if stopped else 2 if suspect else 1 if failed or no_yahoo else 0
    log(f"{'중단: ' + stopped + ' · ' if stopped else ''}종목 {len(judged)}/{len(tickers)} · 새로 쌓음 {new} · 격리 {held} · 못 받음 {len(failed)} · 야후 못 받음 {len(no_yahoo)} · 요청 {http.count}건")
    return code, {"new": new, "held": held, "failed": failed, "no_yahoo": no_yahoo, "stopped": stopped, "suspect": suspect}


def report(con, log=print):
    log("쌓인 값: " + str(con.execute("SELECT count(*), count(DISTINCT ticker), min(date), max(date) FROM official_close").fetchone()))
    for title, sql in (
            ("아직 격리 중", "SELECT reason, count(*), count(DISTINCT ticker) FROM quarantine WHERE resolved_at IS NULL GROUP BY 1 ORDER BY 2 DESC"),
            ("풀리지 않은 다툼", "SELECT ticker, date, kind, stored, seen FROM disputes WHERE resolved_at IS NULL ORDER BY 2 DESC LIMIT 30"),
            ("배수 변경", "SELECT * FROM adjustments ORDER BY detected_at DESC LIMIT 30"),
            ("최근 실행", "SELECT * FROM runs ORDER BY 1 DESC LIMIT 5")):
        log(title)
        for r in con.execute(sql):
            log("  " + " · ".join("" if v is None else str(v) for v in r))


def read_tickers(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = [(ticker(r["ticker"]), (r.get("market") or "").strip()) for r in csv.DictReader(f) if (r["ticker"] or "").strip()]
    if not rows:
        raise ValueError(f"종목이 없습니다: {path}")
    return list(dict(rows).items())


def ticker(s):
    s = s.strip().upper().zfill(6)
    if not re.fullmatch(r"[0-9A-Z]{6}", s):
        raise ValueError(f"종목코드가 아닙니다: {s}")
    return s


def ymd(s):
    return datetime.strptime(s, "%Y%m%d").strftime("%Y%m%d") if re.fullmatch(r"\d{8}", s) else _bad(f"날짜는 YYYYMMDD 입니다: {s}")


def _bad(why):
    raise ValueError(why)


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        return _main(argv)
    except ValueError as e:
        print(f"오류: {e}")
    except Exception:
        traceback.print_exc(file=sys.stdout)
    return 4


def _main(argv):
    ap = argparse.ArgumentParser(exit_on_error=False)
    ap.error = _bad                                    # argparse 기본 종료코드 2 는 여기서 다른 뜻이다
    ap.add_argument("--db", required=True)
    ap.add_argument("--tickers")
    ap.add_argument("--since", help="이 날부터 받는다 YYYYMMDD(기본 90일 전)")
    ap.add_argument("--max", type=int, default=30)
    ap.add_argument("--pause", type=float, default=1.0)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--release", nargs=3, metavar=("종목", "날짜", "사유"))
    ap.add_argument("--adjust", nargs=4, metavar=("종목", "날짜", "배수", "사유"))
    a = ap.parse_args(argv)
    if not (a.report or a.release or a.adjust or a.tickers):
        _bad("--tickers · --report · --release · --adjust 중 하나가 필요합니다")
    todo = read_tickers(a.tickers) if a.tickers else []
    if len(todo) > a.max:
        _bad(f"{len(todo)}종목 — 한 번에 {a.max}종목까지만 받습니다(--max)")
    since = ymd(a.since) if a.since else None
    con = store.connect(a.db, create=bool(a.tickers))
    try:
        at = kst_now().strftime("%Y%m%d_%H%M%S")
        if a.release:
            t, d, why = ticker(a.release[0]), ymd(a.release[1]), a.release[2].strip() or _bad("사유가 필요합니다")
            if not con.execute("SELECT 1 FROM quarantine WHERE ticker=? AND date=? AND reason='jump_over_limit' AND resolved_at IS NULL", (t, d)).fetchone():
                _bad(f"{t} {d} 에 풀 점프 격리가 없습니다")
            with con:
                con.execute("INSERT OR REPLACE INTO releases VALUES(?,?,?,?)", (t, d, why, at))
        elif a.adjust:
            t, d, k, why = ticker(a.adjust[0]), ymd(a.adjust[1]), float(a.adjust[2]), a.adjust[3].strip() or _bad("사유가 필요합니다")
            if not 0.001 < k < 1000 or not con.execute("SELECT 1 FROM official_close WHERE ticker=? AND date<?", (t, d)).fetchone():
                _bad("배수가 이상하거나, 그 날짜 앞에 쌓인 값이 없습니다")
            with con:
                store.add_adjustment(con, t, d, k, at, why)
        elif a.report:
            report(con)
        else:
            return run(con, todo, sources.Http(pause=a.pause), since=since)[0]
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    sys.exit(main())
