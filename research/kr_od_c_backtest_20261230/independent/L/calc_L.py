# -*- coding: utf-8 -*-
"""판 L(ohlcv_10y.db) 독립 재계산 — SPEC.md 만 보고 새로 씀. 읽기 전용 · date <= 20261103."""
import os
os.environ.setdefault("OMP_NUM_THREADS", "2")
import json, sqlite3, sys, time
from pathlib import Path
import numpy as np, pandas as pd
from numpy.lib.stride_tricks import sliding_window_view as swv
from scipy import stats
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO / "research"))
from lib.tenyr import _is_universe
DB = (REPO.parent / "dh-q7m3k-data" / "ohlcv_10y.db").as_posix()
CUT = "20261103"; COST = 0.23; BAD = {"084440"}
T0 = time.time()
def log(*a): print(f"[{time.time()-T0:5.1f}s]", *a, flush=True)

# ---------- 자료 ----------
con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
meta = pd.read_sql("SELECT ticker,name,market FROM meta", con).set_index("ticker")
days = [r[0] for r in con.execute("SELECT DISTINCT date FROM prices WHERE date<=? ORDER BY date", (CUT,))]
keep = sorted(t for t, n, m in zip(meta.index, meta.name.fillna(""), meta.market) if t not in BAD and _is_universe(t, m, n))
rows = con.execute("SELECT ticker,date,open,high,low,close,volume FROM prices WHERE date<=? AND close>0", (CUT,)).fetchall()
ti = {t: i for i, t in enumerate(keep)}; di = {d: i for i, d in enumerate(days)}
N, M = len(days), len(keep)
rows = [r for r in rows if r[0] in ti]
J = np.fromiter((ti[r[0]] for r in rows), int, len(rows)); I = np.fromiter((di[r[1]] for r in rows), int, len(rows))
def grid(k):
    a = np.full((N, M), np.nan); a[I, J] = np.fromiter((np.nan if r[k] is None else r[k] for r in rows), float, len(rows)); return a
H, L, C, V = grid(3), grid(4), grid(5), grid(6); del rows, I, J
idx = pd.read_sql("SELECT series,date,close FROM index_daily WHERE date<=? AND series IN ('KOSPI','KOSDAQ')", con, params=(CUT,)).pivot(index="date", columns="series", values="close")
con.close()
assert max(days) <= CUT and idx.index.max() <= CUT
miss_idx = int(idx.reindex(days).isna().any(axis=1).sum())
IX = idx.reindex(days)[["KOSPI", "KOSDAQ"]].values
mk = np.array([0 if meta.market[t] == "KOSPI" else 1 for t in keep])
alive = ~np.isnan(C)
gap = 0
for j in range(M):
    w = np.flatnonzero(alive[:, j])
    if len(w): gap += (w[-1] - w[0] + 1) - len(w)
log("종목", M, "날", N, days[0], days[-1], "지수 빈 날", miss_idx, "상장 중 빈 칸", gap)

# ---------- 재료 ----------
prev = np.vstack([np.full((1, M), np.nan), C[:-1]])
r = C / prev - 1
Cf = pd.DataFrame(C).ffill().values                        # 직전 종가로 메움
rf = np.vstack([np.full((1, M), np.nan), Cf[1:] / Cf[:-1] - 1])
R = lambda a, w, m: pd.DataFrame(a).rolling(w, min_periods=m)
amt = C * V
amt21 = R(amt, 21, 10).mean().values
rv21 = R(r, 21, 8).std().values
flat63 = R(np.where(np.isnan(r), np.nan, (np.abs(r) < 1e-9).astype(float)), 63, 20).mean().values
jump21 = R(np.abs(r), 21, 5).max().values
lr = np.log1p(r)
s1, s2 = R(lr, 60, 60).sum().values, R(np.abs(lr), 60, 60).sum().values
with np.errstate(all="ignore"):
    er60 = np.where(s2 > 1e-12, s1 / s2, np.nan)
    amtx = R(amt, 20, 10).mean().values / R(amt, 120, 60).mean().values
    sma20d = C / R(C, 20, 20).mean().values - 1
amtx[~np.isfinite(amtx)] = np.nan
log("재료")

# ---------- 과매도 (정지 행 삭제 후) ----------
dnum = pd.to_datetime(pd.Series(days)).values.astype("datetime64[D]").astype(int)
def pad(x, w, f):                                          # 뒤로 w 칸 창에 f, 앞은 nan
    out = np.full(len(x), np.nan)
    if len(x) >= w: out[w-1:] = f(swv(x, w))
    return out
OS = np.full((N, M), np.nan)
np.seterr(all="ignore")
for j in range(M):
    k = np.flatnonzero((V[:, j] > 0) & alive[:, j])
    if len(k) < 50: continue
    c, h, l, v, d = C[k, j], H[k, j], L[k, j], V[k, j], dnum[k]
    n = len(k); pos = np.arange(n)
    st = np.searchsorted(d, d - 400)                       # 400일 창 첫 행
    cnt = pos - st + 1
    df = np.r_[np.nan, np.diff(c)]
    up = np.where(df > 0, df, 0.0); dn = np.where(df < 0, -df, 0.0)
    g = pad(up, 14, lambda a: a.mean(1)); b = pad(dn, 14, lambda a: a.mean(1))
    rsi = np.where(b > 0, 100 - 100 / (1 + g / np.where(b > 0, b, 1)), np.nan)
    m20 = pad(c, 20, lambda a: a.mean(1)); sd = pad(c, 20, lambda a: a.std(1, ddof=1))
    ub, lb = m20 + 2 * sd, m20 - 2 * sd
    bb = np.where(ub - lb > 0, (c - lb) / np.where(ub - lb > 0, ub - lb, 1) * 100, 50)
    lo, hi = pad(l, 14, lambda a: a.min(1)), pad(h, 14, lambda a: a.max(1))
    sto = np.where(hi - lo != 0, 100 * (c - lo) / np.where(hi - lo != 0, hi - lo, 1), np.nan)
    hp = np.r_[np.full(251, -np.inf), h]
    W = swv(hp, 252).copy()                                # 최근 252행
    first = np.maximum(st, pos - 251)
    if (first > pos - 251).any():
        q = first > np.maximum(pos - 251, 0)
        for p in np.flatnonzero(q): W[p, :251 - (p - first[p])] = -np.inf
    h52 = W.max(1)
    dd = (c - h52) / h52 * 100
    r1m = np.r_[np.full(21, np.nan), (c[21:] / c[:-21] - 1) * 100]
    vm = pad(v, 20, lambda a: a.mean(1)); vr = np.where(vm > 0, v / vm, np.nan)
    rsi, bb, dd, r1m, sto, vr = np.round(rsi, 1), np.round(bb, 1), np.round(dd, 1), np.round(r1m, 1), np.round(sto, 1), np.round(vr, 2)
    z = lambda a: np.where(np.isnan(a), 0.0, a)
    s = z(np.clip((50 - rsi) * 1.5, 0, 30)) + z(np.clip((50 - bb) * 0.4, 0, 20)) + z(np.clip(np.abs(dd) * 0.4, 0, 20))
    s = s + np.where(r1m < 0, np.minimum(15, np.abs(z(r1m)) * 0.5), 0) + np.where(vr > 1, np.minimum(10, (z(vr) - 1) * 5), 0)
    s = np.round(s + z(np.clip((30 - sto) * 0.25, 0, 5)), 1)
    OS[k, j] = np.where(cnt >= 50, s, np.nan)
log("과매도")

U1 = alive & (C >= 1000) & (V > 0)
COM = U1 & (OS < 40) & (amt21 >= 5e8) & (rv21 >= 0.003) & (flat63 <= 0.5) & (jump21 <= 0.30)
ODC = COM & (er60 > 0)

# ---------- 점수 · 상위 10 ----------
first = 252
S_od, S_er = np.full((N, M), np.nan), np.full((N, M), np.nan)
TOP = {"od": {}, "er": {}}
rk = stats.rankdata
def prank(x, high):                                        # 백분위 순위: 좋은 쪽이 1, 빈칸 nan
    o = np.full(len(x), np.nan); g = ~np.isnan(x)
    if g.any(): o[g] = rk(x[g] if high else -x[g]) / g.sum()
    return o
for t in range(first, N):
    for m in (0, 1):
        s = np.flatnonzero(ODC[t] & (mk == m))
        if not len(s): continue
        a = prank(er60[t, s], True)
        S_er[t, s] = a
        S_od[t, s] = a + np.nan_to_num(prank(amtx[t, s], False), nan=0.5) + np.nan_to_num(prank(sma20d[t, s], False), nan=0.5)
    for nm, S in (("od", S_od), ("er", S_er)):
        p = []
        for m in (0, 1):
            s = np.flatnonzero(ODC[t] & (mk == m))
            p.append(s[np.lexsort((s, -np.round(S[t, s], 10)))][:10])   # keep 은 코드순
        TOP[nm][t] = p
log("점수")

# ---------- 수익 ----------
buy = alive & (V > 0) & ~((H == L) & (r >= 0.29))
IC, BK = {}, {}
def fwdmax(a, w):                                          # out[t] = max(a[t+2..t+1+w])
    o = np.full((N, M), np.nan); rr = R(np.where(np.isnan(a), 0, a), w, w).max().values
    o[:N-1-w] = rr[1+w:]; return o
n_scope = [int(ODC[first:, mk == m].sum(1).min()) for m in (0, 1)]
for h in (10, 20, 40, 60):
    mx = fwdmax(np.abs(r), h); out = []
    for t in range(first, N - 1 - h):
        f = C[t+1+h] / C[t+1] - 1
        ok = ODC[t] & ~np.isnan(f) & (mx[t] <= 0.32); row = [t]
        for m in (0, 1):
            s = np.flatnonzero(ok & (mk == m))
            if len(s) < 20: row += [np.nan, np.nan]; continue
            y = rk(f[s]); row += [np.corrcoef(rk(np.round(S_od[t, s], 10)), y)[0, 1], np.corrcoef(rk(S_er[t, s]), y)[0, 1]]
        out.append(row)
    d = pd.DataFrame(out, columns=["t", "od_kospi", "er_kospi", "od_kosdaq", "er_kosdaq"])
    for x in ("od", "er"): d[x + "_avg"] = (d[x + "_kospi"] + d[x + "_kosdaq"]) / 2
    for k in ("kospi", "kosdaq", "avg"): d["diff_" + k] = d["od_" + k] - d["er_" + k]
    d["date"] = [days[i] for i in d.t]; IC[h] = d
log("순위 상관")
for h in (20, 40, 60):
    up = fwdmax(rf, h); out = []
    for t in range(first, N - 1 - h):
        g = np.where(buy[t+1] & ~(up[t] > 0.35), (Cf[t+1+h] / C[t+1] - 1) * 100, np.nan)
        row = dict(t=t, date=days[t])
        for m, mn in ((0, "kospi"), (1, "kosdaq")):
            for nm in ("od", "er"): row[f"{nm}_{mn}"] = np.nanmean(g[TOP[nm][t][m]]) if np.isfinite(g[TOP[nm][t][m]]).any() else np.nan
            row["mkt_" + mn] = np.nanmean(g[U1[t] & (mk == m)]); row["com_" + mn] = np.nanmean(g[COM[t] & (mk == m)])
            row["idx_" + mn] = (IX[t+1+h, m] / IX[t+1, m] - 1) * 100
            row["n_" + mn] = int(np.isfinite(g[TOP["od"][t][m]]).sum())
        out.append(row)
    d = pd.DataFrame(out)
    for x in ("od", "er", "mkt", "com", "idx"): d[x] = (d[x + "_kospi"] + d[x + "_kosdaq"]) / 2
    d["od_net"] = d.od - COST
    d["od_mkt_net"] = d.od_net - d.mkt; d["od_idx_net"] = d.od_net - d.idx
    d["od_com_gross"] = d.od - d.com; d["od_er"] = d.od - d.er
    d["er_net"] = d.er - COST; d["er_mkt_net"] = d.er_net - d.mkt
    BK[h] = d
log("바구니")

# ---------- 구간 ----------
rng = np.random.default_rng(20261230); B = 10000
def cis(x, dates):
    x = np.asarray(x, float); dates = np.asarray(dates); g = np.isfinite(x); x, dates = x[g], dates[g]; n = len(x)
    q = lambda a: [round(float(v), 4) for v in np.percentile(a, [2.5, 97.5])]
    iid = np.concatenate([x[rng.integers(0, n, (500, n))].mean(1) for _ in range(B // 500)])
    iso = pd.to_datetime(pd.Series(dates)).dt.isocalendar(); wk = (iso.year * 100 + iso.week).values
    u, inv = np.unique(wk, return_inverse=True); sm, ct = np.bincount(inv, x), np.bincount(inv)
    p = rng.integers(0, len(u), (B, len(u))); blk = sm[p].sum(1) / ct[p].sum(1)
    y = pd.Series(x).groupby([d[:4] for d in dates]).agg(["mean", "size"])
    use = y[y["size"] >= y["size"].max() / 4]; k = len(use); mu = use["mean"].mean(); se = use["mean"].std(ddof=1) / np.sqrt(k); tq = stats.t.ppf(.975, k - 1)
    return dict(mean=round(float(x.mean()), 4), n=n, n_weeks=len(u), iid95=q(iid), week95=q(blk), year_mean=round(float(mu), 4),
                year_t95=[round(float(mu - tq * se), 4), round(float(mu + tq * se), 4)], n_years=k, years_dropped=[i for i in y.index if i not in use.index],
                by_year={i: round(float(v), 4) for i, v in y["mean"].items()})
rd = lambda v: round(float(v), 4)
res = dict(panel="L", first_day=days[0], last_day=days[-1], first_signal=days[first], n_days=N, n_tickers=M, index_missing_days=miss_idx, gap_cells=int(gap), min_scope_kospi_kosdaq=n_scope)
res["ic"] = {f"h{h}": {**{k: rd(d[k].mean()) for k in d.columns if k not in ("t", "date")}, "anchors": int(d.od_avg.notna().sum()), "anchors_total": len(d),
                       "last_signal": d.date.iloc[-1]} for h, d in IC.items()}
cols = ["od_mkt_net", "od_idx_net", "od_com_gross", "od_er", "od_net", "er_net", "er_mkt_net", "mkt", "com", "idx"]
res["basket"] = {f"h{h}": {**{k: rd(d[k].mean()) for k in cols}, "anchors": int(d.od_net.notna().sum()), "last_signal": d.date.iloc[-1],
                           "avg_names": rd((d.n_kospi + d.n_kosdaq).mean())} for h, d in BK.items()}
res["retention"] = {}
for nm in ("od", "er"):
    sets = {t: set(np.concatenate(p).tolist()) for t, p in TOP[nm].items()}
    for k in (5, 20, 40):
        v = [len(sets[t] & sets[t+k]) / len(sets[t]) for t in range(first, N - k) if len(sets[t])]
        res["retention"][f"{nm}_{k}d"] = rd(np.mean(v)); res["retention"][f"{nm}_{k}d_n"] = len(v)
res["ci"] = {"ic_h20_od": cis(IC[20].od_avg, IC[20].date), "ic_h20_er": cis(IC[20].er_avg, IC[20].date), "ic_h20_diff": cis(IC[20].diff_avg, IC[20].date),
             "basket_h40_od_mkt_net": cis(BK[40].od_mkt_net, BK[40].date), "extra_basket_h40_od_er": cis(BK[40].od_er, BK[40].date)}
res["scope"] = dict(avg_U1=rd(U1[first:].sum(1).mean()), avg_common=rd(COM[first:].sum(1).mean()), avg_odc=rd(ODC[first:].sum(1).mean()))
(HERE / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
for h, d in IC.items(): d.drop(columns="t").to_csv(HERE / f"ic_h{h}.csv", index=False, float_format="%.6f")
for h, d in BK.items(): d.drop(columns="t").to_csv(HERE / f"basket_h{h}.csv", index=False, float_format="%.6f")
with open(HERE / "tops.csv", "w", encoding="utf-8", newline="\n") as f:
    f.write("date,kind,market,tickers\n")
    for nm in TOP:
        for t, p in TOP[nm].items():
            for m in (0, 1): f.write(f"{days[t]},{nm},{'kospi' if m == 0 else 'kosdaq'},{' '.join(keep[i] for i in p[m])}\n")
print(json.dumps(res, ensure_ascii=False, indent=1)); log("끝")
