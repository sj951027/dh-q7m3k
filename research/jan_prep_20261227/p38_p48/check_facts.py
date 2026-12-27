# -*- coding: utf-8 -*-
"""추기에 적을 사실 확인 — 끝난 판정의 창에 그 run 이 실제로 들어 있었나 · 적재 시각 · 7/16 run 의 가격 날짜. 읽기 전용.
순위 상관·수익 값은 만들지 않는다(들어 있나/아니나와 개수만). 사용: python -B -X utf8 research/jan_prep_20261227/p38_p48/check_facts.py"""
import sqlite3
import sys
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO)); sys.dont_write_bytecode = True
import leaderboard as lb  # noqa: E402

A = "20260601"
o = sqlite3.connect(f"file:{lb.OHLCV_DB}?mode=ro", uri=True); h = sqlite3.connect(f"file:{lb.DB}?mode=ro", uri=True)
px = pd.read_sql("SELECT ticker, date, close FROM daily_ohlcv WHERE date BETWEEN ? AND '20261016'", o, params=(A,))
CL = px.pivot_table(index="date", columns="ticker", values="close", aggfunc="last").sort_index()
print("거래일 7/13~7/21:", [d for d in CL.index if "20260713" <= d <= "20260721"])

print("\n[1] stage1 가격 = 어느 날 종가인가(같은 종목 비율)")
for run in ("20260715", "20260716", "20260720"):
    s = pd.read_sql("SELECT ticker, price FROM stage1_oversold WHERE run_id=?", h, params=(run,)); s["ticker"] = s.ticker.astype(str).str.zfill(6)
    s = s.set_index("ticker").price.astype(float); d = [x for x in CL.index if "20260714" <= x <= "20260720"]
    def rate(x):                                     # 추기에 적은 비율은 그날 시세가 있는 종목 기준 · 괄호는 stage1 전 종목 기준
        c = CL.loc[x].reindex(s.index); same = (c == s); return f"{x} {100 * same[c.notna()].mean():.1f}%({int(c.notna().sum())}종목 · 전 종목 기준 {100 * same.mean():.1f}%)"
    print(f"  run {run}: n={len(s)} · " + " · ".join(rate(x) for x in d))

print("\n[2] 판정 창에 들어 있었나 — h 별로 '값이 계산된 앵커'에 든 run (가격을 판정 당시로 자름 · 지금 DB)")
TB = {"v3": ("v3_scores", "final_score_v3"), "lowvol": ("lowvol_scores", "lowvol_score"), "wu": ("wu_scores", "wu_score")}
partial, dbl, _ = lb.build_gates(h, list(CL.index)); excl = partial | dbl
print("  게이트 제외 run:", sorted(excl))
CASES = [("8/09 v3", "v3", "20260807", ["v30", "v31a", "v31b", "v31c", "v31d", "v31f", "v31g"]), ("8/29 저변동", "lowvol", "20260828", ["lv_a", "lv_b", "lv_a3", "lv_c", "lv_d", "lv_short", "hv_a", "mom_a", "sm_a", "mom_b"]),
         ("9/01 sm_a", "lowvol", "20260831", ["sm_a"]), ("9/01 wu", "wu", "20260831", ["wu_a", "wu_b"]), ("9/13 wu", "wu", "20260911", ["sv_a", "le_a"]),
         ("9/17 mom_b", "lowvol", "20260917", ["mom_b"]), ("9/17 qs_a", "wu", "20260917", ["qs_a"]), ("10/09 px_a", "wu", "20261008", ["px_a"]), ("10/18 v30 2차", "v3", "20261016", ["v30"])]
for name, tr, asof, mids in CASES:
    tb, col = TB[tr]; close = CL.loc[:asof]; N = len(close); didx = {d: i for i, d in enumerate(close.index)}
    for m in mids:
        s = pd.read_sql(f"SELECT run_id, market, ticker, {col} AS score, frozen_at FROM {tb} WHERE model_id=? AND run_id<=?", h, params=(m, asof))
        s["run_id"] = s.run_id.astype(str); s["ticker"] = s.ticker.astype(str).str.zfill(6)
        reg = "20260810" if name == "10/18 v30 2차" else lb.REG_DATE.get(m); keep = lb.dedupe_by_anchor(s, didx, excl, reg=reg); used = {}
        for hh in (20, 10, 5):
            used[hh] = set()
            for rid in keep:
                t = lb.anchor(rid, didx)
                if t + lb.ENTRY_LAG + hh >= N:
                    continue
                f = close.iloc[t + lb.ENTRY_LAG + hh] / close.iloc[t + lb.ENTRY_LAG] - 1
                f = f.where(close.iloc[t + lb.ENTRY_LAG:t + lb.ENTRY_LAG + hh + 1].pct_change(fill_method=None).abs().iloc[1:].max() <= lb.JUMP_CAP)
                if any((f.reindex(g.ticker).notna() & g.score.notna().to_numpy()).sum() >= lb.MIN_GROUP for _, g in s[s.run_id == rid].groupby("market")):
                    used[hh].add(rid)
        first = s.groupby("run_id").frozen_at.min().astype(str); day = first.str[:10].str.replace("-", "")
        late = [r for r in sorted(keep) if day[r] != r]
        print(f"  {name} · {m} 등록 {reg}: 유효 앵커 {len(keep)} · 계산된 앵커 h20 {len(used[20])} h10 {len(used[10])} h5 {len(used[5])}")
        lr = [r for r in late if r == "20260716" or tr == "wu" or r in ("20260911", "20260724", "20260810")]
        for r in lr:
            print(f"      {r} 적재 {first[r][:16]} — " + " · ".join(f"h{k} {'들어감' if r in used[k] else '아님'}" for k in (20, 10, 5)))
        rest = [r for r in late if r not in lr]
        if rest: print(f"      그 밖에 날짜가 다른 적재 {len(rest)}개 {rest[:12]}{'…' if len(rest) > 12 else ''}")
