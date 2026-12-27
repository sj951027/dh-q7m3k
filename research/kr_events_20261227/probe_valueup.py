# -*- coding: utf-8 -*-
"""probe_valueup.py — 밸류업(기업가치 제고 계획) 공시 축 실측 (kr_events_20261227 · tag probe_valueup · 예산 150)

무엇을 재나(수익률·주가 없음 — 사건 수·분포·파싱만):
  1) 제목 색인(kr_events_pilot.db · filing_index · 읽기 전용)에서 '가치제고'·'밸류업' 제목을 달별·종류별로 센다.
     색인이 덮은 범위(scan_done)를 같이 적는다 — 덜 찼으면 덜 찼다고 적는다.
  2) 2016~2023 에 같은 제목이 있는지.
  3) 본공시 표본 25건(연도×시장 층화 · seed 고정)의 원문에서 수치 목표를 뽑는다(정형 칸인가 자유 서술인가).
  4) 예고/본공시/정정 가르기 · 같은 회사 반복.
사용: python -X utf8 probe_valueup.py [--no-docs]
결과: out_probe_valueup.json · 원문은 raw/probe_valueup/ (git 제외)
"""
import collections, json, os, random, re, sqlite3, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["KR_DART_TAG"] = "probe_valueup"; os.environ["KR_DART_BUDGET"] = "150"
import kr_dart
RAW = os.path.join(HERE, "raw", "probe_valueup"); os.makedirs(RAW, exist_ok=True)
DB = os.path.join(HERE, "kr_events_pilot.db").replace("\\", "/")
N_DOC = 25
SEED = 20261227


def kind(nm):
    """제목 → (정정 여부, 종류). 공백을 다 뺀 뒤 본다."""
    s = re.sub(r"\s+", "", nm)
    amend = s.startswith("[") and "정정" in s.split("]")[0]
    s2 = re.sub(r"^\[[^\]]*\]", "", s)
    if "예고" in s2:
        k = "예고"
    elif "이행" in s2 or "현황" in s2 or "평가" in s2:
        k = "이행"
    elif "기업가치제고계획" in s2:
        k = "본공시"
    else:
        k = "기타"
    return amend, k, s2


def sub(s2):
    """본공시 제목의 덧말 — 새 계획인지 다시 낸 것인지 가늠(제목만)."""
    if "고배당" in s2:
        return "고배당기업 표시(재공시)"
    if "PBR개선" in s2:
        return "PBR개선계획 제출기업"
    if "재공시" in s2 or "2차" in s2:
        return "재공시"
    tail = s2.replace("기업가치제고계획(자율공시)", "", 1)
    return "덧말 없음" if not tail else "연도·회사명 덧말"


def text(html):
    html = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
    html = re.sub(r"(?i)</(tr|p|div|table)>|<br\s*/?>", "\n", html)
    html = re.sub(r"(?i)</t[dh]>", " | ", html)
    t = re.sub(r"<[^>]+>", "", html)
    t = t.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    t = re.sub(r"[ \t\r]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()


NUM = r"(\d+(?:\.\d+)?)\s*(%|배|원|조|억)"
TARGETS = {
    "ROE": r"ROE|자기자본이익률",
    "PBR": r"PBR|주가순자산",
    "주주환원율": r"주주환원율|총주주환원|주주환원\s*(?:비율|성향)",
    "배당성향": r"배당성향",
    "자사주": r"자기주식|자사주",
    "소각": r"소각",
    "배당금": r"주당\s*배당|DPS|배당금",
    "매출·이익": r"매출|영업이익|CAGR",
}


def parse_doc(t):
    """틀(칸 이름)이 있는지 + '주요 내용' 안에서 목표 낱말과 가까운 숫자를 찾는다."""
    frame = {k: (k2 in t) for k, k2 in (("계획서명칭", "계획서 명칭"), ("주요내용", "주요 내용"), ("결정일자", "결정일자"),
                                       ("게재일시", "게재일시"), ("관련웹페이지", "관련 웹페이지"))}
    m = re.search(r"주요 내용\s*\|(.*?)(?:\d\.\s*결정일자|결정일자)", t, re.S)
    body = m.group(1).strip() if m else ""
    # 2026 서식에는 '주요 내용' 뒤에 고배당기업 칸(정형)이 붙는다 — 자유 서술과 갈라서 본다
    hd = None
    cut = re.search(r"\d\.\s*조세특례제한법", body)
    hd_part = ""
    if cut:
        hd_part = body[cut.start():]; body = body[:cut.start()].rstrip(" |\n")
    if "고배당기업 여부" in t:
        mm = re.search(r"고배당기업 여부\s*\|\s*([^|\n]+)", t)
        pr = re.search(r"직전 사업연도[^|]*배당성향\(%\)\s*\|\s*([^|\n]+)", t)
        hd = {"여부": mm.group(1).strip() if mm else None, "직전배당성향": pr.group(1).strip() if pr else None}
    d = re.search(r"결정일자\s*\|\s*(\d{4}-\d{2}-\d{2})", t)
    found = {}
    for name, pat in TARGETS.items():
        hits = []
        for mm in re.finditer(pat, body):
            seg = body[mm.end(): mm.end() + 40]
            seg = re.split(r"[\n,;]| - ", seg)[0]
            n = re.search(NUM, seg)
            if n:
                hits.append(n.group(1) + n.group(2))
        if re.search(pat, body):
            found[name] = hits      # 빈 리스트 = 낱말만 있고 가까운 숫자는 없음
    return {"frame": frame, "body_len": len(body), "decided": d.group(1) if d else None, "targets": found,
            "any_number": bool(re.search(r"\d+(?:\.\d+)?\s*%|\d+(?:\.\d+)?\s*배", body)), "body": body[:600], "high_div": hd,
            "target_3": any(found.get(k) for k in ("ROE", "PBR", "주주환원율", "배당성향"))}


def main():
    out = {}
    con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
    # --- 색인 범위
    cov = {}
    for ty, n, lo, hi, pages, tot in con.execute(
            "SELECT pblntf_ty, COUNT(*), MIN(bgn), MAX(end), SUM(pages), SUM(total_count) FROM scan_done GROUP BY 1"):
        cov[ty] = {"months": n, "from": lo, "to": hi, "pages": pages, "rows": tot}
    i_months = [r[0][:6] for r in con.execute("SELECT bgn FROM scan_done WHERE pblntf_ty='I' ORDER BY 1")]
    out["coverage"] = cov
    out["I_months_by_year"] = dict(collections.Counter(m[:4] for m in i_months))
    print("색인 범위", cov); print("I 달 수(연도별)", out["I_months_by_year"])
    # --- 제목 걸기
    rows = con.execute(
        "SELECT rcept_no, pblntf_ty, corp_code, corp_name, stock_code, corp_cls, report_nm, rcept_dt, rm FROM filing_index "
        "WHERE replace(report_nm,' ','') LIKE '%가치제고%' OR replace(report_nm,' ','') LIKE '%밸류업%' "
        "OR replace(report_nm,' ','') LIKE '%기업가치%' ORDER BY rcept_dt, rcept_no").fetchall()
    cols = ["rcept_no", "ty", "corp_code", "corp_name", "stock_code", "corp_cls", "report_nm", "rcept_dt", "rm"]
    ev = [dict(zip(cols, r)) for r in rows]
    for e in ev:
        e["amend"], e["kind"], e["title"] = kind(e["report_nm"])
    out["title_variants"] = collections.Counter((e["ty"], e["title"], e["amend"]) for e in ev).most_common()
    out["title_variants"] = [[list(k), v] for k, v in out["title_variants"]]
    print("제목 변형:"); [print("  ", k, v) for k, v in out["title_variants"]]
    vu = [e for e in ev if "가치제고계획" in e["title"]]
    other = [e for e in ev if "가치제고계획" not in e["title"]]
    out["other_titles_n"] = len(other)
    out["n_all"] = len(vu)
    out["first"] = [(e["rcept_dt"], e["corp_name"], e["report_nm"].strip()) for e in vu[:5]]
    out["before_2024"] = [(e["rcept_dt"], e["corp_name"], e["report_nm"].strip(), e["ty"]) for e in ev if e["rcept_dt"] < "20240101"][:30]
    out["before_2024_n"] = sum(1 for e in ev if e["rcept_dt"] < "20240101")
    by_year = collections.defaultdict(collections.Counter)
    by_month = collections.defaultdict(collections.Counter)
    for e in vu:
        lab = e["kind"] + ("·정정" if e["amend"] else "")
        by_year[e["rcept_dt"][:4]][lab] += 1
        by_month[e["rcept_dt"][:6]][lab] += 1
    out["by_year"] = {y: dict(c) for y, c in sorted(by_year.items())}
    out["by_month"] = {m: dict(c) for m, c in sorted(by_month.items())}
    print("연도별", out["by_year"])
    print("처음 5건", out["first"]); print("2024 전", out["before_2024_n"], out["before_2024"][:10])
    out["by_cls"] = dict(collections.Counter((e["corp_cls"], e["kind"], e["amend"]) and "%s|%s%s" % (e["corp_cls"], e["kind"], "·정정" if e["amend"] else "") for e in vu))
    print("시장×종류", out["by_cls"])
    out["main_sub_by_year"] = {}
    for e in vu:
        if e["kind"] == "본공시" and not e["amend"]:
            out["main_sub_by_year"].setdefault(e["rcept_dt"][:4], collections.Counter())[sub(e["title"])] += 1
    out["main_sub_by_year"] = {y: dict(c) for y, c in sorted(out["main_sub_by_year"].items())}
    print("본공시 덧말×연도", out["main_sub_by_year"])
    out["valueup_title_before_20240527"] = sum(1 for e in vu if e["rcept_dt"] < "20240527")
    out["other_before_2024_n"] = sum(1 for e in other if e["rcept_dt"] < "20240101")
    out["other_by_year"] = dict(sorted(collections.Counter(e["rcept_dt"][:4] for e in other).items()))
    print("밸류업 제목 2024-05-27 전:", out["valueup_title_before_20240527"], "· 다른 '주주가치 제고' 공정공시 연도별", out["other_by_year"])
    out["no_stock_code"] = sum(1 for e in vu if not (e["stock_code"] or "").strip())
    # --- 회사·사건일
    main_f = [e for e in vu if e["kind"] == "본공시" and not e["amend"]]
    pre_f = [e for e in vu if e["kind"] == "예고" and not e["amend"]]
    per = collections.defaultdict(list)
    for e in main_f:
        per[e["corp_code"]].append(e["rcept_dt"])
    first_main = {c: min(v) for c, v in per.items()}
    out["n_main"] = len(main_f); out["n_pre"] = len(pre_f)
    out["n_amend"] = sum(1 for e in vu if e["amend"])
    out["firms_any"] = len({e["corp_code"] for e in vu})
    out["firms_main"] = len(per)
    out["firms_pre"] = len({e["corp_code"] for e in pre_f})
    out["firms_pre_only"] = len({e["corp_code"] for e in pre_f} - set(per))
    out["main_per_firm_dist"] = dict(sorted(collections.Counter(len(v) for v in per.values()).items()))
    out["event_days_main"] = len({e["rcept_dt"] for e in main_f})
    out["event_days_first_main"] = len(set(first_main.values()))
    fm_year = collections.Counter(d[:4] for d in first_main.values())
    out["first_main_by_year"] = dict(sorted(fm_year.items()))
    fm_cls = collections.Counter()
    seen = set()
    for e in main_f:
        if e["corp_code"] not in seen and e["rcept_dt"] == first_main[e["corp_code"]]:
            seen.add(e["corp_code"]); fm_cls[e["corp_cls"] + e["rcept_dt"][:4]] += 1
    out["first_main_by_cls_year"] = dict(sorted(fm_cls.items()))
    out["first_main_in_202603_04"] = sum(1 for d in first_main.values() if "20260301" <= d <= "20260430")
    out["first_main_in_202610"] = sum(1 for d in first_main.values() if d[:6] == "202610")
    days = collections.Counter(first_main.values())
    out["first_main_top_days"] = days.most_common(8)
    fm_month = collections.Counter(d[:6] for d in first_main.values())
    out["first_main_by_month"] = dict(sorted(fm_month.items()))
    # 같은 회사 같은 날 두 건(중복 후보)
    dd = collections.Counter((e["corp_code"], e["rcept_dt"], e["kind"], e["amend"]) for e in vu)
    out["same_firm_same_day_same_kind"] = sum(1 for v in dd.values() if v > 1)
    # 같은 회사 본공시 사이 간격(일)
    from datetime import date
    def dnum(s): return date(int(s[:4]), int(s[4:6]), int(s[6:])).toordinal()
    gaps = []
    for v in per.values():
        v = sorted(set(v))
        gaps += [dnum(b) - dnum(a) for a, b in zip(v, v[1:])]
    gaps.sort()
    out["repeat_gap_days"] = {"n": len(gaps), "min": gaps[0] if gaps else None, "median": gaps[len(gaps) // 2] if gaps else None,
                              "max": gaps[-1] if gaps else None, "under_90": sum(1 for g in gaps if g < 90),
                              "300_to_430": sum(1 for g in gaps if 300 <= g <= 430)}
    # 예고 → 본공시
    lag = []
    pre_first = {}
    for e in pre_f:
        pre_first.setdefault(e["corp_code"], e["rcept_dt"])
    for c, d0 in pre_first.items():
        if c in first_main and first_main[c] >= d0:
            lag.append(dnum(first_main[c]) - dnum(d0))
    lag.sort()
    out["pre_to_main"] = {"firms_pre": len(pre_first), "followed": len(lag),
                          "main_before_pre": sum(1 for c, d0 in pre_first.items() if c in first_main and first_main[c] < d0),
                          "median_days": lag[len(lag) // 2] if lag else None, "min": lag[0] if lag else None, "max": lag[-1] if lag else None}
    for k in ("n_all", "n_main", "n_pre", "n_amend", "firms_any", "firms_main", "firms_pre", "firms_pre_only", "main_per_firm_dist",
              "event_days_main", "event_days_first_main", "first_main_by_year", "first_main_by_cls_year", "first_main_top_days",
              "first_main_in_202603_04", "first_main_in_202610", "first_main_by_month", "same_firm_same_day_same_kind", "repeat_gap_days", "pre_to_main", "no_stock_code"):
        print(k, out[k])
    print("달별", out["by_month"])
    # --- 원문 표본
    if "--no-docs" not in sys.argv and main_f:
        rnd = random.Random(SEED)
        strata = collections.defaultdict(list)
        for e in main_f:
            strata[(e["rcept_dt"][:4], e["corp_cls"])].append(e)
        keys = sorted(strata)
        for k in keys:
            rnd.shuffle(strata[k])
        pick, i = [], 0
        while len(pick) < min(N_DOC, len(main_f)):
            k = keys[i % len(keys)]; i += 1
            if strata[k]:
                pick.append(strata[k].pop())
        # 정정 3건·예고 3건·이행 3건도 꼴만 본다(있으면)
        extra = []
        for cond in (lambda e: e["amend"] and e["kind"] == "본공시", lambda e: e["kind"] == "예고" and not e["amend"],
                     lambda e: e["kind"] in ("이행", "기타")):
            c = [e for e in vu if cond(e)]; rnd.shuffle(c); extra += c[:3]
        # 2026-03~04 몰림 구간만 따로 30건(본공시·정정 아님 · 위 25건과 겹치지 않게)
        burst = [e for e in main_f if "20260301" <= e["rcept_dt"] <= "20260430" and e not in pick]
        rnd2 = random.Random(SEED + 1); rnd2.shuffle(burst); burst = burst[:30]
        docs = []
        try:
            for e in pick + extra + burst:
                p = os.path.join(RAW, e["rcept_no"] + ".txt")
                if not os.path.exists(p):
                    files = kr_dart.document(e["rcept_no"])
                    open(p, "w", encoding="utf-8").write("\n\n=====FILE=====\n".join("%s\n%s" % (k, v) for k, v in files.items()))
                raw = open(p, encoding="utf-8").read()
                t = text(raw)
                r = parse_doc(t)
                r.update(rcept_no=e["rcept_no"], corp=e["corp_name"], cls=e["corp_cls"], dt=e["rcept_dt"], kind=e["kind"], amend=e["amend"],
                         in_burst=e in burst, raw_len=len(raw), n_files=raw.count("=====FILE=====") + 1 if raw else 0, in_sample=e in pick,
                         amend_reason=("정정사유" in t or "정정 사유" in t), full_head=t[:300] if e not in pick else None)
                docs.append(r)
        except kr_dart.BudgetError as ex:
            print("예산 멈춤:", ex)
        out["docs"] = docs
        s = [d for d in docs if d["in_sample"]]
        n = len(s)
        if n:
            sm = {"n": n, "got_text": sum(1 for d in s if d["raw_len"] > 0),
                  "frame_all5": sum(1 for d in s if all(d["frame"].values())),
                  "body_extracted": sum(1 for d in s if d["body_len"] > 0),
                  "decided_date": sum(1 for d in s if d["decided"]),
                  "any_number": sum(1 for d in s if d["any_number"]),
                  "body_len_median": sorted(d["body_len"] for d in s)[n // 2],
                  "raw_len_median": sorted(d["raw_len"] for d in s)[n // 2]}
            for name in TARGETS:
                sm["word_" + name] = sum(1 for d in s if name in d["targets"])
                sm["num_" + name] = sum(1 for d in s if d["targets"].get(name))
            sm["target_3_any"] = sum(1 for d in s if d["target_3"])
            sm["by_year"] = {y: {"n": sum(1 for d in s if d["dt"][:4] == y), "any_number": sum(1 for d in s if d["dt"][:4] == y and d["any_number"]),
                                 "target_3": sum(1 for d in s if d["dt"][:4] == y and d["target_3"]),
                                 "high_div_field": sum(1 for d in s if d["dt"][:4] == y and d["high_div"])} for y in ("2024", "2025", "2026")}
            b = [d for d in docs if d["in_burst"]]
            out["burst_summary"] = {"n": len(b), "high_div_field": sum(1 for d in b if d["high_div"]),
                                    "high_div_yes": sum(1 for d in b if d["high_div"] and (d["high_div"]["여부"] or "").startswith("해당")),
                                    "high_div_no": sum(1 for d in b if d["high_div"] and "미해당" in (d["high_div"]["여부"] or "")),
                                    "any_number": sum(1 for d in b if d["any_number"]), "target_3": sum(1 for d in b if d["target_3"]),
                                    "body_len_median": sorted(d["body_len"] for d in b)[len(b) // 2] if b else None,
                                    "decided_before_rcept": sum(1 for d in b if d["decided"] and d["decided"].replace("-", "") < d["dt"])}
            print("몰림 구간(2026-03~04) 30건 요약", out["burst_summary"])
            sm["decided_eq_rcept"] = sum(1 for d in s if d["decided"] and d["decided"].replace("-", "") == d["dt"])
            sm["decided_before_rcept"] = sum(1 for d in s if d["decided"] and d["decided"].replace("-", "") < d["dt"])
            out["doc_summary"] = sm
            print("원문 표본 요약", sm)
            for d in docs:
                print("---", d["dt"], d["cls"], d["corp"], d["kind"], "정정" if d["amend"] else "", "| 결정", d["decided"], "| 목표", d["targets"], "| 고배당", d["high_div"], "| 몰림" if d["in_burst"] else "")
                print("   ", (d["body"] or d.get("full_head") or "")[:260].replace("\n", " / "))
    out["dart_calls_used"] = kr_dart.used()
    json.dump(out, open(os.path.join(HERE, "out_probe_valueup.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("DART 호출(이 tag 누적)", out["dart_calls_used"])


if __name__ == "__main__":
    main()
