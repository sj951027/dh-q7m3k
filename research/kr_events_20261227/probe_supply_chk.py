# -*- coding: utf-8 -*-
"""out_probe_supply.json 의 이상한 표본을 눈으로 본다(호출 없음)."""
import json, sqlite3, re
from pathlib import Path
from collections import Counter
import probe_supply as ps
r = json.load(open(ps.OUT, encoding="utf-8"))
S = r["samples"]
print("--- orig core fail / 이름·계약일 없음")
for s in S:
    if s.get("grp") == "orig" and (not ps.core_ok(s) or s["contract_name"] is None or s["contract_date"] is None):
        print(s["rcept_no"], s["cls"], s["nm"], s["amount"], s["recent_sales"], s["pct"], s["contract_name"], s["contract_date"])
        d = json.loads((ps.RAW / (s["rcept_no"] + ".json")).read_text(encoding="utf-8"))
        for row in ps.kr_dart.html_to_rows(max(d.values(), key=len))[:14]:
            print("     ", " | ".join(row)[:160])
print("--- withheld")
for s in S:
    if s.get("grp") == "orig" and s["withheld"]:
        print(s["rcept_no"], s["dt"], s["cls"], "| cp:", s["counterparty"], "| amt:", s["amount"], "| pct:", s["pct"],
              "| 사유:", (s["withhold_reason"] or "")[:40], "| 기한:", s["withhold_until"], "| end:", s["end"])
print("--- orig 중 상대가 '-' 인데 withheld 아님")
for s in S:
    if s.get("grp") == "orig" and not s["withheld"] and (s["counterparty"] or "-").strip() in ("-", ""):
        print(s["rcept_no"], s["counterparty"])
print("--- cancel")
for s in S:
    if s.get("grp") == "cancel":
        print(s["rcept_no"], s["dt"], s["cancel_amount"], s["cancel_reason"], s["cancel_date"], s["related"][:3])
d = json.loads((ps.RAW / ([s for s in S if s.get("grp") == "cancel"][0]["rcept_no"] + ".json")).read_text(encoding="utf-8"))
for row in ps.kr_dart.html_to_rows(max(d.values(), key=len)):
    print("     ", " | ".join(row)[:200])
print("--- corr link 0 / 2+")
con = sqlite3.connect("file:%s?mode=ro" % ps.DB.as_posix(), uri=True)
for s in S:
    if s.get("grp") == "corr" and s.get("link_cands") != 1:
        cc = con.execute("select corp_code from filing_index where rcept_no=?", (s["rcept_no"],)).fetchone()[0]
        od = s["corr_orig_date"].replace("-", "")
        allx = con.execute("select rcept_no, report_nm from filing_index where corp_code=? and rcept_dt=?", (cc, od)).fetchall()
        print(s["rcept_no"], "orig_date", od, "cands", s.get("link_cands"), "계약일", s["contract_date"],
              "| 그날 그 회사 전체 공시:", [(a, b.strip()[:30]) for a, b in allx][:4])
print("--- other 제목")
c = Counter()
for (nm,) in con.execute("select report_nm from filing_index where pblntf_ty='I' and report_nm like '%공급계약%'"):
    k = ps.classify_title(nm)
    if k and k[0] == "other":
        c[re.sub(r"\s+", "", nm)] += 1
print(c.most_common(8))
# 정정 사슬 길이: 표본 정정의 관련공시 날짜 수
print("related len (corr):", sorted(len(s["related"]) for s in S if s.get("grp") == "corr"))
# 원공시 표본: 나중에 정정됨(rm 정) 비율
o = [s for s in S if s.get("grp") == "orig"]
print("orig rm정:", sum(1 for s in o if "정" in (s["rm"] or "")), "/", len(o))
# 자율공시 표본의 pct
print("volunt pct:", sorted(s["pct"] for s in o if "자율공시" in s["nm"] and s["pct"] is not None))
print("Y 대규모 해당 pct:", sorted(s["pct"] for s in o if s["large_corp"] == "해당" and s["pct"] is not None))
print("Y 미해당 pct:", sorted(s["pct"] for s in o if s["large_corp"] == "미해당" and s["pct"] is not None))
print("K pct:", sorted(s["pct"] for s in o if s["cls"] == "K" and s["pct"] is not None))
print("sales basis none:", [(s["rcept_no"]) for s in o if s["sales_basis_year"] is None])
print("Q1 lag:", [(s["dt"], s["sales_basis_year"]) for s in o if s["dt"][4:6] in ("01", "02", "03")])
print("db size", ps.DB.stat().st_size, "raw bytes", sum(p.stat().st_size for p in ps.RAW.glob("*.json")), len(list(ps.RAW.glob("*.json"))))
