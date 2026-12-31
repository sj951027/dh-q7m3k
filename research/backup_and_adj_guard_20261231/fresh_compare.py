# -*- coding: utf-8 -*-
"""끊긴 종목을 지금 다시 받으면 어떻게 되나 — FDR 과 같은 원천의 전 기간 응답과 DB 를 대조한다(DB 읽기 전용 · 어디에도 적재하지 않음 · 가격 원문 저장 안 함).

보는 것: 끊긴 자리 앞(옛 배수 구간)과 뒤에서 `새 응답 종가 / DB 종가` 가 각각 한 값으로 고른가, 새 응답 안에는 끊긴 자리가 없는가, 거래량도 달라지는가.
  앞이 고르고 뒤가 1 이면 = 원천은 전 기간을 다시 매겼는데 DB 의 앞부분만 옛 배수로 남은 것(다시 받으면 이어진다).
실행: python -X utf8 fresh_compare.py      (scan_breaks.py 뒤 · 네트워크 필요 · 약 10~30초)
출력: out/fresh_compare.csv
"""
import csv
import re
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
DB = HERE.parents[1].parent / "dh-q7m3k-data" / "ohlcv.db"


COUNT = 1000      # FDR 은 count=6000 으로 부르는데 2026-12-31 아침에 그 요청이 403 이었다(3000 은 정상 — REPORT §0). 여기 필요한 것은 2023-06 부터(약 860일)뿐


def fetch(t, first):
    """FDR(naver/data.py)과 같은 주소·같은 계산(Change = pct_change). 다른 것은 개수(COUNT)뿐."""
    r = requests.get("https://fchart.stock.naver.com/sise.nhn", params=dict(timeframe="day", count=COUNT, requestType=0, symbol=t), timeout=20)
    items = [x.split("|") for x in re.findall(r'<item data="(.*?)" />', r.text, re.DOTALL)]
    if not items:
        return None
    df = pd.DataFrame(items, columns=["Date", "Open", "High", "Low", "Close", "Volume"]).astype({k: float for k in ("Open", "High", "Low", "Close", "Volume")})
    df.index = pd.to_datetime(df.pop("Date"), format="%Y%m%d"); df = df.sort_index(); df["Change"] = df["Close"].pct_change()
    return df[df.index >= pd.Timestamp(first)]


def one(b):
    t, bd = b["ticker"], b["break_date"]
    con = sqlite3.connect(f"{DB.resolve().as_uri()}?mode=ro", uri=True)
    old = {d: (c, v) for d, c, v in con.execute("SELECT date, close, volume FROM daily_ohlcv WHERE ticker=? ORDER BY date", (t,))}
    con.close()
    df = None
    for _ in range(3):
        try:
            df = fetch(t, min(old))
            break
        except requests.RequestException:
            time.sleep(1)
    if df is None or len(df) == 0:
        return dict(ticker=t, result="못 받음")
    new = {i.strftime("%Y%m%d"): (int(c), int(v)) for i, c, v in zip(df.index, df["Close"], df["Volume"])}
    both = sorted(set(old) & set(new))
    r = lambda ds, j: np.array([new[d][j] / old[d][j] for d in ds if old[d][j] and new[d][j]])
    pre = [d for d in both if d < bd]; post = [d for d in both if d >= bd]
    a, z = r(pre, 0), r(post, 0); va, vz = r(pre, 1), r(post, 1)
    near = r(pre[-60:], 0)
    c = np.array([new[d][0] for d in both], float); chg = df["Change"].to_numpy(float)
    inner = int(np.sum(np.abs(c[1:] / (1 + chg[-len(c) + 1:]) - c[:-1]) > 0.6)) if len(c) == len(df) else -1
    # 1원 반올림을 빼고 본 고르기: 새 값과 '중앙 배수 × 옛 값' 의 차이가 1원 이하인 비율
    med = float(np.median(near)); fit = float(np.mean([abs(new[d][0] - med * old[d][0]) <= 1.0 + 0.0005 * old[d][0] for d in pre if old[d][0]]))
    return dict(ticker=t, result="받음", n_pre=len(pre), n_post=len(post), only_db=len(set(old) - set(new)), only_new=len([d for d in set(new) - set(old) if d <= max(old)]),
                factor_db=float(b["factor"]), factor_fresh=round(med, 5), pre_fit=round(fit, 4), post_med=round(float(np.median(z)), 5), post_same=round(float(np.mean(np.abs(z - 1) < 1e-9)), 4),
                vol_pre_med=round(float(np.median(va)), 4) if len(va) else "", vol_post_med=round(float(np.median(vz)), 4) if len(vz) else "", breaks_in_fresh=inner)


def main():
    rows = list(csv.DictReader(open(HERE / "out" / "breaks.csv", encoding="utf-8-sig")))
    a = time.time()
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, rows))
    cols = max((list(r) for r in res), key=len)
    with open(HERE / "out" / "fresh_compare.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(res)
    for r in res:
        print(" ".join(f"{k}={v}" for k, v in r.items()))
    print(f"{len(res)}종목 · {time.time() - a:.0f}초")


if __name__ == "__main__":
    main()
