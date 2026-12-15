# -*- coding: utf-8 -*-
"""대형 유니버스의 예비 상장목록 경로 — 종가 채우기 회귀(2026-12-15). 임시 DB·가짜 목록만, 네트워크·운영 DB·예비 캐시 미접촉.

사건: 2026-12-15 FDR StockListing 이 404 → large_universe 예비 경로가 본 표(daily_ohlcv) 종가만 읽어, 보충표(daily_ohlcv_extra)에만
      있는 종목이 종가 빈칸·전날 시총으로 적재됐다(상위 500 중 52종목 · 상위 300 에서 1종목 뒤바뀜).
계약:
  A. 본 표에 없는 종목은 보충표의 '본 표 최신일과 같은 날' 종가로 채운다. 겹치면 본 표가 이긴다.
  B. 보충표가 없거나 그날 행이 없으면 종전과 같다(종가 빈칸 · 캐시 시총 유지).
  C. fetch_listing(): 목록이 404 면 채운 종가×주식수가 시총이 되고 예비 캐시는 덮어쓰지 않는다.
  D. fetch_listing(): 목록이 정상이면 이 경로를 타지 않는다(평소 날 0-diff).
실행: python tests/test_large_fallback_close.py
"""
import contextlib
import io
import os
import sqlite3
import sys
import tempfile
import types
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


import pandas as pd  # noqa: E402
import large_universe as L  # noqa: E402
import listing_cache as LC  # noqa: E402

TMP = Path(tempfile.mkdtemp())
MAIN = [("000010", "20261214", 90), ("000010", "20261215", 100), ("000020", "20261215", 200)]


def mkdb(name, extra):
    p = TMP / name
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE daily_ohlcv(ticker, date, close)")
    c.executemany("INSERT INTO daily_ohlcv VALUES(?,?,?)", MAIN)
    if extra is not None:
        c.execute("CREATE TABLE daily_ohlcv_extra(ticker, date, close)")
        c.executemany("INSERT INTO daily_ohlcv_extra VALUES(?,?,?)", extra)
    c.commit(); c.close()
    return p


def quiet(fn, *a):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a)


base = {"000010": 100, "000020": 200}
good = mkdb("good.db", [("000030", "20261214", 250), ("000030", "20261215", 300), ("000010", "20261215", 999)])
px, last = quiet(L._fallback_closes, good)
check("A1 보충표의 같은 날 종가로 채운다", px.get("000030") == 300, px)
check("A2 겹치면 본 표가 이긴다", px["000010"] == 100, px)
check("A3 기준일 = 본 표 최신일", last == "20261215", last)
check("B1 보충표가 없으면 종전과 같다", quiet(L._fallback_closes, mkdb("none.db", None)) == (base, "20261215"))
check("B2 보충표가 낡았으면 그 값은 안 쓴다", quiet(L._fallback_closes, mkdb("old.db", [("000030", "20261214", 250)])) == (base, "20261215"))

# ── fetch_listing: 가짜 FDR · 가짜 캐시 · 임시 DB 로 묶는다 ──
saved = []
LC.save = lambda market, rows, source="fdr": saved.append(market) or True
LC.load = lambda market="KRX": ([
    {"code": c, "name": c, "market": market, "shares": 10, "marcap": 7, "sector": ""}
    for c in (("000010", "000030") if market == "KOSPI" else ("000020", "000040"))], "2026-12-14 20:39:08")
real, calls = L._fallback_closes, []
L._fallback_closes = lambda _p: calls.append(1) or real(good)
fdr = types.ModuleType("FinanceDataReader"); sys.modules["FinanceDataReader"] = fdr


def boom(_m):
    raise RuntimeError("HTTP Error 404: Not Found")


fdr.StockListing = boom
d = quiet(L.fetch_listing).set_index("ticker")
check("C1 보충표 종목의 종가·시총이 그날 값", d.loc["000030", "close"] == 300 and d.loc["000030", "marcap"] == 3000, d)
check("C2 본 표 종목은 종전 그대로", d.loc["000010", "marcap"] == 1000 and d.loc["000020", "marcap"] == 2000, d)
check("C3 어디에도 없는 종목은 빈칸·캐시 시총", pd.isna(d.loc["000040", "close"]) and d.loc["000040", "marcap"] == 7, d)
check("C4 예비 캐시를 덮어쓰지 않는다", saved == [], saved)

calls.clear()
fdr.StockListing = lambda m: pd.DataFrame({
    "Code": [f"{i:06d}" for i in range(120)], "Name": ["n"] * 120, "Marcap": range(1, 121), "Stocks": [1] * 120, "Close": range(1, 121)})
d = quiet(L.fetch_listing)
check("D1 목록이 정상이면 예비 경로를 안 탄다", calls == [] and len(d) == 240 and saved == ["KOSPI", "KOSDAQ"], (calls, len(d), saved))
check("D2 목록 값 그대로", (d["close"].tolist()[:120] == list(range(1, 121))) and (d["marcap"].tolist()[:120] == list(range(1, 121))))

print(f"\n대형 예비 경로 종가 {P}항목 통과")
