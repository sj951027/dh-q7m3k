# -*- coding: utf-8 -*-
"""축 ② 장기 횡보 뒤 거래량 동반 신고가 돌파 → 60·120거래일 우측 꼬리 (11년 · 읽기 전용).
사양은 PREDESIGN_base_breakout_20261226.md (타깃 결합 전 잠금). ohlcv_10y.db 를 mode=ro + query_only 로 연다. 외부 호출 0건.

단계 — 사건과 수익은 join 전에는 만나지 않는다. 중간 파일은 저장소 밖 --cache 폴더:
  build    자료 정제 → 가격 행렬 저장
  count    사건 수만 센다(수익 없음)
  check    절단 불변 · 경로 지표의 반복문 대조(무작위 종목·날짜)
  placebo  같은 칸에서 무작위로 고른 가짜 사건으로 구간 포함률·검출 한계를 잰다(진짜 사건의 수익은 안 봄)
  join     진짜 결합 — 한 번(join_runs.log 에 남음)
  flow     수급이 있는 짧은 구간 대조(따로 · 라벨 없음)
"""
import argparse, datetime, hashlib, json, os, sqlite3, sys
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from lib import tenyr

FAKE = os.environ.get("BB_FAKE")   # 코드 시험용: 무작위 가짜 신호 + 다른 출력 폴더
OUT = Path(FAKE) if FAKE else HERE / "out_base_breakout"; SPEC = HERE / "PREDESIGN_base_breakout_20261226.md"
CUT = "20260911"; START = 260; HI = 252; BOX = 120; VW = 60; VMULT = 2.0; HALT_W = 60
PEN = 1000.0; AMT = 5e8; COST = 0.0035; JUMP = 0.35; DEDUP = 120; MIN_CELL = 20; MIN_DAY = 100
SPLIT = "20210101"; SEEN = "20230601"; SEED = 7; NB = 2000
BAD = ("084440", "052670", "036220", "101970", "198940")   # 열 밀림 · 재개일 수백 배 · 중간이 빈 셋


# ───────────── 자료 ─────────────
def build(cache):
    con = sqlite3.connect(f"file:{tenyr.DB}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
    meta = pd.read_sql("SELECT ticker, name, market, note FROM meta", con).set_index("ticker")
    px = pd.read_sql("SELECT ticker, date, open, high, low, close, volume FROM prices WHERE date <= ?", con, params=(CUT,)); con.close()
    keep = [t for t in meta.index if tenyr._is_universe(t, meta.market[t], meta.loc[t, "name"] or "") and t not in BAD]
    px = px[px.ticker.isin(keep) & (px.close > 0)]
    M = {c: px.pivot(index="date", columns="ticker", values=c).sort_index() for c in ("open", "high", "low", "close", "volume")}
    C = M["close"]; tick = list(C.columns)
    np.savez(cache / "px.npz", dates=np.array(C.index, dtype="U8"), tick=np.array(tick, dtype="U6"), C=C.values, V=M["volume"].fillna(0).values,
             O=M["open"].values, H=M["high"].values, L=M["low"].values, kospi=(meta.market.reindex(tick) == "KOSPI").values,
             dl=meta.note.reindex(tick).fillna("").str.contains("delisted").values)
    print("종목", len(tick), "거래일", len(C), C.index[0], C.index[-1], "상폐", int(meta.note.reindex(tick).fillna("").str.contains("delisted").sum()))


def load(cache):
    z = np.load(cache / "px.npz"); return {k: z[k] for k in z.files}


# ───────────── 상태(전부 t 종가까지) ─────────────
def state(D):
    C = pd.DataFrame(D["C"]); T = D["V"] > 0; V = pd.DataFrame(D["V"]).where(C.notna()); p = C.shift(1); r = C / p - 1
    S = {}
    S["full"] = (C.notna().astype(float).rolling(HI + 1).sum() == HI + 1).values
    S["halt"] = (pd.DataFrame((~T).astype(float)).rolling(HALT_W + 1).sum() <= 1).values
    S["amt"] = (p * V.shift(1)).rolling(20, min_periods=15).mean().values           # t-20~t-1 — 돌파일 거래량이 자기 유동성을 올리지 않게
    S["vol60"] = r.shift(1).rolling(60, min_periods=45).std().values                # t-60~t-1
    S["box"] = (p.rolling(BOX).max() / p.rolling(BOX).min() - 1).values               # t-120~t-1 종가 폭
    S["nh"] = (C > p.rolling(HI).max()).values                                       # 252일 신고가(종가)
    S["nh120"] = (C > p.rolling(BOX).max()).values
    S["vr"] = (V / V.shift(1).rolling(VW).mean()).values                             # 거래량 ÷ 직전 60일 평균
    S["pjump"] = (pd.DataFrame((r.abs() > JUMP).astype(float)).rolling(HI).sum() == 0).values   # 과거 창의 ±35%
    S["base"] = T & S["full"] & S["halt"] & S["pjump"] & (D["C"] >= PEN)
    return S


def qtile(x, idx, n):
    """x[idx] 의 n등분 번호(0..n-1) — 순위 기준."""
    k = pd.Series(x[idx]).rank(method="first").values
    return np.minimum(((k - 1) * n / len(idx)).astype(int), n - 1)


def cells(D, S, floor=AMT):
    """날마다 후보와 칸(거래대금 3분위 · 변동성 5분위 · 횡보 = 폭 하위 5분위)."""
    n, m = D["C"].shape; el = S["base"] & (S["amt"] >= floor)
    q3 = np.full((n, m), -1, np.int8); v5 = q3.copy(); b5 = q3.copy(); b3 = q3.copy()
    for i in range(START, n):
        k = np.flatnonzero(el[i])
        if len(k) < MIN_DAY:
            el[i] = False; continue
        q3[i, k] = qtile(S["amt"][i], k, 3); v5[i, k] = qtile(S["vol60"][i], k, 5); b5[i, k] = qtile(S["box"][i], k, 5); b3[i, k] = qtile(S["box"][i], k, 3)
    el[:START] = False
    return dict(el=el, q3=q3, v5=v5, b5=b5, b3=b3)


def signal(S, Q, kind="main"):
    if FAKE:
        return Q["el"] & (np.random.default_rng(len(kind)).random(Q["el"].shape) < 0.0015)
    el, box, nh, v = Q["el"], Q["b5"] == 0, S["nh"], S["vr"] >= VMULT
    return el & {"main": box & nh & v, "box33": (Q["b3"] == 0) & nh & v, "abs30": (S["box"] <= 0.30) & nh & v, "nh120": box & S["nh120"] & v, "vol3": box & nh & (S["vr"] >= 3.0),
                 "novol": box & nh, "nobox": nh & v, "nhonly": nh}[kind]


def dedup(sig):
    """종목마다 앞 사건의 진입(t+1) 뒤 120거래일 안의 신호는 뺀다."""
    ev = []
    for k in range(sig.shape[1]):
        last = -10 ** 9
        for i in np.flatnonzero(sig[:, k]):
            if i > last + 1 + DEDUP:
                ev.append((i, k)); last = i
    return np.array(sorted(ev), dtype=int).reshape(-1, 2)


# ───────────── 경로(사건을 모르고 전 종목·전 날짜에 대해) ─────────────
def paths(D, h, delay=1, jump="excl", dead=None, first=True):
    """행렬(날 × 종목): 진입 t+delay 종가 · 창 = 진입 다음 날부터 h일 종가. jump: excl=±35% 창 제외(주) / real=위로 튄 창과 정지 없이 떨어진 창만 제외 / none."""
    C0 = pd.DataFrame(D["C"]); n, m = C0.shape; T = D["V"] > 0; dl = D["dl"]
    F = C0.copy(); F.loc[:, dl] = F.loc[:, dl].ffill(); gone = F.notna().values & C0.isna().values
    if dead is not None:                                                             # 상폐 뒤 = 마지막 가격 × dead
        F = F.where(~gone, F * dead)
    F = F.values; pc = C0.ffill().shift(1).values
    with np.errstate(all="ignore"):
        r = D["C"] / pc - 1
        lock = T & (D["H"] == D["L"]) & (r >= 0.29)
        up, dn = r > JUMP, r < -JUMP
    if jump == "real":
        left = C0.notna()[::-1].cumsum()[::-1].values; halted = np.vstack([np.zeros((1, m), bool), ~T[:-1]])
        J = up | (dn & ~halted & ~(dl[None, :] & (left <= 15)))
    else:
        J = up | dn if jump == "excl" else np.zeros((n, m), bool)
    cj = np.vstack([np.zeros((1, m)), np.nancumsum(J, axis=0)])
    out = {k: np.full((n, m), np.nan, np.float32) for k in ("mfe", "mae", "r", "first")}
    fut = pd.DataFrame(F)
    hi = fut[::-1].rolling(h).max()[::-1].values; lo = fut[::-1].rolling(h).min()[::-1].values   # 행 a = a..a+h-1 (빈 값 있으면 NaN)
    last = n - 1 - delay - h; a = np.arange(0, last + 1); e = a + delay
    E = D["C"][e]; ok = T[e] & ~lock[e] & ~np.isnan(E)
    ok &= (cj[e + h + 1] - cj[a + 1]) == 0                                           # t+1 ~ 창 끝
    with np.errstate(all="ignore"):
        for k, v in (("mfe", hi[e + 1] / E - 1), ("mae", lo[e + 1] / E - 1), ("r", F[e + h] / E - 1)):
            out[k][a] = np.where(ok, v, np.nan)
    # +30% 를 -15% 보다 먼저 닿았나
    u, d = np.full((last + 1, m), 9999, np.int16), np.full((last + 1, m), 9999, np.int16)
    for j in (range(h, 0, -1) if first else ()):
        with np.errstate(all="ignore"):
            g = F[e + j] / E - 1
        u[g >= 0.30 - 1e-9] = j; d[g <= -0.15 + 1e-9] = j
    out["first"][a] = np.where(ok, (u < d).astype(float) if first else np.nan, np.nan)
    ex = dict(up=(np.vstack([np.zeros((1, m)), np.cumsum(up, 0)])), dn=(np.vstack([np.zeros((1, m)), np.cumsum(dn, 0)])))
    out["xup"] = np.zeros((n, m), bool); out["xdn"] = np.zeros((n, m), bool)
    out["xup"][a] = (ex["up"][e + h + 1] - ex["up"][a + 1]) > 0; out["xdn"][a] = (ex["dn"][e + h + 1] - ex["dn"][a + 1]) > 0
    out["last"] = last
    return out


def metrics(P, cost=COST):
    """지표 행렬들. 도달률은 비용 전 종가 기준, 손익비·평균은 비용 뒤."""
    eps = 1e-6; r = P["r"] - cost; nan = np.isnan(P["r"]) | np.isnan(P["mfe"])
    f = lambda x: np.where(nan, np.nan, x).astype(np.float32)
    return dict(hit30=f(P["mfe"] >= 0.30 - eps), hit50=f(P["mfe"] >= 0.50 - eps), bust15=f(P["mae"] <= -0.15 + eps), bust30=f(P["mae"] <= -0.30 + eps),
                r=f(r), gain=f(np.maximum(r, 0)), loss=f(np.maximum(-r, 0)), mfe=f(P["mfe"]), amae=f(-np.minimum(P["mae"], 0)), first=f(P["first"]))


def table(ev, X, Q, sigraw, D, ctrl="C1"):
    """사건마다: 자기 값 e_* 와 같은 날 대조 칸 평균 c_*. C1 같은 거래대금 3분위 · C2 같은 변동성 5분위 · C3 횡보이면서 신호 아님 · C1m C1 ∩ 같은(현재) 시장."""
    el = Q["el"]; keys = list(X); rows = []; ks = D["kospi"]
    for i, k in ev:
        if np.isnan(X["r"][i, k]):
            continue
        pool = el[i] & ~sigraw[i] & ~np.isnan(X["r"][i]); wide = False
        if ctrl == "C2":
            c = pool & (Q["v5"][i] == Q["v5"][i, k])
        elif ctrl == "C3":
            c = pool & (Q["b5"][i] == 0)
        else:
            c = pool & (Q["q3"][i] == Q["q3"][i, k]); base = pool
            if ctrl == "C1m":
                c = c & (ks == ks[k]); base = pool & (ks == ks[k])
            if c.sum() < MIN_CELL:
                c = base; wide = True
        c = np.flatnonzero(c)
        if len(c) == 0:
            continue
        rows.append([i, k, len(c), wide] + [X[q][i, k] for q in keys] + [X[q][i, c].mean() for q in keys])
    T = pd.DataFrame(rows, columns=["i", "k", "nc", "wide"] + ["e_" + q for q in keys] + ["c_" + q for q in keys])
    d = pd.Series(D["dates"])[T.i.values].values.astype(str); T["date"] = d; T["ticker"] = D["tick"][T.k.values]; T["kospi"] = ks[T.k.values]
    T["year"] = T.date.str[:4]; mth = T.date.str[4:6].astype(int)
    T["Q"] = T.year + "Q" + ((mth - 1) // 3 + 1).astype(str); T["HY"] = T.year + "H" + ((mth - 1) // 6 + 1).astype(str)
    return T


# ───────────── 구간 ─────────────
from scipy.stats import t as tdist


COLS = ["hit30", "hit50", "bust15", "bust30", "r", "mfe", "amae", "first", "gain", "loss"]


def boot(T, block, nb=NB, seed=SEED):
    """블록 재표집: 블록별 합을 미리 구해 한 번에. 돌려주는 것 = 점추정 dict, 재표집 dict."""
    b, inv = np.unique(T[block].values, return_inverse=True); B = len(b); n = np.bincount(inv, minlength=B).astype(float)
    A = {p + q: np.bincount(inv, weights=T[p + q].values.astype(float), minlength=B) for p in ("e_", "c_") for q in COLS}
    rng = np.random.default_rng(seed); W = rng.multinomial(B, np.full(B, 1 / B), size=nb).astype(float)

    def calc(w):
        N = w @ n; s = {k: w @ v for k, v in A.items()}; o = {}
        with np.errstate(all="ignore"):
            for q in ("hit30", "hit50", "bust15", "bust30", "r", "first", "mfe", "amae"):
                o["d_" + q] = (s["e_" + q] - s["c_" + q]) / N * 100
            for q in ("hit30", "hit50"):
                o["x_" + q] = s["e_" + q] / s["c_" + q]
            o["pf_ratio"] = (s["e_gain"] / s["e_loss"]) / (s["c_gain"] / s["c_loss"])
            o["asym_ratio"] = (s["e_mfe"] / s["e_amae"]) / (s["c_mfe"] / s["c_amae"])
        return o
    return {k: float(v) for k, v in calc(np.ones(B)).items()}, calc(W), B


def ci(T):
    """분기 블록과 반기 블록 가운데 넓은 쪽 × t 보정. 비율은 로그에서 넓힌다."""
    pt = None; best = {}
    for block in ("Q", "HY"):
        p, bs, B = boot(T, block); pt = p; f = tdist.ppf(0.975, max(B - 1, 1)) / 1.959964
        for k, v in bs.items():
            lg = k.startswith("x_") or k.endswith("_ratio")
            with np.errstate(all="ignore"):
                z = np.log(v) if lg else v; c = np.log(p[k]) if lg else p[k]
            z = z[np.isfinite(z)]
            if len(z) < 100 or not np.isfinite(c):
                continue
            a, b = np.percentile(z, [2.5, 97.5]); a, b = c - (c - a) * f, c + (b - c) * f
            if k not in best or b - a > best[k][1] - best[k][0]:
                best[k] = (a, b)
    return {k: (pt[k], *((np.exp(best[k][0]), np.exp(best[k][1])) if (k.startswith("x_") or k.endswith("_ratio")) else best[k])) if k in best else (pt[k], np.nan, np.nan) for k in pt}


def lev(T):
    """절대 수준(사건 / 대조)."""
    o = {q: (T["e_" + q].mean() * 100, T["c_" + q].mean() * 100) for q in ("hit30", "hit50", "bust15", "bust30", "r", "first", "mfe", "amae")}
    o["pf"] = tuple(T[p + "gain"].sum() / T[p + "loss"].sum() for p in ("e_", "c_")); o["med"] = (T.e_r.median() * 100, np.nan)
    return o


# ───────────── 단계 ─────────────
def do_count(D, S, Q):
    d = D["dates"]; lines = []; n = len(d)
    P = lambda s: (lines.append(s), print(s))
    P(f"후보(하루 중앙) {int(np.median(Q['el'][START:].sum(1)))} · 횡보 상한 폭(하루 중앙) {np.nanmedian([S['box'][i][Q['b5'][i] == 0].max() for i in range(START, n) if Q['el'][i].any()]):.3f}")
    for kind in ("main", "box33", "abs30", "nh120", "vol3", "novol", "nobox", "nhonly"):
        sg = signal(S, Q, kind); ev = dedup(sg); y = pd.Series(d[ev[:, 0]]).str[:4].value_counts().sort_index()
        i = ev[:, 0]; a60 = i <= n - 62; a120 = i <= n - 122; less = d[i] < SEEN
        P(f"{kind:7s} 신호 {int(sg.sum())} · 사건 {len(ev)} · 60일 창 {a60.sum()} · 120일 창 {a120.sum()} · 2023-06 전 {less.sum()} · 코스피 {int(D['kospi'][ev[:, 1]].sum())} · 분기 {len(set(x[:4] + str((int(x[4:6]) - 1) // 3) for x in d[i]))} · 해 {y.to_dict()}")
    (OUT / "counts.txt").write_text("\n".join(lines), encoding="utf-8")


def do_check(D, S, Q):
    rng = np.random.default_rng(SEED); n = len(D["dates"]); bad = 0
    sg = signal(S, Q)
    for i in sorted(rng.choice(np.arange(START + 50, n - 1), 5, replace=False)):     # 절단 불변
        E = {k: (v[:i + 1] if v.ndim == 2 else v) for k, v in D.items()}; E["dates"] = D["dates"][:i + 1]
        E = {k: (v[-420:] if (k in ("C", "V", "O", "H", "L", "dates")) else v) for k, v in E.items()}
        s2 = state(E); el = s2["base"][-1] & (s2["amt"][-1] >= AMT); k = np.flatnonzero(el); b = np.full(el.shape, -1); b[k] = qtile(s2["box"][-1], k, 5)
        sig2 = el & (b == 0) & s2["nh"][-1] & (s2["vr"][-1] >= VMULT); bad += int((sig2 != sg[i]).sum()) + int((el != Q["el"][i]).sum())
    print("절단 불변 불일치", bad)
    for h in (60, 120):                                                              # 경로 지표 반복문 대조(무작위 — 사건과 무관)
        P = paths(D, h); X = metrics(P); C = D["C"]; V = D["V"]; miss = 0; chk = 0
        ii, kk = np.where(Q["el"][:P["last"] + 1]); pick = rng.choice(len(ii), 2500, replace=False)
        for i, k in zip(ii[pick], kk[pick]):
            e = i + 1; w = C[e:e + h + 1, k].copy()
            valid = V[e, k] > 0 and not np.isnan(C[e, k])
            for j in range(1, len(w)):
                if np.isnan(w[j]) and D["dl"][k]:
                    w[j] = w[j - 1]
            if np.isnan(w).any():
                valid = False
            if valid:
                q = C[i:e + h + 1, k]; prev = q[0]
                for x in q[1:]:
                    if not np.isnan(x):
                        if abs(x / prev - 1) > JUMP:
                            valid = False
                        prev = x
                if D["H"][e, k] == D["L"][e, k] and C[e, k] / C[i, k] - 1 >= 0.29:
                    valid = False
            g = X["r"][i, k]; chk += 1
            if not valid:
                miss += int(not np.isnan(g)); continue
            x = w[1:] / w[0] - 1; u = np.flatnonzero(x >= .3 - 1e-9); dd = np.flatnonzero(x <= -.15 + 1e-9)
            fst = float(len(u) > 0 and (len(dd) == 0 or u[0] < dd[0]))
            miss += int(np.isnan(g) or abs(g - (x[-1] - COST)) > 1e-5 or X["hit30"][i, k] != float(x.max() >= .3 - 1e-6) or X["bust15"][i, k] != float(x.min() <= -.15 + 1e-6) or X["first"][i, k] != fst)
        print(f"경로 {h}일 반복문 대조 {chk}건 불일치 {miss}")


def do_placebo(D, S, Q, reps=300):
    """진짜 사건의 (날, 거래대금 칸)만 빌려 그 칸의 다른 종목을 무작위로 뽑는다 → 참값 0 인 가짜 사건."""
    sg = signal(S, Q); ev = dedup(sg); rng = np.random.default_rng(SEED); res = {}
    for h in (60, 120):
        X = metrics(paths(D, h)); T0 = table(ev, X, Q, sg, D); Z = {q: 0 for q in ("d_hit30", "d_hit50", "d_bust15", "d_r", "pf_ratio")}; W = []; pool = []
        for i, k in zip(T0.i, T0.k):
            c = np.flatnonzero(Q["el"][i] & ~sg[i] & ~np.isnan(X["r"][i]) & (Q["q3"][i] == Q["q3"][i, k])); pool.append(c)
        for _ in range(reps):
            pk = [c[rng.integers(len(c))] for c in pool]; T = T0.copy()
            for q in COLS:
                T["e_" + q] = X[q][T0.i.values, pk]
            c = ci(T)
            for q in Z:
                nul = 1.0 if q.endswith("ratio") else 0.0; Z[q] += int(not (c[q][1] <= nul <= c[q][2]))
            W.append((c["d_hit30"][2] - c["d_hit30"][1]) / 2)
        res[h] = dict(n=len(T0), false_alarm={q: v / reps for q, v in Z.items()}, half_width_hit30=float(np.median(W)),
                      control_hit30=float(T0.c_hit30.mean() * 100), control_hit50=float(T0.c_hit50.mean() * 100), control_bust15=float(T0.c_bust15.mean() * 100), wide=float(T0.wide.mean()))
        print(h, json.dumps(res[h], ensure_ascii=False))
    (OUT / "placebo.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


def part(args):
    """(cache, h, 묶음) 하나 — 프로세스 둘이 나눠 돈다(하나에 2GB 가까이 쓴다)."""
    cache, h, which = args; D = load(Path(cache)); S = state(D); Q = cells(D, S); rows = []

    def add(tag, T):
        if len(T) < 20:
            rows.append(dict(tag=tag, h=h, n=len(T))); return
        c = ci(T); l = lev(T); qb = boot(T, "Q")[1]["d_bust15"]
        rows.append(dict(tag=tag, h=h, n=len(T), blocks=T.Q.nunique(), wide=T.wide.mean(), d_bust15_Qlo=float(np.percentile(qb, 2.5)), **{f"{k}{s}": c[k][j] for k in c for j, s in enumerate(("", "_lo", "_hi"))},
                         **{f"{q}_{s}": l[q][j] for q in l for j, s in enumerate(("ev", "ct"))}))

    def one(tag, X, kind="main", ctrl="C1", q=None):
        q = q or Q; sg = signal(S, q, kind); T = table(dedup(sg), X, q, sg, D, ctrl); add(tag, T); return T
    if which == "base":
        P = paths(D, h); X = metrics(P); sg = signal(S, Q); ev = dedup(sg); a = ev[ev[:, 0] <= P["last"]]; x = (a[:, 0], a[:, 1])
        gone = np.isnan(X["r"][x])
        cnt = dict(h=h, 사건=len(ev), 창있음=len(a), 빠짐=int(gone.sum()), 위로35=int((P["xup"][x] & gone).sum()), 아래로35=int((P["xdn"][x] & gone).sum()), 둘다=int((P["xup"][x] & P["xdn"][x] & gone).sum()), 못삼_또는_빈값=int((gone & ~P["xup"][x] & ~P["xdn"][x]).sum()))
        T = one("주 사양 C1(같은 날·같은 거래대금 3분위)", X); T.to_csv(OUT / f"events_h{h}.csv", index=False, encoding="utf-8-sig", float_format="%.6g")
        one("대조 C2(같은 변동성 5분위)", X, ctrl="C2"); one("대조 C3(횡보인데 돌파 아님)", X, ctrl="C3"); TM = one("대조 C1m(C1 ∩ 현재 시장)", X, ctrl="C1m")
        for nm, m in (("앞반(~2020)", T.date < SPLIT), ("뒷반(2021~)", T.date >= SPLIT), ("덜 본 기간(~2023-05)", T.date < SEEN), ("다시 본 기간(2023-06~)", T.date >= SEEN)):
            add(nm, T[m])
        for nm, m in (("코스피", TM.kospi), ("코스닥", ~TM.kospi)):
            add(nm + "(현재 상장 · C1m)", TM[m]); add(nm + " 앞반", TM[m & (TM.date < SPLIT)]); add(nm + " 뒷반", TM[m & (TM.date >= SPLIT)])
        con = sqlite3.connect(f"file:{tenyr.DB}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
        ks = pd.read_sql("SELECT date, close FROM index_daily WHERE series='KOSPI' AND date <= ?", con, params=(CUT,)).set_index("date").close.sort_index(); con.close()
        r20 = T.date.map((ks / ks.shift(20) - 1) * 100)
        add("급락 뒤(코스피 20일 ≤ −5%)", T[r20 <= -5]); add("그 밖(코스피 20일 > −5%)", T[r20 > -5])
        for y, g in T.groupby("year"):
            add("해 " + y, g)
        add("가장 번 10건 뺌", T.drop(T.sort_values("e_r", ascending=False).index[:10]))
        for cst in (0.005, 0.01):
            one(f"비용 {cst * 100:.1f}%", metrics(P, cst))
        return rows, cnt
    if which == "kinds":
        X = metrics(paths(D, h, first=False))
        for kind, nm in (("box33", "횡보 하위 1/3"), ("abs30", "횡보 폭 30% 이하"), ("nh120", "120일 신고가"), ("vol3", "거래량 3배"), ("novol", "거래량 조건 뺌"), ("nobox", "횡보 조건 뺌"), ("nhonly", "신고가만")):
            one(nm, X, kind)
        for fl in (1e9, 3e9):
            one(f"거래대금 {fl / 1e8:.0f}억", X, q=cells(D, S, fl))
    else:
        for nm, kw in (("t+2 진입", dict(delay=2)), ("±35% 창 안 뺌", dict(jump="none")), ("진짜 손실 남김(K57 방식)", dict(jump="real")), ("진짜 손실 + 상폐 −90%", dict(jump="real", dead=0.1))):
            one(nm, metrics(paths(D, h, first=False, **kw)))
    return rows, None


def judge(R):
    """설계서 §6 의 열둘과 읽는 법을 그대로 — 손으로 고르지 않는다."""
    g = lambda tag, h=60: R[(R.tag == tag) & (R.h == h)].iloc[0]
    M, M2 = g("주 사양 C1(같은 날·같은 거래대금 3분위)"), g("주 사양 C1(같은 날·같은 거래대금 3분위)", 120); L = g("덜 본 기간(~2023-05)")
    Y = R[R.tag.str.startswith("해 ") & (R.h == 60) & (R.n >= 20)]; both = lambda *t: all(g(x).d_hit30 > 0 and g(x).pf_ratio > 1 for x in t)
    C = [("1 Hit30_60 차 하단 > 0", M.d_hit30_lo > 0), ("2 덜 본 기간만으로도", L.d_hit30_lo > 0), ("3 배수 ≥ 1.5", M.x_hit30 >= 1.5), ("4 PF_60 비 하단 > 1", M.pf_ratio_lo > 1),
         ("5 Bust15_60 차 하단 ≤ 0", M.d_bust15_lo <= 0), ("6 60일 평균 차 하단 > 0", M.d_r_lo > 0), (f"7 양인 해 {(Y.d_hit30 > 0).sum()}/{len(Y)} ≥ 70%", (Y.d_hit30 > 0).mean() >= 0.7),
         ("8 120일 같은 방향", M2.d_hit50 > 0 and M2.pf_ratio > 1), ("9 거래대금 10억", both("거래대금 10억")),
         ("10 C2·C3 하단 > 0", g("대조 C2(같은 변동성 5분위)").d_hit30_lo > 0 and g("대조 C3(횡보인데 돌파 아님)").d_hit30_lo > 0),
         ("11 앞·뒷반", both("앞반(~2020)", "뒷반(2021~)")), ("12 코스피·코스닥", both("코스피(현재 상장 · C1m)", "코스닥(현재 상장 · C1m)"))]
    ok = [bool(b) for _, b in C]; small = M.x_hit30_hi < 1.5
    lab = "표본 부족" if L.n < 300 or L.blocks < 20 else "후보(탐색)" if all(ok) else "닫음(효과 작음)" if small else "닫음(못 가림 · 같은 자료로 재시도 안 함)" if not (ok[0] and ok[1]) else "못 가름"
    s = "\n".join(f"{'O' if b else 'X'} {t}" for (t, _), b in zip(C, ok)) + f"\n배수 {M.x_hit30:.3f} [{M.x_hit30_lo:.3f}, {M.x_hit30_hi:.3f}] · 기준 5 분기 블록만의 하단 {M.d_bust15_Qlo:+.2f}\n라벨: {lab}"
    print(s); (OUT / "judge.txt").write_text(s, encoding="utf-8")


def do_join(cache):
    from concurrent.futures import ProcessPoolExecutor
    log = OUT / "join_runs.log"; n = log.read_text(encoding="utf-8").count(" spec ") if log.exists() else 0
    with log.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} run {n + 1} spec {hashlib.sha256(SPEC.read_bytes()).hexdigest()[:16]} code {hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16]}\n")
    jobs = [(str(cache), h, w) for w in ("base", "kinds", "adj") for h in (60, 120)]
    with ProcessPoolExecutor(2) as ex:
        res = list(ex.map(part, jobs))
    R = pd.DataFrame([r for x in res for r in x[0]]); cnt = [x[1] for x in res if x[1]]
    R.to_csv(OUT / "results.csv", index=False, encoding="utf-8-sig", float_format="%.5g"); (OUT / "drops.json").write_text(json.dumps(cnt, ensure_ascii=False, indent=1), encoding="utf-8")
    show = ["tag", "h", "n", "hit30_ev", "hit30_ct", "d_hit30", "d_hit30_lo", "d_hit30_hi", "x_hit30", "d_hit50", "d_hit50_lo", "x_hit50", "bust15_ev", "bust15_ct", "d_bust15", "d_bust15_lo", "pf_ratio", "pf_ratio_lo", "asym_ratio", "d_r", "d_r_lo", "d_r_hi"]
    with log.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} run {n + 1} done\n")
    judge(R); print(cnt); print(R[show].round(2).to_string())


def do_flow(D, S, Q):
    """수급 대조(따로) — 종목별 수급이 전 종목에 쌓인 2026-05 중순 뒤 사건만. 표본이 작아 구간·라벨 없음."""
    with (OUT / "join_runs.log").open("a", encoding="utf-8") as g:
        g.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} flow\n")
    con = sqlite3.connect(f"file:{tenyr.REPO / '..' / 'dh-q7m3k-data' / 'ohlcv.db'}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
    f = pd.read_sql("SELECT ticker, date, foreign_net_val f, inst_net_val i FROM daily_flows WHERE date <= ?", con, params=(CUT,)); con.close()
    full = f.groupby("date").size(); d0 = full[full >= 2000].index.min(); N = f.assign(s=f.f + f.i).pivot(index="date", columns="ticker", values="s").reindex(index=D["dates"], columns=D["tick"]).values
    pos = (N[2:] > 0) & (N[1:-1] > 0) & (N[:-2] > 0); pos = np.vstack([np.zeros((2, N.shape[1]), bool), pos]); known = np.vstack([np.zeros((2, N.shape[1]), bool), ~np.isnan(N[2:] + N[1:-1] + N[:-2])])
    X = metrics(paths(D, 60)); out = [f"전 종목 수급 시작 {d0}"]
    for kind in ("main", "box33", "nobox"):
        sg = signal(S, Q, kind); T = table(dedup(sg), X, Q, sg, D); T = T[T.date >= str(d0)]; T = T[known[T.i.values, T.k.values]]; p = pos[T.i.values, T.k.values]
        for nm, g in (("전체", T), ("외인+기관 사흘 연속 순매수", T[p]), ("그 밖", T[~p])):
            out.append(f"{kind} · {nm} · n {len(g)} · 사건일 {g.date.nunique()} ({g.date.min()}~{g.date.max()}) · +30% {g.e_hit30.mean() * 100:.1f} 대 {g.c_hit30.mean() * 100:.1f} · -15% {g.e_bust15.mean() * 100:.1f} 대 {g.c_bust15.mean() * 100:.1f} · 60일 {g.e_r.mean() * 100:+.2f} 대 {g.c_r.mean() * 100:+.2f}")
    print("\n".join(out)); (OUT / "flow_window.txt").write_text("\n".join(out), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("step"); ap.add_argument("--cache", required=True); a = ap.parse_args()
    cache = Path(a.cache); cache.mkdir(parents=True, exist_ok=True); OUT.mkdir(exist_ok=True)
    if a.step == "build":
        build(cache)
    elif a.step == "join":
        do_join(cache)
    else:
        D = load(cache); S = state(D); Q = cells(D, S)
        {"count": do_count, "check": do_check, "placebo": do_placebo, "flow": do_flow}[a.step](D, S, Q)
