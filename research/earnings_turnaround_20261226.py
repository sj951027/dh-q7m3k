# -*- coding: utf-8 -*-
"""우측 꼬리 축 ① 실적 턴어라운드 → 60·120거래일 도달률 (이슈 #4 · 읽기 전용 · 2026-12-26)

사양 정본: research/DESIGN_right_tail_track_20261220.md §2~§4 · §10 (커밋 ebf592b — 수익 결합 전). DB 는 mode=ro + query_only.
단계: prep(행렬 캐시 — 저장소 밖) → test(반복문 대조 · 판정 함수) → placebo(가짜 사건 — 진짜 사건의 수익 안 봄) → join(진짜 결합 — 한 번만)
사용: python -X utf8 research/earnings_turnaround_20261226.py <단계> --cache <폴더>
"""
import argparse, json, os, sqlite3, sys, time, warnings
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.dont_write_bytecode = True
from lib import tenyr      # noqa: E402
warnings.filterwarnings("ignore", message="All-NaN|Mean of empty", category=RuntimeWarning)

EQ = HERE / "dart_history" / "earnings_q_10y.db"; FAKE = os.environ.get("ET_FAKE")      # 코드 시험용: 같은 접수일 안에서 종목을 뒤섞은 가짜 사건 + 다른 출력 폴더
OUT = Path(FAKE) if FAKE else HERE / "out_earnings_turnaround"
END = "20260911"; BROKEN = ("052670", "084440"); FIRST = "20160501"; NEW = "20231231"; SPLIT = "20210101"
AMT = 5e8; PEN = 1000.0; JUMP = 0.35; REPEAT = 120; MIN_CELL = 20; COST = tenyr.COST; EPS = 1e-9
MET = ("hit30", "hit50", "bust15", "bust30", "mfe", "mae", "raw", "first")


# ---------------------------------------------------------------- 자료
def prep(cache):
    uri = Path(tenyr.DB).resolve().as_uri()
    P = tenyr.load_panel(); last = P.dates.index(END) + 1
    keep = np.array([t not in BROKEN for t in P.tick]); cu = P.cu.iloc[:last, keep]; vu = P.vu.iloc[:last, keep]
    mk = P.meta.market.reindex(cu.columns).values
    chg = cu / cu.ffill().shift(1) - 1; big = (chg.abs() > JUMP).values
    np.savez(cache / "m.npz", D=np.array(P.dates[:last], dtype="U8"), T=np.array(cu.columns, dtype="U6"), CU=cu.values, CF=P.CF[:last][:, keep], VU=vu.fillna(0).values,
             AMT=(cu * vu).rolling(20, min_periods=15).mean().values, MA=cu.rolling(120, min_periods=100).mean().values, MA60=cu.rolling(60, min_periods=50).mean().values,
             cb=np.vstack([np.zeros((1, big.shape[1]), np.int32), np.cumsum(big, axis=0, dtype=np.int32)]), kospi=mk == "KOSPI", ks20=P.ks_r20.values[:last].astype(float))
    print("행렬", cu.shape, uri)


def load(cache):
    z = np.load(cache / "m.npz"); return {k: z[k] for k in z.files}


def rows(M):
    con = sqlite3.connect(f"{EQ.resolve().as_uri()}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
    E = pd.read_sql("SELECT ticker, year, reprt, reprt_ord, rcept_dt, avail_dt, strict_pit, q_op, q_op_prev, fs, prev_fs, dx_amend_dt FROM earnings_q_10y ORDER BY ticker, year, reprt_ord", con); con.close()
    E["j"] = E.ticker.map({t: k for k, t in enumerate(M["T"])}).fillna(-1).astype(int)
    if FAKE:
        r = np.random.default_rng(3); E["j"] = E.groupby("rcept_dt").j.transform(lambda x: r.permutation(x.values)); E["ticker"] = [M["T"][k] if k >= 0 else "-" + t for k, t in zip(E.j, E.ticker)]
    E["kind"] = np.select([(E.q_op_prev < 0) & (E.q_op > 0), (E.q_op_prev > 0) & (E.q_op > 0), (E.q_op_prev < 0) & (E.q_op < 0)], ["전환", "흑자지속", "적자지속"], "그밖")
    # 연속 개선: 바로 앞 분기 행이 있고 사건일까지 공개됐고 그 행도 전년보다 큼
    key = {(t, y, o): (a, q > p) for t, y, o, a, q, p in zip(E.ticker, E.year, E.reprt_ord, E.avail_dt, E.q_op, E.q_op_prev)}
    pv = [key.get((t, y, o - 1) if o > 1 else (t, y - 1, 4)) for t, y, o in zip(E.ticker, E.year, E.reprt_ord)]
    E["cont"] = [bool(p and p[0] <= r and p[1]) for p, r in zip(pv, E.rcept_dt)]
    return E


# ---------------------------------------------------------------- 사건 거르기 · 하루치 계산
def guard(M, t, e):
    with np.errstate(invalid="ignore"):
        return (M["CU"][t] >= PEN) & (M["VU"][t] > 0) & (M["VU"][e] > 0) & ~np.isnan(M["CU"][e])


def clean(M, t, end):
    return M["cb"][end + 1] - M["cb"][max(t - 120, 0)] == 0                         # [t-120, end] 에 ±35% 없음


def funnel(M, X, h, date="rcept_dt", floor=AMT, trend="MA", delay=1, jump=True, dedup=True):
    """설계 §10-2 순서. X = 사건 후보 행 → (남은 행 + pos, 단계별 개수)."""
    X = X[(X.j >= 0) & (X[date] >= FIRST)].copy(); X["pos"] = np.searchsorted(M["D"], X[date].values, side="left"); n = [len(X)]
    X = X[X.pos + delay + h < len(M["D"])]; n.append(len(X)); p, j = X.pos.values, X.j.values
    with np.errstate(invalid="ignore"):
        g = (M["CU"][p, j] >= PEN) & (M["VU"][p, j] > 0) & (M["VU"][p + delay, j] > 0) & ~np.isnan(M["CU"][p + delay, j])
        a = M["AMT"][p, j] >= floor; tr = M["CU"][p, j] > M[trend][p, j] if trend else np.ones(len(X), bool)
    n += [int(g.sum()), int((g & a).sum()), int((g & a & tr).sum())]; X = X[g & a & tr].sort_values(["j", "pos", "year", "reprt_ord"])
    if dedup:
        keep, prev = [], {}
        for ix, q, k in zip(X.index, X.pos, X.j):
            if k in prev and q <= prev[k] + 1 + REPEAT:
                continue
            prev[k] = q; keep.append(ix)
        X = X.loc[keep]
    n.append(len(X))
    ok = [(not jump or clean(M, q, q + delay + h)[k]) and not np.isnan(M["CF"][q + delay + h, k]) for q, k in zip(X.pos, X.j)]
    X = X[ok]; n.append(len(X)); return X, n


def path(M, e, h, k):
    """종목들 k 의 지표(진입 e 종가 · 창 e+1..e+h 종가)."""
    W = M["CF"][e + 1:e + h + 1][:, k] / M["CU"][e, k] - 1; hi, lo = np.nanmax(W, 0), np.nanmin(W, 0)
    up, dn = W >= .30 - EPS, W <= -.15 + EPS; fu = np.where(up.any(0), up.argmax(0), 9999); fd = np.where(dn.any(0), dn.argmax(0), 9999)
    return dict(hit30=hi >= .30 - EPS, hit50=hi >= .50 - EPS, bust15=lo <= -.15 + EPS, bust30=lo <= -.30 + EPS, mfe=hi, mae=lo, raw=W[-1], first=fu < fd)


def tercile(M, t, g):
    q = np.full(len(g), -1); k = np.where(g & ~np.isnan(M["AMT"][t]))[0]
    q[k] = np.floor(pd.Series(M["AMT"][t, k]).rank(pct=True).values * 3 - 1e-9).astype(int); return q


def evaluate(M, X, h, turn, floor=AMT, trend="MA", delay=1, jump=True, everyone=False):
    """사건마다 자기 값 e_* 와 대조 칸 평균 c_*. turn = {위치: 그날 전환 종목들}. everyone = 그날 가드 통과 종목 전체와 견줌(틀 대조)."""
    out = []
    for t, G in X.groupby("pos"):
        e = t + delay; g = guard(M, t, e)
        with np.errstate(invalid="ignore"):
            c = g & ~np.isnan(M["CF"][e + h])
            if jump: c &= clean(M, t, e + h)
            if not everyone:
                c &= M["AMT"][t] >= floor
                if trend: c &= M["CU"][t] > M[trend][t]
        c[list(turn.get(t, ()))] = False; tq = tercile(M, t, g)
        ks = np.unique(np.concatenate([np.where(c)[0], G.j.values])); at = {k: i for i, k in enumerate(ks)}; V = path(M, e, h, ks)
        gain, loss = np.maximum(V["raw"] - COST, 0), np.maximum(-(V["raw"] - COST), 0)
        for ix, k in zip(G.index, G.j):
            base = c.copy(); base[k] = False
            if not everyone: base &= M["kospi"] == M["kospi"][k]
            cell = base & (tq == tq[k]) if not everyone else base; wide = cell.sum() < MIN_CELL
            if wide: cell = base
            s = [at[x] for x in np.where(cell)[0]]; i = at[k]
            if not s: continue
            out.append(dict(ix=ix, pos=t, j=k, date=M["D"][t], ticker=M["T"][k], n_cell=len(s), wide=wide, e_gain=gain[i], e_loss=loss[i], c_gain=gain[s].mean(), c_loss=loss[s].mean(), c_med=np.median(V["raw"][s]),
                            **{f"e_{m}": float(V[m][i]) for m in MET}, **{f"c_{m}": float(V[m][s].mean()) for m in MET}))
    T = pd.DataFrame(out)
    if len(T):
        mth = T.date.str[4:6].astype(int); T["Q"] = T.date.str[:4] + "Q" + ((mth + 2) // 3).astype(str); T["HY"] = T.date.str[:4] + "H" + ((mth + 5) // 6).astype(str); T["year"] = T.date.str[:4]
        T["kospi"] = M["kospi"][T.j]; T["ks20"] = M["ks20"][T.pos]
    return T


# ---------------------------------------------------------------- 요약 · 구간
def mean_ci(v, b):
    tenyr.reset_rng(); return tenyr.block_ci(v, b)


def ratio_ci(f, T, block):
    """블록 재표집 안에서 비를 낸다 — tenyr.block_ci 와 같은 추첨 순서(seed 7)."""
    rng = np.random.default_rng(tenyr.SEED); c = ["e_gain", "e_loss", "c_gain", "c_loss", "e_hit30", "c_hit30"]; S = T[c].astype(float).groupby(T[block]).sum(); u = S.index.values; V = S.values
    B = np.array([V[np.searchsorted(u, rng.choice(u, len(u)))].sum(0) for _ in range(tenyr.K)])
    with np.errstate(all="ignore"):
        v = f(pd.DataFrame(B, columns=c))
    return float(np.nanpercentile(v, 2.5)), float(np.nanpercentile(v, 97.5))


def summ(T, block="Q", ci=True):
    d = {m: (T[f"e_{m}"] - T[f"c_{m}"]) * 100 for m in MET}; pf = lambda s: (s.e_gain / s.e_loss) / (s.c_gain / s.c_loss); a = T.sum(numeric_only=True)
    r = dict(n=len(T), blocks=T[block].nunique(), **{f"e_{m}": T[f"e_{m}"].mean() * 100 for m in MET}, **{f"c_{m}": T[f"c_{m}"].mean() * 100 for m in MET}, **{f"d_{m}": d[m].mean() for m in MET},
             x30=a.e_hit30 / a.c_hit30, x50=a.e_hit50 / a.c_hit50 if a.c_hit50 else np.nan, e_pf=a.e_gain / a.e_loss, c_pf=a.c_gain / a.c_loss, pf=pf(a), d_med=(T.e_raw.median() - T.c_med.median()) * 100)
    r["e_net"], r["c_net"] = r["e_raw"] - COST * 100, r["c_raw"] - COST * 100
    if ci:
        for m in ("hit30", "hit50", "bust15", "raw"): r[f"ci_{m}"] = mean_ci(d[m].values, T[block].values)
        r["ci_pf"] = ratio_ci(pf, T, block); r["ci_x30"] = ratio_ci(lambda s: s.e_hit30 / s.c_hit30, T, block)
    return r


def judge(s60, new, yearly, s120, s10):
    """설계 §3 아홉 기준 → (통과 목록, 라벨). 경계값은 통과가 아니다."""
    share = np.mean([v > 0 for v in yearly.values()]) if yearly else 0
    c = [s60["ci_hit30"][0] > 0, new["ci_hit30"][0] > 0, s60["x30"] >= 1.5, s60["ci_pf"][0] > 1, s60["ci_bust15"][0] <= 0, s60["ci_raw"][0] > 0, share >= .70,
         s120["d_hit50"] > 0 and s120["pf"] > 1, s10["d_hit30"] > 0 and s10["pf"] > 1]
    c = [bool(x) for x in c]
    lab = "후보" if all(c) else "닫음" if not c[0] else "닫음(3년 한정)" if not c[1] else "못 가름"
    return c, lab


def yearly(T):
    g = T.assign(d=(T.e_hit30 - T.c_hit30) * 100).groupby("year").d.agg(["size", "mean"]); return {y: float(v["mean"]) for y, v in g.iterrows() if v["size"] >= 20}, {y: (int(v["size"]), round(float(v["mean"]), 2)) for y, v in g.iterrows()}


def turn_days(M, E, date):
    X = E[(E.kind == "전환") & (E.j >= 0)]; d = {}
    for p, j in zip(np.searchsorted(M["D"], X[date].values, side="left"), X.j): d.setdefault(int(p), set()).add(int(j))
    return d


# ---------------------------------------------------------------- 단계
def test(M, E):
    """진짜 사건 없이: 아무 (날, 종목) 400곳에서 경로 지표를 반복문과 대조 · 거르기 개수 · 판정 함수."""
    rng = np.random.default_rng(1); bad = 0; n = 0; D = len(M["D"]); T = turn_days(M, E, "rcept_dt")
    while n < 400:
        h = int(rng.choice([60, 120])); t = int(rng.integers(300, D - h - 2)); k = np.where(guard(M, t, t + 1) & ~np.isnan(M["CF"][t + 1 + h]))[0]; k = int(rng.choice(k))
        if k in T.get(t, ()): continue
        p0 = M["CU"][t + 1, k]; hi, lo, first, seen = -9, 9, 0, 0
        for d in range(t + 2, t + 2 + h):
            x = M["CF"][d, k]
            if x != x: continue
            r = x / p0 - 1; hi, lo = max(hi, r), min(lo, r)
            if not seen and r >= .30 - EPS: first, seen = 1, 1
            elif not seen and r <= -.15 + EPS: seen = 1
        v = path(M, t + 1, h, np.array([k])); w = (hi >= .30 - EPS, hi >= .50 - EPS, lo <= -.15 + EPS, lo <= -.30 + EPS, hi, lo, M["CF"][t + 1 + h, k] / p0 - 1, first)
        bad += any(abs(float(v[m][0]) - float(x)) > 1e-12 for m, x in zip(MET, w)); n += 1
    print("경로 지표 반복문 대조 400곳 · 불일치", bad)
    B = E[(E.kind == "전환") & (E.reprt != "Y")]
    print("거르기 개수 strict 60/120:", funnel(M, B[B.strict_pit == 1], 60)[1], funnel(M, B[B.strict_pit == 1], 120)[1], "· 전부 60:", funnel(M, B, 60)[1])
    ok = dict(ci_hit30=(1, 2), x30=1.6, ci_pf=(1.1, 2), ci_bust15=(-1, 1), ci_raw=(.1, 1), d_hit50=1, pf=1.2, d_hit30=1); y = {str(i): 1 for i in range(10)}
    j = lambda **k: judge({**ok, **k}, ok, y, ok, ok)[1]
    assert (j(), j(ci_hit30=(0, 1)), j(x30=1.49), j(ci_bust15=(.1, 1)), judge(ok, {**ok, "ci_hit30": (-.1, 1)}, y, ok, ok)[1], judge(ok, ok, {**y, "a": -1, "b": -1, "c": -1, "d": -1, "e": -1}, ok, ok)[1]) == ("후보", "닫음", "못 가름", "못 가름", "닫음(3년 한정)", "못 가름")
    print("판정 함수 통과")


def placebo(M, E, reps=200):
    """진짜 사건의 (날, 시장, 3분위)만 빌려 그 칸의 비사건 종목을 무작위로 뽑는다 → 참값 0 을 95% 구간이 놓치는 비율. 진짜 사건의 값은 계산하지 않는다."""
    B = E[(E.kind == "전환") & (E.reprt != "Y") & (E.strict_pit == 1)]; X, _ = funnel(M, B, 60); turn = turn_days(M, E, "rcept_dt"); rng = np.random.default_rng(11); cells = []
    for t, G in X.groupby("pos"):
        g = guard(M, t, t + 1)
        with np.errstate(invalid="ignore"): c = g & (M["AMT"][t] >= AMT) & (M["CU"][t] > M["MA"][t]) & ~np.isnan(M["CF"][t + 61]) & clean(M, t, t + 61)
        c[list(turn.get(t, ()))] = False; q = tercile(M, t, g); V = path(M, t + 1, 60, np.where(c)[0]); full = np.where(c)[0]
        for k in G.j:
            m = (M["kospi"][full] == M["kospi"][k]); s = m & (q[full] == q[k]); s = s if s.sum() >= MIN_CELL else m
            cells.append((M["D"][t], V["hit30"][s].astype(float), V["raw"][s], V["bust15"][s].astype(float)))
    for name, f in (("분기", lambda d: d[:4] + str((int(d[4:6]) + 2) // 3)), ("반기", lambda d: d[:4] + str((int(d[4:6]) + 5) // 6))):
        b = np.unique([f(c[0]) for c in cells], return_inverse=True)[1]; K = b.max() + 1; nb = np.bincount(b); W = rng.multinomial(K, np.full(K, 1 / K), 1000)
        for i, m in ((1, "hit30"), (2, "평균"), (3, "bust15")):
            miss = 0; half = []
            for _ in range(reps):
                d = np.array([c[i][rng.integers(len(c[i]))] - c[i].mean() for c in cells]); lo, hi = np.percentile(W @ np.bincount(b, d) / (W @ nb), [2.5, 97.5]); miss += not lo <= 0 <= hi; half.append((hi - lo) * 50)
            print(f"가짜 사건 {reps}벌 · {name} 블록 {K}개 · {m}: 0 을 놓친 비율 {miss / reps:.1%} · 반폭 ±{np.mean(half):.2f}%p")
    print("대조 칸 기준율(60일):", {m: f"{np.mean([c[i].mean() for c in cells]):.1%}" for i, m in ((1, "+30%"), (3, "−15%"))}, "사건 자리", len(cells))


def join(M, E):
    OUT.mkdir(exist_ok=True); logf = OUT / "join_runs.log"
    if logf.exists(): sys.exit("이미 한 번 결합했다 — 다시 돌리지 않는다(join_runs.log)")
    logf.write_text(time.strftime("%Y-%m-%d %H:%M:%S") + " 결합 1회\n", encoding="utf-8")
    turn = turn_days(M, E, "rcept_dt"); turnA = turn_days(M, E, "avail_dt"); B = E[(E.kind == "전환") & (E.reprt != "Y")]; S = B[B.strict_pit == 1]; R = {}

    def run(X, h=60, tn=turn, date="rcept_dt", **k):
        F, n = funnel(M, X, h, date=date, **k); k.pop("dedup", None); return evaluate(M, F, h, tn, **k), n

    J = {}
    for nm, X, date, tn in (("주(strict)", S, "rcept_dt", turn), ("㉠ 전부·원본일", B, "rcept_dt", turn), ("㉡ 전부·공개된 날", B, "avail_dt", turnA)):
        a, n = run(X, 60, tn, date); b, n2 = run(X, 120, tn, date); c, n3 = run(X, 60, tn, date, floor=1e9); yv, yall = yearly(a)
        s60, s120, s10, new = summ(a), summ(b), summ(c), summ(a[a.date <= NEW]); crit, lab = judge(s60, new, yv, s120, s10)
        J[nm] = dict(label=lab, crit=crit, funnel60=n, funnel120=n2, years=yall, year_share=float(np.mean([v > 0 for v in yv.values()]))); R[nm + " 60"], R[nm + " 120"], R[nm + " 10억"], R[nm + " 새 기간"] = s60, s120, s10, new
        if nm.startswith("주"):
            A, A120 = a, b; R["주 60 반기블록"], R["주 120 반기블록"] = summ(a, "HY"), summ(b, "HY")
    labs = {v["label"] for v in J.values()}; final = labs.pop() if len(labs) == 1 else "못 가름"
    X = E.loc[A.ix].reset_index(drop=True); A = pd.concat([A.reset_index(drop=True), X[["year", "reprt", "fs", "prev_fs", "dx_amend_dt", "cont"]].rename(columns={"year": "fy"})], axis=1)
    A["run"] = [(lambda g, r: float((r[g & ~np.isnan(r)] <= r[k]).mean()))(guard(M, t, t + 1), M["CU"][t - 1] / M["CU"][t - 21] - 1) for t, k in zip(A.pos, A.j)]
    sub = {"다시 본 기간(2024~)": A.date > NEW, "앞반(~2020)": A.date < SPLIT, "뒷반(2021~)": A.date >= SPLIT, "코스피": A.kospi, "코스닥": ~A.kospi, "급락 뒤": A.ks20 <= -5, "그 밖(급락 아님)": ~(A.ks20 <= -5), "연속 개선": A.cont,
           "이미 오른 상위 20%만": A.run > .8, "이미 오른 상위 20% 뺌": A.run <= .8, "정정 이력 뺌": A.dx_amend_dt.isna(), "연결/별도 다른 것 뺌": ~(A.prev_fs.notna() & (A.prev_fs != A.fs)), "연결/별도 다른 것만": A.prev_fs.notna() & (A.prev_fs != A.fs),
           "가장 번 10건 뺌": ~A.index.isin(A.e_raw.nlargest(10).index), "2023-04 뒤": A.date >= "20230401"}
    for k, m in sub.items(): R[k] = summ(A[m])
    for k, (X, kw) in {"4분기만(strict)": (E[(E.kind == "전환") & (E.reprt == "Y") & (E.strict_pit == 1)], {}), "±35% 안 뺌": (S, dict(jump=False)), "추세 확인 뺌": (S, dict(trend=None)), "60일 평균 위": (S, dict(trend="MA60")), "거래대금 30억": (S, dict(floor=3e9)), "t+2 진입": (S, dict(delay=2))}.items():
        R[k] = summ(run(X, 60, **kw)[0])
    cmp = {}
    for k in ("흑자지속", "적자지속"):
        Z = run(E[(E.kind == k) & (E.reprt != "Y") & (E.strict_pit == 1)])[0]; R[k] = summ(Z)
        for m in ("hit30", "bust15", "raw"):
            u, w = [pd.DataFrame(dict(exc=(q[f"e_{m}"] - q[f"c_{m}"]) * 100, month=q.Q)) for q in (A, Z)]; tenyr.reset_rng(); cmp[f"전환 − {k} · {m}"] = (float(u.exc.mean() - w.exc.mean()), *tenyr.diff_ci(u, w))
    f = E[(E.kind == "전환") & (E.rcept_dt >= "20240101") & (E.rcept_dt <= "20260831")]; F, _ = funnel(M, f, 20, floor=0, trend=None, dedup=False); R["틀 대조 2024~ 20일"] = summ(evaluate(M, F, 20, turn, everyone=True))
    J["최종"] = final; cost = {c: (float((A.e_raw - c).mean() * 100), float((A.c_raw - c).mean() * 100)) for c in (.0035, .005, .01)}
    extra = dict(비용별_순수익=cost, 풀린_칸=int(A.wide.sum()), 칸_중앙=float(A.n_cell.median()), 끝날_거래0=int(sum(M["VU"][t + 61, k] == 0 for t, k in zip(A.pos, A.j))), 비교=cmp)
    json.dump(dict(judge=J, extra=extra, res=R), open(OUT / "results.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x))
    A.drop(columns=["ix"]).to_csv(OUT / "events_h60.csv", index=False, encoding="utf-8-sig", lineterminator="\n", float_format="%.6g"); A120.drop(columns=["ix"]).to_csv(OUT / "events_h120.csv", index=False, encoding="utf-8-sig", lineterminator="\n", float_format="%.6g")
    show(json.load(open(OUT / "results.json", encoding="utf-8")))


def show(Z):
    for k, v in Z["judge"].items(): print(k, v)
    i = lambda x: f"[{x[0]:+.2f}, {x[1]:+.2f}]"
    for k, r in Z["res"].items():
        print(f"{k}: n {r['n']} · 블록 {r['blocks']} | +30% {r['e_hit30']:.1f} 대 {r['c_hit30']:.1f} 차 {r['d_hit30']:+.2f} {i(r['ci_hit30'])} 배수 {r['x30']:.2f} {i(r['ci_x30'])} | +50% {r['e_hit50']:.1f} 대 {r['c_hit50']:.1f} {r['d_hit50']:+.2f} {i(r['ci_hit50'])}"
              f" | −15% {r['e_bust15']:.1f} 대 {r['c_bust15']:.1f} {r['d_bust15']:+.2f} {i(r['ci_bust15'])} | 평균 {r['e_net']:+.2f} 대 {r['c_net']:+.2f} 차 {r['d_raw']:+.2f} {i(r['ci_raw'])} 중앙차 {r['d_med']:+.2f} | PF {r['e_pf']:.2f} 대 {r['c_pf']:.2f} 비 {r['pf']:.2f} {i(r['ci_pf'])} | MFE {r['d_mfe']:+.2f} MAE {r['d_mae']:+.2f} 먼저 {r['e_first']:.1f} 대 {r['c_first']:.1f} | −30% {r['d_bust30']:+.2f}")
    print(json.dumps(Z["extra"], ensure_ascii=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("stage", choices=("prep", "test", "placebo", "join", "show")); ap.add_argument("--cache", type=Path, required=True); a = ap.parse_args(); t0 = time.time()
    if a.stage == "prep": prep(a.cache)
    elif a.stage == "show": show(json.load(open(OUT / "results.json", encoding="utf-8")))
    else:
        M_ = load(a.cache); E_ = rows(M_); globals()[a.stage](M_, E_)
    print(f"{time.time() - t0:.0f}s")
