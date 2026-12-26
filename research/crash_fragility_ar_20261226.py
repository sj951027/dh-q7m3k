# -*- coding: utf-8 -*-
"""급락 선행 경보 축 ② — 흡수율의 표준화 이동(ΔAR). 사양은 PREDESIGN_crash_fragility_20261226.md §3·§4-1·§4-3 (D106·D108 잠금).

읽기 전용: ohlcv_10y.db 를 mode=ro + PRAGMA query_only=ON 으로 연다. DB·기존 코드·research/lib 무수정.
두 단계로 나눠 돈다(사양은 계산 전에 잠겼다):
  python -X utf8 research/crash_fragility_ar_20261226.py vars            # 변수만(타깃 없음) → out_crash_fragility/ar_vars.csv
  python -X utf8 research/crash_fragility_ar_20261226.py join --placebo  # 난수 가짜 변수로 평가 코드 시험(진짜 변수는 안 읽는다)
  python -X utf8 research/crash_fragility_ar_20261226.py join            # 타깃 결합 — 한 번만
join 을 돌릴 때마다 out_crash_fragility/ar_join_runs.log 에 한 줄이 남는다(몇 번 돌렸는지 숨기지 않기 위해).
"""
import sqlite3, sys, time, datetime
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import rankdata, spearmanr

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import tenyr  # 정리 유니버스 정적 조건·SPLIT·SEED 만 빌린다

OUT = Path(__file__).resolve().parent / "out_crash_fragility"
T = 120; T60 = 60; K = 24; K60 = 12; N_TOP = 300; PEN = 1000.0; KEEP = 0.9
SHORT = 15; LONG = 250; H = 20; DROP = -0.05; GAP = 40; ALARM = 1.0; ALARM_GAP = 20
CUT_MAIN = "20260911"; SPLIT = tenyr.SPLIT; SEED = tenyr.SEED; NB = 2000
VARS = [("dAR", "주: ΔAR(공분산·24·120일·상위300)"), ("dAR_corr", "S1 상관행렬 ΔAR"), ("dCorr", "S2 ΔCorr"),
        ("dAR60", "S3 60일 창(12개)"), ("dAR_av", "S4 거래량 미사용 유니버스")]


def connect():
    con = sqlite3.connect(f"file:{tenyr.DB}?mode=ro", uri=True)
    con.execute("PRAGMA query_only=ON")
    return con


# ───────────────────────── 변수 계산(타깃 없음) ─────────────────────────
def ar_of(X, k):
    """X: (T, n) 로그수익. 열 평균을 뺀 뒤 특이값 제곱 = 공분산 고유값(상수 배). 상위 k 합 ÷ 전체."""
    Xc = X - X.mean(axis=0)
    s = np.linalg.svd(Xc, compute_uv=False)
    e = s * s
    return float(e[:k].sum() / e.sum())


def std_shift(a):
    """표준화 이동: 유효한 값만 이어 붙인 열에서 (최근 15개 평균 − 최근 250개 평균) ÷ 최근 250개 표준편차."""
    v = a.dropna()
    d = (v.rolling(SHORT, min_periods=SHORT).mean() - v.rolling(LONG, min_periods=LONG).mean()) / v.rolling(LONG, min_periods=LONG).std()
    return d.reindex(a.index)


def run_vars():
    t0 = time.time()
    con = connect()
    px = pd.read_sql("SELECT ticker, date, close, volume FROM prices", con)
    meta = pd.read_sql("SELECT ticker, name, market FROM meta", con).set_index("ticker")
    con.close()
    close = px.pivot_table(index="date", columns="ticker", values="close", aggfunc="last").sort_index(); close = close.where(close > 0)
    vol = px.pivot_table(index="date", columns="ticker", values="volume", aggfunc="last").reindex(close.index); del px
    tick = list(close.columns)
    in_u = np.array([tenyr._is_universe(t, m, n) for t, m, n in zip(tick, meta.market.reindex(tick), meta.name.reindex(tick).fillna(""))])
    C = close.loc[:, in_u].values; V = vol.loc[:, in_u].fillna(0).values; dates = list(close.index); nD = len(dates)
    L = np.log(C)
    print(f"정적 유니버스 {C.shape[1]} 종목 · 날 {nD} · {dates[0]}~{dates[-1]} · {time.time()-t0:.0f}s")
    rows = []
    top = av = None; n_top0 = n_av0 = 0
    for i in range(T + 1, nD):
        if top is None or dates[i][:6] != dates[i - 1][:6]:
            w = slice(i - T, i)  # 전일까지 120거래일
            cw = C[w]; vw = V[w]
            ok = ~np.isnan(cw).any(axis=0) & (vw > 0).all(axis=0) & (cw[-1] >= PEN)
            av = np.flatnonzero(ok); n_av0 = len(av)
            med = np.median(cw[:, av] * vw[:, av], axis=0)
            top = av[np.argsort(-med)[:N_TOP]]; n_top0 = len(top)
        row = dict(date=dates[i])
        for name, mem, n0 in (("top", top, n_top0), ("av", av, n_av0)):
            lw = L[i - T:i + 1][:, mem]           # 121개 종가
            good = ~np.isnan(lw).any(axis=0) & (V[i - T + 1:i + 1][:, mem] > 0).all(axis=0)
            n = int(good.sum()); row[f"n_{name}"] = n; row[f"n0_{name}"] = n0
            if n0 < N_TOP or n < KEEP * n0:
                continue
            X = np.diff(lw[:, good], axis=0)        # (120, n)
            sd = X.std(axis=0, ddof=1)
            if (sd == 0).any():
                X = X[:, sd > 0]; sd = sd[sd > 0]
            if name == "top":
                row["AR"] = ar_of(X, K)
                Z = (X - X.mean(axis=0)) / sd
                row["AR_corr"] = ar_of(Z, K)
                nn = Z.shape[1]; S = float((Z.sum(axis=1) ** 2).sum() / (T - 1))
                row["corr_mean"] = (S - nn) / (nn * (nn - 1))
                row["AR60"] = ar_of(X[-T60:], K60)
            else:
                row["AR_av"] = ar_of(X, K)
        rows.append(row)
    R = pd.DataFrame(rows).set_index("date")
    for src, dst in (("AR", "dAR"), ("AR_corr", "dAR_corr"), ("corr_mean", "dCorr"), ("AR60", "dAR60"), ("AR_av", "dAR_av")):
        R[dst] = std_shift(R[src])
    OUT.mkdir(exist_ok=True)
    R.to_csv(OUT / "ar_vars.csv", encoding="utf-8-sig")
    lines = []
    def p(s=""):
        print(s); lines.append(str(s))
    pd.set_option("display.width", 200); pd.set_option("display.float_format", lambda x: f"{x:.3f}")
    p(f"[변수 건전성 — 타깃 없음] 날 {len(R)} · {R.index[0]}~{R.index[-1]} · {time.time()-t0:.0f}s")
    p(f"신호 없는 날(종목 수 90% 미만): 상위300 {int(R.AR.isna().sum())} · 가용 {int(R.AR_av.isna().sum())}")
    p("유효 종목 수: " + R[["n_top", "n_av"]].describe().loc[["min", "50%", "max"]].to_string().replace("\n", " / "))
    p("수준:\n" + R[["AR", "AR_corr", "corr_mean", "AR60", "AR_av"]].describe().loc[["count", "mean", "std", "min", "50%", "max"]].to_string())
    D = R[[v for v, _ in VARS]]
    p("표준화 이동:\n" + D.describe().loc[["count", "mean", "std", "min", "50%", "max"]].to_string())
    p(f"첫 ΔAR 날: {D.dAR.first_valid_index()} · 끝 {D.dAR.last_valid_index()}")
    p("순위상관(표준화 이동끼리):\n" + D.corr(method="spearman").to_string())
    p("순위상관(수준끼리):\n" + R[["AR", "AR_corr", "corr_mean", "AR60", "AR_av"]].corr(method="spearman").to_string())
    ac = {lag: D.dAR.autocorr(lag) for lag in (1, 5, 20, 40, 60, 120)}
    p("ΔAR 자기상관: " + " · ".join(f"{k}일 {v:.2f}" for k, v in ac.items()))
    al = (D >= ALARM)
    yr = pd.Series(R.index.str[:4], index=R.index)
    p("경보(≥ +1σ) 날 수 — 연도별:\n" + al.groupby(yr).sum().astype(int).to_string())
    p("경보 날 비율(값 있는 날 대비, %): " + " · ".join(f"{v} {100*al[v][D[v].notna()].mean():.1f}" for v, _ in VARS))
    (OUT / "ar_vars_sanity.txt").write_text("\n".join(lines), encoding="utf-8")


# ───────────────────────── 타깃·평가 ─────────────────────────
def auc(score, y):
    n1 = int(y.sum()); n0 = len(y) - n1
    if n1 == 0 or n0 == 0:
        return np.nan
    r = rankdata(score)
    return (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


def strat_auc(score, y, st):
    num = den = 0.0; used = 0
    for s in np.unique(st):
        m = st == s
        a = auc(score[m], y[m])
        if a == a:
            num += a * m.sum(); den += m.sum(); used += int(m.sum())
    return (num / den if den else np.nan), used


def frame():
    con = connect()
    ks = pd.read_sql("SELECT date, close FROM index_daily WHERE series='KOSPI' ORDER BY date", con).set_index("date")["close"]
    con.close()
    F = pd.DataFrame({"c": ks}); F["i"] = np.arange(len(F))
    F["r20"] = F.c / F.c.shift(20) - 1
    F["cell"] = np.select([F.r20 <= -0.05, F.r20 <= 0, F.r20 <= 0.05, F.r20 > 0.05], ["A", "B", "C", "D"], default="")
    lr = np.log(F.c).diff()
    F["rv20"] = lr.rolling(20).std(); F["rv60"] = lr.rolling(60).std()
    q1 = F.rv20.expanding(min_periods=250).quantile(1 / 3).shift(1); q2 = F.rv20.expanding(min_periods=250).quantile(2 / 3).shift(1)
    F["rvt"] = np.where(q1.isna() | F.rv20.isna(), np.nan, np.where(F.rv20 <= q1, 0, np.where(F.rv20 <= q2, 1, 2)))
    c = F.c.values; n = len(c)
    fmin = np.full(n, np.nan); t2 = np.full(n, np.nan); isA = (F.cell == "A").values
    for t in range(n - H):
        fmin[t] = c[t + 1:t + H + 1].min() / c[t] - 1
        t2[t] = float(isA[t + 1:t + H + 1].any())
    F["y1"] = np.where(np.isnan(fmin), np.nan, (fmin <= DROP).astype(float)); F["y2"] = t2
    a_recent = pd.Series(isA.astype(float), index=F.index).shift(1).rolling(20, min_periods=20).max()
    F["a_prev20"] = a_recent
    F["half"] = np.where(F.index < SPLIT, "앞", "뒤")
    return F


def clusters(pos_i):
    """양성 날의 달력 위치(오름차순) → 묶음 번호(직전 양성과 40거래일 넘게 떨어지면 새 묶음)."""
    cl = np.zeros(len(pos_i), int)
    for k in range(1, len(pos_i)):
        cl[k] = cl[k - 1] + (1 if pos_i[k] - pos_i[k - 1] > GAP else 0)
    return cl


def segments(y, cal_i):
    """평가 날 순서의 구간 번호: 앞 묶음이 끝난 다음 날 ~ 이 묶음의 마지막 양성 날. 마지막 묶음 뒤는 따로."""
    pos = np.flatnonzero(y == 1)
    if len(pos) == 0:
        return np.zeros(len(y), int), np.array([], int), np.array([], int)
    cl = clusters(cal_i[pos])
    seg = np.zeros(len(y), int); last_end = -1; first_pos = []
    for k in range(cl.max() + 1):
        e = pos[cl == k].max(); seg[last_end + 1:e + 1] = k; last_end = e; first_pos.append(pos[cl == k].min())
    seg[last_end + 1:] = cl.max() + 1
    return seg, cl, np.array(first_pos)


def boot_units(units, rng):
    u = np.unique(units); idx_by = {k: np.flatnonzero(units == k) for k in u}
    pick = rng.choice(u, len(u))
    return np.concatenate([idx_by[k] for k in pick])


def evaluate(E, col, ycol, tag, alarm_all, F, cut_i, rng, full=True):
    """E: 평가 날(시간순). 반환 dict."""
    s = E[col].values; y = E[ycol].values.astype(int); st = E.st.values; cal = E.i.values
    out = dict(변수=tag, 평가날=len(E), 양성=int(y.sum()), 기저율=100 * y.mean())
    a, used = strat_auc(s, y, st); out["층화AUROC"] = a; out["층밖날"] = len(E) - used
    for h in ("앞", "뒤"):
        m = (E.half == h).values
        out[f"{h}반"] = strat_auc(s[m], y[m], st[m])[0]; out[f"{h}반_양성"] = int(y[m].sum())
    out["단순AUROC"] = auc(s, y)
    seg, cl, first_pos = segments(y, cal); out["묶음"] = int(cl.max() + 1) if len(cl) else 0
    if not full:
        return out
    # 구간 셋
    cis = {}
    for name, units in (("구간재표집", seg), ("40일블록", np.arange(len(E)) // 40), ("60일블록", np.arange(len(E)) // 60)):
        bs = []
        for _ in range(NB):
            ix = boot_units(units, rng); bs.append(strat_auc(s[ix], y[ix], st[ix])[0])
        bs = np.array(bs); bs = bs[~np.isnan(bs)]
        cis[name] = (np.percentile(bs, [2.5, 97.5]), np.percentile(bs, [1.25, 98.75]))
    widest = max(cis, key=lambda k: cis[k][1][1] - cis[k][1][0])
    out["CI방법"] = widest
    out["CI95"] = "[%.3f, %.3f]" % tuple(cis[widest][0]); out["CI보정"] = "[%.3f, %.3f]" % tuple(cis[widest][1])
    out["보정하단"] = float(cis[widest][1][0]); out["보정상단"] = float(cis[widest][1][1])
    out["CI_모두"] = " · ".join(f"{k} 95%[{v[0][0]:.3f},{v[0][1]:.3f}] 보정[{v[1][0]:.3f},{v[1][1]:.3f}]" for k, v in cis.items())
    # 묶음 하나씩 빼기
    loo = []
    for k in range(out["묶음"]):
        m = seg != k; loo.append(strat_auc(s[m], y[m], st[m])[0])
    out["묶음빼기_최저"] = float(np.nanmin(loo)) if loo else np.nan; out["묶음빼기_최고"] = float(np.nanmax(loo)) if loo else np.nan
    # 묶음 가중 AUROC(묶음당 양성 가중 합 1) — 병기: 묶음마다 양성 날의 평균 순위 백분위
    # 순환 이동 순열
    perm = []
    halves = [np.flatnonzero((E.half == h).values) for h in ("앞", "뒤")]
    for _ in range(NB):
        sp = s.copy()
        for ix in halves:
            n = len(ix)
            if n < 2:
                continue
            lo, hi = (250, n - 250) if n >= 500 else (1, n - 1)
            sp[ix] = np.roll(s[ix], rng.integers(lo, hi + 1))
        perm.append(strat_auc(sp, y, st)[0])
    perm = np.array(perm); out["순열p"] = float((np.sum(perm >= a) + 1) / (len(perm) + 1)); out["순열95"] = float(np.percentile(perm, 95))
    # 경보 운용 지표
    al = alarm_all[col]  # 달력 위치 기준 Series(bool), 값 있는 날만
    al_i = F.i.reindex(al.index).values; al_v = al.values
    alarm_pos = set(al_i[al_v])
    t0s = cal[first_pos]
    def hit_rate(alarm_set):
        return np.mean([any((d in alarm_set) for d in range(t0 - H, t0 + 1)) for t0 in t0s]) if len(t0s) else np.nan
    out["적중률"] = 100 * hit_rate(alarm_pos)
    leads = []
    for t0 in t0s:
        ds = [d for d in range(t0 - H, t0 + 1) if d in alarm_pos]
        if ds:
            leads.append(t0 - min(ds))
    out["선행일_중앙"] = float(np.median(leads)) if leads else np.nan
    hp = []
    hidx = [np.flatnonzero(F.half.reindex(al.index).values == h) for h in ("앞", "뒤")]
    for _ in range(NB):
        av = al_v.copy()
        for ix in hidx:
            n = len(ix)
            if n >= 500:
                av[ix] = np.roll(al_v[ix], rng.integers(250, n - 250 + 1))
            elif n > 1:
                av[ix] = np.roll(al_v[ix], rng.integers(1, n))
        hp.append(hit_rate(set(al_i[av])))
    out["적중률_순열95"] = 100 * float(np.percentile(hp, 95)); out["적중률_순열p"] = float((np.sum(np.array(hp) >= out["적중률"] / 100) + 1) / (NB + 1))
    # 경보 에피소드
    ai = np.sort(al_i[al_v]); ai = ai[ai + H <= cut_i]
    ep_first = ai[np.r_[True, np.diff(ai) > ALARM_GAP]] if len(ai) else np.array([], int)
    yall = F.set_index("i").y1
    foll = yall.reindex(ep_first).values
    out["경보날"] = int(len(ai)); out["경보에피소드"] = int(len(ep_first)); out["뒤따름%"] = 100 * float(np.nanmean(foll)) if len(ep_first) else np.nan
    base = yall.reindex(al_i[al_i + H <= cut_i]).mean()
    out["전체기저율%"] = 100 * float(base); out["뒤따름배수"] = out["뒤따름%"] / out["전체기저율%"] if len(ep_first) else np.nan
    yrs = (pd.to_datetime(al.index[-1]) - pd.to_datetime(al.index[0])).days / 365.25
    out["연간경보일"] = len(ai) / yrs; out["연간에피소드"] = len(ep_first) / yrs
    for v in ("r20", "rv20", "rv60"):
        out[f"ρ_{v}"] = float(spearmanr(s, E[v].values).correlation)
    return out


def run_join(placebo):
    t0 = time.time(); rng = np.random.default_rng(SEED)
    OUT.mkdir(exist_ok=True)
    with open(OUT / "ar_join_runs.log", "a", encoding="utf-8") as fh:
        fh.write(f"{datetime.datetime.now().isoformat(timespec='seconds')} join placebo={placebo}\n")
    F = frame()
    if placebo:
        g = np.random.default_rng(12345)
        Vv = pd.DataFrame({v: g.standard_normal(len(F)) for v, _ in VARS}, index=F.index)
        Vv.iloc[:400] = np.nan
        # 가짜 변수에도 자기상관을 준다(15일 이동 평균)
        Vv = Vv.rolling(15).mean() * np.sqrt(15)
    else:
        Vv = pd.read_csv(OUT / "ar_vars.csv", dtype={"date": str}).set_index("date")[[v for v, _ in VARS]]
    F = F.join(Vv)
    cut_main = int(F.i[F.index <= CUT_MAIN].max()); cut_ref = int(F.i.max())
    alarm_all = {v: (F[v].dropna() >= ALARM) for v, _ in VARS}
    lines = []
    def p(s=""):
        print(s); lines.append(str(s))
    def evalset(ycol, cut_i, a_filter=True, col="dAR"):
        m = F.cell.isin(["B", "C", "D"]) & F[col].notna() & F[ycol].notna() & F.rvt.notna() & (F.i + H <= cut_i)
        if a_filter:
            m &= (F.a_prev20 == 0)
        E = F[m].copy()
        E["st"] = E.half + "|" + E.cell + "|" + E.rvt.astype(int).astype(str)
        return E
    p(f"[{'가짜 변수 시험' if placebo else '타깃 결합'}] 지수 {F.index[0]}~{F.index[-1]} · 절단 {CUT_MAIN}(주) · 참고 {F.index[-1]}")
    E = evalset("y1", cut_main)
    p(f"주 평가 집합: {E.index[0]}~{E.index[-1]} · 날 {len(E)} · T1 양성 {int(E.y1.sum())}({100*E.y1.mean():.1f}%) · 칸 {E.cell.value_counts().to_dict()} · 반 {E.half.value_counts().to_dict()}")
    seg, cl, fp = segments(E.y1.values.astype(int), E.i.values)
    p(f"T1 묶음(간격>{GAP}일) {cl.max()+1 if len(cl) else 0}개 · 첫 양성 날: {', '.join(E.index[fp])}")
    p("층별 날 수·양성:\n" + E.groupby("st").y1.agg(["size", "sum"]).astype(int).T.to_string())
    res = []
    main = evaluate(E, "dAR", "y1", VARS[0][1], alarm_all, F, cut_main, rng); res.append(main)
    for v, tag in VARS[1:]:
        Ev = evalset("y1", cut_main, col=v); res.append(evaluate(Ev, v, "y1", tag, alarm_all, F, cut_main, rng))
    # 병기: 전체 B·C·D · 참고 절단 · T2
    res.append(evaluate(evalset("y1", cut_main, a_filter=False), "dAR", "y1", "병기: 전체 B·C·D(A 직후 포함)", alarm_all, F, cut_main, rng))
    res.append(evaluate(evalset("y1", cut_ref), "dAR", "y1", "참고: 10/22 까지", alarm_all, F, cut_ref, rng))
    res.append(evaluate(evalset("y2", cut_main), "dAR", "y2", "병기: T2(R20 재진입)", alarm_all, F, cut_main, rng))
    Rt = pd.DataFrame(res)
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 60); pd.set_option("display.float_format", lambda x: f"{x:.3f}")
    cols1 = ["변수", "평가날", "양성", "묶음", "층화AUROC", "CI95", "CI보정", "CI방법", "앞반", "뒤반", "묶음빼기_최저", "순열p", "단순AUROC"]
    cols2 = ["변수", "적중률", "적중률_순열95", "적중률_순열p", "선행일_중앙", "경보날", "경보에피소드", "연간경보일", "뒤따름%", "전체기저율%", "뒤따름배수", "ρ_r20", "ρ_rv20", "ρ_rv60"]
    p("\n[판정 지표]\n" + Rt[cols1].to_string(index=False))
    p("\n[경보 운용 지표 · 반복 표현 점검]\n" + Rt[cols2].to_string(index=False))
    p("\n[주 사양 구간 셋] " + main["CI_모두"])
    # 병기: 기준선 점수의 AUROC(같은 평가 날) — 층화 없이
    y = E.y1.values.astype(int)
    p("\n[병기 — 같은 평가 날 · 단순 AUROC] ΔAR %.3f · RV20 %.3f · RV60 %.3f · −R20 %.3f" % (auc(E.dAR.values, y), auc(E.rv20.values, y), auc(E.rv60.values, y), auc(-E.r20.values, y)))
    p("칸별 단순 AUROC(ΔAR): " + " · ".join(f"{c} {auc(E.dAR.values[(E.cell==c).values], y[(E.cell==c).values]):.3f}(양성 {int(y[(E.cell==c).values].sum())})" for c in "BCD"))
    yr = E.index.str[:4]
    ya = [(k, auc(E.dAR.values[yr == k], y[yr == k]), int(y[yr == k].sum()), int((yr == k).sum())) for k in sorted(set(yr))]
    p("연도별 단순 AUROC(ΔAR): " + " · ".join(f"{k} {a:.2f}({n1}/{n})" if a == a else f"{k} —({n1}/{n})" for k, a, n1, n in ya))
    wy = [(a, n) for k, a, n1, n in ya if a == a]
    p("연도 층화 AUROC(날 수 가중): %.3f" % (sum(a * n for a, n in wy) / sum(n for a, n in wy)))
    prec = E.y1[E.dAR >= ALARM].mean(); p(f"평가 날 중 경보 날의 T1 비율 {100*prec:.1f}% (경보 날 {int((E.dAR>=ALARM).sum())}) vs 비경보 {100*E.y1[E.dAR<ALARM].mean():.1f}%")
    # 판정(주 사양만)
    m = main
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
    p(f"\n[판정 — 주 사양{' (가짜 변수 — 뜻 없음)' if placebo else ''}] {label} · " + " / ".join(why))
    p(f"경보 에피소드 {m['경보에피소드']}개" + (" → n 부족" if m["경보에피소드"] < 5 else ""))
    if not placebo:
        Rt.drop(columns=["CI_모두"]).to_csv(OUT / "ar_join_table.csv", index=False, encoding="utf-8-sig")
        E[["i", "c", "r20", "cell", "rv20", "rvt", "half", "st", "y1", "y2", "dAR"]].assign(seg=seg).to_csv(OUT / "ar_eval_days.csv", encoding="utf-8-sig")
        (OUT / "ar_join_summary.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"끝 {time.time()-t0:.0f}s")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "vars":
        run_vars()
    elif mode == "join":
        run_join("--placebo" in sys.argv)
    else:
        print(__doc__)
