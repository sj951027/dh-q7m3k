import pandas as pd,os
D=os.path.dirname(os.path.abspath(__file__));R=lambda n:pd.read_pickle(os.path.join(D,n))
lf,s1,fr,cal,m,e,f,d=[R(x+'.pkl') for x in ('lf','s1','fr','cal','main','extra','flows','dart')]
print(lf.dtypes); print('dup',lf.duplicated(['run_id','ticker']).sum(), 'mk',lf.market.unique(), 'idlen',lf.run_id.str.len().unique(), lf.ticker.str.len().unique())
g=lf.groupby('run_id'); print(g.size().value_counts()); print(g.run_timestamp.nunique().max())
print(lf[['per','pbr','rim_spread','div_yield']].describe(), lf[['per','pbr','rim_spread','div_yield']].isna().sum())
print(s1.n.describe(), s1[s1.n<s1.n.median()*.5], s1.run_id.str.len().unique())
print(fr.head(),fr.tail(3),fr.nul.sum(), fr.lo.str.len().unique())
print('nonpos main',(m.close<=0).sum(),m.close.isna().sum(),'extra',(e.close<=0).sum(),'shares null',m.shares.isna().sum(),(m.shares<=0).sum())
print('flows',(f.close<=0).sum(),f.close.isna().sum(),f.fetched_at.isna().sum(),f.fetched_at.str.len().value_counts()); print(f.head(3))
print(len(cal),cal.iloc[0],cal.iloc[-1]); print(d.report_nm.value_counts())
print(m.groupby('date').size().describe(), e.groupby('date').size().describe())
