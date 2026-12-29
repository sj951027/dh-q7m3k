# -*- coding: utf-8 -*-
"""공통부 — 읽기 전용. 시세판(S 정의판 · X 보충표 포함 · L 11년판) → 점수 · 범위 · 바구니 목록. 정의는 DESIGN.md.

앞날 수익은 fwd() 하나에서만 만든다. 2026-11-04 이후 행은 SQL 에서 막는다."""
import sys
sys.dont_write_bytecode = True                      # 남의 폴더에 __pycache__ 를 만들지 않는다
import json
import os
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from scipy.stats import rankdata

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DATA = REPO.parent / "dh-q7m3k-data"
sys.path.insert(0, str(REPO / "research" / "kr_outside_oversold_20261229"))
import lib_oo as OO  # noqa: E402   (앞 연구의 재료·과매도 식을 그대로 불러 쓴다)

LOCK = "20261103"             # 이 뒤는 절대 읽지 않는다
CACHE = Path(os.environ.get("OD_CACHE", str(Path(os.environ.get("TEMP", ".")) / "od_c_cache")))
TOPN = 10; COST = 0.23; COST2 = 0.50; CAP = 0.32; UPERR = 0.35
HS_IC = (10, 20, 40, 60); HS_BK = (20, 40, 60)
SEED, BOOT = 7, 4000


def ro(p):
    con = sqlite3.connect(f"file:{Path(p).as_posix()}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON"); return con


class Pan:
    def __init__(self, f, market, names):
        self.f = f; c = f["close"]; self.dates = list(c.index); self.N = len(self.dates); self.tick = list(c.columns)
        self.market = market; self.names = names

    def __getitem__(self, k):
        return self.f[k]


def _piv(px, col, ref=None):
    di, days = pd.factorize(px["date"], sort=True); ti, tk = pd.factorize(px["ticker"], sort=True)
    a = np.full((len(days), len(tk)), np.nan); a[di, ti] = px[col].to_numpy(float)
    return pd.DataFrame(a, index=pd.Index(days), columns=pd.Index(tk))


def load(kind):
    """kind = S · X · L. 시세 표와 지수(코스피·코스닥)."""
    names = {str(r["code"]).zfill(6): r["name"] for r in json.load(open(DATA / "listing_cache.json", encoding="utf-8"))["rows"]}
    t = ro(DATA / "ohlcv_10y.db"); meta = pd.read_sql("SELECT ticker,name,market,note FROM meta", t).set_index("ticker")
    if kind == "L":
        px = pd.read_sql("SELECT ticker,date,high,low,close,volume FROM prices WHERE date<=?", t, params=(LOCK,))
        px = px[px.ticker.map(meta.market).isin(("KOSPI", "KOSDAQ", "KOSDAQ GLOBAL")) & px.ticker.str.endswith("0")]
        px = px[px.close > 0]; tr = px[px.volume > 0]; bad = tr.low.le(0).groupby(tr.ticker).mean(); bad = list(bad.index[bad > .01])
        px = px[~px.ticker.isin(bad)]
        ix = pd.read_sql("SELECT series,date,close FROM index_daily WHERE date<=?", t, params=(LOCK,))
        market = meta.market; names = meta.name.fillna("").to_dict()
    else:
        o = ro(DATA / "ohlcv.db"); q = "SELECT ticker,date,market,high,low,close,volume,shares,is_suspended FROM {} WHERE date<=?"
        px = pd.read_sql(q.format("daily_ohlcv"), o, params=(LOCK,)); days = set(px.date); bad = []
        if kind == "X":
            ex = pd.read_sql(q.format("daily_ohlcv_extra"), o, params=(LOCK,))
            px = pd.concat([px, ex[~ex.ticker.isin(set(px.ticker)) & ex.date.isin(days)]], ignore_index=True)
        px = px[px.close > 0]; market = px.sort_values("date").groupby("ticker").market.last()
        ix = pd.read_sql("SELECT series,date,close FROM market_daily WHERE date<=? AND series IN ('KOSPI','KOSDAQ')", o, params=(LOCK,))
        for k, v in meta.name.dropna().items():
            names.setdefault(k, v)                   # 폐지된 종목 이름은 11년 DB 에서
    assert px.date.max() <= LOCK and ix.date.max() <= LOCK
    f = {c: _piv(px, c) for c in ("close", "high", "low", "volume")}
    f["shares"] = _piv(px, "shares") if "shares" in px else f["close"] * np.nan
    f["is_suspended"] = _piv(px, "is_suspended") if "is_suspended" in px else (f["volume"].fillna(0) <= 0).astype(float).where(f["close"].notna())
    ix = ix.pivot_table(index="date", columns="series", values="close", aggfunc="last").reindex(f["close"].index)
    P = Pan(f, market.reindex(f["close"].columns), names); P.ix = ix[["KOSPI", "KOSDAQ"]]; P.bad = bad; P.meta = meta
    return P


def build(kind):
    """점수까지(수익 없음). 결과를 임시 폴더에 두고 다시 쓴다."""
    CACHE.mkdir(parents=True, exist_ok=True); fp = CACHE / f"{kind}.pkl"
    if fp.exists():
        return pd.read_pickle(fp)
    P = load(kind); F = OO.features(P); OS = OO.oversold(P); U1, U2, U2g = OO.universe(P, F, P.names)
    kospi = np.array([OO.norm_mkt(m) == "KOSPI" for m in P.market]); A = lambda k: F[k].values
    rng_ = U2g.values & (OS.values < OO.DOOR_LO); er, ax, sm = A("er60"), A("amtx"), A("sma20d"); sel = rng_ & (er > 0)
    od = np.full(er.shape, np.nan); sg = od.copy()
    for i in range(P.N):
        for m in (True, False):
            j = np.flatnonzero(sel[i] & (kospi == m))
            if not len(j):
                continue
            pr = lambda x, up: _pct(x[i, j], up); q = pr(er, True)
            od[i, j] = q + np.nan_to_num(pr(ax, False), nan=.5) + np.nan_to_num(pr(sm, False), nan=.5); sg[i, j] = q
    D = dict(kind=kind, dates=P.dates, tick=P.tick, kospi=kospi, close=P["close"].values, high=P["high"].values, low=P["low"].values, vol=P["volume"].values,
             susp=np.nan_to_num(P["is_suspended"].values) > 0, U1=U1.values, rng=rng_, sel=sel, od=od, er=sg, os=OS.values.astype(np.float32), amt21=A("amt21").astype(np.float32),
             ix=P.ix, bad=P.bad, delisted=np.array(["delisted" in str(P.meta.note.get(t, "")) for t in P.tick]), names=P.names)
    # 확인: 벡터 계산 = 앞 연구 함수(ranksum) — 무작위 12일
    mk = pd.Series({t: OO.norm_mkt(m) for t, m in P.market.items()}); r = np.random.default_rng(1)
    for i in r.integers(252, P.N, 12):
        d = P.dates[i]; idx = U2g.columns[rng_[i]]; s = OO.score_c(F, d, idx, mk); v = pd.Series(od[i], index=P.tick).dropna()
        assert set(s.index) == set(v.index) and np.allclose(s.sort_index(), v.sort_index()), d
    pd.to_pickle(D, fp); return D


def _pct(x, up):
    """pandas rank(pct=True) 와 같은 백분위(빈칸은 빈칸)."""
    o = np.full(len(x), np.nan); k = np.isfinite(x)
    if k.any():
        o[k] = rankdata(x[k] if up else -x[k]) / k.sum()
    return o


def tops(D, S, n=TOPN):
    """날짜마다 시장별 상위 n(동점은 종목코드 순) → (날짜 × 2 × n) 열 번호, 모자라면 −1. 열은 종목코드 순이다."""
    T = np.full((len(D["dates"]), 2, n), -1, int)
    for k, m in enumerate((True, False)):
        c = np.flatnonzero(D["kospi"] == m); Z = np.where(np.isfinite(S[:, c]), -S[:, c], np.inf)
        o = np.argsort(np.round(Z, 12), axis=1, kind="stable")[:, :n]; ok = np.isfinite(np.take_along_axis(Z, o, 1)); T[:, k] = np.where(ok, c[o], -1)
    return T


def _slide_max(X, h):
    """X[t+2 .. t+1+h] 의 최댓값(t 행). 빈칸은 무시."""
    s = pd.DataFrame(X).rolling(h, min_periods=1).max().values; o = np.full(X.shape, np.nan); o[:len(X) - 1 - h] = s[1 + h:]; return o


def fwd(D, h):
    """앞날 수익(%): ic = 점프컷 32% · bk = 살 수 있던 칸만, 마지막 종가로 팔기, +35% 초과 오류 칸 뺌 · bk_all = 오류 칸도 둠."""
    C = D["close"]; n = len(C); r = C[1:] / C[:-1] - 1; r = np.vstack([np.full((1, C.shape[1]), np.nan), r]); Cf = pd.DataFrame(C).ffill().values
    e = np.full(C.shape, np.nan); x = e.copy(); xf = e.copy(); m = n - 1 - h
    e[:m] = C[1:m + 1]; x[:m] = C[1 + h:]; xf[:m] = Cf[1 + h:]
    ic = (x / e - 1) * 100; mv = _slide_max(np.abs(r), h); ic = np.where(mv <= CAP, ic, np.nan)
    lock = (D["high"] == D["low"]) & (r >= .29); buy = (C > 0) & (np.nan_to_num(D["vol"]) > 0) & ~D["susp"] & ~lock
    b = np.zeros(C.shape, bool); b[:-1] = buy[1:]
    g = np.where(b, (xf / e - 1) * 100, np.nan)
    rr = Cf[1:] / Cf[:-1] - 1; rr = np.vstack([np.full((1, C.shape[1]), np.nan), rr]); up = _slide_max(rr, h)      # 정지로 빈 날을 건너뛴 등락도 잡는다
    return dict(ic=ic, bk=np.where(up > UPERR, np.nan, g), bk_all=g, up=(up > UPERR) & np.isfinite(g), nobuy=~b, ended=np.isfinite(g) & ~np.isfinite(x), last=m)


# ── 구간 ─────────────────────────────────────────────────────────────
def boot_iid(v, k=BOOT, seed=SEED):
    v = np.asarray(v, float); v = v[np.isfinite(v)]; r = np.random.default_rng(seed)
    m = np.concatenate([v[r.integers(0, len(v), (200, len(v)))].mean(1) for _ in range(k // 200)]); return tuple(np.percentile(m, [2.5, 97.5]))


def boot_block(v, g, k=BOOT, seed=SEED):
    v = np.asarray(v, float); ok = np.isfinite(v); s = pd.Series(v[ok]).groupby(np.asarray(g)[ok]); S, N = s.sum().values, s.count().values
    r = np.random.default_rng(seed); j = r.integers(0, len(S), (k, len(S))); return tuple(np.percentile(S[j].sum(1) / N[j].sum(1), [2.5, 97.5]))


def group_t(v, g):
    v = np.asarray(v, float); ok = np.isfinite(v); m = pd.Series(v[ok]).groupby(np.asarray(g)[ok]).agg(["mean", "size"])
    m = m["mean"][m["size"] >= 0.25 * m["size"].max()]                    # 자투리 묶음 하나가 전체를 흔들지 않게
    n = len(m); se = m.std(ddof=1) / np.sqrt(n); q = stats.t.ppf(.975, n - 1); return m.mean() - q * se, m.mean() + q * se


def groups(dates, idx):
    d = pd.to_datetime(pd.Series([dates[i] for i in idx]), format="%Y%m%d"); idx = np.asarray(idx)
    return dict(week=(d - pd.to_timedelta(d.dt.weekday, unit="D")).dt.strftime("%Y%m%d").values, quarter=(d.dt.year * 10 + d.dt.quarter).values,
                c60=(idx - idx[0]) // 60, c120=(idx - idx[0]) // 120, year=d.dt.year.values)


METHODS = {"분기 블록": lambda v, G: boot_block(v, G["quarter"], 1000), "60일 묶음 t": lambda v, G: group_t(v, G["c60"]),
           "120일 묶음 t": lambda v, G: group_t(v, G["c120"]), "연도 묶음 t": lambda v, G: group_t(v, G["year"])}


def dump(o, name):
    conv = lambda x: x.item() if isinstance(x, np.generic) else str(x)
    (HERE / name).write_text(json.dumps(o, ensure_ascii=False, indent=1, default=conv), encoding="utf-8")
