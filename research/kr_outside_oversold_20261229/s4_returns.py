# -*- coding: utf-8 -*-
"""안 A 의 수익 한 번 보기(DESIGN §7). 가격표를 읽은 뒤 2026-09-11 뒤는 버리고 계산한다. 안 B·C 와 개별 종목 수익은 계산·출력하지 않는다."""
import numpy as np
import pandas as pd
from scipy import stats

import lib_oo as L

H = 40; NPL = 1000; COST = 0.5
nm = L.names()
P = L.load(L.RETURN_END); assert P.dates[-1] == L.RETURN_END
F = L.features(P); OS = L.oversold(P); U1, U2, U2g = L.universe(P, F, nm)
mkt = pd.Series({t: L.norm_mkt(m) for t, m in P.market.items()}); M = np.array([mkt[t] == "KOSPI" for t in P.tick])
Cl = P["close"].values; Cf = P["close"].ffill().values
o = L.ro(L.DATA / "ohlcv.db")
ks = pd.read_sql("SELECT series,date,close FROM market_daily WHERE date<=?", o, params=(L.RETURN_END,)).pivot_table(index="date", columns="series", values="close", aggfunc="last")
ks = ks[next(c for c in ks.columns if c.upper() in ("KS11", "KOSPI"))].reindex(P.dates); k20 = (ks / ks.shift(20) - 1) * 100
cell = lambda x: "A" if x <= -5 else "B" if x <= 0 else "C" if x <= 5 else "D"
door = lambda x: (x >= L.DOOR_LO) & (x < L.DOOR_HI)


def fwd(i, h):
    e = Cl[i + 1]; f = Cf[i + 1 + h] / np.where(e > 0, e, np.nan) - 1
    return f * 100


def ic(s, f):
    v = []
    for k in (True, False):
        j = np.array([P.col[t] for t in s.index]); z = M[j] == k; x = s.values[z]; y = f[j[z]]; ok = ~np.isnan(y)
        if ok.sum() >= 8:
            v.append(stats.spearmanr(x[ok], y[ok])[0])
    return float(np.mean(v)) if v else np.nan


def basket(s, f, base):
    """시장별 상위 10 의 평균(%)과 같은 시장 U1 평균 대비 초과(%p) — 두 시장 평균."""
    r, x = [], []
    for k in ("KOSPI", "KOSDAQ"):
        t = [a for a in L.top(s, mkt) if mkt[a] == k]
        if not t:
            return np.nan, np.nan
        y = np.nanmean(f[[P.col[a] for a in t]]); r.append(y); x.append(y - base[k])
    return float(np.mean(r)), float(np.mean(x))


rng = np.random.default_rng(7); PL = rng.random((NPL, len(P.tick)))       # 종목마다 고정된 무작위 점수
rows = []; pl_d, pl_x, pl_ic = [], [], []
for i in range(252, P.N - H - 1, 5):
    d = P.dates[i]; uni = U2g.columns[U2g.loc[d]]; s = L.score_a(F, d, uni, mkt); os_ = OS.loc[d].reindex(uni)
    inn = uni[door(os_).values]; low = uni[(os_ < 40).values]
    f40, f20 = fwd(i, H), fwd(i, 20); u1 = U1.loc[d].values
    base = {k: np.nanmean(f40[u1 & (M == (k == "KOSPI"))]) for k in ("KOSPI", "KOSDAQ")}
    # 문 안 목록은 '문 안에서 다시 매긴 순위'(lv_e 와 같은 방식)
    si = L.score_a(F, d, inn, mkt); so = L.score_a(F, d, low, mkt)
    ra, xa = basket(s, f40, base); ri, xi = basket(si, f40, base); ro_, xo = basket(so, f40, base)
    allin = np.mean([np.nanmean(f40[[P.col[t] for t in inn if mkt[t] == k]]) for k in ("KOSPI", "KOSDAQ")]); alllow = np.mean([np.nanmean(f40[[P.col[t] for t in low if mkt[t] == k]]) for k in ("KOSPI", "KOSDAQ")])
    rows.append(dict(date=d, i=i, month=d[:6], coh=(i - 252) // H, cell=cell(k20.iloc[i]), n_in=len(inn), n_low=len(low), n_in_min=int(min((mkt[inn] == k).sum() for k in ("KOSPI", "KOSDAQ"))),
                     delta=ra - ri, xA=xa, xIn=xi, xLow=xo, ic_all=ic(s, f20), ic_in=ic(si, f20), ic_low=ic(so, f20), door_all=allin - alllow, base=np.mean(list(base.values()))))
    # 헛잡음: 같은 유니버스에서 고정 무작위 점수로 같은 셋
    ju = np.array([P.col[t] for t in uni]); ji = np.array([P.col[t] for t in inn]); dv = np.zeros(NPL); xv = np.zeros(NPL)
    for k in (True, False):
        a = ju[M[ju] == k]; b = ji[M[ji] == k]; ta = a[np.argsort(-PL[:, a], axis=1)[:, :10]]; tb = b[np.argsort(-PL[:, b], axis=1)[:, :10]]
        ya, yb = np.nanmean(f40[ta], axis=1), np.nanmean(f40[tb], axis=1); dv += (ya - yb) / 2; xv += (ya - base["KOSPI" if k else "KOSDAQ"]) / 2
    pl_d.append(dv); pl_x.append(xv)
    y = f20[ju]; ok = ~np.isnan(y); c = np.zeros(NPL)
    for k in (True, False):
        z = ok & (M[ju] == k); ry = stats.rankdata(y[z]); ry = (ry - ry.mean()) / ry.std(); rx = np.argsort(np.argsort(PL[:, ju[z]], axis=1), axis=1).astype(float)
        rx = (rx - rx.mean(1, keepdims=True)) / rx.std(1, keepdims=True); c += (rx * ry).mean(1) / 2
    pl_ic.append(c)
R = pd.DataFrame(rows); coh = R.coh.values


def tci(v, c=coh, lv=.95):
    v = np.asarray(v, float); m = ~np.isnan(v); g = pd.Series(v[m]).groupby(np.asarray(c)[m]).mean(); n = len(g)
    if n < 3:
        return dict(mean=float(np.nanmean(v)) if m.any() else None, n=int(m.sum()), coh=n, lo=None, hi=None)
    se = g.std(ddof=1) / np.sqrt(n); q = stats.t.ppf(.5 + lv / 2, n - 1)
    return dict(mean=float(np.nanmean(v)), coh_mean=float(g.mean()), n=int(m.sum()), coh=n, lo=float(g.mean() - q * se), hi=float(g.mean() + q * se), pos=float((v[m] > 0).mean()))


from lib import tenyr  # noqa: E402
tenyr.reset_rng(); out = dict(anchors=len(R), first=R.date.min(), last=R.date.max(), price_end=P.dates[-1], last_exit=P.dates[int(R.i.max()) + 1 + H], cohorts=int(R.coh.nunique()),
                              n_in_med=float(R.n_in.median()), n_low_med=float(R.n_low.median()), n_in_min=int(R.n_in_min.min()), thin_anchors=int((R.n_in_min < 10).sum()))
out["primary_delta"] = tci(R.delta); out["primary_delta"]["month_block"] = tenyr.block_ci(R.delta, R.month)
for k in ("xA", "xIn", "xLow"):
    out[k + "_net"] = tci(R[k] - COST)
for k in ("ic_all", "ic_in", "ic_low", "door_all", "base"):
    out[k] = tci(R[k])
half = R.date < R.date.iloc[len(R) // 2]
out["half"] = {n: {k: tci(R[k][z], coh[z]) for k in ("delta", "xA", "xIn", "ic_all")} for n, z in (("앞", half.values), ("뒤", ~half.values))}
out["cell"] = {c: dict(n=int((R.cell == c).sum()), coh=int(R.coh[R.cell == c].nunique()), delta=float(R.delta[R.cell == c].mean()), xA=float(R.xA[R.cell == c].mean() - COST), xIn=float(R.xIn[R.cell == c].mean() - COST)) for c in "ABCD" if (R.cell == c).any()}


def placebo(Z, center=None):
    Z = np.array(Z); mu = Z.mean(1, keepdims=True) if center else 0.0; E = Z - mu    # 문 자체의 평균 차는 빼고 잡음만 본다
    hit = [1 if (t := tci(E[:, j]))["lo"] > 0 or t["hi"] < 0 else 0 for j in range(E.shape[1])]
    return dict(false_rate=float(np.mean(hit)), sd=float(E.mean(0).std()))


out["placebo"] = dict(delta=placebo(pl_d, True), xA=placebo(pl_x, True), ic=placebo(pl_ic, True), n=NPL)
L.dump(out, "out_s4.json"); R.drop(columns=["i"]).to_csv(L.HERE / "out_s4_anchors.csv", index=False, encoding="utf-8", float_format="%.4f")
with open(L.HERE / "join_runs.log", "a", encoding="utf-8") as fh:
    fh.write(f"{pd.Timestamp.now():%Y-%m-%d %H:%M:%S} s4_returns 실행 · 신호일 {len(R)} · 마지막 파는 날 {out['last_exit']}\n")
import json  # noqa: E402
print(json.dumps(out, ensure_ascii=False, indent=0, default=str))
