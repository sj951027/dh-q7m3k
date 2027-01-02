# -*- coding: utf-8 -*-
"""A. 수급 앵커 가드를 과거 117일로 되돌려 본다 — 외부 호출 0회. 기준은 SPEC.md §A. 결과 out/anchor.json"""
import numpy as np
import pandas as pd

import common as C

NMAX, INTERVAL, RETRY = 500, .55, 3
NEW_DAY = ("KOSDAQ", "20261020")                                 # PR #22 §6 에 적힌 새 상장 첫날 누락
GATE = {"med": .01, "corr": .99, "sign": .02}                    # PR #22 SPEC ⑥


def load():
    mk = C.market_map()
    f = C.flows()
    if f.duplicated(["ticker", "date"]).any():
        raise ValueError("같은 종목·날짜 두 행")
    holes = sorted(f[f.ticker.map(mk).notna() & f[C.NEED].isna().any(axis=1)].date.unique())
    allf = f.assign(market=f.ticker.map(mk))
    ok = allf[allf[C.NEED].notna().all(axis=1) & allf.market.notna()].copy()
    o = C.prices("20260401", C.LAST).sort_values(["ticker", "date"])
    o["market"] = o.ticker.map(mk).fillna(o.market)
    o["shares"] = o.groupby("ticker").shares.ffill()
    o["shares"] = o.groupby("ticker").shares.bfill()
    o["tv"], o["cap"] = o.close * o.volume, o.close * o.shares
    return mk, allf, ok, o, holes


def not_full(allf, ok, o, mk, need=.99):
    """PR #22 full_days 와 같은 규칙(거래대금 99% · 시장을 모르는 새 종목) → 빠진 날과 까닭."""
    p = o[(o.volume > 0) & (o.date >= C.FLOW[0])]
    have = set(zip(ok.ticker, ok.date))
    got = np.array([k in have for k in zip(p.ticker, p.date)])
    g = p.assign(g=np.where(got, p.tv, 0)).groupby(["market", "date"])[["g", "tv"]].sum()
    cov = g.g / g.tv
    u = allf[allf.market.isna() & (allf.ticker.str.len() == 6)]
    u = set(u[(u[["person_net_val", "foreign_net_val", "inst_net_val"]].fillna(0) != 0).any(axis=1)].date)
    return {k: round(float(c), 4) for k, c in cov.items() if c < need or k[1] in u}


def cells(g, w, days):
    """코스닥 30칸(10구분 × 상대차 중앙·상관·부호) 중 기준을 못 넘은 것."""
    bad = []
    for i in C.MERGED:
        a, b = g[i].reindex(days), w[i].reindex(days)
        for n, v, fail in (("상대차 중앙", ((a - b).abs() / b.abs()).median(), lambda x: x > GATE["med"]), ("상관", np.corrcoef(a, b)[0, 1], lambda x: x < GATE["corr"]), ("부호", (np.sign(a) != np.sign(b)).mean(), lambda x: x > GATE["sign"])):
            if fail(v):
                bad.append(f"{i} {n}")
    return bad


def ranks(o, days):
    """날마다 전 거래일 기준 순위와 그날 거래 여부 · 새 상장. 반환 {(market, date): 표(ticker, cap_r, tv_r, new)}"""
    alld = sorted(o.date.unique())
    prev = dict(zip(alld[1:], alld))
    v = C.valuation("20260706", C.LAST)
    fv, fo = v.groupby("ticker").date.min(), o.groupby("ticker").date.min()
    newv = {(t, d) for t, d in fv.items() if d > "20260706"}
    newo = {(t, d) for t, d in fo.items() if d > alld[0]}
    vm = v.drop_duplicates("ticker", keep="last").set_index("ticker").market
    by = {k: x for k, x in o.groupby(["market", "date"])}
    traded = {d: set(x.ticker[x.volume > 0]) for d, x in o.groupby("date")}
    priced = {d: set(x.ticker) for d, x in o.groupby("date")}
    out = {}
    for d in days:
        for m in ("KOSPI", "KOSDAQ"):
            x = by[(m, prev[d])][["ticker", "cap", "tv"]].copy()
            x["cap_r"], x["tv_r"] = x.cap.rank(ascending=False, method="first"), x.tv.rank(ascending=False, method="first")
            x = x[x.ticker.isin(traded[d])]
            # 새 상장: 가치 표에 처음 나온 종목은 시세 표에 없어도(거래량을 몰라도) 앵커로 본다 — 시세 표에 있는데 거래가 없으면 뺀다
            new = {t for t, dd in newv if dd == d and vm.get(t) == m and not (t in priced[d] and t not in traded[d])}
            new |= {t for t, dd in newo if dd == d and t in traded[d] and t in set(by[(m, d)].ticker)}
            x["new"] = x.ticker.isin(new)
            add = pd.DataFrame({"ticker": sorted(new - set(x.ticker)), "new": True})
            out[(m, d)] = pd.concat([x[["ticker", "cap_r", "tv_r", "new"]], add], ignore_index=True)
    return out


def need_n(t, have, use):
    """그 시장·날을 잡는 데 필요한 가장 작은 N(0 = 새 상장만으로 잡힘, inf = 못 잡음)."""
    x = t[~t.ticker.isin(have)]
    if "new" in use and x.new.any():
        return 0
    r = [x[c].min() for c in ("cap_r", "tv_r") if c in use and len(x)]
    r = [v for v in r if pd.notna(v)]
    return float(min(r)) if r else float("inf")


def main():
    C.block_network()
    mk, allf, ok, o, holes = load()
    w, T = C.krx_market()
    g = C.split_sums(ok).reindex(w.index)
    days = sorted({d for _, d in w.index})
    nf = not_full(allf, ok, o, mk)
    truth = set(nf) | {NEW_DAY}
    have = ok.groupby(["market", "date"]).ticker.apply(set).to_dict()
    e10 = (g - w).abs().max(axis=1) / T
    R = {"days": len(days), "holes_days": holes, "truth": {f"{m} {d}": nf.get((m, d)) for m, d in sorted(truth)}}

    # 15칸 재현과 T-오차
    K = [d for d in days if d not in holes]
    gq, wq = g.loc["KOSDAQ"], w.loc["KOSDAQ"]
    R["cells_fail_first"] = {"days": len(K), "fail": cells(gq, wq, K)}
    left, drop = list(K), []
    while (bad := cells(gq, wq, left)):
        x = max(left, key=lambda d: e10[("KOSDAQ", d)])
        left.remove(x)
        drop.append([x, round(float(e10[("KOSDAQ", x)]) * 100, 3), len(bad)])
    R["truth_err"] = {"n": len(drop), "drop_order(날, 오차%, 빼기 전 미달 칸)": drop, "not_in_T": [x[0] for x in drop if ("KOSDAQ", x[0]) not in truth],
                      "T_not_needed": [d for m, d in sorted(truth) if m == "KOSDAQ" and d in K and d not in [x[0] for x in drop]]}

    # 최소 N
    rk = ranks(o, days)
    V = {"시총∪거래대금∪새상장": ("cap_r", "tv_r", "new"), "시총∪거래대금": ("cap_r", "tv_r"), "시총∪새상장": ("cap_r", "new"), "거래대금∪새상장": ("tv_r", "new"), "새상장만": ("new",)}
    nn = {v: {k: need_n(rk[k], have.get(k, set()), use) for k in rk} for v, use in V.items()}
    R["min_n"] = {}
    for v, x in nn.items():
        need = {k: x[k] for k in truth}
        m = max(need.values())
        R["min_n"][v] = {"N": m if np.isfinite(m) else None, "KOSPI": max(a for (q, _), a in need.items() if q == "KOSPI"), "KOSDAQ": max(a for (q, _), a in need.items() if q == "KOSDAQ"),
                         "never": [" ".join(k) for k, a in sorted(need.items()) if not np.isfinite(a)]}
    X = nn["시총∪거래대금∪새상장"]
    R["need_by_day"] = {" ".join(k): X[k] for k in sorted(truth)}
    size = lambda N, k: int(((rk[k].cap_r <= N) | (rk[k].tv_r <= N) | rk[k].new).sum())
    def row(N):
        caught = {k for k in X if X[k] <= N}
        miss = lambda k: int((((rk[k].cap_r <= N) | (rk[k].tv_r <= N) | rk[k].new) & ~rk[k].ticker.isin(have.get(k, set()))).sum())
        per_day = [sum(size(N, (m, d)) for m in ("KOSPI", "KOSDAQ")) for d in days]
        rt = [sum(miss((m, d)) for m in ("KOSPI", "KOSDAQ")) for d in days]
        un = [k for k in X if k not in caught]
        return {"N": N, "missed": len(truth - caught), "missed_days": [" ".join(k) for k in sorted(truth - caught)][:12], "false_alarm": len(caught - truth), "false_days": [" ".join(k) for k in sorted(caught - truth)][:60],
                "uncaught_max_err_pct": round(float(max(e10[k] for k in un)) * 100, 3), "uncaught_max_err_억": round(float(max((g - w).abs().max(axis=1)[k] for k in un)) / 1e8, 1),
                "anchors_mean": round(float(np.mean(per_day)), 1), "anchors_max": max(per_day), "standalone_sec": round(max(per_day) * INTERVAL), "retry_calls_max_day": max(rt) * RETRY, "retry_days": sum(r > 0 for r in rt),
                "missing_anchor_median_on_truth": float(np.median([miss(k) for k in truth]))}
    N0 = R["min_n"]["시총∪거래대금∪새상장"]["N"]
    grid = sorted({1, 5, 10, 20, 30, 50, 75, 100, 150, 200, 300, 500} | ({int(N0), int(N0) - 1} if N0 and N0 > 1 else set()))
    R["curve"] = [row(N) for N in grid]
    R["min_n_grid_note"] = "N 은 날마다 필요한 최소 순위의 최대라 1~무한 전부를 본 것과 같다"

    # 사건 묶음(거래일로 이어진 날) → 하나 빼고 고르기
    ix = {d: i for i, d in enumerate(days)}
    blocks = []
    for m, d in sorted(truth, key=lambda k: (k[0], k[1])):
        if blocks and blocks[-1][-1][0] == m and ix[d] - ix[blocks[-1][-1][1]] <= 1:
            blocks[-1].append((m, d))
        else:
            blocks.append([(m, d)])
    R["blocks"] = []
    for b in blocks:
        n = max(X[k] for k in truth if k not in b)
        R["blocks"].append({"block": f"{b[0][0]} {b[0][1]}~{b[-1][1]}", "days": len(b), "need": max(X[k] for k in b), "N_from_others": n, "missed_if_held_out": sum(X[k] > n for k in b)})

    # 주입 시험
    rng = np.random.default_rng(20270102)
    clean = [k for k in X if k not in truth]
    fm = {k: x.set_index("ticker")[C.VAL] for k, x in ok.groupby(["market", "date"])}
    inj = []
    for N in [n for n in grid if n in (10, 20, 30, 50, 100, 150, 300) or n == N0]:
        one, p1, p5, und = [], [], [], []
        for k in clean:
            a = set(rk[k].ticker[(rk[k].cap_r <= N) | (rk[k].tv_r <= N) | rk[k].new])
            t = fm[k]
            non = t[~t.index.isin(a)]
            one.append((float(non.abs().to_numpy().max()) * 1e6 / T[k], k, float(non.abs().to_numpy().max()) / 100))
            names = t.index.to_numpy()
            isa = np.isin(names, list(a))
            for frac, box in ((.01, p1), (.05, p5)):
                for _ in range(20):
                    pick = rng.choice(len(names), max(1, int(round(len(names) * frac))), replace=False)
                    hit = bool(isa[pick].any())
                    box.append(hit)
                    if not hit:
                        und.append(float(np.abs(t.to_numpy()[pick].sum(axis=0)).max()) * 1e6 / T[k])
        worst = max(one)
        inj.append({"N": N, "single_worst_pct": round(worst[0] * 100, 3), "single_worst_억": round(worst[2], 1), "single_worst_day": " ".join(worst[1]), "detect_1pct_missing": round(float(np.mean(p1)), 4), "detect_5pct_missing": round(float(np.mean(p5)), 4),
                    "undetected_err_pct_max": round(max(und) * 100, 3) if und else None, "undetected_n": len(und)})
    R["inject"] = inj

    # F5: 개인·외국인·기관계 차이(억)
    inst = ["금융투자", "보험", "투신", "사모", "은행", "기타금융", "연기금"]
    three = lambda z: pd.DataFrame({"개인": z["개인"], "외국인": z[FOREIGN_], "기관계": z[inst].sum(axis=1)})
    d3 = ((three(g) - three(w)).abs().max(axis=1) / 1e8)
    R["f5"] = {}
    for m in ("KOSPI", "KOSDAQ"):
        s = d3.loc[m]
        tr = [d for q, d in truth if q == m]
        cl = s.drop(tr)
        th = float(cl.max())
        srt = cl.sort_values()
        R["f5"][m] = {"threshold_억": round(th, 1), "threshold_day": cl.idxmax(), "clean_p50": round(float(cl.median()), 2), "clean_p95": round(float(cl.quantile(.95)), 1), "clean_top5": [[d, round(float(x), 1)] for d, x in srt.tail(5)[::-1].items()],
                      "truth_days": len(tr), "missed": [[d, None if pd.isna(s[d]) else round(float(s[d]), 1)] for d in sorted(tr) if not (pd.isna(s[d]) or s[d] > th)], "truth_min_억": round(float(s[tr].min()), 1), "loo_false_alarm": int((cl > [cl.drop(d).max() for d in cl.index]).sum()), "clean_days": len(cl)}

    # ---- 잠근 뒤 더한 참고(SPEC 밖 · 결과를 본 뒤) ----
    P = {}
    seen = ok.groupby("ticker").date.min()
    grid2 = (34, 50, 75, 100, 130, 140, 150, 200)
    e1 = (g - w).abs().max(axis=1)
    # ① 새 상장 종목을 첫 수급 행이 들어올 때까지 앵커로 둔다
    born = {(t, m, d) for (m, d), x in rk.items() for t in x.ticker[x.new]}
    wait = {(m, e) for t, m, d in born for e in days if d <= e < seen.get(t, "99999999") and e > d}
    P["new_until_first_row"] = {"extra_days_caught": sorted(" ".join(k) + f" 오차 {e1[k] / 1e8:.1f}억 {'T' if k in truth else ''}".rstrip() for k in wait)}
    # 10/21(0158S0 둘째 날)까지 잡아야 한다면 — 첫날 규칙 / 첫 행까지 규칙
    t34 = truth | {("KOSDAQ", "20261021")}
    Y = {k: (0 if k in wait else X[k]) for k in X}
    P["with_1021"] = {"must": len(t34), "N_first_day_rule": None if max(X[k] for k in t34) == float("inf") else max(X[k] for k in t34), "N_until_first_row": max(Y[k] for k in t34), "N_by_market": {m: max(Y[k] for k in t34 if k[0] == m) for m in ("KOSPI", "KOSDAQ")}}
    ev = {k for k in truth if "20260630" <= k[1] <= "20260730"}
    P["july_event"] = {"days": len(ev), "fail_cells_without_it": len(cells(gq, wq, [d for d in K if ("KOSDAQ", d) not in ev])), "fail_cells_without_others": len(cells(gq, wq, [d for d in K if ("KOSDAQ", d) not in truth - ev]))}
    # ② 온전한 날 한 종목이 빠졌을 때의 최대 오차 — 전 거래일 순위만 / 그날 거래대금 순위도 함께
    today = o[o.volume > 0].assign(r=lambda x: x.groupby(["market", "date"]).tv.rank(ascending=False, method="first")).set_index(["market", "date", "ticker"]).r
    box = []
    for k in clean:
        a = rk[k].set_index("ticker")
        r = a[["cap_r", "tv_r"]].min(axis=1).where(~a.new, 0)
        s = fm[k].abs().max(axis=1)
        box.append(pd.DataFrame({"pct": s * 1e8 / T[k], "eok": s / 100, "r": r.reindex(s.index).fillna(np.inf), "t": today.loc[k].reindex(s.index).fillna(np.inf), "k": " ".join(k)}))
    D = pd.concat(box)
    P["single_drop"] = []
    for n in grid2:
        a, b = D[D.r > n], D[(D.r > n) & (D.t > n)]
        i, j = a.pct.to_numpy().argmax(), b.pct.to_numpy().argmax()
        P["single_drop"].append({"N": n, "prev_day": [round(float(a.pct.iloc[i]), 3), round(float(a.eok.iloc[i]), 1), a.k.iloc[i], a.index[i]], "plus_same_day": [round(float(b.pct.iloc[j]), 3), round(float(b.eok.iloc[j]), 1), b.k.iloc[j], b.index[j]]})
    # ③ F5 문턱을 구멍 난 기간(~7/30) 뒤의 온전한 날에서만 정하면
    P["f5_after_0731"] = {}
    for m in ("KOSPI", "KOSDAQ"):
        s = d3.loc[m]
        cl = s[[d for d in s.index if (m, d) not in truth]]
        late = cl[cl.index >= "20260731"]
        late = late.drop("20261021", errors="ignore") if m == "KOSDAQ" else late
        th = float(late.max())
        P["f5_after_0731"][m] = {"threshold_억": round(th, 2), "days": len(late), "missed": [d for q, d in sorted(truth) if q == m and not (pd.isna(s[d]) or s[d] > th)], "alarms_before_0731_on_clean": int((cl[cl.index < "20260731"] > th).sum()), "clean_before_0731": int((cl.index < "20260731").sum())}
    R["posthoc"] = P
    C.save("anchor.json", R)
    return R


FOREIGN_ = C.FOREIGN
if __name__ == "__main__":
    import json
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(main(), ensure_ascii=False, default=str)[:12000])
