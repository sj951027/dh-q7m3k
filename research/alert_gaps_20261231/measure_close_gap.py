# -*- coding: utf-8 -*-
"""상위 10 추천가·체결 가정에서 네이버 종가(시세 DB)와 KRX 정규장 종가가 얼마나 어긋나는지 — 읽기 전용(2026-12-31).

재는 자리 셋(성적표 build_scoreboard.py 규칙 그대로: 시장별 상위 10 · 다음 거래일 종가에 사서 40거래일 뒤 종가에 판다):
  추천가 = 앵커일 t 의 종가(목록에 찍히는 값) · 체결가 = t+1 종가 · 청산가 = t+1+40 종가
KRX 종가 = daily_flows.close 가운데 받은 날(fetched_at)이 그 날짜보다 뒤인 행만(pitfalls/data.md 12/20). PER×EPS 로 따로 확인한다.
**수익률은 찍지 않는다** — 두 종가의 '차이'만 낸다. lv_e 의 2차 창(앵커 11/04~)은 읽은 뒤 바로 버린다(칸 수만). ls_t1 은 청산 쪽을 계산하지 않는다.
실행: python -B -X utf8 research/alert_gaps_20261231/measure_close_gap.py   (1분 안팎 · out/ 에 csv)
"""
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
import leaderboard as lb  # noqa: E402

START, CUT, LV_E_W2 = "20260501", "20260914", "20261104"
H, TOP, MIN_BASKET = 40, 10, 5                     # build_scoreboard.py 와 같은 값
ADJ = 0.02                                         # 앞뒤 5일 비율의 가운데값이 1 에서 이만큼 벗어나면 액면·병합·배당 조정으로 보고 그 칸을 뺀다
SRC = {"v30": ("v3_scores", "final_score_v3"), "v32a": ("v3_scores", "final_score_v3"),
       "lv_b": ("lowvol_scores", "lowvol_score"), "lv_e": ("lowvol_scores", "lowvol_score"),
       "le_a": ("wu_scores", "wu_score"), "sv_a": ("wu_scores", "wu_score"), "sv_b": ("wu_scores", "wu_score"),
       "qs_a": ("wu_scores", "wu_score"), "px_a": ("wu_scores", "wu_score")}
RNG = np.random.default_rng(7)


def ro(p):
    return sqlite3.connect(f"file:{p}?mode=ro", uri=True)


def load():
    def rd(sql, p):                                    # 연결을 따로 열어 네 표를 동시에 읽는다(읽기 전용)
        c = ro(lb.OHLCV_DB)
        try:
            return pd.read_sql(sql, c, params=(p,))
        finally:
            c.close()
    q = "SELECT ticker,date,low,high,close,change_pct,market FROM {} WHERE date>=?"
    with ThreadPoolExecutor(4) as ex:
        f = [ex.submit(rd, q.format("daily_ohlcv"), START), ex.submit(rd, q.format("daily_ohlcv_extra"), START),
             ex.submit(rd, "SELECT ticker,date,close,fetched_at FROM daily_flows WHERE date>=? AND close>0", START),
             ex.submit(rd, "SELECT ticker,date,per,eps FROM valuation_daily WHERE date>=? AND per>0 AND eps>0", CUT)]
        m0, e0, fl, va = [x.result() for x in f]
    main_days = sorted(m0.date.unique()); px = pd.concat([m0, e0]).drop_duplicates(["ticker", "date"])
    n0 = len(fl); fl = fl[fl.fetched_at.astype(str).str[:8] > fl.date]
    print(f"KRX 종가로 쓴 행 {len(fl):,} (그날 받은 채로 남아 뺀 행 {n0 - len(fl):,})")
    N = px.pivot(index="date", columns="ticker", values="close").reindex(main_days); N = N.where(N > 0)
    C = px.pivot(index="date", columns="ticker", values="change_pct").reindex(main_days)
    K = fl.pivot(index="date", columns="ticker", values="close").reindex(index=main_days, columns=N.columns)
    LO, HI = [px.pivot(index="date", columns="ticker", values=c).reindex(main_days) for c in ("low", "high")]
    F = (N / K).rolling(11, center=True, min_periods=4).median()      # 액면·병합 조정 비율(없으면 1 근처)
    # KRX 종가는 그날 거래된 값이므로 그날 저가~고가 안에 있어야 한다. 밖이면 수급표 값이 틀린 것으로 보고 그 칸을 버린다.
    f1 = F.where((F - 1).abs() > ADJ, 1.0)                            # 조정이 없는 칸은 값 그대로 견준다(가운데값의 잔 흔들림을 곱하지 않는다)
    out = (LO > 0) & K.notna() & ((K * f1 < LO * .995) | (K * f1 > HI * 1.005))
    late = out.loc[CUT:]; nk = K.loc[CUT:].notna().sum().sum()
    print(f"[확인] 수급표 종가가 그날 저가~고가 밖(9/14~): {int(late.values.sum()):,}/{nk:,}칸({late.values.sum() / nk:.2%}) — 버림")
    K = K.where(~out)
    return N, K, F, C, va, px.groupby("ticker").market.last().str.lower()


def check_official(N, K, va):
    """KRX PER×EPS(소수 둘째 자리 반올림 폭 안)와 맞는 비율 — KRX 종가 열과 네이버 열을 각각."""
    a = va[va.date < K.index[-1]].copy()
    k = K.stack().rename("k"); n = N.stack().rename("n")
    a = a.set_index(["date", "ticker"]).join(k).join(n).dropna()
    p = a.per * a.eps; tol = 0.0051 * a.eps + 1        # PER 반올림 폭 × EPS + 1원
    use = tol / p < 0.002                              # 폭이 0.2% 보다 좁은 칸만(가려낼 힘이 있는 칸)
    a, p, tol = a[use], p[use], tol[use]
    print(f"[확인] PER×EPS 와 맞는 칸(9/14~, n={len(a):,}): 수급표 종가 {((a.k - p).abs() <= tol).mean():.1%} · 시세 DB 종가 {((a.n - p).abs() <= tol).mean():.1%}")


def boot_weeks(v, days, k=4000):
    """주 단위로 묶어 다시 뽑은 평균의 95% 구간."""
    s = pd.Series(np.asarray(v, float)); w = pd.to_datetime(pd.Series(list(days))).dt.strftime("%G%V").values
    g = s.groupby(w); sm, ct = g.sum().values, g.size().values
    i = RNG.integers(0, len(sm), (k, len(sm)))
    return np.percentile(sm[i].sum(1) / ct[i].sum(1), [2.5, 97.5]), len(sm)


def desc(g):
    a = g.abs()
    return {"n": len(g), "다름%": (a > 1e-9).mean() * 100, "중앙%": a.median() * 100, "90%분위%": a.quantile(.9) * 100,
            "99%분위%": a.quantile(.99) * 100, "최대%": a.max() * 100, "1%넘음%": (a > .01).mean() * 100, "3%넘음%": (a > .03).mean() * 100,
            "평균방향%": g.mean() * 100}


def tables():
    """점수 표를 표마다 한 번만 읽는다(모델마다 다시 읽으면 느리다)."""
    def rd(q):
        c = ro(REPO / "history.db")
        try:
            return pd.read_sql(q, c)
        finally:
            c.close()
    # 상위 10 만 쓰므로 run·시장마다 위에서 40행만 읽는다(동점 순서를 지키려고 원래 행 순서로 돌려준다)
    q = {t: f"""SELECT run_id,market,ticker,model_id,score FROM (SELECT rowid AS i,run_id,market,ticker,model_id,{c} AS score,
              ROW_NUMBER() OVER (PARTITION BY model_id,run_id,market ORDER BY {c} DESC) AS rn FROM {t}
              WHERE model_id IN ({','.join(repr(m) for m in SRC if SRC[m][0] == t)})) WHERE rn<=40 ORDER BY i""" for t, c in SRC.values()}
    q["large_final"] = "SELECT run_id,market,ticker,per,pbr,rim_spread,div_yield FROM large_final"
    with ThreadPoolExecutor(4) as ex:
        return dict(zip(q, ex.map(rd, q.values())))


def picks(tb, model, didx, excl, reg):
    if model == "ls_t1":
        lg = tb["large_final"]
        f = pd.DataFrame({"a": 1 / lg.per.where(lg.per > 0), "b": 1 / lg.pbr.where(lg.pbr > 0), "c": lg.rim_spread, "d": lg.div_yield})
        r = f.groupby(lg.run_id).rank(pct=True); lg["score"] = r.mean(axis=1).where(r.notna().sum(axis=1) >= 2); S = lg
    else:
        S = tb[SRC[model][0]]; S = S[S.model_id == model].copy()
    S["ticker"] = S.ticker.astype(str).str.zfill(6); S["run_id"] = S.run_id.astype(str); S["market"] = S.market.str.lower()
    out, dropped = [], 0
    for rid in sorted(lb.dedupe_by_anchor(S, didx, excl, reg=reg)):
        t = lb.anchor(rid, didx)
        if t is None:
            continue
        for m, g in S[S.run_id == rid].dropna(subset=["score"]).groupby("market"):
            top = list(g.nlargest(TOP, "score").ticker)
            if model == "lv_e" and rid >= LV_E_W2:
                dropped += len(top); continue
            out += [(model, rid, t, m, x) for x in top]
    return out, dropped


def main():
    def gates():
        c = ro(REPO / "history.db")
        try:
            return lb.build_gates(c, [])                       # 날짜 번호(didx)는 시세를 읽은 뒤 아래에서 만든다
        finally:
            c.close()
    with ThreadPoolExecutor(2) as ex:                          # 시세·점수·게이트를 동시에 읽는다
        ft, fg = ex.submit(tables), ex.submit(gates)
        N, K, F, C, va, mk = load(); tb, (partial, dbl, _) = ft.result(), fg.result()
    days = list(N.index); T = len(days); didx = {d: i for i, d in enumerate(days)}
    check_official(N, K, va)
    Q = N / K
    adj = (F - 1).abs() > ADJ
    G = (Q - 1).where(~adj)                                    # 어긋난 폭(네이버 ÷ KRX − 1)
    con = ro(REPO / "history.db")
    excl = partial | dbl
    rows = []
    got = [(m, *picks(tb, m, didx, excl, lb.REG_DATE.get(m))) for m in list(SRC) + ["ls_t1"]]
    for m, r, d in got:
        rows += r
        if d:
            print(f"[눈가림] {m} 앵커 {LV_E_W2}~ {d}칸은 가격과 맞대지 않고 버림")
    P = pd.DataFrame(rows, columns=["model", "rid", "t", "market", "ticker"])
    nm = pd.read_sql("SELECT run_id,ticker,price FROM stage3_final WHERE market IN ('kospi','kosdaq','KOSPI','KOSDAQ') AND run_id>=?", con, params=(CUT,)); con.close()

    # 0) 목록에 찍힌 가격이 정말 시세 DB 종가인가
    nm["ticker"] = nm.ticker.astype(str).str.zfill(6); nm["run_id"] = nm.run_id.astype(str)
    nm = nm[nm.run_id.isin(days)].set_index(["run_id", "ticker"]).price
    z = pd.concat([nm.rename("list"), N.stack().rename("n"), K.stack().rename("k")], axis=1, join="inner").dropna()
    print(f"[확인] 목록에 찍힌 가격(stage3 price, 9/14~, n={len(z):,}): 시세 DB 종가와 같음 {(z.list == z.n).mean():.1%} · KRX 종가와 같음 {(z.list == z.k).mean():.1%}")

    def at(df, off):
        i = P.t.values + off; j = df.columns.get_indexer(P.ticker); ok = (i < T) & (j >= 0)
        v = np.full(len(P), np.nan); v[ok] = df.values[i[ok], j[ok]]; return v
    ds = np.array(days + ["99999999"] * (H + 2))
    P["g_rec"], P["g_in"], P["g_out"] = at(G, 0), at(G, 1), at(G, 1 + H)
    P["d_rec"], P["d_in"], P["d_out"] = ds[P.t], ds[P.t + 1], ds[P.t + 1 + H]
    P["adj_in"], P["adj_out"] = at(adj.astype(float), 1), at(adj.astype(float), 1 + H)

    # 1) 추천가·체결가의 종목 칸 — 9/14 이후
    tab = []
    for m, g in P.groupby("model", sort=False):
        for lab, col, d in (("추천가(t)", "g_rec", "d_rec"), ("체결가(t+1)", "g_in", "d_in")):
            v = g[(g[d] >= CUT) & g[col].notna()]
            if len(v):
                tab.append({"모델": m, "자리": lab, **desc(v[col])})
    act = P[P.model.isin(["v30", "lv_b", "lv_e", "v32a"])]
    for mkt in ("kospi", "kosdaq"):
        v = act[(act.market == mkt) & (act.d_in >= CUT)].dropna(subset=["g_in"]).drop_duplicates(["d_in", "ticker"])
        tab.append({"모델": f"네 모델 합(겹침 제거)·{mkt}", "자리": "체결가(t+1)", **desc(v.g_in)})
    tab = pd.DataFrame(tab); print("\n[1] 종목 한 칸의 어긋남 |네이버÷KRX−1|\n" + tab.round(2).to_string(index=False))
    print("    조정(액면·병합 등)으로 뺀 칸: 체결 " + str(int(np.nansum(P[P.d_in >= CUT].adj_in))) + " · 청산 " + str(int(np.nansum(P[(P.d_out >= CUT) & (P.d_out < '99999999')].adj_out))))

    # 2) 바구니(시장별 상위 10) 체결가의 평균 어긋남
    b = P[P.d_in >= CUT].groupby(["model", "d_in", "market"], sort=False).g_in.agg(["mean", "count"]).reset_index(); b = b[b["count"] >= MIN_BASKET]
    bt = [{"모델": m, "바구니": len(g), "|평균| 중앙%": g["mean"].abs().median() * 100, "90%분위%": g["mean"].abs().quantile(.9) * 100,
           "최대%": g["mean"].abs().max() * 100, "평균방향%": g["mean"].mean() * 100, **dict(zip(("95%하", "95%상"), boot_weeks(g["mean"] * 100, g.d_in)[0])),
           "0.35% 넘는 바구니%": (g["mean"].abs() > .0035).mean() * 100} for m, g in b.groupby("model", sort=False)]
    bt = pd.DataFrame(bt); print("\n[2] 바구니 하나의 체결가 어긋남(왕복 비용 0.35% 와 견줌)\n" + bt.round(2).to_string(index=False))

    # 3) 40일 뒤 청산까지 끝난 매수분: 성적표 숫자가 KRX 종가로 쟀을 때보다 얼마나 다른가 — 차이만(%p)
    RN, RK = N.shift(-H) / N - 1, K.shift(-H) / K - 1
    bad = adj | adj.shift(-H, fill_value=False) | RN.isna() | RK.isna()
    # 조정이 창 '사이'에 끼면 시작·끝 비율의 가운데값이 서로 다르다 → 그 칸도 뺀다
    bad = bad | ((F.shift(-H) / F - 1).abs() > ADJ)
    D = (RN - RK).where(~bad) * 100
    base = {m: D.reindex(columns=mk.index[mk == m]).mean(axis=1) for m in ("kospi", "kosdaq")}
    res, per = [], []
    for m, g in P[P.model != "ls_t1"].groupby("model", sort=False):
        g = g[(g.t + 1 + H < T) & (g.d_out >= CUT)].copy()
        g["d"] = [D.values[t + 1, j] if j >= 0 else np.nan for t, j in zip(g.t, D.columns.get_indexer(g.ticker))]
        a = g.dropna(subset=["d"]).groupby(["d_in", "market"]).d.agg(["mean", "count"]).reset_index(); a = a[a["count"] >= MIN_BASKET]
        a["base"] = [base[k].get(d) for d, k in zip(a.d_in, a.market)]
        q = a.groupby("d_in").agg(buy=("mean", "mean"), base=("base", "mean")).reset_index(); q["exc"] = q.buy - q.base
        per.append(q.assign(model=m))
        for lab, s in (("산 날은 9/14 전(판 날만 섞임)", q[q.d_in < CUT]), ("산 날·판 날 모두 9/14 뒤", q[q.d_in >= CUT]), ("합", q)):
            if len(s) >= 4:
                ci, nw = boot_weeks(s.exc, s.d_in)
                res.append({"모델": m, "구간": lab, "매수일": len(s), "주": nw, "바구니 차%p": s.buy.mean(), "시장평균 차%p": s.base.mean(), "초과 차%p": s.exc.mean(),
                            "95%하": ci[0], "95%상": ci[1], "하루 최대|차|%p": s.exc.abs().max()})
    res = pd.DataFrame(res); print("\n[3] 성적표 40일 숫자의 차이(네이버로 잰 것 − KRX 로 잰 것, %p · 수준은 찍지 않음)\n" + res.round(2).to_string(index=False))

    # 4) 체결 가정: 모의 계좌의 상한가 규칙(change_pct ≥ 0.29)이 종가 종류에 따라 달라지는 칸
    KC = K / K.shift(1) - 1; bad1 = adj | adj.shift(1, fill_value=False)
    u = P[P.d_in >= CUT].copy(); u["n"], u["k"], u["b"] = [at(x, 1)[P.d_in.values >= CUT] for x in (C, KC, bad1.astype(float))]
    u = u[(u.b == 0) & u.n.notna() & u.k.notna()]
    a, b2 = u.n >= .29, u.k >= .29
    print(f"\n[4] 체결일 상한가 판별(칸 {len(u):,}): 둘 다 상한가 {int((a & b2).sum())} · KRX 만 상한가(정규장 종가엔 못 사는데 샀다고 침) {int((~a & b2).sum())} · 네이버만 {int((a & ~b2).sum())}")
    print(u[a != b2][["model", "d_in", "ticker", "n", "k"]].drop_duplicates(["d_in", "ticker"]).round(3).to_string(index=False))
    big = P[(P.d_in >= CUT) & (P.g_in.abs() > .05)].drop_duplicates(["d_in", "ticker"]).sort_values("g_in", key=abs, ascending=False)
    print(f"\n[5] 체결가가 5% 넘게 다른 칸(날짜×종목 {len(big)}):\n" + big[["model", "d_in", "ticker", "g_in"]].head(12).round(3).to_string(index=False))

    out = HERE / "out"; out.mkdir(exist_ok=True)
    tab.round(4).to_csv(out / "gap_cells.csv", index=False, encoding="utf-8-sig"); bt.round(4).to_csv(out / "gap_baskets.csv", index=False, encoding="utf-8-sig")
    res.round(4).to_csv(out / "gap_return_diff.csv", index=False, encoding="utf-8-sig")


if __name__ == "__main__":
    main()
