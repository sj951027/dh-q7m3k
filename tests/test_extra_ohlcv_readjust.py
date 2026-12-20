# -*- coding: utf-8 -*-
"""대형 보충표(daily_ohlcv_extra)의 수정주가 재조정 감지(2026-12-21 · 이슈 #7) — 임시 DB·가짜 시세만, 네트워크·운영 DB 미접촉.

사건: 본 표(daily_ohlcv)는 2026-09-04 부터 재확인 창의 종가가 5% 넘게 어긋나면 그 종목 전 기간을 다시 받는다(감자·분할 뒤
      FDR 이 전 기간 수정주가를 새로 주기 때문). 보충표 수집기에는 이 보호가 없어, 그런 일이 생기면 최근 7일만 새 배수로 바뀌고
      그 앞은 옛 배수로 남는다(가짜 급등·단절).
계약:
  A. 평소 날(어긋남 없음): 재확인 창만 덮어쓴다 — 창 밖 행은 한 글자도 안 바뀌고, 전 기간 요청·♻️ 출력이 없다.
  B. 재확인 창의 종가가 5% 넘게 어긋난 종목: 전 기간을 다시 받아 옛 배수 행이 전부 새 값으로 — 단절이 사라진다.
  C. 그때 기존 날짜의 주식수는 날짜별로 그대로 · 새로 생긴 날짜만 대상의 주식수.
  D. 다른 종목은 0-diff(받은 시각 칸 제외).
  E. 전 기간 재수집이 실패하면 경고하고 그 종목은 이번에 적재하지 않는다 — 창만 덮어쓰면 다음 실행에서 어긋남이 안 보여
     다시 감지되지 않기 때문. 다음 실행이 같은 어긋남을 보고 전 기간을 받는다.
  F. 5% 이하로 어긋난 것은 재조정으로 보지 않는다(본 표와 같은 기준 U.ADJ_TOL).
  G. --tickers 길: 지정한 종목만 전 기간 재적재(주식수 보존) · 보충표에 없는 종목은 건너뛴다 · 다른 종목은 손대지 않는다.
실행: python tests/test_extra_ohlcv_readjust.py
"""
import contextlib
import io
import os
import sqlite3
import sys
import tempfile
import types
from datetime import datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO)); os.chdir(REPO)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
P = 0


def check(name, cond, info=""):
    global P
    if not cond:
        print(f"  FAIL  {name}  {info}"); sys.exit(1)
    P += 1; print(f"  ok    {name}")


import pandas as pd      # noqa: E402
import extra_ohlcv as X  # noqa: E402

sys.modules["listing_cache"] = types.SimpleNamespace(load=lambda market="KRX": ([], "2026-12-21 20:10"))   # 목록에는 없다(D57 평소 날)

TODAY = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
DAYS = [TODAY - timedelta(days=k) for k in range(59, -1, -1)]          # 60일(달력일 — 합성이라 주말 구분 없음)
YMD = [d.strftime("%Y%m%d") for d in DAYS]
OLD_A, NEW_A = 10000, 2000                                             # A: 5 대 1 분할 — FDR 은 전 기간을 2000 으로 다시 준다
CLOSE_B = 5000
FETCHED0 = "20261201_2010"


def make_db():
    tmp = tempfile.mkdtemp()
    db = os.path.join(tmp, "ohlcv.db")
    con = sqlite3.connect(db)
    con.executescript("CREATE TABLE daily_ohlcv (ticker TEXT, date TEXT, close INTEGER);"
                      "CREATE TABLE ohlcv_skips (ticker TEXT, reason TEXT, at_date TEXT, fetched_at TEXT);")
    con.executescript(X.SCHEMA)
    rows = []
    for i, d in enumerate(YMD[:-1]):                                   # 표에는 어제까지(59일)
        rows.append(("AAA", d, OLD_A, OLD_A, OLD_A, OLD_A, 100, 0.0, 111 if i < 30 else 222, 0, "KOSDAQ", FETCHED0))
        rows.append(("BBB", d, CLOSE_B, CLOSE_B, CLOSE_B, CLOSE_B, 50, 0.0, 333, 0, "KOSDAQ", FETCHED0))
    con.executemany(f"INSERT INTO {X.TABLE} (ticker,date,open,high,low,close,volume,change_pct,shares,is_suspended,market,fetched_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    con.commit(); con.close()
    return db


def frame(code, start, price_of):
    """start(YYYY-MM-DD) 부터 오늘까지의 가짜 FDR 응답."""
    idx = [d for d in DAYS if d.strftime("%Y-%m-%d") >= start]
    if not idx:
        return None
    return pd.DataFrame({"Open": [price_of(code, d) for d in idx], "High": [price_of(code, d) for d in idx],
                         "Low": [price_of(code, d) for d in idx], "Close": [price_of(code, d) for d in idx],
                         "Volume": [100 if code == "AAA" else 50] * len(idx), "Change": [0.0] * len(idx)}, index=pd.DatetimeIndex(idx))


def dump(db, ticker=None):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    q = f"SELECT ticker,date,open,high,low,close,volume,change_pct,shares,is_suspended,market FROM {X.TABLE}"
    rows = con.execute(q + (" WHERE ticker=?" if ticker else "") + " ORDER BY ticker,date", (ticker,) if ticker else ()).fetchall()
    con.close()
    return rows


def run(db, price_of, fail_full=False, tickers=None):
    """가짜 U.fetch_ohlcv 로 collect 를 돌린다 → (출력, [(종목, 시작일)] 요청 기록)."""
    asked = []
    first_seen = set()

    def fake_fetch(code, start, end):
        asked.append((code, start))
        second = code in first_seen
        first_seen.add(code)
        if fail_full and second:
            return ("ERR", "boom")
        return frame(code, start, price_of)
    keep = X.U.fetch_ohlcv
    X.U.fetch_ohlcv = fake_fetch
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            X.collect(db=db, tickers=tickers)
    finally:
        X.U.fetch_ohlcv = keep
    return buf.getvalue(), asked


def flat(code, d):
    return OLD_A if code == "AAA" else CLOSE_B


def split(code, d):
    return NEW_A if code == "AAA" else CLOSE_B


WINDOW_START = (DAYS[-2] - timedelta(days=X.INCREMENTAL_WINDOW)).strftime("%Y-%m-%d")     # 표의 마지막 날 − 7일

print("[A] 평소 날 — 창만 덮어쓴다")
db = make_db(); before = dump(db)
out, asked = run(db, flat)
after = dump(db)
check("요청은 종목당 한 번 · 재확인 창 시작일부터", asked == [("AAA", WINDOW_START), ("BBB", WINDOW_START)], str(asked))
check("♻️·⚠️ 출력 없음", "♻️" not in out and "⚠️" not in out, out)
check("있던 행은 값이 그대로 · 오늘 행만 두 개 늘었다", [r for r in after if r[1] != YMD[-1]] == before and len(after) == len(before) + 2)
check("오늘 행의 주식수는 종전대로 표의 마지막 값(AAA 222 · BBB 333)", {(r[0], r[8]) for r in after if r[1] == YMD[-1]} == {("AAA", 222), ("BBB", 333)})

print("[B·C·D] 재조정 감지 → 전 기간 재적재")
db = make_db(); before_b = dump(db, "BBB")
out, asked = run(db, split)
a = dump(db, "AAA")
first = min(YMD[0][:4] + "-" + YMD[0][4:6] + "-" + YMD[0][6:], (datetime.now() - timedelta(days=365 * 3)).strftime("%Y-%m-%d"))
check("AAA 는 두 번 요청: 창 → 전 기간(표의 첫 날과 백필 기준일 중 이른 쪽)", [x for x in asked if x[0] == "AAA"] == [("AAA", WINDOW_START), ("AAA", first)], str(asked))
check("BBB 는 한 번만", [x for x in asked if x[0] == "BBB"] == [("BBB", WINDOW_START)])
check("AAA 종가가 전 기간 새 값 하나 — 단절 없음(60일)", {r[5] for r in a} == {NEW_A} and len(a) == 60, str(sorted({r[5] for r in a})))
check("AAA 기존 날짜의 주식수는 날짜별 그대로(앞 30일 111 · 뒤 29일 222)", [r[8] for r in a[:59]] == [111] * 30 + [222] * 29)
check("AAA 새로 생긴 오늘 행은 대상의 주식수(222)", a[59][1] == YMD[-1] and a[59][8] == 222)
check("BBB 는 0-diff(있던 행 그대로 · 오늘 행만 추가)", dump(db, "BBB")[:59] == before_b and len(dump(db, "BBB")) == 60)
check("♻️ 한 줄(AAA · 60행)", out.count("♻️") == 1 and "AAA 수정주가 재조정 감지" in out and "60행" in out, out)

print("[E] 전 기간 재수집 실패 → 그 종목은 적재하지 않고 다음 실행에서 다시 감지")
db = make_db(); before_a = dump(db, "AAA")
out, asked = run(db, split, fail_full=True)
check("경고 한 줄 · ♻️ 없음", "수정주가 재조정 감지했으나 전 기간 재수집 실패" in out and "♻️" not in out, out)
check("AAA 행은 한 글자도 안 바뀐다(창만 새 배수로 덮어쓰지 않는다)", dump(db, "AAA") == before_a)
check("BBB 는 평소대로 적재(오늘 행 추가)", len(dump(db, "BBB")) == 60)
con = sqlite3.connect(db)
check("건너뛴 기록이 남는다", con.execute("SELECT reason FROM ohlcv_skips WHERE ticker='AAA'").fetchall() == [("extra:readjust_full_fetch_failed",)])
con.close()
out, asked = run(db, split)                     # 다음 실행: 전 기간 재수집이 된다
a = dump(db, "AAA")
check("다음 실행에서 다시 감지 → 전 기간 새 값 · 주식수 보존", "AAA 수정주가 재조정 감지" in out and {r[5] for r in a} == {NEW_A}
      and [r[8] for r in a[:59]] == [111] * 30 + [222] * 29, out)

print("[F] 5% 이하는 재조정이 아니다")
db = make_db()
out, asked = run(db, lambda code, d: int(OLD_A * 1.04) if code == "AAA" else CLOSE_B)
check("4% 어긋남 → 한 번만 요청 · ♻️ 없음", [x for x in asked if x[0] == "AAA"] == [("AAA", WINDOW_START)] and "♻️" not in out)
check("기준은 본 표와 같은 값(U.ADJ_TOL = 5%)", X.U.ADJ_TOL == 0.05)
con = sqlite3.connect(db)
check("빈 응답·표에 없는 종목은 False(예외 없음)", X.adjustment_detected(con, "ZZZ", frame("ZZZ", WINDOW_START, flat)) is False
      and X.adjustment_detected(con, "AAA", pd.DataFrame()) is False)
con.close()

print("[G] --tickers 길 — 지정 종목만 전 기간")
db = make_db(); before_b = dump(db, "BBB")
out, asked = run(db, split, tickers=["AAA", "NOPE"])
a = dump(db, "AAA")
check("AAA 만 한 번 요청(전 기간) · BBB 는 요청 없음", asked == [("AAA", first)], str(asked))
check("AAA 전 기간 새 값 · 기존 날짜 주식수 보존", {r[5] for r in a} == {NEW_A} and [r[8] for r in a[:59]] == [111] * 30 + [222] * 29)
check("BBB 는 손대지 않는다(행 수도 그대로)", dump(db, "BBB") == before_b)
check("보충표에 없는 종목은 건너뛴다고 알린다", "보충표 대상이 아닌 종목은 건너뜀: NOPE" in out, out)

print(f"\n✅ test_extra_ohlcv_readjust 통과 ({P}항목)")
