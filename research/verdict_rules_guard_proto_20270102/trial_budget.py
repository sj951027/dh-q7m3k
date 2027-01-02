# -*- coding: utf-8 -*-
"""trial_budget.py — 사전등록 전에 적을 '필요한 안 겹치는 창 수 G'와 시행 예산 (시제품 2027-01-02)

지위: 다음 신규 사전등록부터 쓸 초안. 등록을 막거나 허락하지 않는다 — 숫자와 경고만 낸다. DB·운영 코드를 읽지 않는다.

주 계산(감사 보고서 §1):  G = ((1.645 + E[maxZ_N]) · σ_w / μ)²
  μ   = 개발 값 × 0.5(첫 값이 운으로 부풀었다고 본다)
  σ_w = 창 평균의 창 사이 표준편차 — 가장 약한 입력(국내 관측은 창 2개뿐)
  N   = 전 트랙 누적 시행 수 + 이번에 쓸 창 수(따로 안 주면 답 G 를 되먹여 맞춘다 · 상관을 알면 줄여 센다)
나란히 내는 보수적 값: 창 G 개의 t 검정(한쪽 α = 0.05/N)이 μ 를 80% 로 잡아내는 가장 작은 G. 주 계산은 낙관적이다 — σ_w 를 안다고 보고, 검정력 항도 없다.
지금 규약은 모델당 창을 최대 3개만 연다(VERDICT_RULES §8). G 가 그보다 크면 기간과 무관하게 답을 낼 수 없으므로 따로 알린다.

쓰는 법
  python -X utf8 trial_budget.py --dev-effect 0.10 --sigma-w 0.09 --prior-trials 28
  python -X utf8 trial_budget.py --dev-effect 0.10 --window-values 0.1235,-0.0052 --prior-trials 28 --rho 0.5
"""
import argparse
import json
import math
import sys

import numpy as np
from scipy.stats import chi2, nct, norm, t as tdist

EULER = 0.5772156649015329
Z95 = 1.645                  # 감사 보고서 식의 값 그대로
TRADING_DAYS = 250           # 감사 보고서: 40거래일 창 = 연 6.25개
MAX_YEARS = 3.0
SHRINK = 0.5
MAX_WINDOWS = 3              # VERDICT_RULES §8 — 모델당 창 상한


# ── 시행 수 ──────────────────────────────────────────────────────────────
def expected_max_z(n):
    """참값 0 인 시행 n 개 중 가장 좋은 것의 기대 z(Bailey & López de Prado 2014). n=1 이면 0.
    1 < n < 2 에서는 어림식이 음수로 꺾여서 n=1(0)과 n=2(0.52) 사이를 곧게 잇는다."""
    if not n >= 1:
        raise ValueError("시행 수는 1 이상")
    if n < 2:
        return (n - 1) * expected_max_z(2)
    return float((1 - EULER) * norm.ppf(1 - 1 / n) + EULER * norm.ppf(1 - 1 / (n * math.e)))


def n_effective(n, rho=0.0):
    """상관을 뺀 시행 수 1 + (N−1)(1−ρ̄). ρ̄ 를 모르면 0(가장 엄격)."""
    if n < 1 or not 0 <= rho <= 1:
        raise ValueError("N 은 1 이상, 평균 상관은 0~1")
    return 1 + (n - 1) * (1 - rho)


def n_effective_matrix(corr):
    """상관 행렬을 알 때 (Σλ)²/Σλ²."""
    c = np.asarray(corr, float)
    if c.ndim != 2 or c.shape[0] != c.shape[1] or not np.allclose(c, c.T) or not np.allclose(np.diag(c), 1) or np.linalg.eigvalsh(c).min() < -1e-8:
        raise ValueError("상관 행렬이 아니다")
    lam = np.linalg.eigvalsh(c)
    return float(lam.sum() ** 2 / (lam ** 2).sum())


# ── 창 수 ────────────────────────────────────────────────────────────────
def _check(mu, sigma_w):
    if not (math.isfinite(mu) and mu > 0):
        raise ValueError("효과는 0 보다 커야 한다")
    if not (math.isfinite(sigma_w) and sigma_w > 0):
        raise ValueError("창 사이 표준편차는 0 보다 커야 한다")


def windows_audit(mu, sigma_w, n_eff):
    """감사 보고서 식(올림 안 함)."""
    _check(mu, sigma_w)
    return ((Z95 + expected_max_z(n_eff)) * sigma_w / mu) ** 2


def t_power(g, mu, sigma_w, alpha):
    """창 g 개(정수 ≥ 2)의 한쪽 t 검정이 μ 를 잡아낼 확률."""
    return float(nct.sf(tdist.isf(alpha, g - 1), g - 1, mu * math.sqrt(g) / sigma_w))


def windows_t(mu, sigma_w, n_eff, alpha=0.05, power=0.80, cap=100_000):
    """보수적 값 — 검정력을 채우는 가장 작은 정수 G(≥ 2). cap 을 넘으면 None."""
    _check(mu, sigma_w)
    a = alpha / n_eff
    hi = 2
    while not t_power(hi, mu, sigma_w, a) >= power:
        if hi >= cap:
            return None
        hi = min(hi * 2, cap)
    lo = max(1, hi // 2)
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (lo, mid) if mid >= 2 and t_power(mid, mu, sigma_w, a) >= power else (mid, hi)
    return hi


def years(g, window_days, trading_days=TRADING_DAYS):
    return g * window_days / trading_days


def sigma_from_windows(values):
    """창 평균 여러 개 → (표준편차, 95% 구간). 창이 2개면 구간이 수십 배로 벌어진다 — 그 폭이 이 입력의 한계다."""
    v = np.asarray(values, float)
    if len(v) < 2 or not np.isfinite(v).all():
        raise ValueError("창 값이 2개 이상 있어야 한다")
    s, df = float(v.std(ddof=1)), len(v) - 1
    if s == 0:
        raise ValueError("창 값이 모두 같아 표준편차를 낼 수 없다")
    return s, (s * math.sqrt(df / chi2.ppf(0.975, df)), s * math.sqrt(df / chi2.ppf(0.025, df)))


def _ceil(g):
    return max(1, math.ceil(g - 1e-9))


def _solve(mu, sigma_w, prior, new, rho):
    """(이번에 더한 시행 수, N_eff, 올림 전 G, G). new 가 None 이면 필요한 창 G 개를 전부 시행으로 셀 때까지 되먹인다."""
    k = new or 1
    while True:
        ne = n_effective(prior + k, rho)
        ga = windows_audit(mu, sigma_w, ne)
        if new is not None or _ceil(ga) <= k:
            return k, ne, ga, _ceil(ga)
        k = _ceil(ga)


def plan(dev_effect, sigma_w, prior_trials, new_trials=None, rho=0.0, window_days=40, horizon=20, shrink=SHRINK, max_years=MAX_YEARS, trading_days=TRADING_DAYS,
         max_windows=MAX_WINDOWS):
    """사전등록 한 건의 계산. prior_trials = 지금까지 전 트랙 누적(같은 시장). new_trials = 이번에 더하는 시행 수(안 주면 필요한 창 수만큼).
    반환 dict. verdict: '기록만'(주 계산이 기간 초과) > '창 상한 초과'(기간은 되나 규약이 그만큼 창을 안 연다) > '경계'(보수적 값만 초과) > '등록 검토'."""
    if prior_trials < 0 or (new_trials is not None and new_trials < 1):
        raise ValueError("누적 시행은 0 이상, 이번 시행은 1 이상")
    if not 0 < shrink <= 1:
        raise ValueError("줄이는 비율은 0~1")
    if not (math.isfinite(max_years) and max_years > 0 and math.isfinite(trading_days) and trading_days > 0):
        raise ValueError("기간 상한과 연 거래일은 0 보다 큰 수여야 한다")
    if window_days < horizon:
        raise ValueError(f"창 {window_days}일이 수익 창 {horizon}일보다 짧으면 이웃한 창이 겹친다")
    mu = dev_effect * shrink
    new, ne, ga, g = _solve(mu, sigma_w, prior_trials, new_trials, rho)
    gt = windows_t(mu, sigma_w, ne)
    late = lambda k: k is None or years(k, window_days, trading_days) > max_years + 1e-9
    many = lambda k: max_windows is not None and (k is None or k > max_windows)
    verdict = "기록만" if late(g) else "창 상한 초과" if many(g) else "경계" if late(gt) or many(gt) else "등록 검토"
    sens = []
    for m in (2 / 3, 1.0, 4 / 3):
        k = _solve(mu, sigma_w * m, prior_trials, new_trials, rho)[3]
        sens.append(dict(sigma_w=sigma_w * m, G=k, years=years(k, window_days, trading_days), over=late(k)))
    return dict(dev_effect=dev_effect, mu=mu, sigma_w=sigma_w, prior=prior_trials, new=new, N=prior_trials + new, rho=rho, N_eff=ne, E_maxZ=expected_max_z(ne),
                window_days=window_days, horizon=horizon, G_raw=ga, G=g, years=years(g, window_days, trading_days), G_t=gt,
                years_t=None if gt is None else years(gt, window_days, trading_days), max_years=max_years, max_windows=max_windows, over_cap=many(g),
                verdict=verdict, sensitivity=sens, sigma_flips=len({x["over"] for x in sens}) > 1)


# ── 연간 등록 예산 ───────────────────────────────────────────────────────
def annual_budget(false_rate, max_false_per_year=0.1):
    """헛짚은 '유의'를 연 max_false 건 아래로 두는 연 등록 수(내림). false_rate = 규칙이 효과 없는 점수에 '유의'를 주는 비율."""
    if not 0 < false_rate <= 1 or max_false_per_year <= 0:
        raise ValueError("오경보율은 0~1, 허용 건수는 0 보다 커야 한다")
    return math.floor(max_false_per_year / false_rate + 1e-9)


# ── 출력 ─────────────────────────────────────────────────────────────────
def report(p):
    yt = "계산 범위 밖" if p["G_t"] is None else f"{p['G_t']}창 · {p['years_t']:.2f}년"
    out = [f"목표 효과 {p['mu']:.4f} (개발 값 {p['dev_effect']:.4f} 를 줄여 잡음) · 창 사이 표준편차 {p['sigma_w']:.4f}",
           f"시행 수 N {p['N']} (지금까지 {p['prior']} + 이번 {p['new']}) · 평균 상관 {p['rho']:.2f} → N_eff {p['N_eff']:.1f} · E[maxZ] {p['E_maxZ']:.2f}",
           f"필요한 안 겹치는 창 G = {p['G']}개 (올림 전 {p['G_raw']:.1f}) · {p['window_days']}거래일 창으로 약 {p['years']:.2f}년",
           f"보수적 값(t 검정 · 검정력 80%) = {yt}",
           "표준편차를 바꾸면: " + " · ".join(f"{s['sigma_w']:.3f} → {s['G']}창 {s['years']:.2f}년" for s in p["sensitivity"])]
    msg = {"기록만": f"⚠ {p['max_years']:g}년 초과 → 기록만 (등록하지 않고 관측만 남긴다)",
           "창 상한 초과": f"⚠ 기간은 {p['max_years']:g}년 안이지만 창 {p['G']}개가 필요하다 → 지금 규약으로는 답이 안 나온다",
           "경계": "△ 주 계산은 상한 안이지만 보수적 값은 넘는다 → 사람이 정한다",
           "등록 검토": f"{p['max_years']:g}년·창 상한 안 → 등록을 검토할 수 있다(허락이 아니다)"}[p["verdict"]]
    out.append(msg)
    if p["over_cap"]:
        out.append(f"⚠ 지금 규약은 모델당 창을 {p['max_windows']}개까지만 연다(VERDICT_RULES §8)")
    if p["sigma_flips"]:
        out.append("⚠ 표준편차를 ±1/3 바꾸면 위 결론이 뒤집힌다 — 이 입력의 근거를 사전등록에 적는다")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="필요 창 수 G 와 시행 예산(시제품)")
    ap.add_argument("--dev-effect", type=float, required=True, help="개발 구간에서 본 효과(순위 상관 평균 등)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--sigma-w", type=float); g.add_argument("--window-values", help="창 평균들(쉼표) — 표준편차를 여기서 낸다")
    ap.add_argument("--prior-trials", type=int, required=True, help="전 트랙 누적 시행 수(같은 시장 · 기본값 없음 — 세어서 넣는다)")
    ap.add_argument("--new-trials", type=int, help="이번에 더하는 시행 수(안 주면 필요한 창 수만큼 센다)"); ap.add_argument("--rho", type=float, default=0.0)
    ap.add_argument("--window-days", type=int, default=40); ap.add_argument("--horizon", type=int, default=20)
    ap.add_argument("--shrink", type=float, default=SHRINK); ap.add_argument("--max-years", type=float, default=MAX_YEARS)
    ap.add_argument("--max-windows", type=int, default=MAX_WINDOWS, help="모델당 창 상한")
    ap.add_argument("--false-rate", type=float, help="주면 연 등록 예산도 계산"); ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    note = None
    if a.window_values:
        s, ci = sigma_from_windows([float(x) for x in a.window_values.split(",")])
        note = f"표준편차 {s:.4f} 의 95% 구간 [{ci[0]:.3f}, {ci[1]:.3f}] (창 {len(a.window_values.split(','))}개)"
    else:
        s = a.sigma_w
    p = plan(a.dev_effect, s, a.prior_trials, a.new_trials, a.rho, a.window_days, a.horizon, a.shrink, a.max_years, max_windows=a.max_windows)
    if a.false_rate is not None:
        p["annual_budget"] = annual_budget(a.false_rate)
    if a.json:
        print(json.dumps(p, ensure_ascii=False, indent=1))
    else:
        print(report(p) + (f"\n{note}" if note else "") + (f"\n연 등록 예산: {p['annual_budget']}건 (오경보율 {a.false_rate:.1%} · 헛짚음 연 0.1건 아래)" if a.false_rate is not None else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
