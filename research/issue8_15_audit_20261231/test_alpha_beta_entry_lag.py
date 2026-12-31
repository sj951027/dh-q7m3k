# -*- coding: utf-8 -*-
"""[이슈 #15-3] 알파/베타 관측표(build_alpha_beta)의 첫 수익일 — 신호일 t → t+1 종가 매수 → 첫 수익은 t+2.
가짜 시세·임시 DB·임시 docs 만 쓴다(운영 DB·docs·네트워크 무접촉).
실행: python -X utf8 tests/test_alpha_beta_entry_lag.py   (DQ_ROOT 를 주면 그 폴더의 코드를 시험)
가짜 시세: 시장 종목 30개는 매일 같은 수익 m(날마다 다름). 뽑힐 종목 60개(20개씩 세 묶음)는 거래대금이 작아 벤치마크에 안 들어간다
→ 뽑힌 종목이 급등한 날이 셈에 들었는지가 α 로 바로 보인다(안 들면 α=0 · β=1)."""
import contextlib, hashlib, io, json, os, shutil, sqlite3, sys, tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(os.environ.get("DQ_ROOT") or Path(__file__).resolve().parents[1]).resolve()
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
import build_alpha_beta as ab

TMP = Path(tempfile.mkdtemp(prefix="ab15c_")); n_build = 0; fails = 0
DAYS = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-05-04", periods=60)]
REG = 25                                                   # 등록일 = DAYS[25] → 신호 35개(25~59)
M = np.random.default_rng(15).normal(0, 0.01, len(DAYS))   # 날마다 다른 시장 수익
MKT = [f"1{i:05d}" for i in range(30)]
GRP = [[f"{g + 2}{i:05d}" for i in range(20)] for g in range(3)]   # 신호일 t 의 상위 20 = GRP[t % 3]
real = ROOT / "docs" / "alpha_beta.json"
digest = lambda: hashlib.sha256(real.read_bytes()).hexdigest() if real.exists() else None   # 진짜 화면 파일이 그대로인지(내용은 안 본다)
before = digest()


def ok(name, cond, detail=""):
    global fails
    print(f"  {'✓' if cond else '✗'} {name}" + (f" — {detail}" if detail != "" and not cond else ""))
    fails += 0 if cond else 1


def run(ret, skip=(), extra_runs=(), late=()):
    """ret(i, g) = 날 i 에 묶음 g 의 수익 · late = 더할 시세 행. 임시 저장소를 만들고 main() 을 돌려 json 을 돌려준다."""
    global n_build
    n_build += 1; T = TMP / str(n_build)
    (T / "repo" / "docs").mkdir(parents=True); (T / "data").mkdir()
    o = sqlite3.connect(T / "data" / "ohlcv.db")
    o.execute("CREATE TABLE daily_ohlcv (ticker TEXT, date TEXT, close INTEGER, volume INTEGER, change_pct REAL)")
    o.executemany("INSERT INTO daily_ohlcv VALUES (?,?,?,?,?)",
                  [(t, d, 1000, 10**6, float(M[i])) for i, d in enumerate(DAYS) for t in MKT] +                 # 거래대금 10억
                  [(t, d, 1000, 10**3, float(ret(i, g))) for i, d in enumerate(DAYS) for g in range(3) for t in GRP[g]] + list(late))
    o.commit(); o.close()
    h = sqlite3.connect(T / "repo" / "history.db")
    h.execute("CREATE TABLE v3_scores (run_id TEXT, ticker TEXT, model_id TEXT, final_score_v3 REAL)")
    runs = [(DAYS[i], GRP[i % 3]) for i in range(REG, len(DAYS)) if i not in skip] + list(extra_runs)
    h.executemany("INSERT INTO v3_scores VALUES (?,?,?,?)",
                  [(r, t, "m", 100 - k) for r, top in runs for k, t in enumerate(top + MKT[:5])])               # 21위부터는 시장 종목
    h.commit(); h.close()
    ab.HERE, ab.OHLCV, ab.MODELS = T / "repo", T / "data" / "ohlcv.db", [("m", "v3_scores", "final_score_v3", DAYS[REG])]
    with contextlib.redirect_stdout(io.StringIO()):
        ab.main()
    return json.loads((T / "repo" / "docs" / "alpha_beta.json").read_text(encoding="utf-8"))


try:
    print("[1] 어느 날 수익을 세는가")
    j = run(lambda i, g: M[i] + (0.10 if (i - 1) % 3 == g else 0)); v = j["models"]["m"]      # 신호 다음 날(사는 날)마다 +10%
    ok("매수 전 하루의 급등은 α 에 안 들어간다", abs(v["alpha_d_pct"]) < 1e-9 and abs(v["beta"] - 1) < 1e-9, v)
    ok("  누적도 시장과 같다", v["cum_pct"] == v["bench_cum_pct"], v)
    j = run(lambda i, g: M[i] + (0.10 if (i - 2) % 3 == g else 0)); v = j["models"]["m"]      # 산 다음 날마다 +10%
    ok("산 다음 날(t+2)의 급등은 들어간다", abs(v["alpha_d_pct"] - 10) < 1e-6 and abs(v["beta"] - 1) < 1e-9, v)
    j = run(lambda i, g: M[i] + (0.10 if i % 3 == g else 0)); v = j["models"]["m"]            # 신호 당일(= 판 다음 날)
    ok("신호 당일의 급등은 안 들어간다", abs(v["alpha_d_pct"]) < 1e-9, v)

    print("[2] 관측 날짜")
    base = run(lambda i, g: M[i]); v, hist = base["models"]["m"], [x["d"] for x in base["history"]["m"]]
    ok("첫 수익일 = 등록일 + 2거래일, 마지막 두 신호는 아직 관측이 아니다(35 - 2 = 33)", v["n"] == 33, v["n"])
    ok("history 는 15번째 관측부터 마지막 날까지", hist == DAYS[REG + 2 + 14:], hist[:2] + hist[-1:])
    j = run(lambda i, g: M[i], skip=(45,)); h2 = [x["d"] for x in j["history"]["m"]]
    ok("빠진 run 은 t+2 날 하나만 비운다(앞 신호로 메우지 않는다)", j["models"]["m"]["n"] == 32 and sorted(set(hist) - set(h2))[-1] == DAYS[47], (j["models"]["m"]["n"], sorted(set(hist) - set(h2))))
    sat = (pd.Timestamp(DAYS[REG + 9]) + pd.offsets.Week(weekday=5)).strftime("%Y%m%d")
    j = run(lambda i, g: M[i] + (0.10 if (i - 2) % 3 == g else 0), extra_runs=[(sat, MKT[:20])])
    ok("주말 run_id 는 종전처럼 건너뛴다", sat not in DAYS and j["models"]["m"]["n"] == 33 and abs(j["models"]["m"]["alpha_d_pct"] - 10) < 1e-6, j["models"]["m"])

    print("[3] 벤치마크와 형식")
    j = run(lambda i, g: 2 * M[i])
    ok("모델 수익이 같은 날짜 시장 수익의 2배면 모든 날 β=2 · α=0", all(x["beta"] == 2 and abs(x["alpha_d_pct"]) < 1e-9 for x in j["history"]["m"]), j["history"]["m"][:2])
    D = 45      # D 에 처음 거래가 터진 종목: 그날(+50%)은 아직 시장에 없고(앞날을 보지 않음), 다음 날(시장보다 +31%p)부터 31종목 가운데 하나로 든다
    late = [("900000", d, 1000, 10**8 if i >= D else 10**3, 0.5 if i == D else float(M[i]) + (0.31 if i == D + 1 else 0)) for i, d in enumerate(DAYS)]
    j = run(lambda i, g: M[i] + (0.01 if i == D + 1 else 0), late=late)
    ok("시장 구성은 수익일 전날(= 사는 날) 거래대금 기준", all(abs(x["beta"] - 1) < 1e-9 and abs(x["alpha_d_pct"]) < 1e-9 for x in j["history"]["m"]), j["history"]["m"][-1])
    ok("json 열쇠 그대로", list(j) == ["status", "generated", "window", "asof", "models", "history"] and j["asof"] == DAYS[-1] and j["window"] == 40
       and list(j["models"]["m"]) == ["n", "beta", "alpha_d_pct", "alpha_t", "cum_pct", "bench_cum_pct", "beta_cum_pp", "alpha_cum_pp"]
       and list(j["history"]["m"][0]) == ["d", "beta", "alpha_d_pct"], list(j))
    ok("진짜 docs/alpha_beta.json 은 그대로", digest() == before)
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n" + (f"❌ 실패 {fails}" if fails else "✅ 전부 통과"))
sys.exit(1 if fails else 0)
