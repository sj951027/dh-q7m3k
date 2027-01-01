# -*- coding: utf-8 -*-
"""공식 종가만 쌓는 별도 sqlite. 운영 DB(history.db·ohlcv.db)는 열지 않는다 — 이 수집기의 표식(파일 머리의 application_id)이 없는 DB 는 거절한다.

원칙
- **한 번 쓴 값은 고치지 않는다.** 나중에 다른 값이 오면 disputes 에 적고 원래 값은 그대로 둔다.
- 분할·권리락으로 과거 값의 기준이 바뀌면 값을 고치지 않고 adjustments 에 배수를 적는다. 지금 기준으로 이은 값은 adjusted() 가 계산한다.
- 통과 못 한 봉은 quarantine 에 이유와 함께 적는다. 나중에 통과하면 resolved_at 이 찍힌다.
"""
import sqlite3
from pathlib import Path

import guard

MARK = 0x4F464343        # "OFCC" — sqlite 파일 머리 68~71 바이트
FORBIDDEN = {"history.db", "ohlcv.db", "ohlcv_10y.db", "earnings.db", "earnings_q_10y.db"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS official_close(
  ticker TEXT NOT NULL, date TEXT NOT NULL,
  close REAL NOT NULL,        -- 처음 통과했을 때의 값. 고치지 않는다
  ref_open REAL,              -- 그때의 네이버 시가(수정주가 배수를 재는 자). 정지일은 빈 칸
  source TEXT NOT NULL,       -- yahoo · naver(2026-09-14 전만) · naver_base · carry(정지일)
  level TEXT NOT NULL,        -- same · range · base · naver_only · halted
  first_seen_at TEXT NOT NULL,
  confirmed_at TEXT,          -- 다음 거래일 기준가와 같음을 확인한 때
  PRIMARY KEY(ticker, date)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS adjustments(
  ticker TEXT NOT NULL, effective_date TEXT NOT NULL,   -- 이 날짜 앞 · detected_at 전에 쌓인 값에 factor 를 곱하면 새 기준
  factor REAL NOT NULL, detected_at TEXT NOT NULL,
  note TEXT NOT NULL,         -- auto 또는 사람이 적은 사유
  PRIMARY KEY(ticker, effective_date, detected_at)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS quarantine(
  ticker TEXT NOT NULL, date TEXT NOT NULL, reason TEXT NOT NULL,
  yahoo REAL, naver REAL,
  base REAL, base_open REAL,  -- 마지막으로 본 기준가와 그때의 시가(나중에 배수가 바뀌어도 견주려고) — 이유가 바뀌어도 지우지 않는다
  first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL, resolved_at TEXT,
  PRIMARY KEY(ticker, date)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS disputes(
  ticker TEXT NOT NULL, date TEXT NOT NULL, kind TEXT NOT NULL,   -- yahoo_changed · base_conflict
  stored REAL, seen REAL, first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL, resolved_at TEXT,
  PRIMARY KEY(ticker, date, kind)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS releases(ticker TEXT NOT NULL, date TEXT NOT NULL, note TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(ticker, date)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS runs(run_at TEXT PRIMARY KEY, tickers INT, failed INT, accepted INT, quarantined INT, requests INT, note TEXT);
"""


def connect(path, create=True):
    """쓰기용으로 연다. 이미 있는 파일인데 우리 표식이 없으면 손대지 않고 멈춘다.
    표식은 sqlite 를 거치지 않고 파일 머리에서 바로 읽는다 — 쓰다가 강제로 꺼진 DB 도 알아보고, 여는 순간 sqlite 가 스스로 되돌린다."""
    path = Path(path)
    if path.name.rstrip(". ").lower() in FORBIDDEN:
        raise ValueError(f"운영 DB 이름입니다 — 열지 않습니다: {path.name}")
    if path.exists() and path.stat().st_size:
        with open(path, "rb") as f:
            head = f.read(72)
        if head[:16] != b"SQLite format 3\x00" or int.from_bytes(head[68:72], "big") != MARK:
            raise ValueError(f"이 수집기가 만든 파일이 아닙니다 — 열지 않습니다: {path}")
    elif not create:
        raise ValueError(f"DB 가 없습니다: {path}")
    con = sqlite3.connect(path, timeout=30)
    con.execute(f"PRAGMA application_id={MARK}")
    con.executescript(SCHEMA)
    return con


def _factor(adjs, date, seen):
    f = 1.0
    for eff, k, at in adjs:
        if date < eff and seen < at:
            f *= k
    return f


def _adjs(con, ticker):
    return con.execute("SELECT effective_date, factor, detected_at FROM adjustments WHERE ticker=? ORDER BY detected_at", (ticker,)).fetchall()


def adjusted(con, ticker):
    """{날짜: 지금 기준으로 이은 종가}. 다툼이 남은 날(disputes)은 뺀다."""
    adjs = _adjs(con, ticker)
    doubt = {d for (d,) in con.execute("SELECT date FROM disputes WHERE ticker=? AND resolved_at IS NULL", (ticker,))}
    return {d: c * _factor(adjs, d, s) for d, c, s in
            con.execute("SELECT date, close, first_seen_at FROM official_close WHERE ticker=? ORDER BY date", (ticker,)) if d not in doubt}


def released(con, ticker):
    return {d for (d,) in con.execute("SELECT date FROM releases WHERE ticker=?", (ticker,))}


def anchor_date(con, ticker):
    """쌓인 값과 이으려면 창에 들어와야 하는 날 = 시가가 있는(정지일이 아닌) 날 가운데 끝에서 MIN_LINK 번째."""
    got = con.execute("SELECT date FROM official_close WHERE ticker=? AND ref_open IS NOT NULL ORDER BY date DESC LIMIT ?", (ticker, guard.MIN_LINK)).fetchall()
    return got[-1][0] if got else None


def oldest_gap(con, ticker, since):
    """since 뒤로 아직 풀리지 않은 격리 가운데 가장 오래된 날 — 자료가 나중에 채워지면 풀릴 수 있는 것만."""
    return con.execute("SELECT min(date) FROM quarantine WHERE ticker=? AND date>=? AND resolved_at IS NULL AND reason IN ('missing_yahoo','missing_both','unfinished','link_unclear')",
                       (ticker, since)).fetchone()[0]


def add_adjustment(con, ticker, effective_date, factor, at, note="auto"):
    con.execute("INSERT INTO adjustments VALUES(?,?,?,?,?)", (ticker, effective_date, factor, at, note))


def merge(con, ticker, rows, at):
    """판정된 봉들을 한 번에(한 트랜잭션) 쌓는다. (새로 쌓은 수, 격리한 수, 이음 상태)를 돌려준다. at = 실행 시각 글자(늘 커져야 한다)."""
    with con:
        con.execute("BEGIN IMMEDIATE")          # 읽기부터 잠근다 — 두 실행이 겹쳐도 같은 배수를 두 번 적지 않게
        held_base = {d: (b, s) for d, b, s in con.execute("SELECT date, base, base_open FROM quarantine WHERE ticker=? AND base IS NOT NULL AND resolved_at IS NULL", (ticker,))}
        have = {d: (c, o, s, cf) for d, c, o, s, cf in
                con.execute("SELECT date, close, ref_open, first_seen_at, confirmed_at FROM official_close WHERE ticker=?", (ticker,))}
        adjs = _adjs(con, ticker)
        now_open = {r.date: r.open for r in rows if r.open and r.reason != "not_trading_day"}
        state = "first"
        if have:
            stored = {d: o * _factor(adjs, d, s) for d, (c, o, s, _) in have.items() if o}
            tol = {d: guard.WON * max(1.0, _factor(adjs, d, s)) for d, (_, o, s, _) in have.items() if o}
            state, f, edge = guard.link(stored, now_open, tol)
            if state == "adjusted":
                # 겹친 날 전부가 옛 기준이면, 경계는 그 뒤 첫 새 날짜다
                last_old = max(d for d in stored if d in now_open)
                edge = edge or min((d for d in now_open if d > last_old), default=at[:8])
                add_adjustment(con, ticker, edge, f, at)
                adjs = _adjs(con, ticker)
        new = held = 0
        for r in rows:
            if r.date in have:
                if state != "unclear":
                    _check_stored(con, ticker, r, have[r.date], _factor(adjs, r.date, have[r.date][2]), at)
                continue
            b, o = held_base.get(r.date, (None, None))
            if r.ok and r.level == "range" and b is not None:
                # 기준가가 창 밖으로 나가거나 기준이 바뀌었다고 틀린 값을 풀어 주지 않는다. 그 사이의 배수는 시가 비율로 안다.
                # 권리락 전날의 기준가는 이미 배수가 곱해져 있어 그대로도 견준다
                k = r.open / o
                if not any(guard.near(r.close, v, max(2 * guard.WON, 0.0005 * v, guard.WON * k)) for v in (b, b * k)):
                    r = guard.Row(r.date, False, "base_conflict", yahoo=r.yahoo, naver=r.naver)
            if r.ok and state != "unclear":
                con.execute("INSERT INTO official_close VALUES(?,?,?,?,?,?,?,?)",
                            (ticker, r.date, r.close, r.open, r.source, r.level, at, at if r.level == "base" else None))
                con.execute("UPDATE quarantine SET resolved_at=? WHERE ticker=? AND date=? AND resolved_at IS NULL", (at, ticker, r.date))
                new += 1
            else:
                con.execute("""INSERT INTO quarantine VALUES(?,?,?,?,?,?,?,?,?,NULL) ON CONFLICT(ticker,date) DO UPDATE SET
                               reason=excluded.reason, yahoo=excluded.yahoo, naver=excluded.naver,
                               base=COALESCE(excluded.base, base), base_open=COALESCE(excluded.base_open, base_open), last_seen_at=excluded.last_seen_at, resolved_at=NULL""",
                            (ticker, r.date, r.reason or "link_unclear", r.yahoo, r.naver, r.base, r.open if r.base is not None else None, at, at))
                held += 1
    return new, held, state


def _check_stored(con, ticker, r, kept, f, at):
    """이미 쌓인 날을 새 값과 견준다 — 값은 그대로 두고, 다르면 적고, 다시 같아지면 푼다."""
    want = kept[0] * f
    tol = guard.WON if f == 1.0 else max(2 * guard.WON, 0.0005 * want, guard.WON * f)      # 배수를 곱한 값은 반올림만큼 더 너그럽게
    checks = []
    if r.ok and r.source == "yahoo":
        checks.append(("yahoo_changed", r.yahoo))
    elif r.reason == "close_conflict" or r.reason == "out_of_range":        # 기준(시가)은 같은데 종가만 달라졌다
        checks.append(("yahoo_changed", r.yahoo))
    if r.base is not None and r.date >= guard.AFTER_MARKET:
        checks.append(("base_conflict", r.base))
    for kind, seen in checks:
        if guard.near(want, seen, tol) or guard.near(want, round(seen), tol):
            con.execute("UPDATE disputes SET resolved_at=? WHERE ticker=? AND date=? AND kind=? AND resolved_at IS NULL", (at, ticker, r.date, kind))
            if kind == "base_conflict" and kept[3] is None:
                con.execute("UPDATE official_close SET confirmed_at=? WHERE ticker=? AND date=?", (at, ticker, r.date))
        elif kind != "base_conflict" or r.settled:          # 권리락 전날의 기준가는 네이버가 과거를 고치기 전엔 늘 어긋난다 — 기다린다
            con.execute("""INSERT INTO disputes VALUES(?,?,?,?,?,?,?,NULL) ON CONFLICT(ticker,date,kind) DO UPDATE SET
                           seen=excluded.seen, last_seen_at=excluded.last_seen_at, resolved_at=NULL""", (ticker, r.date, kind, want, seen, at, at))
