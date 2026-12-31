# -*- coding: utf-8 -*-
"""이슈 #15 ③ 실측 3 — 매일 도는 다른 코드에 같은 하루 어긋남이 있는지 꾸민 시세로 찔러 본다(운영 DB·네트워크 무접촉).
한 종목 A 가 하루만 두 배가 된다. 신호일 = 20번째 날(t). 그 하루가 t+1(사는 날 — 세면 안 됨)일 때와 t+2(첫 보유일 — 세야 함)일 때 결과에 들어가는지 본다.
실행: python -X utf8 research/issue8_15_audit_20261231/c15c_other_paths.py   (DQ_ROOT 로 저장소 지정)"""
import os, sys, tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(os.environ.get("DQ_ROOT") or Path(__file__).resolve().parents[2]).resolve()
os.environ["OHLCV_DB"] = str(Path(tempfile.gettempdir()) / "없는파일.db")          # 운영 DB 를 못 열게
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
import build_cross_sim as cs, build_v32a_page as pg, leaderboard as lb, paper_engine as pe, v3_backtest as bt, validate_scores as vs

DAYS = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-05-04", periods=90)]; T = 20
TK = ["A"] + [f"B{i:02d}" for i in range(40)]


def close(jump):
    """A 는 jump 날부터 두 배, 나머지는 제자리(아주 조금씩 다르게 움직여 순위가 갈리게)."""
    c = pd.DataFrame(100.0, index=DAYS, columns=TK) * (1 + np.outer(np.arange(90), np.arange(41)) * 1e-7)
    c.loc[DAYS[jump]:, "A"] *= 2
    return c


def ic_probe(c):
    """leaderboard.model_ic 은 순위라 급등 크기가 안 보인다 → 1.3배(32% 컷 안)로 줄여 A 가 1등(점수도 1등)이 되면 IC 가 오르는지 본다."""
    c = c.copy(); c["A"] = np.where(c["A"] > 150, c["A"] / 2 * 1.3, c["A"])
    s = pd.DataFrame({"run_id": DAYS[T], "market": "kospi", "ticker": TK, "score": np.arange(41)[::-1].astype(float)})
    base = lb.model_ic(s, close(89).assign(A=100.0), 90, {d: i for i, d in enumerate(DAYS)}, set())[5]["ic"]
    return lb.model_ic(s, c, 90, {d: i for i, d in enumerate(DAYS)}, set())[5]["ic"] > base + 1e-6


def v32a(c):
    s = pd.DataFrame([(DAYS[T], m, t, mid, 1.0) for m in ("kospi", "kosdaq") for mid, t in ((pg.MODEL, "A"), (pg.REF, "B00"))], columns=["run_id", "market", "ticker", "model_id", "score"])
    return pg.d20_rows(s, c, {d: i for i, d in enumerate(DAYS)}, set(), None).D20.iloc[0] > 50


def backtest(c):
    f = bt.forward_returns(c.T, DAYS, pd.Series("kospi", index=TK), [1, 2, 3])
    return f[(f.run_id == DAYS[T]) & (f.ticker == "A") & (f.h == 3)].ret.iloc[0] > 0.5


P = [("build_cross_sim.simulate (따라사기)", lambda c: cs.simulate({DAYS[T]: ["A"]}, c, DAYS, DAYS[T], DAYS[-1]).add(1).prod() > 1.5),
     ("paper_engine.simulate (모의 계좌 paper_account)", lambda c: pe.simulate(DAYS, c, {DAYS[T]: ["A"]}, slots=1, cost=0.0)[0]["nav"].iloc[-1] > 1.5),
     ("validate_scores.forward_return_from_series (compute_ic 카드)", lambda c: vs.forward_return_from_series(c["A"].set_axis(pd.to_datetime(DAYS)), DAYS[T], 5)[1] > 50),
     ("leaderboard.model_ic (판정표 · large_verdict 도 같은 식)", ic_probe),
     ("build_v32a_page.d20_rows (v32a 관측)", v32a),
     ("v3_backtest.forward_returns (2.55단계 로그)", backtest)]
print("| 셈 | 사는 날(t+1) 급등을 세나 | 첫 보유일(t+2) 급등을 세나 |\n|---|---|---|")
for name, f in P:
    a, b = bool(f(close(T + 1))), bool(f(close(T + 2)))
    print(f"| {name} | {'센다 ← 어긋남' if a else '안 센다'} | {'센다' if b else '안 센다 ← 어긋남'} |")
print("\n식을 눈으로 읽은 것(함수가 DB·main 안에 묶여 있어 못 찔러 봄) — 줄 번호는 지금 코드")
for file, pats in (("build_recent_ic.py", ["fwd = close.iloc"]), ("build_scoreboard.py", ["e = close.iloc[t + 1]; done", "r_fix =", "r = close.iloc[t + 1 + h]", "b40 = "]),
                   ("large_verdict.py", ["fwd = close.iloc"]), ("build_large_test.py", ["fwd = close.iloc"]), ("build_daily_lists.py", ["p0 = close.iloc[t]", "chg = round"]), ("le_obs_3m.py", ["p0 = close.iloc[t]"]), ("build_lead_page.py", ["p0 = r.get"])):
    for n, line in enumerate((ROOT / file).read_text(encoding="utf-8").splitlines(), 1):
        if any(p in line for p in pats):
            print(f"  {file}:{n}: {line.strip()[:130]}")
