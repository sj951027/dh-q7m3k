import sys; sys.dont_write_bytecode=True
sys.path.insert(0,'../..')
import numpy as np, pandas as pd, lib_od as O
L=pd.read_pickle(O.CACHE/"L.pkl"); di={d:i for i,d in enumerate(L["dates"])}; ti={t:i for i,t in enumerate(L["tick"])}
def show(t,d,w=4):
    j=ti[t]; i=di[d]; print(t,L["names"].get(t)); print([(L["dates"][x],L["close"][x,j],L["vol"][x,j]) for x in range(i-w,i+w+1)])
show("005930","20180504"); show("035720","20210415"); show("476830","20260619"); show("356860","20260708")
S=pd.read_pickle(O.CACHE/"S.pkl"); dj={d:i for i,d in enumerate(S["dates"])}; tj={t:i for i,t in enumerate(S["tick"])}
for t,d in (("476830","20260619"),("356860","20260708")):
    print("S",[(S["dates"][x],S["close"][x,tj[t]],S["vol"][x,tj[t]]) for x in range(dj[d]-4,dj[d]+4)])
# 정지(2일+) 재개 전후 거래량 중앙값(20일) 비가 크게 바뀐 사건 = 분할·병합 추정 (L)
C,V,U=L["close"],np.nan_to_num(L["vol"]),L["U1"]; od=O.tops(L,L["od"]); n=len(C)
hit=np.zeros(C.shape,bool); hitd=hit.copy(); ev=0
for j in range(C.shape[1]):
    z=(V[:,j]<=0)&np.isfinite(C[:,j]); 
    if not z.any(): continue
    e=np.flatnonzero(np.diff(np.r_[0,z.astype(int),0])); st,en=e[::2],e[1::2]
    for a,b in zip(st,en):
        if b-a<2 or b-a>60 or a<20 or b+20>n: continue
        x,y=np.median(V[a-20:a,j]),np.median(V[b:b+20,j]); p=C[b,j]/C[a-1,j]
        if x>0 and y>0 and .6<p<1.6:
            r=y/x
            if r<1/3: hitd[b:b+120,j]=True; ev+=1
            if r>3: hit[b:b+120,j]=True; ev+=1
M=np.zeros(C.shape,bool)
for i in range(252,n):
    c=od[i].ravel(); M[i,c[c>=0]]=True
sel=L["sel"].copy(); sel[:252]=False
print("events",ev,"od-top cells after volume level DROP x<1/3:",round(hitd[M].mean()*100,2),"% vs sel",round(hitd[sel].mean()*100,2),"; after RISE x>3:",round(hit[M].mean()*100,2),"vs",round(hit[sel].mean()*100,2))
# 재개 직후 20일 안 (정지 0 거래량이 amt20 을 낮춤)
z=(V<=0)&np.isfinite(C); z20=pd.DataFrame(z.astype(float)).rolling(20,min_periods=1).sum().values>=2
print("halt>=2d in last 20d: od top %.2f%% sel %.2f%%"%(z20[M].mean()*100,z20[sel].mean()*100))
# S 분할 미반영이 S 수익에 주는 차(수준은 내지 않는다): S 하락<-35% 이고 L 같은 날 |r|<=.31 인 칸을 L 등락으로 바꿈
CfS=pd.DataFrame(S["close"],index=S["dates"],columns=S["tick"]).ffill(); rs=CfS/CfS.shift(1)-1
CfL=pd.DataFrame(L["close"],index=L["dates"],columns=L["tick"]).ffill().reindex(index=S["dates"],columns=S["tick"]); rl=CfL/CfL.shift(1)-1
for th in (.05,):
    bad=((rs-rl).abs()>th)&rl.notna()&rs.notna(); print("S-L daily return gap >5%p cells",int(bad.values.sum()),"tick",int(bad.any().sum()),"by year-month",bad.sum(1).groupby(lambda d:d[:6]).sum().loc[lambda s:s>0].to_dict())
adj=((1+rl)/(1+rs)).where(bad,1.0).cumprod().values; D2=dict(S); D2["close"]=S["close"]*adj; D2["high"]=S["high"]*adj; D2["low"]=S["low"]*adj
TS=O.tops(S,S["od"]); TE=O.tops(S,S["er"])
def m(T):
    M=np.zeros(S["close"].shape,bool)
    for i in range(252,len(M)):
        c=T[i].ravel(); M[i,c[c>=0]]=True
    return M
for h in (20,40,60):
    f,f2=O.fwd(S,h),O.fwd(D2,h); I=np.arange(252,f["last"])
    ew=lambda f,m:np.mean([np.nanmean(np.where(m[:,S["kospi"]==q],f["bk"][:,S["kospi"]==q],np.nan)[I],1) for q in (True,False)],0)
    print("h",h,{k:round(float(np.nanmean(ew(f2,M)-ew(f,M))),3) for k,M in (("market",S["U1"]),("range",S["rng"]),("od",m(TS)),("er",m(TE)))},"IC cells lost by cut in sel",int((np.isfinite(f2["ic"])&~np.isfinite(f["ic"])&S["sel"]).sum()))
