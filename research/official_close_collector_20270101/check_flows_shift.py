# -*- coding: utf-8 -*-
"""덤으로 나온 것 확인: 수급표(daily_flows) 종가가 '다음 거래일 종가'로 하루 밀린 종목이 얼마나 있나. 읽기 전용 · 네트워크 없음.
2026-09-11 까지만 본다 — 그때까지는 시세 DB 종가가 공식 종가라 그것과 바로 견줄 수 있다. 세 칸 넘게 이어서 밀린 것만 센다."""
import sqlite3
import sys
from pathlib import Path

import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
DB = Path(__file__).resolve().parents[3] / "dh-q7m3k-data" / "ohlcv.db"
con = sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)
x = pd.read_sql("""SELECT o.ticker, o.date, o.close, o.volume, f.close AS flow FROM daily_ohlcv o LEFT JOIN
                   (SELECT * FROM daily_flows WHERE substr(replace(fetched_at, '-', ''), 1, 8) > date) f USING(ticker, date)
                   WHERE o.date BETWEEN '20260428' AND '20260911' ORDER BY 1, 2""", con)
con.close()
g = x.groupby("ticker")
nxt = g.close.shift(-1)
x["shift"] = ((x.flow - nxt).abs() <= 1.01) & ((x.flow - x.close).abs() > 1.01)
run = (x["shift"] != g["shift"].shift()).cumsum()
x["long"] = x["shift"] & (x.groupby(["ticker", run])["shift"].transform("sum") >= 3)
bad = x[x["long"]]
halted = set(x.ticker[x.volume == 0])
n, m = int(x.flow.notna().sum()), x.ticker[x.flow.notna()].nunique()
print(f"견준 칸 {n:,} · 종목 {m:,} | 밀린 칸 {len(bad):,}({len(bad) / n:.2%}) · 종목 {bad.ticker.nunique()} · 그중 이 기간에 거래량 0 인 날이 있던 종목 {len(set(bad.ticker) & halted)}(전체에서는 {len(halted)})")
print(bad.groupby("ticker").date.agg(["min", "max", "size"]).sort_values("size", ascending=False).head(12).to_string())
