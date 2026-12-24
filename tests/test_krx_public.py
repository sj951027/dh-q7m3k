# -*- coding: utf-8 -*-
"""KRX 비로그인 전환(P50 · 2026-12-24) — 네트워크 없음(요청을 가로챈다). python tests/test_krx_public.py
A. 저장소 코드에 KRX 로그인 길이 남아 있지 않다(pykrx 직접 import · login_krx · KRX_ID/KRX_PW 읽기는 krx_public.py 뿐)
B. 환경 변수에 계정이 있어도 import·조회 때 로그인 요청이 0번이고, 'KRX 로그인' 글자가 찍히지 않는다
C. 운영 경로(fetch_valuation·market_flows_obs·market_series)가 로그인 없이 끝까지 돌고, 빈 표는 저장하지 않는다"""
import ast, json, os, re, sqlite3, subprocess, sys, tempfile, warnings
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
REPO = Path(__file__).resolve().parent.parent
fails = 0


def check(name, ok, info=""):
    global fails
    print(("  ✓ " if ok else "  ✗ ") + name + ("" if ok else f"  {info}"))
    fails += (not ok)


print("A. 로그인 길이 남아 있지 않다")
pat = re.compile(r"login_krx\s*\(|build_krx_session\s*\(|(?:environ|getenv)[^\n]*KRX_(?:ID|PW)")


def bypass(src):
    """pykrx 를 직접 부르거나(어느 자리·어느 꼴의 import 든) KRX 계정을 쓰는 코드면 True."""
    if pat.search(src):
        return True
    is_p = lambda m: (m or "").split(".")[0] == "pykrx"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tree = ast.parse(src)
    for n in ast.walk(tree):
        if isinstance(n, ast.Import) and any(is_p(x.name) for x in n.names):
            return True
        if isinstance(n, ast.ImportFrom) and not n.level and is_p(n.module):
            return True
        if isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) in ("import_module", "__import__") and n.args and isinstance(n.args[0], ast.Constant) and is_p(str(n.args[0].value)):
            return True
    return False


BAD = ["from pykrx import stock", "import os; from pykrx import stock as k", "import os, pykrx.stock as k", "import importlib\nimportlib.import_module('pykrx.stock')", "try: from pykrx import stock\nexcept ImportError: pass", "import os\nos.environ['KRX_ID']"]
check("검사가 우회 꼴 여섯 가지를 모두 잡는다", all(bypass(x) for x in BAD) and not bypass("# from pykrx import stock\nx = 'KRX_ID'"))
files = [*REPO.glob("*.py"), *(REPO / "research").rglob("*.py")]
hits, unread = [], []
for p in files:
    if p.name == "krx_public.py":
        continue
    try:
        if bypass(p.read_text(encoding="utf-8-sig", errors="ignore")):
            hits.append(str(p.relative_to(REPO)))
    except (SyntaxError, ValueError):
        unread.append(str(p.relative_to(REPO)))
check(f"krx_public.py 밖에는 없음(파일 {len(files)}개)", len(files) > 50 and not hits and not unread, (hits, unread))

# 자식에서 돌린다: 가짜 계정을 환경 변수에 넣고, 나가는 요청을 전부 가로채 주소만 적는다.
STUB = r'''
import io, json, os, sys, contextlib
sys.path.insert(0, os.environ["T_REPO"])
import requests
urls = []
class R:
    status_code = 200; text = "{}"; content = b"{}"; cookies = {}
    def json(self): return json.loads(self.text)
def fake(self, method, url, **k):
    urls.append(url); r = R(); d = k.get("data") or {}
    if "MDCSTAT03501" in str(d.get("bld")):
        z = os.environ.get("T_ZERO") == "1"
        r.text = json.dumps({"output": [{"ISU_SRT_CD": f"{i:06d}", "ISU_CD": "x", "ISU_ABBRV": "n", "ISU_ABBRV_STR": "n", "TDD_CLSPRC": "1,000", "FLUC_TP_CD": "1",
            "CMPPREVDD_PRC": "0", "FLUC_RT": "0", "EPS": "0" if z else "100", "PER": "0" if z else "10.0", "BPS": "0" if z else "2,000", "PBR": "0" if z else "0.50",
            "DPS": "0", "DVD_YLD": "0.00"} for i in range(1, 21)]})
    return r
requests.Session.request = fake
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    exec(os.environ["T_BODY"])
print("RESULT " + json.dumps({"urls": urls, "login": [u for u in urls if "COMS" in u or "login" in u.lower()], "env": [k for k in ("KRX_ID", "KRX_PW") if k in os.environ],
                              "said": "로그인" in buf.getvalue(), "out": buf.getvalue()[-600:]}))
'''


def child(body, cwd=None, **env):
    e = {**os.environ, "PYTHONIOENCODING": "utf-8", "KRX_ID": "dummy-user", "KRX_PW": "dummy-pass", "T_REPO": str(REPO), "T_BODY": body, **env}
    r = subprocess.run([sys.executable, "-c", STUB], env=e, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    ln = next((x for x in r.stdout.splitlines() if x.startswith("RESULT ")), None)
    return json.loads(ln[7:]) if ln else {"urls": [], "login": ["자식 실패"], "env": [], "said": True, "out": (r.stderr or "")[-400:]}


print("B. 계정이 환경 변수에 있어도 로그인하지 않는다")
j = child("from krx_public import load_stock\nload_stock()")
check("import 만으로는 요청 0번", j["urls"] == [], j)
check("두 값이 프로세스에서 지워짐 · '로그인' 글자 없음", j["env"] == [] and not j["said"], j)

print("C. 운영 경로")
VAL = "import fetch_valuation as f\nsys.argv = ['x', '--date', '20261223']\nf.main()"
with tempfile.TemporaryDirectory() as d:
    j = child(VAL, cwd=d)
    made = sorted(p.name for p in Path(d).glob("valuation_*.csv"))
    check("fetch_valuation: 조회는 나가고 로그인은 0번", len(j["urls"]) > 0 and j["login"] == [], j)
    check("fetch_valuation: 두 시장 파일을 만든다", made == ["valuation_kosdaq_20261223.csv", "valuation_kospi_20261223.csv"], (made, j["out"]))
    head = (Path(d) / made[0]).read_text(encoding="utf-8-sig").splitlines()[0] if made else ""
    check("fetch_valuation: 칸 이름·순서 그대로", head == "ticker,PBR,PER,DIV,BPS,EPS", head)
with tempfile.TemporaryDirectory() as d:
    j = child(VAL, cwd=d, T_ZERO="1")
    check("전부 0인 표 → 저장하지 않음 · 로그인도 0번", not list(Path(d).glob("valuation_*.csv")) and j["login"] == [], j)
with tempfile.TemporaryDirectory() as d:
    j = child("import time; time.sleep = lambda s: None\nimport market_flows_obs as m\nm.worker(5, 'x.db')", cwd=d)
    check("market_flows_obs.worker: 조회는 나가고 로그인은 0번 · STATUS 줄이 나온다", len(j["urls"]) > 0 and j["login"] == [] and "STATUS {" in j["out"], j)

with tempfile.TemporaryDirectory() as d:
    con = sqlite3.connect(Path(d) / "o.db")
    con.execute("CREATE TABLE daily_ohlcv(ticker TEXT, date TEXT)"); con.execute("INSERT INTO daily_ohlcv VALUES('000001', '20261223')")
    con.execute("CREATE TABLE market_daily(series TEXT NOT NULL, date TEXT NOT NULL, close REAL, PRIMARY KEY(series, date))")
    con.executemany("INSERT INTO market_daily VALUES(?, '20261221', 1.0)", [("KOSPI",), ("KOSDAQ",), ("USDKRW",)]); con.commit(); con.close()
    PRE = "import types, pandas as pd, market_series as ms\nsys.modules['FinanceDataReader'] = types.SimpleNamespace(DataReader=lambda c, s: pd.DataFrame())\n"
    for name, body in (("--repair-from", "try: ms.repair('20261222')\nexcept Exception: pass"), ("지수 예비", "ms.main()")):
        j = child(PRE + body, cwd=d, OHLCV_DB=str(Path(d) / "o.db"))
        check(f"market_series {name}: 조회는 나가고 로그인은 0번", len(j["urls"]) > 0 and j["login"] == [], j)

print("\n" + (f"❌ 실패 {fails}건" if fails else "✅ test_krx_public 통과"))
sys.exit(1 if fails else 0)
