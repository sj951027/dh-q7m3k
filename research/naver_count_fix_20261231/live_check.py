# -*- coding: utf-8 -*-
"""우회로 받은 값이 종전 방식·DB 와 같은지 실제 응답으로 잰다(DB 읽기 전용 · 적재 없음 · 가격은 출력하지 않고 같음/다름만).

① 종전 도구의 계산을 그대로 쓰되 count 만 3000 으로 한 표와 우회의 표 — 창 셋(7일 · 1년 · DB 첫날부터)
② 운영 DB 와 대조 — 마지막 저장일(12/30)은 저녁에 받은 임시 종가일 수 있어 따로 센다. 배수가 끊긴 42종목은 뺀다(끊긴 앞이 다른 것이 정상)
실행: python -X utf8 live_check.py <패치를 붙인 코드 폴더> [종목 수=150]
"""
import re
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from pathlib import Path

import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, sys.argv[1])
import naver_count_fix as F  # noqa: E402

DB = HERE.parents[1].parent / "dh-q7m3k-data" / "ohlcv.db"
N = int(sys.argv[2]) if len(sys.argv) > 2 else 150


def old_way(sym, start, end):
    """FinanceDataReader 0.9.202 naver/data.py 의 계산 그대로 — 다른 것은 count=6000 → 3000 뿐."""
    r = requests.get(f"https://fchart.stock.naver.com/sise.nhn?timeframe=day&count=3000&requestType=0&symbol={sym}", timeout=20)
    df = pd.read_csv(StringIO("\n".join(re.findall(r'<item data=\"(.*?)\" />', r.text, re.DOTALL))), delimiter="|", header=None, dtype={0: str})
    df.columns = ["Date", "Open", "High", "Low", "Close", "Volume"]
    df["Date"] = pd.to_datetime(df["Date"], format="%Y%m%d"); df.set_index("Date", inplace=True); df.sort_index(inplace=True)
    df["Change"] = df["Close"].pct_change()
    return df.loc[start:end]


def main():
    con = sqlite3.connect(f"{DB.resolve().as_uri()}?mode=ro", uri=True)
    last = con.execute("SELECT MAX(date) FROM daily_ohlcv").fetchone()[0]
    cut = {ln.split(",")[0] for ln in (HERE.parent / "backup_and_adj_guard_20261231" / "out" / "breaks.csv").read_text(encoding="utf-8-sig").splitlines()[1:]}
    ts = [t for (t,) in con.execute("SELECT ticker FROM daily_ohlcv WHERE date=? ORDER BY ticker", (last,)) if t not in cut]
    ts = ts[::max(1, len(ts) // N)][:N]
    db = {t: {d: r for d, *r in con.execute("SELECT date,open,high,low,close,volume,change_pct FROM daily_ohlcv WHERE ticker=? ORDER BY date", (t,))} for t in ts}
    con.close()
    end = pd.Timestamp.now(); starts = lambda t: [end - pd.Timedelta(days=8), end - pd.Timedelta(days=370), pd.Timestamp(min(db[t]))]

    def one(t):
        same = 0
        for s in starts(t):
            s = s.normalize(); a, b = old_way(t, s, end), F.read(t, s, end)
            try:
                pd.testing.assert_frame_equal(a, b, check_exact=True); same += 1
            except AssertionError:
                pass
        new = {i.strftime("%Y%m%d"): r for i, r in zip(b.index, b.itertuples(index=False))}
        px = vol = ch = days = 0; miss = len(set(db[t]) ^ set(new)); lastdiff = 0
        for d, o in db[t].items():
            if d not in new:
                continue
            n = new[d]
            if d == last:
                lastdiff = int(tuple(o[:4]) != tuple(int(x) for x in n[:4])); continue
            days += 1; px += tuple(o[:4]) != tuple(int(x) for x in n[:4]); vol += o[4] != int(n[4])
            ch += (o[5] is not None and n[5] == n[5]) and abs(o[5] - n[5]) > 1e-9
        return same, days, px, vol, ch, miss, lastdiff
    a = time.time()
    with ThreadPoolExecutor(3) as ex:
        R = list(ex.map(one, ts))
    S = [sum(r[i] for r in R) for i in range(7)]
    print(f"{len(ts)}종목 · {time.time() - a:.0f}초")
    print(f"① 종전 계산(count=3000)과 똑같은 표: {S[0]}/{3 * len(ts)}")
    print(f"② DB 와 대조 {S[1]:,}일: 시·고·저·종가 다른 날 {S[2]} · 거래량 다른 날 {S[3]} · 등락률 다른 날 {S[4]} · 한쪽에만 있는 날 {S[5]} | 마지막 저장일({last}) 가격이 다른 종목 {S[6]}")
    bad = [(t, r[2], r[3], r[4], r[5]) for t, r in zip(ts, R) if r[2] or r[4] or r[5]]
    print("   가격·등락률·날짜가 다른 종목:", bad[:12], f"(모두 {len(bad)})")


main()
