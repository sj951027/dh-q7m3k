# -*- coding: utf-8 -*-
"""보조 점검 (읽기 전용): 수급표 받은 날 분포 · q 분포 · 0015N0 · 앵커 차가 큰 날의 칸."""
import sqlite3, os, csv
from collections import defaultdict
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
O = os.path.abspath(os.path.join(ROOT, "..", "dh-q7m3k-data", "ohlcv.db")).replace("\\", "/")
H = os.path.join(ROOT, "history.db").replace("\\", "/")
o = sqlite3.connect(f"file:{O}?mode=ro", uri=True)
h = sqlite3.connect(f"file:{H}?mode=ro", uri=True)
print("수급표 행(20261026~20261221) 받은 날 − 행 날짜 관계:")
print(o.execute("""select sum(substr(fetched_at,1,8)>date), sum(substr(fetched_at,1,8)<=date), sum(fetched_at is null), count(*)
                   from daily_flows where date>='20261026' and date<='20261221'""").fetchall())
print("fetched_at 모양 표본:", o.execute("select distinct substr(fetched_at,1,8) from daily_flows where date>='20261026' and date<='20261221' order by 1").fetchall()[:20])
print("0015N0 ohlcv:", o.execute("select date,close,volume,is_suspended from daily_ohlcv where ticker='0015N0' and date<='20261221' order by date limit 8").fetchall())
print("0015N0 flows:", o.execute("select date,close from daily_flows where ticker='0015N0' and date<='20261221' order by date limit 5").fetchall())
print("0015N0 scores:", h.execute("select run_id,market,model_id,final_score_v3 from v3_scores where ticker='0015N0' and run_id<='20261221' order by 1 limit 8").fetchall())
print("0015N0 stage1:", h.execute("select run_id,name,price from stage1_oversold where ticker='0015N0' and run_id<='20261221' order by 1 limit 5").fetchall())
# q 분포: 체결 칸의 사는 날·파는 날
px = {}; fl = {}
qs = []
seen = set()
with open(os.path.join(HERE, "cells.csv"), encoding="utf-8") as f:
    for r in csv.DictReader(f):
        if not r["sell"]:
            continue
        for d, p in ((r["buy"], r["p_buy"]), (r["sell"], r["p_sell"])):
            k = (r["ticker"], d)
            if k in seen:
                continue
            seen.add(k)
            x = o.execute("select close from daily_flows where ticker=? and date=?", k).fetchone()
            if x and x[0]:
                qs.append((float(p) / x[0], k))
qs.sort()
n = len(qs)
print("q(DB÷공식) 종목·날짜", n, "개: 최소", qs[0], "최대", qs[-1])
print("q==1 정확히:", sum(1 for q, _ in qs if q == 1.0), " |q-1|>0.5%:", sum(1 for q, _ in qs if abs(q - 1) > 0.005), " |q-1|>2%:", sum(1 for q, _ in qs if abs(q - 1) > 0.02))
print("가장 먼 10개:", sorted(qs, key=lambda x: -abs(x[0] - 1))[:10])
byd = defaultdict(lambda: [0, 0])
for q, (t, d) in qs:
    byd[d][0] += 1
    byd[d][1] += (q != 1.0)
print("날짜별 (칸 수, q≠1 수):", sorted((d, v[0], v[1]) for d, v in byd.items()))
