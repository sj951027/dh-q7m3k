"""전 종목: DB 종가 vs 수급표(과거 날짜 행 = 공식 종가). 동결 점수는 그대로 두고 앞으로의 수익률 잣대만 바꿔 IC 차이를 본다.
진행 중 판정 창(v32a 전부 · lv_e 11/04 이후)과 ls_t1 은 계산하지 않는다."""
import sqlite3, numpy as np, pandas as pd
R = 'C:/Users/SAMSUNG/Documents/GitHub/'
o = sqlite3.connect('file:' + R + 'dh-q7m3k-data/ohlcv.db?mode=ro', uri=True)
h = sqlite3.connect('file:' + R + 'dh-q7m3k/history.db?mode=ro', uri=True)
m = pd.read_sql("select ticker,date,close,volume from daily_ohlcv where date>='20260501' and date<'20261216'", o)
e = pd.read_sql("select ticker,date,close,volume from daily_ohlcv_extra where date>='20260501' and date<'20261216'", o)
m = pd.concat([m, e]).drop_duplicates(['ticker', 'date'])
f = pd.read_sql("select ticker,date,close as off from daily_flows where date<'20261216' and close>0", o)
x = m.merge(f, on=['ticker', 'date']); x = x[(x.close > 0) & (x.volume > 0)]
x['e'] = x.close / x.off - 1
big = x[x.e.abs() > .12]; print('비교', len(x), '| 차이 12% 초과(액면·병합 조정으로 보여 뺌)', len(big), big.ticker.nunique(), '종목')
ok = x[x.e.abs() <= .12].copy(); ok['기간'] = np.where(ok.date < '20260914', '9/14 전', '9/14 이후')
for k, g in ok.groupby('기간'):
    a = g.e.abs(); print(f"{k}: n={len(g)} 다름 {(a>0).mean():.1%} 중앙 {a.median():.2%} 90% {a.quantile(.9):.2%} 99% {a.quantile(.99):.2%} 1%초과 {(a>.01).mean():.1%} 평균방향 {g.e.mean():+.3%}")
g = ok[ok.date >= '20260914']; d = g.groupby('date').e.agg(n='size', diff=lambda s: (s != 0).mean(), mean='mean')
print('날별 다름 비율 최저/최고', d['diff'].min().round(3), d['diff'].max().round(3), '| 최저인 날', d['diff'].idxmin())
P = m.pivot(index='date', columns='ticker', values='close').sort_index(); P = P.where(P > 0)
adj = ok[ok.date >= '20260914'].pivot(index='date', columns='ticker', values='off').reindex(index=P.index, columns=P.columns)
Q = adj.where(adj.notna(), P)
days = list(P.index); pos = {d: i for i, d in enumerate(days)}
def ic_tab(tbl, model, hi=None):
    cs = [c[1] for c in h.execute(f'pragma table_info({tbl})')]
    sc = next((c for c in ('final_score_v3', 'lowvol_score', 'wu_score') if c in cols_num(tbl, cs)), None)
    s = pd.read_sql(f"select run_id,ticker,market,{sc} as s from {tbl} where model_id=?", h, params=(model,))
    if hi: s = s[s.run_id < hi]
    s = s[~s.run_id.isin(['20260608', '20260703'])]; res = {}
    for H in (5, 20):
        a = []
        for (r, mk), g in s.groupby(['run_id', s.market.str.lower()]):
            i = pos.get(r)
            if i is None or i + H >= len(days) or days[i + H] < '20260914' or len(g) < 10: continue
            t = [k for k in g.ticker if k in P.columns]; sv = g.set_index('ticker').s.reindex(t).astype(float)
            fa = P.iloc[i + H][t] / P.iloc[i][t] - 1; fb = Q.iloc[i + H][t] / Q.iloc[i][t] - 1
            a.append((r, sv.corr(fa, method='spearman'), sv.corr(fb, method='spearman')))
        z = pd.DataFrame(a, columns=['r', 'a', 'b']).dropna().groupby('r').mean(); res[H] = z
    return sc, res
def cols_num(tbl, cs): return cs
for tbl, model, hi in (('v3_scores', 'v30', None), ('lowvol_scores', 'lv_a', None), ('lowvol_scores', 'lv_b', None), ('lowvol_scores', 'lv_e', '20261104'), ('lowvol_scores', 'mom_a', None), ('lowvol_scores', 'sm_a', None), ('wu_scores', 'le_a', None), ('wu_scores', 'qs_a', None), ('wu_scores', 'px_a', None), ('wu_scores', 'sv_a', None), ('wu_scores', 'sv_b', None)):
    sc, res = ic_tab(tbl, model, hi); out = []
    for H, z in res.items():
        dd = z.a - z.b; out.append(f"h{H}: n={len(z)} DB {z.a.mean():+.3f} 공식 {z.b.mean():+.3f} 차이 {dd.mean():+.4f} (날별 최대 {dd.abs().max():.3f})")
    print(f'{model:6s}[{sc}]', ' | '.join(out))
