# -*- coding: utf-8 -*-
"""P44 확인(읽기 전용) — 12/23 배치 뒤 short_flows 신용 보존 · daily_flows 행 수."""
import sqlite3, sys, os

cands = ["history.db", "../dh-q7m3k-data/ohlcv.db"]
for p in cands:
    if not os.path.exists(p):
        print("없음:", p); continue
    con = sqlite3.connect("file:%s?mode=ro" % p.replace("\\", "/"), uri=True)
    tabs = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    print("==", p, "short_flows" in tabs, "daily_flows" in tabs)
    if "short_flows" in tabs:
        cols = [r[1] for r in con.execute("PRAGMA table_info(short_flows)")]
        print("열:", cols)
        noncredit = [c for c in cols if c not in ("ticker", "date", "fetched_at") and not c.startswith("credit_bal_")]
        first = noncredit[0]
        print("[가] 날짜별: 행 수 · 신용 있는 행 · %s 있는 행 · 받은 시각 최대" % first)
        q = ('SELECT date, COUNT(*), SUM(credit_bal_qty IS NOT NULL), SUM("%s" IS NOT NULL), MAX(fetched_at) '
             'FROM short_flows WHERE date>="20261028" GROUP BY date ORDER BY date' % first)
        for r in con.execute(q):
            print("  ", r)
        n = con.execute("SELECT COUNT(*) FROM (SELECT date FROM short_flows GROUP BY date "
                        "HAVING SUM(credit_bal_qty IS NOT NULL)>1000)").fetchone()[0]
        print("신용이 1,000종목 넘게 있는 날짜 수:", n)
        print("전체 행:", con.execute("SELECT COUNT(*) FROM short_flows").fetchone()[0])
        print("칸별 채움(12/18~12/23):")
        for c in noncredit:
            rows = con.execute('SELECT date, SUM("%s" IS NOT NULL) FROM short_flows '
                               'WHERE date>="20261218" GROUP BY date ORDER BY date' % c).fetchall()
            print("  ", c, rows)
    if "daily_flows" in tabs:
        print("[나] daily_flows 날짜별 행 수")
        for r in con.execute("SELECT date, COUNT(*) FROM daily_flows WHERE date>='20261214' GROUP BY date ORDER BY date"):
            print("  ", r)
    con.close()
