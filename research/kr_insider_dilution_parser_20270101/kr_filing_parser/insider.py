# -*- coding: utf-8 -*-
"""① 임원·주요주주 소유상황보고서(D002, 서식 00634) · 대량보유상황보고서(D001, 00636 일반 · 00637 약식) — Form 4 에 대응.

Form 4 의 거래 코드(P·S·A·M·G …)에 해당하는 것이 '보고사유'·'취득/처분방법' 글자다. 그 글자로만 가른다.
elestock·majorstock JSON 은 사유가 없는 요약이라 '무슨 거래인가'를 말하지 못한다 → econ_class=UNKNOWN 으로만 적는다.
"""
import datetime as dt
import hashlib
import re

from . import ParseError
from .doc import cell_date, num, squash, ymd

FORM_D002 = {"00634"}
FORM_D001 = {"00636", "00637"}

# (정규식, 부호 조건, 분류) — 공백과 (+)/(-) 를 뗀 글자에 위에서부터 처음 맞는 것. 부호 None = 상관없음.
# '장내매수'·'장내매도' 만 글자가 통째로 같아야 한다(시간외·신용 같은 변형을 시장 매수로 세지 않으려고).
REASONS = [
    (r"^장내매수$", +1, "OPEN_MARKET_BUY"),
    (r"^장내매도$", -1, "OPEN_MARKET_SELL"),
    (r"장내매(수|도)", None, "UNKNOWN"),                                  # '특별관계자장내매도' 처럼 다른 말이 붙은 것
    (r"재산분할|이혼|실명전환|명의", None, "OTHER"),                       # 사람 사이·이름만 옮긴 것
    (r"(주식매수선택권|스톡옵션).*(부여|취소|소멸|포기|철회)", None, "OPTION_RIGHT_CHANGE"),
    (r"(주식매수선택권|스톡옵션).*행사", -1, "OPTION_RIGHT_CHANGE"),       # 권리가 쓰여 없어진 줄(주식은 다른 줄로 늘어난다)
    (r"(주식매수선택권|스톡옵션).*행사", +1, "OPTION_EXERCISE"),
    (r"주식매수선택권|스톡옵션", None, "OPTION_RIGHT_CHANGE"),
    (r"^주식매수청구권.*행사$", +1, "OPTION_EXERCISE"),   # 실물(에이비엘바이오 2025-09): 주식이 '늘면' 청구권(회사에 파는 권리)일 수 없다 — 선택권을 잘못 적은 것
    (r"상속|^유증$|유증받", None, "INHERITANCE"),
    (r"유증.*(참여|청약)|배정유증|유상신주|유상증자|실권주|^신주인수$|일반공모|제3자배정|출자전환|현물출자", +1, "NEW_SHARE_SUBSCRIPTION"),
    (r"(증여|수증).*(취소|반환|해제)", None, "OTHER"),
    (r"증여|수증", +1, "GIFT_IN"),
    (r"증여", -1, "GIFT_OUT"),
    (r"상여|성과급|성과보수|양도제한|주식보상", None, "STOCK_AWARD"),
    (r"(사채|CB|BW|EB).*(매수선택권|매수청구권|콜옵션)", +1, "CB_BW_ACQUISITION"),
    (r"(사채|CB|BW|EB).*(매수선택권|매도청구권|콜옵션)", -1, "CB_BW_DISPOSAL"),
    (r"(전환사채|신주인수권부사채|교환사채|CB|BW|EB)(권)?.*(전환|행사)", None, "CONVERSION"),
    (r"(CB|BW|EB|전환사채|신주인수권부사채|교환사채)(권)?.*(인수|취득|매수|양수)", +1, "CB_BW_ACQUISITION"),
    (r"(CB|BW|EB|전환사채|신주인수권부사채|교환사채)(권)?.*(매도|상환|처분|양도)", -1, "CB_BW_DISPOSAL"),
    (r"전환권|전환청구|전환등|신주인수권.*행사|교환권|교환청구", None, "CONVERSION"),
    (r"무상신주|무상증자|주식배당", None, "BONUS_OR_DIVIDEND"),
    (r"감자|병합|분할|합병|주식교환|주식이전|액면", None, "CORPORATE_ACTION"),
    (r"^(장외|시간외|블[록럭]딜|공개매수).*(매수|취득)|^공개매수$|^(장외|시간외)(대량)?매매$|^블[록럭]딜$", +1, "OFF_MARKET_BUY"),
    (r"^(장외|시간외|블[록럭]딜|공개매수).*(매도|처분|청약|응모)|^공개매수$|^(장외|시간외)(대량)?매매$|^블[록럭]딜$", -1, "OFF_MARKET_SELL"),
    (r"담보권?실행|담보.*(처분|매도|매각)|반대매매", -1, "FORCED_DISPOSAL"),
    (r"담보권?실행|대물변제", None, "OTHER"),
    (r"대차|대여|차입|담보|질권|신탁", None, "PLEDGE_OR_LOAN"),
    (r"선임|퇴임|사임|퇴직|특별관계|공동보유|신규(보고|상장|주요주주)|관계(해소|변경)", None, "STATUS_CHANGE"),
]
_STOCK = re.compile(r"보통주|우선주|의결권\s*있는\s*주식|종류주")
_NOT_STOCK = re.compile(r"신주인수권|사채|증서|예탁|워런트|옵션|파생|^기타$")
# 비고: '장내매수' 줄은 아래의 해 없는 말로만 된 비고일 때만 확정한다 — 모르는 말이 있으면 사람이 본다(금지어 목록은 늘 빠지는 말이 생긴다)
_RMK_HARMLESS = re.compile(r"(장내|추가|매수|취득|결제일?|체결일?|기준|자기자금|본인자금|평균|단가|가중|보통주|우선주|[\d.,:/~\-−–년월일원]|\(|\))+")
_RMK_FOOTNOTE = re.compile(r"[(*※]*주?\)?\d{0,2}\)?|.*(각주|주석|참[조고]).*|.*주\)?\d{1,2}\)?")
# '장내매도' 줄의 비고는 판 까닭·주식의 출처를 적은 것이 흔하다 → 파는 방법이 시장이 아니었다는 말만 본다
_RMK_SELL_CONFLICT = re.compile(r"시간외|장외|블[록럭]|대량매매|반대매매|담보권|정정|착오|실명|명의")
_FOOTNOTE = re.compile(r"\(?\s*주\s*(?:\)\s*\d{1,2}(?![\d,])|\d{1,2}\s*\))\s*\)?(?:\s*참[조고])?|^\*+\d*$")


def _remark_flag(cls, remark):
    r = re.sub(r"\s+", "", remark or "")
    if re.fullmatch(r"[-−–]*", r):
        return None
    if cls == "OPEN_MARKET_SELL":
        return "REMARK_CONFLICT" if _RMK_SELL_CONFLICT.search(r) else None
    if _RMK_FOOTNOTE.fullmatch(r):
        return "REMARK_FOOTNOTE"
    return None if _RMK_HARMLESS.fullmatch(r) else "REMARK_CONFLICT"


def security_kind(text):
    """주식인가 → True·False, 못 알아보면 None."""
    if _NOT_STOCK.search(text or ""):
        return False
    return True if _STOCK.search(text or "") else None


def classify_reason(label, delta=None):
    """보고사유 글자 → (분류, 깃발들). 못 가르면 UNKNOWN — 비슷한 말로 추측하지 않는다."""
    s = re.sub(r"\s+", "", label or "")
    m = re.search(r"\(([+\-−–])\)$", s)
    sign = None if not m else (1 if m.group(1) == "+" else -1)
    base = s[:m.start()] if m else s
    flags = []
    if delta and sign and (delta > 0) != (sign > 0):
        flags.append("SIGN_CONFLICT")
    eff = sign or (0 if not delta else (1 if delta > 0 else -1))
    for pat, need, cls in REASONS:
        if re.search(pat, base) and (need is None or need == eff):
            return cls, flags + (["UNKNOWN_REASON"] if cls == "UNKNOWN" else [])
    return "UNKNOWN", flags + ["UNKNOWN_REASON"]


_N = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_PRICE = re.compile(rf"^(?:처분|취득|매수|매도|평균|평균단가|단가)?\s*(?P<out>{_N})?\s*원?\s*(?:\(\s*(?P<in>{_N}|[-−–])?\s*원?\s*\))?$")


def unit_price(text, is_stock=True):
    """단가 칸 → (단가, 행사·전환가액, 깃발).
    서식 각주: 주식이 아닌 증권은 괄호 '밖'이 행사(전환)가액, 괄호 '안'이 그 증권의 매매단가다.
    '처분(370)' · '2,500 ( - )' 처럼 실제로 나온 꼴만 읽고, 모르는 글자가 섞이면 값을 만들지 않는다."""
    s = squash(text)
    t = squash(_FOOTNOTE.sub(" ", s))
    if re.fullmatch(r"[-−–\s]*", t):
        return None, None, ("PRICE_FOOTNOTE" if t != s else None)
    if re.search(r"[$€¥£]|USD|EUR|JPY|CNY|HKD|달러|엔|위안|유로|円|元", t, re.I):
        return None, None, "PRICE_FOREIGN_CURRENCY"
    m = _PRICE.match(t)
    if not m or not (m.group("out") or m.group("in")):
        return None, None, "PRICE_UNREADABLE"

    def val(x):
        if not x or not x[0].isdigit():
            return None
        v = float(x.replace(",", ""))
        return int(v) if v == int(v) else v
    out, inn = val(m.group("out")), val(m.group("in"))
    if is_stock is False:
        return inn, out, None
    if out is not None and inn is not None:
        return None, None, "PRICE_MULTIPLE"
    return (out if out is not None else inn), None, None


def person_key(name, idno):
    """보고자 식별 — 이름·생년월일(사업자번호)은 저장하지 않고 지문만 남긴다. 두 서식에서 같은 사람이면 같은 값."""
    n = re.sub(r"주식회사|유한회사|\(주\)|㈜|\(유\)|[\s.,()]", "", name or "").upper()
    d = re.sub(r"\D", "", idno or "")
    if not n:
        return None
    return hashlib.sha256(f"v1|{n}|{d}".encode()).hexdigest()[:16]


class _Row:
    """표 한 줄을 이름표로 읽는다. 숫자를 못 읽으면 경고로 남기고 None."""

    def __init__(self, cells, warn):
        self.c, self.warn = {x.code: x for x in cells if x.code}, warn

    def text(self, k):
        t = self.c[k].text if k in self.c else ""
        return None if re.fullmatch(r"[-−–\s]*", t) else t

    def num(self, k):
        if k not in self.c:
            return None
        try:
            return num(self.c[k].text)
        except ValueError as e:
            self.warn.append(f"BAD_NUMBER:{k}:{e}")
            return None

    def date(self, k):
        d, clash = cell_date(self.c.get(k))
        if clash:
            self.warn.append(f"DATE_MISMATCH:{k}")
        return d


def _days(a, b):
    return (dt.datetime.strptime(a, "%Y%m%d") - dt.datetime.strptime(b, "%Y%m%d")).days


# 이 가운데 하나라도 있으면 '장내매수'로 확정하지 않고 사람에게 넘긴다
BLOCKING = {"SIGN_CONFLICT", "REMARK_CONFLICT", "REMARK_FOOTNOTE", "ARITHMETIC_MISMATCH", "NO_DELTA", "NO_EVENT_DATE",
            "EVENT_DATE_IMPLAUSIBLE", "NO_PERSON", "UNKNOWN_SECURITY"}


def _tx(rcept_no, seq, form, label, delta, before, after, price_text, security, event_date, person, filing_dt,
        remark=None, plan_date=None, since=None):
    cls, flags = classify_reason(label, delta)
    if cls == "UNKNOWN" and re.fullmatch(r"기타(\([+\-−–]\))?", re.sub(r"\s+", "", label or "")) and not re.fullmatch(r"[-−–\s]*", remark or ""):
        # 사유가 '기타'면 까닭은 비고에 있다(실물 SK리츠 2026-11: 대여주식상환 · ETF설정). 비고로 시장 매매라고 하지는 않는다
        by_remark = classify_reason(remark, delta)[0]
        cls, flags = ("OTHER" if by_remark in ("UNKNOWN", "OPEN_MARKET_BUY", "OPEN_MARKET_SELL") else by_remark), ["REASON_FROM_REMARK"]
    market = cls in ("OPEN_MARKET_BUY", "OPEN_MARKET_SELL")
    stock = security_kind(security)
    price, conv, pf = unit_price(price_text, stock)
    if pf:
        flags.append(pf)
    if person is None:
        flags.append("NO_PERSON")
    if delta is None:
        flags.append("NO_DELTA")
    elif (before or 0) + delta != (after or 0):
        flags.append("ARITHMETIC_MISMATCH")
    if event_date is None:
        flags.append("NO_EVENT_DATE")
    else:
        late = _days(event_date, filing_dt)
        if late > 0:
            flags.append("EVENT_AFTER_FILING")
        # 결제일은 접수 뒤 며칠일 수 있다(D002 장내매매). 너무 먼 미래·과거는 오타일 수 있다.
        # D001 은 직전 보고일 이후의 변동을 모두 적으므로 그날보다 앞선 것만 이상하다(직전 보고가 없으면 10년)
        old = event_date < since if since else late < (-366 if form == "D002" else -3660)
        if late > 10 or old or (late > 0 and form == "D001" and market):
            flags.append("EVENT_DATE_IMPLAUSIBLE")
    if market:
        if stock is None:
            flags.append("UNKNOWN_SECURITY")
        rf = _remark_flag(cls, remark)
        if rf:
            flags.append(rf)
    blocking = BLOCKING & set(flags)
    return {
        "tx_id": f"{rcept_no}-{seq:03d}", "rcept_no": rcept_no, "seq": seq, "form": form, "person_key": person,
        "reason_label": label, "econ_class": cls, "event_date": event_date,
        # 두 서식의 '변동일'은 뜻이 다르다(각주): 장내매매일 때 D002 는 결제일, D001 은 체결일
        "event_date_basis": ("SETTLEMENT" if form == "D002" else "TRADE") if market else "EVENT",
        "security": security, "is_stock": bool(stock),
        "qty_before": before, "qty_delta": delta, "qty_after": after, "unit_price": price, "conversion_price": conv,
        "trade_plan_date": plan_date,
        "is_open_market_buy": bool(cls == "OPEN_MARKET_BUY" and stock and (delta or 0) > 0 and not blocking),
        "needs_review": bool(blocking or cls == "UNKNOWN"), "flags": flags,
    }


def _seen(cell, used, warn):
    """여러 줄에 걸쳐 병합된 수량 칸은 한 번만 센다(단가만 나눠 적은 경우)."""
    if id(cell) in used:
        warn.append("MERGED_QUANTITY_CELL")
        return True
    used.add(id(cell))
    return False


def _correction_dates(doc):
    m = re.search(r"최초\s*제출일\s*:?\s*(\d{4}\s*[.\-/년]\s*\d{1,2}\s*[.\-/월]\s*\d{1,2})", doc.corr_text)
    return ymd(m.group(1)) if m else None


def parse_d002(doc, rcept_no, filing_dt):
    if doc.form_code not in FORM_D002:
        raise ParseError(f"소유상황보고서 서식이 아님: {doc.form_code}")
    warn = []
    h = _Row(list(doc.body_codes().values()), warn)
    who = _Row(list(doc.body_codes("IFR_NM").values()), warn)
    person = person_key(who.text("IFR_NM"), who.text("IFR_ID2"))
    txs, total, used = [], None, set()
    for t in doc.body_tables("RPT_RSN"):
        for cells in t.grid():
            r = _Row([c for c in cells if c], warn)
            if "MDF_STK_SUM" in r.c:
                total = r.num("MDF_STK_SUM")
            if "MDF_STK_CNT" not in r.c:
                continue
            label = r.text("RPT_RSN")
            if label is None and r.num("MDF_STK_CNT") is None:
                continue                       # 변동이 없는 보고의 빈 줄
            if _seen(r.c["MDF_STK_CNT"], used, warn):
                continue
            txs.append(_tx(rcept_no, len(txs) + 1, "D002", label, r.num("MDF_STK_CNT"), r.num("BFR_STK_CNT"),
                           r.num("AFR_STK_CNT"), r.text("ACI_AMT2"), r.text("STR_KND"), r.date("MDF_DM"), person,
                           filing_dt, r.text("RMK"), r.date("TRD_PLN_RD")))
    f = {
        "rcept_no": rcept_no, "form": "D002", "filing_date": filing_dt, "corp_code": doc.corp_code,
        "stock_code": h.text("CRP_CD"), "shares_outstanding": h.num("FLT_SUM"), "report_kind": who.text("RPT_DST"),
        "person_key": person, "reporter_type": who.text("IFR_TP"), "registered_officer": who.text("STF_RYN"),
        "officer_title": who.text("STF_PSM"), "retired_date": who.date("STF_RET_DT"),
        "main_shareholder": who.text("MAIN_SH"), "issuer_relation": None, "base_date": h.date("AFR_RPT_DT"),
        "holding_before": h.num("BFR_UN_CNT"), "holding_after": h.num("AFR_UN_CNT"), "net_delta": h.num("MDF_UN_CNT"),
        "holding_pct": h.num("AFR_UN_RT"), "purpose": None,
    }
    return _finish(f, txs, total, doc, warn)


def parse_d001(doc, rcept_no, filing_dt):
    if doc.form_code not in FORM_D001:
        raise ParseError(f"대량보유상황보고서 서식이 아님: {doc.form_code}")
    warn = []
    h = _Row(list(doc.body_codes().values()), warn)
    who = _Row(list(doc.body_codes("RPT_DST1").values()), warn)
    now = _Row(list(doc.body_codes("BFR_IFR").values()), warn)
    summ = _Row(list(doc.body_codes("SUM_INF").values()), warn)
    txs, used = [], set()
    for t in doc.body_tables("HLD_MTH"):
        for cells in t.grid():
            r = _Row([c for c in cells if c], warn)
            if "MDF_SDK_CNT" not in r.c:
                continue
            label = r.text("HLD_MTH")
            if label is None and r.num("MDF_SDK_CNT") is None:
                continue
            if _seen(r.c["MDF_SDK_CNT"], used, warn):
                continue
            price = " ".join(x for x in (r.text("HLD_UNT_PRJ"), r.text("HLD_UNT_PRG")) if x)
            txs.append(_tx(rcept_no, len(txs) + 1, "D001", label, r.num("MDF_SDK_CNT"), r.num("BFR_MDF_CNT"),
                           r.num("AFR_MDF_CNT"), price, r.text("STK_KND"), r.date("MDF_DT"),
                           person_key(r.text("SPC_NM"), r.text("SPC_ID2")), filing_dt, r.text("RMK"), since=now.date("BFR_RPT_DT")))
    f = {
        "rcept_no": rcept_no, "form": "D001", "filing_date": filing_dt, "corp_code": doc.corp_code,
        "stock_code": h.text("CRP_CD"), "shares_outstanding": now.num("THS_STK_CT"), "report_kind": who.text("RPT_DST1"),
        "person_key": person_key(who.text("IFR_NM"), who.text("IFR_ID")), "reporter_type": who.text("CRP_TP"),
        "registered_officer": None, "officer_title": None, "retired_date": None,
        "main_shareholder": None, "issuer_relation": summ.text("FLT_CRP_RLT"), "base_date": now.date("THS_RPT_DT"),
        "holding_before": now.num("BFR_STK_CNT"), "holding_after": now.num("THS_STK_CNT"),
        "net_delta": now.num("MDF_STK_CNT"), "holding_pct": now.num("THS_STK_RT"), "purpose": h.text("PUR_OWN"),
    }
    return _finish(f, txs, None, doc, warn)


def _finish(f, txs, total, doc, warn):
    if f["corp_code"] is None:
        raise ParseError("발행회사 고유번호 없음")
    if f["person_key"] is None:
        raise ParseError("보고자 없음")
    f["is_correction"] = doc.has_correction
    f["orig_first_filed"] = _correction_dates(doc) if doc.has_correction else None
    if doc.has_correction and f["orig_first_filed"] is None:
        warn.append("CORRECTION_WITHOUT_FIRST_DATE")
    s = sum(t["qty_delta"] or 0 for t in txs)
    off = False
    if f["net_delta"] not in (None, s):
        warn.append("NET_DELTA_MISMATCH")
        off = True
    if total not in (None, s):
        warn.append("TOTAL_ROW_MISMATCH")
        off = True
    if None not in (f["holding_after"], f["net_delta"]) and (f["holding_before"] or 0) + f["net_delta"] != f["holding_after"]:
        warn.append("HOLDING_ARITHMETIC_MISMATCH")
        off = True
    if off:                                   # 줄을 잃었거나 잘못 읽었을 수 있다 → 줄마다 사람이 보게
        for t in txs:
            t["flags"].append("REPORT_TOTALS_DISAGREE")
            t["needs_review"], t["is_open_market_buy"] = True, False
    f["parse_status"] = "PARTIAL" if off or any(w.startswith("BAD_NUMBER") for w in warn) else "OK"
    f["codes"] = ",".join(sorted({t["econ_class"] for t in txs}))
    f["warnings"] = warn
    return f, txs


def parse_holder_document(doc, rcept_no, filing_dt):
    return (parse_d002 if doc.form_code in FORM_D002 else parse_d001)(doc, rcept_no, filing_dt)


# ------------------------------------------------------------------ 구조화 API(JSON) — 요약일 뿐이다
def _jnum(row, k, warn):
    try:
        return num(str(row.get(k) if row.get(k) is not None else ""))
    except ValueError:
        warn.append(f"BAD_NUMBER:{k}")
        return None


def summary_row(row, source):
    """elestock / majorstock 한 줄. 사유(취득 방법)가 없어 거래로 세지 않는다. 증감 0 도 '거래 없음'이 아니다
    (같은 수를 사고 팔았거나 스톡옵션 권리가 주식으로 바뀌면 0 이 된다) → 이것으로 본문 받기를 거르지 않는다.
    주의: 두 API 는 정정된 공시의 '마지막 판'만 돌려준다(원본 접수번호가 사라진다) → 과거 시점 재현에 쓰지 않는다."""
    warn = []
    ele = source == "elestock"
    delta = _jnum(row, "sp_stock_lmp_irds_cnt" if ele else "stkqy_irds", warn)
    resn = squash(row.get("report_resn", ""))
    return {
        "rcept_no": row["rcept_no"], "source": source, "corp_code": row.get("corp_code"),
        "rcept_dt": ymd(row.get("rcept_dt", "")),
        "holding_after": _jnum(row, "sp_stock_lmp_cnt" if ele else "stkqy", warn), "net_delta": delta,
        "holding_pct": _jnum(row, "sp_stock_lmp_rate" if ele else "stkrt", warn),
        "report_reason_text": resn or None,
        "econ_class": "UNKNOWN", "is_open_market_buy": False,
        "warnings": warn,
    }
