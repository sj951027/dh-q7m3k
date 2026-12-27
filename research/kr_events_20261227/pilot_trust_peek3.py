# -*- coding: utf-8 -*-
"""pilot_trust_peek3.py — [첨부추가]·사슬 중간 [기재정정] 원문의 모양(호출 0)."""
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pilot_trust as P
import pilot_trust_build as B

con, ev = P.load_index()
ms = P.main_set(ev)
c = Counter()
n = 0
for e in ms:
    if e["kind"] not in ("첨부추가", "기재정정"):
        continue
    f = P.RAW / ("doc_%s.json" % e["rcept_no"])
    if not f.exists():
        continue
    files = json.loads(f.read_text(encoding="utf-8"))
    rows = B.doc_rows(files)
    v, miss, nr = B.parse_doc(files)
    hits = [i for i, r in enumerate(rows) if __import__("re").match(r"^1\.?계약금액", r[0].replace(" ", ""))]
    lag = (B.d8(e["rcept_dt"]) - v["bddd"]).days if v.get("bddd") else None
    c[(e["kind"], "금액줄 %d개" % len(hits), "결의~접수 %s" % ("모름" if lag is None else "0" if lag == 0 else "1~7" if 0 < lag <= 7 else "8+" if lag > 7 else "음수"))] += 1
    if e["kind"] == "기재정정" and n < 2:
        n += 1
        print("=====", e["rcept_no"], e["corp_name"], list(files.keys()))
        for r in rows[:45]:
            print("  ", [x[:50] for x in r])
for k, v in sorted(c.items()):
    print(k, v)
