# -*- coding: utf-8 -*-
"""2026-10 급락 사건의 40일 완결 바구니 값 (약속 P21 — RESEARCH_crash_depth_floor_20261030.md §5 의 사전 선언분).
읽기 전용. 10년 DB 는 2026-10-21 까지뿐이라 **운영 DB(ohlcv.db) 로 따로** 계산한다 — 10년 DB 값과 이어 붙이지 않는다.
방식은 crash_depth_floor_20261030.py 와 같게: 신호일 t 다음날(t+1) 종가 매수 → t+41 종가 매도 · 동일가중 ·
유니버스 = 코스피·코스닥 보통주(코드 끝 0), 금융/리츠/스팩 이름 제외 · 40일 안에 시세가 끊긴 종목 = 마지막 가격(+ −90% 감도) · 하루 ±35% 초과 창 제외 감도.
대조용으로 10년 DB 에 값이 있는 2026-07 두 사건(07-02 · 07-13)을 같은 운영 DB 식으로 다시 내어 두 DB 의 차이를 보인다.
실행: python -X utf8 research/crash_depth_oct2026_followup_20261212.py → research/out_crash_depth/oct2026_followup.csv"""
import os, sqlite3
from pathlib import Path
import numpy as np, pandas as pd

REPO = Path(__file__).resolve().parent.parent
OPS = os.environ.get("OHLCV_DB", str(REPO / ".." / "dh-q7m3k-data" / "ohlcv.db"))
TEN = os.environ.get("OHLCV_10Y_DB", str(REPO / ".." / "dh-q7m3k-data" / "ohlcv_10y.db"))
OUT = REPO / "research" / "out_crash_depth"; OUT.mkdir(exist_ok=True)
H = 40; DISC = 0.35; START = "20260401"
FIN_KW = ['금융', '은행', '증권', '보험', '캐피탈', '캐피털', '카드', '손해보험', '생명', '화재', '저축', '여신', '신탁', '리츠', '부동산투자', '스팩']
THRESH = [-5, -10, -15, -20]
CHECK = {"20260702": 2.9, "20260713": 8.4}          # 10년 DB 로 낸 값(메모 §2) — 대조용

con = sqlite3.connect(f"file:{OPS}?mode=ro", uri=True)
px = pd.read_sql("SELECT ticker, date, close, market FROM daily_ohlcv WHERE date >= ?", con, params=(START,))
ix = pd.read_sql("SELECT date, close FROM market_daily WHERE series='KOSPI'", con).set_index("date")["close"].sort_index().astype(float)
con.close()
con = sqlite3.connect(f"file:{TEN}?mode=ro", uri=True)
names = pd.read_sql("SELECT ticker, name FROM meta", con).set_index("ticker")["name"]; con.close()

mkt = px.groupby("ticker").market.last()
c = px.pivot_table(index="date", columns="ticker", values="close", aggfunc="last").sort_index(); c = c.where(c > 0)
dates = list(c.index); N = len(dates)
nm = names.reindex(c.columns)
keep = [(mkt[t] in ("KOSPI", "KOSDAQ", "KOSDAQ GLOBAL")) and t.endswith("0")
        and not (isinstance(n, str) and (any(w in n for w in FIN_KW) or "SPAC" in n.upper() or "REIT" in n.upper())) for t, n in zip(c.columns, nm)]
cu = c.loc[:, keep]
print(f"운영 DB {dates[0]}~{dates[-1]} · 날 {N} · 종목 {c.shape[1]} → 유니버스 {cu.shape[1]} (이름을 못 찾아 이름 거르기를 못 한 종목 {int(nm[keep].isna().sum())})")
cf = cu.ffill()                                        # 시세가 끊기면 마지막 가격
jump = cu.pct_change(fill_method=None).abs() > DISC
r20 = (ix / ix.shift(20) - 1) * 100
r20 = r20.reindex(dates)


def basket(d):
    i = dates.index(d)
    if i + 1 + H >= N:
        return None
    buy = cu.iloc[i + 1]; sell_raw = cu.iloc[i + 1 + H]; sell = cf.iloc[i + 1 + H]
    ok = buy.notna()
    r = (sell[ok] / buy[ok] - 1) * 100
    gone = ok & sell_raw.isna() & (cu.iloc[i + 1 + H - 5:i + 1 + H + 1].notna().sum() == 0)     # 끝 무렵 엿새 내내 시세 없음 = 끊긴 종목
    r90 = r.copy(); r90[gone[ok]] = -90.0
    inwin = jump.iloc[i + 2:i + 2 + H].any()
    rd = r[~inwin[ok]]
    ii = (ix.reindex(dates).iloc[i + 1 + H] / ix.reindex(dates).iloc[i + 1] - 1) * 100
    return dict(신호일=d, R20=round(float(r20.iloc[i]), 1), 매수일=dates[i + 1], 매도일=dates[i + 1 + H], 종목수=int(ok.sum()), 바구니40=round(float(r.mean()), 2), 중앙=round(float(r.median()), 2),
                플러스종목비율=round(float((r > 0).mean() * 100)), 끊긴종목=int(gone.sum()), 상폐m90=round(float(r90.mean()), 2), 불연속제외=round(float(rd.mean()), 2), 지수40=round(float(ii), 2))


rows = []
print("\n[대조] 10년 DB 값이 있는 사건을 운영 DB 식으로")
for d, v in CHECK.items():
    b = basket(d); b["구분"] = "대조"; b["10년DB값"] = v; rows.append(b)
    print(f"  {d}: 운영 DB {b['바구니40']:+.2f} · 10년 DB {v:+.1f} · 차 {b['바구니40'] - v:+.2f}%p · 종목 {b['종목수']}")

print("\n[2026-10 사건] 문턱에 처음 닿은 날(10월)")
last = dates[-1]
for th in THRESH:
    hit = [d for d in dates if d >= "20261001" and d <= "20261031" and r20[d] <= th]
    if not hit:
        print(f"  <= {th}%: 10월에 없음"); continue
    d = hit[0]; b = basket(d)
    if b is None:
        i = dates.index(d); done = N - 1 - (i + 1)
        print(f"  <= {th}%: {d} (R20 {r20[d]:+.1f}) · 매수 {dates[i + 1]} · 아직 미완결({done}/{H} — 운영 DB 끝 {last})")
        rows.append(dict(구분=f"<= {th}%", 신호일=d, R20=round(float(r20[d]), 1), 매수일=dates[i + 1], 매도일=None, 경과=f"{done}/{H}"))
        continue
    b["구분"] = f"<= {th}%"; rows.append(b)
    print(f"  <= {th}%: {d} (R20 {b['R20']:+.1f}) · 매수 {b['매수일']} → 매도 {b['매도일']} · 바구니 {b['바구니40']:+.2f}% (중앙 {b['중앙']:+.2f} · 플러스 종목 {b['플러스종목비율']}% · 종목 {b['종목수']} · 끊긴 {b['끊긴종목']}) "
          f"· 상폐 −90% {b['상폐m90']:+.2f} · 불연속 제외 {b['불연속제외']:+.2f} · 지수 {b['지수40']:+.2f}%")
pd.DataFrame(rows).to_csv(OUT / "oct2026_followup.csv", index=False, encoding="utf-8-sig")
