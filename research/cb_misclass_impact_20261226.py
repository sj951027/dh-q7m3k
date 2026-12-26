# -*- coding: utf-8 -*-
"""`dart_events` 의 cb 에 '발행 결정이 아닌 공시'가 섞인 것이 K41 결론과 희석 60거래일 표시·제외에 미친 크기 — 2026-12-26 읽기 전용.

  python -X utf8 research/cb_misclass_impact_20261226.py k41   → K41 cb 칸을 발행/그 밖으로 갈라 다시(설계 = EVENT_AFTER_20261110.md §0, 자료는 11/10 까지로 자름)
  python -X utf8 research/cb_misclass_impact_20261226.py flag  → 희석 표시·제외가 바뀌는 칸 수(개수만 — 모델 수익은 계산하지 않는다)
운영 코드(dilution_flag.py·paper_account.py 등)와 DB 는 그대로 둔다. 산출물 = research/out_cb_misclass/."""
import sqlite3, sys, time
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent; REPO = HERE.parent
sys.path.insert(0, str(REPO)); sys.path.insert(0, str(HERE))
import leaderboard as lb
OUT = HERE / "out_cb_misclass"; OUT.mkdir(exist_ok=True)
CB_ISSUE = "전환사채권발행결정"
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
LOG = []


def say(*a):
    s = " ".join(str(x) for x in a); print(s, flush=True); LOG.append(s)


def k41():
    from lib import tenyr
    CUT, SPLIT, FIRST = "20261110", "20250101", "20230626"
    con = sqlite3.connect(f"file:{lb.OHLCV_DB}?mode=ro", uri=True)
    q = "SELECT ticker,date,close,volume,is_suspended FROM {} WHERE date<='" + CUT + "'"
    px = pd.concat([pd.read_sql(q.format(t), con) for t in ("daily_ohlcv", "daily_ohlcv_extra")], ignore_index=True)
    ev = pd.read_sql("SELECT rcept_dt,ticker,report_nm FROM dart_events WHERE event_type='cb' AND rcept_dt<=?", con, params=(CUT,)); con.close()
    px["ticker"] = px.ticker.astype(str).str.zfill(6); px = px.drop_duplicates(["ticker", "date"], keep="last").set_index(["date", "ticker"])
    C = px["close"].unstack().sort_index(); C = C.where(C > 0); V = px["volume"].unstack().reindex_like(C).fillna(0).values
    S = px["is_suspended"].unstack().reindex_like(C).fillna(0).values; dates = [str(d) for d in C.index]; col = {t: k for k, t in enumerate(C.columns)}; C = C.values; N = len(dates)
    sh = lambda a, k: np.vstack([a[k:], np.full((k, a.shape[1]), np.nan)])
    C1, C6, C41 = sh(C, 1), sh(C, 6), sh(C, 41)
    ok5 = (C >= 1000) & (V > 0) & (np.nan_to_num(sh(V.astype(float), 1)) > 0) & (S == 0) & ~np.isnan(C1) & ~np.isnan(C6); ok40 = ok5 & ~np.isnan(C41)
    R5 = (C6 / C1 - 1) * 100; R40 = (C41 / C1 - 1) * 100; UP = np.where(ok5, R5 > 0, np.nan)
    mean = lambda a, m: np.where(m.sum(1) >= 300, np.nansum(np.where(m, a, 0), 1) / np.maximum(m.sum(1), 1), np.nan)
    u5, u1, u40, utail = mean(UP * 100, ok5), mean(R5, ok5), mean(R40, ok40), mean((R40 <= -20) * 100.0, ok40)
    ev["ticker"] = ev.ticker.astype(str).str.zfill(6); ev["nm"] = ev.report_nm.fillna("").str.strip()
    ev = ev[(ev.rcept_dt.astype(str) >= FIRST) & ev.ticker.isin(col)].copy()
    ev["i"] = np.searchsorted(np.array(dates), ev.rcept_dt.astype(str).values); ev = ev[ev.i < N]
    ev["orig"] = ~ev.nm.str.startswith("[")
    G = {"cb 전체(K41 그대로)": ev.nm.str.len() > 0, "발행 결정만": ev.nm.str.contains(CB_ISSUE), "발행 아닌 것 전부": ~ev.nm.str.contains(CB_ISSUE),
         " · 자기전환사채 매도": ev.nm.str.contains("자기전환사채매도결정"), " · 만기 전 취득": ev.nm.str.contains("자기전환사채만기전취득결정"),
         " · 매수선택권(콜) 관련": ev.nm.str.contains("매수선택권")}
    say(f"시세 {C.shape} {dates[0]}~{dates[-1]} · cb 원공시 {int(ev.orig.sum())} (발행 {int((ev.orig & G['발행 결정만']).sum())}) · 정정 포함 {len(ev)} (발행 {int(G['발행 결정만'].sum())})")
    rows = []
    for tag, base in (("원공시만", ev.orig), ("정정 포함", ev.orig | True)):
        for name, m in G.items():
            if tag == "정정 포함" and name.startswith(" ·"):
                continue
            e = ev[base & m].drop_duplicates(["ticker", "i"]); rec = []
            for i, g in e.groupby("i"):
                idx = np.array([col[t] for t in g.ticker]); a = idx[ok5[i, idx]]
                if np.isnan(u5[i]) or not len(a):
                    continue
                b = idx[ok40[i, idx]]; has = len(b) and not np.isnan(u40[i])
                rec.append((dates[i], len(a), UP[i, a].mean() * 100 - u5[i], R5[i, a].mean() - u1[i], R40[i, b].mean() - u40[i] if has else np.nan, (R40[i, b] <= -20).mean() * 100 - utail[i] if has else np.nan))
            d = pd.DataFrame(rec, columns=["date", "n", "up5", "t1", "t4", "tail"]); mth = d.date.str[:6]; h = d.date < SPLIT
            tenyr.reset_rng(); a1 = tenyr.block_ci(d.up5, mth); tenyr.reset_rng(); g4 = d.dropna(subset=["t4"]); a4 = tenyr.block_ci(g4.t4, g4.date.str[:6])
            tenyr.reset_rng(); at = tenyr.block_ci(g4["tail"], g4.date.str[:6])
            fa, fb = d.up5[h].mean(), d.up5[~h].mean()
            cand = a1[0] > 5 and len(d) >= 200 and fa * fb > 0 and not a4[1] < 0    # 보정 구간 조건은 이것이 참일 때만 따질 필요가 있다
            rows.append(dict(집계=tag, 묶음=name, 사건=int(d.n.sum()), 사건일=len(d), up5차=d.up5.mean(), up5하=a1[0], up5상=a1[1], 앞=fa, 뒤=fb, 사건일40=len(g4), T4=g4.t4.mean(), T4하=a4[0], T4상=a4[1], 꼬리차=g4["tail"].mean(), 꼬리하=at[0], 꼬리상=at[1], 후보=cand))
    T = pd.DataFrame(rows); T.to_csv(OUT / "k41_split.csv", index=False, encoding="utf-8-sig"); say(T.round(2).to_string(index=False))


def flag():
    import dilution_flag as dil, paper_engine as pe, paper_account as pa
    con = sqlite3.connect(f"file:{lb.OHLCV_DB}?mode=ro", uri=True)
    cal = [str(d) for (d,) in con.execute("SELECT DISTINCT date FROM market_daily WHERE series='KOSPI' ORDER BY date")]
    ev = pd.read_sql("SELECT ticker,event_type et,rcept_dt d,report_nm nm FROM dart_events WHERE event_type IN ('paid_in','cb','bw','eb','paid_bonus_mix') AND (report_nm IS NULL OR report_nm NOT LIKE '%정정%') ORDER BY rcept_dt", con); con.close()
    ev["ticker"] = ev.ticker.astype(str).str.zfill(6); ev["d"] = ev.d.astype(str); ev["nm"] = ev.nm.fillna("")
    bad1 = (ev.et == "cb") & ~ev.nm.str.contains(CB_ISSUE); bad2 = ev.et.isin(["cb", "bw", "eb"]) & ~ev.nm.str.contains("발행결정")
    cache = {}

    def sets(rid):
        if rid not in cache:
            ds = [d for d in cal if d <= rid]; a, b = ds[max(0, len(ds) - dil.LOOKBACK)], ds[-1]; w = (ev.d >= a) & (ev.d <= b)
            s = [dict(zip(ev.ticker[w & m], ev.et[w & m])) for m in (ev.et != "", ~bad1, ~bad2)]
            cache[rid] = s
        return cache[rid]
    h = sqlite3.connect(f"file:{REPO/'history.db'}?mode=ro", uri=True)
    partial, dbl, didx = lb.build_gates(h, cal); excl = partial | dbl
    res, chg, freed = [], [], {}
    for mid, tb, sc in (("v30", "v3_scores", "final_score_v3"), ("v32a", "v3_scores", "final_score_v3"), ("lv_b", "lowvol_scores", "lowvol_score"), ("lv_e", "lowvol_scores", "lowvol_score"), ("sv_a", "wu_scores", "wu_score"), ("le_a", "wu_scores", "wu_score")):
        D = pd.read_sql(f"SELECT run_id,market,ticker,{sc} score FROM {tb} WHERE model_id=?", h, params=(mid,)).dropna(subset=["score"])
        D["ticker"] = D.ticker.astype(str).str.zfill(6); D["run_id"] = D.run_id.astype(str); D["market"] = D.market.str.lower()
        keep = lb.dedupe_by_anchor(D, didx, excl, reg=(pa.REG_V30 if mid == "v30" else None))
        for scope, runs in (("모든 run", set(D.run_id)), ("게이트 통과 앵커", keep)):
            r = dict(모델=mid, 범위=scope, run=len(runs), 칸=0, 지금걸림=0, 풀림1=0, 풀림2=0, 상위10바구니=0, 바구니바뀜1=0, 자리바뀜1=0, 바구니바뀜2=0, 자리바뀜2=0); fr = set()
            for rid, g in D[D.run_id.isin(runs)].groupby("run_id"):
                s0, s1, s2 = sets(rid); r["칸"] += len(g); f0 = g.ticker.isin(s0)
                r["지금걸림"] += int(f0.sum()); u1 = f0 & ~g.ticker.isin(s1); r["풀림1"] += int(u1.sum()); r["풀림2"] += int((f0 & ~g.ticker.isin(s2)).sum()); fr |= set(g.ticker[u1])
                for mk, gm in g.groupby("market"):
                    gm = gm.assign(run_id=rid); p = [set(pe.picks_from_scores(gm, top=10, exclude=s).get(rid, [])) for s in (s0, s1, s2)]
                    r["상위10바구니"] += 1
                    for k in (1, 2):
                        n = len(p[k] - p[0]); r[f"바구니바뀜{k}"] += n > 0; r[f"자리바뀜{k}"] += n
                    if scope != "모든 run" and p[1] != p[0]:
                        chg.append(dict(모델=mid, run=rid, 시장=mk, 새로든=" ".join(sorted(p[1] - p[0])), 빠진=" ".join(sorted(p[0] - p[1]))))
            r["풀린종목"] = len(fr); res.append(r)
        if mid == "v30":   # 검산: 지금 규칙 재현이 운영 함수와 같은가
            for rid in sorted(set(D.run_id))[::12] + [max(D.run_id)]:
                assert set(dil.load(asof=rid)) == set(sets(rid)[0]), rid
    T = pd.DataFrame(res); T.to_csv(OUT / "flag_counts.csv", index=False, encoding="utf-8-sig"); pd.DataFrame(chg).to_csv(OUT / "basket_changes.csv", index=False, encoding="utf-8-sig")
    say("운영 함수 dilution_flag.load 재현 일치(표본 run)"); say(T.to_string(index=False))
    last = max(d for d in cal); s0, s1, s2 = sets(last)
    say(f"\n{last} 기준 전 종목: 지금 걸림 {len(s0)} · cb 고치면 {len(s1)}(풀림 {len(set(s0)-set(s1))}) · cb+bw+eb 고치면 {len(s2)}(풀림 {len(set(s0)-set(s2))}) · 남지만 표시 글자(최신 공시)가 바뀜 {sum(1 for t in s1 if s1[t]!=s0[t])}")
    mon = []
    for m in sorted({d[:6] for d in cal if d >= "20230926"}):
        d = max(x for x in cal if x[:6] == m); a, b, _ = sets(d); mon.append((m, len(a), len(set(a) - set(b))))
    M = pd.DataFrame(mon, columns=["월말", "지금걸림", "풀림1"]); M["비율%"] = (M.풀림1 / M.지금걸림 * 100).round(1); M.to_csv(OUT / "flag_monthly.csv", index=False, encoding="utf-8-sig")
    M["해"] = M.월말.str[:4]; say(M.groupby("해")[["지금걸림", "풀림1", "비율%"]].mean().round(1).to_string())


t0 = time.time(); mode = sys.argv[1]; {"k41": k41, "flag": flag}[mode](); say(f"{time.time()-t0:.0f}s")
(OUT / f"stdout_{mode}.txt").write_text("\n".join(LOG), encoding="utf-8")
