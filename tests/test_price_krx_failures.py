# -*- coding: utf-8 -*-
"""시세 전량 실패 · KRX 이상 화면(이슈 #18-1 · #18-2 · #17-5 ②③) — 가짜 시세 서버·가짜 KRX 응답만. 네트워크·운영 DB 는 건드리지 않는다.

계약:
  A. universe_ohlcv: 시세를 받은 종목이 90% 밑이면 종료코드 3 · 받은 행은 적재 · 있던 행은 그대로 · 시험·지정 실행은 종전대로 0.
  B. fetch_valuation: 두 시장 0 · 한 시장 2 · 하나도 못 받음 3 · 까닭 한 마디(점검 화면 · HTTP · 접속 실패 · 빈 표 · 값이 비어 있음) ·
     결과 파일 · 요청 수는 그대로 · 불러오기 단계의 오류는 긴 오류 글 대신 한 줄.
  C. market_flows_obs: 자식이 죽어도 까닭이 남는다('종료코드 0' 이 아님) · 종료코드는 늘 0.
실행: python tests/test_price_krx_failures.py   (다른 폴더의 코드를 시험하려면 환경 변수 SF_ROOT)
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
REPO = Path(os.environ.get("SF_ROOT") or Path(__file__).resolve().parent.parent).resolve()
fails = 0


def check(name, cond, info=""):
    global fails
    try:
        ok = bool(cond() if callable(cond) else cond)
    except Exception as e:
        ok, info = False, f"{type(e).__name__}: {e}"
    print(("  ✓ " if ok else "  ✗ ") + name + ("" if ok else f"  ({str(info)[:160]})"))
    fails += not ok


ENV = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "MPLBACKEND": "Agg"}
run = lambda args, cwd, **e: subprocess.run([sys.executable] + args, cwd=cwd, env={**ENV, **e}, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)

# ─────────────────────────────────────────── A
FDR = '''import os
import pandas as pd
N, BAD, HOW = 120, int(os.environ["T_BAD"]), os.environ["T_HOW"]
def StockListing(m):
    return pd.DataFrame({"Code": [f"{i:06d}" for i in range(N)], "Name": "n", "Market": "KOSPI", "Stocks": 1000, "Marcap": 1e9, "Close": 100})
def DataReader(code, start, end=None):
    if int(code) < BAD:
        if HOW == "raise": raise ConnectionError("fake server down")
        if HOW == "none": return pd.DataFrame()
    ix = pd.to_datetime(["2099-01-05", "2099-01-06"])[:1 if int(code) < BAD else 2]      # HOW == "old": 어제까지만 온다
    return pd.DataFrame({"Open": 100, "High": 110, "Low": 90, "Close": 100 + int(code) % 7, "Volume": 10, "Change": 0.0}, index=ix)
'''


def price(a):
    bad, how, extra = a
    t = Path(tempfile.mkdtemp(prefix="px_"))
    try:
        w = t / "repo"; w.mkdir(); (t / "dh-q7m3k-data").mkdir()
        for f in ("universe_ohlcv.py", "listing_cache.py", "naver_count_fix.py"):
            shutil.copy2(REPO / f, w)
        (w / "FinanceDataReader.py").write_text(FDR, encoding="utf-8")
        env = {"T_HOW": how, "DH_DATA_DIR": str(t / "dh-q7m3k-data")}
        run(["universe_ohlcv.py"], w, T_BAD="0", **env)                      # 어제까지 정상으로 쌓인 DB
        db = t / "dh-q7m3k-data" / "ohlcv.db"
        c = sqlite3.connect(db); c.execute("DELETE FROM daily_ohlcv WHERE date='20990106'"); c.commit(); before = c.execute("SELECT COUNT(*) FROM daily_ohlcv").fetchone()[0]; c.close()
        p = run(["universe_ohlcv.py"] + extra, w, T_BAD=str(bad), **env)
        c = sqlite3.connect(db); n = dict(c.execute("SELECT date, COUNT(*) FROM daily_ohlcv GROUP BY date")); c.close()
        return {"rc": p.returncode, "before": before, "n": n, "out": p.stdout + p.stderr}
    finally:
        shutil.rmtree(t, ignore_errors=True)


KP = {"정상": (0, "raise", []), "전부 오류": (120, "raise", []), "전부 빈 응답": (120, "none", []), "5% 실패": (6, "raise", []), "15% 실패": (18, "raise", []),
      "꼭 90%": (12, "raise", []), "90% 바로 밑": (13, "raise", []), "일부만 어제까지": (40, "old", []), "5%만 어제까지": (6, "old", []),
      "지정 실행": (120, "raise", ["--tickers", "000001,000002"]), "백필": (120, "raise", ["--backfill", "--years", "1"]), "시험 실행": (120, "raise", ["--limit", "5"])}

# ─────────────────────────────────────────── B
STUB = r'''
import json, os, runpy, sys
sys.path.insert(0, os.environ["T_REPO"])
import requests
MODE = json.loads(os.environ["T_MODE"]); N = [0]
class R:
    def __init__(s, code, text): s.status_code, s.text, s.content, s.cookies = code, text, text.encode(), {}
    def json(s):
        try: return json.loads(s.text)
        except ValueError as e: raise requests.exceptions.JSONDecodeError("Expecting value", s.text, 0)
def fake(self, method, url, **k):
    N[0] += 1; d = k.get("data") or {}
    mk = {"STK": "kospi", "KSQ": "kosdaq"}.get(d.get("mktId"), "?"); m = MODE.get(mk, "ok")
    if m == "old": m = "empty" if d.get("trdDd") == "20990106" else "ok"
    if m == "503first": m = "503" if d.get("trdDd") == "20990106" else "empty"
    if m == "conn": raise requests.exceptions.ConnectionError("down")
    if m == "html": return R(200, "<html>점검</html>")
    if m == "503": return R(503, "x")
    if m == "empty": return R(200, '{"output": []}')
    z = m == "zero"
    return R(200, json.dumps({"output": [{"ISU_SRT_CD": f"{i:06d}", "ISU_CD": "x", "ISU_ABBRV": "n", "ISU_ABBRV_STR": "n", "TDD_CLSPRC": "1,000", "FLUC_TP_CD": "1", "CMPPREVDD_PRC": "0", "FLUC_RT": "0",
        "EPS": "0" if z else "100", "PER": "0" if z else "10.0", "BPS": "0" if z else "2,000", "PBR": "0" if z else f"0.{i:02d}", "DPS": "0", "DVD_YLD": "0.00"} for i in range(1, 21)]}))
requests.Session.request = fake
if os.environ.get("T_IMPORT"):
    import types
    k = types.ModuleType("krx_public")
    def boom(): raise requests.exceptions.JSONDecodeError("Expecting value", "<html>", 0)
    k.load_stock = boom; k.watch = k.reason = None; sys.modules["krx_public"] = k
sys.argv = ["fetch_valuation.py", "--date", "20990106"]
try:
    runpy.run_path(os.path.join(os.environ["T_REPO"], "fetch_valuation.py"), run_name="__main__")
finally:
    print("REQUESTS", N[0]); assert requests.Session.request is fake
'''


def val(a):
    mode, imp = a
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        if mode.get("blocklogs"):
            (Path(d) / "logs").write_text("x")
        p = run(["-c", STUB], d, T_REPO=str(REPO), T_MODE=json.dumps(mode), **({"T_IMPORT": "1"} if imp else {}))
        f = Path(d) / "logs" / "valuation_status.json"
        return {"rc": p.returncode, "out": p.stdout, "err": p.stderr, "files": {x.name: x.read_bytes() for x in Path(d).glob("valuation_*.csv")},
                "st": json.loads(f.read_text(encoding="utf-8")) if f.exists() else None, "n": int(p.stdout.rsplit("REQUESTS", 1)[1]) if "REQUESTS" in p.stdout else -1}


both = lambda m: ({"kospi": m, "kosdaq": m}, False)
KV = {"정상": both("ok"), "결과 파일 못 씀": ({"kospi": "ok", "kosdaq": "ok", "blocklogs": 1}, False), "점검": both("html"), "503": both("503"), "접속": both("conn"), "빈 표": both("empty"), "0뿐": both("zero"),
      "코스닥만 점검": ({"kospi": "ok", "kosdaq": "html"}, False), "코스닥만 앞 날짜": ({"kospi": "ok", "kosdaq": "old"}, False), "불러오기": ({}, True), "첫날만 503": both("503first")}

# ─────────────────────────────────────────── C
WORK = r'''
import os, sys, time, json
sys.path.insert(0, os.environ["T_REPO"]); time.sleep = lambda s: None
import requests
class R:
    status_code = 200; text = "<html>점검</html>"; content = b"x"; cookies = {}
    def json(s): raise requests.exceptions.JSONDecodeError("Expecting value", "<", 0)
requests.Session.request = lambda self, m, u, **k: R()
import market_flows_obs as m
m.worker(5, "x.db")
'''


def flow_worker(_):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        p = run(["-c", WORK], d, T_REPO=str(REPO))
        ln = next((x for x in p.stdout.splitlines() if x.startswith("STATUS ")), "STATUS {}")
        return json.loads(ln[7:])


def flow_main(_):
    t = Path(tempfile.mkdtemp(prefix="mf_"))
    try:
        w = t / "repo"; (w / "docs").mkdir(parents=True); (t / "dh-q7m3k-data").mkdir()
        shutil.copy2(REPO / "market_flows_obs.py", w)
        (w / "krx_public.py").write_text("watch = reason = None\ndef load_stock():\n    raise ValueError('not json')\n", encoding="utf-8")
        c = sqlite3.connect(t / "dh-q7m3k-data" / "market_flows_10y.db")
        c.execute("CREATE TABLE investor_daily(market TEXT, date TEXT, investor TEXT, buy_val INT, sell_val INT, net_val INT, buy_qty INT, sell_qty INT, net_qty INT, is_aggregate INT, fetched_at TEXT, source TEXT, PRIMARY KEY(market,date,investor))")
        c.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)"); c.commit(); c.close()
        p = run(["market_flows_obs.py"], w)
        f = w / "docs" / "market_flows_obs.json"
        return p.returncode, p.stdout, json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    finally:
        shutil.rmtree(t, ignore_errors=True)


with ThreadPoolExecutor(8) as ex:                                            # 서로 독립 — 함께 돌린다
    fp = {k: ex.submit(price, v) for k, v in KP.items()}; fv = {k: ex.submit(val, v) for k, v in KV.items()}
    f1, f2 = ex.submit(flow_worker, 0), ex.submit(flow_main, 0)
    P = {k: v.result() for k, v in fp.items()}; V = {k: v.result() for k, v in fv.items()}; FW, FM = f1.result(), f2.result()

print("A. 시세 본표")
check("정상 → 0 · 오늘 행 120", P["정상"]["rc"] == 0 and P["정상"]["n"].get("20990106") == 120, P["정상"])
for k in ("전부 오류", "전부 빈 응답"):
    check(f"{k} → 3 · 한 줄 안내 · 있던 행은 그대로", P[k]["rc"] == 3 and "0/120" in P[k]["out"] and sum(P[k]["n"].values()) == P[k]["before"], P[k]["rc"])
check("15% 실패 → 3 · 받은 종목은 적재", P["15% 실패"]["rc"] == 3 and P["15% 실패"]["n"].get("20990106") == 102, P["15% 실패"]["rc"])
check("5% 실패 → 0", P["5% 실패"]["rc"] == 0 and P["5% 실패"]["n"].get("20990106") == 114, P["5% 실패"]["rc"])
check("경계: 꼭 90% → 0 · 바로 밑 → 3", (P["꼭 90%"]["rc"], P["90% 바로 밑"]["rc"]) == (0, 3), (P["꼭 90%"]["rc"], P["90% 바로 밑"]["rc"]))
check("응답은 다 왔는데 120종목 중 40종목이 어제까지만 → 3 · 5% 면 0", (P["일부만 어제까지"]["rc"], P["5%만 어제까지"]["rc"]) == (3, 0) and P["일부만 어제까지"]["n"].get("20990106") == 80, (P["일부만 어제까지"]["rc"], P["5%만 어제까지"]["rc"]))
check("시험(--limit)·지정(--tickers)·백필 실행은 종전대로 0", all(P[k]["rc"] == 0 for k in ("시험 실행", "지정 실행", "백필")), [P[k]["rc"] for k in ("시험 실행", "지정 실행", "백필")])

print("B. 가치 자료")
v = V["정상"]
check("정상 → 0 · 두 파일 · 요청 2번(늘지 않음)", v["rc"] == 0 and sorted(v["files"]) == ["valuation_kosdaq_20990106.csv", "valuation_kospi_20990106.csv"] and v["n"] == 2, (v["rc"], v["n"], v["err"][-200:]))
check("정상 → 결과 파일에 두 시장 모두 그날", lambda: v["st"] == {"run_id": "20990106", "markets": {"kospi": {"used": "20990106", "why": ""}, "kosdaq": {"used": "20990106", "why": ""}}}, v["st"])
WANT = "\ufeffticker,PBR,PER,DIV,BPS,EPS\n" + "".join(f"{i:06d},{round(i / 100, 2)},10.0,0.0,2000,100\n" for i in range(1, 21))
norm = lambda b: b.decode("utf-8").replace("\r\n", "\n")
check("정상 → 파일 내용이 글자 그대로(20행 · 칸 순서 · 소수 자리)", all(norm(x) == WANT for x in v["files"].values()) and len(v["files"]) == 2, norm(next(iter(v["files"].values()), b""))[:120])
check("결과 파일을 못 써도 → 0 · 가치 파일은 그대로", V["결과 파일 못 씀"]["rc"] == 0 and V["결과 파일 못 씀"]["files"] == v["files"], V["결과 파일 못 씀"]["err"][-120:])
x = V["첫날만 503"]
check("까닭은 요청한 날짜의 것(뒤 날짜의 빈 표가 덮지 않음)", lambda: x["st"]["markets"]["kospi"]["why"] == "HTTP 503", x["st"])
for k, w in (("점검", "점검 화면 추정"), ("503", "HTTP 503"), ("접속", "접속 실패 ConnectionError"), ("빈 표", "빈 표"), ("0뿐", "값이 비어 있음")):
    x = V[k]
    check(f"{k} → 3 · 파일 없음 · 까닭 '{w}' · 요청 20번(종전과 같음)", lambda: x["rc"] == 3 and not x["files"] and x["st"]["markets"]["kospi"] == {"used": None, "why": w} and w in x["out"] and x["n"] == 20, (x["rc"], x["n"], x["out"][-160:]))
    check(f"  …'로그인' 글자·긴 오류 글 없음", "로그인" not in x["out"] and "Traceback" not in x["err"])
x = V["코스닥만 점검"]
check("한 시장만 빠짐 → 2 · 코스피 파일만(내용 그대로)", lambda: norm(x["files"]["valuation_kospi_20990106.csv"]) == WANT and x["rc"] == 2 and list(x["files"]) == ["valuation_kospi_20990106.csv"] and x["st"]["markets"]["kosdaq"]["why"] == "점검 화면 추정", x["rc"])
x = V["코스닥만 앞 날짜"]
check("앞 날짜로 채운 시장 → 0 · 결과 파일에 실제 날짜", lambda: x["rc"] == 0 and len(x["files"]) == 2 and x["st"]["markets"]["kosdaq"] == {"used": "20990105", "why": "빈 표"} and "실데이터일: 20990105" in x["out"], x["st"])
x = V["불러오기"]
check("불러오기 단계 오류 → 3 · 한 줄 · 긴 오류 글 없음", x["rc"] == 3 and "불러오지 못함" in x["out"] and "Traceback" not in x["err"] and (x["st"] or {}).get("run_id") == "20990106" and "불러오기 오류" in x["st"]["markets"]["kosdaq"]["why"], (x["rc"], x["err"][-100:]))

sys.path.insert(0, str(REPO))


def watch_passes():
    """watch 는 접속 오류를 그대로 넘기고, 나가면 원래 함수로 되돌린다."""
    import krx_public as kp
    import requests
    real = requests.Session.request
    def boom(self, *a, **k): raise requests.exceptions.ConnectionError("x")
    requests.Session.request = boom
    try:
        try:
            with kp.watch() as seen:
                requests.get("http://example.invalid")
            return False
        except requests.exceptions.ConnectionError:
            return requests.Session.request is boom and seen == ["접속 실패 ConnectionError"]
    finally:
        requests.Session.request = real


check("응답을 지켜보는 장치는 접속 오류를 삼키지 않고, 끝나면 원래대로 돌아온다", watch_passes)

print("C. 시장 수급")
check("점검 화면 → 시장마다 까닭", lambda: all("점검 화면 추정" in FW["markets"][m]["why"] for m in ("KOSPI", "KOSDAQ")), FW)
check("자식이 불러오기에서 죽음 → 까닭이 로그에 · '종료코드 0' 문구 없음 · 종료코드 0", FM[0] == 0 and "ValueError" in FM[1] and "종료코드" not in FM[1], FM[1])
check("  …결과 파일에도 failed 와 까닭", lambda: FM[2]["refresh_status"]["status"] == "failed" and "ValueError" in FM[2]["refresh_status"]["why"], FM[2])

print("\n" + (f"❌ 실패 {fails}건" if fails else "✅ test_price_krx_failures 통과"))
sys.exit(1 if fails else 0)
