# -*- coding: utf-8 -*-
"""이슈 #15 ① — 되돌아간 재무 값을 (가) 조회 실패(빈 값) / (나) 최신 값으로 바꾸면 v30 점수·상위 10 이 얼마나 달라지나.
그날 얼린 원본(v3_archive·v32a_archive)의 재무 칸만 메모리에서 바꿔 다시 계산한다. 수익은 붙이지 않는다. 네트워크·DB 쓰기 없음.
합산식은 research/issue_impact_audit_20261222/s2_issue8_recompute.py 의 v3_score 를 옮긴 것(아래 '재현' 줄로 운영 값과 대조).

대상 ① 연간 되돌아간 행(142행 · 7/21~8/03)  ② 9/01~9/07 에 2026 반기 대신 2026 1분기를 쓴 행 가운데 9/15 까지 반기를 얻은 종목
실행: python -X utf8 m2_score_impact.py (DQ_ROOT)   산출: 화면 + m2_score_impact.csv
"""
import os, sys, sqlite3
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("DQ_ROOT") or HERE.parents[1])
os.chdir(ROOT); sys.path.insert(0, str(ROOT)); os.environ.setdefault("DART_API_KEY", "")
import stage3_fundamental_momentum_v2_6 as S3   # 순수 함수만
import v3_rescore as V3                          # 순수 함수만


def f(x):
    x = pd.to_numeric(x, errors="coerce"); return None if pd.isna(x) else float(x)


def v3_score(df, spec):
    d = df.copy(); w = spec["w"]
    d["quality_score"] = V3.quality_score(d); d["turnaround_score"] = V3.turnaround_score(d)
    fk = V3._flag(d["falling_knife"]); risk = d["risk_level"].astype(str)
    hard = d["ocf_pattern"].isin(["이중적자"]); soft = d["ocf_pattern"].isin(["밸류트랩의심"])
    pen = (risk == "주의").astype(int) * spec["penalty_caution"] + soft.astype(int) * spec["penalty_soft_trap"]
    s = (d["value_score"] * w["value"] + d["quality_score"] * w["quality"] + d["turnaround_score"] * w["turnaround"]
         + d["reversal_score"] * w["reversal"] + d["supply_score_v2"] * w["supply"] + d["oversold_component"] * w["oversold"] + pen).round(1)
    s[(risk == "위험") | fk | hard] = -999
    if spec.get("liquidity_cap_median", False):
        a = V3._num(d["amt_avg_1m_억"]); s[~(a <= a.median())] = -999
    return s


def refill(d, i, ay, alat, ocf, qy):
    """재무 네 값 → 패턴·점수 칸을 운영 함수로 다시 낸다."""
    pat, fund = S3.classify_pattern(ay, qy); osc, opat, ratio, _ = S3.calculate_ocf_score(alat, ocf, sector=d.at[i, "sector"])
    for c, v in (("annual_yoy_%", ay), ("annual_latest_억", alat), ("ocf_latest_억", ocf), ("quarterly_yoy_%", qy), ("ocf_to_op_ratio", ratio)):
        d.at[i, c] = np.nan if v is None else v
    d.at[i, "earnings_pattern"] = pat; d.at[i, "ocf_pattern"] = opat


def top10(d, s):
    x = pd.DataFrame({"t": d.ticker, "s": s}); x = x[x.s > -999].sort_values(["s", "t"], ascending=[False, True]); return set(x.t.head(10))


con = sqlite3.connect(f"file:{(ROOT / 'history.db').as_posix()}?mode=ro", uri=True)
h = pd.read_sql('SELECT run_id, LOWER(market) market, ticker, annual_year, "annual_latest_억" alat, "annual_yoy_%" ay, "ocf_latest_억" ocf, q_period, "quarterly_yoy_%" qy, ocf_pattern FROM stage3_final', con)
h["run_id"] = h.run_id.astype(str); h["ticker"] = h.ticker.astype(str).str.zfill(6)
A_rows = h[h.annual_year == 2024]
good = h[h.annual_year == 2025]
half = h[(h.q_period == "2026 H1") & (h.run_id <= "20260915")].sort_values("run_id").drop_duplicates("ticker").set_index("ticker")
Q_rows = h[(h.run_id >= "20260901") & (h.run_id <= "20260907") & (h.q_period == "2026 Q1") & h.ticker.isin(half.index)]
print("① 연간 되돌아간 행", len(A_rows), "· ② 분기 조용히 내려간 행", len(Q_rows), "종목", Q_rows.ticker.nunique(), "run 별", Q_rows.groupby("run_id").size().to_dict())


def nearest_good(tk, rid):
    g = good[good.ticker == tk]; b = g[g.run_id < rid]; a = g[g.run_id > rid]
    return b.iloc[b.run_id.argmax()] if len(b) else a.iloc[a.run_id.argmin()]


rows = []; rep_n = rep_ok = 0
for kind, R in (("연간", A_rows), ("분기", Q_rows)):
    for model, adir, pre in (("v30", "v3_archive", "v3"), ("v32a", "v32a_archive", "v32a")):
        spec = V3.MODELS[model]
        for (rid, mkt), g in R.groupby(["run_id", "market"]):
            p = ROOT / adir / f"{pre}_{mkt}_{rid}.csv"
            if not p.exists(): continue
            a = pd.read_csv(p, dtype={"ticker": str}, encoding="utf-8-sig"); a["ticker"] = a.ticker.str.zfill(6)
            a = a.reset_index(drop=True); old = v3_score(a, spec)
            rep_n += len(a); rep_ok += int((np.abs(old - a["final_score_v3"]) < 0.051).sum())
            t0 = top10(a, old); aff = a.index[a.ticker.isin(set(g.ticker))]
            for sc in ("가", "나"):
                b = a.copy()
                for c in ("annual_yoy_%", "annual_latest_억", "ocf_latest_억", "quarterly_yoy_%", "ocf_to_op_ratio"): b[c] = pd.to_numeric(b[c], errors="coerce").astype(float)
                for i in aff:
                    ay, al, oc, qy = (f(a.at[i, c]) for c in ("annual_yoy_%", "annual_latest_억", "ocf_latest_억", "quarterly_yoy_%"))
                    if kind == "연간":
                        if sc == "가": ay = al = oc = None
                        else:
                            n = nearest_good(a.at[i, "ticker"], rid); ay, al, oc = f(n.ay), f(n.alat), f(n.ocf)
                    else:
                        qy = None if sc == "가" else f(half.at[a.at[i, "ticker"], "qy"])
                    refill(b, i, ay, al, oc, qy)
                new = v3_score(b, spec); t1 = top10(b, new); dl = (new - old)[aff]; both = (old[aff] > -999) & (new[aff] > -999)
                rows.append(dict(kind=kind, model=model, scen=sc, run_id=rid, market=mkt, n=len(a), aff=len(aff), changed=int((dl.abs() > .051).sum()),
                                 excl_in=int(((old[aff] > -999) & (new[aff] == -999)).sum()), excl_out=int(((old[aff] == -999) & (new[aff] > -999)).sum()),
                                 abs_med=float(dl[both].abs().median()) if both.any() else np.nan, abs_max=float(dl[both].abs().max()) if both.any() else np.nan,
                                 top10_aff=len(t0 & set(a.ticker[aff])), top10_out=len(t0 - t1)))
T = pd.DataFrame(rows); T.to_csv(HERE / "m2_score_impact.csv", index=False, encoding="utf-8-sig")
print(f"보관 점수 재현: {rep_ok}/{rep_n}")
S = T.groupby(["kind", "model", "scen"]).agg(cells=("n", "size"), aff=("aff", "sum"), changed=("changed", "sum"), excl_in=("excl_in", "sum"), excl_out=("excl_out", "sum"),
      abs_med=("abs_med", "median"), abs_max=("abs_max", "max"), top10_aff=("top10_aff", "sum"), top10_out=("top10_out", "sum"), cells_chg=("top10_out", lambda s: int((s > 0).sum())))
print(S.round(1).to_string())

# 고치면 재무 결손 경고(시장별 5%·30종목 이상)가 더 뜨는 날 — 연간 되돌아간 행을 '데이터없음'으로 볼 때
import notify_telegram as NT
h["gap"] = h.ocf_pattern.eq("데이터없음"); h["gap2"] = h.gap | (h.annual_year == 2024)
w = h[h.run_id.isin(A_rows.run_id.unique())].groupby(["run_id", "market"]).agg(n=("gap", "size"), 전=("gap", "sum"), 후=("gap2", "sum"))
w["전%"] = (w["전"] / w.n * 100).round(1); w["후%"] = (w["후"] / w.n * 100).round(1)
w["새 경고"] = (w.n >= NT.FIN_GAP_MIN_N) & (w["후"] / w.n >= NT.FIN_GAP_WARN) & ~(w["전"] / w.n >= NT.FIN_GAP_WARN)
print("※ 위 상위 10 교체와 아래 경고 수는 **되돌아간 행만** 빈 값으로 본 하한이다 — 그날 연결재무 요청이 끊긴 별도재무 회사는 기록이 없어 못 센다(패치가 14일 안의 013 답으로 지킨다 · z1 [나]).")
print("경고 문턱", NT.FIN_GAP_WARN, "최소", NT.FIN_GAP_MIN_N, "\n", w.to_string())
