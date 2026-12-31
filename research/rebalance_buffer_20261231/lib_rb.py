# -*- coding: utf-8 -*-
"""공통부 — 읽기 전용. 시세판(L 11년 대리 · R 실제 목록) → 날마다의 순위표 → 계좌 모의 → 월 블록 구간. 정의는 DESIGN.md.
2026-11-04 이후 행은 SQL 에서 막는다. 중간 파일은 저장소 밖(RB_CACHE, 기본 TEMP)에만 둔다."""
import sys
sys.dont_write_bytecode = True
import json
import os
import sqlite3
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DATA = REPO.parent / "dh-q7m3k-data"
sys.path.insert(0, str(REPO / "research" / "kr_outside_oversold_20261229"))
import lib_oo as OO  # noqa: E402   과매도 점수 식(스크리너 재현)을 그대로 부른다
from lib import tenyr  # noqa: E402

LOCK = "20261103"
CACHE = Path(os.environ.get("RB_CACHE", str(Path(os.environ.get("TEMP", ".")) / "rb_cache")))
START = 252; DEPTH = 100; UPERR = 0.35; LIMIT = 0.29
RULES = {"전량": 0, "맞춤": 1, "버퍼×2": 2, "버퍼×3": 3, "버퍼×5": 5}
NS = (5, 10, 20); KS = (5, 10, 20, 40); NOFF = 5
COSTS = (0.0, 0.0035, 0.0050, 0.0100); MAIN = 0.0050
SEED, BOOT = 7, 2000


def ro(p):
    con = sqlite3.connect(f"file:{Path(p).as_posix()}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON"); return con


def piv(px, col):
    di, days = pd.factorize(px["date"], sort=True); ti, tk = pd.factorize(px["ticker"], sort=True)
    a = np.full((len(days), len(tk)), np.nan); a[di, ti] = px[col].to_numpy(float)
    return pd.DataFrame(a, index=pd.Index(days), columns=pd.Index(tk))


class Pan:
    def __init__(self, f):
        self.f = f; self.dates = list(f["close"].index); self.tick = list(f["close"].columns)

    def __getitem__(self, k):
        return self.f[k]


def _os(args):
    f, = args; return OO.oversold(Pan(f)).values


def oversold(f, work=10):
    """종목을 나눠 나란히 계산(값은 한 번에 돌린 것과 같다 — 종목끼리 섞이는 계산이 없다)."""
    cols = np.array_split(np.arange(f["close"].shape[1]), work * 3)
    with ProcessPoolExecutor(work) as ex:
        return np.hstack(list(ex.map(_os, [({k: v.iloc[:, c] for k, v in f.items()},) for c in cols])))


def pct(x, mask, kospi, up):
    """날마다 시장 안 백분위(pandas rank pct 와 같음). 범위 밖은 빈칸."""
    o = np.full(x.shape, np.nan)
    for m in (True, False):
        c = np.flatnonzero(kospi == m); o[:, c] = pd.DataFrame(np.where(mask[:, c], x[:, c], np.nan)).rank(axis=1, pct=True, ascending=up).values
    return o


def order(score, tie=None):
    """날마다 점수 높은 순 상위 DEPTH 열 번호(동점은 tie 큰 순 → 종목코드 순), 모자라면 −1."""
    T = np.full((len(score), DEPTH), -1, np.int32)
    for i, s in enumerate(score):
        j = np.flatnonzero(np.isfinite(s))
        if len(j):
            k = np.lexsort((j, -(tie[i, j] if tie is not None else np.zeros(len(j))), -np.round(s[j], 9)))[:DEPTH]; T[i, :len(k)] = j[k]
    return T


def market_arrays(f, dl):
    """수익 · 살 수 있음 · 팔 수 있음 · 오류 건수."""
    C, Hh, Ll, V = (f[k].values for k in ("close", "high", "low", "volume"))
    Cf = pd.DataFrame(C).ffill().values; r = np.zeros(C.shape); r[1:] = Cf[1:] / Cf[:-1] - 1; r = np.nan_to_num(r)
    err = r > UPERR; r0 = np.where(err, 0.0, r); tr = np.isfinite(C) & (np.nan_to_num(V) > 0)
    buy = tr & ~((Hh == Ll) & (r >= LIMIT)); sell = tr & ~((Hh == Ll) & (r <= -LIMIT))
    last = np.array([np.flatnonzero(np.isfinite(C[:, j]))[-1] for j in range(C.shape[1])])     # 마지막 시세 날
    end = np.arange(len(C))[:, None] > last[None, :]                                             # 시세가 끝난 뒤 = 마지막 가격으로 정리
    return r0.astype(np.float64), buy, sell | end, int(err.sum()), err, last


def panel_L():
    con = ro(DATA / "ohlcv_10y.db"); meta = pd.read_sql("SELECT ticker,name,market,note FROM meta", con).set_index("ticker")
    px = pd.read_sql("SELECT ticker,date,open,high,low,close,volume FROM prices WHERE date<=?", con, params=(LOCK,))
    ix = pd.read_sql("SELECT series,date,close FROM index_daily WHERE date<=?", con, params=(LOCK,)); con.close()
    good = [t for t in meta.index if tenyr._is_universe(t, meta.market[t], meta.name[t] or "")]
    px = px[px.ticker.isin(good) & (px.close > 0)]; tr = px[px.volume > 0]; b = tr.low.le(0).groupby(tr.ticker).mean(); bad = list(b.index[b > .01])
    px = px[~px.ticker.isin(bad)]; assert px.date.max() <= LOCK
    f = {c: piv(px, c) for c in ("open", "high", "low", "close", "volume")}
    f["is_suspended"] = (f["volume"].fillna(0) <= 0).astype(float).where(f["close"].notna())
    dl = meta.note.reindex(f["close"].columns).fillna("").str.contains("delisted").values
    return f, meta.market.reindex(f["close"].columns), ix, dl, bad


def scores_L(f, market):
    """세 모델 대리의 순위표. 종목별 이동창은 거래된 행만으로(스크리너처럼) 계산한다."""
    kospi = np.array([str(m).upper().startswith("KOSPI") for m in market]); C = f["close"]; tr = (f["volume"].fillna(0) > 0) & C.notna()
    OS = oversold({k: f[k] for k in ("close", "high", "low", "volume", "is_suspended")}); U = tr.values & (C.values >= 1000)
    n, m = C.shape; Z = {k: np.full((n, m), np.nan) for k in ("rv", "amt", "sma20d", "r21", "volx", "rev")}; fk = np.zeros((n, m), bool)
    for j in range(m):
        i = np.flatnonzero(tr.values[:, j])
        if len(i) < 50:
            continue
        o, h, lo, c, v = (pd.Series(f[k].values[i, j]) for k in ("open", "high", "low", "close", "volume"))
        s5, s20 = c.rolling(5).mean(), c.rolling(20).mean(); r1w = (c / c.shift(5) - 1) * 100; r1m = (c / c.shift(21) - 1) * 100; bull = c > o
        Z["rv"][i, j] = c.pct_change().rolling(21, min_periods=8).std(); Z["amt"][i, j] = (c * v).rolling(21).mean() / 1e8
        Z["sma20d"][i, j] = (c / s20 - 1) * 100; Z["r21"][i, j] = r1m; Z["volx"][i, j] = v.rolling(5).mean() / v.rolling(21).mean()
        a = (c >= s5) * 4 + (c >= lo.rolling(5).min().shift(5) * 1.03) * 4 + (bull & (v > v.rolling(5).mean().shift(1) * 1.2)) * 4 + (r1w.fillna(0) > r1m.fillna(0) / 4) * 3
        Z["rev"][i, j] = a.clip(0, 15); fk[i, j] = (c <= lo.rolling(5).min() * 1.01) & (s5 < s20) & (bull.rolling(5).sum() == 0)
    a30 = U & (OS >= 40) & ~fk; v30 = np.where(a30, Z["rev"] + np.minimum(OS * .25, 20), np.nan)
    low = U & (OS >= 40) & (OS < 70) & (Z["amt"] >= 5)
    lve = pct(Z["rv"], low, kospi, False)
    mom = pct(Z["sma20d"], low, kospi, True) + np.nan_to_num(pct(Z["r21"], low, kospi, True), nan=.5) + np.nan_to_num(pct(Z["volx"], low, kospi, True), nan=.5)
    T = {"v30 대리": order(v30, OS), "lv_e 대리": order(lve, -Z["rv"]), "mom_a": order(mom)}
    return T, dict(low=low, a30=a30, U=U, kospi=kospi)


def bench(r, U, last, step=20, start=START):
    """같은 유니버스 동일가중 — step 일마다 그날 유니버스로 다시 맞춤(신호 t · 매매 t+1 · 비용 없음)."""
    n = len(r); out = np.zeros(n); w = None
    for t in range(start, n):
        if w is not None:
            g = w * (1 + r[t]); out[t] = g.sum() / w.sum() - 1; w = g
        if (t - 1 - start) % step == 0 and t - 1 >= start:
            u = U[t - 1].astype(float); w = u / u.sum()
    return out


# ── 계좌 모의 ─────────────────────────────────────────────────────────
def simulate(r, buy, sell, T, n, mult, k, off, cost, start=START, stop=None, pool=None):
    """한 계좌. 신호 t 종가 → 매매 t+1 종가. 돌려줌: 일 순수익 · 날마다 (산+판)/2÷계좌 · 비용÷계좌 · [판 수, 그중 그날 후보 전체(pool)에 없던 수, 점검 때 들고 있던 수] · 보유일.
    pool(날 × 종목 참/거짓)을 안 주면 T(상위 DEPTH) 안에 있는지로 센다 — 100위 밖과 '후보 아님'이 섞이니 까닭을 말할 땐 꼭 준다."""
    N_ = stop or len(r); half = cost / 2; M = n * max(mult, 1); idx = np.empty(0, int); val = np.empty(0); cash = 1.0
    ret = np.zeros(N_); trn = np.zeros(N_); fee = np.zeros(N_); want = set(); buys = None; why = [0, 0, 0]; held = 0; born = {}; days = []
    for t in range(start, N_):
        nav0 = cash + val.sum(); val = val * (1 + r[t, idx]); traded = cst = 0.0
        if want:
            s = np.array([j in want for j in idx], bool) & sell[t, idx]
            if s.any():
                a = val[s].sum(); cash += a * (1 - half); traded += a; cst += a * half
                for j in idx[s]:
                    want.discard(int(j)); days.append(t - born.pop(int(j)))
                idx, val = idx[~s], val[~s]
        if buys is not None:
            new = [j for j in buys if j not in set(idx.tolist())]; slot = n - len(idx); new = new[:slot]; ok = [j for j in new if buy[t, j]]
            if slot > 0 and ok and cash > 1e-12:
                each = cash / slot; v = each / (1 + half); a = v * len(ok); cash -= each * len(ok); traded += a; cst += a * half
                idx = np.append(idx, ok).astype(int); val = np.append(val, np.full(len(ok), v)); born.update({int(j): t for j in ok})
            buys = None
        nav = cash + val.sum(); ret[t] = nav / nav0 - 1; trn[t] = traded / 2 / nav0; fee[t] = cst / nav0
        if t >= start + off and (t - start - off) % k == 0:
            L = T[t]; L = L[L >= 0]; top = L[:n].tolist(); keep = set(L[:M].tolist()); alls = set(L.tolist())
            if len(L) == 0:
                continue
            if mult == 0:
                want = set(int(j) for j in idx); buys = top
            else:
                out = [int(j) for j in idx if j not in keep]; new = [j for j in out if j not in want]; want = set(out); why[0] += len(new)      # 이미 못 팔고 기다리는 종목은 다시 세지 않는다
                why[1] += sum((j not in alls) if pool is None else (not pool[t, j]) for j in new); buys = [j for j in top if j not in set(idx.tolist())]
            why[2] += len(idx)
    return ret, trn, fee, why, float(np.mean(days)) if days else np.nan


_G = {}


def _init(path):
    z = np.load(path, allow_pickle=True)
    _G.update({k: z[k] for k in z.files})


def _job(a):
    model, n, rule, k, off, cost, start = a
    ret, trn, fee, why, hd = simulate(_G["r"], _G["buy"], _G["sell"], _G["T_" + model], n, RULES[rule], k, off, cost, start, pool=_G.get("P_" + model))
    return a, ret.astype(np.float64), float(trn[start:].mean() * 252), float(fee[start:].mean() * 252), float(fee[start:].sum()), why, hd


def run_all(path, jobs, work=12):
    with ProcessPoolExecutor(work, initializer=_init, initargs=(path,)) as ex:
        return list(ex.map(_job, jobs, chunksize=8))


# ── 요약 · 구간 ───────────────────────────────────────────────────────
def mdd(x):
    nav = np.cumprod(1 + x); return float((nav / np.maximum.accumulate(np.r_[1.0, nav])[1:] - 1).min() * 100)


class Boot:
    """블록 부트스트랩 — 모든 칸이 같은 블록 뽑기를 쓴다(짝 비교)."""

    def __init__(self, keys, k=BOOT, seed=SEED):
        self.u, self.g = np.unique(np.asarray(keys), return_inverse=True); self.B = len(self.u); self.draw = np.random.default_rng(seed).integers(0, self.B, (k, self.B)); self.n = np.bincount(self.g).astype(float)

    def _sum(self, x):
        return np.bincount(self.g, weights=x, minlength=self.B)

    def mean_ann(self, x, q=(2.5, 97.5)):
        """일값 평균 × 252 (%)."""
        s = self._sum(x)[self.draw].sum(1) / self.n[self.draw].sum(1) * 25200; return [float(v) for v in np.percentile(s, q)]

    def sharpe(self, X):
        """시작 날마다 샤프를 내 평균. X = 시작 날 × 일."""
        o = 0
        for x in X:
            n = self.n[self.draw].sum(1); m = self._sum(x)[self.draw].sum(1) / n; s2 = self._sum(x * x)[self.draw].sum(1) / n - m * m; o = o + m / np.sqrt(s2) * np.sqrt(252)
        return o / len(X)


def sharpe(x):
    return float(x.mean() / x.std() * np.sqrt(252))


def dump(o, name):
    conv = lambda x: x.item() if isinstance(x, np.generic) else x.tolist() if isinstance(x, np.ndarray) else str(x)
    (HERE / name).write_text(json.dumps(o, ensure_ascii=False, indent=1, default=conv), encoding="utf-8", newline="\n")
