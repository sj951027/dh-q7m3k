# -*- coding: utf-8 -*-
"""verify_retire_idx2.py - index-only follow-up (no DART calls, no price data)."""
import json, re, sqlite3
from pathlib import Path
import verify_retire as V
con = V.ro()
rows, orig, corr, other_pre, sub, rcps = V.load_sets(con)
res = {}
res["odd_suffix"] = [[r[0], r[3], r[7], r[6].strip(), r[8]] for r, b in rcps if "상환전환우선주" not in b]
corr_by = {}
for r in corr:
    corr_by.setdefault(r[2], []).append(r[7])
later = lambda r: any(x >= r[7] for x in corr_by.get(r[2], []))
rm_j = [r for r in orig if "\uc815" in (r[8] or "")]
res["rm_jeong"] = len(rm_j); res["rm_jeong_later_corr"] = sum(1 for r in rm_j if later(r))
mk = {}
for r in orig:
    k = (r[8] or "").replace("\uc815", "").strip() + ">" + r[5]
    mk[k] = mk.get(k, 0) + 1
res["rm_market_then_vs_cls_now"] = mk
# same-day any B title by same corp (all of K41's 8 kinds incl. rights/CB/bonus)
bm = {}
for cc, dt, t in con.execute("SELECT corp_code, rcept_dt, report_nm FROM filing_index WHERE pblntf_ty='B'"):
    pre, b = V.split_title(t)
    bm.setdefault((cc, dt), []).append((bool(pre), b))
KW = ["자기주식취득결정", "신탁계약체결", "신탁계약해지", "자기주식처분", "유상증자", "무상증자", "전환사채", "신주인수권부사채", "교환사채", "감자결정"]
win = [r for r in orig if "20230601" <= r[7] <= "20261130"]
anyk = 0; anyB = 0; kinds = {}
for r in win:
    hit = set()
    bs = [b for p, b in bm.get((r[2], r[7]), []) if not p]
    if bs: anyB += 1
    for b in bs:
        for k in KW:
            if k in b: hit.add(k)
    if hit: anyk += 1
    for k in hit: kinds[k] = kinds.get(k, 0) + 1
res["win_n"] = len(win); res["win_any_k41_8kinds_orig_B"] = anyk; res["win_any_B_orig"] = anyB; res["win_kinds"] = kinds
# 2016-2017 per-market, and docs existence unknown here
res["y2016_17_cls"] = {}
for r in orig:
    if r[7][:4] in ("2016", "2017"):
        k = r[7][:4] + r[5] + "/" + (r[8] or "")
        res["y2016_17_cls"][k] = res["y2016_17_cls"].get(k, 0) + 1
(V.HERE / "out_verify_retire_idx2.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(res, ensure_ascii=False, indent=1))
