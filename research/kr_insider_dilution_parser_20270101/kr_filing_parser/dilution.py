# -*- coding: utf-8 -*-
"""② 희석 공시 — 424B5 에 대응. 유상증자·CB·BW·EB 결정(DART 서식), 가격 조정·전환청구·철회(거래소 서식).

한 공시 = 행동(action) 하나. '새 잠재 희석'(is_new_dilution)은 살아 있는 발행 결정일 때만 참이다.
  NEW_ISSUE / AMENDED_ISSUE       새 결정 / 정정돼도 살아 있는 결정(앞 판을 '대신'한다 — 더하지 않는다)
  WITHDRAWN                       철회 — 앞 판의 주식 수를 0 으로 되돌린다
  REPRICE_MARKET                  시가 하락·상승에 따른 전환가 조정(리픽싱) — 늘어난 전환 가능 주식만 추가 희석
  REPRICE_CORPORATE_ACTION        병합·감자·분할·무상 등 — 주식 수가 기계적으로 바뀔 뿐 희석이 아니다
  REPRICE_ISSUANCE / _OTHER       싼 값 신주 발행에 따른 조정 / 사유를 못 가름
  CONVERSION_EXERCISE             이미 센 사채가 주식이 됨 — 새 희석 아님(잔액이 줄고 유통 주식이 는다)
  NEEDS_REVIEW                    철회인지 정정인지 본문이 엇갈림
"""
import re

from . import ParseError
from .doc import cell_date, num, squash, ymd
from .insider import _correction_dates, person_key
from .titles import withdrawal_scope

FORM_PAID_IN = {"11306"}
FORM_BOND = {"CB": "11324", "BW": "11325", "EB": "11326"}
LIVE = {"NEW_ISSUE", "AMENDED_ISSUE"}


def _blank(**kw):
    d = dict(rcept_no=None, filing_date=None, corp_code=None, instrument=None, action=None, series=None,
             is_correction=False, orig_first_filed=None, withdraws_first_filed=None, withdraws_count=None, allotment_method=None, new_shares=None, new_shares_other=None,
             shares_before=None, dilution_pct=None, dilution_pct_reported=None, price=None, prev_price=None,
             floor_price=None, proceeds_total=None, fund_use=None, payment_date=None, board_date=None,
             listing_date=None, effective_date=None, convertible_before=None, convertible_after=None,
             potential_share_delta=None, remaining_principal=None, reprice_cause=None, planned_shares_withdrawn=None, allottee_key=None,
             is_new_dilution=False, needs_review=False, parse_status="OK", warnings=[])
    d.update(kw)
    d["warnings"] = list(d["warnings"])
    return d


class _Codes:
    def __init__(self, doc, groups, warn):
        self.c, self.warn = {}, warn
        for g in groups:
            for k, c in doc.body_codes(g).items():
                self.c.setdefault(k, c)

    def num(self, k):
        if k not in self.c:
            return None
        try:
            return num(self.c[k].text)
        except ValueError as e:
            self.warn.append(f"BAD_NUMBER:{k}:{e}")
            return None

    def text(self, k):
        t = self.c[k].text if k in self.c else ""
        return None if re.fullmatch(r"[-−–\s]*", t) else t

    def date(self, k):
        d, clash = cell_date(self.c.get(k))
        if clash:
            self.warn.append(f"DATE_MISMATCH:{k}")
        return d

    def need(self, *keys):
        """핵심 이름표가 하나도 없으면 '빈 값'이 아니라 '못 읽는 서식'이다."""
        if not any(k in self.c for k in keys):
            raise ParseError(f"핵심 칸 이름표가 없음: {'·'.join(keys)}")
        return all(k in self.c for k in keys)


_FUNDS = [("facility", ("FND_USE1",)), ("business", ("FND_USE_SQ",)), ("operating", ("FND_USE2",)),
          ("debt", ("FND_USE_RD",)), ("acquisition", ("ANC_ACQ_AMT", "ANC_ACQ_PRC")), ("other", ("FND_USE3",))]


def _funds(c):
    out = {}
    for name, keys in _FUNDS:
        for k in keys:
            v = c.num(k)
            if v:
                out[name] = v
                break
    return out


def _allottees(doc, code):
    """배정 대상자들의 지문(이름은 남기지 않는다). 같은 날 여러 건을 낸 회사에서 정정본의 짝을 찾는 데 쓴다."""
    names = {person_key(c.text, "") for t in doc.body_tables() for r in t.rows for c in r
             if c.code == code and not re.fullmatch(r"[-−–\s]*", c.text)}
    names.discard(None)
    return "+".join(sorted(names)) or None


_UNRELATED = re.compile(r"청약|청구권|발행회사|발행인|인허가|허가|영업|소송|담보|보호예수")
_STOP = re.compile(r"철회|취소|해제|미발행|불성립|무산")


def _withdraw_words(doc):
    """정정 부분에 철회가 적혀 있나. 돌려주는 것: STRONG(짧은 칸에 발행 결정 자체의 철회) · WEAK(그럴 수 있음) · None
    긴 칸은 사채 약관을 옮긴 글이라 '취소'가 흔하다 → '…결정을 철회' 꼴일 때만 WEAK."""
    got = None
    for t in doc.tables:
        if not t.in_corr:
            continue
        for c in (c for r in t.rows for c in r):
            full = withdrawal_scope(c.text) == "FULL"
            if full and len(c.text) <= 60:
                return "STRONG"
            if full or (len(c.text) <= 60 and _STOP.search(c.text) and not _UNRELATED.search(c.text)):
                got = "WEAK"
    return got or ("WEAK" if withdrawal_scope(doc.corr_text) == "FULL" else None)


def _decide(e, core, labelled, doc, warn):
    """살아 있는 결정인가 철회인가. 말(철회)과 숫자(비었나)가 둘 다 맞아야 확정한다.
    labelled: 핵심 칸 이름표가 모두 있었나 — 없어서 못 읽은 것을 '비었다'고 하지 않는다."""
    word = _withdraw_words(doc) if doc.has_correction else None
    empty = all(v is None for v in core)
    if not labelled:
        e["parse_status"], e["needs_review"] = "PARTIAL", True
        warn.append("CORE_LABEL_MISSING")
    if word == "STRONG" and empty and labelled:
        e["action"] = "WITHDRAWN"
    elif doc.has_correction and core[0] is None and not empty:
        e["action"], e["needs_review"], e["parse_status"] = "NEEDS_REVIEW", True, "PARTIAL"       # 정정에서 주식 수가 사라짐
        warn.append("CORE_FIELD_MISSING")
    elif word or empty:
        e["action"], e["needs_review"] = "NEEDS_REVIEW", True
        warn.append("CORE_FIELDS_EMPTY" if empty else "WITHDRAWAL_WORD_BUT_NUMBERS_REMAIN")
    else:
        e["action"] = "AMENDED_ISSUE" if doc.has_correction else "NEW_ISSUE"
        if any(v is None for v in core):
            e["parse_status"] = "PARTIAL"
            warn.append("CORE_FIELD_MISSING")
    e["is_new_dilution"] = e["action"] in LIVE


def _common(doc, rcept_no, filing_dt, instrument):
    e = _blank(rcept_no=rcept_no, filing_date=filing_dt, corp_code=doc.corp_code, instrument=instrument,
               is_correction=doc.has_correction,
               orig_first_filed=_correction_dates(doc) if doc.has_correction else None)
    if doc.corp_code is None:
        raise ParseError("발행회사 고유번호 없음")
    if doc.has_correction and e["orig_first_filed"] is None:
        e["warnings"].append("CORRECTION_WITHOUT_FIRST_DATE")
    return e


def parse_paid_in(doc, rcept_no, filing_dt):
    if doc.form_code not in FORM_PAID_IN:
        raise ParseError(f"유상증자결정 서식이 아님: {doc.form_code}")
    e = _common(doc, rcept_no, filing_dt, "PAID_IN")
    w = e["warnings"]
    c = _Codes(doc, ["CST_CNT", None], w)          # 수량은 첫 묶음, 가격·일정은 뒤 묶음
    labelled = c.need("CST_CNT", "BFR_CST_CNT")
    common, other = c.num("CST_CNT"), c.num("PST_CNT")
    funds = _funds(c)
    e.update(allotment_method=c.text("CI_MTH"), new_shares=common, new_shares_other=other,
             shares_before=c.num("BFR_CST_CNT"), price=c.num("CST_ISS_VAL") or c.num("PST_ISS_VAL"),
             fund_use=funds or None, proceeds_total=sum(funds.values()) or None, allottee_key=_allottees(doc, "PART"),
             payment_date=c.date("PYM_DT"), board_date=c.date("DRC_DT"), listing_date=c.date("LST_PLN_DT"))
    issued = (common or 0) + (other or 0) or None
    _decide(e, [issued, e["shares_before"]], labelled, doc, w)
    if e["is_new_dilution"] and issued and e["shares_before"]:
        e["dilution_pct"] = round(100 * issued / e["shares_before"], 2)
    # 발행가가 아직 안 정해진 공모는 대금과 어긋날 수 있다 — 알리기만 한다
    if e["price"] and issued and e["proceeds_total"] and not other:
        if abs(e["price"] * issued - e["proceeds_total"]) > 0.01 * e["proceeds_total"]:
            w.append("PROCEEDS_NE_PRICE_X_SHARES")
    return e


def parse_cb(doc, rcept_no, filing_dt, instrument="CB"):
    """CB·BW·EB 발행결정 — 서식 번호만 다르고 값 칸의 이름표는 같다(실물 CB 2 · BW 2 · EB 1건으로 확인)."""
    if doc.form_code != FORM_BOND[instrument]:
        raise ParseError(f"{instrument} 발행결정 서식이 아님: {doc.form_code}")
    e = _common(doc, rcept_no, filing_dt, instrument)
    w = e["warnings"]
    c = _Codes(doc, ["CB_PUB", None], w)
    labelled = c.need("STK_CNT", "EXE_PRC", "DNM_SUM")
    tail = _Codes(doc, ["TBL_NSB"], w)
    funds = _funds(c)
    e.update(series=c.num("SEQ_NO"), allotment_method=c.text("ISSU_MTH"), new_shares=c.num("STK_CNT"),
             shares_before=tail.num("ISSU_TOT"), price=c.num("EXE_PRC"), floor_price=c.num("MIN_PRC"),
             proceeds_total=c.num("DNM_SUM"), fund_use=funds or None, dilution_pct_reported=c.num("STK_RT"),
             allottee_key=_allottees(doc, "ISSU_NM"), payment_date=c.date("PYM_DT"), board_date=c.date("DRC_DT"))
    _decide(e, [e["new_shares"], e["price"], e["proceeds_total"]], labelled, doc, w)
    _issue_checks(e)
    if instrument == "EB":                       # 이미 있는 주식으로 바꿔 준다 — 발행주식은 늘지 않는다
        e["is_new_dilution"], e["dilution_pct"] = False, None
        w.append("EB_EXISTING_SHARES")
    return e


def _issue_checks(e):
    w = e["warnings"]
    if e["new_shares"] and e["price"] and e["proceeds_total"]:
        if abs(e["proceeds_total"] / e["price"] - e["new_shares"]) > 0.01 * e["new_shares"]:
            w.append("SHARES_NE_FACE_OVER_PRICE")
    if e["is_new_dilution"] and e["new_shares"] and e["shares_before"]:
        e["dilution_pct"] = round(100 * e["new_shares"] / e["shares_before"], 2)
        r = e["dilution_pct_reported"]
        if r is not None and abs(r - e["dilution_pct"]) > 0.5:
            w.append("DILUTION_PCT_MISMATCH")


# ------------------------------------------------------------------ 거래소(KRX) HTML 서식
def krx_rows(doc):
    """거래소 표 → [(구획 글자, {칸 제목: 값})]. 사람이 적은 칸(xforms_input)만 값으로 읽고,
    칸 제목은 같은 열에서 바로 위에 이어진 제목 칸들, 구획은 같은 줄 왼쪽의 제목 칸."""
    out = []
    for t in doc.tables:
        g = t.grid()
        for i, line in enumerate(g):
            vals, left, seen = {}, [], set()
            for j, c in enumerate(line):
                if c is None or id(c) in seen:
                    continue
                seen.add(id(c))
                if not c.is_input:
                    if c.text and not vals:
                        left.append(c.text)
                    continue
                # 같은 구획(맨 왼쪽 제목 칸이 같은 줄들) 안에서만 위로 올라간다 — 남의 제목을 끌어오지 않게
                def same(k):
                    return j < len(g[k]) and g[k][j] is not None and (line[0].is_input or g[k][0] is line[0])
                k, head = i - 1, []
                while k >= 0 and same(k) and g[k][j].is_input:
                    k -= 1                       # 같은 열의 앞 회차 값들을 건너 제목까지
                while k >= 0 and same(k) and not g[k][j].is_input:
                    if g[k][j].text not in head and g[k][j].text not in left:
                        head.insert(0, g[k][j].text)
                    k -= 1
                key = " > ".join(head)
                while key in vals:
                    key += "'"
                vals[key] = c.text
            if vals:
                out.append((" > ".join(left), vals))
    return out


def _pick(vals, pat):
    for k, v in vals.items():
        if re.search(pat, re.sub(r"\s+", "", k)):
            return v
    return None


def _n(text, warn, what):
    if text is None:
        return None
    try:
        return num(text)
    except ValueError:
        warn.append(f"BAD_NUMBER:{what}:{text[:30]}")
        return None


def _single(rows, label):
    """'3. 조정사유 | 값' 처럼 제목이 왼쪽에 있는 한 칸짜리."""
    for left, vals in rows:
        if re.search(label, re.sub(r"\s+", "", left)):
            return next(iter(vals.values()))
    return None


_CAUSES = [("CORPORATE_ACTION", r"병합|감자|자본의?감소|액면분할|주식분할|회사분할|무상증자|주식배당|준비금|합병"),
           ("ISSUANCE", r"유상증자|신주의?발행|제3자배정|(저가|하회하는|신규)[가-힣]{0,8}발행"),
           ("MARKET", r"시가의?(하락|상승|변동|조정)|주가의?(하락|상승|변동)|리픽싱|매\d+개월")]


def reprice_cause(text):
    """조정사유 글자 → 한 가지로 정해질 때만. '사채 발행 후 매 3개월…'의 '발행'은 새 발행이 아니다."""
    s = re.sub(r"\s+", "", text or "")
    hit = [n for n, p in _CAUSES if re.search(p, s)]
    return hit[0] if len(hit) == 1 else ("MIXED" if hit else None)


_INSTRUMENTS = [("PREFERRED", r"우선주"), ("BW", r"신주인수권부사채|신주인수권행사|신주인수권증권"),
                ("EB", r"교환사채|교환가액|교환청구"), ("CB", r"전환사채|전환가액|전환청구")]


def _instruments(s):
    s = re.sub(r"\s+", "", s or "")
    return [n for n, p in _INSTRUMENTS if re.search(p, s)]


def _instrument(*texts):
    """앞의 글부터 본다. 무엇이든 적혀 있으면 거기서 정하고(둘 이상이면 못 정함), 비었을 때만 다음 글로 간다."""
    for s in texts:
        if s and not re.fullmatch(r"[-−–\s]*", s):
            hit = _instruments(s)
            if hit:
                return hit[0] if len(hit) == 1 else None
    return None


def _krx_first_date(doc):
    """거래소 정정신고 머리의 '정정관련 공시서류제출일'. 실물 표본이 없어 이 문구로만 찾고, 못 찾으면 사람이 본다."""
    m = re.search(r"정정\s*관련\s*공시\s*서류\s*제출일\s*[:：]?\s*(\d{4}\s*[.\-/년]\s*\d{1,2}\s*[.\-/월]\s*\d{1,2})", doc.text)
    return ymd(m.group(1)) if m else None


def _review(e, why):
    e["needs_review"] = True
    if why not in e["warnings"]:
        e["warnings"].append(why)


def parse_reprice(doc, rcept_no, filing_dt, corp_code=None, title=None):
    """가격 조정. 표의 줄(회차)마다 한 건씩 돌려준다."""
    rows, warn = krx_rows(doc), []
    cause = _single(rows, r"조정사유")
    price, share = [], []
    for left, v in rows:
        sr = _pick(v, r"회차$")
        if sr is None:
            continue
        a, b = _pick(v, r"조정전.*가액"), _pick(v, r"조정후.*가액")
        if a is not None and b is not None:
            price.append((sr, _n(a, warn, "조정전"), _n(b, warn, "조정후")))
        a, b = _pick(v, r"조정전.*주식수"), _pick(v, r"조정후.*주식수")
        if a is not None and b is not None:
            share.append((sr, _n(a, warn, "조정전주식"), _n(b, warn, "조정후주식"), _n(_pick(v, r"총액"), warn, "잔액")))
    if not price:
        raise ParseError("조정 전후 가액을 찾지 못함")
    instrument = _instrument(_single(rows, r"증권의종류"), _single(rows, r"^1\.구분"), title, doc.text[:300])
    cz, eff = reprice_cause(cause), ymd(_single(rows, r"조정가액적용일") or "")
    paired = [p[0] for p in price] == [x[0] for x in share]          # 두 표의 회차 순서가 같다 → 줄끼리 짝
    out = []
    for i, (label, p0, p1) in enumerate(price):
        if paired:
            s0, s1, bal = share[i][1:]
        else:
            hit = [x for x in share if x[0] == label]
            s0, s1, bal = hit[0][1:] if len(hit) == 1 else (None, None, None)
        m = re.fullmatch(r"제?(\d{1,3})회?차?", re.sub(r"\s+", "", label))
        e = _blank(rcept_no=rcept_no, filing_date=filing_dt, corp_code=corp_code, instrument=instrument,
                   series=int(m.group(1)) if m else None, price=p1, prev_price=p0, convertible_before=s0, convertible_after=s1,
                   remaining_principal=bal, effective_date=eff, reprice_cause=cause, warnings=warn,
                   action={"MARKET": "REPRICE_MARKET", "CORPORATE_ACTION": "REPRICE_CORPORATE_ACTION",
                           "ISSUANCE": "REPRICE_ISSUANCE"}.get(cz, "REPRICE_OTHER"))
        if not m:
            _review(e, f"SERIES_UNREADABLE:{label[:20]}")
        if sum(p[0] == label for p in price) > 1:
            _review(e, "SERIES_REPEATED")
        if not paired:
            _review(e, "PRICE_AND_SHARE_ROWS_DIFFER")
        if cz in (None, "MIXED"):
            _review(e, "REPRICE_CAUSE_UNCLEAR")
        if None not in (p0, p1, s0, s1):
            # 병합·감자는 가격이 오르고 주식이 준다. 거꾸로인데 분할·무상 등이 아니면 사유를 잘못 읽은 것일 수 있다
            if cz == "CORPORATE_ACTION" and p1 < p0 and s1 > s0 and not re.search(r"분할|무상|배당|준비금|합병", cause or ""):
                _review(e, "REPRICE_DIRECTION_ODD")
            if (p1 - p0) * (s1 - s0) > 0:
                _review(e, "PRICE_AND_SHARES_MOVE_TOGETHER")
        if instrument == "EB":
            e["warnings"].append("EB_EXISTING_SHARES")
        elif s0 is not None and s1 is not None and cz != "CORPORATE_ACTION":
            e["potential_share_delta"] = s1 - s0
        if None in (p0, p1, s0, s1, instrument):
            e["parse_status"] = "PARTIAL"
        out.append(e)
    return out


def parse_conversion(doc, rcept_no, filing_dt, corp_code=None, title=None):
    """전환청구권·신주인수권 행사 — 이미 발행된 사채가 주식으로 바뀐 것. (증권 종류, 회차)마다 한 건."""
    rows, warn = krx_rows(doc), []
    total = before = pct = None
    days, bal = [], []
    for left, v in rows:
        flat = re.sub(r"\s+", "", left.split(" > ")[-1])
        one = next(iter(v.values()))
        if re.search(r"행사주식수누계", flat):
            total = _n(one, warn, "행사주식수")
        elif re.search(r"^-?발행주식총수\(주\)", flat):
            before = _n(one, warn, "발행주식총수")
        elif re.search(r"발행주식총수대비", flat):
            pct = _n(one, warn, "대비")
        q = _pick(v, r"발행한주식수")
        if q is not None:
            d, sr = ymd(_pick(v, r"청구일자|행사일자") or ""), _n(_pick(v, r"회차"), warn, "회차")
            if d is None and sr is None:
                continue                                  # 합계 줄
            days.append(dict(date=d, series=sr, inst=_instrument(_pick(v, r"종류"), title, doc.text[:300]),
                             price=_n(_pick(v, r"(전환|행사|교환)가액"), warn, "가액"), qty=_n(q, warn, "주식수"),
                             listed=ymd(_pick(v, r"상장일") or "")))
        q = _pick(v, r"가능주식수")
        if q is not None:
            bal.append((_n(_pick(v, r"회차"), warn, "회차"), _n(_pick(v, r"잔액"), warn, "잔액"), _n(q, warn, "가능주식수")))
    if not days and total is None:
        raise ParseError("전환청구 내역을 찾지 못함")
    bad = any(d["qty"] is None for d in days)
    if total is not None and days and sum(d["qty"] or 0 for d in days) != total:
        warn.append("DAILY_SUM_MISMATCH")
        bad = True
    groups = list(dict.fromkeys((d["inst"], d["series"]) for d in days)) or [(_instrument(title, doc.text[:300]), None)]
    out = []
    for inst, sr in groups:
        ds = [d for d in days if (d["inst"], d["series"]) == (inst, sr)]
        prices = {d["price"] for d in ds}
        b = [x for x in bal if x[0] == sr]
        clear = len(b) == 1 and sum(g[1] == sr for g in groups) == 1      # 같은 회차가 두 증권이면 잔액의 임자를 모른다
        e = _blank(rcept_no=rcept_no, filing_date=filing_dt, corp_code=corp_code, instrument=inst, series=sr,
                   action="CONVERSION_EXERCISE", new_shares=sum(d["qty"] or 0 for d in ds) if ds else total, shares_before=before,
                   dilution_pct_reported=pct, price=prices.pop() if len(prices) == 1 else None,
                   effective_date=max((d["date"] for d in ds if d["date"]), default=None),
                   listing_date=max((d["listed"] for d in ds if d["listed"]), default=None),
                   remaining_principal=b[0][1] if clear else None, convertible_after=b[0][2] if clear else None, warnings=warn,
                   parse_status="OK" if ds and inst and not bad else "PARTIAL", needs_review=bad)
        if inst == "EB":
            e["warnings"].append("EB_EXISTING_SHARES")
        out.append(e)
    return out


_D = r"\d{4}\s*[.\-/년]\s*\d{1,2}\s*[.\-/월]\s*\d{1,2}"
_DECISION = {"PAID_IN": r"유상증자|유무상증자", "CB": r"전환사채", "BW": r"신주인수권부사채", "EB": r"교환사채"}


def _target_date(text, inst, series):
    """거두는 결정의 최초 공시일. 본문에 적힌 날짜 → 없거나 여럿이면 끝의 '관련공시' 목록에서 그 결정의 가장 이른 날짜.
    이사회결의일은 쓰지 않는다 — 공시일과 며칠 다를 수 있다(실물 애드바이오텍: 결의 6/6, 공시 6/9)."""
    said = {ymd(d) for d in re.findall(rf"(?:최초\s*공시\s*(?:제출)?일|공시\s*서류\s*최초\s*제출일)[^:：]{{0,15}}[:：]\s*({_D})", text)}
    if len(said) == 1:
        return said.pop()
    m = re.search(r"관련\s*공시(?!\s*를)(?!.*관련\s*공시(?!\s*를))(.*)$", text)
    cur, got = None, []
    for x in re.finditer(rf"제\s*(\d{{1,3}})\s*회차|({_D})\s*일?\s*(?:\[[^\]]*\])?\s*((?:(?!제\s*\d)[^\d\[]){{0,40}})", m.group(1) if m else ""):
        if x.group(1):
            cur = int(x.group(1))
        elif inst and re.search(_DECISION.get(inst, r"(?!)"), x.group(3)) and (cur is None or series is None or cur == series):
            got.append(ymd(x.group(2)))
    return min((d for d in got if d), default=None)


def parse_withdrawal(doc, rcept_no, filing_dt, corp_code=None, title=None):
    """거래소 '기타주요경영사항(… 유상증자 결정 철회)'. 철회 대상의 최초 공시일을 본문에서 찾아 앞 판과 잇는다.
    여러 증권·여러 회차를 한 번에 거두면 하나씩 나눠 돌려준다. 일부 철회거나 무엇을 거두는지 흐리면 확정하지 않는다."""
    rows = krx_rows(doc)
    why = _single(rows, r"제출사유|^1\.제목") or ""
    flat = re.sub(r"\s+", "", why + "|" + (title or ""))
    scopes = {withdrawal_scope(why), withdrawal_scope(title)} - {None}
    if not scopes:
        raise ParseError("발행 결정을 거두는 공시가 아님")
    insts = (["PAID_IN"] if re.search(r"유무상증자|(?<!무상)증자|신주발행", flat) else []) + [i for i in _instruments(flat) if i != "PREFERRED"]
    insts += [k for k in ("CB", "BW", "EB") if k not in insts and re.search(rf"(?<![A-Z]){k}(?![A-Z])", flat)]
    series = [int(x) for x in dict.fromkeys(re.findall(r"제?(\d{1,3})회", flat))]
    t, warn = doc.text, []
    by_series = {int(x[1]): ymd(x[0]) for x in re.findall(
        r"(\d{4}\s*[.\-/년]\s*\d{1,2}\s*[.\-/월]\s*\d{1,2})\s*일?\s*\(\s*제?\s*(\d{1,3})\s*회", t)}      # '2026-11-02 (제4회차), 2026-12-16 (제5회차)'
    m = re.search(r"발행\s*예정\s*주식\s*수?\s*[:：][^\d]{0,15}([\d,]+)\s*주", t)
    shares = _n(m.group(1), warn, "예정주식") if m else None
    m = re.search(r"(?:증자\s*방식|발행\s*방법)\s*[:：]\s*(제3자\s*배정[가-힣]*|[^\s\d]{2,30})", t)
    pairs = [(insts[0], x) for x in series] if len(insts) == 1 and series else [(i, None) for i in insts] or [(None, None)]
    n = re.search(r"(?<!\d)([2-9])건", flat)                       # '유상증자 결정 철회 2건'
    count = int(n.group(1)) if n and len(pairs) == 1 else None
    out = []
    for inst, sr in pairs * (count or 1):
        first = by_series.get(sr) or _target_date(t, inst, sr)
        e = _blank(rcept_no=rcept_no, filing_date=filing_dt, corp_code=corp_code, instrument=inst, action="WITHDRAWN", series=sr,
                   withdraws_first_filed=first, withdraws_count=count, allotment_method=m.group(1) if m and inst == "PAID_IN" else None,
                   planned_shares_withdrawn=shares if len(pairs) == 1 and not count else None,
                   effective_date=ymd(_single(rows, r"결정\(발생\)일자|이사회결의일") or ""),
                   parse_status="OK" if inst else "PARTIAL", warnings=warn)
        if "FULL" not in scopes:
            e["action"] = "NEEDS_REVIEW"
            _review(e, "WITHDRAWAL_SCOPE_UNCLEAR")
        if first is None:
            _review(e, "WITHDRAWAL_TARGET_UNKNOWN")
        if inst is None or (len(insts) > 1 and series):
            _review(e, "WITHDRAWAL_INSTRUMENT_UNCLEAR")
        out.append(e)
    return out


# ------------------------------------------------------------------ 구조화 API(JSON)
# 교환사채(exbdIsDecsn)는 칸 이름을 공식 문서로 확인하지 못해 넣지 않았다
_JSON = {"piicDecsn": "PAID_IN", "cvbdIsDecsn": "CB", "bdwtIsDecsn": "BW"}
_JF = [("facility", "fdpp_fclt"), ("business", "fdpp_bsninh"), ("operating", "fdpp_op"), ("debt", "fdpp_dtrp"),
       ("acquisition", "fdpp_ocsa"), ("other", "fdpp_etc")]


def from_json(row, api):
    """주요사항보고서 주요정보 API 한 줄. 마지막 정정판만 오고 정정 여부·최초 제출일·철회 사유가 없다
    → action 은 CURRENT_TERMS(지금 조건), 이력은 본문 경로로만 만든다."""
    warn = []

    def g(k):
        return _n(str(row.get(k) or ""), warn, k)
    funds = {n: v for n, k in _JF for v in [g(k)] if v}
    e = _blank(rcept_no=row["rcept_no"], filing_date=row["rcept_no"][:8], corp_code=row.get("corp_code"),
               instrument=_JSON[api], action="CURRENT_TERMS", fund_use=funds or None)
    if api == "piicDecsn":
        a, b = g("nstk_ostk_cnt"), g("nstk_estk_cnt")
        e.update(new_shares=a, new_shares_other=b, shares_before=g("bfic_tisstk_ostk"),
                 allotment_method=squash(row.get("ic_mthn")) or None, proceeds_total=sum(funds.values()) or None)
        core = [(a or 0) + (b or 0) or None, e["shares_before"]]
    else:
        pre = {"cvbdIsDecsn": ("cv_prc", "cvisstk_cnt", "cvisstk_tisstk_vs"),
               "bdwtIsDecsn": ("ex_prc", "nstk_isstk_cnt", "nstk_isstk_tisstk_vs")}[api]
        e.update(series=g("bd_tm"), price=g(pre[0]), new_shares=g(pre[1]), dilution_pct_reported=g(pre[2]),
                 proceeds_total=g("bd_fta"), floor_price=g("act_mktprcfl_cvprc_lwtrsprc"),
                 allotment_method=squash(row.get("bdis_mthn")) or None,
                 payment_date=ymd(row.get("pymd") or ""), board_date=ymd(row.get("bddd") or ""))
        core = [e["new_shares"], e["price"], e["proceeds_total"]]
    if all(v is None for v in core):
        e["needs_review"] = True                 # 값이 모두 빈 줄 = 철회됐을 수 있다. 본문으로 확인
        warn.append("CORE_FIELDS_EMPTY")
    else:
        e["is_new_dilution"] = True
        if any(v is None for v in core):
            e["parse_status"] = "PARTIAL"
        if api == "piicDecsn" and core[0] and core[1]:
            e["dilution_pct"] = round(100 * core[0] / core[1], 2)
    e["warnings"] = warn
    return e
