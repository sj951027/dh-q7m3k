# -*- coding: utf-8 -*-
"""P43 — 코어 밖 52주 고점 근접 깃발과 ld_a·wu 목록의 겹침(SPEC.md §5). 개수·비율만 — 수익·성적은 계산하지 않는다. 읽기 전용.
사용: python -X utf8 p43.py --cache <폴더>"""
import argparse, json
from concurrent.futures import ProcessPoolExecutor
from common import *

sys.path.insert(0, str(REPO)); import lead_observe as LO  # noqa: E402  규칙 함수(compute·select)만 쓴다 — DB 는 열지 않는다


def flags(M):
    cu = pd.DataFrame(M.C); sd = (cu / cu.shift(1) - 1).rolling(60, min_periods=45).std().values; nh = (cu / cu.rolling(252, min_periods=200).max()).values
    def at(i):
        with np.errstate(invalid="ignore"): g = ~M.PEN[i] & (M.V[i] > 0) & (M.AMT[i] >= 5) & ~np.isnan(sd[i])
        U = g & ~(sd[i] <= np.quantile(sd[i][g], .30)); x = nh[i]; ok = U & ~np.isnan(x); return g, U, ok & (x >= np.quantile(x[ok], .80))
    return at


def panel(M, i):
    w = slice(i - LO.LOOKBACK, i + 1); amt = pd.DataFrame((M.C * M.Vraw)[i - 19:i + 1]).mean().where(lambda x: pd.DataFrame(M.Vraw[i - 19:i + 1]).notna().sum() >= 10).values; k = np.where((M.V[i] > 0) & (np.nan_to_num(amt) >= 4.99e8))[0]; v = M.V[w][:, k]      # 앵커일 가드(거래 · 5억)를 못 넘을 종목은 미리 뺀다 — 순위·묶음은 가드 통과 종목끼리만 매기므로 결과가 같다
           # 거래정지 = 그날 거래량 0 또는 빈칸 · 주식 수는 선정에 안 쓰인다
    return dict(dates=M.D[w], tick=M.T[k], close=M.C[w][:, k], vol=M.Vraw[w][:, k], shares=np.full(v.shape, np.nan), susp=(v == 0).astype(float), mk=np.where(M.kospi[k], "KOSPI", "KOSDAQ"), kospi=M.ks[w], kosdaq=M.kq[w])


def lead(P):
    A, B, m = LO.select(P, LO.compute(P), len(P["dates"]) - 1); return [r["ticker"] for r in A], [r["ticker"] for r in B], m["cap_applied"]


def tally(lst, g, U, F):
    """목록(종목 번호, 시세판에 없는 것은 −1) 대 깃발. 우연 기대는 둘 — 코어 밖 기준(라벨용) = U 안 목록 수 × 깃발 ÷ U · 가드 기준(병기) = 가드 안 목록 수 × 깃발 ÷ 가드."""
    a = np.array([j for j in lst if j >= 0], int); return dict(n=len(lst), out=sum(j < 0 for j in lst), guard=int(g[a].sum()), core=int((g & ~U)[a].sum()), hit=int(F[a].sum()), flag=int(F.sum()), in_u=int(U[a].sum()), exp=float(U[a].sum() * F.sum() / U.sum()), exp_g=float(g[a].sum() * F.sum() / g.sum()))


def summary(R):
    X = pd.DataFrame(R); r = X.hit / X.n; return dict(days=len(X), n=int(X.n.sum()), hit=int(X.hit.sum()), of_list=float(X.hit.sum() / X.n.sum()), med=float(r.median()), lo=float(r.min()), hi=float(r.max()), of_flag=float(X.hit.sum() / X.flag.sum()),
                                                   lift=float(X.hit.sum() / X.exp.sum()) if X.exp.sum() else float("nan"), lift_g=float(X.hit.sum() / X.exp_g.sum()), cap=float(np.minimum(X.n, X.flag).sum() / X.flag.sum()), cells=dict(유니버스·가드_밖=int((X.n - X.guard).sum()), 코어=int(X.core.sum()), 코어밖_깃발아님=int((X.in_u - X.hit).sum()), 깃발=int(X.hit.sum())), guard=float(X.guard.sum() / X.n.sum()), core=float(X.core.sum() / X.n.sum()), out=int(X.out.sum()), flag_per_day=float(X.flag.mean()))


def word(s):
    return "많이 겹침" if s["of_list"] >= .5 else "거의 따로" if not s["lift"] >= 1.5 else "일부 겹침"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--cache", required=True); a = ap.parse_args(); M = load(a.cache); at = flags(M); pos = {d: i for i, d in enumerate(M.D)}; Z = {}
    con = ro(REPO / "history.db"); W = pd.read_sql("SELECT model_id, run_id, market, ticker, wu_rank FROM wu_scores WHERE run_id<=? AND wu_rank IS NOT NULL AND wu_rank<=1500", con, params=(END,)); con.close(); W["j"] = W.ticker.map(M.tix).fillna(-1).astype(int)
    for m, w in W.groupby("model_id"):
        for nm, cut in (("시장별 상위 10", lambda x: x.sort_values("wu_rank").groupby("market").head(10)), ("통합 상위 50", lambda x: x.nsmallest(50, "wu_rank"))):
            Z[f"{m} · {nm}"] = summary([tally(cut(x).j.values, *at(pos[r])) for r, x in w.groupby("run_id") if r in pos])
    first = [i for i in range(1, M.N) if M.D[i][:6] != M.D[i - 1][:6] and i >= LO.LOOKBACK]; R = {"ld_a 규칙 재계산": [], "ld_ctl_amt 재계산": []}; cap = 0
    with ProcessPoolExecutor(3) as ex:                                                     # 앵커마다 [앵커−330, 앵커] 331행만 넘긴다
        for i, (A, B, c) in zip(first, ex.map(lead, (panel(M, i) for i in first))):
            cap += c; f = at(i)
            for nm, x in (("ld_a 규칙 재계산", A), ("ld_ctl_amt 재계산", B)): R[nm].append({"d": str(M.D[i]), **tally([M.tix[t] for t in x], *f)})
    for nm, r in R.items():
        Z[nm] = summary([{k: v for k, v in x.items() if k != "d"} for x in r]); Z[nm + " · 2024~"] = summary([{k: v for k, v in x.items() if k != "d"} for x in r if x["d"] >= "20240101"])
    print("월 첫 거래일", len(first), "· 묶음 상한 적용", cap)
    for k, s in Z.items(): s["word"] = word(s) if "통합 상위 50" in k or k == "ld_a 규칙 재계산" else "병기"; print(f"{k}: 날 {s['days']} · 목록 {s['n']}개 중 깃발 {s['hit']}개 = {s['of_list']:.1%}(날별 중앙 {s['med']:.0%} · {s['lo']:.0%}~{s['hi']:.0%}) · 깃발 중 목록 {s['of_flag']:.1%}(다 겹쳐도 {s['cap']:.0%}) · 우연의 {s['lift']:.2f}배(가드 기준 {s['lift_g']:.2f}) · 네 칸 {s['cells']} · 가드 안 {s['guard']:.0%} · 코어 안 {s['core']:.0%} · 시세판 밖 {s['out']} · 깃발 하루 {s['flag_per_day']:.0f}종목 → {s['word']}")
    json.dump(Z, open(OUT / "p43.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1); pd.DataFrame([dict(list=k, **x) for k, r in R.items() for x in r]).to_csv(OUT / "p43_lead_days.csv", index=False, float_format="%.6g")
