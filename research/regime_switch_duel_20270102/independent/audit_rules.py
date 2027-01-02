# -*- coding: utf-8 -*-
"""설계 글 대조(반박 역할) — 읽기만. out/states.csv·summary.json 을 다시 세고, 지표 정의를 바꿔 결론이 바뀌는지 본다.
DB 는 mode=ro · 모든 쿼리에 date <= '20261103'. 아무 파일도 쓰지 않는다(표준 출력만)."""
import json, sqlite3, sys
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent.parent
OUT = HERE / "out"
DATA = HERE.parent.parent.parent / "dh-q7m3k-data"
CUT = "20261103"; SPLIT = "20210101"

S = pd.read_csv(OUT / "states.csv", dtype={"date": str}).set_index("date")
J = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
assert S.index.max() <= CUT

# ── 0. 지수·상태 독립 재계산(기준선·A·B) ────────────────────────────────
def ro(p): return sqlite3.connect(f"file:{Path(p).as_posix()}?mode=ro", uri=True)
con = ro(DATA / "ohlcv_10y.db")
h = pd.read_sql("SELECT date, close FROM index_daily WHERE series='KOSPI' AND date <= '20261103' ORDER BY date", con); con.close()
con = ro(DATA / "ohlcv.db")
c = pd.read_sql("SELECT date, close FROM market_daily WHERE series='KOSPI' AND date <= '20261103' ORDER BY date", con); con.close()
h["date"] = h["date"].astype(str); c["date"] = c["date"].astype(str)
ov = h.merge(c, on="date", suffixes=("_10y", "_ops"))
print("== 0. 두 DB 겹치는 날", len(ov), "· 종가 차이 최대(%)",
      round(float(((ov.close_ops / ov.close_10y - 1).abs()).max() * 100), 4) if len(ov) else None,
      "· 10y 끝", h.date.max(), "· ops 범위", c.date.min(), "~", c.date.max())
last10 = h.date.max()
ks = pd.concat([h, c[c.date > last10]]).set_index("date")["close"].astype(float).sort_index()
r20 = ks / ks.shift(20) - 1
base = (r20 <= -0.05).astype(int)
cur = 0; a = []
for v in r20.values:
    if not np.isnan(v):
        if cur == 0 and v <= -0.05: cur = 1
        elif cur == 1 and v >= 0.0: cur = 0
    a.append(cur)
A = pd.Series(a, index=ks.index)
ma = ks.rolling(200).mean()
lr = np.log(ks).diff()
rv = lr.rolling(20).std()
thr = pd.Series([np.nan if i < 252 or rv.iloc[i - 252:i].isna().any() else np.quantile(rv.iloc[i - 252:i].values, 0.8)
                 for i in range(len(rv))], index=rv.index)
B = ((ks < ma) & (rv >= thr)).astype(int)
for nm, mine in (("base", base), ("A", A), ("B", B)):
    d = (mine.reindex(S.index) != S[nm]).sum()
    print(f"   {nm}: states.csv 와 다른 날 {int(d)} / {len(S)}")
print("   종가 다른 날", int((ks.reindex(S.index).round(2) != S["close"].round(2)).sum()))
print("   C 재계산(폭 열에서): 다른 날", int((((S["breadth"] <= 0.30).astype(int)) != S["C"]).sum()),
      "· 폭 NaN 날", int(S["breadth"].isna().sum()), "· 폭 마지막 날", S["breadth"].dropna().index.max())

# ── 지그재그 독립 구현 ────────────────────────────────────────────────
def zz(px, th=0.15):
    piv = []; mode = None; hi = lo = 0
    for i in range(1, len(px)):
        if mode is None:
            if px[i] > px[hi]: hi = i
            if px[i] < px[lo]: lo = i
            if px[i] <= px[hi] * (1 - th): piv.append((hi, "H")); mode = "d"; lo = i
            elif px[i] >= px[lo] * (1 + th): piv.append((lo, "L")); mode = "u"; hi = i
        elif mode == "d":
            if px[i] < px[lo]: lo = i
            elif px[i] >= px[lo] * (1 + th): piv.append((lo, "L")); mode = "u"; hi = i
        else:
            if px[i] > px[hi]: hi = i
            elif px[i] <= px[hi] * (1 - th): piv.append((hi, "H")); mode = "d"; lo = i
    piv.append((lo, "L") if mode == "d" else (hi, "H"))
    return piv

def legs(px):
    p = zz(px); L = []
    for k in range(len(p) - 1):
        (i0, k0), (i1, k1) = p[k], p[k + 1]
        L.append(dict(kind="down" if k0 == "H" else "up", s=i0 if k0 == "H" else i0 + 1, e=i1, tr=i0, last=(k == len(p) - 2)))
    return L

def metrics(df, m, split=SPLIT, F_mode="all", drop=(), D_mode="close", LATE=20, WH=10, already_on="zero"):
    """drop: 'short'(10일 미만 하락 구간) · 'open'(진행 중) 제외. D_mode: close | maxdd(경보일까지 최저 종가 기준).
    already_on: zero(글 그대로: 고점일에 이미 켜져 있으면 0%) | skip(그 구간 제외)"""
    dates = list(df.index); px = df["close"].values; n = len(df); s = df[m].values
    half = np.array(["front" if d < split else "back" for d in dates])
    L = legs(px)
    up = np.zeros(n, bool); late = np.zeros(n, bool); dn = np.zeros(n, bool)
    for l in L:
        if l["kind"] == "up":
            up[l["s"]:l["e"] + 1] = True; late[l["s"]:min(l["e"], l["tr"] + LATE) + 1] = True
        else:
            dn[l["s"]:l["e"] + 1] = True
    sw = [i for i in range(1, n) if s[i] != s[i - 1]]
    wh = [(k + 1 < len(sw)) and (sw[k + 1] - sw[k] <= WH) for k in range(len(sw))]
    cross = sum(1 for k in range(len(sw)) if wh[k] and half[sw[k]] != half[sw[k + 1]])
    eps = []
    for l in L:
        if l["kind"] != "down": continue
        p, q = l["s"], l["e"]
        if "short" in drop and q - p + 1 < 10: continue
        if "open" in drop and l["last"]: continue
        on = np.flatnonzero(s[p:q + 1] == 1)
        if len(on):
            i = p + on[0]
            if on[0] == 0 and already_on == "skip": continue
            dd = (px[p:i + 1].min() if D_mode == "maxdd" else px[i]) / px[p] - 1
        else:
            dd = px[q] / px[p] - 1
        eps.append((half[p], abs(dd) * 100, dates[p], None if not len(on) else int(on[0])))
    r = {}
    for hh in ("all", "front", "back"):
        msk = np.ones(n, bool) if hh == "all" else half == hh
        k_ = [k for k, i in enumerate(sw) if msk[i]]
        nd = msk.sum(); u = up & msk
        if F_mode == "pure": u = u & ~late
        e = [x[1] for x in eps if hh == "all" or x[0] == hh]
        r[hh] = dict(days=int(nd), sw=len(k_), wh=int(sum(wh[k] for k in k_)),
                     W=sum(wh[k] for k in k_) / nd * 252, ratio=(sum(wh[k] for k in k_) / len(k_)) if k_ else None,
                     D=float(np.mean(e)) if e else None, nE=len(e),
                     F=float((s[u] == 1).mean()) if u.sum() else None, Fon=int((s[u] == 1).sum()), Fden=int(u.sum()),
                     on_dn=int((s[dn & msk] == 1).sum()), on_up=int((s[up & msk] == 1).sum()), on_all=int((s[msk] == 1).sum()),
                     dn_days=int((dn & msk).sum()), up_days=int((up & msk).sum()))
    r["cross_whip"] = cross; r["eps"] = eps
    return r

def verdict(df, cands, **kw):
    b = metrics(df, "base", **kw); out = {}
    for m in cands:
        c = metrics(df, m, **kw); per = {}; ok = True
        for hh in ("front", "back"):
            cmp_ = {}
            for ax in "WDF":
                x, y = c[hh][ax], b[hh][ax]
                cmp_[ax] = "?" if x is None or y is None else ("+" if x < y - 1e-12 else "=" if abs(x - y) <= 1e-12 else "-")
            per[hh] = cmp_
            v = list(cmp_.values())
            if "?" in v or "-" in v or "+" not in v: ok = False
        out[m] = ("교체 후보" if ok else "기각") + "  앞 " + "".join(f"{a}{per['front'][a]}" for a in "WDF") + " · 뒤 " + "".join(f"{a}{per['back'][a]}" for a in "WDF")
    return out, b

main = S[S.index <= J["main"]["end"]]; aux = S

# ── 1. 다시 세기 vs summary.json ───────────────────────────────────────
print("\n== 1. states.csv 에서 다시 센 값 vs summary.json (주 창 · 보조 창)")
bad = 0
for lab, df, names in (("main", main, ["base", "A", "B", "C"]), ("aux", aux, ["base", "A", "B"])):
    my_legs = [(l["kind"], df.index[l["s"]], df.index[l["e"]]) for l in legs(df["close"].values)]
    js_legs = [(l["kind"], l["start"], l["end"]) for l in J[lab]["legs"]]
    print(f" [{lab}] 지그재그 구간 일치:", my_legs == js_legs, "· 구간 수", len(my_legs))
    for m in names:
        r = metrics(df, m)
        for hh in ("all", "front", "back"):
            j = J[lab]["models"][m][hh]
            pairs = [("switches", r[hh]["sw"], j["switches"]), ("whipsaw_n", r[hh]["wh"], j["whipsaw_n"]),
                     ("W", round(r[hh]["W"], 2), j["W_whipsaw_per_year"]), ("D", round(r[hh]["D"], 2), j["D_dd_at_alarm_mean_abs_pct"]),
                     ("F", round(r[hh]["F"], 4), j["F_up_on_share"]), ("up_on", r[hh]["Fon"], j["up_on_days"]), ("days", r[hh]["days"], j["days"])]
            diff = [p for p in pairs if p[1] != p[2]]
            bad += len(diff)
            print(f"   {m:5s}{hh:6s} 전환 {r[hh]['sw']:3d} · 10일내 {r[hh]['wh']:3d} · W {r[hh]['W']:.2f} · D {r[hh]['D']:.2f}(n{r[hh]['nE']}) · F {r[hh]['F']:.4f} ({r[hh]['Fon']}/{r[hh]['Fden']})  {'OK' if not diff else '불일치 ' + str(diff)}")
        print(f"      절반 경계를 넘는 10일 내 재전환: {r['cross_whip']}")
print(" 불일치 합계:", bad)

# ── 2. 반론별 다시 판정 ───────────────────────────────────────────────
print("\n== 2. 지표 정의를 바꿨을 때 판정(주 창)  (+ 좋음 / = 같음 / - 나쁨)")
tests = [("글 그대로", {}),
         ("F = 순수 오경보만(저점 뒤 20일 제외)", dict(F_mode="pure")),
         ("4일짜리 하락 구간 제외", dict(drop=("short",))),
         ("진행 중 구간 제외", dict(drop=("open",))),
         ("4일짜리+진행 중 제외", dict(drop=("short", "open"))),
         ("D = 경보일까지 최대 낙폭", dict(D_mode="maxdd")),
         ("고점일에 이미 켜져 있던 구간은 D 에서 제외", dict(already_on="skip")),
         ("순수 F + 짧은·진행 중 제외 + 최대 낙폭", dict(F_mode="pure", drop=("short", "open"), D_mode="maxdd")),
         ("늦게 풀림 창 10일", dict(F_mode="pure", LATE=10)),
         ("늦게 풀림 창 40일", dict(F_mode="pure", LATE=40)),
         ("재전환 창 5일", dict(WH=5)), ("재전환 창 20일", dict(WH=20)),
         ("절반 = 날짜 수 한가운데", dict(split=main.index[len(main) // 2])),
         ("절반 = 20200101", dict(split="20200101")), ("절반 = 20220101", dict(split="20220101"))]
for nm, kw in tests:
    v, b = verdict(main, ["A", "B", "C"], **kw)
    print(f" · {nm}")
    for m in "ABC":
        print(f"      {m}: {v[m]}")

# W 를 비율로
print(" · W = 10일 내 재전환 '비율'로 바꾸면")
for m in ["base", "A", "B", "C"]:
    r = metrics(main, m); print(f"      {m}: 앞 {r['front']['ratio']:.3f} · 뒤 {r['back']['ratio']:.3f}")

# ── 3. A 의 구조: 켜짐 날이 기준선의 포함 집합인가 · 늘어난 날이 어디에 있나 ──
print("\n== 3. A 의 구조(주 창)")
print("   기준선 켜짐 ⊆ A 켜짐:", bool(((main["base"] == 1) & (main["A"] == 0)).sum() == 0))
px = main["close"].values; L = legs(px); n = len(main)
tag = np.array(["none"] * n, dtype=object)
for l in L:
    if l["kind"] == "down": tag[l["s"]:l["e"] + 1] = "down"
for l in L:
    if l["kind"] == "up": tag[l["s"]:l["e"] + 1] = np.where(tag[l["s"]:l["e"] + 1] == "down", "down", "up")  # 고점일은 하락 쪽으로(겹침 1일)
for m in ["base", "A", "B", "C"]:
    s = main[m].values
    tot = int(s.sum())
    print(f"   {m:5s} 켜짐 {tot:4d}일 = 하락 구간 {int(((tag == 'down') & (s == 1)).sum()):4d} · 상승 구간 {int(((tag == 'up') & (s == 1)).sum()):4d} · 구간 밖 {int(((tag == 'none') & (s == 1)).sum()):3d}"
          f"  | 켜짐 중 하락 구간 비율 {((tag == 'down') & (s == 1)).sum() / tot:.3f} · 하락 구간 날 중 켜짐 {((tag == 'down') & (s == 1)).sum() / (tag == 'down').sum():.3f} · 상승 구간 날 중 켜짐 {((tag == 'up') & (s == 1)).sum() / (tag == 'up').sum():.3f}")
print("   (하락 구간 날", int((tag == "down").sum()), "· 상승 구간 날", int((tag == "up").sum()), "· 밖", int((tag == "none").sum()), ")")
print("   절반별 같은 표:")
halfv = np.array(["front" if d < SPLIT else "back" for d in main.index])
for hh in ("front", "back"):
    for m in ["base", "A"]:
        s = main[m].values; k = halfv == hh
        on = (s == 1) & k
        print(f"     {hh:5s} {m:5s} 켜짐 {int(on.sum()):4d} = 하락 {int((on & (tag == 'down')).sum()):4d} · 상승 {int((on & (tag == 'up')).sum()):4d} · 밖 {int((on & (tag == 'none')).sum()):3d} | 켜짐 중 하락 비율 {(on & (tag == 'down')).sum() / on.sum():.3f}")
print("   상승 구간별 켜짐 일수(기준선 / A / B / C) — 늦게 풀림(저점 뒤 20일) + 그 뒤:")
for l in L:
    if l["kind"] != "up": continue
    sl = slice(l["s"], l["e"] + 1); cutp = min(l["e"], l["tr"] + 20) + 1
    row = []
    for m in ["base", "A", "B", "C"]:
        s = main[m].values
        row.append(f"{int(s[l['s']:cutp].sum())}+{int(s[cutp:l['e'] + 1].sum())}")
    print(f"     {main.index[l['s']]}~{main.index[l['e']]} ({l['e'] - l['s'] + 1}일): " + " / ".join(row))
# 상승 구간 안 A 의 '그 뒤' 켜짐 날: 그날 코스피가 구간 안 직전 고점에서 얼마나 빠져 있었나
print("   상승 구간 '그 뒤' 켜짐 날의 직전 고점 대비 낙폭(그날 종가) — 기준선 / A:")
for m in ["base", "A"]:
    s = main[m].values; dd = []
    for l in L:
        if l["kind"] != "up": continue
        cutp = min(l["e"], l["tr"] + 20) + 1
        for i in range(cutp, l["e"] + 1):
            if s[i] == 1: dd.append(px[i] / px[l["s"] - 1:i + 1].max() - 1)
    dd = np.array(dd) * 100
    print(f"     {m}: n {len(dd)} · 중앙 {np.median(dd):.1f}% · 최소 {dd.min():.1f}% · 최대 {dd.max():.1f}% · −10% 보다 깊은 날 {int((dd <= -10).sum())}")

# ── 4. 하락 구간별 D 두 가지 정의 ─────────────────────────────────────
print("\n== 4. 하락 구간별: 첫 경보 지연 · 그날 종가 낙폭 · 그날까지 최대 낙폭 (주 창)")
for m in ["base", "A", "B", "C"]:
    r1 = metrics(main, m); r2 = metrics(main, m, D_mode="maxdd")
    print("   " + m + ": " + " | ".join(f"{e1[2]} {e1[0][0]} 지연 {e1[3]} {e1[1]:.1f}/{e2[1]:.1f}" for e1, e2 in zip(r1["eps"], r2["eps"])))
    print(f"        D 앞 {r1['front']['D']:.2f}/{r2['front']['D']:.2f} · 뒤 {r1['back']['D']:.2f}/{r2['back']['D']:.2f}")

# ── 5. 사건 수 · 2026 쏠림 ────────────────────────────────────────────
print("\n== 5. 쏠림")
for m in ["base", "A", "B", "C"]:
    s = main[m].values; sw = [main.index[i] for i in range(1, n) if s[i] != s[i - 1]]
    by = pd.Series([d[:4] for d in sw]).value_counts().sort_index()
    print(f"   {m} 연도별 전환: " + " ".join(f"{y}:{k}" for y, k in by.items()))
print("   뒤 절반 하락 구간 5개 중 2026년 고점:", sum(1 for l in L if l["kind"] == "down" and main.index[l["s"]] >= "20260101"))
yr = pd.Series(main["close"].values, index=main.index)
lrm = np.log(yr).diff()
print("   연도별 코스피 일수익 표준편차(%):", " ".join(f"{y}:{lrm[[d[:4] == y for d in lrm.index]].std() * 100:.2f}" for y in sorted(set(d[:4] for d in main.index))))
