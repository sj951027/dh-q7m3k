# -*- coding: utf-8 -*-
"""11년 패널 · 먼저 도달(+15% / −10% · 40거래일) 분류 · 나무 모형과 메타필터.
사양은 PREDESIGN_triple_barrier_gbdt_20261226.md (결합 전 잠금). 읽기 전용: ohlcv_10y.db 를 mode=ro + query_only 로 연다. 외부 호출 0건.

단계(특성과 라벨은 join 전에는 만나지 않는다). 큰 중간 파일은 저장소 밖 --cache 폴더:
  python -X utf8 research/triple_barrier_gbdt_20261226.py build  --cache DIR      # 자료 정제 → 후보 + 특성(라벨 없음)
  python -X utf8 research/triple_barrier_gbdt_20261226.py labels --cache DIR      # 라벨만(특성 없음 — 건수만 출력)
  python -X utf8 research/triple_barrier_gbdt_20261226.py check  --cache DIR      # 절단 불변 · 라벨 반복문 대조
  python -X utf8 research/triple_barrier_gbdt_20261226.py dry    --cache DIR --mode shuffle|planted   # 섞은 라벨 / 심은 신호
  python -X utf8 research/triple_barrier_gbdt_20261226.py join   --cache DIR      # 진짜 결합 — 한 번
"""
import os
os.environ.setdefault("OMP_NUM_THREADS", "4")
import argparse, datetime, sqlite3, sys, time
from pathlib import Path
import numpy as np, pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import tenyr   # 정적 유니버스 조건·칸 정의·DB 경로·SEED 만 빌린다

OUT = Path(os.environ.get("TB_OUT") or Path(__file__).resolve().parent / "out_triple_barrier")   # TB_OUT·TB_ITER 는 코드 시험용
CUT = "20260911"; START = 260; STEP = 5; H = 40; EMB = 40; UP = 0.15; DN = -0.10
PEN = 1000.0; AMT = 5e8; PRACT = 0.0035; PRACT_AUC = 0.01; MINC = 10; CAL = 1.2; HIST = 251; NOTRADE_W = 60; JUMP = 0.35; LIQ_ROWS = 15; MIN_CAND = 300
COST = 0.0035; SEED = 7; NB = 2000; FAMILY = 3
TEST0 = "20180701"; HALF = "20220701"; ROLL = 750
RK = ["r5", "r20", "r60", "r120", "r250", "dd250", "up250", "ma20", "ma60", "vol20", "vol60", "volratio", "hl20", "max20", "min20", "skew60", "vsurge", "upvol20", "clv20", "upday60"]
RAW = ["r20", "r60", "vol60", "hl20"]
MKT = ["ks20", "ks60", "ksvol20", "breadth"]
XALL = [k + "_rk" for k in RK] + RAW + MKT          # 28개(주)
X30 = XALL + ["own20", "kosdaq"]                       # 현재 시장 구분을 쓰는 둘 — 감도 S4b 만
XNOV = [k for k in XALL if k not in ("vsurge_rk", "upvol20_rk")]   # 거래량 미사용 — S10
B1 = ["vol20_rk", "vol60_rk", "hl20_rk", "vol60", "ksvol20"]
B2 = ["r20_rk", "r60_rk", "r120_rk", "r250_rk", "dd250_rk", "ks20"]
B3 = B1 + B2
ITER = int(os.environ.get("TB_ITER", "200"))
GB = dict(max_iter=ITER, learning_rate=0.05, max_leaf_nodes=31, min_samples_leaf=200, early_stopping=False, random_state=SEED)
GB_SHALLOW = dict(max_iter=ITER, learning_rate=0.05, max_leaf_nodes=8, min_samples_leaf=2000, l2_regularization=10.0, early_stopping=False, random_state=SEED)


# ───────────────────────── 자료 ─────────────────────────
def load():
    con = sqlite3.connect(f"file:{tenyr.DB}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
    meta = pd.read_sql("SELECT ticker, name, market, note FROM meta", con).set_index("ticker")
    ix = pd.read_sql("SELECT series, date, close FROM index_daily WHERE date <= ?", con, params=(CUT,))
    px = pd.read_sql("SELECT ticker, date, open, high, low, close, volume FROM prices WHERE date <= ?", con, params=(CUT,)); con.close()
    keep = [t for t in meta.index if tenyr._is_universe(t, meta.market[t], meta.loc[t, "name"] or "")]
    px = px[px.ticker.isin(keep) & (px.close > 0)]
    tr = (px.volume > 0) & (px.open > 0)
    bad = (px.low[tr] <= 0).groupby(px.ticker[tr]).mean(); bad = list(bad[bad > 0.01].index)
    px = px[~px.ticker.isin(bad)]
    P = {}
    for c in ("open", "high", "low", "close", "volume"):
        P[c] = px.pivot(index="date", columns="ticker", values=c).sort_index()
    dates = list(P["close"].index); tick = list(P["close"].columns)
    C = P["close"].values; V = P["volume"].fillna(0).values; O = P["open"].fillna(0).values
    T = (V > 0) & (O > 0) & ~np.isnan(C)
    O = np.where(T, O, np.nan)
    Hh = np.where(T, np.nanmax(np.stack([np.where(T, P["high"].values, np.nan), O, C]), axis=0), np.nan)
    lw = np.where(T & (P["low"].values > 0), P["low"].values, np.nan)
    with np.errstate(all="ignore"):
        L = np.where(T, np.fmin(np.fmin(lw, O), C), np.nan)
    ks = ix[ix.series == "KOSPI"].set_index("date").close.sort_index(); kq = ix[ix.series == "KOSDAQ"].set_index("date").close.sort_index()
    mk = meta.market.reindex(tick)
    return dict(dates=dates, tick=tick, O=O, H=Hh, L=L, C=C, V=V, T=T, ks=ks, kq=kq,
                kosdaq=(mk != "KOSPI").values, dl=meta.note.reindex(tick).fillna("").str.contains("delisted").values, bad=bad)


def features(D, price=True, liq=True):
    """t 종가까지만 쓰는 특성 행렬과 후보 마스크. price/liq=False 면 가격/거래대금 하한을 뺀다(S3a/S3b)."""
    C = pd.DataFrame(D["C"]); T = D["T"]; Vv = pd.DataFrame(np.where(T, D["V"], 0.0)).where(C.notna())
    r = C.pct_change(fill_method=None); F = {}
    for n in (5, 20, 60, 120, 250):
        F[f"r{n}"] = C / C.shift(n) - 1
    F["dd250"] = C / C.rolling(250).max() - 1; F["up250"] = C / C.rolling(250).min() - 1
    F["ma20"] = C / C.rolling(20).mean() - 1; F["ma60"] = C / C.rolling(60).mean() - 1
    F["vol20"] = r.rolling(20).std(); F["vol60"] = r.rolling(60).std(); F["volratio"] = F["vol20"] / r.rolling(120).std()
    F["hl20"] = pd.DataFrame((D["H"] - D["L"]) / D["C"]).rolling(20, min_periods=15).mean()
    F["max20"] = r.rolling(20).max(); F["min20"] = r.rolling(20).min(); F["skew60"] = r.rolling(60).skew()
    F["vsurge"] = Vv.rolling(5).mean() / Vv.rolling(60).mean()
    F["upvol20"] = Vv.where(r > 0, 0.0).where(C.notna()).rolling(20).sum() / Vv.rolling(20).sum()
    hl = D["H"] - D["L"]
    with np.errstate(all="ignore"):
        F["clv20"] = pd.DataFrame(np.where(hl > 0, (D["C"] - D["L"]) / hl, np.nan)).rolling(20, min_periods=10).mean()
    F["upday60"] = (r > 0).astype(float).where(r.notna()).rolling(60).mean()
    J = jumps(D, real_down=False)
    nojump = pd.DataFrame(J.astype(float)).rolling(250, min_periods=1).sum().values == 0
    full = C.notna().astype(float).rolling(HIST).sum().values == HIST
    halt = pd.DataFrame((~T).astype(float)).rolling(NOTRADE_W).sum().values <= 1
    ok = T & full & halt & nojump
    amt = pd.DataFrame(D["C"] * D["V"]).rolling(20).median().values; F["amt20"] = pd.DataFrame(amt)
    if price:
        ok = ok & (D["C"] >= PEN)
    if liq:
        ok = ok & (amt >= AMT)
    return {k: v.values for k, v in F.items()}, ok


def jumps(D, real_down=True):
    """하루 ±35% 초과 변화(종가 또는 시가 대 직전 종가) = 분할·병합 의심.
    real_down=True(라벨용): 거래 없는 날 바로 뒤의 하락과 상폐 종목 마지막 15행의 하락은 진짜 손실로 보고 표시하지 않는다. False(특성 창용)면 전부 표시."""
    C = pd.DataFrame(D["C"]); pc = C.ffill().shift(1).values
    with np.errstate(all="ignore"):
        a, b = D["C"] / pc - 1, D["O"] / pc - 1
        up = (a > JUMP) | (b > JUMP); dn = (a < -JUMP) | (b < -JUMP)
    live = ~np.isnan(D["C"])
    if not real_down:
        return (up | dn) & live
    left = C.notna()[::-1].cumsum()[::-1].values; liqd = D["dl"][None, :] & (left <= LIQ_ROWS)
    halted = np.vstack([np.zeros((1, C.shape[1]), bool), ~D["T"][:-1]])     # 바로 앞 날이 거래 없는 날
    return (up | (dn & ~halted & ~liqd)) & live


def grid(D):
    n = len(D["dates"]); return [i for i in range(START, n - H, STEP)]


def assemble(D, F, ok, days):
    ks = D["ks"].reindex(D["dates"]).ffill(); kq = D["kq"].reindex(D["dates"]).ffill()
    m = dict(ks20=(ks / ks.shift(20) - 1).values, ks60=(ks / ks.shift(60) - 1).values, ksvol20=ks.pct_change().rolling(20).std().values)
    kq20 = (kq / kq.shift(20) - 1).values; rows = []
    for i in days:
        idx = np.flatnonzero(ok[i])
        if len(idx) < MIN_CAND:
            continue
        d = {"i": np.full(len(idx), i, np.int32), "tk": idx.astype(np.int32)}
        for k in RK:
            d[k + "_rk"] = pd.Series(F[k][i, idx]).rank(pct=True).values.astype(np.float32)
        for k in RAW:
            d[k] = F[k][i, idx].astype(np.float32)
        for k in m:
            d[k] = np.full(len(idx), m[k][i], np.float32)
        kd = D["kosdaq"][idx]; d["own20"] = np.where(kd, kq20[i], m["ks20"][i]).astype(np.float32)
        d["amt20"] = F["amt20"][i, idx]; d["breadth"] = np.full(len(idx), (F["r20"][i, idx] > 0).mean(), np.float32); d["kosdaq"] = kd.astype(np.float32)
        rows.append(pd.DataFrame(d))
    X = pd.concat(rows, ignore_index=True); X["date"] = np.array(D["dates"])[X.i.values]
    return X


# ───────────────────────── 라벨(특성 없음) ─────────────────────────
def labels(D, X, entry="open"):
    """X 의 (i, tk) 마다 먼저 도달 라벨·손익. X 의 특성 열은 읽지 않는다."""
    O, Hh, L, C, T = D["O"], D["H"], D["L"], D["C"], D["T"]; n = len(D["dates"])
    Cf = pd.DataFrame(C).ffill().values; J = jumps(D); pcl = np.vstack([np.full((1, T.shape[1]), np.nan), Cf[:-1]])
    with np.errstate(all="ignore"):
        S = T & ~((O == Hh) & (O == L) & (C / pcl - 1 <= -0.29))              # 팔 수 있는 날(하한가 잠김 제외)
    nxt = np.full(T.shape, -1, np.int32); cur = np.full(T.shape[1], -1, np.int32)   # 그날 이후(포함) 팔 수 있는 첫 날
    for d in range(n - 1, -1, -1):
        cur = np.where(S[d], d, cur); nxt[d] = cur
    out = []
    for i, g in X.groupby("i", sort=True):
        k = g.tk.values; m = len(k); w = slice(i + 1, i + 1 + H); a = np.arange(m)
        o, h, l = O[w][:, k], Hh[w][:, k], L[w][:, k]
        pc = C[i, k]; o1 = o[0]
        limit = (o1 == h[0]) & (o1 == l[0]) & (o1 / pc - 1 >= 0.29)
        fill = T[i + 1, k] & ~limit if entry == "open" else np.ones(m, bool)
        E = np.where(fill, o1, np.nan) if entry == "open" else pc.astype(float)
        up, dn = E * (1 + UP) * (1 - 1e-9), E * (1 + DN) * (1 + 1e-9)
        with np.errstate(all="ignore"):
            so, uo, sl, uh = o <= dn, o >= up, l <= dn, h >= up
        ev = so | uo | sl | uh; hit = ev.any(axis=0); f = np.where(hit, ev.argmax(axis=0), H - 1)
        s_o, u_o, s_l, u_h = so[f, a], uo[f, a], sl[f, a], uh[f, a]
        y = np.where(~hit, np.nan, np.where(s_o, 0.0, np.where(u_o, 1.0, np.where(s_l, 0.0, 1.0))))
        both = hit & ~s_o & ~u_o & s_l & u_h
        def later(d0):                      # d0 뒤 팔 수 있는 첫 날의 시가(없으면 마지막 종가 · 표시)
            q = np.minimum(d0 + 1, n - 1); nx = np.where(d0 + 1 < n, nxt[q, k], -1)
            return nx, np.where(nx >= 0, O[np.maximum(nx, 0), k], Cf[-1, k])
        last = i + H; t_ok = S[last, k]; nx, late = later(np.full(m, last)); end = np.where(t_ok, C[last, k], late)
        fd = i + 1 + f; lock = hit & s_o & ~S[fd, k]; nx2, late2 = later(fd)
        stale40 = ~t_ok & (nx < 0); stale = np.where(hit, lock & (nx2 < 0), stale40)
        ex = np.where(~hit, end, np.where(lock, late2, np.where(s_o | u_o, o[f, a], np.where(s_l, E * (1 + DN), E * (1 + UP)))))
        jl = ~t_ok & (nx >= 0) & J[np.maximum(nx, 0), k]                       # 늦은 청산일의 점프
        jw = J[w][:, k].copy()
        if entry == "open":
            jw[0] = False                 # 진입일의 갭은 시가에 샀으므로 손익에 안 들어온다
        cj = jw.cumsum(axis=0); jump = (cj[f, a] > 0) | (~hit & jl); jump40 = (cj[-1] > 0) | jl
        out.append(pd.DataFrame(dict(i=i, tk=k, y=y, gross=ex / E - 1, hold=np.where(jump40, np.nan, end / E - 1), hold_all=end / E - 1, day=np.where(hit, f + 1, H),
                                     nofill=~fill, jump=jump & fill, both=both, stale=stale & fill, stale40=stale40 & fill, late=~hit & ~t_ok & fill, lock=lock & fill)))
    R = pd.concat(out, ignore_index=True)
    R.loc[R.nofill, ["y", "gross", "hold", "hold_all"]] = np.nan
    return R


# ───────────────────────── 학습 ─────────────────────────
def folds(X, days_i, dates):
    """반년 구간: (이름, 시험 i 목록, 학습 상한 i). 학습 라벨 끝(i+40) + 엠바고 40 < 시험 첫 날."""
    te = [i for i in days_i if dates[i] >= TEST0]; out = {}
    for i in te:
        d = dates[i]; out.setdefault(d[:4] + ("H1" if d[4:6] <= "06" else "H2"), []).append(i)
    return [(k, v, min(v) - H - EMB - 1) for k, v in out.items()]


def fit_predict(kind, cols, Xtr, y, w, Xte, gb=None):
    if kind == "gb":
        from sklearn.ensemble import HistGradientBoostingClassifier
        return HistGradientBoostingClassifier(**(gb or GB)).fit(Xtr[cols].values, y, sample_weight=w).predict_proba(Xte[cols].values)[:, 1]
    from sklearn.linear_model import LogisticRegression
    A, B = Xtr[cols].values.astype(float), Xte[cols].values.astype(float)
    lo, hi = np.nanpercentile(A, [1, 99], axis=0); A, B = np.clip(A, lo, hi), np.clip(B, lo, hi)
    mu = np.nanmean(A, axis=0); sd = np.nanstd(A, axis=0); sd[sd == 0] = 1
    A, B = np.nan_to_num((A - mu) / sd), np.nan_to_num((B - mu) / sd)
    return LogisticRegression(C=1.0, max_iter=500).fit(A, y, sample_weight=w).predict_proba(B)[:, 1]


def one_fold(job):
    path, lpath, name, tei, cap, roll, specs, sub, ycol = job
    X = pd.read_parquet(path); Y = pd.read_parquet(lpath)
    assert (X.i.values == Y.i.values).all() and (X.tk.values == Y.tk.values).all()
    i = X.i.values; y = Y[ycol].values
    tr = (i <= cap) & ~np.isnan(y) & ~Y.jump.values
    if roll:
        tr &= i > cap - roll
    if sub == "P1":
        tr &= X["r20_rk"].values <= 0.20
    elif sub == "P2":
        tr &= X["vol60_rk"].values <= 0.30
    te = np.isin(i, tei); Xtr, Xte = X[tr], X[te]; yt = y[tr].astype(int)
    c = pd.Series(i[tr]).map(pd.Series(i[tr]).value_counts()).values; w = (1.0 / c); w *= len(w) / w.sum()
    P = {"row": np.flatnonzero(te), "p_B0": np.full(te.sum(), np.average(yt, weights=w))}
    for nm, kind, cols, gb in specs:
        P["p_" + nm] = fit_predict(kind, cols, Xtr, yt, w, Xte, gb)
    info = (name, int(tr.sum()), int(np.unique(i[tr]).size), int(i[tr].max()), int(min(tei)), int(te.sum()))
    return pd.DataFrame(P), info


def walk(path, lpath, dates, specs, roll=0, sub="", ycol="y", par=int(os.environ.get("TB_PAR", "4"))):
    from joblib import Parallel, delayed
    X = pd.read_parquet(path, columns=["i"]); fd = folds(X, sorted(X.i.unique()), dates)
    fd = sorted(fd, key=lambda f: -f[2])   # 큰 구간부터
    r = Parallel(n_jobs=par)(delayed(one_fold)((path, lpath, nm, tei, cap, roll, specs, sub, ycol)) for nm, tei, cap in fd)
    P = pd.concat([a for a, _ in r]).set_index("row").sort_index(); return P, sorted(b for _, b in r)


# ───────────────────────── 평가 ─────────────────────────
def auc(s, y):
    from scipy.stats import rankdata
    n1 = int(y.sum()); n0 = len(y) - n1
    if n1 == 0 or n0 == 0:
        return np.nan
    return (rankdata(s)[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


_W = {}
def weights(n, b):
    """원형 이동 블록 재표집의 날짜별 뽑힌 횟수 (NB, n)."""
    if (n, b) not in _W:
        rng = np.random.default_rng(SEED); st = rng.integers(0, n, (NB, int(np.ceil(n / b))))
        ix = ((st[:, :, None] + np.arange(b)) % n).reshape(NB, -1)[:, :n]
        _W[(n, b)] = np.stack([np.bincount(r, minlength=n) for r in ix]).astype(np.float32)
    return _W[(n, b)]


def boot(cols, fn, level):
    """날짜 순 합계 열 → 구간. 블록 8·16·32 신호일(40·80·160거래일) 가운데 가장 넓은 것, 블록 수가 적은 만큼 t 분포로, 가짜 열 시험의 모자란 포함률만큼 CAL 배로 넓힌다(결합 전 고정)."""
    from scipy.stats import norm, t as tt
    A = np.asarray(cols, float); A = A[:, None] if A.ndim == 1 else A
    A = np.where(np.isnan(A), 0.0, A); n = len(A); best = None; pt = fn(A.sum(axis=0)[None])[0]; q0 = 0.5 + level / 200
    for b in (8, 16, 32):
        v = fn(weights(n, b) @ A); q = np.nanpercentile(v, [100 * (1 - q0), 100 * q0]); k = CAL * tt.ppf(q0, n / b - 1) / norm.ppf(q0)
        q = pt + (q - pt) * k
        if best is None or q[1] - q[0] > best[1] - best[0]:
            best = q
    return best


COR = 100 * (1 - 0.05 / FAMILY)
def ser_ci(x):
    """날짜별 값 → 평균 · 95% · 보정(98.33%) 구간. 값 없는 날은 뺀다."""
    x = np.asarray(x, float); ok = ~np.isnan(x); A = np.c_[np.where(ok, x, 0), ok]
    f = lambda S: S[:, 0] / S[:, 1]
    return dict(mean=float(np.nanmean(x)), ci95=boot(A, f, 95), cic=boot(A, f, COR), n=int(ok.sum()))


def coverage():
    """구간 계산을 겹치는 가짜 열에서 시험: 신호일 395 · 40일 라벨 겹침(8개 이동합) · 더해서 느린 의존 AR(0.8)."""
    from scipy.signal import lfilter
    rng = np.random.default_rng(11)
    for nm, ar in (("겹침만", 0.0), ("겹침 + AR 0.8", 0.8)):
        h95 = hc = 0; m = 300
        for _ in range(m):
            e = lfilter([1], [1, -ar], rng.standard_normal(395 + 100))[92:]; x = np.convolve(e, np.ones(8), "valid")[:395]
            r = ser_ci(x); h95 += r["ci95"][0] <= 0 <= r["ci95"][1]; hc += r["cic"][0] <= 0 <= r["cic"][1]
        print(f"  구간 시험 {nm}: 95% → {100*h95/m:.1f}% · 98.33% → {100*hc/m:.1f}% 가 참값을 품음({m}회)")


def fmt(r, m=1.0, d=2):
    return f"{r['mean']*m:+.{d}f} [{r['ci95'][0]*m:+.{d}f}, {r['ci95'][1]*m:+.{d}f}] 보정[{r['cic'][0]*m:+.{d}f}, {r['cic'][1]*m:+.{d}f}]"


def day_auc(E, s, days, grp="vd"):
    """날짜 안 AUROC. grp 가 있으면 같은 날·같은 변동 10분위 안의 (1, 0) 짝만 센다. 1 과 0 이 각각 10개 미만인 날은 뺀다."""
    e = E.loc[E.yy.notna(), ["i", s, "yy"] + ([grp] if grp else [])]; k = ["i", grp] if grp else ["i"]
    v = pd.DataFrame({c: e[c].values for c in k}); v["r"] = e.groupby(k)[s].rank().values; v["y"] = e.yy.values; v["ry"] = v.r * v.y
    g = v.groupby(k).agg(n=("y", "size"), n1=("y", "sum"), R=("ry", "sum")).reset_index(); g["n0"] = g.n - g.n1
    g["U"] = g.R - g.n1 * (g.n1 + 1) / 2; g["Q"] = g.n1 * g.n0; d = g.groupby("i")[["U", "Q", "n1", "n0"]].sum()
    a = (d.U / d.Q).where((d.n1 >= MINC) & (d.n0 >= MINC)); return a.reindex(days).values


def pooled(E, s, days, bins=1000):
    """합친 AUROC(점수 1,000칸)와 95% 구간."""
    e = E[E.yy.notna()]; b = np.minimum((e[s].rank(pct=True).values * bins).astype(int), bins - 1)
    di = pd.Series(range(len(days)), index=days)[e.i.values].values; y = e.yy.values
    A = np.zeros((len(days), 2 * bins)); np.add.at(A, (di, b + bins * (y == 1)), 1.0)
    def f(S):
        n0, n1 = S[:, :bins], S[:, bins:]; c = np.cumsum(n0, axis=1) - n0 / 2
        return (n1 * c).sum(axis=1) / (n0.sum(axis=1) * n1.sum(axis=1))
    return auc(e[s].values, y), boot(A, f, 95)


def top_mask(E, s, frac=None, k=None, by=("i",)):
    g = E.groupby(list(by))[s]; r = g.rank(ascending=False, method="first"); n = g.transform("size")
    return (r <= (np.ceil(n * frac - 1e-9) if frac else k)).values


def perday(E, mask, col, days, how="mean"):
    return getattr(E[mask].groupby("i")[col], how)().reindex(days).values


def matched(E, mask, col, keys, days):
    """keys 가 같은 안 뽑힌 종목 평균과의 차 → 날 평균, 그리고 짝이 없는 비율."""
    v = E[keys + [col]].copy(); v["s"] = mask; ok = v[col].notna()
    v["a"] = np.where(ok & ~v.s, v[col], 0.0); v["b"] = (ok & ~v.s).astype(float); g = v.groupby(keys)[["a", "b"]].transform("sum")
    x = pd.Series(np.where(mask, v[col].values - np.where(g.b > 0, g.a / g.b.where(g.b > 0), np.nan), np.nan))
    return x.groupby(E.i.values).mean().reindex(days).values, float(np.isnan(x[mask]).mean())


NK = ["i", "kosdaq", "vdm"]     # 변동성 중립 칸 = 날 × 시장 × 변동 60 10등분
def neutral(E, s, days, col="net"):
    """칸마다 점수 상위 10%(올림) − 같은 칸의 안 뽑힌 종목. 변동성 수준이 손익에 끼는 몫을 뺀 고르기 힘."""
    m = top_mask(E, s, .10, by=tuple(NK)); x, _ = matched(E, m, col, NK, days); vr, _ = matched(E, m, "vol60", NK, days)
    return x, float(np.nanmean(perday(E, m, "vol60", days)) / (np.nanmean(perday(E, m, "vol60", days)) - np.nanmean(vr)))


# ───────────────────────── 실행 단계 ─────────────────────────
def frame(cache, tag, ltag, P):
    X = pd.read_parquet(cache / f"X_{tag}.parquet"); Y = pd.read_parquet(cache / f"Y_{ltag}.parquet")
    E = pd.concat([X, Y.drop(columns=["i", "tk"])], axis=1).loc[P.index]
    for c in P.columns:
        E[c] = P[c]
    E = E.reset_index(drop=True); g = E.groupby("i").vol60; E["vd"] = np.ceil(g.rank(pct=True) * 10).clip(1, 10).astype(int)
    E["vdm"] = np.ceil(E.groupby(["i", "kosdaq"]).vol60.rank(pct=True) * 10).clip(1, 10).astype(int)
    E["v5"] = np.ceil(g.rank(pct=True) * 5).clip(1, 5).astype(int); E["_all"] = True
    return outcome(E)


def outcome(E, both1=False, stale=None, jump_ok=False, late0=False):
    """평가용 열. both1: 같은 날 둘 다 닿으면 1(S13) · stale: 끝내 못 판 것의 손익(S11 = −1) · late0: 40일째 정지 → 늦은 청산 ≤ −10% 를 0 으로(S12)."""
    E = E.copy(); y = E.y.copy(); r = E.gross.copy(); h = (E.hold_all if jump_ok else E.hold).copy()
    if both1:
        y[E.both] = 1.0; r[E.both] = UP
    if late0:
        y[E.late & ((E.gross <= DN) | E.stale40)] = 0.0
    if stale is not None:
        r[E.stale] = stale; h[E.stale40] = stale
    bad = E.jump.values.astype(bool) & (not jump_ok)
    E["net"] = np.where(bad, np.nan, r - COST); E["yy"] = np.where(bad | E.gross.isna(), np.nan, y); E["h40"] = h - COST
    E["win"] = np.where(E.net.isna(), np.nan, (E.yy == 1).astype(float)); E["dec"] = np.where(E.net.isna(), np.nan, E.yy.notna().astype(float)); E["h40c"] = E.h40.clip(upper=1.0)
    return E


def axis1(E, days, h1):
    """축 1 의 여덟 조건에 쓰는 값."""
    a = {m: day_auc(E, "p_" + m, days) for m in ("G", "B3", "B5")}; t = top_mask(E, "p_G", .10); A = E._all.values
    exc = perday(E, t, "net", days) - perday(E, A, "net", days); h = perday(E, t, "h40", days) - perday(E, A, "h40", days); neu, vr = neutral(E, "p_G", days)
    mk = {}
    for nm, kv in (("코스피", 0), ("코스닥", 1)):
        Z = E[E.kosdaq == kv].reset_index(drop=True); tz = top_mask(Z, "p_G", .10)
        mk[nm] = dict(auc=day_auc(Z, "p_G", days, "vdm"), b5=day_auc(Z, "p_B5", days, "vdm"), net=perday(Z, tz, "net", days), exc=perday(Z, tz, "net", days) - perday(Z, Z._all.values, "net", days), neu=neutral(Z, "p_G", days)[0])
    d = dict(auc=a["G"], d3=a["G"] - a["B3"], d5=a["G"] - a["B5"], net=perday(E, t, "net", days), exc=exc, neu=neu, h40=h)
    q = {k: ser_ci(v) for k, v in d.items()}; hf = lambda x: (np.nanmean(x[h1]), np.nanmean(x[~h1]))
    up = {"① 변동성 층화 AUROC 보정 하단>0.50": q["auc"]["cic"][0] > .5, "② G−B3·G−B5 보정 하단>0": min(q["d3"]["cic"][0], q["d5"]["cic"][0]) > 0, "③ 상위 10% 초과 보정 하단>0": q["exc"]["cic"][0] > 0,
          "④ 변동성 중립 고르기 보정 하단>0": q["neu"]["cic"][0] > 0, "⑤ 비용 뒤 손익>0": q["net"]["mean"] > 0, "⑥ 앞·뒤반 모두(①>0.50·③>0)": min(hf(d["auc"])) > .5 and min(hf(exc)) > 0,
          "⑦ 두 시장 모두(①>0.50·③>0)": all(np.nanmean(v["auc"]) > .5 and np.nanmean(v["exc"]) > 0 for v in mk.values()), "⑧ 40일 보유 초과>0": q["h40"]["mean"] > 0}
    dn = {"①≤0.50": q["auc"]["mean"] <= .5, "G−B5≤0": q["d5"]["mean"] <= 0, "초과≤0": q["exc"]["mean"] <= 0, "변동성 중립≤0": q["neu"]["mean"] <= 0, "초과 앞·뒤반 부호 반전": hf(exc)[0] * hf(exc)[1] < 0}
    small = q["exc"]["cic"][1] < PRACT or q["d5"]["cic"][1] < PRACT_AUC
    return dict(d=d, q=q, mk=mk, up=up, dn=dn, small=small, vr=vr, top=t)


def verdict(up, dn, small):
    if any(dn.values()):
        return "닫음(효과 작음)" if small else "채택 안 함(못 가림 · 같은 자료로 재시도 안 함)"
    return "기움" if all(up.values()) else "보류"


def meta(E, s, days, h1, base, bins, col="h40"):
    """바구니 base 에서 점수 상위 절반만 남긴 이득과 견줄 단순 필터."""
    B = E[base].reset_index(drop=True); B["lo_vol"] = -B.vol60; B["lo_amt"] = -B.amt20; A = B._all.values
    B["vb"] = np.ceil(B.groupby("i").vol60.rank(pct=True) * bins).clip(1, bins).astype(int); al = perday(B, A, col, days)
    k = top_mask(B, s, .5); d = dict(all=al, keep=perday(B, k, col, days))
    d["lift"] = d["keep"] - al
    for nm, c in (("저변동 절반", "lo_vol"), ("한산한 절반", "lo_amt"), ("고변동 절반", "vol60")):
        d[nm] = perday(B, top_mask(B, c, .5), col, days) - al
    d["neu"] = perday(B, top_mask(B, s, .5, by=("i", "vb")), col, days) - al
    best = max(("저변동 절반", "한산한 절반"), key=lambda x: np.nanmean(d[x])); d["diff"] = d["lift"] - d[best]
    d["med"] = perday(B, k, col, days, "median") - perday(B, A, col, days, "median"); d["cut"] = perday(B, k, "h40c", days) - perday(B, A, "h40c", days)
    mk = [np.nanmean(perday(Z, top_mask(Z, s, .5), col, days) - perday(Z, Z._all.values, col, days)) for Z in (B[B.kosdaq == 0].reset_index(drop=True), B[B.kosdaq == 1].reset_index(drop=True))]
    q = {x: ser_ci(v) for x, v in d.items()}; f = (np.nanmean(d["lift"][h1]), np.nanmean(d["lift"][~h1]))
    up = {"이득 보정 하단>0": q["lift"]["cic"][0] > 0, "앞·뒤반 모두 양": min(f) > 0, "두 시장 모두 양": min(mk) > 0, "나은 단순 필터보다 나음(보정 하단>0)": q["diff"]["cic"][0] > 0, "변동성 중립 이득 보정 하단>0": q["neu"]["cic"][0] > 0}
    dn = {"이득≤0": q["lift"]["mean"] <= 0, "나은 단순 필터보다 못함": q["diff"]["mean"] <= 0, "앞·뒤반 부호 반전": f[0] * f[1] < 0}
    return dict(d=d, q=q, mk=mk, f=f, best=best, up=up, dn=dn, small=q["lift"]["cic"][1] < PRACT, n=len(B) / len(days), auc=np.nanmean(day_auc(B, s, days, None)),
                vk=B.vol60[k].mean(), va=B.vol60.mean(), ak=B.amt20[k].median() / 1e8, aa=B.amt20.median() / 1e8)


def run(cache, dates, dry=None):
    t0 = time.time(); lines = []; tag, ltag = "main", dry or "main"
    def p(s=""):
        print(s, flush=True); lines.append(str(s))
    X, Y = str(cache / "X_main.parquet"), str(cache / f"Y_{ltag}.parquet")
    specs = [("G", "gb", XALL, None), ("B3", "lr", B3, None), ("B5", "gb", B3, None)]
    if not dry:
        specs += [("B1", "lr", B1, None), ("B2", "lr", B2, None), ("B4", "lr", XALL, None), ("S4", "gb", [c for c in XALL if c not in MKT], None), ("S4b", "gb", X30, None), ("S5", "gb", XALL, GB_SHALLOW)]
    P, info = walk(X, Y, dates, specs)
    for nm in ("P1", "P2"):
        P["p_M" + nm[1]] = walk(X, Y, dates, [("M", "gb", XALL, None)], sub=nm)[0].p_M
    p(f"[{'가짜 — ' + dry if dry else '타깃 결합'}] 예측 {len(P):,}행 · {time.time()-t0:.0f}s"); p("구간 · 학습 행 · 학습 날 · 학습 마지막 신호 → 라벨 끝 + 엠바고 40 < 시험 첫 신호 · 시험 행")
    for nm, n, nd, last, first, nt in info:
        assert last + H + EMB < first
        p(f"  {nm} · {n:,} · {nd} · {dates[last]} → {dates[last+H+EMB]} < {dates[first]} · {nt:,}")
    E = frame(cache, tag, ltag, P); days = np.array(sorted(E.i.unique())); dd = np.array(dates)[days]; h1 = dd < HALF; A = E._all.values
    if not dry:
        E.to_parquet(cache / "E.parquet")
    R = axis1(E, days, h1); t = R["top"]; hf = lambda x, m=100: f"{m*np.nanmean(x[h1]):+.2f}/{m*np.nanmean(x[~h1]):+.2f}"
    p(f"시험 신호일 {len(days)} ({dd[0]}~{dd[-1]}) · 앞 {h1.sum()} · 뒤 {(~h1).sum()} · 후보 {len(E):,} · 못 산 것 {E.nofill.sum()} · 점프 제외 {E.jump.sum()} · 끝내 못 판 것 {E.stale.sum()}(상위 10% 안 {E.stale[t].sum()}) · 하한가 잠김 {E.lock.sum()} · 같은 날 둘 다 {E.both.sum()}")
    p(f"기저(날 평균): +15 먼저 {100*np.nanmean(perday(E,A,'yy',days)):.1f}%(만료 제외) · {100*np.nanmean(perday(E,A,'win',days)):.1f}%(만료 포함) · 만료 {100*(1-np.nanmean(perday(E,A,'dec',days))):.1f}% · 후보 평균 손익 {fmt(ser_ci(perday(E,A,'net',days)),100)}% · 40일 보유 {fmt(ser_ci(perday(E,A,'h40',days)),100)}%")
    p("\n[1] 분류 — ①은 변동성 층화 날짜 안 AUROC(같은 날·같은 변동 10분위 안의 짝). 보통 AUROC 의 0.50 은 '능력 없음'의 값이 아니다(만료를 빼면 변동성만으로도 0.50 을 넘는다)")
    e = E[E.yy.notna()]; b0 = (e.p_B0 - e.yy) ** 2; names = [m for m in ("G", "B5", "B4", "B3", "B2", "B1", "S4", "S4b", "S5") if "p_" + m in E]
    KO = {"G": "나무 28", "B5": "나무(변동성+모멘텀)", "B4": "로지스틱 28", "B3": "로지스틱(변동성+모멘텀)", "B2": "모멘텀만", "B1": "변동성만", "S4": "S4 시장 특성 뺌", "S4b": "S4b 시장 구분 넣음", "S5": "S5 얕은 나무"}
    for m in names:
        s = "p_" + m; po, pc = pooled(E, s, days); a = day_auc(E, s, days, None); st = day_auc(E, s, days); bb = (e[s] - e.yy) ** 2
        Z = pd.DataFrame({"i": e.i, "m": bb, "b": b0}).groupby("i").sum().reindex(days).values; q = boot(Z, lambda S: 100 * (1 - S[:, 0] / S[:, 1]), 95)
        p(f"  {m:3s} {KO[m]}: 합친 {po:.4f} [{pc[0]:.4f}, {pc[1]:.4f}] · 날짜 안 {np.nanmean(a):.4f} · 층화 {fmt(ser_ci(st),1,4)} · 앞/뒤 {hf(st,1)[1:]} · Brier {bb.mean():.5f}(B0 {b0.mean():.5f}) 개선 {100*(1-bb.sum()/b0.sum()):+.2f}% [{q[0]:+.2f}, {q[1]:+.2f}]")
    p(f"  층화 AUROC 차: G − B3 {fmt(R['q']['d3'],1,4)} · G − B5 {fmt(R['q']['d5'],1,4)}" + ("" if dry else f" · G − B4 {fmt(ser_ci(R['d']['auc']-day_auc(E,'p_B4',days)),1,4)}"))
    p("\n[2] 상위 고르기 — 날마다 · 먼저 도달 손익(0.35% 뒤 %) · 초과 = 같은 날 후보 전체 대비 · 보유40 = 진입 같고 40거래일째 청산"); tab = []
    for m in names:
        for lab, kw in (("10%", dict(frac=.10)), ("20%", dict(frac=.20)), ("시장별 10종목", dict(k=10, by=("i", "kosdaq")))):
            if lab != "10%" and m[0] == "S":
                continue
            z = top_mask(E, "p_" + m, **kw); c = {k: perday(E, z, k, days) for k in ("yy", "win", "dec", "net", "h40", "h40c")}; b = {k: perday(E, A, k, days) for k in c}
            x = ser_ci(c["net"] - b["net"]); h = ser_ci(c["h40"] - b["h40"]); md = perday(E, z, "h40", days, "median") - perday(E, A, "h40", days, "median"); n = ser_ci(c["net"])
            mt, nm_ = matched(E, z, "net", ["i", "kosdaq", "v5"], days)
            p(f"  {m:3s} {lab:9s} 적중 {100*np.nanmean(c['yy']):.1f}%(기저 {100*np.nanmean(b['yy']):.1f}) · 만료 포함 {100*np.nanmean(c['win']):.1f}%({100*np.nanmean(b['win']):.1f}) · 만료 {100*(1-np.nanmean(c['dec'])):.1f}% · 손익 {fmt(n,100)} · 초과 {fmt(x,100)} · 앞/뒤 {hf(c['net']-b['net'])} · 보유40 초과 {fmt(h,100)} · 보유40 중앙값 초과 {100*np.nanmean(md):+.2f} · +100% 자른 초과 {100*np.nanmean(c['h40c']-b['h40c']):+.2f} · 옛 짝(5분위) {100*np.nanmean(mt):+.2f}(짝 없음 {100*nm_:.0f}%) · 변동순위 {E.vol60_rk[z].mean():.2f} · 거래대금 중앙 {E.amt20[z].median()/1e8:.0f}억")
            tab.append({"모형": m, "묶음": lab, "적중_만료제외": np.nanmean(c["yy"]), "기저_만료제외": np.nanmean(b["yy"]), "적중_만료포함": np.nanmean(c["win"]), "기저_만료포함": np.nanmean(b["win"]), "손익": n["mean"], "손익_하95": n["ci95"][0], "손익_상95": n["ci95"][1], "초과": x["mean"], "초과_하95": x["ci95"][0], "초과_상95": x["ci95"][1], "초과_하보정": x["cic"][0], "초과_상보정": x["cic"][1],
                        "초과_앞": np.nanmean((c["net"] - b["net"])[h1]), "초과_뒤": np.nanmean((c["net"] - b["net"])[~h1]), "보유40초과": h["mean"], "보유40초과_하95": h["ci95"][0], "보유40초과_상95": h["ci95"][1], "보유40중앙값초과": np.nanmean(md), "변동순위": E.vol60_rk[z].mean()})
    p("  변동성 중립 고르기(④ — 날 × 시장 × 변동 10등분 칸마다 상위 10% − 같은 칸 나머지):")
    for m in names:
        x, vr = neutral(E, "p_" + m, days); xh, _ = neutral(E, "p_" + m, days, "h40"); p(f"    {m:3s} 먼저 도달 {fmt(ser_ci(x),100)} · 앞/뒤 {hf(x)} · 보유40 {fmt(ser_ci(xh),100)} · 뽑힌 쪽 변동/짝 변동 {vr:.2f}")
    p("\n[3] 나눠 보기 — G 상위 10%(시장은 그 시장 안에서 다시 상위 10% · 시장 구분은 현재 상장 기준)")
    for nm, v in R["mk"].items():
        q = {k: ser_ci(x) for k, x in v.items()}
        p(f"  {nm} 층화 AUROC {fmt(q['auc'],1,4)}(B5 {q['b5']['mean']:.4f} · 날 {q['auc']['n']}) 앞/뒤 {hf(v['auc'],1)[1:]} · 손익 {fmt(q['net'],100)} · 초과 {fmt(q['exc'],100)} 앞/뒤 {hf(v['exc'])} · 변동성 중립 {fmt(q['neu'],100)} 앞/뒤 {hf(v['neu'])}")
    yr = np.array([x[:4] for x in dd]); cell = np.array([tenyr.CELL4.get(tenyr.cell6(x)) for x in E.groupby("i").ks20.first().reindex(days).values * 100]); D = R["d"]
    for nm, lab in (("연도", yr), ("코스피 20일 칸", cell)):
        for u in sorted(set(lab)):
            z = lab == u; p(f"  {nm} {u}: 날 {z.sum()} · 층화 AUROC {np.nanmean(D['auc'][z]):.4f} · 손익 {100*np.nanmean(D['net'][z]):+.2f} · 초과 {100*np.nanmean(D['exc'][z]):+.2f} · 변동성 중립 {100*np.nanmean(D['neu'][z]):+.2f} · 보유40 초과 {100*np.nanmean(D['h40'][z]):+.2f}")
    p("\n[4] 메타필터 — 바구니에서 확률 상위 절반만 남김(이득 = 남긴 절반 − 바구니 전체 %p)")
    BK = {"P1 과매도 대리": ((E.r20_rk <= .20).values, "p_M1", 5), "P2 저변동 코어 대리": ((E.vol60_rk <= .30).values, "p_M2", 3)}; MT = {}
    for nm, (bs, s, nb) in BK.items():
        for col, cl in (("h40", "40일 보유(주)"), ("net", "먼저 도달")):
            for s2 in ((s, "p_G") if col == "h40" else (s,)):
                r = meta(E, s2, days, h1, bs, nb, col); q = r["q"]
                p(f"  {nm} · {cl} · {'2차 모형' if s2==s else 'S9 전체 모형 G'}: 하루 {r['n']:.0f}종목 · 바구니 {fmt(q['all'],100)} · 이득 {fmt(q['lift'],100)} · 앞/뒤 {100*r['f'][0]:+.2f}/{100*r['f'][1]:+.2f} · 코스피/코스닥 {100*r['mk'][0]:+.2f}/{100*r['mk'][1]:+.2f} · 변동성 중립 이득 {fmt(q['neu'],100)}")
                p(f"      단순 필터 이득: 저변동 {fmt(q['저변동 절반'],100)} · 한산한 {fmt(q['한산한 절반'],100)} · 고변동 {100*q['고변동 절반']['mean']:+.2f} · 나은 쪽({r['best']}) 대비 {fmt(q['diff'],100)} · 중앙값 이득 {100*q['med']['mean']:+.2f} · +100% 자른 이득 {100*q['cut']['mean']:+.2f} · 날짜 안 AUROC {r['auc']:.4f} · 변동 남김/전체 {100*r['vk']:.2f}/{100*r['va']:.2f}% · 거래대금 중앙 {r['ak']:.0f}/{r['aa']:.0f}억")
                if s2 == s and col == "h40":
                    MT[nm] = r
    p("\n[5] 공통 잣대 — 40일 보유 · 0.35% 뒤 · 같은 날 후보 전체 대비 %p"); al = perday(E, A, "h40", days); cm = {"(가) 독립: G 상위 10%": perday(E, t, "h40", days) - al}
    for nm, r in MT.items():
        cm[f"{nm} 그대로"] = r["d"]["all"] - al; cm[f"{nm} + 2차 모형 절반"] = r["d"]["keep"] - al; cm[f"{nm} + 저변동 절반"] = r["d"]["all"] + r["d"]["저변동 절반"] - al; cm[f"{nm} + 한산한 절반"] = r["d"]["all"] + r["d"]["한산한 절반"] - al
    for k, v in cm.items():
        p(f"  {k}: {fmt(ser_ci(v),100)} · 앞/뒤 {hf(v)}")
    for nm in MT:
        p(f"  짝 차이 (가) − {nm} 2차 모형 절반: {fmt(ser_ci(cm['(가) 독립: G 상위 10%']-cm[nm+' + 2차 모형 절반']),100)}")
    p("\n[6] 라벨" + (" (가짜 — 뜻 없음)" if dry else "")); R11, R13 = axis1(outcome(E, stale=-1.0), days, h1), axis1(outcome(E, both1=True), days, h1)
    up = dict(R["up"]); up["⑨ S11·S13 에서도 ②~④ 점추정>0"] = all(min(z["q"][k]["mean"] for k in ("d5", "exc", "neu")) > 0 for z in (R11, R13)); lab = verdict(up, R["dn"], R["small"])
    if any(R["dn"].values()) and not any(R13["dn"].values()):
        lab = "보류(장중 순서에 달림)"
    p(f"  축 1 독립 전략: {lab} · 못 채운 기움 조건 {[k for k, v in up.items() if not v]} · 걸린 닫음 조건 {[k for k, v in R['dn'].items() if v]}")
    for nm, r in MT.items():
        p(f"  메타 {nm}: {verdict(r['up'], r['dn'], r['small'])} · 못 채운 기움 조건 {[k for k, v in r['up'].items() if not v]} · 걸린 닫음 조건 {[k for k, v in r['dn'].items() if v]}")
    if dry:
        return lines
    OUT.mkdir(exist_ok=True); pd.DataFrame(tab).to_csv(OUT / "top_table.csv", index=False, encoding="utf-8-sig", float_format="%.6f")
    DD = pd.DataFrame({"date": dd, "cell": cell, "base_net": perday(E, A, "net", days), "base_h40": al, **{"top10_" + k: v for k, v in D.items()}, **{f"{nm[:2]}_{k}": v for nm, r in MT.items() for k, v in r["d"].items()}}); DD.to_csv(OUT / "daily.csv", index=False, encoding="utf-8-sig", float_format="%.6f")
    p("\n[7] 감도(병기 — 라벨을 올리는 데 안 씀)")
    def sens(nm, E2, s="p_G"):
        dy = np.array(sorted(E2.i.unique())); z = top_mask(E2, s, .10); B = E2._all.values
        p(f"  {nm}: 층화 AUROC {fmt(ser_ci(day_auc(E2,s,dy)),1,4)} · 손익 {100*np.nanmean(perday(E2,z,'net',dy)):+.2f} · 초과 {fmt(ser_ci(perday(E2,z,'net',dy)-perday(E2,B,'net',dy)),100)} · 변동성 중립 {fmt(ser_ci(neutral(E2,s,dy)[0]),100)} · 보유40 초과 {fmt(ser_ci(perday(E2,z,'h40',dy)-perday(E2,B,'h40',dy)),100)}")
    G1 = [("G", "gb", XALL, None)]; w = lambda tg, lt, **k: frame(cache, tg, lt, walk(str(cache / f"X_{tg}.parquet"), str(cache / f"Y_{lt}.parquet"), dates, k.pop("sp", G1), **k)[0])
    sens("주", E); sens("S1 롤링 750일", w("main", "main", roll=ROLL)); sens("S2 t 종가 진입", w("main", "close")); sens("S3a 가격 하한 없음", w("noprice", "noprice")); sens("S3b 거래대금 하한 없음", w("noamt", "noamt"))
    sens("S4 시장 특성 뺌", E, "p_S4"); sens("S4b 시장 구분 둘 넣음", E, "p_S4b"); sens("S5 얕은 나무", E, "p_S5")
    E6 = w("main", "main", ycol="y01"); E6["yy"] = E6.win; sens("S6 만료 = 0 으로 학습·평가", E6)
    for c in (.005, .010):
        q = R["q"]["net"]; p(f"  S7 비용 {100*c:.1f}%: 상위 10% 손익 {100*(q['mean']+COST-c):+.2f} [{100*(q['ci95'][0]+COST-c):+.2f}, {100*(q['ci95'][1]+COST-c):+.2f}]")
    sens("S8 점프 안 뺌", outcome(E, jump_ok=True)); sens("S10 거래량 미사용(특성 둘·하한 뺌)", w("noamt", "noamt", sp=[("G", "gb", XNOV, None)]))
    sens("S11 끝내 못 판 것 −100%", outcome(E, stale=-1.0)); sens("S12 정지로 만료된 큰 손실을 0 으로", outcome(E, late0=True)); sens("S13 같은 날 둘 다 = 익절", outcome(E, both1=True))
    for c in (10, 30):
        sens(f"거래대금 ≥ {c}억", E[E.amt20 >= c * 1e8].reset_index(drop=True))
    p(f"\n끝 {time.time()-t0:.0f}s"); (OUT / "summary.txt").write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("cmd"); ap.add_argument("--cache", required=True); ap.add_argument("--mode", default="shuffle"); a = ap.parse_args()
    cache = Path(a.cache); cache.mkdir(parents=True, exist_ok=True); t0 = time.time()
    if a.cmd in ("build", "labels", "check"):
        D = load(); print(f"정리 유니버스 {len(D['tick'])}종목 · 날 {len(D['dates'])} · {D['dates'][0]}~{D['dates'][-1]} · 열이 밀려 뺀 종목 {D['bad']} · {time.time()-t0:.0f}s", flush=True)
    if a.cmd == "build":
        pd.Series(D["dates"]).to_csv(cache / "dates.csv", index=False)
        for tag, kw in (("main", {}), ("noprice", dict(price=False)), ("noamt", dict(liq=False))):
            F, ok = features(D, **kw); X = assemble(D, F, ok, grid(D)); X.to_parquet(cache / f"X_{tag}.parquet")
            n = X.groupby("i").size(); print(f"{tag}: 후보 {len(X):,}행 · 신호일 {len(n)} · 하루 {n.min()}/{n.median():.0f}/{n.max()} · 빈 특성 {int(X[X30].isna().sum().sum())} · 코스닥 {100*X.kosdaq.mean():.0f}% · {time.time()-t0:.0f}s", flush=True)
    elif a.cmd == "labels":
        for tag, src, entry in (("main", "main", "open"), ("close", "main", "close"), ("noprice", "noprice", "open"), ("noamt", "noamt", "open")):
            K = pd.read_parquet(cache / f"X_{src}.parquet", columns=["i", "tk"]); R = labels(D, K, entry); R["y01"] = np.where(R.gross.isna(), np.nan, (R.y == 1).astype(float))
            R.to_parquet(cache / f"Y_{tag}.parquet"); g = ~R.nofill & ~R.jump
            print(f"{tag}: {len(R):,}행 · 못 삼 {R.nofill.sum():,} · 점프 {R.jump.sum():,} · 1 {100*(R.y[g]==1).mean():.1f}% · 0 {100*(R.y[g]==0).mean():.1f}% · 만료 {100*R.y[g].isna().mean():.1f}% · 둘 다 {R.both.sum():,} · 정지 뒤 청산 {R.late.sum()} · 끝내 못 판 것 {R.stale.sum()} · 하한가 잠김 {R.lock.sum()} · {time.time()-t0:.0f}s", flush=True)
    elif a.cmd == "check":
        check(D, cache)
    elif a.cmd in ("dry", "join"):
        dates = pd.read_csv(cache / "dates.csv", dtype=str).iloc[:, 0].tolist(); OUT.mkdir(exist_ok=True)
        with open(OUT / "join_runs.log", "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.datetime.now().isoformat(timespec='seconds')} {a.cmd} {a.mode if a.cmd=='dry' else 'REAL'}\n")
        if a.cmd == "join":
            run(cache, dates); return
        rng = np.random.default_rng(12345); X = pd.read_parquet(cache / "X_main.parquet"); Y = pd.read_parquet(cache / "Y_main.parquet")
        perm = np.lexsort((rng.random(len(Y)), Y.i.values)); c = [k for k in Y if k not in ("i", "tk")]; Z = Y[c].iloc[perm].reset_index(drop=True); Y[c] = Z   # 두 방식 모두 진짜 짝을 먼저 끊는다
        if a.mode == "planted":
            pr = .42 + .10 * np.sign((X.r60_rk - .5) * (X.vol60_rk - .5)); u = rng.random(len(Y)) < pr
            Y["y"] = np.where(Y.y.isna(), np.nan, u.astype(float)); Y["gross"] = np.where(Y.gross.isna(), np.nan, np.where(Y.y == 1, UP, np.where(Y.y == 0, DN, 0.0))); Y["hold"] = Y.gross; Y["hold_all"] = Y.gross; Y["both"] = False
        Y.to_parquet(cache / f"Y_{a.mode}.parquet"); L = run(cache, dates, dry=a.mode); (OUT / f"dry_{a.mode}.txt").write_text("\n".join(L), encoding="utf-8")


def check(D, cache):
    rng = np.random.default_rng(3); X = pd.read_parquet(cache / "X_main.parquet"); g = np.array(sorted(X.i.unique())); worst = 0.0
    for i in sorted(rng.choice(g, 6, replace=False)):   # 절단 불변: t 뒤 자료를 지우고 다시 계산
        Z = {k: (v[:i + 1] if isinstance(v, np.ndarray) and v.ndim == 2 else v) for k, v in D.items()}; Z["dates"] = D["dates"][:i + 1]
        s = max(0, i - 520); Z = {k: (v[s:] if isinstance(v, np.ndarray) and v.ndim == 2 else v) for k, v in Z.items()}; Z["dates"] = Z["dates"][s:]
        Z["ks"] = D["ks"][D["ks"].index <= D["dates"][i]]; Z["kq"] = D["kq"][D["kq"].index <= D["dates"][i]]
        F, ok = features(Z); A = assemble(Z, F, ok, [i - s]); B = X[X.i == i].reset_index(drop=True)
        same = len(A) == len(B) and (A.tk.values == B.tk.values).all(); df = float(np.nanmax(np.abs(A[XALL].values - B[XALL].values))) if same else np.nan; worst = max(worst, df if same else 9)
        print(f"  절단 불변 {D['dates'][i]}: 후보 {len(A)}/{len(B)} 같음={same} · 특성 최대 차 {df:.2e}")
    print("절단 불변:", "통과" if worst < 1e-4 else "실패")
    Y = pd.read_parquet(cache / "Y_main.parquet"); s = pd.concat([Y.sample(3000, random_state=5), Y[Y.lock | Y.late | Y.stale | Y.both | Y.nofill]]); bad = 0; O, Hh, L, C, T = D["O"], D["H"], D["L"], D["C"], D["T"]
    for r in s.itertuples():
        i, k = r.i, r.tk
        if not T[i + 1, k]:
            bad += not r.nofill; continue
        E = O[i + 1, k]
        if O[i + 1, k] == Hh[i + 1, k] == L[i + 1, k] and E / C[i, k] >= 1.29:
            bad += not r.nofill; continue
        y = np.nan; ex = None; pcl = lambda d: [C[q, k] for q in range(d - 1, -1, -1) if C[q, k] == C[q, k]][0]
        can = lambda d: T[d, k] and not (O[d, k] == Hh[d, k] == L[d, k] and C[d, k] / pcl(d) - 1 <= -.29)
        def sell_after(d0):
            q = [d for d in range(d0 + 1, len(T)) if can(d)]; return O[q[0], k] if q else [C[d, k] for d in range(len(T) - 1, 0, -1) if C[d, k] == C[d, k]][0]
        for d in range(i + 1, i + 41):
            if not T[d, k]:
                continue
            if O[d, k] / E <= .9 + 1e-9: y, ex = 0, (O[d, k] if can(d) else sell_after(d)); break
            if O[d, k] / E >= 1.15 - 1e-9: y, ex = 1, O[d, k]; break
            if L[d, k] / E <= .9 + 1e-9: y, ex = 0, .9 * E; break
            if Hh[d, k] / E >= 1.15 - 1e-9: y, ex = 1, 1.15 * E; break
        if ex is None:
            e = i + 40
            ex = C[e, k] if can(e) else sell_after(e)
        bad += not ((y == r.y or (y != y and r.y != r.y)) and abs(ex / E - 1 - r.gross) < 1e-9)
    print(f"라벨 반복문 대조: 무작위 3,000 + 드문 경우(잠김·정지·둘 다·못 삼) 전부 = {len(s):,}건 중 불일치 {bad}")
    coverage()


if __name__ == "__main__":
    main()
