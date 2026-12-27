# -*- coding: utf-8 -*-
"""시세 행렬 px10y.npz 가 ohlcv_10y.db prices(date<='20260911') 원본과 같은지 확인. 읽기 전용."""
import sqlite3, time
from pathlib import Path
import numpy as np, pandas as pd
t0 = time.time()
REPO = Path(__file__).resolve().parents[3]; DB = (REPO.parent / "dh-q7m3k-data" / "ohlcv_10y.db").resolve()
z = np.load(r"C:/Users/SAMSUNG/AppData/Local/Temp/claude/s/010207700276/scratchpad/px10y.npz")
D, T = z["D"].astype(str), z["T"].astype(str)
con = sqlite3.connect(f"{DB.as_uri()}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
q = con.execute("SELECT count(*), count(close), count(volume), sum(close), sum(volume), count(DISTINCT ticker), count(DISTINCT date) FROM prices WHERE date<='20260911'").fetchone()
C, V = z["close"], z["volume"]
n = (int((np.isfinite(C) | np.isfinite(V)).sum()), int(np.isfinite(C).sum()), int(np.isfinite(V).sum()), float(np.nansum(C)), float(np.nansum(V)), len(T), len(D))
for k, a, b in zip(("행", "close 있음", "volume 있음", "sum close", "sum volume", "종목", "날"), q, n):
    print(f"{k:12s} DB {a!r:>24} npz {b!r:>24} 상대차 {abs(a-b)/abs(a):.2e}")
rng = np.random.default_rng(20261227); pick = sorted(rng.choice(len(T), 30, replace=False)); di = {d: i for i, d in enumerate(D)}
cols = ("open", "high", "low", "close", "volume"); M = {"close": C, "volume": V}
bad = {c: 0 for c in cols}; rows = 0; extra = 0
sub = {c: (M[c] if c in M else z[c])[:, pick] for c in cols}
for k, j in enumerate(pick):
    x = pd.read_sql("SELECT date, open, high, low, close, volume FROM prices WHERE ticker=? AND date<='20260911'", con, params=(T[j],))
    i = x.date.map(di).values; rows += len(x); mask = np.ones(len(D), bool); mask[i] = False
    for c in cols:
        a = x[c].values.astype(float); b = sub[c][i, k]
        bad[c] += int((~((a == b) | (np.isnan(a) & np.isnan(b)))).sum()); extra += int(np.isfinite(sub[c][mask, k]).sum())
print("무작위 30종목 행", rows, "다른 칸", bad, "DB 에 없는데 npz 에 있는 칸", extra)
for s, key in (("KOSPI", "kospi"), ("KOSDAQ", "kosdaq")):
    x = pd.read_sql("SELECT date, close FROM index_daily WHERE series=? AND date<='20260911'", con, params=(s,)).set_index("date").close.reindex(D).values.astype(float)
    print(s, "지수 다른 날", int((~((x == z[key]) | (np.isnan(x) & np.isnan(z[key])))).sum()))
con.close(); print(f"{time.time()-t0:.0f}s")
