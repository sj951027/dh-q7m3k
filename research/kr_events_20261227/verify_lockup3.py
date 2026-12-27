# -*- coding: utf-8 -*-
"""verify_lockup3.py — 보충 2: (a) 최대주주 사유의 기준일을 '상장일 대용(상장주선인 등록일)'로 바꾸면 규칙이 맞는가(호출 0)
(b) IPO 증권발행실적보고서 확약 표가 언제부터 있는가 — 2017-07~2019 표본 6건(DART 12건 이하 · tag verify_lockup)."""
import os, sys, re, json, sqlite3, calendar
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
RAW = HERE / "raw" / "lockup"
OUT = HERE / "out_verify_lockup.json"
out = json.loads(OUT.read_text(encoding="utf-8"))


def parse_xml(tx):
    return [{ch.tag: ch.attrib.get("value", "") for ch in res} for res in ET.fromstring(tx.strip()).iter("result") if len(res)]


def d(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def addm(dt, m):
    y = dt.year + (dt.month - 1 + m) // 12
    mo = (dt.month - 1 + m) % 12 + 1
    return date(y, mo, min(dt.day, calendar.monthrange(y, mo)[1]))


rows = []
for p in sorted(RAW.glob("sb_list_1_20[12]*_1_100000.xml")):
    if "20261228" not in p.name:
        rows += parse_xml(p.read_text(encoding="utf-8"))
lst = [r for r in rows if r["CALTOT_MART_TPCD"] in ("유가증권시장", "코스닥시장")]
o = {}
ipo = {}
for r in lst:
    if r["DUTY_SAFEDP_RACD"] == "상장주선인(국내기업)":
        c = r["SHOTN_ISIN"]
        ipo[c] = min(ipo.get(c, "99999999"), r["FIRST_SAFEDP_DT"])
res = {}
for reason in ("최대주주(코스닥)", "최대주주(기술성장기업)", "벤처금융", "기관투자가", "자발적보호예수", "최대주주(상장)"):
    rr = [r for r in lst if r["DUTY_SAFEDP_RACD"] == reason and r["SHOTN_ISIN"] in ipo]
    n_all = sum(1 for r in lst if r["DUTY_SAFEDP_RACD"] == reason)
    def hit(r, base, tol=3, months=(1, 3, 6, 12, 24, 36)):
        return any(abs((d(r["RETURN_DT"]) - addm(d(base), m)).days) <= tol for m in months)
    res[reason] = {"rows_all": n_all, "rows_with_ipo_proxy": len(rr),
                   "hit_by_registration_date": sum(hit(r, r["FIRST_SAFEDP_DT"]) for r in rr),
                   "hit_by_listing_proxy": sum(hit(r, ipo[r["SHOTN_ISIN"]]) for r in rr),
                   "hit_by_listing_proxy_incl_15d_2m_18m_30m_60m": sum(
                       hit(r, ipo[r["SHOTN_ISIN"]], 3, (1, 2, 3, 6, 12, 18, 24, 30, 36, 60)) or abs((d(r["RETURN_DT"]) - d(ipo[r["SHOTN_ISIN"]])).days - 15) <= 3 for r in rr),
                   "registered_before_listing_proxy": sum(1 for r in rr if r["FIRST_SAFEDP_DT"] < ipo[r["SHOTN_ISIN"]])}
o["rule_with_listing_proxy"] = res
out["extra2"] = o
OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print(json.dumps(o, ensure_ascii=False, indent=1))

if len(sys.argv) > 1 and sys.argv[1] == "dart":
    os.environ["KR_DART_TAG"] = "verify_lockup"
    os.environ["KR_DART_BUDGET"] = "70"
    import kr_dart
    con = sqlite3.connect("file:%s?mode=ro" % (HERE / "kr_events_pilot.db").as_posix(), uri=True)
    cc = {sc: (c, nm) for sc, c, nm in con.execute("select stock_code, corp_code, corp_name from filing_index where stock_code<>'' group by stock_code")}
    done = {s["code"] for s in out["dart"]["samples"]}
    cand = sorted((f, c) for c, f in ipo.items() if "20170701" <= f <= "20191231" and c in cc and c not in done)
    pick = cand[::max(1, len(cand) // 6)][:6]
    ds = []
    try:
        for f, c in pick:
            corp, nm = cc[c]
            fd = d(f)
            js = kr_dart.api("list", corp_code=corp, bgn_de=(fd - timedelta(days=90)).strftime("%Y%m%d"),
                             end_de=(fd + timedelta(days=40)).strftime("%Y%m%d"), pblntf_ty="C", page_no=1, page_count=100)
            rep = [x for x in (js.get("list") or []) if "증권발행실적보고서" in x["report_nm"]]
            s = {"code": c, "name": nm, "first_safedp": f, "report_dt": None, "table": ""}
            if rep:
                files = kr_dart.document(rep[0]["rcept_no"])
                plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", " ".join(files.values())))
                m = re.search(r"(의무보유|보호예수)[^.]{0,20}확약.{0,260}", plain)
                s.update(report_dt=rep[0]["rcept_dt"], rcept_no=rep[0]["rcept_no"], report_nm=rep[0]["report_nm"].strip(),
                         table=m.group(0) if m else "", listing=(re.search(r"상장일[^&]{0,40}", plain) or [""])[0])
            ds.append(s)
    except kr_dart.BudgetError as e:
        o["budget_stop"] = str(e)
    o["dart_samples_2017h2_2019"] = ds
    o["dart_used"] = kr_dart.used()
    out["extra2"] = o
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps(ds, ensure_ascii=False, indent=1), o["dart_used"])
