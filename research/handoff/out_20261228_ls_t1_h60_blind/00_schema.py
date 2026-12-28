import sqlite3
H='file:C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/history.db?mode=ro'
O='file:C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k-data/ohlcv.db?mode=ro'
for u,ts in ((H,['large_final','stage1_oversold','v3_scores','lowvol_scores','wu_scores']),(O,['daily_ohlcv','daily_ohlcv_extra','daily_flows','dart_events'])):
    c=sqlite3.connect(u,uri=True)
    for t in ts:
        print(t,[(r[1],r[2]) for r in c.execute(f'pragma table_info({t})')])
        print('   idx',[(r[1],[x[2] for x in c.execute(f'pragma index_info({r[1]})')]) for r in c.execute(f'pragma index_list({t})')])
c=sqlite3.connect(H,uri=True)
print(c.execute("select min(run_id),max(run_id),count(distinct run_id) from large_final").fetchall())
print(c.execute("select run_id,market,count(*),min(run_timestamp),max(run_timestamp),min(stage3_src_run),max(stage3_src_run) from large_final where run_id>='20261221' group by 1,2").fetchall())
c=sqlite3.connect(O,uri=True)
print(c.execute("select max(date) from daily_flows").fetchall(), c.execute("select date,count(*),min(fetched_at),max(fetched_at) from daily_flows where date>='20261222' group by date").fetchall())
print(c.execute("select * from dart_events limit 1").fetchall())
