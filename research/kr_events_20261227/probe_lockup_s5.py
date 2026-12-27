# -*- coding: utf-8 -*-
"""5단계: 반환일 기준 2017~2026 연 1회씩 + 미래(2026-12-28~2027-12-31) + 등록일 기준 2026-10~12. 12요청."""
import sys
sys.path.insert(0, r"C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/research/kr_events_20261227")
from lockup_seibro import query
from lockup_web import counts

jobs = [("%d0101" % y, "%d1231" % y, "1") for y in range(2017, 2026)]
jobs += [("20260101", "20261227", "1"), ("20261228", "20271231", "1"), ("20261001", "20261227", "0")]
for d1, d2, dt in jobs:
    st, rows, tx = query("list", d1, d2, 1, 100000, dt)
    print(d1, d2, dt, st, len(tx), len(rows), flush=True)
print(counts())
