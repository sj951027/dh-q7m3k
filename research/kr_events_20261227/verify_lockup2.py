# -*- coding: utf-8 -*-
"""verify_lockup2.py — verify_lockup 보충(웹·DART 호출 0): DART 표본 요약 · 반환 뒤 다시 넣기(되넣기) 의심 · 엔티티(&amp;) · 반기 대조."""
import json, re, sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw" / "lockup"
OUT = HERE / "out_verify_lockup.json"
out = json.loads(OUT.read_text(encoding="utf-8"))


def parse_xml(tx):
    return [{ch.tag: ch.attrib.get("value", "") for ch in res} for res in ET.fromstring(tx.strip()).iter("result") if len(res)]


def d(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


rows = []
for p in sorted(RAW.glob("sb_list_1_20[12]*_1_100000.xml")):
    if "20261228" not in p.name:
        rows += parse_xml(p.read_text(encoding="utf-8"))
LISTED = ("유가증권시장", "코스닥시장")
lst = [r for r in rows if r["CALTOT_MART_TPCD"] in LISTED]
o = {}
# 1) DART 표본 요약
ds = []
for s in out["dart"]["samples"]:
    rep = s.get("report") or {}
    sn = rep.get("snippet", "")
    m = re.search(r"의무보유\s*확약.{0,300}", sn)
    ds.append({"name": s["name"], "code": s["code"], "first_safedp": s["seibro_first_safedp"], "report_dt": rep.get("rcept_dt"),
               "rcept_no": rep.get("rcept_no"), "kw_hits": rep.get("kw_hits"), "table": (m.group(0)[:230] if m else ""),
               "n_C_titles": len(s["C_titles"]), "amend_titles": sum(1 for t in s["C_titles"] if t.startswith("[")),
               "listing_note": (re.search(r"상장일[^&]{0,40}", sn) or [""])[0] if sn else "",
               "sb_first3": rep.get("sb_returns", [])[:3]})
o["dart_summary"] = ds
o["dart_used"] = out["dart"].get("dart_used")
# 2) 반기 대조(같은 파서로)
h = []
for nm in ("v_list_1_20170101_20170630_1_100000.xml", "v_list_1_20170701_20171231_1_100000.xml"):
    h += parse_xml((RAW / nm).read_text(encoding="utf-8"))
key = lambda r: tuple(sorted(r.items()))
o["halves_equal_year_2017(same parser)"] = Counter(map(key, h)) == Counter(map(key, [r for r in rows if r["RETURN_DT"][:4] == "2017"]))
# 3) 엔티티: 정규식 파서(실측자)는 &amp; 를 풀지 않는다
raw_amp = 0
for p in sorted(RAW.glob("sb_list_1_20[12]*_1_100000.xml")):
    if "20261228" not in p.name:
        raw_amp += len(re.findall(r"<result>(?:(?!</result>).)*&(?:amp|lt|gt|quot|apos|#\d+);(?:(?!</result>).)*</result>", p.read_text(encoding="utf-8"), flags=re.S))
o["rows_with_xml_entity"] = raw_amp
o["rows_with_amp_in_name(listed)"] = sum(1 for r in lst if "&" in r["REP_SECN_NM"])
o["amp_name_examples"] = sorted({r["REP_SECN_NM"] for r in lst if "&" in r["REP_SECN_NM"]})[:8]
# 4) 영문자 섞인 코드
nn = [r for r in rows if not r["SHOTN_ISIN"].isdigit()]
o["nonnumeric_code_rows"] = {"all": len(nn), "by_market": dict(Counter(r["CALTOT_MART_TPCD"] for r in nn)),
                             "listed_examples": sorted({(r["SHOTN_ISIN"], r["REP_SECN_NM"], r["SECN_KACD"]) for r in nn if r["CALTOT_MART_TPCD"] in LISTED})[:6]}
# 5) 되넣기 의심: 반환일 앞 1일~뒤 5일 사이에 같은 종목·같은 사유의 새 등록(FIRST_SAFEDP_DT)이 있는 반환
regs = defaultdict(set)
for r in rows:
    regs[(r["SHOTN_ISIN"], r["DUTY_SAFEDP_RACD"])].add(r["FIRST_SAFEDP_DT"])
ev_all = set(); ev_re = set(); rows_re = 0
by_reason = Counter(); by_reason_all = Counter()
for r in lst:
    if r["SECN_KACD"] != "보통주":
        continue
    k = (r["SHOTN_ISIN"], r["RETURN_DT"])
    ev_all.add(k)
    by_reason_all[r["DUTY_SAFEDP_RACD"]] += 1
    t = d(r["RETURN_DT"])
    win = {(t + timedelta(days=i)).strftime("%Y%m%d") for i in range(-1, 6)}
    if any(x in win and x != r["FIRST_SAFEDP_DT"] for x in regs[(r["SHOTN_ISIN"], r["DUTY_SAFEDP_RACD"])]):
        ev_re.add(k); rows_re += 1; by_reason[r["DUTY_SAFEDP_RACD"]] += 1
o["redeposit_suspect"] = {"events_all": len(ev_all), "events_suspect": len(ev_re), "rows_suspect": rows_re,
                          "by_reason_top": [(k, v, by_reason_all[k]) for k, v in by_reason.most_common(8)],
                          "by_year": dict(sorted(Counter(k[1][:4] for k in ev_re).items()))}
o["example_002800"] = [(r["FIRST_SAFEDP_DT"], r["RETURN_DT"], r["RETURN_QTY"], r["NRETURN_QTY"], r["DUTY_SAFEDP_RACD"], r["ISSU_QTY"])
                       for r in sorted(rows, key=lambda r: r["RETURN_DT"]) if r["SHOTN_ISIN"] == "002800"]
# 6) 상폐 회사 누락 어림에서 코넥스 섞임 가늠: E 회사 가운데 거래소공시 제목에 '코넥스'가 한 번이라도 있는 종목 수는 못 가림 -> 생략(주의로만)
out["extra"] = o
OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print(json.dumps(o, ensure_ascii=False, indent=1, default=str))
