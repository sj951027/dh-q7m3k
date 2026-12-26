# -*- coding: utf-8 -*-
"""급락 선행 경보 축 ① — VIX/VIX3M 기간구조 역전. 사양은 PREDESIGN_crash_fragility_20261226.md §3·§5·§5-2 (D106·D109 잠금).

읽기 전용: stress_ext_10y.db · ohlcv_10y.db 를 mode=ro + PRAGMA query_only=ON 으로 연다.
평가 코드는 축 ② 스크립트(crash_fragility_ar_20261226.py)의 것을 그대로 불러 쓴다(같은 틀·같은 잣대).
  python -X utf8 research/crash_fragility_vix_20261226.py vars   # 날짜 맞추기·묵은 날·경보 건수(타깃 없음) → vix_vars.csv
  python -X utf8 research/crash_fragility_vix_20261226.py join   # 타깃 결합 — 한 번만(vix_join_runs.log 에 한 줄)
"""
import sqlite3, sys, time, datetime, bisect
from pathlib import Path
import numpy as np, pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crash_fragility_ar_20261226 as ar   # frame · evaluate · segments · auc · 상수

OUT = ar.OUT
DB = Path(__file__).resolve().parents[1] / ".." / "dh-q7m3k-data" / "stress_ext_10y.db"
STALE = 5; START_MAIN = "20160704"   # 축 ② 의 첫 평가 날
VARS = [("TS", "주: VIX/VIX3M (미국 날짜 ≤ t−1)"), ("TS_lag2", "감도: ≤ t−2")]


def ymd(d):
    return datetime.date(int(d[:4]), int(d[4:6]), int(d[6:]))


def build():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
    v = dict(con.execute("SELECT date, close FROM series_daily WHERE series='VIX_CBOE'").fetchall())
    m = dict(con.execute("SELECT date, close FROM series_daily WHERE series='VIX3M_CBOE'").fetchall())
    con.close()
    us = sorted(set(v) & set(m)); ts = [v[d] / m[d] for d in us]
    F = ar.frame()
    rows = []
    for t in F.index:
        row = dict(date=t)
        for name, lag in (("TS", 1), ("TS_lag2", 2)):
            lim = (ymd(t) - datetime.timedelta(days=lag)).strftime("%Y%m%d")
            k = bisect.bisect_right(us, lim) - 1
            if k < 0:
                continue
            age = (ymd(t) - ymd(us[k])).days
            row[f"{name}_usdate"] = us[k]; row[f"{name}_age"] = age
            if age <= STALE:
                row[name] = ts[k]
        rows.append(row)
    V = pd.DataFrame(rows).set_index("date")
    return F, V, us, v, m


def run_vars():
    F, V, us, v, m = build()
    OUT.mkdir(exist_ok=True); V.to_csv(OUT / "vix_vars.csv", encoding="utf-8-sig")
    lines = []
    def p(s=""):
        print(s); lines.append(str(s))
    p(f"[날짜 맞추기 — 타깃 없음] 한국 지수 날 {len(V)} · {V.index[0]}~{V.index[-1]} · 미국 날(둘 다 있음) {len(us)} · {us[0]}~{us[-1]}")
    for name in ("TS", "TS_lag2"):
        a = V[f"{name}_age"]
        p(f"{name}: 값 있는 날 {int(V[name].notna().sum())} · 묵어서 뺀 날(>{STALE}일) {int((a > STALE).sum())} · 묵은 날 수 분포 " + " ".join(f"{int(k)}일:{int(n)}" for k, n in a.value_counts().sort_index().items()))
    p("손 대조(한국 t → 쓴 미국 날짜 · VIX · VIX3M · 비):")
    for t in ("20150105", "20150223", "20180212", "20200316", "20240805", "20250407", "20260102", "20260911"):
        if t in V.index and V.TS_usdate.get(t) == V.TS_usdate.get(t):
            d = V.TS_usdate[t]; p(f"  {t} ← {d} · {v[d]:.2f} · {m[d]:.2f} · {v[d]/m[d]:.4f} · 묵은 {int(V.TS_age[t])}일 | t−2 기준 ← {V.TS_lag2_usdate[t]}")
    assert (V.TS_usdate.dropna() < V.TS_usdate.dropna().index).all(), "미국 날짜가 한국 날짜보다 앞이어야 한다"
    assert (V.TS_lag2_age.dropna() >= 2).all() and (V.TS_age.dropna() >= 1).all()
    p("단정문 통과: 쓴 미국 날짜 < 한국 날짜 · 묵은 날 수 ≥ 1(주)·≥ 2(감도)")
    p("TS 분포: " + V.TS.describe().loc[["count", "mean", "std", "min", "50%", "max"]].round(4).to_string().replace("\n", " / "))
    yr = pd.Series(V.index.str[:4], index=V.index)
    al = (V[["TS", "TS_lag2"]] >= 1)
    p("경보(TS ≥ 1) 날 수 — 연도별:\n" + al.groupby(yr).sum().astype(int).T.to_string())
    p(f"경보 날 비율(값 있는 날 대비): 주 {100*al.TS[V.TS.notna()].mean():.1f}% · 감도 {100*al.TS_lag2[V.TS_lag2.notna()].mean():.1f}%")
    p("TS 자기상관: " + " · ".join(f"{k}일 {V.TS.autocorr(k):.2f}" for k in (1, 5, 20, 40, 60)))
    (OUT / "vix_vars_sanity.txt").write_text("\n".join(lines), encoding="utf-8")


def run_join():
    t0 = time.time(); rng = np.random.default_rng(ar.SEED)
    with open(OUT / "vix_join_runs.log", "a", encoding="utf-8") as fh:
        fh.write(f"{datetime.datetime.now().isoformat(timespec='seconds')} join\n")
    F = ar.frame()
    V = pd.read_csv(OUT / "vix_vars.csv", dtype={"date": str}).set_index("date")[["TS", "TS_lag2"]]
    A = pd.read_csv(OUT / "ar_vars.csv", dtype={"date": str}).set_index("date")[["dAR"]]
    F = F.join(V).join(A)
    H = ar.H
    cut_main = int(F.i[F.index <= ar.CUT_MAIN].max()); cut_ref = int(F.i.max())
    alarm_all = {c: (F[c].dropna() >= 1.0) for c in ("TS", "TS_lag2")}
    lines = []
    def p(s=""):
        print(s); lines.append(str(s))
    def evalset(col, ycol, cut_i, start=START_MAIN):
        mk = F.cell.isin(["B", "C", "D"]) & F[col].notna() & F[ycol].notna() & F.rvt.notna() & (F.i + H <= cut_i) & (F.a_prev20 == 0)
        if start:
            mk &= (F.index >= start)
        E = F[mk].copy(); E["st"] = E.half + "|" + E.cell + "|" + E.rvt.astype(int).astype(str)
        return E
    E = evalset("TS", "y1", cut_main)
    p(f"[타깃 결합 — 축 ①] 주 평가 집합 {E.index[0]}~{E.index[-1]} · 날 {len(E)} · T1 양성 {int(E.y1.sum())}({100*E.y1.mean():.1f}%) · 칸 {E.cell.value_counts().to_dict()} · 반 {E.half.value_counts().to_dict()}")
    seg, cl, fp = ar.segments(E.y1.values.astype(int), E.i.values)
    p(f"T1 묶음 {cl.max()+1}개 · 축 ② 평가 날과 같은 날 {int(E.dAR.notna().sum())}/{len(E)}")
    res = [ar.evaluate(E, "TS", "y1", VARS[0][1], alarm_all, F, cut_main, rng)]
    res.append(ar.evaluate(evalset("TS_lag2", "y1", cut_main), "TS_lag2", "y1", VARS[1][1], alarm_all, F, cut_main, rng))
    res.append(ar.evaluate(evalset("TS", "y1", cut_main, start=None), "TS", "y1", "참고: TS 있는 전 구간", alarm_all, F, cut_main, rng))
    res.append(ar.evaluate(evalset("TS", "y1", cut_ref), "TS", "y1", "참고: 10/22 까지", alarm_all, F, cut_ref, rng))
    res.append(ar.evaluate(evalset("TS", "y2", cut_main), "TS", "y2", "병기: T2(R20 재진입)", alarm_all, F, cut_main, rng))
    Rt = pd.DataFrame(res)
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 60); pd.set_option("display.float_format", lambda x: f"{x:.3f}")
    c1 = ["변수", "평가날", "양성", "묶음", "층화AUROC", "CI95", "CI보정", "CI방법", "앞반", "뒤반", "묶음빼기_최저", "순열p", "단순AUROC"]
    c2 = ["변수", "적중률", "적중률_순열95", "적중률_순열p", "선행일_중앙", "경보날", "경보에피소드", "연간경보일", "뒤따름%", "전체기저율%", "뒤따름배수", "ρ_r20", "ρ_rv20", "ρ_rv60"]
    p("\n[판정 지표]\n" + Rt[c1].to_string(index=False))
    p("\n[경보 운용 지표 · 반복 표현 점검]\n" + Rt[c2].to_string(index=False))
    m = res[0]
    p("\n[주 사양 구간 셋] " + m["CI_모두"])
    y = E.y1.values.astype(int)
    p("\n[병기 — 같은 평가 날 · 단순 AUROC] TS %.3f · ΔAR %.3f · RV20 %.3f · RV60 %.3f · −R20 %.3f" % (ar.auc(E.TS.values, y), ar.auc(E.dAR.values, y), ar.auc(E.rv20.values, y), ar.auc(E.rv60.values, y), ar.auc(-E.r20.values, y)))
    p("칸별 단순 AUROC(TS): " + " · ".join(f"{c} {ar.auc(E.TS.values[(E.cell==c).values], y[(E.cell==c).values]):.3f}" for c in "BCD"))
    yr = E.index.str[:4]
    ya = [(k, ar.auc(E.TS.values[yr == k], y[yr == k]), int(y[yr == k].sum()), int((yr == k).sum())) for k in sorted(set(yr))]
    p("연도별 단순 AUROC(TS): " + " · ".join(f"{k} {a:.2f}({n1}/{n})" if a == a else f"{k} —({n1}/{n})" for k, a, n1, n in ya))
    wy = [(a, n) for k, a, n1, n in ya if a == a]
    p("연도 층화 AUROC(날 수 가중): %.3f" % (sum(a * n for a, n in wy) / sum(n for a, n in wy)))
    na = int((E.TS >= 1).sum())
    p(f"평가 날 중 경보 날 {na}개" + (f" · 그 T1 비율 {100*E.y1[E.TS>=1].mean():.1f}% vs 비경보 {100*E.y1[E.TS<1].mean():.1f}%" if na else ""))
    p("TS 와 ΔAR 순위상관(같은 평가 날): %.3f" % E[["TS", "dAR"]].corr(method="spearman").iloc[0, 1])
    lean = (m["층화AUROC"] >= 0.65 and m["보정하단"] > 0.50 and m["묶음빼기_최저"] > 0.55 and m["앞반"] > 0.5 and m["뒤반"] > 0.5 and m["적중률"] > m["적중률_순열95"])
    rep_ = max(abs(m["ρ_r20"]), abs(m["ρ_rv20"]), abs(m["ρ_rv60"])) >= 0.5
    flip = (m["앞반"] - 0.5) * (m["뒤반"] - 0.5) < 0
    close = (m["층화AUROC"] <= 0.50) or flip or (m["묶음빼기_최저"] < 0.50) or (rep_ and not lean)
    label = "기움" if lean else ("닫음" if close else "보류")
    why = []
    if not lean:
        why.append("기움 미달: " + ", ".join(k for k, ok in (("점추정≥0.65", m["층화AUROC"] >= 0.65), ("보정 하단>0.50", m["보정하단"] > 0.50), ("묶음 빼기>0.55", m["묶음빼기_최저"] > 0.55),
                                                       ("전·후반>0.5", m["앞반"] > 0.5 and m["뒤반"] > 0.5), ("적중률>순열95", m["적중률"] > m["적중률_순열95"])) if not ok))
    if close:
        why.append("닫음 사유: " + ", ".join(k for k, ok in (("층화≤0.50", m["층화AUROC"] <= 0.50), ("전·후반 부호 반전", flip), ("묶음 빼면 0.50 아래", m["묶음빼기_최저"] < 0.50), ("반복 표현(|ρ|≥0.5)", rep_ and not lean)) if ok))
    p(f"\n[판정 — 주 사양] {label} · " + " / ".join(why))
    p(f"경보 에피소드 {m['경보에피소드']}개" + (" → n 부족" if m["경보에피소드"] < 5 else ""))
    Rt.drop(columns=["CI_모두"]).to_csv(OUT / "vix_join_table.csv", index=False, encoding="utf-8-sig")
    (OUT / "vix_join_summary.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"끝 {time.time()-t0:.0f}s")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "vars":
        run_vars()
    elif mode == "join":
        run_join()
    else:
        print(__doc__)
