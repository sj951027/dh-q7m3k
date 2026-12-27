# -*- coding: utf-8 -*-
"""verify_lockup.py — probe_lockup(보호예수 해제 축) 반박 검증 (tag verify_lockup · 2026-12-27)

실측자와 다른 길로 다시 센다: 파서는 xml.etree(실측자는 정규식) · 표본은 실측자가 안 쓴 해(2018~2019·2017 반기)·회사.
웹: SEIBro 는 lockup_web 의 공용 상한(40) 안에서 7요청 이하. DART 는 kr_dart 로만(예산 70).
수익률·시세는 건드리지 않는다. 쓰는 곳: 이 폴더의 out_verify_lockup.json · raw/lockup/v_*.xml(.gitignore).
실행: python verify_lockup.py [offline|web|dart|all]
"""
import os, sys, re, json, sqlite3, calendar, statistics
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
RAW = HERE / "raw" / "lockup"
OUT = HERE / "out_verify_lockup.json"
mode = sys.argv[1] if len(sys.argv) > 1 else "all"
out = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}


def save():
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def parse_xml(tx):
    root = ET.fromstring(tx.strip())
    rows = []
    for res in root.iter("result"):
        r = {ch.tag: ch.attrib.get("value", "") for ch in res}
        if r:
            rows.append(r)
    return rows, root.attrib.get("result")


def d(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def addm(dt, m):
    y = dt.year + (dt.month - 1 + m) // 12
    mo = (dt.month - 1 + m) % 12 + 1
    return date(y, mo, min(dt.day, calendar.monthrange(y, mo)[1]))


LISTED = ("유가증권시장", "코스닥시장")
rows = []
per_file = {}
for p in sorted(RAW.glob("sb_list_1_20[12]*_1_100000.xml")):
    if "20261228" in p.name:
        continue
    rs, attr = parse_xml(p.read_text(encoding="utf-8"))
    per_file[p.name[10:18]] = {"rows": len(rs), "result_attr": attr,
                               "out_of_range": sum(1 for r in rs if not (p.name[10:18] <= r["RETURN_DT"] <= p.name[19:27]))}
    rows += rs
lst = [r for r in rows if r["CALTOT_MART_TPCD"] in LISTED]
ev = defaultdict(list)
for r in lst:
    if r["SECN_KACD"] == "보통주":
        ev[(r["SHOTN_ISIN"], r["RETURN_DT"])].append(r)

con = sqlite3.connect("file:%s?mode=ro" % (HERE / "kr_events_pilot.db").as_posix(), uri=True)

if mode in ("offline", "all"):
    o = {}
    o["per_file"] = per_file
    o["rows_total"] = len(rows)
    o["rows_listed"] = len(lst)
    o["events_listed_common"] = len(ev)
    o["events_by_year"] = dict(sorted(Counter(k[1][:4] for k in ev).items()))
    # 달마다 빈 달이 있는가(2016~2017)
    ym = Counter(r["RETURN_DT"][:6] for r in rows)
    o["months_2016_2017_rows"] = {m: ym.get(m, 0) for m in sorted(ym) if m < "201801"}
    o["empty_months_2016_2026"] = [("%d%02d" % (y, m)) for y in range(2016, 2027) for m in range(1, 13)
                                   if ym.get("%d%02d" % (y, m), 0) == 0]
    # 파서: 다른 방식으로 뽑은 값의 형식
    bad = Counter()
    for r in rows:
        if not re.fullmatch(r"[0-9A-Z]{6}", r["SHOTN_ISIN"]): bad["code"] += 1
        if not re.fullmatch(r"\d{8}", r["FIRST_SAFEDP_DT"]): bad["first_dt"] += 1
        if not re.fullmatch(r"\d{8}", r["RETURN_DT"]): bad["return_dt"] += 1
        if not r["RETURN_QTY"].isdigit() or int(r["RETURN_QTY"]) <= 0: bad["return_qty<=0"] += 1
        if not r["DUTY_SAFEDP_RACD"]: bad["reason"] += 1
        if not r["REP_SECN_NM"]: bad["name"] += 1
        try:
            if d(r["RETURN_DT"]) < d(r["FIRST_SAFEDP_DT"]): bad["return<first"] += 1
            if d(r["RETURN_DT"]).weekday() >= 5: bad["return_on_weekend"] += 1
        except Exception:
            bad["date_invalid"] += 1
        if "&" in r["REP_SECN_NM"] and ";" in r["REP_SECN_NM"]: bad["name_has_entity"] += 1
    o["format_problems"] = dict(bad)
    o["code_nonnumeric"] = sum(1 for r in rows if not r["SHOTN_ISIN"].isdigit())
    # 스냅샷: 2017 행의 전자증권 · 총발행주식수가 해마다 같은가(전 시장으로, 2개 해 이상)
    o["issu_form_2017"] = dict(Counter(r["ISSU_FORM"] for r in rows if r["RETURN_DT"][:4] == "2017"))
    o["issu_form_2018"] = dict(Counter(r["ISSU_FORM"] for r in rows if r["RETURN_DT"][:4] == "2018"))
    bc = defaultdict(lambda: defaultdict(set))
    for r in lst:
        bc[r["SHOTN_ISIN"]][r["RETURN_DT"][:4]].add(r["ISSU_QTY"])
    m2 = {c: v for c, v in bc.items() if len(v) >= 2}
    o["issu_qty_snapshot"] = {"codes_2plus_years": len(m2),
                              "identical": sum(1 for v in m2.values() if len(set().union(*v.values())) == 1)}
    # 요일
    o["weekday_listed"] = dict(sorted(Counter(d(r["RETURN_DT"]).weekday() for r in lst).items()))
    # 규칙: 달력 개월 기준(실측자는 날짜 수 기준)으로 다시
    def hit(r, tol, months=(1, 3, 6, 12, 24, 36)):
        f, t = d(r["FIRST_SAFEDP_DT"]), d(r["RETURN_DT"])
        return any(abs((t - addm(f, m)).days) <= tol for m in months)
    rule = {}
    for reason in ("상장주선인(국내기업)", "모집(전매제한)", "최대주주(코스닥)", "최대주주(제3자배정)", "기관투자가", "벤처금융", "최대주주(상장)"):
        rr = [r for r in lst if r["DUTY_SAFEDP_RACD"] == reason]
        full = [r for r in rr if r["NRETURN_QTY"] in ("", "0")]
        rule[reason] = {"n": len(rr), "pm3": sum(hit(r, 3) for r in rr), "pm1": sum(hit(r, 1) for r in rr), "pm7": sum(hit(r, 7) for r in rr),
                        "pm3_incl_2m_18m": sum(hit(r, 3, (1, 2, 3, 6, 12, 18, 24, 30, 36, 60)) for r in rr),
                        "full_return_n": len(full), "full_return_pm3": sum(hit(r, 3) for r in full)}
    o["rule_calendar_months"] = rule
    # 시장 칸: 다른 해(2018~2019)로
    cls = {}
    for sc, cc, dt in con.execute("select stock_code, corp_cls, max(rcept_dt) from filing_index where stock_code<>'' group by stock_code"):
        cls[sc] = cc
    for yrs in (("2018", "2019"), ("2020", "2021")):
        codes = {r["SHOTN_ISIN"] for r in lst if r["RETURN_DT"][:4] in yrs}
        o["listed_label_%s" % "_".join(yrs)] = {"codes": len(codes), "in_index": sum(c in cls for c in codes),
                                                 "cls": dict(Counter(cls[c] for c in codes if c in cls))}
    unl = {}
    for y in ("2016", "2017", "2018", "2019", "2020"):
        cs = {r["SHOTN_ISIN"] for r in rows if r["RETURN_DT"][:4] == y and r["CALTOT_MART_TPCD"] in ("기타비상장", "K-OTC")}
        unl[y] = {"codes": len(cs), "in_index": sum(c in cls for c in cs), "cls": dict(Counter(cls[c] for c in cs if c in cls))}
    o["unlisted_label"] = unl
    # 옛 상장사(E)의 반환이 '상장 중'에 일어났는가: 반환일 앞뒤 180일에 거래소공시(I)가 있는가 (I 색인 범위 안에서만)
    imax = con.execute("select max(rcept_dt) from filing_index where pblntf_ty='I'").fetchone()[0]
    o["I_index_max"] = imax
    idates = defaultdict(list)
    ecodes = {r["SHOTN_ISIN"] for r in rows if r["CALTOT_MART_TPCD"] not in LISTED and cls.get(r["SHOTN_ISIN"]) == "E"}
    for sc, dt in con.execute("select stock_code, rcept_dt from filing_index where pblntf_ty='I' and stock_code<>''"):
        if sc in ecodes:
            idates[sc].append(dt)
    delist = {}
    for sc, dt, nm in con.execute("select stock_code, rcept_dt, report_nm from filing_index where pblntf_ty='I' and report_nm like '%상장폐지%' and stock_code<>''"):
        if sc in ecodes:
            delist.setdefault(sc, []).append((dt, nm))
    miss = defaultdict(set)
    miss_rows = Counter()
    for r in rows:
        c = r["SHOTN_ISIN"]
        if c in ecodes and r["SECN_KACD"] == "보통주" and r["RETURN_DT"] <= "20221231":
            t = d(r["RETURN_DT"])
            lo, hi = (t - timedelta(days=180)).strftime("%Y%m%d"), (t + timedelta(days=180)).strftime("%Y%m%d")
            if any(lo <= x <= r["RETURN_DT"] for x in idates.get(c, ())) and any(r["RETURN_DT"] <= x <= hi for x in idates.get(c, ())):
                miss[r["RETURN_DT"][:4]].add((c, r["RETURN_DT"]))
                miss_rows[r["RETURN_DT"][:4]] += 1
    o["missed_delisted_events(E · 보통주 · 반환일 앞뒤 180일 모두 거래소공시 있음)"] = {y: len(v) for y, v in sorted(miss.items())}
    o["missed_delisted_rows"] = dict(sorted(miss_rows.items()))
    o["listed_events_same_years"] = {y: n for y, n in o["events_by_year"].items() if y <= "2022"}
    ex = sorted({k for v in miss.values() for k in v})[::max(1, len({k for v in miss.values() for k in v}) // 8)][:8]
    nm = {r["SHOTN_ISIN"]: r["REP_SECN_NM"] for r in rows}
    o["missed_examples"] = [{"code": c, "name": nm[c], "return_dt": t, "delist_titles": delist.get(c, [])[:2]} for c, t in ex]
    # 제목 변형(거래소공시·주요사항)
    var = Counter()
    for nmv, dt in con.execute("select report_nm, rcept_dt from filing_index where report_nm like '%보호예수%' or report_nm like '%의무보유%' "
                               "or report_nm like '%매각제한%' or report_nm like '%계속보유%' or report_nm like '%보호예탁%' or report_nm like '%의무보호%'"):
        var[(re.sub(r"\s+", "", re.sub(r"^\[[^\]]*\]", "", nmv.strip())), dt[:4])] += 1
    byt = defaultdict(dict)
    for (t, y), n in var.items():
        byt[t][y] = n
    o["title_variants"] = {t: dict(sorted(v.items())) for t, v in sorted(byt.items(), key=lambda kv: -sum(kv[1].values()))[:25]}
    o["title_by_year_keyword"] = {kw: dict(con.execute("select substr(rcept_dt,1,4), count(*) from filing_index where report_nm like ? group by 1", ("%" + kw + "%",)).fetchall())
                                  for kw in ("보호예수", "의무보유")}
    # K41 과 닿는 곳: 제3자배정 계열 반환의 '등록일' 앞 150일 안에 같은 종목의 유상증자·CB 주요사항보고(B)가 있는가
    bidx = defaultdict(list)
    for sc, dt, nmv in con.execute("select stock_code, rcept_dt, report_nm from filing_index where pblntf_ty='B' and stock_code<>'' and "
                                   "(report_nm like '%유상증자결정%' or report_nm like '%전환사채%' or report_nm like '%신주인수권부사채%' or report_nm like '%교환사채%' or report_nm like '%유무상증자%')"):
        bidx[sc].append((dt, "rights" if "증자" in nmv else "bond"))
    link = {}
    for reason in ("모집(전매제한)", "최대주주(제3자배정)", "제3자배정유상증자", "상장주선인(국내기업)", "최대주주(코스닥)"):
        rr = [r for r in lst if r["DUTY_SAFEDP_RACD"] == reason and r["FIRST_SAFEDP_DT"] >= "20160601"]
        nR = nB = 0
        for r in rr:
            f = d(r["FIRST_SAFEDP_DT"])
            lo, hi = (f - timedelta(days=150)).strftime("%Y%m%d"), (f + timedelta(days=5)).strftime("%Y%m%d")
            ks = {k for dt, k in bidx.get(r["SHOTN_ISIN"], ()) if lo <= dt <= hi}
            nR += "rights" in ks
            nB += ("bond" in ks and "rights" not in ks)
        link[reason] = {"rows(등록 2016-06~)": len(rr), "prior_rights_B": nR, "prior_bond_only_B": nB}
    o["k41_link"] = link
    o["k41_window_rows(반환 2023-06~2026-11 · 세 사유)"] = sum(1 for r in lst if r["DUTY_SAFEDP_RACD"] in ("모집(전매제한)", "최대주주(제3자배정)", "제3자배정유상증자") and "20230601" <= r["RETURN_DT"] <= "20261130")
    o["three_reason_rows_all"] = sum(1 for r in lst if r["DUTY_SAFEDP_RACD"] in ("모집(전매제한)", "최대주주(제3자배정)", "제3자배정유상증자"))
    # KIND(유가) 종료일 vs SEIBro 반환일 — 종목 단위
    def kind_rows(p):
        tx = p.read_bytes().decode("utf-8", "replace")
        res = []
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tx, flags=re.S):
            m = re.search(r"companysummary_open\('(\d+)'\)", tr)
            ds = re.findall(r'<td class="txc">(\d{4}-\d{2}-\d{2})</td>', tr)
            q = re.search(r'<td class="txr">([\d,]+)</td>', tr)
            dv = re.search(r"detailView\('\d+', '(\d{4}-\d{2}-\d{2})'\)", tr)
            if m and ds and q:
                res.append((m.group(1), ds[0].replace("-", ""), int(q.group(1).replace(",", "")), dv.group(1).replace("-", "") if dv else ""))
        return res
    kh = kind_rows(RAW / "kind_prtdepo_2016-01-01_2026-12-27_3000.html")
    kf = kind_rows(RAW / "kind_prtdepo___100.html")
    o["kind"] = {"hist_rows": len(kh), "hist_min_max": [min(x[1] for x in kh), max(x[1] for x in kh)], "future_rows": len(kf),
                 "future_min_max": [min(x[1] for x in kf), max(x[1] for x in kf)] if kf else None,
                 "shown_minus_detail_days": dict(Counter((d(x[1]) - d(x[3])).days for x in kh if x[3]))}
    sb = defaultdict(list)
    for r in rows:
        sb[r["SHOTN_ISIN"][:5]].append(r)
    diff = Counter(); nomatch = 0; qty_eq = 0; matched = 0; ex = []
    for code5, end, qty, _ in kh:
        if end > "20261215":
            continue
        cand = [r for r in sb.get(code5, ()) if abs((d(r["RETURN_DT"]) - d(end)).days) <= 14]
        if not cand:
            nomatch += 1
            continue
        matched += 1
        best = min(cand, key=lambda r: abs((d(r["RETURN_DT"]) - d(end)).days))
        dd = (d(best["RETURN_DT"]) - d(end)).days
        diff[dd] += 1
        tot = sum(int(r["RETURN_QTY"]) for r in cand if r["RETURN_DT"] == best["RETURN_DT"])
        qty_eq += (tot == qty)
        if len(ex) < 6 and dd != 0:
            ex.append({"code5": code5, "name": best["REP_SECN_NM"], "kind_end": end, "seibro_return": best["RETURN_DT"],
                       "kind_wd": d(end).weekday(), "sb_wd": d(best["RETURN_DT"]).weekday(), "kind_qty": qty, "sb_qty": tot})
    o["kind_vs_seibro"] = {"kind_rows_checked": matched + nomatch, "matched_within_14d": matched, "no_match": nomatch,
                           "return_minus_end_days": dict(sorted(diff.items())), "qty_equal": qty_eq, "examples": ex}
    out["offline"] = o
    save()
    print(json.dumps(o, ensure_ascii=False, indent=1, default=str))

if mode in ("web", "all"):
    from lockup_seibro import query
    import lockup_web
    w = {"seibro_used_before": lockup_web.counts()["seibro"]}
    def q(kind, d1, d2, start=1, end=30, dt_type="1"):
        nm = "v_%s_%s_%s_%s_%s_%s.xml" % (kind, dt_type, d1, d2, start, end)
        st, res, tx = query(kind, d1, d2, start, end, dt_type, name=nm)
        return st, res
    w["cnt_2017"] = q("cnt", "20170101", "20171231")
    w["cnt_2021"] = q("cnt", "20210101", "20211231")
    w["cnt_2016_20261227"] = q("cnt", "20160101", "20261227")
    st, h1 = q("list", "20170101", "20170630", 1, 100000)
    st2, h2 = q("list", "20170701", "20171231", 1, 100000)
    w["list_2017_h1_h2"] = [st, len(h1), st2, len(h2), len(h1) + len(h2)]
    y17 = [r for r in rows if r["RETURN_DT"][:4] == "2017"]
    key = lambda r: tuple(sorted(r.items()))
    w["list_2017_halves_equal_year_multiset"] = Counter(map(key, h1 + h2)) == Counter(map(key, y17))
    st, fut = q("list", "20270101", "20270630", 1, 100000)
    w["future_20270101_20270630"] = [st, len(fut)]
    w["cnt_reg_2016_20261227"] = q("cnt", "20160101", "20261227", dt_type="0")
    w["seibro_used_after"] = lockup_web.counts()["seibro"]
    out["web"] = w
    save()
    print(json.dumps(w, ensure_ascii=False, indent=1, default=str))

if mode in ("dart", "all"):
    os.environ["KR_DART_TAG"] = "verify_lockup"
    os.environ["KR_DART_BUDGET"] = "70"
    import kr_dart
    dres = {"samples": []}
    cc = {}
    for sc, c, nm in con.execute("select stock_code, corp_code, corp_name from filing_index where stock_code<>'' group by stock_code"):
        cc[sc] = (c, nm)
    # 2016~2017 IPO 표본: 사유 '상장주선인(국내기업)' · 등록일 2016-01~2017-06 · 실측자가 안 본 해
    cand = sorted({(r["SHOTN_ISIN"], r["FIRST_SAFEDP_DT"]) for r in lst
                   if r["DUTY_SAFEDP_RACD"] == "상장주선인(국내기업)" and "20160101" <= r["FIRST_SAFEDP_DT"] <= "20170630" and r["SHOTN_ISIN"] in cc})
    seen = set(); pick = []
    for c, f in cand[::max(1, len(cand) // 14)]:
        if c not in seen:
            seen.add(c); pick.append((c, f))
    dres["ipo_candidates"] = len(cand)
    try:
        for c, f in pick[:9]:
            corp, nm = cc[c]
            fd = d(f)
            js = kr_dart.api("list", corp_code=corp, bgn_de=(fd - timedelta(days=90)).strftime("%Y%m%d"),
                             end_de=(fd + timedelta(days=40)).strftime("%Y%m%d"), pblntf_ty="C", page_no=1, page_count=100)
            fl = js.get("list", []) or []
            titles = [(x["rcept_no"], x["report_nm"].strip(), x["rcept_dt"]) for x in fl]
            rep = [t for t in titles if "증권발행실적보고서" in t[1]]
            s = {"code": c, "name": nm, "seibro_first_safedp": f, "status": js.get("status"), "C_titles": [t[1] + "@" + t[2] for t in titles][:12],
                 "report": None}
            if rep:
                rno = rep[0][0]
                files = kr_dart.document(rno)
                txt = " ".join(files.values())
                plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", txt))
                idx = [m.start() for m in re.finditer(r"의무보유|보호예수|확약", plain)]
                snip = plain[max(0, idx[0] - 100): idx[0] + 900] if idx else ""
                s["report"] = {"rcept_no": rno, "rcept_dt": rep[0][2], "len": len(plain), "kw_hits": len(idx), "snippet": snip,
                               "sb_returns": sorted({(r["RETURN_DT"], r["RETURN_QTY"], r["DUTY_SAFEDP_RACD"]) for r in lst if r["SHOTN_ISIN"] == c})[:8]}
            dres["samples"].append(s)
            save()
    except kr_dart.BudgetError as e:
        dres["budget_stop"] = str(e)
    dres["dart_used"] = kr_dart.used()
    out["dart"] = dres
    save()
    print(json.dumps(dres, ensure_ascii=False, indent=1, default=str))
