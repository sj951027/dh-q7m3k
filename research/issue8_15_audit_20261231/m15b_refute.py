# -*- coding: utf-8 -*-
"""price_jump.py 를 반박해 본다 — 되살린 칸 가운데 '되살리면 안 되는 날'이 실제로 있나(읽기 전용 · 수익은 안 찍는다: 날짜·개수·DB÷공식 비율만).
  A. 되살린 칸마다: 전날도 제한폭 가까이였나(상한가 다음 날) · 앞 10거래일 안 거래정지 · 신규상장 60거래일 안 · 권리락 등 배수 변화의 흔적
  B. 알려진 배수 단절 자리(backup_and_adj_guard_20261231/out/breaks.csv)를 판별 함수에 넣으면 어떻게 갈리나 — 12/29 주식배당락 7종목 포함
  C. 상한과 상관없이 모든 칸에서 '수준은 5% 안으로 이어지는데 실제로는 배수가 바뀐' 자리가 얼마나 있나(= 판별 함수의 눈먼 크기)
실행: python -X utf8 m15b_refute.py     산출: m15b_refute.txt · m15b_revived.csv"""
import os, sqlite3, sys
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("DQ_ROOT") or HERE.parents[1]).resolve(); os.chdir(ROOT); sys.path.insert(0, str(ROOT))
import leaderboard as L, large_verdict as LV, price_jump as PJ

out = []


def say(*a):
    out.append(" ".join(map(str, a))); print(out[-1])


base, _ = L.load_ohlcv(); close = LV.load_close_with_extra(); dates = [str(d) for d in close.index]; di = {d: i for i, d in enumerate(dates)}; col = {t: j for j, t in enumerate(close.columns)}
off = PJ.load_official(L.OHLCV_DB, close); C, O = close.to_numpy(float), off.to_numpy(float)
now, new = PJ.daily_change(close).to_numpy(), PJ.daily_change(close, off).to_numpy(); rev = (now > PJ.CAP) & ~(new > PJ.CAP)
con = sqlite3.connect(f"file:{L.OHLCV_DB}?mode=ro", uri=True)
need = sorted({close.columns[j] for i, j in zip(*np.where(now > PJ.CAP)) if dates[i] >= "20260914"}); qs = ",".join("?" * len(need))
px = pd.concat([pd.read_sql(f"SELECT ticker, date, close, change_pct, shares, is_suspended FROM {t} WHERE ticker IN ({qs})", con, params=need) for t in ("daily_ohlcv", "daily_ohlcv_extra")]).drop_duplicates(["ticker", "date"])
ev = pd.read_sql("SELECT ticker, rcept_dt, event_type, report_nm FROM dart_events WHERE rcept_dt >= '20260401'", con); con.close()
WORDS = ("유상증자", "무상증자", "유무상증자", "감자", "주식분할", "주식병합", "액면", "주식배당", "분할", "합병", "권리락", "배당락")
ev = ev[ev.report_nm.fillna("").apply(lambda z: any(w in z for w in WORDS))]
brk = pd.read_csv(ROOT / "research/backup_and_adj_guard_20261231/out/breaks.csv", dtype=dict(ticker=str, break_date=str, prev_date=str, first_seen_run=str))
cause = pd.read_csv(ROOT / "research/backup_and_adj_guard_20261231/out/classified.csv", dtype=str).set_index(["ticker", "break_date"])["cause"]

say("== A. 되살린 칸", int(rev.sum()), "·", int(rev[[di[d] for d in dates if d >= "20260914"]].sum()), "칸이 9/14 이후")
R = []
for i, j in zip(*np.where(rev)):
    t = close.columns[j]; p = px[px.ticker == t].set_index("date"); w = p.reindex(dates[max(0, i - 10):i + 1])
    prev = O[i - 1, j] / O[i - 2, j] - 1
    # 저장된 등락률은 그날 응답 안에서 나온 값 — 종가 비율과 0.5%p 넘게 다르면 전날 행과 배수가 다르거나 기준가가 바뀐 날
    r = p.loc[dates[i]]; stored = abs(r.change_pct - (C[i, j] / C[i - 1, j] - 1))
    s = p.shares.reindex(dates[max(0, i - 20):i + 21]).dropna(); q = C[:, j] / O[:, j]; b, a = PJ._level(q[max(0, i - 5):i]), PJ._level(q[i:i + 5])
    e = ev[(ev.ticker == t) & (ev.rcept_dt >= dates[max(0, i - 60)]) & (ev.rcept_dt <= dates[min(len(dates) - 1, i + 20)])]
    R.append(dict(date=dates[i], ticker=t, 본표=t in base.columns, 전날도_제한폭=bool(abs(prev) >= .29), 앞10일_정지=int((w.is_suspended == 1).sum()), 빈날=int(w.close.isna().sum()),
                  상장뒤_거래일=int(np.isfinite(C[:i, j]).sum()), 등락률_어긋남=bool(stored > .005), 주식수_변화=bool(len(s) and s.max() / s.min() > 1.01), 수준이동=round(a / b, 4),
                  단절자리_20일안=bool(((brk.ticker == t) & brk.break_date.map(lambda z: abs(di.get(z, -999) - i) <= 20)).any()), 공시=" | ".join((e.rcept_dt + " " + e.report_nm.str.strip()).head(4))))
R = pd.DataFrame(R); R.to_csv(HERE / "m15b_revived.csv", index=False, encoding="utf-8-sig")
say("  상한가 다음 날(전날 공식도 ±29% 이상):", int(R.전날도_제한폭.sum()), "· 앞 10거래일 안 정지:", int((R.앞10일_정지 > 0).sum()), "· 시세 빈 날:", int((R.빈날 > 0).sum()), "· 상장 60거래일 안:", int((R.상장뒤_거래일 < 60).sum()),
    "· 저장된 등락률과 어긋남:", int(R.등락률_어긋남.sum()), "· 앞뒤 20일 주식수 1% 넘게 변화:", int(R.주식수_변화.sum()), "· 알려진 단절 자리 20거래일 안:", int(R.단절자리_20일안.sum()))
flag = R[R.전날도_제한폭 | (R.앞10일_정지 > 0) | (R.빈날 > 0) | (R.상장뒤_거래일 < 60) | R.등락률_어긋남 | R.주식수_변화 | R.단절자리_20일안 | (R.공시 != "")]
say(flag.to_string(index=False))

say("\n== B. 알려진 배수 단절 자리를 넣어 보면")
B = []
for r in brk.itertuples():
    i, j = di.get(r.break_date), col.get(r.ticker)
    if i is None or j is None: B.append(("시세표에 없음", r)); continue
    q = C[:, j] / O[:, j]; b, a = PJ._level(q[max(0, i - 5):i]), PJ._level(q[i:i + 5])
    k = "32% 초과 → 계속 뺌" if now[i, j] > PJ.CAP and not rev[i, j] else "★ 32% 초과인데 되살림" if rev[i, j] else "32% 안쪽 — 판별 대상이 아님(지금도 표본에 든다)"
    B.append((k, r, round(a / b, 4) if np.isfinite(a / b) else None, PJ.is_within_limit_day(C[:, j], O[:, j], i)))
for k in dict.fromkeys(x[0] for x in B):
    say(f"  {k}: {sum(x[0] == k for x in B)}자리")
say("  주식배당(12/29 에 드러난 7종목) — 종목 · 끊긴 자리 · DB 배수 · 공식 대비 수준이동 · 상한을 넘었다고 치면 함수의 답(True = 되살림)")
for x in B:
    if len(x) > 2 and str(cause.get((x[1].ticker, x[1].break_date), "")).startswith("주식배당"):
        say(f"    {x[1].ticker} {x[1].break_date} {x[1].factor} {x[2]} {x[3]} · {x[0]}")
small = [x for x in B if len(x) > 2 and x[3]]; say("  상한을 넘었다고 치면 되살릴 단절 자리(수준이동 5% 안):", len(small), [(x[1].ticker, x[1].break_date, x[2]) for x in small])

say("\n== C. 9/14~ 상한을 넘은 칸 가운데 배수가 바뀐 흔적이 있는 것(되살림 여부와 함께)")
n = 0
for i, j in zip(*np.where(now > PJ.CAP)):
    if dates[i] < "20260914": continue
    t = close.columns[j]; p = px[px.ticker == t].set_index("date"); s = p.shares.reindex(dates[max(0, i - 5):i + 6]).dropna()
    if ((brk.ticker == t) & (brk.break_date == dates[i])).any() or (len(s) and s.max() / s.min() > 1.05):
        n += 1; say(f"    {dates[i]} {t} 되살림={bool(rev[i, j])} 주식수 최대÷최소 {s.max() / s.min():.3f}")
say("  모두", n, "칸")
(HERE / "m15b_refute.txt").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
