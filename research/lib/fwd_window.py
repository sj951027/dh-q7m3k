# -*- coding: utf-8 -*-
"""fwd_window.py — 앞으로 h 거래일 수익과 거래정지·상한가·점프 처리 (2026-12-26 · DECISIONS_PENDING §14)

판정·연구가 써 온 두 가지 수익을 이름으로 가른다(섞어 쓰면 표본이 달라진다):
  jump_ret   순위 상관 판정용 — 사는 날(t+lag) 종가 → 파는 날(t+lag+h) 종가. 두 날 종가가 다 있어야 하고, 창 안 하루 등락 절댓값이 cap 을 넘으면 뺀다.
             (`leaderboard.model_ic` · `large_verdict.pooled_ic` · 판정 도구의 fwd_ret 과 같은 식)
  hold_ret   바구니 돈 비교용 — 파는 날 종가가 없으면 **마지막 유효 종가**로 판다. 점프컷 없음. (`verdict_v32a_20261116.ret_matrix` 와 같은 식)
거래정지: jump_ret 은 정지 종목을 따로 빼지 않는다 — 정지 중에는 멈춘 종가가 행에 있어 수익이 0 쯤으로 들어간다(판정 규약 그대로).
  그래서 `cell_kinds` 가 그 칸을 **세어** 준다(ls_t1 은 D111 ① — 건수만 각주, 값은 안 바꾼다).
상한가: `locked_up` 은 '거래는 됐지만 살 수 없었다고 보는 날'(고가=저가이고 전날보다 29% 이상). 판정에는 안 쓰고 연구에서만 쓴다.
  ⚠ 2026-09-14 부터 운영 DB 종가가 공식 종가가 아니라 이 식으로 상한가를 다 못 잡는다(`pitfalls/data.md`).
"""
import numpy as np
import pandas as pd

LOCK_RET = 0.29                   # 상한가 굳음의 하루 상승 — 축 ② 연구(base_breakout_20261226)와 같다
USED, NO_TABLE, NO_ENTRY, NO_EXIT, OVER_CAP, NO_CHG = "표본", "시세표에 없음", "사는 날 종가 없음", "파는 날 종가 없음", "상한 초과", "등락 못 잼"
KINDS = (USED, OVER_CAP, NO_CHG, NO_ENTRY, NO_EXIT, NO_TABLE)


def abs_change(close):
    """하루 등락의 절댓값 표(빈 날을 메우지 않는다)."""
    return close.pct_change(fill_method=None).abs()


def span(t, h, lag, n):
    """(사는 날, 파는 날) 위치. 창이 달력 안에서 안 닫혔으면 None."""
    e, x = t + lag, t + lag + h
    if t < 0:
        raise ValueError(f"앵커 위치가 음수다: {t}")
    return (e, x) if x < n else None


def jump_ret(close, chg, t, h, lag, cap):
    """앵커 t 의 h 거래일 수익(종목 → 값, 표본 밖은 NaN). 창이 안 닫혔으면 None. chg = abs_change(close)."""
    w = span(t, h, lag, len(close.index))
    if w is None:
        return None
    e, x = w
    f = close.iloc[x] / close.iloc[e] - 1
    return f.where(chg.iloc[e + 1:x + 1].max() <= cap)


def cell_kinds(close, chg, t, h, lag, cap, tickers):
    """그 앵커의 종목마다 표본에 드는지와 빠진 까닭(KINDS 가운데 하나) — jump_ret 이 NaN 인 까닭과 1:1. 수익 값은 돌려주지 않는다."""
    e, x = span(t, h, lag, len(close.index))
    tk = [str(z) for z in tickers]; have = [z for z in tk if z in close.columns]
    pe, px, j = close.iloc[e].reindex(have), close.iloc[x].reindex(have), chg.iloc[e + 1:x + 1][have].max()
    k = np.select([pe.isna(), px.isna(), j.isna(), j > cap], [NO_ENTRY, NO_EXIT, NO_CHG, OVER_CAP], USED) if have else []
    m = dict(zip(have, k))
    return pd.Series([m.get(z, NO_TABLE) for z in tk], index=tk, dtype=object)


def halt_counts(kinds, halt, t, h, lag, col):
    """거래정지 칸의 수(D111 ①). '표본' 앞의 셋은 값이 나온 칸만, '점수칸_사는날정지' 는 빠진 칸까지 합친 것이다 —
    사는 날 정지였다가 파는 날 전에 시세가 끊긴 칸은 '파는날종가없음' 에도 들어 있어, 둘을 더하면 겹친다('겹침' = 그 수).
    halt = 날짜 × 종목 참/거짓(ops_panel.halted). col = {종목: 열}."""
    e, x = t + lag, t + lag + h; at = lambda m: [col[k] for k in kinds.index[m.values]]; idx = at(kinds == USED); noex = at(kinds == NO_EXIT)
    n = lambda a: int(a.sum())
    return dict(표본=len(idx), 사는날정지=n(halt[e, idx]), 파는날정지=n(halt[x, idx]), 창안정지=n(halt[e:x + 1][:, idx].any(0)) if idx else 0,
                파는날종가없음=len(noex), 사는날종가없음=int((kinds == NO_ENTRY).sum()),
                점수칸_사는날정지=n(halt[e, at((kinds != NO_TABLE) & (kinds != NO_ENTRY))]), 겹침=n(halt[e, noex]))


def hold_ret(close, ts, h, lag=1):
    """앵커 위치들 → (앵커 × 종목 수익 **%** , 창이 닫혔나). 사는 날 양의 종가가 없으면 NaN(못 삼 — 현금), 파는 날은 마지막 유효 종가."""
    c = close.to_numpy(float); f = close.ffill().to_numpy(float); n = len(c)
    R = np.full((len(ts), c.shape[1]), np.nan); done = np.zeros(len(ts), bool)
    for i, t in enumerate(ts):
        w = span(t, h, lag, n)
        if w is None:
            continue
        e, x = w; done[i] = True
        with np.errstate(invalid="ignore"):
            ok = np.isfinite(c[e]) & (c[e] > 0) & np.isfinite(f[x])
        R[i, ok] = (f[x, ok] / c[e, ok] - 1) * 100
    return R, done


def locked_up(close, high, low, volume, min_ret=LOCK_RET):
    """상한가에 굳어 못 사는 날의 참/거짓: 거래량 > 0 · 고가 = 저가 · 직전 유효 종가보다 min_ret 이상 올라 있음."""
    c = close.to_numpy(float); prev = close.ffill().shift(1).to_numpy(float)
    with np.errstate(all="ignore"):
        return (np.nan_to_num(np.asarray(volume, float)) > 0) & (np.asarray(high, float) == np.asarray(low, float)) & (c / prev - 1 >= min_ret)
