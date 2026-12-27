# -*- coding: utf-8 -*-
"""P29 — 실적이 좋아진 안정 종목(SPEC.md §1 · 정본 DESIGN_dart_10y_20261207.md §4). 읽기 전용.
사용: python -X utf8 p29.py <gate|fake|run> --cache <폴더>     gate = 재현 관문만(옛 산출과 대조) · fake = 같은 날 안에서 sue 를 뒤섞어 코드 시험 · run = 본 계산(관문을 통과해야 돈다)"""
import argparse, json
from common import *

START = 260; OLDCSV = RES / "three_goals_20261207" / "out" / "e_earn_equity_안정30%안_60일.csv"


def day_rows(M, i0=START, alt=False):
    """extra.py 의 신호일 한 줄 한 줄: 종목 번호 · 40일/10일 초과 · Y3 · 60일 변동성 백분위 · 거래대금."""
    ret = pd.DataFrame(M.C).pct_change(fill_method=None); vol = ret.rolling(60, min_periods=40).std().values; out = []
    for i in range(i0, M.N - H - 1, STEP):
        e, pH, p10 = M.C[i + 1], M.CF[i + 1 + H], M.CF[i + 11]
        ok = ~np.isnan(M.R20[i]) & (M.V[i] > 0) & (M.V[i + 1] > 0) & ~M.PEN[i] & ~np.isnan(e) & ~np.isnan(pH) & ~np.isnan(vol[i]) & ~np.isnan(p10)
        if ok.sum() < tenyr.MIN_OK:
            continue
        k = np.where(ok)[0]; r40 = exit_px(M, i + 1 + H, e, alt)[k] / e[k] - 1 - COST; r10 = p10[k] / e[k] - 1 - COST; mn = np.nanmin(M.CF[i + 2:i + 2 + H][:, k], axis=0) / e[k] - 1
        out.append(SimpleNamespace(i=i, d=str(M.D[i]), k=k, x40=(r40 - r40.mean()) * 100, x10=(r10 - r10.mean()) * 100, y3=(r40 >= .10) & (r10 >= .05) & (mn >= -.10),
                                   st=pd.Series(vol[i][k]).rank(pct=True).values <= 0.30, amt=M.AMT[i][k], cell=cell(M.ks20[i])))
    return out


def spread(M, E, col="sue", hold=60, newest=False):
    """종목 × 날 — 새 실적의 값과 나이(접수 다음 거래일 = 0). 새 보고서가 오면 바뀐다. 값이 빈 행도 자리를 차지한다(앞 보고서가 이어지지 않게).
    newest = 옛 분기가 뒤늦게 공개돼도 더 새 분기를 덮지 않는다(공개된 날 기준에서만)."""
    S = np.full((M.N, len(M.T)), np.nan, np.float32); A = np.full((M.N, len(M.T)), np.nan, np.float32)
    for j, g in E.sort_values(["j", "known", "year", "reprt_ord"]).groupby("j"):
        if newest: o = (g.year * 10 + g.reprt_ord).values; g = g[o >= np.maximum.accumulate(o)]
        p, v = g.pos.values, g[col].values
        for a in range(len(p)):
            b = min(p[a] + hold, M.N) if a == len(p) - 1 else min(p[a] + hold, p[a + 1], M.N); S[p[a]:b, j] = v[a]; A[p[a]:b, j] = np.arange(max(b - p[a], 0))
    return S, A


def test(R, S, A, a="19000101", b="99999999", maxage=60, amt=0, cells=None, stable=True):
    out = []
    for r in R:
        if not a <= r.d <= b or (cells and r.cell not in cells):
            continue
        g = np.ones(len(r.k), bool)
        if stable: g &= r.st
        if amt:
            with np.errstate(invalid="ignore"): g &= r.amt >= amt
        s, age = S[r.i, r.k], A[r.i, r.k]
        with np.errstate(invalid="ignore"): f = g & ~np.isnan(s) & (age < maxage)
        if f.sum() < 20:
            continue
        q = pd.Series(s[f]); hi = f & (s >= q.quantile(.70)); lo = f & (s <= q.quantile(.30)); rest = g & ~hi
        out.append(dict(i=r.i, d=r.d, n_hi=int(hi.sum()), n_rest=int(rest.sum()), d40=r.x40[hi].mean() - r.x40[rest].mean(), d10=r.x10[hi].mean() - r.x10[rest].mean(), lo40=r.x40[lo].mean() - r.x40[rest].mean(),
                        med=np.median(r.x40[hi]) - np.median(r.x40[rest]), y3_hi=r.y3[hi].mean(), y3_rest=r.y3[rest].mean(), hi40=r.x40[hi].mean(), hi10=r.x10[hi].mean()))
    return pd.DataFrame(out)


def new_table(M, kind="rcept_dt", mode="all"):
    E = earnings(M, kind); n0 = len(E)
    E = E[E.equity > 0].copy(); E["sue"] = (E.q_op - E.q_op_prev) / E.equity; E = E[E.sue.abs() <= 2.0].copy()
    if mode != "all": E.loc[(E.strict_pit != 1) | (E.dx_amend_dt.notna() if mode == "clean" else False), "sue"] = np.nan      # 뺀 보고서의 자리는 비워 둔다
    return E, n0


def old_table(M, denom="equity"):
    """12/07 관문이 쓴 옛 입력(extra.py 와 같은 규칙) — 재현과 시총 분모 병기에만."""
    con = ro(DATA / "earnings.db"); E = pd.read_sql("SELECT ticker, year, reprt, reprt_ord, rcept_dt, sue, q_op, q_op_prev FROM earnings_q WHERE sue IS NOT NULL AND rcept_dt<=?", con, params=(END,)); con.close()
    if denom == "equity":
        hc = ro(RES / "dart_history" / "dart_hist.db"); eq = {}
        for t, y, rp, items in hc.execute("SELECT stock_code, year, reprt, items FROM reports WHERE status='000' AND kept>0 AND api='ALL' ORDER BY fs"):
            if (t, int(y), rp) in eq: continue
            for it in json.loads(items):
                if it.get("sj_div") == "BS" and (it.get("account_id") == "ifrs-full_Equity" or (it.get("account_nm") or "").replace(" ", "") == "자본총계"):
                    try: v = float(str(it.get("thstrm_amount")).replace(",", ""))
                    except (TypeError, ValueError): v = None
                    if v and v > 0: eq[(t, int(y), rp)] = v
                    break
        hc.close(); E["equity"] = [eq.get((t, int(y), r)) for t, y, r in zip(E.ticker, E.year, E.reprt)]; E = E[E.equity.notna()].copy(); E["sue"] = (E.q_op - E.q_op_prev) / E.equity; E = E[E.sue.abs() <= 2.0]
    E["known"] = E.rcept_dt; E = E[E.ticker.isin(M.tix) & (E.known >= M.D[0])].copy(); E["j"] = E.ticker.map(M.tix); E["pos"] = np.searchsorted(M.D, E.known.values.astype("U8"), side="left") + 1
    return E[E.pos < M.N]


def same_reports(M):
    """두 분모를 같은 보고서로 — 접수일·분기값은 새 표, 시총은 earnings.db 의 mcap_prev."""
    con = ro(DATA / "earnings.db"); m = pd.read_sql("SELECT ticker, year, reprt, mcap_prev FROM earnings_q WHERE mcap_prev>0 AND sue IS NOT NULL", con); con.close()
    E = new_table(M)[0].merge(m, on=["ticker", "year", "reprt"]); X = E.copy(); X["sue"] = (X.q_op - X.q_op_prev) / X.mcap_prev; return E, X


def missing(M):
    con = ro(EQ); x = pd.read_sql("SELECT year, reason, ticker FROM excluded", con); con.close(); x = x[x.ticker.isin(M.tix)]; E = earnings(M); s = (E.q_op - E.q_op_prev) / E.equity.where(E.equity > 0)
    return dict(사유별={k: int(v) for k, v in x.reason.str.split(r"[ (:]").str[0].value_counts().items()}, 해별={int(k): int(v) for k, v in x.groupby("year").size().items()}, 자본총계_없음_0이하=int((~(E.equity > 0)).sum()), sue_2배_넘음=int((s.abs() > 2).sum()))


def gate(cache):
    M = load(cache, keep_broken=True); R = [r for r in day_rows(M, START) if r.d >= "20230901"]                # 12/07 산출은 깨진 두 종목이 든 유니버스였다
    old = pd.read_csv(OLDCSV, encoding="utf-8-sig"); last = max(r.i for r in R); old = old[old.i <= last].set_index("i")
    a = test(R, *spread(M, old_table(M)), a="20230901").set_index("i"); b = test(R, *spread(M, new_table(M)[0]), a="20230901").set_index("i")
    J = old[["d40", "med", "d10"]].join(a[["d40", "med", "d10"]], rsuffix="_a", how="outer").join(b[["d40"]].rename(columns={"d40": "new"}), how="outer")
    d1 = (J.d40 - J.d40_a).abs(); g1 = bool(d1.max() <= 1e-6 and d1.notna().all()); K = J.dropna(subset=["d40", "new"]); c = float(K.d40.corr(K.new)); m = float((K.new - K.d40).mean()); g2 = c >= .95 and abs(m) <= .3
    print(f"관문 ① 날 {len(J)} · 40일 차 최대 어긋남 {d1.max():.2e} · 중앙 {d1.median():.2e} · 못 맞춘 날 {int(d1.isna().sum())} → {'통과' if g1 else '어긋남'}")
    print(f"관문 ② 겹친 날 {len(K)} · 날별 상관 {c:.3f} · 평균 차이 {m:+.3f}%p → {'통과' if g2 else '어긋남'}"); return g1, g2, J


def report(M, R, tag):
    E, n0 = new_table(M); S, A = spread(M, E); a0, last_new = "20160501", "20230831"; F = {}; rows = {}
    F["주"] = T = test(R, S, A, a=a0); F["앞반"] = T[T.d < SPLIT]; F["뒷반"] = T[T.d >= SPLIT]; F["새 기간(~2023-08)"] = T[T.d <= last_new]; F["이미 본 기간(2023-09~)"] = T[T.d > last_new]
    F["거래대금 5억+"] = test(R, S, A, a=a0, amt=5); F["접수 20일 안"] = test(R, S, A, a=a0, maxage=20); F["A칸"] = test(R, S, A, a=a0, cells=("A",)); F["그 밖"] = test(R, S, A, a=a0, cells=("B", "C", "D"))
    for nm, kd, md in (("정정 섞인 값 뺌(strict)", "rcept_dt", "strict"), ("정정 이력까지 뺌", "rcept_dt", "clean"), ("공개된 날 기준", "avail_dt", "all")):
        e, _ = new_table(M, kd, md); F[nm] = test(R, *spread(M, e, newest=kd == "avail_dt"), a=a0); rows[nm] = int(e.sue.notna().sum())
    x, y = same_reports(M); F["두 분모(같은 보고서) 2023-09~: 자본총계"] = test(R, *spread(M, x), a="20230901"); F["두 분모(같은 보고서) 2023-09~: 시총"] = test(R, *spread(M, y), a="20230901"); F["시총 분모 · 제 표본 2023-09~"] = test(R, *spread(M, old_table(M, "mcap")), a="20230901"); rows["같은 보고서"] = len(x); rows["빠진 보고서"] = missing(M)
    F["만기일 정지 = 재개 뒤 값(없으면 −90%)"] = test(day_rows(M, alt=True), S, A, a=a0); rows["안정 30% 행 중 만기일 정지"] = [int(sum(((M.V[r.i + 1 + H][r.k] == 0) & ~np.isnan(M.C[r.i + 1 + H][r.k]) & r.st).sum() for r in R if r.d >= a0)), int(sum(r.st.sum() for r in R if r.d >= a0))]
    F["전 종목(안정 아님 포함)"] = test(R, S, A, a=a0, stable=False)
    F["거래대금 5억+ · 새 기간"] = F["거래대금 5억+"][F["거래대금 5억+"].d <= last_new]
    print(f"[{tag}] 실적 행 {n0:,} → 쓴 것 {len(E):,}({E.known.min()}~{E.known.max()}) · 병기 행 {rows} · 신호일 {len(T)}({T.d.min()}~{T.d.max()}) · 묶음 평균 {T.n_hi.mean():.0f}/{T.n_rest.mean():.0f}종목")
    Z = {}
    for k, t in F.items():
        Z[k] = {c: line(t[c], t.d, f"{k} · {n}") for c, n in (("d40", "40일 초과 차"), ("med", "중앙값끼리"), ("d10", "10일 초과 차"), ("lo40", "나빠짐−나머지"), ("hi40", "좋아짐 묶음의 전 종목 대비"))}
        Z[k]["y3"] = [float(t.y3_hi.mean()), float(t.y3_rest.mean()), float(t.y3_hi.mean() / t.y3_rest.mean())]; Z[k]["years"] = years(t.d40, t.d)
        print(show(Z[k]["d40"]) + f" | 중앙 {Z[k]['med']['mean']:+.2f} [{Z[k]['med']['lo']:+.2f}, {Z[k]['med']['hi']:+.2f}] | 10일 {Z[k]['d10']['mean']:+.2f} [{Z[k]['d10']['lo']:+.2f}, {Z[k]['d10']['hi']:+.2f}] | 나빠짐 {Z[k]['lo40']['mean']:+.2f} [{Z[k]['lo40']['lo']:+.2f}, {Z[k]['lo40']['hi']:+.2f}] | Y3 {Z[k]['y3'][0]:.2%}/{Z[k]['y3'][1]:.2%} = {Z[k]['y3'][2]:.2f}배")
    y = Z["주"]["years"]; print("해별:", y); up = lambda k, c="d40": Z[k][c]["lo"] > 0
    crit = {"1 전체": up("주"), "1 앞반": up("앞반"), "1 뒷반": up("뒷반"), "2 새 기간": up("새 기간(~2023-08)"), "3 중앙값": up("주", "med"), "4 거래대금 5억+ 부호": Z["거래대금 5억+"]["d40"]["mean"] > 0, "5 해 8/11": sum(v[0] > 0 for v in y.values()) >= 8}
    one, two = all(crit[k] for k in crit if k[0] == "1"), crit["2 새 기간"]; lab = "통과(후보 — 등록 아님)" if all(crit.values()) else "3년 한정 — 닫음" if not (one and two) else "못 가름(보류)"
    crit = {k: bool(v) for k, v in crit.items()}; print("기준:", crit, "· 양인 해", sum(v[0] > 0 for v in y.values()), "/", len(y), "→", lab); return dict(crit=crit, label=lab, res=Z, n_rows=rows), T


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("stage", choices=("gate", "fake", "run")); ap.add_argument("--cache", required=True); a = ap.parse_args()
    if a.stage == "fake":
        rng = np.random.default_rng(3); _e = earnings
        def earnings(M, kind="rcept_dt", where=""):                                    # 접수일은 그대로, 어느 종목인지만 같은 날 안에서 뒤섞는다
            E = _e(M, kind, where); E["j"] = E.groupby("known").j.transform(lambda x: rng.permutation(x.values)); return E
        M = load(a.cache); report(M, day_rows(M), "가짜")
    else:
        g1, g2, J = gate(a.cache)
        if a.stage == "run":
            if not (g1 and g2): sys.exit("재현 관문을 못 지나 새 기간을 열지 않는다")
            M = load(a.cache); R = day_rows(M); Z, T = report(M, R, "본"); json.dump(Z, open(OUT / "p29.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1); T.to_csv(OUT / "p29_days.csv", index=False, float_format="%.6g")
