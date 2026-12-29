import sqlite3, json
D = "C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k-data/"
c = sqlite3.connect("file:" + D + "ohlcv.db?mode=ro", uri=True)
c.execute("PRAGMA query_only=ON")
for (n, s) in c.execute("select name, sql from sqlite_master where type='table'"):
    print(n, s)
for t in ("daily_ohlcv", "daily_ohlcv_extra"):
    print(t, c.execute(f"select count(*), count(distinct ticker), min(date), max(date) from {t} where date<='20260911'").fetchone())
    print(c.execute(f"select ticker,date,volume,shares,is_suspended from {t} where date='20260911' limit 2").fetchall())
j = json.load(open(D + "listing_cache.json", encoding="utf-8"))
print(type(j), list(j)[:5] if isinstance(j, dict) else j[:2])
if isinstance(j, dict):
    for k, v in j.items():
        print(k, type(v), (v[:2] if isinstance(v, list) else str(v)[:200]))
