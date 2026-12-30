# -*- coding: utf-8 -*-
"""retire_calc.py — 소각 결정 본 계산(PREREG_buyback_cancel_20261228.md). 숫자는 전부 그 문서 값이고, 결과를 본 뒤 고치지 않는다. 신탁 주 계산이 끝나야 결합할 수 있다.

  selfcheck(시세 없음 · 언제나) → calibrate · count · join(한 번) · aux  — 뒤 넷은 --price-join 과 잠금 조건이 필요하다.
난수: 분기 블록 = 부를 때마다 seed 7 새로 · 월 블록(병기 24) = reset_rng() 뒤 P1 → P5 순서."""
import argparse, bisect, json, sys
from collections import defaultdict
import numpy as np, pandas as pd

import lock
from common import *
import prereg_counts_retire as R0                                              # 낱말·창 상수만 빌린다(prereg_freeze.py 와 같음)

H, GAP, FLOOR, COST = 40, 40, 0.1, 0.5
WINDOW = ("20160101", "20251231")
MIN_DAYS, MIN_EVENTS, YEAR_N, YEAR_SHARE, MIN_YEARS = 200, 300, 20, 0.70, 3
BUY = ("자기주식취득결정", "자기주식취득신탁계약체결결정"); ORDER = ("기각", "못 가름", "기움", "관측 후보"); METHODS = ("연도 묶음 t", "분기 블록", "월 블록")
norm_ = lambda s: s.replace(" ", "").replace("ㆍ", "").replace("·", "")


# ───────── 사건(시세 없음) ─────────
def events():
    """본인 회사 원공시 사건. clean = 깨끗한 보통주 이익소각 · unk = '못 가림' 3건(병기 12). 값은 전부 원공시 원문(src='doc')."""
    ro = lambda n: lock.sqlite3.connect(f"file:{(lock.KR / n).as_posix()}?mode=ro&immutable=1", uri=True); P, X = ro("pilot_retire.db"), ro("kr_events_pilot.db")
    E = pd.read_sql("SELECT e.root_rcept_no rcept_no, e.subject_corp_code corp, e.subject_stock_code stock, e.event_dt dt, e.excl_reason excl, f.corp_name_seen name, f.corp_cls_seen cls_now, c.mkt_then mkt FROM event e JOIN filing f ON f.rcept_no=e.root_rcept_no "
                    "JOIN filing_class c ON c.rcept_no=e.root_rcept_no AND c.rule_ver='retire_r1' WHERE e.rule_ver='retire_r1' ORDER BY 1", P)
    F = defaultdict(dict)
    for r, f, v in P.execute("SELECT rcept_no, field, val_num FROM filing_fact WHERE src='doc' AND field IN ('pct_ostk','n_ostk','tot_ostk')"): F[r][f] = v
    for q in ("pct_ostk", "n_ostk", "tot_ostk"): E[q] = [F[r].get(q, np.nan) for r in E.rcept_no]
    same, near, oth = defaultdict(set), defaultdict(list), defaultdict(set)
    for ty, cc, d, t in X.execute("SELECT pblntf_ty, corp_code, rcept_dt, report_nm FROM filing_index WHERE pblntf_ty IN ('B','I')"):
        t = norm_(t)
        if ty == "B" and (not t.startswith("[") or t.startswith("[첨부추가]")):                 # §2-4 고정 정의: 맨제목 + 지금 [첨부추가]
            z = {k for k in R0.K41_KW if k in t}; same[(cc, d)] |= z
            if z: near[cc].append(d)
        if not t.startswith("[") and "주식소각결정" not in t:                                      # 병기 9
            oth[(cc, d)] |= {g for g, w in (("실적", ("잠정)실적", "손익구조")), ("배당", ("배당결정",)), ("밸류업", ("기업가치제고",))) if any(k in t for k in w)}
    cal = sorted(d for d, n in X.execute("SELECT rcept_dt, count(*) FROM filing_index WHERE pblntf_ty='I' GROUP BY 1") if n >= R0.MIN_I and R0.dt.date(int(d[:4]), int(d[4:6]), int(d[6:])).weekday() < 5); P.close(); X.close()
    d8 = E.dt.str.replace("-", ""); E["k41"] = [frozenset(same.get(z, ())) for z in zip(E.corp, d8)]; E["oth"] = [bool(oth.get(z)) for z in zip(E.corp, d8)]
    prev = [(pd.Timestamp(d) - pd.Timedelta(days=7)).strftime("%Y%m%d") for d in E.dt]; E["near7"] = [any(a <= q < b for q in near.get(c, ())) for c, a, b in zip(E.corp, prev, d8)]     # 앞 달력 7일 안 8종 원공시
    E["grp"] = ["단독" if not k else "취득·신탁" if any(b in k for b in BUY) else "그 밖" for k in E.k41]
    E["clean"] = E.excl == ""; E["unk"] = E.excl == "other_kind:unknown_common"; E["body"] = E.dt.between(*R0.MAIN)
    E["fin"] = [c in tenyr.FIN_TICKERS or any((k in n.upper()) if k in ("SPAC", "REIT") else k in n for k in tenyr.FIN_KW) for c, n in zip(E.stock, E.name)]
    two = E[E.excl.isin(["", "same_day_dup"])].groupby(["corp", "dt"]).n_ostk.sum(); E["pct2"] = E.set_index(["corp", "dt"]).index.map(two) / E.tot_ostk * 100      # 같은 날 두 건은 합(병기 1~3)
    return E, cal, json.loads((lock.KR / "out_prereg_freeze.json").read_text(encoding="utf-8"))["retire"]


def keep_gap(E, pos, gap):
    """그 회사의 깨끗한 소각 사건 전체(동반·규모 무관)를 날짜순으로 — 앞에 남긴 사건의 진입 뒤 gap 거래일 안이면 뺀다. 시세 조건은 안 본다(확정 8)."""
    k = pd.Series(False, index=E.index); p = pd.Series(pos, index=E.index)
    for _, ix in E.sort_values("rcept_no").groupby("corp").groups.items():
        ix = [a for a in ix if p[a] >= 0]; k[ix] = ed.spaced(p[ix].values, gap)
    return k


def sample(E, keep, floor="pct_ostk", solo=True):
    """§2-5 ①~④ — ⑤(유니버스)는 시세판이 정한다."""
    return E.clean & E.body & (E[floor] >= FLOOR) & keep & ((E.grp == "단독") if solo else True)


def selfcheck():
    import hashlib
    E, cal, fz = events(); C = E[E.clean]; pos = np.array([bisect.bisect_left(cal, d.replace("-", "")) for d in C.dt]); K = {g: keep_gap(C, pos, g) for g in (GAP, 120, 10 ** 6)}; nf = ~C.fin
    solo = C.body & (C.grp == "단독"); s = solo & (C.pct_ostk >= FLOOR); m = sample(C, K[GAP]) & nf; a = sample(C, K[GAP], solo=False) & nf; M = C[m]; w = M.dt.between(*R0.K41_WIN); end = bisect.bisect_left(cal, CUT)
    y6 = C[(C.dt >= "2026-01-01") & (pos + 41 <= end)]; six = [int((y6.dt < R0.LAW).sum()), int((y6.dt >= R0.LAW).sum())]
    chk = {"깨끗한 사건": (len(C), 1474), "본체": (int(C.body.sum()), 774), "단독": (int(solo.sum()), 473), "바닥": (int(s.sum()), 470), "간격": (int((s & K[GAP]).sum()), 457), "금융 포함 규칙을 걸어도": (int(sum(with_fin(a, "KOSPI", b) for a, b in zip(C.stock[s & K[GAP]], C.name[s & K[GAP]]))), 457), "주 표본": (len(M), 432), "얼린 목록과 같음": (sorted(M.rcept_no) == fz["main_list"], True),
           "해시": (hashlib.sha256("\n".join(sorted(M.rcept_no)).encode()).hexdigest()[:8], "95432ca0"), "사건일": (len(set(pos[m.values])), 336), "앞": (int((M.dt < "2023-01-01").sum()), 107), "뒤": (int((M.dt >= "2023-01-01").sum()), 325),
           "병기1": (int(a.sum()), 661), "병기2": (int((a & (C.grp == "취득·신탁")).sum()), 137), "병기3": (int((a & (C.grp == "그 밖")).sum()), 92), "병기5": (int((M.pct_ostk >= 1).sum()), 354), "병기6": ([int((M.pct_ostk < 1).sum()), int(M.pct_ostk.between(1, 3, inclusive="left").sum()), int((M.pct_ostk >= 3).sum())], [78, 208, 146]),
           "병기7": ([int((s & nf).sum()), int((s & nf & K[120]).sum())], [445, 406]), "병기8": (int((s & nf & K[10 ** 6]).sum()), 263), "병기9": (int((~M.oth).sum()), 346), "병기10": (int((M.dt < "2025-01-01").sum()), 259), "병기11": ([int((~w).sum()), int(w.sum()), int((~M.near7).sum())], [135, 297, 398]),
           "병기12": (int(E.unk.sum()), 3), "병기13": (six, [121, 220]), "병기21": ([int((M.mkt == "K").sum()), int((M.mkt == "Y").sum())], [251, 181]), "지금 상장 아님": (int((M.cls_now == "E").sum()), 20), "깨진 종목": (int(M.stock.isin(BAD).sum()), 0), "같은 날 쌍이 주 표본에": (int((abs(M.pct2 - M.pct_ostk) > 1e-3).sum()), 0)}
    bad = {k: v for k, v in chk.items() if v[0] != v[1]}; print(f"소각 자체 점검 {len(chk)}항목 · 어긋남 {len(bad)}", bad or ""); return not bad


# ───────── 표본(시세 달력) ─────────
def prepare(M):
    """간격·유니버스를 시세 달력과 tenyr 로 다시 매기고, 얼린 432건과 달라진 접수번호를 적는다."""
    E, _, fz = events(); C = E[E.clean].copy(); pos, why = ed.assign_days(M.dates, [ed.receipt_day(a, b) for a, b in zip(C.dt, C.rcept_no)]); K = {g: keep_gap(C, pos, g) for g in (GAP, 120, 10 ** 6)}
    S = C[sample(C, K[GAP])]; e, n, lost = place(S, M); new = set(e.rcept_no); old = set(fz["main_list"]); rs = {r: q for q, v in lost.items() if q != "지금 상장 아님" for r in v}; gone = set(lost.get("지금 상장 아님", ()))
    drop = {r: "간격을 시세 달력으로 다시 매겨 빠짐" if r not in set(S.rcept_no) else rs.get(r, "그 밖") + ("(지금 상장 아님)" if r in gone else "") for r in sorted(old - new)}          # §11 깔때기는 얼린 432건에서 출발한다
    return E, C, K, e, dict(place_457=n, from_432=dict(시작=len(old), 까닭=pd.Series(drop, dtype=object).value_counts().to_dict(), 남음=len(old & new), 새로_들어옴=len(new - old)), calendar=pd.Series(why).value_counts().to_dict(), added=sorted(new - old), dropped=drop)


def liquid(M):
    """P5·P6·병기 17: [t−20, t−1] 평균 거래대금 ≥ 5억 그리고 [t−60, t−1] 거래 없는 날 이틀 미만."""
    return lambda i, lo=AMT, hi=np.inf: M.liquid[i] & (M.amt[i] >= lo) & (M.amt[i] < hi)


# ───────── 구간·라벨(§5·§6) ─────────
def interval(D, method, k=1.0):
    if method == "연도 묶음 t": return year4(D.x, D.year, k)
    if method == "분기 블록": return quarter4(D.x, D.q, k)
    return block4(D.x.mean(), block_dist(D.x, D.month), k)


def label(r):
    """위에서부터 처음 맞는 것 · 경계값(같음)은 낮은 쪽."""
    if r["days"] < MIN_DAYS or r["events"] < MIN_EVENTS: return "표본 부족"
    if r["hi"] <= COST: return "기각"
    if not r["lo"] > 0: return "못 가름"
    return "관측 후보" if all(r["P"].values()) else "기움"


def lowest(ls):
    return "표본 부족" if "표본 부족" in ls else min(ls, key=ORDER.index)


def judge(D, D5, X, X5, method, k):
    i1 = interval(D, method, k); i5 = interval(D5, method, k) if len(D5) else (np.nan,) * 4; yr = D.groupby("year").agg(x=("x", "mean"), n=("n", "sum")); big = yr[yr.n >= YEAR_N]; f, b = D.x[D.date < "20230101"].mean(), D.x[D.date >= "20230101"].mean(); med = (X.x.median(), X5.median())
    P = dict(P1=i1[0] > COST, P2=i1[2] > 0, P3=f > 0 and b > 0, P4=len(big) >= MIN_YEARS and (big.x > 0).mean() >= YEAR_SHARE, P5=i5[0] > 0, P6=med[0] > 0 and med[1] > 0)
    r = dict(method=method, k=k, events=int(D.n.sum()), days=len(D), T40=D.x.mean(), lo=i1[0], hi=i1[1], lo98=i1[2], hi98=i1[3], front=f, back=b, years={y: [z.x, int(z.n)] for y, z in yr.iterrows()}, p5=dict(events=int(D5.n.sum()), days=len(D5), d=D5.x.mean(), lo=i5[0], hi=i5[1]), median=dict(all=med[0], liquid=med[1]), P={q: bool(v) for q, v in P.items()})
    r["label"] = label(r); r["reverse"] = bool(r["hi"] < 0); return r


# ───────── 단계 ─────────
def calibrate(M, days, reps=N_FAKE):
    """days = 얼린 432건의 (사건일 칸, 그날 건수) — 종목 코드를 받지 않는다. 그날 가드 통과 종목에서 겹치지 않게 무작위로 뽑은 가짜 사건."""
    rng = np.random.default_rng(SEED_FAKE); G = []
    for i, c in days:
        d = M.day(int(i), H)
        if d is not None: G.append((i, int(c), d[1][d[0]] - d[1][d[0]].mean()))
    date = [M.dates[i] for i, *_ in G]; yr = np.array([d[:4] for d in date]); qd = np.array([f"{d[:4]}Q{(int(d[4:6]) - 1) // 3 + 1}" for d in date]); I = {q: [] for q in METHODS[:2]}; med = []
    for _ in range(reps):
        z = [x[rng.choice(len(x), min(c, len(x)), replace=False)] for _, c, x in G]; v = np.array([a.mean() for a in z]); med.append(np.median(np.concatenate(z)))
        I["연도 묶음 t"].append((v.mean(), *cluster_t(v, yr))); I["분기 블록"].append((v.mean(), *quarter4(v, qd)[:2]))
    rate = lambda q, k: float(np.mean([miss(*widen(m, (a, b), k)) for m, a, b in I[q]])); r = {q: rate(q, 1.0) for q in I}
    q = METHODS[0] if r[METHODS[0]] <= LIMIT else METHODS[1] if r[METHODS[1]] <= LIMIT else min(METHODS[:2], key=lambda z: r[z]); k = 1.0
    if r[q] > LIMIT:
        j = 1
        while rate(q, k) > 0.05 and j <= 200: k = round(1 + 0.05 * j, 2); j += 1
    return dict(reps=reps, seed=SEED_FAKE, days=len(G), events=int(sum(g[1] for g in G)), rate=r, method=q, k=k, rate_after=rate(q, k), fake_median=[float(x) for x in np.percentile(med, [5, 50, 95])], stop=bool(rate(q, k) > LIMIT))


def calibrate_days(M):
    """얼린 목록의 접수번호·접수일만 읽는다(종목 코드 칸을 부르지 않는다)."""
    fz = json.loads((lock.KR / "out_prereg_freeze.json").read_text(encoding="utf-8"))["retire"]; c = lock.sqlite3.connect(f"file:{(lock.KR / 'pilot_retire.db').as_posix()}?mode=ro&immutable=1", uri=True)
    d = dict(c.execute("SELECT root_rcept_no, event_dt FROM event WHERE rule_ver='retire_r1'")); c.close(); p, _ = ed.assign_days(M.dates, [ed.receipt_day(d[r], r) for r in fz["main_list"]]); u, n = np.unique(p[p >= 0], return_counts=True); return list(zip(u.tolist(), n.tolist()))


def count(M, e, info):
    keep = {a for a, i, k in zip(e.index, e.i, e.k) if (d := M.day(int(i), H)) is not None and d[0][k]}; p = e.loc[sorted(keep)]; idle = int(sum(not M.liquid[i, k] for i, k in zip(p.i, p.k)))
    d = int(p.i.nunique()); thin = thin_days(M, e, *WINDOW, (H,)); return dict(thin300=thin, thin_note=thin_note(thin), stop=d < MIN_DAYS or len(p) < MIN_EVENTS, frozen_end=frozen_end(e, M, H, keep), **info, funnel=funnel(e, M, H), passed=dict(events=len(p), days=p.i.nunique()), delist40=gone_counts(e, M, H, keep), idle_out_of_P5=idle, liquid_events=int(sum(bool(liquid(M)(i)[k]) for i, k in zip(p.i, p.k))))


def tables(M, e, **kw):
    X = excess(e, M, H, **kw); X5 = excess(e, M, H, cond=liquid(M), **kw); return daily(X), daily(X5), X, X.x[X.index.isin(X5.index)]      # P6 의 5억 표본도 빼는 값은 유니버스 전체 평균


def join(M, e, cal):
    lock.allow(M, "retire", "join"); t = tables(M, e); thin = thin_days(M, e, *WINDOW, (H,)); foot = [thin_note(thin)]
    if len(t[0]) < MIN_DAYS or t[0].n.sum() < MIN_EVENTS: return dict(label="표본 부족", days=len(t[0]), events=int(t[0].n.sum()), thin300=thin, foot=foot)      # 라벨 없음 — 값을 내지 않고 멈춘다(§6)
    tenyr.reset_rng(); A = {q: judge(*t, q, cal["k"] if q == cal["method"] else 1.0) for q in METHODS}; m = A[cal["method"]]
    return dict(thin300=thin, main=m, methods=A, label=lowest([z["label"] for z in A.values()]), main_label=m["label"], fake_median=cal["fake_median"], foot=foot + ["보유 중 상장폐지된 종목은 마지막 가격을 유지한 값이다(건수는 retire_count.json).", "신탁 사전등록의 trust_c 3건·계약 금액 각주는 소각 표본에 닿지 않는다."])


def tail(M, i, h, jump="excl"):
    """우측 꼬리 지표의 재료 — 진입 다음 날 ~ h일 종가의 최고·최저(진입가 대비). 하나라도 빈 값이면 뺀다."""
    d = M.day(int(i), h, jump=jump)
    if d is None: return None
    w = M.F[i + 2:i + 2 + h]; ok = d[0] & ~np.isnan(w).any(0); p = M.C[i + 1]
    with np.errstate(all="ignore"): return ok, w.max(0) / p - 1, w.min(0) / p - 1


def hot20(M, e):
    """접수 전 20거래일 수익(t−21 → t−1)이 그날 상위 20% 인가 — 1 · 0 · 값 없음 −1. 순위는 t·t+1 조건을 채운 종목으로만(진입 뒤를 안 본다)."""
    o = []
    for i, j in zip(e.i, e.k):
        v = M.C[i - 1] / M.C[i - 21] - 1 if i >= 21 else np.full(M.m, np.nan); z = M.base(int(i)) & ~np.isnan(v); o.append(-1 if np.isnan(v[j]) or not z.any() else int((v[z] < v[j]).mean() >= 0.8))
    return np.array(o, int)


def aux(M, E, C, K, e, cal, Mfin=None):
    """병기 25줄 — 라벨에 영향 없음(24 만 join 에서 이미 라벨에 썼다)."""
    lock.allow(M, "retire", "aux"); q, k = cal["method"], cal["k"]; O = {"구간": f"{q} · 배수 {k} · 해(분기)가 하나뿐이라 못 내면 ci 는 비고 월 블록(ci_month)만"}
    def one(D):
        if not len(D): return dict(days=0)
        c = interval(D, q, k)[:2]; r = dict(days=len(D), events=int(D.n.sum()), d=D.x.mean(), ci=c)
        if c[0] != c[0]: tenyr.reset_rng(); r["ci_month"] = interval(D, "월 블록")[:2]
        return r
    def T(s, h=H, f=None, **kw): return one(daily(excess(s, M, h, f, **kw)))
    pl = lambda z, m=M: place(C[z], m)[0]; g = K[GAP]; al = sample(C, g, "pct2", solo=False)
    O["1 동반 포함 전체"] = T(pl(al)); O["2 취득·신탁 동반만"] = T(pl(al & (C.grp == "취득·신탁"))); O["3 그 밖 6종 동반만"] = T(pl(al & (C.grp == "그 밖")))
    if Mfin is not None: O["4 금융 포함(대조도 금융 포함)"] = one(daily(excess(place(C[sample(C, g)], Mfin)[0], Mfin, H)))
    O["5 규모 1% 이상"] = T(e[e.pct_ostk >= 1]); X = excess(e, M, H); b = {"<1": X[X.pct_ostk < 1], "1~3": X[X.pct_ostk.between(1, 3, inclusive="left")], "≥3": X[X.pct_ostk >= 3]}; O["6 규모 세 칸"] = {n: one(daily(z)) for n, z in b.items()}; dd = {n: daily(z).x.mean() for n, z in b.items()}; O["6 위−아래(사건일 값끼리)"] = dd["≥3"] - dd["<1"]; O["6 위−아래(사건 단위)"] = dict(d=b["≥3"].x.mean() - b["<1"].x.mean(), ci_year=cluster_t_diff(b["≥3"].x, b["≥3"].year, b["<1"].x, b["<1"].year) if min(len(b["≥3"]), len(b["<1"])) else None)
    yes = pd.Series(True, index=C.index); O["7 간격 없이"] = T(pl(sample(C, yes))); O["7 간격 120"] = T(pl(sample(C, K[120]))); O["8 회사의 첫 소각만"] = T(pl(sample(C, K[10 ** 6]))); O["9 같은 날 실적·배당·밸류업 없음"] = T(e[~e.oth]); O["10 2025 뺌"] = T(e[e.dt < "2025-01-01"])
    w = e.dt.between(*R0.K41_WIN); O["11 K41 창 밖"] = T(e[~w]); O["11 K41 창 안"] = T(e[w]); O["11 앞 7일 8종 없음"] = T(e[~e.near7])
    U = E[E.clean | E.unk].copy(); U["clean"] = True; ku = keep_gap(U, ed.assign_days(M.dates, [ed.receipt_day(x, y) for x, y in zip(U.dt, U.rcept_no)])[0], GAP); O["12 '못 가림' 넣음"] = T(place(U[sample(U, ku)], M)[0]); O["12 쌍 규모를 앞 것만으로(동반 포함 전체)"] = T(pl(sample(C, g, solo=False)))
    y6 = C.clean & (C.dt >= "2026-01-01") & (C.grp == "단독") & (C.pct_ostk >= FLOOR) & g; O["13 2026-01-01~03-05"] = T(pl(y6 & (C.dt < R0.LAW))); O["13 2026-03-06~"] = T(pl(y6 & (C.dt >= R0.LAW)))
    O["14 up5 차"] = T(e, 5, up); O["14 5일 초과"] = T(e, 5); O["15 20일"] = T(e, 20); O["15 60일"] = T(e, 60); O["16 사건 단위"] = dict(mean=X.x.mean(), beat=(X.x > 0).mean() * 100, n=len(X)); L = liquid(M)
    O["17 20억 이상"] = T(e, cond=lambda i: L(i, 2e9)); O["17 5억 미만"] = T(e, cond=lambda i: L(i, 0, AMT)); O["18 −20% 이하 비율 차"] = T(e, H, lambda r: (np.asarray(r) <= -20) * 100.0); m = one(daily(X)); O["19 비용"] = {c: dict(d=m["d"] - c, ci=[x - c for x in m["ci"]]) for c in (0.35, 1.0)} if len(X) else None
    def tri(i, j):
        z = M.base(int(i)) & ~np.isnan(M.amt[i]); a = M.amt[i]                          # 경계는 진입 뒤를 안 보는 종목으로
        if np.isnan(a[j]) or not z.any(): return np.zeros(M.m, bool)
        lo, hi = thirds(a[z]); return z & ({"하": a <= lo, "중": (a > lo) & (a <= hi), "상": a > hi}[third(a[j], lo, hi)])
    O["20 같은 거래대금 3분위 대조"] = T(e, ctrl=tri); O["21 그때 시장별"] = {n: T(e[e.mkt == n]) for n in ("K", "Y")}
    def own(s, val):
        """진입 뒤 수익 말고 다른 값(val(i) → 종목 줄)으로 사건 − 같은 날 대조."""
        A = []
        for a, i, j in zip(s.index, s.i, s.k):
            d = M.day(int(i), H); v = val(int(i)) if d is not None else None
            if v is not None and d[0][j] and v[j] == v[j]: ok = d[0] & ~np.isnan(v); A.append((a, v[j], v[ok].mean()))
        Z = pd.DataFrame(A, columns=["ix", "v", "b"]).set_index("ix"); Z["x"] = Z.v - Z.b; return s.join(Z, how="inner")
    O["22 못 먹는 몫(t−1→t+1)"] = one(daily(own(e, lambda i: (M.C[i + 1] / M.C[i - 1] - 1) * 100 if i >= 1 else None))); s = e.copy(); s["i"] = s.i - 60; s = s[s.i >= 0]; s["date"] = [M.dates[i] for i in s.i]; s["month"] = s.date.str[:6]; s["year"] = s.date.str[:4]; s["q"] = s.year + "Q" + ((s.date.str[4:6].astype(int) - 1) // 3 + 1).astype(str); O["22 가짜 날짜 60일 전"] = T(s)
    hot = hot20(M, e); O["22 접수 전 20일 상위 20%만"] = T(e[hot == 1]); O["22 상위 20% 뺌"] = T(e[hot == 0]); O["22 접수 전 20일 값 없음(둘 다에서 뺌)"] = int((hot == -1).sum())
    O["23 ±35% 안 뺌"] = T(e, jump="none"); O["23 진짜 손실 남김"] = T(e, jump="real"); O["23 진짜 손실 + 상폐 −90%"] = T(e, jump="real", dead="dead"); O["23 t+2 진입"] = T(e, delay=2)
    def hit(h, col, f):
        A = []
        for a, i, j in zip(e.index, e.i, e.k):
            d = tail(M, i, h)
            if d is not None and d[0][j]: v = f(d[col]) * 100.0; A.append((a, v[j], v[d[0]].mean()))
        Z = pd.DataFrame(A, columns=["ix", "v", "b"]).set_index("ix"); Z["x"] = Z.v - Z.b; return one(daily(e.join(Z, how="inner")))
    O["25 Hit30_60"] = hit(60, 1, lambda v: v >= 0.30 - 1e-6); O["25 Hit50_120"] = hit(120, 1, lambda v: v >= 0.50 - 1e-6); O["25 Bust15_60"] = hit(60, 2, lambda v: v <= -0.15 + 1e-6); O["25 Bust15_120"] = hit(120, 2, lambda v: v <= -0.15 + 1e-6); return O


def main():
    a = argparse.ArgumentParser(allow_abbrev=False); a.add_argument("stage", choices=("selfcheck",) + lock.STAGES); a.add_argument("--price-join", action="store_true"); a.add_argument("--resume"); a = a.parse_args(); safe_out()
    if a.stage == "selfcheck":
        return 0 if selfcheck() else 1
    tok = lock.require("retire", a.stage, a.price_join, a.resume); M = load_real(tok)
    if a.stage == "calibrate": r = calibrate(M, calibrate_days(M))
    else:
        E, C, K, e, info = prepare(M); cal = None if a.stage == "count" else json.loads((lock.OUT / "retire_calibrate.json").read_text(encoding="utf-8"))
        if a.stage == "join": d = daily(excess(e, M, H)); same_n("retire", len(d), int(d.n.sum()))
        r = count(M, e, info) if a.stage == "count" else join(M, e, cal) if a.stage == "join" else aux(M, E, C, K, e, cal, load_real(tok, fin=True))
    save("retire", a.stage, r); lock.finish(tok); report(r); return 0


if __name__ == "__main__":
    sys.exit(main())
