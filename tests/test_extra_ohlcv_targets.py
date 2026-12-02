# -*- coding: utf-8 -*-
"""대형 보충표(daily_ohlcv_extra) 대상 선정 회귀(2026-10-07) — 임시 DB·가짜 상장목록만, 네트워크·운영 DB 미접촉.

사건: 상장목록 캐시 출처가 FDR 로 바뀌자 코스닥 글로벌·영문코드 136종목이 목록에서 빠져 보충 대상이 0 이 됐고,
      보충표가 10/02 에서 조용히 멈췄다(10/06·10/07 배치 '보충 대상 0종목').
계약:
  A. 상장목록에 있고 본 표에 없는 종목은 종전대로 대상(0-diff).
  B. 보충표에 이미 있는 종목은 상장목록에서 사라져도 계속 대상 — 시장·주식수는 표의 마지막 행에서.
  C. 본 표(daily_ohlcv)에 생긴 종목은 둘 중 어디에 있어도 빠진다(읽는 쪽 본 표 우선).
  D. 중복 없음 · 상장목록 캐시가 비어도 보충표 종목이 있으면 진행, 둘 다 없으면 종전처럼 멈춤.
  E. (2026-12-02 · D57) 기본값 ACCEPT_NEW_FROM_LISTING=False: 상장목록의 '새 대상'은 받지 않는다 — 보충표에 이미 있는 종목만,
     평소 날과 똑같이 표의 마지막 행 기준으로. 넓은 예비 목록인 날(FDR 404)에도 대상이 늘지 않는다. A~D 는 True 일 때의 계약.
실행: python tests/test_extra_ohlcv_targets.py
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


import extra_ohlcv as X  # noqa: E402

LISTING = [{"code": "005930", "market": "KOSPI", "shares": 10, "name": "A"},    # 본 표에 있음 → 대상 아님
           {"code": "0126Z0", "market": "KOSDAQ", "shares": 20, "name": "B"},   # 본 표에 없음 → 대상(①)
           {"code": "999999", "market": "KONEX", "shares": 1, "name": "C"}]     # 시장 밖 → 대상 아님
FAKE = {"rows": LISTING, "at": "2026-10-07 20:10"}
sys.modules["listing_cache"] = types.SimpleNamespace(load=lambda market="KRX": (FAKE["rows"], FAKE["at"]))

tmp = tempfile.mkdtemp()
db = os.path.join(tmp, "ohlcv.db")
con = sqlite3.connect(db)
con.executescript("CREATE TABLE daily_ohlcv (ticker TEXT, date TEXT, close INTEGER);")
con.executescript(X.SCHEMA)
con.executemany("INSERT INTO daily_ohlcv VALUES (?,?,?)", [("005930", "20261007", 1), ("000660", "20261007", 1)])
# 보충표 기존 종목: 196170(코스닥 글로벌, 목록에 없음) · 000660(본 표에 생김) · 0126Z0(목록에도 있음)
con.executemany(f"INSERT INTO {X.TABLE} (ticker,date,close,shares,market) VALUES (?,?,?,?,?)",
                [("196170", "20261001", 5, 111, "KOSDAQ"), ("196170", "20261002", 6, 222, "KOSDAQ"),
                 ("000660", "20261002", 7, 333, "KOSPI"), ("0126Z0", "20261002", 8, 444, "KOSDAQ")])
con.commit()


def targets():
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        out, at = X.target_tickers(con)
    return out, at, buf.getvalue()


print("[A·B·C·D] 대상 선정 — 새 대상을 받는 설정(ACCEPT_NEW_FROM_LISTING=True)")
X.ACCEPT_NEW_FROM_LISTING = True
out, at, log = targets()
codes = [r["code"] for r in out]
check("A. 목록에 있고 본 표에 없는 0126Z0 은 종전대로 대상(목록 행 그대로: 주식수 20)", "0126Z0" in codes and next(r for r in out if r["code"] == "0126Z0")["shares"] == 20)
check("B. 목록에서 빠진 보충표 종목 196170 도 대상 — 시장·주식수는 표의 마지막 행(KOSDAQ·222)",
      next((r for r in out if r["code"] == "196170"), None) == {"code": "196170", "market": "KOSDAQ", "shares": 222, "name": ""}, str(out))
check("C. 본 표에 생긴 000660(보충표에 있어도)·005930(목록에 있어도)은 빠진다", "000660" not in codes and "005930" not in codes)
check("시장 밖(KONEX)은 종전대로 제외 · 중복 없음 · 캐시 시각 전달", "999999" not in codes and len(codes) == len(set(codes)) == 2 and at == FAKE["at"])
check("구성 로그 한 줄(목록 1 + 기존 1)", "상장목록 기준 1종목 + 보충표 기존 1종목" in log, log)

print("[E] 기본값(False) — 보충표를 묶어 둔다")
X.ACCEPT_NEW_FROM_LISTING = False
con.execute(f"DELETE FROM {X.TABLE} WHERE ticker='0126Z0'"); con.commit()      # 0126Z0 을 '목록에만 있는 새 대상'으로
out, at, log = targets()
check("E1 새 대상 0126Z0 은 받지 않는다 · 보충표 종목 196170 만", [r["code"] for r in out] == ["196170"], str(out))
check("E2 보충표 종목은 표의 마지막 행 기준(평소 날과 같음)", out[0] == {"code": "196170", "market": "KOSDAQ", "shares": 222, "name": ""}, str(out))
check("E3 로그에 받지 않은 수", "상장목록 기준 0종목 + 보충표 기존 1종목" in log and "새 대상 1종목은 받지 않음" in log, log)
FAKE["rows"] = LISTING + [{"code": "196170", "market": "KOSDAQ", "shares": 999, "name": "G"}]   # 넓은 예비 목록에 보충표 종목이 들어 있는 날
out, at, log = targets()
check("E4 목록에 보충표 종목이 있어도 표 기준 그대로(주식수 222) · 대상 수 그대로", [(r["code"], r["shares"]) for r in out] == [("196170", 222)], str(out))
FAKE["rows"] = [r for r in LISTING if r["code"] != "0126Z0"]                                # 평소 날: 새 대상 없음
out, at, log = targets()
check("E5 평소 날 로그는 종전 그대로(덧붙는 말 없음)", log.strip() == "대상 구성: 상장목록 기준 0종목 + 보충표 기존 1종목", log)
check("E6 기본값은 False", __import__("importlib").reload(X).ACCEPT_NEW_FROM_LISTING is False)
X.ACCEPT_NEW_FROM_LISTING = True
con.execute(f"INSERT INTO {X.TABLE} (ticker,date,close,shares,market) VALUES ('0126Z0','20261002',8,444,'KOSDAQ')"); con.commit()
FAKE["rows"] = LISTING

print("[D] 목록이 비었을 때")
FAKE["rows"] = None
out, at, log = targets()
check("상장목록 캐시가 비어도 보충표 종목으로 진행(196170·0126Z0)", sorted(r["code"] for r in out) == ["0126Z0", "196170"])
con.execute(f"DELETE FROM {X.TABLE}"); con.commit()
try:
    with contextlib.redirect_stdout(io.StringIO()):
        X.target_tickers(con)
    stopped = False
except SystemExit:
    stopped = True
check("둘 다 없으면 종전처럼 멈춤(SystemExit)", stopped)
FAKE["rows"] = LISTING

print("[배선] 배치")
bat = open(REPO / "run_all_and_diversify.bat", encoding="utf-8", errors="replace").read()
check("배치가 extra_ohlcv.py 를 부른다", "python extra_ohlcv.py" in bat)
con.close()
print(f"\n{P}개 통과")
