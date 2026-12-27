# -*- coding: utf-8 -*-
"""probe_capex 개발용: 색인이 차기 전, 세 시기의 거래소공시 몇 쪽에서 '시설투자' 제목을 찾아 원문 꼴을 본다."""
import os, sys, json, re
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["KR_DART_TAG"] = "probe_capex"; os.environ["KR_DART_BUDGET"] = "200"
import kr_dart

RAW = HERE / "raw" / "capex"; RAW.mkdir(parents=True, exist_ok=True)
found = []
try:
    for bgn, end in (("20160301", "20160310"), ("20210601", "20210607"), ("20260302", "20260306")):
        for page in range(1, 6):
            js = kr_dart.api("list", bgn_de=bgn, end_de=end, pblntf_ty="I", last_reprt_at="N", page_no=page, page_count=100)
            if js.get("status") != "000":
                print(bgn, page, js.get("status"), js.get("message")); break
            hit = [r for r in js["list"] if "시설투자" in r["report_nm"]]
            found += hit
            print(bgn, page, "/", js.get("total_page"), "total", js.get("total_count"), "hit", len(hit))
            if page >= int(js.get("total_page", 1)):
                break
    for r in found:
        print(r["rcept_no"], r["rcept_dt"], r["corp_cls"], r["corp_name"], "|", r["report_nm"].strip(), "|", r.get("rm"))
    done = {}
    for r in found:
        y = r["rcept_dt"][:4]
        if done.get(y, 0) >= 2:
            continue
        files = kr_dart.document(r["rcept_no"])
        done[y] = done.get(y, 0) + 1
        for n, t in files.items():
            (RAW / ("%s__%s" % (r["rcept_no"], n))).write_text(t, encoding="utf-8")
            print("DOC", r["rcept_no"], n, len(t))
except kr_dart.BudgetError as e:
    print("BUDGET", e)
print("used", kr_dart.used())
(HERE / "raw" / "capex" / "_dev_found.json").write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
