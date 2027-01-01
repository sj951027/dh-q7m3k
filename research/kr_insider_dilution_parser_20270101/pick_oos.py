# -*- coding: utf-8 -*-
"""처음 보는 공시 표본 고르기(OOS_PLAN.md). 사용: python pick_oos.py <.env> <ohlcv.db>  — 목록·요약 호출만 하고 본문은 받지 않는다."""
import glob
import json
import random
import sqlite3
import sys
from pathlib import Path

import dart_gate as g
from kr_filing_parser.titles import classify

ENV, DB = sys.argv[1:3]
rnd = random.Random(20270101)
seen = {Path(f).stem[4:] for f in glob.glob(str(g.RAW / "doc_*.zip"))}


def api(ep, **p):
    return json.loads(g.get(ep, p, ENV)[0]).get("list", [])


out = []


def take(rows, n, why):
    rows = sorted((r for r in rows if r["rcept_no"] not in seen), key=lambda r: r["rcept_no"])
    for r in rnd.sample(rows, min(n, len(rows))):
        out.append(dict({k: r.get(k, "") for k in ("rcept_no", "rcept_dt", "report_nm", "rm", "corp_code", "corp_cls", "stock_code")}, group="RANDOM", why=why))


d = api("list.json", bgn_de="20261109", end_de="20261113", pblntf_ty="D", page_no="2", page_count="100")
take([r for r in d if classify(r["report_nm"]).kind == "INSIDER"], 5, "임원 소유")
take([r for r in d if classify(r["report_nm"]).kind == "MAJOR_HOLDER"], 2, "대량보유")
con = sqlite3.connect(f"file:{Path(DB).as_posix()}?mode=ro", uri=True)
loc = [dict(rcept_no=a, rcept_dt=b, stock_code=c, report_nm=n, corp_cls=m) for a, b, c, n, m in con.execute(
    "SELECT rcept_no,rcept_dt,ticker,report_nm,market FROM dart_events WHERE rcept_dt>='20240101' AND event_type IN ('paid_in','cb','bw','eb')")]
for kind, corr, why in (("PAID_IN", "", "유상증자 원본"), ("PAID_IN", "CONTENT", "유상증자 정정"), ("CB", None, "CB"), ("BW", "", "BW 원본"), ("BW", "CONTENT", "BW 정정"), ("EB", "", "EB 원본")):
    take([r for r in loc if (t := classify(r["report_nm"])).kind == kind and t.needs_document and corr in (None, t.correction)], 1, why)
c = api("list.json", corp_code="01416642", bgn_de="20260101", end_de="20261231", pblntf_ty="I", page_no="1", page_count="100")   # 1차에 받은 응답(캐시)
take([r for r in c if classify(r["report_nm"]).kind == "REPRICE"], 1, "가격 조정")
(g.HERE / "out" / "oos_sample.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
for r in out:
    print(r["why"], r["rcept_no"], r["report_nm"].strip(), r["stock_code"])
print("지분 목록", len(d), "누적 호출", g.used())
