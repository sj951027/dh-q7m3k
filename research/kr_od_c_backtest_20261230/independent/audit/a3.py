import sys; sys.dont_write_bytecode=True
sys.path.insert(0,'../..')
import numpy as np, pandas as pd, lib_od as O
S=pd.read_pickle(O.CACHE/"S.pkl"); L=pd.read_pickle(O.CACHE/"L.pkl"); mS=np.load("m_S.npz"); mL=np.load("m_L.npz")
al=lambda D,X:pd.DataFrame(X,index=D["dates"],columns=D["tick"])
d=[x for x in S["dates"] if x in set(L["dates"])]; t=[x for x in S["tick"] if x in set(L["tick"])]
g=lambda D,X:al(D,X).loc[d,t].values
cs,cl,vs,vl=g(S,S["close"]),g(L,L["close"]),g(S,S["vol"]),g(L,L["vol"])
ok=np.isfinite(cs)&np.isfinite(cl)&(vs>0)&(vl>0); rc=cs/cl; rv=vs/vl
print("common days",len(d),"tick",len(t),"close differs>5%",float((abs(rc-1)>.05)[ok].mean()),"vol differs>5%",float((abs(rv-1)>.05)[ok].mean()),"tick any close",int(((abs(rc-1)>.05)&ok).any(0).sum()),"vol",int(((abs(rv-1)>.05)&ok).any(0).sum()))
a=np.log(np.where(ok,(cs*vs)/(cl*vl),np.nan)); bad=np.abs(a)>.1
print("amount(종가×거래량) differs>10%",float(bad[ok].mean()))
# 금액 비가 최근 20일과 120일 사이에 달라진 칸 = amtx 오염
r20=pd.DataFrame(a).rolling(20,min_periods=5).mean().values; r120=pd.DataFrame(a).rolling(120,min_periods=20).mean().values; cont=np.abs(r20-r120)>.05
for n,m in (("L sel",g(L,L["sel"])),("L od top",g(L,mL["od"])),("L er top",g(L,mL["er"])),("S od top",g(S,mS["od"]))):
    m=m.astype(bool); m[:252]=False
    if n[0]=="L": m=m&np.isfinite(g(S,S["close"]))
    print(n,"cells",m.sum(),"amtx L/S mismatch share %",round(float(cont[m].mean())*100,2),"sign(L amtx lower)",int(((r20-r120)>.05)[m].sum()),int(((r20-r120)<-.05)[m].sum()))
# 겹치는 기간 상위 20 겹침 L vs S
ov=[len(set(np.array(t)[g(S,mS["od"])[i].astype(bool)])&set(np.array(t)[g(L,mL["od"])[i].astype(bool)]))/20 for i in range(len(d)) if d[i]>=S["dates"][252]]
print("S vs L od top20 overlap",np.mean(ov))
# 생존편향: S 기간에 폐지된 종목이 S 본표에 있나
Cl=al(L,L["close"]); last=Cl.apply(lambda c:c.last_valid_index()); dl=pd.Series(L["delisted"],index=L["tick"]); w=last[(dl)&(last>=S["dates"][252])]
print("L delisted with last date in S window",len(w),"in S",int(w.index.isin(S["tick"]).sum()), "L tickers w/ data after 20240705 not in S",int((~last[last>=S["dates"][252]].index.isin(S["tick"])).sum()))
R=al(L,L["rng"]).loc[S["dates"][252]:,[x for x in w.index if x not in set(S["tick"])]]; print("those: range cells",int(R.values.sum()),"of",int(al(L,L["rng"]).loc[S["dates"][252]:].values.sum()))
# -35% 하락 칸의 종목
for nm,D,M in (("S",S,mS),("L",L,mL)):
    Cf=al(D,D["close"]).ffill(); r=(Cf/Cf.shift(1)-1)
    ii,jj=np.where(r.values<-.35); 
    x=pd.DataFrame(dict(date=[D["dates"][i] for i in ii],t=[D["tick"][j] for j in jj],name=[D["names"].get(D["tick"][j]) for j in jj],r=r.values[ii,jj]))
    x["held_od40"]=[int(M["od"][max(0,i-41):max(0,i-1),j].sum()) for i,j in zip(ii,jj)]
    x["U1before"]=[int(D["U1"][max(0,i-41):max(0,i-1),j].sum()) for i,j in zip(ii,jj)]
    x["prevvol0"]=[bool(np.nan_to_num(D["vol"][i-1,j])<=0) for i,j in zip(ii,jj)]
    x["L_r"]=[ (lambda y: float(y) if y==y else None)( (al(L,L["close"]).get(t_, pd.Series(dtype=float)).ffill().pct_change().get(d_,np.nan)) ) for t_,d_ in zip(x.t,x.date)] if nm=="S" else None
    print(nm,"n",len(x)); print(x[x.held_od40>0].to_string()); print(x[x.U1before>0].drop(columns="name").head(25).to_string())
