# -*- coding: utf-8 -*-
"""판정 계산부(research/lib/verdict_core.py)와 공통 틀 초안(research/verdict_common_20261226.py)의 규칙 시험 (꾸민 자료 — DB 불필요, 파일 안 씀)

고정하는 규칙:
  A. 잠금: 판정 전 모델은 값 계산 함수가 스스로 멈춘다 · 짝·창으로 돌아가는 길도 막는다 · main --show 는 자료를 읽기 전에 종료 5
  B. 앵커: ISO 주 첫 앵커 · 비겹침 · 창 닫힘 · **앵커를 고른 뒤에** 뺀다
  C. 순위 상관: 시장별 최소 조건 · 전 유니버스는 공통 앵커만 · 두 종가에 같은 표본 · 교집합 감도
  D. 라벨: 규약 §2 를 경계값마다 — 정본 스크립트의 label_of · v32a interpret 와 무작위 4천 벌 대조
  E. 끝까지 한 번: 답을 아는 꾸민 자료로 일간·주간 판정이 예상 라벨을 낸다 · 공식 종가 = DB 면 두 줄이 같다
실행: python tests/test_verdict_core.py"""
import contextlib
import dataclasses
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO)); sys.path.insert(0, str(REPO / "research"))
import verdict_common_20261226 as VC
from lib import ops_panel as op, verdict_core as vc

lb = vc.lb; n = 0


def ok(c, msg):
    global n
    assert c, f"FAIL: {msg}"
    n += 1


def raises(f, exc):
    try:
        f()
    except exc:
        return True
    return False


# ── 꾸민 자료: 종목마다 하루 성장률이 일정 → 어느 앵커에서도 수익 순위 = 성장률 순위 ───────────────────────────
DATES = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-08-03", periods=140)]; KS, QS = [f"0001{i:02d}" for i in range(12)], [f"0002{i:02d}" for i in range(12)]; ALL = KS + QS
RATE = {**{t: 0.003 + 0.0001 * i for i, t in enumerate(KS)}, **{t: 0.0001 * i for i, t in enumerate(QS)}}
CLOSE = pd.DataFrame({t: 1000 * np.exp(RATE[t] * np.arange(140)) for t in ALL}, index=DATES)


def scores(model, runs, sign=1, noise=0.0, seed=0, skip=lambda r, m: False):
    rng = np.random.default_rng(seed); out = []
    for r in runs:
        for m, tk in (("kospi", KS), ("kosdaq", QS)):
            if not skip(r, m):
                out += [(r, m, t, model, sign * RATE[t] + noise * rng.normal()) for t in tk]
    return pd.DataFrame(out, columns=["run_id", "market", "ticker", "model_id", "score"])


def make(spec, s, close=CLOSE, off=None, **kw):
    one = pd.DataFrame(1.0, index=close.index, columns=close.columns); mk = pd.Series({t: "KOSPI" if t in KS else "KOSDAQ" for t in close.columns})
    P = op.OpsPanel(dict(close=close, volume=one * 100, is_suspended=one * 0, shares=one * 1e6), mk, list(close.columns), spec.extra)
    D = dict(spec=spec, asof=P.dates[-1], panel=P, s=s, den=spec.den_pre, partial=set(), dbl=set(), excl=set(), specs={}, manual={}, **kw)
    if spec.official:
        D.update(off=close if off is None else off, stale=one > 9, ev={}, sh=one * 1e6, flows_last="99999999")
    return VC.prepare(D)


# ── A ────────────────────────────────────────────────────────────────────
ok({k for k, v in VC.SPECS.items() if v.pending} == {"ls_t1", "lv_e_w2"}, "잠긴 것은 남은 판정 둘")
L = VC.lock_reason
ok(L(VC.SPECS["ls_t1"], "20261224") and L(VC.SPECS["lv_e_w2"], "20261224"), "판정 전 모델은 잠김")
ok(L(VC.SPECS["lv_e_w1"], "20261103") is None and L(VC.SPECS["lv_e_w1"], "20261104"), "1차 창 이름으로 2차 창 첫날에 들어가면 잠김(하루 앞은 열림)")
ok(L(dataclasses.replace(VC.SPECS["lv_e_w1"], model="lv_b", pair=None), "20261224") and L(dataclasses.replace(VC.SPECS["lv_e_w1"], model="lv_a", pair="lv_b"), "20261224"), "짝 lv_b 로 돌아가는 길도 잠김")
ok(all(L(v, v.asof) is None for v in VC.SPECS.values() if not v.pending) and L(VC.SPECS["sv_b"], None), "끝난 판정은 열림 · asof 가 없으면 잠김")
ok(L(dataclasses.replace(VC.SPECS["sv_b"], model="ls_t1", track="large"), "20261224"), "이름만 바꾼 대형도 잠김")
ok(L(dataclasses.replace(VC.SPECS["ls_t1"], model="ls_x", pending=False), "20261224"), "이름이 다른 대형도 같은 점수라 잠김")
_open = {k: dataclasses.replace(v, pending=False) for k, v in VC.SPECS.items()}
ok("섞인다" in L(_open["lv_e_w1"], "20261104", _open) and L(_open["lv_e_w1"], "20261103", _open) is None and L(_open["lv_e_w2"], "20261230", _open) is None, "잠금을 다 풀어도 두 창은 안 섞인다")
for a_ in (["--spec", "ls_t1"], ["--spec", "ls_t1", "--asof", "2026-12-23"]):
    with contextlib.redirect_stderr(io.StringIO()): ok(raises(lambda: VC.main(a_), SystemExit), "--asof 가 없거나 꼴이 틀리면 자료를 읽기 전에 멈춘다")
S0 = scores("ls_t1", DATES); Dl = make(VC.SPECS["ls_t1"], S0)
ok(raises(lambda: VC.series(Dl, "DB"), VC.Locked) and raises(lambda: VC.show(Dl, P=lambda *a: None), VC.Locked) and raises(lambda: VC.judge_large(Dl, "공식", 60, Dl["rids"]), VC.Locked), "계산 함수를 바로 불러도 멈춘다")
ok(raises(lambda: VC.basket_series(make(dataclasses.replace(VC.SPECS["lv_e_w2"], kind="basket"), scores("lv_e", DATES[70:])), 20), VC.Locked), "바구니 길도 잠김")
buf = io.StringIO(); real = VC.load; VC.load = lambda *a: (_ for _ in ()).throw(AssertionError("자료를 읽었다"))
with contextlib.redirect_stdout(buf):
    codes = [VC.main(["--spec", k, "--asof", "20261223", "--show"]) for k in ("ls_t1", "lv_e_w2", "lv_e_w1")]
VC.load = real; ok(codes == [5, 5, 5] and "값은 계산하지 않았다" in buf.getvalue(), "main --show: 자료를 읽기 전에 종료 5")
out = []; r = VC.counts(Dl, P=lambda *a: out.append(" ".join(map(str, a)))); S9 = S0.assign(score=S0.score.sample(frac=1, random_state=1).values); out9 = []; VC.counts(make(VC.SPECS["ls_t1"], S9), P=lambda *a: out9.append(" ".join(map(str, a))))
ok(out == out9 and r["cells"][("ls_t1", 60)]["cells"]["앵커"] > 0, "개수 절은 점수를 뒤섞어도 글자까지 같다(점수와 수익이 안 만난다)")

# ── B ────────────────────────────────────────────────────────────────────
ctx = vc.Ctx(CLOSE); R = DATES[:15]
ok(vc.weekly_first(R[1:], ctx) == {DATES[1], DATES[5], DATES[10]} and vc.nonoverlap(R, ctx, 7) == [DATES[0], DATES[7], DATES[14]], "주 첫 앵커 · 비겹침(정확히 h 떨어지면 남음)")
ok(ctx.closed(DATES[118], 20) and not ctx.closed(DATES[119], 20) and ctx.n_closed([DATES[118], DATES[119]], 20) == 1, "창 닫힘 경계: 앵커 + 1 + 20 이 마지막 날")
ok(ctx.at("20260808") == 4 and vc.valid_anchors(scores("m", [DATES[4], "20260808"]), ctx, None) == {DATES[4]}, "토요일 run 은 금요일 앵커 · 같은 날이면 거래일 run 만")
ok(vc.drop_reason("20990101", 20, set(R), ctx) and vc.drop_reason(DATES[0], 20, set(R), ctx) is None and "1거래일 뒤" in vc.drop_reason(DATES[119], 20, {DATES[119]}, ctx), "뺄 수 있나 — 앵커 아님 · 됨 · 창 안 닫힘")
Dw = make(dataclasses.replace(VC.SPECS["ls_t1"], pending=False, official=False), S0); first = sorted(Dw["rids"])[3]
ok(len(Dw["rids"] - {first}) == len(Dw["rids"]) - 1 and not (Dw["rids"] - {first}) & {DATES[DATES.index(first) + 1]}, "주간 앵커를 고른 뒤 빼면 그 주의 다음 날이 대신 뽑히지 않는다")

# ── C ────────────────────────────────────────────────────────────────────
a = vc.anchor_ic(scores("m", R), R, ctx, 20); ok(np.allclose(a["mkt"], 1) and np.allclose(a["pooled"], 1) and set(a["by"]) == {"kospi", "kosdaq"} and a["n"][R[0]] == 24, "점수 순서 = 수익 순서면 1")
s = scores("m", R, skip=lambda r_, m: r_ == R[2] and m == "kosdaq"); s = s[~((s.run_id == R[3]) & (s.ticker.isin(QS[:5])))]; a = vc.anchor_ic(s, R, ctx, 20)
ok(len(a["mkt"]) == 15 and set(R) - set(a["pooled"].index) == {R[2], R[3]}, "한 시장뿐인 run · 한 시장이 8종목 미만인 run 은 전 유니버스에서만 빠진다")
C2 = CLOSE.copy(); C2.loc[DATES[6]:, KS[0]] *= 2; c2 = vc.Ctx(C2); f = c2.fwd(5, 20); ok(np.isnan(c2.fwd(4, 20)[KS[0]]) and np.isfinite(f[KS[0]]), "점프: 사는 날 뒤의 급등은 빼고, 사는 날 당일의 급등은 창 밖")
rev = lambda t, h: -ctx.fwd(t, h); gate = lambda t, h: ctx.fwd(t, h).where(ctx.close.columns != KS[0]); a = vc.anchor_ic(scores("m", R), R, ctx, 20, fwd_fn=rev, gate_fn=gate)
ok(np.allclose(a["mkt"], -1) and a["n"][R[0]] == 23, "표본은 문지기 수익으로, 상관은 바깥 수익으로"); ok(raises(lambda: vc.anchor_ic(scores("m", R), R, ctx, 20, fwd_fn=gate, gate_fn=ctx.fwd), AssertionError), "두 종가의 표본이 다르면 멈춘다")
a = vc.anchor_ic(scores("m", R), R, ctx, 20, restrict={R[0]: set(ALL), R[1]: set(KS[:7])}); ok(list(a["mkt"].index) == [R[0]], "교집합 감도: 준 종목만(모자라면 앵커가 빠진다)")
a = vc.anchor_ic(pd.concat([scores("m", R[:1]), pd.DataFrame([(R[0], "kospi", "999999", "m", 1.0)], columns=S0.columns)]), R, ctx, 20); ok(a["no_table"] == 1 and a["no_ret"] == 0 and a["n"][R[0]] == 24, "시세표에 없는 종목은 세고 뺀다")
x = pd.Series([1.0, 2, 3], index=R[:3]); ok(list(vc.paired(x, x.iloc[1:] * 0, 2)) == [2, 3] and len(vc.paired(x, x.iloc[1:])) == 0, "짝 차이: 공통 앵커만 · 모자라면 빈 것")
ok(vc.summary(x.iloc[0:0]) is None and vc.boot_ci([]) is None and vc.week_block_ci([1, 2], ["a", "a"]) is None, "빈 표본·한 주뿐이면 없음")
z = vc.summary(x, (1, 11), boot=200); ok(z["bonf"][1] == z["ci"] and z["bonf"][11][0] <= z["ci"][0] and z["bonf"][11][1] >= z["ci"][1], "분모 1 의 보정 = 날짜 구간 · 분모가 크면 넓다")
mp = list(vc.shuffle_maps(dict(kospi=KS, kosdaq=QS), 3)); ok(all(sorted(m) == sorted(m.values()) == sorted(ALL) and {m[k] for k in KS} == set(KS) for m in mp) and mp[0] != mp[1], "자리바꿈은 같은 시장 안 1:1")

# ── D ────────────────────────────────────────────────────────────────────
G = dict(ci=(0.05, 0.3), wb=(0.02, 0.4, 8), bonf={7: (0.01, 0.4), 11: (0.005, 0.5)}, wpos=0.6, mean=0.15); P2 = dict(ci=(0.01, 0.2)); BAD = dict(ci=(0.0, 0.2)); lab = lambda z=G, rep=P2, pair=P2, **k: vc.label_rules({**G, **z}, [7, 11], rep, pair, True, True, **k)[0]
ok(lab() == "유의", "조건을 다 채우면 유의(주별 정확히 60%)")
ok([lab(dict(wpos=0.59)), lab(dict(bonf={7: (0.01, 1), 11: (0.0, 1)})), lab(dict(wb=(0.0, 1, 8))), lab(dict(wb=None)), lab(rep=BAD), lab(rep=None), lab(pair=BAD), lab(pair=None)] == ["기움"] * 8, "하나라도 모자라면 기움(0 은 '위'가 아님 · 갈리면 큰 분모)")
ok(lab(dict(ci=(0.0, 0.3), mean=0.03)) == "노이즈" and lab(dict(ci=(-0.019, 0.3), mean=0.031)) == "기움" and lab(dict(ci=(-0.02, 0.3), mean=0.2)) == "노이즈" and lab(dict(ci=(-0.019, 0.3), mean=0.2), near=False) == "노이즈", "경계: 하단 > −0.02 · IC > +0.03 · 바구니 지표엔 안 씀")
NEG = dict(ci=(-0.3, -0.01), wb=(-0.4, -0.01, 8), bonf={7: (-0.4, -0.01), 11: (-0.5, -0.001)}, mean=-0.15)
ok(lab(NEG) == "역작동(유의)" and lab({**NEG, "wb": (-0.4, 0.0, 8)}) == "역작동(유의 아님)" and lab({**NEG, "bonf": {7: (-1, -0.1), 11: (-1, 0.1)}}) == "역작동(유의 아님)" and lab(dict(ci=(-0.3, 0.0), mean=-0.2)) == "노이즈", "역작동 둘 · 상단 0 은 노이즈(IC 가 −0.03 아래여도)")
ok(vc.label_rules(None, [1])[0] == "판정불가" and vc.lowest(["유의", "노이즈", "기움"]) == "노이즈" and vc.lowest(["유의", "대기"]) == "대기", "낮은 쪽")
import verdict_lv_e_official_close_20261224 as OE
import verdict_v32a_20261116 as V
rng = np.random.default_rng(5); bad = 0; seen = set()
for _ in range(4000):
    iv = lambda sc: tuple(sorted(rng.normal(rng.choice([-0.1, 0, 0.1]), sc, 2))); c, wb = iv(0.05), iv(0.08); wide = lambda k: (c[0] - k * rng.random(), c[1] + k * rng.random()); b = {7: wide(0.05), 11: wide(0.1)}
    q = dict(ci=c, wb=wb + (8,), bonf=b, wpos=float(rng.choice([0.5, 0.6, 0.8])), mean=float(np.mean(c))); rep, pr = dict(ci=iv(0.1)), dict(ci=iv(0.1)); mine = vc.label_rules(q, [7, 11], rep, pr, True, True)[0]; seen.add(mine)
    bad += mine != OE.label_of(dict(h20={**q, "ic": q["mean"]}, h10=rep, pair={20: pr}), [7, 11])[0]
    if not (c[1] < 0 < wb[0]):                                            # 날짜 구간은 음수인데 주블록은 양수 — 실제로 안 나오는 조합(v32a 표의 '나머지' 칸)
        bad += vc.label_rules(q, [11], rep, None, True, near=False)[0] != V.interpret(40, 20, dict(n=20, iid=c, bonf=b, wb=wb + (8,), wpos=q["wpos"]), dict(n=20, iid=rep["ci"]), 11)[0]
ok(bad == 0 and seen == set(vc.LABEL_ORDER), f"무작위 4,000벌: lv_e label_of · v32a interpret 와 다른 것 {bad} · 나온 라벨 {sorted(seen)}")

# ── E ────────────────────────────────────────────────────────────────────
base = dataclasses.replace(VC.SPECS["lv_e_w2"], start=DATES[0], pending=False, boot=300); RUN = DATES[:100]
E = pd.concat([scores("lv_e", RUN, noise=0.0001, seed=1), scores("lv_b", RUN, noise=0.003, seed=2)]); D = make(base, E); log = []; res = VC.show(D, [RUN[5]], [RUN[6], RUN[7]], P=lambda *a: log.append(" ".join(map(str, a))))
ok(res[("넣은 값", "DB")]["label"] == "유의" and res[("넣은 값", "DB")]["main"] == res[("넣은 값", "공식")]["main"], "일간: 맞히는 점수 + 못 맞히는 짝 → 유의 · 공식 = DB 면 두 종가가 같다")
ok(res[(f"{RUN[5]} 하루를 뺀 값", "DB")]["main"]["n"] == res[("넣은 값", "DB")]["main"]["n"] - 1 and res[("2일을 한꺼번에 뺀 값", "DB")]["pair"][20]["n"] == res[("넣은 값", "DB")]["pair"][20]["n"] - 2, "뺀 값: 모델과 짝에서 같은 날을 뺀다")
ok("가장 낮은 쪽: **유의**" in log[-1], "마지막 줄")
one = make(base, E[E.run_id.isin(DATES[:5])]); log = []; q = VC.show(one, [], DATES[:4], P=lambda *a: log.append(" ".join(map(str, a)))); ok(("4일을 한꺼번에 뺀 값", "DB") not in q and "2개 미만" in "".join(log) and q[("넣은 값", "DB")]["label"] in log[-1], "빼고 나면 앵커 1개 → 라벨 모음에 안 넣는다")
ok(raises(lambda: VC.show(make(dataclasses.replace(VC.SPECS["v32a"], start=DATES[0], official=True), pd.concat([scores("v32a", RUN), scores("v30", RUN)])), P=lambda *a: None), NotImplementedError), "바구니 + 공식 종가는 없다고 말하고 멈춘다")
D = make(base, pd.concat([E[E.model_id == "lv_e"], E[E.model_id == "lv_e"].assign(model_id="lv_b")])); ok(VC.judge_daily(D, {k: v["mkt"] for k, v in VC.series(D, "DB").items()})["label"] == "기움", "짝과 똑같으면 승격 조건이 안 돼 기움")
D = make(base, pd.concat([scores("lv_e", RUN, -1), scores("lv_b", RUN)])); ok(VC.judge_daily(D, {k: v["mkt"] for k, v in VC.series(D, "DB").items()})["label"] == "역작동(유의)", "거꾸로면 역작동(유의)")
big = dataclasses.replace(VC.SPECS["ls_t1"], start=DATES[0], pending=False, boot=300); D = make(big, scores("ls_t1", DATES)); j = VC.judge_large(D, "DB", 60, D["rids"]); jo = VC.judge_large(D, "공식", 60, D["rids"])
ok(j["n_closed"] == 16 and j["tool"] == j["rule"] == "유의" and j["pooled"]["non"]["n"] == 2 and jo["pooled"]["stat"] == j["pooled"]["stat"], "주간: 16개 닫힘 · 비겹침 2개 → 유의")
j = VC.judge_large(D, "DB", 120, D["rids"]); ok(j["n_closed"] == 4 and j["tool"] == j["rule"] == "대기", "닫힌 주간 앵커 8개 미만 → 대기")
D = make(big, scores("ls_t1", DATES[:60])); j = VC.judge_large(D, "DB", 60, D["rids"]); ok(j["tool"] == j["rule"] == "기움" and "비겹침" in j["pooled"]["miss"][0], "비겹침 앵커 1개 → 기움(D44 규칙 3)"); ok(j["strict"] == "노이즈", "같은 칸을 §3 표의 글자대로 읽으면 노이즈 — 따로 보인다")
s = scores("ls_t1", DATES); s.loc[s.market == "kosdaq", "score"] += 0.01; D = make(big, s); j = VC.judge_large(D, "DB", 60, D["rids"]); ok(j["mkt"]["tool"] == "유의" and j["pooled"]["tool"] == "역작동" and j["tool"] == "역작동" and j["rule"] == "역작동(유의)", "시장 안은 맞고 시장 사이가 거꾸로 → 낮은 쪽(역작동)")
off = CLOSE.copy(); off.loc[:DATES[29], KS[3]] *= 2; D = make(big, scores("ls_t1", DATES), off=off); c = VC.counts(D, P=lambda *a: None); ok(c["cont"] and all(x[3] == KS[3] for x in c["cont"]), "근거 없는 이어짐(액면분할 꼴)을 찾아 센다")
D["manual"] = {KS[3]: (DATES[30], "시험")}; D["split"] = {}; c = VC.counts(D, P=lambda *a: None); ok(not c["cont"] and VC.judge_large(D, "공식", 60, D["rids"])["pooled"]["stat"] == VC.judge_large(D, "DB", 60, D["rids"])["pooled"]["stat"], "수동 대조에 넣으면 그 칸만 DB 수익")

print(f"OK test_verdict_core: {n}항목")
