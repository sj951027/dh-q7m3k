# -*- coding: utf-8 -*-
"""verify_valueup2.py — 밸류업 검증 보충 (tag verify_valueup · 남은 예산 안에서)
  1) [첨부추가]·[첨부정정] 행이 무엇으로 세어졌나 · 같은 회사의 앞선 원공시가 있나 · 원문이 오나
  2) 2026-03-27 I001 나머지 쪽(7~9) — 색인 131건과 맞는지
  3) 같은 회사·같은 날(±) 다른 공시(자사주·소각·배당·실적)와 겹침 — 색인만(시세 없음)
  4) 서식에 고배당 칸이 처음 붙은 때 — 받아 둔 원문(실측자 67 + 내 것)으로만
"""
import collections, json, os, re, sqlite3, sys
from datetime import date
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import probe_valueup as pv
os.environ["KR_DART_TAG"] = "verify_valueup"; os.environ["KR_DART_BUDGET"] = "70"
import kr_dart
RAW = os.path.join(HERE, "raw", "verify_valueup"); PRAW = os.path.join(HERE, "raw", "probe_valueup")
DB = os.path.join(HERE, "kr_events_pilot.db").replace("\\", "/")
con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
P = print
out = {}
def nos(s): return re.sub(r"\s+", "", s or "")
def dn(s): return date(int(s[:4]), int(s[4:6]), int(s[6:])).toordinal()

cols = ["rcept_no", "ty", "corp_code", "corp_name", "stock_code", "corp_cls", "report_nm", "rcept_dt", "rm"]
vu = [dict(zip(cols, r)) for r in con.execute(
    "SELECT rcept_no, pblntf_ty, corp_code, corp_name, stock_code, corp_cls, report_nm, rcept_dt, rm FROM filing_index "
    "WHERE replace(report_nm,' ','') LIKE '%기업가치제고계획%' ORDER BY rcept_dt, rcept_no")]
for e in vu:
    e["amend"], e["kind"], e["t"] = pv.kind(e["report_nm"])       # 실측자 규칙 그대로
    m = re.match(r"^(\[[^\]]*\])+", nos(e["report_nm"]))
    e["pre"] = m.group(0) if m else ""
by_corp = collections.defaultdict(list)
for e in vu:
    by_corp[e["corp_code"]].append(e)

# 1) 첨부추가·첨부정정
res = []
for e in vu:
    if e["pre"] in ("[첨부추가]", "[첨부정정]"):
        prior = [x for x in by_corp[e["corp_code"]] if x["rcept_no"] < e["rcept_no"] and x["kind"] == e["kind"] and not x["pre"]]
        last = prior[-1] if prior else None
        res.append({"pre": e["pre"], "dt": e["rcept_dt"], "corp": e["corp_name"], "kind_by_prober": e["kind"], "amend_by_prober": e["amend"],
                    "rcept_no": e["rcept_no"], "prior_same_kind": last["rcept_dt"] if last else None,
                    "gap_days": dn(e["rcept_dt"]) - dn(last["rcept_dt"]) if last else None})
out["attach_rows"] = res
P("1) [첨부추가]/[첨부정정] 행"); [P("   ", r) for r in res]
add_main = [r for r in res if r["pre"] == "[첨부추가]" and r["kind_by_prober"] == "본공시"]
out["attach_add_counted_as_main"] = len(add_main)
out["attach_add_counted_as_main_with_prior"] = sum(1 for r in add_main if r["prior_same_kind"])
P("   [첨부추가] 중 실측자가 '본공시(정정 아님)'로 센 것", len(add_main), "· 앞선 같은 종류 원공시가 있는 것", out["attach_add_counted_as_main_with_prior"])
# 실측자 방식 재현: 본공시(정정 아님) 수·두 번째 이후 · 그리고 [첨부추가]를 뺐을 때
main_p = [e for e in vu if e["kind"] == "본공시" and not e["amend"]]
main_c = [e for e in main_p if not e["pre"] and nos(e["report_nm"]).startswith("기업가치제고계획(자율공시)")]
def rep(L):
    per = collections.defaultdict(set)
    for e in L:
        per[e["corp_code"]].add(e["rcept_no"])
    gaps = []
    for c in per:
        ds = sorted(x["rcept_dt"] for x in L if x["corp_code"] == c)
        gaps += [dn(b) - dn(a) for a, b in zip(ds, ds[1:])]
    return {"n": len(L), "firms": len(per), "repeat": len(L) - len(per), "gap_under_90": sum(1 for g in gaps if g < 90),
            "gap_under_8": sum(1 for g in gaps if g < 8), "gap_0": sum(1 for g in gaps if g == 0)}
out["repeat_prober_way"] = rep(main_p); out["repeat_clean"] = rep(main_c)
P("   실측자 방식 본공시", out["repeat_prober_way"]); P("   머리말 붙은 것·머리 다른 것 뺀 본공시", out["repeat_clean"])
# '평가' 낱말 때문에 이행으로 간 것(회사 이름 등)
mis = [(e["rcept_dt"], e["corp_name"], nos(e["report_nm"])) for e in vu if e["kind"] == "이행" and not re.search("이행|현황", e["t"])]
out["ihaeng_by_pyeongga_only"] = mis; P("   '평가' 낱말만으로 이행이 된 제목", mis)
mix = [(e["rcept_dt"], e["corp_name"], nos(e["report_nm"])) for e in vu if e["kind"] == "이행" and re.search(r"및.*계획|계획및", e["t"].replace("기업가치제고계획(자율공시)", "", 1))]
out["ihaeng_with_new_plan"] = mix; P("   이행 제목 안에 새 계획이 같이 든 것", len(mix), mix)

# 2) 20260327 I001 7~9쪽 + 첨부추가/첨부정정 원문
try:
    idx = {e["rcept_no"] for e in vu if e["rcept_dt"] == "20260327"}
    got = set(); tot_pages = 9
    cache = os.path.join(HERE, "raw", "verify_valueup", "list_20260327_I001.json")
    pages = json.load(open(cache, encoding="utf-8")) if os.path.exists(cache) else {}
    for pg in range(1, 10):
        if str(pg) not in pages:
            if pg <= 6:
                continue            # 1~6쪽은 앞 실행에서 80건을 셌다(저장은 안 함) — 7~9쪽만 새로 부른다
            js = kr_dart.api("list", bgn_de="20260327", end_de="20260327", pblntf_detail_ty="I001", last_reprt_at="N", page_count=100, page_no=pg)
            pages[str(pg)] = [(x["rcept_no"], x["report_nm"]) for x in js.get("list", [])]
    json.dump(pages, open(cache, "w", encoding="utf-8"), ensure_ascii=False)
    late = [r for pg in pages.values() for r, nm in pg if "기업가치제고계획" in nos(nm)]
    out["d20260327"] = {"index": len(idx), "pages_1_6_first_run": 80, "pages_7_9": len(late), "sum": 80 + len(late), "p7_9_not_in_index": len(set(late) - idx)}
    P("2) 2026-03-27 I001", out["d20260327"])
    docs = []
    for r in res:
        if len(docs) >= 6:
            break
        if r["rcept_no"] == "20261126800740":
            continue
        p = os.path.join(RAW, r["rcept_no"] + ".txt")
        if not os.path.exists(p):
            files = kr_dart.document(r["rcept_no"])
            open(p, "w", encoding="utf-8").write("\n\n=====FILE=====\n".join("%s\n%s" % (k, v) for k, v in files.items()))
        raw = open(p, encoding="utf-8").read()
        docs.append({"rcept_no": r["rcept_no"], "pre": r["pre"], "corp": r["corp"], "raw_len": len(raw), "head": pv.text(raw)[:260].replace("\n", " / ")})
    out["attach_docs"] = docs
    P("   첨부추가·첨부정정 원문"); [P("     ", d) for d in docs]
except kr_dart.BudgetError as ex:
    P("예산 멈춤:", ex)
# calls.log 에서 내 document 호출의 status
st = collections.Counter()
empty = []
for line in open(os.path.join(HERE, "calls.log"), encoding="utf-8"):
    p = line.rstrip("\n").split("\t")
    if len(p) >= 5 and p[1] == "verify_valueup" and p[2] == "document":
        st[p[4]] += 1
        if p[4] != "000":
            empty.append((p[3], p[4]))
out["doc_status"] = dict(st); out["doc_nonzero"] = empty
P("   내 document 호출 status", dict(st), empty)

# 3) 같은 날 겹침 — 색인만
first = {}
for e in vu:
    if e["kind"] == "본공시" and not e["amend"] and not e["pre"]:
        first.setdefault(e["corp_code"], e["rcept_dt"])
pats = {"자사주(B: 취득·처분·신탁)": ("B", r"자기주식"), "소각(I)": ("I", r"주식소각결정"), "배당(I)": ("I", r"배당결정|현금ㆍ현물배당|현금·현물배당"),
        "실적(I: 잠정·30%변경)": ("I", r"잠정\)?실적|매출액또는손익구조"), "주총(I)": ("I", r"정기주주총회결과|주주총회소집"),
        "수시공시 공정공시(I: 주주환원 등)": ("I", r"수시공시의무관련사항")}
codes = set(first)
oth = collections.defaultdict(lambda: collections.defaultdict(list))
q = "SELECT corp_code, pblntf_ty, report_nm, rcept_dt FROM filing_index WHERE rcept_dt >= '20240501' AND pblntf_ty IN ('B','I')"
for c, ty, nm, dt in con.execute(q):
    if c not in codes:
        continue
    s = nos(nm)
    if "기업가치제고계획" in s:
        continue
    for k, (t, pat) in pats.items():
        if ty == t and re.search(pat, s):
            oth[k][c].append(dt)
def ovl(sel):
    r = {"n": len(sel)}
    for k in pats:
        same = sum(1 for c in sel if first[c] in oth[k].get(c, []))
        near = sum(1 for c in sel if any(abs(dn(d) - dn(first[c])) <= 3 for d in oth[k].get(c, [])))
        r[k] = {"같은 날": same, "±3일": near}
    anyk = [k for k in pats if k != "주총(I)"]
    r["자사주·소각·배당·실적·공정공시 중 하나라도 같은 날"] = sum(1 for c in sel if any(first[c] in oth[k].get(c, []) for k in anyk))
    return r
vol = [c for c, d in first.items() if d < "20260301"]
bur = [c for c, d in first.items() if "20260301" <= d <= "20260430"]
out["overlap_voluntary"] = ovl(vol); out["overlap_burst"] = ovl(bur)
P("3) 첫 본공시 날의 다른 공시 겹침 — 자발 구간(2026-03 앞)", json.dumps(out["overlap_voluntary"], ensure_ascii=False))
P("   몰림(2026-03~04)", json.dumps(out["overlap_burst"], ensure_ascii=False))

# 4) 고배당 칸이 처음 보인 때 — 받아 둔 원문 전부
seen = []
for d in (PRAW, RAW):
    for f in os.listdir(d):
        if f.endswith(".txt") and f[:8].isdigit():
            raw = open(os.path.join(d, f), encoding="utf-8").read()
            seen.append((f[:8], f[:-4], "고배당기업 여부" in raw, "PBR 개선 계획" in raw or "PBR개선계획" in nos(raw)))
seen.sort()
no_last = max((s[0] for s in seen if not s[2] and s[0] >= "20260101" and os.path.getsize(os.path.join(PRAW if os.path.exists(os.path.join(PRAW, s[1] + ".txt")) else RAW, s[1] + ".txt")) > 4000), default=None)
out["hd_field_first"] = min((s[0] for s in seen if s[2]), default=None); out["hd_field_last_absent_2026"] = no_last
out["pbr_field_first"] = min((s[0] for s in seen if s[3]), default=None)
out["docs_2026_by_month_hd"] = dict(sorted(collections.Counter("%s %s" % (s[0][:6], "칸있음" if s[2] else "칸없음") for s in seen if s[0] >= "20251001").items()))
P("4) 고배당 칸 처음", out["hd_field_first"], "· 2026년에 칸 없는 마지막(4KB 넘는 원문)", no_last, "· 'PBR 개선 계획' 칸 처음", out["pbr_field_first"])
P("   달별", out["docs_2026_by_month_hd"])
out["calls_used"] = kr_dart.used()
P("DART 호출(이 tag 누적)", out["calls_used"])
json.dump(out, open(os.path.join(HERE, "out_verify_valueup2.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
