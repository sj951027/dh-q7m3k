# -*- coding: utf-8 -*-
"""naver_count_fix.py — 네이버 일봉을 한 번에 3,000개 이하로 나눠 받는다 (2026-12-31)

왜: FinanceDataReader(0.9.202)는 종목 일봉을 늘 `count=6000` 으로 묻는데, 2026-12-31 아침부터 네이버가 3,000개를 넘는 요청에 403 을 준다
    (실측: 3000 은 정상 · 3001 은 403). 도구는 그 403 을 '자료 없음'(빈 표)으로 돌려줘서, 그대로 두면 배치가 시세를 하나도 못 받는다.
무엇: 도구의 네이버 읽기 함수 하나만 갈아 끼운다. 주소·칸·등락률 계산(자르기 전에 전날 종가로)·기간 자르기는 원래 함수와 같다.
    다른 점 셋: ① 필요한 날 수만큼만 묻는다(매일 증분이면 10여 개) ② 3,000개로 모자라면 앞쪽을 이어서 더 묻는다
    ③ 200 이 아닌 응답은 빈 표가 아니라 오류로 올린다 — 수집기가 막힌 것을 '자료 없음'으로 적지 않게(스크리너 폴백은 오류를 삼켜 그 종목만 빠진다 — 종전과 같다). 20초 안에 답이 없어도 오류.
쓰는 법: 시세 도구를 불러온 다음 `naver_count_fix.apply()`. 여러 번 불러도 같다. 지수(KS11·KQ11)·환율·상장목록 길은 건드리지 않는다.
    한 종목씩만 묻는다 — 쉼표로 여럿을 물으면 도구가 오류를 삼키고 앞 종목 값을 다시 붙인다(도구의 원래 결함 · 우리 코드는 모두 한 종목씩).
되돌리기: apply() 를 부르는 줄을 지운다.
"""
import re
from datetime import datetime
from io import StringIO

import numpy as np
import pandas as pd
import requests

URL = "https://fchart.stock.naver.com/sise.nhn"
MAX_COUNT = 3000      # 실측 한도(2026-12-31). 바뀌면 여기만 고친다
PAD = 5               # 창 첫날의 등락률에 전날 종가가 필요해 며칠 더 받는다
MAX_PAGES = 10        # 끝없이 도는 것을 막는 상한(3,000개 × 10 = 100년 넘음)
TIMEOUT = 20


def _page(symbol, count, until=None):
    """[행 글, ...] 오래된 것부터. until(YYYYMMDD) 을 주면 그날까지의 count 개, 아니면 가장 최근 count 개."""
    p = {"timeframe": "day", "count": count, "requestType": 0, "symbol": symbol}
    if until:
        p.update(requestType=2, startTime=until)
    r = requests.get(URL, params=p, timeout=TIMEOUT)
    if r.status_code != 200:
        raise RuntimeError(f"네이버 일봉 HTTP {r.status_code} (count={count})")
    return re.findall(r'<item data=\"(.*?)\" />', r.text, re.DOTALL)


def read(symbol, start, end):
    """FinanceDataReader.naver.data._naver_data_reader 와 같은 표(날짜 인덱스 · Open/High/Low/Close/Volume/Change)."""
    first = pd.Timestamp(start).strftime("%Y%m%d")
    days = int(np.busday_count(pd.Timestamp(start).date(), datetime.now().date())) + 1      # 평일 수 ≥ 거래일 수
    want = min(max(days, 1) + PAD, MAX_COUNT)
    rows = got = _page(symbol, want)
    for _ in range(MAX_PAGES):
        if len(got) < want or not rows or rows[0][:8] < first:      # 상장일까지 다 왔거나, 창 첫날의 전날까지 받았다
            break
        want = MAX_COUNT
        edge = rows[0][:8]
        got = _page(symbol, want, until=edge)
        older = [x for x in got if x[:8] < edge]
        if not older:
            if got and got[-1][:8] == edge:                         # 경계일만 왔다 = 상장일이 꼭 장의 끝이다
                break
            raise RuntimeError(f"네이버 일봉 이어받기 실패({symbol} {edge} 앞)")      # 잘린 표를 조용히 돌려주지 않는다
        rows = older + rows
    if not rows:
        print(f'"{symbol}" invalid symbol or has no data')
        return pd.DataFrame()
    df = pd.read_csv(StringIO("\n".join(rows)), delimiter="|", header=None, dtype={0: str})
    df.columns = ["Date", "Open", "High", "Low", "Close", "Volume"]
    df["Date"] = pd.to_datetime(df["Date"], format="%Y%m%d")
    df.set_index("Date", inplace=True)
    df.sort_index(inplace=True)
    df["Change"] = df["Close"].pct_change()
    return df.loc[start:end]


def apply():
    """시세 도구에 끼운다. 끼웠으면 True. 시험용 가짜 도구처럼 네이버 부분이 없으면 아무것도 안 하고 False."""
    import FinanceDataReader as fdr
    if not hasattr(fdr, "__path__"):          # 가짜 모듈
        return False
    try:
        from FinanceDataReader.naver import data as m
        if not callable(getattr(m, "_naver_data_reader", None)):
            raise AttributeError("_naver_data_reader")
    except Exception as e:
        print(f"  ⚠️  네이버 일봉 우회를 못 끼움({type(e).__name__}: {e}) — 시세 도구의 구조가 바뀐 듯. 원래 방식으로 받는다")
        return False
    m._naver_data_reader = read
    return True
