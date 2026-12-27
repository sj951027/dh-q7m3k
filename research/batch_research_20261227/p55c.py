# -*- coding: utf-8 -*-
"""P55-다 — 대형 500 추정 실적 상향 대 하향: 로컬 자료로 무엇을 잴 수 있나(SPEC.md §4). 개수만 — 수익 없음. 읽기 전용.
사용: python -X utf8 p55c.py --cache <폴더>"""
import argparse, json
from common import *

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--cache", required=True); a = ap.parse_args(); D = [str(x) for x in np.load(Path(a.cache) / "px10y.npz")["D"]]
    con = ro(DATA / "ohlcv.db"); cols = [r[1] for r in con.execute("PRAGMA table_info(consensus_daily)")]; C = pd.read_sql("SELECT date, ticker, opinion_score, target_price FROM consensus_daily", con); con.close()
    C["tp"] = C.target_price.where(C.opinion_score.notna() | (C.date >= "20260917")); con = ro(REPO / "history.db"); L = pd.read_sql("SELECT run_id, ticker, is_pref FROM large_universe", con); con.close(); runs = sorted(L.run_id.unique()); con = ro(DATA / "ohlcv.db"); SH = pd.read_sql("SELECT date, ticker, shares FROM daily_ohlcv WHERE date IN ('20260727','20260803','20260810','20260824','20260831','20260907')", con); con.close(); SD = sorted(SH.date.unique()); snaps = sorted(C.date.unique())
    print("consensus_daily 칸:", cols, "→ 추정 실적(EPS·이익 추정) 칸 없음"); rows = []; P = C.pivot(index="ticker", columns="date", values="tp"); O = C.pivot(index="ticker", columns="date", values="opinion_score")
    for n, s in enumerate(snaps):
        u = [r for r in runs if r <= s]; big = L[L.run_id == u[-1]].ticker; x = P[s].reindex(big); r = dict(snap=s, universe_run=u[-1], covered=int(x.notna().sum()), no_row=int((~big.isin(P.index[C.pivot(index="ticker", columns="date", values="date")[s].reindex(P.index).notna()])).sum()))
        back = [q for q in snaps[:n] if s <= END and abs((pd.Timestamp(s) - pd.Timestamp(q)).days - 28) <= 3]         # 상향·하향은 시세 끝(9/11)까지만 센다
        if back:
            y = P[back[-1]].reindex(big); sh = [SH[SH.date == max(z for z in SD if z <= t)].set_index("ticker").shares.reindex(big) for t in (s, back[-1])]; q = sh[0] / sh[1]; split = (q > 1.5) | (q < .67); g = x.notna() & y.notna() & ~split; c = x[g] / y[g] - 1; o = O[s].reindex(big) - O[back[-1]].reindex(big)
            r.update(prev=back[-1], pair=int(g.sum()), split=int((split & x.notna()).sum()), up=int((c > 0).sum()), same=int((c == 0).sum()), down=int((c < 0).sum()), up5=int((c >= .05).sum()), down5=int((c <= -.05).sum()), over50=int((c.abs() > .5).sum()), op_up=int((o > .001).sum()), op_down=int((o < -.001).sum()))
        i = int(np.searchsorted(D, s)); r["closed20"], r["closed40"] = i + 21 < len(D), i + 41 < len(D); rows.append(r)
    X = pd.DataFrame(rows); pd.set_option("display.width", 220); pd.set_option("display.max_columns", 30); print(X.to_string(index=False)); Y = X[X.pair.notna()]
    S = dict(snapshots=len(X), first=snaps[0], last=snaps[-1], covered_med=float(X.covered.median()), pairs=len(Y), up_med=float(Y.up.median()), down_med=float(Y.down.median()), same_med=float(Y.same.median()), closed20=int((X.closed20 & X.pair.notna()).sum()), closed40=int((X.closed40 & X.pair.notna()).sum()), nonoverlap=int(np.ceil(len(Y) / 4)))
    print(S); json.dump(dict(summary=S, rows=json.loads(X.to_json(orient="records"))), open(OUT / "p55c.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
