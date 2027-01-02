# -*- coding: utf-8 -*-
"""미래 정보 차단 확인 — 날짜 절단 테스트 (PREREGISTER §4).

1) 선택 단계 절단: 신호일 i 에서 자료를 **i 까지만** 남기고(i+1 부터 없음) 바구니·스위치 상태를 다시 내어 전체 계산과 맞댄다(완전 일치).
   → 신호일에 하루라도 앞을 보면 여기서 걸린다. 대상 = 절단일 여섯 각각의 직전 주 격자 신호일 + 주 격자 신호일 10번째마다.
2) 절단: 자료를 날짜 T 에서 잘라 다시 계산 → T 이하의 스위치 상태 · 신호 기록 · 일별 계좌 가치가 전체 계산과 같은가(1e-12).
3) 바꿔치기: T 뒤의 종가·거래량·지수를 엉뚱한 값으로 바꿔 다시 계산 → T 이하 값이 그대로인가.
4) 느린 재계산: 다른 방식(종목별 보유 수량을 하루씩 굴림)으로 칸 하나의 가치 경로·비용을 다시 내어 맞댄다(상대 차 1e-9). 바구니 선택은 같은 함수를 쓴다 — 선택은 독립 재계산이 본다.

수익·지표 숫자는 찍지 않는다(차이의 최댓값만). 쓰는 곳은 out/audit_truncate.json 뿐.
실행:  python audit_truncate.py            (실제 자료 · 잠금 뒤)
       python audit_truncate.py --synthetic (가짜 자료 · 잠금 전 코드 점검용 — 일부러 심은 하루 누수를 잡는지 · 전 계산 경로가 끝까지 도는지도 본다)
"""
import json
import sys

import numpy as np
import pandas as pd

import switch_money as sm

CUTS = ["20170630", "20190131", "20200319", "20211231", "20240805", "20260730"]      # 잠근 절단일 여섯(PREREGISTER §4)
EVERY = 10                                                                          # 선택 단계: 주 격자 신호일 10번째마다


def synthetic(n_days=3100, n_tick=420, seed=11):
    rng = np.random.default_rng(seed)
    dates = [d.strftime("%Y%m%d") for d in pd.bdate_range("2014-11-03", periods=n_days)]
    vol = rng.uniform(0.005, 0.02, n_tick)
    px = 50000 * np.exp(np.cumsum(rng.normal(0, 1, (n_days, n_tick)) * vol - 0.5 * vol ** 2, 0))
    cu = pd.DataFrame(px, index=dates, columns=[f"{k:05d}0" for k in range(n_tick)])
    vu = pd.DataFrame(rng.integers(0, 50, (n_days, n_tick)) * 1.0, index=dates, columns=cu.columns)           # 2% 쯤 거래량 0
    cu = cu.mask(rng.random((n_days, n_tick)) < 0.01)                                   # 1% 쯤 빈 종가
    cu.iloc[400:, :20] = np.nan                                                         # 상폐 흉내
    ks = pd.Series(2000 * np.exp(np.cumsum(rng.normal(0, 0.018, n_days))), index=dates)
    return sm.Data(cu, vu, ks), cu, vu, ks


def real():
    P = sm.tenyr.load_panel(verbose=False)
    assert max(str(d) for d in P.dates) <= sm.CUTOFF and max(str(d) for d in P.ks.index) <= sm.CUTOFF
    return sm.Data(P.cu, P.vu, P.ks), P.cu, P.vu, P.ks


def calc(D, step, basket_fn=sm.baskets):
    S = sm.switch_states(D.ks_r20)
    gross, trades, sig = sm.simulate(D, S, step, basket_fn)
    navs = {s: sm.net_nav(gross[s], trades[s], sm.COST_MAIN) for s in sm.STRATS}
    return S, gross, trades, sig, navs


def compare_upto(full, part, n_keep, dates):
    """part(잘랐거나 바꿔치기한 계산)의 앞 n_keep 일이 full 과 같은가 → 차이 요약."""
    S0, g0, t0, sig0, nav0 = full
    S1, g1, t1, sig1, nav1 = part
    T = dates[n_keep - 1]
    out = {"T": T}
    a = S0[S0.index <= T]; b = S1[S1.index <= T]
    out["state_diff_days"] = int((a.values != b.values).sum()) if a.shape == b.shape else -1
    k0 = [r for r in sig0 if r["i"] + 1 <= n_keep - 1]            # 매수일이 T 이하인 신호
    k1 = [r for r in sig1 if r["i"] + 1 <= n_keep - 1]
    out["signals_compared"] = len(k0)
    out["signal_rows_differ"] = -1 if len(k0) != len(k1) else int(sum(x != y for x, y in zip(k0, k1)))
    out["nav_max_abs_diff"] = float(max(np.abs(nav0[s][:n_keep] - nav1[s][:n_keep]).max() for s in sm.STRATS))
    out["gross_max_abs_diff"] = float(max(np.abs(g0[s][:, :n_keep] - g1[s][:, :n_keep]).max() for s in sm.STRATS))
    return out


def selection_positions(D, cuts):
    grid = list(range(sm.START, D.N - 1, sm.STEP_MAIN))
    pos = set(grid[::EVERY])
    for T in cuts:
        le = [i for i in grid if D.dates[i] <= T]
        if le:
            pos.add(le[-1])
    return sorted(pos)


def selection_check(D, cu, vu, ks, positions, basket_fn=sm.baskets):
    """신호일 i 에서 자료를 i 까지만 남기고 다시 고른 바구니·상태가 전체 계산과 같은가 → 어긋난 신호일 수."""
    S = sm.switch_states(D.ks_r20)
    bad = 0
    for i in positions:
        T = D.dates[i]
        Dt = sm.Data(cu.iloc[:i + 1], vu.iloc[:i + 1], ks[[str(d) <= T for d in ks.index]])
        try:
            a = basket_fn(Dt, i)
        except IndexError:                       # i 뒤 자료를 읽으려 했다 = 누수
            bad += 1
            continue
        b = basket_fn(D, i)
        St = sm.switch_states(Dt.ks_r20)
        same = (a is not None and b is not None and (a[0] == b[0]).all() and (a[1] == b[1]).all() and a[2] == b[2]
                and (St.loc[T].values == S.loc[T].values).all())
        bad += 0 if same else 1
    return bad


def leaky_baskets(D, i):
    """점검용: 일부러 하루 앞(i+1)의 값으로 고르는 틀린 함수. 검사가 이것을 잡아야 검사가 살아 있는 것이다."""
    r = D.R20[i + 1]; v = D.V60[i + 1]
    ok = ~np.isnan(r) & ~np.isnan(v) & (D.VU[i] > 0) & ~D.PEN[i] & ~np.isnan(D.CU[i])
    return ok & (r <= np.quantile(r[ok], sm.Q)), ok & (v <= np.quantile(v[ok], sm.Q)), int(ok.sum())


def slow_sub_path(D, S, step, strat, sub):
    """다른 방식의 느린 재계산: 한 칸을 종목별 '수량'으로 하루씩 굴린다(비용 0.5% 포함)."""
    on = S[strat].reindex(D.dates).fillna(0).astype(int).values if strat in sm.EXIT else None
    n_sub = sm.H // step
    val = 1.0; shares = {}; path = np.ones(D.N)
    entry = {}
    for kk, i in enumerate(range(sm.START, D.N - 1, step)):
        if kk % n_sub == sub:
            entry[i + 1] = i
    for d in range(D.N):
        if shares:
            val = sum(q * D.PF[d, c] for c, q in shares.items())
        if d in entry:
            i = entry[d]
            os_, lv, _ = sm.baskets(D, i)
            kind = strat if strat in ("OS", "LV") else ("OS" if on[i] == 1 else "LV")
            mem = (os_ if kind == "OS" else lv) & (D.VU[d] > 0) & ~np.isnan(D.CU[d])
            idx = np.flatnonzero(mem)
            old_w = {c: q * D.PF[d, c] / val for c, q in shares.items()}
            new_w = {int(c): 1.0 / len(idx) for c in idx}
            tau = 0.5 * sum(abs(new_w.get(c, 0.0) - old_w.get(c, 0.0)) for c in set(new_w) | set(old_w))
            val *= (1 - sm.COST_MAIN * tau)
            shares = {c: val * w / D.PF[d, c] for c, w in new_w.items()}
        path[d] = val
    return path


def main():
    syn = "--synthetic" in sys.argv
    D, cu, vu, ks = synthetic() if syn else real()
    cuts = [D.dates[k] for k in (300, 450, 600, 777)] if syn else CUTS
    rng = np.random.default_rng(3)
    report = {"synthetic": syn, "last_date": D.dates[-1], "checks": []}
    pos = selection_positions(D, cuts)
    if syn:
        pos = pos[:25]
    report["checks"].append({"kind": "selection_truncate_at_signal_day", "positions": len(pos), "bad": selection_check(D, cu, vu, ks, pos)})
    if syn:
        caught = selection_check(D, cu, vu, ks, pos, leaky_baskets)
        report["checks"].append({"kind": "planted_leak_must_be_caught", "positions": len(pos), "caught": caught, "bad": 0 if caught == len(pos) else 1})
    for step in (sm.STEP_MAIN, sm.STEP_REF):
        full = calc(D, step)
        for T in cuts:
            n_keep = int(np.searchsorted(np.array(D.dates), T, side="right"))
            cu_t, vu_t, ks_t = cu.iloc[:n_keep], vu.iloc[:n_keep], ks[[str(d) <= T for d in ks.index]]
            r = compare_upto(full, calc(sm.Data(cu_t, vu_t, ks_t), step), n_keep, D.dates); r.update(step=step, kind="truncate")
            report["checks"].append(r)
            cu_s = cu.copy(); vu_s = vu.copy(); ks_s = ks.copy().astype(float)
            cu_s.iloc[n_keep:] = cu_s.iloc[n_keep:].values * rng.uniform(1.1, 3.0, cu_s.iloc[n_keep:].shape)
            vu_s.iloc[n_keep:] = rng.integers(1, 4, vu_s.iloc[n_keep:].shape)
            ks_s[[str(d) > T for d in ks_s.index]] *= 0.5
            r = compare_upto(full, calc(sm.Data(cu_s, vu_s, ks_s), step), n_keep, D.dates); r.update(step=step, kind="scramble_future")
            report["checks"].append(r)
        S, gross, trades, sig, navs = full
        ns = sm.H // step
        for strat, sub in (("A", 0), ("CUR", ns - 1), ("OS", 1 % ns), ("LV", 2 % ns)):
            f = np.ones(D.N)
            for t in trades[strat]:
                if t[0] == sub:
                    f[t[1]:] *= (1 - sm.COST_MAIN * t[2])
            fast = gross[strat][sub] * f
            slow = slow_sub_path(D, S, step, strat, sub)
            report["checks"].append({"step": step, "kind": "slow_recalc", "strat": strat, "sub": sub,
                                     "max_rel_diff": float(np.abs(fast / slow - 1).max())})

    def is_bad(c):
        if c["kind"] in ("selection_truncate_at_signal_day", "planted_leak_must_be_caught"):
            return c["bad"] != 0
        if c["kind"] == "slow_recalc":
            return c["max_rel_diff"] > 1e-9
        return c["state_diff_days"] != 0 or c["signal_rows_differ"] != 0 or c["nav_max_abs_diff"] > 1e-12 or c["gross_max_abs_diff"] > 1e-12

    bad = [c for c in report["checks"] if is_bad(c)]
    report["n_checks"] = len(report["checks"]); report["n_bad"] = len(bad)
    if syn:                                       # 전 계산 경로(지표·판정·저장용 변환)가 끝까지 도는지 — 숫자는 찍지 않는다
        summ, keep, S = sm.compute(D)
        json.dumps(summ, ensure_ascii=False)
        print("전 계산 경로 통과 · 판정 키:", sorted(summ["judge"].keys()))
    else:
        sm.OUT.mkdir(exist_ok=True)
        (sm.OUT / "audit_truncate.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    for c in report["checks"]:
        print(c)
    print(f"\n확인 {report['n_checks']}건 · 어긋남 {report['n_bad']}건 · 마지막 날짜 {report['last_date']}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
