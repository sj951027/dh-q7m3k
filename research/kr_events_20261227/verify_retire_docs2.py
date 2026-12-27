# -*- coding: utf-8 -*-
"""verify_retire_docs2.py - follow-up docs (delisted / KONEX-at-the-time / withdrawal / what corrections change). No prices."""
import json, random, re
import verify_retire as V
PD = V.PD; kr_dart = V.kr_dart
con = V.ro()
rows, orig, corr, other_pre, sub, rcps = V.load_sets(con)
used = {p.name[4:-5] for p in V.PRAW.glob("doc_*.json")} | {p.name[4:-5] for p in V.RAW.glob("doc_*.json")}
rng = random.Random(V.SEED + 3)
plan = []
e = [r for r in orig if r[5] == "E" and r[7] < "20210101" and r[0] not in used]
plan += [("E_old", r) for r in rng.sample(e, 3)]
nx = [r for r in orig if (r[8] or "").startswith("넥") and r[0] not in used]
plan += [("konex_then", r) for r in rng.sample(nx, 3)]
plan += [("withdraw", r) for r, b in rcps if "철회" in b]
cp = [r for r in corr if r[0] not in used and not (r[8] or "").startswith("넥")]
plan += [("corr", r) for r in rng.sample(cp, 6)]
out = []
for grp, r in plan:
    try:
        files = V.doc(r[0])
    except kr_dart.BudgetError as ex:
        print("budget:", ex); break
    if not files:
        out.append({"grp": grp, "rcept_no": r[0], "corp": r[3], "rm": r[8], "cls": r[5], "no_doc": True}); print(grp, r[0], r[3], r[8], "NO_DOC"); continue
    p = PD.parse(files)
    rr = V.brief(files)
    # correction table: rows before '1. 소각할' (정정사항 표)
    head = []
    for x in rr:
        if re.sub(r"\s+", "", x[0]).startswith("1.소각할"):
            break
        head.append(" ¦ ".join(c[:160] for c in x))
    o = {"grp": grp, "rcept_no": r[0], "corp": r[3], "rm": r[8], "cls": r[5], "rcept_dt": r[7],
         "core_ok": all([bool(p.get("n_ostk") or p.get("n_estk")), bool(p.get("tot_ostk")), bool(p.get("amount")), bool(p.get("board_dt")), p["kind"] != "unknown"]),
         "n_ostk": p.get("n_ostk"), "n_estk": p.get("n_estk"), "pct": p.get("pct_ostk"), "retire_dt": p.get("retire_dt"), "board_dt": p.get("board_dt"),
         "kind": p["kind"], "source": p["source"], "corr_head": head[:14]}
    out.append(o)
    print(grp, r[0], r[3], r[8], r[5], r[7], "core_ok=%s n=%s/%s pct=%s ret=%s board=%s kind=%s src=%s" % (o["core_ok"], o["n_ostk"], o["n_estk"], o["pct"], o["retire_dt"], o["board_dt"], o["kind"], o["source"]))
    if grp in ("corr", "withdraw"):
        for h in head[:14]:
            print("      ", h[:330])
V.save("docs2", {"rows": out, "calls_used": kr_dart.used()})
# prober's own rows: redeemable_pref with ordinary-share count filled (suspect false positives) - no calls
pj = json.load(open(V.HERE / "out_probe_retire.json", encoding="utf-8"))["docs"]["rows"]
sus = [[x["rcept_no"], x["corp"], x["year"], x["n_ostk"], x["n_estk"], x["acq_mth"], (x.get("etc_full") or "")[:230]] for x in pj if x["grp"] == "orig" and x["kind"] == "redeemable_pref"]
print("prober redeemable_pref rows:", len(sus))
for s in sus:
    print("  ", s)
V.save("prober_redeem_rows", sus)
print("used", kr_dart.used())
