# -*- coding: utf-8 -*-
"""step2_returns.py — '매입만'(직접 취득 결정 · 같은 날 소각 공시 없음 · 2016-01~2023-06-25) 뒤 초과수익과 꼬리. 조건 정본 = PLAN.md
이름은 '매입만'이지만 나중에 소각한 사건도 들어 있다(접수일에 모르는 일이라 빼지 않는다).

소각 사건과 신탁 체결의 수익은 따로 떼어 계산하지 않는다(얼린 사전등록 · 섞인 건수는 REPORT §6). 사건별 수익은 저장·출력하지 않는다.
돌리는 법: python -X utf8 research/treasury_burn_vs_buy_20261231/step2_returns.py calibrate   → out/calib.json (진짜 사건 값 안 봄)
          python -X utf8 research/treasury_burn_vs_buy_20261231/step2_returns.py real        → out/result.json
"""
import json, os, pickle, sqlite3, sys, warnings
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import t as student

HERE = Path(__file__).resolve().parent; sys.path[:0] = [str(HERE), str(HERE.parent)]
sys.dont_write_bytecode = True
from lib import tenyr, event_day                                      # noqa: E402
import step1_counts as S1                                             # noqa: E402

warnings.filterwarnings("ignore", category=RuntimeWarning)
OUT = HERE / "out"; HS = (20, 40, 60, 120); GAP = 120; END = "20240628"; COST = tenyr.COST * 100; JUMP = .35; NF = 1000; NB = 2000
BROKEN = ("084440", "052670", "036220", "101970", "198940"); METR = ("초과", "+50%", "-40%"); BLK = ("월", "분기", "반기")


class Mkt:
    def __init__(s):
        f = os.environ.get("TBB_CACHE")                                       # 저장소 밖 임시 사본(시세판 읽기 44초를 줄이려는 것 · 없어도 된다)
        if f and os.path.exists(f):
            with open(f, "rb") as z: s.__dict__.update(pickle.load(z))
            return
        s.build()
        if f:
            with open(f, "wb") as z: pickle.dump(s.__dict__, z, 4)

    def build(s):
        P = tenyr.load_panel(); n = int(np.searchsorted(P.dates, END, "right")); keep = np.array([t not in BROKEN for t in P.tick])
        s.dates = P.dates[:n]; s.tick = [t for t, k in zip(P.tick, keep) if k]; s.col = {t: k for k, t in enumerate(s.tick)}
        s.CU = P.CU[:n][:, keep]; s.CF = P.CF[:n][:, keep]; s.VU = P.VU[:n][:, keep]; s.PEN = P.PEN[:n][:, keep]; s.R20 = P.R20[:n][:, keep]
        prev = pd.DataFrame(s.CU).ffill().shift(1).values; s.up = np.cumsum(np.nan_to_num(s.CU / prev - 1) > JUMP, axis=0)   # 하루 +35% 를 넘게 뛴 날의 누적 수
        A = pd.DataFrame(np.where(s.VU > 0, s.CU * s.VU, np.nan)); s.AMT = A.rolling(20, min_periods=15).mean().shift(1).values
        first = np.where(~np.isnan(s.CU), np.arange(n)[:, None], 10 ** 6).min(0); bad = ((s.VU <= 0) | np.isnan(s.CU)) & (np.arange(n)[:, None] >= first)
        s.NT = pd.DataFrame(bad.astype(float)).rolling(60, min_periods=1).sum().shift(1).values
        c = sqlite3.connect(f"file:{tenyr.DB}?mode=ro", uri=True); ix = pd.read_sql("select series,date,close from index_daily", c); c.close()
        ix = ix.pivot(index="date", columns="series", values="close").reindex(s.dates).ffill(); s.IX = {"Y": ix.KOSPI.values, "K": ix.KOSDAQ.values}

    def day(s, t, h, jump=True):
        """t 날 신호 · t+1 종가 진입 · h 거래일 보유 → (수익 비율, 쓸 수 있는 종목 참/거짓)."""
        e, x = t + 1, t + 1 + h; r = s.CF[x] / s.CU[e] - 1
        ok = ~s.PEN[t] & (s.VU[t] > 0) & (s.VU[e] > 0) & (s.CU[e] > 0) & ~np.isnan(r)
        return r, (ok & (s.up[x] - s.up[t] == 0)) if jump else ok


def events(M, gap=GAP):
    """사건 표(종목 코드·시장·위치 i)와 깔때기. 간격은 시세 조건보다 먼저."""
    buy, can, *_ = S1.load(); burn = {(cc, d) for _, cc, d in can}
    k = sqlite3.connect(f"file:{(S1.KR / 'kr_events_pilot.db').as_posix()}?mode=ro", uri=True); code = dict(k.execute("select rcept_no,stock_code from filing_index where report_nm like '%자기주식취득결정%'")); k.close()
    E = pd.DataFrame([(r, cc, d, m, (code.get(r) or "").strip()) for r, cc, _, d, m in buy if "20160101" <= d < S1.K41_0], columns=["rno", "cc", "dt", "mkt", "ticker"]); F = {"원공시": len(E)}
    E = E.drop_duplicates(["cc", "dt"]); F["(회사,날)"] = len(E); E = E[[(c, d) not in burn for c, d in zip(E.cc, E.dt)]]; F["같은 날 소각 공시 없음"] = len(E)
    E, n = event_day.assign_events(E, M.dates, date_col="dt"); F["거래일 배정"] = {a: b for a, b in n.items() if b}
    if gap: E = E[E.groupby("cc").i.transform(lambda p: event_day.spaced(p.values, gap))]; F[f"간격 {gap}일"] = len(E)
    F["코드 없음"] = int((E.ticker == "").sum()); E = E[[t in M.col for t in E.ticker]].copy(); E["c"] = [M.col[t] for t in E.ticker]; F["정리 유니버스 안(금융 등 뺌)"] = len(E)
    return E.drop_duplicates(["i", "c"]), F


def blocks(d):
    y = np.array([x[:4] for x in d]); m = np.array([int(x[4:6]) for x in d])
    return {"월": np.char.add(y, m.astype(str)), "분기": np.char.add(y, ((m - 1) // 3).astype(str)), "반기": np.char.add(y, ((m - 1) // 6).astype(str))}


def boot(V, b, k=NB):
    """V(벌 × 날)의 날 평균을 블록으로 다시 뽑아 95% 구간. 한 벌이면 (1,)."""
    V = np.atleast_2d(V); _, ix = np.unique(b, return_inverse=True); G = ix.max() + 1; g = np.random.default_rng(tenyr.SEED)
    W = np.stack([np.bincount(g.integers(0, G, G), minlength=G) for _ in range(k)]).astype(float); Z = np.zeros((G, V.shape[1])); Z[ix, np.arange(V.shape[1])] = 1
    m = (W @ (Z @ V.T)) / (W @ Z.sum(1))[:, None]; return np.percentile(m, 2.5, 0), np.percentile(m, 97.5, 0)


def three(r): return np.stack([r * 100, (r >= .5) * 100., (r <= -.4) * 100.])


def calibrate():
    M = Mkt(); E, F = events(M); cnt = E.groupby("i").size(); g = np.random.default_rng(20261231); res = {"깔때기": F}
    for h in HS:
        V, D = [], []
        for t, n in cnt.items():
            r, ok = M.day(t, h); j = np.flatnonzero(ok)
            if len(j) < tenyr.MIN_OK: continue
            X = three(r[j]); pick = np.argsort(g.random((NF, len(j))), 1)[:, :n] if n > 1 else g.integers(0, len(j), (NF, 1))
            V.append(X[:, pick].mean(2) - X.mean(1)[:, None]); D.append(M.dates[t])
        V = np.stack(V, 2); B = blocks(D)                                          # 지표 × 벌 × 날
        for q, name in enumerate(METR):
            miss, half = {}, None
            for b in BLK:
                lo, hi = boot(V[q], B[b]); miss[b] = float(((lo > 0) | (hi < 0)).mean() * 100); half = (lo, hi)
            pick = next((b for b in BLK if miss[b] <= 6), None); mult = 1.0
            if pick is None:
                pick = "반기"; m = V[q].mean(1); lo, hi = half
                while ((m - (m - lo) * mult > 0) | (m + (hi - m) * mult < 0)).mean() > .05: mult = round(mult + .05, 2)
            res[f"{h}|{name}"] = dict(날=len(D), 놓침률={k: round(v, 1) for k, v in miss.items()}, 고른블록=pick, 폭배수=mult)
    json.dump(res, open(OUT / "calib.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1); print(json.dumps(res, ensure_ascii=False, indent=1))


def day_vals(M, E, h, jump=True, bench="uni", liq=False):
    """사건일마다 [사건 평균 − 대조 평균](3지표) · 사건 종목 값 · 대조 값. bench: uni | r20 | index"""
    V, D, ev, bm = [], [], [], []
    for t, s in E.groupby("i"):
        r, ok = M.day(t, h, jump)
        if ok.sum() < tenyr.MIN_OK: continue
        if liq: ok = ok & (M.AMT[t] >= 5e8) & (M.NT[t] < 2)
        k = ok[s.c.values]; c = s.c.values[k]
        if not len(c): continue
        X = three(r); base = np.repeat(X[:, ok].mean(1)[:, None], len(c), 1)
        if bench == "r20":
            r20 = M.R20[t]; g = ok & ~np.isnan(r20); q = np.digitize(r20, np.quantile(r20[g], [.2, .4, .6, .8])); base = np.stack([X[:, g & (q == q[x])].mean(1) for x in c], 1)
        if bench == "index":
            base = np.stack([three(np.array([M.IX[m][t + 1 + h] / M.IX[m][t + 1] - 1]))[:, 0] for m in s.mkt.values[k]], 1)
        V.append((X[:, c] - base).mean(1)); D.append(M.dates[t]); ev.append(X[:, c]); bm.append(base)
    return np.array(V).T, D, ev, bm


def ci(v, D, cal, cost=0.):
    lo, hi = boot(v, blocks(D)[cal["고른블록"]]); m = v.mean(); w = cal["폭배수"]
    return [round(float(x), 2) for x in (m - cost, m - (m - lo[0]) * w - cost, m + (hi[0] - m) * w - cost)]


def real():
    C = json.load(open(OUT / "calib.json", encoding="utf-8")); M = Mkt(); E, F = events(M); E0, F0 = events(M, 0); assert F == C["깔때기"]; res = {"깔때기": F, "주": {}, "곁들임(40·120일 초과 — 비용 뒤)": {}}
    for h in HS:
        V, D, ev, bm = day_vals(M, E, h); A = np.concatenate(ev, 1); U = np.concatenate(bm, 1); x = A[0] - U[0] - COST; R = {"사건": A.shape[1], "사건일": len(D)}
        R["비용 뒤 초과 %p [95%]"] = ci(V[0], D, C[f"{h}|초과"], COST)
        for q, name in ((1, "+50%"), (2, "-40%")):
            R[f"{name} 비율: 매입만 / 시장(사건일 평균) · 차 [95%]"] = [round(float(np.mean([e[q].mean() for e in ev])), 2), round(float(np.mean([b[q].mean() for b in bm])), 2), ci(V[q], D, C[f"{h}|{name}"])]; R[f"{name} 사건 수: 실제 / 시장 비율대로면"] = [int((A[q] > 0).sum()), round(float(U[q].sum() / 100), 1)]
        R["사건 단위 비용 뒤 초과: 평균·중앙·시장 이긴 비율%"] = [round(float(z), 2) for z in (x.mean(), np.median(x), (x > 0).mean() * 100)]
        yr = np.array([d[:4] for d in D]); R["앞(2016~2019)/뒤(2020~2023)"] = [round(float(V[0][m].mean() - COST), 2) for m in (yr < "2020", yr >= "2020")]
        R["연도별 [사건일, 비용 뒤 초과]"] = {y: [int((yr == y).sum()), round(float(V[0][yr == y].mean() - COST), 2)] for y in sorted(set(yr))}
        g = np.unique(yr, return_inverse=True)[1]; m = V[0].mean(); n = g.max() + 1; se = np.sqrt(n / (n - 1) * (np.bincount(g, V[0] - m) ** 2).sum()) / len(V[0]); w = student.ppf(.975, n - 1) * se
        R["해 묶음 t 95%(검토 뒤 덧붙임)"] = [round(float(z), 2) for z in (m - w - COST, m + w - COST)]
        res["주"][f"{h}일"] = R
        if h in (40, 120):
            T = {"간격 없이": (E0, {}), "+35% 도 안 뺌": (E, dict(jump=False)), "2020-03 뺌": (E[[M.dates[i][:6] != "202003" for i in E.i]], {}), "거래대금 5억 이상끼리": (E, dict(liq=True)), "20일 등락이 비슷한 종목과 비교": (E, dict(bench="r20")), "그때 시장 지수와 비교": (E, dict(bench="index"))}
            for name, (e, kw) in T.items():
                v, d, a, _ = day_vals(M, e, h, **kw); x = ci(v[0], d, C[f"{h}|초과"], COST)
                # 주 값과 사건 1~2건만 다르다 → 값을 나란히 두면 뺄셈으로 그 사건의 수익이 드러나므로 0 을 걸치는지만 적는다
                res["곁들임(40·120일 초과 — 비용 뒤)"][f"{h}일 · {name}"] = dict(구간이_0을_걸침=x[1] <= 0 <= x[2]) if kw.get("jump") is False else dict(사건=sum(z.shape[1] for z in a), 사건일=len(d), 초과=x)
    json.dump(res, open(OUT / "result.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1); print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    {"calibrate": calibrate, "real": real}[sys.argv[1]]()
