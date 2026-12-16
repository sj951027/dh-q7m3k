"""공개 시세(네이버 일별 시세)만 읽는다. 90종목 x 2쪽. DB 는 ro. 결과는 스크래치에만."""
import sqlite3, json, random, time, urllib.request, os
R = 'C:/Users/SAMSUNG/Documents/GitHub/'
HERE = os.path.dirname(os.path.abspath(__file__))
o = sqlite3.connect('file:' + R + 'dh-q7m3k-data/ohlcv.db?mode=ro', uri=True)
h = sqlite3.connect('file:' + R + 'dh-q7m3k/history.db?mode=ro', uri=True)
allt = sorted(r[0] for r in o.execute("select ticker from daily_ohlcv where date='20261216' and is_suspended=0 and volume>0"))
s3 = sorted(r[0] for r in h.execute("select distinct ticker from stage3_final where run_id='20261216'"))
big = [r[0] for r in h.execute("select ticker from large_universe where run_id='20261216' and marcap_rank<=300 order by marcap_rank")]
random.seed(20261217)
grp = {'무작위': random.sample(allt, 40), '과매도후보': random.sample(s3, 25), '대형300': random.sample(big, 25)}
num = lambda x: float(str(x).replace(',', ''))
out = {}; err = 0
for g, ts in grp.items():
    for t in ts:
        rows = []
        for pg in (1, 2):
            try:
                u = f'https://m.stock.naver.com/api/stock/{t}/price?pageSize=60&page={pg}'
                j = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'}), timeout=15))
                rows += [(x['localTradedAt'].replace('-', ''), num(x['closePrice']), num(x['compareToPreviousClosePrice']), x['accumulatedTradingVolume']) for x in j]
            except Exception as e:
                err += 1; print(t, pg, str(e)[:80])
            time.sleep(0.15)
        out[t] = {'g': g, 'rows': rows}
json.dump(out, open(os.path.join(HERE, 'out_probe', 'close_definition_sample_20261217.json'), 'w'))
print('종목', len(out), '실패', err, '행수 예', [len(v['rows']) for v in out.values()][:10], '기간', min(r[0] for v in out.values() for r in v['rows']), max(r[0] for v in out.values() for r in v['rows']))
