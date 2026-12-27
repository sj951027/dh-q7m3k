# -*- coding: utf-8 -*-
"""6단계: 가장 이른 날짜 · 등록일 기준 화면이 과거 등록분을 남기는지. 4요청."""
import sys, json
from collections import Counter
sys.path.insert(0, r"C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/research/kr_events_20261227")
from lockup_seibro import query
from lockup_web import counts

st, n, tx = query("cnt", "19800101", "20151231", 1, 30, "1")
print("반환 ~2015 건수", st, n)
st, rows, tx = query("list", "19800101", "20031231", 1, 100000, "1")
ds = sorted(r["RETURN_DT"] for r in rows)
print("반환 1980~2003 행", len(rows), ds[:1], ds[-1:], dict(sorted(Counter(d[:4] for d in ds).items())))
st, rows, tx = query("list", "20150901", "20150930", 1, 100000, "0")
print("등록 2015-09 행", st, len(rows))
for r in rows:
    if r["SHOTN_ISIN"] in ("217730",):
        print(json.dumps(r, ensure_ascii=False))
print(json.dumps(rows[:2], ensure_ascii=False))
st, n, tx = query("cnt", "20160101", "20261227", 1, 30, "0")
print("등록 2016~2026 건수", st, n)
print(counts())
