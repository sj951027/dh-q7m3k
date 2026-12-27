# -*- coding: utf-8 -*-
"""verify_insider_peek2.py — 실측자 캐시(원문 110건)를 다시 읽어 '행이 늘 8칸' 주장을 확인(DART 호출 없음)."""
import json, sys, os
from pathlib import Path
from collections import Counter, defaultdict
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import probe_insider as P
os.environ["KR_DART_TAG"] = "verify_insider"; os.environ["KR_DART_BUDGET"] = "70"
recs = json.loads((HERE / "raw" / "probe_insider" / "parsed_sample.json").read_text(encoding="utf-8"))
by = defaultdict(Counter)
first9 = None
for r in recs:
    f = HERE / "raw" / "probe_insider" / ("doc_%s.json" % r["rcept_no"])
    xml = "\n".join(json.loads(f.read_text(encoding="utf-8")).values())
    D = [t for t in P.tables(xml) if any("보고사유" in "".join(x).replace(" ", "") and "변동일" in "".join(x) for x in t[:3])]
    has_plan = "거래계획보고일자" in xml
    by[r["rcept_dt"][:4]]["docs"] += 1
    by[r["rcept_dt"][:4]]["plan_col"] += has_plan
    for x in D[-1]:
        if len(x) >= 7 and P.to_date(x[1]):
            by[r["rcept_dt"][:4]]["len%d" % len(x)] += 1
    if has_plan and (first9 is None or r["rcept_dt"] < first9):
        first9 = r["rcept_dt"]
for y in sorted(by):
    print(y, dict(by[y]))
print("거래계획보고일자 칸이 있는 가장 이른 접수일(실측자 표본):", first9)
print("없는 가장 늦은 접수일:", max(r["rcept_dt"] for r in recs if "거래계획보고일자" not in
      "\n".join(json.loads((HERE / "raw" / "probe_insider" / ("doc_%s.json" % r["rcept_no"])).read_text(encoding="utf-8")).values())))
o = json.loads((HERE / "out_probe_insider.json").read_text(encoding="utf-8"))
q = o["B_index"]["D002_quarter"]
print("분기 합", sum(q.values()), "2025", sum(v for k, v in q.items() if k[:4] == "2025"), "2026", sum(v for k, v in q.items() if k[:4] == "2026"),
      "2026 분기별", {k: v for k, v in q.items() if k[:4] == "2026"})
# 거래계획보고일자 칸에 값이 든 줄
n = 0
for r in recs:
    f = HERE / "raw" / "probe_insider" / ("doc_%s.json" % r["rcept_no"])
    xml = "\n".join(json.loads(f.read_text(encoding="utf-8")).values())
    D = [t for t in P.tables(xml) if any("보고사유" in "".join(x).replace(" ", "") and "변동일" in "".join(x) for x in t[:3])]
    for x in D[-1]:
        if len(x) == 9 and P.to_date(x[1]) and x[8].strip() not in ("-", ""):
            n += 1; print("  계획일 값:", r["rcept_dt"], x[0], x[8])
print("거래계획보고일자 값이 든 줄", n)
