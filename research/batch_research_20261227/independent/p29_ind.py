# -*- coding: utf-8 -*-
"""§1 P29 독립 재계산 (SPEC.md 만 보고 새로 짬 · 읽기 전용 · 시세 끝 2026-09-11). 인자: 시세 폴더(px10y.npz·meta.pkl)."""
import json, sqlite3, sys, warnings
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from lib import tenyr
warnings.filterwarnings("ignore", category=RuntimeWarning)
SRC = Path(sys.argv[1]); RES = Path(__file__).resolve().parents[2]
BAD = {"052670", "084440"}; COST = 0.0035; NEW0, NEW1 = "20160501", "20230901"


def ro(p):
    c = sqlite3.connect(f"file:{Path(p).resolve().as_posix()}?mode=ro", uri=True); c.execute("PRAGMA query_only=ON"); return c


# ---------- 시세 ----------
z = np.load(SRC / "px10y.npz"); D = z["D"].astype(str); T = z["T"].astype(str); assert D[-1] == "20260911"
M = pd.read_pickle(SRC / "meta.pkl").drop_duplicates("ticker").set_index("ticker").reindex(T)
keep = np.array([t not in BAD and tenyr._is_universe(t, m, n if isinstance(n, str) else "") for t, m, n in zip(T, M.market, M.name)])
T = T[keep]; N = len(D); print("유니버스", len(T))
C = z["close"][:, keep]; C = np.where(C > 0, C, np.nan); V = np.nan_to_num(z["volume"][:, keep])
dl = M.note[keep].fillna("").str.contains("delisted").values
CF = C.copy(); CF[:, dl] = pd.DataFrame(C[:, dl]).ffill().values
cdf = pd.DataFrame(C)
R20 = np.full_like(C, np.nan); R20[20:] = C[20:] / C[:-20] - 1
VOL = cdf.pct_change(fill_method=None).rolling(60, min_periods=40).std().values
AMT = (cdf * np.where(np.isnan(z["volume"][:, keep]), np.nan, V)).rolling(20, min_periods=15).mean().values / 1e8
ks = pd.Series(z["kospi"], D).dropna(); KR = ((ks / ks.shift(20) - 1) * 100).reindex(D).values
# i 이후(포함) 거래량>0 첫날의 위치
NXT = np.full((N + 1, len(T)), N, int)
for i in range(N - 1, -1, -1):
    NXT[i] = np.where((V[i] > 0) & ~np.isnan(C[i]), i, NXT[i + 1])

# ---------- 신호일별 자료 (좁히기 전 ok 전체에서 안정·초과) ----------
DAYS = []; nhalt = 0
for i in range(260, N - 41, 5):
    if D[i] < NEW0:
        continue
    e, pH, p10 = C[i + 1], CF[i + 41], CF[i + 11]
    ok = ~np.isnan(R20[i]) & (V[i] > 0) & (V[i + 1] > 0) & (C[i] >= 1000) & ~np.isnan(e) & ~np.isnan(pH) & ~np.isnan(VOL[i]) & ~np.isnan(p10)
    if ok.sum() < 300:
        continue
    ix = np.flatnonzero(ok); e = e[ix]
    r40 = pH[ix] / e - 1 - COST; r10 = p10[ix] / e - 1 - COST; mn = np.nanmin(CF[i + 2:i + 42, ix], axis=0) / e - 1
    # 만기일 정지 병기: 만기일에 시세 행이 있고 거래량 0 → 재거래 첫날 종가 / 끝까지 정지 −90%
    halt = (V[i + 41, ix] == 0) & ~np.isnan(C[i + 41, ix]); nx = NXT[i + 41, ix]
    rh = r40.copy(); a = halt & (nx < N); rh[a] = C[nx[a], ix[a]] / e[a] - 1 - COST; rh[halt & (nx == N)] = -0.90
    st = pd.Series(VOL[i, ix]).rank(pct=True).values <= 0.30; nhalt += int((halt & st).sum())
    y3 = (r40 >= .10) & (r10 >= .05) & (mn >= -.10)
    DAYS.append(dict(i=i, date=D[i], A=KR[i] <= -5, ix=ix[st], amt=AMT[i, ix][st], y3=y3[st], x40=((r40 - r40.mean()) * 100)[st],
                     x10=((r10 - r10.mean()) * 100)[st], xh=((rh - rh.mean()) * 100)[st]))
print("신호일", len(DAYS), DAYS[0]["date"], DAYS[-1]["date"], "안정30% 만기정지 행", nhalt)

# ---------- 실적 ----------
con = ro(RES / "dart_history" / "earnings_q_10y.db")
E0 = pd.read_sql("SELECT ticker,year,reprt,reprt_ord,rcept_dt,avail_dt,q_op,q_op_prev,equity,strict_pit,dx_amend_dt FROM earnings_q_10y", con)
exc = pd.read_sql("SELECT year, reason FROM excluded", con); con.close()
con = ro(Path(tenyr.DB).parent / "earnings.db")
MC = pd.read_sql("SELECT ticker,year,reprt,mcap_prev FROM earnings_q WHERE mcap_prev>0", con); con.close()
E0["sue"] = (E0.q_op - E0.q_op_prev) / E0.equity
good = (E0.equity > 0) & (E0.sue.abs() <= 2)
print("보고서", len(E0), "| 자본총계 없음", int(E0.equity.isna().sum()), "≤0", int((E0.equity <= 0).sum()), "|sue|>2", int(((E0.equity > 0) & (E0.sue.abs() > 2)).sum()),
      "| 유니버스 안 쓸 수 있는 것", int((good & E0.ticker.isin(T)).sum()))
print("빠진 보고서(excluded) 사유", exc.reason.value_counts().to_dict(), "| 해별", exc.year.value_counts().sort_index().to_dict())
E = E0[good & E0.ticker.isin(T)].copy(); E["j"] = np.searchsorted(T, E.ticker.values.astype(str))
assert (T[E.j.values] == E.ticker.values).all()


def fill(E, dtcol="rcept_dt", latest_q=False):
    """날×종목 (sue, 나이). 새 보고서가 오면 바뀜 · 60거래일. latest_q: 공개된 것 중 가장 늦은 분기만 유지."""
    S = np.full((N, len(T)), np.nan); G = np.full((N, len(T)), 999)
    F = E.assign(pos=np.searchsorted(D, E[dtcol].values.astype(str), side="left") + 1, q=E.year * 10 + E.reprt_ord)
    F = F[(F.pos < N) & (F[dtcol] >= D[0])].sort_values([dtcol, "q"], kind="stable")
    for j, g in F.groupby("j"):
        top = -1
        for p, s, q in zip(g.pos.values, g.sue.values, g.q.values):
            if latest_q and q < top:
                continue
            top = q; S[p:, j] = np.nan; G[p:, j] = 999          # 앞 보고서는 여기서 끝
            b = min(p + 60, N); S[p:b, j] = s; G[p:b, j] = np.arange(b - p)
    return S, G


def run(SG, xcol="x40", maxage=60, amt=None, d0=NEW0, d1="99999999", cell=None):
    S, G = SG; out = []
    for d in DAYS:
        if not (d0 <= d["date"] < d1) or (cell is not None and d["A"] != cell):
            continue
        k = np.ones(len(d["ix"]), bool) if amt is None else d["amt"] >= amt
        ix = d["ix"][k]; x, x10, y = d[xcol][k], d["x10"][k], d["y3"][k]
        s = S[d["i"], ix]; new = ~np.isnan(s) & (G[d["i"], ix] < maxage)
        if new.sum() < 20:
            continue
        hi = new & (s >= np.quantile(s[new], .70)); lo = new & (s <= np.quantile(s[new], .30)); rest = ~hi
        out.append((d["date"], hi.sum(), x[hi].mean() - x[rest].mean(), x10[hi].mean() - x10[rest].mean(), np.median(x[hi]) - np.median(x[rest]),
                    x[lo].mean() - x[rest].mean(), y[hi].mean(), y[rest].mean()))
    o = pd.DataFrame(out, columns="date n_hi d40 d10 med lo40 y_hi y_rest".split())
    o["month"] = o.date.str[:6]; o["year"] = o.date.str[:4].astype(int)
    o["qtr"] = o.date.str[:4] + "Q" + ((o.date.str[4:6].astype(int) - 1) // 3 + 1).astype(str)
    return o


VAL = []


def rec(name, v, o):
    tenyr.reset_rng(7); lo, hi = tenyr.block_ci(v, o.month); tenyr.reset_rng(7); ql, qh = tenyr.block_ci(v, o.qtr)
    VAL.append(dict(name=name, mean=round(float(v.mean()), 4), lo=round(lo, 4), hi=round(hi, 4), n=int(len(v))))
    print(f"{name:32s} {v.mean():+.3f} [{lo:+.3f}, {hi:+.3f}] 분기[{ql:+.3f}, {qh:+.3f}] 날 {len(v)} · 좋아짐 {o.n_hi.mean():.0f}종목")
    return VAL[-1]


base = fill(E); o = run(base)
full = rec("전체", o.d40, o); f1 = o[o.date < "20210101"]; f2 = o[o.date >= "20210101"]
h1 = rec("앞반", f1.d40, f1); h2 = rec("뒷반", f2.d40, f2)
a = o[o.date < NEW1]; new = rec("새 기간", a.d40, a); b = o[o.date >= NEW1]; rec("2023-09~", b.d40, b)
q = run(base, amt=5); a5 = rec("거래대금 5억+", q.d40, q)
q = run(base, maxage=20); rec("접수 20일 안", q.d40, q)
q = run(base, cell=True); rec("A칸", q.d40, q); q = run(base, cell=False); rec("그 밖", q.d40, q)
sg = fill(E.assign(sue=E.sue.where(E.strict_pit == 1))); q = run(sg); rec("strict 만", q.d40, q)
sg = fill(E.assign(sue=E.sue.where((E.strict_pit == 1) & E.dx_amend_dt.isna()))); q = run(sg); rec("정정 이력까지 뺌", q.d40, q)
sg = fill(E, "avail_dt", True); q = run(sg); rec("공개된 날 기준", q.d40, q)
q = run(base, xcol="xh"); rec("만기일 정지 병기", q.d40, q)
med = rec("중앙값끼리 차(전체)", o.med, o); rec("10일 초과 차(전체)", o.d10, o); rec("나빠짐−나머지(전체)", o.lo40, o)
r = o.y_hi.mean() / o.y_rest.mean(); VAL.append(dict(name="Y3 배수(전체)", mean=round(r, 4), lo=None, hi=None, n=len(o)))
print(f"Y3 배수(전체) {r:.3f} ({o.y_hi.mean()*100:.2f}% vs {o.y_rest.mean()*100:.2f}%)")
B = E.merge(MC, on=["ticker", "year", "reprt"]); print("두 분모 다 있는 보고서", len(B))
q = run(fill(B.assign(sue=(B.q_op - B.q_op_prev) / B.mcap_prev)), d0=NEW1); rec("시총 분모 2023-09~(같은 보고서)", q.d40, q)
q = run(fill(B), d0=NEW1); rec("자본총계 분모 2023-09~(같은 보고서)", q.d40, q)
yr = {}
for y, g in o.groupby("year"):
    yr[y] = rec(str(y), g.d40, g)["mean"]
npos = sum(v > 0 for v in yr.values())
c1 = [x["lo"] > 0 for x in (full, h1, h2)]
crit = [("기준1 전체", c1[0]), ("기준1 앞반", c1[1]), ("기준1 뒷반", c1[2]), ("기준2 새 기간", new["lo"] > 0), ("기준3 중앙값", med["lo"] > 0),
        ("기준4 5억+", a5["mean"] > 0), (f"기준5 해별 양 {npos}/{len(yr)}", npos >= 8)]
lab = "통과(후보 — 등록 아님)" if all(x for _, x in crit) else "3년 한정 — 닫음" if not (all(c1) and crit[3][1]) else "못 가름(보류)"
print(crit); print("라벨:", lab); print(json.dumps(VAL, ensure_ascii=False))
