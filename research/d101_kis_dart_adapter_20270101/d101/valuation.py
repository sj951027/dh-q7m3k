# -*- coding: utf-8 -*-
"""가치 표 어댑터 — KRX 마지막 값 이월 + 분할·병합 보정 + 새 사업보고서 비율 갱신 (순수 · 네트워크·DB 없음)

상태(anchor) 한 줄 = 종목의 지금 주당 값과 견줄 종가: ticker, market, bps, eps, dps, ref_date, ref_close
  ref_close 는 **기준일 종가가 확정된 뒤 처음 받은** KIS 종가다(다음 거래일 배치에서 다시 받은 값). 나중에 같은 날짜 종가를 다시 받아 달라졌으면 그 사이에 주식 수가 바뀐 것이다
  (KIS·네이버는 분할·병합이 있으면 지난 종가를 거슬러 고친다 → 저장된 지난 종가만 보면 흔적이 남지 않으므로 그때 값을 따로 둬야 한다)."""
import os
from pathlib import Path

import numpy as np
import pandas as pd

from .conventions import KRX_COLS, div_yield, pbr, per, per_share

MIN_EVENT = 0.08      # 이보다 작은 종가 수정은 주식 수 사건으로 보지 않는다(배당락·확정 전 종가 차이)
SNAP_TOL = 0.015      # 깨끗한 배수로 맞추는 폭 — 싼 주식은 1원 반올림만으로 0.5% 가 어긋난다


def snap_factor(k):
    """종가로 잰 배수 → 가까운 깨끗한 배수(n · 1/n · n/2). 가까운 것이 없으면 그대로."""
    k = np.asarray(k, dtype=float)
    cand = np.array(sorted({float(n) for n in range(1, 101)} | {1.0 / n for n in range(1, 101)} | {n / 2 for n in range(3, 40, 2)} | {2.0 / n for n in range(3, 40, 2)}))
    with np.errstate(invalid="ignore", divide="ignore"):
        near = cand[np.abs(k[..., None] / cand - 1).argmin(axis=-1)]
        return np.where(np.abs(k / near - 1) <= SNAP_TOL, near, k)


def event_factor(saved_close, refetched_close):
    """주당 값에 곱할 배수(5주를 1주로 병합 = 5.0 · 1주를 2주로 무상증자 = 0.5). 사건이 없으면 1.0. 반환 (배수, 이유).
    KRX 는 분할·병합뿐 아니라 무상증자 등도 대개 **가격을 조정한 바로 그날** BPS·EPS 를 같은 배수로 바꾼다(거래정지 여부와 무관 — REPORT §2).
    saved_close 는 반드시 **확정된 뒤의** 종가여야 한다: 당일 저녁에 받은 KIS 종가는 다음 날 다른 값으로 바뀔 수 있고 그 폭이 8% 를 넘는 날도 있다.
    못 가리는 것: 가격은 조정됐는데 KRX 가 BPS 를 그대로 둔 경우(인적분할·증자로 보이는 예가 있다 — REPORT §4)."""
    a, b = np.broadcast_arrays(np.asarray(saved_close, dtype=float), np.asarray(refetched_close, dtype=float))
    with np.errstate(invalid="ignore", divide="ignore"):
        k = np.where((a > 0) & (b > 0), b / a, np.nan)
        use = np.abs(np.log(k)) > np.log1p(MIN_EVENT)
    return np.where(use, snap_factor(k), 1.0), np.select([np.isnan(k), use], ["종가 없음", "주식 수 사건"], default="")


def build_anchor(krx, close, settled=None, settled_date=None):
    """KRX 가치 표 하루치 → anchor. krx: ticker, market, date, bps, eps, div · close: {ticker: 그날 종가}(배당수익률을 주당배당으로 되돌릴 때 쓴다)
    close 에 KIS 종가가 없는 종목은 시세 표 종가라도 채워서 준다 — 비면 그 종목의 배당수익률을 막힌 내내 못 낸다.
    settled/settled_date: 배수를 잴 때 견줄 **확정된** 종가와 그 날짜(보통 전 거래일). 안 주면 close 를 쓴다."""
    a = krx[["ticker", "market", "date", "bps", "eps", "div"]].copy()
    dv = a.pop("div")
    a["dps"] = (dv / 100 * a.ticker.map(close).astype(float)).where(dv > 0, 0.0)          # 배당 0 은 종가를 몰라도 0
    a["ref_close"] = a.ticker.map(settled if settled is not None else close).astype(float)
    a["ref_date"] = settled_date if settled is not None else a.date
    return a.drop(columns="date").reset_index(drop=True)


def carry(anchor, factor=None):
    """주당 값을 이어 쓴다. factor: {ticker: 배수}(없으면 1)."""
    a = anchor.copy()
    k = a.ticker.map(factor or {}).fillna(1.0).astype(float)
    for c in ("bps", "eps"):
        a[c] = per_share(a[c] * k)
    a["dps"] = a.dps * k
    a["src"] = np.where(k != 1.0, "이월+배수", a["src"] if "src" in a else "이월")
    return a


def roll(anchor, refetched, new_settled, new_date):
    """하루 굴리기 — KRX 가 막힌 동안 배치마다 한 번. 기준일(ref_date) 종가를 오늘 다시 받은 값(refetched)과 견줘 배수를 적용하고,
    기준을 새로 확정된 날(new_date · 보통 전 거래일)의 종가로 옮긴다. KIS 는 지난 30거래일쯤만 다시 주므로 한 기준일에 오래 머물면 안 된다.
    다시 받은 값이 없는 종목은 기준을 옮기지 않고 남긴다(다음 배치에서 다시 견준다)."""
    a = anchor.copy()
    k, _ = event_factor(a.ref_close, a.ticker.map(refetched).astype(float))
    a = carry(a, dict(zip(a.ticker, k)))
    seen, new = a.ticker.map(refetched).notna() | a.ref_close.isna(), a.ticker.map(new_settled).astype(float)
    move = seen & (new > 0)
    a.loc[move, "ref_close"] = new[move]
    a.loc[move, "ref_date"] = new_date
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
