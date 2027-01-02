# -*- coding: utf-8 -*-
"""perm_check.py — 자리바꿈(종목 이름표 뒤섞기) 검정기 + '유의' 보조 관문 (시제품 2027-01-02)

지위: 다음 신규 사전등록부터 쓸 초안. 지금 있는 사전등록·판정에는 쓰지 않는다. DB·운영 코드를 읽지 않는다.

묻는 것: "점수와 수익이 무관했어도 이 창에서 이만한 순위 상관이 나왔을까?"
못 묻는 것: "그 장세에서만 맞은 것은 아닌가?" — 그것은 trial_budget.py(필요 창 수)와 window_summary.py(창 합산)의 몫이다.

방법: 창 안에 나온 종목을 같은 시장 안에서 1:1 로 뒤섞되 모든 앵커에 같은 짝을 쓴다. 점수의 지속성과 수익의 겹침은 그대로 남고
점수↔수익의 짝만 끊긴다(VERDICT_NOTE_20261011_power 각주 ④ 와 같은 방법 · 횟수만 2,000 → 10,000).

쓰는 법
  python -X utf8 perm_check.py --demo
  python -X utf8 perm_check.py --csv panel.csv --label 유의 --denom 8
  panel.csv 열: anchor(YYYYMMDD), market, ticker, score, ret [, score_b] [, stratum]
    ⚠ 행은 '창 안에 한 번이라도 나온 종목 × 모든 앵커'를 다 채운다 — 그날 목록에 없던 종목도 score 만 비우고 ret 은 넣는다.
      점수가 있는 행만 넣으면 섞은 점수가 빈 수익에 붙어 p 가 커진다(그런 입력이면 관문이 거부한다).
    ret = 판정과 같은 수익(점프컷·미완결은 빈칸으로). score_b 를 주면 짝 차이(점수 − score_b)를 본다. stratum = 이 층 안에서만 섞는다(시총 5분위 감도).
"""
import argparse
import json
import sys
import zlib
from dataclasses import dataclass, field

import numpy as np
from scipy.stats import beta, rankdata

PERM_SEED = 20261012          # 각주 ④ 와 같은 시드
MIN_REPS = 10_000             # 관문으로 쓰려면 최소 이만큼
BOOT, BOOT_SEED = 4_000, 7    # VERDICT_RULES §1
MIN_PAIRS, MIN_UNIQUE = 8, 3  # 시장별 최소 조건(판정 도구 공통)
WEEK_MIN = 0.60
MIN_PAIR_RATIO = 0.90         # 섞은 뒤 남는 (점수, 수익) 쌍이 실제의 이만큼은 돼야 한다
LABELS = ("유의", "기움", "노이즈", "역작동(유의 아님)", "역작동(유의)", "판정불가")   # VERDICT_RULES §2
TIE = 1e-12                   # 같은 값으로 볼 오차(실제 배치와 같은 뒤섞음이 나왔을 때)


# ── 입력 ─────────────────────────────────────────────────────────────────
@dataclass
class Panel:
    """한 시장. score·ret = 앵커 × 종목(없으면 NaN)."""
    market: str
    tickers: list
    score: np.ndarray
    ret: np.ndarray
    score_b: np.ndarray = None
    strata: np.ndarray = None

    def __post_init__(self):
        self.tickers = [str(t) for t in self.tickers]
        n = len(self.tickers)
        if len(set(self.tickers)) != n:
            raise ValueError(f"{self.market}: 종목이 겹친다")
        for name in ("score", "ret", "score_b"):
            a = getattr(self, name)
            if a is None:
                continue
            a = np.asarray(a, float)
            if a.ndim != 2 or a.shape[1] != n:
                raise ValueError(f"{self.market}: {name} 모양이 앵커×종목이 아니다 {a.shape}")
            if np.isinf(a).any():
                raise ValueError(f"{self.market}: {name} 에 무한대가 있다")
            setattr(self, name, a)
        if self.score.shape != self.ret.shape or (self.score_b is not None and self.score_b.shape != self.score.shape):
            raise ValueError(f"{self.market}: 점수와 수익의 모양이 다르다")
        if self.strata is not None:
            self.strata = np.asarray([str(x) for x in self.strata])
            if len(self.strata) != n:
                raise ValueError(f"{self.market}: 층 수가 종목 수와 다르다")
        # 종목 순서가 달라도 같은 답이 나오게 이름순으로 세운다
        o = np.argsort(np.array(self.tickers))
        self.tickers = [self.tickers[i] for i in o]
        self.score, self.ret = self.score[:, o], self.ret[:, o]
        if self.score_b is not None:
            self.score_b = self.score_b[:, o]
        if self.strata is not None:
            self.strata = self.strata[o]


@dataclass
class WindowData:
    anchors: list
    panels: list

    def __post_init__(self):
        self.anchors = [str(a) for a in self.anchors]
        if not self.panels or not self.anchors:
            raise ValueError("빈 입력")
        if len(set(self.anchors)) != len(self.anchors):
            raise ValueError("앵커가 겹친다")
        if len({p.market for p in self.panels}) != len(self.panels):
            raise ValueError("시장이 겹친다")
        if len({p.score_b is None for p in self.panels}) != 1:
            raise ValueError("짝 점수는 모든 시장에 있거나 모두 없어야 한다")
        for p in self.panels:
            if p.score.shape[0] != len(self.anchors):
                raise ValueError(f"{p.market}: 앵커 수가 다르다")


def from_frame(df):
    """긴 표 → WindowData. 같은 (앵커, 시장, 종목) 두 줄이면 오류."""
    need = {"anchor", "market", "ticker", "score", "ret"}
    if not need <= set(df.columns):
        raise ValueError(f"열이 모자란다: {sorted(need - set(df.columns))}")
    df = df.copy()
    for c in ("anchor", "market", "ticker"):
        if df[c].isna().any():
            raise ValueError(f"{c} 에 빈칸이 있다")
        df[c] = df[c].astype(str)
    if df.duplicated(["anchor", "market", "ticker"]).any():
        raise ValueError("같은 (앵커, 시장, 종목)이 두 번 나온다")
    anchors = sorted(df.anchor.unique())
    panels = []
    for mk, g in df.groupby("market"):
        names = sorted(g.ticker.unique())
        grid = lambda c: g.pivot(index="anchor", columns="ticker", values=c).reindex(index=anchors, columns=names).to_numpy(float)
        st = None
        if "stratum" in g:
            s = g.assign(stratum=g.stratum.astype(object).where(g.stratum.notna(), "결측").astype(str)).groupby("ticker").stratum
            if (s.nunique() > 1).any():
                raise ValueError(f"{mk}: 한 종목의 층이 창 안에서 바뀐다(종목마다 하나로 고정해야 한다)")
            st = s.first().reindex(names).to_numpy()
        panels.append(Panel(mk, names, grid("score"), grid("ret"), grid("score_b") if "score_b" in g else None, st))
    return WindowData(anchors, panels)


# ── 순위 상관 ────────────────────────────────────────────────────────────
def spearman_rows(x, y):
    """행마다 순위 상관. 둘 다 있는 종목만 남기고 다시 순위를 매긴다(같은 값은 평균 순위). 최소 조건 미달이면 NaN."""
    ok = np.isfinite(x) & np.isfinite(y)
    n = ok.sum(1)
    a, b = np.where(ok, x, np.inf), np.where(ok, y, np.inf)
    mid = (n[:, None] + 1) / 2
    ra = np.where(ok, rankdata(a, axis=1) - mid, 0.0)
    rb = np.where(ok, rankdata(b, axis=1) - mid, 0.0)
    den = np.sqrt((ra ** 2).sum(1) * (rb ** 2).sum(1))
    out = np.divide((ra * rb).sum(1), den, out=np.full(len(n), np.nan), where=den > 0)
    out[(n < MIN_PAIRS) | (_nunique(a) < MIN_UNIQUE) | (_nunique(b) < MIN_UNIQUE)] = np.nan
    return out


def _nunique(a):
    s = np.sort(a, axis=1)
    f = np.isfinite(s)
    return f[:, 0].astype(int) + (f[:, 1:] & (s[:, 1:] != s[:, :-1])).sum(1)


def _nanmean(a, axis):
    f = np.isfinite(a)
    n = f.sum(axis)
    return np.divide(np.where(f, a, 0).sum(axis), n, out=np.full(n.shape, np.nan), where=n > 0)


def anchor_ic(data, which="score"):
    """앵커별 순위 상관 = 시장별 순위 상관의 평균."""
    return _nanmean(np.array([spearman_rows(getattr(p, which), p.ret) for p in data.panels]), 0)


def observed(data):
    ic = anchor_ic(data)
    return ic if data.panels[0].score_b is None else ic - anchor_ic(data, "score_b")


# ── 뒤섞기 ───────────────────────────────────────────────────────────────
def make_maps(panel, reps, seed=PERM_SEED):
    """maps[r, i] = i 번째 종목의 점수에 붙일 수익의 종목. 시장·층마다 따로 시드를 갈라 시장 순서·묶음 크기와 무관하고,
    횟수를 늘리면 앞부분은 그대로 이어진다(10,000회의 앞 2,000개 = 2,000회)."""
    size = len(panel.tickers)
    maps = np.tile(np.arange(size, dtype=np.int32), (reps, 1))
    st = np.zeros(size, int) if panel.strata is None else np.unique(panel.strata, return_inverse=True)[1]
    for k in np.unique(st):
        ids = np.flatnonzero(st == k)
        rng = np.random.default_rng(np.random.SeedSequence([seed, zlib.crc32(panel.market.encode("utf-8")), int(k)]))
        maps[:, ids] = rng.permuted(np.tile(ids.astype(np.int32), (reps, 1)), axis=1)
    return maps


def _complete(data):
    """빈칸이 없고 최소 조건이 늘 맞으면 순위를 한 번만 매겨도 된다."""
    for p in data.panels:
        arrs = [p.score, p.ret] + ([] if p.score_b is None else [p.score_b])
        if p.score.shape[1] < MIN_PAIRS or any((not np.isfinite(a).all()) or (_nunique(a) < MIN_UNIQUE).any() for a in arrs):
            return False
    return True


def _unit_ranks(a):
    r = rankdata(a, axis=1) - (a.shape[1] + 1) / 2
    return r / np.sqrt((r ** 2).sum(1, keepdims=True))


def permuted_pooled(data, reps, seed=PERM_SEED):
    """합산 평균의 뒤섞은 분포만(빈칸 없는 자료 전용 · 빠름). 시뮬레이션용 — permuted_anchor_ic 의 평균과 같다."""
    if not _complete(data):
        raise ValueError("빈칸이 있는 자료는 permuted_anchor_ic 를 쓴다")
    out = np.zeros(reps)
    w = 1 / (len(data.panels) * len(data.anchors))
    for p in data.panels:
        s = _unit_ranks(p.score) - (0 if p.score_b is None else _unit_ranks(p.score_b))
        m = s.T @ _unit_ranks(p.ret)                      # m[i, j] = i 의 점수에 j 의 수익을 붙였을 때의 몫
        out += w * m[np.arange(m.shape[0]), make_maps(p, reps, seed)].sum(1)
    return out


def permuted_anchor_ic(data, reps, seed=PERM_SEED, chunk=500):
    """(횟수 × 앵커) 뒤섞은 앵커별 값 · 제자리에 남은 종목 비율 · 섞은 뒤 남은 쌍 ÷ 실제 쌍."""
    na, pair = len(data.anchors), data.panels[0].score_b is not None
    fast = _complete(data)
    sums = np.zeros((2, reps, na))
    cnt = np.zeros((2, reps, na), np.int16)
    fixed = total = kept = real = 0
    for p in data.panels:
        maps = make_maps(p, reps, seed)
        fixed += (maps == np.arange(maps.shape[1])).mean(0).sum()
        total += maps.shape[1]
        for k, sc in enumerate([p.score, p.score_b] if pair else [p.score]):
            if fast:
                us, ur = _unit_ranks(sc), _unit_ranks(p.ret)
            real += int((np.isfinite(sc) & np.isfinite(p.ret)).sum())
            kept += reps * int((np.isfinite(sc) & np.isfinite(p.ret)).sum()) if fast else 0
            for t in range(na):
                if not fast:
                    use = np.flatnonzero(np.isfinite(sc[t]))
                    if len(use) < MIN_PAIRS:
                        continue
                for lo in range(0, reps, chunk):
                    mp = maps[lo:lo + chunk]
                    if fast:
                        v = ur[t][mp] @ us[t]
                    else:
                        r = p.ret[t][mp[:, use]]
                        v = spearman_rows(np.broadcast_to(sc[t, use], r.shape), r)
                        kept += int(np.isfinite(r).sum())
                    ok = np.isfinite(v)
                    sums[k, lo:lo + chunk, t] += np.where(ok, v, 0)
                    cnt[k, lo:lo + chunk, t] += ok
    ic = np.divide(sums, cnt, out=np.full(sums.shape, np.nan), where=cnt > 0)
    return (ic[0] - ic[1] if pair else ic[0]), fixed / total, kept / (reps * real) if real else 1.0


def tail_stats(obs, dist):
    """실제 값 하나와 뒤섞은 분포 → 백분위(같은 값은 반) · 위/아래 한쪽 p. 계산 못 한 뒤섞음은 p 에서 불리한 쪽(넘은 것)으로 센다."""
    b = len(dist)
    if not np.isfinite(obs):
        return dict(percentile=None, p_upper=None, p_lower=None, n_ge=None, n_le=None)
    f = np.isfinite(dist)
    bad = int((~f).sum())
    d = dist[f]
    ge, le = int((d >= obs - TIE).sum()), int((d <= obs + TIE).sum())
    eq = ge + le - len(d)
    pct = None if not len(d) else 100 * (le - eq / 2) / len(d)
    return dict(percentile=pct, p_upper=(1 + ge + bad) / (b + 1), p_lower=(1 + le + bad) / (b + 1), n_ge=ge + bad, n_le=le + bad)


def mc_interval(k, n, level=0.95):
    """횟수가 유한해서 생기는 p 의 흔들림(Clopper–Pearson)."""
    a = (1 - level) / 2
    return (0.0 if k == 0 else float(beta.ppf(a, k, n - k + 1))), (1.0 if k == n else float(beta.ppf(1 - a, k + 1, n - k)))


@dataclass
class PermResult:
    reps: int
    seed: int
    n_anchors: int              # 값이 나온 앵커
    n_empty: int                # 값이 없는 앵커(미완결·표본 부족)
    mean: float
    percentile: float
    p_upper: float
    p_lower: float
    mc_ci: tuple                # p_upper 의 계산 오차 구간
    null_q: tuple               # 뒤섞은 평균의 2.5·50·97.5 백분위
    fixed_share: float          # 제자리에 남은 종목 비율(층이 너무 잘면 커진다)
    pair_ratio: float           # 섞은 뒤 남은 쌍 ÷ 실제 쌍(1 근처여야 한다)
    n_failed: int               # 합산 값을 못 낸 뒤섞음 수
    pair: bool
    stratified: bool
    per_anchor: list = field(repr=False, default_factory=list)


def permutation_test(data, reps=MIN_REPS, seed=PERM_SEED, chunk=500):
    """단면 앵커별 + 합산. 앵커별 p 는 서로 독립이 아니다 — 몇 개가 통과했는지 세어 근거로 쓰지 않는다."""
    if reps < 1:
        raise ValueError("횟수는 1 이상")
    obs = observed(data)
    use = np.isfinite(obs)                                 # 실제 값이 있는 앵커만(뒤섞은 쪽도 같은 앵커)
    dist, fixed, ratio = permuted_anchor_ic(data, reps, seed, chunk)
    pool = _nanmean(dist[:, use], 1) if use.any() else np.full(reps, np.nan)
    mean = float(obs[use].mean()) if use.any() else float("nan")
    t = tail_stats(mean, pool)
    ok = pool[np.isfinite(pool)]
    rows = [dict(anchor=a, ic=None if not np.isfinite(o) else float(o), **{k: v for k, v in tail_stats(o, dist[:, i]).items() if k[0] == "p"})
            for i, (a, o) in enumerate(zip(data.anchors, obs))]
    return PermResult(reps, seed, int(use.sum()), int((~use).sum()), mean, t["percentile"], t["p_upper"], t["p_lower"],
                      None if t["n_ge"] is None else mc_interval(t["n_ge"], reps),
                      tuple(float(q) for q in np.percentile(ok, [2.5, 50, 97.5])) if len(ok) else None,
                      float(fixed), ratio, int(reps - len(ok)), data.panels[0].score_b is not None,
                      any(p.strata is not None for p in data.panels), rows)


# ── 관문 ─────────────────────────────────────────────────────────────────
def reps_needed(denom, alpha=0.05):
    """p 가 문턱 alpha/분모 에 닿을 수 있는 최소 횟수(1/(횟수+1) ≤ 문턱)."""
    r = max(0, int(np.floor(denom / alpha)) - 2)
    while 1 / (r + 1) > alpha / denom:
        r += 1
    return max(r, 1)


def gate(label, perm, denom, alpha=0.05, min_reps=MIN_REPS):
    """'유의' 보조 관문. 통과 못 한 '유의'를 '기움'으로 내리기만 한다 — 어떤 라벨도 올리지 않고 다른 라벨은 건드리지 않는다.
    label 은 VERDICT_RULES §2 의 여섯 라벨 그대로(날짜를 붙인 '유의(8/09)' 같은 글자는 거부 — 조용히 지나치지 않게).
    반환 dict(label, before, status, threshold, p, borderline)."""
    label = str(label).strip()
    if label not in LABELS:
        raise ValueError(f"라벨은 {' · '.join(LABELS)} 중 하나여야 한다: {label!r}")
    if perm.pair_ratio < MIN_PAIR_RATIO:
        raise ValueError(f"섞은 뒤 남는 쌍이 실제의 {perm.pair_ratio:.0%} 뿐이다 — 목록에 없던 날의 수익(ret)이 비어 있는지 본다")
    if denom < 1 or not 0 < alpha < 1:
        raise ValueError("분모는 1 이상, alpha 는 0~1")
    thr = alpha / denom
    if perm.p_upper is None:
        status = "계산 불가"
    elif perm.reps < min_reps:
        status = "횟수 미달"
    elif perm.reps < reps_needed(denom, alpha):
        status = "분해능 부족"
    else:
        status = "통과" if perm.p_upper <= thr else "미통과"
    ci = perm.mc_ci
    return dict(label="기움" if label == "유의" and status != "통과" else label, before=label, status=status, threshold=thr, p=perm.p_upper,
                borderline=bool(ci and ci[0] <= thr <= ci[1]))


# ── 지금 규칙(비교용) ────────────────────────────────────────────────────
def week_ids(anchors):
    """월~일 달력 주 번호."""
    d = np.array([f"{a[:4]}-{a[4:6]}-{a[6:8]}" for a in map(str, anchors)], "datetime64[D]").astype(int)
    return (d + 3) // 7                                    # 1970-01-01 은 목요일 → 월요일 시작


_IDX = {}


def _draws(n, boot, seed):
    if (n, boot, seed) not in _IDX:
        _IDX[(n, boot, seed)] = np.random.default_rng(seed).integers(0, n, (boot, n))
    return _IDX[(n, boot, seed)]


def boot_means(ic, boot=BOOT, seed=BOOT_SEED):
    return ic[_draws(len(ic), boot, seed)].mean(1)


def week_means(ic, weeks, boot=BOOT, seed=BOOT_SEED):
    """주를 통째로 다시 뽑아 이어 붙인 평균. 주가 2개 미만이면 None."""
    u, inv = np.unique(weeks, return_inverse=True)
    if len(u) < 2:
        return None
    s, n = np.bincount(inv, ic), np.bincount(inv)
    d = _draws(len(u), boot, seed)
    return s[d].sum(1) / n[d].sum(1)


def legacy_label(ic, anchors, denom=1, rep_ok=None, pair_ok=None):
    """VERDICT_RULES §2 의 지금 라벨(순위 상관 주지표) — 비교용 재구현. rep_ok·pair_ok = h10 재현·짝 조건(해당 없으면 None).
    주가 2개 미만이라 주블록을 못 내는 경우는 §2 에 없다 — research/lib/verdict_core.py 의 관례(유의 → 기움 · 역작동(유의) → 노이즈)를 따랐다.
    반환 dict(label, mean, ci, bonf, week_ci, week_pos, miss)."""
    ic = np.asarray(ic, float)
    keep = np.isfinite(ic)
    ic, wk = ic[keep], week_ids(anchors)[keep]
    if not len(ic):
        return dict(label="판정불가", mean=None, ci=None, bonf=None, week_ci=None, week_pos=None, miss=["완결 표본 없음"])
    q = (100 * 0.025 / denom, 100 * (1 - 0.025 / denom))
    bm, wm = boot_means(ic), week_means(ic, wk)
    ci, bonf = np.percentile(bm, [2.5, 97.5]), np.percentile(bm, q)
    wci = None if wm is None else np.percentile(wm, [2.5, 97.5])
    inv = np.unique(wk, return_inverse=True)[1]
    wpos = float((np.bincount(inv, ic) / np.bincount(inv) > 0).mean())
    mean, miss = float(ic.mean()), []
    if ci[1] < 0:
        if bonf[1] < 0 and wci is not None and wci[1] < 0:
            label = "역작동(유의)"
        elif bonf[1] < 0 and wci is None:
            label, miss = "노이즈", ["주블록 산출 불가"]
        else:
            label, miss = "역작동(유의 아님)", ["보정 또는 주블록이 0 을 걸침"]
    elif ci[0] > 0:
        miss = [m for bad, m in [(wpos < WEEK_MIN, "주별 양 60% 미만"), (not bonf[0] > 0, "보정 하단 ≤ 0"), (rep_ok is False, "h10 재현 안 됨"),
                                 (pair_ok is False, "짝 우위 없음"), (wci is None, "주블록 산출 불가"), (wci is not None and not wci[0] > 0, "주블록이 0 을 걸침")] if bad]
        label = "기움" if miss else "유의"
    elif mean > 0.03 and ci[0] > -0.02:
        label, miss = "기움", ["날짜 구간이 0 을 걸침"]
    else:
        label, miss = "노이즈", ["날짜 구간이 0 을 걸침"]
    tup = lambda a: None if a is None else (float(a[0]), float(a[1]))
    return dict(label=label, mean=mean, ci=tup(ci), bonf=tup(bonf), week_ci=tup(wci), week_pos=wpos, miss=miss)


# ── 합성 자료 ────────────────────────────────────────────────────────────
def business_days(n, start="2030-01-02"):
    """합성 앵커 날짜(실제 창과 헷갈리지 않게 2030년)."""
    return [str(d).replace("-", "") for d in np.busday_offset(start, np.arange(n), roll="forward")]


def make_synthetic(seed, n_names=120, n_anchor=20, horizon=20, persist=0.9, effect=0.0, trait=0.0, markets=("KOSPI", "KOSDAQ"), missing=0.0):
    """가짜 창 하나. 일간 수익은 종목끼리 독립·정규, 수익 창은 horizon 일이 겹친다.
    점수 = √trait·(종목 고정 특성) + √(1−trait)·AR(persist). effect = 고정 특성과 horizon 수익의 상관(대략) — trait 가 0 이면 점수는 수익과 무관하다.
    missing = 점수·수익 칸을 각각 비우는 비율."""
    rng = np.random.default_rng(seed)
    panels = []
    for mk in markets:
        c = rng.standard_normal(n_names)
        daily = rng.standard_normal((n_anchor + horizon, n_names))
        if effect:
            daily = daily + c * effect / np.sqrt(1 - effect ** 2) / np.sqrt(horizon)
        cum = np.vstack([np.zeros(n_names), daily.cumsum(0)])
        ret = (cum[horizon:horizon + n_anchor] - cum[:n_anchor]) / np.sqrt(horizon)
        ar = np.empty((n_anchor, n_names))
        ar[0] = rng.standard_normal(n_names)
        for t in range(1, n_anchor):
            ar[t] = persist * ar[t - 1] + np.sqrt(1 - persist ** 2) * rng.standard_normal(n_names)
        score = np.sqrt(trait) * c + np.sqrt(1 - trait) * ar
        if missing:
            score[rng.random(score.shape) < missing] = np.nan
            ret[rng.random(ret.shape) < missing] = np.nan
        panels.append(Panel(mk, [f"{mk[:3]}{i:04d}" for i in range(n_names)], score, ret))
    return WindowData(business_days(n_anchor), panels)


# ── 출력 ─────────────────────────────────────────────────────────────────
def report(res, g=None, per_anchor=True):
    f = lambda v, s="+.4f": "—" if v is None or not np.isfinite(v) else format(v, s)
    out = [f"자리바꿈 {res.reps:,}회 · seed {res.seed} · {'짝 차이' if res.pair else '단독'} · {'층 안에서만' if res.stratified else '시장 안 전체'}",
           f"합산: 앵커 {res.n_anchors}개(값 없음 {res.n_empty}) · 평균 {f(res.mean)} · 백분위 {f(res.percentile, '.2f')} · p(위) {f(res.p_upper, '.5f')} · p(아래) {f(res.p_lower, '.5f')}"]
    if res.null_q:
        out.append("뒤섞은 평균 2.5·50·97.5%: " + " · ".join(f(q) for q in res.null_q) + f" · p(위) 계산 오차 95% [{res.mc_ci[0]:.5f}, {res.mc_ci[1]:.5f}]" if res.mc_ci else "")
    if res.fixed_share > 0.2:
        out.append(f"⚠ 제자리에 남은 종목 {res.fixed_share:.0%} — 층이 너무 잘아 검정이 무디다")
    if res.pair_ratio < MIN_PAIR_RATIO:
        out.append(f"⚠ 섞은 뒤 남는 쌍이 실제의 {res.pair_ratio:.0%} — 목록에 없던 날의 수익이 비어 있다. 이 p 는 쓰지 않는다")
    if res.n_failed:
        out.append(f"⚠ 합산 값을 못 낸 뒤섞음 {res.n_failed}회 — p 에 불리한 쪽으로 셌다")
    if g:
        out.append(f"관문: {g['status']} (문턱 {g['threshold']:.5f}) · 라벨 {g['before']} → {g['label']}" + (" · ⚠ 문턱이 계산 오차 안에 있다" if g["borderline"] else ""))
    out.append("이 검정은 '점수와 수익이 무관했다'만 거른다. '그 장세에서만 맞았다'는 못 거른다.")
    if per_anchor:
        out.append("앵커별(서로 독립이 아니다 — 통과 수를 세지 않는다)")
        out += [f"  {r['anchor']}  {f(r['ic'])}  백분위 {f(r['percentile'], '6.2f')}  p(위) {f(r['p_upper'], '.4f')}" for r in res.per_anchor]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="자리바꿈 검정 + '유의' 보조 관문(시제품)")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--csv"); src.add_argument("--demo", action="store_true", help="합성 자료 두 벌로 지금 규칙과 비교")
    ap.add_argument("--reps", type=int, default=MIN_REPS); ap.add_argument("--seed", type=int, default=PERM_SEED)
    ap.add_argument("--label", choices=LABELS, help="지금 규칙으로 낸 라벨(안 주면 관문을 적용하지 않는다)"); ap.add_argument("--denom", type=int, default=None)
    ap.add_argument("--alpha", type=float, default=0.05); ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.demo:
        for name, kw in [("점수와 수익이 무관", dict(seed=12)), ("진짜 효과 0.10", dict(seed=12, trait=0.81, effect=0.11))]:
            d = make_synthetic(**kw); old = legacy_label(observed(d), d.anchors, a.denom or 1); res = permutation_test(d, a.reps, a.seed)
            print(f"[합성 · {name}] 지금 규칙: {old['label']} · 평균 {old['mean']:+.4f} · 날짜 구간 [{old['ci'][0]:+.4f}, {old['ci'][1]:+.4f}]")
            print(report(res, gate(old["label"], res, a.denom or 1, a.alpha), per_anchor=False) + "\n")
        return 0
    if (a.label is None) != (a.denom is None):
        ap.error("관문을 쓰려면 --label 과 --denom 을 함께 준다")
    import pandas as pd
    res = permutation_test(from_frame(pd.read_csv(a.csv, dtype={"anchor": str, "market": str, "ticker": str})), a.reps, a.seed)
    g = None if a.label is None else gate(a.label, res, a.denom, a.alpha)
    print(json.dumps(dict(result=res.__dict__, gate=g), ensure_ascii=False, indent=1) if a.json else report(res, g))
    return 0


if __name__ == "__main__":
    sys.exit(main())
