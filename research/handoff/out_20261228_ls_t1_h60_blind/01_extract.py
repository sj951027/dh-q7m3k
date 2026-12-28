# 필요한 열·날짜만 읽어 pickle 로 저장 (DB 는 mode=ro)
import sqlite3, pandas as pd, os, time
D=os.path.dirname(os.path.abspath(__file__)); ASOF='20261224'; REG='20260806'
H='file:C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/history.db?mode=ro'
O='file:C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k-data/ohlcv.db?mode=ro'
t0=time.time(); P=lambda n:os.path.join(D,n)
h=sqlite3.connect(H,uri=True); o=sqlite3.connect(O,uri=True)
lf=pd.read_sql("select run_id,run_timestamp,market,ticker,per,pbr,rim_spread,div_yield,stage3_src_run,quality_gate,roe_value,supply20_net from large_final where run_id<=?",h,params=[ASOF])
lf.to_pickle(P('lf.pkl'))
s1=pd.read_sql("select run_id,count(*) n from stage1_oversold where run_id<=? group by run_id",h,params=[ASOF]); s1.to_pickle(P('s1.pkl'))
fr=[]
for t in ('v3_scores','lowvol_scores','wu_scores'):
    x=pd.read_sql(f"select run_id,model_id,min(frozen_at) lo,max(frozen_at) hi,count(*) n,sum(frozen_at is null) nul from {t} where run_id<=? group by 1,2",h,params=[ASOF]); x['tbl']=t; fr.append(x)
pd.concat(fr).to_pickle(P('fr.pkl')); print('hist',time.time()-t0)
tk=sorted(lf[lf.run_id>=REG].ticker.unique()); print('tickers',len(tk))
cal=[r[0] for r in o.execute("select distinct date from daily_ohlcv where date>='20260301' and date<=? order by 1",[ASOF])]
pd.Series(cal).to_pickle(P('cal.pkl'))
q=','.join('?'*len(tk))
inmain={r[0] for r in o.execute(f"select distinct ticker from daily_ohlcv where ticker in ({q})",tk)}
inext={r[0] for r in o.execute("select distinct ticker from daily_ohlcv_extra")}
pd.to_pickle((inmain,inext),P('sets.pkl')); print('in main',len(inmain),'extra all',len(inext),'extra used',len((set(tk)-inmain)&inext),'nowhere',sorted(set(tk)-inmain-inext))
pd.read_sql(f"select ticker,date,close,shares from daily_ohlcv where ticker in ({q}) and date>='20260301' and date<='{ASOF}'",o,params=tk).to_pickle(P('main.pkl'))
pd.read_sql(f"select ticker,date,close from daily_ohlcv_extra where ticker in ({q}) and date>='20260301' and date<='{ASOF}'",o,params=tk).to_pickle(P('extra.pkl'))
pd.read_sql(f"select ticker,date,close,fetched_at from daily_flows where ticker in ({q}) and date>='20260701' and date<='{ASOF}'",o,params=tk).to_pickle(P('flows.pkl'))
pd.read_sql(f"select ticker,rcept_dt,report_nm from dart_events where ticker in ({q}) and rcept_dt>='20260301' and rcept_dt<='{ASOF}' and (report_nm like '%무상증자결정%' or report_nm like '%감자결정%')",o,params=tk).to_pickle(P('dart.pkl'))
print('done',time.time()-t0)
