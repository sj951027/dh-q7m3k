# -*- coding: utf-8 -*-
"""세 목표 천장 재기 (2026-12-07) — RESEARCH_three_goals_20261207.md §0 의 고정 조건 그대로. 읽기 전용.
실행: python -X utf8 research/three_goals_20261207/ceiling.py  → out/ 에 csv, 표준출력에 요약."""
import sys, sqlite3, time, json
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import tenyr
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import roc_auc_score

OUT = Path(__file__).resolve().parent / "out"; OUT.mkdir(exist_ok=True)
H = tenyr.H; COST = tenyr.COST; START = 260; STEP = tenyr.STEP
HI40 = 0.10; FAST10 = 0.05; DDMAX = -0.10; STABLE_Q = 0.30
tenyr.reset_rng()
P = tenyr.load_panel()
t0 = time.time()

# 고가·저가(일중 진폭·종가 위치) — 같은 DB 에서 따로
con = sqlite3.connect(f"file:{tenyr.DB}?mode=ro", uri=True)
hl = pd.read_sql("SELECT ticker, date, high, low FROM prices", con); con.close()
hl = hl[hl.ticker.isin(P.tick)]
hi = hl.pivot_table(index="date", columns="ticker", values="high", aggfunc="last").reindex(index=P.dates, columns=P.tick)
lo = hl.pivot_table(index="date", columns="ticker", values="low", aggfunc="last").reindex(index=P.dates, columns=P.tick); del hl
cu = P.cu; vu = P.vu
ret = cu.pct_change(fill_method=None)
F = {}
for n in (5, 20, 60, 120, 250):
    F[f"r{n}"] = cu / cu.shift(n) - 1
F["vol20"] = ret.rolling(20, min_periods=15).std(); F["vol60"] = ret.rolling(60, min_periods=40).std()
F["volratio"] = F["vol20"] / ret.rolling(120, min_periods=80).std()
F["max20"] = ret.rolling(20, min_periods=15).max(); F["min20"] = ret.rolling(20, min_periods=15).min()
F["skew60"] = ret.rolling(60, min_periods=40).skew()
F["dd250"] = cu / cu.rolling(250, min_periods=120).max() - 1; F["up250"] = cu / cu.rolling(250, min_periods=120).min() - 1
for n in (20, 60, 120):
    F[f"ma{n}"] = cu / cu.rolling(n, min_periods=int(n * .7)).mean() - 1
amt = cu * vu
F["amt20"] = np.log(amt.rolling(20, min_periods=15).mean().where(lambda x: x > 0))
F["vsurge"] = vu.rolling(5, min_periods=3).mean() / vu.rolling(60, min_periods=40).mean()
F["upday60"] = (ret > 0).where(ret.notna()).rolling(60, min_periods=40).mean()
rng_ = (hi - lo) / cu
F["hl20"] = rng_.rolling(20, min_periods=15).mean()
clv = ((cu - lo) / (hi - lo).where((hi - lo) > 0))
F["clv20"] = clv.rolling(20, min_periods=15).mean()
F["logp"] = np.log(cu)
SF = list(F.keys())
FA = {k: v.values.astype(np.float32) for k, v in F.items()}; del F, hi, lo, rng_, clv, amt
ks = P.ks.reindex(P.dates).ffill()
MK = pd.DataFrame({"ks5": ks / ks.shift(5) - 1, "ks20": ks / ks.shift(20) - 1, "ks60": ks / ks.shift(60) - 1,
                   "ksvol20": ks.pct_change().rolling(20).std()}, index=P.dates)
print(f"특성 {len(SF)}개 준비 {time.time()-t0:.0f}s")

rows = []
for i in range(START, P.N - H - 1, STEP):
    r = P.R20[i]
    v0 = (P.VU[i] == 0) | (P.VU[i + 1] == 0)
    e = P.CU[i + 1]; pH = P.CF[i + 1 + H]; p10 = P.CF[i + 11]; p5 = P.CF[i + 6]
    ok = ~np.isnan(r) & ~v0 & ~P.PEN[i] & ~np.isnan(e) & (e > 0) & ~np.isnan(pH) & ~np.isnan(FA["vol60"][i]) & ~np.isnan(p10)
    if ok.sum() < tenyr.MIN_OK:
        continue
    idx = np.where(ok)[0]
    path = P.CF[i + 2:i + 2 + H][:, idx]
    mn = np.nanmin(path, axis=0) / e[idx] - 1
    d = P.dates[i]
    df = pd.DataFrame({"di": i, "date": d, "tk": idx,
                       "ret40": pH[idx] / e[idx] - 1 - COST, "ret10": p10[idx] / e[idx] - 1 - COST, "ret5": p5[idx] / e[idx] - 1 - COST, "minpath": mn,
                       "dead": np.isnan(P.CU[i + 1 + H][idx]), "r1": e[idx] / P.CU[i][idx] - 1})
    for k in SF:
        x = FA[k][i][idx]; df[k] = x; df[k + "_rk"] = pd.Series(x).rank(pct=True).values
    for k in MK.columns:
        df[k] = MK[k].iloc[i]
    df["breadth"] = float((r[idx] > 0).mean()); df["med20"] = float(np.median(r[idx]))
    df["exc40"] = df.ret40 - df.ret40.mean(); df["exc10"] = df.ret10 - df.ret10.mean()
    df["cell"] = tenyr.CELL4.get(tenyr.cell6(P.ks_r20.iloc[i]))
    rows.append(df)
D = pd.concat(rows, ignore_index=True); del rows
D["y3"] = ((D.ret40 >= HI40) & (D.ret10 >= FAST10) & (D.minpath >= DDMAX)).astype(int)
D["hi"] = (D.ret40 >= HI40).astype(int); D["fast"] = (D.ret10 >= FAST10).astype(int); D["calm"] = (D.minpath >= DDMAX).astype(int)
D["stable"] = D.vol60_rk <= STABLE_Q; D["os"] = D.r20_rk <= 0.20
D["month"] = D.date.str[:6]; D["year"] = D.date.str[:4].astype(int)
print(f"행 {len(D):,} · 신호일 {D.di.nunique()} · {D.date.min()}~{D.date.max()} · {time.time()-t0:.0f}s")

# ---------- A. 기준율 ----------
def rate(g):
    return pd.Series({"n": len(g), "수익40≥10": g.hi.mean() * 100, "빨리10≥5": g.fast.mean() * 100, "낙폭안전": g.calm.mean() * 100, "Y3": g.y3.mean() * 100,
                      "ret40": g.ret40.mean() * 100, "ret10": g.ret10.mean() * 100, "최저": g.minpath.mean() * 100})
A = pd.concat({"전체": D.groupby(lambda _: "전 기간").apply(rate), "칸별": D.groupby("cell").apply(rate),
               "안정30%": D[D.stable].groupby("cell").apply(rate), "과매도20%": D[D.os].groupby("cell").apply(rate),
               "안정30% 전 기간": D[D.stable].groupby(lambda _: "전 기간").apply(rate), "과매도20% 전 기간": D[D.os].groupby(lambda _: "전 기간").apply(rate)})
A.round(2).to_csv(OUT / "a_base_rates.csv", encoding="utf-8-sig"); print("\n[A] 기준율(%)\n", A.round(2).to_string())

# ---------- B. 시기 몫 vs 종목 몫 ----------
day = D.groupby("di").agg(date=("date", "first"), cell=("cell", "first"), n=("y3", "size"), y3=("y3", "mean"), ev=("y3", "sum"), all40=("ret40", "mean"), all10=("ret10", "mean")).sort_values("y3", ascending=False)
tot = day.ev.sum(); cum = day.ev.cumsum() / tot; nd = len(day)
icc = day.y3.var() / (D.y3.mean() * (1 - D.y3.mean()))
B = {"신호일": nd, "Y3 기준율%": D.y3.mean() * 100, "상위10%날의 사건 몫%": float(cum.iloc[int(nd * .1) - 1] * 100), "상위20%날의 사건 몫%": float(cum.iloc[int(nd * .2) - 1] * 100),
     "하위50%날의 사건 몫%": float((1 - cum.iloc[int(nd * .5) - 1]) * 100), "날 사이 분산 몫(ICC)%": float(icc * 100),
     "상위10%날 중 A칸 비율%": float((day.head(int(nd * .1)).cell == "A").mean() * 100), "전체 날 중 A칸 비율%": float((day.cell == "A").mean() * 100)}
# 안정 30% 안에서도 같은 계산
ds = D[D.stable].groupby("di").agg(y3=("y3", "mean"), ev=("y3", "sum")).sort_values("y3", ascending=False); cs = ds.ev.cumsum() / ds.ev.sum()
B["안정30%: 기준율%"] = D[D.stable].y3.mean() * 100; B["안정30%: 상위20%날의 사건 몫%"] = float(cs.iloc[int(len(ds) * .2) - 1] * 100)
print("\n[B] 시기 몫\n", json.dumps(B, ensure_ascii=False, indent=1)); day.to_csv(OUT / "b_days.csv", encoding="utf-8-sig")

# ---------- C. 변동 × 20일 수익 5×5 ----------
D["vq"] = np.ceil(D.vol60_rk * 5).clip(1, 5).astype(int); D["rq"] = np.ceil(D.r20_rk * 5).clip(1, 5).astype(int)
for nm, sub in (("전 기간", D), ("A칸(급락 뒤)", D[D.cell == "A"]), ("A 밖", D[D.cell != "A"])):
    g = sub.groupby(["vq", "rq"]).agg(y3=("y3", "mean"), exc40=("exc40", "mean"), exc10=("exc10", "mean"), minpath=("minpath", "mean"))
    for c in ("y3", "exc40", "exc10", "minpath"):
        print(f"\n[C] {nm} · {c}(%) — 행 변동5분위(1=조용) × 열 20일수익5분위(1=많이 빠짐)\n", (g[c].unstack() * 100).round(2).to_string())
    g.to_csv(OUT / f"c_grid_{nm[:2]}.csv", encoding="utf-8-sig")

# ---------- D. 걸어가며 시험 ----------
X = [k + "_rk" for k in SF] + SF + list(MK.columns) + ["breadth", "med20"]
D["p_y3"] = np.nan; D["p_exc"] = np.nan
udi = np.array(sorted(D.di.unique()))
lo_, hi_ = D.exc40.quantile(.01), D.exc40.quantile(.99)
for y in range(2019, 2027):
    te = D.year == y
    if te.sum() == 0:
        continue
    first = D.di[te].min(); tr = D.di <= first - (H + 2)
    c = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_leaf_nodes=31, min_samples_leaf=200, random_state=7).fit(D.loc[tr, X], D.loc[tr, "y3"])
    g = HistGradientBoostingRegressor(max_iter=200, learning_rate=0.05, max_leaf_nodes=31, min_samples_leaf=200, random_state=7).fit(D.loc[tr, X], D.loc[tr, "exc40"].clip(lo_, hi_))
    D.loc[te, "p_y3"] = c.predict_proba(D.loc[te, X])[:, 1]; D.loc[te, "p_exc"] = g.predict(D.loc[te, X])
    print(f"  {y}: 학습 {tr.sum():,} 시험 {te.sum():,} AUC {roc_auc_score(D.loc[te,'y3'], D.loc[te,'p_y3']):.3f} · {time.time()-t0:.0f}s")
T = D[D.p_y3.notna()].copy()
auc_pool = roc_auc_score(T.y3, T.p_y3)
auc_day = T.groupby("di").apply(lambda g: roc_auc_score(g.y3, g.p_y3) if 0 < g.y3.sum() < len(g) else np.nan).mean()
auc_day_st = T[T.stable].groupby("di").apply(lambda g: roc_auc_score(g.y3, g.p_y3) if 0 < g.y3.sum() < len(g) else np.nan).mean()
ic_exc = T.groupby("di").apply(lambda g: g.p_exc.rank().corr(g.exc40.rank())).mean()
print(f"\n[D] AUC 합쳐서 {auc_pool:.3f} · 같은 날 안 평균 {auc_day:.3f} · 안정30% 같은 날 안 {auc_day_st:.3f} · 초과 예측 순위상관(날 평균) {ic_exc:+.3f}")

def picks(g, col, k=10):
    return g.nlargest(k, col)
PICK = {"모형Y3·전체": lambda g: picks(g, "p_y3"), "모형Y3·안정30%": lambda g: picks(g[g.stable], "p_y3"),
        "모형초과·전체": lambda g: picks(g, "p_exc"), "모형초과·안정30%": lambda g: picks(g[g.stable], "p_exc"),
        "견줌: 안정30% 전부": lambda g: g[g.stable], "견줌: 과매도20% 전부": lambda g: g[g.os], "견줌: 가장 조용한 10": lambda g: g.nsmallest(10, "vol60_rk"),
        "견줌: 안정30% 안 가장 빠진 10": lambda g: g[g.stable].nsmallest(10, "r20_rk")}
res = []
for nm, fn in PICK.items():
    pd_ = []
    for di, g in T.groupby("di"):
        s = fn(g)
        pd_.append(dict(di=di, month=g.month.iloc[0], year=g.year.iloc[0], cell=g.cell.iloc[0], base=g.y3.mean(), y3=s.y3.mean(), exc40=s.exc40.mean() * 100, exc10=s.exc10.mean() * 100,
                        minpath=s.minpath.mean() * 100, volrk=s.vol60_rk.mean(), hi=s.hi.mean(), fast=s.fast.mean(), calm=s.calm.mean()))
    pd_ = pd.DataFrame(pd_); pd_.to_csv(OUT / f"d_{nm.replace(':','').replace('·','_').replace(' ','')}.csv", encoding="utf-8-sig", index=False)
    for seg, sub in (("전체", pd_), ("앞 2019~22", pd_[pd_.year <= 2022]), ("뒤 2023~26", pd_[pd_.year >= 2023]), ("A칸", pd_[pd_.cell == "A"]), ("A 밖", pd_[pd_.cell != "A"])):
        l4, h4 = tenyr.block_ci(sub.exc40, sub.month); l1, h1 = tenyr.block_ci(sub.exc10, sub.month)
        res.append(dict(고르기=nm, 구간=seg, 날=len(sub), Y3=sub.y3.mean() * 100, 기준율=sub.base.mean() * 100, 배수=sub.y3.mean() / sub.base.mean(),
                        초과40=sub.exc40.mean(), 하40=l4, 상40=h4, 초과10=sub.exc10.mean(), 하10=l1, 상10=h1, 보유중최저=sub.minpath.mean(), 변동순위=sub.volrk.mean(),
                        수익적중=sub.hi.mean() * 100, 빨리적중=sub.fast.mean() * 100, 낙폭안전=sub.calm.mean() * 100))
RES = pd.DataFrame(res); RES.round(3).to_csv(OUT / "d_walkforward.csv", encoding="utf-8-sig", index=False)
pd.set_option("display.width", 250)
print("\n[D] 걸어가며 시험 — 상위 10(날 평균)\n", RES.round(2).to_string(index=False))

# 변수 중요도(마지막 모형 · 순열 대신 간단히: 특성 하나씩 섞어 AUC 하락 — 2026 시험분)
te = T[T.year >= 2025]
base_auc = roc_auc_score(te.y3, c.predict_proba(te[X])[:, 1]); imp = {}
r_ = np.random.default_rng(7)
for k in X:
    z = te[X].copy(); z[k] = r_.permutation(z[k].values); imp[k] = base_auc - roc_auc_score(te.y3, c.predict_proba(z)[:, 1])
print("\n[D] 섞었을 때 AUC 하락 상위 12(2025~26 · 마지막 모형)\n", pd.Series(imp).sort_values(ascending=False).head(12).round(4).to_string())
import os
PRED = os.environ.get("THREE_GOALS_PRED")   # 진단용 예측 저장(저장소 밖 경로를 환경변수로 줄 때만)
if PRED:
    T[["di", "date", "month", "year", "tk", "p_y3", "p_exc", "y3", "hi", "fast", "calm", "ret40", "ret10", "exc40", "exc10", "minpath", "vol60_rk", "r20_rk", "r5", "r20", "up250", "dd250", "vsurge", "amt20", "amt20_rk", "logp", "stable", "os", "cell", "dead", "r1"]].to_pickle(PRED)
print(f"\n끝 {time.time()-t0:.0f}s")
