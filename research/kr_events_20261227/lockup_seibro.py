# -*- coding: utf-8 -*-
"""lockup_seibro.py — SEIBro '의무보호예수/반환정보'(BIP_CNTS01045V) 화면이 쓰는 내부 요청 재현(로그인 없음).
query(kind, d1, d2, start, end, dt_type) -> (status, rows|cnt, raw)
  kind='list' -> dutySafeBuySkedulPListEL1 · kind='cnt' -> dutySafeBuySkedulListCntEL1
  dt_type '1' = 반환일 기준 · '0' = 등록(예탁)일 기준
"""
import re, sys
sys.path.insert(0, r"C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/research/kr_events_20261227")
from lockup_web import fetch

URL = "https://seibro.or.kr/websquare/engine/proworks/callServletService.jsp"
REF = "https://seibro.or.kr/websquare/control.jsp?w2xPath=/IPORTAL/user/company/BIP_CNTS01045V.xml&menuNo=41"
TASK = "ksd.safe.bip.cnts.Company.process.DutySafedpAdepoPTask"
COLS = ["SHOTN_ISIN", "REP_SECN_NM", "SECN_KACD", "ISSU_FORM", "CALTOT_MART_TPCD", "FIRST_SAFEDP_DT",
        "ORG_NRETURN_QTY", "RETURN_DT", "RETURN_QTY", "NRETURN_QTY", "DUTY_SAFEDP_RACD", "ISSU_QTY"]


def body(action, d1, d2, start, end, dt_type="1", mart="", issu_type=""):
    f = [("ISSUCO_CUSTNO", ""), ("CALTOT_MART_TPCD", mart), ("DT_TYPE_0", "1" if dt_type == "0" else ""),
         ("DT_TYPE_1", "1" if dt_type == "1" else ""), ("DT_TYPE", dt_type), ("ISSU_TYPE", issu_type),
         ("FIRST_SAFEDP_DT1", d1), ("FIRST_SAFEDP_DT2", d2), ("RETURN_DT1", d1), ("RETURN_DT2", d2),
         ("START_PAGE", str(start)), ("END_PAGE", str(end)), ("MENU_NO", "41")]
    inner = "".join('<%s value="%s"/>' % kv for kv in f)
    return ('<reqParam action="%s" task="%s">%s</reqParam>' % (action, TASK, inner)).encode("utf-8")


def parse_rows(tx):
    rows = []
    for blk in re.findall(r"<result>(.*?)</result>", tx, flags=re.S):
        rows.append(dict(re.findall(r'<([A-Z0-9_]+)\s+value="([^"]*)"', blk)))
    return rows


def query(kind, d1, d2, start=1, end=30, dt_type="1", name=None, **kw):
    action = "dutySafeBuySkedulPListEL1" if kind == "list" else "dutySafeBuySkedulListCntEL1"
    name = name or "sb_%s_%s_%s_%s_%s_%s.xml" % (kind, dt_type, d1, d2, start, end)
    st, tx = fetch(URL, name, method="POST", data=body(action, d1, d2, start, end, dt_type, **kw),
                   headers={"Content-Type": "application/xml; charset=UTF-8", "Referer": REF,
                            "Accept": "application/xml"}, enc="utf-8")
    rows = parse_rows(tx)
    if kind == "cnt":
        m = re.search(r'LIST_CNT\s+value="(\d+)"', tx)
        return st, (int(m.group(1)) if m else None), tx
    return st, rows, tx
