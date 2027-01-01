# -*- coding: utf-8 -*-
"""목록 한 줄 + 본문 zip → 정규화 결과. 네트워크를 부르지 않는다(받기는 부르는 쪽 몫)."""
from . import PARSER_VER, ParseError, dilution, insider, titles
from .chain import available_date
from .doc import read_zip

_DIL = {"PAID_IN": dilution.parse_paid_in, "PAID_BONUS_MIX": dilution.parse_paid_in, "CB": dilution.parse_cb,
        "BW": lambda *a: dilution.parse_cb(*a, instrument="BW"), "EB": lambda *a: dilution.parse_cb(*a, instrument="EB")}
_KRX = {"REPRICE": dilution.parse_reprice, "CONVERSION": dilution.parse_conversion,
        "WITHDRAWAL_NOTICE": dilution.parse_withdrawal}


def parse_filing(row, blob=None):
    """row: list.json 한 줄. status: PARSED · SKIPPED(본문이 필요 없는 종류) · FAILED(해석 실패 — 빈 결과로 넘기지 않는다)
    해석한 기록마다 available_date·parser_ver 를 달아 준다."""
    t = titles.classify(row.get("report_nm"), row.get("rm"))
    day = available_date(row.get("rcept_dt"), row["rcept_no"])
    out = dict(rcept_no=row["rcept_no"], title=t, parser_ver=PARSER_VER, corp_code=row.get("corp_code"), available_date=day,
               insider=None, insider_tx=[], dilution=[], error=None)
    if not t.needs_document:
        return dict(out, status="SKIPPED")
    try:
        if blob is None:
            raise ParseError("본문 없음")
        doc = read_zip(blob, row["rcept_no"])
        if t.kind in ("INSIDER", "MAJOR_HOLDER"):
            out["insider"], out["insider_tx"] = insider.parse_holder_document(doc, row["rcept_no"], day)
            recs = [out["insider"]]
        elif t.kind in _DIL:
            recs = out["dilution"] = [_DIL[t.kind](doc, row["rcept_no"], day)]
        else:
            recs = out["dilution"] = _KRX[t.kind](doc, row["rcept_no"], day, corp_code=row.get("corp_code"), title=row.get("report_nm"))
        if row.get("corp_code") and recs[0]["corp_code"] != row["corp_code"]:
            raise ParseError(f"목록과 본문의 회사가 다름: {row['corp_code']} ≠ {recs[0]['corp_code']}")
    except ParseError as e:
        return dict(out, status="FAILED", insider=None, insider_tx=[], dilution=[], error=str(e))
    for i, r in enumerate(recs, 1):
        r.update(available_date=day, parser_ver=PARSER_VER)
        if out["dilution"]:
            r["seq"] = i
        _check_correction(t, doc, r)
    for x in out["insider_tx"]:
        x.update(available_date=day, parser_ver=PARSER_VER, corp_code=out["insider"]["corp_code"])
        if "CORRECTION_MARK_WITHOUT_BLOCK" in out["insider"]["warnings"]:
            x["needs_review"], x["is_open_market_buy"] = True, False
    return dict(out, status="PARSED")


def _check_correction(t, doc, r):
    """제목은 정정인데 본문에서 정정 표시를 못 찾았으면 '새 공시'로 세지 않는다."""
    if t.correction in ("CONTENT", "TERMS") and not r["is_correction"]:
        r["is_correction"] = True
        if doc.kind == "krx":
            r["orig_first_filed"] = dilution._krx_first_date(doc)
        if r["orig_first_filed"] is None:
            r["warnings"].append("CORRECTION_MARK_WITHOUT_BLOCK")
            r["needs_review"] = True
        if r.get("action") == "NEW_ISSUE":
            r["action"] = "AMENDED_ISSUE"
    elif r["is_correction"] and not t.correction:
        r["warnings"].append("CORRECTION_BLOCK_WITHOUT_MARK")
