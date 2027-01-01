# -*- coding: utf-8 -*-
"""정규장 공식 종가 수집기 시험 — 가짜 서버와 임시 DB 만. 네트워크·운영 DB 를 건드리지 않는다.

실행: python -X utf8 -m pytest research/official_close_collector_20270101 -q
숫자는 꾸민 것이고, 꼴은 실측에서 왔다: 247540 의 2026-08(권리락 1.5% 가 야후에 빠짐) · 203400(병합 5배가 빠짐) · 야후 2026-03-27·04-01(종가만 틀림) · 9/14 부터 네이버 종가에 장외 가격."""
import re
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import collect  # noqa: E402
import guard  # noqa: E402
import sources  # noqa: E402
import store  # noqa: E402

DAYS = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-08-03", "2026-10-30")]
EVE = datetime(2026, 10, 30, 20, 30)
PRE, POST = "20260820", "20261015"          # 장외 개장 앞·뒤의 하루


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("시험이 네트워크를 쓰려 했다")
    monkeypatch.setattr(sources.requests, "get", refuse)


def regular(days=DAYS, start=10000.0):
    """정규장 봉. 종가는 날마다 조금씩 다르다."""
    rows = {}
    for i, d in enumerate(days):
        c = start + 50 * (i % 9) + 10 * i
        rows[d] = [c - 30, c + 200, c - 200, c, 1000.0 + i]
    return sources._frame(rows)


def pair(days=DAYS, gap=120.0):
    """(야후, 네이버). 9/14 부터 네이버 종가만 장외 가격(정규장 + gap)이고 범위도 그만큼 넓다."""
    y = regular(days)
    n = y.copy()
    late = n.index >= guard.AFTER_MARKET
    n.loc[late, "close"] += gap
    n.loc[late, "high"] += gap
    return y, n


def by(rows):
    return {r.date: r for r in rows}


# ── 장외 가격 혼입 ────────────────────────────────────────────────
def test_after_market_price_never_enters():
    y, n = pair()
    got = by(guard.judge(y, n, now=EVE))
    assert all(r.ok and r.source == "yahoo" for r in got.values()) and len(got) == len(DAYS)
    assert got[POST].close == y.close[POST] != n.close[POST]
    assert (got[PRE].level, got[POST].level) == ("same", "range")


def test_naver_close_is_used_only_before_after_market():
    y, n = pair()
    got = by(guard.judge(y.iloc[:0], n, now=EVE))                       # 야후가 통째로 없을 때
    assert got[PRE].ok and got[PRE].source == "naver" and got[PRE].close == n.close[PRE]
    assert got["20260911"].ok and not got["20260914"].ok                # 경계 하루 앞뒤
    assert {r.reason for d, r in got.items() if d >= guard.AFTER_MARKET} == {"missing_yahoo"}
    assert all(r.close is None for r in got.values() if not r.ok)


def test_base_price_fills_missing_yahoo():
    y, n = pair()
    got = by(guard.judge(y.drop(POST), n, {POST: (y.close[POST], y.open[POST])}, EVE))[POST]
    assert got.ok and (got.source, got.level, got.close) == ("naver_base", "base", y.close[POST])
    off = by(guard.judge(y.drop(POST), n, {POST: (y.close[POST] * 2, y.open[POST])}, EVE))[POST]      # 권리락 전날의 조정된 기준가처럼 범위를 벗어남
    assert not off.ok and off.reason == "base_conflict"
    raw = by(guard.judge(y.drop(POST), n, {POST: (y.close[POST] * 1.01, y.open[POST] * 1.01)}, EVE))[POST]     # 수정 전 가격이면(범위 안이어도) 쓰지 않는다
    assert not raw.ok and raw.reason == "missing_yahoo" and raw.base is None


def test_base_price_catches_error_inside_the_range():
    y, n = pair()
    y.loc[POST, "close"] += 100                                          # 그날 고가~저가 안이라 범위로는 못 잡는다
    truth = y.close[POST] - 100
    assert by(guard.judge(y, n, now=EVE))[POST].ok
    got = by(guard.judge(y, n, {POST: (truth, y.open[POST])}, EVE))[POST]
    assert not got.ok and got.reason == "base_conflict"
    assert by(guard.judge(y, n, {POST: (truth * 1.1, y.open[POST] * 1.1)}, EVE))[POST].level == "range"      # 기준이 다른 기준가로는 막지도 확정하지도 않는다


def test_yahoo_turning_into_after_market_price_is_caught_by_day():
    tables = {}
    for i in range(25):
        y, n = pair(gap=120.0 if i % 5 else 0.0)                         # 평소: 다섯에 하나는 장외 종가가 정규장과 같다
        y.loc[POST, "close"] = n.close[POST]                             # 그날만 야후도 장외 종가
        tables[f"{i:06d}"] = guard.judge(y, n, now=EVE)
    assert set(guard.contaminated_days(tables)) == {POST}
    few = dict(list(tables.items())[:guard.SAME_MIN - 1])
    assert guard.contaminated_days(few) == {}                            # 종목이 적으면 판단하지 않는다


# ── 결측 ──────────────────────────────────────────────────────────
def test_missing_and_phantom_days():
    y, n = pair()
    y2 = pd.concat([y.drop(POST), sources._frame({"20261003": [1, 1, 1, 1, 1]})]).sort_index()      # 토요일의 가짜 봉
    got = by(guard.judge(y2, n, now=EVE))
    assert got[POST].reason == "missing_yahoo" and got["20261003"].reason == "not_trading_day"
    assert sum(not r.ok for r in got.values()) == 2


def test_day_missing_from_both_is_found_by_market_calendar():
    days = {f"{i:06d}": set(DAYS) for i in range(6)}
    days["000001"] = set(DAYS) - {POST}
    days["000002"] = set(DAYS[30:])                                      # 나중에 상장한 종목 — 앞은 결측이 아니다
    cal = guard.market_calendar(days)
    assert cal == DAYS
    assert guard.missing_days(days["000001"], cal) == [POST] and guard.missing_days(days["000002"], cal) == []
    assert guard.market_calendar({"000001": set(DAYS)}) == []


def test_today_bar_waits_until_close_and_full_volume():
    y, n = pair()
    last = DAYS[-1]
    assert last not in by(guard.judge(y, n, now=EVE.replace(hour=15, minute=59)))
    assert by(guard.judge(y, n, now=EVE.replace(hour=16, minute=0)))[last].ok
    y.loc[last, "volume"] *= 0.9                                         # 마감 동시호가 전에서 멈춘 야후 봉
    assert by(guard.judge(y, n, now=EVE))[last].reason == "unfinished"
    assert by(guard.judge(y, n, now=EVE + timedelta(days=3)))[last].reason == "unfinished"      # 날짜가 바뀌었다고 덜 들어온 봉을 통과시키지 않는다
    assert by(guard.judge(y, n, {last: (y.close[last], y.open[last])}, EVE + timedelta(days=3)))[last].ok       # 기준가가 확인해 주면 거래량은 안 본다


def test_halted_day_needs_verified_previous_close():
    y, n = pair()
    i = DAYS.index(POST)
    for d in DAYS[i:i + 2]:
        n.loc[d, ["open", "high", "low", "volume"]] = 0.0
        y.loc[d, "close"] = y.close[DAYS[i - 1]]
        n.loc[d, "close"] = y.close[DAYS[i - 1]]
    got = by(guard.judge(y, n, now=EVE))
    assert got[DAYS[i]].level == got[DAYS[i + 1]].level == "halted"
    y.loc[DAYS[i], "close"] *= 0.2                                       # 정지 중 야후만 기준이 달라도(203400 실측) 네이버 정지일 종가가 받쳐 준다
    got = by(guard.judge(y, n, now=EVE))
    assert got[DAYS[i]].ok and got[DAYS[i + 1]].ok
    y.loc[DAYS[i - 1], "close"] += 60                                    # 정지 전날 야후 종가가 (범위 안에서) 틀림 → 그날도, 정지일도 통과하지 못한다
    got = by(guard.judge(y, n, now=EVE))
    assert [got[d].reason for d in DAYS[i - 1:i + 2]] == ["base_conflict", "halted_unverified", "halted_unverified"]


# ── 야후 값의 오류 · 수정주가 배수 ─────────────────────────────────
def test_wrong_yahoo_close():
    y, n = pair()
    y.loc[PRE, "close"] += 90                                            # 범위 안 · 9/14 전에는 네이버 종가와 견줘 잡는다
    y.loc[POST, "close"] *= 0.9                                          # 범위 밖
    got = by(guard.judge(y, n, now=EVE))
    assert got[PRE].reason == "close_conflict" and got[POST].reason == "out_of_range"


@pytest.mark.parametrize("k", [1 / 0.985, 1 / 0.95, 0.2, 10.0])
def test_scale_difference_is_caught_row_by_row(k):
    y, n = pair()
    event = "20261001"
    y.loc[y.index < event, sources.COLS[:4]] *= k                        # 조정이 야후에만 안 들어간 꼴
    got = by(guard.judge(y, n, now=EVE))
    assert {d for d, r in got.items() if r.reason == "scale_mismatch"} == {d for d in DAYS if guard.AFTER_MARKET <= d < event}
    assert all(got[d].source == "naver" and got[d].close == n.close[d] for d in DAYS if d < guard.AFTER_MARKET)      # 9/14 전은 네이버 종가로
    assert all(got[d].source == "yahoo" for d in DAYS if d >= event)


def test_why_open_instead_of_v565_range_rule():
    """v5.65 의 범위 규칙은 ① 0.3% 안쪽의 배수 차이를 지나치고 ② 큰 차이를 잡으면 종목을 통째로 네이버(9/14 부터 장외 가격)로 돌린다."""
    import compare_sample
    for k, leak in ((1.0015, PRE), (1.015, POST)):
        y, n = pair()
        truth = regular().close
        y.loc[y.index < "20260903", sources.COLS[:4]] *= k
        assert abs(compare_sample.v565(y, n)[leak] - truth[leak]) > guard.WON
        got = by(guard.judge(y, n, now=EVE))
        assert got[PRE].source == "naver" and got[PRE].close == truth[PRE] and got[POST].close == truth[POST]


def test_jump_over_price_limit_holds_everything_after_until_adjusted_or_released():
    y, n = pair()
    event = "20261012"
    for t in (y, n):
        t.loc[t.index >= event, sources.COLS[:4]] *= 5                   # 병합 재개일 — 두 곳 다 아직 과거를 조정하지 않음
    got = by(guard.judge(y, n, now=EVE))
    assert {r.reason for d, r in got.items() if d >= event} == {"jump_over_limit"}
    assert all(r.ok for d, r in got.items() if d < event)
    assert all(r.ok for r in guard.judge(y, n, now=EVE, released={event}))
    for t in (y, n):
        t.loc[t.index < event, sources.COLS[:4]] *= 5                    # 며칠 뒤 과거가 조정됨
    assert all(r.ok for r in guard.judge(y, n, now=EVE))


def test_price_limit_move_is_not_a_jump():
    y, n = pair()
    i = DAYS.index(POST)
    for t in (y, n):
        t.loc[t.index >= POST, sources.COLS[:4]] *= y.close[DAYS[i - 1]] * 1.3 / y.close[POST] if t is y else 1
    f = y.close[POST] / regular().close[POST]
    n.loc[n.index >= POST, sources.COLS[:4]] *= f
    assert y.close[POST] / y.close[DAYS[i - 1]] == pytest.approx(1.3)
    assert by(guard.judge(y, n, now=EVE))[POST].ok


def test_link():
    a = {d: 1000.0 + 7 * i for i, d in enumerate(DAYS[:20])}
    assert guard.link(a, a)[0] == "same"
    assert guard.link(a, {d: round(v * 0.985) for d, v in a.items()})[::2] == ("adjusted", None)
    part = {d: (round(v * 0.985) if d < DAYS[15] else v) for d, v in a.items()}
    state, f, edge = guard.link(a, part)
    assert state == "adjusted" and f == pytest.approx(0.985, abs=5e-4) and edge == DAYS[15]
    assert guard.link(a, {**a, DAYS[10]: 1500.0})[0] == "same"           # 가운데 하루만 다름 — 배수 변경이 아니다
    two = {d: v * (0.5 if d < DAYS[8] else 0.9) for d, v in a.items()}
    assert guard.link(a, two)[0] == "unclear"                            # 배수가 두 가지
    assert guard.link(a, {"20270104": 5.0})[0] == "unclear"              # 겹친 날 없음


# ── 쌓기 ──────────────────────────────────────────────────────────
@pytest.fixture
def con(tmp_path):
    c = store.connect(tmp_path / "official_close.db")
    yield c
    c.close()


def upto(t, d):
    return t[t.index <= d]


def test_values_are_written_once_and_rerun_changes_nothing(con):
    y, n = pair()
    rows = guard.judge(y, n, now=EVE)
    assert store.merge(con, "000001", rows, "20261030_203000") == (len(DAYS), 0, "first")
    before = con.execute("SELECT * FROM official_close").fetchall()
    assert store.merge(con, "000001", rows, "20261030_213000") == (0, 0, "same")
    y.loc[POST, "close"] += 60                                           # 야후가 지난 값을 바꿈
    store.merge(con, "000001", guard.judge(y, n, now=EVE), "20261031_203000")
    assert con.execute("SELECT * FROM official_close").fetchall() == before
    assert con.execute("SELECT date, kind FROM disputes WHERE resolved_at IS NULL").fetchall() == [(POST, "yahoo_changed")]
    assert POST not in store.adjusted(con, "000001")
    store.merge(con, "000001", rows, "20261101_203000")                  # 되돌아오면 다툼이 풀린다
    assert con.execute("SELECT count(*) FROM disputes WHERE resolved_at IS NULL").fetchone()[0] == 0


def test_next_day_base_price_confirms_or_disputes(con):
    y, n = pair()
    d0, d1 = DAYS[-2], DAYS[-1]
    at0 = datetime.strptime(d0, "%Y%m%d").replace(hour=20)
    store.merge(con, "000001", guard.judge(upto(y, d0), upto(n, d0), now=at0), "a1")
    store.merge(con, "000001", guard.judge(y, n, {d0: (y.close[d0], y.open[d0]), POST: (y.close[POST] + 50, y.open[POST])}, EVE), "a2")
    assert con.execute("SELECT confirmed_at FROM official_close WHERE date=?", (d0,)).fetchone()[0] == "a2"
    assert con.execute("SELECT date, kind FROM disputes").fetchall() == [(POST, "base_conflict")]


def test_quarantined_day_is_filled_later(con):
    y, n = pair()
    store.merge(con, "000001", guard.judge(y.drop(DAYS[-1]), n, now=EVE), "a1")
    assert con.execute("SELECT date, reason, resolved_at FROM quarantine").fetchall() == [(DAYS[-1], "missing_yahoo", None)]
    store.merge(con, "000001", guard.judge(y, n, now=EVE), "a2")
    assert con.execute("SELECT resolved_at FROM quarantine").fetchone()[0] == "a2"
    assert con.execute("SELECT close FROM official_close WHERE date=?", (DAYS[-1],)).fetchone()[0] == y.close[DAYS[-1]]


@pytest.mark.parametrize("k", [0.985, 0.2, 10.0])
def test_daily_accumulation_through_an_adjustment(con, k):
    """하루씩 쌓다가 분할·권리락을 만난다. 과거 조정은 재개 다음 날에야 들어온다 — 쌓인 값은 그대로, 이은 값은 새 기준과 같아야 한다."""
    raw = regular(start=50000.0)
    event, i0 = "20261012", DAYS.index("20261001")
    for i in range(i0, len(DAYS)):
        d, t = DAYS[i], raw.copy()
        t.loc[t.index >= event, sources.COLS[:4]] *= k
        if d > event:
            t.loc[t.index < event, sources.COLS[:4]] *= k
        t = upto(t, d).round(0)
        store.merge(con, "000001", guard.judge(t, t.copy(), now=datetime.strptime(d, "%Y%m%d").replace(hour=20)), d)
    adj = con.execute("SELECT effective_date, factor FROM adjustments").fetchall()
    assert len(adj) == 1 and adj[0][0] == event and adj[0][1] == pytest.approx(k, rel=1e-3)
    line = store.adjusted(con, "000001")
    assert sorted(line) == DAYS and all(line[d] == pytest.approx(raw.close[d] * k, rel=1e-3) for d in DAYS)
    kept = dict(con.execute("SELECT date, close FROM official_close"))
    assert kept["20261005"] == raw.close["20261005"]                     # 처음 쓴 값 그대로
    assert con.execute("SELECT count(*) FROM quarantine WHERE resolved_at IS NULL").fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM disputes WHERE resolved_at IS NULL").fetchone()[0] == 0


def test_adjustment_missing_from_yahoo_still_links_through_naver(con):
    y, n = pair()
    event = "20261012"
    d0 = "20261008"
    store.merge(con, "000001", guard.judge(upto(y, d0), upto(n, d0), now=datetime(2026, 10, 8, 20)), "a1")
    n.loc[n.index < event, sources.COLS[:4]] *= 5                        # 네이버만 조정(203400 꼴)
    for t in (y, n):
        t.loc[t.index >= event, sources.COLS[:4]] *= 5
    new, held, state = store.merge(con, "000001", guard.judge(y, n, now=EVE), "a2")
    assert state == "adjusted" and con.execute("SELECT effective_date, factor FROM adjustments").fetchall() == [("20261009", 5.0)]
    assert new == sum(d >= event for d in DAYS)
    line = store.adjusted(con, "000001")
    assert line[PRE] == pytest.approx(regular().close[PRE] * 5) and line[POST] == pytest.approx(regular().close[POST] * 5)
    assert con.execute("SELECT date, reason FROM quarantine WHERE resolved_at IS NULL").fetchall() == [("20261009", "scale_mismatch")]


def test_unlinkable_history_blocks_new_rows(con):
    y, n = pair()
    d0 = "20261008"
    store.merge(con, "000001", guard.judge(upto(y, d0), upto(n, d0), now=datetime(2026, 10, 8, 20)), "a1")
    for t in (y, n):                                                     # 배수가 두 가지로 바뀜
        t.loc[t.index < "20260901", sources.COLS[:4]] *= 0.8
        t.loc[(t.index >= "20260901") & (t.index <= d0), sources.COLS[:4]] *= 0.9
    new, held, state = store.merge(con, "000001", guard.judge(y, n, now=EVE), "a2")
    assert (new, state) == (0, "unclear") and held == sum(d > d0 for d in DAYS)
    assert con.execute("SELECT DISTINCT reason FROM quarantine").fetchall() == [("link_unclear",)]


def test_operational_or_foreign_db_is_refused(tmp_path):
    for name in ("history.db", "ohlcv.db", "history.db.", "OHLCV.DB "):
        with pytest.raises(ValueError):
            store.connect(tmp_path / name)
        assert not (tmp_path / name).exists()
    other = tmp_path / "renamed.db"
    c = sqlite3.connect(other)
    c.execute("CREATE TABLE daily_ohlcv(ticker TEXT)")
    c.commit()
    c.close()
    before = other.read_bytes()
    with pytest.raises(ValueError):
        store.connect(other)
    assert other.read_bytes() == before


# ── 받는 길(가짜 서버) ─────────────────────────────────────────────
class Reply:
    def __init__(self, status=200, text="", js=None):
        self.status_code, self.text, self._js = status, text, js

    def json(self):
        if self._js is None:
            raise ValueError("not json")
        return self._js


class Server:
    """야후·네이버 흉내. 네이버는 count 가 3,000 을 넘으면 403, requestType=2 는 startTime 까지의 count 개(실측 모양)."""

    def __init__(self, y, n, base_rows=None):
        self.y, self.n, self.base_rows, self.calls, self.status = y, n, base_rows, [], {}

    def __call__(self, url, params=None, headers=None, timeout=None):
        host = url.split("/")[2]
        self.calls.append((host, url, dict(params)))
        if host in self.status:
            return Reply(self.status[host])
        if "yahoo" in host:
            if url.endswith(".KQ"):
                return Reply(404)
            t = self.y
            ts = [int(pd.Timestamp(d).timestamp()) for d in t.index]
            return Reply(js={"chart": {"result": [{"meta": {"instrumentType": "EQUITY", "currency": "KRW"}, "timestamp": ts,
                                                   "indicators": {"quote": [{c: list(t[c]) for c in sources.COLS}]}}]}})
        if "fchart" in host:
            if params["count"] > 3000:
                return Reply(403)
            t = self.n[self.n.index <= params["startTime"]].tail(params["count"])
            return Reply(text="<protocol>" + "".join(f'<item data="{d}|{"|".join(str(int(v)) for v in r)}" />' for d, r in zip(t.index, t.to_numpy())) + "</protocol>")
        t = self.n.iloc[::-1]
        size, page = params["pageSize"], params["page"]
        prev = self.y.close.shift(1).reindex(t.index)
        js = [{"localTradedAt": f"{d[:4]}-{d[4:6]}-{d[6:]}", "closePrice": f"{int(t.close[d]):,}", "accumulatedTradingVolume": int(t.volume[d]), "openPrice": f"{int(t.open[d]):,}",
               "compareToPreviousClosePrice": f"{int(t.close[d] - (prev[d] if prev[d] == prev[d] else t.close[d])):,}"} for d in t.index]
        return Reply(js=js[(page - 1) * size: page * size])


def http(server, **k):
    return sources.Http(pause=0, get=server, sleep=lambda s: None, **k)


def test_naver_pages_back_without_exceeding_limit():
    days = [d.strftime("%Y%m%d") for d in pd.bdate_range("2000-01-03", "2026-10-30")]
    t = sources._frame({d: [1.0 + i, 2.0 + i, 1.0, 2.0 + i, 5.0] for i, d in enumerate(days)})
    s = Server(t, t)
    got = sources.naver(http(s), "000001", days[0], days[-1])
    assert list(got.index) == days and got.close.tolist() == t.close.tolist()
    assert len(s.calls) == 3 and max(c[2]["count"] for c in s.calls) == 3000
    s.calls.clear()
    assert len(sources.naver(http(s), "000001", days[-30], days[-1])) == 30 and len(s.calls) == 1 and s.calls[0][2]["count"] < 40


def test_base_price_recovers_official_close():
    y, n = pair()
    got = sources.naver_base(http(Server(y, n)), "000001")
    assert DAYS[-1] not in got and all(v == (y.close[d], y.open[d]) for d, v in got.items()) and len(got) == 59


def test_source_failures_are_not_silence():
    y, n = pair()
    s = Server(y, n)
    s.status["fchart.stock.naver.com"] = 500
    with pytest.raises(sources.SourceError):
        sources.naver(http(s), "000001", DAYS[0], DAYS[-1])
    for code in (401, 403, 429):
        s.status["fchart.stock.naver.com"] = code
        with pytest.raises(sources.Blocked):
            sources.naver(http(s), "000001", DAYS[0], DAYS[-1])
    with pytest.raises(sources.SourceError):
        sources._naver_page(http(lambda *a, **k: Reply(text="<html>점검 중</html>")), "000001", 10, DAYS[-1])
    assert sources._naver_page(http(lambda *a, **k: Reply(text="<protocol />")), "000001", 10, DAYS[-1]) == {}


def test_requests_are_spaced():
    now, slept = [0.0], []
    y, n = pair()
    h = sources.Http(pause=1.0, get=Server(y, n), sleep=lambda s: (slept.append(s), now.__setitem__(0, now[0] + s)), clock=lambda: now[0])
    for _ in range(3):
        sources.yahoo(h, "000001", DAYS[0], DAYS[-1])
    assert slept == [1.0, 1.0]


# ── 통째로 한 바퀴 ─────────────────────────────────────────────────
def test_run_end_to_end(con):
    y, n = pair()
    s, log = Server(y, n), []
    todo = [("000001", "KOSPI"), ("000002", "KOSPI")]
    code, r = collect.run(con, todo, http(s), now=EVE, log=log.append)
    assert code == 0 and r["new"] == 2 * len(DAYS) and r["held"] == 0
    assert con.execute("SELECT level, count(*) FROM official_close WHERE date=? GROUP BY 1", (POST,)).fetchall() == [("base", 2)]
    assert con.execute("SELECT level FROM official_close WHERE date=?", (DAYS[-1],)).fetchone()[0] == "range"
    code, r = collect.run(con, todo, http(s), now=EVE + timedelta(hours=1), log=log.append)
    assert code == 0 and r["new"] == 0
    with pytest.raises(ValueError):
        collect.run(con, todo, http(s), now=EVE, log=log.append)          # 시각이 거꾸로 가면 배수 적용 순서가 꼬인다


def test_run_stops_when_refused(con):
    y, n = pair()
    s = Server(y, n)
    s.status["query1.finance.yahoo.com"] = 429
    code, r = collect.run(con, [(f"{i:06d}", "") for i in range(10)], http(s), now=EVE, log=lambda m: None)
    assert code == 3 and "429" in r["stopped"] and len(s.calls) == 2      # 네이버 1 + 야후 1, 그 뒤로는 묻지 않는다
    assert con.execute("SELECT count(*) FROM official_close").fetchone()[0] == 0


def test_run_stops_after_repeated_failures(con):
    y, n = pair()
    s = Server(y, n)
    s.status["fchart.stock.naver.com"] = 500
    code, r = collect.run(con, [(f"{i:06d}", "") for i in range(20)], http(s), now=EVE, log=lambda m: None)
    assert code == 3 and len(r["failed"]) == collect.MAX_FAILS


def test_run_without_yahoo_keeps_only_verified(con):
    y, n = pair()
    s = Server(y, n)
    s.status["query1.finance.yahoo.com"] = 500
    code, r = collect.run(con, [("000001", "")], http(s), now=EVE, log=lambda m: None)
    got = dict(con.execute("SELECT date, source FROM official_close"))
    assert got[PRE] == "naver" and got[POST] == "naver_base" and DAYS[-1] not in got
    assert all(c == y.close[d] for d, c in con.execute("SELECT date, close FROM official_close"))


def test_window_keeps_reaching_back_to_last_kept_day(con):
    y, n = pair()
    d0 = "20260810"
    store.merge(con, "000001", guard.judge(upto(y, d0), upto(n, d0), now=datetime(2026, 8, 10, 20)), "a1")
    assert collect.window_start(con, "000001", datetime(2027, 3, 2)) <= d0


def test_cli_limits(tmp_path, capsys):
    f = tmp_path / "t.csv"
    f.write_text("ticker\n" + "\n".join(f"{i:06d}" for i in range(31)), encoding="utf-8")
    assert collect.main(["--db", str(tmp_path / "x.db"), "--tickers", str(f)]) == 4
    assert collect.main(["--db", str(tmp_path / "x.db")]) == 4
    assert collect.main(["--db", str(tmp_path / "x.db"), "--report"]) == 4      # 오타 난 경로에 새 DB 를 만들지 않는다
    assert collect.main(["--db", str(tmp_path / "x.db"), "--tickers", str(f), "--since", "2026-10-01"]) == 4
    assert not (tmp_path / "x.db").exists()


def test_nothing_in_the_repo_uses_this_folder():
    """운영 코드·배치가 이 폴더를 부르지 않고, 이 폴더도 점수·운영 모듈을 부르지 않는다."""
    root = HERE.parents[1]
    hits = [p.name for p in [*root.glob("*.py"), *root.glob("*.bat"), *(root / "tests").glob("*.py")]
            for line in p.read_text(encoding="utf-8", errors="replace").splitlines()
            if HERE.name in line and not (p.name == "run_auto_logged.bat" and "official_close_on.flag" in line)]      # INTEGRATION.md 2절의 한 줄만 예외
    assert hits == []
    mods = set(re.findall(r"^\s*(?:import|from) (\w+)", "\n".join((HERE / f).read_text(encoding="utf-8") for f in ("sources.py", "guard.py", "store.py", "collect.py")), re.M))
    assert mods <= {"re", "time", "pandas", "requests", "dataclasses", "typing", "numpy", "sqlite3", "pathlib", "argparse", "csv", "sys", "datetime", "traceback", "guard", "sources", "store"}


# ── 독립 검토(2027-01-01)가 찾은 결함의 재현 ────────────────────────
def walk(con, days, tables, skip=()):
    """collect.run 을 거래일마다 한 번씩. tables(d) = 그날 저녁에 보이는 (야후, 네이버, 기준가)."""
    for d in days:
        if d in skip:
            continue
        get = lambda h, t, m, start, end, use_yahoo=True, d=d: (*(x[(x.index >= start) & (x.index <= d)] for x in tables(d)[:2]), tables(d)[2], {})
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(collect, "fetch", get)
            collect.run(con, [("000001", "")], http(None), now=datetime.strptime(d, "%Y%m%d").replace(hour=20), log=lambda m: None)


def test_long_halt_does_not_lock_the_ticker(con):
    days = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-08-03", periods=170)]
    y, n = pair(days)
    halt = days[60:140]
    for t in (y, n):
        t.loc[halt, "close"] = y.close[days[59]]
    n.loc[halt, ["open", "high", "low", "volume"]] = 0.0
    walk(con, days[40:], lambda d: (y, n, {}))
    assert con.execute("SELECT count(*) FROM official_close").fetchone()[0] == len(days)
    assert con.execute("SELECT count(*) FROM quarantine WHERE resolved_at IS NULL").fetchone()[0] == 0


def test_ex_rights_reference_price_is_not_taken_as_close(con):
    """권리락 전날의 기준가는 이미 배수가 곱해져 있다. 네이버가 과거를 하루 늦게 고치면 시가로는 못 가린다."""
    raw, k = regular(start=50000.0), 0.985
    event, eve = "20261013", "20261012"

    def tables(d, yahoo_missing):
        t = raw.copy()
        t.loc[t.index >= event, sources.COLS[:4]] *= k
        if d > event:
            t.loc[t.index < event, sources.COLS[:4]] *= k
        t = t.round(0)
        base = {eve: (raw.close[eve] * k, raw.open[eve])} if d >= event else {}
        return (t.drop(eve) if yahoo_missing else t), t, base

    walk(con, DAYS[45:], lambda d: tables(d, True))
    assert con.execute("SELECT * FROM official_close WHERE date=?", (eve,)).fetchall() == []
    con.executescript("DELETE FROM official_close; DELETE FROM quarantine; DELETE FROM adjustments; DELETE FROM runs")
    walk(con, DAYS[45:], lambda d: tables(d, False))
    assert store.adjusted(con, "000001")[eve] == pytest.approx(raw.close[eve] * k, abs=2)
    assert con.execute("SELECT count(*) FROM disputes").fetchone()[0] == 0


def test_proven_wrong_value_is_not_released_when_evidence_leaves_the_window(con):
    y, n = pair()
    truth = y.close[POST]
    y.loc[POST, "close"] += 100
    store.merge(con, "000001", guard.judge(y, n, {POST: (truth, y.open[POST])}, EVE), "a1")
    store.merge(con, "000001", guard.judge(y, n, now=EVE), "a2")
    assert con.execute("SELECT reason, base, resolved_at FROM quarantine").fetchall() == [("base_conflict", truth, None)]
    y.loc[POST, "close"] = truth                                         # 야후가 바로잡으면 풀린다
    store.merge(con, "000001", guard.judge(y, n, now=EVE), "a3")
    assert con.execute("SELECT close FROM official_close WHERE date=?", (POST,)).fetchone()[0] == truth


def test_evidence_survives_a_change_of_reason(con):
    """기준가를 본 뒤 격리 이유가 바뀌고 배수까지 바뀌어도, 그 기준가와 다른 값은 통과하지 못한다."""
    y, n = pair()
    truth, at = y.close[POST], "20261016_200000"
    early = datetime(2026, 10, 16, 20)
    bad = y.copy()
    bad.loc[POST, "open"] += 50
    store.merge(con, "000001", guard.judge(upto(bad, "20261016"), upto(n, "20261016"), {POST: (truth, n.open[POST])}, early), at)
    assert con.execute("SELECT reason, base FROM quarantine").fetchall() == [("scale_mismatch", truth)]
    k = 0.9
    for t in (y, n):
        t.loc[t.index <= "20261016", sources.COLS[:4]] *= k
    wrong = y.copy()
    wrong.loc[POST, "close"] += 100
    store.merge(con, "000001", guard.judge(wrong, n, now=EVE), "20261030_200000")
    assert con.execute("SELECT reason, base FROM quarantine WHERE resolved_at IS NULL").fetchall() == [("base_conflict", truth)]
    store.merge(con, "000001", guard.judge(y, n, now=EVE), "20261031_200000")
    assert con.execute("SELECT close FROM official_close WHERE date=?", (POST,)).fetchone()[0] == pytest.approx(truth * k)


def test_jump_on_a_quarantined_day_is_still_seen():
    y, n = pair()
    event = "20261012"
    for t in (y, n):
        t.loc[t.index >= event, sources.COLS[:4]] *= 5
    got = by(guard.judge(y.drop(event), n, now=EVE))
    assert got[event].reason == "missing_yahoo" and {r.reason for d, r in got.items() if d > event} == {"jump_over_limit"}


def test_known_integer_is_stored_when_yahoo_is_one_won_off():
    y, n = pair()
    want = y.close.copy()
    y["close"] += 1
    got = by(guard.judge(y, n, {POST: (want[POST], y.open[POST])}, EVE))
    assert got[PRE].close == want[PRE] and got[POST].close == want[POST]


def test_rounded_history_times_big_factor_links_once():
    a = dict(zip(DAYS, [106.0, 111, 115, 120, 125, 130, 135, 140]))
    b = dict(zip(DAYS, [317.0, 332, 346, 361, 376, 391, 405, 420]))
    state, f, _ = guard.link(a, b)
    assert state == "adjusted" and f == pytest.approx(3, rel=2e-3)
    assert guard.link({d: v * f for d, v in a.items()}, b, {d: guard.WON * f for d in a})[0] == "same"


def test_manual_adjustment_unblocks(tmp_path):
    db = tmp_path / "x.db"
    con, (y, n) = store.connect(db), pair()
    d0 = "20261008"
    store.merge(con, "000001", guard.judge(upto(y, d0), upto(n, d0), now=datetime(2026, 10, 8, 20)), "20261008_200000")
    for t in (y, n):
        t.loc[t.index < "20260901", sources.COLS[:4]] *= 0.81
        t.loc[(t.index >= "20260901") & (t.index <= d0), sources.COLS[:4]] *= 0.9
    rows = lambda: guard.judge(y, n, now=EVE)
    assert store.merge(con, "000001", rows(), "20261030_200000")[2] == "unclear"
    con.close()
    for d, k in (("20261009", "0.9"), ("20260901", "0.9")):
        assert collect.main(["--db", str(db), "--adjust", "1", d, k, "공시 확인"]) == 0
    assert collect.main(["--db", str(db), "--adjust", "1", "20260101", "0.9", "앞에 쌓인 값 없음"]) == 4
    con = store.connect(db)
    new, held, state = store.merge(con, "000001", rows(), "20990101_000000")
    assert state == "same" and held == 0 and store.adjusted(con, "000001")[PRE] == pytest.approx(y.close[PRE], rel=1e-3)
    con.close()


def test_reopens_after_a_killed_write(tmp_path):
    """쓰다가 강제로 꺼져 되돌리기 파일(-journal)이 남은 DB 도 우리 것으로 알아본다."""
    import shutil
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    con = store.connect(a)
    store.merge(con, "000001", guard.judge(*pair(), now=EVE), "a1")
    con.execute("PRAGMA cache_size=1")
    con.execute("BEGIN IMMEDIATE")
    con.execute("UPDATE official_close SET close=0")
    con.execute("INSERT INTO releases SELECT ticker, date, hex(zeroblob(500)), 'x' FROM official_close")
    journal = Path(f"{a}-journal")
    assert journal.stat().st_size > 0
    shutil.copy(a, b)
    shutil.copy(journal, f"{b}-journal")
    con.rollback()
    con.close()
    con = store.connect(b)
    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert con.execute("SELECT count(*) FROM official_close").fetchone()[0] == len(DAYS)
    con.close()


def test_yahoo_outage_is_not_reported_as_normal(con):
    y, n = pair()
    s = Server(y, n)
    s.status["query1.finance.yahoo.com"] = 500
    code, r = collect.run(con, [(f"{i:06d}", "") for i in range(8)], http(s), now=EVE, log=lambda m: None)
    assert code == 1 and len(r["no_yahoo"]) == 8
    assert sum("yahoo" in c[0] for c in s.calls) == collect.MAX_FAILS      # 다섯 번 안 되면 그만 묻는다


def test_gap_and_since_reach_back(con):
    y, n = pair()
    store.merge(con, "000001", guard.judge(y.drop(POST), n, now=EVE), "a1")
    now = datetime(2027, 6, 1)
    assert collect.window_start(con, "000001", now) <= POST
    con.execute("UPDATE quarantine SET date='20260914'")                 # 이을 수 있는 날보다 훨씬 앞의 빈 날도 1년 안이면 다시 받는다
    assert collect.window_start(con, "000001", now) == "20260914"
    assert collect.window_start(con, "000001", now, "20260101") == "20260101"


def test_stopped_run_leaves_the_newest_day_for_later(con):
    y, n = pair()
    srv = Server(y, n)
    get = lambda url, params=None, **k: Reply(429) if params.get("symbol") == "000002" else srv(url, params, **k)
    code, _ = collect.run(con, [("000001", ""), ("000002", "")], http(get), now=EVE, log=lambda m: None)
    assert code == 3 and con.execute("SELECT max(date) FROM official_close").fetchone()[0] == DAYS[-2]


def test_halt_keeps_last_verified_close_through_a_bad_day():
    days = DAYS[-4:]
    n = sources._frame({days[0]: [100.0, 101, 99, 100, 5], **{d: [0.0, 0, 0, c, 0] for d, c in zip(days[1:], (100, 50, 100))}})
    got = guard.judge(n.iloc[:1], n, now=EVE)
    assert [(r.reason, r.close) for r in got] == [("", 100.0), ("", 100.0), ("halted_unverified", None), ("", 100.0)]


def test_late_yahoo_bar_on_the_ex_rights_eve_is_accepted(con):
    """권리락 전날 야후 봉이 늦게 왔다. 적어 둔 기준가는 이미 배수가 곱해진 값 — 시가 비율을 또 곱해 견주면 맞는 값을 막는다."""
    y, n = pair()
    k, truth = 0.9, y.close[POST]
    store.merge(con, "000001", guard.judge(upto(y.drop(POST), "20261016"), upto(n, "20261016"), {POST: (truth * k, n.open[POST])}, datetime(2026, 10, 16, 20)), "a1")
    for t in (y, n):
        t.loc[t.index <= POST, sources.COLS[:4]] *= k
    store.merge(con, "000001", guard.judge(y, n, now=EVE), "a2")
    assert con.execute("SELECT close FROM official_close WHERE date=?", (POST,)).fetchone()[0] == pytest.approx(truth * k)


def test_rounding_makes_no_extra_adjustment_or_dispute(con):
    """이미 반올림된 값에 큰 배수가 곱해져도(0.7배 뒤 5배) 배수는 한 번만 적히고 헛다툼이 없다."""
    raw = pd.Series([151.0 + 7 * (i % 11) for i in range(len(DAYS))], index=DAYS)

    def table(k):
        c = (raw * k).round()
        return sources._frame({d: [c[d], c[d] * 1.05, c[d] * 0.95, c[d], 1000.0] for d in DAYS})

    for at, k in (("a1", 0.7), ("a2", 3.5), ("a3", 3.5), ("a4", 3.5)):
        store.merge(con, "000001", guard.judge(table(k), table(k), now=EVE), at)
    assert con.execute("SELECT count(*), round(max(factor), 1) FROM adjustments").fetchone() == (1, 5.0)
    assert con.execute("SELECT count(*) FROM disputes").fetchone()[0] == 0


def test_fraction_of_a_won_is_not_a_dispute(con):
    one = lambda close: [guard.Row(PRE, True, "", 368.0, "yahoo", "same", open=370.0, yahoo=close, naver=367.0)]
    store.merge(con, "000001", one(368.0), "a1")
    store.merge(con, "000001", one(366.54), "a2")
    assert con.execute("SELECT count(*) FROM disputes").fetchone()[0] == 0
    store.merge(con, "000001", one(364.0), "a3")
    assert con.execute("SELECT count(*) FROM disputes").fetchone()[0] == 1


def test_halt_that_began_before_the_window_carries_on():
    """창이 정지 중에 시작해도, 9/14 전에 두 종가가 같으면 그 값이 9/14 뒤의 정지일까지 이어진다."""
    days = [d for d in DAYS if d >= "20260908"][:10]
    n = sources._frame({d: [0.0, 0, 0, 100, 0] for d in days})
    y = sources._frame({d: [100.0, 100, 100, 100 if d < "20260914" else 20, 0] for d in days})
    assert [r.close for r in guard.judge(y, n, now=EVE)] == [100.0] * 10
