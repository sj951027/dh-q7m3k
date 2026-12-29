"""Checks: oversold recompute vs stored stage1 (runs <= 20260911), missing names, survivorship, price jumps. No returns printed."""
import re, sqlite3
P = "C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/research/kr_outside_oversold_20261229/independent/i3_planA.py"
src_txt = open(P, encoding="utf-8").read().split("tk = np.array(tick)")[0]   # loader + oversold() only
exec(src_txt)
h = sqlite3.connect("file:C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/history.db?mode=ro", uri=True)
h.execute("PRAGMA query_only=ON")
runs = [r for (r,) in h.execute("select distinct run_id from stage1_oversold where run_id<=? order by run_id", (LAST,))]
runs = [r for r in runs if r in di]
pos = {t: j for j, t in enumerate(tick)}
n = ex = d1 = side = side70 = miss = 0
for rr in runs[::8]:
    for t, o in h.execute("select ticker, oversold_score from stage1_oversold where run_id=?", (rr,)):
        j = pos.get(t)
        q = oversold(j, di[rr]) if j is not None else np.nan
        if o is None or np.isnan(q): miss += 1; continue
        n += 1; ex += abs(q - o) < 0.051; d1 += abs(q - o) <= 1.0
        side += (q >= 40) == (o >= 40); side70 += (40 <= q < 70) == (40 <= o < 70)
print("runs checked", len(runs[::8]), "of", len(runs), "rows", n, "missing", miss, "exact", ex / n, "within1", d1 / n, "40-side", side / n, "40-70 door", side70 / n)
nm = dict(h.execute("select ticker, max(name) from stage1_oversold group by ticker").fetchall())
mis = [t for t in tick if t.endswith("0") and t not in name]
kw = [t for t in mis if any(k in (nm.get(t) or "") for k in FIN)]
print("no cache name:", len(mis), "of which history.db has name:", sum(t in nm for t in mis), "financial-like by that name:", len(kw))
jump = (r.abs() > 0.31).values
print("cells |daily move|>31% (price-limit breach, adj. artifacts or resumptions), idx>=253, common nonfin:", int(jump[253:][:, common & nf].sum()))
print("fetched_at min main:", con.execute("select min(fetched_at) from daily_ohlcv").fetchone())
print("DISAPPEARED before 20260601:", con.execute("select count(*) from universe_events where event='DISAPPEARED' and date<'20260601'").fetchone())
print("NEW before 20260601:", con.execute("select count(*) from universe_events where event='NEW' and date<'20260601'").fetchone())
try:
    t10 = sqlite3.connect("file:" + D + "ohlcv_10y.db?mode=ro", uri=True); t10.execute("PRAGMA query_only=ON")
    dl = [t for (t,) in t10.execute("select ticker from meta where note like '%delisted%' and ticker like '%0'")]
    q = {t: t10.execute("select max(date) from prices where ticker=?", (t,)).fetchone()[0] for t in dl}
    w = [t for t, d in q.items() if d and "20240705" <= d < "20260601"]
    print("10y DB: common delisted with last price in 20240705..20260531:", len(w), "of which nonfin by 10y name n/a; present in ohlcv.db main:", sum(t in sm for t in w))
except Exception as e:
    print("10y check failed", e)
