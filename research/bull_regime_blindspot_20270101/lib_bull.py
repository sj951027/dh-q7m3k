# -*- coding: utf-8 -*-
"""공통부 — 읽기 전용. 시세판 · 상승장 국면 · 칸 나누기 · Brinson 분해 · 분기 블록 구간. 정의는 DESIGN.md.
2026-09-11 뒤 시세는 SQL 에서 막는다. 중간 파일은 저장소 밖(BULL_CACHE, 기본 TEMP)에만 둔다. 자료 폴더는 BULL_DATA 로 바꿀 수 있다."""
import sys
sys.dont_write_bytecode = True
import json
import os
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent; REPO = HERE.parents[1]
DATA = Path(os.environ.get("BULL_DATA", str(REPO.parent / "dh-q7m3k-data")))
HIST = Path(os.environ.get("BULL_HIST", str(REPO / "history.db")))
CACHE = Path(os.environ.get("BULL_CACHE", str(Path(os.environ.get("TEMP", ".")) / "bull_cache")))
sys.path.insert(0, str(REPO / "research"))
from lib import tenyr  # noqa: E402

LAST = "20260911"; SHARES_TO = "20261021"; START = 252; STEP = 5; H = 40; PEN = 1000.0; JUMP = 0.35
UP, DOWN, REAL, HOT, R20N = 0.20, 0.20, 0.30, 0.05, 20
SEED, NB, NPERM = 7, 2000, 300
BAD = ("084440", "052670", "036220", "101970", "198940")       # K65 와 같은 다섯
MK = ("KOSPI", "KOSDAQ"); PH = ("초기", "중기", "과열", "그 밖"); LABELED = ("중기", "과열"); MINEP = 8; CORR = 0.95
AXES = ("시가총액", "변동성", "거래대금", "업종")
SIZE = ("상위 10", "11~100", "중형", "소형", "모름"); MID = {"KOSPI": 300, "KOSDAQ": 400}
Q5 = ("1(낮음)", "2", "3", "4", "5(높음)")
FIN, NOSEC, ETC = "금융(유니버스 밖)", "분류 없음", "기타 업종"
NOLABEL = ("모름", NOSEC)


def ro(p):
    con = sqlite3.connect(f"file:{Path(p).as_posix()}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON"); return con


# ── 상승장 ──────────────────────────────────────────────────────────
def bulls(v):
    """종가 배열 → [(저점, 확인, 고점, 끝 확인 또는 None, 상승률)] 칸 번호. 저점 대비 +20% 확인 · 고점 대비 −20% 끝."""
    out = []; on = False; lo = hi = conf = 0
    for i, x in enumerate(v):
        if not on:
            if x < v[lo]:
                lo = i
            if x >= v[lo] * (1 + UP):
                on, conf, hi = True, i, i
        else:
            if x > v[hi]:
                hi = i
            if x <= v[hi] * (1 - DOWN):
                out.append((lo, conf, hi, i, v[hi] / v[lo] - 1)); on = False; lo = i
    if on:
        out.append((lo, conf, hi, None, v[hi] / v[lo] - 1))
    return out


def phases(v, real=REAL, last_closed=True):
    """(국면 이름, 상승장 번호[-1=없음], 그때 알 수 있는 상태의 상승장 번호). last_closed: 아직 안 끝난 상승장은 뺀다(고점을 모른다)."""
    n = len(v); ph = np.full(n, "그 밖", object); ep = np.full(n, -1); rt = np.full(n, -1)
    r20 = np.full(n, np.nan); r20[R20N:] = v[R20N:] / v[:-R20N] - 1; B = []
    for lo, c, hi, e, g in bulls(v):
        if g < real or (last_closed and e is None):
            continue
        k = len(B); B.append((lo, c, hi, e, g)); ep[lo:hi + 1] = k; ph[lo:min(c, hi + 1)] = "초기"
        s = np.arange(c, hi + 1); ph[s] = np.where(r20[s] > HOT, "과열", "중기"); rt[c:(e if e is not None else n)] = k
    return ph, ep, rt, r20, B


# ── 시세판 ──────────────────────────────────────────────────────────
def load():
    con = ro(DATA / "ohlcv_10y.db"); meta = pd.read_sql("SELECT ticker,name,market,note FROM meta", con).set_index("ticker")
    nm = meta["name"].fillna("")
    shell = nm.str.upper().str.contains("스팩|SPAC|리츠|REIT|부동산투자")
    keep = meta.index[meta.index.str.endswith("0") & meta.market.isin(tenyr.MARKETS) & ~shell & ~meta.index.isin(BAD)]
    px = pd.read_sql("SELECT ticker,date,open,high,low,close,volume FROM prices WHERE date<=?", con, params=(LAST,))
    ix = pd.read_sql("SELECT series,date,close FROM index_daily WHERE date<=?", con, params=(LAST,)); con.close()
    px = px[px.ticker.isin(keep) & (px.close > 0)]; tr = px[px.volume > 0]; b = tr.low.le(0).groupby(tr.ticker).mean(); bad = list(b.index[b > .01]); px = px[~px.ticker.isin(bad)]
    assert px.date.max() <= LAST
    di, days = pd.factorize(px["date"], sort=True); ti, tk = pd.factorize(px["ticker"], sort=True); f = {}
    for c in ("open", "high", "low", "close", "volume"):
        a = np.full((len(days), len(tk)), np.nan); a[di, ti] = px[c].to_numpy(float); f[c] = pd.DataFrame(a, index=pd.Index(days), columns=pd.Index(tk))
    f["is_suspended"] = (f["volume"].fillna(0) <= 0).astype(float).where(f["close"].notna())
    m = meta.reindex(f["close"].columns); clean = np.array([tenyr._is_universe(t, a, n or "") for t, a, n in zip(m.index, m.market, m["name"])])
    info = dict(name=m["name"].fillna("").values.astype(str), market=np.where(m.market == "KOSPI", "KOSPI", "KOSDAQ"), dl=m.note.fillna("").str.contains("delisted").values, clean=clean, bad=bad)
    I = ix.pivot_table(index="date", columns="series", values="close").reindex(f["close"].index).ffill()
    return f, info, {k: I[k].values for k in MK}


def shares(tick):
    con = ro(DATA / "ohlcv.db"); o = {}
    for t in ("daily_ohlcv_extra", "daily_ohlcv"):
        o.update({a: s for a, _, s in con.execute(f"SELECT ticker,max(date),shares FROM {t} WHERE date<=? AND shares>0 GROUP BY ticker", (SHARES_TO,))})
    con.close(); return np.array([o.get(t, np.nan) for t in tick], float)


def tick_size(p, kospi, new):
    """호가 단위(2023-01-25 개편 앞뒤)."""
    e1, t1 = (1000, 5000, 10000, 50000, 100000, 500000), (1, 5, 10, 50, 100, 500, 1000)
    e2, t2 = (2000, 5000, 20000, 50000, 200000, 500000), (1, 5, 10, 50, 100, 500, 1000)
    o = np.where(new, np.array(t2)[np.searchsorted(e2, p, "right")], np.array(t1)[np.searchsorted(e1, p, "right")])
    return np.where(~new & ~kospi, np.minimum(o, 100), o)


def features(f, info):
    """행 t = t 종가까지의 정보만."""
    C = f["close"]; V = f["volume"].fillna(0); r = C / C.shift(1) - 1; n = len(C)
    kospi = np.broadcast_to(info["market"] == "KOSPI", C.shape); new = np.broadcast_to((np.array(C.index) >= "20230125")[:, None], C.shape)
    p = np.nan_to_num(C.values, nan=1.0); off = (np.mod(np.round(p, 4), tick_size(p, kospi, new)) != 0) & C.notna().values
    return dict(vol=r.rolling(60, min_periods=45).std().values, amt=(C * V).rolling(21, min_periods=15).mean().values, trade=(V.values > 0) & C.notna().values,
                adj=pd.DataFrame(off.astype(float)).rolling(21, min_periods=1).sum().values >= 3, n=n)


def forward(f, info, h=H):
    """t+1 종가 → t+1+h 종가. 폐지 종목은 마지막 가격 유지. 오류로 보이는 칸은 ok=False."""
    C = f["close"].copy(); dl = info["dl"]; C.loc[:, dl] = C.loc[:, dl].ffill(); c = C.values; n = len(c)
    g = np.full(c.shape, np.nan); g[:n - h - 1] = c[h + 1:] / c[1:n - h] - 1
    cf = C.ffill().values; d = np.zeros(c.shape); d[1:] = np.nan_to_num(cf[1:] / cf[:-1] - 1); bad = (d > JUMP) | ((d < -JUMP) & ~dl)
    cs = np.vstack([np.zeros((1, c.shape[1])), np.cumsum(bad, 0)]); hit = np.zeros(c.shape, bool); hit[:n - h - 1] = (cs[h + 2:n + 1] - cs[2:n - h + 1]) > 0       # t+2 ~ t+1+h 의 하루 등락
    return g, hit


# ── 칸 ──────────────────────────────────────────────────────────────
def qbin(x, u):
    """날마다 u 안에서 5분위(0~4), 밖은 −1."""
    p = pd.DataFrame(np.where(u, x, np.nan)).rank(axis=1, pct=True, method="first").values
    return np.where(np.isfinite(p), np.minimum(np.ceil(np.nan_to_num(p) * 5) - 1, 4), -1).astype(np.int16)


def clean_cap(cap, u, amtb):
    """어림 시총이 깨진 칸(병합 뒤 증자한 회사의 옛 시총이 수십 배로 부푼다)을 비운다: 날마다 시총 상위 100 인데 거래대금이 하위 세 분위면 '모름'. 빠진 자리에 올라온 것도 다시 본다."""
    c = np.where(u, cap, np.nan)
    for _ in range(50):
        k = pd.DataFrame(c).rank(axis=1, ascending=False, method="first").values; bad = (k <= 100) & (amtb <= 2)
        if not bad.any():
            break
        c[bad] = np.nan
    return c


def cap_ok_years(close, cap, index, dates):
    """해마다 어림 시총가중 U 의 하루 등락과 지수 하루 등락의 상관."""
    c = pd.DataFrame(close).ffill().values; r = np.zeros(c.shape); r[1:] = np.nan_to_num(c[1:] / c[:-1] - 1); w = np.zeros(c.shape); w[1:] = np.nan_to_num(cap[:-1]); r = np.clip(r, -.35, .35)
    t = w.sum(1); p = np.where(t > 0, (w * r).sum(1) / np.where(t > 0, t, 1), np.nan); x = np.full(len(p), np.nan); x[1:] = index[1:] / index[:-1] - 1; y = np.array([d[:4] for d in dates])
    return {k: float(pd.Series(p[y == k]).corr(pd.Series(x[y == k]))) for k in sorted(set(y))}


def size_bin(cap, u, market):
    k = pd.DataFrame(np.where(u, cap, np.nan)).rank(axis=1, ascending=False, method="first").values
    o = np.select([k <= 10, k <= 100, k <= MID[market], np.isfinite(k)], [0, 1, 2, 3], 4); return np.where(u, o, -1).astype(np.int16)


def sector_bin(sec, clean, u):
    """업종 칸은 종목마다 고정(현재 분류). 하루 중앙 10종목 미만은 기타."""
    s = np.where(~clean, FIN, np.where(pd.isna(sec), NOSEC, sec)).astype(object); cnt = {k: np.median(u[:, s == k].sum(1)) for k in set(s)}
    s = np.array([k if (k in (FIN, NOSEC) or cnt[k] >= 10) else ETC for k in s], object); names = sorted(set(s) - {ETC, FIN, NOSEC}, key=lambda k: -cnt.get(k, 0)) + [ETC, FIN, NOSEC]
    return np.where(u, np.array([names.index(k) for k in s])[None, :], -1).astype(np.int16), tuple(names)


# ── 분해 ────────────────────────────────────────────────────────────
def binmean(lab, x, w, k):
    """행마다 칸별 (비중 합, 가중 평균). lab −1 은 뺀다."""
    n, m = lab.shape; ok = (lab >= 0) & (w > 0); idx = (np.arange(n)[:, None] * k + lab)[ok]
    W = np.bincount(idx, w[ok], n * k).reshape(n, k); X = np.bincount(idx, (w * x)[ok], n * k).reshape(n, k)
    T = W.sum(1, keepdims=True); return W / np.where(T > 0, T, np.nan), np.where(W > 0, X / np.where(W > 0, W, 1), np.nan)


def brinson(lab, x, wu, wl, k):
    """날마다: U 비중 · 목록 비중 · 칸 초과 · 배분 몫 · 고르기 몫(교차 포함). 합 = 목록 − U."""
    a, ru = binmean(lab, x, wu, k); b, rl = binmean(lab, x, wl, k); tot = np.nansum(a * np.nan_to_num(ru), 1, keepdims=True)
    exc = ru - tot; return a, b, exc, (b - a) * np.nan_to_num(exc), b * np.nan_to_num(rl - ru)


def quarters(d):
    return np.array([x[:4] + "Q" + str((int(x[4:6]) - 1) // 3) for x in d])


def boot_means(X, q, seed=SEED, nb=NB):
    """분기 블록 부트스트랩 평균(nb × 열). 빈칸은 뺀 평균."""
    X = np.asarray(X, float).reshape(len(q), -1); u, g = np.unique(q, return_inverse=True); ok = np.isfinite(X); S = np.zeros((len(u), X.shape[1])); N = S.copy()
    np.add.at(S, g, np.nan_to_num(X)); np.add.at(N, g, ok.astype(float)); cnt = np.zeros((nb, len(u))); d = np.random.default_rng(seed).integers(0, len(u), (nb, len(u)))
    np.add.at(cnt, (np.arange(nb)[:, None], d), 1.0); den = cnt @ N; return (cnt @ S) / np.where(den > 0, den, np.nan)


def ci(X, q, k=1.0):
    """평균 · 하단 · 상단(폭을 k 배)."""
    m = np.nanmean(np.asarray(X, float).reshape(len(q), -1), 0); lo, hi = np.nanpercentile(boot_means(X, q), (2.5, 97.5), axis=0); return m, m - k * (m - lo), m + k * (hi - m)


def shift_p(x, mask, gap=8):
    """국면 날짜표를 통째로 원형으로 민 모든 경우(40거래일 이상 간격) 가운데 국면 평균이 실제 이상인 비율(한쪽). 칸이 몇 달씩 움직이는 성질은 그대로 남는다. 열마다."""
    n = len(mask); i = np.flatnonzero(mask); X = np.asarray(x, float).reshape(n, -1); obs = np.nanmean(X[i], 0); S = np.stack([np.nanmean(X[(i + s) % n], 0) for s in range(gap, n - gap + 1)])
    return (1 + (S >= obs).sum(0)) / (1 + len(S))


def label(ratio, mean, lo, p, eps, nstock):
    """DESIGN §7. eps = 상승장별 (신호일 수, 칸 초과)."""
    if nstock < 5 or not np.isfinite(ratio) or ratio > 0.5:
        return ""
    e = [x for c, x in eps if c >= MINEP and np.isfinite(x)]; pos = sum(x > 0 for x in e); same = len(e) >= 2 and pos >= (len(e) - 1 if len(e) >= 4 else len(e))
    if not (mean > 0 and same):
        return "비었지만 손해 아님"
    return "빈틈 확인" if lo > 0 and p <= .05 and len(e) >= 3 and np.mean(e) > 0 else "빈틈 기움"


def dump(o, name):
    conv = lambda x: x.item() if isinstance(x, np.generic) else x.tolist() if isinstance(x, np.ndarray) else str(x)
    (HERE / name).write_text(json.dumps(o, ensure_ascii=False, indent=1, default=conv), encoding="utf-8", newline="\n")
