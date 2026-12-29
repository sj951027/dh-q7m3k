# -*- coding: utf-8 -*-
"""check.py 에서 남은 차이의 원인 확인 (2026-08-03 시장 잣대 · 과매도 점수 불일치 · stage1 대조의 날짜별 꼴)."""
import os, pickle, sqlite3, sys
from pathlib import Path
import numpy as np, pandas as pd
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent; REPO = HERE.parents[3]; DATA = REPO.parent / "dh-q7m3k-data"
S = pickle.load(open(Path(os.environ["SCR"]) / "S_state.pkl", "rb")); cal = [str(x) for x in S["cal"]]; tk = list(S["tk"])
ro = lambda p: sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
con = ro(DATA / "ohlcv.db"); con.execute("PRAGMA query_only=ON")
print("시장이 바뀐 종목", con.execute("SELECT ticker,COUNT(DISTINCT market) FROM daily_ohlcv WHERE date<='20261103' GROUP BY 1 HAVING COUNT(DISTINCT market)>1").fetchall())
t = cal.index("20260803"); a, b = cal[t], cal[t + 41]
r = con.execute("SELECT date,open,high,low,close,volume,is_suspended FROM daily_ohlcv WHERE ticker='121850' AND date>=? AND date<=? ORDER BY date", (a, b)).fetchall()
print("121850", len(r), r[:3], r[-10:])
h = ro(REPO / "history.db"); h.execute("PRAGMA query_only=ON")
d = pd.read_sql("SELECT run_id,ticker,oversold_score s FROM stage1_oversold WHERE run_id<='20261103'", h); d["run_id"] = d.run_id.astype(str)
ci = {c: i for i, c in enumerate(cal)}; ti = {k: i for i, k in enumerate(tk)}
print("run 범위", d.run_id.min(), d.run_id.nunique(), "달력 밖", sorted(set(d.run_id) - set(ci))[:10])
d = d[d.run_id.isin(ci) & d.ticker.isin(ti)]; I = [ci[x] for x in d.run_id]; J = [ti[k] for k in d.ticker]
d["my"] = S["OS"][I, J]; d["u"] = S["U1"][I, J]; d["bad"] = (d.s - d.my).abs() > .1001
print("NaN 내쪽", d.my.isna().mean()); x = d.dropna(subset=["my"]); x = x[x.u]
g = x.groupby("run_id").bad.agg(["mean", "size"]); print("U1 안 불일치율", x.bad.mean(), "\n", g.sort_values("mean").tail(12)); print("날짜별 중앙", g["mean"].median())
print("종목별", x.groupby("ticker").bad.sum().sort_values().tail(8).to_dict(), "불일치 종목 수", x[x.bad].ticker.nunique())
