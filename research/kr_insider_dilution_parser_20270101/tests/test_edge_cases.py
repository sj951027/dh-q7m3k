# -*- coding: utf-8 -*-
"""지어낸 공시로 보는 경계 사례 — 잘못 읽으면 '내부자가 샀다'·'새로 희석된다'가 거꾸로 되는 것들."""
import pytest
from helpers import cb, d001, d002, paid_in, row, zipped

from kr_filing_parser import ParseError, chain, dilution, insider, titles
from kr_filing_parser.doc import DocumentUnavailable, num, read_zip, ymd
from kr_filing_parser.pipeline import parse_filing

D002, D001 = "임원ㆍ주요주주특정증권등소유상황보고서", "주식등의대량보유상황보고서(일반)"
PI, CBN = "주요사항보고서(유상증자결정)", "주요사항보고서(전환사채권발행결정)"
BUY = ("장내매수(+)", "2026-12-29", "보통주", "100", "10", "110", "1,000", "-")


def run(no, name, text, **kw):
    return parse_filing(row(no, name, **kw), zipped(text))


def tx(r, **kw):
    o = run("20261230000001", D002, d002([r], **kw))
    assert o["status"] == "PARSED", o["error"]
    return o["insider_tx"][0]


# ---------------------------------------------------------------- 사유
@pytest.mark.parametrize("label,delta,want", [
    ("장내매수(+)", 1, "OPEN_MARKET_BUY"), ("장내매도(-)", -1, "OPEN_MARKET_SELL"), ("장외매수(+)", 1, "OFF_MARKET_BUY"),
    ("시간외매수(+)", 1, "OFF_MARKET_BUY"), ("장외매도(-)", -1, "OFF_MARKET_SELL"), ("주식매수선택권행사(+)", 1, "OPTION_EXERCISE"),
    ("주식매수선택권 행사 (-)", -1, "OPTION_RIGHT_CHANGE"), ("주식매수선택권부여(+)", 1, "OPTION_RIGHT_CHANGE"),
    ("주식매수선택권부여취소(-)", -1, "OPTION_RIGHT_CHANGE"), ("상속(+)", 1, "INHERITANCE"), ("상속(-)", -1, "INHERITANCE"),
    ("증여(+)", 1, "GIFT_IN"), ("수증(+)", 1, "GIFT_IN"), ("증여(-)", -1, "GIFT_OUT"), ("무상신주취득(+)", 1, "BONUS_OR_DIVIDEND"),
    ("주식배당(+)", 1, "BONUS_OR_DIVIDEND"), ("유상신주취득(+)", 1, "NEW_SHARE_SUBSCRIPTION"), ("자사주상여금(+)", 1, "STOCK_AWARD"),
    ("CB인수(+)", 1, "CB_BW_ACQUISITION"), ("전환사채매도(-)", -1, "CB_BW_DISPOSAL"), ("전환권행사(+)", 1, "CONVERSION"),
    ("신주인수권행사(+)", 1, "CONVERSION"), ("감자(-)", -1, "CORPORATE_ACTION"), ("주식병합(-)", -1, "CORPORATE_ACTION"),
    ("임원퇴임(-)", -1, "STATUS_CHANGE"), ("신규선임(+)", 1, "STATUS_CHANGE"), ("주식담보(-)", -1, "PLEDGE_OR_LOAN"),
    ("기타(+)", 1, "UNKNOWN"), ("", 1, "UNKNOWN"), (None, 1, "UNKNOWN"), ("장내매수청구권(+)", 1, "UNKNOWN")])
def test_reason(label, delta, want):
    assert insider.classify_reason(label, delta)[0] == want


@pytest.mark.parametrize("label", ["주식매수선택권행사(+)", "상속(+)", "증여(+)", "무상신주취득(+)", "유상신주취득(+)", "자사주상여금(+)",
                                   "장외매수(+)", "시간외매수(+)", "전환권행사(+)", "신규선임(+)", "기타(+)"])
def test_increase_that_is_not_a_market_buy(label):
    assert tx((label, *BUY[1:]))["is_open_market_buy"] is False


def test_plain_market_buy():
    t = tx(BUY, net="10")
    assert t["is_open_market_buy"] and not t["needs_review"] and t["event_date_basis"] == "SETTLEMENT"


@pytest.mark.parametrize("r,flag", [
    (("장내매수(+)", "2026-12-29", "보통주", "100", "-10", "90", "1,000", "-"), "SIGN_CONFLICT"),
    (("장내매수(+)", "2026-12-29", "보통주", "100", "10", "500", "1,000", "-"), "ARITHMETIC_MISMATCH"),
    (("장내매수(+)", "2026-12-29", "보통주", "100", "10", "110", "1,000", "상속분 정정"), "REMARK_CONFLICT"),
    (("장내매수(+)", "2026-12-29", "보통주", "100", "-", "100", "1,000", "-"), "NO_DELTA")])
def test_contradictory_buy_is_held_for_review(r, flag):
    t = tx(r)
    assert flag in t["flags"] and t["needs_review"] and not t["is_open_market_buy"]


def test_market_buy_of_rights_is_not_a_stock_buy():
    assert not tx(("장내매수(+)", "2026-12-29", "신주인수권증서", "0", "10", "10", "50", "-"))["is_open_market_buy"]


def test_settlement_date_after_filing_is_kept_and_flagged():
    t = tx(("장내매수(+)", "2027-01-04", "보통주", "100", "10", "110", "1,000", "-"))
    assert t["event_date"] == "20270104" and "EVENT_AFTER_FILING" in t["flags"] and t["is_open_market_buy"]


def test_before_correction_rows_are_never_read():
    bad = d002([("장내매수(+)", "2026-12-29", "보통주", "0", "9,999", "9,999", "1", "-")])
    inner = bad[bad.index('<TABLE-GROUP ACLASS="RPT_RSN"'):bad.index("</BODY>")]
    o = run("20261230000002", "[기재정정]" + D002, d002([BUY], first="2026년 12월 28일", corr_body=inner))
    assert [t["qty_delta"] for t in o["insider_tx"]] == [10]
    assert o["insider"]["is_correction"] and o["insider"]["orig_first_filed"] == "20261228"


def test_holding_moved_without_rows_is_partial_not_nochange():
    o = run("20261230000001", D002, d002([], net="5,000"))
    assert o["insider"]["parse_status"] == "PARTIAL" and "NET_DELTA_MISMATCH" in o["insider"]["warnings"]


def test_unreadable_number_is_reported_not_zeroed():
    o = run("20261230000001", D002, d002([("장내매수(+)", "2026-12-29", "보통주", "100", "약 10", "110", "1,000", "-")]))
    assert o["insider_tx"][0]["qty_delta"] is None and o["insider"]["parse_status"] == "PARTIAL"


@pytest.mark.parametrize("text,stock,want", [
    ("180,550", True, (180550, None, None)), ("처분(370)", True, (370, None, None)), ("2,500 ( - )", True, (2500, None, None)), ("-", True, (None, None, None)),
    ("1,655 (-)", False, (None, 1655, None)), ("1,000 (9,500)", False, (9500, 1000, None)), ("1,000 (9,500)", True, (None, None, "PRICE_MULTIPLE")),
    ("$12.5", True, (None, None, "PRICE_FOREIGN_CURRENCY")), ("1,000円", True, (None, None, "PRICE_FOREIGN_CURRENCY")),
    ("주1)", True, (None, None, "PRICE_FOOTNOTE")), ("주)1", True, (None, None, "PRICE_FOOTNOTE")), ("1,200 주1)", True, (1200, None, None)),
    ("100만", True, (None, None, "PRICE_UNREADABLE")), ("3자배정", True, (None, None, "PRICE_UNREADABLE"))])
def test_unit_price(text, stock, want):
    assert insider.unit_price(text, stock) == want


def test_summary_api_never_claims_a_purchase():
    """elestock 은 감자로 줄어든 것도 '증감'으로만 준다(실제 응답: 13,437,427주 · -26,874,855)."""
    r = insider.summary_row(dict(rcept_no="20250509000616", rcept_dt="2025-05-09", sp_stock_lmp_cnt="13,437,427",
                                 sp_stock_lmp_irds_cnt="-26,874,855", sp_stock_lmp_rate="27.44"), "elestock")
    assert r["econ_class"] == "UNKNOWN" and not r["is_open_market_buy"] and r["rcept_dt"] == "20250509"
    assert insider.summary_row(dict(rcept_no="2" * 14, sp_stock_lmp_irds_cnt="5,000"), "elestock")["is_open_market_buy"] is False


# ---------------------------------------------------------------- 두 서식 겹침
def _both(d1_day):
    a = run("20261230000001", D002, d002([("장내매수(+)", "2026-12-30", "보통주", "0", "10", "10", "1,000", "-")]))["insider_tx"]
    b = run("20261230000002", D001, d001([("장내매수(+)", d1_day, "의결권있는 주식", "0", "10", "10", "1,000")]))["insider_tx"]
    return a + b


def test_cross_form_duplicate_uses_settlement_lag():
    """장내매매: D002 는 결제일, D001 은 체결일 — 날짜가 같으면 오히려 다른 거래다."""
    cal = ["20261224", "20261228", "20261229", "20261230"]
    assert chain.mark_cross_form(_both("2026-12-28"), cal)[1]["duplicate_of"] == "20261230000001-001"
    assert chain.mark_cross_form(_both("2026-12-30"), cal + ["20270104", "20270105"])[1]["duplicate_of"] is None
    t = chain.mark_cross_form(_both("2026-12-28"))[1]
    assert t["duplicate_of"] is None and "DATE_BASIS_UNRESOLVED" in t["flags"]


def test_cross_form_pairs_one_to_one():
    g = ("증여(-)", "2026-12-28", "보통주", "30", "-10", "20", "-", "-")
    a = run("20261230000001", D002, d002([g]))["insider_tx"]
    b = run("20261230000002", D001, d001([g[:7], g[:7]]))["insider_tx"]
    assert [x["duplicate_of"] for x in chain.mark_cross_form(a + b)] == [None, "20261230000001-001", None]


# ---------------------------------------------------------------- 희석
WD = "<TABLE><TR><TD>항 목</TD><TD>정정사유</TD></TR><TR><TD>유상증자 결정</TD><TD>유상증자 결정 철회</TD></TR></TABLE>"


def dil(no, name, text, **kw):
    o = run(no, name, text, **kw)
    assert o["status"] == "PARSED", o["error"]
    return o["dilution"][0]


def test_withdrawal_needs_word_and_empty_numbers():
    c = "[기재정정]" + PI
    assert dil("20261226000001", c, paid_in("-", "-", "-", first="2026-12-16", corr_body=WD))["action"] == "WITHDRAWN"
    e = dil("20261226000002", c, paid_in("1,000", first="2026-12-16", corr_body=WD))
    assert e["action"] == "NEEDS_REVIEW" and e["needs_review"] and not e["is_new_dilution"]
    e = dil("20261226000003", c, paid_in("-", "-", "-", first="2026-12-16"))
    assert e["action"] == "NEEDS_REVIEW" and "CORE_FIELDS_EMPTY" in e["warnings"]


def test_correction_mentioning_cancelled_subscription_is_not_withdrawal():
    b = "<TABLE><TR><TD>청약처</TD><TD>일부 청약 취소 반영</TD></TR></TABLE>"
    assert dil("20261226000001", "[기재정정]" + PI, paid_in("1,000", first="2026-12-16", corr_body=b))["action"] == "AMENDED_ISSUE"


def test_missing_core_number_is_partial():
    assert dil("20261226000001", PI, paid_in("1,000", before="-"))["parse_status"] == "PARTIAL"


def test_exchangeable_bond_adds_no_new_shares():
    e = dil("20261226000001", "주요사항보고서(교환사채권발행결정)", cb(form="11326"))
    assert e["instrument"] == "EB" and not e["is_new_dilution"] and e["dilution_pct"] is None


@pytest.mark.parametrize("text,want", [
    ("시가하락에 따른 전환가액 조정", "MARKET"), ("시가 상승에 따른 전환가액의 상향조정", "MARKET"), ("주식병합으로 인한 전환가액 조정", "CORPORATE_ACTION"),
    ("무상증자에 따른 조정", "CORPORATE_ACTION"), ("시가를 하회하는 유상증자에 따른 조정", "ISSUANCE"),
    ("주식병합 및 시가하락에 따른 조정", "MIXED"), ("이사회 결의", None), ("", None)])
def test_reprice_cause(text, want):
    assert dilution.reprice_cause(text) == want


def _krx(rows, title="전환가액의 조정"):
    def c(x, a=""):
        return f"<td{a}><span>{x}</span></td>"

    def v(x, a=""):
        return f'<td{a}><span class="xforms_input">{x}</span></td>'
    n = len(rows)
    t = f"<tr>{c('1. 조정에 관한 사항', f' rowspan={n + 1}')}{c('회차')}{c('조정전 전환가액 (원)')}{c('조정후 전환가액 (원)')}</tr>"
    t += "".join(f"<tr>{v(r[0])}{v(r[1])}{v(r[2])}</tr>" for r in rows)
    t += f"<tr>{c('2. 전환가능주식수 변동', f' rowspan={n + 1}')}{c('회차')}{c('조정전 전환가능 주식수(주)')}{c('조정후 전환가능 주식수(주)')}</tr>"
    t += "".join(f"<tr>{v(r[0])}{v(r[3])}{v(r[4])}</tr>" for r in rows)
    t += f"<tr>{c('3. 조정사유')}{v('시가하락에 따른 조정', ' colspan=3')}</tr><tr>{c('5. 조정가액 적용일')}{v('2026-12-28', ' colspan=3')}</tr>"
    return f"<html><body><span>{title}</span><table>{t}</table></body></html>"


def test_reprice_with_two_series():
    o = run("20261228900001", "전환가액의조정", _krx([("2", "1,000", "700", "100", "142"), ("3", "2,000", "1,400", "50", "71")]))
    assert [(e["series"], e["prev_price"], e["price"], e["potential_share_delta"]) for e in o["dilution"]] == [(2, 1000, 700, 42), (3, 2000, 1400, 21)]
    assert all(e["action"] == "REPRICE_MARKET" and e["effective_date"] == "20261228" and not e["is_new_dilution"] for e in o["dilution"])


def test_json_row_has_no_history():
    e = dilution.from_json(dict(rcept_no="20261230000874", nstk_ostk_cnt="960,000", nstk_estk_cnt="-", bfic_tisstk_ostk="7,074,853",
                                fdpp_op="2,400,000,000", ic_mthn="제3자배정증자"), "piicDecsn")
    assert e["action"] == "CURRENT_TERMS" and e["dilution_pct"] == 13.57
    e = dilution.from_json(dict(rcept_no="20261230000875", nstk_ostk_cnt="-", bfic_tisstk_ostk="-"), "piicDecsn")
    assert e["needs_review"] and not e["is_new_dilution"]
    e = dilution.from_json(dict(rcept_no="20261230000876", bd_tm="8", ex_prc="2,151", nstk_isstk_cnt="6,973,500", bd_fta="15,000,000,000"), "bdwtIsDecsn")
    assert (e["instrument"], e["series"], e["price"], e["new_shares"]) == ("BW", 8, 2151, 6973500)


# ---------------------------------------------------------------- 정정·철회 사슬
def test_as_of_uses_only_what_was_known():
    f = chain.link([dil("20261216000001", PI, paid_in("1,000")),
                    dil("20261220000001", "[기재정정]" + PI, paid_in("800", first="2026-12-16")),
                    dil("20261226000001", "[기재정정]" + PI, paid_in("-", "-", "-", first="2026-12-16", corr_body=WD))])
    shares = lambda d: [x["new_shares"] for x in chain.as_of(f, d)[0]]
    assert (shares("20261215"), shares("20261216"), shares("20261221"), shares("20261226")) == ([], [1000], [800], [])


def test_two_originals_same_day_are_not_guessed():
    a, b = dil("20261127000001", PI, paid_in("1,000")), dil("20261127000002", PI, paid_in("500"))
    c = dil("20261218000001", "[기재정정]" + PI, paid_in("400", first="2026-11-27"))
    f = chain.link([a, b, c])
    assert f[2]["chain_status"] == "AMBIGUOUS" and f[2]["chain_id"] is None
    live, review = chain.as_of(f, "20261231")
    assert sum(x["new_shares"] for x in live) == 1500 and [x["rcept_no"] for x in review] == ["20261218000001"]


def test_same_day_originals_split_by_allottee():
    f = chain.link([dil("20261127000001", PI, paid_in("1,000", allottee="갑조합")), dil("20261127000002", PI, paid_in("500", allottee="을조합")),
                    dil("20261218000001", "[기재정정]" + PI, paid_in("400", first="2026-11-27", allottee="을조합"))])
    assert (f[2]["chain_id"], f[2]["chain_status"]) == ("20261127000002", "LINKED_BY_ALLOTTEE")


def test_bond_series_separates_chains():
    f = chain.link([dil("20261208000001", CBN, cb("4")), dil("20261208000002", CBN, cb("5")),
                    dil("20261210000001", "[기재정정]" + CBN, cb("5", shares="200,000", price="500", first="2026-12-08"))])
    assert f[2]["chain_id"] == "20261208000002"


def test_correction_without_collected_original():
    f = chain.link([dil("20261218000001", "[기재정정]" + PI, paid_in("400", first="2026-11-27"))])
    assert f[0]["chain_status"] == "ORIGINAL_MISSING" and chain.as_of(f, "20261231")[0] == []


def test_other_company_or_reporter_never_links():
    a = run("20261228000001", D002, d002([BUY], name="갑"))["insider"]
    b = run("20261229000001", "[기재정정]" + D002, d002([BUY], name="을", first="2026-12-28"))["insider"]
    assert chain.link([a, b])[1]["chain_status"] == "ORIGINAL_MISSING"


def test_exchange_withdrawal_notice_closes_the_chain():
    t = ('<html><body><span>기타 주요경영사항</span><table><tr><td><span>1. 제출사유</span></td><td><span class="xforms_input">유상증자 결정 철회</span></td></tr>'
         '<tr><td><span>2. 주요내용</span></td><td><span class="xforms_input">최초공시제출일 및 이사회일:2026년 12월 16일 발행예정주식수 : 보통주 1,000주</span></td></tr></table></body></html>')
    w = dil("20261228900001", "기타주요경영사항(유상증자 결정 철회)", t)
    f = chain.link([dil("20261216000001", PI, paid_in("1,000")), w])
    assert w["planned_shares_withdrawn"] == 1000 and f[1]["chain_status"] == "LINKED" and chain.as_of(f, "20261228") == ([], [])


def test_after_hours_receipt_uses_the_later_date():
    """실제 응답: 접수번호 20250207… 인데 접수일 2025-02-10."""
    assert chain.available_date("20250210", "20250207000958") == "20250210"
    assert run("20250207000958", D002, d002([BUY]), day="20250210")["insider"]["filing_date"] == "20250210"


# ---------------------------------------------------------------- 제목
@pytest.mark.parametrize("name,kind,need", [
    ("[기재정정]주요사항보고서(유상증자결정)", "PAID_IN", True), ("[첨부정정]주요사항보고서(유상증자결정)", "PAID_IN", False),
    ("[정정명령부과][기재정정]주요사항보고서(전환사채권발행결정)", "CB", True), ("유상증자결정(종속회사의주요경영사항)", "PAID_IN", False),
    ("주요사항보고서(무상증자결정)", "BONUS", False), ("주요사항보고서(자기전환사채매도결정)", "BOND_RESALE", False),
    ("주요사항보고서(제3자의전환사채매수선택권행사)", "BOND_CALL", False), ("전환사채(해외전환사채포함)발행후만기전사채취득", "BOND_BUYBACK", False),
    ("전환가액의조정              (제3회차)", "REPRICE", True), ("신주인수권행사가액의조정", "REPRICE", True),
    ("전환가액ㆍ신주인수권행사가액ㆍ교환가액의조정(안내공시)", "REPRICE", True), ("전환청구권행사              (제3회차)", "CONVERSION", True),
    ("신주인수권행사(제8회차)", "CONVERSION", True), ("유상증자최종발행가액확정", "PRICE_FIX", False), ("증권발행결과(자율공시)(제5회차 CB)", "ISSUE_RESULT", False),
    ("기타주요경영사항(일반공모증자(소액공모) 유상증자 결정 철회)", "WITHDRAWAL_NOTICE", True),
    ("기타주요경영사항(전환사채 만기전 취득 결정 철회)", "OTHER", False), ("기타주요경영사항(자기주식 취득 신탁계약 해지)", "OTHER", False),
    ("주요사항보고서(자기주식취득결정)", "OUT_OF_SCOPE", False), ("주식소각결정", "OUT_OF_SCOPE", False),
    ("임원ㆍ주요주주특정증권등거래계획철회보고서", "INSIDER_PLAN", False), ("최대주주등소유주식변동신고서", "EXCHANGE_HOLDER_CHANGE", False),
    ("단일판매ㆍ공급계약체결", "OTHER", False), ("", "OTHER", False)])
def test_title(name, kind, need):
    t = titles.classify(name)
    assert (t.kind, t.needs_document) == (kind, need)


def test_title_marks():
    t = titles.classify("[기재정정]전환가액의조정 (제3회차)", "코정철")
    assert (t.series, t.correction, t.later_corrected, t.withdrawn_mark) == (3, "CONTENT", True, True)


# ---------------------------------------------------------------- 원문·값
def test_numbers_and_dates():
    assert [num(x) for x in ("-", "", "0", " -4,160,000", "△5", "1,598,945,000원", "18.95")] == [None, None, 0, -4160000, -5, 1598945000, 18.95]
    for bad in ("약 10", "1,23", "10 20", "(100)"):
        with pytest.raises(ValueError):
            num(bad)
    assert [ymd(x) for x in ("2026년 12월 30일", "2026.1.2", "2026-02-30", "-")] == ["20261230", "20260102", None, None]


def test_error_reply_is_not_an_empty_filing():
    with pytest.raises(DocumentUnavailable) as e:
        read_zip(b'<?xml version="1.0"?><result><status>014</status><message>no file</message></result>')
    assert e.value.status == "014"
    for junk in (b"", b"<html>busy</html>", b"PK\x03\x04broken"):
        with pytest.raises(ParseError):
            read_zip(junk)
    o = parse_filing(row("20261230000001", D002), b"<html>busy</html>")
    assert o["status"] == "FAILED" and o["error"] and o["insider_tx"] == []


def test_old_encoding_and_unescaped_ampersand():
    t = d002([BUY], name="B&M 홀딩스")
    o = parse_filing(row("20261230000001", D002), zipped(t, enc="cp949"))
    assert o["status"] == "PARSED" and len(o["insider_tx"]) == 1


def test_main_file_among_attachments():
    t = d002([BUY])
    assert read_zip(zipped(t, "20261230000001.xml", extra=[("20261230000001_00760.xml", "<x/>")]), "20261230000001").form_code == "00634"
    with pytest.raises(ParseError):
        read_zip(zipped(t, "a.xml", extra=[("b.xml", "<x/>")]), "20261230000001")


def test_wrong_form_or_company_fails_loudly():
    assert run("20261230000001", D002, paid_in("1,000"))["status"] == "FAILED"
    assert run("20261230000001", D002, d002([BUY], corp="00000002"))["status"] == "FAILED"


def test_same_person_same_key_across_forms():
    assert insider.person_key("주식회사 가나다", "123-45-00000") == insider.person_key("(주)가나다", "1234500000")
    assert insider.person_key("홍길동", "123456") != insider.person_key("홍길동", "654321")
