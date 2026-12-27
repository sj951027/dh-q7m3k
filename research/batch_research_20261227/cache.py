# -*- coding: utf-8 -*-
"""10년 시세를 한 번만 읽어 임시 폴더에 저장(읽기 전용 · 끝 2026-09-11 · 전 종목 — 오류 종목 둘은 common.load 가 뺀다). 수익은 계산하지 않는다."""
import sqlite3, sys, time
from pathlib import Path
import numpy as np, pandas as pd
t0 = time.time(); out = Path(sys.argv[1]); db = Path(sys.argv[2]).resolve()
con = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
px = pd.read_sql("SELECT ticker, date, open, high, low, close, volume FROM prices WHERE date<='20260911'", con)
meta = pd.read_sql("SELECT ticker, name, market, listed, delisted, status, note FROM meta", con)
ix = pd.read_sql("SELECT series, date, close FROM index_daily WHERE date<='20260911'", con); con.close()
assert px.date.max() == "20260911"
D, di = np.unique(px.date.values.astype("U8"), return_inverse=True); T, tj = np.unique(px.ticker.values.astype("U6"), return_inverse=True)
z = {}
for c in ("open", "high", "low", "close", "volume"):
    m = np.full((len(D), len(T)), np.nan); m[di, tj] = px[c].values.astype(float); z[c] = m
K = ix.pivot(index="date", columns="series", values="close").reindex(D)
np.savez(out / "px10y.npz", D=D, T=T, kospi=K.KOSPI.values.astype(float), kosdaq=K.KOSDAQ.values.astype(float), **z)
meta.to_pickle(out / "meta.pkl"); print(len(D), len(T), f"{time.time()-t0:.0f}s")
