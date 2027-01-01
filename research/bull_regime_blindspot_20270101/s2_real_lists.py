# -*- coding: utf-8 -*-
"""실제 v30·lv_e 상위 10 이 대리와 같은 칸을 비우는지 — 구성만 센다. 수익은 읽지도 계산하지도 않는다. run 2026-06-05 ~ 2026-09-11."""
import lib_bull as B
import numpy as np
import pandas as pd
from s1_main import Mk

Q = dict(v30="SELECT run_id,market,ticker,final_score_v3 s FROM v3_scores WHERE model_id='v30' AND final_score_v3>-900 AND run_id BETWEEN '20260605' AND ?",
         lve="SELECT run_id,market,ticker,lowvol_score s FROM lowvol_scores WHERE model_id='lv_e' AND lowvol_score IS NOT NULL AND run_id BETWEEN '20260605' AND ?")


def main():
    con = B.ro(B.HIST); R = {k: pd.read_sql(q, con, params=(B.LAST,)) for k, q in Q.items()}; con.close(); rows = []; miss = {}
    for mk in B.MK:
        M = Mk(mk); di = {d: k for k, d in enumerate(M.dates)}; tk = {t: k for k, t in enumerate(M.z["tick"].astype(str))}; real = {}
        for k, s in R.items():
            t10 = s[s.market.str.upper() == mk].sort_values(["run_id", "s", "ticker"], ascending=[True, False, True]).groupby("run_id").head(10); miss[f"{mk} {k} 상위 10 중 시세판에 없는 자리"] = f"{int((~t10.ticker.astype(str).isin(tk)).sum())}/{len(t10)}"
            s = s.assign(run_id=s.run_id.astype(str), j=s.ticker.astype(str).map(tk)); assert s.run_id.max() <= B.LAST
            s = s[s.run_id.isin(di) & s.j.notna()].sort_values(["run_id", "s", "ticker"], ascending=[True, False, True]).groupby("run_id").head(10); real[k] = {d: g.j.astype(int).values for d, g in s.groupby("run_id")}
        days = [d for d in sorted(set(real["v30"]) & set(real["lve"])) if M.z["u"][di[d]].any()]; i = np.array([di[d] for d in days])
        for ax, (key, names) in M.axes.items():
            L = M.z[key]; U = np.array([[(L[a] == j).sum() for j in range(len(names))] for a in i], float); U = (U / U.sum(1, keepdims=True)).mean(0); assert np.isfinite(U).all()
            cp = np.where(M.z["u"][i], np.nan_to_num(M.z["cap"][i]), 0.0); cp = np.stack([(cp * (L[i] == j)).sum(1) for j in range(len(names))], 1); cp = (cp / cp.sum(1, keepdims=True)).mean(0)
            sh = lambda get: np.mean([np.bincount(x[x >= 0], minlength=len(names)) / max((x >= 0).sum(), 1) for x in (L[a, get(a, d)] for a, d in zip(i, days))], 0)
            P = {k: sh(lambda a, d, k=k: M.z["T_" + k][a, :10][M.z["T_" + k][a, :10] >= 0]) for k in Q}; A = {k: sh(lambda a, d, k=k: real[k][d]) for k in Q}
            for j, n in enumerate(names):
                rows.append(dict(시장=mk, 축=ax, 칸=n, 날수=len(days), U비중=U[j] * 100, 실제v30=A["v30"][j] * 100, 대리v30=P["v30"][j] * 100, 실제lv_e=A["lve"][j] * 100, 대리lv_e=P["lve"][j] * 100, 실제배율=(A["v30"][j] + A["lve"][j]) / 2 / U[j] if U[j] else np.nan, 대리배율=(P["v30"][j] + P["lve"][j]) / 2 / U[j] if U[j] else np.nan, 시총비중=cp[j] * 100, 실제배율_지수=(A["v30"][j] + A["lve"][j]) / 2 / cp[j] if cp[j] else np.nan, 대리배율_지수=(P["v30"][j] + P["lve"][j]) / 2 / cp[j] if cp[j] else np.nan))
    pd.DataFrame(rows).round(2).to_csv(B.HERE / "out_real_vs_proxy.csv", index=False, encoding="utf-8-sig", lineterminator="\n"); print("끝", len(rows), miss)


if __name__ == "__main__":
    main()
