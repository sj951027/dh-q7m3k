# -*- coding: utf-8 -*-
"""고치기 전·후 코드에 같은 입력을 넣어 결과가 같은지 본다(평소 날 0-diff). 실제 저장소·DB·네트워크·텔레그램은 쓰지 않는다.

사용: python zero_diff_check.py --base <고치기 전 폴더> --new <고친 뒤 폴더> [--live <실제 저장소 — 읽기만>]
  ① 안쪽 단계 31개의 호출 순서·인자  ② 가짜 KRX → 가치 파일 바이트  ③ 가짜 시세 → daily_ohlcv 전 행
  ④ 가짜 KIS → daily_flows·short_flows 전 행  ⑤ (--live) 오늘 텔레그램 본문 · 지난 배치 로그 재생(새로 울릴 줄)
하나라도 다르면 종료코드 1.
"""
import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ap = argparse.ArgumentParser()
ap.add_argument("--base", required=True); ap.add_argument("--new", required=True); ap.add_argument("--live")
A = ap.parse_args()
TREES = {"전": Path(A.base).resolve(), "후": Path(A.new).resolve()}
ENV = {**os.environ, "PYTHONUTF8": "1", "MPLBACKEND": "Agg"}
bad = 0


def run(args, cwd, **e):
    p = subprocess.run([sys.executable] + args, cwd=cwd, env={**ENV, **e}, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    return p


def report(name, r, note=""):
    global bad
    same = r["전"] == r["후"] and bool(r["전"])
    bad += not same
    print(("  ✓ 같음  " if same else "  ✗ 다름  ") + name + (f" — {note(r['후'])}" if callable(note) else ""))
    if not same:
        print("     전:", str(r["전"])[:300]); print("     후:", str(r["후"])[:300])


def calls(root):
    """단계 스크립트를 '인자만 적고 0' 으로 바꿔 놓고 호출 목록을 받는다."""
    d = Path(tempfile.mkdtemp(prefix="zd_"))
    try:
        shutil.copy2(root / "run_and_diversify.py", d)
        for s in set(re.findall(r'"([\w.]+\.py)"', (root / "run_and_diversify.py").read_text(encoding="utf-8"))) - {"notify_telegram.py"}:
            (d / s).write_text("import sys, os\nopen('ran.txt','a').write(' '.join([os.path.basename(sys.argv[0])]+sys.argv[1:])+'\\n')\n", encoding="utf-8")
        (d / "notify_telegram.py").write_text("def send(message=None): open('sent.txt','a').write('x')\n", encoding="utf-8")
        p = run(["run_and_diversify.py", "--defer-telegram"], d, DART_API_KEY="0" * 40)
        return p.returncode, (d / "ran.txt").read_text().splitlines(), (d / "sent.txt").exists(), sorted(x.name for x in d.glob("*.flag"))
    finally:
        shutil.rmtree(d, ignore_errors=True)


KRX = r'''
import json, os, runpy, sys, random
sys.path.insert(0, os.environ["T_REPO"])
import requests
class R:
    status_code = 200; cookies = {}
    def __init__(s, t): s.text, s.content = t, t.encode()
    def json(s): return json.loads(s.text)
def fake(self, m, u, **k):
    d = k.get("data") or {}; r = random.Random(str(d.get("mktId")) + str(d.get("trdDd")))
    return R(json.dumps({"output": [{"ISU_SRT_CD": f"{i:06d}", "ISU_CD": "x", "ISU_ABBRV": "n", "ISU_ABBRV_STR": "n", "TDD_CLSPRC": "1,000", "FLUC_TP_CD": "1", "CMPPREVDD_PRC": "0", "FLUC_RT": "0",
      "EPS": f"{r.randint(-900, 9000):,}", "PER": r.choice(["-", "0.00", f"{r.random() * 40:.2f}"]), "BPS": f"{r.randint(0, 90000):,}", "PBR": f"{r.random() * 4:.2f}", "DPS": "0", "DVD_YLD": f"{r.random() * 5:.2f}"} for i in range(900)]}))
requests.Session.request = fake
sys.argv = ["fetch_valuation.py", "--date", "20990106"]
runpy.run_path(os.path.join(os.environ["T_REPO"], "fetch_valuation.py"), run_name="__main__")
'''


def valuation(root):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        p = run(["-c", KRX], d, T_REPO=str(root))
        return p.returncode, {x.name: x.read_bytes() for x in sorted(Path(d).glob("valuation_*.csv"))}, p.stdout


FDR = '''import random
import pandas as pd
def StockListing(m):
    return pd.DataFrame({"Code": [f"{i:06d}" for i in range(150)], "Name": "n", "Market": ["KOSPI", "KOSDAQ"] * 75, "Stocks": [1000 + i for i in range(150)], "Marcap": 1e9, "Close": 100})
def DataReader(code, start, end=None):
    r = random.Random(code); ix = pd.date_range("2099-01-05", periods=5)
    c = [r.randint(1000, 90000) for _ in ix]
    return pd.DataFrame({"Open": c, "High": [x + 5 for x in c], "Low": [x - 5 for x in c], "Close": c, "Volume": [r.choice([0, 10, 999]) for _ in ix], "Change": [r.random() for _ in ix]}, index=ix)
'''


def price(root):
    t = Path(tempfile.mkdtemp(prefix="zp_"))
    try:
        w = t / "repo"; w.mkdir(); (t / "dh-q7m3k-data").mkdir()
        for f in ("universe_ohlcv.py", "listing_cache.py"):
            shutil.copy2(root / f, w)
        (w / "FinanceDataReader.py").write_text(FDR, encoding="utf-8")
        rc = [run(["universe_ohlcv.py"], w, DH_DATA_DIR=str(t / "dh-q7m3k-data")).returncode for _ in range(2)]
        c = sqlite3.connect(t / "dh-q7m3k-data" / "ohlcv.db")
        rows = c.execute("SELECT ticker,date,open,high,low,close,volume,change_pct,shares,is_suspended,market FROM daily_ohlcv ORDER BY 1,2").fetchall(); c.close()
        return rc, rows
    finally:
        shutil.rmtree(t, ignore_errors=True)


KIS = r'''
import os, sys, time, random
sys.path.insert(0, os.environ["T_REPO"])
import kis_flows as K
os.environ["KIS_APP_KEY"] = os.environ["KIS_APP_SECRET"] = "x"
tk = [(f"{i:06d}", "n") for i in range(150)]
K.load_env = lambda *a: None; K.get_token = lambda *a: "t"; K.load_all_tickers = lambda include_extras=True: ("r", tk); time.sleep = lambda s: None
K.fetch_rows = lambda t, *a: t
R = lambda t: random.Random(t)
real = K.parse_rows
cols = None
def rows(t, f):
    r = R(t); c = [x for x in sys.modules["kis_flows"].__dict__.get("FLOW_COLS", [])]
    return [{"date": f"2099010{d}", "close": r.randint(1, 9999), "foreign_net_qty": r.randint(-99, 99), "inst_net_qty": r.randint(-99, 99), "person_net_qty": r.randint(-99, 99)} for d in range(1, 6)]
K.parse_rows = rows
def up(con, t, rs):
    con.execute("CREATE TABLE IF NOT EXISTS zd(t,d,c,f,i,p)"); con.executemany("INSERT INTO zd VALUES(?,?,?,?,?,?)", [(t, *x.values()) for x in rs]); con.commit(); return len(rs), 0
K.upsert_flows = up
def cs(t, *a):
    r = R("s" + t); return {f"2099010{d}": {c: r.random() for c in K.SHORT_COLS} for d in range(1, 6)}
K.collect_short = cs
a = ["kis_flows.py", "--universe", "all", "--sleep", "0", "--flows-db", "f.db", "--force-daily", "--with-credit", "--with-loan"]
sys.argv = a
src = open(K.__file__, encoding="utf-8").read(); exec(compile(src[src.index('if __name__ == "__main__":'):], "t", "exec"), {**vars(K), "__name__": "__main__"})
'''


def kis(root):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        p = run(["-c", KIS], d, T_REPO=str(root))
        c = sqlite3.connect(Path(d) / "f.db")
        z = c.execute("SELECT * FROM zd ORDER BY 1,2").fetchall()
        cols = [r[1] for r in c.execute("PRAGMA table_info(short_flows)") if r[1] != "fetched_at"]
        s = c.execute("SELECT " + ",".join(f'"{x}"' for x in cols) + " FROM short_flows ORDER BY ticker, date").fetchall(); c.close()
        return p.returncode, z, s


MSG = r'''
import os, sys
live, code = os.environ["T_LIVE"], os.environ["T_REPO"]
os.chdir(live); sys.path[:0] = [code]; sys.dont_write_bytecode = True
src = open(os.path.join(code, "notify_telegram.py"), encoding="utf-8").read()
ns = {"__name__": "nt", "__file__": os.path.join(live, "notify_telegram.py")}
exec(compile(src, "nt", "exec"), ns)
import data_health
from pathlib import Path
data_health.HERE = Path(live)
sys.stdout.reconfigure(encoding="utf-8"); print(ns["build_message"]())
'''


def message(root):
    p = run(["-c", MSG], A.live, T_LIVE=str(Path(A.live).resolve()), T_REPO=str(root), OHLCV_DB=str(Path(A.live).resolve() / ".." / "dh-q7m3k-data" / "ohlcv.db"), HISTORY_DB=str(Path(A.live).resolve() / "history.db"))
    return p.stdout or p.stderr[-300:]


# 일부러 바꾼 문구 — '전' 본문에 이것만 적용하면 '후'와 글자까지 같아야 한다
ALLOWED = [("FDR 목록 서버 복구 대기", "목록을 새로 못 받음(까닭은 배치 로그)"), ("가치 자료 없음(KRX 응답)", "가치 자료 없음(두 시장)")]
jobs = {"calls": calls, "valuation": valuation, "price": price, "kis": kis}
if A.live:
    jobs["message"] = message
with ThreadPoolExecutor(5) as ex:
    fut = {(j, k): ex.submit(f, r) for j, f in jobs.items() for k, r in TREES.items()}
    G = {j: {k: fut[(j, k)].result() for k in TREES} for j in jobs}
print("평소 날(모든 단계 성공) — 같은 입력, 고치기 전·후")
report("안쪽 단계 호출 순서·인자·깃발·종료코드", G["calls"], lambda r: f"{len(r[1])}개")
report("가치 파일(바이트)·종료코드·화면 글", G["valuation"], lambda r: f"{len(r[1])}개 파일 · {sum(map(len, r[1].values())):,}바이트")
report("시세 표 전 행·종료코드(두 번 실행)", G["price"], lambda r: f"{len(r[1])}행")
report("KIS 수급·공매도 표 전 행·종료코드", G["kis"], lambda r: f"{len(r[1])}행 · {len(r[2])}행")
if A.live:
    old, m = G["message"]["전"], dict(G["message"])
    for x, y in ALLOWED:
        m["전"] = m["전"].replace(x, y)
    report("지금 자료로 만든 텔레그램 본문(정해 둔 문구 변경만 빼고)", m, lambda r: f"{len(r)}자 · 이번 자료에서 바뀐 문구 {sum(x in old for x, _ in ALLOWED)}곳")
    print("\n지난 배치 로그 재생 — 이 패치가 있었다면 새로 울렸을 날")
    logs = [p for p in sorted((Path(A.live) / "logs").glob("*_run_*.log")) if "SKIPPED" not in p.name]
    n = 0
    for p in logs:
        s = p.read_text(encoding="utf-8", errors="replace"); hit = []
        lab = re.findall(r"⚠️  (.+?) 종료 코드 (-?\d+)", s)
        hit += [f"안쪽 단계: {a[:40]}(코드 {b})" for a, b in lab]
        for a, b in re.findall(r"\[(\d+)/\1\][^\n]*실패 (\d+)", s):
            if int(b) / int(a) >= 0.05:
                hit.append(f"KIS 실패 {b}/{a}")
        for a, b in re.findall(r"\[완료\] 성공 (\d+)종목 / 스킵 (\d+)", s):
            if int(a) / max(int(a) + int(b), 1) < 0.9:
                hit.append(f"시세 {a}/{int(a) + int(b)}")
        if "실데이터일" in s:
            hit.append("앞 날짜 가치 자료")
        if hit:
            n += 1; print(f"  {p.name}: " + " · ".join(hit))
    print(f"  로그 {len(logs)}개 중 {n}개")
print("\n" + (f"❌ 다름 {bad}건" if bad else "✅ 평소 날 0-diff"))
sys.exit(1 if bad else 0)
