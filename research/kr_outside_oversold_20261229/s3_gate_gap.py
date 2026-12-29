# -*- coding: utf-8 -*-
"""3 보조. 문 밖 목록이 공시 위험 검사(2단계)를 얼마나 받고 있나 · 희석 60일 표시 비율 · 거래대금 5억 이상 안의 변동성. 신호일 끝 2026-11-03(변동성 표만 최근일). 수익 없음."""
import numpy as np
import pandas as pd

import lib_oo as L

nm = L.names(); sec = L.sectors(); P0 = L.load(L.RUN)
F0 = L.features(P0, level_only=True); mkt = pd.Series({t: L.norm_mkt(m) for t, m in P0.market.items()}); con = L.hist(); o = L.ro(L.DATA / "ohlcv.db"); out = {}
# 최근일: 거래대금 5억 이상 안에서 문 안팎의 변동성·회전율(지난 등락 방향은 안 꺼낸다)
s = pd.read_sql('SELECT ticker, oversold_score os, "amt_avg_1m_억" amt FROM stage1_oversold WHERE run_id=?', con, params=(L.RUN,)).drop_duplicates("ticker").set_index("ticker")
s = s[s.amt >= L.LIQ]; dr = (s.os >= 40) & (s.os < 70)
out["vol_u2"] = {k: {c: float(F0[c].loc[L.RUN].reindex(s.index)[z].median()) for c in ("lv60", "lv20", "to20")} | {"n": int(z.sum())} for k, z in (("문 안", dr), ("문 밖", ~dr))}
del P0, F0
P = L.load(L.FEATURE_END); F = L.features(P); OS = L.oversold(P); U1, U2, U2g = L.universe(P, F, nm)
ev = pd.read_sql("SELECT ticker, rcept_dt FROM dart_events WHERE event_type IN ('paid_in','cb','bw','eb','paid_bonus_mix') AND rcept_dt<=? AND (report_nm IS NULL OR report_nm NOT LIKE '%정정%')", o, params=(L.FEATURE_END,)); ev["dt"] = ev.rcept_dt.astype(str)
runs = [r for r in pd.read_sql("SELECT DISTINCT run_id r FROM stage1_oversold WHERE run_id BETWEEN '20260609' AND ? ORDER BY 1", con, params=(L.FEATURE_END,)).r.astype(str) if r in P.didx][::5]
rows = []
for d in runs:
    cs = pd.read_sql("SELECT ticker, composite_score cs FROM stage1_oversold WHERE run_id=?", con, params=(d,)).drop_duplicates("ticker").set_index("ticker").cs
    s2 = set(pd.read_sql("SELECT ticker FROM stage2_filtered WHERE run_id=?", con, params=(d,)).ticker)
    uni = U2g.columns[U2g.loc[d]]; low = uni[(OS.loc[d].reindex(uni) < 40).values]; d0 = P.dates[P.didx[d] - 60]      # 60거래일(dilution_flag 와 같게)
    e = set(ev[(ev.dt <= d) & (ev.dt >= d0)].ticker)
    for k, sc in (("A0", L.score_a(F, d, uni, mkt)), ("B", L.score_b(F, d, low, mkt, sec)), ("C", L.score_c(F, d, low, mkt))):
        t = L.top(sc, mkt); rows.append(dict(d=d, k=k, checked=np.mean([cs.get(x, -99) >= 30 for x in t]), danger=np.mean([(cs.get(x, -99) >= 30) and x not in s2 for x in t]), dil=np.mean([x in e for x in t])))
R = pd.DataFrame(rows); out["gap"] = {k: dict(runs=len(g), 검사받음=float(g.checked.mean()), 검사에서_빠짐=float(g.danger.mean()), 희석60일=float(g.dil.mean())) for k, g in R.groupby("k")}
s1 = pd.read_sql("SELECT run_id, SUM(composite_score>=30) c, COUNT(*) n FROM stage1_oversold WHERE run_id>='20261201' GROUP BY 1", con); out["calls"] = dict(checked_med=float(s1.c.median()), all_med=float(s1.n.median()))
L.dump(out, "out_s3.json"); print(out)
