# -*- coding: utf-8 -*-
"""독립 재계산 (Task 2 · 겹침·유지율). 가격은 2026-11-03 까지만 읽는다. 앞날 수익 없음."""
import sqlite3, json, sys, time, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
D = "C:/Users/SAMSUNG/Documents/GitHub/"
ODB, HDB = D + "dh-q7m3k-data/ohlcv.db", D + "dh-q7m3k/history.db"
END = "20261103"
FIN = ['금융', '은행', '증권', '보험', '캐피탈', '캐피털', '카드', '손해보험', '생명', '화재', '저축', '여신', '신탁', '리츠', 'REIT', '부동산투자', '스팩', 'SPAC']
T0 = time.time()

def ro(p):
    c = sqlite3.connect(f"file:{p}?mode=ro", uri=True); c.execute("PRAGMA query_only=ON"); return c

con = ro(ODB)
dates = [d for (d,) in con.execute("SELECT DISTINCT date FROM daily_ohlcv WHERE date<=? ORDER BY date", (END,))]
main_t = {t for (t,) in con.execute("SELECT DISTINCT ticker FROM daily_ohlcv")}
extra_t = {t for (t,) in con.execute("SELECT DISTINCT ticker FROM daily_ohlcv_extra")} - main_t
tick = sorted(t for t in main_t | extra_t if t.endswith("0"))
L = json.load(open(D + "dh-q7m3k-data/listing_cache.json", encoding="utf-8"))["rows"]
name = {str(r["code"]).zfill(6): str(r["name"]) for r in L}
noname = [t for t in tick if t not in name]
def okname(t):
    if t in ('055550', '001450'): return False
    n = name.get(t, "")
    return not any(k in (n.upper() if k in ("SPAC", "REIT") else n) for k in FIN)
tick = [t for t in tick if okname(t)]
di = {d: i for i, d in enumerate(dates)}; ti = {t: j for j, t in enumerate(tick)}
N, M = len(dates), len(tick)
cols = ["high", "low", "close", "volume", "shares", "is_suspended"]
A = {c: np.full((N, M), np.nan) for c in cols}
mkt = np.array([""] * M, dtype=object)
for tab in ("daily_ohlcv", "daily_ohlcv_extra"):
    cur = con.execute(f"SELECT ticker,date,{','.join(cols)},market FROM {tab} WHERE date<=? ORDER BY date", (END,))
    while True:
        ch = cur.fetchmany(200000)
        if not ch: break
        ch = [r for r in ch if r[0] in ti and r[1] in di and (tab == "daily_ohlcv" or r[0] in extra_t)]
        if not ch: continue
        ii = np.array([di[r[1]] for r in ch]); jj = np.array([ti[r[0]] for r in ch])
        for k, c in enumerate(cols):
            A[c][ii, jj] = np.array([np.nan if r[2 + k] is None else r[2 + k] for r in ch], float)
        for r, j in zip(ch, jj): mkt[j] = r[8]
        del ch
con.close()
mkt = np.array(["KOSDAQ" if m.startswith("KOSDAQ") else m for m in mkt], dtype=object)
C, V, S, SU = A["close"], A["volume"], A["shares"], np.nan_to_num(A["is_suspended"], nan=0.0)
print(f"calendar {N} {dates[0]}~{dates[-1]} · tickers {M} (extra only {len(extra_t)}) · no name in listing {len(noname)} · {time.time()-T0:.0f}s", flush=True)

anch = list(range(252, N, 5))
print("anchors", len(anch), dates[anch[0]], dates[anch[-1]])

# ---- 달력 격자 재료 ----
df = lambda x: pd.DataFrame(x)
c = df(C.copy()); c = c.where(c > 0); v = df(V); r = c.pct_change(fill_method=None); amt = c * v
roll = lambda x, w, m: x.rolling(w, min_periods=m)
F = {}
F["rv21"] = roll(r, 21, 8).std().values
F["to20"] = roll(v / df(S).where(df(S) > 0), 20, 10).mean().values
F["lv60"] = roll(r, 60, 30).std().values
F["lv63"] = roll(r, 63, 30).std().values
F["lv20"] = roll(r, 20, 10).std().values
F["nh252"] = (c / roll(c, 252, 120).max() - 1).values
F["mom12"] = (c.shift(21) / c.shift(252) - 1).values
mcap = (c * df(S)).values
F["big"] = np.log10(np.where(mcap > 0, mcap, np.nan))
F["amt20l"] = (roll(amt, 20, 10).mean() / 1e8).values
amt21 = roll(amt, 21, 21).mean().values
F["m126"] = (c.shift(21) / c.shift(126) - 1).values
lr = np.log(c).diff()
F["er60"] = (lr.rolling(60).sum() / lr.abs().rolling(60).sum().where(lambda x: x > 0)).values
F["amtr"] = (amt.rolling(20).mean() / amt.rolling(120).mean().where(lambda x: x > 0)).values
F["d20"] = (c / c.rolling(20).mean() - 1).values
flat63 = roll((r.abs() < 1e-9).where(r.notna()).astype(float), 63, 20).mean().values if False else roll((r.abs() < 1e-9).astype(float), 63, 20).mean().values
jump21 = roll(r.abs(), 21, 5).max().values
U1 = (C >= 1000) & (V > 0) & (SU == 0)
U2 = U1 & (amt21 >= 5e8)
U2g = U2 & (F["rv21"] >= 0.003) & (flat63 <= 0.5) & (jump21 <= 0.30)
del amt, lr
print(f"grid factors {time.time()-T0:.0f}s", flush=True)

# ---- 과매도 점수 (정지 행 제거 · 400달력일 창 · 반올림까지 그대로) ----
OS = np.full((N, M), np.nan); X = {k: np.full((N, M), np.nan) for k in ("s20", "r1m", "r1w", "vexp")}
dt = pd.to_datetime(pd.Series(dates), format="%Y%m%d").values
r1 = lambda x: np.round(x, 1)
con = ro(HDB)
s1 = pd.read_sql("SELECT run_id,ticker,oversold_score os FROM stage1_oversold WHERE run_id<=?", con, params=(END,))
v3 = pd.read_sql("SELECT run_id,market,ticker,model_id,final_score_v3 s FROM v3_scores WHERE model_id IN('v31c','v32a') AND run_id<=? AND final_score_v3>-999", con, params=(END,))
con.close()
need = np.zeros(N, bool); need[anch] = True
for d in s1.run_id.unique():
    if d in di: need[di[d]] = True
for j in range(M):
    k = np.where((SU[:, j] == 0) & ~np.isnan(C[:, j]))[0]
    if len(k) < 50: continue
    cl = pd.Series(C[k, j]); hi = pd.Series(A["high"][k, j]); lo = pd.Series(A["low"][k, j]); vo = pd.Series(V[k, j])
    dl = cl.diff(); g = dl.where(dl > 0, 0).rolling(14).mean(); ls = (-dl.where(dl < 0, 0)).rolling(14).mean()
    rsi = r1((100 - 100 / (1 + g / ls.replace(0, np.nan))).values)
    m20 = cl.rolling(20).mean(); sd = cl.rolling(20).std(); up, dn = m20 + 2 * sd, m20 - 2 * sd; rg = (up - dn).values
    bb = r1(np.where(rg > 0, (cl - dn).values / np.where(rg > 0, rg, 1) * 100, 50.0))
    l14, h14 = lo.rolling(14).min(), hi.rolling(14).max()
    st = r1((100 * (cl - l14) / (h14 - l14).replace(0, np.nan)).values)
    start = np.searchsorted(dt[k], dt[k] - np.timedelta64(400, "D"))      # 창의 첫 행
    pos = np.arange(len(k)); wlen = pos - start + 1
    h52 = hi.rolling(252, min_periods=1).max().values.copy()
    for p in np.where((start > pos - 251) & (start > 0))[0]:
        h52[p] = hi.values[start[p]:p + 1].max()
    dd = r1((cl.values - h52) / h52 * 100)
    def pc(n):
        x = (cl / cl.shift(n) - 1).values * 100; return r1(np.where(wlen >= n + 1, x, np.nan))
    r1m, r1w = pc(21), pc(5)
    va = vo.rolling(20).mean().values; vv = np.round(np.where(va > 0, vo.values / np.where(va > 0, va, 1), np.nan), 2)
    n0 = np.nan_to_num
    sc = n0(np.clip((50 - rsi) * 1.5, 0, 30)) + n0(np.clip((50 - bb) * 0.4, 0, 20)) + n0(np.clip(np.abs(dd) * 0.4, 0, 20))
    sc += np.where(r1m < 0, np.minimum(15, n0(np.abs(r1m)) * 0.5), 0) + np.where(vv > 1, np.minimum(10, (n0(vv) - 1) * 5), 0) + n0(np.clip((30 - st) * 0.25, 0, 5))
    sc = np.where(wlen >= 50, np.round(sc, 1), np.nan)
    OS[k, j] = sc; X["r1m"][k, j] = r1m; X["r1w"][k, j] = r1w
    X["s20"][k, j] = r1((cl / m20 - 1).values * 100)
    v21 = vo.rolling(21).mean(); X["vexp"][k, j] = np.round((vo.rolling(5).mean() / v21.where(v21 > 0)).fillna(1.0).where(v21.notna()).values, 2)
F.update(X)
print(f"oversold {time.time()-T0:.0f}s", flush=True)
q = s1[s1.run_id.isin(di) & s1.ticker.isin(ti)]
mine = OS[q.run_id.map(di).values, q.ticker.map(ti).values]
ok = ~np.isnan(mine) & q.os.notna().values
e = np.abs(mine - q.os.values)[ok]
g40 = ((mine >= 40) == (q.os.values >= 40))[ok]
print(f"[check] stage1 oversold: runs {q.run_id.nunique()} rows {ok.sum()} (missing mine {(~ok).sum()}) |diff|<=0.1: {(e<=0.1001).mean():.4%} · <=1: {(e<=1).mean():.4%} · 40-door agree {g40.mean():.4%}")

# ---- 점수 ----
sec_map = json.load(open(D + "dh-q7m3k-data/sector_snapshots/sector_cache_20261229.json", encoding="utf-8"))
sec = np.array([sec_map.get(t) or "" for t in tick], dtype=object)
print("sector missing", (sec == "").sum(), "of", M)
MK = ("KOSPI", "KOSDAQ"); isK = {m: mkt == m for m in MK}
PLAN = {"A0": [("rv21", 0), ("to20", 0)], "B": [("rs", 1), ("lv60", 0)], "C": [("er60", 1), ("amtr", 0), ("d20", 0)]}
OLD = {"px_a": [("lv60", 0), ("to20", 0), ("lv20", 0), ("nh252", 1)], "qs_a": [("lv63", 0), ("nh252", 1), ("amt20l", 0)],
       "wu_a": [("lv63", 0), ("nh252", 1), ("mom12", 1), ("big", 1)], "mom_b": [("s20", 1), ("r1m", 1), ("vexp", 1), ("r1w", 0)]}

def score(fac, i, rng, rs=None, whole=False):
    out = np.full(M, np.nan)
    for m in ((None,) if whole else MK):
        ix = np.where(rng if m is None else rng & isK[m])[0]
        tot = 0
        for n, (f, up) in enumerate(fac):
            x = pd.Series((rs if f == "rs" else F[f][i])[ix]).rank(pct=True, ascending=bool(up))
            tot = tot + (x if n == 0 else x.fillna(0.5))
        out[ix] = tot
    return np.round(out, 10)

def rel_strength(i, rng):
    m126 = F["m126"][i]; rs = np.full(M, np.nan)
    for m in MK:
        ix = np.where(rng & isK[m])[0]
        big = mcap[i, ix] >= np.nanmedian(mcap[i, ix])
        d = pd.DataFrame(dict(x=m126[ix], s=sec[ix], b=big))
        has = d.s != ""
        g1, g2 = d[has].groupby(["s", "b"]).x, d[has].groupby("s").x
        n1, a1 = g1.transform("count").reindex(d.index), g1.transform("median").reindex(d.index)
        n2, a2 = g2.transform("count").reindex(d.index), g2.transform("median").reindex(d.index)
        ref = np.where(n1 >= 5, a1, np.where(n2 >= 5, a2, d.x.median()))
        rs[ix] = d.x - ref
    return rs

def top(s, k=10):
    o = []
    for m in MK:
        ix = np.where(isK[m] & ~np.isnan(s))[0]
        o += list(ix[np.lexsort((ix, -s[ix]))[:k]])        # 동점 = 종목코드 오름차순
    return set(o)

def spear(a, b, rng):
    o = []
    for m in MK:
        k = rng & isK[m] & ~np.isnan(a) & ~np.isnan(b)
        if k.sum() >= 10: o.append(np.corrcoef(pd.Series(a[k]).rank(), pd.Series(b[k]).rank())[0, 1])
    return np.mean(o)

def ranges(i):
    lo = U2g[i] & (OS[i] < 40)
    return {"A0": U2g[i], "B": lo, "C": lo & (F["er60"][i] > 0)}

rows, lists, stat = [], {p: {} for p in PLAN}, []
for i in anch:
    R = ranges(i)
    old = {o: score(f, i, U2g[i]) for o, f in OLD.items()}
    oldw = {o: score(f, i, U2g[i], whole=True) for o, f in OLD.items() if o != "mom_b"}
    for p, fac in PLAN.items():
        rs = rel_strength(i, R[p]) if p == "B" else None
        s = score(fac, i, R[p], rs); tp = top(s); lists[p][i] = tp; t = sorted(tp)
        sc = pd.Series(sec[t]); sc = sc[sc != ""]
        stat.append((p, i, R[p].sum(), len(tp), np.median(amt21[i, t]) / 1e8, sc.value_counts().iloc[0] / len(tp), np.mean([OS[i, x] < 40 for x in t])))
        for o in OLD:
            a = np.where(R[p], old[o], np.nan)
            row = [p, o, i, spear(s, a, R[p]), len(tp & top(a)) / 20]
            if o in oldw:
                b = np.where(R[p], oldw[o], np.nan); row += [spear(s, b, R[p]), len(tp & top(b)) / 20]
            else: row += [np.nan, np.nan]
            rows.append(row)
Z = pd.DataFrame(rows, columns=["plan", "old", "i", "rho", "ov", "rho_w", "ov_w"])
out = Z.groupby(["plan", "old"]).agg(rho_med=("rho", "median"), ov_mean=("ov", "mean"), rho_wholerank=("rho_w", "median"), ov_wholerank=("ov_w", "mean"), n=("i", "size"))
print(out.round(4).to_string())
st = pd.DataFrame(stat, columns=["plan", "i", "n_range", "n_list", "amt", "secmax", "out40"])
for p in PLAN:
    l = lists[p]; g = st[st.plan == p]
    k5 = [len(l[i] & l[i + 5]) / len(l[i]) for i in anch if i + 5 in l]
    k40 = [len(l[i] & l[i + 40]) / len(l[i]) for i in anch if i + 40 in l]
    print(f"{p}: retain5 {np.mean(k5):.4f} (n={len(k5)}) retain40 {np.mean(k40):.4f} (n={len(k40)}) · amt21 median {g.amt.median():.2f}억 · max sector share mean {g.secmax.mean():.4f} · range n median {g.n_range.median():.0f} · list n min {g.n_list.min()} · anchors {len(g)} · list os<40 share {g.out40.mean():.4f}")

# ---- 저장된 v31c·v32a 와 A0 ----
for mid, g in v3.groupby("model_id"):
    o20, osz, size, nd = [], [], [], 0
    skipped = [d for d in g.run_id.unique() if d not in di]
    for d, h in g.groupby("run_id"):
        if d not in di: continue
        i = di[d]; a = {tick[x] for x in top(score(PLAN["A0"], i, U2g[i]))}
        b = set()
        for m, hh in h.groupby(h.market.str.upper().str[:6]):
            b |= set(hh.sort_values(["s", "ticker"], ascending=[False, True]).ticker.head(10))
        nd += 1; o20.append(len(a & b) / 20); osz.append(len(a & b) / max(1, len(b))); size.append(len(b))
    print(f"A0 vs {mid}: overlap/20 {np.mean(o20):.4f} · overlap/listsize {np.mean(osz):.4f} · n dates {nd} ({g.run_id.min()}~{g.run_id.max()}) · list size mean {np.mean(size):.1f} min {min(size)} · markets {sorted(g.market.unique())} · non-calendar runs {skipped}")
print(f"done {time.time()-T0:.0f}s")
