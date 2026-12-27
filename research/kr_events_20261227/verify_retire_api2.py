# -*- coding: utf-8 -*-
"""verify_retire_api2.py - no DART calls. For cached tsstkAqDecsn answers (verifier's + prober's), mark which index titles the API returned."""
import json, glob, re
import verify_retire as V
con = V.ro()
tot = {"orig_missing": 0, "orig_missing_explained_by_later_corr_in_api": 0, "orig_missing_unexplained": 0, "corr_missing": 0}
head = json.load(open(V.HERE / "out_verify_retire.json", encoding="utf-8"))["api"]
print(json.dumps(head["list_201703_I"], ensure_ascii=False))
print(json.dumps(head["tsstk_total"], ensure_ascii=False))
for fn in sorted(glob.glob(str(V.RAW / "tsstkAqDecsn_*_20160101_20261227.json")) + glob.glob(str(V.PRAW / "tsstkAqDecsn_*_20160101_20261227.json"))):
    js = json.load(open(fn, encoding="utf-8"))
    rows = js.get("list") or []
    if not rows:
        continue
    cc = rows[0]["corp_code"]
    api_rc = {r["rcept_no"]: r for r in rows}
    idx = con.execute("SELECT rcept_no, report_nm, rcept_dt FROM filing_index WHERE corp_code=? AND pblntf_ty='B' AND replace(report_nm,' ','') LIKE '%자기주식취득결정%' ORDER BY rcept_no", (cc,)).fetchall()
    who = "V" if "verify_retire" in fn.replace("\\", "/") else "P"
    print("==", who, rows[0].get("corp_name"), cc, "api", len(rows), "idx", len(idx))
    for i, (rc, t, d) in enumerate(idx):
        is_corr = t.strip().startswith("[")
        inapi = rc in api_rc
        if not inapi:
            if is_corr:
                tot["corr_missing"] += 1
            else:
                tot["orig_missing"] += 1
                # next filing(s) within 120d that is a correction and IS in API?
                nxt = [x for x in idx[i + 1:] if x[1].strip().startswith("[") and x[0] in api_rc and (V.D(x[2]) - V.D(d)).days <= 200]
                if nxt:
                    tot["orig_missing_explained_by_later_corr_in_api"] += 1
                else:
                    tot["orig_missing_unexplained"] += 1
        if (not inapi) or is_corr:
            print("   %s %s %-44s %s" % (rc, d, t.strip()[:44], "API" if inapi else "--"))
print(json.dumps(tot, ensure_ascii=False))
