import sys; sys.dont_write_bytecode=True
sys.path.insert(0,'../..')
import numpy as np, pandas as pd, lib_od as O
for kind in ("S","L"):
    D=pd.read_pickle(O.CACHE/f"{kind}.pkl"); k=D["kospi"]; f=O.fwd(D,40); I=np.arange(252,f["last"])
    ew=lambda m:np.mean([np.nanmean(np.where(m[:,k==q],f["bk"][:,k==q],np.nan)[I],1) for q in (True,False)],0)
    rm=ew(D["rng"])-ew(D["U1"]); sr=ew(D["sel"])-ew(D["rng"]); G=O.groups(D["dates"],I)
    for nme,v in (("range-market",rm),("sel-range",sr)):
        print(kind,nme,"mean",round(v.mean(),3),{m:tuple(np.round(fn(v,G),2)) for m,fn in O.METHODS.items()})
        for g in ("c60","c120"):
            m=pd.Series(v).groupby(G[g]).mean(); print("   ",g,"n",len(m),"lag1 autocorr",round(m.autocorr(1),2),"lag2",round(m.autocorr(2),2),"sizes last",pd.Series(v).groupby(G[g]).size().iloc[-1])
    ix=D["ix"].values; up=ix>D["ix"].rolling(20).mean().values
    for q,a in ((0,"KOSPI"),(1,"KOSDAQ")):
        for s,z in (("up",up[I,q]),("dn",~up[I,q])):
            GG=O.groups(D["dates"],I[z]); v=rm[z]; print("   regime",a,s,"mean",round(v.mean(),2),{m:round(np.mean(O.METHODS[m](v,GG)),2) for m in ("60일 묶음 t","120일 묶음 t","연도 묶음 t")})
