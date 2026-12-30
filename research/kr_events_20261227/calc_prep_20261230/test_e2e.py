# -*- coding: utf-8 -*-
"""test_e2e.py — 진짜 사건 표 × **꾸민 가격**(난수)으로 처음부터 끝까지 돌린다. 여기서 나오는 수익·라벨은 전부 가짜라 뜻이 없다. 진짜 시세를 열지 않는다.
  python -X utf8 test_e2e.py trust | retire   (따로 동시에 돌릴 수 있다)"""
import json, sys, time, types
import numpy as np, pandas as pd
import lock
from common import *
import trust_calc as T, retire_calc as R

N = 0


def ok(c, m):
    global N
    assert c, "FAIL: " + m
    N += 1


def fake_market(codes, seed=5, filler=500, shift=None):
    """평일 달력 · 난수 가격(하루 표준편차 3%) · 일부 정지·상폐·±35% 넘는 급등락. shift = {(칸, 코드 자리): 하루 더할 수익} 로 효과를 심는다."""
    ds = [d.strftime("%Y%m%d") for d in pd.bdate_range("2015-01-02", "2026-11-30")]; r = np.random.default_rng(seed); real = sorted({c for c in codes if c and c.endswith("0")}); tick = sorted(set(real) | {f"9{j:04d}0" for j in range(filler)}); n, m = len(ds), len(tick)
    g = r.normal(0.0002, 0.03, (n, m)); col = {t: j for j, t in enumerate(tick)}
    for (d, c), x in (shift or {}).items():
        i = int(np.searchsorted(ds, d)); 
        if c in col and i + 7 < n: g[i + 2:i + 7, col[c]] += x
    C = 20000 * np.exp(np.cumsum(g, 0)); V = r.lognormal(11, 1, (n, m))
    for j in range(m):
        for d in r.integers(100, n, 3): C[d:, j] *= r.choice([1.5, .5])
        a = r.integers(100, n - 50); C[a:a + 6, j] = np.nan; V[a:a + 6, j] = 0
    dl = np.zeros(m, bool)
    for j in r.choice(m, m // 12, replace=False): a = r.integers(300, n); C[a:, j] = np.nan; V[a:, j] = 0; dl[j] = True
    for j in r.choice(m, m // 10, replace=False): a = r.integers(100, n - 50); V[a:a + 30, j] = 0
    F = pd.DataFrame(C.copy()); F.loc[:, dl] = F.loc[:, dl].ffill(); meta = pd.DataFrame(dict(name="가", market="KOSPI", note=np.where(dl, "delisted", "")), index=tick)
    return Mkt(types.SimpleNamespace(CU=C, CF=F.values, VU=V, dates=ds, tick=tick, meta=meta, ks_r20=pd.Series(r.normal(0, 5, n)).values))


def brute(e, M, h, f):
    """느린 반복문으로 다시 — 날마다 사건 평균 − 유니버스 평균."""
    out = {}
    for i in sorted(set(e.i)):
        val = {}
        for k in range(M.m):
            if i + 1 + h >= M.n or not (M.C[i, k] >= 1000 and M.V[i, k] > 0 and M.V[i + 1, k] > 0 and M.C[i + 1, k] == M.C[i + 1, k]): continue
            w = M.C[: i + 2 + h, k]; p = w[-1]
            if p != p:
                if not M.dl[k]: continue
                p = w[~np.isnan(w)][-1]
            prev = w[: i + 1][~np.isnan(w[: i + 1])][-1]; bad = False
            for x in w[i + 1:]:
                if x == x: bad |= abs(x / prev - 1) > 0.35; prev = x
            if not bad: val[k] = f((p / M.C[i + 1, k] - 1) * 100)
        s = [val[k] for k in e.k[e.i == i] if k in val]
        if s: out[i] = np.mean(s) - np.mean(list(val.values()))
    return out


def trust():
    ok(T.selfcheck(), "자체 점검"); E0 = T.events()[0]; M = fake_market(E0.stock); ok(M.dates[-1] == "20260911", "끝을 자름"); ok(np.isnan(M.C).any() and (M.up | M.dn).any() and (np.isnan(M.C) != np.isnan(M.F)).any(), "꾸민 판에 정지·상폐·±35% 가 실제로 있다"); E, e, n, lost = T.prepare(M); ok(n["남음"] == len(e) > 1400, "배정"); t0 = time.time()
    s = e.sample(12, random_state=1)
    for h, f in ((5, lambda r: float(r > 0) * 100), (40, lambda r: r)):
        D = daily(excess(s, M, h, up if h == 5 else None)); b = brute(s, M, h, f); ok(sorted(b) == list(D.index) and np.allclose([b[i] for i in D.index], D.x), f"반복문 대조 {h}일")
    cnt = T.count(M, E, e, n, lost); ok(sum(cnt["funnel5"].values()) == len(e) == sum(cnt["funnel40"].values()) and cnt["funnel5"]["통과"] == cnt["pass5"]["events"], "깔때기 합"); ok(set(cnt["h2"]["cells"]) == set("하중상"), "R 칸"); ok(cnt["delist40"]["남음"] > 0 and cnt["funnel40"]["±35% 위만"] > 0 and cnt["funnel40"]["±35% 아래만"] > 0 and cnt["funnel5"]["끝 가격 없음(정지)"] > 0 and cnt["stop"] is False, "상폐·점프·정지 건수"); few = T.join(M, e[:150], dict(metric={})); ok(few["h1"]["label"] == "표본 부족" and few["h2"] is None and "d" not in few["h1"], "표본 부족이면 값을 내지 않는다")
    c1 = T.calibrate(M, e, reps=60); c2 = T.calibrate(M, e, reps=60); ok(c1 == c2, "눈금은 다시 돌려도 같다"); ok(set(c1["metric"]) == {"up5", "T4", "x40"} and all(v["month"] <= .25 for v in c1["metric"].values()), "눈금 세 지표"); print("  눈금 60벌×2", c1["metric"], f"{time.time() - t0:.0f}s")
    cal = dict(metric={q: dict(k=1.0) for q in ("up5", "T4", "x40")}); r = T.join(M, e, cal); ok(json.dumps(clean(r), sort_keys=True) == json.dumps(clean(T.join(M, e, cal)), sort_keys=True), "결합은 다시 돌려도 같다")
    ok(r["h1"]["events"] == cnt["pass5"]["events"] and r["h1"]["days"] == cnt["pass5"]["days"], "결합 표본 = 미리 센 수"); ok(r["h1"]["label"] in ("노이즈(재확인 못 함)", "기움", "역방향"), "난수에서는 재확인이 안 나온다"); ok(clean(r["thin300"]) == clean(cnt["thin300"]) and cnt["thin_note"] in r["foot"], "300종목 미만 목록이 건수 단계와 결합에서 같다"); w = T.join(M, e, dict(metric={q: dict(k=2.0) for q in ("up5", "T4", "x40")})); ok(np.isclose(w["h1"]["hi"] - w["h1"]["lo"], 2 * (r["h1"]["hi"] - r["h1"]["lo"])) and np.isclose(w["h1"]["hi98"] - w["h1"]["lo98"], 2 * (r["h1"]["hi98"] - r["h1"]["lo98"])), "배수가 95%·98.33% 폭에 다 걸린다")
    P = fake_market(E0.stock, shift={(d.replace("-", ""), s): .02 for d, s in zip(E0.dt[E0.main], E0.stock[E0.main])}); _, e2, *_ = T.prepare(P); z = T.join(P, e2, cal); ok(z["h1"]["label"] == "재확인" and z["h1"]["d"] > 20, "심은 효과는 잡힌다"); t0 = time.time(); A = T.aux(M, E, e, cal); ok({k.split()[0] for k in A} - {"구간"} == {str(j) for j in range(1, 25)}, "병기 24줄이 다 나온다"); json.dumps(clean(A)); print(f"  병기 {time.time() - t0:.0f}s")


def retire():
    ok(R.selfcheck(), "자체 점검"); E0 = R.events()[0]; M = fake_market(E0.stock); E, C, K, e, info = R.prepare(M); ok(info["place_457"]["남음"] == len(e) > 400, "배정"); print("  꾸민 판에서 달라진 접수번호", len(info["added"]), len(info["dropped"]))
    s = e.sample(12, random_state=1); D = daily(excess(s, M, 40)); b = brute(s, M, 40, lambda r: r); ok(np.allclose([b[i] for i in D.index], D.x), "반복문 대조 40일"); cnt = R.count(M, e, info); ok(sum(cnt["funnel"].values()) == len(e), "깔때기 합"); days = R.calibrate_days(M); ok(sum(c for _, c in days) == 432 and all(len(x) == 2 for x in days), "눈금에는 날짜와 건수만")
    t0 = time.time(); c1 = R.calibrate(M, days, reps=150); ok(c1 == R.calibrate(M, days, reps=150), "눈금은 다시 돌려도 같다"); print("  눈금 150벌×2", c1["rate"], c1["method"], c1["k"], f"{time.time() - t0:.0f}s"); old = R.cluster_t, R.quarter4
    R.cluster_t = lambda v, y: (v.mean() - .4 * abs(v.mean()) - 1e-3, v.mean() + .4 * abs(v.mean()) + 1e-3); R.quarter4 = lambda v, q: (v.mean() - .2 * abs(v.mean()), v.mean() + .2 * abs(v.mean()))
    try: c3 = R.calibrate(M, days, reps=100)
    finally: R.cluster_t, R.quarter4 = old
    ok(c3["method"] == "연도 묶음 t" and c3["k"] > 1 and c3["rate_after"] <= .05 and np.isclose(c3["k"] * 20, round(c3["k"] * 20)), "둘 다 넘으면 덜 넘는 쪽을 0.05 걸음으로 넓힌다")
    r = R.join(M, e, c1); ok(json.dumps(clean(r), sort_keys=True) == json.dumps(clean(R.join(M, e, c1)), sort_keys=True), "결합은 다시 돌려도 같다"); ok(set(r["methods"]) == set(R.METHODS) and r["label"] == R.lowest([v["label"] for v in r["methods"].values()]), "세 구간법 가운데 가장 낮은 라벨"); ok(r["main"]["events"] == cnt["passed"]["events"] and r["main"]["p5"]["events"] == cnt["liquid_events"], "결합 표본 = 미리 센 수")
    X = R.tables(M, e); z = [M.day(int(i), 40)[1][k] - M.day(int(i), 40)[1][M.day(int(i), 40)[0]].mean() for i, k in zip(X[2].i, X[2].k) if R.liquid(M)(i)[k]]; ok(np.isclose(np.median(z), X[3].median()), "P6 의 5억 표본도 유니버스 전체 평균을 뺀다")
    t0 = time.time(); A = R.aux(M, E, C, K, e, c1, M); ok({k.split()[0] for k in A} - {"구간"} == {str(j) for j in range(1, 26)} - {"24"}, "병기 25줄(24 는 결합 때)"); ok(A["13 2026-01-01~03-05"]["ci"][0] != A["13 2026-01-01~03-05"]["ci"][0] and "ci_month" in A["13 2026-01-01~03-05"], "해가 하나면 월 블록 구간을 나란히"); few = R.join(M, e[:100], c1); ok(few["label"] == "표본 부족" and "main" not in few, "표본 부족이면 값을 내지 않는다"); ok(info["from_432"]["시작"] == 432 == info["from_432"]["남음"] + sum(info["from_432"]["까닭"].values()), "432건 깔때기 합"); json.dumps(clean(A)); print(f"  병기 {time.time() - t0:.0f}s")


if __name__ == "__main__":
    t = time.time(); {"trust": trust, "retire": retire}[sys.argv[1]](); print(f"{sys.argv[1]} 처음부터 끝까지(꾸민 가격) {N}개 통과 · {time.time() - t:.0f}s")
