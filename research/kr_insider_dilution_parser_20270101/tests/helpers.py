# -*- coding: utf-8 -*-
"""시험용 도구 — 가린 실물 표본을 zip 으로 싸고, 지어낸 공시를 실제와 같은 이름표로 만든다. 네트워크 0."""
import io
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOLD = json.loads((ROOT / "out" / "gold_blind.json").read_text(encoding="utf-8"))
ROWS = {r["rcept_no"]: r for r in json.loads((ROOT / "fixtures" / "listing.json").read_text(encoding="utf-8"))}
OOS_GOLD = json.loads((ROOT / "out" / "oos_gold.json").read_text(encoding="utf-8"))
OOS_ROWS = {r["rcept_no"]: r for r in json.loads((ROOT / "out" / "oos_sample.json").read_text(encoding="utf-8"))}


def zipped(text, name="x.xml", enc="utf-8", extra=()):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(name, text.encode(enc))
        for n, t in extra:
            z.writestr(n, t)
    return b.getvalue()


def sample(rcept_no):
    return ROWS.get(rcept_no) or OOS_ROWS[rcept_no], zipped((ROOT / "fixtures" / f"{rcept_no}.xml").read_text(encoding="utf-8"), f"{rcept_no}.xml")


def td(code, text, value=None):
    return f'<TU AUNIT="{code}" AUNITVALUE="{value}">{text}</TU>' if value else f'<TE ACODE="{code}">{text}</TE>'


def correction(first, body=""):
    return (f"<LIBRARY><CORRECTION><TABLE><TR><TD>2. 정정대상 공시서류의 최초제출일 :</TD><TD>{first}</TD></TR></TABLE>"
            f"{body}</CORRECTION></LIBRARY>") if first else ""


def d002(rows, first=None, corr_body="", net=None, name="홍길동", idno="123456", corp="00000001"):
    """rows: (사유, 변동일, 종류, 전, 증감, 후, 단가, 비고)"""
    trs = "".join("<TR>" + td("RPT_RSN", r[0], "99") + td("MDF_DM", r[1], r[1].replace("-", "")) + td("STR_KND", r[2], "1")
                  + td("BFR_STK_CNT", r[3]) + td("MDF_STK_CNT", r[4]) + td("AFR_STK_CNT", r[5]) + td("ACI_AMT2", r[6])
                  + td("RMK", r[7]) + "</TR>" for r in rows)
    return (f'<DOCUMENT><DOCUMENT-NAME ACODE="00634">소유상황보고서</DOCUMENT-NAME><COMPANY-NAME AREGCIK="{corp}">가나</COMPANY-NAME>'
            f'<BODY>{correction(first, corr_body)}<TABLE-GROUP ACLASS="IFR_NM"><TABLE><TR>{td("IFR_NM", name)}{td("IFR_ID2", idno)}</TR></TABLE></TABLE-GROUP>'
            f'<TABLE-GROUP ACLASS="BFR_PS_CNT"><TABLE><TR>{td("MDF_UN_CNT", net if net is not None else "-")}</TR></TABLE></TABLE-GROUP>'
            f'<TABLE-GROUP ACLASS="RPT_RSN"><TABLE>{trs}</TABLE></TABLE-GROUP></BODY></DOCUMENT>')


def d001(rows, name="홍길동", idno="123456", corp="00000001"):
    trs = "".join("<TR>" + td("SPC_NM", name) + td("SPC_ID2", idno) + td("MDF_DT", r[1], r[1].replace("-", "")) + td("HLD_MTH", r[0], "99")
                  + td("STK_KND", r[2], "1") + td("BFR_MDF_CNT", r[3]) + td("MDF_SDK_CNT", r[4]) + td("AFR_MDF_CNT", r[5])
                  + td("HLD_UNT_PRJ", r[6]) + "</TR>" for r in rows)
    return (f'<DOCUMENT><DOCUMENT-NAME ACODE="00636">대량보유</DOCUMENT-NAME><COMPANY-NAME AREGCIK="{corp}">가나</COMPANY-NAME><BODY>'
            f'<TABLE-GROUP ACLASS="RPT_DST1"><TABLE><TR>{td("IFR_NM", name)}{td("IFR_ID", idno)}</TR></TABLE></TABLE-GROUP>'
            f'<TABLE-GROUP ACLASS="HLD_MTH"><TABLE>{trs}</TABLE></TABLE-GROUP></BODY></DOCUMENT>')


def paid_in(shares, before="1,000,000", price="500", op="-", first=None, corr_body="", allottee="-", corp="00000001"):
    return (f'<DOCUMENT><DOCUMENT-NAME ACODE="11306">유상증자결정</DOCUMENT-NAME><COMPANY-NAME AREGCIK="{corp}">가나</COMPANY-NAME><BODY>'
            f'{correction(first, corr_body)}<TABLE-GROUP ACLASS="CST_CNT"><TABLE><TR>{td("CST_CNT", shares)}{td("BFR_CST_CNT", before)}'
            f'{td("FND_USE2", op)}{td("CI_MTH", "제3자배정증자", "6")}</TR></TABLE></TABLE-GROUP><TABLE><TR>{td("CST_ISS_VAL", price)}</TR></TABLE>'
            f'<TABLE-GROUP ACLASS="THD_ASN_LST"><TABLE><TR>{td("PART", allottee)}</TR></TABLE></TABLE-GROUP></BODY></DOCUMENT>')


def cb(series="1", shares="100,000", price="1,000", face="100,000,000", first=None, corr_body="", corp="00000001", form="11324"):
    return (f'<DOCUMENT><DOCUMENT-NAME ACODE="{form}">전환사채권 발행결정</DOCUMENT-NAME><COMPANY-NAME AREGCIK="{corp}">가나</COMPANY-NAME><BODY>'
            f'{correction(first, corr_body)}<TABLE-GROUP ACLASS="CB_PUB"><TABLE><TR>{td("SEQ_NO", series)}{td("DNM_SUM", face)}'
            f'{td("EXE_PRC", price)}{td("STK_CNT", shares)}</TR></TABLE></TABLE-GROUP></BODY></DOCUMENT>')


def row(no, name, day=None, corp="00000001", rm=""):
    return dict(rcept_no=no, rcept_dt=day or no[:8], report_nm=name, rm=rm, corp_code=corp, corp_cls="K", stock_code="000000")
