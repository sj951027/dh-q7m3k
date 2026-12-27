# -*- coding: utf-8 -*-
"""pilot_trust_peek2.py — 연결이 안 된 회사 몇 곳의 줄을 눈으로 본다(호출 0)."""
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pilot_trust as P
import pilot_trust_build as B

con, ev = P.load_index()
ms = P.main_set(ev)
ccs = sorted({e["corp_code"] for e in ms})
api = P.api_rows_all(ccs)
arn = {str(r["rcept_no"]): r for l in api.values() for r in l}
by = defaultdict(list)
for e in ms:
    by[e["corp_code"]].append(e)
names = sys.argv[1:] or ["대창단조", "평화홀딩스", "유한양행", "시공테크"]
for nm in names:
    for cc, lst in by.items():
        if lst[0]["corp_name"] != nm:
            continue
        print("=====", nm, cc)
        for e in lst:
            v = None
            tag = ""
            if e["rcept_no"] in arn:
                v = B.api_vals(arn[e["rcept_no"]])
                tag = "API"
            else:
                f = P.RAW / ("doc_%s.json" % e["rcept_no"])
                if f.exists():
                    v = B.parse_doc(json.loads(f.read_text(encoding="utf-8")))[0]
                    tag = "DOC"
            print(" ", e["rcept_dt"], e["rcept_no"], e["kind"], tag,
                  (v.get("ctr_prc"), str(v.get("ctr_pd_bgd")), str(v.get("ctr_pd_edd")), (v.get("cs_iv_bk") or "")[:12]) if v else "")
        for r in api.get(cc, []):
            if str(r["rcept_no"]) not in {e["rcept_no"] for e in lst}:
                v = B.api_vals(r)
                print("  (색인 밖 API)", r["rcept_no"], v.get("ctr_prc"), v.get("ctr_pd_bgd"), v.get("ctr_pd_edd"))
for rno in ("20170811000160", "20160503001193", "20260608000199"):
    f = P.RAW / ("doc_%s.json" % rno)
    rows = B.doc_rows(json.loads(f.read_text(encoding="utf-8")))
    print("=====", rno)
    for r in rows[14:36]:
        print("  ", r)
