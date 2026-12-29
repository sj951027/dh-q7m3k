import sqlite3, json
H = "C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/history.db"
O = "C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k-data/ohlcv.db"
def ro(p):
    c = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    c.execute("PRAGMA query_only=ON")
    return c
h, o = ro(H), ro(O)
for t in ["stage1_oversold", "stage2_filtered", "stage3_final", "lowvol_scores"]:
    print(t, [(r[1], r[2]) for r in h.execute(f"PRAGMA table_info({t})")])
    print("  rows 20261229:", h.execute(f"SELECT COUNT(*) FROM {t} WHERE run_id='20261229'").fetchone())
print([r[0] for r in o.execute("SELECT name FROM sqlite_master WHERE type='table'")])
for t in ["daily_ohlcv", "daily_ohlcv_extra"]:
    print(t, [(r[1], r[2]) for r in o.execute(f"PRAGMA table_info({t})")])
    print(o.execute(f"SELECT MIN(date),MAX(date),COUNT(*),COUNT(DISTINCT ticker) FROM {t}").fetchone())
print(o.execute("SELECT market,COUNT(*),SUM(is_suspended) FROM daily_ohlcv WHERE date='20261229' GROUP BY market").fetchall())
print(h.execute("SELECT market,COUNT(*) FROM stage1_oversold WHERE run_id='20261229' GROUP BY market").fetchall())
print(h.execute("SELECT run_id,COUNT(*) FROM stage1_oversold GROUP BY run_id").fetchall())
print(h.execute("SELECT model_id,COUNT(*) FROM lowvol_scores WHERE run_id='20261229' GROUP BY model_id").fetchall())
j = json.load(open("C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k-data/listing_cache.json", encoding="utf-8"))
print(type(j), list(j)[:5] if isinstance(j, dict) else j[:2])
if isinstance(j, dict):
    for k, v in j.items():
        print(k, type(v), str(v)[:300])
