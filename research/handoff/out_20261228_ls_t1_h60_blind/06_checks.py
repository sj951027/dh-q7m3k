from core import *
A=anchors();K=A['keep'];s=pd.read_pickle(os.path.join(D,'sample_w.pkl'))
print('일간앵커',' '.join(K))
print('실행표 60분 게이트 최대 벌어짐은 아래'); H='file:C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/history.db?mode=ro'; c=sqlite3.connect(H,uri=True)
for t in ('v3_scores','lowvol_scores','wu_scores'):
    x=pd.read_sql(f"select distinct run_id,model_id,frozen_at from {t} where run_id>='{REG}' and run_id<='{ASOF}'",c); x['ts']=pd.to_datetime(x.frozen_at.str.replace('T',' '),format='mixed',utc=True)
    g=x.groupby(['run_id','model_id']).ts.agg(lambda v:(v.max()-v.min()).total_seconds()/60); print(t,len(g),g.max())
print('stage1 최저',s1.sort_values('n').head(4).values.tolist(),'등록 뒤 최저',s1[s1.run_id>=REG].n.min())
o=s[s.br=='공식']; d=(o.m-1).abs(); print('공식 갈래 |m-1| 큰 순\n',o.assign(d=d,dr=o.ro-o.ret).sort_values('d',ascending=False).head(25)[['a','ticker','m','ret','ro','extra']].to_string())
print('비공식 최소 |m-1|',(s[s.br!='공식'].m-1).abs().min(),'구간별',pd.cut(d,[-1,0,.001,.005,.01,.02,.05,.12]).value_counts().sort_index().to_dict())
q=(AQ-1); print('날짜별 |q-1|>0.5% 비율'); 
for a in [x for x in A['weekly'] if closed(x,60)]:
    for k,i in (('사',IX[a]+1),('파',IX[a]+61)): v=q[i][~np.isnan(q[i])]; print(a,k,CAL[i],len(v),'같음',round((v==0).mean(),3),'>0.5%',round((abs(v)>.005).mean(),3),'중앙',round(np.median(v),5))
j=COL['000880']; print('000880',[(CAL[i],AP[i,j],AO[i,j]) for i in range(IX['20260805'],IX['20260828'])])
for t in ('006380','082640','046070','183300','437730','491000'):
    j=COL[t]; v=np.where(~np.isnan(AP[:,j]))[0]; big=[(CAL[i],AP[i-1,j],AP[i,j],round(AP[i,j]/AP[i-1,j]-1,3)) for i in range(IX['20260806'],N) if CH[i,j]>.3]; print(t,'마지막 시세',CAL[v[-1]],'30%넘음',big)
o2=sqlite3.connect('file:C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k-data/ohlcv.db?mode=ro',uri=True)
print('본표 첫 등장이 기준일 뒤인 종목',o2.execute("select ticker,min(date) from daily_ohlcv group by ticker having min(date)>'20261224'").fetchall())
print('052400 받은 시각',o2.execute("select fetched_at,count(*),min(date),max(date) from daily_ohlcv_extra where ticker='052400' group by 1").fetchall())
# 운반 행에서 네 성분이 src run 값과 같은지
z=lf[lf.run_id.isin([x for x in A['weekly'] if closed(x,60)])&lf.stage3_src_run.notna()]; z=z[z.stage3_src_run!=z.run_id].merge(lf,left_on=['stage3_src_run','ticker'],right_on=['run_id','ticker'],suffixes=('','_s'))
print('운반 행',len(z)); 
for f in ('per','pbr','rim_spread','div_yield','quality_gate','roe_value','supply20_net'):
    b=z[f].notna()&z[f+'_s'].notna(); print(f,'둘 다 있음',int(b.sum()),'같음',int((z[f]==z[f+'_s'])[b].sum()))
n=lf[lf.run_id>=REG]; print('시세표에 없는 종목 점수 여부',n[n.ticker.isin(['0091L0','0158S0'])].groupby('ticker').run_id.agg(['min','max','size']))
print('run_id 동점 점수 예: 앵커별 표본 내 같은 점수 칸',s.groupby('a').score.apply(lambda v:int(v.duplicated(keep=False).sum())).to_dict())
print('공식 종가 없는 칸',s.m.isna().sum())
