# -*- coding: utf-8 -*-
"""ops_panel.py — 운영 시세 DB(ohlcv.db) 가격판 + 유니버스 거르기 (2026-12-26 · DECISIONS_PENDING §14). 읽기 전용.

10년 DB 의 틀은 `tenyr.py` 그대로 쓴다. 여기는 운영 DB(`daily_ohlcv` · 보충표 `daily_ohlcv_extra`) 쪽이다.

보충표(extra) — 트랙마다 정해져 있다. **기본값이 없다**(빠뜨리면 오류). 잘못 켜면 표본이 바뀐다:
  'off'    본표만                                       — v3·lowvol·wu 판정(`leaderboard.load_ohlcv` 와 같다)
  'fill'   본표 우선 · 본표에 없는 종목만 · 날짜는 본표 날짜 — 대형 ls_t1(`large_verdict.load_close_with_extra` 와 같다)
  'union'  두 표를 이어 붙임                              — 공시 연구(K41 `event_after_20261110.py` 와 같다)
  셋의 차이는 겹치는 종목과 본표에 없는 날짜에서만 난다(2026-12-26 실측: 겹치는 종목 0).

종가의 뜻: 2026-09-14 부터 `daily_ohlcv.close` 는 거래소 공식 종가가 아니다(`pitfalls/data.md`). 공식 종가는 판정 공통 틀이 따로 얹는다.
유니버스 거르기는 **신호일까지 아는 것**(`signal_ok`)과 **다음 날 살 수 있었나**(`entry_ok`)를 가른다 — 합친 것이 옛 스크립트의 조건이다.
  앞날을 맞히는 연구에는 signal_ok 만 쓴다(`pitfalls/method.md` 12/26 K56 — 합친 조건은 다음 날 거래량을 본다).
"""
import os
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from . import tenyr
from .event_day import ymd

REPO = Path(__file__).resolve().parents[2]
DB = os.environ.get("OHLCV_DB", str(REPO / ".." / "dh-q7m3k-data" / "ohlcv.db"))     # leaderboard.OHLCV_DB 와 같은 규칙
EXTRA = ("off", "fill", "union")
FIELDS = ("close", "open", "high", "low", "volume", "shares", "is_suspended")
MIN_PRICE = 1000.0                # 동전주 기준 — tenyr·K41 과 같다


def connect(db=None):
    """읽기 전용으로만 연다."""
    con = sqlite3.connect(f"file:{Path(db or DB).as_posix()}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
    return con


class OpsPanel:
    """날짜 × 종목 표들. P["close"] 처럼 꺼낸다(DataFrame) · dates · N · didx{날짜: 위치} · tick · col{종목: 열} · market(종목 → 시장) ·
    base_cols(본표에서 온 종목) · after_asof(asof 뒤로 더 있는 거래일 수)."""

    def __init__(self, frames, market, base_cols, extra, asof=None, after_asof=0):
        self.f = frames; c = frames["close"]
        self.dates = [str(d) for d in c.index]; self.N = len(self.dates); self.didx = {d: i for i, d in enumerate(self.dates)}
        self.tick = [str(t) for t in c.columns]; self.col = {t: j for j, t in enumerate(self.tick)}
        self.market, self.base_cols, self.extra, self.asof, self.after_asof = market, set(base_cols), extra, asof, after_asof

    def __getitem__(self, k):
        if k not in self.f:
            raise KeyError(f"읽지 않은 칸이다: {k} — load_ops(fields=…) 에 넣는다(읽은 것: {list(self.f)})")
        return self.f[k]


def _pivot_last(px, c):
    """날짜 × 종목 표(겹치면 뒤 행) — `pivot_table(aggfunc="last")` 와 같은 값·같은 모양(값이 하나도 없는 날·종목은 빠진다)을 더 빨리."""
    d = px[["date", "ticker", c]].dropna(subset=[c]); di, days = pd.factorize(d["date"], sort=True); ti, tick = pd.factorize(d["ticker"], sort=True)
    a = np.full((len(days), len(tick)), np.nan); a[di, ti] = d[c].to_numpy(float)
    return pd.DataFrame(a, index=pd.Index(days, name="date"), columns=pd.Index(tick, name="ticker"))


def combine(main, extra_rows, mode, fields):
    """본표·보충표의 긴 표(ticker, date, …) → ({칸: 날짜×종목 표}, 본표 종목). 순수 함수(시험이 꾸민 자료로 부른다)."""
    if mode not in EXTRA:
        raise ValueError(f"extra 는 {EXTRA} 가운데 하나: {mode!r}")
    base = sorted(set(main.ticker))
    piv = _pivot_last
    if mode == "union" and len(extra_rows):
        px = pd.concat([main, extra_rows], ignore_index=True); out = {c: piv(px, c) for c in fields}
    else:
        out = {c: piv(main, c) for c in fields}
        if mode == "fill" and len(extra_rows):
            ex = extra_rows[~extra_rows.ticker.isin(set(base))]
            if len(ex):
                out = {c: out[c].join(piv(ex, c).reindex(out[c].index), how="left") for c in fields}
    ref = out["close"]
    return {c: (v if c == "close" else v.reindex(index=ref.index, columns=ref.columns)) for c, v in out.items()}, base


def load_ops(extra, fields=("close",), asof=None, db=None):
    """운영 시세판. extra 는 꼭 준다. asof(YYYYMMDD) 뒤의 날은 읽은 뒤 버린다(개수만 after_asof 에)."""
    if extra not in EXTRA:
        raise ValueError(f"extra 는 {EXTRA} 가운데 하나: {extra!r}")
    if asof is not None:                                          # '2026-12-23' 을 글자로 견주면 2025년 끝에서 말없이 잘린다
        day = ymd(asof)
        if day is None:
            raise ValueError(f"asof 가 날짜가 아니다: {asof!r}")
        asof = day
    fields = tuple(dict.fromkeys(("close",) + tuple(fields)))
    bad = [c for c in fields if c not in FIELDS]
    if bad:
        raise ValueError(f"모르는 칸: {bad}")
    con = connect(db); q = f"SELECT ticker, date, market, {', '.join(fields)} FROM "
    main = pd.read_sql(q + "daily_ohlcv", con); ex = main.iloc[0:0]
    if extra != "off":
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_ohlcv_extra'").fetchone():
            con.close(); raise RuntimeError("보충표(daily_ohlcv_extra)가 없다 — 조용히 본표만 쓰지 않고 멈춘다")
        ex = pd.read_sql(q + "daily_ohlcv_extra", con)
        if not len(ex):
            con.close(); raise RuntimeError("보충표가 비었다 — 조용히 본표만 쓰지 않고 멈춘다")
    con.close()
    for d in (main, ex):
        d["ticker"] = d["ticker"].astype(str); d["date"] = d["date"].astype(str)
    mk = main.groupby("ticker")["market"].last()
    if len(ex):
        em = ex.groupby("ticker")["market"].last(); mk = pd.concat([mk, em[~em.index.isin(mk.index)]])
    fr, base = combine(main, ex, extra, fields); after = 0
    if asof is not None:
        n0 = len(fr["close"]); fr = {c: v.loc[:str(asof)] for c, v in fr.items()}; after = n0 - len(fr["close"])
        if not len(fr["close"]):
            raise ValueError(f"asof {asof} 까지 시세가 없다")
    return OpsPanel(fr, mk.reindex(fr["close"].columns), base, extra, asof, after)


# ── 종목 거르기 ──────────────────────────────────────────────────────────
def clean_names(tickers, markets, names):
    """정리 유니버스(보통주 · 금융·스팩·리츠 제외)의 참/거짓 — 규칙은 `tenyr._is_universe` 하나(복사하지 않는다).
    ⚠ 이름·시장은 지금 것이다 — 과거 시점의 분류가 아니다."""
    return np.array([bool(tenyr._is_universe(str(t), m, n or "")) for t, m, n in zip(tickers, markets, names)])


def halted(volume, suspended=None):
    """거래정지·거래 없음(거래량 0 또는 빈 값, 또는 정지 표시)의 참/거짓. 시세 행 자체가 없는 날도 참이다 — 구별이 필요하면 종가의 빈 칸을 따로 본다."""
    v = np.nan_to_num(np.asarray(volume, float)); h = v <= 0
    return h if suspended is None else h | (np.nan_to_num(np.asarray(suspended, float)) > 0)


def signal_ok(close, volume, suspended=None, min_price=MIN_PRICE):
    """신호일 **종가까지 아는 것만으로** 고른 종목: 종가 ≥ min_price · 거래량 > 0 · 정지 아님."""
    c = np.asarray(close, float)
    with np.errstate(invalid="ignore"):
        return (c >= min_price) & ~halted(volume, suspended)


def entry_ok(close, volume, lag=1):
    """lag 거래일 뒤에 살 수 있었나: 그날 양의 종가가 있고 거래량 > 0. 신호일에는 모르는 정보다. 달력 끝을 넘으면 거짓.
    그날의 정지 표시는 보지 않는다(K41 과 같게 — 운영 DB 에서 정지 표시와 거래량 0 은 같은 행이다, 12/26 실측)."""
    c, v = np.asarray(close, float), np.nan_to_num(np.asarray(volume, float)); out = np.zeros(c.shape, bool)
    with np.errstate(invalid="ignore"):
        out[:len(c) - lag] = (c[lag:] > 0) & (v[lag:] > 0)
    return out
