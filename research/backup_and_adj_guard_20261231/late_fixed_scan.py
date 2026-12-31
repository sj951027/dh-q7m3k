# -*- coding: utf-8 -*-
"""scan_breaks.py 가 못 보는 꼴 — 원천의 응답 자체에 단절이 있었고(그래서 change_pct 도 같이 튀었고) 원천이 **나중에** 고친 자리.

DB 에서 저장된 하루 등락이 가격제한폭(±30%)을 넘는 종목만 지금 다시 받아, 구간별 배수(새 값 ÷ DB 값)가 갈라지는지 본다.
(전 종목을 다시 받지 않는 까닭: 원천이 12/31 아침 일부 요청을 막고 있어 배치 앞에서 부담을 주지 않으려는 것 — 그래서 등락이 제한폭 안에 숨은 것은 못 본다.)
읽기 전용 · 적재 안 함. 실행: python -X utf8 late_fixed_scan.py   → out/late_fixed.csv
"""
import csv
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

import fresh_compare as F

HERE = Path(__file__).resolve().parent
LIMIT = 0.305


def segments(old, new):
    """[(첫날, 끝날, 배수, 날 수)] — 1원 반올림보다 크게 배수가 바뀌면 새 구간."""
    out = []
    for d, c in old:
        if d not in new or not c:
            continue
        r = new[d] / c
        if out and abs(new[d] - out[-1][2] * c) <= 1.0 + 0.004 * new[d]:
            out[-1][1] = d; out[-1][3] += 1
        else:
            out.append([d, d, r, 1])
    return out


def one(t):
    con = sqlite3.connect(f"{F.DB.resolve().as_uri()}?mode=ro", uri=True)
    old = con.execute("SELECT date, close FROM daily_ohlcv WHERE ticker=? ORDER BY date", (t,)).fetchall(); con.close()
    for _ in range(3):
        try:
            df = F.fetch(t, old[0][0])
            break
        except requests.RequestException:
            df = None; time.sleep(1)
    if df is None:
        return t, None
    return t, segments(old, {i.strftime("%Y%m%d"): c for i, c in zip(df.index, df["Close"])})


def main():
    con = sqlite3.connect(f"{F.DB.resolve().as_uri()}?mode=ro", uri=True)
    q = con.execute("SELECT DISTINCT ticker FROM daily_ohlcv WHERE abs(change_pct) > ?", (LIMIT,)).fetchall()
    last = con.execute("SELECT MAX(date) FROM daily_ohlcv").fetchone()[0]
    live = {t for (t,) in con.execute("SELECT ticker FROM daily_ohlcv WHERE date=?", (last,))}; con.close()
    known = {r["ticker"]: r["break_date"] for r in csv.DictReader(open(HERE / "out" / "breaks.csv", encoding="utf-8-sig"))}
    ts = sorted(t for (t,) in q); a = time.time()
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, ts))
    rows, none = [], [t for t, s in res if s is None]
    for t, s in res:
        for x, y in zip(s or [], (s or [])[1:]):
            if known.get(t) != y[0]:
                rows.append(dict(ticker=t, listed_now=int(t in live), break_date=y[0], prev_date=x[1], factor_before=round(x[2], 5), factor_after=round(y[2], 5), n_before=x[3], n_after=y[3]))
    with open(HERE / "out" / "late_fixed.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["ticker", "listed_now", "break_date", "prev_date", "factor_before", "factor_after", "n_before", "n_after"]); w.writeheader(); w.writerows(rows)
    print(f"저장된 등락이 ±{LIMIT:.1%} 를 넘은 종목 {len(ts)} · 응답 없음 {len(none)}(상장 중 {len([t for t in none if t in live])}) · 추가로 갈라진 자리 {len(rows)} · 종목 {len({r['ticker'] for r in rows})} · {time.time() - a:.0f}초")
    for r in rows[:60]:
        print(r)


if __name__ == "__main__":
    main()
