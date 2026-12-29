# -*- coding: utf-8 -*-
"""다른 길 대조: 앵커 하나를 종목마다 SQL 로 읽고 스크리너 함수 원문(ast 로 떼어 옴)으로 다시 계산해 calc_L 의 결과와 맞춘다."""
import ast, bisect, math, sqlite3, sys
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np, pandas as pd
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent; REPO = HERE.parents[3]; sys.path.insert(0, str(REPO / "research"))
from lib.tenyr import _is_universe
src = (REPO / "screener_fdr_v2_6.py").read_text(encoding="utf-8")
want = {"calculate_rsi", "calculate_bollinger_bands", "calculate_stochastic", "calculate_accumulation_score", "calculate_volume_metrics", "calculate_trend_reversal", "analyze_ticker", "calculate_oversold_score"}
ns = {"np": np, "pd": pd}
for n in ast.parse(src).body:
    if isinstance(n, ast.FunctionDef) and n.name in want: exec(compile(ast.Module([n], []), "scr", "exec"), ns)
con = sqlite3.connect(f"file:{(REPO.parent/'dh-q7m3k-data'/'ohlcv_10y.db').as_posix()}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
A = sys.argv[1]
days = [x[0] for x in con.execute("SELECT DISTINCT date FROM prices WHERE date<='20261103' ORDER BY date")]
t = days.index(A); lo, hi = days[t-130], days[t+41]; fd = (datetime.strptime(A, "%Y%m%d") - timedelta(days=400)).strftime("%Y%m%d")
rec = []
for tk, nm, mk in con.execute("SELECT ticker,name,market FROM meta").fetchall():
    if tk == "084440" or not _is_universe(tk, mk, nm or ""): continue
    q = con.execute("SELECT date,open,high,low,close,volume FROM prices WHERE ticker=? AND date>=? AND date<=? AND date<='20261103' ORDER BY date", (tk, min(fd, lo), hi)).fetchall()
    D = {x[0]: x for x in q if x[4] > 0}
    if A not in D or D[A][4] < 1000 or D[A][5] == 0: continue
    m = "kospi" if mk == "KOSPI" else "kosdaq"
    # --- 수익
    def ch(i):
        a, b = D.get(days[i-1]), D.get(days[i]); return b[4]/a[4]-1 if a and b else None
    b = D.get(days[t+1]); x20 = D.get(days[t+21]); f20 = None
    if b and x20:
        z = [abs(ch(i)) for i in range(t+2, t+22) if ch(i) is not None]
        if max(z) <= 0.32: f20 = x20[4]/b[4]-1
    g40 = None
    if b and b[5] > 0 and not (b[2] == b[3] and (ch(t+1) or 0) >= 0.29):
        last = b[4]; top = -1
        for i in range(t+2, t+42):
            c = D[days[i]][4] if days[i] in D else last
            top = max(top, c/last-1); last = c
        if top <= 0.35: g40 = (last/b[4]-1)*100
    r = dict(tk=tk, m=m, f20=f20, g40=g40, com=False, od=False)
    # --- 재료
    rr = [ch(i) for i in range(t-62, t+1)]; am = [D[days[i]][4]*D[days[i]][5] if days[i] in D else None for i in range(t-119, t+1)]
    def mean(v, k):
        v = [y for y in v if y is not None]; return sum(v)/len(v) if len(v) >= k else None
    a21, a20, a120 = mean(am[-21:], 10), mean(am[-20:], 10), mean(am, 60)
    r21 = [y for y in rr[-21:] if y is not None]; r63 = [y for y in rr if y is not None]
    if len(r21) >= 8 and len(r63) >= 20 and a21 and a21 >= 5e8:
        sd = float(np.std(r21, ddof=1)); fl = sum(abs(y) < 1e-9 for y in r63)/len(r63)
        if sd >= .003 and fl <= .5 and max(map(abs, r21)) <= .30:
            df = pd.DataFrame([x[1:] for x in q if fd <= x[0] <= A and x[4] > 0 and x[5] > 0], columns=["Open", "High", "Low", "Close", "Volume"])
            ns["_get_prices"] = lambda *a, _d=df: _d.copy()
            o = ns["analyze_ticker"](tk, {}, {}, None, None)
            if o is not None and ns["calculate_oversold_score"](o) < 40:
                r["com"] = True
                r60 = rr[-60:]
                if None not in r60:
                    lg = [math.log1p(y) for y in r60]; er = sum(lg)/sum(map(abs, lg)) if any(lg) else None
                    if er and er > 0:
                        c20 = [D[days[i]][4] if days[i] in D else None for i in range(t-19, t+1)]
                        r.update(od=True, er=er, ax=a20/a120 if a120 else np.nan, sm=D[A][4]/(sum(c20)/20)-1)
    rec.append(r)
X = pd.DataFrame(rec); O = X[X.od].copy(); g = O.groupby("m")
O["p"] = g.er.rank(pct=True); O["s"] = O.p + g.ax.rank(pct=True, ascending=False).fillna(.5) + g.sm.rank(pct=True, ascending=False).fillna(.5)
O["s"] = O.s.round(10)
ic = pd.read_csv(HERE/"ic_h20.csv", dtype={"date": str}).set_index("date").loc[A]; bk = pd.read_csv(HERE/"basket_h40.csv", dtype={"date": str}).set_index("date").loc[A]
tops = pd.read_csv(HERE/"tops.csv", dtype=str)
print(A, "U1", len(X), "공통", int(X.com.sum()), "od_c", len(O))
for m in ("kospi", "kosdaq"):
    o = O[O.m == m]; v = o[o.f20.notna()]; x = X[X.m == m]
    mine = dict(od_ic=v.s.corr(v.f20.astype(float), method="spearman"), er_ic=v.p.corr(v.f20.astype(float), method="spearman"), mkt=x.g40.astype(float).mean(), com=x[x.com].g40.astype(float).mean())
    for k, col in (("od", "s"), ("er", "p")):
        tp = o.sort_values([col, "tk"], ascending=[False, True]).head(10); mine[k] = tp.g40.astype(float).mean()
        ref = tops[(tops.date == A) & (tops.kind == k) & (tops.market == m)].tickers.iloc[0].split(); mine[k+"_same10"] = ref == tp.tk.tolist()
    ref = dict(od_ic=ic["od_"+m], er_ic=ic["er_"+m], mkt=bk["mkt_"+m], com=bk["com_"+m], od=bk["od_"+m], er=bk["er_"+m])
    print(" ", m, {k: (round(float(mine[k]), 6), round(float(ref[k]), 6), "OK" if abs(mine[k]-ref[k]) < 2e-6 else "DIFF") for k in ref}, mine["od_same10"], mine["er_same10"])
