# -*- coding: utf-8 -*-
"""경계·문턱 시험 — 코드의 조건을 하나씩 바꿨을 때(변이 134개) 앞의 시험이 놓친 것을 잡는다. 독립 검토가 만든 것을 다듬었다. 네트워크·운영 DB 없음."""
import sqlite3
from datetime import datetime, timedelta, timezone
import pandas as pd
import pytest
import requests
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect  # noqa: E402
import guard
import sources
import store
from test_official_close import DAYS, EVE, PRE, POST, regular, pair, by, upto, Reply, Server, http, con, no_network  # noqa: E402,F401
LAST = DAYS[-1]
Q = lambda m: None

def mini(closes, days=DAYS[-10:]):
    return sources._frame({d: [c, c * 1.01, c * 0.99, c, 1000.0] for d, c in zip(days, closes)})


def test_k_won():
    y, n = pair()
    y.loc[POST, 'open'] += 2
    assert by(guard.judge(y, n, now=EVE))[POST].reason == 'scale_mismatch'


@pytest.mark.parametrize('r,ok', [(1.303, True), (1.31, False), (0.69, False), (0.2, False), (0.71, True)])
def test_k_limit(r, ok):
    t = mini([10000, 10000 * r, 10000 * r])
    got = guard.judge(t, t, now=EVE)
    assert [x.ok for x in got] == [True, ok, ok] and (ok or got[2].reason == 'jump_over_limit')


def test_k_prev_held_then_jump():
    n = mini([10000, 10100, 50000])
    y = n.copy()
    y.iloc[1, 0] += 50
    assert [x.reason for x in guard.judge(y, n, now=EVE)] == ['', 'scale_mismatch', 'jump_over_limit']


def test_k_prev_held_no_false_jump():
    n = mini([10000, 12500, 15500])
    y = n.copy()
    y.iloc[1, 0] += 50
    assert [x.reason for x in guard.judge(y, n, now=EVE)] == ['', 'scale_mismatch', '']


def test_k_after_unverified_halt():
    n = mini([10000, 10000, 10100])
    y = n.copy()
    n.iloc[1, [0, 1, 2, 4]] = 0
    y = y.drop(y.index[1])
    n.iloc[1, 3] = 10500
    assert [x.reason for x in guard.judge(y, n, now=EVE)] == ['base_conflict', 'halted_unverified', '']


def test_k_halt_stale():
    n = mini([10000, 11000, 11000])
    y = n.copy()
    n.iloc[2, [0, 1, 2, 4]] = 0
    y.iloc[1, 0] += 50
    y.iloc[2, 3] = 10000
    assert [x.reason for x in guard.judge(y, n, now=EVE)] == ['', 'scale_mismatch', 'halted_unverified']


def test_k_halt_value_is_not_naver():
    n = mini([10000, 10000])
    y = n.copy()
    n.iloc[1, [0, 1, 2, 4]] = 0
    n.iloc[1, 3] = 10500
    assert [x.close for x in guard.judge(y, n, now=EVE)] == [None, None]


def test_k_halt_pre():
    n = mini([10000, 10000], DAYS[:2])
    y = n.copy()
    n.iloc[0, [0, 1, 2, 4]] = 0
    assert guard.judge(y, n, now=EVE)[0].level == 'halted'


def test_k_release_later_day():
    t = mini([10000, 50000, 50000, 50000])
    assert [x.ok for x in guard.judge(t, t, now=EVE, released={t.index[2]})] == [True, False, True, True]


def test_k_pre_range():
    y, n = pair()
    n.loc[PRE, 'close'] = n.high[PRE] + 500
    assert by(guard.judge(y.drop(PRE), n, now=EVE))[PRE].reason == 'missing_yahoo'


@pytest.mark.parametrize('f,ok', [(0.95, False), (1.1, False), (1.005, True)])
def test_k_volume(f, ok):
    y, n = pair()
    y.loc[LAST, 'volume'] = n.volume[LAST] * f
    assert by(guard.judge(y, n, now=EVE))[LAST].ok is ok


def test_k_future():
    y, n = pair()
    assert max(by(guard.judge(y, n, now=datetime(2026, 10, 28, 20)))) == '20261028'


@pytest.mark.parametrize('same,hit', [(12, False), (17, True)])
def test_k_share(same, hit):
    t = {str(i): [guard.Row(POST, True, '', 1.0, 'yahoo', 'range', yahoo=100.0, naver=100.0 if i < same else 150.0)] for i in range(25)}
    assert bool(guard.contaminated_days(t)) is hit


def test_k_calendar():
    days = {str(i): set(DAYS) for i in range(6)}
    days['0'] = set(DAYS) | {'20261003'}
    assert guard.market_calendar(days) == DAYS
    assert guard.market_calendar({str(i): set(DAYS) for i in range(4)}) == []


def test_k_link_min():
    a = {d: 1000.0 + 7 * i for i, d in enumerate(DAYS[:20])}
    for k in (1, 2):
        assert guard.link(a, {d: a[d] for d in DAYS[:k]})[0] == 'unclear'
        assert guard.link(a, {**a, **{d: a[d] * 2 for d in DAYS[:k]}})[0] == 'unclear'
    assert guard.link(a, {d: a[d] for d in DAYS[:4]})[0] == 'same'


def test_k_link_two_close_factors():
    a = {d: 10000.0 + 70 * i for i, d in enumerate(DAYS[:20])}
    assert guard.link(a, {d: v * (0.98 if d < DAYS[10] else 0.99) for d, v in a.items()})[0] == 'unclear'


def test_k_http_exception_and_spacing():
    slept = []

    def boom(*a, **k):
        raise requests.ConnectionError('x')
    h = sources.Http(pause=1.0, get=boom, sleep=slept.append, clock=lambda: 5.0)
    for _ in range(2):
        with pytest.raises(sources.SourceError):
            h('https://a/b', {})
    assert slept == [1.0]

def ybody(t, kind='EQUITY', cur='KRW'):
    ts = [int(pd.Timestamp(d).timestamp()) for d in t.index]
    return Reply(js={'chart': {'result': [{'meta': {'instrumentType': kind, 'currency': cur}, 'timestamp': ts, 'indicators': {'quote': [{c: list(t[c]) for c in sources.COLS}]}}]}})


def test_k_yahoo_params():
    y, n = pair()
    s = Server(y, n)
    got = sources.yahoo(http(s), '000001', DAYS[5], DAYS[-5])
    assert (got.index[0], got.index[-1]) == (DAYS[5], DAYS[-5])
    kst = timezone(timedelta(hours=9))
    p = s.calls[0][2]
    assert datetime.fromtimestamp(p['period1'], kst).strftime('%Y%m%d%H') == DAYS[5] + '00'
    assert p['period2'] == pd.Timestamp(DAYS[-5], tz='Asia/Seoul').timestamp() + 86400


@pytest.mark.parametrize('first', [Reply(404), 'fund', 'usd'])
def test_k_yahoo_suffix(first):
    y, _ = pair()
    fake = y * 3
    if first == 'fund':
        first = ybody(fake, kind='MUTUALFUND')
    if first == 'usd':
        first = ybody(fake, cur='USD')
    get = lambda url, **k: first if url.endswith('.KS') else ybody(y)
    assert sources.yahoo(http(get), '000001', DAYS[0], LAST).close.tolist() == y.close.tolist()


def test_k_yahoo_kosdaq_first():
    y, _ = pair()
    urls = []

    def get(url, **k):
        urls.append(url)
        return ybody(y)
    sources.yahoo(http(get), '000001', DAYS[0], LAST, 'KOSDAQ')
    assert [u[-3:] for u in urls] == ['.KQ']


@pytest.mark.parametrize('rep', [Reply(500), Reply(js={'chart': {'result': None}})])
def test_k_yahoo_bad(rep):
    with pytest.raises(sources.SourceError):
        sources.yahoo(http(lambda *a, **k: rep), '000001', DAYS[0], LAST)


def test_k_naver_bad():
    for rep in (Reply(text='<protocol><item data="20261001|a|b|c|d|e" /></protocol>'), Reply(500, text='<protocol />')):
        with pytest.raises(sources.SourceError):
            sources._naver_page(http(lambda *a, **k: rep), '000001', 10, LAST)
    with pytest.raises(sources.SourceError):
        sources.naver_base(http(lambda *a, **k: Reply(js=[{'x': 1}])), '000001')


def test_k_naver_paging_edges():
    days = [d.strftime('%Y%m%d') for d in pd.bdate_range(end='2026-10-30', periods=3000)]
    t = sources._frame({d: [1.0, 2.0, 1.0, 2.0, 5.0] for d in days})
    s = Server(t, t)
    assert len(sources.naver(http(s), '000001', '20000103', LAST)) == 3000
    cut = lambda url, params=None, **k: s(url, params, **k) if params['startTime'] == LAST else Reply(text='<protocol />')
    with pytest.raises(sources.SourceError):
        sources.naver(http(cut), '000001', '20000103', LAST)


def test_k_base_halted_next():
    y, n = pair()
    n.loc[LAST, 'volume'] = 0
    got = sources.naver_base(http(Server(y, n)), '000001')
    assert DAYS[-2] not in got and DAYS[-3] in got


def test_k_connect(tmp_path):
    for name in ('HISTORY.DB', 'ohlcv_10y.db', 'earnings.db', 'earnings_q_10y.db'):
        with pytest.raises(ValueError):
            store.connect(tmp_path / name)
    c = sqlite3.connect(tmp_path / 'o.db')
    c.execute('CREATE TABLE meta(k,v)')
    c.execute("INSERT INTO meta VALUES('mark','other')")
    c.commit()
    c.close()
    with pytest.raises(ValueError):
        store.connect(tmp_path / 'o.db')


def test_k_filled_after_adjustment(con):
    y, n = pair()
    d0 = '20261008'
    at0 = datetime(2026, 10, 8, 20)
    store.merge(con, '1', guard.judge(upto(y, d0).drop(POST if POST <= d0 else '20261006'), upto(n, d0), now=at0), 'a1')
    for t in (y, n):
        t.loc[:, sources.COLS[:4]] *= 5
    store.merge(con, '1', guard.judge(y, n, now=EVE), 'a2')
    line = store.adjusted(con, '1')
    assert line['20261006'] == y.close['20261006'] and line['20261005'] == pytest.approx(y.close['20261005'])
    assert con.execute('SELECT count(*) FROM disputes').fetchone()[0] == 0
    y.loc[PRE, 'close'] += 0
    y.loc['20261005', 'close'] *= 1.01
    store.merge(con, '1', guard.judge(y, n, now=EVE), 'a3')
    assert con.execute('SELECT date FROM disputes').fetchall() == [('20261005',)]


def test_k_dispute_cycle(con):
    y, n = pair()
    ok = guard.judge(y, n, now=EVE)
    y2 = y.copy()
    y2.loc[POST, 'close'] += 60
    bad = guard.judge(y2, n, now=EVE)
    openq = lambda: con.execute('SELECT count(*) FROM disputes WHERE resolved_at IS NULL').fetchone()[0]
    store.merge(con, '1', ok, 'a1')
    store.merge(con, '1', bad, 'a2')
    store.merge(con, '1', ok, 'a3')
    assert openq() == 0 and POST in store.adjusted(con, '1')
    store.merge(con, '1', bad, 'a4')
    assert openq() == 1 and POST not in store.adjusted(con, '1')


def test_k_dispute_out_of_basis(con):
    y, n = pair()
    store.merge(con, '1', guard.judge(y, n, now=EVE), 'a1')
    y.loc[PRE, 'close'] += 90
    y.loc[POST, 'close'] *= 0.9
    store.merge(con, '1', guard.judge(y, n, now=EVE), 'a2')
    assert con.execute('SELECT date,kind FROM disputes ORDER BY 1').fetchall() == [(PRE, 'yahoo_changed'), (POST, 'yahoo_changed')]


def test_k_kind_independent(con):
    y, n = pair()
    ok = guard.judge(y, n, now=EVE)
    store.merge(con, '1', ok, 'a1')
    store.merge(con, '1', guard.judge(y, n, {POST: (y.close[POST] + 50, y.open[POST])}, EVE), 'a2')
    store.merge(con, '1', ok, 'a3')
    assert con.execute('SELECT kind FROM disputes WHERE resolved_at IS NULL').fetchall() == [('base_conflict',)]


def test_k_base_pre_ignored(con):
    y, n = pair()
    store.merge(con, '1', guard.judge(y, n, now=EVE), 'a1')
    store.merge(con, '1', guard.judge(y, n, {PRE: (y.close[PRE] + 50, y.open[PRE])}, EVE), 'a2')
    assert con.execute('SELECT count(*) FROM disputes').fetchone()[0] == 0


def test_k_confirmed(con):
    y, n = pair()
    b = {POST: (y.close[POST], y.open[POST])}
    cf = lambda: con.execute('SELECT confirmed_at FROM official_close WHERE date=?', (POST,)).fetchone()[0]
    store.merge(con, '1', guard.judge(y, n, b, EVE), 'a1')
    assert cf() == 'a1'
    store.merge(con, '1', guard.judge(y, n, b, EVE), 'a2')
    assert cf() == 'a1'


def test_k_quarantine_rows(con):
    y, n = pair()
    held = guard.judge(y.drop(POST), n, now=EVE)
    for t in ('1', '2'):
        store.merge(con, t, held, 'a1')
    y2 = y.copy()
    y2.loc[POST, 'open'] += 50
    store.merge(con, '2', guard.judge(y2, n, now=EVE), 'a2')
    store.merge(con, '1', guard.judge(y, n, now=EVE), 'a2')
    assert con.execute('SELECT ticker,reason,first_seen_at,resolved_at FROM quarantine ORDER BY 1').fetchall() == [('1', 'missing_yahoo', 'a1', 'a2'), ('2', 'scale_mismatch', 'a1', None)]


def test_k_unclear_no_disputes(con):
    y, n = pair()
    store.merge(con, '1', guard.judge(y, n, now=EVE), 'a1')
    for t in (y, n):
        t.loc[t.index < '20260901', sources.COLS[:4]] *= 0.8
        t.loc[t.index >= '20260901', sources.COLS[:4]] *= 0.9
    assert store.merge(con, '1', guard.judge(y, n, now=EVE), 'a2')[2] == 'unclear'
    assert con.execute('SELECT count(*) FROM disputes').fetchone()[0] == 0


def test_k_window(con):
    now = datetime(2027, 3, 2)
    assert collect.window_start(con, '1', now, '20260101') == '20260101'
    y, n = pair()
    store.merge(con, '1', guard.judge(upto(y, '20260810'), upto(n, '20260810'), now=datetime(2026, 8, 10, 20)), 'a1')
    assert collect.window_start(con, '1', now) == '20260707'

def multi(tabs, status=()):
    srv = {t: Server(*v) for t, v in tabs.items()}

    def get(url, params=None, **k):
        t = params.get('symbol') or next((x for x in tabs if x in url))
        for host, tick, code in status:
            if host in url and tick == t:
                return Reply(code)
        return srv[t](url, params, **k)
    return get


def test_k_run_contaminated_day(con):
    y, n = pair()
    y2 = y.copy()
    y2.loc[LAST, 'close'] = n.close[LAST]
    tabs = {f'{i:06d}': (y2, n) for i in range(21)}
    code, r = collect.run(con, [(t, '') for t in tabs], http(multi(tabs)), now=EVE, log=Q)
    assert code == 2 and con.execute('SELECT count(*) FROM official_close WHERE date=?', (LAST,)).fetchone()[0] == 0
    assert con.execute('SELECT DISTINCT reason FROM quarantine').fetchall() == [('after_hours_suspect',)]


def test_k_run_suspect_keeps_base_confirmed(con):
    y, n = pair()
    y2 = y.copy()
    y2.loc[POST, 'close'] = n.close[POST]
    tabs = {f'{i:06d}': (y2, n) for i in range(21)}
    tabs['000099'] = (y, n)
    get = multi(tabs, [('m.stock', f'{i:06d}', 500) for i in range(21)])
    code, _ = collect.run(con, [(t, '') for t in tabs], http(get), now=EVE, log=Q)
    assert code == 2 and con.execute('SELECT ticker FROM official_close WHERE date=?', (POST,)).fetchall() == [('000099',)]


def test_k_run_missing_both_and_phantom(con):
    y, n = pair()
    ph = pd.concat([y, sources._frame({'20261003': [1, 1, 1, 1, 1]})]).sort_index()
    tabs = {f'{i:06d}': (ph, n) for i in range(6)}
    tabs['000005'] = (y.drop(POST), n.drop(POST))
    collect.run(con, [(t, '') for t in tabs], http(multi(tabs)), now=EVE, log=Q)
    assert con.execute("SELECT date,reason FROM quarantine WHERE ticker='000005'").fetchall() == [(POST, 'missing_both')]


def test_k_run_base_refused_or_down(con):
    y, n = pair()
    tabs = {f'{i:06d}': (y, n) for i in range(3)}
    todo = [(t, '') for t in tabs]
    log = []
    s = multi(tabs, [('m.stock', '000000', 429)])
    h = http(s)
    code, r = collect.run(con, todo, h, now=EVE, log=Q)
    assert code == 3 and h.count == 3
    s = multi(tabs, [('m.stock', '000000', 500), ('yahoo', '000001', 500)])
    code, r = collect.run(con, todo, http(s), now=EVE + timedelta(hours=1), log=log.append)
    assert code == 1 and r['no_yahoo'] == ['000001'] and any(('yahoo 000001' in m for m in log))


def test_k_run_failures(con):
    y, n = pair()
    tabs = {f'{i:06d}': (y, n) for i in range(12)}
    tabs['000000'] = (y, n.iloc[:0])
    s = multi(tabs, [('fchart', f'{i:06d}', 500) for i in range(2, 12, 2)])
    code, r = collect.run(con, [(t, '') for t in tabs], http(s), now=EVE, log=Q)
    assert code == 1 and len(r['failed']) == 6 and (r['stopped'] == '')
    with pytest.raises(ValueError):
        collect.run(con, [], http(s), now=EVE, log=Q)


def test_k_release_through_cli(tmp_path):
    db = tmp_path / 'x.db'
    t = mini([10000, 50000, 50000])
    d = t.index[1]
    c = store.connect(db)
    collect.run(c, [('000001', '')], http(Server(t, t)), now=EVE - timedelta(hours=1), log=Q)
    c.close()
    assert collect.main(['--db', str(db), '--release', '000001', t.index[0], 'x']) == 4
    assert collect.main(['--db', str(db), '--release', '1', d, 'x']) == 0
    c = store.connect(db)
    _, r = collect.run(c, [('000001', '')], http(Server(t, t)), now=EVE, log=Q)
    c.close()
    assert r['new'] == 2


def test_k_cli_bits(tmp_path, monkeypatch):
    f = tmp_path / 't.csv'
    f.write_text('ticker,market\n5930,KOSPI\n', encoding='utf-8-sig')
    assert collect.read_tickers(f) == [('005930', 'KOSPI')]
    assert abs(collect.kst_now() - datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=9)) < timedelta(minutes=1)
    seen = {}
    monkeypatch.setattr(sources, 'Http', lambda **k: seen.update(k))
    monkeypatch.setattr(collect, 'run', lambda *a, **k: (0, {}))
    collect.main(['--db', str(tmp_path / 'x.db'), '--tickers', str(f)])
    assert seen == {'pause': 1.0}
