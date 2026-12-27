# -*- coding: utf-8 -*-
"""독립 재계산 — SPEC §3 (P55-나: 거래정지 재개 뒤 20거래일 안 과매도의 꼬리). 읽기 전용 · 탐색."""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from lib import tenyr

S = Path(sys.argv[1])
Z = np.load(S / "px10y.npz"); D = Z["D"].astype(str); T = Z["T"].astype(str)
meta = pd.read_pickle(S / "meta.pkl"); meta = meta.set_index("ticker") if "ticker" in meta.columns else meta
mk = meta.market.reindex(T); nm = meta.name.reindex(T).fillna("")
keep = np.array([tenyr._is_universe(t, m, n) and t not in ("052670", "084440") for t, m, n in zip(T, mk, nm)])
C = Z["close"][:, keep]; V = Z["volume"][:, keep]; T = T[keep]; mk = mk.values[keep]
assert D[-1] == "20260911"
ROW = ~np.isnan(C) | ~np.isnan(V)                       # 시세 행이 있는 칸
print("유니버스", len(T), "날", len(D), "| 행인데 거래량 NaN", int((ROW & np.isnan(V)).sum()), "| 종가<=0", int((C <= 0).sum()))
C = np.where(C > 0, C, np.nan); V0 = np.nan_to_num(V)
N, M = C.shape
FF = pd.DataFrame(C).ffill().values                     # 직전에 있던 종가
delist = meta.note.reindex(T).fillna("").str.contains("delisted").values
CF = np.where(delist, FF, C)
R20 = np.full_like(C, np.nan); R20[20:] = C[20:] / C[:-20] - 1
CHG = np.full_like(C, np.nan); CHG[1:] = C[1:] / FF[:-1] - 1
AMT = pd.DataFrame(C * V0).rolling(20, min_periods=15).mean().values / 1e8
cum = lambda B: np.vstack([np.zeros((1, M), int), np.cumsum(B, 0)])   # cum[b+1]-cum[a] = [a,b] 합
BIG = cum(np.abs(np.nan_to_num(CHG)) > .35); UP = cum(np.nan_to_num(CHG) > .35)
win = lambda c, a, b: c[b + 1] - c[a]
KS = Z["kospi"]; KS20 = np.full(N, np.nan); KS20[20:] = (KS[20:] / KS[:-20] - 1) * 100

# ---- 정지·재개
RES = np.zeros((N, M), bool); ev = []                   # (j, 재개일, 정지 길이, 사건 조건)
for j in range(M):
    d = np.flatnonzero(ROW[:, j]); z = V0[d, j] == 0
    if len(d) < 2: continue
    p = np.flatnonzero(~z[1:] & z[:-1]) + 1             # 행 번호: 재개
    st = np.flatnonzero(z & np.r_[True, ~z[:-1]])       # 정지 시작 행
    cz = np.r_[0, np.cumsum(z)]
    for q in p:
        s = st[np.searchsorted(st, q) - 1]; n = min(60, s)
        good = n >= 40 and cz[s] - cz[s - n] == 0
        RES[d[q], j] = True; ev.append((j, d[q], q - s, good))
E = pd.DataFrame(ev, columns=["j", "r", "len", "good"]); G = E[E.good].reset_index(drop=True)
CRES = cum(RES)
GMAP = np.full((N, M), -1)                              # 신호일 → 사건 번호(재개일 = 1일째, 20일 안)
for k, (j, r) in enumerate(zip(G.j, G.r)): GMAP[r:r + 20, j] = k
print("재개", len(E), "정지로 센", len(G), "| 길이별", [(int(((G.len >= a) & (G.len <= b)).sum())) for a, b in ((1, 1), (2, 9), (10, 9999))])

# 만기일 정지 병기 — 다시 거래된 첫날 종가 / 끝까지 정지 -90%
NXT = np.full((N + 1, M), np.nan)
for i in range(N - 1, -1, -1): NXT[i] = np.where((V0[i] > 0) & ~np.isnan(C[i]), C[i], NXT[i + 1])

# ---- 신호일
DAY = {}
for i in range(130, N - 41, 5):
    e = C[i + 1]; pH = CF[i + 41]
    ok = ~np.isnan(R20[i]) & (V0[i] > 0) & (V0[i + 1] > 0) & (np.nan_to_num(C[i]) >= 1000) & ~np.isnan(e) & ~np.isnan(pH)
    if ok.sum() < 300: continue
    os_ = ok & (R20[i] <= np.quantile(R20[i][ok], .2))
    clean = (win(BIG, i - 20, i + 1) == 0) & (win(UP, i + 2, i + 41) == 0)
    halt = ROW[i + 41] & (V0[i + 41] == 0)
    pA = np.where(halt, np.where(np.isnan(NXT[i + 41]), .1 * e, NXT[i + 41]), pH)
    with np.errstate(all="ignore"):
        w = CF[i + 2:i + 42] / e - 1
        hi = np.nanmax(np.where(np.isnan(w), -9, w), 0); lo = np.nanmin(np.where(np.isnan(w), 9, w), 0)
        c60 = np.full(M, np.nan)
        if i + 61 < N: c60 = np.where(win(UP, i + 42, i + 61) == 0, CF[i + 61], np.nan)
        g = {k: (p / e - 1 - tenyr.COST) * 100 for k, p in (("40", pH), ("alt", pA), ("20", CF[i + 21]), ("60", c60))}
    g["up"] = (hi >= .30) * 100.; g["dn"] = (lo <= -.15) * 100.
    DAY[i] = dict(ok=ok, os=os_, clean=clean, nores=win(CRES, i - 19, i) == 0, g=g, amt=np.nan_to_num(AMT[i]) >= 5)
n_os = sum(int(d["os"].sum()) for d in DAY.values()); n_app = sum(int((d["os"] & (GMAP[i] >= 0)).sum()) for i, d in DAY.items())
print("신호일", len(DAY), D[min(DAY)], D[max(DAY)], "| 과매도 행", n_os, "정지 뒤", n_app)


def events(base="os", dedup=True):
    seen = set(); last = {}; out = []
    for i, d in DAY.items():
        for j in np.flatnonzero(d[base] & (GMAP[i] >= 0)):
            k = GMAP[i, j]
            if dedup:
                if k in seen: continue
                seen.add(k)
                if j in last and i <= last[j] + 41: continue
                last[j] = i
            out.append((i, j, k))
    return out


def table(evs, base="os", key="40", filt=True, amt=False, mkt=None):
    rows = []; ctl = []; cache = {}
    for i, j, k in evs:
        d = DAY[i]; x = d["g"][key]
        if (filt and not d["clean"][j]) or (amt and not d["amt"][j]) or np.isnan(x[j]): continue
        if mkt is not None and not mkt[j]: continue
        if i not in cache:
            c = d[base] & d["nores"] & ~np.isnan(x)
            if filt: c = c & d["clean"]
            if amt: c = c & d["amt"]
            if mkt is not None: c = c & mkt
            cache[i] = x[c]
        c = cache[i]
        if len(c) < 20: continue
        rows.append((i, j, D[i], D[i + 1][:6], x[j], c.mean(), G.len[k])); ctl.append(c)
    t = pd.DataFrame(rows, columns=["i", "j", "d", "month", "x", "c", "len"]); t["diff"] = t.x - t.c
    return t, ctl


OUT = []
def add(name, v, lo=None, hi=None, n=None):
    OUT.append(dict(name=name, mean=float(v), lo=None if lo is None else float(lo), hi=None if hi is None else float(hi), n=None if n is None else int(n)))
    print(f"{name:26s} {v:9.4f}  " + ("" if lo is None else f"[{lo:.4f}, {hi:.4f}]") + ("" if n is None else f"  n={n}"))
def ad(name, t, col="diff"):
    tenyr.reset_rng(7); lo, hi = tenyr.block_ci(t[col], t.month); add(name, t[col].mean(), lo, hi, len(t)); return t[col].mean(), lo, hi
def wq(v, w):
    o = np.argsort(v, kind="stable"); cw = np.cumsum(w[o]); return v[o][np.searchsorted(cw, .1 * cw[-1] - 1e-9)]


EV = events(); t, ctl = table(EV)
print("첫 과매도·중복 제거 뒤(거르기 전)", len(EV))
add("재개 전체 수", len(E)); add("정지로 센 재개 수", len(G)); ratio = n_app / n_os * 100; add("적용 비율(%)", ratio, n=n_os); add("사건 수", len(t))
main = ad("차(전체)", t)
ad("앞반", t[t.d < "20210101"]); ad("뒷반", t[t.d >= "20210101"])
new = ad("새 구간(~2023-09)", t[t.d < "20231001"]); ad("이미 본 구간", t[t.d >= "20231001"])
def q10(t, ctl):
    a = wq(t.x.values, np.ones(len(t))); b = wq(np.concatenate(ctl), np.concatenate([np.full(len(c), 1 / len(c)) for c in ctl])); return a, b
qa, qb = q10(t, ctl); add("하위10% 분위 차", qa - qb, n=len(t)); print("   분위 사건/대조", qa, qb)
for key, nmk in (("up", "+30% 도달"), ("dn", "−15% 도달")):
    u, _ = table(EV, key=key); add(nmk + " 사건", u.x.mean(), n=len(u)); add(nmk + " 대조", u.c.mean(), n=len(u)); ad(nmk + " 차", u)
add("사건 평균", t.x.mean(), n=len(t)); add("대조 평균", t.c.mean(), n=len(t))
def crit(m, q): return bool(m[2] < 0), bool(q < 0), bool(ratio >= 1)
u, uc = table(EV, filt=False); m1 = ad("거르기 없음", u); a, b = q10(u, uc); c1 = crit(m1, a - b); print("   분위 차", a - b)
u, uc = table(EV, key="alt"); m2 = ad("만기일 정지 병기", u); a, b = q10(u, uc); c2 = crit(m2, a - b); print("   분위 차", a - b)
ad("정지 1일", t[t.len == 1]); ad("정지 2~9일", t[(t.len >= 2) & (t.len <= 9)]); ad("정지 10일+", t[t.len >= 10])
ad("거래대금 5억+", table(EV, amt=True)[0])
ad("전 종목(과매도 아님 포함)", table(events("ok"), base="ok")[0])
ad("20일 창", table(EV, key="20")[0]); ad("60일 창", table(EV, key="60")[0])
c0 = crit(main, qa - qb)
print("기준 주/거르기없음/만기병기", c0, c1, c2)
if all(c0): lab = "통과(위험 배지 후보까지만)" if all(c1) and all(c2) else "보류(병기와 갈림)"
elif main[1] > 0: lab = "닫음(반대)"
elif main[1] > -1 and main[2] < 1 and main[1] <= 0 <= main[2]: lab = "닫음(효과 작음)"
else: lab = "보류"
if all(c0) and new[0] > 0: lab += " · 3년 한정"
print("라벨", lab)
print("--- 덤(notes 용)")
OUT2 = OUT; OUT = []
ad("중복 제거 없음", table(events(dedup=False))[0])
ad("코스피", table(EV, mkt=(mk == "KOSPI"))[0]); ad("코스닥", table(EV, mkt=(mk != "KOSPI"))[0])
a_ = KS20[t.i.values] <= -5; ad("A칸", t[a_]); ad("그 밖", t[~a_])
tq = t.copy(); tq["month"] = [m[:4] + "Q" + str((int(m[4:]) + 2) // 3) for m in t.month]; ad("분기 블록", tq)
print("중앙 사건", t.x.median(), "손익비", t.x[t.x > 0].mean() / -t.x[t.x < 0].mean())
print(json.dumps(OUT2, ensure_ascii=False))
