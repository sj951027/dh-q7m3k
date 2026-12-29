# 독립 재계산 Task 1 (a)~(d). 수익률 출력 없음 — 변동성·회전율 순위와 문 안팎 소속만.
import sqlite3, time
import numpy as np, pandas as pd
H = "C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/history.db"
O = "C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k-data/ohlcv.db"
def ro(p):
    c = sqlite3.connect(f"file:{p}?mode=ro", uri=True); c.execute("PRAGMA query_only=ON"); return c
t0 = time.time(); h, o = ro(H), ro(O)
D = "20261229"; START = "20260102"

s1 = pd.read_sql('SELECT run_id,lower(market) market,ticker,oversold_score os,composite_score cs,"amt_avg_1m_억" amt FROM stage1_oversold', h)
s1["ticker"] = s1.ticker.astype(str).str.zfill(6)
print("stage1 중복키", s1.duplicated(["run_id", "ticker"]).sum(), "os 빈칸", s1.os.isna().sum(), "amt 빈칸", s1.amt.isna().sum())
def keys(sql):
    d = pd.read_sql(sql, h); d["ticker"] = d.ticker.astype(str).str.zfill(6); return d
s2 = keys(f"SELECT lower(market) market,ticker FROM stage2_filtered WHERE run_id='{D}'")
s3 = keys(f"SELECT lower(market) market,ticker FROM stage3_final WHERE run_id='{D}'")
lve = keys(f"SELECT lower(market) market,ticker FROM lowvol_scores WHERE run_id='{D}' AND model_id='lv_e'")

q = "SELECT ticker,date,close,volume,shares,is_suspended FROM {} WHERE date>=?"
m = pd.read_sql(q.format("daily_ohlcv"), o, params=(START,))
maintk = {r[0] for r in o.execute("SELECT DISTINCT ticker FROM daily_ohlcv")}
e = pd.read_sql(q.format("daily_ohlcv_extra"), o, params=(START,))
dates = sorted(m.date.unique())
e = e[~e.ticker.isin(maintk) & e.date.isin(set(dates))]
print("extra 추가 종목", e.ticker.nunique(), "행", len(e), "거래일", len(dates))
p = pd.concat([m, e], ignore_index=True); del m, e
piv = lambda v: p.pivot(index="date", columns="ticker", values=v).sort_index().astype("float64")
C, V, S = piv("close"), piv("volume"), piv("shares"); U = piv("is_suspended"); del p
r = C.pct_change(fill_method=None)
F = dict(rv21=r.rolling(21, min_periods=8).std(), flat63=(r.abs() < 1e-9).rolling(63, min_periods=20).mean(),
         jump21=r.abs().rolling(21, min_periods=5).max(),
         lv60=r.rolling(60, min_periods=30).std(), lv20=r.rolling(20, min_periods=10).std(),
         to20=(V / S.where(S > 0)).rolling(20, min_periods=10).mean(),
         amt20=(C * V).rolling(20, min_periods=10).mean() / 1e8)
del r
print("frames", round(time.time() - t0), "s")

def base(d, wuamt=False):
    x = s1[s1.run_id == d].copy()
    for k, f in F.items(): x[k] = f.loc[d].reindex(x.ticker).values
    x["close"] = C.loc[d].reindex(x.ticker).values; x["sh"] = S.loc[d].reindex(x.ticker).values
    x["susp"] = U.loc[d].reindex(x.ticker).values
    x["mcap"] = x.close * x.sh / 1e8
    a = x.amt20 if wuamt else x.amt
    x["g3"] = (a >= 5) & (x.rv21 >= .003) & (x.flat63 <= .5) & (x.jump21 <= .30)
    x["u2g"] = x.g3 & (x.susp == 0) & x.close.notna()
    x["label"] = np.where(x.market == "kospi", x.os >= 50, x.os >= 45)
    x["door"] = (x.os >= 40) & (x.os < 70)
    return x
def ranks(u):
    u = u.copy()
    for k in ("lv60", "lv20", "to20"): u["p_" + k] = u.groupby("market")[k].rank(pct=True)
    return u

x = base(D)
K = lambda d: set(zip(d.market, d.ticker))
x["key"] = list(zip(x.market, x.ticker))
x["s2"] = x.key.isin(K(s2)); x["s3"] = x.key.isin(K(s3)); x["lve"] = x.key.isin(K(lve))
print("\n(a) 깔때기")
for mk in ("kospi", "kosdaq", "all"):
    y = x if mk == "all" else x[x.market == mk]
    print(mk, dict(stage1=len(y), comp30=int((y.cs >= 30).sum()), s2=int(y.s2.sum()), s3=int(y.s3.sum()),
          os_lt70=int((y.os < 70).sum()), amt5=int((y.amt >= 5).sum()),
          s3_os70=int((y.s3 & (y.os < 70)).sum()), s3_os70_amt5=int((y.s3 & (y.os < 70) & (y.amt >= 5)).sum()), lve=int(y.lve.sum()),
          door=int(y.door.sum()), door_amt5=int((y.door & (y.amt >= 5)).sum()), label=int(y.label.sum())))
print("원표 행수 s2,s3,lve", len(s2), len(s3), len(lve))
print("\n(b) 수·중앙값 | close/shares 빈칸:", int(x.mcap.isna().sum()))
for mk in ("all", "kospi", "kosdaq"):
    y = x if mk == "all" else x[x.market == mk]
    for n, k in (("전체", y.os > -1), ("이름표문", y.label), ("이름표문밖", ~y.label), ("점수문", y.door), ("점수문밖", ~y.door), ("lv_e", y.lve)):
        z = y[k]; print(mk, n, len(z), "시총", round(z.mcap.median(), 1), "거래대금", round(z.amt.median(), 2))
print("\n(c) U2g: 가드3개만", int(x.g3.sum()), "정지·종가까지", int(x.u2g.sum()), "amt20 선으로 하면", int(base(D, True).u2g.sum()))
def tab(u):
    u = ranks(u)
    sets = {"U2g": u.os > -1}
    for q_ in (.1, .2):
        for k in ("lv60", "lv20", "to20"): sets[f"{k}_{int(q_*100)}"] = u["p_" + k] <= q_
    sets["both20"] = (u.p_lv60 <= .2) & (u.p_to20 <= .2)
    return u, sets
for nm, u0 in (("주(정지 제외)", x[x.u2g]), ("가드3개만", x[x.g3])):
    u, sets = tab(u0)
    print(nm, u.market.value_counts().to_dict())
    for n, k in sets.items():
        z = u[k]; print(f"  {n:8s} n={len(z):4d} 이름표밖 {100*(~z.label).mean():.2f} 점수밖 {100*(~z.door).mean():.2f} (os<40 {100*(z.os<40).mean():.2f}, os>=70 {100*(z.os>=70).mean():.2f}) lv_e밖 {100*(~z.lve).mean():.2f}")

cnt = s1.groupby("run_id").size()
runs = [d for d in cnt.index if cnt[d] >= 1500 and d in set(dates)]
print("\n(d) run", len(runs), runs[0], runs[-1], "| 거래일 아님으로 뺀 것", [d for d in cnt.index if d not in set(dates)], "| 1500 미만", [d for d in cnt.index if cnt[d] < 1500])
for wu in (False, True):
    R = []
    for d in runs:
        y = base(d, wu); u, sets = tab(y[y.u2g])
        R.append({"run": d, "n": len(u), **{n: 100 * (~u[k].door).mean() for n, k in sets.items() if n in ("U2g", "lv60_20", "lv20_20", "to20_20", "both20")}})
    R = pd.DataFrame(R).set_index("run")
    print("거래대금 선 =", "amt20(wu)" if wu else "amt_avg_1m(저장값)"); print(R.quantile([.1, .5, .9]).round(2).to_string())
    print("전체보다 더 잘린 run 비율", {c: round(float((R[c] > R.U2g).mean()), 3) for c in R.columns[2:]})
print(round(time.time() - t0), "s")
