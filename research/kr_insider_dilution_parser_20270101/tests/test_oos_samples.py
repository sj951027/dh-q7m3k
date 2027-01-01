# -*- coding: utf-8 -*-
"""2차 실물 22건(처음 보는 공시로 잰 뒤 회귀 표본으로 삼음)과 거기서 틀렸던 것들."""
import pytest
from check_samples import DIL, FIL, TX, stated_price
from helpers import OOS_GOLD, cb, paid_in, sample
from test_edge_cases import BUY, CBN, PI, dil, run, tx
from test_review_regressions import notice

from kr_filing_parser import chain, insider
from kr_filing_parser.pipeline import parse_filing

# 잘못 읽은 것이 아니라 정의가 갈린 칸: 정답표는 철회된 발행의 예정 가격·금액을 적고, 전환우선주 유상증자를 PREFERRED 로 본다
DEFINITION = {("20261110900357", "issue_or_new_price"), ("20261015900428", "proceeds_total"),
              ("20251027900619", "issue_or_new_price"), ("20251027900619", "instrument")}


@pytest.mark.parametrize("no", sorted(OOS_GOLD))
def test_second_batch(no):
    g, o = OOS_GOLD[no], parse_filing(*sample(no))
    assert o["status"] == "PARSED", o["error"]
    if "events" in g:
        assert len(o["dilution"]) == len(g["events"])
        for e, x in zip(g["events"], o["dilution"]):
            ks = [k for k in DIL if (no, k) not in DEFINITION]
            assert {k: e[k] for k in ks} == {k: x[DIL[k]] for k in ks}
            assert not x["needs_review"] and x["parse_status"] == "OK"
    else:
        assert {k: o["insider"][k] for k in FIL} == {k: g[k] for k in FIL}
        assert len(o["insider_tx"]) == len(g["txs"])
        for t, x in zip(g["txs"], o["insider_tx"]):
            x = dict(x, stated_price=stated_price(x))
            assert {k: t[k] for k in TX} == {k: x[p] for k, p in TX.items()} and not x["needs_review"]


@pytest.mark.parametrize("no,first", [("20261110900357", ["20260122"]), ("20261015900428", ["20260123", "20260123"]), ("20251027900619", ["20250609", "20250609"]),
                                      ("20261012900618", ["20261001"])])
def test_withdrawal_target_date(no, first):
    """세 회사가 세 가지로 적었다: 관련공시 목록만 · '공시서류 최초 제출일' · 결의일(6/6)은 공시일(6/9)과 다름."""
    assert [e["withdraws_first_filed"] for e in parse_filing(*sample(no))["dilution"]] == first


def test_exchange_correction_links_to_its_original():
    f = chain.link(parse_filing(*sample("20260910900380"))["dilution"] + parse_filing(*sample("20260911900450"))["dilution"])
    live, review = chain.events_as_of(f, "20261231")
    assert [(x["prev_price"], x["price"], x["potential_share_delta"]) for x in live] == [(5531, 3872, 387327)] and not review


def _two(why, n_orig):
    f = [dil(f"2026121600000{i + 1}", PI, paid_in("1,000")) for i in range(n_orig)]
    return chain.as_of(chain.link(f + run("20261228900001", f"기타주요경영사항({why})", notice(why))["dilution"]), "20261231")


def test_notice_withdrawing_two_issues():
    assert _two("유상증자 결정 철회 2건", 2) == ([], [])
    live, review = _two("유상증자 결정 철회 2건", 3)              # 셋 중 둘 — 어느 둘인지 모른다
    assert len(live) == 3 and len(review) == 2
    live, review = _two("유상증자 결정 철회", 2)                  # 둘 중 하나
    assert len(live) == 2 and len(review) == 1


def test_related_list_is_read_per_series():
    body = ("개요 ※관련공시 - 제 6회차 전환사채권발행결정 2026.10.08 [정정] 주요사항보고서(전환사채권발행결정) 2026.01.23 주요사항보고서(전환사채권발행결정) "
            "- 제 8회차 전환사채권발행결정 2026.10.08 [정정] 주요사항보고서(전환사채권발행결정) 2026.02.02 주요사항보고서(전환사채권발행결정) 2025.12.01 주요사항보고서(유상증자결정)")
    why = "제6회차, 제8회차 전환사채발행결정 철회"
    assert [e["withdraws_first_filed"] for e in run("20261228900001", f"기타주요경영사항({why})", notice(why, body))["dilution"]] == ["20260123", "20260202"]


@pytest.mark.parametrize("remark,want,review", [("대여주식상환", "PLEDGE_OR_LOAN", False), ("ETF설정", "OTHER", False), ("상속", "INHERITANCE", False),
                                               ("장내매수", "OTHER", False), ("-", "UNKNOWN", True)])
def test_other_reason_is_read_from_the_remark(remark, want, review):
    t = tx(("기타(+)", *BUY[1:7], remark))
    assert (t["econ_class"], t["needs_review"], t["is_open_market_buy"]) == (want, review, False)


def test_option_written_as_appraisal_right():
    assert insider.classify_reason("주식매수청구권 행사(+)", 1)[0] == "OPTION_EXERCISE"
    assert insider.classify_reason("주식매수청구권 행사(-)", -1)[0] == "UNKNOWN"


def test_title_and_bond_form_must_agree():
    assert run("20261226000001", CBN, cb(form="11325"))["status"] == "FAILED"
    assert run("20261226000001", "주요사항보고서(신주인수권부사채권발행결정)", cb(form="11324"))["status"] == "FAILED"
