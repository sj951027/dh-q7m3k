# -*- coding: utf-8 -*-
"""판정 날 예행 연습 — 꾸민 자료만(DB 불필요 · 파일 안 씀 · 실제 ls_t1·lv_e 값 안 씀)

A. ls_t1 정본 스크립트(verdict_ls_t1_official_close_20261224.core)의 --show 길에서 기존 시험(tests/test_ls_t1_official_close.py)이 안 덮은 칸
   라벨 넷 가운데 가장 낮은 것 · 두 종가 라벨이 갈림 · 두 정의가 갈림 · 비겹침 부족/하단 ≤ 0 → 기움(D121) · h120 대기 · 0-diff 실패 → 종료 3
B. 보충 스크립트 초안(verdict_day_notes.py)
   개수 규칙 · 개수 절은 점수를 뒤섞어도 같음 · 관문(종료 2·3·4)마다 값 없음 · 값은 정본과 같은 라벨 · 규약 라벨 읽기가 공통 틀(judge_large)과 같음
실행: python -X utf8 research/jan_prep_20261227/p35_p36/test_verdict_day_rehearsal.py
"""
import dataclasses
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verdict_day_notes as N
VC, LS, LE, LV, lb, op, vc = N.VC, N.LS, N.LE, N.LV, N.lb, N.op, N.vc
import verdict_v32a_official_close_20261220 as O
lb.BOOT = 300                      # 횟수만 줄인다(비교에는 무관)
cnt = 0


def ok(c, msg):
    global cnt
    if not c:
        print(f"  ✗ {msg}"); sys.exit(1)
    cnt += 1; print(f"  ✓ {msg}")


# ── 꾸민 자료: 하루 성장률이 종목마다 일정 → 점수(=성장률) 순위와 수익 순위가 늘 같다. 두 종가 비율은 12% 안쪽 ──
DAYS = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-08-03", periods=140)]
KS, QS = [f"0001{i:02d}" for i in range(12)], [f"0002{i:02d}" for i in range(12)]; ALL = KS + QS
RATE = {t: 0.00001 * (2 * i + (t in QS)) for tk in (KS, QS) for i, t in enumerate(tk)}
price = lambda rate, n=140: pd.DataFrame({t: 1000 * np.exp(rate[t] * np.arange(n)) for t in ALL}, index=DAYS[:n])


def score(runs, model="ls_t1", f=lambda r, t: RATE[t]):
    return pd.DataFrame([(r, "kospi" if t in KS else "kosdaq", t, model, f(r, t)) for r in runs for t in ALL], columns=["run_id", "market", "ticker", "model_id", "score"])


# ── A ────────────────────────────────────────────────────────────────────
print("A. ls_t1 정본 스크립트 --show 길")


def core(close, off, s, show=True):
    n = len(close); d = list(close.index); didx = {x: i for i, x in enumerate(d)}; kd = lb.dedupe_by_anchor(s, didx, set(), reg=None); one = pd.DataFrame(1000.0, index=d, columns=ALL); out = []
    D = dict(close=close, off=off, stale=one < 0, sh=one, ev={}, s=s, keep_daily=kd, keep_weekly=LV.weekly_subset(kd, didx, d), didx=didx, excl=set(), reg=None, base_cols=set(ALL), L=lb, LV=LV, kind_fn=O.jump_kind, manual={})
    rc = LS.core(D, d[-1], show=show, P=lambda *a: out.append(" ".join(map(str, a)))); return rc, "\n".join(out)


def labels(txt, h=60):
    """[(종가, 전 유니버스 라벨, 시장별 라벨, 합친 라벨)], 마지막 라벨."""
    rows = [(m[1], *re.findall(r"n=\d+ \[(\S+?)\]", m[2]), m[2].rsplit("→ ", 1)[1]) for m in re.finditer(rf"^  h{h} (DB 종가|공식 종가): (.*)$", txt, re.M)]
    return rows, re.search(rf"h{h} 두 종가 가운데 낮은 쪽: (\S+)", txt)[1]


VALUE = re.compile(r"전 유니버스 \(|IC [+-]\d|CI95\[|가운데 낮은 쪽")
C0, S0 = price(RATE), score(DAYS); rev = price({t: -v for t, v in RATE.items()})
rc, t = core(C0, C0, S0); rows, fin = labels(t)
ok(rc == 0 and rows == [("DB 종가", "유의", "유의", "유의"), ("공식 종가", "유의", "유의", "유의")] and fin == "유의", "네 라벨이 다 유의 → 유의 (닫힌 앵커 16 · 비겹침 2)")
ok(labels(t, 120)[1] == "대기", "같은 자료의 h120 은 닫힌 앵커 4개 → 대기")
rc, t = core(C0, rev, S0); rows, fin = labels(t)
ok(rc == 0 and [r[3] for r in rows] == ["유의", "역작동"] and fin == "역작동", "DB 유의 · 공식 역작동 → 가장 낮은 쪽 역작동")
rc, t = core(rev, C0, S0); rows, fin = labels(t)
ok(rc == 0 and [r[3] for r in rows] == ["역작동", "유의"] and fin == "역작동", "거꾸로 DB 만 역작동이어도 역작동(어느 종가인지 안 가린다)")
rng = np.random.default_rng(1); r0 = np.array([RATE[t] for t in KS]); cor = lambda a, b: np.corrcoef(pd.Series(a).rank(), pd.Series(b).rank())[0, 1]; best = None
for _ in range(4000):
    p, q = rng.permutation(12), rng.permutation(12); mix = {**{KS[i]: RATE[KS[p[i]]] for i in range(12)}, **{QS[i]: RATE[QS[q[i]]] for i in range(12)}}
    v = [cor(np.arange(12), p), cor(np.arange(12), q), cor([RATE[t] for t in ALL], [mix[t] for t in ALL])]
    if max(v) <= 0 and (best is None or -min(v) < best[0]): best = (-min(v), mix)
rc, t = core(C0, price(best[1]), S0); rows, fin = labels(t)
ok(best[0] < 0.1 and [r[3] for r in rows] == ["유의", "노이즈"] and fin == "노이즈", "공식 쪽 상관이 0 근처(살짝 음수) → 노이즈로 내려간다")
split = {t: v + (0.0006 if t in KS else 0) for t, v in RATE.items()}; sq = score(DAYS, f=lambda r, t: RATE[t] + (0.01 if t in QS else 0))
rc, t = core(C0, price(split), sq); rows, fin = labels(t)
ok(rows[1][1:3] == ("역작동", "유의") and rows[1][3] == "역작동" and fin == "역작동", "공식 쪽에서만 정의 둘이 갈림(전 유니버스 역작동 · 시장별 유의) → 역작동")
rc, t = core(C0.iloc[:106], C0.iloc[:106], score(DAYS[:106])); rows, fin = labels(t)
ok("닫힌 앵커 9 →" in t and [r[1:] for r in rows] == [("기움",) * 3] * 2 and fin == "기움", "닫힌 앵커 9 · 닫힌 비겹침 1 → 구간 하단 > 0 이어도 기움(D121 — 노이즈로 안 내린다)")
flip = lb.dedupe_by_anchor(S0, {x: i for i, x in enumerate(DAYS)}, set()); wk = sorted(LV.weekly_subset(flip, {x: i for i, x in enumerate(DAYS)}, DAYS)); bad = wk[12]
rc, t = core(C0, C0, score(DAYS, f=lambda r, t: -RATE[t] if r == bad else RATE[t])); rows, fin = labels(t)
ok(DAYS.index(bad) == 60 and [r[3] for r in rows] == ["기움", "기움"] and fin == "기움", "비겹침 2개인데 그 구간 하단 ≤ 0 → 기움(D121)")
keep = LV.pooled_ic
try:
    LV.pooled_ic = lambda *a, **k: {"pooled": {h: dict(z, n=z["n"] + 1) for h, z in keep(*a, **k)["pooled"].items()}}
    rc, t = core(C0, C0, S0)
finally:
    LV.pooled_ic = keep
ok(rc == 3 and "불일치" in t and not VALUE.search(t) and "[개수]" not in t, "판정 도구와 요약이 다르면 종료 3 · 값도 개수도 없다")

# ── B ────────────────────────────────────────────────────────────────────
print("B. 보충 스크립트 — 개수 규칙")
brk0 = N.load_breaks(); ok(len(brk0) == 33 and brk0["115180"] == "20261012" and brk0["024850"] == "20261209", "단절 목록 33종목(12/22 에 센 파일)")
ok([N.in_window("20261012", a, b) for a, b in (("20261008", "20261012"), ("20261012", "20261101"), ("20261013", "20261101"), ("20261001", "20261008"))] == [True, False, False, False], "보유 창: 사는 날 < 끊긴 날 ≤ 파는 날")
ok([N.age_bin("20261218", x) for x in ("20261218", "20261217", "20261118", "20261117", "20260919", "20260918", None, float("nan"), "", "20261219")] ==
   ["당일", "1~30일", "1~30일", "31~90일", "31~90일", "90일 넘음", "없음", "없음", "없음", "뒤 run(!)"], "운반값 나이 칸의 경계(0·30·90일)")
ok(N.late_loads({"20260907": "20260908_2018", "20260908": "20260908_2343", "20261204": "2026-12-05T09:55:00+09:00", "20261202": "2026-12-02T21:47:10+09:00"}) == [("20260907", "20260908_2018"), ("20261204", "2026-12-05T09:55:00+09:00")], "늦은 적재: 두 가지 시각 꼴 모두 · 같은 날은 아님")
tb = pd.DataFrame([("r1", "kospi", f"{i:06d}", "m", s) for i, s in ((3, 1.0), (1, 1.0), (2, 1.0), (4, 9.0), (5, np.nan))], columns=["run_id", "market", "ticker", "model_id", "score"])
ok(N.top_slots(tb, {"000001", "000003", "000005"}, top=3) == (3, [("r1", "kospi", "000001")]), "상위 N: 동점은 종목코드 순 · 점수 빈 칸은 안 든다")
ok(N.regime_split(["b", "a", "c"], {"a": "A", "b": "A", "c": None}) == {"A": ["a", "b"], "없음": ["c"]}, "국면을 못 찾은 앵커는 '없음'으로 센다")


def make(spec, s, close=C0, off=None, **kw):
    one = pd.DataFrame(1.0, index=close.index, columns=close.columns); P = op.OpsPanel(dict(close=close, volume=one * 100, is_suspended=one * 0, shares=one), pd.Series("KOSPI", index=close.columns), list(close.columns), spec.extra)
    return VC.prepare(dict(spec=spec, asof=P.dates[-1], panel=P, s=s, den=spec.den_pre, partial=set(), dbl=set(), excl=set(), manual={}, off=close if off is None else off, stale=one > 9, ev={}, sh=one, flows_last="99999999", **kw))


BIG = dataclasses.replace(VC.SPECS["ls_t1"], start=DAYS[0]); BRK = {KS[0]: DAYS[30], QS[0]: DAYS[139]}
INFO = pd.DataFrame([(r, r + "_2030" if r != DAYS[5] else DAYS[6] + "_2018", t, r if t in KS else None, 1.0, np.nan, 1.0) for r in DAYS for t in ALL], columns=["run_id", "run_timestamp", "ticker", "stage3_src_run", "quality_gate", "roe_value", "supply20_net"])


def large(D, filled=True, **kw):
    out = []; rc, res = N.do_large(D, BRK, INFO, filled, P=lambda *a: out.append(" ".join(map(str, a))), **kw); return rc, res, "\n".join(out)


rc, res, t = large(make(BIG, S0)); c = res[("break", 60)]
ok(rc == 0 and not VALUE.search(t) and c["앵커"] == 16 and c["점수칸"] == 16 * 24 and c["단절_점수칸"] == 32 and [x[0] for x in c["창안"]] == [w for w in wk if DAYS.index(w) + 1 < 30 <= DAYS.index(w) + 61], "ls_t1 개수: 단절 칸 32 · 창 안에 끊긴 날이 든 앵커만 따로 · 값 줄 없음")
ok(res["late"] == [(DAYS[5], DAYS[6] + "_2018")] and "없음 192" in t and "당일 192" in t and "roe_value 384" in t, "  늦은 적재 1건(주간 앵커) · 운반값 나이와 빈 칸 수")
t2 = large(make(BIG, S0.assign(score=S0.score.sample(frac=1, random_state=3).values)))[2]; ok(t == t2, "  점수를 뒤섞어도 개수 절은 글자까지 같다(점수와 수익이 안 만난다)")
pl = {(d, h): w for d, _, h, w in res["plan"]}
ok({d for d, _ in pl} == {"20260911", "20261118", "20261123", "20261204", "20261224"} and pl[("20260911", 20)] is None and "안 닫혔다" in pl[("20261224", 60)], "  일간에서 뺄 날: 9/11(D97) + 표의 사후 적재·결손일 + 11/18(D84) · 안 닫힌 것은 까닭")
rc, _, t = large(make(BIG, S0), filled=False, show=True); ok(rc == 2 and not VALUE.search(t), "공식 종가가 안 채워졌으면 --show 도 종료 2 · 값 없음")
hole = C0.copy(); hole.iloc[:30, 3] *= 2; rc, _, t = large(make(BIG, S0, off=hole), show=True); ok(rc == 4 and not VALUE.search(t), "근거 없는 이어짐이 남으면 종료 4 · 값 없음(정본의 show_gate)")
rc, res, t = large(make(BIG, S0, off=rev), show=True)
ok(rc == 0 and "[0-diff] 주간 h60·h120 DB 종가 요약: large_verdict 함수와 일치" in t and res[("label", 60)] == (labels(core(C0, rev, S0)[1])[1], "역작동(유의)") and res[("label", 120)] == ("대기", "대기"), "--show: 도구 쪽 가장 낮은 라벨이 정본 스크립트와 같다 · 라벨은 화면이 아니라 반환값으로만 견준다")
ok(re.search(r"h20 20260911 을 뺀 값: .* n=118 .* n=118", t) and "h20 넣은 값" in t and "n=119" in t and "h60 20261224: 계산 대상 없음" in t, "  일간: 9/11 을 빼면 앵커가 하나 준다 · 안 닫힌 날은 '계산 대상 없음'")
ok(not re.search(r"유의|기움|노이즈|역작동", t.split("=== 병기 숫자")[1]), "  값 부분에 라벨 글자가 하나도 없다(D125 — 병기 숫자만)")
pre = len(res[("pre", 60)]); sens = t.split("=== 감도")[1].split("=== 일간")[0].split("h120")[0]
ok(0 < pre < 16 and re.findall(r"\]? n=(\d+) · 비겹침", sens) == [str(16 - pre)] * 4 and f"닫힌 앵커 {16 - pre}\n" in sens, f"  정한 날 감도: 앞에 닫힌 앵커 {pre}개가 실제로 빠진다(16 → {16 - pre} · 두 정의 × 두 종가)")
try:
    LV.pooled_ic = lambda *a, **k: {"pooled": {h: dict(z, n=z["n"] + 1) for h, z in keep(*a, **k)["pooled"].items()}}
    rc, _, t = large(make(BIG, S0), show=True)
finally:
    LV.pooled_ic = keep
ok(rc == 3 and not VALUE.search(t), "정본 함수와 어긋나면 종료 3 · 값 없음")
same = True; r2 = np.random.default_rng(5); seen = set()
for k in range(24):
    amp = (0.0, 0.0001, 0.0003, 0.0015)[k % 4]; sg = (1, -1, 0)[k % 3]; nd = 140 if k % 2 else 106; sk = score(DAYS[:nd], f=lambda r, t: sg * RATE[t] + amp * r2.normal())
    D = make(dataclasses.replace(BIG, pending=False), sk, close=C0.iloc[:nd], specs={}); j = VC.judge_large(D, "DB", 60, D["rids"]); a = N.large_stats(D, D["rids"], 60, D["ctx"].fwd)
    for d in ("pooled", "mkt"):
        tool = LV.label_one(*a[d][:1], j["n_closed"], a[d][1], len(D["valid"]))[0]; r = N.rule_label(*a[d], tool); same &= (tool, r) == (j[d]["tool"], j[d]["rule"]) and a[d] == (j[d]["stat"], j[d]["non"]); seen.add((tool, r))
ok(same and len(seen) >= 4, f"규약 라벨 읽기 = 공통 틀 judge_large(꾸민 점수 24벌 × 정의 둘 · 나온 짝 {sorted(seen)})")
G = lambda ic, lo, hi, pos, n=9: dict(ic=ic, n=n, ci=[lo, hi], pos=pos); N2, N1 = G(.2, .1, .3, 1., 2), G(.2, .2, .2, 1., 1)
ok([N.rule_label(st, no, LV.label_one(st, 9, no, 50)[0]) + "/" + LV.label_one(st, 9, no, 50)[0] for st, no in ((G(-.1, -.2, .05, .3), N2), (G(-.02, -.03, -.01, .2), N2), (G(.02, .01, .03, .5), N2), (G(.2, .1, .3, .9), N1), (G(.2, .1, .3, .9), N2))] ==
   ["노이즈/역작동", "역작동(유의)/노이즈", "기움/노이즈", "기움/기움", "유의/유의"], "요청서가 적은 갈리는 칸 셋(참고 1~3)과 D121 칸(참고 4)을 규약대로 읽는다")

print("B. 보충 스크립트 — lv_e")
LO = VC.SPECS["lv_e_w2"]; W = DAYS.index(LO.start); HOLE = C0.copy(); HOLE.iloc[:W + 30, 3] *= 2; LVD = pd.concat([score(DAYS, "lv_e"), score(DAYS, "lv_b", lambda r, t: RATE[t] * (-1) ** (int(t) % 2))]); extra = {"999999"}
LVD = pd.concat([LVD, pd.DataFrame([(r, "kosdaq", x, m, 9.0) for r in DAYS for x in ("999999", "888888") for m in ("lv_e", "lv_b")], columns=LVD.columns)]); CELL = {mk: {r: "ABCD"[(i // 10 + k) % 4] for i, r in enumerate(DAYS)} for k, mk in enumerate(("kospi", "kosdaq"))}
DROPS = [d for d in ("20261118", "20261123", "20261224") if d in DAYS]; cc = LE.tool_code(LE.TOOL.read_text(encoding="utf-8"))


def low(n=140, off=None, cov=0.95, spec=None, data=None, **kw):
    out = []; d = DAYS[:n]; LV_ = LVD if data is None else data; D = make(spec or LO, LV_[LV_.run_id.isin(d)], close=C0.iloc[:n], off=off, cov_fn=lambda s, rids: {r: cov for r in rids}); kw = {"drops": DROPS, "filled": True, **kw}
    rc, res = N.do_lowvol(D, {KS[11]: DAYS[W + 30], KS[0]: DAYS[W + 30]}, CELL, {DAYS[W + 5]: DAYS[W + 6] + "_0900"}, extra, P=lambda *a: out.append(" ".join(map(str, a))), code_consts=cc, boot=200, **kw); return rc, res, "\n".join(out)


rc, res, t = low()
ok(rc == 0 and not VALUE.search(t) and W == 67 and res["top"][0] == 73 * 20 and len(res["top"][1]) == 73 and "끊긴 날 뒤 run 43칸" in t and res["top_off"] == 146 and res[("off", 20)] == (52 * 2, 52), "lv_e 개수: 상위 10 의 단절 칸 · 끊긴 날 뒤 · 본표 밖 칸과 그중 보충표 · 값 줄 없음")
ok(sum(map(len, res[("regime", "kospi")].values())) == 73 and res["both"] == 0 and res["late"], "  국면별 앵커 수의 합 = 유효 앵커 · 두 시장이 다르면 다르다고 센다")
rc, _, t = low(show=True); ok(rc == 0 and "국면별 값은 내지 않았다" in t and not VALUE.search(t), "--show 여도 --regime 이 없으면 국면별 값 없음(출처 미정)")
rc, _, t = low(n=W + 39, show=True, regime="kospi"); ok(rc == 0 and "39/40" in t and not VALUE.search(t), "유효 앵커 39 → 값 없음(정본의 관문)")
rc, _, t = low(show=True, regime="kospi", drops=DROPS[:-1]); ok(rc == 2 and DROPS[-1] in t and not VALUE.search(t), "정해진 뺀 값 인자가 빠지면 종료 2 · 값 없음")
rc, _, t = low(show=True, regime="kospi", cov=0.88); ok(rc == 2 and not VALUE.search(t), "회전율 미달 run 이 인자에 없으면 종료 2 · 값 없음")
rc, _, t = low(show=True, regime="kospi", off=HOLE); ok(rc == 4 and not VALUE.search(t), "근거 없는 이어짐이 남으면 종료 4 · 값 없음")
rc, _, t = low(show=True, regime="kospi", filled=False); ok(rc == 2 and not VALUE.search(t), "공식 종가가 안 채워졌으면 종료 2 · 값 없음")
rc, _, t = low(show=True, regime="kospi"); ns_ = [int(x) for x in re.findall(r"^  [A-D] .*?: n=(\d+)", t, re.M)]
ok(rc == 0 and sum(ns_) == 52 and len(ns_) == 4 and t.count("IC +1.0000") == 4, "값: 네 국면의 n 합 = h20 닫힌 앵커 52 · 답을 아는 자료에서 IC +1")

got = {}
for mk in ("kospi", "kosdaq"):
    t = low(show=True, regime=mk)[2]; got[mk] = {c: int(x) for c, x in re.findall(r"^  ([A-D]) .*?: n=(\d+)", t.split("=== 국면별")[1], re.M)}
want = {mk: pd.Series([CELL[mk][r] for r in DAYS[W:140 - 21]]).value_counts().to_dict() for mk in CELL}
ok(got == want and got["kospi"] != got["kosdaq"], "국면별 n 이 고른 시장의 라벨대로다(반대 시장을 읽으면 걸린다)")
rc, _, t = low(show=True, regime="kospi", spec=dataclasses.replace(LO, start="20260901")); ok(rc == 2 and not VALUE.search(t), "1차 창에서 시작해 2차 창까지 섞이면 종료 2 · 값 없음")
only = LVD[~((LVD.ticker == KS[3]) & ((LVD.model_id == "lv_e") | (LVD.run_id < DAYS[121])))]; late = C0.copy(); late.iloc[:128, 3] *= 2
rc, _, t = low(show=True, regime="kospi", off=late, data=only); ok(rc == 4 and not VALUE.search(t), "짝(lv_b)의 10일 칸에만 있는 '근거 없는 이어짐'도 종료 4")

print(f"\n통과 {cnt}항목 · 실패 0")
