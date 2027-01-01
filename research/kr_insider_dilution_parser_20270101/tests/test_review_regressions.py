# -*- coding: utf-8 -*-
"""적대적 검토(2027-01-01, 검토자 넷)가 실제로 돌려서 깨뜨린 것들 — 다시 깨지지 않게 하나씩."""
import sqlite3

import pytest
from helpers import cb, d001, d002, paid_in, row, zipped
from test_edge_cases import BUY, CBN, D001, D002, PI, WD, _krx, dil, run, tx

from kr_filing_parser import chain, dilution, insider, store, titles
from kr_filing_parser.pipeline import parse_filing


# ---------------------------------------------------------------- 지분
@pytest.mark.parametrize("remark", ["시간외대량매매", "블록딜", "장외거래", "실명전환", "전환사채 전환", "RSU 지급", "신탁계약", "담보권 실행", "합병", "주1)", "주)1",
                                    "블럭딜", "시간 외 대량 매매", "장 외 거래", "주식양수도계약", "스탁옵션", "자사주 성과급 지급", "양도제한조건부주식", "주식배당",
                                    "대차상환", "주1", "1)", "*1)", "※1", "각주 참조", "처음 보는 말"])
def test_remark_that_contradicts_market_buy(remark):
    t = tx((*BUY[:7], remark))
    assert not t["is_open_market_buy"] and t["needs_review"]


@pytest.mark.parametrize("remark", ["-", "결제일 기준", "장내 매수", "2026.12.25 체결", "평균단가"])
def test_harmless_remark_keeps_an_ordinary_buy(remark):
    assert tx((*BUY[:7], remark))["is_open_market_buy"]


@pytest.mark.parametrize("remark,review", [("상속·증여세 납부", False), ("스톡옵션 행사주식 매도", False), ("담보대출 상환", False), ("블럭딜", True), ("시간 외 매매", True)])
def test_sale_remark(remark, review):
    assert tx(("장내매도(-)", "2026-12-29", "보통주", "100", "-10", "90", "1,000", remark))["needs_review"] == review


@pytest.mark.parametrize("label,delta,want", [
    ("유증참여(+)", 1, "NEW_SHARE_SUBSCRIPTION"), ("제3자배정유증(+)", 1, "NEW_SHARE_SUBSCRIPTION"), ("유증(+)", 1, "INHERITANCE"),
    ("재산분할(-)", -1, "OTHER"), ("실명전환(+)", 1, "OTHER"), ("명의신탁해지(+)", 1, "OTHER"), ("전환사채전환에따른주식취득(+)", 1, "CONVERSION"),
    ("CB전환에따른신주취득(+)", 1, "CONVERSION"), ("전환사채매수선택권행사(+)", 1, "CB_BW_ACQUISITION"), ("담보권실행(-)", -1, "FORCED_DISPOSAL"),
    ("담보주식처분(-)", -1, "FORCED_DISPOSAL"), ("주식담보제공(-)", -1, "PLEDGE_OR_LOAN"), ("특별관계자장내매도(-)", -1, "UNKNOWN"),
    ("신규상장(+)", 1, "STATUS_CHANGE"), ("신규주요주주(+)", 1, "STATUS_CHANGE"), ("시간외매매(-)", -1, "OFF_MARKET_SELL"), ("시간외매매(+)", 1, "OFF_MARKET_BUY"),
    ("출자전환(+)", 1, "NEW_SHARE_SUBSCRIPTION")])
def test_reason_labels_that_were_wrong(label, delta, want):
    assert insider.classify_reason(label, delta)[0] == want


@pytest.mark.parametrize("day,flag", [("-", "NO_EVENT_DATE"), ("2062-12-29", "EVENT_DATE_IMPLAUSIBLE"), ("2006-12-29", "EVENT_DATE_IMPLAUSIBLE")])
def test_implausible_date_is_not_confirmed(day, flag):
    t = tx((BUY[0], day, *BUY[2:]))
    assert flag in t["flags"] and not t["is_open_market_buy"]


@pytest.mark.parametrize("sec,review", [("보통주 신주인수권증서", False), ("전환사채(보통주)", False), ("-", True), ("주권", True)])
def test_security_kind(sec, review):
    t = tx((*BUY[:2], sec, *BUY[3:]))
    assert not t["is_open_market_buy"] and t["needs_review"] == review


def test_totals_that_disagree_make_the_report_partial():
    o = run("20261230000001", D002, d002([BUY], net="5,000"))
    assert o["insider"]["parse_status"] == "PARTIAL" and o["insider_tx"][0]["needs_review"] and not o["insider_tx"][0]["is_open_market_buy"]


def test_merged_quantity_cell_counts_once():
    t = d002([BUY, BUY], net="10")
    i = t.rindex("<TR>")
    one, two = t[:i], t[i:]
    for k in ("RPT_RSN", "MDF_DM", "STR_KND"):
        one = one.replace(f'<TU AUNIT="{k}"', f'<TU ROWSPAN="2" AUNIT="{k}"')
    for k in ("BFR_STK_CNT", "MDF_STK_CNT", "AFR_STK_CNT"):
        one = one.replace(f'<TE ACODE="{k}"', f'<TE ROWSPAN="2" ACODE="{k}"')
    o = run("20261230000001", D002, one + "<TR>" + two[two.index('<TE ACODE="ACI_AMT2"'):])
    assert [x["qty_delta"] for x in o["insider_tx"]] == [10] and "MERGED_QUANTITY_CELL" in o["insider"]["warnings"]


def test_old_change_in_d001_is_normal_after_the_previous_report():
    t = d001([("장내매수(+)", "2024-11-03", "의결권있는 주식", "0", "10", "10", "1,000")])
    assert run("20261230000001", D001, t)["insider_tx"][0]["is_open_market_buy"]
    prev = '<TABLE-GROUP ACLASS="BFR_IFR"><TABLE><TR><TU AUNIT="BFR_RPT_DT" AUNITVALUE="20251201">2025-12-01</TU></TR></TABLE></TABLE-GROUP>'
    x = run("20261230000001", D001, t.replace("<BODY>", "<BODY>" + prev))["insider_tx"][0]
    assert "EVENT_DATE_IMPLAUSIBLE" in x["flags"]


def test_footnote_mark_never_eats_price_digits():
    assert insider.unit_price("(주)1655") == (None, None, "PRICE_UNREADABLE")


def test_merged_name_cell_and_missing_name_in_d001():
    r = BUY[:7]
    t = d001([r, r])
    i = t.rindex('<TE ACODE="SPC_NM">')
    j = t.index('<TU AUNIT="MDF_DT"', i)
    merged = (t[:i] + t[j:]).replace('<TE ACODE="SPC_NM">', '<TE ROWSPAN="2" ACODE="SPC_NM">').replace('<TE ACODE="SPC_ID2">', '<TE ROWSPAN="2" ACODE="SPC_ID2">')
    a, b = run("20261230000001", D001, merged)["insider_tx"]
    assert a["person_key"] == b["person_key"] and b["qty_delta"] == 10
    lost = run("20261230000001", D001, t[:i] + t[j:])["insider_tx"][1]
    assert "NO_PERSON" in lost["flags"] and not lost["is_open_market_buy"]


def test_conversion_price_is_not_the_price_paid():
    t = run("20261230000001", D001, d001([("CB인수(+)", "2026-12-28", "전환사채권", "-", "10", "10", "1,655 (-)")]))["insider_tx"][0]
    assert (t["unit_price"], t["conversion_price"]) == (None, 1655)


# ---------------------------------------------------------------- 정정 표시
@pytest.mark.parametrize("name,text", [(D002, d002([BUY])), (PI, paid_in("800"))])
def test_correction_title_without_block_is_never_a_second_original(name, text):
    a, b = run("20261228000001", name, text), run("20261230000001", "[기재정정]" + name, text)
    recs = [(o["insider"] or o["dilution"][0]) for o in (a, b)]
    assert recs[1]["is_correction"] and recs[1]["needs_review"]
    live, review = chain.as_of(chain.link(recs), "20270105")
    assert len(live) == 1 and [x["rcept_no"] for x in review] == ["20261230000001"]


HEAD = "<table><tr><td><span>2. 정정관련 공시서류제출일</span></td><td><span class='xforms_input'>2026-12-28</span></td></tr></table>"


@pytest.mark.parametrize("head,live_delta,n_review", [(HEAD, [40], 0), ("", [42], 1)])
def test_corrected_reprice_replaces_the_event(head, live_delta, n_review):
    a = run("20261228900001", "전환가액의조정 (제2회차)", _krx([("2", "1,000", "700", "100", "142")]))["dilution"]
    b = run("20261229900001", "[기재정정]전환가액의조정 (제2회차)", _krx([("2", "1,000", "710", "100", "140")]).replace("<body>", "<body>" + head))["dilution"]
    f = chain.link(a + b)
    live, review = chain.events_as_of(f, "20261231")
    assert [x["potential_share_delta"] for x in live] == live_delta and len(review) == n_review
    assert chain.as_of(f, "20261231") == ([], [])


# ---------------------------------------------------------------- 철회
@pytest.mark.parametrize("text,want", [
    ("제3자배정 유상증자(상환전환우선주) 결정 철회", "FULL"), ("채무상환을 위한 전환사채 발행 철회", "FULL"), ("타법인 주식 취득 목적 유상증자 결정 철회", "FULL"),
    ("제5회차 CB 발행결정 철회", "FULL"), ("신주발행 결정 철회", "FULL"), ("제3자배정증자 결정 철회", "FULL"), ("제5회차 전환사채 발행 결정 일부 취소", "PARTIAL"),
    ("유상증자 결의 취소 소송 제기", None), ("최대주주 유상증자 참여 철회", None), ("전환사채 만기전 취득 결정 철회", None), ("무상증자 결정 철회", None),
    ("자기주식 취득 신탁계약 해지", None), ("단일판매 공급계약 해제", None)])
def test_withdrawal_scope(text, want):
    assert titles.withdrawal_scope(text) == want
    assert (titles.classify(f"기타주요경영사항({text})").kind == "WITHDRAWAL_NOTICE") == bool(want)


def test_withdrawal_title_variants():
    assert titles.classify("기타경영사항(자율공시)(유상증자 결정 철회)").needs_document
    t = titles.classify("기타주요경영사항(종속회사 유상증자 결정 철회)")
    assert t.subsidiary and not t.needs_document


def notice(why, body="최초공시제출일 및 이사회일:2026년 12월 16일"):
    def line(a, b):
        return f'<tr><td><span>{a}</span></td><td><span class="xforms_input">{b}</span></td></tr>'
    return f"<html><body><table>{line('1. 제출사유', why)}{line('2. 주요내용', body)}</table></body></html>"


def withdraw(why):
    o = run("20261228900001", f"기타주요경영사항({why})", notice(why))
    assert o["status"] == "PARSED", o["error"]
    return o["dilution"]


def test_joint_withdrawals_close_each_issue():
    base = [dil("20261216000001", PI, paid_in("1,000")), dil("20261216000002", CBN, cb("4")), dil("20261216000003", CBN, cb("5"))]
    live = chain.as_of(chain.link(base + withdraw("제4회차 및 제5회차 전환사채 발행결정 철회")), "20261231")[0]
    assert [x["instrument"] for x in live] == ["PAID_IN"]
    live = chain.as_of(chain.link(base[:2] + withdraw("유상증자 및 전환사채 발행 결정 철회")), "20261231")[0]
    assert live == []


def test_partial_withdrawal_keeps_the_issue_live_but_marked():
    f = chain.link([dil("20261216000001", CBN, cb("5"))] + withdraw("제5회차 전환사채 발행 결정 일부 취소"))
    live, review = chain.as_of(f, "20261231")
    assert len(live) == len(review) == 1 and live[0]["pending_review"]


def _corr(text):
    return f"<TABLE><TR><TD>항 목</TD><TD>정정사유</TD></TR><TR><TD>1. 신주</TD><TD>{text}</TD></TR></TABLE>"


@pytest.mark.parametrize("text", ["유상증자(2026.12.16 공시) 결정의 철회", "납입 불이행으로 인한 철회", "유상증자 결정 전체 해제", "인수인 납입 포기에 따른 미발행"])
def test_withdrawal_words_with_numbers_go_to_review(text):
    assert dil("20261226000001", "[기재정정]" + PI, paid_in("1,000", first="2026-12-16", corr_body=_corr(text)))["action"] == "NEEDS_REVIEW"


@pytest.mark.parametrize("text", ["발행회사의 영업허가가 취소된 경우 사채권자는 조기상환을 청구할 수 있다", "발행회사는 매도청구권 행사를 철회할 수 없다"])
def test_bond_terms_are_not_a_withdrawal(text):
    assert dil("20261226000001", "[기재정정]" + CBN, cb("5", first="2026-12-16", corr_body=_corr(text)))["action"] == "AMENDED_ISSUE"


def test_absent_labels_fail_instead_of_reading_as_withdrawn():
    t = cb(first="2026-12-16", corr_body=WD, form="11325")
    for k in ("STK_CNT", "EXE_PRC", "DNM_SUM"):
        t = t.replace(k, "XX_" + k)
    o = run("20261226000001", "[기재정정]주요사항보고서(신주인수권부사채권발행결정)", t)
    assert o["status"] == "FAILED" and o["dilution"] == []
    one = cb("5").replace("STK_CNT", "XX")
    e = dil("20261226000002", CBN, one)
    assert e["parse_status"] == "PARTIAL" and e["needs_review"]


# ---------------------------------------------------------------- 가격 조정·전환청구
@pytest.mark.parametrize("text,want", [("본 사채 발행 후 매 3개월 경과에 따른 시가 조정", "MARKET"), ("사채 발행조건에 따른 전환가액 조정", None),
                                       ("주가가 액면가를 하회함에 따른 전환가액 조정", None), ("액면분할에 따른 조정", "CORPORATE_ACTION")])
def test_reprice_cause_that_was_wrong(text, want):
    assert dilution.reprice_cause(text) == want


def test_rows_with_odd_or_repeated_series_are_kept():
    for a, b in (("3-1", "3-2"), ("3", "3")):
        es = run("20261228900001", "전환가액의조정", _krx([(a, "1,000", "700", "100", "142"), (b, "1,000", "700", "50", "71")]))["dilution"]
        assert [e["potential_share_delta"] for e in es] == [42, 21] and all(e["needs_review"] for e in es)


def test_downward_price_called_corporate_action_is_reviewed():
    t = _krx([("3", "1,000", "700", "100", "142")]).replace("시가하락에 따른 조정", "감자에 따른 조정")
    assert run("20261228900001", "전환가액의조정", t)["dilution"][0]["needs_review"]


def test_named_security_is_not_overridden_by_the_title():
    def t(kind):
        return _krx([("3", "1,000", "700", "100", "142")]).replace("<table>", f"<table><tr><td><span>2. 증권의 종류</span></td><td colspan=3><span class='xforms_input'>{kind}</span></td></tr>")
    got = [run("20261228900001", "전환가액의조정", t(k))["dilution"][0]["instrument"] for k in ("제3회차 전환사채", "상환전환우선주", "제3회차 전환사채, 제4회차 신주인수권부사채")]
    assert got == ["CB", "PREFERRED", None]


def _conv(rows, total):
    def c(x, v=True):
        return f"<td><span{' class=xforms_input' if v else ''}>{x}</span></td>"
    h = "".join(c(x, False) for x in ("청구일자", "회차", "종류", "전환가액", "발행한 주식수", "상장일 또는 예정일"))
    return (f"<html><body><table><tr>{c('1. 전환청구권 행사주식수 누계 (주)', False)}{c(total)}</tr></table><table><tr>{h}</tr>"
            + "".join("<tr>" + "".join(c(x) for x in r) + "</tr>" for r in rows) + "</table></body></html>")


def test_conversion_by_security_and_series():
    es = run("20261228900001", "전환청구권ㆍ신주인수권ㆍ교환청구권행사", _conv([("2026-12-23", "3", "전환사채", "500", "400", "2027-01-15"), ("2026-12-24", "3", "전환사채", "500", "600", "2027-01-15"),
                                                                       ("2026-12-24", "3", "신주인수권부사채", "500", "2,000", "2027-01-15"), ("합계", "-", "-", "-", "3,000", "-")], "3,000"))["dilution"]
    assert [(e["instrument"], e["new_shares"], e["effective_date"], e["needs_review"]) for e in es] == [("CB", 1000, "20261224", False), ("BW", 2000, "20261224", False)]


@pytest.mark.parametrize("second", [[("2026-12-24", "3", "전환사채", "500", "약 2,000", "-")], []])
def test_conversion_total_that_disagrees_is_partial(second):
    e = run("20261228900001", "전환청구권행사", _conv([("2026-12-23", "3", "전환사채", "500", "1,000", "-")] + second, "3,000"))["dilution"][0]
    assert e["parse_status"] == "PARTIAL" and e["needs_review"]


# ---------------------------------------------------------------- 사슬·시점
def test_unread_original_blocks_a_wrong_link():
    """같은 날 원본 둘 가운데 하나를 못 읽었으면, 읽은 쪽에 덮어쓰지 않는다."""
    failed = parse_filing(row("20261127000001", PI), None)
    b = dil("20261127000002", PI, paid_in("500", allottee="을조합"))
    c = dil("20261218000001", "[기재정정]" + PI, paid_in("1,200", first="2026-11-27", allottee="갑조합"))
    f = chain.link([b, c], failed=[failed])
    live, review = chain.as_of(f, "20261231")
    assert [x["new_shares"] for x in live] == [500] and {x["chain_status"] for x in review} == {"AMBIGUOUS", "UNPARSED"}
    assert chain.link([b, c])[1]["needs_review"]                       # 못 읽은 것을 안 넘겨도 대상자가 바뀐 것은 표시


def test_unread_correction_shows_up_for_review():
    bad = parse_filing(row("20261220000001", "[기재정정]" + PI), b"<html>busy</html>")
    live, review = chain.as_of(chain.link([dil("20261216000001", PI, paid_in("1,000"))], failed=[bad]), "20261231")
    assert len(live) == 1 and [x["rcept_no"] for x in review] == ["20261220000001"]


CAL = ["20261224", "20261228", "20261229", "20261230"]


def _t(no, form, rows, **kw):
    return run(no, {"D002": D002, "D001": D001}[form], d002(rows) if form == "D002" else d001([r[:7] for r in rows]), **kw)["insider_tx"]


def test_duplicate_is_known_only_after_its_twin_is_filed():
    a = _t("20261230000001", "D002", [("장내매수(+)", "2026-12-30", "보통주", "0", "10", "10", "1,000", "-")])
    b = _t("20261228000001", "D001", [("장내매수(+)", "2026-12-28", "의결권있는 주식", "0", "10", "10", "1,000", "-")])
    assert chain.mark_cross_form(a + b, CAL)[1]["duplicate_known_from"] == "20261230"
    assert chain.mark_cross_form(a + b, CAL, day="20261229")[1]["duplicate_of"] is None


def test_original_and_corrected_d001_both_find_the_twin():
    g = ("증여(-)", "2026-12-28", "보통주", "30", "-10", "20", "-", "-")
    t = _t("20261230000001", "D002", [g]) + _t("20261230000002", "D001", [g]) + _t("20261231000001", "D001", [g])
    assert [x["duplicate_of"] for x in chain.mark_cross_form(t)] == [None, "20261230000001-001", "20261230000001-001"]


def test_split_fills_match_by_daily_sum():
    a = _t("20261230000001", "D002", [("장내매수(+)", "2026-12-30", "보통주", "0", "10", "10", "1,000", "-")])
    b = _t("20261230000002", "D001", [("장내매수(+)", "2026-12-28", "의결권있는 주식", "0", "4", "4", "1,000", "-"), ("장내매수(+)", "2026-12-28", "의결권있는 주식", "4", "6", "10", "1,000", "-")])
    got = chain.mark_cross_form(a + b, CAL)[1:]
    assert all(x["duplicate_of"] and "DUPLICATE_BY_DAILY_SUM" in x["flags"] for x in got)
    assert "CROSS_FORM_UNRESOLVED" in chain.mark_cross_form(a + b[:1], CAL)[1]["flags"]


# ---------------------------------------------------------------- 저장
@pytest.fixture
def con():
    c = sqlite3.connect(":memory:")
    store.create(c)
    return c


def test_failed_filing_can_be_replaced_but_parsed_cannot(con):
    r = row("20261230000001", D002)
    good, bad = parse_filing(r, zipped(d002([BUY]))), parse_filing(r, None)

    def state():
        return con.execute("SELECT status,error,(SELECT COUNT(*) FROM insider_tx) FROM filing").fetchall()
    assert store.save(con, r, bad) and state() == [("FAILED", "본문 없음", 0)]
    assert store.save(con, r, good) and state() == [("PARSED", None, 1)]
    assert not store.save(con, r, bad) and not store.save(con, r, good) and state() == [("PARSED", None, 1)]


def test_save_is_all_or_nothing(con):
    r = row("20261230000001", D002)
    o = parse_filing(r, zipped(d002([BUY])))
    o["insider_tx"][0]["event_date_basis"] = "WRONG"
    with pytest.raises(sqlite3.IntegrityError):
        store.save(con, r, o)
    assert con.execute("SELECT (SELECT COUNT(*) FROM filing),(SELECT COUNT(*) FROM insider_report)").fetchone() == (0, 0)


def test_links_are_saved_after_the_fact(con):
    items = [(row("20261216000001", PI), paid_in("1,000")), (row("20261220000001", "[기재정정]" + PI), paid_in("800", first="2026-12-16"))]
    recs = []
    for r, t in items:
        o = parse_filing(r, zipped(t))
        store.save(con, r, o)
        recs += o["dilution"]
    store.save_links(con, chain.link(recs))
    assert con.execute("SELECT chain_id,chain_status FROM dilution_event ORDER BY rcept_no").fetchall() == [("20261216000001", "ROOT"), ("20261216000001", "LINKED")]
    with pytest.raises(LookupError):
        store.save_links(con, chain.link([dil("20261217000001", PI, paid_in("1"))]))




# ---------------------------------------------------------------- 변이 시험에서 살아남았던 자리
def test_long_quoted_terms_are_ignored():
    long = "본 계약에서 정한 선행조건이 납입기일까지 충족되지 아니하는 경우 당사자들은 서면 합의에 따라 계약을 취소하고 이미 지급한 금원을 반환하기로 하며 이의를 제기하지 않는다"
    assert len(long) > 60
    assert dil("20261226000001", "[기재정정]" + PI, paid_in("1,000", first="2026-12-16", corr_body=_corr(long)))["action"] == "AMENDED_ISSUE"


def test_krx_table_headings_stay_inside_their_section():
    from kr_filing_parser.doc import read_text
    got = dict(dilution.krx_rows(read_text(_krx([("2", "1,000", "700", "100", "142")]))))
    assert got["3. 조정사유"] == {"": "시가하락에 따른 조정"} and got["5. 조정가액 적용일"] == {"": "2026-12-28"}


def test_a_later_confirmed_version_clears_the_pending_mark():
    c = "[기재정정]" + PI
    f = chain.link([dil("20261216000001", PI, paid_in("1,000")), dil("20261220000001", c, paid_in("900", first="2026-12-16", corr_body=WD)),
                    dil("20261226000001", c, paid_in("800", first="2026-12-16"))])
    live, review = chain.as_of(f, "20261221")
    assert [x["new_shares"] for x in live] == [1000] and live[0]["pending_review"] and len(review) == 1
    live, review = chain.as_of(f, "20261231")
    assert [x["new_shares"] for x in live] == [800] and not live[0]["pending_review"] and review == []


# ---------------------------------------------------------------- 2차 검토
@pytest.mark.parametrize("body", [
    _corr("배정대상자 청약 포기에 따른 유상증자 결정 철회"), _corr("청약 미달로 유상증자 결정 철회"), "<P>정정사유 : 유상증자 결정 철회</P>",
    _corr("당사는 급변한 시장 상황과 투자자와의 협의 결과 등을 종합적으로 고려하여 주주가치 보호를 위해 이사회 결의를 거쳐 본 유상증자 결정을 철회하기로 결의함")])
def test_withdrawal_reason_is_seen_wherever_it_is_written(body):
    c = "[기재정정]" + PI
    assert dil("20261226000001", c, paid_in("1,000", first="2026-12-16", corr_body=body))["action"] == "NEEDS_REVIEW"
    assert dil("20261226000001", c, paid_in("-", first="2026-12-16", corr_body=body))["action"] == "NEEDS_REVIEW"


@pytest.mark.parametrize("text,want", [
    ("신주발행금지 가처분 인용에 따른 유상증자 결정 철회", "FULL"), ("회생절차 개시신청에 따른 전환사채 발행 결정 철회", "FULL"), ("유상증자 청약 미달에 따른 발행 취소", "FULL"),
    ("제3자배정 유상증자 청약 미이행에 따른 유상증자 결정 철회", "FULL"), ("유무상증자 결정 철회", "FULL"), ("유상증자 결정 취소를 구하는 소송", None),
    ("제5회차 전환사채 콜옵션 행사 철회", None), ("제5회차 전환사채 전환가액 조정 취소", None),
    ("제5회차 전환사채 발행 대상자 변경 및 기존 투자계약 해제", "PARTIAL"), ("타법인 전환사채 인수결정 철회", "PARTIAL")])
def test_withdrawal_scope_second_pass(text, want):
    assert titles.withdrawal_scope(text) == want


def test_withdrawn_issue_is_not_revived_by_a_later_correction():
    f = chain.link([dil("20261216000001", PI, paid_in("1,000"))] + withdraw("유상증자 결정 철회")
                   + [dil("20261229000001", "[기재정정]" + PI, paid_in("1,000", first="2026-12-16"))])
    live, review = chain.as_of(f, "20261231")
    assert live == [] and [x["rcept_no"] for x in review] == ["20261229000001"]


def test_corrected_withdrawal_notice_does_not_cancel_a_new_issue():
    why = "유상증자 결정 철회"
    again = run("20261230900001", f"[기재정정]기타주요경영사항({why})", notice(why).replace("<body>", "<body>" + HEAD))["dilution"]
    f = chain.link([dil("20261216000001", PI, paid_in("1,000"))] + withdraw(why) + [dil("20261228000005", PI, paid_in("7,000"))] + again)
    assert [x["new_shares"] for x in chain.as_of(f, "20270110")[0]] == [7000]


def test_corrected_conversion_replaces_the_whole_filing():
    one = ("2026-12-23", "3", "전환사채", "500", "1,000", "-")
    a = run("20261228900001", "전환청구권행사", _conv([one, ("2026-12-23", "4", "전환사채", "500", "500", "-")], "1,500"))["dilution"]
    b = run("20261230900001", "[기재정정]전환청구권행사", _conv([("2026-12-23", "3", "전환사채", "500", "1,500", "-")], "1,500").replace("<body>", "<body>" + HEAD))["dilution"]
    f = chain.link(a + b)
    assert sum(x["new_shares"] for x in chain.events_as_of(f, "20261229")[0]) == 1500
    assert [(x["series"], x["new_shares"]) for x in chain.events_as_of(f, "20261231")[0]] == [(3, 1500)]


def test_correction_citing_the_previous_version():
    def c(no, qty, cited=None, name="전환청구권행사"):
        t = _conv([("2026-12-10", "3", "전환사채", "500", qty, "-")], qty)
        if cited:
            t, name = t.replace("<body>", "<body>" + HEAD.replace("2026-12-28", cited)), "[기재정정]" + name
        return run(no, name, t)["dilution"]
    a, a1, b, a2 = c("20261210900001", "1,000"), c("20261214900001", "1,100", "2026-12-10"), c("20261214900009", "5,000"), c("20261216900001", "1,200", "2026-12-14")
    live, _ = chain.events_as_of(chain.link(a + a1 + a2), "20261231")
    assert [x["new_shares"] for x in live] == [1200]
    f = chain.link(a + a1 + b + a2)
    live, review = chain.events_as_of(f, "20261231")
    assert sorted(x["new_shares"] for x in live) == [1100, 5000] and [x["chain_status"] for x in review] == ["AMBIGUOUS"]


def test_joint_withdrawal_with_a_date_per_series():
    why = "제4회차 및 제5회차 전환사채 발행결정 철회"
    w = run("20261228900001", f"기타주요경영사항({why})", notice(why, "최초공시제출일 및 이사회일:2026-11-02 (제4회차), 2026-12-16 (제5회차)"))["dilution"]
    f = chain.link([dil("20261102000001", CBN, cb("4")), dil("20261216000001", CBN, cb("5"))] + w)
    assert chain.as_of(f, "20261231") == ([], [])


def test_unread_conversion_is_listed_with_events():
    f = chain.link([], failed=[parse_filing(row("20261210900001", "전환청구권행사(제3회차)"), None)])
    assert len(chain.events_as_of(f, "20261231")[1]) == 1 and chain.as_of(f, "20261231") == ([], [])


def test_same_trade_a_few_days_apart_is_not_silent_and_survives_the_db(con):
    """D002 에 결제일 대신 체결일을 적었다면 +2거래일 규칙이 빗나간다 — 조용히 두 번 세지 않는다."""
    buy = ("장내매수(+)", "2026-12-28", "보통주", "0", "10", "10", "1,000", "-")
    txs = []
    for no, name, t in (("20261230000001", D002, d002([buy])), ("20261230000002", D001, d001([buy[:7]]))):
        r = row(no, name)
        o = parse_filing(r, zipped(t))
        store.save(con, r, o)
        txs += o["insider_tx"]
    for cal, want in ((CAL, "UNRESOLVED"), (None, "NO_CALENDAR")):
        got = chain.mark_cross_form(txs, cal)
        assert got[1]["needs_review"]
        store.save_links(con, txs=got)
        assert con.execute("SELECT duplicate_status FROM insider_tx ORDER BY tx_id").fetchall() == [("NONE",), (want,)]


def test_link_doubts_survive_the_db(con):
    recs = []
    for r, t in ((row("20261216000001", PI), paid_in("1,000", allottee="갑")), (row("20261220000001", "[기재정정]" + PI), paid_in("800", first="2026-12-16", allottee="을"))):
        o = parse_filing(r, zipped(t))
        store.save(con, r, o)
        recs += o["dilution"]
    store.save_links(con, chain.link(recs))
    got = con.execute("SELECT link_review,link_warnings FROM dilution_event ORDER BY rcept_no").fetchall()
    assert got == [(0, "[]"), (1, '["ALLOTTEE_CHANGED"]')]
