# -*- coding: utf-8 -*-
"""probe_supply_peek.py — 원문 구조를 눈으로 보려고 몇 건만 받는다(raw/ 에 저장 · 이미 있으면 다시 안 받음)."""
import os, sys, json
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["KR_DART_TAG"] = "probe_supply"; os.environ["KR_DART_BUDGET"] = "220"
import kr_dart
RAW = HERE / "raw" / "supply"; RAW.mkdir(parents=True, exist_ok=True)

def get_doc(rn):
    p = RAW / (rn + ".json")
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    d = kr_dart.document(rn)
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d

if __name__ == "__main__":
    day = sys.argv[1] if len(sys.argv) > 1 else "20240315"
    hits = []
    page = 1
    while True:
        js = kr_dart.api("list", bgn_de=day, end_de=day, pblntf_ty="I", page_no=page, page_count=100, last_reprt_at="N")
        for r in js.get("list", []):
            if "공급계약" in r["report_nm"]:
                hits.append(r)
        if page >= int(js.get("total_page", 1)):
            break
        page += 1
    print("total", js.get("total_count"), "hits", len(hits))
    for r in hits:
        print(r["rcept_no"], r["corp_cls"], r["corp_name"], r["report_nm"], r.get("rm"))
    for r in hits[:3] + [h for h in hits if "정정" in h["report_nm"]][:2]:
        d = get_doc(r["rcept_no"])
        for fn, txt in d.items():
            print("=" * 30, r["rcept_no"], fn, len(txt))
            for row in kr_dart.html_to_rows(txt):
                print("  ", " | ".join(row)[:300])
    print("used", kr_dart.used())
