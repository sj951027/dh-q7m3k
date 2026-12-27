# -*- coding: utf-8 -*-
"""p00_baseline.py — 공시 목록(list.json)의 달별 건수·칸 모양을 먼저 잰다(호출 약 20건).
물음: 거래소공시(I)·주요사항보고(B)·지분공시(D)가 한 달에 몇 건·몇 쪽인가(2016·2020·2025) · 회사 지정 없이 3개월 넘게 되나 ·
      상폐 회사(corp_cls=E)가 섞여 오나 · 행에 시각이 있나."""
import os, sys, json, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("KR_DART_TAG", "p00_baseline"); os.environ.setdefault("KR_DART_BUDGET", "60")
import kr_dart

out = {}
for ym in ("201603", "202006", "202511"):
    bgn, end = ym + "01", ym + ("31" if ym[4:] == "03" else "30")
    for kind_key, kind in (("pblntf_ty", "I"), ("pblntf_detail_ty", "I001"), ("pblntf_detail_ty", "I002"), ("pblntf_ty", "B"), ("pblntf_ty", "D")):
        js = kr_dart.api("list", bgn_de=bgn, end_de=end, last_reprt_at="N", page_no=1, page_count=100, **{kind_key: kind})
        rows = js.get("list", [])
        cls = collections.Counter(r.get("corp_cls") for r in rows)
        out[f"{ym}_{kind}"] = dict(status=js.get("status"), total_count=js.get("total_count"), total_page=js.get("total_page"),
                                   cls_page1=dict(cls), keys=sorted(rows[0].keys()) if rows else None,
                                   sample=[(r["rcept_no"], r["corp_cls"], r["stock_code"], r["report_nm"], r["rcept_dt"], r.get("rm")) for r in rows[:4]])
        print(ym, kind, js.get("status"), js.get("total_count"), js.get("total_page"), dict(cls))
# 3개월 넘는 창(회사 지정 없음)
js = kr_dart.api("list", bgn_de="20160101", end_de="20160630", pblntf_detail_ty="I001", page_no=1, page_count=100)
print("6개월 창:", js.get("status"), js.get("message"), js.get("total_count"))
out["six_month"] = dict(status=js.get("status"), message=js.get("message"))
json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "out_p00_baseline.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("used", kr_dart.used())
