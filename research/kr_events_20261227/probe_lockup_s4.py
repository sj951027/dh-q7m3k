# -*- coding: utf-8 -*-
"""4단계: 한 번에 받는 범위 — 인자로 받은 (d1 d2 dt_type) 를 1..100000 으로 한 번에 요청, 행 수와 건수 비교.
usage: probe_lockup_s4.py d1 d2 dt_type [cnt]"""
import sys, json
sys.path.insert(0, r"C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/research/kr_events_20261227")
from lockup_seibro import query
from lockup_web import counts

d1, d2, dt = sys.argv[1], sys.argv[2], sys.argv[3]
if len(sys.argv) > 4:
    st, n, tx = query("cnt", d1, d2, 1, 30, dt)
    print("cnt", st, n)
st, rows, tx = query("list", d1, d2, 1, 100000, dt)
print("list", st, len(tx), len(rows))
if rows:
    key = "RETURN_DT" if dt == "1" else "FIRST_SAFEDP_DT"
    ds = sorted(r.get(key, "") for r in rows)
    print("min/max", key, ds[0], ds[-1])
    print(json.dumps(rows[0], ensure_ascii=False))
    print(json.dumps(rows[-1], ensure_ascii=False))
else:
    print(tx[:600])
print(counts())
