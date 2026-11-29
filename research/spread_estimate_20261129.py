# -*- coding: utf-8 -*-
"""실제 목록 종목의 호가 차(스프레드) 어림 — 메모 RESEARCH_spread_estimate_20261129.md §0 조건 그대로. 읽기 전용.
재는 것: 한 호가 바닥(호가 단위/종가) · Corwin–Schultz(2012) 고저 추정 · Abdi–Ranaldo(2017) 종가·고저 추정 · 20일 거래대금 중앙값.
누구: v30·v32a·lv_b·lv_e 의 run·시장별 점수 상위 10(20260901~, v32a 는 20261026~) + 같은 날 전 종목 거래대금 3분위.
실행: python research/spread_estimate_20261129.py   → research/out_spread_estimate/*.csv"""
import os, sqlite3, sys
from pathlib import Path
import numpy as np, pandas as pd

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "research" / "out_spread_estimate"; OUT.mkdir(exist_ok=True)
HIST = REPO / "history.db"; OHL = REPO / ".." / "dh-q7m3k-data" / "ohlcv.db"
ro = lambda p: sqlite3.connect("file:" + str(p.resolve()).replace("\\", "/") + "?mode=ro", uri=True)
START, END, WIN, MINOBS, TOP, SEED, K = "20260901", "20261127", 20, 10, 10, 7, 2000
FIXED = 0.235          # 왕복 고정비 %(세금 0.20 + 수수료·유관 0.035) — AUTOMATION_BACKLOG 11/7
MODELS = [("v30", "v3_scores", "final_score_v3", START), ("v32a", "v3_scores", "final_score_v3", "20261026"),
          ("lv_b", "lowvol_scores", "lowvol_score", START), ("lv_e", "lowvol_scores", "lowvol_score", START)]
TICKS = [(2000, 1), (5000, 5), (20000, 10), (50000, 50), (200000, 100), (500000, 500), (np.inf, 1000)]   # 2023-01-25 통합 호가 단위


def tick_of(p):
    out = np.full(p.shape, np.nan)
    lo = 0
    for hi, t in TICKS:
        out[(p >= lo) & (p < hi)] = t
        lo = hi
    return out


def main():
    rng = np.random.default_rng(SEED)
    px = pd.read_sql("SELECT ticker, date, open, high, low, close, volume, market FROM daily_ohlcv WHERE date >= '20260601' AND date <= ?", ro(OHL), params=(END,))
    px["ticker"] = px.ticker.astype(str).str.zfill(6)
    mk = px.drop_duplicates("ticker", keep="last").set_index("ticker").market.str.upper()
    piv = lambda c: px.pivot_table(index="date", columns="ticker", values=c, aggfunc="last").sort_index()
    Hh, Ll, Cc, Vv = piv("high"), piv("low"), piv("close"), piv("volume")
    bad = (Vv.fillna(0) <= 0) | (Hh <= 0) | (Ll <= 0) | (Cc <= 0) | (Hh < Ll)
    Hh, Ll, Cc = Hh.mask(bad), Ll.mask(bad), Cc.mask(bad)
    dates = list(Cc.index); di = {d: i for i, d in enumerate(dates)}
    print(f"시세 {dates[0]}~{dates[-1]} · {len(dates)}일 · {Cc.shape[1]}종목")

    # 호가 단위표 검증: 최근 60일 종가가 그 구간 단위의 배수인 비율
    rec = Cc.iloc[-60:].values.ravel(); rec = rec[~np.isnan(rec)]
    tk = tick_of(rec)
    chk = pd.DataFrame({"p": rec, "t": tk}); chk["ok"] = (chk.p % chk.t == 0)
    print("호가 단위표 검증(최근 60일 종가가 단위의 배수인 비율):", chk.groupby("t").ok.agg(["mean", "size"]).round(4).to_dict("index"))

    # ① 한 호가 바닥(%)
    TF = pd.DataFrame(tick_of(Cc.values) / Cc.values * 100, index=Cc.index, columns=Cc.columns)
    # ② Corwin–Schultz 이틀 추정 → 20일 평균
    lh, ll, lc = np.log(Hh), np.log(Ll), np.log(Cc)
    pc = lc.shift(1)
    up = (ll - pc).clip(lower=0); dn = (pc - lh).clip(lower=0)      # 밤사이 갭 보정: 전일 종가가 오늘 범위 밖이면 범위를 옮긴다
    ah, al = lh - up + dn, ll - up + dn
    b = (ah - al) ** 2 + (lh.shift(1) - ll.shift(1)) ** 2
    g = (np.maximum(ah, lh.shift(1)) - np.minimum(al, ll.shift(1))) ** 2
    k = 3 - 2 * np.sqrt(2)
    a = (np.sqrt(2 * b) - np.sqrt(b)) / k - np.sqrt(g / k)
    cs2 = (2 * (np.exp(a) - 1) / (1 + np.exp(a))).clip(lower=0)
    CS = cs2.rolling(WIN, min_periods=MINOBS).mean() * 100
    CS_raw = (2 * (np.exp(a) - 1) / (1 + np.exp(a))).rolling(WIN, min_periods=MINOBS).mean() * 100      # 음수를 그대로 둔 평균(참고)
    # ③ Abdi–Ranaldo: S^2 = 4 E[(c_t − η_t)(c_t − η_{t+1})]
    eta = (lh + ll) / 2
    x = (lc - eta) * (lc - eta.shift(-1))
    ARX = x.shift(1).rolling(WIN, min_periods=MINOBS).mean()                                    # 부호를 살린 20일 평균(shift(1): η_{t+1} 가 신호일 이내가 되게)
    AR = np.sqrt((4 * ARX).clip(lower=0)) * 100
    # 거래대금(억) 20일 중앙값
    VAL = (Cc * Vv / 1e8).rolling(WIN, min_periods=MINOBS).median()

    M = {"tick": TF, "cs": CS, "cs_raw": CS_raw, "ar": AR, "arx": ARX, "val": VAL, "close": Cc}
    hist = ro(HIST)
    rows = []
    for mid, tbl, col, start in MODELS:
        S = pd.read_sql(f"SELECT run_id, market, ticker, {col} AS score FROM {tbl} WHERE model_id=? AND run_id >= ? AND run_id <= ?", hist, params=(mid, start, END))
        S["ticker"] = S.ticker.astype(str).str.zfill(6); S["run_id"] = S.run_id.astype(str); S["market"] = S.market.str.lower()
        for (rid, mkt), gm in S.groupby(["run_id", "market"]):
            if rid not in di:
                continue
            for t in gm.nlargest(TOP, "score").ticker:
                r = {"model": mid, "run": rid, "market": mkt, "ticker": t}
                for name, df in M.items():
                    r[name] = df.at[rid, t] if t in df.columns else np.nan
                rows.append(r)
    P = pd.DataFrame(rows)
    P["week"] = pd.to_datetime(P.run).dt.strftime("%G%V")
    P.to_csv(OUT / "picks.csv", index=False, encoding="utf-8-sig")

    # 견줄 집단: 날마다 전 종목(코스피·코스닥, 1,000원 이상, 거래 있음) 거래대금 3분위
    urows = []
    run_days = sorted(P.run.unique())
    for rid in run_days:
        ok = (Cc.loc[rid] >= 1000) & VAL.loc[rid].notna() & mk.reindex(Cc.columns).isin(["KOSPI", "KOSDAQ"]).values
        v = VAL.loc[rid][ok]
        q = pd.qcut(v, 3, labels=["거래대금 하위 1/3", "중간 1/3", "상위 1/3"])
        for lab in q.cat.categories:
            tt = q.index[q == lab]
            urows.append({"model": f"전 종목·{lab}", "run": rid, "market": "all", "arp": float(np.sqrt(max(4 * np.nanmean(ARX.loc[rid, tt]), 0)) * 100), **{n: np.nanmean(df.loc[rid, tt]) if n != "val" else np.nanmedian(df.loc[rid, tt]) for n, df in M.items()}})
        top20 = v.nlargest(20).index
        urows.append({"model": "거래대금 상위 20(온전성 확인)", "run": rid, "market": "all", "arp": float(np.sqrt(max(4 * np.nanmean(ARX.loc[rid, top20]), 0)) * 100), **{n: np.nanmean(df.loc[rid, top20]) if n != "val" else np.nanmedian(df.loc[rid, top20]) for n, df in M.items()}})
        for lab2, lo_, hi_ in (("거래대금 21~100위", 20, 100), ("거래대금 101~300위", 100, 300)):
            tt2 = v.nlargest(hi_).index[lo_:]
            urows.append({"model": lab2, "run": rid, "market": "all", "arp": float(np.sqrt(max(4 * np.nanmean(ARX.loc[rid, tt2]), 0)) * 100), **{n: np.nanmean(df.loc[rid, tt2]) if n != "val" else np.nanmedian(df.loc[rid, tt2]) for n, df in M.items()}})
    U = pd.DataFrame(urows); U["week"] = pd.to_datetime(U.run).dt.strftime("%G%V")

    def ci(df, col):
        by = df.groupby("week")[col].apply(lambda s: s.dropna().values)
        wk = list(by.index)
        if len(wk) < 3:
            return (np.nan, np.nan)
        ms = [np.concatenate([by[w] for w in rng.choice(wk, len(wk))]).mean() for _ in range(K)]
        return float(np.percentile(ms, 2.5)), float(np.percentile(ms, 97.5))

    def table(label, B):
        out = []
        for mid, g in B.groupby("model", sort=False):
            r = {"집단": mid, "run": g.run.nunique(), "주": g.week.nunique()}
            for c, nm in (("tick", "한 호가 바닥"), ("cs", "고저 추정"), ("ar", "종가·고저 추정")):
                lo, hi = ci(g, c)
                r[nm] = f"{g[c].mean():.2f} [{lo:.2f}, {hi:.2f}]"
            lo, hi = ci(g, "cs_raw"); r["고저·음수 포함"] = f"{g.cs_raw.mean():.2f} [{lo:.2f}, {hi:.2f}]"
            if "arp" in g:
                lo, hi = ci(g, "arp"); r["종가·고저·바구니 합산"] = f"{g.arp.mean():.2f} [{lo:.2f}, {hi:.2f}]"
            r["거래대금 중앙(억)"] = f"{g.val.median():.1f}"
            out.append(r)
        T = pd.DataFrame(out); print(f"\n== {label}"); print(T.to_string(index=False)); return T

    # run 바구니 평균(시장 합쳐서)
    arp = lambda v: float(np.sqrt(max(4 * np.nanmean(v), 0)) * 100)
    B = P.groupby(["model", "run", "week"], sort=False).agg(tick=("tick", "mean"), cs=("cs", "mean"), cs_raw=("cs_raw", "mean"), ar=("ar", "mean"), arp=("arx", arp), val=("val", "median")).reset_index()
    T1 = table("목록별 — run 바구니 평균(두 시장 합쳐 20종목) · %", B)
    Bm = P.groupby(["model", "market", "run", "week"], sort=False).agg(tick=("tick", "mean"), cs=("cs", "mean"), cs_raw=("cs_raw", "mean"), ar=("ar", "mean"), arp=("arx", arp), val=("val", "median")).reset_index()
    Bm["model"] = Bm.model + "·" + Bm.market
    T2 = table("목록 × 시장 — run 바구니 평균(시장별 10종목) · %", Bm)
    T3 = table("견줄 집단 — 같은 날 전 종목 · %", U)
    pd.concat([T1.assign(표="목록"), T2.assign(표="목록×시장"), T3.assign(표="견줄 집단")]).to_csv(OUT / "summary.csv", index=False, encoding="utf-8-sig")

    print("\n== 기간별(고저·음수 포함 / 종가·고저·바구니 합산) — 9월 · 10월 · 11월")
    for lab_, g0 in (("목록", B), ("견줄 집단", U)):
        g0 = g0.assign(ym=g0.run.str[:6])
        print(g0.pivot_table(index="model", columns="ym", values=["cs_raw", "arp"], aggfunc="mean", sort=False).round(2).to_string())
    neg = (2 * (np.exp(a) - 1) / (1 + np.exp(a)))
    lastw = neg.iloc[-WIN:]
    print(f"이틀 고저 추정이 음수인 비율(마지막 20일 · 전 종목): {(lastw < 0).values[~np.isnan(lastw.values)].mean()*100:.0f}%")

    print("\n== 목록 안 분포(종목·날 단위) — 종가·고저 추정 기준")
    d = []
    for mid, g in P.groupby("model", sort=False):
        a_ = g.ar.dropna()
        d.append({"목록": mid, "종목·날": len(g), "추정 가능": len(a_), "중앙": round(a_.median(), 2), "0.265% 넘는 비율": round((a_ > 0.5 - FIXED).mean() * 100, 0), "0.765% 넘는 비율": round((a_ > 1.0 - FIXED).mean() * 100, 0),
                  "한 호가 0.2% 이상 비율": round((g.tick >= 0.2).mean() * 100, 0), "종가 중앙(원)": int(g.close.median()), "거래대금 5억 미만 비율": round((g.val < 5).mean() * 100, 0), "서로 다른 종목": g.ticker.nunique()})
    D = pd.DataFrame(d); print(D.to_string(index=False)); D.to_csv(OUT / "within.csv", index=False, encoding="utf-8-sig")

    print("\n== 두 추정법의 일치(종목·날 단위 순위 상관) · 거래대금과의 관계")
    from scipy.stats import spearmanr
    allp = P.dropna(subset=["cs", "ar", "val"])
    print(f"고저↔종가·고저 {spearmanr(allp.cs, allp.ar)[0]:+.2f} · 종가·고저↔거래대금 {spearmanr(allp.ar, allp.val)[0]:+.2f} · 고저↔거래대금 {spearmanr(allp.cs, allp.val)[0]:+.2f} · 한 호가↔거래대금 {spearmanr(allp.tick, allp.val)[0]:+.2f} (n={len(allp)})")
    # 전 종목 단면에서도(마지막 날)
    last = run_days[-1]
    okl = (Cc.loc[last] >= 1000) & VAL.loc[last].notna()
    x_ = pd.DataFrame({"cs": CS.loc[last], "ar": AR.loc[last], "val": VAL.loc[last], "tick": TF.loc[last]})[okl].dropna()
    print(f"전 종목 {last} 단면: 고저↔종가·고저 {spearmanr(x_.cs, x_.ar)[0]:+.2f} · 종가·고저↔거래대금 {spearmanr(x_.ar, x_.val)[0]:+.2f} · 고저↔거래대금 {spearmanr(x_.cs, x_.val)[0]:+.2f} (n={len(x_)})")

    print("\n== 흔들림과 섞이는지: 20일 일수익 표준편차와의 순위 상관(전 종목 마지막 날)")
    vol20 = (lc - lc.shift(1)).rolling(WIN, min_periods=MINOBS).std().loc[last] * 100
    y_ = x_.join(vol20.rename("vol")).dropna()
    print(f"고저↔흔들림 {spearmanr(y_.cs, y_.vol)[0]:+.2f} · 종가·고저↔흔들림 {spearmanr(y_.ar, y_.vol)[0]:+.2f} · 거래대금↔흔들림 {spearmanr(y_.val, y_.vol)[0]:+.2f}")


if __name__ == "__main__":
    main()
