# -*- coding: utf-8 -*-
"""결과를 본 뒤에 더한 점검(라벨에 안 씀): ① 배분·고르기 합 ② 코스피 상위 10 칸에서 삼성전자·SK하이닉스를 빼면 ③ 그때 알 수 있는 상태에서 40일 값의 흔들림 → 필요한 표본 수
④ 목록 − 시장에서 두 종목을 직접 뺀 값 ⑤ 신호일 격자 시작을 0~4일 밀었을 때 S1 비율 ⑥ 후보 문과 고르기(두 대리 평균 · 같은 날끼리) ⑦ 축 둘을 겹친 배분 몫 ⑧ K18 정의와 겹침. out_extra.json"""
import lib_bull as B
import numpy as np
from s1_main import Mk, decompose, episodes, phase_masks, prep


def main():
    out = {}
    for mk in B.MK:
        M = Mk(mk); i = M.grid; masks = phase_masks(M, i); o = out[mk] = {}
        o["배분·고르기 합(%p)"] = {ph: {f"{fr}·{ax}": [round(float(np.nanmean(np.nansum(D[k][masks[ph] & D["ok"]], 1)) * 100), 2) for k in ("al", "se")] for fr in ("동일가중", "지수") for ax in B.AXES for D in [decompose(M, i, ax, fr)]} for ph in ("초기", "중기", "과열", "확인 뒤 전체(중기+과열)")}
        D = decompose(M, i, "시가총액", "지수"); x, u, cap = prep(M, i); e = D["exc"][:, 0]; tick = M.z["tick"].astype(str); rt = masks["그때 알 수 있는 상태"] & D["ok"]
        o["지수 안 상위 10 비중(%)"] = {ph: round(float(np.nanmean(D["wu"][m & D["ok"], 0]) * 100), 1) for ph, m in masks.items()}
        big = D["lab"] == 0; o["상위 10 에 든 적 있는 종목 수(확인 뒤 전체)"] = int(big[masks["확인 뒤 전체(중기+과열)"] & D["ok"]].any(0).sum())
        if mk == "KOSPI":
            two = np.isin(tick, ("005930", "000660")); w = lambda m: (x * cap * m).sum(1) / np.where((cap * m).sum(1) > 0, (cap * m).sum(1), np.nan); E = np.stack([w(big) - w(u), w(big & ~two) - w(u & ~two), w(big & ~two) - w(u)], 1)
            for ph in ("중기", "과열", "확인 뒤 전체(중기+과열)", "그때 알 수 있는 상태"):
                f = episodes(M, i, masks[ph], E); o[f"상위 10 칸 초과 · {ph} [전부 | 둘을 시장에서도 뺌 | 둘만 칸에서 뺌]"] = [dict(평균=round(float(np.nanmean(E[masks[ph], j]) * 100), 2), 상승장별=[round(v * 100, 2) for c, v in f(j)]) for j in range(3)]
        b = []; k = 0; idx = np.flatnonzero(rt)                                         # 겹치지 않는 40거래일(신호일 8칸) 값
        while k < len(idx):
            b.append(e[idx[k]]); k = int(np.searchsorted(idx, idx[k] + 8))
        b = np.array(b); sd = b.std(ddof=1); m = float(np.nanmean(e[rt])); o["필요 표본"] = dict(겹치지않는40일창=len(b), 평균=m * 100, 표준편차=sd * 100, 필요창수={f"참 효과 {d * 100:.1f}%p": int(np.ceil(7.85 * (sd / d) ** 2)) for d in (.01, .02, .03)}, 상승장수=len(set(B.phases(M.v, B.UP, False)[2][i][rt])), 전체신호일중비율=round(float(rt.mean()), 2))
        hot = masks["확인 뒤 전체(중기+과열)"]; W = M.weights(i, 10, u); av = lambda w: (x * w).sum(1) / np.where(w.sum(1) > 0, w.sum(1), np.nan); lst = np.where(np.isfinite(W["mix"]).all(1), (x * np.nan_to_num(W["mix"])).sum(1), np.nan); ew = av(u * 1.0); cl = av((u & M.z["clean"]) * 1.0)
        ro = lambda X, m: [dict(평균=round(float(np.nanmean(X[m, j]) * 100), 2), 상승장별=[round(v * 100, 2) for c, v in episodes(M, i, m, X)(j)]) for j in range(X.shape[1])]
        if mk == "KOSPI":
            w2 = cap * ~two; cm, c2 = av(cap), av(w2); o["④ 확인 뒤 [목록−시장 | 목록−둘 뺀 시장 | 보통 종목−둘 뺀 시장 | 목록−보통 종목 | 목록 자체 | 보통 종목 | 시장]"] = ro(np.stack([lst - cm, lst - c2, ew - c2, lst - ew, lst, ew, cm], 1), hot)
            o["④ ④번을 뺀 확인 뒤 목록−지수"] = round(float(np.nanmean((lst - (M.v[i + B.H + 1] / M.v[i + 1] - 1))[hot & (M.ep[i] != len(M.bulls) - 1)]) * 100), 2); g0 = M.grid; res = []
            for s0 in range(5):
                k = np.arange(B.START + s0, len(M.dates) - B.H - 1, B.STEP); mm = phase_masks(M, k); a = {ax: decompose(M, k, ax, "지수")["exc"][:, j] for ax, j in (("시가총액", 0), ("거래대금", 4))}; res.append({ax: round(float(np.nanmean(v[mm["그때 알 수 있는 상태"]]) / np.nanmean(v[mm["확인 뒤 전체(중기+과열)"]])), 3) for ax, v in a.items()})
            o["⑤ 격자 시작별 S1÷주"] = res; o["⑤ 겹친 신호일"] = [int((rt & hot).sum()), int(rt.sum())]
        P = {k: av((u & M.z["P_" + k][i]) * 1.0) for k in ("v30", "lve")}; gate = (P["v30"] + P["lve"]) / 2; ok = np.isfinite(lst) & np.isfinite(gate)
        o["⑥ [금융 빼기 | 문 | 고르기 | 합]"] = {ph: [round(float(v[m & ok].mean() * 100), 2) for v in (cl - ew, gate - cl, lst - gate, lst - ew)] for ph, m in masks.items()}
        o["⑦ 확인 뒤 [배분, 고르기]"] = {}
        for a, b in (("시가총액", "변동성"), ("거래대금", "변동성"), ("업종", "변동성")):
            ka, kb = M.axes[a][0], M.axes[b][0]; n2 = len(M.axes[b][1]); L = np.where(u, M.z[ka][i].astype(int) * n2 + M.z[kb][i], -1); wl = np.nan_to_num(W["mix"])
            for fr, wt in (("동일가중", u * 1.0), ("지수", cap)):
                _, _, _, al, se = B.brinson(L, x, wt, wl, len(M.axes[a][1]) * n2); m = hot & np.isfinite(lst) & (M.capok[i] if fr == "지수" or a == "시가총액" else True); o["⑦ 확인 뒤 [배분, 고르기]"][f"{fr}·{a}×{b}"] = [round(float(np.nansum(v[m], 1).mean() * 100), 2) for v in (al, se)]
        ma = B.pd.Series(M.v).rolling(20).mean().values; o["⑧ 20일선 위 비율"] = {ph: round(float((M.v[i][m] > ma[i][m]).mean()), 2) for ph, m in masks.items()}
    B.dump(out, "out_extra.json"); print({m: {k: v for k, v in o.items() if k[0] in "④⑤⑥⑦⑧"} for m, o in out.items()})


if __name__ == "__main__":
    main()
