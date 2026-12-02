# -*- coding: utf-8 -*-
"""시세 수집의 예비 상장목록 경로 회귀(2026-12-02) — 임시 DB·가짜 목록만, 네트워크·운영 DB 미접촉.

사건: 2026-12-02 FDR StockListing 이 404 → universe_ohlcv 가 예비 목록(listing_cache)을 그대로 썼는데, 그 목록은
      전날 대형 트랙 단계가 마지막으로 저장한 것이라 코스닥 글로벌·영문 섞인 코드까지 KOSPI/KOSDAQ 로 들어 있었다.
      본 표(daily_ohlcv)에 148종목(보충표 136 + 신규 코드 12)이 섞여 보충표가 멈추고 wu 유니버스가 936 → 1,020 이 됐다.
계약:
  A. 예비 목록은 '본 표의 최근 증분 창(INCREMENTAL_WINDOW 거래일) 안에 행이 있는 종목'으로 좁힌다.
  B. 본 표에 한 번도 없던 종목(코스닥 글로벌·영문 코드·신규 상장)은 숫자 6자리여도 빠진다.
  C. 창보다 오래전에만 있던 종목(상장폐지 등)은 빠진다.
  D. 본 표가 없거나 비어 있으면 정상 경로의 코드 조건(숫자 6자리)만 적용한다.
  E. get_universe(): FDR 이 실패하면 좁힌 목록을 돌려주고 캐시는 덮어쓰지 않는다. KOSPI/KOSDAQ 밖 시장은 종전대로 제외.
  F. get_universe(): FDR 이 성공하면 이 경로를 타지 않는다(정상인 날 0-diff) — 종전 조건 그대로 거르고 캐시에 저장.
실행: python tests/test_universe_fallback.py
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


import universe_ohlcv as U  # noqa: E402

W = U.INCREMENTAL_WINDOW
tmp = tempfile.mkdtemp()
db = os.path.join(tmp, "ohlcv.db")
con = sqlite3.connect(db)
con.executescript(U.SCHEMA)
dates = [f"202611{d:02d}" for d in range(2, 2 + W + 3)]          # 창보다 3일 긴 달력
rows = [("005930", d) for d in dates] + [("000660", d) for d in dates[-2:]]   # 000660 은 최근 이틀만(창 안)
rows += [("111111", dates[0])]                                               # 창 밖(오래전)에만 있던 종목
con.executemany("INSERT INTO daily_ohlcv (ticker,date,close) VALUES (?,?,1)", rows)
con.commit(); con.close()

R = lambda code, market="KOSPI": {"code": code, "name": code, "market": market, "shares": 1, "marcap": 1}
CACHE = [R("005930"), R("000660"), R("111111"),
         R("196170", "KOSDAQ"),      # 코스닥 글로벌(대형 트랙이 KOSDAQ 로 저장) — 본 표에 없음
         R("0126Z0", "KOSDAQ"),      # 영문 섞인 신규 코드
         R("498150", "KOSDAQ"),      # 숫자 6자리지만 본 표에 없던 종목
         R("999999", "KONEX")]       # 시장 밖

print("── A~C. 본 표 최근 창으로 좁힌다")
kept, n_cut, basis = U.restrict_fallback_to_main([r for r in CACHE if r["market"] in ("KOSPI", "KOSDAQ")], db_path=db)
codes = [r["code"] for r in kept]
check("A1 창 안에 있던 종목은 남는다", codes == ["005930", "000660"], codes)
check("A2 뺀 수 = 4", n_cut == 4, n_cut)
check("A3 기준 설명에 창 길이", f"{W}거래일" in basis, basis)
check("B1 코스닥 글로벌·영문 코드 제외", "196170" not in codes and "0126Z0" not in codes)
check("B2 숫자 6자리여도 본 표에 없던 종목 제외", "498150" not in codes)
check("C1 창 밖에만 있던 종목 제외", "111111" not in codes)
check("A4 입력 목록은 그대로(새 목록을 돌려준다)", len(CACHE) == 7)

print("── D. 본 표가 없거나 비어 있으면 코드 조건만")
kept, n_cut, basis = U.restrict_fallback_to_main(CACHE[:6], db_path=os.path.join(tmp, "none.db"))
check("D1 DB 없음 → 숫자 6자리만", [r["code"] for r in kept] == ["005930", "000660", "111111", "196170", "498150"], [r["code"] for r in kept])
check("D2 기준 설명", "숫자 6자리" in basis, basis)
empty = os.path.join(tmp, "empty.db"); c2 = sqlite3.connect(empty); c2.executescript(U.SCHEMA); c2.commit(); c2.close()
kept, n_cut, _ = U.restrict_fallback_to_main(CACHE[:6], db_path=empty)
check("D3 빈 표 → 숫자 6자리만", n_cut == 1 and "0126Z0" not in [r["code"] for r in kept])

print("── E. get_universe: FDR 실패 → 좁힌 예비 목록")
import pandas as pd  # noqa: E402
SAVED = []
sys.modules["listing_cache"] = types.SimpleNamespace(
    load=lambda market="KRX": (CACHE, "2026-12-01 21:02:44"),
    save=lambda market, rows, source="fdr": SAVED.append((market, len(rows))) or True)


def fake_fdr(result):
    def listing(_m):
        if isinstance(result, Exception):
            raise result
        return result
    return types.SimpleNamespace(StockListing=listing)


U.DB_PATH = db
sys.modules["FinanceDataReader"] = fake_fdr(RuntimeError("HTTP Error 404: Not Found"))
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    out = U.get_universe()
log = buf.getvalue()
check("E1 좁힌 목록 2종목", [r["code"] for r in out] == ["005930", "000660"], [r["code"] for r in out])
check("E2 안내 줄에 [예비]·제외 수", "[예비] listing_cache(2026-12-01 21:02:44) 2종목" in log and "4종목 제외" in log, log)
check("E3 캐시를 덮어쓰지 않는다", SAVED == [], SAVED)
check("E4 돌려주는 칸", set(out[0]) == {"code", "name", "market", "shares", "marcap"}, set(out[0]))

print("── F. get_universe: FDR 성공 → 종전 그대로")
df = pd.DataFrame([{"Code": "005930", "Name": "A", "Market": "KOSPI", "Stocks": 10, "Marcap": 100},
                   {"Code": "777777", "Name": "N", "Market": "KOSDAQ", "Stocks": 5, "Marcap": 50},      # 본 표에 없는 신규 상장 → 포함
                   {"Code": "196170", "Name": "G", "Market": "KOSDAQ GLOBAL", "Stocks": 5, "Marcap": 50},
                   {"Code": "0126Z0", "Name": "Z", "Market": "KOSDAQ", "Stocks": 5, "Marcap": 50},
                   {"Code": "999999", "Name": "K", "Market": "KONEX", "Stocks": 5, "Marcap": 50}] +
                  [{"Code": f"{300000 + i}", "Name": "x", "Market": "KOSPI", "Stocks": 1, "Marcap": 1} for i in range(100)])
sys.modules["FinanceDataReader"] = fake_fdr(df)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    out = U.get_universe()
codes = [r["code"] for r in out]
check("F1 신규 상장(본 표에 없음)도 포함 — 좁히지 않는다", "777777" in codes and len(codes) == 102, len(codes))
check("F2 코스닥 글로벌·영문 코드·코넥스는 종전대로 제외", not ({"196170", "0126Z0", "999999"} & set(codes)))
check("F3 성공분을 캐시에 저장", SAVED == [("KRX", 102)], SAVED)
check("F4 예비 안내 줄 없음", "[예비]" not in buf.getvalue())

print(f"\n통과 {P}항목")
