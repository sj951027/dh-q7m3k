# -*- coding: utf-8 -*-
"""KRX 표기 규약 — 소수 둘째 자리 · 적자와 자본잠식은 0 · 미산출도 0 (전부 순수 함수)"""
import numpy as np

KRX_COLS = ["ticker", "PBR", "PER", "DIV", "BPS", "EPS"]      # fetch_valuation.py 가 쓰는 칸 이름·순서


def krx_round(x, nd=2):
    """반올림(0.5 는 올림). numpy 의 짝수 반올림과 다르다. NaN 은 NaN."""
    m = 10.0 ** nd
    return np.floor(np.asarray(x, dtype=float) * m + 0.5 + 1e-7) / m


def per_share(x):
    """주당 값(BPS·EPS) → 정수 원. 0 이하(적자·자본잠식)는 KRX 처럼 0. 값이 없으면 NaN 그대로(0 과 구별한다)."""
    x = np.asarray(x, dtype=float)
    return np.where(np.isnan(x), np.nan, np.maximum(krx_round(x, 0), 0.0))


def _ratio(close, base):
    close, base = np.broadcast_arrays(np.asarray(close, dtype=float), np.asarray(base, dtype=float))
    out = np.zeros(base.shape)
    ok = base > 0
    out[ok] = krx_round(close[ok] / base[ok])
    out[np.isnan(base) | (ok & ~(close > 0))] = np.nan          # 주당 값을 모르거나 종가가 없으면 0 이 아니라 '모름'
    return out


def pbr(close, bps):
    """종가 ÷ BPS. BPS 0 → 0(KRX 규약) · BPS 나 종가를 모르면 NaN."""
    return _ratio(close, bps)


def per(close, eps):
    """종가 ÷ EPS. 적자(EPS 0) → 0 · EPS 나 종가를 모르면 NaN."""
    return _ratio(close, eps)


def div_yield(close, dps):
    """주당배당 ÷ 종가 × 100."""
    close, dps = np.broadcast_arrays(np.asarray(close, dtype=float), np.asarray(dps, dtype=float))
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(np.isnan(dps) | ~(close > 0), np.nan, krx_round(dps / close * 100))
