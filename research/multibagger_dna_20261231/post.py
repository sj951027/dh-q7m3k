# -*- coding: utf-8 -*-
"""결과를 본 뒤 덧붙인 설명용 표 — 라벨·후보를 바꾸지 않는다. dna.py 의 prep 캐시(--out/cache.pkl)를 읽는다.
  1 구간표: 재료 5분위(+ 60일 변동성)마다 급등·반토막 배수 — 탐색 / 확인
  2 시총 구간(어림 · **2026-07 까지 살아남은 종목만**): 그날 수정종가 × 2026-07 주식 수 × (그때 자본금 ÷ 최근 자본금).
    10년 자료에 그때의 주식 수가 없다(운영 DB 의 과거 행은 지금 주식 수). 무상증자·감자가 있었던 종목은 틀린다.
    운영 DB 에서는 2026-07-15 하루의 shares 칸만 읽는다(가격·그 뒤 날짜는 안 읽음).
  3 직전 흐름: D−90 ~ D−1 을 구간으로 나눠 급등 종목과 같은 날 시장 중앙값의 거래대금·가격·고저폭
"""
import argparse, json, pickle, sqlite3, sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dna


def lifts(G, rk, bins):
    av = np.isfinite(rk) & G["U"]; e, h = dna.expect(G["up"], av), dna.expect(G["dn"], av); o = []
    for lo, hi in bins:
        with np.errstate(invalid="ignore"): f = av & (rk > lo) & (rk <= hi)
        o.append((int(f.sum()), (G["up"] & f).sum() / f.sum() * 100, (G["up"] & f).sum() / (e * f).sum(), (G["dn"] & f).sum() / (h * f).sum()))
    return o


def capital(D):
    """종목별 (공개일, 자본금) — 연결 우선, 원본 보고서 값."""
    rows = []
    for db in ("dart_hist_2016_2022.db", "dart_hist.db"):
        con = sqlite3.connect(f"file:{dna.EQDB.parent / db}?mode=ro", uri=True)
        for t, y, rp, fs, it in con.execute("SELECT stock_code, year, reprt, fs, items FROM reports WHERE status='000' AND api='ALL' AND items LIKE '%IssuedCapital%'"):
            v = [x for x in json.loads(it) if x.get("sj_div") == "BS" and str(x.get("account_id", "")).endswith("_IssuedCapital")]
            try: rows.append((t, y, rp, fs != "CFS", float(v[0]["thstrm_amount"])))
            except (IndexError, ValueError): pass
        con.close()
    c = pd.DataFrame(rows, columns=["ticker", "year", "reprt", "o", "cap"]).sort_values("o").drop_duplicates(["ticker", "year", "reprt"]); c["year"] = c.year.astype(int)
    con = sqlite3.connect(f"file:{dna.EQDB}?mode=ro", uri=True); a = pd.read_sql("SELECT ticker, year, reprt, avail_dt FROM earnings_q_10y", con); con.close()
    return c[c.cap > 0].merge(a, on=["ticker", "year", "reprt"]).sort_values(["ticker", "avail_dt"])


def mcap(D):
    con = sqlite3.connect(f"file:{dna.ROOT.parent / 'dh-q7m3k-data' / 'ohlcv.db'}?mode=ro", uri=True)
    sh = dict(con.execute("SELECT ticker, shares FROM daily_ohlcv WHERE date='20260715'")); con.close()
    M = np.full(D["C"].shape, np.nan); col = {t: j for j, t in enumerate(D["tick"])}
    for t, g in capital(D).groupby("ticker"):
        g = g[g.avail_dt <= "20260930"]
        if t not in col or not sh.get(t) or not len(g): continue
        i = np.searchsorted(D["dates"], g.avail_dt.values); x = np.full(len(D["dates"]), np.nan)
        for k, a in enumerate(i): x[a:] = g.cap.values[k]
        M[:, col[t]] = D["C"][:, col[t]] * sh[t] * x / g.cap.values[-1]
    return M


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", required=True); out = Path(ap.parse_args().out)
    D, F, P = pickle.load(open(out / "cache.pkl", "rb")); M = mcap(D); q5 = [(k / 5, (k + 1) / 5) for k in range(5)]; res = {}
    for part in "EC":
        G = dna.grid(D, F, P, part); t = G["idx"] - 1; rk = dict(G["rk"]); rk["vol60"] = pd.DataFrame(np.where(G["U"], F["vol60"][t], np.nan)).rank(axis=1, pct=True).values
        mc = np.where(G["U"], M[t], np.nan); rk["시총(어림)"] = pd.DataFrame(mc).rank(axis=1, pct=True).values
        print(f"\n[{part}] 5분위(1=낮음)  급등 배수 / 반토막 배수")
        for k, v in rk.items():
            L = lifts(G, v, q5); res[f"{part}|{k}"] = L; print(f"{k:9s}", "  ".join(f"{a[2]:.2f}/{a[3]:.2f}" for a in L))
        av = np.isfinite(mc); e, h = dna.expect(G["up"], av), dna.expect(G["dn"], av); print("시총(어림) 있는 칸 %.0f%% · 폐지 %.1f%%" % (av[G["U"]].mean() * 100, (av & D["dl"]).sum() / av.sum() * 100))
        for lo, hi, nm in ((0, 5e10, "~500억"), (5e10, 1e11, "500~1,000억"), (1e11, 3e11, "1,000~3,000억"), (3e11, 1e12, "3,000억~1조"), (1e12, 1e13, "1~10조"), (1e13, 1e16, "10조~")):
            with np.errstate(invalid="ignore"): f = av & (mc >= lo) & (mc < hi)
            print(f"  {nm:12s} n={int(f.sum()):7d} 급등률 {(G['up'] & f).sum() / f.sum() * 100:5.2f}%  급등 {(G['up'] & f).sum() / (e * f).sum():.2f}  반토막 {(G['dn'] & f).sum() / (h * f).sum():.2f}")
        # 직전 흐름
        C, val = D["C"], pd.DataFrame(D["C"] * D["V"]); up, U = G["up"], G["U"]; ref = val.rolling(120, min_periods=90).mean().shift(90).values[t]      # D−210 ~ D−91 평균 = 1
        ri, cj = np.nonzero(up); print("  구간(D−)   거래대금 배율: 사건 / 시장   종가(D−91=1): 사건 / 시장")
        for a, b in ((90, 61), (60, 41), (40, 21), (20, 11), (10, 6), (5, 1)):
            w = b - a - 1; w = a - b + 1
            x = np.where(U, val.rolling(w, min_periods=max(1, int(w * .75))).mean().values[G["idx"] - b] / ref, np.nan); y = np.where(U, C[G["idx"] - b] / C[G["idx"] - 91], np.nan)
            mx, my = np.nanmedian(x, 1), np.nanmedian(y, 1); print(f"  {a:3d}~{b:3d}   {np.nanmedian(x[ri, cj]):.2f} / {np.median(mx[ri]):.2f}      {np.nanmedian(y[ri, cj]):.3f} / {np.median(my[ri]):.3f}")
        # 실적을 모르는 칸
        k = G["st"] > 0; dl = D["dl"][None, :]
        for nm, m in (("실적 앎", U & k), ("실적 모름", U & ~k), ("실적 모름·폐지", U & ~k & dl)): print(f"  {nm}: n={int(m.sum())} 급등 {up[m].mean() * 100:.2f}% 반토막 {G['dn'][m].mean() * 100:.2f}%")
    json.dump(res, open(out / "post.json", "w", encoding="utf-8"), ensure_ascii=False)


if __name__ == "__main__":
    main()
