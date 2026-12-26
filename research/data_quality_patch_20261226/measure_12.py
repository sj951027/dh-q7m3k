# -*- coding: utf-8 -*-
"""이슈 #12 실측 — 본 표(daily_ohlcv)에 시세가 없어 조용히 빠지는 뽑힘을 모델별로 센다. 읽기 전용(DB 는 mode=ro) · 네트워크 없음.

  python -X utf8 measure_12.py            # A: 건수만 → counts_12.csv
  python -X utf8 measure_12.py --values   # A + B: 값 영향 → values_12.csv (진입일 < 20260917 · 40일 끝난 앵커 · ls_t1 제외만)
  python -X utf8 measure_12.py --asof 20261221   # 그날까지의 run 만(이슈 글·옛 감사 숫자와 맞춰 볼 때)
판정 창(ls_t1 전체 · lv_e run ≥ 20261104 · lv_b/v30 진입일 ≥ 20260917)의 수익은 계산하지 않는다 — 값 계산은 진입일로 먼저 자르고 나서 한다.
저장소 = 환경변수 DQ_ROOT(없으면 이 파일에서 두 칸 위). 결과는 --out(기본 이 파일 옆)."""
import argparse, contextlib, io, json, os, sqlite3, sys
from pathlib import Path
import numpy as np, pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("DQ_ROOT") or HERE.parents[1]).resolve()
sys.path.insert(0, str(ROOT))
with contextlib.redirect_stdout(io.StringIO()):
    import leaderboard as lb, dilution_flag as dil, build_scoreboard as sb, build_cross_sim as cs

VALUE_BEFORE = "20260917"      # 돈 잣대 관찰 시작(진입일) — 값은 이 앞 진입만 계산한다
ap = argparse.ArgumentParser(); ap.add_argument("--values", action="store_true"); ap.add_argument("--asof"); ap.add_argument("--out", default=str(HERE))
a = ap.parse_args()


def wide(table):
    con = sqlite3.connect(f"file:{lb.OHLCV_DB}?mode=ro", uri=True)
    px = pd.read_sql(f"SELECT ticker,date,close,market FROM {table}", con); con.close()
    return px.pivot(index="date", columns="ticker", values="close").sort_index(), px.groupby("ticker").market.last().str.lower()


main, mk0 = wide("daily_ohlcv"); extra, mkx = wide("daily_ohlcv_extra")
assert not set(main.columns) & set(extra.columns), "본 표와 보충표에 겹치는 종목이 생김 — 셈을 다시 볼 것"
dates = list(main.index); N = len(dates); extra = extra.reindex(dates)
both = pd.concat([main, extra], axis=1); mk = pd.concat([mk0, mkx])
con = sqlite3.connect(f"file:{ROOT/'history.db'}?mode=ro", uri=True)
partial, dbl, didx = lb.build_gates(con, dates); excl = partial | dbl
models = [m for m in json.loads((ROOT / "docs/leaderboard.json").read_text(encoding="utf-8"))["models"] if m["model"] in sb.NAME]
models = [{k: m[k] for k in ("model", "track", "reg_date")} for m in models]   # 성적 값은 읽지 않는다
S_ALL = {m["model"]: sb.load_scores(con, m) for m in models}
if a.asof:
    S_ALL = {k: s[s.run_id <= a.asof] for k, s in S_ALL.items()}
in_main = set(main.columns); in_ex = set(extra.columns)
P0 = main.notna() & (main > 0); PX = extra.notna() & (extra > 0)


def count(cells):
    """cells: [(run_id, 시장, 앵커 t, [종목])] → 한 줄 요약"""
    n = miss = have = noent_main = drop_cell = worst = 0; by = {"kospi": [0, 0], "kosdaq": [0, 0]}; none_at_all = 0
    for rid, mkt, t, tk in cells:
        lack = [x for x in tk if x not in in_main]
        n += len(tk); miss += len(lack); worst = max(worst, len(lack))
        mk_of = [mkt or mk.get(x, "?") for x in tk]
        for x, g in zip(tk, mk_of):
            if g in by: by[g][0] += 1; by[g][1] += x not in in_main
        if t + 1 < N:                                    # 진입일이 있는 앵커만 가격을 본다
            d = dates[t + 1]
            have += sum(x in in_ex and bool(PX.at[d, x]) for x in lack)
            none_at_all += sum(not (x in in_ex and bool(PX.at[d, x])) for x in lack)
            ok = [x for x in tk if x in in_main and bool(P0.at[d, x])]
            noent_main += sum(x in in_main and not bool(P0.at[d, x]) for x in tk)
            drop_cell += len(tk) >= sb.MIN_BASKET and len(ok) < sb.MIN_BASKET
        else:
            none_at_all += sum(x not in in_ex for x in lack); have += sum(x in in_ex for x in lack)
    pc = lambda x, y: round(100 * x / y, 2) if y else 0.0
    return dict(picks=n, not_in_main=miss, pct=pc(miss, n), kospi=f"{by['kospi'][1]}/{by['kospi'][0]}", kosdaq=f"{by['kosdaq'][1]}/{by['kosdaq'][0]}",
                in_extra=have, nowhere=none_at_all, max_in_cell=worst, cells_lt5=drop_cell, main_but_no_entry_px=noent_main)


rows = []
for m in models:
    mid = m["model"]; S = S_ALL[mid].dropna(subset=["score"])
    keep = sorted(lb.dedupe_by_anchor(S_ALL[mid], didx, excl, reg=m["reg_date"])); by_run = dict(tuple(S.groupby("run_id")))
    top10 = [(r, mkt, lb.anchor(r, didx), list(g.nlargest(sb.TOP, "score").ticker)) for r in keep if r in by_run for mkt, g in by_run[r].groupby("market")]
    last20 = set(keep[-20:])
    rows.append(dict(model=mid, basket="성적표 시장별 상위10", runs=len(keep), **count(top10)))
    rows.append(dict(model=mid, basket="성적표 시장별 상위10 · 최근 20 run", runs=len(last20), **count([c for c in top10 if c[0] in last20])))
    # 따라사기: 시장 구분 없이 상위 20 · 게이트 없음 · 등록일부터 (build_cross_sim.picks_by_day_from_scores 를 그대로 쓴다)
    if mid in {x[0] for x in cs.MODELS}:
        reg = {x[0]: x[4] for x in cs.MODELS}[mid]; d = S[S.run_id >= reg].rename(columns={"score": "s"})
        dts = [x for x in dates if x >= "20260601"]
        pk = cs.picks_by_day_from_scores(d, dts, cs.TOPN, set(both.columns) | set(d.ticker)) if len(d) else {}
        c20 = [(day, None, didx[day], v) for day, v in sorted(pk.items())]
        rows.append(dict(model=mid, basket="따라사기 상위20", runs=len(c20), **count(c20)))
        rows.append(dict(model=mid, basket="따라사기 상위20 · 최근 20 run", runs=len(c20[-20:]), **count(c20[-20:])))
    if mid in ("lv_b", "v30"):                           # 돈 잣대: 희석 배지 제외 상위 10, 등록일~ 와 관찰 창(진입 ≥ 20260917) — 개수만
        fl = {r: set(dil.load(asof=r)) for r in keep}
        ops = [(r, mkt, lb.anchor(r, didx), list(g[~g.ticker.isin(fl[r])].sort_values("score", ascending=False).ticker.head(10))) for r in keep if r in by_run for mkt, g in by_run[r].groupby("market")]
        rows.append(dict(model=mid, basket="돈 잣대 희석 제외 상위10", runs=len(keep), **count(ops)))
        w = [c for c in ops if c[2] + 1 < N and dates[c[2] + 1] >= VALUE_BEFORE]
        rows.append(dict(model=mid, basket="돈 잣대 · 관찰 창(진입 0917~)", runs=len({c[0] for c in w}), **count(w)))
T = pd.DataFrame(rows).sort_values(["basket", "pct"], ascending=[True, False], kind="stable")
pd.set_option("display.width", 250, "display.max_rows", 200, "display.max_columns", 30, "display.unicode.east_asian_width", True)
print(f"기준일 {dates[-1]} · 본 표 {len(in_main)}종목 · 보충표 {len(in_ex)}종목 · 제외 run {sorted(excl)}" + (f" · run ≤ {a.asof}" if a.asof else ""))
print(T.to_string(index=False))
if not a.asof: T.to_csv(Path(a.out) / "counts_12.csv", index=False, encoding="utf-8-sig")

if a.values:
    H = sb.H; vals = []
    t_max = min(N - 1 - H - 1, max(i for i, d in enumerate(dates) if d < VALUE_BEFORE) - 1)      # 진입일(t+1) < 20260917 이고 청산일(t+41)이 있는 앵커
    ts = range(min(i for i, d in enumerate(dates) if d >= "20260601"), t_max + 1)
    R = {t: (both.iloc[t + 1 + H] / both.iloc[t + 1] - 1).astype(float) * 100 for t in ts}
    cM = {g: [x for x in main.columns if mk[x] == g] for g in ("kospi", "kosdaq")}; cB = {g: [x for x in both.columns if mk[x] == g] for g in ("kospi", "kosdaq")}
    B0 = {(t, g): R[t].reindex(cM[g]).mean() for t in ts for g in cM}; B1 = {(t, g): R[t].reindex(cB[g]).mean() for t in ts for g in cM}
    for m in models:
        mid = m["model"]
        if m["track"] == "large": continue
        S = S_ALL[mid].dropna(subset=["score"]); keep = [r for r in sorted(lb.dedupe_by_anchor(S_ALL[mid], didx, excl, reg=m["reg_date"])) if lb.anchor(r, didx) in R]
        rec = []
        for r in keep:
            t = lb.anchor(r, didx)
            for g, gm in S[S.run_id == r].groupby("market"):
                x = R[t].reindex(gm.nlargest(sb.TOP, "score").ticker); x0 = x[[i in in_main for i in x.index]].dropna(); x1 = x.dropna()
                rec.append((r, g, x0.mean() if len(x0) >= sb.MIN_BASKET else np.nan, x1.mean() if len(x1) >= sb.MIN_BASKET else np.nan, B0[t, g], B1[t, g]))
        if not rec: continue
        D = pd.DataFrame(rec, columns=["run", "mkt", "p0", "p1", "b0", "b1"])
        for scope in ("두 시장 평균", "kospi", "kosdaq"):
            d = D if scope == "두 시장 평균" else D[D.mkt == scope]
            if not len(d): continue
            e = pd.DataFrame({"r0": d.p0, "r1": d.p1, "e0": d.p0 - d.b0, "e_pick": d.p1 - d.b0, "e_all": d.p1 - d.b1}).groupby(d.run.values).mean()
            v = e.mean()
            vals.append(dict(model=mid, scope=scope, n=len(e), first=e.index.min(), last=e.index.max(), ret_before=v.r0, ret_after=v.r1, d_ret=v.r1 - v.r0,
                             exc_before=v.e0, exc_pick_only=v.e_pick, exc_pick_and_bench=v.e_all, d_exc_pick_only=v.e_pick - v.e0, d_exc_both=v.e_all - v.e0,
                             days_changed=int(((e.r1 - e.r0).abs() > 1e-9).sum()), days_sign_flip=int(((e.e0 > 0) != (e.e_all > 0)).sum())))
    V = pd.DataFrame(vals).round(3)
    print(f"\n값 영향(%p · 40일 보유) — 진입일 < {VALUE_BEFORE} 앵커만 · ls_t1 제외 · 비용 0\n" + V.to_string(index=False))
    if not a.asof: V.to_csv(Path(a.out) / "values_12.csv", index=False, encoding="utf-8-sig")
