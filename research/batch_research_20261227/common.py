# -*- coding: utf-8 -*-
"""1월 연구 묶음(2026-12-27) 공통부 — 읽기 전용. 사양 정본 = 같은 폴더 SPEC.md.

시세는 `cache.py` 가 ohlcv_10y.db(2026-09-11 까지 · 052670·084440 제외)를 한 번 읽어 저장소 밖 임시 폴더에 둔 행렬을 쓴다.
정리 유니버스·칸·구간 계산은 research/lib/tenyr.py 의 것을 불러 쓴다(복사 없음).
"""
import sqlite3, sys, warnings
from pathlib import Path
from types import SimpleNamespace

import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent; RES = HERE.parent; REPO = RES.parent
sys.path.insert(0, str(RES)); sys.dont_write_bytecode = True
from lib import tenyr  # noqa: E402

warnings.filterwarnings("ignore", message="All-NaN|Mean of empty|Degrees of freedom", category=RuntimeWarning)
END = "20260911"; EQ = RES / "dart_history" / "earnings_q_10y.db"; OUT = HERE / "out"; OUT.mkdir(exist_ok=True)
DATA = REPO.parent / "dh-q7m3k-data"; H = tenyr.H; COST = tenyr.COST; STEP = tenyr.STEP; SPLIT = tenyr.SPLIT


def ro(path):
    con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON"); return con


BROKEN = ("052670", "084440")


def load(cache, extra=(), keep_broken=False):
    """정리 유니버스 행렬. C 종가 · CF 상폐 종목만 마지막 가격 유지 · V 거래량(빈칸 0) · R20 · ks20(%)."""
    z = np.load(Path(cache) / "px10y.npz"); meta = pd.read_pickle(Path(cache) / "meta.pkl").set_index("ticker")
    D, T = z["D"], z["T"]; assert D[-1] == END
    mk = meta.market.reindex(T); nm = meta.name.reindex(T).fillna(""); u = np.array([tenyr._is_universe(t, a, b) for t, a, b in zip(T, mk, nm)])
    if not keep_broken: u &= ~np.isin(T, BROKEN)          # 052670·084440 — 가격이 깨진 종목(재현 관문에서만 넣는다)
    C = z["close"][:, u]; C[~(C > 0)] = np.nan; T = T[u]; vraw = z["volume"][:, u]; cu = pd.DataFrame(C)
    dl = meta.note.reindex(T).fillna("").str.contains("delisted").values; CF = C.copy(); CF[:, dl] = cu.loc[:, dl].ffill().values
    M = SimpleNamespace(D=D, T=T, tix={t: j for j, t in enumerate(T)}, N=len(D), C=C, CF=CF, V=np.nan_to_num(vraw), Vraw=vraw, kospi=(mk[u].values == "KOSPI"), dl=dl,
                        R20=(cu / cu.shift(20) - 1).values, PEN=~(C >= 1000), ks=z["kospi"], kq=z["kosdaq"])
    M.ks20 = (pd.Series(M.ks) / pd.Series(M.ks).shift(20) - 1).values * 100
    M.AMT = (cu * pd.DataFrame(vraw)).rolling(20, min_periods=15).mean().values / 1e8          # 20일 평균 거래대금(억)
    for k in extra:
        M.__dict__[k] = z[k][:, u]
    return M


def exit_px(M, x, e, alt=False):
    """만기일 x 의 파는 값. alt = 만기일에 거래정지면 다시 거래된 첫날 종가(9/11 까지), 끝까지 정지면 산 값의 10%(−90%). 상폐로 시세가 끝난 종목은 마지막 가격 그대로."""
    p = M.CF[x].copy()
    if alt:
        for j in np.where((M.V[x] == 0) & ~np.isnan(M.C[x]))[0]:
            w = np.where(M.V[x:, j] > 0)[0]; p[j] = M.C[x + w[0], j] if len(w) else e[j] * .1
    return p


def moves(M):
    """직전에 있던 종가 대비 하루 변동이 35% 를 넘은 날의 누적 개수: 양쪽 · 위 · 아래 · 아래(바로 앞 거래일에 거래가 있었고 상폐 종목도 아님 — 미수정 분할 의심)."""
    with np.errstate(invalid="ignore"): c = np.nan_to_num(M.C / pd.DataFrame(M.C).ffill().shift(1).values - 1)
    cs = lambda x: np.vstack([np.zeros((1, x.shape[1]), np.int32), np.cumsum(x, 0, dtype=np.int32)]); pv = np.vstack([np.zeros((1, c.shape[1]), bool), M.V[:-1] > 0]); return SimpleNamespace(two=cs(np.abs(c) > .35), up=cs(c > .35), dn=cs(c < -.35), sus=cs((c < -.35) & pv & ~M.dl))


def bad_rows(m, i, h):
    """거르기: 재료 구간 [i−20, i+1] 양쪽 35% · 보유 구간 [i+2, i+1+h] 위로 35%."""
    return ((m.two[i + 2] - m.two[i - 20]) > 0) | ((m.up[i + 2 + h] - m.up[i + 2]) > 0)


def cell(x):
    return tenyr.CELL4.get(tenyr.cell6(x))


def ci(v, b, seed=tenyr.SEED):
    """블록 부트스트랩 95% 구간 — 부를 때마다 씨앗을 다시 맞춘다(부르는 순서와 무관하게 재현)."""
    tenyr.reset_rng(seed); return tenyr.block_ci(v, b)


def quarter(d):
    return d[:4] + "Q" + str((int(d[4:6]) + 2) // 3)


def line(v, day, lab="", nd=2):
    """평균 · 월 블록 구간 · 분기 블록 구간 · n."""
    v = np.asarray(v, float); day = np.asarray(day); g = ~np.isnan(v); v, day = v[g], day[g]
    if len(v) == 0:
        return dict(label=lab, n=0, mean=np.nan, lo=np.nan, hi=np.nan, qlo=np.nan, qhi=np.nan, months=0)
    m = np.array([d[:6] for d in day]); q = np.array([quarter(d) for d in day]); a, b = ci(v, m); c, d_ = ci(v, q)
    return dict(label=lab, n=len(v), mean=float(v.mean()), lo=a, hi=b, qlo=c, qhi=d_, months=len(np.unique(m)))


def show(r):
    return f"{r['label']}: {r['mean']:+.2f} [{r['lo']:+.2f}, {r['hi']:+.2f}] (분기 블록 [{r['qlo']:+.2f}, {r['qhi']:+.2f}]) · n {r['n']} · {r['months']}달"


def years(v, day):
    s = pd.Series(np.asarray(v, float)).groupby([d[:4] for d in day]).agg(["mean", "size"]); return {y: (round(float(r["mean"]), 2), int(r["size"])) for y, r in s.iterrows()}


def earnings(M, kind="rcept_dt", where=""):
    """earnings_q_10y → 시세판에 있는 종목만 + pos(아는 첫 거래일 = 접수일 이후 첫 거래일의 다음 칸 — three_goals extra.py 와 같은 식)."""
    con = ro(EQ); E = pd.read_sql("SELECT ticker, year, reprt, reprt_ord, rcept_dt, avail_dt, strict_pit, q_op, q_op_prev, equity, dx_amend_dt FROM earnings_q_10y " + where + " ORDER BY ticker, year, reprt_ord", con); con.close()
    E["known"] = E[kind]; E = E[E.ticker.isin(M.tix) & (E.known >= M.D[0])].copy(); E["j"] = E.ticker.map(M.tix); E["pos"] = np.searchsorted(M.D, E.known.values.astype("U8"), side="left") + 1
    return E[E.pos < M.N]
