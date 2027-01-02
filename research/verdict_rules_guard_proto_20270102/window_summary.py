# -*- coding: utf-8 -*-
"""window_summary.py — 창별 라벨 옆에 '합산 효과 · p · DSR 민감도'를 붙이는 출력 (시제품 2027-01-02)

지위: 표시 문구 초안. 창별 라벨을 지우거나 바꾸지 않고 새 라벨도 만들지 않는다. DB·운영 코드를 읽지 않는다.

합산 = 겹치지 않는 창 K 개의 평균을 표본 K 개로 본 t 검정(자유도 K−1). 창 안의 앵커 수는 세지 않는다 — 겹친 앵커를 독립으로 세는 것이 고치려는 문제다.
창이 1개이거나 수익 기간이 겹치면 합산하지 않는다. 지표(예: 순위상관 h20)가 다르면 오류.

쓰는 법
  python -X utf8 window_summary.py --example            (공개 판정문의 v30 1·2차)
  python -X utf8 window_summary.py --json-in windows.json [--markdown]
  windows.json: [{"model":"v30","name":"1차","label":"유의","judged":"2026-08-09","mean":0.1235,"start":"2026-06-06","end":"2026-08-09","metric":"순위상관 h20"}, ...]
    start = 첫 앵커 날 · end = 마지막 수익이 확정된 날
"""
import argparse
import json
import math
import sys
from dataclasses import dataclass
from datetime import date

import numpy as np
from scipy.stats import norm, t as tdist

from trial_budget import expected_max_z

N_EFFS = (1, 4, 15, 28)      # 감사 보고서가 쓴 범위


@dataclass(frozen=True)
class Window:
    model: str
    name: str
    label: str
    judged: str
    mean: float
    start: str
    end: str
    metric: str

    def __post_init__(self):
        if not math.isfinite(self.mean):
            raise ValueError(f"{self.name}: 평균이 숫자가 아니다")
        for k in ("judged", "start", "end"):                 # 20260809 꼴도 받되 한 가지 표기로 맞춘다(안 맞추면 글자 순서로 비교돼 겹침을 놓친다)
            object.__setattr__(self, k, date.fromisoformat(getattr(self, k)).isoformat())
        if self.start > self.end:
            raise ValueError(f"{self.name}: 시작이 끝보다 늦다")


# VERDICT_20261018_v30_w2.md(공개 정본)에 적힌 값
EXAMPLE = [Window("v30", "1차", "유의", "2026-08-09", 0.1235, "2026-06-06", "2026-08-09", "순위상관 h20"),
           Window("v30", "2차", "노이즈", "2026-10-18", -0.0052, "2026-08-10", "2026-10-16", "순위상관 h20")]


def deflated_sharpe(sr, t, n_eff):
    """DSR = Φ((SR − SR0)·√(T−1) / √(1 + SR²/2)), SR0 = E[maxZ_N]/√(T−1) — 감사 보고서 §1(왜도·첨도는 정규로 둠)."""
    if t < 2:
        raise ValueError("단위가 2개 이상 있어야 한다")
    return float(norm.cdf((sr * math.sqrt(t - 1) - expected_max_z(n_eff)) / math.sqrt(1 + sr * sr / 2)))


def dsr_ceiling(t):
    """단위 T 개에서 DSR 이 닿을 수 있는 가장 큰 값 Φ(√(2(T−1))). 2개면 0.92 라 통상 기준 0.95 에 절대 못 닿는다."""
    return float(norm.cdf(math.sqrt(2 * (t - 1))))


def combine(windows, n_effs=N_EFFS):
    """반환 dict(k, status, mean, sd, t, df, p_upper, ci, dsr{N: 값}, mixed, windows). status 가 '합산'이 아니면 숫자는 None."""
    ws = sorted(windows, key=lambda w: (w.start, w.end))
    if not ws:
        raise ValueError("창이 없다")
    if len({w.model for w in ws}) > 1:
        raise ValueError("다른 모델의 창은 합산하지 않는다")
    if len({w.metric for w in ws}) > 1:
        raise ValueError("지표가 다른 창은 합산하지 않는다")
    out = dict(k=len(ws), status="합산", mean=None, sd=None, t=None, df=None, p_upper=None, ci=None, dsr={}, mixed=len({w.label for w in ws}) > 1, windows=ws)
    far = ws[0].end
    for w in ws[1:]:
        if w.start < far:
            return {**out, "status": "합산 불가 — 수익 기간이 겹친다"}
        far = max(far, w.end)
    if len(ws) < 2:
        return {**out, "status": "합산 불가 — 창 1개"}
    v = np.array([w.mean for w in ws])
    k, m, sd = len(v), float(v.mean()), float(v.std(ddof=1))
    if sd < 1e-12:
        return {**out, "status": "합산 불가 — 창 사이 차이가 0", "mean": m}
    se = sd / math.sqrt(k)
    half = float(tdist.isf(0.025, k - 1)) * se
    return {**out, "mean": m, "sd": sd, "t": m / se, "df": k - 1, "p_upper": float(tdist.sf(m / se, k - 1)), "ci": (m - half, m + half),
            "dsr": {n: deflated_sharpe(m / sd, k, n) for n in n_effs}}


def reading(c, alpha=0.025):
    """같이 찍는 양쪽 95% 구간과 같은 기준(한쪽 2.5%) — 구간이 0 을 걸치면 언제나 '0과 구분 안 됨'."""
    if c["p_upper"] is None:
        return c["status"]
    return "0보다 큼" if c["p_upper"] < alpha else "0보다 작음" if c["p_upper"] > 1 - alpha else "0과 구분 안 됨"


def _p(p):
    return "<0.001" if p < 0.001 else ">0.999" if p > 0.999 else f"{p:.2f}" if p >= 0.1 else f"{p:.3f}"


def _cap(c):
    top = dsr_ceiling(c["k"])
    return f" · 창 {c['k']}개면 최대 {top:.2f}" if top < 0.95 else ""


def labels(c):
    return " · ".join(f"{w.name} {w.label}({w.judged})" for w in c["windows"])


def one_line(c):
    """화면 한 줄. 창별 라벨은 언제나 먼저, 그대로."""
    if c["p_upper"] is None:
        return f"{labels(c)} │ {c['status']}"
    n = sorted(c["dsr"])
    dsr = f" · DSR {c['dsr'][n[0]]:.2f}→{c['dsr'][n[-1]]:.2f}(N {n[0]:g}→{n[-1]:g}{_cap(c)})" if n else ""
    return f"{labels(c)} │ {c['k']}창 합산 {c['mean']:+.3f} · 한쪽 p {_p(c['p_upper'])} · {reading(c)}{dsr}"


def markdown(c, title="창 합산"):
    """판정문에 붙일 표."""
    L = [f"**{title}** — {c['windows'][0].metric}" + (" · 창마다 라벨이 엇갈린다" if c["mixed"] else ""), "",
         "| 창 | 라벨(그대로) | 판정일 | 평균 |", "|---|---|---|---|"] + [f"| {w.name} | {w.label} | {w.judged} | {w.mean:+.4f} |" for w in c["windows"]]
    if c["p_upper"] is None:
        return "\n".join(L + ["", c["status"]])
    L += [f"| **{c['k']}창 합산** | {reading(c)} | — | {c['mean']:+.4f} |", "",
          f"t = {c['t']:.2f}(자유도 {c['df']}) · 한쪽 p {_p(c['p_upper'])} · 95% 구간 [{c['ci'][0]:+.3f}, {c['ci'][1]:+.3f}] · 창 사이 표준편차 {c['sd']:.3f}"]
    if c["dsr"]:
        L += ["", "| 시행 수 N_eff | " + " | ".join(f"{n:g}" for n in c["dsr"]) + " |", "|---" * (len(c["dsr"]) + 1) + "|", ("| DSR(0.95 이상이 통상 기준) | " if not _cap(c) else f"| DSR(창 {c['k']}개면 최대 {dsr_ceiling(c['k']):.2f} — 0.95 기준으로 읽을 수 없다) | ") + " | ".join(f"{v:.2f}" for v in c["dsr"].values()) + " |"]
    return "\n".join(L + ["", f"창 {c['k']}개를 표본 {c['k']}개로 셌다(앵커 수가 아니다). '0과 구분 안 됨'은 '효과 없음'이 아니라 '못 가렸다'이다. 창끼리 서로 무관하다고 본 값이라, 같은 장세가 이어졌으면 실제보다 좋게 나온다."])


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8") if hasattr(sys.stdout, "reconfigure") else None
    ap = argparse.ArgumentParser(description="창별 라벨 + 합산 병기(시제품)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--example", action="store_true"); g.add_argument("--json-in")
    ap.add_argument("--n-eff", default=",".join(map(str, N_EFFS))); ap.add_argument("--markdown", action="store_true")
    a = ap.parse_args(argv)
    if a.example:
        ws = EXAMPLE
    else:
        with open(a.json_in, encoding="utf-8") as f:
            ws = [Window(**w) for w in json.load(f)]
    c = combine(ws, tuple(float(x) for x in a.n_eff.split(",")))
    print(markdown(c) if a.markdown else one_line(c))
    return 0


if __name__ == "__main__":
    sys.exit(main())
