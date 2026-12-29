"""Independent recompute of plan A returns (DESIGN section 7). Prices date <= 20260911 only."""
import sqlite3, json, datetime as dt
import numpy as np, pandas as pd
from scipy import stats

D = "C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k-data/"
LAST = "20260911"
con = sqlite3.connect("file:" + D + "ohlcv.db?mode=ro", uri=True)
con.execute("PRAGMA query_only=ON")

FIN = ['금융', '은행', '증권', '보험', '캐피탈', '캐피털', '카드', '손해보험', '생명', '화재', '저축', '여신', '신탁',
       '리츠', 'REIT', '부동산투자', '스팩', 'SPAC']
rows = json.load(open(D + "listing_cache.json", encoding="utf-8"))["rows"]
name = {str(r["code"]).zfill(6): (r["name"] or "") for r in rows}

def nonfin(t):
    n = name.get(t, "")
    return t not in ('055550', '001450') and not any((k in n.upper()) if k in ('REIT', 'SPAC') else (k in n) for k in FIN)

dates = [d for (d,) in con.execute("select distinct date from daily_ohlcv where date<=? order by date", (LAST,))]
N = len(dates); di = {d: i for i, d in enumerate(dates)}
assert dates[-1] <= LAST
tm = [t for (t,) in con.execute("select distinct ticker from daily_ohlcv where date<=?", (LAST,))]
tx = [t for (t,) in con.execute("select distinct ticker from daily_ohlcv_extra where date<=?", (LAST,))]
sm = set(tm)
src = {t: "daily_ohlcv" for t in tm}
src.update({t: "daily_ohlcv_extra" for t in tx if t not in sm})
tick = sorted(src); M = len(tick)
print("dates", N, dates[0], dates[-1], "tickers", M, "main", len(tm), "extra added", M - len(tm))
C, H, L, V, S, X = (np.full((N, M), np.nan) for _ in range(6))
mkt = []
for j, t in enumerate(tick):
    q = con.execute(f"select date,close,high,low,volume,shares,is_suspended,market from {src[t]} where ticker=? and date<=? order by date", (t, LAST)).fetchall()
    q = [r for r in q if r[0] in di]
    ix = [di[r[0]] for r in q]
    a = np.array([r[1:7] for r in q], dtype=float).reshape(-1, 6)
    C[ix, j], H[ix, j], L[ix, j], V[ix, j], S[ix, j], X[ix, j] = a.T
    mkt.append(q[-1][7] if q else "?")
print("market raw", pd.Series(mkt).value_counts(dropna=False).to_dict())
mk = np.array([{"KOSDAQ GLOBAL": "KOSDAQ"}.get(m, m) for m in mkt])
print("close<=0 cells", int((C <= 0).sum()))
C[C <= 0] = np.nan
X = np.nan_to_num(X, nan=0.0)
common = np.array([t.endswith("0") for t in tick])
nf = np.array([nonfin(t) for t in tick])
print("common ending0", common.sum(), "common&nonfin", (common & nf).sum(),
      "common without name in cache", sum(1 for t in tick if t.endswith("0") and t not in name))

df = lambda a: pd.DataFrame(a)
r = df(C).pct_change(fill_method=None)
rv21 = r.rolling(21, min_periods=8).std().values
flat63 = (r.abs() < 1e-9).rolling(63, min_periods=20).mean().values
jump21 = r.abs().rolling(21, min_periods=5).max().values
to20 = df(V / np.where(S > 0, S, np.nan)).rolling(20, min_periods=10).mean().values
amt21 = df(C * V).rolling(21, min_periods=10).mean().values
CF = df(C).ffill().values

anchors = [i for i in range(252, N, 5) if i + 1 + 40 <= N - 1]
print("anchors", len(anchors), dates[anchors[0]], dates[anchors[-1]], "last exit", dates[anchors[-1] + 41])

def oversold(j, i):
    lo = (dt.datetime.strptime(dates[i], "%Y%m%d") - dt.timedelta(days=400)).strftime("%Y%m%d")
    a = int(np.searchsorted(dates, lo))
    ok = (X[a:i + 1, j] == 0) & ~np.isnan(C[a:i + 1, j])
    c = C[a:i + 1, j][ok]; h = H[a:i + 1, j][ok]; l = L[a:i + 1, j][ok]; v = V[a:i + 1, j][ok]
    if len(c) < 50:
        return np.nan
    p = c[-1]; s = 0.0
    d = np.diff(c[-15:]); g = np.where(d > 0, d, 0).mean(); ls = np.where(d < 0, -d, 0).mean()
    if ls > 0:
        rsi = round(100 - 100 / (1 + g / ls), 1); s += max(0, min(30, (50 - rsi) * 1.5))
    m = c[-20:].mean(); sd = c[-20:].std(ddof=1); rg = 4 * sd
    bb = round((p - (m - 2 * sd)) / rg * 100, 1) if rg > 0 else 50
    s += max(0, min(20, (50 - bb) * 0.4))
    hi = h[-252:].max(); dd = round((p - hi) / hi * 100, 1); s += max(0, min(20, abs(dd) * 0.4))
    r1 = round((p / c[-22] - 1) * 100, 1)
    if r1 < 0: s += min(15, abs(r1) * 0.5)
    vm = v[-20:].mean()
    if vm > 0:
        vr = round(v[-1] / vm, 2)
        if vr > 1: s += min(10, (vr - 1) * 5)
    h14, l14 = h[-14:].max(), l[-14:].min()
    if h14 > l14:
        st = round(100 * (p - l14) / (h14 - l14), 1); s += max(0, min(5, (30 - st) * 0.25))
    return round(s, 1)

tk = np.array(tick)
def score(ix, i):
    a = pd.Series(rv21[i, ix]).rank(pct=True, ascending=False)
    b = pd.Series(to20[i, ix]).rank(pct=True, ascending=False).fillna(0.5)
    return (a + b).values

def top10(ix, s):
    o = np.lexsort((tk[ix], -np.round(s, 12)))
    return ix[o[:10]]

nobuy = nosell = 0
def fwd(ix, i, h, count=False):
    global nobuy, nosell
    e = C[i + 1, ix]
    if count:
        nobuy += int(np.isnan(e).sum()); nosell += int((~np.isnan(e) & np.isnan(C[i + 1 + h, ix])).sum())
    return (CF[i + 1 + h, ix] / e - 1) * 100

out = []; short = 0
for i in anchors:
    U1 = common & nf & (C[i] >= 1000) & (V[i] > 0) & (X[i] == 0)
    U2g = U1 & (amt21[i] >= 5e8) & (rv21[i] >= 0.003) & (flat63[i] <= 0.5) & (jump21[i] <= 0.30)
    rec = dict(i=i, d=dates[i], n1=int(U1.sum()), n2g=int(U2g.sum()))
    acc = {}
    for m in ("KOSPI", "KOSDAQ"):
        u1 = np.where(U1 & (mk == m))[0]; u = np.where(U2g & (mk == m))[0]
        os_ = np.array([oversold(j, i) for j in u])
        door = (os_ >= 40) & (os_ < 70)
        s = score(u, i); ud = u[door]; sd = score(ud, i)
        nb = top10(u, s); ib = top10(ud, sd)
        short += len(ib) < 10
        ew = np.nanmean(fwd(u1, i, 40))
        a = np.nanmean(fwd(nb, i, 40, True)); b = np.nanmean(fwd(ib, i, 40, True))
        f20 = fwd(u, i, 20); k = ~np.isnan(f20)
        rho = lambda q, w: stats.spearmanr(q, w)[0]
        lo = k & (os_ < 40)
        dk = k[door]
        for key, val in dict(no=a, ind=b, ex_no=a - ew - 0.5, ex_in=b - ew - 0.5, ic_all=rho(s[k], f20[k]),
                             ic_in=rho(sd[dk], f20[door][dk]), ic_in_fullrank=rho(s[k & door], f20[k & door]),
                             ic_lt40=rho(s[lo], f20[lo]), ic_lt40_rerank=rho(score(u[os_ < 40], i)[k[os_ < 40]], f20[lo]),
                             n_in=len(ud), n_lt40=int((os_ < 40).sum()), n_osnan=int(np.isnan(os_).sum()),
                             ov=len(set(nb) & set(ib)), nb_in=int(np.isin(nb, ud).sum())).items():
            acc.setdefault(key, []).append(val)
    rec.update({k_: (np.sum(v) if k_ in ("n_in", "n_lt40", "n_osnan", "ov", "nb_in") else np.mean(v)) for k_, v in acc.items()})
    rec["diff"] = rec["no"] - rec["ind"]
    out.append(rec)
R = pd.DataFrame(out); R["co"] = (R.i - 252) // 40
print("cohorts", R.co.nunique(), "anchors per cohort", R.groupby("co").size().tolist())
print("nobuy", nobuy, "nosell(ffill used)", nosell, "market-cells with <10 in-door names", short)
print("means n:", R[["n1", "n2g", "n_in", "n_lt40", "n_osnan", "ov", "nb_in"]].mean().round(2).to_dict())
def ci(x):
    n = len(x); m = x.mean(); h = stats.t.ppf(.975, n - 1) * x.std(ddof=1) / np.sqrt(n)
    return m, m - h, m + h
for c in ["diff", "no", "ind", "ex_no", "ex_in", "ic_all", "ic_in", "ic_in_fullrank", "ic_lt40", "ic_lt40_rerank"]:
    g = R.groupby("co")[c].mean()
    m, a, b = ci(g)
    print(f"{c:16s} anchor_mean {R[c].mean():+.4f} | cohort_mean {m:+.4f} CI [{a:+.4f}, {b:+.4f}] | cohorts>0 {int((g > 0).sum())}/{len(g)}")
g = R.groupby("co")["diff"].mean(); n = len(g)
print("primary halves: first", n // 2, round(g.iloc[:n // 2].mean(), 4), "second", n - n // 2, round(g.iloc[n // 2:].mean(), 4),
      "| if middle goes first:", round(g.iloc[:n - n // 2].mean(), 4), round(g.iloc[n - n // 2:].mean(), 4))
print("cohort diffs", g.round(2).tolist())
R.to_csv("C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/research/kr_outside_oversold_20261229/independent/i3_anchor_baskets.csv", index=False)

# survivorship evidence (dates only, no prices)
last = {t: con.execute(f"select min(date), max(date) from {src[t]} where ticker=?", (t,)).fetchone() for t in tick}
ls = pd.Series({t: v[1] for t, v in last.items()})
mainl = ls[[t for t in tick if src[t] == "daily_ohlcv"]]
print("main: last date per ticker, by month:", mainl.str[:6].value_counts().sort_index().to_dict())
print("extra: by month:", ls[[t for t in tick if src[t] != "daily_ohlcv"]].str[:6].value_counts().sort_index().to_dict())
print("main tickers with last date < 20260601:", int((mainl < "20260601").sum()), "| all src:", int((ls < "20260601").sum()))
print("earliest last dates:", ls.sort_values().head(5).to_dict())
print("events:", con.execute("select event, count(*), min(date), max(date) from universe_events group by event").fetchall())
print("tickers per date (main):", [(d, con.execute("select count(*) from daily_ohlcv where date=?", (d,)).fetchone()[0]) for d in (dates[0], dates[252], dates[500], dates[-1])])
