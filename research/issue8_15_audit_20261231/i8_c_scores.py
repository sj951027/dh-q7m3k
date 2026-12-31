# -*- coding: utf-8 -*-
"""C. 고친 재무 값으로 v30·v32a 점수를 다시 계산해 옛/새를 견준다 — 수익은 읽지도 계산하지도 않는다(점수·순위·건수만).

계산 함수(correct · score · ranks · compare)는 12/26 c_rank.py 의 앞부분을 그대로 불러 쓴다. 그 규칙대로 옛 규칙으로 저장값이 먼저 재현된 칸만 고친다.
사용: python -X utf8 i8_c_scores.py v30 | v32a | stage3      (셋을 따로 — 하나에 1분 안팎)
"""
import sys
import numpy as np
import pandas as pd
from i8_common import *

src = (OLD26 / "c_rank.py").read_text(encoding="utf-8").split("# ---------- v30 · v32a")[0]
exec(compile(src, "c_rank.py(앞부분)", "exec"))
part = sys.argv[1]
SPAN = (("전체", lambda r: r > ""), ("돈 잣대 창(건수·순위만) 20260916~", lambda r: r >= "20260916"), ("12월", lambda r: r >= "20261201"), *((f"run {x}", lambda r, x=x: r == x) for x in RUNS4))
WID = [(0, 0, "0"), (1, 5, "1~5"), (6, 20, "6~20"), (21, 50, "21~50"), (51, 100, "51~100"), (101, 9999, "100 넘게")]
NEED = ["run_id", "market", "ticker", "name", "sector", "corp_code", "risk_level", "falling_knife", "amt_avg_1m_억", "annual_year", "annual_latest_억", "annual_prev_억", "annual_yoy_%", "annual_fs_div", "annual_op_account_id",
        "ocf_latest_억", "q_period", "q_latest_억", "q_prev_억", "quarterly_yoy_%", "q_fs_div", "q_op_account_id", "earnings_pattern", "fundamental_score", "ocf_pattern", "ocf_score", "ocf_to_op_ratio",
        "value_score", "value_source", "quality_score", "turnaround_score", "reversal_score", "supply_score_v2", "oversold_component", "final_score_v3", "grade", "bucket"]


def width(x):
    x = x.dropna().abs().astype(int); n = max(len(x), 1)
    return " · ".join(f"{lab}: {int(x.between(a, b).sum())}({x.between(a, b).sum() / n:.1%})" for a, b, lab in WID) + (f" · 중앙 {x.median():.0f} · 90% {x.quantile(.9):.0f} · 최대 {x.max()}" if len(x) else "")


if part in ("v30", "v32a"):
    spec, col, L, bad = V3.MODELS[part], "final_score_v3", [], 0
    for p in sorted((ROOT / {"v30": "v3_archive", "v32a": "v32a_archive"}[part]).glob("*.csv")):
        a = pd.read_csv(p, encoding="utf-8-sig", usecols=lambda c: c in NEED, dtype={"ticker": str, "corp_code": str, "run_id": str, "annual_op_account_id": str, "q_op_account_id": str})
        a["ticker"] = a.ticker.str.zfill(6); rid, mk = p.stem.split("_")[-1], p.stem.split("_")[-2]
        o = score(a, spec); bad += int((((o[col] - a[col]).abs() >= 0.051) | (o.grade != a.grade) | (o.bucket != a.bucket)).sum())
        c, st = correct(a); n = score(c, spec); ro, rn = o.ticker.map(ranks(o, col)), o.ticker.map(ranks(n, col))
        L.append(pd.DataFrame(dict(run_id=rid, 시장=mk, ticker=o.ticker, name=o["name"], 상태=st, 점수옛=o[col], 점수새=n[col], 순위옛=ro, 순위새=rn, 실적옛=a.earnings_pattern, 실적새=c.earnings_pattern, 현금옛=a.ocf_pattern, 현금새=c.ocf_pattern,
                                   연간옛=a["annual_yoy_%"], 연간새=c["annual_yoy_%"], 분기옛=a["quarterly_yoy_%"], 분기새=c["quarterly_yoy_%"], 연간억옛=a["annual_latest_억"], 연간억새=c["annual_latest_억"], 등급옛=o.grade, 등급새=n.grade, 버킷옛=o.bucket, 버킷새=n.bucket)))
    R = pd.concat(L, ignore_index=True); print(f"[{part}] {len(R):,}행 · run {R.run_id.nunique()} ({R.run_id.min()}~{R.run_id.max()}) · 옛 값으로 보관 점수·등급·버킷이 재현 안 된 행 {bad}")
    E = R.상태.ne("해당없음"); on, nn = R.점수옛 > -999, R.점수새 > -999; dl = (R.점수새 - R.점수옛).abs(); out = []
    for k in (10, 20): R[f"새로{k}"] = (R.순위새 <= k) & ~(R.순위옛 <= k)
    for lab, f in SPAN:
        for mk in ("둘 다", "kospi", "kosdaq"):
            m = f(R.run_id) & (True if mk == "둘 다" else R.시장.eq(mk)); g = R[m]
            if not len(g): continue
            both = m & on & nn; ch = both & (dl > 0.05); cell = g.groupby(["run_id", "시장"])
            d = dict(범위=lab, 시장=mk, 칸=cell.ngroups, 행=len(g), 오독행=int((m & E).sum()), 온전=int((m & R.상태.eq("온전")).sum()), 일부=int((m & R.상태.eq("일부")).sum()), 못고침=int((m & R.상태.eq("못함")).sum()),
                     점수바뀜=int((m & (dl > 0.05)).sum()), 바뀜_점수끼리=int(ch.sum()), 최대점수차=round(float(dl[both].max()), 1), 제외에서나옴=int((m & ~on & nn).sum()), 제외로들어감=int((m & on & ~nn).sum()),
                     실적패턴바뀜=int((g.실적옛.fillna("") != g.실적새.fillna("")).sum()), 현금패턴바뀜=int((g.현금옛.fillna("") != g.현금새.fillna("")).sum()), 등급바뀜=int((g.등급옛 != g.등급새).sum()), 버킷바뀜=int((g.버킷옛 != g.버킷새).sum()))
            for k in (10, 20):
                x = cell[f"새로{k}"].sum(); d.update({f"상위{k}_교체합": int(x.sum()), f"상위{k}_교체평균": round(x.mean(), 3), f"상위{k}_최대": int(x.max()), f"상위{k}_바뀐칸": int((x > 0).sum())})
            out.append(d)
    T = pd.DataFrame(out); T.to_csv(OUT / f"c_summary_{part}.csv", index=False, encoding="utf-8-sig"); print(T.set_index(["범위", "시장"]).T.to_string())
    mv = R.순위새 - R.순위옛; both = on & nn
    print("\n순위 이동 폭(앞뒤 모두 점수가 있는 행):")
    for lab, m in (("오독 행 전체", both & E), ("오독 아닌 행(밀려난 것)", both & ~E), ("옛 상위 10", both & (R.순위옛 <= 10)), ("옛 상위 20", both & (R.순위옛 <= 20)), ("오독 행 · 12월", both & E & (R.run_id >= "20261201"))):
        print(f"  {lab} {int(m.sum()):,}행 — {width(mv[m])}")
    x = mv[both & E]; print(f"  오독 행의 방향: 올라감 {int((x < 0).sum())} · 내려감 {int((x > 0).sum())} · 그대로 {int((x == 0).sum())}")
    print("\n현금 패턴(행=옛 · 열=새):\n", pd.crosstab(R[E].현금옛, R[E].현금새).to_string()); print("실적 패턴:\n", pd.crosstab(R[E].실적옛, R[E].실적새).to_string())
    w = R[R.run_id.isin(RUNS4) & E]; w.drop(columns=["새로10", "새로20"]).sort_values(["run_id", "시장", "순위새"]).to_csv(OUT / f"c_recent_before_after_{part}.csv", index=False, encoding="utf-8-sig")
    q = R[R.run_id.isin(RUNS4) & (R.새로10 | ((R.순위옛 <= 10) & ~(R.순위새 <= 10)))]; print("\n최근 네 run 에서 상위 10 을 드나드는 종목:"); print(q[["run_id", "시장", "ticker", "name", "상태", "점수옛", "점수새", "순위옛", "순위새"]].to_string(index=False))
    t = R[E & R.상태.ne("온전")].groupby(["ticker", "name", "상태"]).run_id.agg(["size", "min", "max"]); print("\n다 고치지 못한 행:\n", t.to_string())
else:
    cols = ["run_id", "market", "ticker", "sector", "corp_code"] + NEED[9:27] + ["final_score"]
    s = pd.read_sql("SELECT " + ",".join(f'"{c}"' for c in cols) + " FROM stage3_final", history()); s["ticker"] = s.ticker.str.zfill(6)
    sc, st = correct(s); E = st.ne("해당없음"); print(f"[stage3_final] {len(s):,}행 · 오독 {int(E.sum())} · 상태 {st[E].value_counts().to_dict()}")
    same = sum(S3.classify_pattern(fl(a), fl(b))[0] == p for a, b, p in s.loc[E, ["annual_yoy_%", "quarterly_yoy_%", "earnings_pattern"]].itertuples(index=False)); print("저장된 실적 패턴 재현(오독 행):", same, "/", int(E.sum()))
    sc["final_score"] = (s.final_score - s.fundamental_score.fillna(0) - s.ocf_score.fillna(0) + sc.fundamental_score.fillna(0) + sc.ocf_score.fillna(0)).round(1); d = (sc.final_score - s.final_score).abs()
    print(f"실적 패턴이 바뀌는 행 {int((s.earnings_pattern.fillna('') != sc.earnings_pattern.fillna('')).sum())} · 현금 패턴 {int((s.ocf_pattern.fillna('') != sc.ocf_pattern.fillna('')).sum())} · 옛 점수(final_score) {int((d > 0.05).sum())}행(최대 {d.max():.1f}점)")
    lg = pd.read_sql("SELECT run_id, ticker, marcap_rank, ocf_to_op_ratio r, quality_gate g, annual_yoy, quarterly_yoy, stage3_src_run src FROM large_final", history()); lg["ticker"] = lg.ticker.str.zfill(6)
    m = lg.merge(pd.DataFrame(dict(src=s.run_id, ticker=s.ticker, A=s.annual_op_account_id.eq(NON), Q=s.q_op_account_id.eq(NON), nr=sc.ocf_to_op_ratio, nay=sc["annual_yoy_%"], nqy=sc["quarterly_yoy_%"], st=st, oa=s["annual_latest_억"], na=sc["annual_latest_억"])), on=["src", "ticker"], how="left")
    print(f"\n[large_final] {len(lg):,}행 · run {lg.run_id.nunique()} ({lg.run_id.min()}~{lg.run_id.max()}) · stage3 짝 있음 {int(m.st.notna().sum()):,}")
    a = m.A.eq(True); fixed = a & (m.oa.ne(m.na) | m.st.eq("온전")); ng = pd.Series(np.where(m.nr.isna(), np.nan, m.nr.between(0.7, 5.0)), index=m.index); ch = fixed & ~((ng == m.g) | (ng.isna() & m.g.isna()))
    for lab, k in (("전체", m.run_id > ""), ("순위 300 안", m.marcap_rank <= 300), *((f"run {r}", m.run_id == r) for r in RUNS4)):
        x = k & ch; print(f"  {lab}: 게이트 재료(연간)가 오독 {int((k & a).sum())}행·{m[k & a].ticker.nunique()}종목 · 고쳐 봄 {int((k & fixed).sum())} · 게이트 달라짐 {int(x.sum())}행·{m[x].ticker.nunique()}종목 (통과→미통과 {int((x & m.g.eq(1) & ng.eq(0)).sum())} · 미통과→통과 {int((x & m.g.eq(0) & ng.eq(1)).sum())} · 값→자료없음 {int((x & m.g.notna() & ng.isna()).sum())} · 자료없음→값 {int((x & m.g.isna()).sum())})"
              f" · 연간/분기 YoY 칸이 오독 {int((k & a).sum())}/{int((k & m.Q.eq(True)).sum())}행")
    z = ch & m.g.isna(); print("  자료없음 → 새 값:", ng[z].map({1.0: "통과", 0.0: "미통과"}).value_counts().to_dict())
