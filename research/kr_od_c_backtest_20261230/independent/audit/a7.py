import sys; sys.dont_write_bytecode=True
sys.path.insert(0,'../..')
import numpy as np, pandas as pd, lib_od as O
# 앞날 누출 시험: LOCK 전 임의 날짜 뒤를 잘라 다시 만들면 신호가 같은가 (S)
S=pd.read_pickle(O.CACHE/"S.pkl"); P=O.load("S"); cut=600
import copy
f={k:v.iloc[:cut] for k,v in P.f.items()}; Q=O.Pan(f,P.market,P.names); F=O.OO.features(Q); OS=O.OO.oversold(Q); U1,U2,U2g=O.OO.universe(Q,F,Q.names)
r=U2g.values&(OS.values<40); print("range equal",bool((r==S["rng"][:cut]).all()),"os equal",bool(np.allclose(OS.values.astype(np.float32),S["os"][:cut],equal_nan=True)))
s=r&(F["er60"].values>0); print("sel equal",bool((s==S["sel"][:cut]).all()))
# fwd 를 느린 방법으로 대조
D=S; C=D["close"]; g=np.random.default_rng(3)
for h in (20,60):
    f=O.fwd(D,h); bad=0; N=0
    for i in g.integers(252,f["last"],40):
        for j in g.choice(np.flatnonzero(D["rng"][i]),20):
            e,x=C[i+1,j],C[i+1+h,j]; w=[C[t,j]/C[t-1,j]-1 for t in range(i+2,i+2+h)]; w=[z for z in w if z==z]
            ic=(x/e-1)*100 if e==e and x==x and max(map(abs,w))<=.32 else np.nan
            N+=1; bad+=not((ic!=ic and f["ic"][i,j]!=f["ic"][i,j]) or abs(ic-f["ic"][i,j])<1e-9)
    print("h",h,"checked",N,"mismatch",bad,"entry/exit last",D["dates"][f["last"]],D["dates"][f["last"]+h])
