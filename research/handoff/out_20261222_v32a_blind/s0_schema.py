# -*- coding: utf-8 -*-
"""스키마·기초 확인 (읽기 전용)."""
import sqlite3, os
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
H = os.path.join(ROOT, "history.db").replace("\\", "/")
O = os.path.abspath(os.path.join(ROOT, "..", "dh-q7m3k-data", "ohlcv.db")).replace("\\", "/")
h = sqlite3.connect(f"file:{H}?mode=ro", uri=True)
o = sqlite3.connect(f"file:{O}?mode=ro", uri=True)
for con, tabs in ((h, ["v3_scores", "stage1_oversold", "stage3_final"]), (o, ["daily_ohlcv", "daily_flows"])):
    for t in tabs:
        print("==", t)
        for r in con.execute(f"pragma table_info({t})"):
            print("  ", r[1], r[2])
        for r in con.execute(f"select * from {t} order by rowid desc limit 2"):
            print("   ex:", r)
print("distinct model_id:", h.execute("select model_id,count(*),min(run_id),max(run_id) from v3_scores group by 1").fetchall())
print("flows max dates:", o.execute("select date,count(*) from daily_flows group by 1 order by 1 desc limit 5").fetchall())
print("ohlcv max dates:", o.execute("select date,count(*) from daily_ohlcv group by 1 order by 1 desc limit 5").fetchall())
print("v32a runs:")
for r in h.execute("select run_id,market,count(*),sum(final_score_v3>-999),min(frozen_at),max(frozen_at) from v3_scores where model_id='v32a' and run_id>='20261020' group by 1,2 order by 1,2"):
    print("  ", r)
