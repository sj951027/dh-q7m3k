# -*- coding: utf-8 -*-
"""세 목표 — 덜 쓴 자료 두 건 (2026-12-07): (가) 실적이 좋아진 안정 종목 · (나) 시기를 미리 아나. 조건은 메모 §0-2. 읽기 전용."""
import sys, sqlite3, time
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import tenyr
from sklearn.linear_model import Ridge

OUT = Path(__file__).resolve().parent / "out"; OUT.mkdir(exist_ok=True)
DATA = Path(tenyr.DB).parent
H = tenyr.H; COST = tenyr.COST; START = 260
tenyr.reset_rng()
P = tenyr.load_panel(); t0 = time.time()
cu = P.cu; ret = cu.pct_change(fill_method=None)
VOL60 = ret.rolling(60, min_periods=40).std().values
AMT = ((cu * P.vu).rolling(20, min_periods=15).mean() / 1e8).values   # 20일 평균 거래대금(억)
ks = P.ks.reindex(P.dates).ffill()
tix = {t: j for j, t in enumerate(P.tick)}; dts = np.array(P.dates)

# ---- 실적: 종목별 (접수일 → sue) ----
con = sqlite3.connect(f"file:{DATA/'earnings.db'}?mode=ro", uri=True)
E = pd.read_sql("SELECT ticker, year, reprt, rcept_dt, sue, q_op, q_op_prev FROM earnings_q WHERE sue IS NOT NULL", con); con.close()
import os, json
ALT = os.environ.get("THREE_GOALS_SUE", "")          # "equity" = 분모를 시총 대신 같은 보고서의 자본총계로(DESIGN_dart_10y_20261207 §3 관문)
if ALT == "equity":
    hc = sqlite3.connect(f"file:{Path(__file__).resolve().parents[1]/'dart_history'/'dart_hist.db'}?mode=ro", uri=True); eq = {}
    for stock, year, reprt, fs, items in hc.execute("SELECT stock_code, year, reprt, fs, items FROM reports WHERE status='000' AND kept>0 AND api='ALL' ORDER BY fs"):   # CFS 가 먼저
        k = (stock, int(year), reprt)
        if k in eq:
            continue
        for it in json.loads(items):
            if it.get("sj_div") == "BS" and (it.get("account_id") == "ifrs-full_Equity" or (it.get("account_nm") or "").replace(" ", "") == "자본총계"):
                try:
                    v = float(str(it.get("thstrm_amount")).replace(",", ""))
                except (TypeError, ValueError):
                    v = None
                if v and v > 0:
                    eq[k] = v
                break
    hc.close()
    E["equity"] = [eq.get((t, int(y), r)) for t, y, r in zip(E.ticker, E.year, E.reprt)]
    n0 = len(E); E = E[E.equity.notna()].copy(); E["sue"] = (E.q_op - E.q_op_prev) / E.equity
    E = E[E.sue.abs() <= 2.0]                         # 자본이 아주 작은 회사의 튀는 값(증가분이 자본의 2배 초과) 제외 — 순위에는 영향 없음(상·하위 30% 로 가름)
    print(f"[분모=자본총계] 실적 {n0:,} → 자본총계 있는 것 {len(E):,}")
E = E[E.ticker.isin(tix)].sort_values("rcept_dt")
# 접수일 → 그날 또는 그 뒤 첫 거래일 위치(장 마감 뒤 접수 가능성 때문에 +1 거래일부터 '아는 것'으로)
E["pos"] = np.searchsorted(dts, E.rcept_dt.values, side="left") + 1
E = E[(E.rcept_dt >= dts[0]) & (E.pos < P.N)]
SUE = np.full((P.N, len(P.tick)), np.nan, np.float32); AGE = np.full((P.N, len(P.tick)), np.nan, np.float32)
for tk, g in E.groupby("ticker"):
    j = tix[tk]; ps = g.pos.values; sv = g.sue.values
    for a in range(len(ps)):
        b = min(ps[a] + 60, P.N) if a == len(ps) - 1 else min(ps[a] + 60, ps[a + 1], P.N)
        SUE[ps[a]:b, j] = sv[a]; AGE[ps[a]:b, j] = np.arange(b - ps[a])
print(f"실적 {len(E):,}건 · {E.rcept_dt.min()}~{E.rcept_dt.max()}")

rows = []; days = []
for i in range(START, P.N - H - 1, tenyr.STEP):
    r = P.R20[i]; v0 = (P.VU[i] == 0) | (P.VU[i + 1] == 0)
    e = P.CU[i + 1]; pH = P.CF[i + 1 + H]; p10 = P.CF[i + 11]
    ok = ~np.isnan(r) & ~v0 & ~P.PEN[i] & ~np.isnan(e) & (e > 0) & ~np.isnan(pH) & ~np.isnan(VOL60[i]) & ~np.isnan(p10)
    if ok.sum() < tenyr.MIN_OK:
        continue
    idx = np.where(ok)[0]
    mn = np.nanmin(P.CF[i + 2:i + 2 + H][:, idx], axis=0) / e[idx] - 1
    r40 = pH[idx] / e[idx] - 1 - COST; r10 = p10[idx] / e[idx] - 1 - COST
    y3 = (r40 >= .10) & (r10 >= .05) & (mn >= -.10)
    d = P.dates[i]
    days.append(dict(i=i, date=d, month=d[:6], year=int(d[:4]), all10=r10.mean() * 100, all40=r40.mean() * 100, y3=y3.mean() * 100,
                     breadth=float((r[idx] > 0).mean()), med20=float(np.median(r[idx])), cell=tenyr.CELL4.get(tenyr.cell6(P.ks_r20.iloc[i]))))
    if d >= "20230901":
        rows.append(pd.DataFrame({"i": i, "date": d, "exc40": (r40 - r40.mean()) * 100, "exc10": (r10 - r10.mean()) * 100, "y3": y3, "minpath": mn * 100,
                                  "volrk": pd.Series(VOL60[i][idx]).rank(pct=True).values, "sue": SUE[i][idx], "age": AGE[i][idx], "amt": AMT[i][idx]}))
DY = pd.DataFrame(days); D = pd.concat(rows, ignore_index=True)
D["month"] = D.date.str[:6]; D["year"] = D.date.str[:4].astype(int); D["stable"] = D.volrk <= 0.30
print(f"(가) 행 {len(D):,} · 신호일 {D.i.nunique()} · {D.date.min()}~{D.date.max()} · 새 실적 있는 행 {D.sue.notna().mean()*100:.0f}%")

def earn_test(sub, label, maxage=60):
    out = []
    for i, g in sub.groupby("i"):
        f = g[g.sue.notna() & (g.age < maxage)]
        if len(f) < 20:
            continue
        hi = f[f.sue >= f.sue.quantile(.70)]; lo = f[f.sue <= f.sue.quantile(.30)]
        rest = g.drop(hi.index)
        out.append(dict(i=i, month=g.month.iloc[0], year=g.year.iloc[0], n_hi=len(hi), d40=hi.exc40.mean() - rest.exc40.mean(), d10=hi.exc10.mean() - rest.exc10.mean(),
                        y3_hi=hi.y3.mean(), y3_rest=rest.y3.mean(), mn_hi=hi.minpath.mean(), mn_rest=rest.minpath.mean(), lo40=lo.exc40.mean() - rest.exc40.mean(),
                        hi40=hi.exc40.mean(), hi10=hi.exc10.mean(), med=hi.exc40.median() - rest.exc40.median(), mid40=hi.exc40.mean() - f.drop(hi.index).drop(lo.index, errors='ignore').exc40.mean()))
    o = pd.DataFrame(out)
    l4, h4 = tenyr.block_ci(o.d40, o.month); l1, h1 = tenyr.block_ci(o.d10, o.month); ll, lh = tenyr.block_ci(o.lo40, o.month); a4, b4 = tenyr.block_ci(o.hi40, o.month)
    print(f"\n[가] {label} — 날 {len(o)} · 좋아짐 묶음 평균 {o.n_hi.mean():.0f}종목")
    print(f"  40일 초과 차(좋아짐−나머지) {o.d40.mean():+.2f} [{l4:+.2f}, {h4:+.2f}] · 10일 차 {o.d10.mean():+.2f} [{l1:+.2f}, {h1:+.2f}] · 나빠짐−나머지 40일 {o.lo40.mean():+.2f} [{ll:+.2f}, {lh:+.2f}]")
    print(f"  좋아짐 묶음의 전 종목 대비 40일 초과 {o.hi40.mean():+.2f} [{a4:+.2f}, {b4:+.2f}] · 10일 {o.hi10.mean():+.2f}")
    print(f"  Y3 좋아짐 {o.y3_hi.mean()*100:.2f}% vs 나머지 {o.y3_rest.mean()*100:.2f}% (배수 {o.y3_hi.mean()/o.y3_rest.mean():.2f}) · 보유 중 최저 {o.mn_hi.mean():.1f} vs {o.mn_rest.mean():.1f}")
    ml, mh = tenyr.block_ci(o.med, o.month); dl, dh = tenyr.block_ci(o.mid40, o.month)
    print(f"  [점검] 중앙값끼리 차 {o.med.mean():+.2f} [{ml:+.2f}, {mh:+.2f}] · 좋아짐 − 가운데 40%(새 실적 있는 종목끼리) {o.mid40.mean():+.2f} [{dl:+.2f}, {dh:+.2f}]")
    print("  해별 40일 차:", {int(y): round(v, 2) for y, v in o.groupby("year").d40.mean().items()}, "· 해별 날 수", o.groupby("year").size().to_dict())
    o.drop(columns=[]).to_csv(OUT / f"e_earn{'_' + ALT if ALT else ''}_{label.replace(' ','').replace('·','_').replace('≥','ge')}.csv", index=False, encoding="utf-8-sig")
earn_test(D[D.stable], "안정30% 안 · 60일"); earn_test(D[D.stable], "안정30% 안 · 20일", 20)
earn_test(D, "전 종목 · 60일"); earn_test(D, "전 종목 · 20일", 20)
# 첫 결과를 본 뒤 더한 점검(거래가 되는 종목만 · A칸 밖)
earn_test(D[D.stable & (D.amt >= 5)], "안정30% · 거래대금≥5억 · 60일"); earn_test(D[D.stable & (D.amt >= 30)], "안정30% · 거래대금≥30억 · 60일")
earn_test(D[D.amt >= 30], "전 종목 · 거래대금≥30억 · 60일")

# ---- (나) 시기 ----
con = sqlite3.connect(f"file:{DATA/'macro_10y.db'}?mode=ro", uri=True)
M = pd.read_sql("SELECT series, date, close FROM series_daily", con).pivot(index="date", columns="series", values="close").sort_index(); con.close()
M = M.reindex(sorted(set(M.index) | set(P.dates))).ffill().shift(1).reindex(P.dates)     # 하루 늦춰 씀
con = sqlite3.connect(f"file:{DATA/'market_flows_10y.db'}?mode=ro", uri=True)
Fl = pd.read_sql("SELECT market, date, investor, net_val FROM investor_daily WHERE investor IN ('외국인','연기금','개인')", con); con.close()
Fl["k"] = Fl.market + "_" + Fl.investor
Fl = Fl.pivot_table(index="date", columns="k", values="net_val", aggfunc="last").reindex(P.dates)
X = pd.DataFrame(index=P.dates)
X["ks5"] = ks / ks.shift(5) - 1; X["ks20"] = ks / ks.shift(20) - 1; X["ks60"] = ks / ks.shift(60) - 1; X["ksvol20"] = ks.pct_change().rolling(20).std()
for s in ("USDKRW", "SPX", "IXIC", "WTI"):
    X[s + "20"] = M[s] / M[s].shift(20) - 1
X["US10Y20"] = M["US10Y"] - M["US10Y"].shift(20)
for k in ("KOSPI_외국인", "KOSPI_연기금", "KOSPI_개인", "KOSDAQ_외국인", "KOSDAQ_개인"):
    s20 = Fl[k].rolling(20, min_periods=15).sum(); X["f_" + k] = s20 / s20.rolling(250, min_periods=120).std()
if ALT:
    print("(분모 관문 실행 — (나)는 건너뜀)"); sys.exit(0)
DY = DY.set_index("i"); XD = X.iloc[DY.index.values].reset_index(drop=True); XD.index = DY.index
XD["breadth"] = DY.breadth; XD["med20"] = DY.med20
cols = list(XD.columns); print(f"\n[나] 날 {len(DY)} · 재료 {len(cols)}개 · 빈칸 있는 날 {XD.isna().any(axis=1).sum()}")
XD = XD.fillna(XD.median())
for tgt in ("all10", "all40", "y3"):
    DY["p_" + tgt] = np.nan
    for y in range(2019, 2027):
        te = DY.year == y
        if te.sum() == 0:
            continue
        first = DY.index[te].min(); tr = DY.index <= first - (H + 2)
        mu, sd = XD[tr].mean(), XD[tr].std()
        m = Ridge(alpha=10.0).fit((XD[tr] - mu) / sd, DY.loc[tr, tgt]); DY.loc[te, "p_" + tgt] = m.predict((XD[te] - mu) / sd)
T = DY[DY.p_all10.notna()].copy()
def top_vs_rest(sub, flag, col):
    a, b = sub[flag], sub[~flag]
    if len(a) < 3 or len(b) < 3:
        return "표본 부족"
    l, h = tenyr.diff_ci(a.rename(columns={col: "exc"}), b.rename(columns={col: "exc"}))
    return f"{a[col].mean()-b[col].mean():+.2f} [{l:+.2f}, {h:+.2f}] (날 {len(a)} vs {len(b)})"
for tgt in ("all10", "all40", "y3"):
    print(f"\n[나] 목표 {tgt} — 시험 날 {len(T)} · 예측과 실제 순위상관 {T['p_'+tgt].rank().corr(T[tgt].rank()):+.3f}")
    for seg, sub in (("전체", T), ("앞 2019~22", T[T.year <= 2022]), ("뒤 2023~26", T[T.year >= 2023])):
        thr = sub["p_" + tgt].quantile(.80)
        print(f"  {seg}: 예측 상위20% 날 − 나머지 {top_vs_rest(sub, sub['p_'+tgt] >= thr, tgt)} · 단순 A칸 − 나머지 {top_vs_rest(sub, sub.cell == 'A', tgt)}")
    na = T[T.cell != "A"]; thr = na["p_" + tgt].quantile(.80)
    print(f"  A칸 밖에서만: 예측 상위20% − 나머지 {top_vs_rest(na, na['p_'+tgt] >= thr, tgt)}")
DY.to_csv(OUT / "n_timing_days.csv", encoding="utf-8-sig")
print(f"\n끝 {time.time()-t0:.0f}s")
