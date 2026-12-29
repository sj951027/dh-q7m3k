# 독립 재계산 Task 1 (e): 과매도 점수 다시 계산 → 저장값과 40/70 문 같은 편인지.
# 점수 재료에 지난 1개월 등락이 들어가므로, 수익률 가드(2026-11-03 뒤 등락 계산 금지)를 지켜 11/03 까지의 run 만 쓴다.
import sqlite3, time
from datetime import datetime, timedelta
import numpy as np, pandas as pd
H = "C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/history.db"
O = "C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k-data/ohlcv.db"
LAST = "20261103"
def ro(p):
    c = sqlite3.connect(f"file:{p}?mode=ro", uri=True); c.execute("PRAGMA query_only=ON"); return c
t0 = time.time(); h, o = ro(H), ro(O)
tdays = {r[0] for r in o.execute("SELECT DISTINCT date FROM daily_ohlcv WHERE date>='20260501' AND date<=?", (LAST,))}
cnt = [(a, b) for a, b in h.execute("SELECT run_id,COUNT(*) FROM stage1_oversold WHERE run_id<=? GROUP BY run_id ORDER BY run_id", (LAST,))]
ok = [a for a, b in cnt if b >= 1500 and a in tdays and a >= "20260601"]
runs = [ok[i] for i in np.linspace(0, len(ok) - 1, 12).round().astype(int)]
print("표본 run", runs)
lo = (datetime.strptime(runs[0], "%Y%m%d") - timedelta(days=400)).strftime("%Y%m%d")
q = "SELECT ticker,date,high,low,close,volume FROM {} WHERE date>=? AND date<=? AND is_suspended=0"
m = pd.read_sql(q.format("daily_ohlcv"), o, params=(lo, LAST))
mt = {r[0] for r in o.execute("SELECT DISTINCT ticker FROM daily_ohlcv")}
e = pd.read_sql(q.format("daily_ohlcv_extra"), o, params=(lo, LAST)); e = e[~e.ticker.isin(mt)]
p = pd.concat([m, e], ignore_index=True).sort_values(["ticker", "date"], kind="stable"); del m, e
G = {}
dt = p.date.values.astype("int64"); A = p[["high", "low", "close", "volume"]].values.astype("float64"); tk = p.ticker.values; del p
b = np.flatnonzero(np.r_[True, tk[1:] != tk[:-1]]); en = np.r_[b[1:], len(tk)]
for i, j in zip(b, en): G[tk[i]] = (dt[i:j], A[i:j])
def score(t, d):
    if t not in G: return np.nan
    ds, a = G[t]; f = int((datetime.strptime(d, "%Y%m%d") - timedelta(days=400)).strftime("%Y%m%d"))
    a = a[np.searchsorted(ds, f):np.searchsorted(ds, int(d), side="right")]
    if len(a) < 50: return np.nan
    hi, lw, c, v = a.T; px = c[-1]; s = 0.0
    dl = np.diff(c[-15:]); g = dl[dl > 0].sum() / 14; l = -dl[dl < 0].sum() / 14
    if l > 0:
        rsi = round(100 - 100 / (1 + g / l), 1); s += max(0, min(30, (50 - rsi) * 1.5))
    w = c[-20:]; mid = w.mean(); sd = w.std(ddof=1); rg = 4 * sd
    bb = round((px - (mid - 2 * sd)) / rg * 100, 1) if rg > 0 else 50; s += max(0, min(20, (50 - bb) * .4))
    h52 = hi[-252:].max(); dd = round((px - h52) / h52 * 100, 1); s += max(0, min(20, abs(dd) * .4))
    r1 = round((px / c[-22] - 1) * 100, 1)
    if r1 < 0: s += min(15, abs(r1) * .5)
    vm = v[-20:].mean()
    if vm > 0:
        vr = round(v[-1] / vm, 2)
        if vr > 1: s += min(10, (vr - 1) * 5)
    h14, l14 = hi[-14:].max(), lw[-14:].min()
    if h14 > l14: s += max(0, min(5, (30 - round(100 * (px - l14) / (h14 - l14), 1)) * .25))
    return round(s, 1)
tot = []
for d in runs:
    x = pd.read_sql("SELECT ticker,oversold_score os FROM stage1_oversold WHERE run_id=?", h, params=(d,))
    x["ticker"] = x.ticker.astype(str).str.zfill(6); x["re"] = [score(t, d) for t in x.ticker]
    y = x.dropna(); s40 = (y.os >= 40) == (y.re >= 40); s70 = (y.os >= 70) == (y.re >= 70); df = (y.os - y.re).abs()
    side = ((y.os >= 40) & (y.os < 70)) == ((y.re >= 40) & (y.re < 70))
    tot.append(pd.DataFrame(dict(run=d, s40=s40, s70=s70, side=side, eq=df <= .05, d1=df <= 1.0)))
    print(d, "행", len(x), "계산됨", len(y), f"40선 {100*s40.mean():.2f} 70선 {100*s70.mean():.2f} 문안팎 {100*side.mean():.2f} 점수일치 {100*(df<=.05).mean():.2f} 1점이내 {100*(df<=1).mean():.2f}")
T = pd.concat(tot); print("합계 n", len(T), (100 * T.drop(columns="run").mean()).round(3).to_dict())
print("run 별 문안팎 최소", round(100 * T.groupby("run").side.mean().min(), 2), "40선 최소", round(100 * T.groupby("run").s40.mean().min(), 2))
print(round(time.time() - t0), "s")
