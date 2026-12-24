# -*- coding: utf-8 -*-
"""KIS 현재가 shadow 기록(2026-12-25 · D101) — 네트워크 없음. python tests/test_shadow_kis_valuation.py
A. 응답 읽기 · 받으면 안 되는 때  B. 수집: 실패·초당 한도·시간 상한·연속 실패·다시 돌리기  C. 어떤 실패든 종료 코드 0
D. run_auto_logged.bat: 스위치가 없으면 안 부름 · 있으면 배치 뒤에 부름 · 배치 종료 코드는 그대로"""
import contextlib, csv, io, os, shutil, sqlite3, subprocess, sys, tempfile
from datetime import datetime
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
import shadow_kis_valuation as sh
fails = 0


def check(name, ok, info=""):
    global fails
    print(("  ✓ " if ok else "  ✗ ") + name + ("" if ok else f"  {info}"))
    fails += (not ok)


def good(tk="000001", **k):
    return {"rt_cd": "0", "output": {"per": "10.50", "pbr": "0.80", "eps": "1,234.00", "bps": "20,000.00", "stck_prpr": "16000", "stac_month": "12", **k}}


def rows_of(p):
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


print("A. 순수 함수")
v, e = sh.parse(good())
check("네 칸·가격·결산월을 읽는다", e == "" and (v["per"], v["pbr"], v["eps"], v["bps"], v["price"], v["stac_month"]) == (10.5, 0.8, 1234.0, 20000.0, 16000.0, "12"), v)
check("0 은 정상 값(적자·자료 없음 표기를 고치지 않는다)", sh.parse(good(per="0.00"))[1] == "" and sh.parse(good(per="0.00"))[0]["per"] == 0.0)
check("빈 칸 → 실패로 적고 이름을 남긴다", sh.parse(good(bps=""))[1] == "빈 칸: bps")
check("KIS 오류·이상한 응답 → 실패", sh.parse({"rt_cd": "1", "msg1": "초당 거래건수를 초과하였습니다."})[1].startswith("rt_cd=1 초당") and sh.parse([])[1] and sh.parse({})[1])
W = lambda s, base: sh.why_skip(datetime.strptime(s, "%Y-%m-%d %H:%M"), base, {"20261225"})
check("배치 뒤 저녁·자정 넘긴 새벽·주말 → 받는다", W("2026-12-28 21:30", "20261228") == "" and W("2026-12-29 00:20", "20261228") == "" and W("2026-12-27 11:00", "20261224") == "")
check("자정 넘김·주말이라도 시세 표가 직전 거래일이 아니면 안 받는다(그날 수집 실패)", all(W(*x) for x in [("2026-12-19 00:20", "20261217"), ("2026-12-19 11:00", "20261217"), ("2026-12-29 00:20", "20261224")]))
check("휴장일(목록에 있음)엔 그 앞 거래일 값으로 받는다 · 목록에 없는 휴장일은 안 받는다", W("2026-12-25 11:00", "20261224") == "" and W("2026-12-28 00:20", "20261224") == "" and sh.why_skip(datetime(2026, 12, 26, 11), "20261224") != "")
check("평일 장중 → 안 받는다", W("2026-12-28 10:00", "20261224") != "")
check("저녁인데 시세 표가 오늘이 아님(휴장·수집 실패) → 안 받는다", W("2026-12-28 21:30", "20261224") != "" and W("2026-12-28 21:30", None) != "")

print("B. 수집")
with tempfile.TemporaryDirectory() as d:
    db, out = Path(d) / "o.db", Path(d) / "out"
    con = sqlite3.connect(db)
    for t in ("daily_ohlcv", "daily_ohlcv_extra"):
        con.execute(f"CREATE TABLE {t}(ticker TEXT, date TEXT, close REAL, shares REAL)")
    con.executemany("INSERT INTO daily_ohlcv VALUES(?,?,?,?)", [("000001", "20261228", 10, 5), ("000002", "20261224", 10, 9), ("000003", "20261201", 10, 9), *[("000001", f"2026122{i}", 10, 5) for i in (1, 2, 3, 4)]])
    con.executemany("INSERT INTO daily_ohlcv_extra VALUES(?,?,?,?)", [("0009K0", "20261228", 10, 1), ("000001", "20261228", 10, 5)]); con.commit(); con.close()
    before = db.read_bytes()
    check("종목 = 본표 최근 5거래일 + 보충표(겹침 제거 · 마지막 날에 빠진 종목도 들어간다 · 오래된 것은 뺀다)", sh.universe(db) == ("20261228", ["000002", "000001", "0009K0"]), sh.universe(db))
    sh.INTERVAL_S = 0
    now = datetime(2026, 12, 28, 21, 30); argv = ["--db", str(db), "--out-dir", str(out)]; calls = []

    def f1(tk):
        calls.append(tk)
        if tk == "000001":
            raise TimeoutError("https://secret")
        return good()
    with contextlib.redirect_stdout(io.StringIO()) as buf:
        sh.run(argv, f1, now)
    R = rows_of(out / "kis_val_20261228.csv")
    check("한 종목이 실패해도 나머지는 저장 · 칸 이름 고정", [(r["ticker"], r["ok"]) for r in R] == [("000002", "1"), ("000001", "0"), ("0009K0", "1")] and list(R[0]) == sh.COLS, R)
    check("오류 글에 주소·키가 섞이지 않는다", R[1]["err"] == "TimeoutError" and "secret" not in buf.getvalue(), R[1])
    calls.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        sh.run(argv, lambda tk: calls.append(tk) or good(), now)
    R = rows_of(out / "kis_val_20261228.csv")
    check("다시 돌리면 실패한 것만 받아 합친다", calls == ["000001"] and len(R) == 3 and all(r["ok"] == "1" for r in R), (calls, R))
    check("DB 파일은 한 바이트도 안 바뀐다 · 임시 파일 안 남음", db.read_bytes() == before and [p.name for p in out.iterdir()] == ["kis_val_20261228.csv"])
    with contextlib.redirect_stdout(io.StringIO()):
        sh.run([*argv, "--limit", "1", "--force"], lambda tk: good(per="99"), datetime(2026, 12, 29, 10, 0))
    check("시험용 실행(--limit·--force)은 _test 파일에만 쓴다", all(r["per"] != "99.0" for r in rows_of(out / "kis_val_20261228.csv")) and rows_of(out / "kis_val_20261228_test.csv")[0]["per"] == "99.0")
    dl = []; keep = sh.collect
    sh.collect = lambda t, b, f, deadline, checkpoint=None: dl.append(deadline) or ([], "")
    with contextlib.redirect_stdout(io.StringIO()):
        for h, mi in ((21, 30), (8, 55)):
            sh.run(["--db", str(db), "--out-dir", str(Path(d) / f"o{h}")], good, datetime(2026, 12, 28 + (h < 9), h, mi))
    sh.collect = keep; import time as _t
    check("시간 상한이 실제로 걸린다 · 아침 8:55 에 시작하면 9시에 멈춘다", abs(dl[0] - _t.time() - 1200) < 30 and abs(dl[1] - _t.time() - 300) < 30, dl)
    n = []
    with contextlib.redirect_stdout(io.StringIO()):
        sh.run(argv, lambda tk: n.append(tk), datetime(2026, 12, 28, 10, 0))
    check("장중이면 한 번도 안 부른다", n == [])
z = lambda s: None
seq = iter([{"rt_cd": "1", "msg1": "초당 거래건수를 초과하였습니다."}, good()])
r, stop = sh.collect(["000001"], "20261228", lambda t: next(seq), 9e18, sleep=z)
check("초당 한도에 걸리면 한 번 더 부른다", r[0]["ok"] == 1 and stop == "")
m = []
r, stop = sh.collect([f"{i:06d}" for i in range(100)], "20261228", lambda t: m.append(t) or {"rt_cd": "1", "msg1": "점검"}, 9e18, sleep=z)
check("연속 실패 30번이면 멈추고, 안 부른 종목도 행으로 남긴다", len(m) == 30 and len(r) == 100 and r[-1]["err"].startswith("안 부름") and "연속" in stop, (len(m), stop))
r, stop = sh.collect([f"{i:06d}" for i in range(60)], "20261228", lambda t: good(per=""), 9e18, sleep=z)
check("값 칸이 빈 종목은 연속 실패로 세지 않는다", stop == "" and all(x["err"] == "빈 칸: per" for x in r))
ck = []
with contextlib.redirect_stdout(io.StringIO()):
    sh.collect([f"{i:06d}" for i in range(1100)], "20261228", lambda t: good(), 9e18, sleep=z, checkpoint=lambda rows: ck.append(len(rows)))
check("500종목마다 중간 저장", ck == [500, 1000], ck)
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "a.csv"; mk = lambda t, ok, e: {**dict.fromkeys(sh.COLS, ""), "ticker": t, "ok": ok, "err": e}
    sh.save(p, [mk("1", 1, ""), mk("2", 0, "빈 칸: per"), mk("3", 0, "안 부름: 시간 상한")])
    done, failed = sh.load_done(p); check("다시 돌릴 때 '안 부른 것'과 '실패한 것'을 가른다", set(done) == {"1"} and failed == {"2"}, (done, failed))
import requests, kis_flows as kf
seen = {}
class FakeS:
    def get(self, url, headers=None, params=None, timeout=None):
        seen.update(url=url, h=headers, p=params, t=timeout); return type("R", (), {"json": lambda s: good()})()
_k = (requests.Session, kf.load_env, kf.get_token, {k: os.environ.get(k) for k in ("KIS_APP_KEY", "KIS_APP_SECRET")})
requests.Session, kf.load_env, kf.get_token = FakeS, (lambda p=None: None), (lambda *a: "TOK"); os.environ.update(KIS_APP_KEY="K", KIS_APP_SECRET="S")
sh.kis_fetcher()("005930")
requests.Session, kf.load_env, kf.get_token = _k[:3]
for k, v0 in _k[3].items():
    os.environ.pop(k, None) if v0 is None else os.environ.__setitem__(k, v0)
check("KIS 호출: 주소·TR·종목·KRX 구분·시간 제한", seen["url"].endswith("/quotations/inquire-price") and seen["h"]["tr_id"] == "FHKST01010100" and seen["p"] == {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": "005930"} and seen["t"] == 10, seen)
tick = iter(range(1000))
r, stop = sh.collect([f"{i:06d}" for i in range(20)], "20261228", lambda t: good(), 5, sleep=z, clock=lambda: next(tick))
check("시간 상한을 넘으면 받은 것까지만", stop == "시간 상한" and 0 < sum(x["ok"] for x in r) < 20)

print("C. 어떤 실패든 종료 코드 0")
env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
with tempfile.TemporaryDirectory() as d:
    g = lambda *a: subprocess.run([sys.executable, str(REPO / "shadow_kis_valuation.py"), *a], env=env, cwd=d, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    r1 = g("--db", str(Path(d) / "없음.db"), "--out-dir", d)
    check("DB 없음 → 0 · 까닭 한 줄 · 파일 안 만듦", r1.returncode == 0 and "실패(배치와 무관)" in r1.stdout and not list(Path(d).iterdir()), (r1.returncode, r1.stdout, r1.stderr[-200:]))
    r2 = g("--이상한인자")
    check("잘못된 인자(SystemExit) → 0", r2.returncode == 0, r2.returncode)
    code = f"import sys,time; sys.path.insert(0, r'{REPO}'); import shadow_kis_valuation as s; s.WATCHDOG_S = 1; s.run = lambda a=None: time.sleep(30); s.guarded([])"
    t = datetime.now(); r3 = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    check("안 끝나면 감시 타이머가 까닭을 남기고 0 으로 끝낸다", r3.returncode == 0 and "강제로 끝냄" in r3.stdout and (datetime.now() - t).total_seconds() < 25, (r3.returncode, r3.stdout, r3.stderr[-200:]))
for exc in (KeyboardInterrupt, SystemExit, MemoryError):
    def boom(argv=None, _e=exc):
        raise _e()
    keep, sh.run = sh.run, boom
    with contextlib.redirect_stdout(io.StringIO()):
        rc = sh.guarded([])
    sh.run = keep
    check(f"{exc.__name__} 도 삼킨다", rc == 0)

print("D. 배치 래퍼")
bat = (REPO / "run_auto_logged.bat").read_bytes()
lines = bat.decode("ascii").split("\r\n")                       # ASCII 가 아니면 여기서 실패한다
i = next(k for k, x in enumerate(lines) if x.startswith("call ") and "run_all_and_diversify.bat" in x)
check("ASCII · 줄 끝 CRLF 만", b"\n" not in bat.replace(b"\r\n", b""))
check("배치 바로 다음 줄에서 종료 코드를 붙잡고, 마지막에 그 값으로 끝난다", lines[i + 1] == 'set "BATCH_RC=%ERRORLEVEL%"' and lines[-2:] == ["exit /b %BATCH_RC%", ""], lines[i + 1:])
used = [p.name for p in REPO.glob("*.py") if p.name != "shadow_kis_valuation.py" and "shadow_kis" in p.read_text(encoding="utf-8", errors="ignore")]
check("다른 운영 코드는 이 기록을 읽지 않는다", used == [] and "shadow_kis" not in (REPO / "run_all_and_diversify.bat").read_text(encoding="ascii", errors="ignore"), used)
if os.name == "nt":
    with tempfile.TemporaryDirectory() as d:
        d = Path(d); guard = "if %HH% GEQ 9 if %HH% LSS 20 ("
        assert guard in bat.decode("ascii")
        (d / "run_auto_logged.bat").write_bytes(bat.decode("ascii").replace(guard, "if 1==2 (").encode("ascii"))     # 낮에도 시험이 돌게 시각 막이만 푼 사본
        (d / "run_all_and_diversify.bat").write_bytes(b"@echo off\r\necho BATCH\r\nexit /b 3\r\n")
        (d / "shadow_kis_valuation.py").write_text("import sys; print('SHADOW'); sys.exit(7)", encoding="ascii")
        go = lambda: subprocess.run(["cmd", "/c", str(d / "run_auto_logged.bat")], cwd=d, capture_output=True, timeout=60).returncode
        logs = lambda k: [p for p in (d / "logs").glob(k)]
        rc = go(); check("스위치 없음 → 안 부른다 · 배치 종료 코드 그대로(3)", rc == 3 and not logs("shadow_kis_*") and len(logs("auto_run_*")) == 1, (rc, logs("*")))
        (d / "shadow_kis_on.flag").write_bytes(b"")
        rc = go(); L = logs("shadow_kis_*")
        check("스위치 있음 → 따로 된 로그에 남고, 기록이 7로 죽어도 배치 종료 코드는 3", rc == 3 and len(L) == 1 and b"SHADOW" in L[0].read_bytes() and all(b"SHADOW" not in p.read_bytes() for p in logs("auto_run_*")), (rc, L))

print("\n" + (f"❌ 실패 {fails}건" if fails else "✅ test_shadow_kis_valuation 통과"))
sys.exit(1 if fails else 0)
