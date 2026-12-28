# core.py 를 쓰지 않는 대조: DB 원자료에서 직접 센다 (몇 칸 · 앵커 하나 상관은 표준 라이브러리만)
import sqlite3
h=sqlite3.connect('file:C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/history.db?mode=ro',uri=True)
o=sqlite3.connect('file:C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k-data/ohlcv.db?mode=ro',uri=True)
import pandas as pd,os
S=pd.read_pickle(os.path.join(os.path.dirname(os.path.abspath(__file__)),'sample_w.pkl'))
def rk(v): # 동점 평균 순위
    return [sum(y<x for y in v)+(sum(y==x for y in v)+1)/2 for x in v]
def sc(run):
    rows=h.execute('select ticker,market,per,pbr,rim_spread,div_yield from large_final where run_id=?',(run,)).fetchall(); comp={r[0]:[] for r in rows}
    for f in (lambda r:1/r[2] if r[2] and r[2]>0 else None,lambda r:1/r[3] if r[3] and r[3]>0 else None,lambda r:r[4],lambda r:r[5]):
        z=[(r[0],f(r)) for r in rows if f(r) is not None]
        for (t,_),k in zip(z,rk([x[1] for x in z])): comp[t].append(k/len(z))
    return {t:sum(v)/len(v) for t,v in comp.items() if len(v)>=2}
def px(t,d):
    r=o.execute('select close from daily_ohlcv where ticker=? and date=?',(t,d)).fetchone()
    if r is None and o.execute('select 1 from daily_ohlcv where ticker=? limit 1',(t,)).fetchone() is None: r=o.execute('select close from daily_ohlcv_extra where ticker=? and date=?',(t,d)).fetchone()
    return r and r[0]
def of(t,d):
    r=o.execute('select close,fetched_at from daily_flows where ticker=? and date=?',(t,d)).fetchone(); return r
def corr(x,y):
    a,b=rk(x),rk(y); ma,mb=sum(a)/len(a),sum(b)/len(b); return sum((p-ma)*(q-mb) for p,q in zip(a,b))/(sum((p-ma)**2 for p in a)*sum((q-mb)**2 for q in b))**.5
for a,b,e in (('20260806','20260807','20261106'),('20260928','20260929','20261224')):
    s=sc(a); g=S[S.a==a]; print(a,'점수 최대차',max(abs(s[t]-v) for t,v in zip(g.ticker,g.score)),'수익 최대차',max(abs(px(t,e)/px(t,b)-1-v) for t,v in zip(g.ticker,g.ret)))
    m=[0,0]
    for t,r,br in zip(g.ticker,g.ret_of,g.br):
        if br=='공식': m[0]=max(m[0],abs(of(t,e)[0]/of(t,b)[0]-1-r)); m[1]+=1; assert of(t,e)[1][:8]>e and of(t,b)[1][:8]>b
    print('  공식 수익 최대차·칸',m)
    print('  상관(전체) DB/공식',corr([s[t] for t in g.ticker],[px(t,e)/px(t,b)-1 for t in g.ticker]),corr([s[t] for t in g.ticker],list(g.ret_of)))
    for k in ('kospi','kosdaq'): q=g[g.market==k]; print('  ',k,corr([s[t] for t in q.ticker],[px(t,e)/px(t,b)-1 for t in q.ticker]))
    for t in list(g.ticker[:3]): print('  칸',t,round(s[t],6),px(t,b),px(t,e),px(t,e)/px(t,b)-1,of(t,b),of(t,e))
print('--- 갈래 손 대조'); 
for t,b,e in (('290650','20260807','20261106'),('052400','20260807','20261106'),('000880','20260807','20261106')):
    print(t,'DB',px(t,b),px(t,e),'공식',of(t,b),of(t,e),'m',(px(t,e)/of(t,e)[0])/(px(t,b)/of(t,b)[0]) if px(t,b) and px(t,e) and of(t,b) and of(t,e) else None)
    p=None
    for d,n in o.execute("select date,shares from daily_ohlcv where ticker=? and date between '20260701' and '20261224' order by date",(t,)):
        if p and n!=p[1]: print('   주식수',p,d,n,n/p[1])
        p=(d,n)
    print('   공시',o.execute("select rcept_dt,report_nm from dart_events where ticker=? and rcept_dt between '20260409' and '20261224' and (report_nm like '%무상증자결정%' or report_nm like '%감자결정%')",(t,)).fetchall())
print('000880 앵커별',S[S.ticker=='000880'][['a','br','m']].values.tolist(), [r for r in o.execute("select date,close,shares from daily_ohlcv where ticker='000880' and date between '20260728' and '20260828'")])
print('000880 in large',h.execute("select run_id from large_final where ticker='000880' and run_id between '20260806' and '20260930'").fetchall())
print('052400 앵커별',S[S.ticker=='052400'][['a','br','m','extra']].values.tolist()); print('290650',S[S.ticker=='290650'][['a','br','m']].values.tolist())
print('052400 fetched',o.execute("select min(fetched_at),max(fetched_at),count(*) from daily_ohlcv_extra where ticker='052400'").fetchall())
