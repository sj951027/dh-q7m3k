# -*- coding: utf-8 -*-
"""시세를 받는 길 — 야후 일봉 · 네이버 일봉 · 네이버 기준가. 받기만 하고 판단은 guard.py 가 한다.

PTW v5.65(`app/daily_bars.py`)에서 가져온 것: 야후 기호 꼬리(.KS → .KQ)와 '주식만' 확인 · 네이버 작은 요청 · '정말 없음'과 '못 받음'의 구분.
스크리너 `naver_count_fix.py` 에서 가져온 것: 3,000개를 넘으면 403 → 3,000개씩 앞으로 이어 받기.
새로 넣은 것: 네이버 기준가(naver_base) — 다음 거래일의 '전일 대비'를 거꾸로 풀면 그날의 정규장 종가가 나온다. 네이버의 종가 칸 자체는 2026-09-14 부터 장외 가격이다.

모든 요청은 Http 하나를 지난다: 한 번에 하나 · 요청 사이 쉬기 · 거절(401·403·429)이면 그 자리에서 전체 중단(Blocked).
"""
import re
import time

import pandas as pd
import requests

YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/"
NAVER = "https://fchart.stock.naver.com/sise.nhn"
NAVER_PRICE = "https://m.stock.naver.com/api/stock/{}/price"
MAX_COUNT = 3000        # 네이버 일봉 한도(2026-12-31·2027-01-01 실측: 3000 정상 · 3001 은 403)
MAX_PAGES = 10
COLS = ["open", "high", "low", "close", "volume"]


class SourceError(RuntimeError):
    """못 받았거나 알아볼 수 없는 답. '봉이 정말 없음'(빈 표)과 다르다."""


class Blocked(SourceError):
    """제공처가 거절했다 — 더 두드리지 않고 그 실행을 끝낸다."""


class Http:
    """순차·저속 요청기. pause = 요청 사이 최소 간격(초)."""

    def __init__(self, pause=1.0, timeout=15, get=None, sleep=time.sleep, clock=time.monotonic):
        self.pause, self.timeout = pause, timeout
        self._get, self._sleep, self._clock = get or requests.get, sleep, clock
        self._last = None
        self.count = 0

    def __call__(self, url, params):
        if self._last is not None:
            wait = self.pause - (self._clock() - self._last)
            if wait > 0:
                self._sleep(wait)
        self.count += 1
        try:
            r = self._get(url, params=params, headers={"User-Agent": "Mozilla/5.0"}, timeout=self.timeout)
        except requests.RequestException as e:
            raise SourceError(f"{_host(url)}: {type(e).__name__}") from None
        finally:
            self._last = self._clock()
        if r.status_code in (401, 403, 429):
            raise Blocked(f"{_host(url)}: HTTP {r.status_code}")
        return r


def _host(url):
    return url.split("/")[2]


def _epoch(day, hours=0):
    return int((pd.Timestamp(day) + pd.Timedelta(hours=hours - 9)).timestamp())


def _frame(rows):
    """{YYYYMMDD: [시,고,저,종,거래량]} → 표(날짜 글자 인덱스, 오래된 것부터)."""
    df = pd.DataFrame.from_dict(rows, orient="index", columns=COLS, dtype=float).sort_index()
    df.index = df.index.astype(object)             # 빈 표도 글자 인덱스로 — 숫자 인덱스면 날짜 글자와 견줄 때 죽는다
    return df


def yahoo(http, code, start, end, market=None):
    """야후 일봉(정규장). 날짜는 YYYYMMDD. 종가가 빈 봉은 뺀다. 두 기호에 모두 없으면 빈 표."""
    order = (".KQ", ".KS") if str(market).upper().startswith("KOSDAQ") else (".KS", ".KQ")
    for sfx in order:
        r = http(YAHOO + code + sfx, {"period1": _epoch(start), "period2": _epoch(end, 24), "interval": "1d"})
        if r.status_code == 404:
            continue
        if r.status_code != 200:
            raise SourceError(f"yahoo {code}{sfx}: HTTP {r.status_code}")
        try:
            j = r.json()["chart"]["result"][0]
            # 반대쪽 시장 기호에 같은 이름의 가짜 항목(MUTUALFUND)이 있다(v5.65 실측)
            if j["meta"].get("instrumentType") != "EQUITY" or j["meta"].get("currency") != "KRW":
                continue
            q = j["indicators"]["quote"][0]
            rows = {}
            for i, t in enumerate(j.get("timestamp") or []):
                v = [q[c][i] for c in COLS]
                if v[3]:
                    rows[pd.Timestamp(t + 32400, unit="s").strftime("%Y%m%d")] = [float(x) if x is not None else float("nan") for x in v]
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise SourceError(f"yahoo {code}{sfx}: 형식 이상({type(e).__name__})") from None
        if rows:
            df = _frame(rows)
            return df[(df.index >= start) & (df.index <= end)]
    return _frame({})


def _naver_page(http, code, count, until):
    r = http(NAVER, {"timeframe": "day", "count": count, "requestType": 2, "startTime": until, "symbol": code})
    if r.status_code != 200:
        raise SourceError(f"naver {code}: HTTP {r.status_code}")
    rows = [x.split("|") for x in re.findall(r'<item data="(.*?)" />', r.text, re.DOTALL)]
    if not rows and "<protocol" not in r.text:          # 없는 종목에는 빈 <protocol /> 만 온다(v5.64 실측)
        raise SourceError(f"naver {code}: 알아볼 수 없는 응답")
    try:
        return {x[0][:8]: [float(v) for v in x[1:6]] for x in rows}
    except (ValueError, IndexError):
        raise SourceError(f"naver {code}: 형식 이상") from None


def naver(http, code, start, end):
    """네이버 일봉. 평일 수만큼만 묻고, 3,000개로 모자라면 앞쪽을 이어 받는다. 봉이 없으면 빈 표."""
    want = min(len(pd.bdate_range(start, end)) + 5, MAX_COUNT)
    rows = got = _naver_page(http, code, want, end)
    for _ in range(MAX_PAGES):
        if len(got) < want or not rows or min(rows) <= start:
            break
        edge, want = min(rows), MAX_COUNT
        got = _naver_page(http, code, want, edge)
        older = {d: v for d, v in got.items() if d < edge}
        if not older:
            if set(got) == {edge}:                     # 경계일만 왔다 = 상장일까지 다 받았다
                break
            raise SourceError(f"naver {code}: {edge} 앞을 이어 받지 못함")      # 잘린 표를 조용히 돌려주지 않는다
        rows = {**older, **rows}
    df = _frame(rows)
    return df[(df.index >= start) & (df.index <= end)]


def naver_base(http, code, pages=(1,), size=60):
    """{YYYYMMDD: (그날의 정규장 종가, 그날 시가)} — 종가는 다음 거래일 봉의 '종가 − 전일 대비'로 거꾸로 푼 값. 마지막 봉은 아직 알 수 없다.

    다음 거래일에 거래가 없었으면(정지) 쓰지 않는다. 이 주소의 값은 일봉(fchart)과 달리 **수정 전 가격**이다(2026-10 무상증자 종목으로 실측)
    → 시가를 같이 돌려주고, guard 가 일봉 시가와 같은 날만 쓴다. 권리락 전날은 조정된 기준가라 그날 종가와 다를 수 있다.
    pages 는 이어진 쪽 번호여야 한다(1 = 가장 최근)."""
    bars = {}
    for p in pages:
        r = http(NAVER_PRICE.format(code), {"pageSize": size, "page": p})
        if r.status_code != 200:
            raise SourceError(f"naver-price {code}: HTTP {r.status_code}")
        try:
            got = r.json()
            for x in got:
                num = {k: float(str(x[k]).replace(",", "")) for k in ("closePrice", "compareToPreviousClosePrice", "accumulatedTradingVolume", "openPrice")}
                bars[x["localTradedAt"][:10].replace("-", "")] = num
        except (KeyError, TypeError, ValueError) as e:
            raise SourceError(f"naver-price {code}: 형식 이상({type(e).__name__})") from None
        if len(got) < size:
            break
    days = sorted(bars)
    return {prev: (bars[d]["closePrice"] - bars[d]["compareToPreviousClosePrice"], bars[prev]["openPrice"])
            for prev, d in zip(days, days[1:]) if bars[d]["accumulatedTradingVolume"] > 0}
