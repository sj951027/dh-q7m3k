# -*- coding: utf-8 -*-
"""extra_after_lock.py — 본 시뮬레이션 **뒤에** 검토 지적을 받고 덧붙인 계산 둘(통과 조건 없음 · 참고값)

① 감사 보고서 §3-4 의 24칸에서 그 식이 말한 창 수의 실제 검정력  ② 이웃한 창의 효과가 서로 닮았을 때 합산 t 검정의 헛짚음
사용: python -X utf8 extra_after_lock.py > results/extra_after_lock.json
"""
import json
import math

import numpy as np
from scipy.stats import t as tdist

import trial_budget as tb

MUS = (.198, .099, .05, .059, .03, .222, .111, .05)


def audit_power(sigma=0.09):
    return [[round(tb.t_power(max(2, math.ceil(tb.windows_audit(m, sigma, n))), m, sigma, .05 / n), 3) for n in (4, 15, 28)] for m in MUS]


def pooled_rate(k, rho, groups=200_000, seed=3, alpha=0.05):
    """효과 평균 0 · 이웃 창 상관 rho(AR1) 인 창 k 개의 한쪽 t 검정이 '0보다 큼'이라고 하는 비율."""
    rng = np.random.default_rng(seed)
    x = np.empty((groups, k)); x[:, 0] = rng.standard_normal(groups)
    for i in range(1, k):
        x[:, i] = rho * x[:, i - 1] + math.sqrt(1 - rho ** 2) * rng.standard_normal(groups)
    t = x.mean(1) / (x.std(1, ddof=1) / math.sqrt(k))
    return round(float((t > tdist.isf(alpha, k - 1)).mean()), 4)


if __name__ == "__main__":
    print(json.dumps(dict(audit_power={"mu": MUS, "N_eff": [4, 15, 28], "power": audit_power()},
                          pooled_false_rate={f"창 {k}개 · 이웃 상관 {r}": pooled_rate(k, r) for k in (2, 3, 4) for r in (0, .3, .5)}), ensure_ascii=False, indent=1))
