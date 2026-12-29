import sys; sys.dont_write_bytecode=True
sys.path.insert(0,'../..')
import numpy as np, pandas as pd, lib_od as O
for kind in sys.argv[1:]:
    D=pd.read_pickle(O.CACHE/f"{kind}.pkl"); n=len(D["dates"]); C=D["close"]; k=D["kospi"]; rng,sel,U1=D["rng"],D["sel"],D["U1"]
    print("=====",kind,"days",n,D["dates"][0],D["dates"][252],D["dates"][-1],"tick",len(D["tick"]),"delisted",int(D["delisted"].sum()),"bad",D["bad"])
    print("ix nan",D["ix"].isna().sum().to_dict(), "first",D["ix"].first_valid_index())
    yr=pd.Series([d[:4] for d in D["dates"][252:]])
    print("per-year U1/rng/sel median", {y:(int(np.median(U1[252:][yr==y].sum(1))),int(np.median(rng[252:][yr==y].sum(1))),int(np.median(sel[252:][yr==y][:,k].sum(1))),int(np.median(sel[252:][yr==y][:,~k].sum(1)))) for y in yr.unique()})
    print("last-day close exists",int(np.isfinite(C[-1]).sum()),"high<close share in rng",float((D["high"]<C)[rng].mean()))
    T={"od":O.tops(D,D["od"]),"er":O.tops(D,D["er"])}
    def tm(t):
        m=np.zeros(C.shape,bool)
        for i in range(252,n):
            c=t[i].ravel(); m[i,c[c>=0]]=True
        return m
    M={"od":tm(T["od"]),"er":tm(T["er"])}
    for i in range(252): rng[i]=sel[i]=U1[i]=False
    Cf=pd.DataFrame(C).ffill().values
    rr=Cf[1:]/Cf[:-1]-1; rr=np.vstack([np.full((1,C.shape[1]),np.nan),rr])
    for h in (20,40):
        f=O.fwd(D,h); mx=O._slide_max(np.abs(rr),h); dn=O._slide_max(-rr,h)
        miss=np.isfinite(f["ic"])&(mx>O.CAP)
        print("h",h,"last",D["dates"][f["last"]-1],"exit",D["dates"][f["last"]-1+1+h],"IC cells with gap jump >32% uncut: sel",int((miss&sel).sum()),"of",int((np.isfinite(f["ic"])&sel).sum()))
        for nme,m in (("U1",U1),("rng",rng),("sel",sel),("od top",M["od"]),("er top",M["er"])):
            fin=np.isfinite(f["bk_all"])&m; up=f["up"]&m; d=(dn>.35)&np.isfinite(f["bk"])&m
            s=f"   {nme:7s} cells {fin.sum()} up>35% removed {up.sum()} ({up.sum()/max(1,fin.sum())*100:.3f}%) down<-35% kept {d.sum()} ({d.sum()/max(1,fin.sum())*100:.3f}%) nobuy {(f['nobuy']&m)[:f['last']].sum()} ended {(f['ended']&m).sum()}"
            print(s)
        # 잣대: 뺀 값 vs 둔 값
        def ew(key,m):
            v=[]
            for q in (True,False):
                X=np.where(m[:, k==q],f[key][:,k==q],np.nan); v.append(np.nanmean(X[252:f["last"]],1))
            return np.mean(v,0)
        for nme,m in (("market",U1),("range",rng)):
            a,b=ew("bk",m),ew("bk_all",m)
            z=np.where(f["ended"]&D["delisted"][None,:],np.minimum(f["bk"],-90),f["bk"]); f["z"]=z; c=ew("z",m)
            print("   bench",nme,"filtered",round(np.nanmean(a),3),"all-minus-filtered",round(np.nanmean(b-a),3),"d90-minus-filtered",round(np.nanmean(c-a),3))
    # 분할/정지 흔적: 지난 120일 안에 거래량 0 이 2일 이상
    zv=(np.nan_to_num(D["vol"])<=0)&np.isfinite(C); hz=pd.DataFrame(zv.astype(float)).rolling(120,min_periods=1).sum().values>=2
    print("halt>=2d in last 120d share:", {nme:round(float(hz[m].mean())*100,2) for nme,m in (("rng",rng),("sel",sel),("od top",M["od"]),("er top",M["er"]))})
    np.savez_compressed(f"m_{kind}.npz",od=M["od"],er=M["er"],hz=hz)
