# -*- coding: utf-8 -*-
"""P55-가 독립 재계산 — SPEC.md §0·§2 글만 보고 새로 짠 것(과매도 대리 안 흑자 대 적자 · 40거래일 · 읽기 전용).
쓰는 법: python -X utf8 p55a_ind.py <px10y.npz 가 있는 폴더>   (출력은 화면만, 마지막 줄 JSON)"""
import json, sqlite3, sys
from pathlib import Path
import numpy as np, pandas as pd

RES = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RES))
from lib import tenyr

BAD = {"052670", "084440"}
H, STEP, START, COST, MINN, AGE = 40, 5, 130, 0.0035, 10, 120
src = Path(sys.argv[1])

# ---------- 시세 ----------
Z = np.load(src / "px10y.npz")
D = Z["D"].astype(str); T = Z["T"].astype(str)
assert D[-1] <= "20260911"
meta = pd.read_pickle(src / "meta.pkl").drop_duplicates("ticker").set_index("ticker").reindex(T)
mk_all = meta.market.fillna("").values; nm = meta.name.fillna("").values
keep = np.array([t not in BAD and tenyr._is_universe(t, m, n) for t, m, n in zip(T, mk_all, nm)])
tick = T[keep]; mk = mk_all[keep]; kospi_t = mk == "KOSPI"
dl = meta.note.fillna("").str.contains("delisted").values[keep]
C = Z["close"][:, keep]; C = np.where(C > 0, C, np.nan)
V = np.nan_to_num(Z["volume"][:, keep], nan=0.0)
N, M = C.shape
cdf = pd.DataFrame(C)
FF = cdf.ffill().values                      # 직전에 있던 종가
CF = np.where(dl[None, :], FF, C)            # 상폐만 마지막 가격 유지
R20 = np.full_like(C, np.nan); R20[20:] = C[20:] / C[:-20] - 1
CHG = np.full_like(C, np.nan); CHG[1:] = C[1:] / FF[:-1] - 1
big = np.abs(np.nan_to_num(CHG)) > 0.35; up = np.nan_to_num(CHG) > 0.35
cbig = np.vstack([np.zeros((1, M), int), big.cumsum(0)]); cup = np.vstack([np.zeros((1, M), int), up.cumsum(0)])
AMT = pd.DataFrame(C * V).rolling(20, min_periods=15).mean().values / 1e8
ks = pd.Series(Z["kospi"], index=D).dropna(); ksr = (ks / ks.shift(20) - 1).reindex(D).values * 100
last = np.array([np.flatnonzero(~np.isnan(C[:, j]))[-1] if (~np.isnan(C[:, j])).any() else -1 for j in range(M)])
# 그날 이후(그날 포함) 처음 거래된 날
nxt = np.full((N + 1, M), N, int)
for t in range(N - 1, -1, -1):
    nxt[t] = np.where((V[t] > 0) & ~np.isnan(C[t]), t, nxt[t + 1])
print("종목", M, "· 날", N, D[0], D[-1], "· 상폐", int(dl.sum()), "· 코스피", int(kospi_t.sum()))

# ---------- 실적 ----------
db = RES / "dart_history" / "earnings_q_10y.db"
con = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
E = pd.read_sql("SELECT ticker, year, reprt_ord, rcept_dt, avail_dt, q_op FROM earnings_q_10y", con); con.close()
print("실적 행", len(E), "· 빈 값", E.isna().sum().to_dict(), "· 접수", E.rcept_dt.min(), E.rcept_dt.max(), "· 공개 끝", E.avail_dt.max())
E = E[E.ticker.isin(tick) & E.q_op.notna() & E.avail_dt.notna()]
Y0 = int(E.year.min()); NQ = (int(E.year.max()) - Y0 + 1) * 4
tj = np.searchsorted(tick, E.ticker.values.astype(str)); assert (tick[tj] == E.ticker.values).all()
qi = ((E.year - Y0) * 4 + E.reprt_ord - 1).values.astype(int)
OP = np.full((M, NQ), np.nan); OP[tj, qi] = E.q_op.values


def known(col):
    K = np.full((M, NQ), 10 ** 6)
    K[tj, qi] = np.searchsorted(D, E[col].values.astype(str), "left") + 1   # 휴장이면 다음 거래일, 그 다음 거래일부터
    return K


def sign_at(K, i, ttm=False):
    """신호일 i 의 부호: +1 흑자 · −1 적자 · 0 모름(또는 정확히 0)."""
    kn = K <= i
    has = kn.any(1); L = NQ - 1 - np.argmax(kn[:, ::-1], 1); a = np.arange(M)
    fresh = has & (i - K[a, L] + 1 <= AGE)
    if not ttm:
        v = OP[a, L]
    else:
        v = np.zeros(M); good = L >= 3
        for b in range(4):
            Lb = np.maximum(L - b, 0); good &= kn[a, Lb]; v = v + OP[a, Lb]
        v = np.where(good, v, np.nan)
    return np.where(fresh, np.sign(np.nan_to_num(v)), 0).astype(int)


KA, KR = known("avail_dt"), known("rcept_dt")
# 느린 방법과 대조(임의 200개)
g0 = np.random.default_rng(1); EG = {k: d for k, d in E.groupby("ticker")}
for _ in range(200):
    j = int(g0.integers(M)); i = int(g0.integers(START + 300, N)); want = 0; best = None
    for r in EG.get(tick[j], E.iloc[:0]).itertuples():
        after = [t for t in range(N) if D[t] >= r.avail_dt][:2]
        if len(after) == 2 and after[1] <= i and (best is None or (r.year, r.reprt_ord) > best[0]):
            best = ((r.year, r.reprt_ord), after[1], r.q_op)
    if best and i - best[1] + 1 <= AGE:
        want = int(np.sign(best[2]))
    assert want == sign_at(KA, i)[j], (tick[j], D[i])
print("부호 대조 200개 일치")

# ---------- 신호일 ----------
rows = {}
cnt = dict(os=0, os_f=0, pos=0, neg=0, unk=0, halted=0, dead90=0)


def add(name, i, a, b, extra=None):
    rows.setdefault(name, []).append((i, a, b) if extra is None else (i, a, b) + extra)


def two(name, i, g, base, s):
    p, q = base & (s > 0), base & (s < 0)
    if p.sum() >= MINN and q.sum() >= MINN:
        add(name, i, g[p].mean(), g[q].mean())
        return p, q
    return None


for i in range(START, N - H - 1, STEP):
    e = C[i + 1]; pH = CF[i + 1 + H]; r = R20[i]
    ok = ~np.isnan(r) & (V[i] > 0) & (V[i + 1] > 0) & (C[i] >= 1000) & ~np.isnan(e) & ~np.isnan(pH)
    if ok.sum() < tenyr.MIN_OK:
        continue
    os_ = ok & (r <= np.quantile(r[ok], 0.20))
    dirty = (cbig[i + 2] - cbig[i - 20] > 0) | (cup[i + 42] - cup[i + 2] > 0)
    f = os_ & ~dirty
    g = (pH / e - 1 - COST) * 100
    # 만기일 정지 병기
    m = i + 41; ended = dl & (last < m); halt = (V[m] == 0) & ~ended
    n1 = nxt[m]; p2 = np.where(n1 < N, C[np.minimum(n1, N - 1), np.arange(M)], 0.10 * e)
    g2 = np.where(halt, (p2 / e - 1 - COST) * 100, g)
    s = sign_at(KA, i)
    two("거르기 없음", i, g, os_, s)
    two("만기일 정지 병기", i, g2, f, s)
    two("네 분기 합계 부호", i, g, f, sign_at(KA, i, True))
    two("접수일 기준", i, g, f, sign_at(KR, i))
    two("거래대금 5억+", i, g, f & (AMT[i] >= 5), s)
    two("코스피", i, g, f & kospi_t, s); two("코스닥", i, g, f & ~kospi_t, s)
    pq = two("전체", i, g, f, s)
    if pq is None:
        continue
    p, q = pq
    cnt["os"] += os_.sum(); cnt["os_f"] += f.sum(); cnt["pos"] += p.sum(); cnt["neg"] += q.sum(); cnt["unk"] += (f & (s == 0)).sum()
    cnt["halted"] += (halt & (p | q)).sum(); cnt["dead90"] += (halt & (p | q) & (n1 >= N)).sum()
    add("중앙값끼리 차", i, np.median(g[p]), np.median(g[q]))
    add("흑자만−과매도 전체", i, g[p].mean(), g[f].mean())
    w = CF[i + 2:i + 42][:, f] / e[f] - 1; hi = np.full(M, np.nan); lo = hi.copy(); hi[f] = np.nanmax(w, 0); lo[f] = np.nanmin(w, 0)
    add("+30% 도달 차", i, (hi[p] >= .30).mean() * 100, (hi[q] >= .30).mean() * 100)
    add("−15% 도달 차", i, (lo[p] <= -.15).mean() * 100, (lo[q] <= -.15).mean() * 100)
    # 같은 시장 × 그날 과매도(거르기 뒤 전체) 거래대금 3분위
    am = AMT[i]; c1, c2 = np.nanquantile(am[f], [1 / 3, 2 / 3]); ter = (am > c1).astype(int) + (am > c2)
    num = den = 0.0
    for mm in (True, False):
        for k in range(3):
            c = (kospi_t == mm) & (ter == k) & ~np.isnan(am); a, b = p & c, q & c
            if a.any() and b.any():
                num += b.sum() * (g[a].mean() - g[b].mean()); den += b.sum()
    if den:
        add("시장×거래대금 맞춤", i, num / den, 0.0)

# ---------- 요약 ----------
out = []


def ci(v, i, quarter=False):
    d = pd.Series(D[i]); b = d.str[:6] if not quarter else d.str[:4] + ((d.str[4:6].astype(int) - 1) // 3).astype(str)
    tenyr.reset_rng(7)
    return tenyr.block_ci(v, b.values)


def put(name, v, i, q=False):
    lo, hi = ci(v, i); ql, qh = ci(v, i, True)
    out.append(dict(name=name, mean=round(float(v.mean()), 4), lo=round(lo, 4), hi=round(hi, 4), n=len(v)))
    print(f"{name:<22} {v.mean():+7.3f} [{lo:+.3f}, {hi:+.3f}] 날 {len(v)} · 분기블록 [{ql:+.3f}, {qh:+.3f}]")


X = {k: (np.array([r[1] for r in v]), np.array([r[2] for r in v]), np.array([r[0] for r in v])) for k, v in rows.items()}
a, b, ii = X["전체"]; d = a - b; front = D[ii] < tenyr.SPLIT; cA = ksr[ii] <= -5
print("신호일", D[ii[0]], "~", D[ii[-1]], "· 코스피 20일 빈 값", int(np.isnan(ksr[ii]).sum()), cnt)
put("전체", d, ii); put("앞반", d[front], ii[front]); put("뒷반", d[~front], ii[~front])
for k in ("거래대금 5억+", "코스피", "코스닥"):
    put(k, X[k][0] - X[k][1], X[k][2])
put("A칸", d[cA], ii[cA]); put("그 밖", d[~cA], ii[~cA])
x = X["거르기 없음"]; u = x[0] - x[1]; put("거르기 없음", u, x[2]); fr = D[x[2]] < tenyr.SPLIT
print("   (참고) 거르기 없음 앞·뒤:"); no_f = (u, x[2], fr)
x = X["만기일 정지 병기"]; h = x[0] - x[1]; fr2 = D[x[2]] < tenyr.SPLIT
put("만기일 정지 병기", h, x[2]); put("만기일 정지 병기 앞반", h[fr2], x[2][fr2])
for k in ("시장×거래대금 맞춤", "네 분기 합계 부호", "접수일 기준", "중앙값끼리 차", "흑자만−과매도 전체", "+30% 도달 차", "−15% 도달 차"):
    put(k, X[k][0] - X[k][1], X[k][2])
put("흑자 평균(비용 뒤)", a, ii); put("적자 평균(비용 뒤)", b, ii)
yr = np.array([s_[:4] for s_ in D[ii]]); ym = {}
for y in sorted(set(yr)):
    ym[y] = d[yr == y].mean(); out.append(dict(name=f"해별 {y}", mean=round(float(ym[y]), 4), lo=None, hi=None, n=int((yr == y).sum())))
    print("해별", y, f"{ym[y]:+.3f}", int((yr == y).sum()))


def judge(v, i, amt_mean, years_pos):
    fr_ = D[i] < tenyr.SPLIT; L = [ci(v, i)[0], ci(v[fr_], i[fr_])[0], ci(v[~fr_], i[~fr_])[0]]
    return [min(L) > 0, amt_mean > 0, years_pos >= 8], [round(z, 3) for z in L]


def ypos(v, i):
    y = np.array([s_[:4] for s_ in D[i]]); return sum(v[y == k].mean() > 0 for k in set(y))


m5 = (X["거래대금 5억+"][0] - X["거래대금 5억+"][1]).mean()
c, L = judge(d, ii, m5, ypos(d, ii)); lo, hi = ci(d, ii)
print("기준(주)", c, L, "양의 해", ypos(d, ii))
# 두 병기의 기준 — 1(전체·앞·뒤)과 3(해별)만 다시 잼
for nme, v, i in (("거르기 없음", no_f[0], no_f[1]), ("만기일 정지 병기", h, X["만기일 정지 병기"][2])):
    print("기준1 하단·양의 해", nme, judge(v, i, m5, ypos(v, i))[1], ypos(v, i))
if all(c):
    lab = "통과(후보 — 등록 아님)"
elif hi < 0:
    lab = "닫음(반대)"
elif lo <= 0 <= hi and max(abs(lo), abs(hi)) <= 1.0:
    lab = "닫음(효과 작음)"
else:
    lab = "보류(못 가름)"
print("주 계산 라벨", lab)
print(json.dumps(out, ensure_ascii=False))
