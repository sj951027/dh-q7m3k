# 요청서의 글만 보고 짠 공통 계산부. 순위 상관은 여기서 돌리지 않는다(함수만).
import numpy as np, pandas as pd, os, sqlite3, datetime as dt
D=os.path.dirname(os.path.abspath(__file__)); ASOF='20261224'; REG='20260806'
R=lambda n:pd.read_pickle(os.path.join(D,n+'.pkl'))
lf,s1,cal,mainp,extrap,flows,dart=[R(x) for x in ('lf','s1','cal','main','extra','flows','dart')]
INMAIN,INEXT=R('sets'); CAL=list(cal); IX={d:i for i,d in enumerate(CAL)}; N=len(CAL)
date=lambda s:dt.date(int(s[:4]),int(s[4:6]),int(s[6:8]))
# ---- 시세(본표 우선·종목 단위)
mp=mainp.pivot(index='date',columns='ticker',values='close').reindex(CAL).astype(float)
ex=extrap[~extrap.ticker.isin(INMAIN)&extrap.date.isin(IX)].pivot(index='date',columns='ticker',values='close').reindex(CAL).astype(float)
PX=pd.concat([mp,ex],axis=1); PX=PX.where(PX>0)
SH=mainp.pivot(index='date',columns='ticker',values='shares').reindex(CAL).astype(float).ffill()
ROWMAIN=mp.notna()
# ---- 공식 종가
fl=flows[flows.date.isin(IX)].copy()
fl['fd']=fl.fetched_at.fillna('').str.replace(r'\D','',regex=True).str[:8]
fl['late']=(fl.fd.str.len()==8)&(fl.fd>fl.date)
pv=lambda v:fl.pivot(index='date',columns='ticker',values=v).reindex(index=CAL,columns=PX.columns)
_c=pv('close').astype(float); _l=pv('late'); FROW=_l.notna(); FLATE=_l.eq(True)
OF=_c.where(FLATE&(_c>0)); Q=PX/OF
AP,AO,AQ=PX.to_numpy(),OF.to_numpy(),Q.to_numpy(); COL={t:i for i,t in enumerate(PX.columns)}
CH=np.full_like(AP,np.nan); CH[1:]=np.abs(AP[1:]/AP[:-1]-1)
FR,FL=FROW.to_numpy(),FLATE.to_numpy()
# ---- 게이트·앵커
def anchors():
    runs=sorted(lf.run_id.unique()); med=s1.n.median(); cnt=dict(zip(s1.run_id,s1.n))
    part={r for r in runs if cnt.get(r,0)<.3*med}
    H='file:C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/history.db?mode=ro'; c=sqlite3.connect(H,uri=True); dbl={}
    for t in ('v3_scores','lowvol_scores','wu_scores'):
        x=pd.read_sql(f"select distinct run_id,model_id,frozen_at from {t} where run_id>=? and run_id<=?",c,params=[REG,ASOF])
        x['ts']=pd.to_datetime(x.frozen_at.str.replace('T',' '),format='mixed',utc=True)
        g=x.groupby(['run_id','model_id']).ts.agg(lambda v:(v.max()-v.min()).total_seconds()/60)
        for (r,m),v in g.items():
            if v>=60: dbl.setdefault(r,[]).append((t,m,round(v,1)))
    A={}; 
    for r in runs:
        if r<REG or r in part or r in dbl: continue
        a=max(d for d in CAL if d<=r); A.setdefault(a,[]).append(r)
    keep={}; drop=[]
    for a,rs in sorted(A.items()):
        k=a if a in rs else min(rs); keep[a]=k; drop+=[(a,x,k) for x in rs if x!=k]
    wk={}
    for a in sorted(keep): wk.setdefault(date(a).isocalendar()[:2],a)
    return dict(runs=runs,med=med,cnt=cnt,part=part,dbl=dbl,keep=keep,drop=drop,weekly=sorted(wk.values()))
def closed(a,h): return IX[a]+1+h<N
# ---- 점수
_sc={}
def score(run):
    if run in _sc: return _sc[run]
    x=lf[lf.run_id==run].set_index('ticker')
    c=pd.DataFrame({'ep':(1/x.per.where(x.per>0)),'bp':(1/x.pbr.where(x.pbr>0)),'rim':x.rim_spread,'dy':x.div_yield})
    p=c.rank(method='average')/c.notna().sum()
    s=p.mean(axis=1,skipna=True).where(c.notna().sum(axis=1)>=2)
    _sc[run]=pd.DataFrame({'market':x.market,'score':s}); return _sc[run]
# ---- 칸(표본)
def cells(a,run,h):
    s=score(run); b=IX[a]+1; e=b+h; out=[]
    for t,mk,sc in zip(s.index,s.market,s.score):
        if np.isnan(sc): continue
        j=COL.get(t); why='';r=np.nan
        if j is None: why='시세 표에 없음'
        else:
            pb,pe=AP[b,j],AP[e,j]
            if np.isnan(pb): why='사는 날 종가 없음'
            elif np.isnan(pe): why='파는 날 종가 없음'
            else:
                w=CH[b+1:e+1,j]
                if np.isnan(w).all(): why='등락 못 잼'
                elif np.nanmax(w)>.32: why='상한 초과'
                r=pe/pb-1
        out.append((a,run,h,t,mk,sc,r,why,t not in INMAIN))
    return pd.DataFrame(out,columns='a run h ticker market score ret why extra'.split())
# ---- 공식 종가 갈래
def branch(a,h,t):
    j=COL[t]; b=IX[a]+1; e=b+h; ob,oe=AO[b,j],AO[e,j]; bad=[i for i in (b,e) if np.isnan(AO[i,j])]
    if any(FR[i,j] and not FL[i,j] for i in bad): return '다시 안 받아진 행',np.nan,np.nan
    if bad: return '빈 칸',np.nan,np.nan
    m=AQ[e,j]/AQ[b,j]; ro=oe/ob-1
    if abs(m-1)<=.12: return '공식',m,ro
    if t in INMAIN:
        v=SH[t].to_numpy()[max(0,b-20):min(N-1,e+30)+1]
        with np.errstate(all='ignore'): r=v[1:]/v[:-1]
        r=r[np.isfinite(r)&(r!=1)]
        if (np.abs(r/m-1)<=.10).any(): return '조정 확인 — 주식수',m,ro
    lo=(date(CAL[b])-dt.timedelta(120)).strftime('%Y%m%d')
    d=dart[(dart.ticker==t)&(dart.rcept_dt>=lo)&(dart.rcept_dt<=CAL[e])]
    if len(d) and d.report_nm.str.contains('무상증자결정|감자결정').any(): return '조정 확인 — 공시',m,ro
    if t=='000880' and CAL[b]<'20260825'<=CAL[e]: return '조정 확인 — 수동 대조',m,ro
    st=[]
    for i in (b,e):
        nb=[AQ[k,j] for k in range(max(0,i-5),min(N-1,i+5)+1) if k!=i and not np.isnan(AQ[k,j])]
        st.append((len(nb),sum(abs(x/AQ[i,j]-1)<=.06 for x in nb)))
    if all(s>=2 for _,s in st): return '확인 안 됨 — 이어짐',m,ro
    if any(n>=3 and s<2 for n,s in st): return '확인 안 됨 — 튐',m,ro
    return '확인 안 됨 — 못 가름',m,ro
def official(c):
    z=[branch(a,h,t) for a,h,t in zip(c.a,c.h,c.ticker)]
    c=c.copy(); c['br']=[x[0] for x in z]; c['m']=[x[1] for x in z]; c['ro']=[x[2] for x in z]
    use=c.br.isin(['공식','확인 안 됨 — 튐','확인 안 됨 — 못 가름']); c['ret_of']=c.ro.where(use,c.ret); return c
