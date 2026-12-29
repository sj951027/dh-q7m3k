# 같은 씨앗으로 무작위 점수 구간을 다시 만들고, 참값을 0 이 아니라 '무작위 평균값'으로 두면 헛잡음 비율이 어떻게 되나 (무작위 점수만)
import sys; sys.dont_write_bytecode=True
sys.path.insert(0,'../..')
import json, numpy as np, lib_od as O, s0_calib as Z
from concurrent.futures import ProcessPoolExecutor
if __name__=="__main__":
    for kind in sys.argv[1:]:
        c=json.loads((O.HERE/f"out_s0_{kind}.json").read_text(encoding="utf-8")); W={}
        with ProcessPoolExecutor(6,initializer=Z.init,initargs=(kind,)) as ex:
            for q,(n,v) in enumerate(c["scores"].items()):
                R=list(ex.map(Z.one,[(1000*(q+1)+s,v["phi"]) for s in range(400)],chunksize=5))
                for y in ("ic20","bk40"):
                    mu=np.mean([r[y]["mean"] for r in R])
                    for m in O.METHODS:
                        a=np.array([r[y]["ci"][m] for r in R]); f0=np.mean((a[:,0]>0)|(a[:,1]<0)); f1=np.mean((a[:,0]>mu)|(a[:,1]<mu)); W.setdefault(m,[]).append((round(float(f0),4),round(float(f1),4)))
        print(kind,"(0 기준, 평균 기준) 순서: 빠른ic,빠른bk,느린ic,느린bk"); [print("  ",m,x,"worst0",max(a for a,_ in x),"worstC",max(b for _,b in x)) for m,x in W.items()]
        w={m:max(b for _,b in x) for m,x in W.items()}; good=[m for m in w if w[m]<=.07]; print("   고를 방법(평균 기준):",min(good,key=lambda m:c["rel_width"][m]) if good else min(w,key=w.get),"| 원래:",c["chosen"])
