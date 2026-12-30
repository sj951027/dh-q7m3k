# -*- coding: utf-8 -*-
"""trust_calc.py — 신탁 체결 본 계산(PREREG_trust_contract_20261228.md). 숫자는 전부 그 문서 값이고, 결과를 본 뒤 고치지 않는다.

  python -X utf8 trust_calc.py selfcheck                 시세 없음 · 언제나 됨: 표본·해시·금액·병기 건수를 문서와 맞춘다
  python -X utf8 trust_calc.py calibrate --price-join     가짜 사건 1,000벌 눈금(잠금)
  python -X utf8 trust_calc.py count     --price-join     수익을 붙이기 전 건수·R 칸·해별 경계(잠금)
  python -X utf8 trust_calc.py join      --price-join     진짜 결합 — 한 번(잠금)
  python -X utf8 trust_calc.py aux       --price-join     병기 24(잠금)
난수 순서(고정): reset_rng() → H1 up5 월 블록 → T4 월 블록 → H2 상−하 · 다시 reset_rng() → (꼬리표) 5억 up5(H2 를 보류해도 값이 같게). 병기는 줄마다 reset_rng()."""
import argparse, json, sys
from collections import defaultdict
import numpy as np, pandas as pd

import lock
from common import *

SPLIT, H5, H40 = "20200101", 5, 40
WINDOW = ("20160101", "20230531"); HOLD = "측정 보류(눈금 미달)"
AMT_LO, AMT_HI, LOOKBACK, MIN_PRIOR, MIN_LAYER = 2e9, 5e9, 365, 60, 10
FOOT = {"20170811000160": "계약 금액이 원문에 1,495,246원으로 적혀 있다. 등록에 고치거나 빼는 규칙이 없어 그대로 썼다. H2(자기 칸 · 뒤 365일 사건의 칸 경계 · 조건 ⑥)와 병기 21~24 에 닿고 H1 에는 안 닿는다.",
        "20200110000246": "계약 전 보유 비율 칸에 주식 수(1,266,638)가 적혀 있다 — 병기 24 의 거꾸로 낸 주식 수가 100주로 나온다.",
        "trust_c": "못 이은 [첨부정정] 3건(20160602000163 · 20170203000135 · 20210910000343)은 2026-12-29 DART 답이 014(파일 없음)라 원공시였는지 확인하지 못했다. 확정 표본 1,590건은 그대로다(§9-1)."}


# ───────── 사건(시세 없음) ─────────
def events():
    """뿌리 공시 전부(깨끗한 것 + 같은 날 둘째). main = 확정 표본. amt = 그날 합계 · amt1 = 남긴 1건."""
    c = lock.sqlite3.connect(f"file:{(lock.KR / 'pilot_trust.db').as_posix()}?mode=ro&immutable=1", uri=True)
    E = pd.read_sql("SELECT e.root_rcept_no rcept_no, e.subject_corp_code corp, e.subject_stock_code stock, e.event_dt dt, e.excl_reason excl, f.corp_cls_seen cls_now, c.prefix_kind prefix, c.mkt_then mkt, c.mkt_src "
                    "FROM event e JOIN filing f ON f.rcept_no=e.root_rcept_no AND f.corp_code=e.root_corp_code JOIN filing_class c ON c.rcept_no=e.root_rcept_no AND c.corp_code=e.root_corp_code AND c.rule_ver='trust_v1' "
                    "WHERE e.rule_ver='trust_v1' ORDER BY 1", c)
    strict = {r[0] for r in c.execute("SELECT root_rcept_no FROM event WHERE rule_ver='trust_v1_strict' AND excl_reason=''")}; F = defaultdict(dict)
    for r, s, f, v, g in c.execute("SELECT rcept_no, src, field, val_num, flag FROM filing_fact WHERE field IN ('ctr_prc','aq_wtn_div_ostk','aq_wtn_div_ostk_rt') AND val_num IS NOT NULL"):
        if s == "doc" or (s == "api_latest" and g == "rcept_eq_orig"):            # 번호가 뿌리가 아닌 api_latest 는 쓰면 안 되는 값(§4)
            F[r].setdefault(f, {})[s] = v
    get = lambda r, f: (lambda z: z.get("doc", z.get("api_latest", np.nan)))(F[r].get(f, {}))
    c.close(); fz = json.loads((lock.KR / "out_prereg_freeze.json").read_text(encoding="utf-8"))["trust"]
    E["amt1"] = [get(r, "ctr_prc") for r in E.rcept_no]; E["own"] = [get(r, "aq_wtn_div_ostk") for r in E.rcept_no]; E["own_rt"] = [get(r, "aq_wtn_div_ostk_rt") for r in E.rcept_no]
    day = E[E.excl.isin(["", "same_day_dup"])]; E["amt"] = E.set_index(["corp", "dt"]).index.map(day.groupby(["corp", "dt"]).amt1.sum())
    c = lock.sqlite3.connect(f"file:{(lock.KR / 'kr_events_pilot.db').as_posix()}?mode=ro&immutable=1", uri=True); first = {}
    for q, d, rm in c.execute("SELECT corp_code, rcept_dt, rm FROM filing_index WHERE pblntf_ty='I' AND rm<>''"):
        if any(ch in rm for ch in "유코넥") and d < first.get(q, "9"): first[q] = d
    c.close(); E["mkt_later"] = [first.get(q, "9") > d.replace("-", "") for q, d in zip(E.corp, E.dt)]             # 그때 시장을 뒤 공시에서 빌림(앞이나 같은 날에 시장이 적힌 거래소공시가 없음)
    E["strict"] = E.rcept_no.isin(strict); E["main"] = E.rcept_no.isin(fz["main_list"]); E["renewal"] = E.rcept_no.isin(fz["renewal_out"]); return E, fz


def with_corrections(E):
    """병기 2 — 확정 표본 + 확인용 창의 정정·연장 줄(기재정정·연장결정·첨부정정)."""
    c = lock.sqlite3.connect(f"file:{(lock.KR / 'pilot_trust.db').as_posix()}?mode=ro&immutable=1", uri=True)
    X = pd.read_sql("SELECT f.rcept_no, f.corp_code corp, f.stock_code_seen stock, f.rcept_dt dt, f.corp_cls_seen cls_now, c.prefix_kind prefix FROM filing f JOIN filing_class c ON c.rcept_no=f.rcept_no AND c.corp_code=f.corp_code "
                    "WHERE c.rule_ver='trust_v1' AND f.pblntf_ty='B' AND c.prefix_kind IN ('기재정정','연장결정','첨부정정') AND f.rcept_dt<='2023-05-31'", c); c.close()
    return pd.concat([E[E.main][["rcept_no", "corp", "stock", "dt", "cls_now", "prefix"]], X], ignore_index=True)


def selfcheck():
    """문서 §2·§4·§7 의 건수와 맞춘다(시세 없음)."""
    import hashlib
    E, fz = events(); S = E[E.main]; h = lambda l: hashlib.sha256("\n".join(sorted(l)).encode()).hexdigest(); X = with_corrections(E); vc = X.prefix[len(S):].value_counts()
    d = pd.to_datetime(S.dt); prior = np.array([((d >= x - pd.Timedelta(days=LOOKBACK)) & (d < x)).sum() for x in d])
    chk = {"확정 표본": (len(S), 1590), "목록 해시": (h(S.rcept_no)[:8], "52734603"), "뺀 연장": (int((E.renewal).sum()), 22), "연장 해시": (h(E.rcept_no[E.renewal])[:8], "41ade87d"), "회사": (S.corp.nunique(), 691), "사건일": (S.dt.nunique(), 883), "달": (S.dt.str[:7].nunique(), 89),
           "앞": (int((S.dt < "2020-01-01").sum()), 692), "뒤": (int((S.dt >= "2020-01-01").sum()), 898), "2020-03": (int(S.dt.str.startswith("2020-03").sum()), 194), "깨진 종목 사건(052670)": (int(S.stock.isin(BAD).sum()), 4),
           "금액 없음": (int(S.amt1.isna().sum()), 0), "20억 이하": (int((S.amt <= AMT_LO).sum()), 631), "50억 이상": (int((S.amt >= AMT_HI).sum()), 620), "사이": (int(((S.amt > AMT_LO) & (S.amt < AMT_HI)).sum()), 339), "앞 365일 60건 미만": (int((prior < MIN_PRIOR).sum()), 62),
           "병기1 지금 [첨부추가]": (int((S.prefix == "첨부추가").sum()), 88), "병기2 기재정정": (int(vc["기재정정"]), 185), "병기2 연장결정": (int(vc["연장결정"]), 1605), "병기2 첨부정정": (int(vc["첨부정정"]), 53), "병기3 엄격판": (int(S.strict.sum()), 1530),
           "병기24 주식 수 역산": (int(((S.own > 0) & (S.own_rt > 0)).sum()), 1132), "그때 코스닥": (int((S.mkt == "K").sum()), 1108), "병기10 뒤 공시에서 빌림": (int(E.mkt_later[E.excl.eq("") & (E.dt <= "2023-05-31")].sum()), 13), "코드 없음": (int((S.stock.fillna("") == "").sum()), 0), "각주 금액 1건": (float(S.amt.loc[S.rcept_no == "20170811000160"].iloc[0]), 1495246.0)}
    bad = {k: v for k, v in chk.items() if v[0] != v[1]}; print(f"신탁 자체 점검 {len(chk)}항목 · 어긋남 {len(bad)}", bad or ""); return not bad


# ───────── H2 칸(수익을 안 본다) ─────────
def amount_ratio(e, M):
    """R = 그날 합계 금액 ÷ [t−20, t−1] 평균 거래대금. 못 내는 사건은 NaN. ok = §3 의 t·t+1 조건 + 거래 없는 날 기준 + R 있음."""
    a = np.array([M.amt[i, k] for i, k in zip(e.i, e.k)], float); e = e.copy(); e["amt20"] = a
    with np.errstate(all="ignore"):
        e["R"] = np.where(a > 0, e.amt / a, np.nan)
    e["liquid"] = [bool(M.liquid[i, k]) for i, k in zip(e.i, e.k)]; e["base"] = [bool(M.base(i)[k]) for i, k in zip(e.i, e.k)]; e["pool"] = e.base & e.liquid & e.R.notna(); return e


def cells(e, val="R", days=LOOKBACK, min_prior=MIN_PRIOR):
    """접수일 d 의 칸 = [d−365일, d−1일] 에 접수된 앞 사건들의 1/3·2/3 분위로. 앞 사건 60건 미만·자기 값 없음이면 None."""
    d = pd.to_datetime(e.dt).values; p = e.pool.values; v = e[val].values.astype(float); o, q1, q2, n = [], [], [], []
    for j in range(len(e)):
        w = v[p & (d >= d[j] - np.timedelta64(days, "D")) & (d < d[j])]; n.append(len(w))
        lo, hi = thirds(w) if len(w) >= min_prior else (np.nan, np.nan); q1.append(lo); q2.append(hi); o.append(third(v[j], lo, hi) if p[j] and len(w) >= min_prior else None)
    return pd.DataFrame(dict(cell=o, lo=q1, hi=q2, n_prior=n), index=e.index)


def prepare(M):
    E, _ = events(); S = E[E.main].drop(columns=["excl"]); e, n, lost = place(S, M); e = amount_ratio(e, M); return E, e.join(cells(e)), n, lost


# ───────── 라벨(§6) ─────────
def label_h1(r):
    """r: days · months · up5 95 하·상 · 98.33 하 · 앞 · 뒤 · T4 95 상 · 해 묶음 하. 전부 눈금을 거친 구간."""
    if r["days"] < 200 or r["months"] < 40: return "표본 부족"
    if r["lo"] > 0:
        six = [r["lo"] > 5, r["days"] >= 200, r["front"] > 0 and r["back"] > 0, r["lo98"] > 0, r["t4_hi"] >= 0, r["ylo"] > 0]
        return "재확인" if all(six) else "기움"
    return "역방향" if r["hi"] < 0 else "노이즈(재확인 못 함)"


def label_h2(r, h1):
    if h1 not in ("재확인", "기움"): return "라벨 없음(H1 이 서지 않음)"
    if not r["lo"] > 0: return "못 가름" + (" — 작은 쪽이 더 컸다" if r["hi"] < 0 else "")
    return "얹을 만함" if r["lo98"] > 0 and r["ylo"] > 0 and r["front"] > 0 and r["back"] > 0 and r["layer"] and r["abs"] > 0 else "기움"


# ───────── 계산 ─────────
def h1_table(e, M, kU=1.0, kT=1.0, **kw):
    D = daily(excess(e, M, H5, up, **kw)); T = daily(excess(e, M, H40, **kw)); m, t = D.x.mean(), T.x.mean()
    lo, hi, lo98, hi98 = block4(m, block_dist(D.x, D.month), kU); tl, th, *_ = block4(t, block_dist(T.x, T.month), kT); yl, yh = cluster_t(D.x, D.year)
    r = dict(events=int(D.n.sum()), days=len(D), months=int(D.month.nunique()), up5=D.v.mean(), base=D.b.mean(), d=m, lo=lo, hi=hi, lo98=lo98, hi98=hi98, ylo=yl, yhi=yh, front=D.x[D.date < SPLIT].mean(), back=D.x[D.date >= SPLIT].mean(),
             t4=t, t4_lo=tl, t4_hi=th, t4_days=len(T), t4_events=int(T.n.sum())); r["label"] = label_h1(r); return r, D, T


def updown(X, a, b, k=1.0):
    """x40 의 a − b(사건 단위 평균의 차)."""
    A, B = X[a], X[b]
    if len(A) < 2 or len(B) < 2: return dict(n_hi=len(A), n_lo=len(B), d=np.nan, lo=np.nan, hi=np.nan, lo98=np.nan, hi98=np.nan, ylo=np.nan, yhi=np.nan, front=np.nan, back=np.nan)
    m = A.x.mean() - B.x.mean(); lo, hi, lo98, hi98 = block4(m, diff_dist(A.x, A.month, B.x, B.month), k); yl, yh = cluster_t_diff(A.x, A.year, B.x, B.year)
    s = lambda q: A.x[q(A.date)].mean() - B.x[q(B.date)].mean()
    return dict(n_hi=len(A), n_lo=len(B), hi_mean=A.x.mean(), lo_mean=B.x.mean(), d=m, lo=lo, hi=hi, lo98=lo98, hi98=hi98, ylo=yl, yhi=yh, front=s(lambda z: z < SPLIT), back=s(lambda z: z >= SPLIT))


def amount_layer(M, i, k):
    """그날 유니버스(종목·날 조건 + 거래 없는 날 기준 + 20일 평균 있음)의 거래대금 3분위 가운데 이 종목이 든 층."""
    z = M.base(int(i)) & M.liquid[i] & ~np.isnan(M.amt[i]); return third(M.amt[i, k], *thirds(M.amt[i][z])) if z.any() else None


def layers(X, M):
    L = pd.Series([amount_layer(M, i, k) for i, k in zip(X.i, X.k)], index=X.index); d = {}
    for l in "하중상":
        a, b = X.x[(L == l) & (X.cell == "상")], X.x[(L == l) & (X.cell == "하")]
        d[l] = dict(n_hi=len(a), n_lo=len(b), d=a.mean() - b.mean() if len(a) >= MIN_LAYER and len(b) >= MIN_LAYER else np.nan)
    z = [v["d"] for v in d.values() if v["d"] == v["d"]]; m = float(np.mean(z)) if len(z) >= 2 else np.nan; return d, m, bool(m > 0)


# ───────── 단계 ─────────
def calibrate(M, e, reps=N_FAKE):
    """§5 눈금 — 회사의 사건 날짜를 통째로 다른 종목 하나에 옮긴다. 옮겨 받는 종목 = 첫 사건일 ~ 마지막 사건일+41거래일 내내 시세가 있는 종목. H2 는 (날짜, 칸)을 함께."""
    rng = np.random.default_rng(SEED_FAKE); tenyr.reset_rng(); has = np.vstack([np.zeros((1, M.m), int), np.cumsum(~np.isnan(M.C), 0)]); G = []
    e = e.reset_index(drop=True); no = 0; day_ix = np.sort(e.i.unique()); row = {i: j for j, i in enumerate(day_ix)}; r = e.i.map(row).values
    for c, g in e.groupby("corp", sort=True):
        a, b = g.i.min(), min(g.i.max() + 41, M.n - 1); w = np.flatnonzero(has[b + 1] - has[a] == b - a + 1); no += len(w) == 0; G.append((g.index.values, w))
    def mat(h, f):
        O, X = np.zeros((len(day_ix), M.m), bool), np.zeros((len(day_ix), M.m))
        for j, i in enumerate(day_ix):
            d = M.day(int(i), h)
            if d is not None: O[j] = d[0]; X[j] = np.where(d[0], f(d[1]) - np.mean(f(d[1][d[0]])), 0)
        return O, X
    (O5, X5), (O40, X40) = mat(H5, up), mat(H40, lambda z: z); mon = np.array([M.dates[i][:6] for i in day_ix]); yr = np.array([M.dates[i][:4] for i in day_ix]); cell = e.cell.values
    Z = {q: dict(need=[], m=0, y=0) for q in ("up5", "T4", "x40")}
    def add(q, m, l, y):
        Z[q]["need"].append(need_k(m, *l)); Z[q]["m"] += miss(*l); Z[q]["y"] += miss(*y)
    for _ in range(reps):
        k = np.full(len(e), -1)
        for ix, w in G:
            if len(w): k[ix] = w[rng.integers(len(w))]
        for q, O, X in (("up5", O5, X5), ("T4", O40, X40)):
            z = k >= 0; z[z] = O[r[z], k[z]]; s = np.bincount(r[z], X[r[z], k[z]], len(day_ix)); n = np.bincount(r[z], minlength=len(day_ix)); g = n > 0; v = s[g] / n[g]
            add(q, v.mean(), np.percentile(block_dist(v, mon[g]), QS[:2]), cluster_t(v, yr[g]))
        a, b = (z & (cell == c) for c in ("상", "하")); x = np.where(z, X40[r, np.maximum(k, 0)], 0)
        if a.sum() > 1 and b.sum() > 1:
            add("x40", x[a].mean() - x[b].mean(), np.percentile(diff_dist(x[a], mon[r[a]], x[b], mon[r[b]]), QS[:2]), cluster_t_diff(x[a], yr[r[a]], x[b], yr[r[b]]))
    out = dict(reps=reps, seed=SEED_FAKE, companies=len(G), no_target=no, metric={})
    for q, z in Z.items():
        n = len(z["need"]); a, b = z["m"] / max(n, 1), z["y"] / max(n, 1); k = pick_k(z["need"]) if a > LIMIT else 1.0; out["metric"][q] = dict(n=n, month=a, year=b, k=k, stop=bool(a > LIMIT and b > LIMIT), broken=bool(n == 0 or k == math.inf))
    m = out["metric"]; out["why"] = [f"{q}: 두 구간 방법 모두 6% 초과" for q in ("up5", "T4") if m[q]["stop"]] + [f"{q}: 눈금을 못 잼(벌 0개나 폭 0 구간)" for q in m if m[q]["broken"]]
    out["stop"] = bool(out["why"]); out["h2_hold"] = m["x40"]["stop"]; return out      # 사용자 확정 12/30: H1 지표면 전체 멈춤 · H2(x40 차)만이면 H2 만 보류


def held(cal):
    """H2 를 보류하나 — 눈금에서 x40 차만 두 구간 방법 모두 6% 를 넘은 때. 분모 3(98.33%)은 그대로다."""
    return bool(cal.get("metric", {}).get("x40", {}).get("stop"))


def count(M, E, e, n, lost):
    """결합 전에 적을 것(§11) — 수익을 만들지 않는다."""
    f5, f40 = funnel(e, M, H5), funnel(e, M, H40); keep = {h: {a for a, i, k in zip(e.index, e.i, e.k) if (d := M.day(int(i), h)) is not None and d[0][k]} for h in (H5, H40)}; P5, P40 = e.loc[sorted(keep[H5])], e.loc[sorted(keep[H40])]
    g = e[e.cell.notna()]
    p5 = dict(events=len(P5), days=int(P5.i.nunique()), months=int(P5.month.nunique())); h2 = dict(short=int((e.pool & (e.n_prior < MIN_PRIOR)).sum()), idle=int((e.base & ~e.liquid).sum()), no_R=int((e.base & e.liquid & e.R.isna()).sum()), not_base=int((~e.base).sum()), tagged=len(g))
    assert sum(h2.values()) == len(e), h2
    thin = thin_days(M, e, *WINDOW, (H5, H40)); return dict(thin300=thin, thin_note=thin_note(thin), stop=p5["days"] < 200 or p5["months"] < 40, place=n, lost=lost, funnel5=f5, funnel40=f40, pass5=p5, frozen_end=dict(h5=frozen_end(e, M, H5, keep[H5]), h40=frozen_end(e, M, H40, keep[H40])), t4_days=P40.i.nunique(), delist5=gone_counts(e, M, H5, keep[H5]), delist40=gone_counts(e, M, H40, keep[H40]),
                h2=dict(**h2, measurable=int(g.index.isin(P40.index).sum()), cells=g.cell.value_counts().to_dict(), edges={y: [float(z.lo.min()), float(z.lo.max()), float(z.hi.min()), float(z.hi.max())] for y, z in g.groupby(g.dt.str[:4])}),
                events=[dict(rcept_no=a, cell=b, R=None if c != c else float(c)) for a, b, c in zip(e.rcept_no, e.cell, e.R)], foot=FOOT)


def join(M, e, cal):
    lock.allow(M, "trust", "join"); d0 = daily(excess(e, M, H5, up)); thin = thin_days(M, e, *WINDOW, (H5, H40)); foot = list(FOOT.values()) + [thin_note(thin)]
    if held(cal): foot.remove(FOOT["20200110000246"])                             # 병기 24 를 내지 않으니 그 각주도 뺀다
    if len(d0) < 200 or d0.month.nunique() < 40: return dict(h1=dict(label="표본 부족", days=len(d0), events=int(d0.n.sum())), h2=None, thin300=thin, foot=foot)      # 판정하지 않고 멈춘다(§6)
    k = {q: v["k"] for q, v in cal["metric"].items()}; tenyr.reset_rng(); r, D, T = h1_table(e, M, k["up5"], k["T4"]); X = excess(e, M, H40)
    hold = held(cal); g = X[X.cell.notna()]; h = dict(label=HOLD, held=True) if hold else updown(g, g.cell == "상", g.cell == "하", k["x40"]); ab = None; tags = []
    if not hold: h["layers"], h["layer_mean"], h["layer"] = layers(g, M)
    tenyr.reset_rng(); liq = e[e.liquid & (e.amt20 >= AMT)]; d5 = daily(excess(liq, M, H5, up)); q5 = block4(d5.x.mean(), block_dist(d5.x, d5.month), k["up5"]) if len(d5) else (np.nan,) * 4; med = X.x[X.index.isin(liq.index)].median()
    if not hold: hi_, lo_ = X.x[X.amt >= AMT_HI], X.x[X.amt <= AMT_LO]; ab = dict(n_hi=len(hi_), n_lo=len(lo_), d=hi_.mean() - lo_.mean(), note="구간은 병기 21"); h["abs"] = ab["d"]; h["label"] = label_h2(h, r["label"])
    no3 = D.x[~D.date.str.startswith("202003")].mean(); alt = {}
    if not hold: g3 = g[~g.date.str.startswith("202003")]; h["no_202003"] = g3.x[g3.cell == "상"].mean() - g3.x[g3.cell == "하"].mean()
    for nm, kw in (("±35% 안 뺌", dict(jump="none")), ("상폐 양쪽에서 뺌", dict(dead="drop"))):
        tenyr.reset_rng(); alt[nm] = h1_table(e, M, k["up5"], k["T4"], **kw)[0]
    if not (q5[0] > 0 and med > 0): tags.append("살 수 있는 종목만 보면 서지 않는다(거래대금은 사건 뒤 분할·무상증자에 흔들린다 — §4)")
    if no3 * r["d"] < 0: tags.append("한 달 의존(2020-03)")
    if not hold and h["no_202003"] * h["d"] < 0: tags.append("H2 한 달 의존(2020-03)")
    if any(v["label"] != r["label"] for v in alt.values()): tags.append("자료 처리에 따라 갈린다")
    if r["lo"] > 0 and not r["ylo"] > 0: tags.append("해 묶음으로는 0 을 걸친다")
    for nm, z in (("H1", r),) if hold else (("H1", r), ("H2", h)):
        a, b = miss(z["lo"], z["hi"]), miss(z["ylo"], z["yhi"])
        if a != b: tags.append(f"{nm} 구간 방법이 갈린다 — {'월 블록' if a else '해 묶음'}만 0 을 벗어난다")
    if hold: foot.append(f"H2 는 {HOLD} — 눈금 시험에서 x40 차의 두 구간 방법이 모두 6% 를 넘었다. H2 의 값과 병기 21~24 는 계산하지 않았다. 보정 분모 3(98.33%)은 그대로다.")
    return dict(k=k, h1=r, h2=h, thin300=thin, abs21=ab, liquid=dict(days=len(d5), d=d5.x.mean() if len(d5) else np.nan, lo=q5[0], hi=q5[1], median_x40=med), no_202003=no3, alt=alt, tags=tags, foot=foot + ["보유 중 상장폐지된 종목은 마지막 가격을 유지한 값이다(건수는 trust_count.json)."])


def aux(M, E, e, cal):
    """병기 24 — 라벨에 영향 없음. 줄마다 난수를 처음으로 되돌린다. 구간에는 본 계산과 같은 눈금 배수를 곱한다(up5 = up5 배수 · 수익 = T4 배수 · 상−하 = x40 배수). 난수 자리가 달라 본 계산과 끝자리는 다를 수 있다."""
    lock.allow(M, "trust", "aux"); k = {q: v["k"] for q, v in cal["metric"].items()}; O = {"구간": f"눈금 배수 {k} 를 곱한 95% 구간"}; X5, X40 = excess(e, M, H5, up), excess(e, M, H40)
    def ci(v, b, q="T4"): tenyr.reset_rng(); return [float(x) for x in widen(np.mean(v), np.percentile(block_dist(v, b), QS[:2]), k[q])] if len(v) else [np.nan] * 2
    def one(D, q="T4"): return dict(days=len(D), events=int(D.n.sum()), d=D.x.mean(), ci=ci(D.x, D.month, q)) if len(D) else dict(days=0)
    def pair(s, **kw): return dict(n=len(s), up5=one(daily(excess(s, M, H5, up, **kw)), "up5"), T4=one(daily(excess(s, M, H40, **kw))))
    main = E[E.main]; pl = lambda s: place(s, M)[0]
    O["1 지금 제목이 [ 로 시작하면 뺌"] = pair(e[e.prefix != "첨부추가"]); O["2 정정·연장 줄까지"] = pair(pl(with_corrections(E))); O["3 엄격판"] = pair(e[e.strict]); O["4 연장 22건 넣음"] = pair(pl(E[E.main | E.renewal]))
    O["5 연도별"] = {y: pair(g) for y, g in e.groupby("year")}
    for nm, z in (("≥5억", e.amt20 >= AMT), ("≥20억", e.amt20 >= 2e9), ("<5억", e.amt20 < AMT)):
        s = e[e.liquid & z]; O["6 거래대금 " + nm] = {**pair(s), "x40 평균": X40.x[X40.index.isin(s.index)].mean(), "x40 중앙": X40.x[X40.index.isin(s.index)].median()}
    O["7 사건 단위"] = dict(up5=X5.v.mean(), base=X5.b.mean(), beat40=(X40.x > 0).mean() * 100, x40=X40.x.mean(), x40_med=X40.x.median())
    keep = np.zeros(len(e), bool)
    for _, ix in e.reset_index(drop=True).groupby("corp").groups.items(): keep[ix] = ed.spaced(e.i.values[ix], 60)
    O["8 60거래일 안 뒤 사건 뺌"] = pair(e[keep]); O["9 2020-03 뺌"] = pair(e[~e.date.str.startswith("202003")])
    O["10 그때 시장별"] = {q: pair(e[e.mkt == q]) for q in ("Y", "K")}; O["10 그때 시장별"]["뒤 공시에서 빌림"] = sorted(e.rcept_no[e.mkt_later])
    ks = pd.Series(M.ks[e.i.values], index=e.index); O["11 칸별"] = {"A(≤−5)": pair(e[ks <= -5]), "B·C": pair(e[(ks > -5) & (ks <= 5)]), "D(>5)": pair(e[ks > 5])}
    def sold(i):
        r = M.C[i] / M.C[i - 20] - 1 if i >= 20 else np.full(M.m, np.nan); v = M.base(int(i)) & ~np.isnan(r)                # 경계는 진입 뒤를 안 보는 종목으로
        return v & (r <= np.quantile(r[v], .2)) if v.sum() >= M.min_ok else np.zeros(M.m, bool)
    O["11 과매도 안"] = one(daily(excess(e, M, H40, cond=sold))); O["11 과매도 밖"] = one(daily(excess(e, M, H40, cond=lambda i: ~sold(i))))
    O["12 경로"] = {h: one(daily(excess(e, M, h))) for h in (1, 3, 5, 10, 20, 40)}
    for q in (60, 120):
        s = e.copy(); s["i"] = s.i - q; s = s[s.i >= 0]; s["date"] = [M.dates[i] for i in s.i]; s["month"] = s.date.str[:6]; s["year"] = s.date.str[:4]; O[f"13 가짜 날짜 {q}일 전"] = pair(s)
    def missed(s):
        R = []
        for a, i, k in zip(s.index, s.i, s.k):
            d = M.day(int(i), H5)
            if d is not None and i >= 1 and d[0][k]:
                x = (M.C[i + 1] / M.C[i - 1] - 1) * 100; ok = d[0] & ~np.isnan(x)
                if ok[k]: R.append((a, x[k], x[ok].mean()))
        T = pd.DataFrame(R, columns=["ix", "v", "b"]).set_index("ix"); T["x"] = T.v - T.b; return daily(s.join(T, how="inner"))
    O["14 못 먹는 몫(t−1→t+1)"] = one(missed(e)); O["15 t+2 진입"] = pair(e, delay=2); t4 = O["12 경로"][40]
    O["16 비용 뺀 T4"] = {c: dict(d=t4["d"] - c, ci=[x - c for x in t4["ci"]]) for c in (0.35, 0.5)}
    O["17 ±35% 안 뺌"] = pair(e, jump="none"); O["17 상폐 양쪽에서 뺌"] = pair(e, dead="drop")
    def tri(i, k):
        z = M.base(int(i)) & ~np.isnan(M.amt[i]); a = M.amt[i]
        if np.isnan(a[k]) or not z.any(): return np.zeros(M.m, bool)
        lo, hi = thirds(a[z]); return z & ({"하": a <= lo, "중": (a > lo) & (a <= hi), "상": a > hi}[third(a[k], lo, hi)])
    O["18 같은 거래대금 3분위 대조"] = pair(e, ctrl=tri)
    def quiet(i, k):
        if i < 20 or i + 1 >= M.n: return False
        with np.errstate(all="ignore"): v = M.V[i + 1] / M.V[i - 20:i].mean(0)
        z = M.base(int(i)) & np.isfinite(v); return bool(np.isfinite(v[k]) and z.sum() >= M.min_ok and (v[z] < v[k]).mean() < 1 / 3)
    O["19 다음 날 거래량이 안 붙은 사건 뺌"] = pair(e[[not quiet(i, k) for i, k in zip(e.i, e.k)]])
    d5, d40 = daily(X5), daily(X40); O["20 구간 방법"] = dict(분기블록_up5=ci(d5.x, d5.q, "up5"), 분기블록_T4=ci(d40.x, d40.q), 사건단위_up5=[X5.x.mean(), *ci(X5.x, X5.month, "up5")], 사건단위_T4=[X40.x.mean(), *ci(X40.x, X40.month)])
    if held(cal): return {**O, **{f"{j} {HOLD}": None for j in range(21, 25)}}      # H2 를 보류하면 H2 쪽 병기도 내지 않는다
    def ud(c): tenyr.reset_rng(); z = X40.join(c.rename("c")); return updown(z, z.c == "상", z.c == "하", k["x40"])
    tenyr.reset_rng(); O["21 절대 금액 50억 이상 − 20억 이하"] = updown(X40, X40.amt >= AMT_HI, X40.amt <= AMT_LO, k["x40"])
    O["22 하<중<상"] = {c: dict(n=int((X40.cell == c).sum()), x40=X40.x[X40.cell == c].mean()) for c in "하중상"}; tenyr.reset_rng(); O["22 첫 주 상−하"] = updown(X5, X5.cell == "상", X5.cell == "하")
    b = e.copy(); b["amt"] = b.amt1; b = amount_ratio(b.drop(columns=["cell", "lo", "hi", "n_prior"]), M); O["23 남긴 1건 금액"] = ud(cells(b).cell)
    def whole(g): lo, hi = thirds(g.R[g.pool]) if g.pool.any() else (np.nan, np.nan); return pd.Series([third(x, lo, hi) if p else None for x, p in zip(g.R, g.pool)], index=g.index, dtype=object)
    O["23 그 해 3분위(뒤 사건이 경계에 듦)"] = ud(pd.concat([whole(g) for _, g in e.groupby(e.dt.str[:4])])); O["23 창 전체 3분위(뒤 사건이 경계에 듦)"] = ud(whole(e))
    c = e[(e.own > 0) & (e.own_rt > 0)].copy(); c["CAPR"] = c.amt / (c.own / (c.own_rt / 100) * np.array([M.C[i, k] for i, k in zip(c.i, c.k)])); c["pool"] = c.base & c.CAPR.notna(); O["24 금액 ÷ 거꾸로 낸 시총"] = ud(cells(c.drop(columns=["cell", "lo", "hi", "n_prior"]), "CAPR").cell); return O


def main():
    a = argparse.ArgumentParser(allow_abbrev=False); a.add_argument("stage", choices=("selfcheck",) + lock.STAGES); a.add_argument("--price-join", action="store_true"); a.add_argument("--resume"); a = a.parse_args(); safe_out()
    if a.stage == "selfcheck":
        return 0 if selfcheck() else 1
    tok = lock.require("trust", a.stage, a.price_join, a.resume); M = load_real(tok); E, e, n, lost = prepare(M); cal = None if a.stage in ("calibrate", "count") else json.loads((lock.OUT / "trust_calibrate.json").read_text(encoding="utf-8"))
    if a.stage == "join": d = daily(excess(e, M, H5, up)); same_n("trust", len(d), int(d.n.sum()))
    r = {"calibrate": lambda: calibrate(M, e), "count": lambda: count(M, E, e, n, lost), "join": lambda: join(M, e, cal), "aux": lambda: aux(M, E, e, cal)}[a.stage](); save("trust", a.stage, r); lock.finish(tok); report(r); return 0


if __name__ == "__main__":
    sys.exit(main())
