# -*- coding: utf-8 -*-
"""가치 표 어댑터 — KRX 마지막 값 이월 + 분할·병합 보정 + 새 사업보고서 비율 갱신 (순수 · 네트워크·DB 없음)

상태(anchor) 한 줄 = 종목의 기준일 값: ticker, market, ref_date, bps, eps, dps, ref_close, shares
  ref_close 는 **기준일에 받은 그대로의** KIS 종가다. 나중에 같은 날짜 종가를 다시 받아 달라졌으면 그 사이에 주식 수가 바뀐 것이다
  (KIS·네이버는 분할·병합이 있으면 지난 종가를 거슬러 고친다 → 저장된 지난 종가만 보면 흔적이 남지 않으므로 그때 값을 따로 둬야 한다)."""
import os
from pathlib import Path

import numpy as np
import pandas as pd

from .conventions import KRX_COLS, div_yield, pbr, per, per_share

MIN_EVENT = 0.08      # 이보다 작은 종가 수정은 주식 수 사건으로 보지 않는다(배당락·확정 전 종가 차이)
SNAP_TOL = 0.015      # 깨끗한 배수로 맞추는 폭 — 싼 주식은 1원 반올림만으로 0.5% 가 어긋난다
SHARES_TOL = 0.03     # 상장주식수 변화와 배수가 같다고 볼 폭


def snap_factor(k):
    """종가로 잰 배수 → 가까운 깨끗한 배수(n · 1/n · n/2). 가까운 것이 없으면 그대로."""
    k = np.asarray(k, dtype=float)
    cand = np.array(sorted({float(n) for n in range(1, 101)} | {1.0 / n for n in range(1, 101)} | {n / 2 for n in range(3, 40, 2)} | {2.0 / n for n in range(3, 40, 2)}))
    with np.errstate(invalid="ignore", divide="ignore"):
        near = cand[np.abs(k[..., None] / cand - 1).argmin(axis=-1)]
        return np.where(np.abs(k / near - 1) <= SNAP_TOL, near, k)


def event_factor(saved_close, refetched_close, suspended, shares_ref=np.nan, shares_now=np.nan):
    """주당 값에 곱할 배수(5주를 1주로 병합 = 5.0). 사건이 없거나 확인이 안 되면 1.0.
    suspended: 기준일 뒤 거래정지가 있었나 — 분할·병합은 정지를 끼고, 무상증자는 끼지 않는다.
    정지가 없으면 상장주식수가 같은 배수로 바뀐 것까지 확인될 때만 적용한다. 반환 (배수, 이유)."""
    a, b = np.asarray(saved_close, dtype=float), np.asarray(refetched_close, dtype=float)
    a, b, sus, s0, s1 = np.broadcast_arrays(a, b, np.asarray(suspended, dtype=bool), np.asarray(shares_ref, dtype=float), np.asarray(shares_now, dtype=float))
    with np.errstate(invalid="ignore", divide="ignore"):
        k = np.where((a > 0) & (b > 0), b / a, np.nan)
        big = np.abs(np.log(k)) > np.log1p(MIN_EVENT)
        confirmed = np.abs(k * (s1 / s0) - 1) <= SHARES_TOL
    use = big & (sus | confirmed)
    why = np.select([np.isnan(k), ~big, use & sus, use], ["종가 없음", "", "분할·병합", "주식수 확인"], default="확인 안 됨")
    return np.where(use, snap_factor(k), 1.0), why


def build_anchor(krx, close, shares=None):
    """KRX 가치 표 하루치 + 같은 날 KIS 종가 → anchor. krx: ticker, market, date, bps, eps, div · close/shares: {ticker: 값}"""
    a = krx[["ticker", "market", "date", "bps", "eps", "div"]].rename(columns={"date": "ref_date"}).copy()
    a["ref_close"] = a.ticker.map(close).astype(float)
    a["dps"] = a.pop("div") / 100 * a.ref_close
    a["shares"] = a.ticker.map(shares).astype(float) if shares is not None else np.nan
    return a.reset_index(drop=True)


def carry(anchor, factor=None):
    """주당 값을 이어 쓴다. factor: {ticker: 배수}(없으면 1)."""
    a = anchor.copy()
    k = a.ticker.map(factor).fillna(1.0).astype(float) if factor is not None else 1.0
    for c in ("bps", "eps"):
        a[c] = per_share(a[c] * k)
    a["dps"] = a.dps * k
    a["src"] = np.where(np.broadcast_to(np.asarray(k) != 1.0, len(a)), "이월+배수", "이월")
    return a


def dart_per_share(dart, shares):
    """DART 사업보고서만으로 BPS·EPS(콜드 계산). dart: ticker, equity, net_income · shares: {보통주 코드: 보통주+우선주 상장주식수}.
    분모에서 자기주식을 빼지 못한다(저장된 자료에 없다) → KRX 보다 작게 나오는 쪽으로 치우친다."""
    d = dart[["ticker", "equity", "net_income"]].copy()
    n = d.ticker.map(shares).astype(float)
    n = n.where(n > 0)
    d["bps"], d["eps"] = per_share(d.equity / n), per_share(d.net_income / n)
    return d[["ticker", "bps", "eps"]]


def dart_refresh(anchor, old, new, share_ratio=None):
    """새 사업보고서가 나온 종목만 비율로 갱신한다(미검증 — SPEC §7).
    유효 주식수 = 옛 지배주주 자본 ÷ KRX BPS → KRX 의 분모 정의(자기주식·우선주)를 몰라도 그대로 이어진다.
    옛 자본이나 BPS 가 0 이하인 종목은 유효 주식수를 못 구하므로 건드리지 않고 src 에 남긴다. share_ratio: {ticker: 새 주식수 ÷ 옛 주식수}."""
    a = anchor.copy()
    if "src" not in a:
        a["src"] = "이월"
    o, n = old.set_index("ticker"), new.set_index("ticker")
    eq0 = a.ticker.map(o.equity)
    eq1, ni1 = a.ticker.map(n.equity), a.ticker.map(n.net_income)
    eff = (eq0 / a.bps.where(a.bps > 0)).where(eq0 > 0)
    if share_ratio is not None:
        eff = eff * a.ticker.map(share_ratio).fillna(1.0)
    has = a.ticker.isin(n.index)
    ok = has & eff.notna() & eq1.notna() & ni1.notna()
    a.loc[ok, "bps"] = per_share((eq1 / eff)[ok])
    a.loc[ok, "eps"] = per_share((ni1 / eff)[ok])
    a.loc[ok, "src"] = "새 보고서"
    a.loc[has & ~ok, "src"] = "새 보고서 못 씀"
    return a


def build_valuation(universe, state, close, close_backup=None, extra=None):
    """그날 가치 표. universe: ticker, market(그날 상장 종목) · state: carry()/dart_refresh() 결과 · close: {ticker: KIS 공식 종가}
    close_backup: KIS 종가가 없을 때 쓸 종가 · extra: KRX 값이 없던 종목을 채울 표(ticker, bps, eps, src) — 안 주면 KRX 처럼 0.
    반환 칸: KRX_COLS + market, src(주당 값 출처), close_src. 배당을 모르는 종목의 DIV 는 0(KRX 의 무배당과 같은 칸 — src 로 가른다)."""
    u = universe[["ticker", "market"]].drop_duplicates("ticker").reset_index(drop=True)
    d = u.merge(state[["ticker", "bps", "eps", "dps", "src"]], on="ticker", how="left")
    unknown = d.src.isna()
    if extra is not None:
        e = extra.drop_duplicates("ticker").set_index("ticker")
        fill = unknown & d.ticker.isin(e.index)
        for c in ("bps", "eps"):
            d.loc[fill, c] = per_share(d.ticker.map(e[c])[fill])
        d.loc[fill, "src"] = d.ticker.map(e.src)[fill]
    none = d.src.isna()
    d.loc[none, ["bps", "eps"]] = 0.0
    d.loc[none, "src"] = "없음(0)"
    d["dps"] = d.dps.where(d.dps.notna() | ~unknown, 0.0)
    px = d.ticker.map(close).astype(float)
    d["close_src"] = np.where(px > 0, "KIS", "없음")
    if close_backup is not None:
        b = d.ticker.map(close_backup).astype(float)
        use = ~(px > 0) & (b > 0)
        px = px.where(~use, b)
        d.loc[use, "close_src"] = "시세표"
    d["PBR"], d["PER"], d["DIV"] = pbr(px, d.bps), per(px, d.eps), div_yield(px, d.dps)
    d["BPS"], d["EPS"] = d.bps, d.eps
    return d[KRX_COLS + ["market", "src", "close_src"]]


def write_valuation_csv(table, run_id, out_dir):
    """fetch_valuation.py 와 같은 이름·칸·인코딩의 두 파일. 시장 하나라도 비면 아무것도 쓰지 않는다. 반환: 쓴 경로 목록."""
    parts = {m: table.loc[table.market.str.lower() == m, KRX_COLS] for m in ("kospi", "kosdaq")}
    short = [m for m, p in parts.items() if not (pd.to_numeric(p.PBR, errors="coerce") > 0).sum() >= max(5, int(len(p) * 0.1))]
    if short:
        raise ValueError(f"유효한 PBR 이 너무 적어 쓰지 않음: {short}")
    out = []
    for m, p in parts.items():
        f = Path(out_dir) / f"valuation_{m}_{run_id}.csv"
        p = p.assign(BPS=p.BPS.astype("Int64"), EPS=p.EPS.astype("Int64"))
        tmp = f.with_name(f.name + ".tmp")
        p.to_csv(tmp, index=False, encoding="utf-8-sig")
        os.replace(tmp, f)
        out.append(f)
    return out
