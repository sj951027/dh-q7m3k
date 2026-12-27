# -*- coding: utf-8 -*-
"""probe_valueup_a.py — 밸류업 공시가 거래소공시의 어느 세부 종류(I001 수시·I002 공정·I003 시장조치·I004 지분·I005·I006)로 오는지
첫 주(2024-05-27~05-31) 한 창만 직접 불러 확인. 수익률 계산 없음. 결과: out_probe_valueup_a.json"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["KR_DART_TAG"] = "probe_valueup"; os.environ["KR_DART_BUDGET"] = "150"
import kr_dart

out = {}
try:
    for dt in ("I001", "I002", "I003", "I004", "I005", "I006"):
        page, rows, total = 1, [], 0
        while True:
            js = kr_dart.api("list", bgn_de="20240527", end_de="20240531", pblntf_detail_ty=dt, last_reprt_at="N",
                             page_no=page, page_count=100)
            if str(js.get("status")) != "000":
                break
            rows += js.get("list", []); total = int(js.get("total_count") or 0)
            if page >= int(js.get("total_page") or 1):
                break
            page += 1
        hit = [(r["rcept_dt"], r["corp_name"], r["corp_cls"], r["report_nm"], r["rcept_no"], r.get("rm")) for r in rows
               if "가치" in r["report_nm"].replace(" ", "")]
        out[dt] = {"total": total, "pages": page, "hits": hit}
        print(dt, total, page, hit, flush=True)
except kr_dart.BudgetError as e:
    print("멈춤", e)
out["used"] = kr_dart.used()
json.dump(out, open(os.path.join(HERE, "out_probe_valueup_a.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("used", out["used"])
