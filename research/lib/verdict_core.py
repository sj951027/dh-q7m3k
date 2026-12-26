# -*- coding: utf-8 -*-
"""verdict_core.py — 판정 도구들이 복사해 쓰던 계산을 한 곳으로 (2026-12-26 · DECISIONS_PENDING §14 '판정 스크립트 일반화' 초안의 계산부)

게이트·앵커·중복 제거·점프 상한·최소 조건은 **leaderboard.py 의 함수와 상수를 불러 쓴다**(복사하지 않는다). 대형의 라벨은 large_verdict.py 의 함수를 쓴다.
여기 있는 것: 앵커별 순위 상관(시장별 평균 · 전 유니버스) · 구간(날짜 iid · 주블록 · 보정) · 짝 차이 · 하루 뺀 값 · 규약 §2 라벨 · 각주 ④ 참고값 · 바구니 차.
난수 순서까지 옛 도구와 같다(같은 입력이면 끝자리까지 같다) — 0-diff 는 `tests/test_common_zero_diff.py`, 규칙은 `tests/test_verdict_core.py`.
값을 화면에 찍는 일은 하지 않는다 — 값을 낼지 말지는 부르는 쪽(`research/verdict_common_20261226.py`)의 관문이 정한다.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
import leaderboard as lb                                                  # noqa: E402  (함수·상수만 — main 은 부르지 않는다)

from . import fwd_window as fw                                            # noqa: E402
from .verdict_util import cap_quintiles, strata_perm                      # noqa: E402

BOOT, SEED, PERM_SEED = 4000, 7, 20261012       # VERDICT_RULES §1 · 각주 ④ (대형은 부르는 쪽이 lb.BOOT=2,000 을 준다 — D44)
GOAL, WEEK_MIN = 40, 0.60
LABEL_ORDER = ["역작동(유의)", "역작동(유의 아님)", "노이즈", "기움", "유의"]      # 낮음 → 높음


class Ctx:
    """시세 한 벌 + 게이트. close = 날짜(글자)×종목 종가(이미 --asof 로 자른 것) · excl = 게이트로 뺀 run."""

    def __init__(self, close, excl=()):
        self.close = close; self.dates = [str(d) for d in close.index]; self.N = len(self.dates)
        self.didx = {d: i for i, d in enumerate(self.dates)}; self.excl = set(excl); self.chg = fw.abs_change(close); self._fwd = {}

    def at(self, rid):
        return lb.anchor(str(rid), self.didx)

    def fwd(self, t, h):
        """DB 종가 수익(점프 상한 적용). 같은 (앵커, h) 는 한 번만 계산한다."""
        if (t, h) not in self._fwd:
            self._fwd[(t, h)] = fw.jump_ret(self.close, self.chg, t, h, lb.ENTRY_LAG, lb.JUMP_CAP)
        return self._fwd[(t, h)]

    def closed(self, rid, h):
        t = self.at(rid); return t is not None and t + lb.ENTRY_LAG + h < self.N

    def n_closed(self, rids, h):
        return sum(self.closed(r, h) for r in rids)


def valid_anchors(s, ctx, start):
    """유효 앵커(run_id 집합) — 창 시작 뒤 · 게이트 통과 · 같은 거래일 중복 제거. s = 한 모델의 점수 행."""
    return lb.dedupe_by_anchor(s, ctx.didx, ctx.excl, reg=start)


def weekly_first(rids, ctx):
    """ISO 주마다 첫 앵커 하나(대형 — 앵커가 속한 거래일의 주)."""
    out = {}
    for r in sorted(rids):
        out.setdefault(pd.Timestamp(ctx.dates[ctx.at(r)]).isocalendar()[:2], r)
    return set(out.values())


def nonoverlap(rids, ctx, h):
    """앞에서 고른 앵커와 h 거래일 이상 떨어진 것만 차례로."""
    out, last = [], None
    for r in sorted(rids, key=lambda z: (ctx.at(z), z)):
        if last is None or ctx.at(r) - last >= h:
            out.append(r); last = ctx.at(r)
    return out


def anchor_ic(s, rids, ctx, h, fwd_fn=None, gate_fn=None, restrict=None):
    """앵커별 순위 상관. s(run_id, market, ticker, score) · rids = 쓸 앵커.
    반환 dict: mkt(시장별 상관의 평균) · pooled(시장 구분 없는 순위 — 그 run 의 모든 시장[둘 이상]이 최소 조건을 채운 앵커만) · by{시장: Series} ·
              n{run: 쓴 종목 수} · no_table(시세표에 없는 칸) · no_ret(시세표엔 있는데 수익이 없는 칸).
    fwd_fn(t, h) = 수익(기본 ctx.fwd). gate_fn 을 주면 표본과 최소 조건은 그 수익으로 정하고 상관만 fwd_fn 으로 낸다(두 종가에 같은 표본 — D74·D92).
    restrict = {run: 종목 집합} — 같은 종목 교집합 감도."""
    fwd_fn = fwd_fn or ctx.fwd; use = set(rids) - ctx.excl; cols = ctx.close.columns
    mkt, pool, by, nn = {}, {}, {}, {}; no_table = no_ret = 0
    for rid, g in s.groupby("run_id"):
        rid = str(rid)
        if rid not in use or not ctx.closed(rid, h):
            continue
        t = ctx.at(rid); f = fwd_fn(t, h); gate = f if gate_fn is None else gate_fn(t, h)
        if restrict is not None:
            g = g[g.ticker.isin(restrict.get(rid, set()))]
        ics, parts, n_mk, used = [], [], 0, 0
        for mk, gm in g.groupby("market"):
            n_mk += 1
            sc = gm.set_index("ticker")["score"].astype(float); sc.index = sc.index.astype(str)
            b = gate.reindex(sc.index); m = sc.notna() & b.notna(); inn = sc.index.isin(cols)
            no_table += int((~inn).sum()); no_ret += int(b[inn].isna().sum())
            if m.sum() < lb.MIN_GROUP or sc[m].nunique() < 3 or b[m].nunique() < 3:
                continue
            r = b[m] if gate_fn is None else f.reindex(sc.index)[m]
            if r.isna().any():
                raise AssertionError(f"두 종가의 표본이 다르다: run {rid} h{h} {mk}")
            c = float(np.corrcoef(sc[m].rank(), r.rank())[0, 1])
            ics.append(c); parts.append((sc[m], r)); used += int(m.sum()); by.setdefault(str(mk).lower(), {})[rid] = c
        if ics:
            mkt[rid] = float(np.mean(ics)); nn[rid] = used
        if n_mk >= 2 and len(parts) == n_mk:
            S, R = pd.concat([p[0] for p in parts]), pd.concat([p[1] for p in parts]); pool[rid] = float(np.corrcoef(S.rank(), R.rank())[0, 1])
    sr = lambda d: pd.Series(d, dtype=float).sort_index()
    return dict(mkt=sr(mkt), pooled=sr(pool), by={k: sr(v) for k, v in by.items()}, n=nn, no_table=no_table, no_ret=no_ret)


# ── 구간 ─────────────────────────────────────────────────────────────────
def boot_ci(a, lo=2.5, hi=97.5, seed=SEED, boot=BOOT):
    """앵커 값의 iid 부트스트랩 구간. 빈 표본이면 None."""
    a = np.asarray(a, float)
    if len(a) == 0:
        return None
    rng = np.random.default_rng(seed); b = [rng.choice(a, len(a)).mean() for _ in range(boot)]
    return float(np.percentile(b, lo)), float(np.percentile(b, hi))


def week_key(days):
    """월~일 달력 주의 이름표(그 주 월요일)."""
    d = pd.to_datetime(pd.Series([str(x) for x in days]), format="%Y%m%d"); return (d - pd.to_timedelta(d.dt.weekday, unit="D")).dt.strftime("%Y%m%d").to_numpy()


def week_block_ci(a, weeks, lo=2.5, hi=97.5, seed=SEED, boot=BOOT, min_blocks=2):
    """주를 통째로 다시 뽑은 구간 → (하단, 상단, 주 수). 주가 min_blocks 미만이면 None(구간이 뜻이 없다)."""
    a, weeks = np.asarray(a, float), np.asarray(weeks); bl = [a[weeks == w] for w in sorted(set(weeks))]
    if len(bl) < min_blocks:
        return None
    rng = np.random.default_rng(seed)
    m = [np.concatenate([bl[i] for i in rng.integers(0, len(bl), len(bl))]).mean() for _ in range(boot)]
    return float(np.percentile(m, lo)), float(np.percentile(m, hi)), len(bl)


def weekly_mean(a, weeks):
    return pd.Series(np.asarray(a, float)).groupby(np.asarray(weeks)).mean()


def tail(dn):
    """분모 dn 의 보정 구간 분위(아래, 위) — (1 − 0.05/분모) 양측."""
    a = 0.05 / dn; return 100 * a / 2, 100 * (1 - a / 2)


def summary(sr, denoms=(), boot=BOOT, weeks=None):
    """앵커 값(Series — 색인 run_id) → n·평균·구간들. 표본이 없으면 None. weeks 를 안 주면 run_id 날짜의 주."""
    if len(sr) == 0:
        return None
    v = np.asarray(sr, float); wk = week_key(sr.index) if weeks is None else np.asarray(weeks); w = weekly_mean(v, wk)
    out = dict(n=len(v), mean=float(sr.mean()), median=float(np.median(v)), pos=float((v > 0).mean()), ci=boot_ci(v, boot=boot), wpos=float((w > 0).mean()), nw=len(w),
               wb=week_block_ci(v, wk, boot=boot), bonf={}, wb_bonf={})
    for dn in denoms:
        lo, hi = tail(dn); out["bonf"][dn] = boot_ci(v, lo, hi, boot=boot); out["wb_bonf"][dn] = week_block_ci(v, wk, lo, hi, boot=boot)
    return out


def paired(a, b, min_n=3):
    """같은 앵커의 차(a − b). 공통 앵커가 min_n 미만이면 빈 Series."""
    cm = a.index.intersection(b.index); d = pd.Series((a[cm] - b[cm]).values, index=cm, dtype=float)
    return d if len(cm) >= min_n else d.iloc[0:0]


def drop_reason(d, h, valid, ctx):
    """그 run 을 h 에서 뺄 수 있나 → None(뺀다) 또는 '계산 대상 없음'의 까닭. 앵커를 고른 **뒤에** 뺀다 — 먼저 빼면 다음 날이 대신 뽑힌다."""
    if d not in valid:
        return "쓰는 앵커가 아니다"
    end = ctx.at(d) + lb.ENTRY_LAG + h
    return None if end < ctx.N else f"그 창이 아직 안 닫혔다(앞으로 {end - ctx.N + 1}거래일 뒤)"


# ── 라벨 ─────────────────────────────────────────────────────────────────
def label_rules(s, denoms, rep=None, pair=None, need_rep=False, need_pair=False, near=True):
    """VERDICT_RULES §2 — 위에서부터 첫 번째로 맞는 것 → (라벨, 미달 항목). s·rep·pair = summary() 결과(주지표 · 재현 지평 · 짝 차이).
    보정은 준 분모 **모두**에서 맞아야 한다(갈리면 보수적인 쪽). near = 'IC > +0.03 이고 하단 > −0.02' 의 기움 — 순위 상관 지표에만(수익 차 지표는 끈다)."""
    if s is None:
        return "판정불가", ["완결 표본 없음"]
    lo, hi = s["ci"]; wb = s["wb"]
    if hi < 0:
        if wb is not None and wb[1] < 0 and all(s["bonf"][d][1] < 0 for d in denoms):
            return "역작동(유의)", []
        if wb is None and all(s["bonf"][d][1] < 0 for d in denoms):
            return "노이즈", ["날짜·보정 상단 < 0 이나 주블록 산출 불가(보수적으로 노이즈)"]
        return "역작동(유의 아님)", ["보정 또는 주블록 구간이 0 을 걸침"]
    if lo > 0:
        miss = [] if s["wpos"] >= WEEK_MIN else ["주별 양 60% 미만"]
        miss += [f"보정(분모 {d}) 하단 ≤ 0" for d in denoms if not s["bonf"][d][0] > 0]
        if need_rep and not (rep is not None and rep["ci"][0] > 0): miss.append("재현 지평 하단 ≤ 0")
        if need_pair and not (pair is not None and pair["ci"][0] > 0): miss.append("짝 차이 하단 ≤ 0")
        if wb is None: miss.append("주블록 산출 불가")
        elif not wb[0] > 0: miss.append("주블록이 0 을 걸침")
        return ("기움", miss) if miss else ("유의", [])
    if near and s["mean"] > 0.03 and lo > -0.02:
        return "기움", ["날짜 구간이 0 을 걸침(IC > +0.03 · 하단 > −0.02)"]
    return "노이즈", ["날짜 구간이 0 을 걸침"]


def lowest(labels):
    """가장 낮은 라벨. 순서 밖 라벨(대기·판정불가)이 하나라도 있으면 그것."""
    labels = list(labels); out = [x for x in labels if x not in LABEL_ORDER]
    return out[0] if out else min(labels, key=LABEL_ORDER.index)


# ── 각주 ④ 참고값 ────────────────────────────────────────────────────────
def persistence(s, rids, min_n=8):
    """이웃한 두 앵커의 점수 순위 상관 평균, 하루 뒤 같은 종목 비율 평균, 쌍 수."""
    rs = sorted(rids); g = {r: d.set_index("ticker").score for r, d in s[s.run_id.isin(rs)].groupby("run_id")}; rho, same = [], []
    for a, b in zip(rs[:-1], rs[1:]):
        cm = g[a].index.intersection(g[b].index)
        if len(cm) >= min_n:
            rho.append(g[a][cm].rank().corr(g[b][cm].rank())); same.append(len(cm) / max(len(g[a]), 1))
    return (float(np.mean(rho)), float(np.mean(same)), len(rho)) if rho else (np.nan, np.nan, 0)


def shuffle_maps(names, n, seed=PERM_SEED, cap=None):
    """자리바꿈 n 번의 {종목: 종목'}. names = {시장: 정렬된 종목 목록}(순서대로 섞는다). cap 을 주면 같은 시장 × 시총 5분위 안에서만(결측은 6번째 층)."""
    rng = np.random.default_rng(seed); st = None if cap is None else {m: cap_quintiles(v, cap).reindex(v).to_numpy() for m, v in names.items()}
    for _ in range(n):
        mp = {}
        for m, v in names.items():
            mp.update(dict(zip(v, rng.permutation(v))) if cap is None else strata_perm(v, st[m], rng))
        yield mp


# ── 바구니 차(v32a 의 D20 꼴) ────────────────────────────────────────────
def basket_diff(R, done, rids, baskets, col, models, markets=("kospi", "kosdaq")):
    """앵커별 (앞 모델 바구니 − 뒤 모델 바구니) 동일가중 수익 차(%p) — 체결분만 평균, 두 시장 모두 나와야 값(두 시장 평균). baskets{(run, 시장, 모델): [종목]}."""
    def mean(i, tk):
        v = R[i, [col[k] for k in tk if k in col]]; v = v[np.isfinite(v)]; return float(v.mean()) if len(v) else np.nan
    out = {}
    for i, r in enumerate(rids):
        if not done[i]:
            continue
        d = [mean(i, baskets.get((r, m, models[0]), [])) - mean(i, baskets.get((r, m, models[1]), [])) for m in markets]
        if np.isfinite(d).all():
            out[r] = float(np.mean(d))
    return pd.Series(out, dtype=float)
