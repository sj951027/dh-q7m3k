# -*- coding: utf-8 -*-
"""3단계: 내부 요청이 로그인 없이 되는지 — 2016-01 반환 30행 + 건수."""
import sys, json
sys.path.insert(0, r"C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/research/kr_events_20261227")
from lockup_seibro import query
from lockup_web import counts

st, rows, tx = query("list", "20160101", "20160131", 1, 30, "1")
print(st, len(tx), len(rows))
print(tx[:1200])
for r in rows[:5]:
    print(json.dumps(r, ensure_ascii=False))
st, n, tx = query("cnt", "20160101", "20160131", 1, 30, "1")
print("cnt", st, n, tx[:300])
print(counts())
