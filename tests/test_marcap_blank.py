# -*- coding: utf-8 -*-
"""상장목록의 시총 칸이 빈 채로 온 날의 대비 + KIS 토큰 요청 재시도 회귀(2026-12-05) — 가짜 목록·임시 DB만, 네트워크 미접촉.

사건: 12/03·12/04 배치 시간에 받은 FDR 상장목록의 시총(Marcap)이 전부 비어 있었다(주식 수는 정상).
  ① 스크리너 '시총 상위 10 외국인 수급'이 엉뚱한 10종목(CJ제일제당·CJ·BGF리테일 …)으로 계산돼 외인 점수 +2/+1 → 0
  ② 대형 트랙 유니버스 '유효 0개' → 이틀 0행 적재 ③ 12/04 20:16 KIS 토큰 요청 한 번이 시간 초과 → 그날 수급 통째로 빠짐.
계약:
  A. fill_marcap: 멀쩡한 시총은 그대로 · 빈 것만 목록 종가×주식수 → ohlcv.db 최신 종가(본 표 우선, 보충표 포함) → 못 채우면 None.
     빈 것이 있었으면 그날 표식 파일에 단계별로 적는다.
  B. 스크리너 proxy: 시총이 멀쩡하면 종전과 같은 목록(0-diff) · 비어도 같은 목록 · 다 못 채우거나 목록이 404 면
     저장해 둔 대형 목록(최근 run)의 주식수×최신 종가(2026-12-15) → 그것도 없으면 내장 목록.
  C. 대형: 목록의 시총이 비어도 채워진다 · 유효 종목이 적재 개수 미만이면 적재하지 않고 종료코드 1.
  D. KIS 토큰: 접속 실패는 기다렸다 다시(정해진 횟수) · 다 실패하면 예외 · 서버가 답한 경우(1분 제한 포함)는 종전 그대로.
  E. 텔레그램: 다 채운 날은 ⚠️ 없는 안내 한 줄 · 못 채운 것이 있으면 ⚠️.
실행: python tests/test_marcap_blank.py
"""
import contextlib
import io
import json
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
import listing_cache as LC  # noqa: E402

tmp = tempfile.mkdtemp()
LC.MARCAP_FLAG = os.path.join(tmp, "flag.json")
db = os.path.join(tmp, "ohlcv.db")
con = sqlite3.connect(db)
con.executescript("CREATE TABLE daily_ohlcv (ticker TEXT, date TEXT, close INTEGER, shares INTEGER);"
                  "CREATE TABLE daily_ohlcv_extra (ticker TEXT, date TEXT, close INTEGER, shares INTEGER);")
con.executemany("INSERT INTO daily_ohlcv VALUES (?,?,?,?)",
                [("000010", "20261203", 999, 10), ("000010", "20261204", 100, 10), ("000020", "20261204", 50, 10)])
con.executemany("INSERT INTO daily_ohlcv_extra VALUES (?,?,?,?)",
                [("000030", "20261204", 70, 5), ("000010", "20261204", 1, 1)])      # 000010 은 본 표가 이긴다
con.commit(); con.close()
NAN = float("nan")

print("── A. fill_marcap")
out, info = LC.fill_marcap(["000010", "000020"], [5000.0, 7000], [1, 1], [1, 1], step="t", ohlcv_db=db)
check("A1 멀쩡한 값은 그대로 · 표식 없음", out == [5000.0, 7000.0] and info["n_blank"] == 0 and not os.path.exists(LC.MARCAP_FLAG), (out, info))
out, info = LC.fill_marcap(["000010", "000020", "000030", "000040"], [NAN, 0, None, "x"],
                           [200, NAN, None, None], [3, 4, None, 8], step="s1", ohlcv_db=db)
check("A2 목록 종가×주식수 먼저", out[0] == 600 and info["n_listing"] == 1, out)
check("A3 목록 종가가 없으면 DB 최신 종가 × 목록 주식수", out[1] == 50 * 4, out)
check("A4 주식수도 없으면 DB 주식수 · 보충표 종목도 찾는다", out[2] == 70 * 5 and info["n_db"] == 2, (out, info))
check("A5 어디에도 없으면 None", out[3] is None and info["n_left"] == 1 and info["n_blank"] == 4, (out, info))
check("A6 본 표가 보충표를 이긴다(최신일 종가)", LC.latest_close_shares(db)["000010"] == (100, 10), LC.latest_close_shares(db))
LC.fill_marcap(["000010"], [NAN], [10], [2], step="s2", ohlcv_db=db)
steps = LC.marcap_blank_today()
check("A7 표식 파일에 단계별로 쌓인다", set(steps) == {"s1", "s2"} and steps["s1"]["n_left"] == 1, steps)
check("A8 다른 날짜로 물으면 없음", LC.marcap_blank_today(today="19990101") == {})
LC.fill_marcap(["000010"], [NAN], [10], [2], step="s3", ohlcv_db=db, note=False)
check("A9 note=False 면 안 적는다", "s3" not in LC.marcap_blank_today())

print("── B. 스크리너 proxy")
import screener_fdr_v2_6 as S  # noqa: E402

cfg = dict(S.MARKET_CONFIG["kospi"]); N = len(cfg["proxy_fallback"])
names = [f"종목{i:02d}" for i in range(30)]
base = pd.DataFrame({"Code": [f"{100000 + i * 10:06d}" for i in range(30)], "Name": names,
                     "Close": [1000 + i for i in range(30)], "Stocks": [(i * 7) % 30 + 1 for i in range(30)]})
base["Marcap"] = base["Close"] * base["Stocks"]


def pick(df):
    S.fdr = types.SimpleNamespace(StockListing=lambda _m: df)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        r = S._get_foreign_flow_proxy_tickers(cfg, limit=N)
    return r, buf.getvalue()


def old_pick(df):                      # 고치기 전 논리(시총 큰 순서)
    rows = sorted(((float(r.Marcap), r.Code, r.Name) for r in df.itertuples()), reverse=True)
    return [(c, n) for _, c, n in rows[:N]]


LC.OHLCV_DB = db
LC.HISTORY_DB = os.path.join(tmp, "none.db")      # 운영 history.db 를 읽지 않게
good, log = pick(base)
check("B1 시총이 멀쩡하면 종전과 같은 목록(0-diff) · 경고 없음", good == old_pick(base) and "비어 있음" not in log, (good[:3], log))
blank = base.assign(Marcap=NAN)
got, log = pick(blank)
check("B2 시총이 전부 비어도 같은 목록(종가×주식수)", got == good, got[:3])
check("B3 로그에 비어 있음 줄", "시총 칸 30/30개 비어 있음" in log, log)
zero = base.assign(Marcap=0)
check("B4 시총이 전부 0 이어도 같은 목록", pick(zero)[0] == good)
none, log = pick(base.assign(Marcap=NAN, Close=NAN, Stocks=NAN))
check("B5 다 못 채우고 저장해 둔 대형 목록도 없으면 내장 목록", none == cfg["proxy_fallback"][:N] and "내장 리스트 사용" in log, (none[:3], log))

# [2026-12-15] 상장목록이 404 인 날: 저장해 둔 대형 목록(최근 run) 주식수 × 최신 종가로 상위를 뽑는다
hdb = os.path.join(tmp, "history.db")
con = sqlite3.connect(hdb)
con.execute("CREATE TABLE large_universe (run_id TEXT, ticker TEXT, name TEXT, marcap REAL, stocks REAL, market TEXT)")
U = [(f"{300000 + i * 10:06d}", f"회사{i:02d}", 1000.0 + i, 10.0, "kospi") for i in range(15)]
U += [("000010", "가나", 1.0, 50.0, "kospi"),        # 종가 100 × 50주 = 5,000 → 저장된 시총(1)이 아니라 다시 계산한 값으로 1위
      ("000030", "다라", 1.0, 60.0, "kospi"),        # 보충표 종가 70 × 60주 = 4,200 → 2위
      ("300005", "우선주", 9e9, 10.0, "kospi"), ("300990", "무슨금융", 9e9, 10.0, "kospi"), ("400000", "코스닥사", 9e9, 10.0, "kosdaq")]
con.executemany("INSERT INTO large_universe VALUES ('20261204',?,?,?,?,?)", U)
con.execute("INSERT INTO large_universe VALUES ('20261203','500000','옛날것',9e9,10,'kospi')")
con.commit(); con.close()


def down():
    def boom(_m):
        raise RuntimeError("HTTP Error 404: Not Found")
    S.fdr = types.SimpleNamespace(StockListing=boom)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        r = S._get_foreign_flow_proxy_tickers(cfg, limit=N)
    return r, buf.getvalue()


check("B6 404 이고 대형 목록도 없으면 내장 목록", down()[0] == cfg["proxy_fallback"][:N])
LC.HISTORY_DB = hdb
got, log = down()
check("B7 404 면 저장해 둔 대형 목록으로 — 최신 종가×주식수 순(본 표·보충표)", [t for t, _ in got[:2]] == ["000010", "000030"] and len(got) == N, got)
check("B8 최근 run 만 · 우선주·금융·다른 시장은 빠진다", not {"500000", "300005", "300990", "400000"} & {t for t, _ in got}, got)
check("B9 종가가 없는 종목은 저장된 시총 순", [t for t, _ in got[2:4]] == ["300140", "300130"], got)
check("B10 로그에 어느 목록인지", "저장해 둔 대형 목록(20261204)" in log and "내장 리스트" not in log, log)
check("B11 목록이 정상인 날은 이 길을 안 탄다(0-diff)", pick(base) == (good, pick(base)[1]) and "예비 구성" not in pick(base)[1])

print("── C. 대형 유니버스")
import large_universe as LU  # noqa: E402

SAVED = []
LC_save, LC.save = LC.save, (lambda market, rows, source="fdr": SAVED.append((market, rows)) or True)
big = pd.DataFrame({"Code": [f"{200000 + i:06d}" for i in range(120)], "Name": [f"n{i}" for i in range(120)],
                    "Close": [100 + i for i in range(120)], "Stocks": [1000] * 120, "Marcap": [NAN] * 120})
sys.modules["FinanceDataReader"] = types.SimpleNamespace(StockListing=lambda _m: big)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    lst = LU.fetch_listing()
check("C1 빈 시총이 채워진다(두 시장 240행 전부 양수)", len(lst) == 240 and (lst["marcap"] > 0).all(), lst["marcap"].head().tolist())
check("C2 채운 값 = 종가×주식수", float(lst["marcap"].iloc[5]) == 105 * 1000)
check("C3 캐시에도 채운 시총을 저장", len(SAVED) == 2 and all(r["marcap"] > 0 for _, rows in SAVED for r in rows))
check("C4 로그에 비어 있음 줄", "시총 칸 120/120개 비어 있음" in buf.getvalue(), buf.getvalue()[-200:])
uni = LU.build_universe(lst)
check("C5 유니버스가 0행이 아니다(중복 제거 뒤 120)", len(uni) == 120, len(uni))
calls = []
LU.save_csv = lambda *a, **k: calls.append("csv"); LU.save_db = lambda *a, **k: calls.append("db")
LU.fetch_listing = lambda: lst.assign(marcap=NAN)                    # 끝내 시총이 없는 날
old_argv, sys.argv = sys.argv, ["large_universe.py", "--run-id", "20261204", "--db", os.path.join(tmp, "h.db")]
code = None
with contextlib.redirect_stdout(io.StringIO()):
    try:
        LU.main()
    except SystemExit as e:
        code = e.code
check("C6 유효 종목 < 적재 개수 → 종료코드 1 · 아무것도 적재 안 함", code == 1 and calls == [], (code, calls))
LU.fetch_listing = lambda: lst.assign(marcap=1.0)
sys.argv = ["large_universe.py", "--run-id", "20261204", "--db", os.path.join(tmp, "h.db"), "--store-top", "100"]
with contextlib.redirect_stdout(io.StringIO()):
    LU.main()
check("C7 유효 종목이 충분하면 종전대로 적재", calls == ["csv", "db"], calls)
sys.argv = old_argv; LC.save = LC_save

print("── D. KIS 토큰 요청 재시도")
import requests  # noqa: E402
import kis_flows as K  # noqa: E402

SLEEPS = []
K.time = types.SimpleNamespace(sleep=lambda s: SLEEPS.append(s), time=lambda: 1000.0)
K.load_cached_token = lambda path=None: None
K.save_token = lambda *a, **k: None


class R:
    def __init__(self, j, text="", status=200):
        self._j, self.text, self.status_code = j, text or json.dumps(j), status

    def json(self):
        return self._j


def run_token(seq):
    it = iter(seq); SLEEPS.clear()

    def post(*a, **k):
        x = next(it)
        if isinstance(x, Exception):
            raise x
        return x
    old = requests.post; requests.post = post
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            return K.get_token("k", "s")
    finally:
        requests.post = old


TO = requests.exceptions.ConnectTimeout("t")
check("D1 시간 초과 두 번 뒤 성공", run_token([TO, TO, R({"access_token": "T"})]) == "T" and SLEEPS == list(K.TOKEN_NET_WAITS[:2]), SLEEPS)
check("D2 한 번에 성공하면 기다림 없음", run_token([R({"access_token": "T"})]) == "T" and SLEEPS == [])
try:
    run_token([TO] * (len(K.TOKEN_NET_WAITS) + 1)); raised = False
except requests.exceptions.RequestException:
    raised = True
check("D3 정해진 횟수를 다 쓰면 예외(종전처럼 단계 실패)", raised and SLEEPS == list(K.TOKEN_NET_WAITS), SLEEPS)
check("D4 1분 제한은 종전대로 65초 뒤 한 번 더",
      run_token([R({}, "EGW00133 1분당 1회"), R({"access_token": "T"})]) == "T" and SLEEPS == [65], SLEEPS)
try:
    run_token([R({}, "invalid appkey", 401)]); raised = False
except RuntimeError:
    raised = True
check("D5 서버가 거부한 경우는 다시 걸지 않고 종전대로 실패", raised and SLEEPS == [])

print("── E. 텔레그램 줄")
import notify_telegram as NT  # noqa: E402


def lines_with(steps):
    old = LC.marcap_blank_today; LC.marcap_blank_today = lambda today=None: steps
    try:
        return [x for x in NT._freshness_warnings() if "시총 칸" in x]
    finally:
        LC.marcap_blank_today = old


a = lines_with({"screener:KOSPI": {"n_blank": 935, "n_left": 0}, "large:KOSDAQ": {"n_blank": 1837, "n_left": 0}})
check("E1 다 채운 날: ⚠️ 없는 안내 한 줄(첫 줄 '이상 없음' 유지)", len(a) == 1 and "⚠️" not in a[0] and "1837종목" in a[0], a)
b = lines_with({"large:KOSPI": {"n_blank": 935, "n_left": 12}})
check("E2 못 채운 것이 있으면 ⚠️", len(b) == 1 and b[0].startswith("⚠️") and "12종목" in b[0], b)
check("E3 표식이 없으면 줄 없음", lines_with({}) == [])

print(f"\n통과 {P}항목")
