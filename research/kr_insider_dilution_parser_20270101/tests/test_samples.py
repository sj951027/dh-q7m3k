# -*- coding: utf-8 -*-
"""실물 공시 19건(개인정보 가림)을 눈가림 정답표와 칸마다 대조."""
import sqlite3

import pytest
from check_samples import DIL, FIL, TX, stated_price
from helpers import GOLD, OOS_ROWS, ROWS, sample

from kr_filing_parser import chain, store
from kr_filing_parser.pipeline import parse_filing

INS = {f["rcept_no"]: f for f in GOLD["insider_a"]["filings"]}
DILG = {f["rcept_no"]: f for f in GOLD["dilution"]["filings"]}


def parse(no):
    o = parse_filing(*sample(no))
    assert o["status"] == "PARSED", o["error"]
    return o


def test_two_blind_labellers_agree():
    b = {f["rcept_no"]: f for f in GOLD["insider_b"]["filings"]}
    assert b == INS and set(INS) | set(DILG) == set(ROWS)


@pytest.mark.parametrize("no", sorted(INS))
def test_insider_sample(no):
    g, o = INS[no], parse(no)
    assert {k: o["insider"][k] for k in FIL} == {k: g[k] for k in FIL}
    assert o["insider"]["parse_status"] == "OK" and o["insider"]["warnings"] == []
    assert len(o["insider_tx"]) == len(g["txs"])
    for a, b in zip(g["txs"], o["insider_tx"]):
        b = dict(b, stated_price=stated_price(b))
        assert {k: a[k] for k in TX} == {k: b[p] for k, p in TX.items()}
        assert a["event_after_filing_date"] == ("EVENT_AFTER_FILING" in b["flags"])


@pytest.mark.parametrize("no", sorted(DILG))
def test_dilution_sample(no):
    g, o = DILG[no], parse(no)
    assert len(o["dilution"]) == 1
    e = o["dilution"][0]
    assert {k: g[k] for k in DIL} == {k: e[p] for k, p in DIL.items()}
    assert e["parse_status"] == "OK" and not e["needs_review"] and e["warnings"] == []


def test_real_correction_replaces_original():
    """플래스크: 같은 날 원본·정정. 더하면 832만 주 매도로 두 배가 된다."""
    f = chain.link([parse("20261231000032")["insider"], parse("20261231000225")["insider"]])
    assert [x["chain_status"] for x in f] == ["ROOT", "LINKED"]
    live, review = chain.as_of(f, "20261231")
    assert [x["rcept_no"] for x in live] == ["20261231000225"] and not review
    assert sum(x["net_delta"] for x in live) == -4160000


def test_upward_reprice_by_reverse_split_is_not_dilution_change():
    e = parse("20261125800506")["dilution"][0]
    assert e["price"] > e["prev_price"] and e["potential_share_delta"] is None


def test_market_reprice_adds_only_the_increase():
    e = parse("20261125900408")["dilution"][0]
    assert e["potential_share_delta"] == 9960159 - 6973500 and e["new_shares"] is None


def test_everything_fits_the_schema():
    con = sqlite3.connect(":memory:")
    store.create(con)
    for no in ROWS:
        for _ in range(2):                         # 두 번 넣어도 한 번
            store.save(con, ROWS[no], parse_filing(*sample(no)))
    n = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("filing", "insider_report", "insider_tx", "dilution_event")}
    assert n == {"filing": 19, "insider_report": 12, "insider_tx": 19, "dilution_event": 7}
    assert con.execute("SELECT SUM(qty_delta) FROM insider_tx WHERE is_open_market_buy=1").fetchone()[0] == 15400


def test_fixtures_carry_no_personal_data():
    import re
    for no in (*ROWS, *OOS_ROWS):
        raw = sample(no)[1]
        import io
        import zipfile
        t = zipfile.ZipFile(io.BytesIO(raw)).read(f"{no}.xml").decode()
        assert not re.search(r"[\w.*-]+@[\w-]+\.\w+|\b0\d{1,2}-\d{3,4}-\d{4}\b|\b\d{3}-\d{2}-\d{5}\b", t)
        for code in ("IFR_NM", "SPC_NM", "RSP_MAN", "PART", "ISSU_NM"):
            for v in re.findall(rf'ACODE="{code}"[^>]*>(?:\s*<[^>]+>)*\s*([^<]*)', t):
                assert re.fullmatch(r"가명\d\d|-|", v.strip()), (no, code)
