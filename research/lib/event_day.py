# -*- coding: utf-8 -*-
"""event_day.py — 사건일(공시·신호)을 거래일 칸에 배정하는 한 곳 (2026-12-26 · DECISIONS_PENDING §14)

왜: 11/10 에 `searchsorted` 가 시세 시작일보다 앞선 공시 83건을 전부 첫 시세일로 몰아넣었다(`pitfalls/method.md`). 같은 두세 줄이
    연구 스크립트마다 따로 적혀 있어 한 곳을 고쳐도 다른 곳이 남았다. 여기서는 배정하지 못한 까닭을 칸마다 돌려주고, 개수의 합이 입력과 같다.

세 가지 규칙(rule):
  'on_or_next'  그날이 거래일이면 그날, 아니면 다음 첫 거래일   — 공시 접수일(K41·자사주·희석 연구가 쓴 규칙). 매수는 여기서 +1.
  'next'        그날보다 **뒤**의 첫 거래일                     — 장 마감 뒤 공개로 보는 보수 규칙(접수 당일을 안 쓴다)
  'on_or_prev'  그날이 거래일이면 그날, 아니면 앞선 거래일       — 추천 run(`leaderboard.anchor` 와 같다 · 달력 5일 안에서만)
까닭(reason): '배정' · '옮김'(휴장일이라 다른 거래일로) · '시작 전' · '끝 뒤' · '너무 멂' · '날짜 아님'.   배정 못 한 칸의 위치는 −1(호출하는 쪽이 음수 색인으로 쓰지 않게 `ok` 로 거른다).

자료 달력(dates)은 부르는 쪽이 준다 — 자른 시세(--asof)를 주면 그 뒤 사건은 '끝 뒤'가 된다(미래로 안 넘어간다).
  **on_or_prev 는 예외**: 달력 끝에서 5일 안의 날은 마지막 거래일로 간다(leaderboard.anchor 와 같은 동작) → asof 뒤의 run 은 부르는 쪽이 먼저 뺀다.
검사: `tests/test_event_day_lib.py`(꾸민 자료) · 기존 스크립트와 0-diff: `tests/test_common_zero_diff.py`.
"""
import datetime as _dt

import numpy as np
import pandas as pd

OK, MOVED, BEFORE, AFTER, FAR, BAD = "배정", "옮김", "시작 전", "끝 뒤", "너무 멂", "날짜 아님"
REASONS = (OK, MOVED, BEFORE, AFTER, FAR, BAD)
RULES = ("on_or_next", "next", "on_or_prev")
ANCHOR_BACK_DAYS = 5             # leaderboard.anchor 가 뒤로 찾는 달력 일수(1~5일) — 어긋나면 0-diff 시험이 잡는다


def ymd(x):
    """무엇이든 'YYYYMMDD' 로. 날짜가 아니면(빈 값·20260230 같은 없는 날) None."""
    if x is None:
        return None
    if isinstance(x, (_dt.date, _dt.datetime, np.datetime64, pd.Timestamp)):
        t = pd.Timestamp(x)
        return None if pd.isna(t) else t.strftime("%Y%m%d")
    if isinstance(x, (float, np.floating)):
        if not np.isfinite(x) or x != int(x):
            return None
        x = int(x)
    s = str(x).strip().replace("-", "").replace(".", "").replace("/", "")
    if len(s) != 8 or not (s.isascii() and s.isdigit()):
        return None
    try:
        _dt.date(int(s[:4]), int(s[4:6]), int(s[6:]))
    except ValueError:
        return None
    return s


def check_calendar(dates):
    """거래일 달력 = YYYYMMDD 글자, 오름차순, 겹침 없음. 어기면 ValueError(조용히 틀린 자리에 넣지 않는다)."""
    d = [str(x) for x in dates]
    if not d:
        raise ValueError("거래일 달력이 비었다")
    if any(ymd(x) != x for x in d):
        raise ValueError("거래일 달력에 YYYYMMDD 가 아닌 값이 있다")
    if any(a >= b for a, b in zip(d[:-1], d[1:])):
        raise ValueError("거래일 달력이 오름차순이 아니거나 겹친다")
    return np.array(d, dtype="U8")


def _days(a, b):
    f = lambda s: _dt.date(int(s[:4]), int(s[4:6]), int(s[6:]))
    return (f(b) - f(a)).days


def assign_days(dates, days, rule="on_or_next", max_days=None):
    """days(날짜 목록) → (위치 배열 int, 까닭 배열). 배정 못 한 칸은 −1.
    max_days: 옮긴 거리(달력 일수)가 이보다 크면 '너무 멂'(기본 — on_or_prev 는 5, 나머지는 제한 없음)."""
    if rule not in RULES:
        raise ValueError(f"모르는 규칙: {rule!r} — {RULES}")
    cal = check_calendar(dates); n = len(cal)
    if max_days is None and rule == "on_or_prev":
        max_days = ANCHOR_BACK_DAYS
    pos = np.full(len(days), -1, dtype=int); why = np.empty(len(days), dtype=object)
    memo = {}
    for k, raw in enumerate(days):
        d = ymd(raw)
        if d is None:
            why[k] = BAD; continue
        if d not in memo:
            if rule == "on_or_prev":
                i = int(np.searchsorted(cal, d, side="right")) - 1
                r = BEFORE if i < 0 else None
            elif d < cal[0]:                                   # 달력이 시작하기 전의 사건 — 첫 시세일로 몰지 않는다
                i, r = -1, BEFORE
            else:
                i = int(np.searchsorted(cal, d, side="left" if rule == "on_or_next" else "right"))
                r = AFTER if i >= n else None
            if r is None:
                gap = abs(_days(d, cal[i]))
                r = FAR if (max_days is not None and gap > max_days) else (OK if gap == 0 or (rule == "next" and d in cal) else MOVED)
            memo[d] = (i if r in (OK, MOVED) else -1, r)
        pos[k], why[k] = memo[d]
    return pos, why


def receipt_day(rcept_dt, rcept_no=None):
    """공시를 알 수 있던 날 = 접수일과 접수번호 앞 8자리 중 **늦은 쪽**(`pitfalls/data.md` — 목록 날짜가 옛날인데 번호가 훨씬 뒤인 보고서가 있다).
    번호가 없거나 날짜 꼴이 아니면 접수일 그대로."""
    d = ymd(rcept_dt); q = ymd(str(rcept_no)[:8]) if rcept_no is not None else None
    if d is None:
        return None
    return max(d, q) if q else d


def assign_events(ev, dates, date_col="rcept_dt", no_col=None, rule="on_or_next", tickers=None, ticker_col="ticker", max_days=None):
    """사건 표 → (위치 칸 'i' 가 붙은 표[배정된 행만 · 원래 순서와 색인 유지], 개수 dict).
    no_col 을 주면 receipt_day(늦은 쪽)로 배정한다. tickers 를 주면 시세표에 없는 종목을 뺀다. 개수의 합 = 입력 행 수(빠진 행이 보인다)."""
    e = ev.copy()
    days = [receipt_day(a, b) for a, b in zip(e[date_col], e[no_col])] if no_col else list(e[date_col])
    pos, why = assign_days(dates, days, rule, max_days)
    n = {r: int((why == r).sum()) for r in REASONS}
    e["i"] = pos; e["why"] = why
    e = e[pos >= 0]; n["시세표에 없는 종목"] = 0
    if tickers is not None:
        have = e[ticker_col].astype(str).isin(set(map(str, tickers)))
        for r in (OK, MOVED):
            n[r] = int((have & (e.why == r)).sum())
        n["시세표에 없는 종목"] = int((~have).sum()); e = e[have]
    if sum(n.values()) != len(ev):
        raise AssertionError(f"사건 개수가 안 맞는다: {n} ≠ {len(ev)}")
    return e, n


def is_original(report_nm):
    """원공시인가 — 제목이 '[기재정정]'·'[첨부정정]' 처럼 대괄호로 시작하면 정정(K41 의 규칙)."""
    return not str(report_nm or "").strip().startswith("[")


def spaced(pos, gap):
    """한 종목의 사건 위치(오름차순 아니어도 됨) → 남길 자리의 참/거짓. 앞에 **남긴** 사건의 진입(pos+1) 뒤 gap 거래일 안의 사건은 뺀다
    (축 ①·② 가 쓴 규칙: i > last + 1 + gap 이어야 새 사건)."""
    pos = np.asarray(pos, dtype=int); keep = np.zeros(len(pos), bool); last = None
    if (pos < 0).any():
        raise ValueError("배정 안 된 사건(−1)이 섞여 있다 — 먼저 뺀다")
    for k in np.argsort(pos, kind="stable"):
        if last is None or pos[k] > last + 1 + gap:
            keep[k] = True; last = pos[k]
    return keep


def recent_flag(ev, n_days, tickers, window, pos_col="i", ticker_col="ticker"):
    """날 × 종목 참/거짓 — 직전 window 거래일(그날 포함) 안에 사건이 있었나. window=1 이면 사건 당일만."""
    if window < 1:
        raise ValueError("window 는 1 이상")
    col = {str(t): k for k, t in enumerate(tickers)}; M = np.zeros((n_days, len(col)), dtype=bool)
    for t, i in zip(ev[ticker_col].astype(str), ev[pos_col]):
        c = col.get(t); i = int(i)
        if c is None:
            continue
        if not 0 <= i < n_days:
            raise ValueError(f"사건 위치가 달력 밖이다: {i}")
        M[i:min(n_days, i + window), c] = True
    return M
