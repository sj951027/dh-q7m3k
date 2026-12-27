# -*- coding: utf-8 -*-
"""독립 재계산 B — 기존 축과의 겹침·결합, 대표 조합의 기간 분해 (정의 나 · 40일 · 5억+). 읽기 전용.
쓰임: python -X utf8 -B b_ortho_periods.py load <tmp>   # 시세 → npz
      python -X utf8 -B b_ortho_periods.py run  <tmp>   # 계산 → b_values.json"""
import json, os, sqlite3, sys, time
import numpy as np, pandas as pd
from scipy import stats

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(RES, "lib"))
PX = os.path.abspath(os.path.join(RES, "..", "..", "dh-q7m3k-data", "ohlcv_10y.db"))
EQ = os.path.join(RES, "dart_history", "earnings_q_10y.db")
END = "20260911"; H = 40


def ro(p):
    c = sqlite3.connect("file:" + p.replace("\\", "/") + "?mode=ro", uri=True)
    c.execute("PRAGMA query_only=ON")
    return c


def load(tmp):
    import tenyr
    c = ro(PX)
    meta = pd.read_sql("SELECT ticker,name,market FROM meta", c)
    ok = [(t, m) for t, n, m in zip(meta.ticker, meta.name.fillna(""), meta.market)
          if tenyr._is_universe(t, m, n) and t not in ("052670", "084440")]
    ok.sort()
    D = [r[0] for r in c.execute("SELECT DISTINCT date FROM prices WHERE date<=? ORDER BY date", (END,))]
    di = {d: k for k, d in enumerate(D)}
    A = np.full((5, len(D), len(ok)), np.nan)
    for j, (t, _) in enumerate(ok):
        r = c.execute("SELECT date,open,high,low,close,volume FROM prices WHERE ticker=? AND date<=?", (t, END)).fetchall()
        if r:
            A[:, [di[x[0]] for x in r], j] = np.array([x[1:] for x in r], float).T
    np.savez(os.path.join(tmp, "px.npz"), A=A, D=np.array(D), T=np.array([t for t, _ in ok]), M=np.array([m for _, m in ok]))
    print("종목", len(ok), "거래일", len(D), D[0], D[-1])


# ---------- 통계 구간 셋 ----------
def ci3(v, dates, grid, seed=7):
    v = np.asarray(v, float); dates = np.asarray(dates); grid = np.asarray(grid)
    n = len(v); m = v.mean(); e = v - m
    q = np.array([d[:4] + str((int(d[4:6]) - 1) // 3) for d in dates])
    u, inv = np.unique(q, return_inverse=True)
    s = np.bincount(inv, v); k = np.bincount(inv)
    pick = np.random.default_rng(seed).integers(0, len(u), (2000, len(u)))
    b = s[pick].sum(1) / k[pick].sum(1)
    ql, qh = np.percentile(b, [2.5, 97.5])
    y = np.array([d[:4] for d in dates]); uy, iy = np.unique(y, return_inverse=True); G = len(uy)
    se = np.sqrt(G / (G - 1) * (np.bincount(iy, e) ** 2).sum()) / n
    t = stats.t.ppf(.975, G - 1)
    z = np.zeros(grid.max() - grid.min() + 1); z[grid - grid.min()] = e
    g = (z ** 2).sum() + 2 * sum((1 - l / 21) * (z[l:] * z[:-l]).sum() for l in range(1, 21) if l < len(z))
    sn = np.sqrt(max(g, 0)) / n
    return dict(mean=m, n=n, Q_lo=ql, Q_hi=qh, Y_lo=m - t * se, Y_hi=m + t * se, NW_lo=m - 1.96 * sn, NW_hi=m + 1.96 * sn)


def prank(x):
    """백분위(평균 순위/개수), 빈 칸은 빈 칸."""
    return pd.Series(x).rank(pct=True).values


def main(tmp):
    t0 = time.time()
    z = np.load(os.path.join(tmp, "px.npz")); A = z["A"]; D = z["D"]; T = z["T"]; KS = z["M"] == "KOSPI"
    N, K = len(D), len(T)
    Cr = np.where(A[3] > 0, A[3], np.nan); V = np.nan_to_num(A[4])
    C = pd.DataFrame(Cr)
    # 정지일처럼 시·고·저가 0/빈 칸이면 그날 종가로 본다
    O, Hi, Lo = (pd.DataFrame(np.where(A[k] > 0, A[k], Cr)) for k in (0, 1, 2)); Vd = pd.DataFrame(V)
    R20 = (C / C.shift(20) - 1).values
    r1 = C / C.shift(1) - 1
    vol60 = r1.rolling(60, min_periods=40).std().values; vol21 = r1.rolling(21, min_periods=8).std().values
    amt = (C * Vd).rolling(20, min_periods=15).mean().values
    # 과매도 점수
    dc = C.diff(); up = dc.clip(lower=0).rolling(14).mean(); dn = (-dc).clip(lower=0).rolling(14).mean()
    rsi = (100 * up / (up + dn)).round(1)
    ma20 = C.rolling(20).mean(); sd = C.rolling(20).std(); sd = sd.where(sd > 1e-9)
    bb = ((C - (ma20 - 2 * sd)) / (4 * sd) * 100).round(1)
    dd = ((C / Hi.rolling(252, min_periods=50).max() - 1) * 100).round(1)
    r1m = ((C / C.shift(21) - 1) * 100).round(1)
    va = (Vd / Vd.rolling(20).mean().replace(0, np.nan)).round(2)
    l14 = Lo.rolling(14).min(); h14 = Hi.rolling(14).max(); rg = (h14 - l14); rg = rg.where(rg > 0)
    k14 = (100 * (C - l14) / rg).round(1)
    os_ = (((50 - rsi) * 1.5).clip(0, 30).fillna(0) + ((50 - bb) * .4).clip(0, 20).fillna(0) + (dd.abs() * .4).clip(upper=20).fillna(0)
           + (r1m.abs() * .5).clip(upper=15).where(r1m < 0, 0).fillna(0) + ((va - 1) * 5).clip(upper=10).where(va > 1, 0).fillna(0)
           + ((30 - k14) * .25).clip(0, 5).fillna(0)).round(1).values
    ma5 = C.rolling(5).mean(); bull = (C > O)
    knife = ((C <= Lo.rolling(5).min() * 1.01) & (ma5 < ma20 * (1 - 1e-9)) & (bull.astype(float).rolling(5).sum() == 0)).values
    rev = (4. * (C >= ma5 * (1 - 1e-9)) + 4. * (C >= Lo.shift(5).rolling(5).min() * 1.03)
           + 4. * (bull & (Vd > Vd.shift(1).rolling(5).mean() * 1.2)) + 3. * ((C / C.shift(5) - 1) * 100 > (C / C.shift(21) - 1) * 100 / 4)).values
    # 수익용: 직전 유효 종가 대비 하루 변동, +35% 넘으면 0
    prev = C.ffill().shift(1).values; day = Cr / prev - 1
    adj = np.cumprod(1 + np.where(np.isnan(day) | (day > .35), 0, day), axis=0)
    has = ~np.isnan(Cr); last = np.where(has.any(0), N - 1 - has[::-1].argmax(0), -1)
    nxt = np.full((N + 1, K), N)                       # nxt[x] = x 이후(포함) 처음 거래된 날
    for x in range(N - 1, -1, -1):
        nxt[x] = np.where((V[x] > 0) & has[x], x, nxt[x + 1])
    h_, l_ = A[1], A[2]
    J = np.arange(K)

    def fwd(i):
        b = i + 1; x = b + H
        out = np.where(last < x, adj[np.maximum(last, 0), J], np.where(nxt[x] < N, adj[np.minimum(nxt[x], N - 1), J], np.nan)) / adj[b] - 1
        out = np.where(np.isnan(out), -.9, out)
        nobuy = (V[b] == 0) | ~has[b] | ((h_[b] == l_[b]) & (day[b] >= .29))
        return np.where(nobuy, 0, out) * 100

    # ---------- 실적 ----------
    e = pd.read_sql("SELECT ticker,year,reprt_ord o,rcept_dt d,q_op,q_op_prev p,equity eqt FROM earnings_q_10y WHERE rcept_dt<='%s'" % END, ro(EQ))
    ti = {t: j for j, t in enumerate(T)}; e = e[e.ticker.isin(ti)].copy()
    e["j"] = e.ticker.map(ti); e["s"] = np.searchsorted(D, e.d.values.astype(str)) + 1; e["qn"] = e.year * 4 + e.o
    e = e[e.s < N]
    sue = np.full((N, K), np.nan)
    g = e[(e.eqt > 0)].copy(); g["sue"] = (g.q_op - g.p) / g.eqt; g = g[g.sue.abs() <= 2].sort_values(["s", "qn"])
    for s, j, v in zip(g.s, g.j, g.sue):
        sue[s:s + 60, j] = v                            # 새 보고서가 덮는다
    F = {k: np.full((N, K), np.nan) for k in ("ttm", "ttmp", "eq", "qy")}
    for j, q in e.sort_values("qn").groupby("j"):
        m = {r.qn: r for r in q.itertuples()}
        for qn, r in m.items():                         # 분기 순으로 덮어쓰기 = 아는 것 중 가장 늦은 분기
            a, b = r.s, r.s + 250
            for k in F: F[k][a:b, j] = np.nan
            F["eq"][a:b, j] = r.eqt if r.eqt > 0 else np.nan
            if r.p != 0: F["qy"][a:b, j] = (r.q_op - r.p) / abs(r.p) * 100
            four = [m.get(qn - k) for k in range(4)]
            if all(x is not None for x in four):
                a4 = max(x.s for x in four)
                F["ttm"][a4:b, j] = sum(x.q_op for x in four); F["ttmp"][a4:b, j] = sum(x.p for x in four)
    roe = F["ttm"] / F["eq"]; turn = amt / F["eq"]; qy = F["qy"]
    ayp = (F["ttm"] - F["ttmp"]) / np.where(F["ttmp"] == 0, np.nan, np.abs(F["ttmp"])) * 100
    qual = np.where(qy > 10, 5, np.where((qy > 0) & (qy <= 10), 2, 0)) + 3 * (F["ttm"] > F["ttmp"])
    tr = np.select([(ayp < -5) & (qy > 10), (ayp > 5) & (qy > 0), (ayp > 20) & (qy < -10), (ayp < 0) & (qy < 0)], [12, 6, -15, -10], 0)
    tr = np.clip(tr + 5 * (qy > 20), -15, 20)
    v30s = qual + tr + rev + np.minimum(20, os_ * .25)
    print("준비 %.0fs" % (time.time() - t0))

    def bymk(u, f):
        out = np.full(K, np.nan)
        for mk in (KS, ~KS):
            w = np.flatnonzero(u & mk)
            if len(w): out[w] = f(w)
        return out

    def top(u, score, n=10):
        r = []
        for mk in (KS, ~KS):
            w = np.flatnonzero(u & mk)
            r.append(w[np.argsort(-np.round(score[w], 10), kind="stable")[:n]])   # 동점은 종목코드 순
        return np.concatenate(r)

    fz = lambda x: np.where(np.isnan(x), .5, x)
    rows = []; skipped = 0
    for i in range(260, N, 5):
        if D[i] < "20160501": continue
        if i + 1 + H > N - 1: skipped += 1; continue
        R = fwd(i); el = (V[i] > 0) & (Cr[i] >= 1000) & ~np.isnan(R20[i]) & ~np.isnan(vol60[i])
        E5 = el & (amt[i] >= 5e8); S = sue[i]; fresh = ~np.isnan(S)
        st = np.zeros(K, bool); w = np.flatnonzero(el); st[w] = prank(vol60[i][w]) <= .30
        base = st & E5; row = dict(i=i, g=i // 5, d=str(D[i]), n5=E5.sum(), all5=R[E5].mean(), nst=base.sum(), stable=R[base].mean())
        w = np.flatnonzero(base & fresh); P = None
        if len(w) >= 20:
            P = w[np.argsort(-S[w], kind="stable")[:20]]; row["p29"] = R[P].mean()
        # 원래 대리
        U1 = E5 & (os_[i] >= 40) & (os_[i] <= 70); U2 = E5 & (os_[i] >= 40) & ~knife[i]
        s1 = sum(fz(bymk(U1, lambda w, x=x, sg=sg: prank(sg * x[i][w]))) for x, sg in ((vol21, -1), (roe, 1), (turn, -1)))
        s2 = bymk(U2, lambda w: prank(np.round(v30s[i][w], 6)))
        U3 = E5 & (R20[i] <= np.nanquantile(R20[i][el], .20))
        for nm, U, s, rk in (("lve", U1, s1, s1 / 3), ("v30", U2, s2, s2)):
            L = top(U, s); row["n_" + nm] = len(L); row["nu_" + nm] = U.sum()
            if not len(L): continue
            row[nm] = R[L].mean()
            Lr = top(U, rk + fz(bymk(U, lambda w: prank(S[w])))); row[nm + "_rank"] = R[Lr].mean()
            f = U & fresh; row["nf_" + nm] = f.sum(); La = Lb = L
            row[nm + "_rank20"] = row[nm + "_rank"] if f.sum() >= 20 else row[nm]
            if f.sum() >= 20:
                hi, lo = np.quantile(S[f], .7), np.quantile(S[f], .3)
                La = top(f & (S >= hi), s); Lb = top(U & ~(f & (S <= lo)), s)
            row[nm + "_ma"] = R[La].mean(); row[nm + "_mb"] = R[Lb].mean()
            if P is not None: row["ov_" + nm] = np.isin(P, L).mean(); row["ch_" + nm] = len(L) / E5.sum()
        L = np.flatnonzero(U3); row["n_os"] = len(L)
        if len(L):
            row["os"] = R[L].mean(); f = U3 & fresh; row["os_ma"] = row["os_mb"] = row["os"]
            if f.sum() >= 20:
                hi, lo = np.quantile(S[f], .7), np.quantile(S[f], .3)
                row["os_ma"] = R[f & (S >= hi)].mean(); row["os_mb"] = R[U3 & ~(f & (S <= lo))].mean()
            if P is not None: row["ov_os"] = np.isin(P, L).mean(); row["ch_os"] = len(L) / E5.sum()
        rows.append(row)
    T_ = pd.DataFrame(rows); T_.to_csv(os.path.join(tmp, "b_days.csv"), index=False)
    print("신호일", len(T_), T_.d.min(), T_.d.max(), "만기 넘겨 뺀 날", skipped, "P29 있는 날", T_.p29.notna().sum(), "%.0fs" % (time.time() - t0))
    print(T_[["n5", "nst", "nu_lve", "nu_v30", "n_lve", "n_v30", "nf_lve", "nf_v30", "n_os"]].describe().round(1).to_string())

    out = []
    def add(name, ser, mask=None, extra=""):
        k = ser.notna() if mask is None else ser.notna() & mask
        r = ci3(ser[k].values, T_.d[k].values, T_.g[k].values); r["name"] = name; r["extra"] = extra; out.append(r)
    def one(name, v, n, extra=""): out.append(dict(name=name, mean=float(v), n=int(n), extra=extra))
    lab = {"lve": "lv_e 대리", "v30": "v30 대리", "os": "과매도 바구니"}
    hp = T_.p29.notna()
    for k, s in lab.items():
        o = T_["ov_" + k].dropna(); c = T_["ch_" + k].dropna()
        one("1 겹침 P29∩%s 비율(0~1)" % s, o.mean(), len(o), "우연 %.5f · 배수 %.3f" % (c.mean(), o.mean() / c.mean()))
        one("1 우연 %s ÷ 자격&5억+ (0~1)" % s, c.mean(), len(c))
    X = {"p29": T_.p29 - T_.all5, **{k: T_[k] - T_.all5 for k in lab}}
    add("2 초과 P29 − 5억+ 전체", X["p29"])
    for k, s in lab.items():
        add("2 초과 %s − 5억+ 전체" % s, X[k])
    for k, s in lab.items():
        m = X["p29"].notna() & X[k].notna(); one("2 상관 P29–%s" % s, np.corrcoef(X["p29"][m], X[k][m])[0, 1], m.sum())
    for k in ("lve", "v30"):
        add("3 랭크 결합 − %s" % lab[k], T_[k + "_rank"] - T_[k], extra="새 실적 20 미만인 날도 결합한 값")
        add("3 랭크 결합(20 미만인 날은 원래대로) − %s" % lab[k], T_[k + "_rank20"] - T_[k])
    for k in ("lve", "v30", "os"):
        nf = "" if k == "os" else "새 실적 20 이상인 날 %d" % (T_["nf_" + k] >= 20).sum()
        add("3 메타㉠ sue 상위30%%만 − %s" % lab[k], T_[k + "_ma"] - T_[k], extra=nf)
        add("3 메타㉡ sue 하위30%% 뺌 − %s" % lab[k], T_[k + "_mb"] - T_[k], extra=nf)
    for k in ("lve", "v30"):
        add("3 반반(P29+%s)/2 − %s" % (lab[k], lab[k]), (T_.p29 + T_[k]) / 2 - T_[k])
    m = X["p29"].notna() & X["lve"].notna() & X["v30"].notna()
    Z = np.column_stack([np.ones(m.sum()), X["lve"][m], X["v30"][m]]); yv = X["p29"][m].values
    be = np.linalg.lstsq(Z, yv, rcond=None)[0]; re = yv - Z @ be; r2 = 1 - (re ** 2).sum() / ((yv - yv.mean()) ** 2).sum()
    for nm, v in zip(("a(%p)", "b(lv_e)", "c(v30)", "R2"), (*be, r2)): one("4 회귀 " + nm, v, m.sum())
    rep = T_.p29 - T_.stable; yr = rep.groupby(T_.d.str[:4]).agg(["mean", "count"])
    ex = " · ".join("%s %+.3f(n%d)" % (y, a, b) for y, a, b in zip(yr.index, yr["mean"], yr["count"]))
    add("5 대표 조합 전체", rep, extra=ex)
    add("5 대표 조합 앞반(<2021)", rep, T_.d < "20210101"); add("5 대표 조합 뒷반(>=2021)", rep, T_.d >= "20210101")
    add("5 대표 조합 새 기간(~2023-08)", rep, T_.d < "20230901")
    out = [{k: (round(float(v), 5) if isinstance(v, (float, np.floating)) else int(v) if isinstance(v, np.integer) else v) for k, v in r.items()} for r in out]
    json.dump(out, open(os.path.join(HERE, "b_values.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for r in out:
        print("%-46s %8.4f n%-4d %s %s" % (r["name"], r["mean"], r["n"], " ".join("%s[%+.3f,%+.3f]" % (k, r[k + "_lo"], r[k + "_hi"]) for k in ("Q", "Y", "NW")) if "Q_lo" in r else "", r["extra"]))
    # 점검용 개수
    gap = (~has & (np.arange(N)[:, None] < last) & (np.arange(N)[:, None] > has.argmax(0))).sum()
    print("상장 중 빈 행", int(gap), "· 끝 %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    (load if sys.argv[1] == "load" else main)(sys.argv[2])
