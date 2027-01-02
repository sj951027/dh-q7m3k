# -*- coding: utf-8 -*-
"""sim_overlap.py — 합성 자료로 '겹친 창의 헛짚음'을 재현하고 세 도구가 듣는지 잰다 (설계·통과 조건은 DESIGN.md §3)

실제 시세·점수는 쓰지 않는다. 벌마다 시드가 정해져 있어 일꾼 수와 무관하게 같은 답이 나온다.
사용: python -X utf8 sim_overlap.py [--sims 2000] [--reps 10000] [--workers 14] [--out results/sim_overlap.json]
"""
import argparse
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
from scipy.stats import t as tdist

import perm_check as pc
import trial_budget as tb

TRAIT = 0.81                 # 고정 특성의 몫 — 점수와 특성의 상관 0.9
REGIME_SD = 0.09             # 창 사이 표준편차(감사 보고서 σ_w)
TRUE_IC = 0.05
SCEN = {"A 안 겹침": dict(persist=0.0, horizon=1), "B 겹침": dict(persist=0.9, horizon=20),
        "C 장세 운": dict(persist=0.9, horizon=20, trait=TRAIT), "D 진짜 효과": dict(persist=0.9, horizon=20, trait=TRAIT)}
DENOMS = (1, 8, 28)
KEYS = ["날짜 구간이 0 을 벗어남(양쪽)", "주블록 구간이 0 을 벗어남(양쪽)"] + [f"지금 규칙 '유의' /{d}" for d in DENOMS] + [f"자리바꿈 p ≤ 0.05/{d}" for d in DENOMS] + [f"지금 규칙 + 관문 /{d}" for d in DENOMS]


def one(i, name, reps):
    """합성 창 하나 → (평균, 깃발들)."""
    code = list(SCEN).index(name)
    kw = dict(SCEN[name])
    if code == 2:
        kw["effect"] = float(np.clip(np.random.default_rng([99, i]).normal(0, REGIME_SD) / math.sqrt(TRAIT), -0.9, 0.9))
    if code == 3:
        kw["effect"] = TRUE_IC / math.sqrt(TRAIT)
    d = pc.make_synthetic([2027, code, i], **kw)
    ic = pc.observed(d)
    mean = float(ic.mean())
    p = pc.tail_stats(mean, pc.permuted_pooled(d, reps, seed=int(np.random.SeedSequence([7, code, i]).generate_state(1)[0])))["p_upper"]
    old = {k: pc.legacy_label(ic, d.anchors, k) for k in DENOMS}
    out = lambda c: c is not None and (c[0] > 0 or c[1] < 0)
    sig = [old[k]["label"] == "유의" for k in DENOMS]
    ok = [p <= 0.05 / k for k in DENOMS]
    return [mean, out(old[1]["ci"]), out(old[1]["week_ci"])] + sig + ok + [a and b for a, b in zip(sig, ok)]


def scenario(name, sims, reps, workers):
    f = partial(one, name=name, reps=reps)
    if workers > 1:
        with ProcessPoolExecutor(workers) as ex:
            rows = list(ex.map(f, range(sims), chunksize=max(1, sims // (workers * 8))))
    else:
        rows = [f(i) for i in range(sims)]
    a = np.array(rows, float)
    return a[:, 0], {k: float(v) for k, v in zip(KEYS, a[:, 1:].mean(0))}


def combined_rate(means, k, alpha=0.05):
    """창 k 개씩 묶은 t 검정이 '0보다 큼'이라고 하는 비율."""
    m = means[: len(means) // k * k].reshape(-1, k)
    t = m.mean(1) / (m.std(1, ddof=1) / math.sqrt(k))
    return float((tdist.sf(t, k - 1) < alpha).mean()), len(m)


def g_power(mu, sigma, n, reps=200_000, seed=5):
    """두 식이 말한 창 수에서 t 검정(α = 0.05/N)이 실제로 잡아내는 비율."""
    rng = np.random.default_rng(seed)
    out = {}
    for name, g in (("감사 보고서 식", max(2, math.ceil(tb.windows_audit(mu, sigma, n)))), ("보수적 값", tb.windows_t(mu, sigma, n))):
        m = mu + sigma * rng.standard_normal(reps) / math.sqrt(g)
        s = sigma * np.sqrt(rng.chisquare(g - 1, reps) / (g - 1))
        out[name] = dict(G=g, power=float((m * math.sqrt(g) / s > tdist.isf(0.05 / n, g - 1)).mean()))
    return out


def run(sims, reps, workers):
    res = dict(sims=sims, perm_reps=reps, scenarios={}, mean_sd={})
    for name in SCEN:
        m, r = scenario(name, sims, reps, workers)
        res["scenarios"][name] = r
        res["mean_sd"][name] = [float(m.mean()), float(m.std(ddof=1))]
        if name.startswith("C"):
            res["combined_C"] = {str(k): dict(zip(("rate", "groups"), combined_rate(m, k))) for k in (2, 4)}
    res["g_power"] = {f"mu={mu} N={n}": g_power(mu, 0.09, n) for mu, n in ((0.099, 28), (0.099, 4), (0.05, 28))}
    a, b, c = (res["scenarios"][k] for k in list(SCEN)[:3])
    two, sig, perm = KEYS[0], "지금 규칙 '유의' /1", "자리바꿈 p ≤ 0.05/1"
    res["checks"] = {"T1": 0.04 <= a[two] <= 0.09, "T2": b[two] >= 0.30 and 0.15 <= b[sig] <= 0.40, "T3": b[perm] <= 0.061,
                     "T4": all(0.035 <= v["rate"] <= 0.065 for v in res["combined_C"].values())}
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sims", type=int, default=2000); ap.add_argument("--reps", type=int, default=10_000)
    ap.add_argument("--workers", type=int, default=14); ap.add_argument("--out")
    a = ap.parse_args(argv)
    r = run(a.sims, a.reps, a.workers)
    print(f"합성 창 {a.sims:,}벌 · 자리바꿈 {a.reps:,}회")
    print("| 잰 것 | " + " | ".join(SCEN) + " |\n" + "|---" * (len(SCEN) + 1) + "|")
    for k in KEYS:
        print(f"| {k} | " + " | ".join(f"{r['scenarios'][s][k]:.1%}" for s in SCEN) + " |")
    print("창 평균의 평균·표준편차:", {k: [round(x, 4) for x in v] for k, v in r["mean_sd"].items()})
    print("C 합산 t 검정 헛짚음:", r["combined_C"]); print("G 검정력:", r["g_power"]); print("통과 조건:", r["checks"])
    if a.out:
        p = Path(a.out); p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
