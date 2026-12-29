# -*- coding: utf-8 -*-
"""판 S 독립 재계산 — SPEC.md 만 보고 작성. 읽기 전용, date<=20261103."""
import os
os.environ.setdefault("OMP_NUM_THREADS", "2")
import sys, json, time, sqlite3, pickle
from pathlib import Path
import numpy as np, pandas as pd
from scipy import stats
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
DATA = REPO.parent / "dh-q7m3k-data"
sys.path.insert(0, str(REPO / "research"))
from lib.tenyr import _is_universe
END = "20261103"; COST = 0.0023; START = 252; NB = 10000; SEED = 20261230
HS_IC = (10, 20, 40, 60); HS_B = (20, 40, 60)
STRICT50 = "--strict50" in sys.argv   # 민감도: 50행 미만이면 과매도 점수 자체를 없음으로
TAG = "_strict50" if STRICT50 else ""
T0 = time.time()
def log(*a): print(f"[{time.time()-T0:5.1f}s]", *a, flush=True)

def ro(p):
    c = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True); c.execute("PRAGMA query_only=ON"); return c

con = ro(DATA / "ohlcv.db")
px = pd.read_sql("SELECT ticker,date,open,high,low,close,volume,is_suspended,market FROM daily_ohlcv WHERE date<=? ORDER BY ticker,date", con, params=(END,))
idx = pd.read_sql("SELECT series,date,close FROM market_daily WHERE series IN ('KOSPI','KOSDAQ') AND date<=?", con, params=(END,)).pivot(index="date", columns="series", values="close")
con.close()
assert px.date.max() <= END
cal = np.array(sorted(px.date.unique()))
px = px[px.close > 0]
names = {r["code"]: r["name"] for r in json.load(open(DATA / "listing_cache.json", encoding="utf-8"))["rows"]}
c2 = ro(DATA / "ohlcv_10y.db"); m10 = dict(c2.execute("SELECT ticker,name FROM meta").fetchall()); c2.close()
mk = px.groupby("ticker").market.last()
tk = np.array(sorted(mk.index)); mk = mk.reindex(tk).values
src = [("cache" if t in names else "10y" if t in m10 else "none") for t in tk]
nm = [names.get(t) or m10.get(t) or "" for t in tk]
univ = np.array([bool(_is_universe(t, m, n)) for t, m, n in zip(tk, mk, nm)])
T, N = len(cal), len(tk)
di = np.searchsorted(cal, px.date.values); ti = np.searchsorted(tk, px.ticker.values)
def piv(col, dt=float):
    a = np.full((T, N), np.nan); a[di, ti] = px[col].values.astype(float); return a
C, H, L, O, V, SUS = (piv(c) for c in ("close", "high", "low", "open", "volume", "is_suspended"))
log("load", T, N, "names", pd.Series(src).value_counts().to_dict(), "univ", univ.sum())
Cdf = pd.DataFrame(C)
Cff = Cdf.ffill().values
interior_gap = int((np.isnan(C) & ~np.isnan(Cff) & ~np.isnan(Cdf.bfill().values)).sum())
R = np.full((T, N), np.nan); R[1:] = C[1:] / C[:-1] - 1
Rf = np.full((T, N), np.nan); Rf[1:] = Cff[1:] / Cff[:-1] - 1
D = pd.DataFrame
amt = C * V
roll = lambda a, w, mp: D(a).rolling(w, min_periods=mp)
amt21 = roll(amt, 21, 10).mean().values
rv21 = roll(R, 21, 8).std().values
fl = np.where(np.isnan(R), np.nan, (np.abs(R) < 1e-9).astype(float))
flat63 = roll(fl, 63, 20).mean().values
jump21 = roll(np.abs(R), 21, 5).max().values
lr = np.log1p(R)
num = roll(lr, 60, 60).sum().values; den = roll(np.abs(lr), 60, 60).sum().values
with np.errstate(all="ignore"):
    er60 = np.where(den > 1e-9, num / den, np.nan)
    amtx = roll(amt, 20, 10).mean().values / roll(amt, 120, 60).mean().values
    sma20d = C / roll(C, 20, 20).mean().values - 1
log("factors; interior gaps", interior_gap)

# --- 과매도 점수 (정지 행 지운 뒤 스크리너 식)
OS = np.full((T, N), np.nan)
live = px[(px.is_suspended == 0)]
dts = pd.to_datetime(live.date, format="%Y%m%d")
for t, g in live.assign(dt=dts).groupby("ticker", sort=True):
    j = np.searchsorted(tk, t)
    if not univ[j]: continue
    g = g.set_index("dt")
    c = g.close.astype(float); h = g.high.astype(float); l = g.low.astype(float); v = g.volume.astype(float)
    d = c.diff()
    gain = d.where(d > 0, 0).rolling(14).mean(); loss = (-d.where(d < 0, 0)).rolling(14).mean()
    rsi = (100 - 100 / (1 + gain / loss.replace(0, np.nan))).round(1).values
    mid = c.rolling(20).mean(); sd = c.rolling(20).std()
    up, lo = mid + 2 * sd, mid - 2 * sd; rg = up - lo
    bb = np.round(np.where(rg > 0, (c - lo) / rg.where(rg > 0) * 100, 50), 1)
    hi = np.minimum(h.rolling(252, min_periods=1).max().values, h.rolling("401D").max().values)
    cnt = np.minimum(h.rolling("401D").count().values, 252)
    dd = np.round((c.values - hi) / hi * 100, 1); dd = np.where(cnt >= 50, dd, np.nan)
    r1 = np.round((c / c.shift(21) - 1).values * 100, 1)
    ma = v.rolling(20).mean(); vr = np.round((v / ma.where(ma > 0)).values, 2)
    l14, h14 = l.rolling(14).min(), h.rolling(14).max()
    st = np.round((100 * (c - l14) / (h14 - l14).replace(0, np.nan)).values, 1)
    z = lambda x: np.where(np.isnan(x), 0.0, x)
    s = z(np.clip((50 - rsi) * 1.5, 0, 30)) + z(np.clip((50 - bb) * .4, 0, 20)) + z(np.clip(np.abs(dd) * .4, 0, 20))
    s = s + z(np.where(r1 < 0, np.minimum(15, np.abs(r1) * .5), 0)) + z(np.where(vr > 1, np.minimum(10, (vr - 1) * 5), 0)) + z(np.clip((30 - st) * .25, 0, 5))
    s = np.round(s, 1)
    if STRICT50: s = np.where(cnt >= 50, s, np.nan)
    OS[np.searchsorted(cal, g.date.values), j] = s
log("oversold done")

with np.errstate(invalid="ignore"):
    U1 = univ[None, :] & (C >= 1000) & (V > 0) & (SUS == 0)
    COM = U1 & (OS < 40) & (amt21 >= 5e8) & (rv21 >= .003) & (flat63 <= .5) & (jump21 <= .30)
    OD = COM & (er60 > 0)
MK = {"KOSPI": mk == "KOSPI", "KOSDAQ": mk == "KOSDAQ"}
SC = np.full((T, N), np.nan); SE = np.full((T, N), np.nan)
top = {"od": {}, "er": {}}
nanaux = 0
for t in range(START, T):
    for m, mm in MK.items():
        ix = np.flatnonzero(OD[t] & mm); n = len(ix)
        if n == 0: top["od"][t, m] = top["er"][t, m] = ix; continue
        pe = stats.rankdata(er60[t, ix]) / n
        def lowp(x):
            ok = ~np.isnan(x); o = np.full(n, .5); o[ok] = stats.rankdata(-x[ok]) / ok.sum(); return o
        a, b = amtx[t, ix], sma20d[t, ix]; nanaux += int(np.isnan(a).sum() + np.isnan(b).sum())
        sc = np.round(pe + lowp(a) + lowp(b), 12)
        SC[t, ix] = sc; SE[t, ix] = pe
        # ix 는 종목코드 오름차순 -> stable 정렬이 동점 처리
        top["od"][t, m] = ix[np.argsort(-sc, kind="stable")[:10]]
        top["er"][t, m] = ix[np.argsort(-pe, kind="stable")[:10]]
log("scores; aux NaN", nanaux)

# --- 순위 상관
absR = np.abs(R)
ic_rows = []
for h in HS_IC:
    for t in range(START, T - 1 - h):
        w = absR[t + 2:t + 2 + h]
        with np.errstate(all="ignore"):
            mj = np.where(np.isnan(w), -1, w).max(0)
        fr = C[t + 1 + h] / C[t + 1] - 1
        row = dict(h=h, t=t, date=cal[t])
        for m, mm in MK.items():
            ix = np.flatnonzero(OD[t] & mm & ~np.isnan(fr) & (mj <= .32))
            row[f"n_{m}"] = len(ix)
            if len(ix) >= 20:
                rr = stats.rankdata(fr[ix])
                for k, S in (("od", SC), ("er", SE)):
                    row[f"{k}_{m}"] = np.corrcoef(stats.rankdata(S[t, ix]), rr)[0, 1]
        ic_rows.append(row)
IC = pd.DataFrame(ic_rows)
for k in ("od", "er"): IC[k] = (IC[f"{k}_KOSPI"] + IC[f"{k}_KOSDAQ"]) / 2
for s in ("", "_KOSPI", "_KOSDAQ"): IC["d" + s] = IC["od" + s] - IC["er" + s]
log("ic")

# --- 바구니
IXC = idx.reindex(cal)
b_rows = []; diag = dict(od_slots=0, od_unbuyable=0, od_jump35=0, od_exit_ffill=0)
for h in HS_B:
    for t in range(START, T - 1 - h):
        e, x = t + 1, t + 1 + h
        with np.errstate(invalid="ignore"):
            buy = ~np.isnan(C[e]) & (V[e] > 0) & (SUS[e] == 0) & ~((H[e] == L[e]) & (R[e] >= .29))
            wj = np.where(np.isnan(Rf[e + 1:x + 1]), -1, Rf[e + 1:x + 1]).max(0) > .35
        ret = Cff[x] / C[e] - 1
        good = buy & ~wj
        row = dict(h=h, t=t, date=cal[t])
        for m, mm in MK.items():
            for k in ("od", "er"):
                ix = top[k][t, m]; g = ix[good[ix]]
                row[f"{k}_{m}"] = ret[g].mean() if len(g) else np.nan
                if k == "od":
                    diag["od_slots"] += len(ix); diag["od_unbuyable"] += int((~buy[ix]).sum())
                    diag["od_jump35"] += int((buy[ix] & wj[ix]).sum()); diag["od_exit_ffill"] += int(np.isnan(C[x, g]).sum())
            row[f"mkt_{m}"] = ret[U1[t] & mm & good].mean(); row[f"com_{m}"] = ret[COM[t] & mm & good].mean()
            row[f"idx_{m}"] = IXC[m].iloc[x] / IXC[m].iloc[e] - 1
        b_rows.append(row)
B = pd.DataFrame(b_rows)
for k in ("od", "er", "mkt", "com", "idx"): B[k] = (B[f"{k}_KOSPI"] + B[f"{k}_KOSDAQ"]) / 2
for s in ("", "_KOSPI", "_KOSDAQ"):
    B["od_net" + s] = B["od" + s] - COST
    B["od_mkt_net" + s] = B["od" + s] - COST - B["mkt" + s]
    B["od_idx_net" + s] = B["od" + s] - COST - B["idx" + s]
    B["od_com_gross" + s] = B["od" + s] - B["com" + s]
    B["od_er" + s] = B["od" + s] - B["er" + s]
log("basket", diag)

# --- 구간
def cis(v, dates):
    v = np.asarray(v, float); dates = np.array([str(d) for d in dates], dtype=object); ok = ~np.isnan(v); v, dates = v[ok], dates[ok]
    rng = np.random.default_rng(SEED); n = len(v)
    out = dict(mean=v.mean(), n=n)
    bs = np.array([v[rng.integers(0, n, n)].mean() for _ in range(NB)]); out["iid"] = np.percentile(bs, [2.5, 97.5]).tolist()
    iso = pd.to_datetime(dates, format="%Y%m%d").isocalendar(); wk = (iso.year.astype(int) * 100 + iso.week.astype(int)).values
    u, inv = np.unique(wk, return_inverse=True); s = np.bincount(inv, v); c = np.bincount(inv)
    p = rng.integers(0, len(u), (NB, len(u))); out["week"] = np.percentile(s[p].sum(1) / c[p].sum(1), [2.5, 97.5]).tolist(); out["n_weeks"] = len(u)
    g = pd.Series(v).groupby([d[:4] for d in dates]).agg(["mean", "size"])
    kept = g[g["size"] >= g["size"].max() / 4]; y = kept["mean"].values; k = len(y)
    out["by_year"] = {a: [float(b), int(c_)] for a, b, c_ in zip(g.index, g["mean"], g["size"])}; out["years_used"] = list(kept.index)
    hw = stats.t.ppf(.975, k - 1) * y.std(ddof=1) / np.sqrt(k); out["year_mean"] = y.mean(); out["year_t"] = [y.mean() - hw, y.mean() + hw]
    return out

res = dict(panel="S", cal=[cal[0], cal[-1], T], tickers=N, universe=int(univ.sum()), names=pd.Series(src).value_counts().to_dict(), interior_gaps=interior_gap, aux_nan=nanaux, basket_diag=diag, ic={}, basket={}, retention={}, ci={})
for h, g in IC.groupby("h"):
    res["ic"][f"h{h}"] = {"n": int(g.od.notna().sum()), "first": g.date.iloc[0], "last": g.date.iloc[-1], "avg_n_KOSPI": g.n_KOSPI.mean(), "avg_n_KOSDAQ": g.n_KOSDAQ.mean(),
        **{f"{a}{s}": g[a + s].mean() for a in ("od", "er", "d") for s in ("", "_KOSPI", "_KOSDAQ")}}
for h, g in B.groupby("h"):
    res["basket"][f"h{h}_pct"] = {"n": int(g.od.notna().sum()), "last": g.date.iloc[-1],
        **{f"{a}{s}": 100 * g[a + s].mean() for a in ("od_mkt_net", "od_idx_net", "od_com_gross", "od_er", "od_net") for s in ("", "_KOSPI", "_KOSDAQ")},
        **{a: 100 * g[a].mean() for a in ("mkt", "idx", "com", "er")}}
for k in (5, 20, 40):
    for a in ("od", "er"):
        f = []
        for t in range(START, T - k):
            s0 = np.concatenate([top[a][t, m] for m in MK]); s1 = np.concatenate([top[a][t + k, m] for m in MK])
            f.append(np.isin(s0, s1).mean())
        res["retention"][f"{a}_{k}d"] = float(np.mean(f)); res["retention"][f"n_{k}d"] = len(f)
g = IC[IC.h == 20]
res["ci"]["ic_h20_od"] = cis(g.od, g.date); res["ci"]["ic_h20_diff"] = cis(g.d, g.date)
g = B[B.h == 40]; res["ci"]["basket_h40_od_mkt_net_pct"] = cis(100 * g.od_mkt_net, g.date)
sizes = {k: [float(a[START:].sum(1).mean()), int(a[START:].sum(1).min())] for k, a in (("U1", U1), ("COM", COM), ("OD", OD))}
res["avg_min_size"] = sizes
rd = lambda o: {k: rd(v) for k, v in o.items()} if isinstance(o, dict) else [rd(v) for v in o] if isinstance(o, list) else round(float(o), 4) if isinstance(o, (float, np.floating)) else int(o) if isinstance(o, np.integer) else str(o) if isinstance(o, np.str_) else o
res = rd(res)
(HERE / f"result{TAG}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
if not STRICT50:
    IC.round(6).to_csv(HERE / "ic_anchors.csv", index=False); B.round(6).to_csv(HERE / "basket_anchors.csv", index=False)
    with open(Path(os.environ["SCR"]) / "S_state.pkl", "wb") as f: pickle.dump(dict(cal=cal, tk=tk, OS=OS, OD=OD, COM=COM, U1=U1, SC=SC, top=top), f)
log("done"); print(json.dumps(res, ensure_ascii=False, indent=1))
