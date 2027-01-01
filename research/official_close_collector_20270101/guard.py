# -*- coding: utf-8 -*-
"""받은 값이 그날의 정규장 공식 종가인지 가린다. 순수 함수만(네트워크·DB 없음). 확인 못 한 값은 통과가 아니라 격리다.

한 봉이 통과하는 차례(하나라도 걸리면 그 이유로 격리):
  ① 날짜   네이버 일봉에 있는 날인가                                     아니면 not_trading_day
  ② 자료   야후 봉이 있는가                                              아니면 missing_yahoo (아래 대신 쓰는 값이 없을 때)
  ③ 배수   야후 시가 = 네이버 시가(1원 안)인가                            아니면 scale_mismatch — 분할·권리락 조정이 한쪽에만 들어간 것
  ④ 범위   야후 종가가 네이버 그날 저가~고가 안인가                       아니면 out_of_range
  ⑤ 종가   9/14 전: 야후 종가 = 네이버 종가인가                           아니면 close_conflict
           9/14 부터: 네이버 종가는 장외 가격이라 안 쓴다. 기준가가 있으면 같아야 한다   아니면 base_conflict
  ⑥ 미완성 오늘 봉은 16시 전이면 보지 않는다 · 9/14 부터 기준가로 확인 못 한 봉은 야후 거래량이 네이버와 같아야 한다   아니면 unfinished
  ⑦ 점프   전날 대비 가격제한폭(±30%)을 넘지 않는가                       넘으면 그날부터 뒤를 모두 jump_over_limit
정지일: 네이버의 정지일 종가가 정지 전 마지막으로 통과한 종가와 같으면 그 값(source=carry). 아니면 halted_unverified.
야후 봉이 없거나 배수가 다를 때 대신 쓰는 값: 9/14 전 = 네이버 종가 · 9/14 부터 = 네이버 기준가(다음 거래일에 알 수 있다).
**네이버 종가 칸은 9/14 부터 어떤 경우에도 통과시키지 않는다.** 같은 기준에서 종가끼리 어긋나면(④⑤) 대신 쓰지 않고 격리한다 — 어느 쪽이 맞는지 모른다.
기준가는 수정 전 가격이라, 그 봉의 시가가 일봉 시가와 같은 날만 쓴다(다르면 없는 것으로 친다).
권리락 전날의 기준가는 이미 배수가 곱해진 값인데, 네이버 일봉이 과거를 늦게 고치면 그것을 가려낼 수 없다 → 기준가 **홀로** 통과시키거나 쌓인 값에
다툼을 거는 것은 뒤에 SETTLE 봉이 더 쌓인 다음에만 한다. 정지가 시작되면 첫 정지일의 네이버 종가가 전날의 기준가 구실을 한다(실측 76/78).

v5.65 와 다른 점: 거기는 '그날 범위를 0.3% 넘게 벗어난 날이 3일 넘으면 그 종목은 통째로 네이버로'였다. 화면에는 맞는 선택이지만 공식 종가만 쌓는 데는
① 0.3% 안쪽의 배수 차이(247540 의 2026-08-25~09-02, 약 0.15%)가 지나가고 ② 네이버로 돌린 종목은 9/14 부터 장외 가격이 된다.
시가에는 장외 가격이 섞이지 않아 날마다 1원 단위로 견줄 수 있다 → 기준이 다른 날만 격리하고 나머지 날은 야후 값을 그대로 쓴다.
"""
from dataclasses import dataclass
from typing import Optional

import numpy as np

AFTER_MARKET = "20260914"    # KRX 애프터마켓 개장 — 이날부터 네이버 종가·고가·저가에 장외 가격이 섞인다
CLOSE_HOUR = 16              # 이 시각(KST) 전에는 오늘 봉을 보지 않는다
WON = 1.01                   # '같다'의 여유 — 수정주가 반올림 1원. 호가 단위가 1원인 2,000원 미만만 한 호가와 겹친다
LIMIT = 0.305                # 가격제한폭 30% + 호가 반올림(price_jump.OFFICIAL_LIMIT 과 같은 값)
VOL_TOL = 0.01               # 거래량이 이만큼 넘게 다르면 덜 들어온 봉(표본의 99.6% 가 이 안)
SETTLE = 5                   # 기준가를 홀로 믿기까지 기다리는 봉 수 — 과거 조정은 당일이나 다음 거래일에 들어온다(12월 7종목 실측)의 넉넉한 배
SAME_SHARE, SAME_MIN = 0.6, 20   # 하루에 야후 = 네이버 종가인 종목 비율(평소 20% 안팎) · 그 비율을 믿을 최소 종목 수
MIN_LINK = 3                 # 쌓인 값과 새 값을 잇는 데 필요한 겹친 날 수


@dataclass
class Row:
    date: str
    ok: bool
    reason: str = ""                  # 격리 이유
    close: Optional[float] = None     # 통과한 값
    source: str = ""                  # yahoo · naver(9/14 전) · naver_base · carry(정지일)
    level: str = ""                   # same(두 종가가 같음) · range(범위 안) · base(기준가) · naver_only(9/14 전 네이버 홀로) · halted
    open: Optional[float] = None      # 네이버 시가 — 나중에 수정주가 배수를 재는 자
    yahoo: Optional[float] = None
    naver: Optional[float] = None
    base: Optional[float] = None
    settled: bool = False             # 뒤에 SETTLE 봉이 더 있다 — 기준가로 다툼을 걸어도 된다


def near(a, b, tol=WON):
    return a is not None and b is not None and np.isfinite(a) and np.isfinite(b) and abs(a - b) <= tol


def _num(v):
    return float(v) if v is not None and np.isfinite(v) else None


def judge(y, n, base=None, now=None, released=()):
    """야후 표 y · 네이버 표 n · 기준가 base(sources 의 모양) → [Row]. now = 한국시간 datetime.
    released = 사람이 확인해 점프를 풀어 준 날짜들."""
    base, out, prev, last, broken = dict(base or {}), [], None, None, None      # last = 바로 앞 거래일의 통과한 종가(정지일은 건너뛴다)
    today = now.strftime("%Y%m%d") if now else None
    skip = lambda d: today and (d > today or (d == today and now.hour < CLOSE_HOUR))
    bars = [d for d in n.index if not skip(d)]
    for d, nxt in zip(bars, bars[1:]):
        if n.low[nxt] <= 0 < n.low[d]:
            base[d] = (n.close[nxt], n.open[d])
    settled = set(bars[:-SETTLE])
    for d in sorted({*bars, *(d for d in y.index if not skip(d))}):
        yb = y.loc[d] if d in y.index else None
        yc = _num(yb.close) if yb is not None else None
        if d not in n.index:
            out.append(Row(d, False, "not_trading_day", yahoo=yc))
            continue
        nb = n.loc[d]
        halted = nb.low <= 0                              # 정지일 — 네이버는 시가·고가·저가를 0 으로 준다
        r = _halted(d, yc, float(nb.close), last) if halted else _bar(d, yb, yc, nb, base.get(d), d in settled)
        # ⑦ 전날(통과 못 했으면 그날 범위)과 견준 점프 — 한 번 끊기면 배수가 풀릴 때까지 뒤를 모두 막는다. 통과 못 한 날은 시가로 본다
        value = r.close if r.ok else None
        probe = value if value is not None else None if halted else float(nb.open)
        if d in released:
            broken = None
        elif probe is not None and prev is not None and not prev[0] * (1 - LIMIT) <= probe <= prev[1] * (1 + LIMIT):
            broken = d
        if broken and r.ok:
            r.ok, r.reason, r.close, r.source, r.level = False, "jump_over_limit", None, "", ""
        if not halted:                                    # 정지일은 견줄 기준을 바꾸지 않는다
            prev = (value, value) if value is not None else (nb.low, nb.high)
            last = r.close if r.ok else None
        elif r.ok and last is None:                       # 창이 (9/14 전) 정지 중에 시작했다
            prev, last = (value, value), value
        out.append(r)
    return out


def _halted(d, yc, nc, last):
    info = dict(yahoo=yc, naver=nc)
    if near(nc, last) or (last is None and d < AFTER_MARKET and near(yc, nc)):
        return Row(d, True, "", last if last is not None else nc, "carry", "halted", **info)
    return Row(d, False, "halted_unverified", **info)


def _bar(d, yb, yc, nb, b, settled):
    nc, no, r = float(nb.close), float(nb.open), None
    bc = _num(b[0]) if b and near(b[1], no) else None
    info = dict(open=no, yahoo=yc, naver=nc, base=bc, settled=settled)
    bad = lambda why: Row(d, False, why, **info)
    good = lambda v, src, lv: Row(d, True, "", float(v), src, lv, **info)
    in_range = lambda v: nb.low - WON <= v <= nb.high + WON
    if yc is None or not near(float(yb.open), no):
        if d < AFTER_MARKET and in_range(nc):
            return good(nc, "naver", "naver_only")
        if d >= AFTER_MARKET and bc is not None and settled:
            return good(bc, "naver_base", "base") if in_range(bc) else bad("base_conflict")
        return bad("missing_yahoo" if yc is None else "scale_mismatch")
    if not in_range(yc):
        r = "out_of_range"
    elif d < AFTER_MARKET and not near(yc, nc):
        r = "close_conflict"
    elif d >= AFTER_MARKET and bc is not None and not near(yc, bc):
        r = "base_conflict"
    elif d >= AFTER_MARKET and bc is None and abs(yb.volume - nb.volume) > VOL_TOL * nb.volume:
        r = "unfinished"
    if r:
        return bad(r)
    # 견준 값이 있으면 그 값(정수)을 쓴다 — 1원 안의 차이에서 어느 쪽이 공식인지 안다
    return good(nc, "yahoo", "same") if d < AFTER_MARKET else good(yc, "yahoo", "range") if bc is None else good(bc, "yahoo", "base")


def contaminated_days(rows_by_ticker):
    """야후까지 장외 가격으로 바뀐 날을 찾는다: 기준가로 확인되지 않은 통과 봉 가운데 야후 종가 = 네이버 종가인 비율이 지나치게 높은 날.
    평소 그 비율은 20% 안팎이다. 종목이 SAME_MIN 보다 적은 날은 판단하지 않는다."""
    tally = {}
    for rows in rows_by_ticker.values():
        for r in rows:
            if r.ok and r.level == "range":
                k = tally.setdefault(r.date, [0, 0])
                k[0] += near(r.yahoo, r.naver, 0.01)
                k[1] += 1
    return {d: (same, m) for d, (same, m) in tally.items() if m >= SAME_MIN and same / m > SAME_SHARE}


def missing_days(naver_days, calendar):
    """시장 달력(calendar)에는 있는데 그 종목 네이버 일봉에 없는 날. 그 종목의 첫 봉 앞은 상장 전으로 본다."""
    return [d for d in calendar if naver_days and min(naver_days) < d and d not in naver_days]


def market_calendar(days_by_ticker, min_tickers=5):
    """받은 종목 절반 넘게가 가진 날 = 거래일. 종목이 너무 적으면 빈 목록(판단 안 함)."""
    if len(days_by_ticker) < min_tickers:
        return []
    c = {}
    for days in days_by_ticker.values():
        for d in days:
            c[d] = c.get(d, 0) + 1
    return sorted(d for d, k in c.items() if k > len(days_by_ticker) / 2)


def link(stored, current, tol=None):
    """쌓인 시가(stored)와 지금 네이버 시가(current)를 겹친 날에서 견줘 수정주가 배수를 찾는다. 둘 다 {날짜: 시가}.
    tol = {날짜: 그날 허용 오차} — 이미 배수를 곱한 시가는 반올림 오차도 그만큼 커져 있다(기본 WON).

    돌려주는 것: ("same", None, None) 그대로 · ("adjusted", 배수, 적용 경계) 경계 날짜 앞의 쌓인 값에 배수를 곱하면 지금 기준 · ("unclear", None, None) 이을 수 없음.
    경계 = 이미 새 기준이던 첫 겹친 날(없으면 None = 겹친 날 전부가 옛 기준). 배수가 한 번에 둘 이상 바뀌면 unclear — 사람이 --adjust 로 적는다."""
    days = sorted(d for d in stored if d in current and stored[d] and current[d])
    t = {d: (tol or {}).get(d, WON) for d in days}
    if len(days) < min(MIN_LINK, max(len(stored), 1)):
        return "unclear", None, None
    diff = [i for i, d in enumerate(days) if not near(stored[d], current[d], t[d])]
    if not diff or (len(diff) < MIN_LINK and diff[0] > 0 and diff[-1] < len(days) - 1):
        return "same", None, None            # 하루이틀만 다르고 그 앞뒤가 같으면 배수 변경이 아니다(조정은 앞쪽 전부를 바꾼다)
    k = diff[-1] + 1
    old = days[:k]
    if len(old) < min(MIN_LINK, len(days)):
        return "unclear", None, None
    f = sum(current[d] for d in old) / sum(stored[d] for d in old)
    if any(abs(current[d] - stored[d] * f) > max(2 * WON, 0.0005 * current[d], t[d] * max(1.0, f)) for d in old):
        return "unclear", None, None         # 배수가 한 가지가 아니다
    return "adjusted", f, (days[k] if k < len(days) else None)
