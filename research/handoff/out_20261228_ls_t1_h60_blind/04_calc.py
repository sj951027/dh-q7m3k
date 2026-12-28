from core import *
import sys
A=anchors(); W=A['weekly']; K=A['keep']
def rho(x,y):
    a=pd.Series(x).rank().to_numpy(); b=pd.Series(y).rank().to_numpy(); a=a-a.mean(); b=b-b.mean()
    return float((a*b).sum()/np.sqrt((a*a).sum()*(b*b).sum()))
def ic(s,col):
    """s = 한 앵커의 표본"""
    r={}; ok={}
    for m in ('kospi','kosdaq'):
        g=s[s.market==m]; ok[m]=len(g)>=8 and g.score.nunique()>=3 and g[col].nunique()>=3
        r[m]=rho(g.score,g[col]) if ok[m] else np.nan
    v=[x for x in r.values() if not np.isnan(x)]
    return dict(전유니버스=rho(s.score,s[col]) if all(ok.values()) else np.nan, 시장별평균=float(np.mean(v)) if v else np.nan, 코스피=r['kospi'], 코스닥=r['kosdaq'])
def table(s,col): return pd.DataFrame({a:ic(g,col) for a,g in s.groupby('a')}).T.sort_index()
def boot(v):
    v=np.asarray(v,float); n=len(v)
    if n==0: return np.nan,np.nan
    g=np.random.default_rng(7); b=[g.choice(v,n).mean() for _ in range(2000)]; return tuple(np.percentile(b,[2.5,97.5]))
def nonov(an,h):
    out=[]
    for a in sorted(an):
        if not out or IX[a]-IX[out[-1]]>=h: out.append(a)
    return out
def judge(tb,df,closedA,h):
    v=tb[df].dropna(); n=len(v); no=nonov(closedA,h); w=v[v.index.isin(no)]
    lo,hi=boot(v); nl,nh=boot(w); mu,l,u,p,nl4=round(v.mean(),4),round(lo,4),round(hi,4),round((v>0).mean(),3),round(nl,4)
    sig=l>0 and p>=.6
    if min(len(closedA),n)<8: lab='대기'
    elif len(K)<40: lab='노이즈'
    elif sig: lab='유의' if len(w)>=2 and nl4>0 else '기움'
    elif mu>.03 and l>-.02: lab='기움'
    elif mu<-.03: lab='역작동'
    else: lab='노이즈'
    ref=[]
    if mu<-.03 and l<=0<=u: ref.append(1)
    if u<0 and mu>=-.03: ref.append(2)
    if l>0 and p<.6 and mu<=.03: ref.append(3)
    if sig and not(len(w)>=2 and nl4>0): ref.append(4)
    return dict(정의=df,닫힌=len(closedA),n=n,평균=v.mean(),하단=lo,상단=hi,양비율=(v>0).mean(),비겹침n=len(w),비겹침평균=w.mean(),비겹침하단=nl,비겹침상단=nh,라벨=lab,참고=ref)
def P(x): print(x.to_string(float_format=lambda f:f'{f:.6f}')); print()
if __name__=='__main__':
    c=pd.read_pickle(os.path.join(D,'cells_w.pkl')); s=pd.read_pickle(os.path.join(D,'sample_w.pkl')); CA=[a for a in W if closed(a,60)]
    print('== 가2 비겹침',nonov(CA,60),'앵커 간격',[IX[a]-IX[CA[0]] for a in CA])
    t=[]
    for a in CA:
        z=score(K[a]); x=c[c.a==a]
        t.append(dict(a=a,buy=CAL[IX[a]+1],sell=CAL[IX[a]+61],무점수=int(z.score.isna().sum()),**{f'{m}_{k}':int(v) for m in ('kospi','kosdaq') for k,v in (('점수',(x.market==m).sum()),('표본',((x.market==m)&(x.why=='')).sum()))},보충=int(((x.why=='')&x.extra).sum())))
    print('== 가3'); print(pd.DataFrame(t).to_string()); print()
    print('== 가4'); print(c.groupby(['a','why']).size().unstack(fill_value=0).to_string())
    bad=c[c.why!=''].copy()
    def mx(r):
        j=COL[r.ticker]; b=IX[r.a]+1; w=CH[b+1:b+61,j]; i=int(np.nanargmax(w)); return f'{CAL[b+1+i]} {w[i]*100:.1f}%'
    bad['최대등락']=[mx(r) for r in bad.itertuples()]; print(bad[['a','ticker','market','why','extra','최대등락']].to_string()); print()
    print('== 다1'); print(s.groupby(['a','br']).size().unstack(fill_value=0).to_string()); print(s[s.br!='공식'][['a','ticker','market','br','m','extra','ret','ro']].to_string()); print()
    T={'DB':table(s,'ret'),'공식':table(s,'ret_of')}
    for k in T: print('== 앵커별',k); P(T[k])
    for k in T: print('== 요약',k); P(pd.DataFrame([judge(T[k],d,CA,60) for d in ('전유니버스','시장별평균')]))
    df=T['공식']-T['DB']; print('== 차'); P(df); print('평균\n',df.mean(),'\n절댓값 중앙\n',df.abs().median(),'\n절댓값 최대\n',df.abs().max())
    print('칸 수익 차(공식 갈래) |차| 최대',(s.ret_of-s.ret).abs().max(),'>1%p 칸',int(((s.ret_of-s.ret).abs()>.01).sum()))
    CB=[a for a in CA if CAL[IX[a]+61]>'20261116']; print('== 마1 뺀',sorted(set(CA)-set(CB)),'남은',len(CB),'비겹침',nonov(CB,60))
    for k in T: print(k); P(pd.DataFrame([judge(T[k].loc[CB],d,CB,60) for d in ('전유니버스','시장별평균')]))
    print('== 마2')
    for d in ('20261118','20261123','20261224'): print(d,'일간앵커',d in K,'주간앵커',d in W,'요일',date(d).isoweekday(),'h60닫힘',closed(d,60),'h20닫힘',closed(d,20),'h120',closed(d,120))
    print('== 바')
    for h in (20,60):
        C=[a for a in K if closed(a,h)]; S=pd.concat([cells(a,K[a],h) for a in C]); 
        print('h',h,'닫힌 일간',len(C),C[0],C[-1],'까닭',S.groupby('why').size().to_dict()); S=S[S.why=='']; tb=table(S,'ret'); tb.to_csv(os.path.join(D,f'daily_h{h}.csv'),encoding='utf-8-sig')
        rows=[]
        for ex in (None,'20260911','20261204','20261118','20261123'):
            for d in ('전유니버스','시장별평균'):
                if ex and ex not in C: rows.append(dict(뺀날=ex,정의=d,n=np.nan)); continue
                v=(tb.drop(ex) if ex else tb)[d].dropna(); lo,hi=boot(v); rows.append(dict(뺀날=ex or '없음',정의=d,n=len(v),평균=v.mean(),하단=lo,상단=hi,양비율=(v>0).mean()))
        P(pd.DataFrame(rows)); 
    print('== 사1'); u=lf[lf.run_id>=REG].groupby('run_id').run_timestamp.agg(['min','max']); u=u[u['max'].str.replace(r'\D','',regex=True).str[:8]>u.index]; u['주간']=u.index.isin(W); print(u.to_string())
    print('== 사2'); rr=[]
    for a in CA:
        x=lf[lf.run_id==K[a]].merge(score(K[a])['score'],left_on='ticker',right_index=True)
        age=pd.Series([np.nan if not isinstance(z,str) or len(z)!=8 else (date(K[a])-date(z)).days for z in x.stage3_src_run],index=x.index)
        for nm,q in (('전체',x.score.notna()|True),('점수있음',x.score.notna())):
            g=age[q]; y=x[q]; rr.append(dict(a=a,기준=nm,행=len(y),당일=(g==0).sum(),d1_30=g.between(1,30).sum(),d31_90=g.between(31,90).sum(),d90넘음=(g>90).sum(),없음=g.isna().sum(),미래=(g<0).sum(),빈qg=y.quality_gate.isna().sum(),빈roe=y.roe_value.isna().sum(),빈supply=y.supply20_net.isna().sum()))
    rr=pd.DataFrame(rr); print(rr.to_string()); print(rr.groupby('기준').sum(numeric_only=True).to_string())
    bdr=sum(((AP[IX[a]+1]>0)&np.isnan(AP[IX[a]+1:IX[a]+62]).any(axis=0)).sum() for a in CA); print('사는 날 있고 창 안에 빈 날 있는 (종목,앵커) 수(시세표 전체 종목)',bdr)
    s2=s.copy(); s2['gap']=[np.isnan(AP[IX[a]+1:IX[a]+62,COL[t]]).sum() for a,t in zip(s2.a,s2.ticker)]; print('표본 중 창 안 빈 날 있는 칸',(s2.gap>0).sum(),s2[s2.gap>0].groupby('ticker').gap.agg(['size','max']).to_string())
    x=s2.copy(); x['mx']=[np.nanmax(CH[IX[a]+2:IX[a]+62,COL[t]]) for a,t in zip(x.a,x.ticker)]; print('등락 30~32%',x[x.mx>.30][['a','ticker','mx']].to_string())
