# -*- coding: utf-8 -*-
"""v30 2차 창(W2b · 10/18 정본)에서 20260824 앵커를 뺀 참고값 — 2026-11-29. 읽기 전용. 라벨을 바꾸려는 계산이 아니다.
왜: 8/24 는 KRX 로그인 실패로 v30 이 가치 점수 0 으로 채점된 날(RESEARCH_frozen_repro_cause_20261129.md §4)인데 판정문에 적혀 있지 않다.
방법: `research/verdict_v30_w2_px_a_20261009.py` 의 계산(§11: ENTRY_LAG=1 · h20 · 시장별 순위 상관 → 앵커 평균 · 점프컷 · iid 부트스트랩 4,000회 seed 7 · 주블록)을
      그대로 옮기고, 가격을 **판정 당시(20261016)까지로 자른다**(VERDICT_CHECKLIST §4 — 먼저 정본 값이 재현되는지 본다).
      정본 대조값: IC −0.0052 [−0.0347, +0.0238] n=21 · 주블록 [−0.0520, +0.0531] · '9/11 빼면' −0.0102 [−0.0412, +0.0193] n=20.
실행: python research/v30_w2_drop0824_20261129.py"""
import sqlite3, sys
from pathlib import Path
import numpy as np, pandas as pd
REPO = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(REPO))
import leaderboard as lb

BOOT, ASOF, W2B = 4000, "20261016", "20260810"
close, mktmap = lb.load_ohlcv()
close = close[close.index <= ASOF]
dates = list(close.index); N = len(dates)
con = sqlite3.connect(f'file:{REPO/"history.db"}?mode=ro', uri=True)
partial, dbl, didx = lb.build_gates(con, dates); excl = partial | dbl
S = pd.read_sql("SELECT run_id, market, ticker, final_score_v3 AS score FROM v3_scores WHERE model_id='v30'", con)
S["ticker"] = S.ticker.astype(str).str.zfill(6); S["run_id"] = S.run_id.astype(str); S["market"] = S.market.str.lower()
S = S[S.run_id <= ASOF]
pct = close.pct_change(fill_method=None).abs()


def boot_ci(a, lo=2.5, hi=97.5, seed=7):
    a = np.asarray(a, float); rng = np.random.default_rng(seed)
    b = [rng.choice(a, len(a)).mean() for _ in range(BOOT)]
    return float(np.percentile(b, lo)), float(np.percentile(b, hi))


def week_block_ci(sr, seed=7, lo=2.5, hi=97.5):
    wk = pd.to_datetime(pd.Series(sr.index, index=sr.index), format="%Y%m%d").dt.to_period("W")
    blocks = [g.values for _, g in sr.groupby(wk)]; rng = np.random.default_rng(seed)
    means = [np.concatenate([blocks[i] for i in rng.integers(0, len(blocks), len(blocks))]).mean() for _ in range(BOOT)]
    return float(np.percentile(means, lo)), float(np.percentile(means, hi)), len(blocks)


def per_anchor_ic(h=20):
    keep = lb.dedupe_by_anchor(S, didx, excl, reg=W2B); out = {}
    for rid, g in S.groupby("run_id"):
        if rid in excl or rid not in keep: continue
        t = lb.anchor(rid, didx)
        if t is None or t + lb.ENTRY_LAG + h >= N: continue
        f = close.iloc[t + lb.ENTRY_LAG + h] / close.iloc[t + lb.ENTRY_LAG] - 1
        f = f.where(pct.iloc[t + lb.ENTRY_LAG + 1:t + lb.ENTRY_LAG + h + 1].max() <= lb.JUMP_CAP)
        ics = []
        for mk, gm in g.groupby("market"):
            sc = gm.set_index("ticker")["score"].astype(float)
            b = f.reindex(sc.index); m = sc.notna() & b.notna()
            if m.sum() < lb.MIN_GROUP or sc[m].nunique() < 3 or b[m].nunique() < 3: continue
            ics.append(np.corrcoef(sc[m].rank(), b[m].rank())[0, 1])
        if ics: out[rid] = float(np.mean(ics))
    return pd.Series(out, dtype=float).sort_index()


def line(name, sr):
    lo, hi = boot_ci(sr.values); wlo, whi, nb = week_block_ci(sr)
    wk = pd.to_datetime(pd.Series(sr.index, index=sr.index), format="%Y%m%d").dt.to_period("W")
    wm = sr.groupby(wk).mean()
    print(f"{name}: n={len(sr)} · IC {sr.mean():+.4f} (중앙 {sr.median():+.4f} · 양수인 날 {(sr > 0).mean()*100:.0f}%) · 구간 [{lo:+.4f}, {hi:+.4f}] · 주블록({nb}) [{wlo:+.4f}, {whi:+.4f}] · 주별 양 {(wm > 0).mean()*100:.0f}%({int((wm > 0).sum())}/{len(wm)}주)")


ic = per_anchor_ic()
print(f"가격 마지막 {dates[-1]} · 앵커 {ic.index.min()}~{ic.index.max()}")
line("정본 재현(전부)", ic)
line("9/11 을 뺀 값(판정문 각주와 대조)", ic.drop("20260911"))
print(f"8/24 앵커의 IC: {ic.get('20260824'):+.4f} · 21개 중 순위(낮은 쪽부터) {int(ic.rank()['20260824'])}")
line("**8/24 를 뺀 값**", ic.drop("20260824"))
line("8/24 · 9/11 둘 다 뺀 값", ic.drop(["20260824", "20260911"]))
