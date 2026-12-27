# -*- coding: utf-8 -*-
"""verify_buyback_struct2.py — 연장결정·정정에 먹힌 신탁 체결 원공시의 '원본 원문' 값 vs API(마지막 판) 값 (호출 ≤ 16)
+ 색인만으로: 사슬에 먹히는 원공시 비율(400일 규칙 vs 기간 제한 없음), 표본 12곳에서 400일 규칙이 실제 누락을 다 잡는지.
수익률·주가 안 봄. 실행: PYTHONIOENCODING=utf-8 python -X utf8 verify_buyback_struct2.py
"""
import collections
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["KR_DART_TAG"] = "verify_buyback_struct"
os.environ["KR_DART_BUDGET"] = "70"
import kr_dart  # noqa: E402
import verify_buyback_struct as V  # noqa: E402  (앞 스크립트 — 응답이 저장돼 있어 호출 0)

RAW = V.RAW
ev = V.ev
R = {}
picks = [c for t, c in V.picks if t == "trust_new"]
api_by_cc = collections.defaultdict(list)
for r in V.api_rows["trust_new"]:
    api_by_cc[r["_cc"]].append(r)

# 1) 표본 12곳: 실제 누락(API 에 없는 원공시) vs 400일 규칙이 잡는 것
miss, caught400, rows_detail = 0, 0, []
plan = []
for cc in picks:
    lst = sorted((e for e in ev if e["typ"] == "trust_new" and e["corp_code"] == cc), key=lambda e: e["rcept_no"])
    api = sorted(api_by_cc[cc], key=lambda r: str(r["rcept_no"]))
    api_rno = {str(r["rcept_no"]) for r in api}
    for i, e in enumerate(lst):
        if e["kind"] != "orig" or e["rcept_no"] in api_rno:
            continue
        miss += 1
        later = [x for x in lst[i + 1:] if x["kind"] != "orig"]
        in400 = [x for x in later if (V.d8(x["rcept_dt"]) - V.d8(e["rcept_dt"])).days <= 400]
        caught400 += 1 if in400 else 0
        # 이 원공시를 대신하는 API 행 = 다음 원공시 전까지의 정정/연장 중 API 에 있는 것(가장 늦은 것)
        nxt_orig = next((x["rcept_no"] for x in lst[i + 1:] if x["kind"] == "orig"), "99999999999999")
        chain = [x for x in later if x["rcept_no"] < nxt_orig]
        sup = [x for x in chain if x["rcept_no"] in api_rno]
        rows_detail.append((e["corp_name"], e["rcept_no"], [(x["kind"], x["rcept_no"]) for x in chain], [x["rcept_no"] for x in sup]))
        if sup:
            arow = next(r for r in api if str(r["rcept_no"]) == sup[-1]["rcept_no"])
            plan.append((e, sup[-1], arow, len(chain)))
R["sample_missing"] = miss
R["sample_missing_caught_by_400d_rule"] = caught400
R["sample_chains"] = rows_detail

# 2) 색인 전체: 사슬에 먹히는 원공시(다음 원공시 전에 정정/첨부/연장이 하나라도 있는 것) — 기간 제한 없음
by = collections.defaultdict(list)
for e in ev:
    by[(e["corp_code"], e["typ"])].append(e)
sw = collections.Counter()
sw_by_kind = collections.Counter()
yr = collections.defaultdict(lambda: [0, 0])
gap_last = []
for (cc, t), lst in by.items():
    lst.sort(key=lambda e: e["rcept_no"])
    for i, e in enumerate(lst):
        if e["kind"] != "orig":
            continue
        chain = []
        for x in lst[i + 1:]:
            if x["kind"] == "orig":
                break
            chain.append(x)
        if t == "trust_new":
            yr[e["rcept_dt"][:4]][1] += 1
        if chain:
            sw[t] += 1
            sw_by_kind[(t, "+".join(sorted({x["kind"] for x in chain})))] += 1
            if t == "trust_new":
                yr[e["rcept_dt"][:4]][0] += 1
                gap_last.append((V.d8(chain[-1]["rcept_dt"]) - V.d8(e["rcept_dt"])).days)
R["index_swallowed_until_next_orig"] = dict(sw)
R["index_swallowed_by_kind"] = {"%s|%s" % k: v for k, v in sorted(sw_by_kind.items())}
R["trust_new_swallowed_by_year"] = {y: v for y, v in sorted(yr.items())}
gap_last.sort()
R["trust_new_days_orig_to_last_chain_filing"] = dict(n=len(gap_last), median=gap_last[len(gap_last) // 2] if gap_last else None,
                                                    p90=gap_last[int(len(gap_last) * 0.9)] if gap_last else None, max=gap_last[-1] if gap_last else None,
                                                    over_365=sum(1 for g in gap_last if g > 365), over_730=sum(1 for g in gap_last if g > 730))

# 3) 원본 원문 vs API 마지막 판 — 신탁 체결(최대 16건)
H = []
for e, s, arow, nchain in plan[:16]:
    f = RAW / ("doc_%s.json" % e["rcept_no"])
    if f.exists():
        files = json.loads(f.read_text(encoding="utf-8"))
    else:
        try:
            files = kr_dart.document(e["rcept_no"])
        except kr_dart.BudgetError as x:
            print("BUDGET", x)
            break
        f.write_text(json.dumps(files, ensure_ascii=False), encoding="utf-8")
    if not files:
        H.append(dict(rcept_no=e["rcept_no"], got=False))
        continue
    rows = []
    for n, t in files.items():
        rows += kr_dart.html_to_rows(t)
    hits = V.doc_amount(rows, "trust_new")
    nums = [x for h in hits for x in h[1]]
    line = hits[0][0] if hits else ""
    dts = re.findall(r"\d{4}\s*[년.\-]\s*\d{1,2}\s*[월.\-]\s*\d{1,2}", line)
    d_bg = V.to_date(dts[0]) if len(dts) > 0 else None
    d_ed = V.to_date(dts[1]) if len(dts) > 1 else None
    api_amt = V.to_num(arow.get("ctr_prc"))
    H.append(dict(corp=e["corp_name"], orig=e["rcept_no"], api_row=s["rcept_no"], api_row_kind=s["kind"], chain_len=nchain, got=True,
                  doc_amt=(nums[0] if nums else None), api_amt=api_amt, amt_equal=(bool(nums) and api_amt is not None and nums[0] == int(api_amt)),
                  doc_start=str(d_bg), api_start=str(V.to_date(arow.get("ctr_pd_bgd"))), start_equal=(d_bg == V.to_date(arow.get("ctr_pd_bgd"))),
                  doc_end=str(d_ed), api_end=str(V.to_date(arow.get("ctr_pd_edd"))), end_equal=(d_ed == V.to_date(arow.get("ctr_pd_edd"))),
                  api_bddd=arow.get("bddd"), days_orig_to_api_row=(V.d8(s["rcept_dt"]) - V.d8(e["rcept_dt"])).days,
                  doc_line=line[:200]))
R["H2"] = H
c = collections.Counter()
for h in H:
    if not h["got"]:
        c["doc_fail"] += 1
        continue
    c["n"] += 1
    c["amt_equal"] += int(h["amt_equal"])
    c["start_equal"] += int(h["start_equal"])
    c["end_equal"] += int(h["end_equal"])
    c["kind_" + h["api_row_kind"]] += 1
R["H2_summary"] = dict(c)
R["calls_used_tag"] = kr_dart.used()
(HERE / "out_verify_buyback_struct2.json").write_text(json.dumps(R, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print("\n\n######## verify2")
for k, v in R.items():
    if k in ("H2", "sample_chains"):
        print("==", k)
        for x in v:
            print("  ", json.dumps(x, ensure_ascii=False, default=str))
    else:
        print("==", k, json.dumps(v, ensure_ascii=False, default=str))
