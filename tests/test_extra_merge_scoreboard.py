# -*- coding: utf-8 -*-
"""[이슈 #12] 보충표(daily_ohlcv_extra)에만 시세가 있는 뽑힘 — 성적표·따라사기가 사는지. 가짜 DB 만 쓴다(운영 DB·네트워크 없음).
실행: python -X utf8 tests/test_extra_merge_scoreboard.py   (DQ_ROOT 를 주면 그 폴더의 코드를 시험)
가짜 시세: 본 표 종목은 전부 제자리(수익 0), 보충 종목 X00001 만 오른다 → 결과에 X00001 이 들었는지가 숫자로 바로 보인다."""
import contextlib, io, json, os, shutil, sqlite3, subprocess, sys, tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(os.environ.get("DQ_ROOT") or Path(__file__).resolve().parents[1]).resolve()
TMP = Path(tempfile.mkdtemp(prefix="extra12_")); T = TMP / "0"; n_build = 0
os.environ["OHLCV_DB"] = str(TMP / "none.db"); os.environ["OHLCV_10Y_DB"] = str(TMP / "none.db")   # import 전에 — 운영 DB 를 못 열게
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
fails = 0


def ok(name, cond, detail=""):
    global fails
    print(f"  {'✓' if cond else '✗'} {name}" + (f" — {detail}" if detail != "" and not cond else ""))
    fails += 0 if cond else 1


DAYS = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-06-01", periods=80)]
REG = DAYS[25]
MAIN = [f"1{i:05d}" for i in range(12)] + [f"2{i:05d}" for i in range(30)]      # 코스피 12 · 코스닥 30
TOP_KQ = ["X00001"] + [f"2{i:05d}" for i in range(9)]                            # 코스닥 상위 10 = 보충 종목 하나 + 본 표 아홉


def build(extra="ok"):
    """새 임시 저장소 꼴(T/repo, T/dh-q7m3k-data)을 만들고 생성기가 거기를 보게 한다. extra: ok | none(표 없음) | empty(빈 표)"""
    global T, n_build
    n_build += 1; T = TMP / str(n_build)
    (T / "repo" / "docs").mkdir(parents=True); (T / "dh-q7m3k-data").mkdir()
    lb.OHLCV_DB = str(T / "dh-q7m3k-data" / "ohlcv.db"); sb.HERE = cs.HERE = T / "repo"; cs.OHLCV = Path(lb.OHLCV_DB)
    o = sqlite3.connect(lb.OHLCV_DB)
    ddl = "CREATE TABLE {} (ticker TEXT, date TEXT, close INTEGER, volume INTEGER, change_pct REAL, shares INTEGER, is_suspended INTEGER, market TEXT, PRIMARY KEY(ticker,date))"
    o.execute(ddl.format("daily_ohlcv"))
    o.executemany("INSERT INTO daily_ohlcv VALUES (?,?,?,?,?,?,?,?)",
                  [(t, d, 1000, 10**6, 0.0, 10**6, 0, "KOSPI" if t[0] == "1" else "KOSDAQ") for t in MAIN for d in DAYS if (t, d) != ("200029", DAYS[30])])
    if extra != "none":
        o.execute(ddl.format("daily_ohlcv_extra"))
    if extra == "ok":
        rows = [("X00001", d, 1000 + 10 * i, 10**6, 0.01, 10**6, 0, "KOSDAQ") for i, d in enumerate(DAYS)]
        rows.append(("X00001", "20260606", 99999, 10**6, 0.0, 10**6, 0, "KOSDAQ"))          # 토요일 — 본 표 달력 밖
        rows.append(("200000", DAYS[30], 77777, 10**6, 0.0, 10**6, 0, "KOSDAQ"))              # 본 표에도 있는 (종목, 날짜)
        rows.append(("200029", DAYS[30], 1000, 10**6, 0.0, 10**6, 0, "KOSDAQ"))               # 본 표에 이 하루만 없는 종목
        o.executemany("INSERT INTO daily_ohlcv_extra VALUES (?,?,?,?,?,?,?,?)", rows)
    o.execute("CREATE TABLE market_daily (series TEXT, date TEXT, close REAL)")
    o.executemany("INSERT INTO market_daily VALUES (?,?,?)", [(s, d, 100.0) for s in ("KOSPI", "KOSDAQ") for d in DAYS])
    o.commit(); o.close()
    h = sqlite3.connect(T / "repo" / "history.db")
    for t, c in (("v3_scores", "final_score_v3"), ("lowvol_scores", "lowvol_score"), ("wu_scores", "wu_score")):
        h.execute(f"CREATE TABLE {t} (run_id TEXT, market TEXT, ticker TEXT, model_id TEXT, {c} REAL, frozen_at TEXT)")
    h.execute("CREATE TABLE stage1_oversold (run_id TEXT, ticker TEXT)")
    h.execute("CREATE TABLE large_final (run_id TEXT, market TEXT, ticker TEXT, per REAL, pbr REAL, rim_spread REAL, div_yield REAL)")
    rows = []
    for d in DAYS[25:]:
        h.execute("INSERT INTO stage1_oversold VALUES (?,?)", (d, "100000"))
        rows += [(d, "kosdaq", t, "lv_b", 100 - i, d) for i, t in enumerate(TOP_KQ + [f"2{i:05d}" for i in range(9, 20)])]
        rows += [(d, "kospi", t, "lv_b", 50 - i, d) for i, t in enumerate(MAIN[:12])]
        for i, t in enumerate(TOP_KQ + ["200029"]):                                             # 대형 후보군 11종목 — 값이 쌀수록 점수가 높다
            h.execute("INSERT INTO large_final VALUES (?,?,?,?,?,?,?)", (d, "kosdaq", t, 5 + i, 0.5 + i / 10, 100 - i, 10 - i / 2))
    h.executemany("INSERT INTO lowvol_scores VALUES (?,?,?,?,?,?)", rows); h.commit(); h.close()
    (T / "repo/docs/leaderboard.json").write_text(json.dumps({"models": [{"model": m, "track": k, "reg_date": REG, "oos_days": 40, "h20": {}, "h5": {}} for m, k in (("lv_b", "lowvol"), ("ls_t1", "large"))]}), encoding="utf-8")
    (T / "repo/docs/models_registry.json").write_text(json.dumps({"sealed": {}, "retired": {}}), encoding="utf-8")


def run(mod):
    """생성기를 임시 폴더에서 돌린다 → (출력, 오류 이름 또는 None)"""
    buf = io.StringIO(); err = None
    with contextlib.redirect_stdout(buf):
        try:
            mod.main()
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
    return buf.getvalue(), err


try:
    with contextlib.redirect_stdout(io.StringIO()):
        import leaderboard as lb, build_scoreboard as sb, build_cross_sim as cs
        import extra_ohlcv
    build()
    cs.MODELS = [("lv_b", "lowvol_scores", "lowvol_score", "lv_b", REG)]; cs.PANELS = [("시험", ["lv_b"], REG)]; cs.MIN_DAYS = 1; cs.TOPN = 10

    print("[1] 합치기 규칙")
    if hasattr(extra_ohlcv, "merge_extra"):
        close, _ = lb.load_ohlcv(); m, mk = extra_ohlcv.merge_extra({"close": close}, db=lb.OHLCV_DB); c = m["close"]
        ok("보충 종목이 들어온다", "X00001" in c.columns and c.at[DAYS[30], "X00001"] == 1300)
        ok("같은 (종목, 날짜)는 본 표 우선", c.at[DAYS[30], "200000"] == 1000, c.at[DAYS[30], "200000"])
        ok("본 표 달력에 없는 날짜는 버린다", list(c.index) == DAYS)
        ok("본 표 칸은 그대로", c[close.columns].where(close.notna()).equals(close))
        ok("보충 종목의 시장도 준다", mk.get("X00001") == "KOSDAQ")
        hole = close.copy(); hole.loc[DAYS[30], "200000"] = np.nan
        ok("본 표에 행이 없는 날만 보충표로 채운다", extra_ohlcv.merge_extra({"close": hole}, db=lb.OHLCV_DB)[0]["close"].at[DAYS[30], "200000"] == 77777)
        def said(sql):
            o = sqlite3.connect(lb.OHLCV_DB); o.execute(sql); o.commit(); o.close(); b = io.StringIO()
            with contextlib.redirect_stdout(b): extra_ohlcv.merge_extra({"close": close}, db=lb.OHLCV_DB)
            return b.getvalue()
        s1 = said(f"INSERT INTO daily_ohlcv_extra VALUES ('X00002','{DAYS[5]}',1000,1,0,1,0,'KOSDAQ')"); s2 = said("DELETE FROM daily_ohlcv_extra WHERE ticker='X00002'")
        ok("한 종목만 끊기면 경고가 아니라 알림 · 다 있으면 조용하다", "· 보충표:" in s1 and "1/2" in s1 and "⚠" not in s1 and s2 == "", (s1, s2))
    else:
        ok("extra_ohlcv.merge_extra 가 있다", False, "합치는 함수 없음")

    print("[2] 성적표")
    keep = sb.observe; used = {}
    sb.observe = lambda con, m, close, *a: (used.setdefault(m["model"], close), keep(con, m, close, *a))[1]
    out, err = run(sb); sb.observe = keep; ok("만들어진다", err is None, err)
    J = {m["model"]: m for m in json.loads((T / "repo/docs/scoreboard.json").read_text(encoding="utf-8"))["models"]}; r = J["lv_b"]
    px = lambda i: 1000 + 10 * i
    anchors = [i for i in range(25, 80) if i + 1 + sb.H < 80]                         # 40일이 끝난 앵커
    want = np.mean([(px(i + 41) / px(i + 1) - 1) * 100 / 10 for i in anchors])         # 코스닥 바구니 = 열 종목 중 X00001 하나만 오른다
    got = r["fix"]["by_market"]["kosdaq"]
    ok("보충 종목이 코스닥 바구니에 든다(열 종목 평균)", abs(got["ret_mean"] - want) < 1e-9, f"{got['ret_mean']} ≠ {want}")
    ok("비교 평균(시장 전체)에도 든다", abs(got["bench_mean"] - want * 10 / 31) < 1e-9, f"{got['bench_mean']} ≠ {want * 10 / 31}")
    up = np.mean([(px(79) / px(e) - 1) * 100 for e in range(26, 80)])                   # 마지막 날까지 산 매수분 54개에서 X00001 의 평균 수익
    ok("꾸준함(steadiness)도 바구니·시장 평균 둘 다 합친 시세", r["steady"] is not None and abs(r["steady"]["last"] - (up / 10 - up / 31) / 2) < 1e-9, r["steady"])
    g = (J["ls_t1"]["fix"] or {}).get("by_market", {}).get("kosdaq", {})
    ok("ls_t1 은 종전대로 보충 종목을 산다(열 종목 평균)", abs(g.get("ret_mean", -1) - want) < 1e-9, g)
    ok("ls_t1 은 종전 시세 길(load_extra_close) 그대로 · 트랙 A 만 새 길", pd.isna(used["ls_t1"].at[DAYS[30], "200029"]) and used["lv_b"].at[DAYS[30], "200029"] == 1000)
    ok("보충표가 끝까지 있으면 낡음 경고가 없다", "보충표 낡음" not in out)
    ok("빠진 칸 로그가 나온다(없음)", "빠진 칸" in out and "없음" in out.split("빠진 칸")[1].splitlines()[0])
    o = sqlite3.connect(lb.OHLCV_DB); o.execute("DELETE FROM daily_ohlcv_extra WHERE date=?", (DAYS[-1],)); o.commit(); o.close()
    out, err = run(sb)
    #   앵커 54개에 X00001 이 한 칸씩: 마지막 앵커는 진입일(=마지막 날) 값이 없고, 나머지 53개는 오늘 값이 없다
    ok("그래도 가격이 없으면 몇 칸인지 적는다", "lv_b 1/53" in out, [x for x in out.splitlines() if "빠진" in x])
    ok("보충표가 낡으면 경고 한 줄", f"보충표 낡음: {DAYS[-1]} 시세가 없는 종목 1/1" in out, out)
    seen = {}
    keep = (sb.regime_split, sb.build_buy_context)
    sb.regime_split = lambda S, reg, close, *a: seen.setdefault("regime", "X00001" in close.columns) and None
    sb.build_buy_context = lambda close, dates: seen.setdefault("buy", "X00001" in close.columns) and None
    run(sb); sb.regime_split, sb.build_buy_context = keep
    ok("국면별 IC·buy_context 는 본 표 그대로", seen == {"regime": False, "buy": False}, seen)
    ok("lb.load_ohlcv 는 본 표만(판정 도구가 같이 쓴다)", "X00001" not in lb.load_ohlcv()[0].columns)

    print("[3] 따라사기")
    build(); out, err = run(cs); ok("만들어진다", err is None, err)
    tr = json.loads((T / "repo/docs/cross_sim.json").read_text(encoding="utf-8"))["trailing"]; t = tr["rows"][0]
    ok("보충 종목을 산다", t["rall"] > 0, t["rall"])
    ok("시장 평균(거래대금 5억 이상 전체)에도 든다", tr["bench"]["r20"] > 0, tr["bench"])
    ok("빠진 칸 로그가 나온다(없음)", "빠진 칸: 없음" in out and "보충표 낡음" not in out)
    pn = json.loads((T / "repo/docs/cross_sim.json").read_text(encoding="utf-8"))["panels"][0]
    ok("비교 창(panels)에서도 산다", pn["rows"] and pn["rows"][0]["cum"] > 0 and pn["bench_cum"] > 0, pn)
    o = sqlite3.connect(lb.OHLCV_DB); o.execute("DELETE FROM daily_ohlcv_extra WHERE date>=?", (DAYS[-10],)); o.commit(); o.close()
    h = sqlite3.connect(T / "repo" / "history.db"); h.execute("INSERT INTO lowvol_scores VALUES (?,?,?,?,?,?)", (DAYS[40], "kosdaq", "Z00009", "lv_b", 999, DAYS[40])); h.commit(); h.close()
    out, err = run(cs)
    ok("두 표 어디에도 없는 뽑힘은 칸 수를 적는다", err is None and "빠진 칸: lv_b 1" in out, (err, out))
    ok("보충표가 멈추면 경고 한 줄", f"보충표 낡음: {DAYS[-1]}" in out and f"마지막 날짜 {DAYS[-11]}" in out, out)
    lost = []; pk = cs.picks_by_day_from_scores(pd.DataFrame({"run_id": [DAYS[0]] * 2, "ticker": ["A", "B"], "s": [2, 1]}), DAYS, 2, {"B"}, **({"lost": lost} if "lost" in cs.picks_by_day_from_scores.__code__.co_varnames else {}))
    ok("시세 없는 뽑힘은 빼되 적어 둔다", pk == {DAYS[0]: ["B"]} and lost == ["A"], (pk, lost))

    print("[4] 보충표를 못 읽으면 실패")
    for kind, label in (("none", "표가 없음"), ("empty", "표가 비어 있음")):
        build(kind)
        for mod, f in ((sb, "scoreboard.json"), (cs, "cross_sim.json")):
            out, err = run(mod)
            ok(f"{f} — {label}: 예외로 끝나고 파일을 쓰지 않는다", err is not None and "보충표" in err and not (T / "repo/docs" / f).exists(), err)
    # 종료코드: 실제로 스크립트로 부른다(저장소 폴더에 산출물이 안 생기게 코드 파일만 임시 폴더로 복사)
    build("none")
    for f in ROOT.glob("*.py"): shutil.copy(f, T / "repo" / f.name)
    for f in ("build_scoreboard.py", "build_cross_sim.py"):
        p = subprocess.run([sys.executable, "-X", "utf8", str(T / "repo" / f)], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=T / "repo",
                           env={**os.environ, "OHLCV_DB": lb.OHLCV_DB})
        ok(f"{f} 종료코드 1", p.returncode == 1 and "보충표" in p.stdout, (p.returncode, p.stdout[-200:]))
finally:
    shutil.rmtree(TMP, ignore_errors=True)
print("\n" + (f"❌ 이슈 #12 보충표 합치기 실패 {fails}" if fails else "✅ 이슈 #12 보충표 합치기 통과"))
sys.exit(1 if fails else 0)
