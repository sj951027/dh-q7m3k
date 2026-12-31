# -*- coding: utf-8 -*-
"""공통부 — 읽기 전용. K63 의 시세판·순위표를 불러 쓰고, 분할·상한·물타기를 얹은 계좌를 모의한다. 정의는 DESIGN.md.
중간 파일은 저장소 밖(PS_CACHE)에만 둔다."""
import sys
sys.dont_write_bytecode = True
import json
import os
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent / "rebalance_buffer_20261231"))   # 뒤에 붙인다 — 그 폴더에도 s1_main.py 가 있다
import lib_rb as RB  # noqa: E402   시세판·순위표·부트스트랩(읽기만)

CACHE = Path(os.environ.get("PS_CACHE", str(Path(os.environ.get("TEMP", ".")) / "ps_cache")))
START, K = RB.START, 40
MAIN = 0.0050
LV_ON = ((-0.05, -0.10),)                                   # (닿는 선, 이 아래면 안 삼)
LV_DEEP = ((-0.05, None), (-0.15, None), (-0.25, None))
MIN_LEFT = 10                                               # 교체까지 이만큼 남아야 물타기


def rule(n=10, f=1.0, split=1, gap=5, cap=None, trim=False, lv=None, unit=0.5, limit=None, poscap=None, spread=False):
    """계좌 규칙 하나. n 종목 수 · f 처음 투자 비중 · split/gap 분할 · cap 살 때 상한 · trim 상시 상한 · lv 물타기 선 · unit 한 번의 크기(처음 금액의 배수)
    · limit 물타기 돈 합의 상한(총자산 비율) · poscap 그 종목 비중 상한 · spread 같은 돈을 가진 종목 전체에 고루."""
    return dict(n=n, f=f, split=split, gap=gap, cap=cap, trim=trim, lv=lv, unit=unit, limit=limit, poscap=poscap, spread=spread)


def simulate(r, buy, sell, T, R, off, cost, start=START, k=K, stop=None):
    """한 계좌. 돌려줌: 일 순수익 · 투자 비중(장 끝) · 연 회전율용 매매액 · 종목별 기록[(산 날, 판 날, 열, 기여, 최대 비중, 물타기 횟수)] · 물타기 기록."""
    N_ = stop or len(r); h = cost / 2; n = R["n"]; ret = np.zeros(N_); expo = np.zeros(N_); trn = np.zeros(N_)
    pos = {}; cash = 1.0; want = set(); buys = None; tranche = []; addq = []; trimq = []; log = []; nadd = 0; addspent = 0.0; nextreb = None

    def put(j, gross, t, nav0):
        """수수료를 포함해 gross 원을 쓴다."""
        nonlocal cash
        v = gross / (1 + h); cash -= gross; trn[t] += v
        p = pos.get(j)
        if p is None:
            p = pos[j] = dict(v=0.0, cum=1.0, t0=t, first=0.0, con=0.0, mx=0.0, na=0, lv=0, spent=0.0)
        p["v"] += v; p["con"] -= v * h / nav0; p["spent"] += gross
        return p

    for t in range(start, N_):
        nav0 = cash + sum(p["v"] for p in pos.values())
        for j, p in pos.items():
            g = p["v"] * r[t, j]; p["v"] += g; p["cum"] *= 1 + r[t, j]; p["con"] += g / nav0
        # 1) 팔기(교체)
        for j in [j for j in pos if j in want and sell[t, j]]:
            p = pos.pop(j); cash += p["v"] * (1 - h); trn[t] += p["v"]; p["con"] -= p["v"] * h / nav0; want.discard(j); log.append((p["t0"], t, j, p["con"], p["mx"], p["na"]))
        # 1-2) 상시 상한 — 넘은 만큼 팔기
        for j, x in trimq:
            if j in pos and j not in want and sell[t, j]:
                p = pos[j]; x = min(x, p["v"]); p["v"] -= x; cash += x * (1 - h); trn[t] += x; p["con"] -= x * h / nav0
        trimq = []
        # 2) 교체일 사기 — 빈 자리마다 같은 금액
        if buys is not None:
            nav = cash + sum(p["v"] for p in pos.values()); slot = n - len(pos); new = [j for j in buys if j not in pos][:max(slot, 0)]
            if slot > 0 and cash > 1e-12:
                each = max(0.0, cash - (1 - R["f"]) * nav) / slot
                if R["cap"]:
                    each = min(each, R["cap"] * nav)
                for j in new:
                    if each > 0 and buy[t, j]:
                        put(j, each / R["split"], t, nav0)["first"] = each / R["split"] / (1 + h)
                    for q in range(1, R["split"]):
                        tranche.append((t + q * R["gap"], j, each / R["split"]))
            buys = None
        # 2-2) 나눠 사는 나머지 몫
        for x in [x for x in tranche if x[0] == t]:
            if buy[t, x[1]] and x[1] not in want:
                put(x[1], min(x[2], cash), t, nav0)
        # 2-3) 물타기
        if addq:
            nav = cash + sum(p["v"] for p in pos.values()); plan = {}
            room = min(cash, R["limit"] * nav - addspent if R["limit"] else np.inf)
            for j, u in addq:
                if j in pos and j not in want and buy[t, j] and room > 1e-12:
                    a = min(u * R["unit"] * pos[j]["first"] * (1 + h), room)
                    if R["poscap"]:
                        a = min(a, max(0.0, R["poscap"] * nav - pos[j]["v"]))
                    if a > 1e-12:
                        plan[j] = a; room -= a; pos[j]["na"] += 1; nadd += 1
            tot = sum(plan.values())
            if tot > 0:
                if R["spread"]:
                    e = [j for j in pos if j not in want and buy[t, j]]; plan = {j: tot / len(e) for j in e}
                for j, a in plan.items():
                    put(j, a, t, nav0)
                addspent += tot
            addq = []
        # 3) 장 끝 평가
        inv = sum(p["v"] for p in pos.values()); nav = cash + inv; ret[t] = nav / nav0 - 1; expo[t] = inv / nav; trn[t] = trn[t] / 2 / nav0
        for p in pos.values():
            p["mx"] = max(p["mx"], p["v"] / nav)
        # 4) 신호
        if t >= start + off and (t - start - off) % k == 0:
            L = T[t]; L = L[L >= 0]; nextreb = t + 1 + k
            if len(L):
                want = set(pos); buys = [int(j) for j in L[:n]]; tranche = []; trimq = []; addspent = 0.0
                continue
        if R["lv"] and nextreb is not None and t + 1 <= nextreb - MIN_LEFT:
            for j, p in pos.items():
                if j in want or p["first"] <= 0:
                    continue
                loss = p["cum"] - 1; u = 0
                while p["lv"] < len(R["lv"]) and loss <= R["lv"][p["lv"]][0]:
                    flo = R["lv"][p["lv"]][1]
                    if flo is not None and loss < flo:
                        break                                # 브레이크: 선 아래에 있는 동안은 사지 않는다(되올라 띠 안에 오면 산다)
                    u += 1; p["lv"] += 1
                if u:
                    addq.append((j, u))
        if R["trim"] and R["cap"] and (t - start - off) % 5 == 0:
            trimq = [(j, p["v"] - R["cap"] * nav) for j, p in pos.items() if j not in want and p["v"] > R["cap"] * nav * (1 + 1e-9)]
    for j, p in pos.items():
        log.append((p["t0"], N_ - 1, j, p["con"], p["mx"], p["na"]))
    return ret, expo, trn, log, nadd


_G = {}


def save(path, **arr):
    """배열마다 .npy 하나 — 작업자들이 메모리를 나눠 쓴다(mmap)."""
    Path(path).mkdir(parents=True, exist_ok=True)
    for k, v in arr.items():
        np.save(Path(path) / f"{k}.npy", v, allow_pickle=v.dtype == object)


def load(path):
    out = {}
    for f in Path(path).glob("*.npy"):
        try:
            out[f.stem] = np.asarray(np.load(f, mmap_mode="r"))
        except ValueError:
            out[f.stem] = np.load(f, allow_pickle=True)          # 글자 배열(날짜·종목코드)
    return out


def _init(path):
    _G.update(load(path))


def _job(a):
    model, name, R, off, cost = a; r = _G["r90"] if name.endswith("@-90") else _G["r"]
    ret, expo, trn, log, nadd = simulate(r, _G["buy"], _G["sell"], _G["T_" + model], R, off, cost)
    return (model, name, off, cost), ret, expo, float(trn[START:].mean() * 252), log, nadd


def run_all(path, jobs, work=6):
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(work, initializer=_init, initargs=(str(path),)) as ex:
        return list(ex.map(_job, jobs, chunksize=4))


def dump(o, name):
    conv = lambda x: x.item() if isinstance(x, np.generic) else x.tolist() if isinstance(x, np.ndarray) else str(x)
    (HERE / name).write_text(json.dumps(o, ensure_ascii=False, indent=1, default=conv), encoding="utf-8", newline="\n")
