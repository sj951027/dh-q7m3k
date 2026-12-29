# -*- coding: utf-8 -*-
"""점수 불일치 크기(원본 함수 vs calc) · stage1 20260714/16 이 다른 날짜 값인지."""
import ast, os, pickle, sqlite3, sys
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np, pandas as pd
HERE = Path(__file__).resolve().parent; REPO = HERE.parents[3]; DATA = REPO.parent / "dh-q7m3k-data"
S = pickle.load(open(Path(os.environ["SCR"]) / "S_state.pkl", "rb")); cal = [str(x) for x in S["cal"]]; tk = list(S["tk"]); OS = S["OS"]
src = (REPO / "screener_fdr_v2_6.py").read_text(encoding="utf-8"); ns = dict(np=np, pd=pd)
exec(compile(ast.Module([n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name.startswith(("calculate_", "analyze_ticker"))], []), "s", "exec"), ns)
con = sqlite3.connect(f"file:{(DATA/'ohlcv.db').as_posix()}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
for day in ("20240905", "20250616", "20260803"):
    t = cal.index(day); f = (datetime.strptime(day, "%Y%m%d") - timedelta(days=400)).strftime("%Y%m%d")
    p = pd.read_sql("SELECT ticker,date,open Open,high High,low Low,close Close,volume Volume FROM daily_ohlcv WHERE date>=? AND date<=? AND is_suspended=0 AND date<='20261103' ORDER BY ticker,date", con, params=(f, day))
    for k, g in p.groupby("ticker"):
        j = tk.index(k)
        if not S["U1"][t, j] or len(g) < 50: continue
        ns["_get_prices"] = lambda *a, _d=g: _d.drop(columns=["ticker", "date"]).copy()
        o = ns["analyze_ticker"](k, {}, None, "", "")
        if o is None: continue
        s = ns["calculate_oversold_score"](o)
        if abs(s - OS[t, j]) > 1e-9: print(day, k, len(g), "원본", s, "calc", OS[t, j], {q: o[q] for q in ("RSI", "Stoch_K", "BB_pct", "return_1m_%", "volume_vs_avg", "drawdown_52w_high_%")})
h = sqlite3.connect(f"file:{(REPO/'history.db').as_posix()}?mode=ro", uri=True); h.execute("PRAGMA query_only=ON")
for r in ("20260714", "20260716"):
    d = pd.read_sql("SELECT ticker,oversold_score s FROM stage1_oversold WHERE run_id=? AND run_id<='20261103'", h, params=(r,)).dropna(); d = d[d.ticker.isin(tk)]
    J = [tk.index(k) for k in d.ticker]; i = cal.index(r) if r in cal else None
    print(r, {cal[q]: round(float((np.abs(d.s.values - OS[q, J]) < .1001).mean()), 3) for q in range(i - 2, i + 3)})
