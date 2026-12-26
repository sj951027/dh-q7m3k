# -*- coding: utf-8 -*-
"""[이슈 #12] 돈 잣대(shadow_ops_portfolio)의 --with-extra — 끄면 지금과 같고, 켜면 보충표 종목이 바구니에 든다. 가짜 DB 만 쓴다.
실행: python -X utf8 tests/test_shadow_ops_extra.py   (DQ_ROOT 를 주면 그 폴더의 코드를 시험)"""
import contextlib, importlib.util, inspect, io, os, shutil, sqlite3, subprocess, sys, tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(os.environ.get("DQ_ROOT") or Path(__file__).resolve().parents[1]).resolve()
T = Path(tempfile.mkdtemp(prefix="ops12_"))
os.environ["OHLCV_DB"] = str(T / "ohlcv.db")          # import 전에 — 운영 DB 를 못 열게
sys.path.insert(0, str(ROOT))
import pandas as pd
fails = 0


def ok(name, cond, detail=""):
    global fails
    print(f"  {'✓' if cond else '✗'} {name}" + (f" — {detail}" if detail != "" and not cond else ""))
    fails += 0 if cond else 1


DAYS = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-06-08", periods=60)]
MAIN = [f"1{i:05d}" for i in range(12)] + [f"2{i:05d}" for i in range(12)]
o = sqlite3.connect(T / "ohlcv.db")
for t in ("daily_ohlcv", "daily_ohlcv_extra"):
    o.execute(f"CREATE TABLE {t} (ticker TEXT, date TEXT, close INTEGER, market TEXT)")
o.executemany("INSERT INTO daily_ohlcv VALUES (?,?,?,?)", [(t, d, 1000, "KOSPI" if t[0] == "1" else "KOSDAQ") for t in MAIN for d in DAYS])
o.executemany("INSERT INTO daily_ohlcv_extra VALUES (?,?,?,?)", [("X00001", d, 1000 + 10 * i, "KOSDAQ") for i, d in enumerate(DAYS)])
o.execute("CREATE TABLE market_daily (series TEXT, date TEXT, close REAL)")
o.executemany("INSERT INTO market_daily VALUES (?,?,?)", [(s, d, 100.0) for s in ("KOSPI", "KOSDAQ") for d in DAYS])
o.execute("CREATE TABLE dart_events (ticker TEXT, event_type TEXT, rcept_dt TEXT, report_nm TEXT)"); o.commit(); o.close()
h = sqlite3.connect(T / "history.db")
for t, c in (("v3_scores", "final_score_v3"), ("lowvol_scores", "lowvol_score"), ("wu_scores", "wu_score")):
    h.execute(f"CREATE TABLE {t} (run_id TEXT, market TEXT, ticker TEXT, model_id TEXT, {c} REAL, frozen_at TEXT)")
h.execute("CREATE TABLE stage1_oversold (run_id TEXT, ticker TEXT)")
for d in DAYS[15:18]:
    h.execute("INSERT INTO stage1_oversold VALUES (?,?)", (d, "1"))
    for mk, tk in (("kosdaq", ["X00001"] + MAIN[12:]), ("kospi", MAIN[:12])):
        h.executemany("INSERT INTO lowvol_scores VALUES (?,?,?,?,?,?)", [(d, mk, t, "lv_b", 100 - i, d) for i, t in enumerate(tk)])
h.commit(); h.close()

try:
    spec = importlib.util.spec_from_file_location("sop12", ROOT / "research" / "shadow_ops_portfolio.py")
    sop = importlib.util.module_from_spec(spec)
    with contextlib.redirect_stdout(io.StringIO()):
        spec.loader.exec_module(sop)
    sop._REPO = T; sop.OUT = T / "out"; sop.OUT.mkdir()

    def run(**k):
        with contextlib.redirect_stdout(io.StringIO()):
            sop.run(**k)
    files = ("ops_anchor_lv_b.csv", "ops_anchor_v30.csv", "ops_summary.md"); snap = lambda: [(sop.OUT / f).read_bytes() for f in files]
    run(); base = snap(); A = pd.read_csv(sop.OUT / "ops_anchor_lv_b.csv")
    ok("기본: 보충 종목은 지금처럼 빠진다(19종목 · 초과 0)", (A.n_filled == 19).all() and (A.exc_mean.abs() < 1e-9).all(), A.to_dict("list"))
    has = "with_extra" in inspect.signature(sop.run).parameters
    ok("--with-extra 옵션이 있다(기본 끔)", has and inspect.signature(sop.run).parameters["with_extra"].default is False)
    if has:
        run(with_extra=True); B = pd.read_csv(sop.OUT / "ops_anchor_lv_b_extra.csv")
        ok("켜면 바구니에 든다(20종목)", (B.n_filled == 20).all(), B.n_filled.tolist())
        up = (1000 + 10 * 56) / (1000 + 10 * 16) - 1                                    # 앵커 15 → 진입 16 · 청산 56
        want = (up * 100 - 10 * (up * 100 / 13)) / 20                                   # 코스닥 시장 평균도 13종목(보충 포함)으로
        ok("초과수익 = 손계산(시장 평균에도 보충 종목 포함)", abs(B.exc_mean[0] - want) < 1e-9, (B.exc_mean[0], want))
        ok("앵커·진입일·국면은 그대로", A[["run_id", "entry", "exit", "regime"]].equals(B[["run_id", "entry", "exit", "regime"]]))
        ok("기본 산출물 셋(앵커 둘 · 요약)을 덮어쓰지 않는다", snap() == base)
        ok("요약은 _extra 로 따로 · 병기라고 적힌다", "병기" in (sop.OUT / "ops_summary_extra.md").read_text(encoding="utf-8"))
        # 명령줄: 옵션이 실제로 계산까지 전달되는지(저장소에 산출물이 안 생기게 코드만 임시 폴더로 복사)
        (T / "research").mkdir(); shutil.copy(ROOT / "research" / "shadow_ops_portfolio.py", T / "research")
        for f in ROOT.glob("*.py"): shutil.copy(f, T / f.name)
        p = subprocess.run([sys.executable, "-X", "utf8", str(T / "research" / "shadow_ops_portfolio.py"), "--with-extra"], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=T)
        got = T / "research" / "out_shadow" / "ops_anchor_lv_b_extra.csv"
        ok("명령줄 --with-extra 도 같은 결과", p.returncode == 0 and got.exists() and got.read_bytes() == (sop.OUT / got.name).read_bytes(), (p.returncode, p.stderr[-200:]))
        c = sqlite3.connect(T / "ohlcv.db"); c.execute("DROP TABLE daily_ohlcv_extra"); c.commit(); c.close()
        try:
            run(with_extra=True); err = None
        except Exception as e:
            err = str(e)
        ok("켰는데 보충표를 못 읽으면 예외", err is not None and "보충표" in err, err)
        run(); ok("껐을 때는 보충표가 없어도 같은 결과", snap() == base)
finally:
    shutil.rmtree(T, ignore_errors=True)
print("\n" + (f"❌ 돈 잣대 보충표 옵션 실패 {fails}" if fails else "✅ 돈 잣대 보충표 옵션 통과"))
sys.exit(1 if fails else 0)
