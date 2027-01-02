# -*- coding: utf-8 -*-
"""미래 정보·마감일 감사 (임시 스크립트). 읽기 전용 · 모든 쿼리에 date <= '20261103'.
실행: PYTHONIOENCODING=utf-8 python audit_lookahead.py [schema|main]
"""
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DUEL = HERE.parent
sys.path.insert(0, str(DUEL))
sys.path.insert(0, str(DUEL.parent))
import duel                                   # noqa: E402
from lib import tenyr                         # noqa: E402

CUT = "20261103"
DB10 = Path(tenyr.DB).resolve()
DBOP = DB10.parent / "ohlcv.db"


def ro(p):
    return sqlite3.connect(f"file:{Path(p).as_posix()}?mode=ro", uri=True)


def schema():
    for p in (DB10, DBOP):
        con = ro(p)
        print("==", p.name)
        for name, sql in con.execute("SELECT name, sql FROM sqlite_master WHERE type='table'"):
            if p == DBOP and name != "market_daily":
                continue
            print(name, "::", sql)
        con.close()
    con = ro(DB10)
    print("prices date range <=CUT:", con.execute("SELECT min(date), max(date), count(*) FROM prices WHERE date <= ?", (CUT,)).fetchone())
    print("prices rows > CUT (count only, 내용 안 읽음):", con.execute("SELECT count(*) FROM prices WHERE date > ?", (CUT,)).fetchone())
    print("index_daily series:", con.execute("SELECT series, min(date), max(date), count(*) FROM index_daily WHERE date <= ? GROUP BY series", (CUT,)).fetchall())
    print("index_daily rows > CUT (count):", con.execute("SELECT count(*) FROM index_daily WHERE date > ?", (CUT,)).fetchone())
    cols = [r[1] for r in con.execute("PRAGMA table_info(meta)")]
    print("meta cols:", cols)
    for c in cols:
        if any(k in c.lower() for k in ("fetch", "updat", "asof", "time", "date", "last", "first")):
            print("  meta", c, "min/max/distinct:", con.execute(f"SELECT min({c}), max({c}), count(distinct {c}) FROM meta").fetchone())
            print("   top:", con.execute(f"SELECT substr({c},1,10), count(*) FROM meta GROUP BY 1 ORDER BY 2 DESC LIMIT 8").fetchall())
    print("note top:", con.execute("SELECT note, count(*) FROM meta GROUP BY 1 ORDER BY 2 DESC LIMIT 8").fetchall())
    con.close()
    con = ro(DBOP)
    print("market_daily <=CUT:", con.execute("SELECT series, min(date), max(date), count(*) FROM market_daily WHERE date <= ? GROUP BY series", (CUT,)).fetchall())
    print("market_daily rows > CUT (count):", con.execute("SELECT count(*) FROM market_daily WHERE date > ?", (CUT,)).fetchone())
    print("market_daily cols:", [r[1] for r in con.execute("PRAGMA table_info(market_daily)")])
    con.close()
    import os, datetime
    for p in (DB10, DBOP):
        print(p.name, "파일 수정시각:", datetime.datetime.fromtimestamp(os.path.getmtime(p)), "크기", os.path.getsize(p))


# ── 마감일 조건을 쿼리에 넣은 패널(tenyr.Panel 과 같은 계산, 자르는 날 T 를 받는다) ──
def load_raw(T=CUT):
    assert T <= CUT
    con = ro(DB10)
    px = pd.read_sql("SELECT ticker, date, close, volume FROM prices WHERE date <= ?", con, params=(T,))
    meta = pd.read_sql("SELECT ticker, name, market, note FROM meta", con).set_index("ticker")
    ks10 = pd.read_sql("SELECT date, close FROM index_daily WHERE series='KOSPI' AND date <= ? ORDER BY date", con, params=(T,))
    con.close()
    return px, meta, ks10


def breadth_from(px, meta):
    close = px.pivot_table(index="date", columns="ticker", values="close", aggfunc="last").sort_index(); close = close.where(close > 0)
    vol = px.pivot_table(index="date", columns="ticker", values="volume", aggfunc="last").reindex(close.index)
    tick = list(close.columns)
    mk = meta.market.reindex(tick); nm = meta.name.reindex(tick).fillna("")
    in_u = np.array([tenyr._is_universe(t, m, n) for t, m, n in zip(tick, mk, nm)])
    cu = close.loc[:, in_u]; vu = vol.loc[:, in_u].fillna(0).values
    pen = (cu < 1000).fillna(True).values
    ma = cu.rolling(duel.C_MA, min_periods=duel.C_MA).mean()
    valid = cu.notna().values & (vu > 0) & (~pen) & ma.notna().values
    above = (cu.values > ma.values) & valid
    n = valid.sum(1)
    b = np.where(n >= duel.C_MIN, above.sum(1) / np.maximum(n, 1), np.nan)
    idx = [str(d) for d in cu.index]
    return pd.Series(b, index=idx), pd.Series(n, index=idx), cu, ma, valid


def kospi_full():
    con = ro(DB10)
    h = pd.read_sql("SELECT date, close FROM index_daily WHERE series='KOSPI' AND date <= ? ORDER BY date", con, params=(CUT,))
    con.close()
    last10 = h.date.astype(str).max()
    con = ro(DBOP)
    c = pd.read_sql("SELECT date, close FROM market_daily WHERE series='KOSPI' AND date <= ? ORDER BY date", con, params=(CUT,))
    con.close()
    h["date"] = h.date.astype(str); c["date"] = c.date.astype(str)
    return h.set_index("date")["close"].astype(float), c.set_index("date")["close"].astype(float), last10


def main():
    out = pd.read_csv(DUEL / "out" / "states.csv", dtype={"date": str}).set_index("date")
    print("states.csv:", out.index.min(), "~", out.index.max(), len(out), "행 · 최대 날짜 <= CUT:", out.index.max() <= CUT)
    for f in ("episodes.csv", "legs.csv"):
        d = pd.read_csv(DUEL / "out" / f, dtype=str)
        mx = max(d[c].dropna().max() for c in d.columns if c in ("peak", "trough", "alarm", "start", "end"))
        print(f, "최대 날짜", mx, mx <= CUT)

    h10, cop, last10 = kospi_full()
    ks = pd.concat([h10, cop[cop.index > last10]]).sort_index()
    print("\n[2] 지수: 10년 DB", h10.index.min(), "~", h10.index.max(), len(h10), "· 운영", cop.index.min(), "~", cop.index.max(), len(cop),
          "· 이은 것", ks.index.min(), "~", ks.index.max(), len(ks))

    px, meta, _ = load_raw(CUT)
    print("prices 행", len(px), "최대 날짜", px.date.max(), "· 중복(ticker,date):", int(px.duplicated(["ticker", "date"]).sum()))
    bF, nF, cuF, maF, validF = breadth_from(px, meta)
    SF = duel.states(ks, bF)
    # 0) 내 재계산(쿼리 마감 포함) == out/states.csv ?
    cols_num = ["close", "r20", "ma200", "rv20", "rv_thr", "breadth"]; cols_st = ["base", "A", "B", "C"]
    mine = SF[SF.index >= duel.EVAL_START]
    print("\n[0] 전체 재계산 vs states.csv: 행 수", len(mine), len(out), "· 날짜 같음", list(mine.index) == list(out.index))
    for c in cols_st:
        print("   상태", c, "다른 날:", int((mine[c].values != out[c].values).sum()))
    for c in cols_num:
        a, b = mine[c].round(6).values, out[c].values
        print("   값", c, "최대 차:", float(np.nanmax(np.abs(a - b))), "· NaN 자리 다름:", int((np.isnan(a) != np.isnan(b)).sum()))

    # 1) 절단 시험
    print("\n[1] 절단 시험 (T 이하 자료만으로 다시 계산 → T 이하 날짜가 전체 계산과 같은가)")
    for T in ("20180601", "20200228", "20240805", "20260701", "20261022", "20261103"):
        pxT = px[px.date <= T]
        bT, nT, *_ = breadth_from(pxT, meta)
        ksT = ks[ks.index <= T]
        ST = duel.states(ksT, bT)
        ref = SF[SF.index <= T]
        same_idx = list(ST.index) == list(ref.index)
        diffs = {c: int((ST[c].values != ref[c].values).sum()) for c in cols_st}
        nd = {}
        for c in cols_num:
            a, b = ST[c].values, ref[c].values
            both = ~(np.isnan(a) & np.isnan(b))
            nd[c] = float(np.nanmax(np.abs(np.where(both, a - b, 0)))) if both.any() else 0.0
            nd[c + "_nan"] = int((np.isnan(a) != np.isnan(b)).sum())
        print(f"   T={T}: 날 {len(ST)} · 날짜 같음 {same_idx} · 상태 다른 날 {diffs} · 값 최대 차 {nd}")
        # 유니버스 종목 수(절단 시 열이 줄어드는 것이 폭에 영향 없는지)
        print(f"        폭 유효 종목 수 T일: 절단 {int(nT.iloc[-1])} / 전체 {int(nF.reindex([nT.index[-1]]).iloc[0])}")

    # 1b) 한 칸 밀림 시험: 미래 하루를 크게 바꿔도 과거 상태가 그대로인가
    print("\n[1b] 교란 시험: T 다음 거래일부터 지수를 ×0.5, 종목을 ×0.5 로 바꿔도 T 이하 상태가 같은가")
    for T in ("20200228", "20240805"):
        ks2 = ks.copy(); ks2[ks2.index > T] *= 0.5
        px2 = px.copy(); px2.loc[px2.date > T, "close"] *= 0.5
        b2, *_ = breadth_from(px2, meta)
        S2 = duel.states(ks2, b2)
        m = SF.index <= T
        print(f"   T={T}: 상태 다른 날(T 이하)", {c: int((S2[c].values[m] != SF[c].values[m]).sum()) for c in cols_st},
              "· T 뒤 다른 날(교란이 실제로 먹혔는지)", {c: int((S2[c].values[~m] != SF[c].values[~m]).sum()) for c in cols_st})

    # 1c) B 의 분위 창이 t 를 포함하지 않는지 손계산: 임의 날 t 에서 직접
    print("\n[1c] 손계산 대조(임의 날 5개): r20 · ma200 · rv20 · rv_thr(직전 252일, t 제외)")
    lr = np.log(ks / ks.shift(1))
    for d in ("20180601", "20200319", "20220930", "20240805", "20260701"):
        i = ks.index.get_loc(d)
        r20 = ks.iloc[i] / ks.iloc[i - 20] - 1
        ma = ks.iloc[i - 199:i + 1].mean()
        rv = lr.iloc[i - 19:i + 1].std()
        rvs = [lr.iloc[j - 19:j + 1].std() for j in range(i - 252, i)]
        thr = np.quantile(rvs, 0.8)
        row = SF.loc[d]
        print(f"   {d}: r20 {r20:.6f}/{row.r20:.6f} · ma200 {ma:.3f}/{row.ma200:.3f} · rv {rv:.6f}/{row.rv20:.6f} · thr {thr:.6f}/{row.rv_thr:.6f}"
              f" · base {int(r20 <= -0.05)}/{int(row.base)} · B {int(ks.iloc[i] < ma and rv >= thr)}/{int(row.B)}")

    # 1d) 수정주가: 종가/MA60 비교의 수정 계수 불변성 — 하루 ±40% 넘는 종가 점프(수정 안 된 사건 후보) 수
    print("\n[1d] 종목 종가의 하루 변동이 상·하한(±30%, 2015-06-15 전 ±15%)을 넘는 건수 = 수정이 안 된(또는 거래정지 뒤 재개) 흔적")
    ret = cuF / cuF.shift(1) - 1
    rv_ = ret.values
    dts = np.array(cuF.index)
    ev = (np.abs(rv_) > 0.31) & (dts[:, None] >= "20160104")
    print("   2016~ |일 수익| > 31% 건수:", int(ev.sum()), "· 그중 < −31%:", int((rv_[ev] < -0.31).sum()), "· > +31%:", int((rv_[ev] > 0.31).sum()),
          "· 종목·일 전체:", int((~np.isnan(rv_) & (dts[:, None] >= "20160104")).sum()))
    # 연속 거래일(어제도 종가 있음 & 오늘·어제 거래량>0) 로 좁히면
    vol = px.pivot_table(index="date", columns="ticker", values="volume", aggfunc="last").reindex(index=cuF.index, columns=cuF.columns).fillna(0).values
    cont = ev & (vol > 0) & (np.vstack([np.zeros((1, vol.shape[1])), vol[:-1]]) > 0)
    print("   그중 어제·오늘 모두 거래량 > 0:", int(cont.sum()))
    yr = pd.Series(dts[np.where(cont)[0]]).str[:4].value_counts().sort_index()
    print("   연도별:", yr.to_dict())
    # 이런 점프가 60일 창 안에 낀 종목·일을 빼면 폭이 얼마나 달라지나(민감도)
    jump = pd.DataFrame((np.abs(rv_) > 0.31), index=cuF.index, columns=cuF.columns)
    tainted = jump.rolling(60, min_periods=1).max().fillna(0).values.astype(bool)
    v2 = validF & ~tainted
    ab2 = (cuF.values > maF.values) & v2
    n2 = v2.sum(1)
    b2 = pd.Series(np.where(n2 >= duel.C_MIN, ab2.sum(1) / np.maximum(n2, 1), np.nan), index=bF.index)
    m = (bF.index >= "20160104")
    d = (b2 - bF)[m]
    print("   점프 낀 종목·일 제외 비율(평균):", float((validF & tainted)[m].sum() / validF[m].sum()))
    print("   폭 차이: 평균 %.5f · 최대 |차| %.5f" % (d.mean(), d.abs().max()))
    c1 = (bF <= duel.C_TH).astype(int)[m]; c2 = (b2 <= duel.C_TH).astype(int)[m]
    print("   C 상태가 달라지는 날:", int((c1 != c2).sum()), "/", int(m.sum()), "→", list(c1.index[(c1 != c2).values])[:20])

    # 1e) meta 가 미래 정보(현재 시점 시장 구분·이름·상폐 표시)를 쓰는가 — 폭에 쓰이는 것은 market/name 뿐
    tick = list(cuF.columns)
    last_seen = cuF.apply(lambda s: s.last_valid_index())
    print("\n[1e] 유니버스 종목", len(tick), "· 마지막 종가일이 10년 DB 끝보다 앞(=상폐·거래정지 포함):", int((last_seen < cuF.index.max()).sum()),
          "· note 에 delisted:", int(meta.note.reindex(tick).fillna("").str.contains("delisted").sum()))
    print("   meta market 분포(전체):", meta.market.value_counts(dropna=False).to_dict())
    in_all = px.ticker.unique()
    mk = meta.market.reindex(in_all)
    print("   prices 에 있는데 meta 에 없거나 market 이 유니버스 밖:", int(mk.isna().sum()), "/", len(in_all), "·", mk[~mk.isin(tenyr.MARKETS)].value_counts(dropna=False).to_dict())

    # 3) 지수 이상값
    print("\n[3] KOSPI 지수 종가: 하루 |등락| > 10% 인 날")
    r = ks / ks.shift(1) - 1
    big = r[r.abs() > 0.10]
    for d, v in big.items():
        i = ks.index.get_loc(d)
        print(f"   {d}: {v*100:+.2f}%  ({ks.iloc[i-1]:.2f} → {ks.iloc[i]:.2f}) · 출처 {'10년 DB' if d <= last10 else '운영 DB'}")
    print("   건수:", len(big), "· 하루 |등락| > 7%:", [(d, round(v * 100, 2)) for d, v in r[r.abs() > 0.07].items()])
    print("   날짜 간격(달력일) > 7 인 곳:", [(a, b) for a, b in zip(ks.index[:-1], ks.index[1:])
                                     if (pd.Timestamp(b) - pd.Timestamp(a)).days > 7])
    print("   0·음수·NaN:", int((~(ks > 0)).sum()), "· 주말 날짜:", int(sum(pd.Timestamp(d).weekday() >= 5 for d in ks.index)))
    def span(a, b):
        s = ks[(ks.index >= a) & (ks.index <= b)]
        return f"{s.index[0]} {s.iloc[0]:.2f} → {s.index[-1]} {s.iloc[-1]:.2f} = {(s.iloc[-1]/s.iloc[0]-1)*100:+.2f}% ({len(s)}일)"
    print("   2026-02-26~03-04:", span("20260226", "20260304"))
    s = ks[(ks.index >= "20260220") & (ks.index <= "20260310")]
    print("   그 언저리 일별:", [(d, round(v, 2), round(x * 100, 2)) for d, v, x in zip(s.index, s.values, r.reindex(s.index).values)])
    y = ks[(ks.index >= "20250101")]
    lo = y[(y.index <= "20250630")].idxmin(); hi = y[(y.index >= lo) & (y.index <= "20260331")].idxmax()
    print(f"   2025 상반기 저점 {lo} {ks[lo]:.2f} → 2026-03 까지 고점 {hi} {ks[hi]:.2f} = {(ks[hi]/ks[lo]-1)*100:+.2f}%")
    print("   연말 종가:", {yy: round(float(ks[ks.index.str[:4] == yy].iloc[-1]), 2) for yy in sorted(set(ks.index.str[:4]))})
    print("   월별 등락 |x| > 15%:", {m: round(v * 100, 1) for m, v in (ks.groupby(ks.index.str[:6]).last().pct_change()).items() if abs(v) > 0.15})

    # 3b) 두 DB 겹치는 날 비교
    common = h10.index.intersection(cop.index)
    d = (h10.reindex(common) - cop.reindex(common))
    rel = d / cop.reindex(common)
    print(f"\n[3b] 두 DB 겹치는 날 {len(common)}개 ({common.min()}~{common.max()}) · 완전히 같은 날 {int((d == 0).sum())} · |차| > 0.005 인 날 {int((d.abs() > 0.005).sum())}"
          f" · 최대 |차| {d.abs().max():.4f} · 최대 |상대차| {rel.abs().max()*100:.4f}%")
    bad = d[d.abs() > 0.005]
    print("   다른 날(앞 20):", [(k, round(h10[k], 2), round(cop[k], 2)) for k in bad.index[:20]])
    only10 = h10.index[(h10.index >= cop.index.min())].difference(cop.index); onlyop = cop.index[cop.index <= last10].difference(h10.index)
    print("   겹치는 기간에 10년 DB 에만 있는 날:", list(only10)[:20], len(only10), "· 운영 DB 에만:", list(onlyop)[:20], len(onlyop))
    # 이음매: 10년 DB 끝 다음 날 수익
    i = ks.index.get_loc(last10)
    print("   이음매:", ks.index[i - 1], ks.iloc[i - 1], "|", last10, ks.iloc[i], "|", ks.index[i + 1] if i + 1 < len(ks) else None,
          ks.iloc[i + 1] if i + 1 < len(ks) else None, "· 이음매 뒤 날 수:", len(ks) - i - 1)
    # 운영 DB 로 통째 바꿔 계산하면(겹치는 기간) 기준선·A·B 가 달라지나
    ks_alt = pd.concat([h10[h10.index < cop.index.min()], cop]).sort_index()
    S_alt = duel.states(ks_alt, bF)
    ci = SF.index.intersection(S_alt.index); ci = ci[ci >= duel.EVAL_START]
    print("   겹치는 기간을 운영 DB 값으로 바꿨을 때 상태 다른 날:", {c: int((S_alt.loc[ci, c].values != SF.loc[ci, c].values).sum()) for c in ("base", "A", "B")},
          "· 날짜 집합 같음:", len(ci) == int((SF.index >= duel.EVAL_START).sum()) == int((S_alt.index >= duel.EVAL_START).sum()))

    # 종목 날짜 vs 지수 날짜
    pd_ = set(bF.index); kd = set(ks.index[ks.index <= last10])
    print("\n[2b] 종목 날짜 − 지수 날짜:", sorted(pd_ - kd)[:10], len(pd_ - kd), "· 지수 날짜 − 종목 날짜(10년 DB 구간):", sorted(kd - pd_)[:10], len(kd - pd_))
    print("   폭 NaN 인 날(2016~10년 DB 끝):", int(SF[(SF.index >= '20160104') & (SF.index <= last10)].breadth.isna().sum()))

    # 4) 지그재그·구간·전환 손계산
    print("\n[4] 손계산 예제")
    px_ = np.array([100, 110, 120, 101, 95, 90, 104, 108, 125, 106, 100, 99, 120], float)
    # 손: 고점 i=2(120). i=3: 101 <= 102 → 하락 확정, H@2. 저점 i=5(90). i=6: 104 >= 103.5 → L@5 확정. 고점 i=8(125). i=9: 106 <= 106.25 → H@8.
    #     저점 i=11(99). i=12: 120 >= 113.85 → L@11 확정. 끝: up, hi=12 → (12,'H',False)
    piv = duel.zigzag(px_)
    exp = [(2, "H", True), (5, "L", True), (8, "H", True), (11, "L", True), (12, "H", False)]
    print("   zigzag:", piv, "· 기대:", exp, "· 같음", piv == exp)
    legs = duel.legs_of(px_)
    print("   legs:", legs)
    # 손: down 2~5, up 6~8(trough 5), down 8~11, up 12~12(trough 11, 진행 중)
    df = pd.DataFrame({"close": px_,
                       "base": [0, 0, 0, 1, 1, 1, 1, 0, 0, 0, 1, 1, 0],
                       "X":    [0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0]},
                      index=[f"202012{d:02d}" for d in range(22, 32)] + ["20210104", "20210105", "20210106"])
    res, eps = duel.evaluate(df, ["base", "X"], "toy")
    print("   날짜:", list(df.index))
    print("   up_days:", res["up_days"], "(손: 위치 6,7,8,12 = 4일 · 앞 3(12/28,29,30) · 뒤 1)")
    print("   legs:", res["legs"])
    for m in ("base", "X"):
        print("   ", m, {h: {k: res["models"][m][h][k] for k in ("switches", "whipsaw_n", "episodes", "no_alarm", "delay_mean", "D_dd_at_alarm_mean_abs_pct", "up_on_days", "up_on_late_days", "up_on_pure_days", "F_up_on_share")} for h in ("all", "front", "back")})
    for e in eps:
        print("   ", e)
    print("   손계산 기대: base 전환 위치 3,7,10,12 (4회) · 간격 4,3,2 → 10일 내 재전환 3 (마지막은 뒤가 없어 0) · 앞(12/22~31 = 위치 0~9) 전환 2 · 뒤 2")
    print("     base 하락1(2~5): 첫 켜짐 위치3 지연1 · 그때 101/120-1=-15.83% · 남은 90/101-1=-10.89% · 하락2(8~11, 고점 12/30 → front): 첫 켜짐 위치10 지연2 · 100/125-1=-20%")
    print("     X 하락1: 위치4 지연2 · 95/120-1=-20.83% · 하락2: 경보 없음 · 전체 99/125-1=-20.8%")
    print("     base 상승 켜짐: 위치6 (1일, 저점 뒤 20일 안) → F = 1/4")
    # 10일 경계: 간격이 정확히 10 이면 재전환으로 센다(<=), 11 이면 아니다
    s = np.zeros(40, int); s[5:15] = 1; s[20:31] = 1     # 전환 5,15,20,31 → 간격 10,5,11
    df2 = pd.DataFrame({"close": np.linspace(100, 101, 40), "base": s, "X": s}, index=[f"2019{m:02d}{d:02d}" for m in (1, 2) for d in range(1, 21)])
    r2, _ = duel.evaluate(df2, ["base"], "toy2")
    print("   10일 경계: 전환 위치 5,15,20,31 (간격 10,5,11) →", {k: r2["models"]["base"]["all"][k] for k in ("switches", "whipsaw_n")}, "(손: 4회 · 재전환 2)")
    # 실제 legs.csv 대조: 지그재그를 실제 지수에 다시 돌려 legs.csv 와 같은지 + 고점·저점이 실제 구간 극값인지
    L = pd.read_csv(DUEL / "out" / "legs.csv", dtype={"start": str, "end": str})
    for w, endd in (("main", last10), ("aux", CUT)):
        sub = ks[(ks.index >= duel.EVAL_START) & (ks.index <= endd)]
        lg = duel.legs_of(sub.values)
        mine = [(x["kind"], sub.index[x["start"]], sub.index[x["end"]]) for x in lg]
        ref = [tuple(x) for x in L[L.window == w][["kind", "start", "end"]].values]
        print(f"   legs.csv({w}) 재현 같음:", mine == ref, "· 구간 수", len(mine))
        for x in lg:
            seg = sub.iloc[x["start"] - (1 if x["kind"] == "up" else 0):x["end"] + 1]
            okx = (seg.idxmax() == seg.index[0] and seg.idxmin() == seg.index[-1]) if x["kind"] == "down" else (seg.idxmin() == seg.index[0] and seg.idxmax() == seg.index[-1])
            if not okx:
                print("     극값 아님:", x, seg.idxmax(), seg.idxmin())
    # 지그재그 자체가 미래를 본다(전환점 확정에 뒤 자료 필요)는 점: 절단 T 에서 구간이 달라지는 예
    for T in ("20200228", "20240805"):
        sub = ks[(ks.index >= duel.EVAL_START) & (ks.index <= T)]
        print(f"   지그재그 T={T} 절단 시 마지막 두 구간:", [(x["kind"], sub.index[x["start"]], sub.index[x["end"]], x["confirmed"]) for x in duel.legs_of(sub.values)[-2:]])
    # 평가 창 첫날/끝날 처리
    print("   평가 시작일:", mine_first := SF[SF.index >= duel.EVAL_START].index[0], "· 그 전날 상태(base,A,B):",
          SF[SF.index < duel.EVAL_START].iloc[-1][["base", "A", "B"]].to_dict(), "· 시작일 상태:", SF.loc[mine_first, ["base", "A", "B", "C"]].to_dict())
    print("   앞/뒤 경계:", [d for d in SF.index if "20201228" <= d <= "20210105"])


if __name__ == "__main__":
    (schema if (len(sys.argv) > 1 and sys.argv[1] == "schema") else main)()


def extra():
    """지수 튀는 날을 종목 자료·코스닥 지수와 맞대 보기 + 주 창 구간 재현 + 상승 구간 안 저점 밑 문제."""
    h10, cop, last10 = kospi_full()
    ks = pd.concat([h10, cop[cop.index > last10]]).sort_index()
    con = ro(DB10)
    kq = pd.read_sql("SELECT date, close FROM index_daily WHERE series='KOSDAQ' AND date <= ? ORDER BY date", con, params=(CUT,)).set_index("date")["close"]
    px = pd.read_sql("SELECT p.ticker, p.date, p.close, p.volume, p.change_pct, m.market FROM prices p JOIN meta m ON m.ticker=p.ticker "
                     "WHERE p.date >= '20251201' AND p.date <= ? AND m.market='KOSPI'", con, params=(CUT,))
    big = pd.read_sql("SELECT ticker, date, close, volume FROM prices WHERE ticker IN ('005930','000660') AND date >= '20260101' AND date <= ?", con, params=(CUT,))
    con.close()
    r = ks / ks.shift(1) - 1; rq = kq / kq.shift(1) - 1
    c = px.pivot(index="date", columns="ticker", values="close"); v = px.pivot(index="date", columns="ticker", values="volume")
    rr = (c / c.shift(1) - 1).where((v > 0) & (v.shift(1) > 0))
    # 거래대금 가중(전일 종가×거래량 대용) 은 시총이 없어 못 함 → 동일가중 평균·중앙값, 그리고 삼성전자·SK하이닉스
    b = big.pivot(index="date", columns="ticker", values="close"); rb = b / b.shift(1) - 1
    days = [d for d in r.index if d >= "20260101" and abs(r[d]) > 0.07]
    print("날짜 | KOSPI 지수 | KOSDAQ 지수 | 코스피 종목 동일가중 평균 · 중앙값 · 오른 비율 (n) | 005930 · 000660")
    for d in days:
        x = rr.loc[d].dropna() if d in rr.index else pd.Series(dtype=float)
        print(f"  {d} | {r[d]*100:+6.2f}% | {rq.get(d, np.nan)*100:+6.2f}% | {x.mean()*100:+6.2f}% · {x.median()*100:+6.2f}% · {(x>0).mean():.2f} ({len(x)}) | "
              f"{rb['005930'].get(d, np.nan)*100:+6.2f}% · {rb['000660'].get(d, np.nan)*100:+6.2f}%")
    print("2026-07-20~08-05 일별:")
    for d in ks.index[(ks.index >= "20260720") & (ks.index <= "20260805")]:
        x = rr.loc[d].dropna()
        print(f"  {d} KOSPI {ks[d]:9.2f} {r[d]*100:+6.2f}% | KOSDAQ {kq.get(d, np.nan):8.2f} {rq.get(d, np.nan)*100:+6.2f}% | 종목 평균 {x.mean()*100:+6.2f}% 중앙 {x.median()*100:+6.2f}% | 005930 {b['005930'].get(d, np.nan):.0f} · 000660 {b['000660'].get(d, np.nan):.0f}")
    # 2026 전체: 지수 일수익 vs 종목 동일가중 평균의 상관·회귀
    idx = [d for d in rr.index if d >= "20260102" and d in r.index]
    a = r.reindex(idx).values; m = rr.reindex(idx).mean(1).values
    print("2026 지수 일수익 vs 코스피 종목 동일가중 평균: 상관 %.3f · 지수 표준편차 %.2f%% · 종목평균 표준편차 %.2f%% · n %d" % (np.corrcoef(a, m)[0, 1], a.std() * 100, m.std() * 100, len(idx)))
    for yy in ("2018", "2020", "2022", "2024", "2025", "2026"):
        s = r[r.index.str[:4] == yy]
        print(f"   {yy}: 지수 일수익 표준편차 {s.std()*100:.2f}% · |r|>5% 날 {int((s.abs()>0.05).sum())} · 날 {len(s)}")
    # 주 창 재현
    out = pd.read_csv(DUEL / "out" / "states.csv", dtype={"date": str}).set_index("date")
    L = pd.read_csv(DUEL / "out" / "legs.csv", dtype={"start": str, "end": str})
    bend = "20261021"
    sub = ks[(ks.index >= duel.EVAL_START) & (ks.index <= bend)]
    lg = duel.legs_of(sub.values)
    mine = [(x["kind"], sub.index[x["start"]], sub.index[x["end"]]) for x in lg]
    ref = [tuple(x) for x in L[L.window == "main"][["kind", "start", "end"]].values]
    print("legs.csv(main, 끝 20261021) 재현 같음:", mine == ref)
    # 상승 구간 안에서 직전 저점 밑으로 내려간 날
    for w, endd in (("main", bend), ("aux", CUT)):
        sub = ks[(ks.index >= duel.EVAL_START) & (ks.index <= endd)]
        for x in duel.legs_of(sub.values):
            if x["kind"] == "up":
                seg = sub.iloc[x["trough"]:x["end"] + 1]
                below = seg[seg < seg.iloc[0]]
                if len(below) or seg.idxmax() != seg.index[-1]:
                    print(f"   [{w}] 상승 구간 {seg.index[1]}~{seg.index[-1]} (저점 {seg.index[0]} {seg.iloc[0]:.2f}): 저점 밑 날 {len(below)}개 {list(below.index)[:5]} 최저 {seg.min():.2f}({seg.idxmin()}) · 구간 최고 {seg.max():.2f}({seg.idxmax()}) · 끝 값 {seg.iloc[-1]:.2f}")
            else:
                seg = sub.iloc[x["start"]:x["end"] + 1]
                if seg.idxmax() != seg.index[0] or seg.idxmin() != seg.index[-1]:
                    print(f"   [{w}] 하락 구간 {seg.index[0]}~{seg.index[-1]}: 극값 어긋남 max {seg.idxmax()} min {seg.idxmin()}")
    # 폭 NaN 날
    m = out[(out.index <= bend) & out.breadth.isna()]
    print("폭 NaN 날:", list(m.index), "· 그날 C:", m.C.tolist(), "· 전날/다음날 C:", [out.C.iloc[out.index.get_loc(d) - 1] for d in m.index], [out.C.iloc[out.index.get_loc(d) + 1] for d in m.index])
    con = ro(DB10)
    for d in m.index:
        print("   ", d, "prices 행 수:", con.execute("SELECT count(*), sum(volume>0) FROM prices WHERE date=? AND date <= ?", (d, CUT)).fetchone())
    # 종목 자료가 없는 지수 날(2016~)
    pdays = {x[0] for x in con.execute("SELECT DISTINCT date FROM prices WHERE date <= ?", (CUT,))}
    print("2016~10년 DB 끝, 지수는 있는데 종목 행이 없는 날:", [d for d in h10.index if d >= "20160104" and d not in pdays])
    cnt = pd.read_sql("SELECT date, count(*) n FROM prices WHERE date >= '20160104' AND date <= ? GROUP BY date", con, params=(CUT,)).set_index("date")["n"]
    print("종목 행 수가 전날의 70% 미만인 날:", [(d, int(n)) for d, n, p in zip(cnt.index, cnt.values, cnt.shift(1).values) if p == p and n < 0.7 * p])
    print("prices.source 분포:", con.execute("SELECT source, count(*), min(date), max(date) FROM prices WHERE date <= ? GROUP BY source", (CUT,)).fetchall())
    print("meta listed/delisted/status 예:", con.execute("SELECT status, count(*), min(listed), max(listed), min(delisted), max(delisted) FROM meta GROUP BY status").fetchall())
    con.close()


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "extra":
    extra()
