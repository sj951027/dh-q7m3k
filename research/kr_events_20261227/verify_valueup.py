# -*- coding: utf-8 -*-
"""verify_valueup.py — 밸류업 축 실측(probe_valueup)의 반박 검증 (tag verify_valueup · 예산 70)

수익률·주가 없음. 시세 DB 안 연다. 색인은 mode=ro.
  A) 색인만으로: 건수 다시 세기(내 분류 규칙) · 넓은 낱말로 빠진 제목 찾기 · 2024-05-27 앞 0건 · B/D 0건 ·
     접수번호 9~10자리 · 첫 본공시 회사 달별 · 반복 · 예고→본공시
  B) DART list: 색인이 온전한지(2016·2017·2025 한 날짜씩 total_count 대조) · 다른 날(2026-03-27 · 2025-04 하루)의 세부 종류 I001/I002
  C) DART document: 실측자가 안 쓴 접수번호로 원문 — 파서(실측자 parse_doc 그대로) · 결정일자 · 정정본 · 고배당 칸
결과: out_verify_valueup.json · 원문 raw/verify_valueup/
"""
import collections, json, os, random, re, sqlite3, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import probe_valueup as pv          # 실측자의 kind()/text()/parse_doc() 를 그대로 쓴다(복사 안 함)
os.environ["KR_DART_TAG"] = "verify_valueup"; os.environ["KR_DART_BUDGET"] = "70"
import kr_dart
RAW = os.path.join(HERE, "raw", "verify_valueup"); os.makedirs(RAW, exist_ok=True)
PRAW = os.path.join(HERE, "raw", "probe_valueup")
DB = os.path.join(HERE, "kr_events_pilot.db").replace("\\", "/")
out = {}
con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
P = print


def nos(s):
    return re.sub(r"\s+", "", s or "")


# ---------------- A. 색인
cov = {r[0]: r[1:] for r in con.execute("SELECT pblntf_ty, COUNT(*), MIN(bgn), MAX(end), SUM(pages), SUM(total_count), SUM(rows) FROM scan_done GROUP BY 1")}
out["coverage"] = {k: list(v) for k, v in cov.items()}
P("A0 색인 범위(종류: 달 수, 처음, 끝, 쪽, total, rows)", cov)
out["index_rows"] = {r[0]: r[1:] for r in con.execute("SELECT pblntf_ty, COUNT(*), MIN(rcept_dt), MAX(rcept_dt) FROM filing_index GROUP BY 1")}
P("A0 filing_index", out["index_rows"])
# I 달이 빠진 곳
im = [r[0][:6] for r in con.execute("SELECT bgn FROM scan_done WHERE pblntf_ty='I' ORDER BY 1")]
want = ["%04d%02d" % (y, m) for y in range(2016, 2027) for m in range(1, 13)]
out["I_missing_months"] = [m for m in want if m not in im]
P("A0 I 빠진 달", out["I_missing_months"])
short = con.execute("SELECT pblntf_ty,bgn,total_count,rows,dup FROM scan_done WHERE rows+COALESCE(dup,0) < total_count").fetchall()
out["scan_short"] = short[:20]
P("A0 total 보다 적게 받은 (종류,달)", len(short), short[:8])

rows = con.execute("SELECT rcept_no, pblntf_ty, corp_code, corp_name, stock_code, corp_cls, report_nm, rcept_dt, rm FROM filing_index").fetchall()
cols = ["rcept_no", "ty", "corp_code", "corp_name", "stock_code", "corp_cls", "report_nm", "rcept_dt", "rm"]
allr = [dict(zip(cols, r)) for r in rows]
P("A0 색인 전체 행", len(allr))

# A1 내 규칙(실측자와 따로): 공백 뺀 제목에 '기업가치제고계획'
vu = [e for e in allr if "기업가치제고계획" in nos(e["report_nm"])]
out["n_vu"] = len(vu)
out["vu_by_ty"] = dict(collections.Counter(e["ty"] for e in vu))
P("A1 '기업가치제고계획' 제목", len(vu), out["vu_by_ty"], "처음", min(e["rcept_dt"] for e in vu), "끝", max(e["rcept_dt"] for e in vu))
vu.sort(key=lambda e: (e["rcept_dt"], e["rcept_no"]))
out["first5"] = [(e["rcept_dt"], e["corp_name"], e["report_nm"].strip(), e["rcept_no"]) for e in vu[:5]]
P("A1 처음 5건", out["first5"])
out["before_20240527"] = sum(1 for e in vu if e["rcept_dt"] < "20240527")


def mykind(nm):
    s = nos(nm)
    pre = ""
    m = re.match(r"^(\[[^\]]*\])+", s)
    if m:
        pre = m.group(0); s = s[len(pre):]
    amend = "정정" in pre
    head = s.split("(")[0]
    if s.startswith("기업가치제고계획예고"):
        k = "예고"
    elif s.startswith("기업가치제고계획(자율공시)"):
        tail = s[len("기업가치제고계획(자율공시)"):]
        k = "이행" if re.search(r"이행|현황|평가", tail) else "본공시"
        if "예고" in tail:
            k = "본공시?예고낱말"
    else:
        k = "머리다름:" + head[:20]
    return amend, k, pre


cnt = collections.Counter(); cnt_y = collections.defaultdict(collections.Counter); prefixes = collections.Counter()
diff = []
for e in vu:
    a, k, pre = mykind(e["report_nm"])
    e["amend"], e["kind"] = a, k
    prefixes[pre] += 1
    cnt[(k, a)] += 1; cnt_y[e["rcept_dt"][:4]][(k, a)] += 1
    pa, pk, _ = pv.kind(e["report_nm"])
    if (pa, pk) != (a, k):
        diff.append((e["rcept_dt"], e["corp_name"], e["report_nm"].strip(), "실측자=%s/%s" % (pk, pa), "나=%s/%s" % (k, a)))
out["my_counts"] = {"%s|%s" % k: v for k, v in cnt.items()}
out["my_counts_year"] = {y: {"%s|%s" % k: v for k, v in c.items()} for y, c in sorted(cnt_y.items())}
out["prefixes"] = dict(prefixes)
out["kind_diff"] = diff
P("A1 내 분류 건수", out["my_counts"]); P("A1 연도별", out["my_counts_year"]); P("A1 머리말([…]) 종류", out["prefixes"])
P("A1 실측자 분류와 다른 건", len(diff)); [P("    ", d) for d in diff[:40]]
# '이행'으로 간 것 중 본공시 낱말도 같이 든 제목 · 이행 제목 전체 변형
ih = collections.Counter(nos(e["report_nm"]) for e in vu if e["kind"] == "이행")
out["ihaeng_titles"] = ih.most_common(60)
P("A1 이행 제목 변형", len(ih)); [P("    ", t, n) for t, n in ih.most_common(60)]

# A2 넓은 낱말 — 실측자 걸개('가치제고'·'밸류업'·'기업가치')에 안 걸리는 비슷한 제목
wide_pats = ["제고", "밸류", "value", "Value", "VALUE", "주주환원", "주주가치", "PBR", "고배당", "기업가치"]
wide = collections.defaultdict(list)
for e in allr:
    s = nos(e["report_nm"])
    if "기업가치제고계획" in s:
        continue
    for p in wide_pats:
        if p in s:
            wide[p].append(e)
out["wide"] = {}
for p in wide_pats:
    L = wide[p]
    yc = dict(sorted(collections.Counter(e["rcept_dt"][:4] for e in L).items()))
    tc = collections.Counter((e["ty"], re.sub(r"\(.*", "", nos(e["report_nm"]))[:40]) for e in L).most_common(8)
    out["wide"][p] = {"n": len(L), "by_year": yc, "top_heads": [[list(k), v] for k, v in tc]}
    P("A2 넓은 낱말 '%s' (밸류업 제목 뺀 것)" % p, len(L), yc); [P("      ", k, v) for k, v in tc]
# 밸류업일 법한데 머리가 다른 것: '기업가치' + ('제고'|'밸류') 인데 '기업가치제고계획' 은 아닌 것
near = [e for e in allr if "기업가치제고계획" not in nos(e["report_nm"]) and re.search(r"기업가치.*(제고|밸류)|밸류업|가치제고", nos(e["report_nm"]))]
out["near_n"] = len(near)
out["near_by_year_ty"] = dict(sorted(collections.Counter(e["rcept_dt"][:4] + e["ty"] for e in near).items()))
out["near_titles"] = collections.Counter(nos(e["report_nm"])[:70] for e in near).most_common(40)
P("A2 비슷하지만 머리가 다른 제목", len(near), out["near_by_year_ty"]); [P("      ", t, n) for t, n in out["near_titles"]]
out["near_since_20240527"] = sum(1 for e in near if e["rcept_dt"] >= "20240527")

# A3 접수번호 9~10자리 · corp_cls
out["rcept_mid"] = dict(collections.Counter(e["rcept_no"][8:10] for e in vu))
out["cls"] = dict(collections.Counter(e["corp_cls"] for e in vu))
P("A3 접수번호 9~10자리", out["rcept_mid"], "corp_cls", out["cls"])
out["cls_vs_mid"] = dict(collections.Counter(e["corp_cls"] + e["rcept_no"][8:10] for e in vu))
P("A3 corp_cls × 자리", out["cls_vs_mid"])
E = [(e["rcept_dt"], e["corp_name"], e["rcept_no"], e["stock_code"]) for e in vu if e["corp_cls"] == "E"]
out["E_rows"] = E; P("A3 E 행", E)
# 80/90 규칙이 색인 전체에서 맞는지: I 종류 전체에서 corp_cls Y/K 와 자리 대조(지금 시장 기준이라 이전상장은 어긋남)
ck = collections.Counter()
for e in allr:
    if e["ty"] == "I" and e["corp_cls"] in ("Y", "K", "N"):
        ck[(e["corp_cls"], e["rcept_no"][8:10])] += 1
out["I_cls_vs_mid_all"] = {"%s|%s" % k: v for k, v in ck.most_common(12)}
P("A3 I 전체 corp_cls×자리(상위)", out["I_cls_vs_mid_all"])

# A4 첫 본공시 회사
main = [e for e in vu if e["kind"] == "본공시" and not e["amend"]]
pre = [e for e in vu if e["kind"] == "예고" and not e["amend"]]
per = collections.defaultdict(list)
for e in main:
    per[e["corp_code"]].append(e["rcept_dt"])
first = {c: min(v) for c, v in per.items()}
out["firms_main"] = len(first)
out["first_by_year"] = dict(sorted(collections.Counter(d[:4] for d in first.values()).items()))
out["first_202603_04"] = sum(1 for d in first.values() if "20260301" <= d <= "20260430")
out["first_before_202603"] = sum(1 for d in first.values() if d < "20260301")
out["first_top_days"] = collections.Counter(first.values()).most_common(4)
out["first_event_days"] = len(set(first.values()))
out["repeat_main"] = len(main) - len(first)
out["main_n"] = len(main)
# corp_code 가 아니라 stock_code 로 세면 달라지나(합병·코드 변경)
per_s = collections.defaultdict(set)
for e in main:
    per_s[e["stock_code"]].add(e["corp_code"])
out["firms_main_by_stock"] = len(per_s)
P("A4 본공시", len(main), "회사", len(first), "종목코드 기준", len(per_s), "연도별 첫", out["first_by_year"], "2026-03~04", out["first_202603_04"],
  "2026-03 앞", out["first_before_202603"], "최다일", out["first_top_days"], "사건일", out["first_event_days"], "두 번째 이후", out["repeat_main"])
from datetime import date
def dn(s): return date(int(s[:4]), int(s[4:6]), int(s[6:])).toordinal()
pf = {}
for e in pre:
    pf.setdefault(e["corp_code"], e["rcept_dt"])
lag = sorted(dn(first[c]) - dn(d) for c, d in pf.items() if c in first and first[c] >= d)
out["pre"] = {"firms": len(pf), "followed": len(lag), "median": lag[len(lag) // 2] if lag else None,
              "main_first": sum(1 for c, d in pf.items() if c in first and first[c] < d), "pre_only": sum(1 for c in pf if c not in first)}
P("A4 예고→본공시", out["pre"])
# 자발 구간(2026-03 앞) 첫 본공시 회사의 시장(접수번호 자리로)
fm = {}
for e in main:
    if first[e["corp_code"]] == e["rcept_dt"]:
        fm.setdefault(e["corp_code"], e)
out["first_before_202603_mkt"] = dict(collections.Counter(e["rcept_no"][8:10] for e in fm.values() if e["rcept_dt"] < "20260301"))
out["first_2024_mkt"] = dict(collections.Counter(e["rcept_no"][8:10] for e in fm.values() if e["rcept_dt"] < "20250101"))
P("A4 자발 구간 첫 본공시 시장(80 유가/90 코스닥)", out["first_before_202603_mkt"], "2024년", out["first_2024_mkt"])
# 달별 본공시(전체) — '2026-03~04 에 본공시 630건' 확인
out["main_202603_04"] = sum(1 for e in main if "20260301" <= e["rcept_dt"] <= "20260430")
out["pbr_202610"] = sum(1 for e in vu if "PBR개선" in nos(e["report_nm"]) and e["rcept_dt"][:6] == "202610")
out["pbr_all"] = sum(1 for e in vu if "PBR개선" in nos(e["report_nm"]))
P("A4 2026-03~04 본공시", out["main_202603_04"], "PBR개선 제목 전체", out["pbr_all"], "2026-10", out["pbr_202610"])
# B·D 에 '가치제고'
out["BD_gachi"] = sum(1 for e in allr if e["ty"] in ("B", "D") and "가치제고" in nos(e["report_nm"]))
P("A5 B·D 에 '가치제고'", out["BD_gachi"], "(D 색인 달 수 %s)" % (cov.get("D", [None])[0],))
# rm 칸(비고) 분포 — 정정·유/코 표시가 따로 있는지
out["rm"] = dict(collections.Counter(e["rm"] for e in vu))
P("A5 rm 칸", out["rm"])

# ---------------- B. list 대조
calls_list = []
def lst(**kw):
    js = kr_dart.api("list", last_reprt_at="N", page_count=100, **kw)
    return js
try:
    # B1 색인 온전성: 한 날짜의 I total_count 대 색인 행수 (2016·2017·2025)
    out["day_check"] = []
    for d in ("20160315", "20170822", "20250417"):
        js = lst(bgn_de=d, end_de=d, pblntf_ty="I", page_no=1)
        n_idx = sum(1 for e in allr if e["ty"] == "I" and e["rcept_dt"] == d)
        tit = [nos(x["report_nm"]) for x in js.get("list", [])]
        out["day_check"].append({"day": d, "dart_total": js.get("total_count"), "index_rows": n_idx, "status": js.get("status"),
                                 "valueup_like_p1": sum(1 for t in tit if re.search("가치제고|밸류업", t))})
        P("B1 하루 대조", out["day_check"][-1])
    # B2 다른 날의 세부 종류: 2026-03-27(몰림 최다일) · 2025-04-17
    out["detail"] = {}
    for d in ("20260327", "20250417"):
        res = {}
        for dty in ("I001", "I002", "I003", "I004"):
            pg, tot_pages, hit, tot = 1, 1, [], None
            while pg <= tot_pages and pg <= 6:
                js = lst(bgn_de=d, end_de=d, pblntf_detail_ty=dty, page_no=pg)
                if js.get("status") != "000":
                    break
                tot_pages = int(js.get("total_page", 1)); tot = js.get("total_count")
                hit += [x["rcept_no"] for x in js["list"] if "기업가치제고계획" in nos(x["report_nm"])]
                pg += 1
            res[dty] = {"total": tot, "pages_read": pg - 1, "pages": tot_pages, "valueup": len(hit), "hits": hit}
            if d == "20250417" and dty == "I002":
                pass
        idx = {e["rcept_no"] for e in vu if e["rcept_dt"] == d}
        got = set(sum((r["hits"] for r in res.values()), []))
        out["detail"][d] = {k: {kk: vv for kk, vv in v.items() if kk != "hits"} for k, v in res.items()}
        out["detail"][d]["index_valueup"] = len(idx); out["detail"][d]["only_index"] = len(idx - got); out["detail"][d]["only_dart"] = len(got - idx)
        P("B2 세부 종류", d, out["detail"][d])
except kr_dart.BudgetError as ex:
    P("예산 멈춤(list):", ex)
P("list 뒤 호출", kr_dart.used())

# ---------------- C. 원문 — 실측자가 안 쓴 접수번호
used_by_probe = {f[:-4] for f in os.listdir(PRAW)} if os.path.isdir(PRAW) else set()
rnd = random.Random(977)
def take(cond, n):
    c = [e for e in vu if cond(e) and e["rcept_no"] not in used_by_probe]
    c.sort(key=lambda e: e["rcept_no"]); rnd.shuffle(c)
    return c[:n]
plan = [
    ("본2024", take(lambda e: e["kind"] == "본공시" and not e["amend"] and e["rcept_dt"][:4] == "2024", 5)),
    ("본2025", take(lambda e: e["kind"] == "본공시" and not e["amend"] and e["rcept_dt"][:4] == "2025", 5)),
    ("본2026비몰림", take(lambda e: e["kind"] == "본공시" and not e["amend"] and e["rcept_dt"][:4] == "2026" and not ("20260301" <= e["rcept_dt"] <= "20260430")
                      and "PBR개선" not in nos(e["report_nm"]), 5)),
    ("몰림2026-03~04", take(lambda e: e["kind"] == "본공시" and not e["amend"] and "20260301" <= e["rcept_dt"] <= "20260430", 10)),
    ("PBR개선", take(lambda e: "PBR개선" in nos(e["report_nm"]) and not e["amend"], 3)),
    ("정정", take(lambda e: e["amend"] and e["kind"] == "본공시", 4)),
    ("예고", take(lambda e: e["kind"] == "예고" and not e["amend"], 3)),
    ("이행", take(lambda e: e["kind"] == "이행" and not e["amend"], 3)),
    ("E", take(lambda e: e["corp_cls"] == "E", 2)),
]
docs = []
try:
    for grp, L in plan:
        for e in L:
            p = os.path.join(RAW, e["rcept_no"] + ".txt")
            if not os.path.exists(p):
                files = kr_dart.document(e["rcept_no"])
                open(p, "w", encoding="utf-8").write("\n\n=====FILE=====\n".join("%s\n%s" % (k, v) for k, v in files.items()))
            raw = open(p, encoding="utf-8").read()
            t = pv.text(raw)
            r = pv.parse_doc(t)
            gj = re.search(r"게재일시\s*\|\s*([^\n|]+)", t)
            r.update(grp=grp, rcept_no=e["rcept_no"], corp=e["corp_name"], cls=e["corp_cls"], dt=e["rcept_dt"], kind=e["kind"], amend=e["amend"],
                     title=e["report_nm"].strip(), raw_len=len(raw), n_files=(raw.count("=====FILE=====") + 1) if raw else 0,
                     gejae=gj.group(1).strip() if gj else None, has_before_after=bool(re.search(r"정정\s*전", t) and re.search(r"정정\s*후", t)),
                     amend_date=(re.search(r"정정일자\s*\|?\s*(\d{4}-\d{2}-\d{2})", t) or [None, None])[1] if "정정일자" in t else None,
                     times=re.findall(r"\d{1,2}:\d{2}", t)[:4], text_full=t[:2500])
            docs.append(r)
except kr_dart.BudgetError as ex:
    P("예산 멈춤(document):", ex)
out["docs"] = docs
mainD = [d for d in docs if d["grp"] in ("본2024", "본2025", "본2026비몰림", "몰림2026-03~04", "PBR개선")]
def summ(L):
    n = len(L)
    return {"n": n, "got": sum(1 for d in L if d["raw_len"] > 0), "frame5": sum(1 for d in L if all(d["frame"].values())),
            "body": sum(1 for d in L if d["body_len"] > 0), "decided": sum(1 for d in L if d["decided"]),
            "dec_eq": sum(1 for d in L if d["decided"] and d["decided"].replace("-", "") == d["dt"]),
            "dec_before": sum(1 for d in L if d["decided"] and d["decided"].replace("-", "") < d["dt"]),
            "dec_after": sum(1 for d in L if d["decided"] and d["decided"].replace("-", "") > d["dt"]),
            "any_number": sum(1 for d in L if d["any_number"]), "target_3": sum(1 for d in L if d["target_3"]),
            "hd_field": sum(1 for d in L if d["high_div"]), "hd_yes": sum(1 for d in L if d["high_div"] and (d["high_div"]["여부"] or "").startswith("해당")),
            "hd_no": sum(1 for d in L if d["high_div"] and "미해당" in (d["high_div"]["여부"] or "")),
            "hd_ratio_parsed": sum(1 for d in L if d["high_div"] and re.search(r"\d", d["high_div"]["직전배당성향"] or "")),
            "raw_med": sorted(d["raw_len"] for d in L)[n // 2] if n else None, "body_med": sorted(d["body_len"] for d in L)[n // 2] if n else None,
            "multi_file": sum(1 for d in L if d["n_files"] > 1)}
out["summary"] = {g: summ([d for d in docs if d["grp"] == g]) for g, _ in plan}
out["summary"]["본공시 합(5묶음)"] = summ(mainD)
for g, s in out["summary"].items():
    P("C 요약", g, s)
for d in docs:
    P("=" * 100)
    P(d["grp"], d["dt"], d["cls"], d["corp"], d["rcept_no"], "|", d["title"])
    P("  결정", d["decided"], "| 게재", d["gejae"], "| 시각꼴", d["times"], "| 목표", d["targets"], "| 고배당", d["high_div"], "| 정정전후", d["has_before_after"], "| 파일", d["n_files"], d["raw_len"])
    P("  [뽑힌 주요 내용]", d["body"][:500].replace("\n", " / "))
    if d["grp"] in ("정정", "예고", "이행", "E") or not d["body"]:
        P("  [원문 앞]", d["text_full"][:1500].replace("\n", " / "))
out["calls_used"] = kr_dart.used()
P("DART 호출(이 tag)", out["calls_used"])
for d in docs:
    d["text_full"] = d["text_full"][:1200]
json.dump(out, open(os.path.join(HERE, "out_verify_valueup.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
