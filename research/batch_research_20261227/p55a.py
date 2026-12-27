# -*- coding: utf-8 -*-
"""P55-가 — 과매도 대리 안 흑자 대 적자(SPEC.md §2). 읽기 전용. 사용: python -X utf8 p55a.py <fake|run> --cache <폴더>"""
import argparse, json
from common import *

START = tenyr.START; STALE = 120; MIN_N = 10


def known(M, E, col, hold=STALE):
    A = np.full((M.N, len(M.T)), np.nan)
    for j, g in E.sort_values(["j", "known", "year", "reprt_ord"]).groupby("j"):
        p, v = g.pos.values, g[col].values; best = -1; o = (g.year * 10 + g.reprt_ord).values
        for a in range(len(p)):
            if o[a] < best: continue                                                    # 옛 분기 숫자가 뒤늦게 공개된 행이 최신 분기를 덮지 않게
            best = o[a]; A[p[a]:p[a] + hold, j] = v[a]; A[p[a] + hold:, j] = np.nan
    return A


def ttm(E):
    """그 행이 공개된 날 이미 공개돼 있던 연속 네 분기의 영업이익 합(하나라도 없으면 빈칸)."""
    key = {(t, y * 4 + o): (v, a) for t, y, o, v, a in zip(E.ticker, E.year, E.reprt_ord, E.q_op, E.avail_dt)}; out = []
    for t, y, o, a in zip(E.ticker, E.year, E.reprt_ord, E.avail_dt):
        w = [key.get((t, y * 4 + o - k)) for k in range(4)]; out.append(sum(x[0] for x in w) if all(x and x[1] <= a for x in w) else np.nan)
    return out


def days(M, alt=False):
    mv = moves(M); z = pd.DataFrame((M.V == 0) & ~np.isnan(M.C)).rolling(20, min_periods=1).sum().values; out = []
    for i in range(START, M.N - H - 1, STEP):
        r, e, pH = M.R20[i], M.C[i + 1], M.CF[i + 1 + H]; ok = ~np.isnan(r) & (M.V[i] > 0) & (M.V[i + 1] > 0) & ~M.PEN[i] & ~np.isnan(e) & ~np.isnan(pH)
        if ok.sum() < tenyr.MIN_OK: continue
        k = np.where(ok & (r <= np.quantile(r[ok], .20)))[0]; W = M.CF[i + 2:i + 2 + H][:, k] / e[k] - 1
        out.append(SimpleNamespace(i=i, d=str(M.D[i]), k=k, r=(exit_px(M, i + 1 + H, e, alt)[k] / e[k] - 1 - COST) * 100, up=(np.nanmax(W, 0) >= .30) * 100., dn=(np.nanmin(W, 0) <= -.15) * 100., amt=M.AMT[i][k], kospi=M.kospi[k], cell=cell(M.ks20[i]), bad=bad_rows(mv, i, H)[k], sus=(mv.sus[i + 2 + H] - mv.sus[i + 2])[k] > 0, thin=z[i][k] >= 2, stop=((M.V[i + 1 + H] == 0) & ~np.isnan(M.C[i + 1 + H]))[k]))
    return out


def test(R, Q, f=lambda r: True, match=False, flt=True):
    out = []
    for r in R:
        q = Q[r.i, r.k]; g = (~r.bad if flt else np.ones(len(r.k), bool)) & f(r); a, b = g & (q > 0), g & (q < 0)
        if a.sum() < MIN_N or b.sum() < MIN_N: continue
        v = dict(d=r.d, n_pos=int(a.sum()), n_neg=int(b.sum()), n_na=int((g & np.isnan(q)).sum()), pos=r.r[a].mean(), neg=r.r[b].mean(), all_=r.r[g].mean(), mpos=np.median(r.r[a]), mneg=np.median(r.r[b]),
                 up_pos=r.up[a].mean(), up_neg=r.up[b].mean(), dn_pos=r.dn[a].mean(), dn_neg=r.dn[b].mean())
        if match:                                                                       # 같은 시장 × 거래대금 3분위(그날 과매도 안) 칸마다 차 → 적자 종목 수로 가중
            t = np.floor(pd.Series(r.amt).rank(pct=True).values * 3 - 1e-9); w = s = 0
            for m in (True, False):
                for c in (0, 1, 2):
                    x, y = a & (r.kospi == m) & (t == c), b & (r.kospi == m) & (t == c)
                    if x.sum() and y.sum(): s += y.sum() * (r.r[x].mean() - r.r[y].mean()); w += y.sum()
            v["dm"] = s / w if w else np.nan
        out.append(v)
    T = pd.DataFrame(out)
    if len(T): T["diff"] = T.pos - T.neg; T["gain"] = T.pos - T.all_; T["med"] = T.mpos - T.mneg; T["up"] = T.up_pos - T.up_neg; T["dn"] = T.dn_pos - T.dn_neg
    return T


def report(M, R, tag, perm=None):
    def table(kind, strict=False, col="q_op"):
        E = earnings(M, kind)
        if perm is not None: E["j"] = E.groupby("known").j.transform(lambda x: perm.permutation(x.values))
        if strict: E = E[E.strict_pit == 1]
        if col == "ttm": E["ttm"] = ttm(E); E = E[E.ttm.notna()]
        return known(M, E, col)
    Q = table("avail_dt"); F = {"주": test(R, Q, match=True)}; T = F["주"]
    F["앞반"] = T[T.d < SPLIT]; F["뒷반"] = T[T.d >= SPLIT]; F["거래대금 5억+"] = test(R, Q, lambda r: r.amt >= 5); F["코스피"] = test(R, Q, lambda r: r.kospi); F["코스닥"] = test(R, Q, lambda r: ~r.kospi)
    A = {r.d for r in R if r.cell == "A"}; F["A칸"] = T[T.d.isin(A)]; F["그 밖"] = T[~T.d.isin(A)]
    F["접수일 기준"] = test(R, table("rcept_dt")); F["정정 안 섞인 행만"] = test(R, table("avail_dt", True)); F["네 분기 합계 부호"] = test(R, table("avail_dt", col="ttm")); F["거르기 없음"] = test(R, Q, flt=False); F["만기일 정지 = 재개 뒤 값(없으면 −90%)"] = test(days(M, True), Q); F["분할 의심 급락도 뺌"] = test(R, Q, lambda r: ~r.sus); F["20일 안 거래 없는 날 이틀+ 뺌"] = test(R, Q, lambda r: ~r.thin)
    tot = {s: [int(sum((g(Q[r.i, r.k]) & m(r)).sum() for r in R)) for m in (lambda r: np.ones(len(r.k), bool), lambda r: r.bad, lambda r: r.stop & ~r.bad)] for s, g in (("흑자", lambda q: q > 0), ("적자", lambda q: q < 0))}; print("행 · 거르기로 빠짐 · 만기일 정지:", tot)
    X = T.copy(); X["diff"] = X.dm; F["시장×거래대금 맞춤"] = X; X = X[X.d < SPLIT]; F["맞춤 · 앞반"] = X; F["맞춤 · 뒷반"] = F["시장×거래대금 맞춤"][F["시장×거래대금 맞춤"].d >= SPLIT]
    print(f"[{tag}] 신호일 {len(T)}({T.d.min()}~{T.d.max()}) · 흑자 {T.n_pos.mean():.0f} / 적자 {T.n_neg.mean():.0f} / 모름 {T.n_na.mean():.0f}종목")
    Z = {}
    for k, t in F.items():
        Z[k] = dict(line(t["diff"], t.d, k)); Z[k]["years"] = years(t["diff"], t.d); print(show(Z[k]))
    for c, nm in (("pos", "흑자 비용 뒤 평균"), ("neg", "적자 비용 뒤 평균"), ("med", "중앙값끼리 차"), ("gain", "흑자만 − 과매도 전체"), ("up", "+30% 도달 차"), ("dn", "−15% 도달 차")):
        Z[nm] = line(T[c], T.d, nm); print(show(Z[nm]))
    lv = {c: round(float(T[c].mean()), 2) for c in ("mpos", "mneg", "all_", "up_pos", "up_neg", "dn_pos", "dn_neg")}; print("수준:", lv); y = Z["주"]["years"]; print("해별:", y)
    m = Z["주"]; c = {"1 전체": m["lo"] > 0, "1 앞반": Z["앞반"]["lo"] > 0, "1 뒷반": Z["뒷반"]["lo"] > 0, "2 거래대금 5억+ 부호": Z["거래대금 5억+"]["mean"] > 0, "3 해 8/11": sum(v[0] > 0 for v in y.values()) >= 8}; c = {k: bool(v) for k, v in c.items()}
    lab = "통과(후보 — 등록 아님)" if all(c.values()) else "닫음(반대)" if m["hi"] < 0 else "닫음(효과 작음)" if m["lo"] <= 0 and m["lo"] > -1 and m["hi"] < 1 else "보류(못 가름)"
    def quick(k): x = Z[k]; q = [t for t in (F[k],)][0]; return bool(x["lo"] > 0), bool(line(q["diff"][q.d < SPLIT], q.d[q.d < SPLIT])["lo"] > 0), bool(line(q["diff"][q.d >= SPLIT], q.d[q.d >= SPLIT])["lo"] > 0), sum(v[0] > 0 for v in x["years"].values()) >= 8
    alt = {k: quick(k) for k in ("거르기 없음", "만기일 정지 = 재개 뒤 값(없으면 −90%)")}; base = quick("주"); print("감도(전체·앞·뒤 하단>0 · 8해):", base, alt)
    if any(v != base for v in alt.values()): lab = "보류(못 가름 — 처리 방법에 따라 갈림)" if lab.startswith("통과") else lab + " · 처리 방법에 따라 기준 통과가 달라짐"
    print("기준:", c, "· 양인 해", sum(v[0] > 0 for v in y.values()), "/", len(y), "→", lab); return dict(crit=c, label=lab, res=Z, level=lv), T


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("stage", choices=("fake", "run")); ap.add_argument("--cache", required=True); a = ap.parse_args(); M = load(a.cache); R = days(M)
    if a.stage == "fake": report(M, R, "가짜", np.random.default_rng(3))
    else:
        Z, T = report(M, R, "본"); json.dump(Z, open(OUT / "p55a.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1); T.to_csv(OUT / "p55a_days.csv", index=False, float_format="%.6g")
