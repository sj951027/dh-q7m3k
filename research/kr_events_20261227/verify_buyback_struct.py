# -*- coding: utf-8 -*-
"""verify_buyback_struct.py — 'buyback_struct' 실측자의 주장을 다른 표본으로 다시 확인 (kr_events_20261227 · 2026-12-27)

수익률·주가는 안 본다(시세 DB 를 열지 않는다). 색인은 mode=ro. DART 는 kr_dart 로만(예산 70).
응답은 raw/verify_buyback_struct/ 에 저장 — 다시 돌리면 호출 0.
실행: PYTHONIOENCODING=utf-8 python -X utf8 verify_buyback_struct.py
"""
import collections
import json
import os
import random
import re
import sqlite3
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["KR_DART_TAG"] = "verify_buyback_struct"
os.environ["KR_DART_BUDGET"] = "70"
import kr_dart  # noqa: E402

RAW = HERE / "raw" / "verify_buyback_struct"
RAW.mkdir(parents=True, exist_ok=True)
OUT = HERE / "out_verify_buyback_struct.json"
DB = HERE / "kr_events_pilot.db"
BGN, END = "20150101", "20261231"
APIS = {"aq": "tsstkAqDecsn", "dp": "tsstkDpDecsn", "trust_new": "tsstkAqTrctrCnsDecsn", "trust_end": "tsstkAqTrctrCcDecsn"}
R = {}
budget_hit = [False]


def norm(nm):
    return re.sub(r"\s+", "", nm or "")


def classify(report_nm):
    nm = norm(report_nm)
    if "자기주식" not in nm:
        return None, None
    if "신탁계약체결" in nm:
        typ = "trust_new"
    elif "신탁계약해지" in nm:
        typ = "trust_end"
    elif "자기주식취득결정" in nm:
        typ = "aq"
    elif "처분결정" in nm:
        typ = "dp"
    else:
        return None, None
    m = re.match(r"\[([^\]]+)\]", nm)
    if not m:
        kind = "orig"
    elif m.group(1) == "기재정정":
        kind = "amend"
    elif m.group(1) in ("첨부정정", "첨부추가"):
        kind = "attach"
    elif m.group(1) == "연장결정":
        kind = "extend"
    else:
        kind = "other"
    return typ, kind


def to_date(s):
    if not s:
        return None
    m = re.findall(r"\d+", str(s))
    try:
        if len(m) >= 3:
            return date(int(m[0]), int(m[1]), int(m[2]))
        if len(m) == 1 and len(m[0]) == 8:
            return date(int(m[0][:4]), int(m[0][4:6]), int(m[0][6:]))
    except ValueError:
        return None
    return None


def to_num(s):
    if s is None:
        return None
    t = str(s).replace(",", "").strip()
    if t in ("", "-"):
        return None
    try:
        return float(t)
    except ValueError:
        return None


def d8(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def cached(name, fn):
    f = RAW / name
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    if budget_hit[0]:
        return None
    try:
        v = fn()
    except kr_dart.BudgetError as e:
        budget_hit[0] = True
        print("BUDGET:", e)
        return None
    f.write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
    return v


# ───────────────────────── A. 색인 다시 세기 ─────────────────────────
con = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
R["scan_done"] = {t: con.execute("select min(bgn), max(bgn), count(*) from scan_done where pblntf_ty=?", (t,)).fetchone()
                  for t in ("B", "I", "D")}
rowsB = con.execute("select rcept_no, corp_code, corp_name, stock_code, corp_cls, report_nm, rcept_dt "
                    "from filing_index where pblntf_ty='B' and report_nm like '%자기주식%'").fetchall()
R["B_minmax_dt"] = con.execute("select min(rcept_dt), max(rcept_dt), count(*) from filing_index where pblntf_ty='B'").fetchone()
# 제목 변형: '자기주식'이 든 B 제목 전부(공백 제거·머리표 분리)
pat = collections.Counter()
pref = collections.Counter()
unclassified = collections.Counter()
ev = []
for rno, cc, cn, sc, cls, nm, dt in rowsB:
    n = norm(nm)
    heads = re.findall(r"^((?:\[[^\]]+\])*)", n)[0]
    body = n[len(heads):]
    pat[body] += 1
    pref[heads] += 1
    typ, kind = classify(nm)
    if typ:
        ev.append(dict(rcept_no=rno, corp_code=cc, corp_name=cn, stock_code=sc, corp_cls=cls, report_nm=nm, rcept_dt=dt, typ=typ, kind=kind))
    else:
        unclassified[n] += 1
R["A_title_bodies"] = pat.most_common(30)
R["A_title_heads"] = pref.most_common(30)
R["A_unclassified"] = unclassified.most_common(30)
# '자기주식' 말고 다른 표기(자사주·자기 주식 띄어쓰기 등)로 빠지는 B 제목
alt = con.execute("select report_nm, count(*) from filing_index where pblntf_ty='B' and report_nm not like '%자기주식%' and "
                  "(report_nm like '%자사주%' or report_nm like '%자기 주식%' or report_nm like '%신탁계약%') group by 1 order by 2 desc limit 20").fetchall()
R["A_alt_titles_B"] = alt
# 거래소공시(I)·기타 종류에 있는 자사주 제목(범위는 scan_done 참고)
R["A_I_titles"] = con.execute("select report_nm, count(*), min(rcept_dt), max(rcept_dt) from filing_index where pblntf_ty='I' and "
                              "(report_nm like '%자기주식%' or report_nm like '%신탁계약%') group by 1 order by 2 desc limit 25").fetchall()
con.close()

yc = collections.defaultdict(collections.Counter)
tot = collections.Counter()
for e in ev:
    yc[e["rcept_dt"][:4]][(e["typ"], e["kind"])] += 1
    tot[(e["typ"], e["kind"])] += 1
R["A_totals"] = {"%s|%s" % k: v for k, v in sorted(tot.items())}
R["A_trust_new_orig_by_year"] = [yc[str(y)][("trust_new", "orig")] for y in range(2016, 2027)]
R["A_trust_new_extend_by_year"] = [yc[str(y)][("trust_new", "extend")] for y in range(2016, 2027)]
R["A_aq_orig_by_year"] = [yc[str(y)][("aq", "orig")] for y in range(2016, 2027)]
R["A_dp_orig_by_year"] = [yc[str(y)][("dp", "orig")] for y in range(2016, 2027)]
R["A_trust_end_orig_by_year"] = [yc[str(y)][("trust_end", "orig")] for y in range(2016, 2027)]
R["A_trust_new_orig_cls"] = collections.Counter(e["corp_cls"] for e in ev if e["typ"] == "trust_new" and e["kind"] == "orig")
k41 = [e for e in ev if e["typ"] == "trust_new" and e["kind"] == "orig" and "20230626" <= e["rcept_dt"] <= "20261110"]
R["A_k41_window_trust_new_orig"] = len(k41)
R["A_k41_window_trust_new_orig_YK"] = sum(1 for e in k41 if e["corp_cls"] in ("Y", "K"))
R["A_pre_k41_trust_new_orig"] = sum(1 for e in ev if e["typ"] == "trust_new" and e["kind"] == "orig" and e["rcept_dt"] < "20230626")
# 호출 수 = 그 제목이 있는 회사 수
R["A_corps_any_kind"] = {t: len({e["corp_code"] for e in ev if e["typ"] == t}) for t in APIS}
R["A_corps_orig_only"] = {t: len({e["corp_code"] for e in ev if e["typ"] == t and e["kind"] == "orig"}) for t in APIS}
R["A_corps_union"] = len({e["corp_code"] for e in ev})
# 같은 회사·같은 날·같은 종류 원공시 중복
dup = collections.Counter((e["corp_code"], e["rcept_dt"], e["typ"]) for e in ev if e["kind"] == "orig")
R["A_same_day_dup"] = {t: sum(1 for k, v in dup.items() if k[2] == t and v > 1) for t in APIS}
R["A_same_day_dup_extra_rows"] = {t: sum(v - 1 for k, v in dup.items() if k[2] == t and v > 1) for t in APIS}
# 뒤 400일 안에 정정/첨부/연장이 붙은 원공시(원문이 필요한 수 어림)
by_ct = collections.defaultdict(list)
for e in ev:
    by_ct[(e["corp_code"], e["typ"])].append(e)
sup = collections.Counter()
sup_amend_only = collections.Counter()
for (cc, t), lst in by_ct.items():
    lst.sort(key=lambda e: e["rcept_no"])
    for i, e in enumerate(lst):
        if e["kind"] != "orig":
            continue
        later = [x for x in lst[i + 1:] if x["kind"] != "orig" and (d8(x["rcept_dt"]) - d8(e["rcept_dt"])).days <= 400]
        if later:
            sup[t] += 1
        if any(x["kind"] == "amend" for x in later):
            sup_amend_only[t] += 1
R["A_superseded_400d"] = dict(sup)
R["A_superseded_400d_amend_only"] = dict(sup_amend_only)
# 연장결정이 사라진 시기: 달별(2024-07~)
ext_m = collections.Counter(e["rcept_dt"][:6] for e in ev if e["typ"] == "trust_new" and e["kind"] == "extend" and e["rcept_dt"] >= "20240101")
R["A_extend_by_month_2024on"] = sorted(ext_m.items())
orig_m = collections.Counter(e["rcept_dt"][:6] for e in ev if e["typ"] == "trust_new" and e["kind"] == "orig" and e["rcept_dt"] >= "20240101")
R["A_trust_new_orig_by_month_2024on"] = sorted(orig_m.items())
# 2025 이후 '원공시' 제목인데 같은 회사에 400~800일 전 신탁 체결이 있는(=연장이 새 제목으로 넘어왔을 수 있는) 비율 — 색인만
def has_prior(e, lo=300, hi=800):
    for x in by_ct[(e["corp_code"], "trust_new")]:
        dd = (d8(e["rcept_dt"]) - d8(x["rcept_dt"])).days
        if lo <= dd <= hi and x["kind"] in ("orig", "extend"):
            return True
    return False
for y in ("2019", "2022", "2024", "2025", "2026"):
    lst = [e for e in ev if e["typ"] == "trust_new" and e["kind"] == "orig" and e["rcept_dt"][:4] == y]
    R["A_orig_with_prior_contract_300_800d_%s" % y] = [sum(1 for e in lst if has_prior(e)), len(lst)]

# ───────────────────────── B. 새 회사로 구조화 API ─────────────────────────
prev = json.loads((HERE / "out_probe_buyback_struct.json").read_text(encoding="utf-8"))
prev_cc = set(re.findall(r"\b\d{8}\b", json.dumps(prev.get("B_companies"))))
R["B_prev_companies_n"] = len(prev_cc)
rng = random.Random(20261227)


def cands(typ, years, cls_ok):
    s = sorted({e["corp_code"] for e in ev if e["typ"] == typ and e["kind"] == "orig" and e["rcept_dt"][:4] in years
                and e["corp_cls"] in cls_ok and e["corp_code"] not in prev_cc})
    return s


picks = []     # (typ, corp_code)
tn_live = rng.sample(cands("trust_new", ("2016", "2017"), ("Y", "K")), 8)
tn_dead = rng.sample(cands("trust_new", ("2016", "2017"), ("E",)), 4)
picks += [("trust_new", c) for c in tn_live + tn_dead]
picks += [("trust_end", c) for c in rng.sample(cands("trust_end", ("2016", "2017"), ("Y", "K", "E")), 4)]
aq_c = rng.sample(cands("aq", ("2016", "2017"), ("Y", "K")), 4) + rng.sample(cands("aq", ("2016", "2017"), ("E",)), 1)
picks += [("aq", c) for c in aq_c]
picks += [("dp", c) for c in rng.sample(cands("dp", ("2016", "2017"), ("Y", "K", "E")), 4)]
name_of = {e["corp_code"]: (e["corp_name"], e["corp_cls"]) for e in ev}
R["B_picks"] = [(t, c, name_of[c][0], name_of[c][1]) for t, c in picks]

idx_by_rno = {e["rcept_no"]: e for e in ev}
api_rows = collections.defaultdict(list)      # typ -> rows(with corp)
B_calls = []
for typ, cc in picks:
    js = cached("%s_%s.json" % (APIS[typ], cc), lambda: kr_dart.api(APIS[typ], corp_code=cc, bgn_de=BGN, end_de=END))
    if js is None:
        break
    lst = js.get("list") or []
    yrs = collections.Counter(str(r.get("rcept_no", ""))[:4] for r in lst)
    B_calls.append(dict(typ=typ, corp=cc, name=name_of[cc][0], cls=name_of[cc][1], status=js.get("status"), rows=len(lst),
                        years=dict(sorted(yrs.items()))))
    for r in lst:
        r["_cc"] = cc
        api_rows[typ].append(r)
R["B_calls"] = B_calls

# 회사 없이 부르기 — 다른 API(처분)로
js = cached("nocorp_tsstkDpDecsn.json", lambda: kr_dart.api("tsstkDpDecsn", bgn_de="20170101", end_de="20170331"))
R["G_no_corp"] = None if js is None else {"status": js.get("status"), "message": js.get("message")}

# 2016~2017 이 오는가 + 사슬(원공시가 API 에 있나)
FIELDS = {
    "trust_new": ["ctr_prc", "ctr_pd_bgd", "ctr_pd_edd", "ctr_pp", "ctr_cns_int", "ctr_cns_prd", "bddd"],
    "aq": ["aqpln_stk_ostk", "aqpln_prc_ostk", "aqexpd_bgd", "aqexpd_edd", "aq_pp", "aq_mth", "aq_dd"],
    "dp": ["dppln_prc_ostk", "dppln_prc_estk", "dpprpd_bgd", "dpprpd_edd", "dp_pp", "dp_dd"],
    "trust_end": ["ctr_prc_bfcc", "ctr_pd_bfcc_bgd", "ctr_pd_bfcc_edd", "cc_pp", "cc_prd", "bddd"],
}
NUMF = {"ctr_prc", "aqpln_stk_ostk", "aqpln_prc_ostk", "dppln_prc_ostk", "dppln_prc_estk", "ctr_prc_bfcc"}
DATEF = {"ctr_pd_bgd", "ctr_pd_edd", "ctr_cns_prd", "bddd", "aqexpd_bgd", "aqexpd_edd", "aq_dd", "dpprpd_bgd", "dpprpd_edd", "dp_dd",
         "ctr_pd_bfcc_bgd", "ctr_pd_bfcc_edd", "cc_prd"}
C = {}
for typ in APIS:
    ccs = [c for t, c in picks if t == typ]
    rows = api_rows[typ]
    api_rno = {str(r.get("rcept_no")) for r in rows}
    idx = [e for e in ev if e["typ"] == typ and e["corp_code"] in ccs]
    origs = [e for e in idx if e["kind"] == "orig"]
    present = [e for e in origs if e["rcept_no"] in api_rno]
    missing = [e for e in origs if e["rcept_no"] not in api_rno]
    unexplained = []
    for e in missing:
        later = [x for x in idx if x["corp_code"] == e["corp_code"] and x["kind"] != "orig" and x["rcept_no"] > e["rcept_no"]]
        if not later:
            unexplained.append((e["corp_name"], e["rcept_no"], e["report_nm"]))
    o1617 = [e for e in origs if e["rcept_dt"][:4] in ("2016", "2017")]
    kinds_in_api = collections.Counter(idx_by_rno[r]["kind"] if r in idx_by_rno else "not_in_index" for r in api_rno)
    not_in_idx = sorted(r for r in api_rno if r not in idx_by_rno)
    fill = {}
    parse = {}
    for f in FIELDS[typ]:
        vals = [r.get(f) for r in rows]
        fill[f] = sum(1 for v in vals if v not in (None, "", "-"))
        if f in NUMF:
            parse[f] = sum(1 for v in vals if to_num(v) is not None)
        elif f in DATEF:
            parse[f] = sum(1 for v in vals if to_date(v) is not None)
    # 결의일 vs 접수일 — 원공시 행만
    dkey = {"trust_new": "bddd", "trust_end": "bddd", "aq": "aq_dd", "dp": "dp_dd"}[typ]
    lag = collections.Counter()
    lag_detail = []
    for r in rows:
        rn = str(r.get("rcept_no"))
        if rn in idx_by_rno and idx_by_rno[rn]["kind"] == "orig":
            dd = to_date(r.get(dkey))
            if dd is None:
                lag["no_date"] += 1
                continue
            g = (d8(rn[:8]) - dd).days
            lag["same" if g == 0 else ("rcept_later_1_3" if 1 <= g <= 3 else ("rcept_later_4+" if g > 3 else "rcept_earlier"))] += 1
            if g != 0:
                lag_detail.append((idx_by_rno[rn]["corp_name"], rn, r.get(dkey), g))
    C[typ] = dict(api_rows=len(rows), index_orig=len(origs), orig_in_api=len(present), orig_missing=len(missing),
                  missing_unexplained=unexplained, orig_2016_2017=len(o1617),
                  orig_2016_2017_in_api=sum(1 for e in o1617 if e["rcept_no"] in api_rno),
                  api_rows_2015=sum(1 for r in api_rno if r[:4] == "2015"),
                  api_rows_2016_2017=sum(1 for r in api_rno if r[:4] in ("2016", "2017")),
                  api_kind=dict(kinds_in_api), api_not_in_index=not_in_idx[:12], fill=fill, parse=parse,
                  lag=dict(lag), lag_detail=lag_detail[:10])
R["C_by_type"] = C

# ───────────────────────── H. 원문 대조 ─────────────────────────
def doc_rows(rno):
    files = cached("doc_%s.json" % rno, lambda: kr_dart.document(rno))
    if not files:
        return None
    rows = []
    for n, t in files.items():
        rows += kr_dart.html_to_rows(t)
    return rows


LABEL = {"trust_new": r"계약\s*금액", "aq": r"취득\s*예정\s*금액", "dp": r"처분\s*예정\s*금액", "trust_end": r"계약\s*금액"}


def doc_amount(rows, typ):
    """라벨이 든 행(과 다음 두 행)에서 쉼표 숫자 — [(행 글자, [숫자…])]"""
    hits = []
    for i, cells in enumerate(rows):
        line = " | ".join(cells)
        if re.search(LABEL[typ], line):
            seg = " | ".join(" | ".join(c) for c in rows[i:i + 3])
            nums = [int(x.replace(",", "")) for x in re.findall(r"\d{1,3}(?:,\d{3})+", seg)]
            hits.append((seg[:260], nums))
    return hits


def doc_dates(rows, pat_):
    for cells in rows:
        line = " | ".join(cells)
        if re.search(pat_, line):
            return line[:200]
    return None


H = []
AMT = {"trust_new": "ctr_prc", "aq": "aqpln_prc_ostk", "dp": "dppln_prc_ostk", "trust_end": "ctr_prc_bfcc"}
# (가) 정정 안 붙은 원공시(API 접수번호 = 색인 원공시) — API 값 = 원문 값인가(파서·API 충실도). 종류별 표본
plan = []
for typ, n in (("trust_new", 9), ("aq", 4), ("dp", 3), ("trust_end", 2)):
    cl = sorted((r for r in api_rows[typ] if str(r.get("rcept_no")) in idx_by_rno and idx_by_rno[str(r.get("rcept_no"))]["kind"] == "orig"
                 and str(r.get("rcept_no"))[:4] in ("2016", "2017", "2018", "2019")), key=lambda r: str(r.get("rcept_no")))
    rng2 = random.Random(7 + len(cl))
    for r in rng2.sample(cl, min(n, len(cl))):
        plan.append(("clean", typ, str(r.get("rcept_no")), r))
# (나) 기재정정이 붙어 API 에서 사라진 원공시의 원본 — 원본 값 vs API(정정본) 값
for typ, n in (("trust_new", 8), ("aq", 4), ("dp", 3)):
    ccs = [c for t, c in picks if t == typ]
    got = 0
    for cc in ccs:
        lst = sorted((e for e in ev if e["typ"] == typ and e["corp_code"] == cc), key=lambda e: e["rcept_no"])
        api_by = {str(r.get("rcept_no")): r for r in api_rows[typ] if r["_cc"] == cc}
        for i, e in enumerate(lst):
            if got >= n:
                break
            if e["kind"] == "orig" and e["rcept_no"] not in api_by and i + 1 < len(lst) and lst[i + 1]["kind"] == "amend" \
                    and lst[i + 1]["rcept_no"] in api_by and (d8(lst[i + 1]["rcept_dt"]) - d8(e["rcept_dt"])).days <= 200:
                plan.append(("amended", typ, e["rcept_no"], api_by[lst[i + 1]["rcept_no"]]))
                got += 1
R["H_plan_n"] = collections.Counter("%s|%s" % (p[0], p[1]) for p in plan)
for grp, typ, rno, arow in plan:
    rows = doc_rows(rno)
    if rows is None:
        H.append(dict(grp=grp, typ=typ, rcept_no=rno, got=False))
        continue
    hits = doc_amount(rows, typ)
    api_amt = to_num(arow.get(AMT[typ]))
    if typ == "dp" and api_amt is None:
        api_amt = to_num(arow.get("dppln_prc_estk"))
    nums = [x for h in hits for x in h[1]]
    H.append(dict(grp=grp, typ=typ, rcept_no=rno, corp=idx_by_rno[rno]["corp_name"], got=True, n_rows=len(rows),
                  api_rcept_no=str(arow.get("rcept_no")), api_amt=api_amt, doc_first=(nums[0] if nums else None),
                  api_in_doc=(api_amt is not None and int(api_amt) in nums), first_equal=(bool(nums) and api_amt is not None and nums[0] == int(api_amt)),
                  doc_line=(hits[0][0] if hits else None),
                  doc_date_line=doc_dates(rows, r"이사회\s*결의일|결정일"),
                  api_dates={k: arow.get(k) for k in FIELDS[typ] if k in DATEF}))
R["H"] = H
sm = collections.defaultdict(collections.Counter)
for h in H:
    k = "%s|%s" % (h["grp"], h["typ"])
    if not h["got"]:
        sm[k]["doc_fail"] += 1
    elif h["doc_first"] is None:
        sm[k]["label_not_found"] += 1
    elif h["first_equal"]:
        sm[k]["equal"] += 1
    elif h["api_in_doc"]:
        sm[k]["api_value_elsewhere_in_doc"] += 1
    else:
        sm[k]["differ"] += 1
R["H_summary"] = {k: dict(v) for k, v in sm.items()}
R["budget_hit"] = budget_hit[0]
R["calls_used_tag"] = kr_dart.used()
OUT.write_text(json.dumps(R, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

# 화면
for k in ("scan_done", "B_minmax_dt", "A_title_heads", "A_title_bodies", "A_unclassified", "A_alt_titles_B", "A_I_titles", "A_totals",
          "A_trust_new_orig_by_year", "A_trust_new_extend_by_year", "A_aq_orig_by_year", "A_dp_orig_by_year", "A_trust_end_orig_by_year",
          "A_trust_new_orig_cls", "A_k41_window_trust_new_orig", "A_k41_window_trust_new_orig_YK", "A_pre_k41_trust_new_orig",
          "A_corps_any_kind", "A_corps_orig_only", "A_corps_union", "A_same_day_dup", "A_same_day_dup_extra_rows",
          "A_superseded_400d", "A_superseded_400d_amend_only", "A_extend_by_month_2024on", "A_trust_new_orig_by_month_2024on",
          "A_orig_with_prior_contract_300_800d_2019", "A_orig_with_prior_contract_300_800d_2022", "A_orig_with_prior_contract_300_800d_2024",
          "A_orig_with_prior_contract_300_800d_2025", "A_orig_with_prior_contract_300_800d_2026",
          "B_prev_companies_n", "B_picks", "G_no_corp", "H_plan_n", "H_summary", "budget_hit", "calls_used_tag"):
    print("==", k, "\n  ", json.dumps(R[k], ensure_ascii=False, default=str))
print("== B_calls")
for c in B_calls:
    print("  ", json.dumps(c, ensure_ascii=False))
print("== C_by_type")
for t, v in C.items():
    print("  ", t, json.dumps(v, ensure_ascii=False, default=str))
print("== H")
for h in H:
    print("  ", json.dumps(h, ensure_ascii=False, default=str))
