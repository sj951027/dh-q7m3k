# -*- coding: utf-8 -*-
"""가격 조인률과 우측 꼬리 축 ①의 표본 수 — **개수만** (2026-12-26 · 읽기 전용)

수익률·도달률·낙폭은 계산도 출력도 하지 않는다. 진입 뒤 가격을 만지는 곳은 하나 — '±35% 가 낀 창'의 건수(D102)이고, 뒤쪽 창은 오른 쪽/내린 쪽을 가르지 않은 합계만 적는다.
정의 정본: research/DESIGN_right_tail_track_20261220.md §2 + 고친 기록(12/25 · D102).
사용: python -X utf8 research/earnings_q_10y_20261226/count_events.py [--db 경로]
"""
import argparse, collections as C, sys, time
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent; sys.path[:0] = [str(HERE), str(HERE.parents[0])]; sys.dont_write_bytecode = True
import build as B              # noqa: E402
from lib import tenyr          # noqa: E402

END = "20260911"; BROKEN = ("052670", "084440"); NEW_END = "20231231"; FIRST = "20160501"
AMT_MIN = 5e8; JUMP = 0.35; REPEAT = 120; H = (60, 120); MIN_CELL = 20


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--db", default=str(B.OUT)); a = ap.parse_args(); t0 = time.time()
    con = B.open_ro(a.db); E = pd.read_sql("SELECT * FROM earnings_q_10y ORDER BY ticker, rcept_dt, year, reprt_ord", con); con.close()
    P = tenyr.load_panel(); D = np.array(P.dates); last = int(np.searchsorted(D, END, side="right")) - 1
    assert D[last] == END
    pc = B.open_ro(tenyr.DB); allt = {t for t, in pc.execute("SELECT DISTINCT ticker FROM prices")}; pc.close()
    tix = {t: j for j, t in enumerate(P.tick)}; mk = P.meta.market.reindex(P.tick).fillna("").values; dele = P.meta.note.reindex(P.tick).fillna("").str.contains("delisted").values
    CU, VU = P.CU, P.VU
    AMT = (P.cu * P.vu).rolling(20, min_periods=15).mean().values; MA = P.cu.rolling(120, min_periods=100).mean().values
    with np.errstate(invalid="ignore"):
        chg = (P.cu / P.cu.ffill().shift(1) - 1).values; big = np.abs(chg) > JUMP
        ok = (CU >= 1000) & (VU > 0) & (np.vstack([VU[1:], np.zeros((1, VU.shape[1]))]) > 0) & ~np.isnan(np.vstack([CU[1:], np.full((1, CU.shape[1]), np.nan)]))
        liq = ok & (AMT >= AMT_MIN); trend = liq & (CU > MA)
    cb = np.vstack([np.zeros((1, big.shape[1]), int), np.cumsum(big, axis=0)])            # cb[b]-cb[a] = [a, b) 안의 건수

    # --- 조인률(전체 행) ---
    E["pos"] = np.searchsorted(D, E.rcept_dt.values, side="left"); E["j"] = E.ticker.map(tix).fillna(-1).astype(int)
    E["yr"] = E.rcept_dt.str[:4]; E["px_any"] = E.ticker.isin(allt); E["uni"] = (E.j >= 0) & ~E.ticker.isin(BROKEN); E["intime"] = E.pos <= last
    p = np.minimum(E.pos.values, len(D) - 1); j = E.j.values
    E["bar"] = E.uni & E.intime & ~np.isnan(CU[p, j]); E["traded"] = E.bar & (VU[p, j] > 0); E["ma"] = E.bar & ~np.isnan(MA[p, j])
    print(f"\n[조인] 실적 행 {len(E):,}(종목 {E.ticker.nunique():,}) · 가격 DB 에 종목 있음 {E.px_any.sum():,} · 정리 유니버스(깨진 둘 제외) {E.uni.sum():,} · 사건일 ≤ {END} {(E.uni & E.intime).sum():,}"
          f" · 그날 가격 행 있음 {E.bar.sum():,} · 거래됨 {E.traded.sum():,} · 120일 평균 가능 {E.ma.sum():,}")
    base = E[E.uni & E.intime]; print(f"  유니버스·기간 안 조인률: 가격 행 {base.bar.mean():.2%} · 거래됨 {base.traded.mean():.2%} · 120일 평균 {base.ma.mean():.2%}")
    print(base.groupby("yr").agg(행=("bar", "size"), 종목=("ticker", "nunique"), 가격행=("bar", "mean"), 거래됨=("traded", "mean"), 평균가능=("ma", "mean"), strict=("strict_pit", "mean")).round(4).to_string())
    miss = base[~base.bar]; print("  가격 행 없는 까닭:", dict(C.Counter("상장 전" if not (~np.isnan(CU[:p_ + 1, j_])).any() else "마지막 시세 뒤" if not (~np.isnan(CU[p_:, j_])).any() else "중간 빈 날" for p_, j_ in zip(miss.pos, miss.j))))
    out_u = E[~E.uni]; print("  유니버스 밖 행:", dict(C.Counter("깨진 가격(052670·084440)" if t in BROKEN else "가격 DB 에 없음" if t not in allt else "금융·스팩·우선주·코넥스 등" for t in out_u.ticker)))

    # --- 사건(전년 같은 분기 적자 → 이번 분기 흑자) ---
    ev = E[(E.q_op_prev < 0) & (E.q_op > 0)].copy(); print(f"\n[사건] 부호 전환 전체 {len(ev):,} · 정확히 0 인 값이 낀 행 {(E.q_op.eq(0) | E.q_op_prev.eq(0)).sum()} · 대조용: 흑자 지속 {((E.q_op_prev > 0) & (E.q_op > 0)).sum():,} · 적자 지속 {((E.q_op_prev < 0) & (E.q_op < 0)).sum():,} · 적자 전환 {((E.q_op_prev > 0) & (E.q_op < 0)).sum():,}")

    def funnel(X, h):
        """설계 순서대로 걸러 단계별 개수와 남은 사건."""
        s = [("전환", len(X))]; X = X[X.uni & (X.rcept_dt >= FIRST)]; s.append(("유니버스", len(X)))
        X = X[X.pos + 1 + h <= last]; s.append((f"창 {h}일이 {END} 안", len(X)))
        q, k = X.pos.values, X.j.values
        X = X[ok[q, k]]; s.append(("가드", len(X))); X = X[liq[X.pos, X.j]]; s.append(("거래대금 5억", len(X))); X = X[trend[X.pos, X.j]]; s.append(("120일 평균 위", len(X)))
        keep, prev = [], {}
        for ix, q, k in sorted(zip(X.index, X.pos, X.j), key=lambda z: (z[2], z[1])):
            if k in prev and q <= prev[k] + 1 + REPEAT: continue
            prev[k] = q; keep.append(ix)
        X = X.loc[keep]; s.append(("120일 안 반복 제외", len(X)))
        q, k = X.pos.values, X.j.values; pre = cb[q + 1, k] - cb[np.maximum(q - 120, 0), k] > 0; post = cb[q + 2 + h, k] - cb[q + 1, k] > 0
        s += [("±35% 가 앞 창에", int(pre.sum())), ("±35% 가 뒤 창에만", int((post & ~pre).sum()))]; X = X[~(pre | post)]; s.append(("남음", len(X)))
        return s, X

    sets = {"주(1~3분기 · 전부)": ev.reprt != "Y", "주(1~3분기 · strict)": (ev.reprt != "Y") & (ev.strict_pit == 1), "병기(4분기 · 전부)": ev.reprt == "Y", "병기(4분기 · strict)": (ev.reprt == "Y") & (ev.strict_pit == 1)}
    res = {}
    for h in H:
        print(f"\n[깔때기 · 창 {h}일]")
        for nm, m in sets.items():
            s, X = funnel(ev[m], h); res[nm, h] = X; new = X[X.rcept_dt <= NEW_END]
            print(f"  {nm}: " + " → ".join(f"{a_} {b_:,}" for a_, b_ in s) + f" | 새 기간(~2023-12) {len(new):,} · 새 기간 분기 블록 {new.rcept_dt.map(qtr).nunique()} · 전체 블록 {X.rcept_dt.map(qtr).nunique()} · 종목 {X.ticker.nunique():,}")
    X = res["주(1~3분기 · 전부)", 60]
    print("\n[해별 · 주 60일] ", {y: (len(g), int(g.strict_pit.sum())) for y, g in X.groupby("yr")}, "(전부, strict)")
    print("[시장(현재 상장)] ", dict(C.Counter(mk[X.j])), "· 상폐 종목", int(dele[X.j].sum()), "· 보고서별", dict(C.Counter(X.reprt)), "· 기준", dict(C.Counter(X.fs)))
    print("[표시가 붙은 사건 · 주 60일] ", {c: int(X[c].fillna(0).sum()) for c in X.columns if c.startswith(("f_", "dx_sum", "dx_prev_sign"))}, "· 정정 이력", int(X.dx_amend_dt.notna().sum()), "· 전년과 연결/별도가 다름", int((X.prev_fs.notna() & (X.prev_fs != X.fs)).sum()), "· 전년 보고서 없음", int(X.prev_fs.isna().sum()), "· 접수 2023-04 뒤", int((X.rcept_dt >= "20230401").sum()), "· 전년 분기 출처", dict(C.Counter(X.prev_src)))
    # 대조군 칸 크기(같은 날·시장·거래대금 3분위) — 개수만
    evday = C.defaultdict(set); [evday[q].add(k) for q, k in zip(ev.pos, ev.j) if k >= 0]
    mkt = np.where(mk == "KOSPI", 0, 1); relax = 0; size = []; tiny = 0
    for q, k in zip(X.pos, X.j):
        g = np.where(ok[q] & ~np.isnan(AMT[q]))[0]; ter = np.full(ok.shape[1], -1); ter[g] = np.floor(pd.Series(AMT[q, g]).rank(pct=True).values * 3 - 1e-9).astype(int)
        c = trend[q].copy(); c[list(evday[q])] = False; c &= mkt == mkt[k]; n = int((c & (ter == ter[k])).sum())
        if n < MIN_CELL: relax += 1; n = int(c.sum()); tiny += n < MIN_CELL
        size.append(n)
    print(f"[대조군 칸 · 주 60일] 3분위를 푼 사건 {relax}/{len(X)} · 풀어도 {MIN_CELL} 미만 {tiny} · 칸 크기 중앙 {int(np.median(size))} · 최소 {min(size)}")
    # 정의가 갈리는 곳의 영향(개수만)
    print(f"[경계] 전년 값이 0 이하(E4 정의)로 바꾸면 더 드는 부호 전환 {int(((E.q_op_prev == 0) & (E.q_op > 0)).sum())} · 접수일이 비거래일인 사건 {int((D[np.minimum(X.pos, len(D) - 1)] != X.rcept_dt.values).sum())}/{len(X)}")
    out = HERE / "out"; out.mkdir(exist_ok=True)
    pd.concat([x.assign(set=k[0], h=k[1]) for k, x in res.items()])[["set", "h", "ticker", "year", "reprt", "rcept_dt", "avail_dt", "strict_pit"]].to_csv(out / "events_no_returns.csv", index=False, encoding="utf-8-sig", lineterminator="\n")
    print(f"{time.time() - t0:.0f}s")


def qtr(d):
    return f"{d[:4]}Q{(int(d[4:6]) + 2) // 3}"


if __name__ == "__main__":
    main()
