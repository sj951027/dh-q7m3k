# -*- coding: utf-8 -*-
"""test_extra.py — 상수 · 라벨을 만드는 줄 · 눈금 규칙 · 꼬리표 · 병기 값을 따로 셈해 맞춘다(독립 검토가 코드를 149곳 틀리게 바꿔 보고 만든 시험). 꾸민 자료만.
  python -X utf8 test_extra.py trust | retire"""
import sys, types
import numpy as np, pandas as pd
import lock
from common import *
import common as Cm, trust_calc as T, retire_calc as R
from test_calc import mk, flat, ev, panel, WK
from test_e2e import fake_market
F = []
def ok(c, m):
    if not c: F.append(m)
def chk(name):
    def d(f):
        try: f()
        except Exception as e: F.append(f"{name}: {type(e).__name__} {e}"[:120])
    return d
class patch:
    def __init__(s, o, **k): s.o, s.k = o, k
    def __enter__(s): s.old = {a: getattr(s.o, a) for a in s.k}; [setattr(s.o, a, b) for a, b in s.k.items()]
    def __exit__(s, *a): [setattr(s.o, a, b) for a, b in s.old.items()]
near = lambda a, b: abs(a - b) < 1e-9

@chk("상수")
def _():
    ok((CUT, BAD, JUMP, PEN, AMT, NB, FAMILY, SEED_FAKE, N_FAKE, LIMIT) == ("20260911", ("084440", "052670", "036220", "101970", "198940"), .35, 1000., 5e8, 2000, 3, 20261228, 1000, .06), "상수 common")
    ok((T.SPLIT, T.H5, T.H40, T.AMT_LO, T.AMT_HI, T.LOOKBACK, T.MIN_PRIOR, T.MIN_LAYER) == ("20200101", 5, 40, 2e9, 5e9, 365, 60, 10), "상수 trust")
    ok((R.H, R.GAP, R.FLOOR, R.COST, R.MIN_DAYS, R.MIN_EVENTS, R.YEAR_N, R.YEAR_SHARE, R.MIN_YEARS) == (40, 40, .1, .5, 200, 300, 20, .7, 3), "상수 retire")

@chk("공통")
def _():
    v = np.random.default_rng(1).normal(1, 5, 400); q = np.array([f"{2016 + j // 40}Q{1 + (j // 10) % 4}" for j in range(400)]); a, b = quarter4(v, q), quarter4(v, q, 2.0); ok(np.allclose(b, widen(v.mean(), a, 2.0)), "분기 배수")
    ok(np.allclose(widen(1., (0., 3., -1., 4.), 1.5), (-.5, 4., -2., 5.5)), "98.33% 도 넓힘")
    C = flat(); C[13:, 0] *= 1.5; C[13:, 1] *= .5; f = funnel(ev(mk(C), [(10, 0), (10, 1), (11, 1)]), mk(C), 5); ok((f["±35% 위만"], f["±35% 아래만"]) == (1, 2), "깔때기 위/아래")
    M = mk(flat(900, 2)); d = ["20180131", "20180330", "20180402", "20181231"]; e, *_ = place(pd.DataFrame(dict(rcept_no=[x + "000001" for x in d], stock="100000", dt=d)), M); ok(list(e.q) == ["2018Q1", "2018Q1", "2018Q2", "2018Q4"] and list(e.month) == ["201801", "201803", "201804", "201812"], "분기·달 이름")
    C = flat(m=4); C[16, 1] = 10500; C[16, 2] = 10300; X = excess(ev(mk(C), [(10, 1), (10, 2)]), mk(C), 5); ok(near(daily(X).v.iloc[0], 4.0) and near(daily(X).x.iloc[0], 2.0), "하루 평균(합 아님)")
    C = flat(m=1); C[12:, 0] = 6500.; ok(mk(C).day(10, 5)[0][0], "정확히 −35% 는 남는다")
    C = flat(); C[14:20, 0] = 4000; C[20:, 0] = np.nan; ok(mk(C, dl=(0,)).day(10, 5, jump="real")[0][0], "상폐 앞 15일 안의 급락은 진짜 손실로 남긴다")

@chk("금융 포함 판")
def _():
    seen = []; P = panel(flat(30)); fake = lambda **k: (seen.append(tenyr._is_universe), P)[1]; tok = lock.Token(lock._KEY, "retire", "aux", "x"); old = tenyr._is_universe
    with patch(tenyr, load_panel=fake, DB=str(lock.PRICE_DB)): a = load_real(tok); b = load_real(tok, fin=True)
    f = lambda g: [g("100000", "KOSPI", n) for n in ("가은행", "메리츠금융지주", "가리츠", "나스팩1호", "다SPAC", "가")]; ok(f(seen[0]) == [False] * 5 + [True] and f(seen[1]) == [True, True, False, False, False, True] and tenyr._is_universe is old and a.token is tok and b.rule is with_fin, "금융 포함 판의 이름 거름(메리츠는 리츠가 아니다)")

@chk("신탁 칸")
def _():
    V = np.full((120, 3), 1000.); V[60:62, 0] = 0; C = flat(m=3); C[70, 1] = 999; M = mk(C, V); e = T.amount_ratio(ev(M, [(70, 0), (70, 1), (70, 2)], amt=1e9), M); ok(list(e.pool) == [False, False, True], "경계에 드는 조건")
    C = flat(m=6); V = np.full((120, 6), 1000.); V[:, 0:2] = 1; V[60:62, 0:2] = 0; V[:, 2] = 1e3; V[:, 3] = 2e3; V[:, 4] = 3e3; V[:, 5] = 4e3; ok(T.amount_layer(mk(C, V), 70, 2) == "하", "층 유니버스는 거래 없는 날 조건을 건다")
    n = 12; X = pd.DataFrame(dict(i=0, k=0, x=[3.] * 30 + [1.] * n + [5.] * n + [1.] * n, cell=["상"] * 30 + ["하"] * n + ["상"] * n + ["하"] * n)); it = iter(["하"] * (30 + n) + ["중"] * 2 * n)
    with patch(T, amount_layer=lambda *a: next(it)): ok(near(T.layers(X, None)[1], 3.0), "층 단순 평균(건수 가중 아님)")

@chk("신탁 눈금")
def _():
    # 종목 0 = 5일마다 늘 오른다(온 기간) · 1 = 떨어진다, 도중에 시세가 끊긴다 · 2~3 = 짧다
    n = 200; C = np.full((n, 4), 10000.); C[:, 0] = 10000 * 1.001 ** np.arange(n); C[:, 1] = 10000 * .999 ** np.arange(n); C[90:, 1:] = np.nan; M = mk(C); rows = [(30, 0), (60, 0)]
    e = ev(M, rows, corp="a", cell="상"); got = []
    def bd(v, b, k=NB): got.append(np.array(v)); return np.zeros(k)
    with patch(T, block_dist=bd): T.calibrate(M, e, reps=30)
    full = daily(excess(e, M, 5, up)).x.values; ok(all(np.allclose(g, full) for g in got[::2]), "눈금: 끝(+41)까지 시세가 있는 종목만 받는다")
    C = np.full((n, 4), 10000.); C[:, 0] = 10000 * 1.001 ** np.arange(n); M = mk(C); e = ev(M, rows * 1, corp="a", cell="상"); got.clear()
    with patch(T, block_dist=bd): T.calibrate(M, e, reps=40)
    ok(all(near(g[0], g[1]) for g in got[::2]) and len({round(g[0], 6) for g in got[::2]}) > 1, "눈금: 한 회사의 날짜는 같은 종목으로 통째로")
    e = pd.concat([ev(M, [(30, 0)], corp=c, cell="상") for c in "abcdef"], ignore_index=True); e2 = pd.concat([e, ev(M, [(60, 0)], corp="g", cell="상")], ignore_index=True); got.clear()
    with patch(T, block_dist=bd): T.calibrate(M, e2, reps=40)
    ok(all(np.abs(g).max() <= 75 + 1e-9 for g in got[::2]), "눈금: 같은 날은 평균(합 아님)")
    lots = pd.concat([ev(M, [(20 + 2 * j, 0)], corp=str(j), cell="상" if j % 2 else "하") for j in range(30)], ignore_index=True); wide = lambda *a, **k: (-1e9, 1e9); r = np.random.default_rng(0)
    with patch(T, cluster_t=wide, cluster_t_diff=wide, block_dist=lambda v, b, k=NB: np.asarray(v).mean() * r.uniform(.9, 1.1, k), diff_dist=lambda a, ba, b, bb, k=NB: (a.mean() - b.mean()) * r.uniform(.9, 1.1, k)): c = T.calibrate(M, lots, reps=40)
    ok(not c["stop"] and all(v["k"] > 1 for v in c["metric"].values()), "눈금: 월 블록만 넘으면 넓히고, 멈춤은 둘 다 넘을 때만")
    tight = lambda v, *a, **k: (np.mean(v) - 1e-12, np.mean(v) + 1e-12); wd = lambda v, b, k=NB: np.linspace(-1e9, 1e9, k); nd = lambda v, b, k=NB: np.linspace(np.mean(v) * .9, np.mean(v) * 1.1, k)
    tdiff = lambda a, ba, b, bb, **k: tight([np.mean(a) - np.mean(b)]); ndiff = lambda a, ba, b, bb, k=NB: np.linspace(.9, 1.1, k) * (np.mean(a) - np.mean(b)); wdiff = lambda a, ba, b, bb, k=NB: np.linspace(-1e9, 1e9, k)
    M9 = mk(np.cumprod(1 + np.random.default_rng(8).normal(0, .02, (n, 12)), 0) * 10000); G = lambda **k: patch(T, **{**dict(block_dist=wd, cluster_t=wide, diff_dist=wdiff, cluster_t_diff=wide), **k})
    with G(): c = T.calibrate(M9, lots, reps=20); ok(not c["stop"] and not c["h2_hold"] and not T.held(c), "눈금: 다 통과하면 그대로")
    zero = lambda a, ba, b, bb, k=NB: np.full(k, np.mean(a) - np.mean(b))
    with G(diff_dist=zero): c = T.calibrate(M9, lots, reps=20); ok(c["stop"] is True and not c["h2_hold"] and any("못 잼" in t for t in c["why"]), "눈금: 폭 0 구간은 보류가 아니라 전체 멈춤(까닭을 적는다)")
    with G(diff_dist=ndiff, cluster_t_diff=tdiff): c = T.calibrate(M9, lots, reps=20); ok(c["metric"]["x40"]["stop"] and c["h2_hold"] and T.held(c) and c["stop"] is False, "눈금: x40 차만 둘 다 넘으면 H2 만 보류 · 전체는 안 멈춤")
    with G(diff_dist=ndiff): c = T.calibrate(M9, lots, reps=20); ok(not c["h2_hold"] and c["metric"]["x40"]["k"] > 1 and not c["stop"], "눈금: x40 의 월 블록만 넘으면 보류가 아니라 넓히기")
    with G(block_dist=nd, cluster_t=tight): c = T.calibrate(M9, lots, reps=20); ok(c["stop"] is True and not c["h2_hold"], "눈금: H1 지표가 둘 다 넘으면 전체 멈춤")
    def only(which):
        a, b = [0], [0]          # up5·T4 가 번갈아 불리므로 한쪽만 넘게 한다
        def bd2(v, m, k=NB): a[0] += 1; return nd(v, m, k) if a[0] % 2 == which else wd(v, m, k)
        def ct2(v, y, p=.975): b[0] += 1; return tight(v) if b[0] % 2 == which else wide()
        return bd2, ct2
    for which, nm in ((1, "up5"), (0, "T4")):
        x, y = only(which)
        with G(block_dist=x, cluster_t=y): c = T.calibrate(M9, lots, reps=20); ok(c["stop"] is True and c["metric"][nm]["stop"] and sum(z["stop"] for z in c["metric"].values()) == 1, f"눈금: {nm} 하나만 둘 다 넘어도 전체 멈춤")

def through(mod, axis, M, prep, fake):
    """main() 을 꾸민 판으로 통과시켜 로그를 모은다 — 저장 → 끝남 기록 → 출력 순서도 본다. 진짜 잠금·파일은 안 건드린다."""
    import contextlib, io, tempfile, json
    from pathlib import Path
    d = Path(tempfile.mkdtemp()); (d / f"{axis}_calibrate.json").write_text(json.dumps(dict(method="연도 묶음 t", k=1., fake_median=[0], metric={q: dict(k=1., stop=False) for q in ("up5", "T4", "x40")}))); out, av = {}, sys.argv
    for s in ("count", "join"):
        b, seq = io.StringIO(), []; sys.argv = ["x", s, "--price-join"]; fk = {k: v for k, v in fake.items() if k == s}
        try:
            with patch(lock, OUT=d, require=lambda *q: "t", finish=lambda t: seq.append("끝남")), patch(mod, load_real=lambda *q, **k: M, prepare=lambda m: prep, same_n=lambda *q: None, save=lambda *q: seq.append("저장"), report=lambda r: (seq.append("출력"), Cm.report(r)), **fk), contextlib.redirect_stdout(b): mod.main()
        finally: sys.argv = av
        ok(seq == ["저장", "끝남", "출력"], f"{axis} {s}: 저장 → 끝남 기록 → 출력"); out[s] = b.getvalue()
    return out

def T_real():
    E0 = T.events()[0]; M = fake_market(E0.stock); E, e, n, lost = T.prepare(M); c = lambda **k: dict(metric={q: dict(k=k.get(q, 1.)) for q in ("up5", "T4", "x40")}); a, b = T.join(M, e, c()), T.join(M, e, c(up5=1.2, T4=1.4, x40=1.6)); w = lambda z, l, h: z[h] - z[l]
    ok(np.isclose(w(b["h1"], "lo", "hi"), 1.2 * w(a["h1"], "lo", "hi")) and np.isclose(w(b["h1"], "t4_lo", "t4_hi"), 1.4 * w(a["h1"], "t4_lo", "t4_hi")) and all(np.isclose(w(b["h2"], l, h), 1.6 * w(a["h2"], l, h)) for l, h in (("lo", "hi"), ("lo98", "hi98"))), "결합: 지표마다 제 배수")
    X5, X = excess(e, M, 5, up), excess(e, M, 40); D = X5.groupby("i").x.mean(); D4 = X.groupby("i").x.mean(); d = pd.Series([M.dates[i] for i in D.index], index=D.index); m = lambda c, s: X.x[(X.cell == c) & s].mean(); al = pd.Series(True, index=X.index); fr = X.date < "20200101"
    ok(near(a["h1"]["d"], D.mean()) and near(a["h1"]["t4"], D4.mean()) and near(a["h1"]["front"], D[d < "20200101"].mean()) and near(a["h1"]["back"], D[d >= "20200101"].mean()), "결합: H1 점추정·앞·뒤(날 동일가중)")
    ok(near(a["h2"]["d"], m("상", al) - m("하", al)) and near(a["h2"]["front"], m("상", fr) - m("하", fr)) and near(a["h2"]["back"], m("상", ~fr) - m("하", ~fr)), "결합: H2 = 상−하 · 앞·뒤")
    ok(near(a["abs21"]["d"], X.x[X.amt >= 5e9].mean() - X.x[X.amt <= 2e9].mean()) and a["abs21"]["n_hi"] == (X.amt >= 5e9).sum(), "결합: 절대 금액 칸(그날 합 · 이상/이하)"); ok(near(a["no_202003"], D[~d.str.startswith("202003")].mean()), "결합: 2020-03 뺀 값")
    L = np.array([M.liquid[i, k] and M.amt[i, k] >= 5e8 for i, k in zip(X5.i, X5.k)]); L4 = np.array([M.liquid[i, k] and M.amt[i, k] >= 5e8 for i, k in zip(X.i, X.k)]); ok(near(a["liquid"]["d"], X5[L].groupby("i").x.mean().mean()) and near(a["liquid"]["median_x40"], X.x[L4].median()), "결합: 5억 꼬리표 — 대조는 유니버스 전체 · 거래 없는 날 조건")
    tenyr.reset_rng(); z = daily(X5); ok(np.allclose(np.percentile(block_dist(z.x, z.month), [2.5, 97.5]), [a["h1"]["lo"], a["h1"]["hi"]]), "난수 순서: up5 가 첫 번째")
    hc = c(); hc["metric"]["x40"]["stop"] = True; z = T.join(M, e, hc); s = str(clean({k: v for k, v in z["h2"].items()})); ok(z["h2"] == dict(label="측정 보류(눈금 미달)", held=True) and z["abs21"] is None, "H2 보류: 값을 하나도 내지 않는다")
    ok(clean(z["h1"]) == clean(a["h1"]) and clean(z["alt"]) == clean(a["alt"]) and clean(z["liquid"]) == clean(a["liquid"]) and [t for t in a["tags"] if "H2" not in t] == z["tags"], "H2 보류: H1 쪽 값·라벨·98.33% 구간·꼬리표는 그대로(분모 3 유지)"); ok(T.FOOT["20200110000246"] in a["foot"] and T.FOOT["20200110000246"] not in z["foot"] and T.FOOT["trust_c"] in z["foot"], "보류면 병기 24 각주를 뺀다"); few = T.join(M, e[:150], c()); ok(T.FOOT["trust_c"] in few["foot"] and any("300종목" in t for t in few["foot"]), "표본 부족이어도 각주는 남는다"); ok(any("측정 보류" in t and "분모 3" in t for t in z["foot"]) and not any("측정 보류" in t for t in a["foot"]), "H2 보류 각주")
    called = []
    with patch(T, layers=lambda *q: called.append(1), diff_dist=lambda *q: called.append(1), updown=lambda *q: called.append(1)): T.join(M, e, hc); za = T.aux(M, E, e, hc)
    ok(not called, "H2 보류: 결합과 병기에서 상−하 셈을 아예 부르지 않는다"); aa = T.aux(M, E, e, c()); h2k = [k for k in aa if k.split()[0] in ("21", "22", "23", "24")]; ok(all(clean(za[k]) == clean(aa[k]) for k in aa if k not in h2k) and all(za[k] is None for k in za if k.split()[0] in ("21", "22", "23", "24")) and {k.split()[0] for k in za} == {k.split()[0] for k in aa}, "H2 보류: 병기 1~20 은 그대로 · 21~24 는 비움")
    ok(any(t.startswith("유니버스 300종목 미만") and "20160101~20230531" in t for t in a["foot"]), "신탁 각주: 300종목 미만인 날"); base = T.h1_table; mkh = lambda **o: (lambda e, M, kU=1., kT=1., **kw: ((lambda t: ({**t[0], **(o["f"](kw))}, *t[1:]))(base(e, M, kU, kT, **kw))))
    with patch(T, h1_table=mkh(f=lambda kw: dict(label="기움" if kw.get("dead") == "drop" else "재확인"))): ok(any("갈린다" in t for t in T.join(M, e, c())["tags"]), "꼬리표: 상폐 뺀 값으로 라벨이 갈리면")
    with patch(T, h1_table=mkh(f=lambda kw: dict(lo=1., ylo=0.))): ok(any("해 묶음" in t for t in T.join(M, e, c())["tags"]), "꼬리표: 해 묶음이 0 을 걸치면")
    ex = T.excess
    with patch(T, block4=lambda m, d, k=1.: (1.,) * 4, excess=lambda e, M, h, f=None, **kw: ex(e, M, h, f, **kw).assign(x=-1. if h == 40 else 1.)): ok(any("살 수 있는" in t for t in T.join(M, e, c())["tags"]), "꼬리표: 하단·중앙값 가운데 하나만 0 이하여도")
    with patch(T, h1_table=mkh(f=lambda kw: dict(lo=-1., hi=5., ylo=.5, yhi=4.))): ok(any("H1 구간 방법이 갈린다 — 해 묶음만" in t for t in T.join(M, e, c())["tags"]), "꼬리표: 해 묶음만 0 을 벗어나도 적는다")
    ud0 = T.updown
    with patch(T, updown=lambda *q: {**ud0(*q), "lo": .1, "hi": 2., "ylo": -1., "yhi": 3.}): ok(any("H2 구간 방법이 갈린다 — 월 블록만" in t for t in T.join(M, e, c())["tags"]), "꼬리표: H2 도 방법이 갈리면")
    say = through(T, "trust", M, (E, e, n, lost), dict(calibrate=lambda *q: dict(stop=False), join=lambda *q: dict(foot=["각주 — 하나", "둘"]))); ok("유니버스 300종목 미만" in say["count"] and "20170811000160" not in say["count"] and "각주 — 하나\n둘" in say["join"], "로그: 건수에는 300종목 각주 · 결합에는 각주 전부")
    cnt = T.count(M, E, e, n, lost); z = e.copy(); z.loc[z.index[(z.n_prior < 60) & z.pool][0], "pool"] = False; z["R"] = z.R.where(z.pool | ~e.pool); ok(T.count(M, E, z, n, lost)["h2"]["short"] == cnt["h2"]["short"] - 1, "건수: 60건 미만은 조건을 채운 것만"); ok(cnt["h2"]["short"] == sum(1 for p, q in zip(e.pool, e.n_prior) if p and q < 60), "건수: 60건 미만"); A = T.aux(M, E, e, c()); g = lambda s, h, f=None, **k: daily(excess(s, M, h, f, **k)).x.mean()
    ok(near(A["15 t+2 진입"]["T4"]["d"], g(e, 40, delay=2)), "병기15"); ok(near(A["16 비용 뺀 T4"]["0.5" if "0.5" in A["16 비용 뺀 T4"] else .5]["d"], D4.mean() - .5), "병기16"); ks = M.ks[e.i.values]; ok(near(A["11 칸별"]["A(≤−5)"]["T4"]["d"], g(e[ks <= -5], 40)), "병기11")
    last, keep = {}, []
    for a_, c_, i in zip(e.index, e.corp, e.i):
        s = c_ not in last or i > last[c_] + 61; keep.append(s)
        if s: last[c_] = i
    ok(near(A["8 60거래일 안 뒤 사건 뺌"]["T4"]["d"], g(e[keep], 40)), "병기8"); s = e.assign(i=e.i - 120); ok(near(A["13 가짜 날짜 120일 전"]["T4"]["d"], g(s[s.i >= 0], 40)), "병기13")
    r = []
    for i, k in zip(e.i, e.k):
        dd = M.day(int(i), 5)
        x = (M.C[i + 1] / M.C[i - 1] - 1) * 100
        if dd[0][k] and x[k] == x[k]: r.append((i, x[k] - np.nanmean(x[dd[0]])))
    ok(near(A["14 못 먹는 몫(t−1→t+1)"]["d"], pd.DataFrame(r).groupby(0)[1].mean().mean()), "병기14"); ok(A["18 같은 거래대금 3분위 대조"]["T4"]["d"] != D4.mean(), "병기18");
    seen = []; ce = T.cells
    with patch(T, cells=lambda x, v="R", **k: (seen.append(x.copy()) if v == "CAPR" else None, ce(x, v, **k))[1]): T.aux(M, E, e, c())
    z = seen[0].iloc[0]; ok(np.isclose(z.CAPR, z.amt / (z.own / (z.own_rt / 100) * M.C[z.i, z.k])), "병기24 시총")

@chk("소각 판단")
def _():
    d = [f"{y}{m:02d}15" for y in (2021, 2022, 2023, 2024, 2025) for m in range(1, 13) for _ in range(4)]; D = pd.DataFrame(dict(x=2., v=2., b=0., n=2, date=d)); D["i"] = range(len(D)); D["month"], D["year"] = D.date.str[:6], D.date.str[:4]; D["q"] = D.year + "Q1"
    X = pd.DataFrame(dict(x=[1.] * 10)); X5 = pd.Series([1.] * 10); D5 = D.copy()
    def J(i1=(1., 3., .5, 4.), i5=(1., 3., .5, 4.), D=D, X=X, X5=X5):
        with patch(R, interval=lambda z, m, k=1.: i5 if z is D5 else i1): return R.judge(D, D5, X, X5, "연도 묶음 t", 1.)["P"]
    ok(all(J().values()), "P1~P6 다 섬"); ok(not J(i1=(.5, 3., .1, 4.))["P1"] and not J(i1=(.4, 3., .1, 4.))["P1"], "P1 하단 > 0.5(같으면 미달)"); ok(not J(i1=(1., 3., 0., 4.))["P2"], "P2 98.33% 하단"); ok(J(i5=(1., 3., -1., 4.))["P5"] and not J(i5=(0., 3., -1., 4.))["P5"], "P5 95% 하단")
    z = D.copy(); z.loc[z.date < "20230101", "x"] = -1.; ok(not J(D=z)["P3"], "P3 둘 다 양"); z = D.copy(); z.loc[z.year == "2023", "x"] = -9.; ok(not J(D=z)["P3"], "P3 뒤 = 2023~")
    z = D.copy(); z.loc[z.year == "2021", "x"] = -1.; ok(J(D=z)["P4"], "P4 다섯 중 넷"); z = z[z.year < "2025"]; ok(J(D=z)["P4"], "P4 넷 중 셋이면 됨"); z = D[D.year < "2023"]; ok(not J(D=z)["P4"], "P4 해가 셋 미만이면 미달")
    z = D.copy(); z["n"] = 1; z = z[(z.year != "2021") | (z.i < 12)]; z.loc[z.year == "2021", "x"] = -1.; z.loc[z.year == "2022", "x"] = -1.; ok(J(D=z)["P4"] == (3 / 4 >= .7), "P4 20건 미만인 해는 안 셈"); z = D.groupby("year").head(12).copy(); z["n"] = 2; ok(J(D=z)["P4"], "P4 20건은 사건 수(날 수 아님)")
    ok(not J(X=pd.DataFrame(dict(x=[-1.] * 6 + [99.] * 4)))["P6"] and not J(X5=pd.Series([-1.] * 6 + [99.] * 4))["P6"], "P6 중앙값 · 둘 다")
    e = pd.DataFrame(dict(clean=True, body=True, pct_ostk=[.1, .0999], grp="단독")); ok(list(R.sample(e, True)) == [True, False], "규모 바닥 0.1% 이상")

@chk("소각 눈금")
def _():
    M = mk(np.cumprod(1 + np.random.default_rng(3).normal(0, .01, (200, 3)), 0) * 10000); got = []
    with patch(R, cluster_t=lambda v, y: (got.append(np.array(v)), (-9., 9.))[1], quarter4=lambda v, q: (-9., 9., -9., 9.)): c = R.calibrate(M, [(30, 3), (60, 3)], reps=20)
    ok(np.allclose(got, 0), "눈금: 겹치지 않게 뽑기"); ok(c["method"] == "연도 묶음 t" and c["k"] == 1., "눈금: 해 묶음이 6% 이하면 그것")
    need = iter([1.2] * 9 + [1.5] * 11 + [0] * 180); n2 = iter([9.] * 60 + [0] * 140); f = lambda it: (lambda v, y: (lambda m, k: (m - abs(m) / k, m + abs(m) / k) if k else (-9e9, 9e9))(v.mean(), next(it)))
    with patch(R, cluster_t=f(need), quarter4=lambda v, q: (*f(n2)(v, q), 0, 0)): c = R.calibrate(M, [(30, 1), (60, 2)], reps=200)
    ok(c["method"] == "연도 묶음 t" and c["k"] >= 1.5 and c["rate_after"] <= .05, "눈금: 덜 넘는 쪽을 5% 이하까지")

def R_real():
    E0 = R.events()[0]; M = fake_market(E0.stock); E, C, K, e, info = R.prepare(M); last, want = {}, set()
    for no, co, dt_, bd, gr, pc in sorted(zip(C.rcept_no, C.corp, C.dt, C.body, C.grp, C.pct_ostk)):
        i = int(np.searchsorted(M.dates, max(dt_.replace("-", ""), no[:8])))
        if i < M.n and (co not in last or i > last[co] + 41):
            last[co] = i
            if bd and gr == "단독" and pc >= .1: want.add(no)
    ok(set(e.rcept_no) == want, "간격은 그 회사의 깨끗한 사건 전체로(동반·규모 무관)")
    c = lambda q, k: dict(method=q, k=k, fake_median=[0]); a, b = R.join(M, e, c("연도 묶음 t", 1.)), R.join(M, e, c("연도 묶음 t", 1.3)); w = lambda r, q: r["methods"][q]["hi"] - r["methods"][q]["lo"]; w5 = lambda r, q: r["methods"][q]["p5"]["hi"] - r["methods"][q]["p5"]["lo"]
    ok(np.isclose(w(b, "연도 묶음 t"), 1.3 * w(a, "연도 묶음 t")) and np.isclose(w5(b, "연도 묶음 t"), 1.3 * w5(a, "연도 묶음 t")) and np.isclose(w(b, "분기 블록"), w(a, "분기 블록")) and np.isclose(w(b, "월 블록"), w(a, "월 블록")), "배수는 주 구간법에만 · P5 에도")
    ok(any(t.startswith("유니버스 300종목 미만") and "20160101~20251231" in t for t in a["foot"]), "소각 각주: 300종목 미만인 날"); say = through(R, "retire", M, (E, C, K, e, info), dict(join=lambda *q: dict(foot=["각주 — 하나"]))); ok("유니버스 300종목 미만" in say["count"] and "각주 — 하나" in say["join"], "소각 로그 각주"); cnt = R.count(M, e, info); ok(a["main"]["days"] == cnt["passed"]["days"], "사건일 동일가중(날 수)"); X = excess(e, M, 40); ok(near(a["main"]["T40"], X.groupby("i").x.mean().mean()), "T40 점추정")
    it = iter(["기움", "못 가름", "관측 후보"]); jd = R.judge
    with patch(R, judge=lambda *z: {**jd(*z), "label": next(it)}): ok(R.join(M, e, c("연도 묶음 t", 1.))["label"] == "못 가름", "라벨 = 셋 중 가장 낮은 것")
    L = lambda i: M.liquid[i] & (M.amt[i] >= 5e8); r = []
    for i, k in zip(e.i, e.k):
        o, v = M.day(int(i), 40); z = o & L(i)
        if z[k]: r.append((i, v[k] - v[z].mean()))
    ok(near(a["main"]["p5"]["d"], pd.DataFrame(r).groupby(0)[1].mean().mean()), "P5 대조 = 같은 두 조건 종목끼리"); A = R.aux(M, E, C, K, e, c("연도 묶음 t", 1.), M); g = lambda s, h=40, f=None, **k: daily(excess(s, M, h, f, **k)).x.mean()
    ok(near(A["17 5억 미만"]["d"], g(e, cond=lambda i: M.liquid[i] & (M.amt[i] < 5e8))), "병기17"); ok(near(A["18 −20% 이하 비율 차"]["d"], g(e, 40, lambda r: (np.asarray(r) <= -20) * 100.)), "병기18"); ok(near(A["9 같은 날 실적·배당·밸류업 없음"]["d"], g(e[~e.oth])), "병기9")
    s = e.assign(i=e.i - 60); ok(near(A["22 가짜 날짜 60일 전"]["d"], g(s[s.i >= 0])), "병기22 가짜 날짜"); y = C[C.clean & (C.grp == "단독") & (C.pct_ostk >= .1) & K[40]]; ok(near(A["13 2026-01-01~03-05"]["d"], g(place(y[(y.dt >= "2026-01-01") & (y.dt <= "2026-03-05")], M)[0])), "병기13")
    U = E[E.clean | E.unk]; seen = []; pc = R.place
    with patch(R, place=lambda s, m: (seen.append(set(s.rcept_no)), pc(s, m))[1]): R.aux(M, E, C, K, e, c("연도 묶음 t", 1.))
    ok(sum("20251107800246" in z for z in seen) == 1, "병기12 — '못 가림' 가운데 단독·본체인 한 건이 그 줄에만 든다"); hot = [a_ for a_, i, k in zip(e.index, e.i, e.k) if (lambda v, o: v[k] == v[k] and (v[o & ~np.isnan(v)] < v[k]).mean() >= .8)(M.C[i - 1] / M.C[i - 21], M.base(int(i)))]; ok(hot and near(A["22 접수 전 20일 상위 20%만"]["d"], g(e.loc[hot])), "병기22 상위 — 순위는 진입 뒤를 안 보는 종목으로")
    p = M.F; q = []
    for i, k in zip(e.i, e.k):
        dd = M.day(int(i), 60)
        full = ~np.isnan(p[i + 2:i + 62]).any(0) if dd is not None else None
        if dd is not None and dd[0][k] and full[k]: v = (p[i + 2:i + 62].min(0) / M.C[i + 1] - 1 <= -.15 + 1e-6) * 100.; q.append((i, v[k] - v[dd[0] & full].mean()))
    ok(near(A["25 Bust15_60"]["d"], pd.DataFrame(q).groupby(0)[1].mean().mean()), "병기25"); ok(A["23 진짜 손실 + 상폐 −90%"]["d"] != A["23 진짜 손실 남김"]["d"], "병기23 상폐 −90%")

@chk("진입 뒤를 안 본다")
def _():
    r = np.random.default_rng(4); C = np.cumprod(1 + r.normal(0, .01, (120, 60)), 0) * 10000; V = r.lognormal(9, 1, (120, 60)); e = ev(mk(C, V), [(60, j) for j in range(60)]); D = C.copy(); D[70:, np.argsort(C[59] / C[39])[-12:]] *= 2; ok((R.hot20(mk(C, V), e) == R.hot20(mk(D, V), e)).all(), "진입 뒤 가격을 바꿔도 '접수 전 상위 20%' 가 그대로"); ok([T.amount_layer(mk(C, V), 60, j) for j in range(60)] == [T.amount_layer(mk(D, V), 60, j) for j in range(60)], "거래대금 층도 그대로")
    d = [f"{y}{m:02d}15" for y in (2021, 2022, 2023, 2024, 2025) for m in range(1, 13) for _ in range(4)]; Z = pd.DataFrame(dict(x=2., v=2., b=0., n=2, date=d)); Z["i"] = range(len(Z)); Z["month"], Z["year"] = Z.date.str[:6], Z.date.str[:4]; Z["q"] = Z.year + "Q1"; Z.loc[Z.year < "2023", "x"] = -1.; Z.loc[Z.year == "2023", "x"] = 9.; ok(not R.judge(Z, Z, pd.DataFrame(dict(x=[1.])), pd.Series([1.]), "연도 묶음 t", 1.)["P"]["P3"], "P3 뒤는 2023 부터")

@chk("꾸민 판")
def _():
    M = fake_market(["100000"], filler=300); ok(np.isnan(M.C).any() and (M.up | M.dn).any(), "꾸민 판에 상폐·±35% 가 실제로 있다")
for nm, f in (("신탁 끝까지", T_real), ("소각 끝까지", R_real)):
    if nm[:2] == {"trust": "신탁", "retire": "소각"}.get(sys.argv[1], nm[:2]): chk(nm)(f)
print("실패 " + " · ".join(F) if F else "모두 통과"); sys.exit(bool(F))
