# -*- coding: utf-8 -*-
"""적대적 점검(읽기 전용) — out/ 의 csv·summary.json 만 읽는다. DB 를 열지 않는다. 결과는 audit_results.txt.
switch_money.py 를 다시 돌리지 않고, 다른 문턱값도 시험하지 않는다."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "out"
LOG = open(HERE / "audit_results.txt", "w", encoding="utf-8")


def P(*a):
    s = " ".join(str(x) for x in a)
    print(s)
    LOG.write(s + "\n")


EVAL, SPLIT, CUTOFF = "20160104", "20210101", "20261103"
summ = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
nav = pd.read_csv(OUT / "nav_main_step5.csv", index_col=0, dtype={0: str})
nav.index = nav.index.astype(str)
navr = pd.read_csv(OUT / "nav_ref_step1.csv", index_col=0)
navr.index = navr.index.astype(str)
sg = pd.read_csv(OUT / "signals_main_step5.csv", dtype={"date": str, "entry": str})
sgr = pd.read_csv(OUT / "signals_ref_step1.csv", dtype={"date": str, "entry": str})
fw = pd.read_csv(OUT / "differ_days_forward.csv", dtype={"date": str, "month": str})
dates = np.array(nav.index)
N = len(dates)
problems = []


def masks(d):
    ev = d >= EVAL
    return {"all": ev, "front": ev & (d < SPLIT), "back": ev & (d >= SPLIT)}


def met(v, d, m):
    ix = np.flatnonzero(m)
    r = v[ix] / v[ix - 1] - 1
    tot = np.prod(1 + r) - 1
    path = np.concatenate([[1.0], np.cumprod(1 + r)])
    mdd = (path / np.maximum.accumulate(path) - 1).min()
    yr = pd.Series(r, index=[x[:4] for x in d[ix]]).groupby(level=0).apply(lambda x: np.prod(1 + x) - 1)
    sh = r.mean() / r.std(ddof=1) * np.sqrt(252)
    return {"n": len(r), "total": tot, "sharpe": sh, "mdd": mdd, "wy": yr.idxmin(), "worst": yr.min(), "r": r, "ix": ix}


# ───────────────────────── (1) 머리 숫자 재계산 ─────────────────────────
P("=" * 20, "(1) nav_main_step5.csv 만으로 비용 0.50% 머리 숫자 재계산")
M = masks(dates)
raw = {}
for ctag, ckey in (("c050", "0.0050"), ("c000", "0.0000"), ("c025", "0.0025"), ("c080", "0.0080")):
    raw[ctag] = {}
    for h, m in M.items():
        a = met(nav[f"A_{ctag}"].values, dates, m)
        b = met(nav[f"CUR_{ctag}"].values, dates, m)
        d = np.log1p(a["r"]) - np.log1p(b["r"])
        ann = d.mean() * 252 * 100
        raw[ctag][h] = {"a": a, "b": b, "d": d, "ann": ann, "dsh": a["sharpe"] - b["sharpe"],
                        "dmdd": (a["mdd"] - b["mdd"]) * 100, "dworst": (a["worst"] - b["worst"]) * 100}
        S = summ["main_step5"]["by_cost"][ckey]
        for nm, x in (("CUR", b), ("A", a)):
            s = S["metrics"][nm][h]
            mine = (x["n"], round(x["total"] * 100, 2), round(x["sharpe"], 3), round(x["mdd"] * 100, 2), x["wy"], round(x["worst"] * 100, 2))
            theirs = (s["days"], s["total_pct"], s["sharpe"], s["mdd_pct"], s["worst_year"], s["worst_year_pct"])
            ok = mine == theirs
            if ctag == "c050" or not ok:
                P(f"  [{ctag} {h:5s}] {nm:3s} 내 값 {mine} · summary {theirs} · {'일치' if ok else '불일치'}")
            if not ok:
                problems.append(f"(1) 지표 불일치 {ctag} {h} {nm}: {mine} vs {theirs}")
        v = S["A_vs_CUR"][h]
        mine = (round(ann, 3), round(raw[ctag][h]["dsh"], 3), round(raw[ctag][h]["dmdd"], 2), round(raw[ctag][h]["dworst"], 2))
        theirs = (v["d_ann_pct"], v["d_sharpe"], v["d_mdd_pct"], v["d_worst_year_pct"])
        ok = mine == theirs
        P(f"  [{ctag} {h:5s}] A−현행 (연 %p, 샤프 차, 낙폭 차, 최악연도 차) 내 값 {mine} · summary {theirs} · {'일치' if ok else '불일치'} · 원값 d_ann={ann:+.6f}")
        if not ok:
            problems.append(f"(1) A−현행 불일치 {ctag} {h}: {mine} vs {theirs}")

# ───────────────────────── (2) 스위치 상태 ─────────────────────────
P("\n" + "=" * 20, "(2) 스위치 상태: A ⊇ 현행 · 켜짐 일수 · 히스테리시스 손 검산")
onC, onA, r20 = nav.on_CUR.values.astype(int), nav.on_A.values.astype(int), nav.ks_r20.values
viol = int(((onC == 1) & (onA == 0)).sum())
P(f"  현행 켜짐인데 A 꺼짐인 날(전체 csv {dates[0]}~{dates[-1]}): {viol}일")
if viol:
    problems.append(f"(2) A 가 현행의 상위집합이 아님: {viol}일")
ev = M["all"]
P(f"  평가 창 일수 {int(ev.sum())} · 켜짐 현행 {int(onC[ev].sum())} · A {int(onA[ev].sum())} · summary {summ['state_days']}")
if (int(ev.sum()), int(onC[ev].sum()), int(onA[ev].sum())) != (summ["state_days"]["eval_days"], summ["state_days"]["on_CUR"], summ["state_days"]["on_A"]):
    problems.append("(2) 켜짐 일수 불일치")
for h, m in M.items():
    P(f"    [{h}] 일수 {int(m.sum())} · 현행 켜짐 {int(onC[m].sum())} · A 켜짐 {int(onA[m].sum())} · A 만 켜짐 {int(((onA == 1) & (onC == 0))[m].sum())}")
P(f"  현행 == (R20 ≤ −5%) 어긋난 날: {int((onC != (r20 <= -0.05).astype(int)).sum())} · R20 결측 {int(np.isnan(r20).sum())}")
# 상태 기계 재생(csv 첫날 상태에서 출발)
cur = onA[0]; bad = 0; trans = []
for t in range(1, N):
    v = r20[t]; prev = cur
    if v == v:
        if cur == 0 and v <= -0.05:
            cur = 1
        elif cur == 1 and v >= 0:
            cur = 0
    if cur != onA[t]:
        bad += 1; cur = onA[t]
    if onA[t] != prev:
        trans.append(t)
P(f"  A 상태 기계 재생(종목 달력 위 · csv 의 R20 로): 어긋난 날 {bad} · 전환 {len(trans)}번 (켜짐 {sum(onA[t]==1 for t in trans)} · 꺼짐 {sum(onA[t]==0 for t in trans)})")
if bad:
    problems.append(f"(2) A 상태 기계 재생 불일치 {bad}일(지수 달력에만 있는 날 때문일 수 있음 — 확인 필요)")
P(f"  문턱에 가장 가까운 R20: |R20+5%| 최소 {np.nanmin(np.abs(r20 + 0.05)):.6f} · |R20| 최소 {np.nanmin(np.abs(r20)):.6f} (csv 는 소수 8자리)")
pick = [trans[k] for k in np.linspace(0, len(trans) - 1, 8).astype(int)]
for t in pick:
    kind = "켜짐" if onA[t] == 1 else "꺼짐"
    cond = (r20[t] <= -0.05) if onA[t] == 1 else (r20[t] >= 0)
    P(f"    {dates[t]} A {kind}: 전날 상태 {onA[t-1]} R20 {r20[t-1]:+.5f} → 당일 R20 {r20[t]:+.5f} · 조건({'≤−5%' if onA[t]==1 else '≥0%'}) {'참' if cond else '거짓'} · 현행 {onC[t-1]}→{onC[t]}")
    if not cond:
        problems.append(f"(2) 전환 조건 거짓 {dates[t]}")
# 꺼지지 않고 버틴 예: A 켜짐·현행 꺼짐인데 −5% < R20 < 0
hold = (onA == 1) & (onC == 0)
P(f"  A 만 켜진 날 {int(hold.sum())}일의 R20 범위 [{r20[hold].min():+.5f}, {r20[hold].max():+.5f}] (전부 −5% 초과 · 0% 미만이어야 함)")
if not ((r20[hold] > -0.05) & (r20[hold] < 0)).all():
    problems.append("(2) A 만 켜진 날의 R20 이 (−5%, 0%) 밖")
# A 켜짐 덩어리 수(평가 창)
def runs(x):
    return [(s, e) for s, e in zip(np.flatnonzero(np.diff(np.r_[0, x, 0]) == 1), np.flatnonzero(np.diff(np.r_[0, x, 0]) == -1) - 1)]
ra_ = [(s, e) for s, e in runs(onA) if dates[e] >= EVAL]
rc_ = [(s, e) for s, e in runs(onC) if dates[e] >= EVAL]
P(f"  평가 창 켜짐 덩어리(연속 구간): 현행 {len(rc_)}개 · A {len(ra_)}개 (앞 {sum(dates[s] < SPLIT for s, e in ra_)} · 뒤 {sum(dates[s] >= SPLIT for s, e in ra_)})")
P("  A 켜짐 덩어리 목록(시작~끝 · 일수 · 그중 A 만 켜진 일수):")
for s, e in ra_:
    P(f"    {dates[s]}~{dates[e]} · {e - s + 1}일 · A 만 {int(hold[s:e+1].sum())}일")
# 신호 csv 와 nav 상태 대조
j = sg[sg.date >= dates[0]].copy()
pos = {d: i for i, d in enumerate(dates)}
mm = sum((onC[pos[d]] != c) or (onA[pos[d]] != a) for d, c, a in zip(j.date, j.on_CUR, j.on_A))
kk = int(((sg.kind_CUR == "OS") != (sg.on_CUR == 1)).sum() + ((sg.kind_A == "OS") != (sg.on_A == 1)).sum())
P(f"  신호 csv 의 on_* 와 nav csv 상태 어긋남 {mm} · kind 와 on 어긋남 {kk}")
if mm or kk:
    problems.append("(2) 신호·nav 상태 어긋남")
e5 = sg[sg.date >= EVAL]
dif = (e5.kind_CUR != e5.kind_A).values
starts = [e5.date.values[t] for t in range(len(dif)) if dif[t] and (t == 0 or not dif[t - 1])]
info = summ["main_step5"]["info"]
mine = (len(e5), int((e5.kind_CUR == "OS").sum()), int((e5.kind_A == "OS").sum()), int(dif.sum()), len(starts), sum(d < SPLIT for d in starts))
theirs = (info["signals_eval"], info["os_days_CUR"], info["os_days_A"], info["differ_days"], info["differ_episodes"]["all"], info["differ_episodes"]["front"])
P(f"  신호(평가 창 수, 현행 과매도, A 과매도, 갈린 날, 연속 구간, 앞 구간) 내 값 {mine} · summary {theirs} · {'일치' if mine == theirs else '불일치'}")
if mine != theirs:
    problems.append("(2) 신호 집계 불일치")

# ───────────────────────── (3) 마감일 ─────────────────────────
P("\n" + "=" * 20, "(3) 마감일 잠금 — out/*.csv 의 최대 날짜")
for f in sorted(OUT.glob("*.csv")):
    df = pd.read_csv(f, dtype=str)
    mx = []
    for c in df.columns:
        col = df[c].dropna()
        if len(col) and col.str.fullmatch(r"(19|20)\d{6}").all():
            mx.append((c if not c.startswith("Unnamed") else "index", col.max()))
    top = max(v for _, v in mx)
    P(f"  {f.name}: 날짜 열 {mx} → 최대 {top} · {'≤ 20261103 통과' if top <= CUTOFF else '초과!'}")
    if top > CUTOFF:
        problems.append(f"(3) 마감일 초과 {f.name} {top}")
P(f"  summary: stock_last {summ['stock_last']} · index_last {summ['index_last']}")

# ───────────────────────── (4) 쏠림 ─────────────────────────
P("\n" + "=" * 20, "(4) 쏠림 — A−현행 로그수익 차의 연도별·사건별 기여")
ix = np.flatnonzero(M["all"])
for ctag in ("c050", "c000"):
    d = raw[ctag]["all"]["d"]
    tot = d.sum()
    P(f"  [{ctag}] 전체 로그 차 합 {tot*100:+.3f}%p (연 {tot/len(d)*252*100:+.3f}%p) · 앞 {raw[ctag]['front']['d'].sum()*100:+.3f} · 뒤 {raw[ctag]['back']['d'].sum()*100:+.3f}")
    by = pd.Series(d, index=[x[:4] for x in dates[ix]]).groupby(level=0).sum() * 100
    P("     연도별 합(%p): " + " · ".join(f"{y} {v:+.2f}" for y, v in by.items()))
    P(f"     양수 연도 합 {by[by > 0].sum():+.2f} · 음수 연도 합 {by[by < 0].sum():+.2f} · |최대| {by.abs().idxmax()} {by[by.abs().idxmax()]:+.2f}")
    bm = pd.Series(d, index=[x[:6] for x in dates[ix]]).groupby(level=0).sum() * 100
    top = bm.sort_values()
    P("     가장 나쁜 달 5: " + " · ".join(f"{m} {v:+.2f}" for m, v in top.head(5).items()))
    P("     가장 좋은 달 5: " + " · ".join(f"{m} {v:+.2f}" for m, v in top.tail(5)[::-1].items()))
    P(f"     0 이 아닌 달(|합|>0.005%p) {int((bm.abs() > 0.005).sum())}/{len(bm)} · 양수 달 {int((bm > 0.005).sum())} · 음수 달 {int((bm < -0.005).sum())}")

# 사건(갈린 신호의 보유 창 = 매수일 ~ 매수일+40거래일)을 겹치면 합쳐 덩어리로
H = 40
dsig = e5[e5.kind_CUR != e5.kind_A]
win = np.zeros(N, bool)
for en in dsig.entry:
    p = pos[en]
    win[p:min(N, p + H + 1)] = True
clusters = runs(win.astype(int))
P(f"\n  갈린 신호 {len(dsig)}개의 보유 창(매수일~+40일)을 합친 덩어리 {len(clusters)}개 · 덩어리 안 일수 {int(win[ix].sum())}/{len(ix)}")
rows = []
for s, e in clusters:
    inside = (ix >= s) & (ix <= e)
    ns = int(((dsig.entry >= dates[s]) & (dsig.entry <= dates[e])).sum())
    rows.append({"start": dates[s], "end": dates[e], "half": "front" if dates[s] < SPLIT else "back", "n_sig": ns, "days": int(inside.sum()),
                 "d050": raw["c050"]["all"]["d"][inside].sum() * 100, "d000": raw["c000"]["all"]["d"][inside].sum() * 100})
cl = pd.DataFrame(rows)
for r in cl.itertuples():
    P(f"    {r.start}~{r.end} [{r.half:5s}] 갈린 신호 {r.n_sig:2d} · {r.days:3d}일 · 로그 차 합 비용0.50% {r.d050:+.3f}%p · 비용0 {r.d000:+.3f}%p")
outside = ~win[ix]
for ctag, col in (("c050", "d050"), ("c000", "d000")):
    d = raw[ctag]["all"]["d"]
    fr = dates[ix] < SPLIT
    P(f"  [{ctag}] 덩어리 안 합 {cl[col].sum():+.3f}%p · 덩어리 밖 합 {d[outside].sum()*100:+.3f}%p (앞 밖 {d[outside & fr].sum()*100:+.3f} · 뒤 밖 {d[outside & ~fr].sum()*100:+.3f})")
    for h in ("front", "back"):
        sub = cl[cl.half == h].sort_values(col)
        tot = raw[ctag][h]["d"].sum() * 100
        nd = len(raw[ctag][h]["d"])
        pos_, neg_ = sub[sub[col] > 0][col].sum(), sub[sub[col] < 0][col].sum()
        big = sub.iloc[sub[col].abs().values.argmax()]
        P(f"     [{h}] 절반 합 {tot:+.3f}%p(연 {tot/nd*252:+.3f}) · 덩어리 {len(sub)}개: 양수 {int((sub[col]>0).sum())}개 합 {pos_:+.3f} · 음수 {int((sub[col]<0).sum())}개 합 {neg_:+.3f}"
          f" · 가장 큰 덩어리 {big.start}~{big.end} {big[col]:+.3f} → 빼면 절반 합 {tot-big[col]:+.3f}%p(연 {(tot-big[col])/nd*252:+.3f})")
        if h == "front":
            s2 = sub.sort_values(col, ascending=False)
            P(f"         앞 절반 덩어리 큰 순: " + " · ".join(f"{a}:{b:+.2f}" for a, b in zip(s2.start, s2[col])))
        else:
            P(f"         뒤 절반 덩어리 큰 순: " + " · ".join(f"{a}:{b:+.2f}" for a, b in zip(sub.sort_values(col, ascending=False).start, sub.sort_values(col, ascending=False)[col])))

# 참고 4번(갈린 신호일 40일 수익) 재집계
P("\n  differ_days_forward.csv 재집계:")
for h, sub in (("all", fw), ("front", fw[fw.half == "front"]), ("back", fw[fw.half == "back"])):
    dd = sub.os40 - sub.lv40
    rf = summ["differ_days_forward_reference"][h]
    mine = (len(sub), sub.month.nunique(), round(sub.os40.mean(), 2), round(sub.lv40.mean(), 2), round(dd.mean(), 2), round((dd > 0).mean(), 3))
    theirs = (rf["n"], rf["months"], rf["os40"], rf["lv40"], rf["os_minus_lv"], rf["pos_share"])
    P(f"    [{h}] 내 값 {mine} · summary {theirs} · {'일치' if mine == theirs else '불일치'} · 중앙값 {dd.median():+.2f} · 최소 {dd.min():+.2f} · 최대 {dd.max():+.2f}")
    if mine != theirs:
        problems.append(f"(4) 참고 4번 불일치 {h}")
fw["yr"] = fw.date.str[:4]
g = fw.assign(d=fw.os40 - fw.lv40).groupby("yr").agg(n=("d", "size"), mean=("d", "mean"), mn=("d", "min"), mx=("d", "max"))
P("    연도별 과매도−저변동 40일(%p): " + " · ".join(f"{y} n={int(r.n)} 평균 {r['mean']:+.2f}" for y, r in g.iterrows()))
P(f"    참고 4번 줄 수 {len(fw)} vs 갈린 신호 {len(dsig)} (40일 뒤가 자료 밖이면 빠짐)")

# ───────────────────────── (5) 판정 규칙 ─────────────────────────
P("\n" + "=" * 20, "(5) 판정 규칙 재적용(원값 = nav csv 에서 다시 낸 값 · 구간 하한은 summary 값과 내 씨앗 부트스트랩)")


def block_ci(d, lab, k=2000, seed=12345):
    rng = np.random.default_rng(seed)
    u = np.unique(lab); by = {x: d[lab == x] for x in u}
    out = [np.concatenate([by[x] for x in rng.choice(u, len(u))]).mean() for _ in range(k)]
    return np.percentile(out, 2.5) * 252 * 100, np.percentile(out, 97.5) * 252 * 100


mon = {h: np.array([x[:6] for x in dates[np.flatnonzero(m)]]) for h, m in M.items()}
qtr = {h: np.array([x[:4] + "Q" + str((int(x[4:6]) - 1) // 3 + 1) for x in dates[np.flatnonzero(m)]]) for h, m in M.items()}
myci = {}
for ctag, ckey in (("c050", "0.0050"), ("c000", "0.0000")):
    for h in M:
        lo, hi = block_ci(raw[ctag][h]["d"], mon[h]); qlo, qhi = block_ci(raw[ctag][h]["d"], qtr[h])
        myci[(ctag, h)] = (lo, hi, qlo, qhi)
        v = summ["main_step5"]["by_cost"][ckey]["A_vs_CUR"][h]
        same = ((lo > 0) == (v["d_ci"][0] > 0)) and ((hi < 0) == (v["d_ci"][1] < 0)) and ((qlo > 0) == (v["d_ci_quarter_block"][0] > 0))
        P(f"  [{ctag} {h:5s}] 내 월 블록 [{lo:+.3f}, {hi:+.3f}] 분기 [{qlo:+.3f}, {qhi:+.3f}] · summary 월 {v['d_ci']} 분기 {v['d_ci_quarter_block']} · 0 포함 여부 {'같음' if same else '다름(씨앗에 따라 갈림 — 경계)'}")
m = raw["c050"]
k1 = m["front"]["ann"] > 0 and m["back"]["ann"] > 0
sv = summ["main_step5"]["by_cost"]["0.0050"]["A_vs_CUR"]["all"]
k2 = sv["d_ci"][0] > 0 and sv["d_ci_quarter_block"][0] > 0
k3 = all(raw[c]["all"]["ann"] > 0 for c in ("c025", "c050", "c080"))
k4 = m["front"]["dsh"] > 0 and m["back"]["dsh"] > 0
k5 = m["all"]["dmdd"] >= 0 and m["all"]["dworst"] >= 0
mr = masks(np.array(navr.index))["all"]
a = met(navr["A_c050"].values, np.array(navr.index), mr); b = met(navr["CUR_c050"].values, np.array(navr.index), mr)
ref_ann = (np.log1p(a["r"]) - np.log1p(b["r"])).mean() * 252 * 100
k6 = ref_ann > 0
mine = {"k1": k1, "k2": k2, "k3": k3, "k4": k4, "k5": k5, "k6": k6}
theirs = dict(zip(("k1", "k2", "k3", "k4", "k5", "k6"), summ["judge"]["conditions"].values()))
P(f"  내 k1..k6 {mine}")
P(f"  summary   {theirs} · {'일치' if mine == theirs else '불일치'}")
if mine != theirs:
    problems.append("(5) 판정 조건 불일치")
if all(mine.values()):
    tag = "여섯 조건 모두 통과"
elif sv["d_ci"][1] < 0:
    tag = "A 가 나쁨"
elif k1 and k3:
    tag = "기움(A 쪽) — 방향은 같으나 교체 근거 부족"
elif m["front"]["ann"] < 0 and m["back"]["ann"] < 0:
    tag = "기움(현행 쪽)"
else:
    tag = "못 가림"
P(f"  내 꼬리표 '{tag}' · summary '{summ['judge']['tag']}' · {'일치' if tag == summ['judge']['tag'] else '불일치'}")
if tag != summ["judge"]["tag"]:
    problems.append("(5) 꼬리표 불일치")
g0 = summ["main_step5"]["by_cost"]["0.0000"]["A_vs_CUR"]["all"]
sen = "늦게 풀림이 이득" if g0["d_ci"][0] > 0 else ("(나)" if g0["d_ci"][1] < 0 else "바구니 차이를 못 가림(늦게 풀림의 득실 불명)")
ce = raw["c050"]["all"]["ann"] - raw["c000"]["all"]["ann"]
P(f"  결론 문장: 비용 0 전체 월 구간 {g0['d_ci']} → '{sen}' · 비용 효과 {ce:+.4f}%p → {'비용은 A 가 더 씀' if ce < 0 else '비용은 A 가 덜 씀'} · summary '{summ['judge']['sentence']}'")
P(f"  사건 수(연속 구간) {info['differ_episodes']['all']} → 한 자리 {'맞음 — 사건 n 개 붙여야 함' if info['differ_episodes']['all'] < 10 else '아님 — 붙일 의무 없음'}")
P("  경계 거리(원값):")
P(f"    k1: 앞 {m['front']['ann']:+.4f} · 뒤 {m['back']['ann']:+.4f}%p/년 (뒤 절반 로그 차 합 {m['back']['d'].sum()*100:+.4f}%p, {len(m['back']['d'])}일)")
P(f"    k3: 0.25% {raw['c025']['all']['ann']:+.4f} · 0.50% {raw['c050']['all']['ann']:+.4f} · 0.80% {raw['c080']['all']['ann']:+.4f}")
P(f"    k4: 샤프 차 앞 {m['front']['dsh']:+.4f} · 뒤 {m['back']['dsh']:+.4f} · 전체 {m['all']['dsh']:+.4f}")
P(f"    k5: 낙폭 차 {m['all']['dmdd']:+.4f}%p · 최악 연도 차 {m['all']['dworst']:+.4f}%p")
P(f"    k6: 매일 주기 전체 {ref_ann:+.4f}%p/년 (summary {summ['ref_step1']['by_cost']['0.0050']['A_vs_CUR']['all']['d_ann_pct']})")
P("  뒤 절반 부호가 비용에 따라 바뀌는가: " + " · ".join(f"{c} {raw[c]['back']['ann']:+.3f}" for c in ("c000", "c025", "c050", "c080")))
P("  (참고) 비용 0.25% 로 판정했다면 k1 = " + str(raw["c025"]["front"]["ann"] > 0 and raw["c025"]["back"]["ann"] > 0) + " — 판정 비용은 0.50% 로 잠겨 있어 꼬리표는 바뀌지 않는다. 다만 꼬리표가 뒤 절반 −0.03%p/년에 걸려 있다는 뜻")
# 하루짜리 민감도: 뒤 절반 합이 하루 차이로 뒤집히는가
db = m["back"]["d"]
P(f"    뒤 절반 일별 로그 차: |최대| 하루 {np.abs(db).max()*100:.3f}%p · 절반 합 {db.sum()*100:+.4f}%p → 가장 큰 하루보다 합이 {'작다(하루가 부호를 정함)' if abs(db.sum()) < np.abs(db).max() else '크다'}")
last = dates[np.flatnonzero(M['back'])]
cum = np.cumsum(db) * 100
sgn = np.sign(cum)
flips = int((np.diff(sgn[sgn != 0]) != 0).sum())
P(f"    뒤 절반 누적 로그 차 경로: 최소 {cum.min():+.2f} ({last[cum.argmin()]}) · 최대 {cum.max():+.2f} ({last[cum.argmax()]}) · 끝 {cum[-1]:+.2f} · 부호 바뀐 횟수 {flips}")
for tail in (20, 60, 120, 250):
    P(f"      끝에서 {tail}일 전에 멈췄다면 뒤 절반 누적 {cum[-1-tail]:+.3f}%p ({last[-1-tail]})")

# ───────────────────────── (6) 신호 csv 이상 ─────────────────────────
P("\n" + "=" * 20, "(6) signals_main_step5.csv 이상 여부")
P(f"  줄 수 {len(sg)} (summary {info['signals']}) · i 간격 {sorted(set(np.diff(sg.i)))} · 첫 i {sg.i.iloc[0]} · 첫 신호 {sg.date.iloc[0]} 매수 {sg.entry.iloc[0]} · 끝 신호 {sg.date.iloc[-1]} 매수 {sg.entry.iloc[-1]}")
P(f"  sub 순환 맞음: {bool((sg['sub'].values == np.arange(len(sg)) % 8).all())} · 칸별 첫 매수일 {sg.groupby('sub').entry.min().tolist()}")
f8 = sg.groupby("sub").entry.min().max()
P(f"  8칸이 다 찬 날 {f8} · 2016-01-04 전: {f8 < EVAL}")
if not f8 < EVAL:
    problems.append("(6) 평가 시작 전 칸 미충족")
P(f"  entry > date 전부: {bool((sg.entry > sg.date).all())} · 날짜 오름차순: {bool(sg.date.is_monotonic_increasing)} · 신호일이 nav 달력에 다 있음(12/1 이후): {all(d in pos for d in sg.date[sg.date >= dates[0]])}")
ent_gap = [pos[e] - pos[d] for d, e in zip(sg.date, sg.entry) if d in pos and e in pos]
P(f"  매수일 − 신호일(거래일) 값: {sorted(set(ent_gap))}")
for c in ("n_ok", "n_os", "n_lv"):
    P(f"  {c}: 최소 {sg[c].min()} ({sg.date[sg[c].idxmin()]}) · 중앙 {sg[c].median():.0f} · 최대 {sg[c].max()} ({sg.date[sg[c].idxmax()]})")
P(f"  n_os/n_ok 범위 [{(sg.n_os/sg.n_ok).min():.4f}, {(sg.n_os/sg.n_ok).max():.4f}] · n_lv/n_ok [{(sg.n_lv/sg.n_ok).min():.4f}, {(sg.n_lv/sg.n_ok).max():.4f}] (0.20 근처여야 · 매수일 거래 없는 종목만큼 작아짐 · 동률이면 커짐)")
if sg.n_ok.min() < 300:
    problems.append("(6) n_ok < 300")
for s in ("CUR", "A", "OS", "LV"):
    t = sg[f"tau_{s}"]; k = sg[f"stuck_{s}"]
    inr = bool(((t >= 0) & (t <= 1)).all())
    P(f"  tau_{s}: [{t.min():.4f}, {t.max():.4f}] 평균(평가 창) {e5[f'tau_{s}'].mean():.4f} · [0,1] 안 {inr} · 0.5 인 줄 {int((t == 0.5).sum())} · stuck_{s}: 최대 {k.max():.4f} ({sg.date[k.idxmax()]}) 평균(평가 창) {e5[f'stuck_{s}'].mean():.5f} (summary {info['stuck_weight_mean'][s]}) · >5% 인 줄 {int((k > 0.05).sum())}")
    if not inr:
        problems.append(f"(6) tau_{s} 범위 밖")
first8 = sg.iloc[:8]
P(f"  첫 8줄 tau 가 전부 0.5: {bool((first8[[f'tau_{s}' for s in ('CUR','A','OS','LV')]] == 0.5).all().all())} · 9번째 줄부터 0.5 정확히인 줄: {int((sg.iloc[8:][[f'tau_{s}' for s in ('CUR','A','OS','LV')]] == 0.5).sum().sum())}")
st = (e5.n_lv_stale / e5.n_lv)
P(f"  저변동 중 오래 거래 없던 종목 비율(평가 창): 평균 {st.mean():.5f} (summary {info['lv_stale_share_mean']}) · 최대 {st.max():.4f} ({e5.date[st.idxmax()]}) · n_lv_stale 최대 {e5.n_lv_stale.max()}")
# 같은 쪽을 골랐는데 tau 가 다른 줄(칸의 옛 바구니가 달라서 — 정상) / 같은 옛·새 바구니인데 다른 줄
same_kind = e5[e5.kind_CUR == e5.kind_A]
P(f"  같은 쪽을 고른 신호 {len(same_kind)}개 중 tau_CUR ≠ tau_A {int((same_kind.tau_CUR != same_kind.tau_A).sum())}개(40일 전 그 칸이 갈렸던 경우여야 함)")
prev_diff = (e5.kind_CUR != e5.kind_A).shift(8).fillna(False).values
sk = (e5.kind_CUR == e5.kind_A).values
odd = int((sk & ~prev_diff & (e5.tau_CUR.values != e5.tau_A.values)).sum())
P(f"    그중 40일 전(8신호 전)에도 같은 쪽이었는데 tau 가 다른 줄: {odd} (0 이어야 함)")
if odd:
    problems.append(f"(6) 설명 안 되는 tau 차이 {odd}줄")
# 고정 전략 tau 가 CUR/A 와 같은가(같은 쪽·같은 옛 쪽일 때)
lvlv = (e5.kind_CUR == "LV").values & (e5.kind_CUR.shift(8) == "LV").values
P(f"  현행이 저변동→저변동인 줄 {int(lvlv.sum())}개에서 tau_CUR == tau_LV: {bool((e5.tau_CUR.values[lvlv] == e5.tau_LV.values[lvlv]).all())}")
osos = (e5.kind_A == "OS").values & (e5.kind_A.shift(8) == "OS").values
P(f"  A 가 과매도→과매도인 줄 {int(osos.sum())}개에서 tau_A == tau_OS: {bool((e5.tau_A.values[osos] == e5.tau_OS.values[osos]).all())}")
P(f"  쪽이 바뀐 교체의 tau 평균: 현행 {e5.tau_CUR[(e5.kind_CUR != e5.kind_CUR.shift(8)).values & e5.kind_CUR.shift(8).notna().values].mean():.3f} · 저변동 유지 {e5.tau_LV.mean():.3f} · 과매도 유지 {e5.tau_OS.mean():.3f}")
# 회전율 재계산
for h, mk in M.items():
    dsub = dates[mk]; lo_, hi_ = dsub[0], dsub[-1]
    for s in ("CUR", "A", "OS", "LV"):
        tv = sg[(sg.entry >= lo_) & (sg.entry <= hi_)][f"tau_{s}"].sum() / 8 / (mk.sum() / 252)
        th = summ["main_step5"]["by_cost"]["0.0050"]["metrics"][s][h]["turnover_per_year"]
        if round(tv, 3) != th:
            problems.append(f"(6) 회전율 불일치 {h} {s}: {tv:.3f} vs {th}")
    P(f"  회전율[{h}] 재계산: " + " · ".join(f"{s} {sg[(sg.entry >= lo_) & (sg.entry <= hi_)][f'tau_{s}'].sum() / 8 / (mk.sum() / 252):.3f}" for s in ("CUR", "A", "OS", "LV")) + " (summary 와 대조 — 불일치는 문제 목록에)")
P(f"  비용 효과 어림: 0.50% × (A 회전 − 현행 회전) = {0.5 * (summ['main_step5']['by_cost']['0.0050']['metrics']['A']['all']['turnover_per_year'] - summ['main_step5']['by_cost']['0.0050']['metrics']['CUR']['all']['turnover_per_year']):.3f}%p/년 vs summary 비용 효과 {summ['judge']['decomp_all_pct_per_year']['cost_effect']}")
# 매일 주기 신호도 간단히
er = sgr[sgr.date >= EVAL]
P(f"  [참고 주기] 줄 수 {len(sgr)} · n_ok 최소 {sgr.n_ok.min()} · tau 범위 [{sgr[[f'tau_{s}' for s in ('CUR','A','OS','LV')]].min().min():.4f}, {sgr[[f'tau_{s}' for s in ('CUR','A','OS','LV')]].max().max():.4f}] · 40칸 다 찬 날 {sgr.groupby('sub').entry.min().max()} · A ⊇ 현행 위반 {int(((sgr.on_CUR == 1) & (sgr.on_A == 0)).sum())}")
# nav 자체
P(f"  nav csv: 결측 {int(nav.isna().sum().sum())} · 0 이하 {int((nav.iloc[:, :16] <= 0).sum().sum())} · 비용 클수록 가치가 낮음(전 일자·네 전략): "
  + str(all(bool((nav[f'{s}_c000'] >= nav[f'{s}_c025'] - 1e-8).all() and (nav[f'{s}_c025'] >= nav[f'{s}_c050'] - 1e-8).all() and (nav[f'{s}_c050'] >= nav[f'{s}_c080'] - 1e-8).all()) for s in ("CUR", "A", "OS", "LV"))))
same_before = nav.index[(nav.CUR_c000 != nav.A_c000)]
P(f"  현행과 A 의 가치(비용 0)가 처음 달라지는 날 {same_before[0] if len(same_before) else '없음'} · csv 첫날({dates[0]}) 값 현행 {nav.CUR_c000.iloc[0]} A {nav.A_c000.iloc[0]} (준비 구간에 이미 갈림 → 평가 시작 칸 비중이 다름)")
r1 = nav.loc[dates[M['all']][0]] / nav.loc[dates[np.flatnonzero(M['all'])[0] - 1]] - 1
P(f"  평가 시작 전날 {dates[np.flatnonzero(M['all'])[0] - 1]} 이 csv 에 있음 · 평가 첫날 {dates[M['all']][0]}")
big = np.abs(raw['c050']['all']['a']['r']).max(), np.abs(raw['c050']['all']['b']['r']).max()
P(f"  일수익 |최대|: A {big[0]*100:.2f}% · 현행 {big[1]*100:.2f}% · 일별 로그 차 |최대| {np.abs(raw['c050']['all']['d']).max()*100:.3f}%p ({dates[ix][np.abs(raw['c050']['all']['d']).argmax()]})")

P("\n" + "=" * 20, "문제 목록")
if problems:
    for p in problems:
        P("  -", p)
else:
    P("  숫자 대조에서 어긋난 것 없음")
LOG.close()
