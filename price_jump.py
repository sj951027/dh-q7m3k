# -*- coding: utf-8 -*-
"""price_jump.py — 하루 등락 상한(32%)에 걸린 날 가운데 '공식 종가로는 가격제한폭 안인 날'을 되살리는 자 (이슈 #15 ②)

왜: 2026-09-14 부터 시세 DB 종가는 애프터마켓 값이라 정규장 상한가(+30%) 종목의 DB 하루 변화가 32% 를 넘을 수 있다
    (사는 쪽 날의 DB 종가가 공식 종가보다 낮았던 만큼 커진다). 판정식은 그 종목을 표본에서 뺀다 — 급등·급락한 종목만 골라 빠진다.
무엇: 지금 규칙(|DB 하루 변화| > 32% 이면 뺀다)은 그대로 두고, 아래를 **모두** 만족하는 날만 상한 위반으로 치지 않는다.
  ① 전날·그날 모두 공식 종가가 확정돼 있다(`daily_flows` 의 지난 날짜 행 — 받은 날 > 그 날짜)
  ② 공식 종가의 하루 변화가 ±30.5% 안이다(가격제한폭 30% + 호가 반올림 여유 0.5%p)
  ③ DB ÷ 공식 비율의 수준이 앞뒤로 이어진다(앞 5거래일 중앙값과 뒤 5거래일 중앙값의 차이 5% 안) — 병합·분할이면 이 수준이 바뀐다
  ④ 그 이틀의 비율이 제 수준에서 12% 안이다 — 애프터마켓에서 크게 튄 값이면 DB 수익 자체를 믿을 수 없어 되살리지 않는다
상한가·하한가만 고르는 규칙이 아니다 — 공식 변화가 30% 에 못 미쳐도 위를 만족하면 되살린다(9/14~12/23 되살린 27칸 가운데 4칸은 공식 변화 29% 미만).
새로 빼는 일은 없다. 하나라도 모르면(공식 종가 없음·당일 행·앞뒤 자료 부족) 지금처럼 뺀다.

쓰는 법(판정 도구): `close.pct_change(fill_method=None).abs()` 자리에
    chg = price_jump.daily_change(close)                                          # 기본 = 지금 규칙과 같은 값
    chg = price_jump.daily_change(close, price_jump.load_official(OHLCV_DB, close))   # 되살리기 켬
leaderboard.py 는 돈 잣대 구현 동결 파일(PREREGISTER_ops_adoption.md §1·§8)이라 고치지 않는다 — 새 판정 도구가 이 파일을 불러 쓴다.
남은 두 판정(ls_t1 h60 · lv_e 2차 창)은 지금 규칙 그대로(D90·D92). 어느 판정부터 켤지는 사전등록에 값 보기 전에 적는다.
"""
import sqlite3

import numpy as np
import pandas as pd

CAP = 0.32          # 지금 상한 — leaderboard.JUMP_CAP 과 같은 값(시험이 확인한다)
OFFICIAL_LIMIT = 0.305   # 가격제한폭 30% + 호가 반올림 여유. 실측(9/14~12/23) 되살린 날의 최대는 30.0%
LEVEL_TOL = 0.05    # universe_ohlcv.ADJ_TOL(수정주가 재조정으로 보는 문턱)과 같은 값 — 실측: 되살린 날 최대 3.5% · 진짜 단절 13칸은 32% 이상
SPIKE_TOL = 0.12    # D74 의 비율 문턱(두 종가가 크게 갈렸다고 보는 값)과 같은 값 — 실측: 되살린 날 최대 6.6%
SPAN, MIN_OBS = 5, 2     # 앞뒤로 보는 거래일 · 그 안에 있어야 할 확정 비율 수(D77 덧붙임 2 와 같은 5일·2일)


def load_official(ohlcv_db, close):
    """close(날짜×종목)와 같은 모양의 **확정된** 공식 종가. 받은 날이 그 날짜보다 뒤가 아닌 행(당일 행)·0 이하는 빈 칸."""
    con = sqlite3.connect(f"file:{ohlcv_db}?mode=ro", uri=True)
    try:
        f = pd.read_sql("SELECT date, ticker, close, fetched_at FROM daily_flows WHERE date BETWEEN ? AND ? AND close > 0",
                        con, params=[str(close.index[0]), str(close.index[-1])])
    finally:
        con.close()
    got = f["fetched_at"].astype(str).str.replace(r"\D", "", regex=True).str[:8]
    f = f[got > f["date"].astype(str)]
    return f.pivot(index="date", columns="ticker", values="close").reindex(index=close.index, columns=close.columns).astype(float)


def _level(q):
    q = q[np.isfinite(q)]
    return float(np.median(q)) if len(q) >= MIN_OBS else np.nan


def is_within_limit_day(db, off, i):
    """한 종목의 DB 종가·공식 종가(날짜 순 배열)에서 i 번째 날이 '공식 종가로는 가격제한폭 안이고 DB 와 이어지는 날'인가(위 ①~④). 모르면 False."""
    if i < 1 or not np.all(np.isfinite([db[i - 1], db[i], off[i - 1], off[i]])) or min(db[i - 1], db[i], off[i - 1], off[i]) <= 0:
        return False
    if abs(off[i] / off[i - 1] - 1) > OFFICIAL_LIMIT:
        return False
    with np.errstate(divide="ignore", invalid="ignore"):
        before = _level(db[max(0, i - SPAN):i] / off[max(0, i - SPAN):i]); after = _level(db[i:i + SPAN] / off[i:i + SPAN])
    if not (np.isfinite(before) and np.isfinite(after)) or abs(after / before - 1) > LEVEL_TOL:
        return False
    return abs(db[i - 1] / off[i - 1] / before - 1) <= SPIKE_TOL and abs(db[i] / off[i] / after - 1) <= SPIKE_TOL


def daily_change(close, official=None, cap=CAP):
    """날짜×종목 |하루 변화|. official 을 안 주면 지금 판정식과 같은 값 그대로.
    주면 cap 을 넘은 날 가운데 공식 종가로는 가격제한폭 안인 날만 **공식 종가의 |하루 변화|**(30.5% 이하)로 바꾼다 — 나머지 칸은 손대지 않는다."""
    chg = close.pct_change(fill_method=None).abs()
    if official is None:
        return chg
    off = official.reindex(index=close.index, columns=close.columns).to_numpy(float)
    db, out = close.to_numpy(float), chg.to_numpy(float).copy()
    for i, j in zip(*np.where(out > cap)):
        if is_within_limit_day(db[:, j], off[:, j], i):
            out[i, j] = min(out[i, j], abs(off[i, j] / off[i - 1, j] - 1))
    return pd.DataFrame(out, index=chg.index, columns=chg.columns)
