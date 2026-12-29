import sys; sys.dont_write_bytecode=True
sys.path.insert(0,'../..')
import numpy as np, pandas as pd, sqlite3, lib_od as O
S=pd.read_pickle(O.CACHE/"S.pkl"); 
con=O.ro(O.REPO/"history.db")
print(con.execute("select sql from sqlite_master where name='stage1_oversold'").fetchone()[0][:900])
cols=[r[1] for r in con.execute("pragma table_info(stage1_oversold)")]
dc="run_id" if "run_id" in cols else "date"
q=pd.read_sql(f"SELECT * FROM stage1_oversold WHERE substr({dc},1,8)<='20261103'",con)
print(q[dc].min(),q[dc].max(),q[dc].nunique())
q["d"]=q[dc].astype(str).str[:8]; sc=[c for c in cols if "score" in c.lower()]; print(sc)
s=sc[0] if "oversold_score" not in cols else "oversold_score"
di={d:i for i,d in enumerate(S["dates"])}; ti={t:i for i,t in enumerate(S["tick"])}
q=q[q.d.isin(di)]; q["ticker"]=q.ticker.astype(str).str.zfill(6)
q=q.drop_duplicates(["d","ticker"],keep="last")
i=q.d.map(di).values; j=q.ticker.map(ti); ok=j.notna().values; print("stage1 rows",len(q),"not in S",int((~ok).sum()))
i=i[ok]; j=j[ok].astype(int).values; a=q[s].values[ok].astype(float); b=S["os"][i,j]
df=np.abs(a-b); print("diff: nan",np.isnan(b).mean(),"<=0.15",np.nanmean(df<=.15),"door side mismatch",np.mean((a<40)!=(b<40)))
# U1/rng 안인데 stage1 에 없는 종목, 상위20 비교
st=np.zeros(S["U1"].shape,bool); st[i,j]=True; osv=np.full(st.shape,np.nan); osv[i,j]=a
T=O.tops(S,S["od"]); days=sorted(set(i)); res=[]
for d in days:
    r=S["rng"][d]; r2=st[d]&(osv[d]<40)&S["U1"][d]
    c=T[d].ravel(); c=c[c>=0]; res.append((S["dates"][d],r.sum(),(r&~st[d]).sum(),(r&~(osv[d]<40)).sum(),np.mean(st[d][c]&(osv[d][c]<40))))
R=pd.DataFrame(res,columns=["d","rng","rng_not_stage1","rng_fail_door","top_ok"]); print(R.describe().to_string()); print(R.sort_values("top_ok").head(8).to_string())
