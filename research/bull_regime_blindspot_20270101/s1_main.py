# -*- coding: utf-8 -*-
"""본계산. 쓰는 법: s1_main.py <KOSPI|KOSDAQ> <count|cells|sens>   (시장 × 단계를 나란히 돌려도 된다 · sens 는 cells 뒤에)
count = 국면별 신호일 수·칸 종목 수(수익은 안 읽는다) · cells = 눈금 + 분해표 + 계단 · sens = 감도."""
import json
import sys
import time
import warnings
from concurrent.futures import ThreadPoolExecutor

import lib_bull as B
import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=RuntimeWarning, message="Mean of empty slice|All-NaN slice encountered")
FR = ("동일가중", "지수")                                                  # 견주는 자 둘: 동일가중 시장 대비 · 어림 시총가중(=지수) 대비


class Mk:
    def __init__(s, mk):
        z = np.load(B.CACHE / f"{mk}.npz", allow_pickle=True); s.mk = mk; s.z = {k: z[k] for k in z.files}; s.dates = s.z["dates"].astype(str); s.v = s.z["index"].astype(float)
        s.axes = {"시가총액": ("size", B.SIZE), "변동성": ("volb", B.Q5), "거래대금": ("amtb", B.Q5), "업종": ("secb", tuple(s.z["secnames"]))}
        s.ph, s.ep, s.rt, s.r20, s.bulls = B.phases(s.v); n = len(s.dates); s.grid = np.arange(B.START, n - B.H - 1, B.STEP)
        s.corr = {str(a): float(b) for a, b in zip(s.z["corr_y"], s.z["corr_v"])}; s.capok = np.array([s.corr[d[:4]] >= B.CORR for d in s.dates])

    def weights(s, i, n=10, u=None):
        """주 목록(반반) · v30 대리 · lv_e 대리 비중. u 밖 종목은 빼고 남은 것끼리 같은 비중. 5종목이 안 되는 목록은 빈칸."""
        u = s.z["u"][i] if u is None else u; o = {}
        for k in ("v30", "lve"):
            T = s.z["T_" + k][i, :n]; w = np.zeros(u.shape); r, c = np.nonzero(T >= 0); w[r, T[r, c]] = 1.0; w *= u; t = w.sum(1, keepdims=True); o[k] = np.where(t >= 5, w / np.where(t > 0, t, 1), np.nan)
        o["mix"] = (o["v30"] + o["lve"]) / 2; return o


def phase_masks(M, i):
    o = {p: M.ph[i] == p for p in B.PH}; o["확인 뒤 전체(중기+과열)"] = o["중기"] | o["과열"]; rt = B.phases(M.v, B.UP, False)[2][i]; o["그때 알 수 있는 상태"] = rt >= 0
    o["꺾임(고점 뒤~−20% 전)"] = (M.rt[i] >= 0) & (M.ep[i] < 0); return o


def prep(M, i, h=B.H, drop=None):
    x = M.z[f"g{h}"][i]; u = M.z["u"][i] & np.isfinite(x); u = u & ~drop[i] if drop is not None else u; return np.nan_to_num(x), u, np.where(u, np.nan_to_num(M.z["cap"][i]), 0.0)


def decompose(M, i, axis, fr, h=B.H, topn=10, drop=None, which="mix"):
    """신호일마다 칸별 표. 목록이 없는 날과 시총 어림을 못 믿는 해(시총 축·지수 자)는 통째로 빈칸."""
    key, names = M.axes[axis]; x, u, cap = prep(M, i, h, drop); w = M.weights(i, topn, u)[which]; ok = np.isfinite(w).all(1)
    if fr == "지수" or axis == "시가총액":
        ok = ok & M.capok[i]
    lab = np.where(u, M.z[key][i], -1); k = len(names); R = dict(zip(("wu", "wl", "exc", "al", "se"), B.brinson(lab, x, cap if fr == "지수" else u * 1.0, np.nan_to_num(w), k)))
    R["cnt"] = np.stack([(lab == j).sum(1) for j in range(k)], 1).astype(float); T = np.where(np.nan_to_num(w) > 0, lab, -1); R["pick"] = np.stack([(T == j).sum(1) for j in range(k)], 1).astype(float)
    for v in R.values():
        v[~ok] = np.nan
    R.update(names=names, ok=ok, T=T, lab=lab); return R


def fake_sizes_ok(lab, c):
    return all((np.bincount(a[a >= 0], minlength=len(b)) == b).all() for a, b in zip(lab, c))


def calibrate(M, i, masks, q, fr):
    """날마다 칸 크기는 그대로 두고 종목만 뒤섞은 가짜 칸(종목 순서는 전 기간 같다) → 구간이 0 을 벗어나는 비율이 5% 이하가 되는 폭 배수, 가짜 라벨 비율."""
    x, u, cap = prep(M, i); wt = cap if fr == "지수" else u * 1.0; g = np.random.default_rng(B.SEED)
    LAB = {ax: np.where(u, M.z[M.axes[ax][0]][i], -1) for ax in B.AXES}; CNT = {ax: np.stack([(LAB[ax] == j).sum(1) for j in range(len(M.axes[ax][1]))], 1) for ax in B.AXES}; off = np.arange(len(i))[:, None] * 100000; ps = [g.permutation(x.shape[1]) for _ in range(B.NPERM)]

    def one(r):
        ax = B.AXES[r % 4]; k = len(M.axes[ax][1]); p = ps[r]; c = CNT[ax]; up = u[:, p]; rk = np.cumsum(up, 1) - 1; lab = np.full(u.shape, -1, np.int64)
        j = np.searchsorted((np.cumsum(c, 1) + off).ravel(), (rk + off).ravel(), "right").reshape(rk.shape) - np.arange(len(i))[:, None] * k; lab[:, p] = np.where(up, j, -1); assert r > 3 or fake_sizes_ok(lab, c)
        a, ru = B.binmean(lab, x, wt, k); e = ru - np.nansum(a * np.nan_to_num(ru), 1, keepdims=True); e[~(M.capok[i] if fr == "지수" else np.ones(len(i), bool))] = np.nan; return e[:, c.mean(0) >= 5]
    with ThreadPoolExecutor(5) as ex:
        E = list(ex.map(one, range(B.NPERM)))
    E = np.hstack(E); out = {}
    for ph, m in masks.items():
        mu, lo, hi = B.ci(E[m], q[m]); f = next((k for k in np.arange(1, 4.01, .1) if np.mean((mu - k * (mu - lo) > 0) | (mu + k * (hi - mu) < 0)) <= .05), 4.0); out[ph] = dict(폭배수=round(float(f), 1), 맞추기전헛잡음=float(np.mean((lo > 0) | (hi < 0))))
        if ph in B.LABELED:
            P = B.shift_p(E, m); ep = episodes(M, i, m, E); L = [B.label(.1, mu[j], mu[j] - f * (mu[j] - lo[j]), P[j], ep(j), 9) for j in range(E.shape[1])]
            out[ph].update(가짜확인=float(np.mean([a == "빈틈 확인" for a in L])), 가짜기움=float(np.mean([a == "빈틈 기움" for a in L])), 가짜칸=E.shape[1])
    return out


def episodes(M, i, m, X):
    """상승장별 (값이 있는 신호일 수, 평균)."""
    K = [m & (M.ep[i] == b) for b in range(len(M.bulls))]
    return lambda j: [(int(np.isfinite(X[k, j]).sum()), float(np.nanmean(X[k, j])) if np.isfinite(X[k, j]).any() else np.nan) for k in K]


def table(M, i, masks, q, cal, axis, fr):
    D = decompose(M, i, axis, fr); O = {n: decompose(M, i, axis, fr, which=w) for n, w in (("v30", "v30"), ("lv_e", "lve"))}; rows = []; base = D["exc"][masks["그 밖"]]
    for ph, m in masks.items():
        m = m & D["ok"]; f = cal[ph]["폭배수"]; e, lo, hi = B.ci(D["exc"][m], q[m], f); al, alo, ahi = B.ci(D["al"][m], q[m], f); P = B.shift_p(D["exc"], m); wu, wl = np.nanmean(D["wu"][m], 0), np.nanmean(D["wl"][m], 0); ep = episodes(M, i, m, D["exc"]); epr = episodes(M, i, m, D["wl"])
        for j, nm in enumerate(D["names"]):
            n = np.nanmean(D["cnt"][m, j]); rt = wl[j] / wu[j] if wu[j] > 0 else np.nan; E = ep(j); pk = D["T"][m] == j; eq = [x for c, x in E if c >= B.MINEP]
            rows.append(dict(시장=M.mk, 자=fr, 국면=ph, 축=axis, 칸=nm, 신호일=int(m.sum()), 종목수=n, 뽑힌횟수=int(pk.sum()), 뽑힌종목=int(pk.any(0).sum()), 시장비중=wu[j] * 100, 목록비중=wl[j] * 100, 배율=rt, **{f"{k}배율": float(np.nanmean(o["wl"][m & o["ok"], j]) / wu[j]) if wu[j] > 0 else np.nan for k, o in O.items()},
                             칸초과=e[j] * 100, 하단=lo[j] * 100, 상단=hi[j] * 100, 날짜밀기p=P[j], 장고른평균=np.mean(eq) * 100 if eq else np.nan, 그밖초과=np.nanmean(base[:, j]) * 100, 배분몫=al[j] * 100, 배분하단=alo[j] * 100, 배분상단=ahi[j] * 100, 고르기몫=np.nanmean(D["se"][m, j]) * 100,
                             **{f"장{b + 1}": x * 100 for b, (c, x) in enumerate(E)}, **{f"장{b + 1}일": c for b, (c, x) in enumerate(E)}, 라벨="" if nm in B.NOLABEL or ph not in B.LABELED else B.label(rt, e[j], lo[j], P[j], E, n)))
    return rows


def ladder(M, i, masks, q, cal):
    """지수 → U → 금융 뺀 U → 후보 문 → 상위 10."""
    x, u, cap = prep(M, i); av = lambda w: (x * w).sum(1) / np.where(w.sum(1) > 0, w.sum(1), np.nan); W = M.weights(i, 10, u)
    R = {"지수": M.v[i + B.H + 1] / M.v[i + 1] - 1, "시장 시총가중(어림)": np.where(M.capok[i], av(cap), np.nan), "시장 동일가중": av(u * 1.0), "금융 뺀 시장": av((u & M.z["clean"]) * 1.0), "금융만": av((u & ~M.z["clean"]) * 1.0)}
    for k, n in (("v30", "v30 대리"), ("lve", "lv_e 대리")):
        R[n + " 후보"] = av((u & M.z["P_" + k][i]) * 1.0); R[n + " 상위10"] = np.where(np.isfinite(W[k]).all(1), (x * np.nan_to_num(W[k])).sum(1), np.nan)
    R["주 목록"] = (R["v30 대리 상위10"] + R["lv_e 대리 상위10"]) / 2; A = np.stack(list(R.values()), 1); K = list(R); o = {}
    G = {"주 목록 − 지수": ("주 목록", "지수"), "① 시장 동일가중 − 지수(큰 회사 쏠림)": ("시장 동일가중", "지수"), "② 금융 빼기": ("금융 뺀 시장", "시장 동일가중"), **{f"{n} {a}": (f"{n} {b}", c) for n in ("v30 대리", "lv_e 대리") for a, b, c in (("③ 문", "후보", "금융 뺀 시장"), ("④ 고르기", "상위10", f"{n} 후보"), ("− 시장 동일가중", "상위10", "시장 동일가중"), ("− 지수", "상위10", "지수"))}, "주 목록 − 시장 동일가중": ("주 목록", "시장 동일가중")}
    Dm = np.stack([A[:, K.index(a)] - A[:, K.index(b)] for a, b in G.values()], 1)
    for ph, m in masks.items():
        e, lo, hi = B.ci(Dm[m], q[m], cal[ph]["폭배수"]); E = episodes(M, i, m, Dm)
        o[ph] = dict(신호일=int(m.sum()), 평균={k: v * 100 for k, v in zip(K, np.nanmean(A[m], 0))}, 차이={k: dict(값=e[j] * 100, 하단=lo[j] * 100, 상단=hi[j] * 100, 날짜밀기p_아래=float(B.shift_p(-Dm[:, [j]], m)[0]), 상승장별=[x * 100 for c, x in E(j)]) for j, k in enumerate(G)})
    return o


def cells(M):
    i = M.grid; q = B.quarters(M.dates[i]); masks = phase_masks(M, i); rows = []; cal = {}
    for fr in FR:
        cal[fr] = calibrate(M, i, masks, q, fr)
        for ax in B.AXES:
            rows += table(M, i, masks, q, cal[fr], ax, fr)
    d = pd.DataFrame(rows); d.round(3).to_csv(B.HERE / f"out_{M.mk}_cells.csv", index=False, encoding="utf-8-sig", lineterminator="\n")
    luck = {f"{fr}·{ph}": dict(빈칸수=int(n), 우연히붙을확인=n * cal[fr][ph]["가짜확인"], 우연히붙을기움=n * cal[fr][ph]["가짜기움"]) for fr in FR for ph in B.LABELED for n in [((d.자 == fr) & (d.국면 == ph) & (d.배율 <= .5) & (d.종목수 >= 5) & ~d.칸.isin(B.NOLABEL)).sum()]}
    B.dump(dict(상승장=[dict(저점=M.dates[a], 확인=M.dates[c], 고점=M.dates[h], 끝=M.dates[e], 상승률=g * 100) for a, c, h, e, g in M.bulls], 첫신호=M.dates[i[0]], 끝신호=M.dates[i[-1]], 마지막파는날=M.dates[i[-1] + B.H + 1], 시총상관=M.corr, 시총못믿는해=[y for y, v in M.corr.items() if v < B.CORR], 눈금=cal, 우연라벨=luck, 계단=ladder(M, i, masks, q, cal["동일가중"])), f"out_{M.mk}.json")


def sens(M):
    """감도 — 주 국면 = 확인 뒤 전체(중기+과열 합)."""
    i = M.grid; q = B.quarters(M.dates[i]); masks = phase_masks(M, i); hot = masks["확인 뒤 전체(중기+과열)"]; s2 = B.phases(M.v, B.UP)[0][i]; end = np.array([M.bulls[e][2] if e >= 0 else -1 for e in M.ep[i]]); o = []
    cal = json.loads((B.HERE / f"out_{M.mk}.json").read_text(encoding="utf-8"))["눈금"]; dl = np.broadcast_to(M.z["dl"].astype(bool), M.z["u"].shape)
    S = {"주": (hot, {}), "S1 그때 알 수 있는 상태": (masks["그때 알 수 있는 상태"], {}), "S2 작은 상승장도": ((s2 == "중기") | (s2 == "과열"), {}), "S3 소급 수정 칸 뺌": (hot, dict(drop=M.z["adj"])), "S4 고점 전에 끝": (hot & (i + 1 + B.H <= end), {}), "S5 보유 20일": (hot, dict(h=20)), "S6 상위 20": (hot, dict(topn=20)), "S7 폐지 종목 뺌": (hot, dict(drop=dl))}
    for fr in FR:
        for ax in B.AXES:
            for nm, (m, kw) in S.items():
                D = decompose(M, i, ax, fr, **kw); m = m & D["ok"]; e, lo, hi = B.ci(D["exc"][m], q[m], cal[fr]["확인 뒤 전체(중기+과열)"]["폭배수"]); wu, wl = np.nanmean(D["wu"][m], 0), np.nanmean(D["wl"][m], 0)
                o += [dict(시장=M.mk, 자=fr, 축=ax, 감도=nm, 칸=c, 신호일=int(m.sum()), 배율=wl[j] / wu[j] if wu[j] > 0 else np.nan, 칸초과=e[j] * 100, 하단=lo[j] * 100, 상단=hi[j] * 100) for j, c in enumerate(D["names"])]
    pd.DataFrame(o).round(3).to_csv(B.HERE / f"out_{M.mk}_sens.csv", index=False, encoding="utf-8-sig", lineterminator="\n")


def count(M):
    i = M.grid; masks = phase_masks(M, i); W = M.weights(i); ma = pd.Series(M.v).rolling(20).mean().values; amt = M.z["amt"][i]; u = M.z["u"][i]; o = [f"== {M.mk}"]
    o += [f"상승장 {[(M.dates[a], M.dates[c], M.dates[h], M.dates[e], round(g * 100)) for a, c, h, e, g in M.bulls]}".replace("np.str_", ""), f"신호일 {len(i)} {M.dates[i[0]]}~{M.dates[i[-1]]} · 시총 못 믿는 해 {[y for y, v in M.corr.items() if v < B.CORR]} · 목록 못 채운 날 {int((~np.isfinite(W['mix']).all(1)).sum())} · 시장 종목 중앙 {np.median(u.sum(1)):.0f} · 40일 오류 칸 {int(M.z['hit40'][i].sum())} · 소급 수정 칸 {M.z['adj'][i][u].mean():.3f}"]
    o += [f"{p}: {int(m.sum())}일 · 상승장별 {[int((m & (M.ep[i] == b)).sum()) for b in range(len(M.bulls))]} · 20일선 위 {(M.v[i][m] > ma[i][m]).mean():.2f} · D칸 {(M.r20[i][m] > .05).mean():.2f}" for p, m in masks.items()]
    o += [f"거래대금 5분위별 5억 미만 비율 {[round(float((amt[M.z['amtb'][i] == j] < 5e8).mean()), 2) for j in range(5)]}"]; print("\n".join(o))


if __name__ == "__main__":
    t0 = time.time(); M = Mk(sys.argv[1]); dict(count=count, cells=cells, sens=sens)[sys.argv[2]](M); print(sys.argv[1:], f"{time.time() - t0:.0f}s")
