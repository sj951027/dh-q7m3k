# -*- coding: utf-8 -*-
"""사후 확인 — 본계산과 검토를 본 뒤에 붙인 계산이다. 라벨을 바꾸는 근거로 쓰지 않는다. 쓰는 법: s2_post.py
① 시작 날을 8가지 → 40가지 전부 ② '깊은 선에서만 한 번' 물타기(−15 · −20 · −25%) ③ 상시 상한을 주 규칙으로 읽었을 때 ④ 분할 이득 가운데 비용 몫."""
import sys
sys.dont_write_bytecode = True
import itertools
import json
import pickle
import time
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import numpy as np
import pandas as pd

import lib_ps as P
import s1_main as M

LISTS = M.JUDGE + ("mom_a",)


def grid():
    G0 = M.grid(); keep = {k for k, v in G0.items() if v[4]}; keep |= {k.rsplit(" n", 1)[0] + f" n{n}" for k in list(keep) for n in ((3, 5, 10) if G0[k][0] == "상한" else (5, 10, 20))}
    keep |= {G0[k][2] for k in keep} | {f"상시{c}% n{n}" for c in (10, 15, 20) for n in (3, 5, 10)}; G = {k: G0[k] for k in G0 if k in keep}
    for c, n in itertools.product((15, 20, 25), (5, 10, 20)):
        G[f"깊은선{c}% n{n}"] = ("깊은선", P.rule(n, f=.7, lv=((-c / 100, None),)), f"물타기없음 n{n}", n, n == 10)
    G["깊은선25% 고루 n10"] = ("깊은선", P.rule(10, f=.7, lv=((-.25, None),), spread=True), "물타기없음 n10", 10, False)
    return G


def main():
    t0 = time.time(); G = grid(); jobs = [(m, k, v[1], o, P.MAIN) for m, (k, v), o in itertools.product(LISTS, G.items(), range(40))]; A = {}
    for (m, k, o, c), ret, expo, trn, log, nadd in P.run_all(M.NPZ, jobs, work=10):
        A.setdefault(m, {}).setdefault((k, c), []).append((o, ret[M.S:].astype(np.float32), expo[M.S:].astype(np.float32), trn, log, nadd))
    for m in LISTS:
        X = {}
        for key, v in A.pop(m).items():
            v.sort(key=lambda x: x[0]); X[key] = dict(ret=np.array([x[1] for x in v], float), expo=np.array([x[2] for x in v], float), trn=np.mean([x[3] for x in v]) * 100, logs=[x[4] for x in v], nadd=np.mean([x[5] for x in v]))
        pickle.dump(X, open(P.CACHE / f"post_{m}.pkl", "wb"))
    print("모의", len(jobs), f"{time.time()-t0:.0f}s", flush=True)
    with ProcessPoolExecutor(3) as ex:
        R = list(ex.map(partial(M._sum, tag="post", G=G), LISTS))
    C, D = pd.DataFrame(sum([x[0] for x in R], [])), pd.DataFrame(sum([x[1] for x in R], [])); d = D.set_index(["model", "규칙"]); c = C.set_index(["model", "규칙"])
    V = M.verdict(C, D, G); out = {"시작날40_축결론": V["축결론"], "시작날40_전체": V["전체"], "시작날40_A채운칸": sum(t[m]["A"] for ax in ("분할", "상한", "물타기") for t in V[ax].values() for m in M.JUDGE)}
    # 깊은 선 · 상시 상한에 §5 의 A~E 를 대 본다(사후) — 이름과 주 칸 표시만 바꿔 같은 verdict() 에 넣는다
    H = {k: (("물타기" if v[0] == "깊은선" else v[0]),) + v[1:4] + ((v[0] == "깊은선" and "고루" not in k and v[3] == 10) or (k.startswith("상시") and v[3] == 5) or (v[0] == "분할" and v[4]),) for k, v in G.items()}
    W = M.verdict(C, D, H); out["깊은선"] = {k: {m: {z: t[m][z] for z in ("이득", "구간95", "구간보정", "방어", "A", "B", "C", "D", "E", "최악기여배수", "전부")} for m in M.JUDGE} for k, t in W["물타기"].items()}; out["깊은선_라벨"] = W["축결론"]["물타기"]; out["상시상한_라벨"] = W["축결론"]["상한"]
    P.dump(out, "out_post_verdict.json"); D.round(4).to_csv(P.HERE / "out_post_diff.csv", index=False, encoding="utf-8", lineterminator="\n"); C.round(4).to_csv(P.HERE / "out_post_cells.csv", index=False, encoding="utf-8", lineterminator="\n")
    # ④ 비용 몫 = (규칙 회전율 − 노출배수 × 기준 회전율) × 비용 (본계산 8가지)
    d8 = pd.read_csv(P.HERE / "out_diff.csv"); c8 = pd.read_csv(P.HERE / "out_cells.csv").set_index(["model", "규칙", "cost"]); r = []
    for _, x in d8[(d8.cost == P.MAIN) & d8.규칙.isin(["2회 간격5 n10", "3회 간격5 n10"])].iterrows():
        f = (c8.loc[(x.model, x.규칙, P.MAIN), "회전율"] - x.노출배수 * c8.loc[(x.model, x.기준, P.MAIN), "회전율"]) * P.MAIN; r.append(dict(model=x.model, 규칙=x.규칙, 이득=x.이득, 비용몫=round(f, 3), 비용뺀이득=round(x.이득 + f, 3)))
    pd.DataFrame(r).to_csv(P.HERE / "out_post_split_cost.csv", index=False, encoding="utf-8", lineterminator="\n"); print({k: v for k, v in out.items() if k != "깊은선"}, f"{time.time()-t0:.0f}s"); print(pd.DataFrame(r).to_string())


if __name__ == "__main__":
    main()
