# -*- coding: utf-8 -*-
"""P29 깊게 보기 공통부 — 읽기 전용. 사양 정본 = 같은 폴더 PLAN.md.
시세·원 시계열은 batch_research_20261227 의 common/p29 를 불러 쓴다(복사 없음). 중간 자료는 저장소 밖 임시 폴더(--cache)에만 둔다."""
import sys
sys.dont_write_bytecode = True
import json, warnings
from pathlib import Path
from types import SimpleNamespace
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent; SRC = HERE.parent / "batch_research_20261227"
sys.path.insert(0, str(SRC))
import common, p29                                                    # noqa: E402
from common import tenyr                                              # noqa: E402

warnings.filterwarnings("ignore", category=RuntimeWarning)
OUT = HERE / "out"; OUT.mkdir(exist_ok=True)
A0 = "20160501"; NEW_END = "20230831"; SPLIT = "20210101"; STEP = 5; START = 260
HS = (20, 40, 60); NS = (10, 20, 30); FLOORS = (5, 10, 30); MKTS = ("전체", "코스피", "코스닥"); RANKS = ("sue", "sue+저변동"); JUMP = .35
PERIODS = {"전체": (A0, "99999999"), "앞반": (A0, "20201231"), "뒷반": (SPLIT, "99999999"), "새 기간": (A0, NEW_END)}


def pmask(d, name):
    a, b = PERIODS[name]; return (d >= a) & (d <= b)


# ---------------------------------------------------------------- 구간·검정 (격자 위치 g = (i − 260) / 5 · 빈 날은 자리를 비워 둔다)
MAIN = ("월 블록(기준)", "분기 블록", "연도 블록", "Newey-West 20", "비겹침 40일")
EXTRA = ("분기 묶음 t", "연도 묶음 t", "Newey-West 8", "Newey-West 40", "Newey-West 20 fixed-b", "Newey-West 40 fixed-b", "비겹침(시작점 8개 평균)")
_W = {}


def _weights(G, K=2000):
    if G not in _W:
        r = np.random.default_rng(tenyr.SEED); W = np.zeros((K, G), np.float32)
        for k in range(K): W[k] = np.bincount(r.integers(0, G, G), minlength=G)
        _W[G] = W
    return _W[G]


def boot(v, b):
    _, ix = np.unique(b, return_inverse=True); W = _weights(ix.max() + 1); m = (W @ np.bincount(ix, v)) / (W @ np.bincount(ix)); return np.percentile(m, [2.5, 97.5])


def cluster_t(v, b):
    from scipy.stats import t
    _, ix = np.unique(b, return_inverse=True); G = ix.max() + 1; m = v.mean(); u = np.bincount(ix, v - m); se = np.sqrt(G / (G - 1) * (u ** 2).sum()) / len(v); c = t.ppf(.975, G - 1); return m - c * se, m + c * se


def nw_se(v, g, L):
    """Newey-West(Bartlett) 표준오차 — 격자의 실제 간격으로 짝을 짓는다(신호 없는 날은 0 가중)."""
    e = np.zeros(g.max() - g.min() + 1); e[g - g.min()] = v - v.mean(); s = e @ e
    for l in range(1, min(L, len(e) - 1) + 1): s += 2 * (1 - l / (L + 1)) * (e[l:] @ e[:-l])
    return np.sqrt(max(s, 1e-12)) / len(v)


def fixed_b(L, n):
    b = (L + 1) / n; return 1.96 + 2.9694 * b + .4160 * b ** 2 - .5324 * b ** 3          # Kiefer-Vogelsang 2005 Bartlett 양쪽 5%


def nonov(v, g, o):
    from scipy.stats import t
    x = v[(g % 8) == o]; n = len(x)
    if n < 3: return np.nan, np.nan, np.nan
    s = x.std(ddof=1) / np.sqrt(n); c = t.ppf(.975, n - 1); return x.mean() - c * s, x.mean() + c * s, 2 * t.sf(abs(x.mean() / s), n - 1)


def intervals(v, i, d):
    """방법별 95% 구간. v 값 · i 시세판 위치 · d 날짜(YYYYMMDD). '비겹침(시작점 8개 평균)'은 구간 대신 0 을 벗어난 시작점의 비율(아래/위)."""
    v = np.asarray(v, float); g = (np.asarray(i) - START) // STEP; d = np.asarray(d).astype(str); m = v.mean()
    mo = np.array([x[:6] for x in d]); q = np.array([common.quarter(x) for x in d]); y = np.array([x[:4] for x in d]); R = {}
    R["월 블록(기준)"] = boot(v, mo); R["분기 블록"] = boot(v, q); R["연도 블록"] = boot(v, y); R["분기 묶음 t"] = cluster_t(v, q); R["연도 묶음 t"] = cluster_t(v, y)
    for L in (8, 20, 40): s = nw_se(v, g, L); R[f"Newey-West {L}"] = (m - 1.96 * s, m + 1.96 * s)
    for L in (20, 40): s = nw_se(v, g, L); c = fixed_b(L, len(v)); R[f"Newey-West {L} fixed-b"] = (m - c * s, m + c * s)
    a = [nonov(v, g, o) for o in range(8)]; R["비겹침 40일"] = a[0][:2]; R["_시작점"] = a
    return R


def rejects(R):
    """방법별 (하단>0, 상단<0) — 시작점 평균 방법은 비율."""
    r = {k: (float(x[0] > 0), float(x[1] < 0)) for k, x in R.items() if k[0] != "_"}; a = [x for x in R["_시작점"] if x[0] == x[0]]
    r["비겹침(시작점 8개 평균)"] = (float(np.mean([x[0] > 0 for x in a])), float(np.mean([x[1] < 0 for x in a]))); return r


# ---------------------------------------------------------------- 자료판
def growth(M):
    """누적 로그 가격 — 하루 +35% 넘는 상승은 0% 로(깨진 가격), 하락은 그대로. 상폐는 마지막 가격 유지."""
    f = pd.DataFrame(M.C).ffill(); r = (f / f.shift(1) - 1).values; bad = r > JUMP; r = np.where(np.isnan(r) | bad, 0, r); return np.cumsum(np.log1p(np.maximum(r, -.9999)), 0), bad, r


def load_raw(cache):
    M = common.load(cache, extra=("open", "high", "low")); M.date = M.D.astype(str); return M


def pick(score, mask, n):
    """mask 안에서 score 큰 순 n 개의 위치(동점은 앞 종목). 모자라면 None."""
    c = np.flatnonzero(mask)
    return None if len(c) < n else c[np.argsort(-score[c], kind="stable")[:n]]


def pct(x, m):
    """m 안에서의 백분위(작은 값 = 작은 백분위) · 밖은 NaN."""
    o = np.full(len(x), np.nan); o[m] = pd.Series(x[m]).rank(pct=True).values; return o


def panel(cache):
    z = np.load(Path(cache) / "panel.npz", allow_pickle=False); return SimpleNamespace(**{k: z[k] for k in z.files})
