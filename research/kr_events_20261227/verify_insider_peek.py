# -*- coding: utf-8 -*-
"""verify_insider_peek.py — 캐시된 원문만 다시 읽어 눈으로 대조(DART 호출 없음)."""
import json, re, sys, os
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import probe_insider as P
os.environ["KR_DART_TAG"] = "verify_insider"; os.environ["KR_DART_BUDGET"] = "70"
RAW = HERE / "raw" / "verify_insider"
o = json.loads((HERE / "out_verify_insider.json").read_text(encoding="utf-8"))


def detail_tables(no):
    xml = "\n".join(json.loads((RAW / ("doc_%s.json" % no)).read_text(encoding="utf-8")).values())
    T = P.tables(xml)
    return xml, [t for t in T if any("보고사유" in "".join(r).replace(" ", "") and "변동일" in "".join(r) for r in t[:3])]


print("=== 칸 수가 8 이 아닌 자료 줄(7·9칸) / 합계 불일치 / 자유 서식 단가")
for r in o["docs"]:
    odd = [x for x in r["raw_rows"] if len(x) in (7, 9)]
    free = [x["price_raw"] for x in r["rows"] if x["reason"] == "장내매수" and not x["price_plain"]]
    if odd or not r["total_match"] or free:
        print(r["rcept_no"], r["corp"], "| odd:", odd, "| tot:", r["total_row_nums"], "sum", r["sum_delta"], "| free:", free)
        if not r["total_match"]:
            for x in r["raw_rows"]:
                print("     raw", x)
            for x in r["rows"]:
                print("     parsed", x["reason_raw"], x["chg_date"], x["kind"], x["before"], x["delta"], x["after"], x["price_raw"])

print("\n=== 눈 대조 6건: 원문 표의 줄(마지막 세부변동내역 표) vs 뽑은 값")
for no in ("20160122000078", "20170922000360", "20190418000469", "20200924000281", "20250918000289", "20170324001100"):
    r = next(x for x in o["docs"] if x["rcept_no"] == no)
    print("--", no, r["corp"], "접수", r["rcept_dt"], "head", {k: v for k, v in r["head"].items()})
    for x in r["raw_rows"]:
        print("   raw   ", x)
    for x in r["rows"]:
        print("   parsed", [x["reason_raw"], x["chg_date"], x["kind"], x["before"], x["delta"], x["after"], x["price"], x["note"]])

print("\n=== 정정 공시(표 여러 개): 표마다 줄")
for no in ("20160121000006", "20170323000582", "20180720000084", "20170920000307", "20160624000289"):
    xml, D = detail_tables(no)
    r = next(x for x in o["docs"] if x["rcept_no"] == no)
    print("--", no, r["corp"], "접수", r["rcept_dt"], "duty", r["head"].get("duty_date"), "표", len(D))
    # 정정 머리 표: '정정' 낱말 주변
    for m in list(re.finditer(r"정정\s*(전|후|사항|사유|일)", re.sub(r"<[^>]+>", " ", xml)))[:6]:
        s = re.sub(r"<[^>]+>", " ", xml)
        print("     ctx:", re.sub(r"\s+", " ", s[max(0, m.start() - 30): m.start() + 90]))
    for i, t in enumerate(D):
        for x in t:
            if len(x) >= 7 and P.to_date(x[1]):
                print("    표%d" % i, x)

print("\n=== 결제일 각주")
xml, _ = detail_tables("20160122000078")
s = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", xml))
for m in list(re.finditer("결제일", s))[:2]:
    print("  ", s[max(0, m.start() - 120): m.start() + 60])
xml, _ = detail_tables("20260319000773")
s = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", xml))
for m in list(re.finditer("결제일", s))[:1]:
    print("  2026:", s[max(0, m.start() - 120): m.start() + 60])

print("\n=== 지연 큰 문서: 보고의무발생일 → 접수 30일 초과")
for r in o["docs"]:
    if (r["lag_duty"] or 0) > 30:
        print("  ", r["rcept_no"], r["corp"], r["nm"][:6], "duty", r["head"].get("duty_date"), "접수", r["rcept_dt"], "lag", r["lag_duty"],
              [x["reason_raw"] for x in r["rows"]][:3])
print("\n=== 장내매수 문서 금액·보고자")
for r in o["docs"]:
    if r["clean_buy"]:
        print("  ", r["rcept_dt"], r["corp"], int(r["buy_amt"]), r["head"].get("exec_reg"), "|", r["head"].get("major_holder"), "|", r["head"].get("report_kind"), "| 매도줄", r["n_sell_rows"])
