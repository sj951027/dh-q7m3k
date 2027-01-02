# -*- coding: utf-8 -*-
"""독립 재계산 — PREREGISTER.md 만 보고 쓴 코드(duel.py · out/ 을 보지 않고 작성).
읽기 전용: ohlcv_10y.db(index_daily · prices · meta) + ohlcv.db(market_daily 만), 모든 쿼리에 date <= CUTOFF.
쓰기: 이 폴더의 recalc_out.json 뿐.
"""
import json, sqlite3, sys
from pathlib import Path
import numpy as np, pandas as pd

CUTOFF = "20261103"
EVAL_START = "20160104"
SPLIT = "20210101"
INCLUDE_INITIAL_STUB = "--stub" in sys.argv   # 첫 실행 때의 해석을 다시 보려면 --stub (결과 파일은 recalc_out_stub.json)
HERE = Path(__file__).resolve().parent
DATA = Path("C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k-data")
DB10 = DATA / "ohlcv_10y.db"
DBL = DATA / "ohlcv.db"

# 정리 유니버스 규칙(research/lib/tenyr.py 의 규칙을 읽고 직접 옮김)
FIN_KW = ['금융', '은행', '증권', '보험', '캐피탈', '캐피털', '카드', '손해보험', '생명', '화재', '저축', '여신', '신탁',
          '리츠', 'REIT', '부동산투자', '스팩', 'SPAC']
FIN_TICKERS = {'055550', '001450'}
MARKETS = ("KOSPI", "KOSDAQ", "KOSDAQ GLOBAL")


def ro(p):
    return sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)


def in_universe(t, m, n):
    if m not in MARKETS or not t.endswith("0") or t in FIN_TICKERS:
        return False
    for k in FIN_KW:
        if k in ("SPAC", "REIT"):
            if k in n.upper():
                return False
        elif k in n:
            return False
    return True


# ---------- 자료 ----------
def load_index():
    c = ro(DB10)
    a = pd.read_sql("SELECT date, close FROM index_daily WHERE series='KOSPI' AND date <= ? ORDER BY date", c, params=(CUTOFF,))
    c.close()
    last10 = a.date.max()
    c = ro(DBL)
    b = pd.read_sql("SELECT date, close FROM market_daily WHERE series='KOSPI' AND date <= ? AND date > ? ORDER BY date", c,
                    params=(CUTOFF, last10))
    c.close()
    s = pd.concat([a, b]).dropna().set_index("date")["close"].sort_index()
    assert s.index.is_unique and s.index.max() <= CUTOFF
    return s, last10


def load_breadth():
    c = ro(DB10)
    px = pd.read_sql("SELECT ticker, date, close, volume FROM prices WHERE date <= ?", c, params=(CUTOFF,))
    meta = pd.read_sql("SELECT ticker, name, market FROM meta", c).set_index("ticker")
    c.close()
    assert px.date.max() <= CUTOFF
    last_px = px.date.max()
    ticks = sorted(px.ticker.unique())
    keep = [t for t in ticks if in_universe(t, meta.market.get(t), (meta.name.get(t) or ""))]
    px = px[px.ticker.isin(keep)]
    close = px.pivot(index="date", columns="ticker", values="close").sort_index()
    close = close.where(close > 0)
    vol = px.pivot(index="date", columns="ticker", values="volume").reindex(close.index).fillna(0)
    ma60 = close.rolling(60, min_periods=60).mean()          # 60일 종가가 다 있어야 값이 생김
    valid = (vol > 0) & (close >= 1000) & ma60.notna() & close.notna()
    above = valid & (close > ma60)
    n_valid = valid.sum(axis=1)
    breadth = above.sum(axis=1) / n_valid.where(n_valid > 0)
    return breadth, n_valid, len(keep), last_px


# ---------- 스위치 ----------
def switches(ks, breadth, n_valid):
    r20 = ks / ks.shift(20) - 1
    base = (r20 <= -0.05)
    # A 히스테리시스 — 자료 첫날부터 굴림
    st, out = False, []
    for x in r20.values:
        if x == x:
            if (not st) and x <= -0.05:
                st = True
            elif st and x >= 0.0:
                st = False
        out.append(st)
    A = pd.Series(out, index=ks.index)
    # B
    ma200 = ks.rolling(200, min_periods=200).mean()
    lr = np.log(ks / ks.shift(1))
    rv = lr.rolling(20, min_periods=20).std()                 # 표본 표준편차(ddof=1)
    q80 = rv.shift(1).rolling(252, min_periods=252).quantile(0.8)   # t-252..t-1, 선형 보간
    B = (ks < ma200) & (rv >= q80)
    # C
    br = breadth.reindex(ks.index); nv = n_valid.reindex(ks.index).fillna(0)
    C = (br <= 0.30) & (nv >= 300)
    return pd.DataFrame({"base": base, "A": A, "B": B, "C": C}).astype(bool), r20, br, nv


# ---------- 지그재그 ----------
def zigzag(px, th=0.15):
    """px: 평가 창의 종가. 반환: 확정된 전환점 목록 [(위치, 'H'|'L')], 끝 상태."""
    v = px.values; n = len(v)
    hi = lo = 0; direction = None; piv = []
    for i in range(1, n):
        if direction is None:
            if v[i] > v[hi]: hi = i
            if v[i] < v[lo]: lo = i
            if v[i] <= v[hi] * (1 - th):
                piv.append((hi, "H")); direction = "down"; lo = i
            elif v[i] >= v[lo] * (1 + th):
                piv.append((lo, "L")); direction = "up"; hi = i
        elif direction == "down":
            if v[i] < v[lo]: lo = i
            elif v[i] >= v[lo] * (1 + th):
                piv.append((lo, "L")); direction = "up"; hi = i
        else:
            if v[i] > v[hi]: hi = i
            elif v[i] <= v[hi] * (1 - th):
                piv.append((hi, "H")); direction = "down"; lo = i
    return piv, direction, (lo if direction == "down" else hi)


def legs_from(piv, direction, ext, n):
    """하락 구간 (peak, low, ongoing) · 상승 구간 (first_day, last_day, low_pos, ongoing)."""
    downs, ups = [], []
    if piv and piv[0][1] == "H" and piv[0][0] > 0:
        ups.append((0, piv[0][0], None, False))               # 시작일~첫 고점: 저점이 없는 첫 상승 구간
    # (대조 뒤 고침) 처음엔 '시작일~첫 저점'(20160104~20160212, −4.35%)을 하락 구간으로 넣었다.
    # 글의 정의(고점에서 15% 이상 내려야 하락 구간)에 맞지 않는 내 쪽 잘못이라 뺐다 — 이 날들은 상승·하락 어느 쪽도 아님.
    if INCLUDE_INITIAL_STUB and piv and piv[0][1] == "L" and piv[0][0] > 0:
        downs.append((0, piv[0][0], False, True))
    for (p0, k0), (p1, k1) in zip(piv, piv[1:]):
        if k0 == "H":
            downs.append((p0, p1, False, False))
        else:
            ups.append((p0 + 1, p1, p0, False))
    if piv:
        p0, k0 = piv[-1]
        if k0 == "H":          # 하락 진행 중: 고점~현재까지의 최저점
            downs.append((p0, ext, True, False))
        else:                  # 상승 진행 중: 저점 다음 날~창 끝
            ups.append((p0 + 1, n - 1, p0, True))
    return downs, ups


# ---------- 지표 ----------
def metrics(sw_all, ks_all, start, end, names):
    idx = ks_all.index
    mask = (idx >= start) & (idx <= end)
    pos = np.where(mask)[0]
    dates = idx[pos]; px = ks_all.iloc[pos]; n = len(pos)
    piv, direction, ext = zigzag(px)
    downs, ups = legs_from(piv, direction, ext, n)
    pv = px.values
    half = np.where(dates < SPLIT, "front", "back")
    res = {"window": [dates[0], dates[-1]], "n_days": int(n),
           "n_days_front": int((half == "front").sum()), "n_days_back": int((half == "back").sum()),
           "front_range": [dates[half == "front"][0], dates[half == "front"][-1]],
           "back_range": [dates[half == "back"][0], dates[half == "back"][-1]],
           "pivots": [[dates[p], k, float(pv[p])] for p, k in piv], "zigzag_end_state": direction,
           "down_legs": [], "up_legs": [], "models": {}}
    for (p, l, ongoing, pre) in downs:
        res["down_legs"].append({"peak": dates[p], "low": dates[l], "drop_pct": round((pv[l] / pv[p] - 1) * 100, 3),
                                 "days": int(l - p), "ongoing": bool(ongoing), "peak_before_window": bool(pre),
                                 "half": "front" if dates[p] < SPLIT else "back"})
    for (a, b, lp, ongoing) in ups:
        res["up_legs"].append({"first_day": dates[a], "last_day": dates[b], "low": (dates[lp] if lp is not None else None),
                               "days": int(b - a + 1), "ongoing": bool(ongoing)})
    up_flag = np.zeros(n, bool); up_early = np.zeros(n, bool)
    for (a, b, lp, _o) in ups:
        up_flag[a:b + 1] = True
        if lp is not None:
            up_early[a:min(b, lp + 20) + 1] = True

    for m in names:
        s_full = sw_all[m].values
        s = s_full[pos]
        tr = np.zeros(n, bool); tr[1:] = s[1:] != s[:-1]
        tpos = np.where(tr)[0]
        gap_next = np.full(len(tpos), np.inf); gap_next[:-1] = np.diff(tpos) if len(tpos) > 1 else []
        re10 = gap_next <= 10
        # 켜짐 묶음 길이
        runs = []; cur = 0
        for x in s:
            if x: cur += 1
            elif cur: runs.append(cur); cur = 0
        if cur: runs.append(cur)
        eps = []
        for (p, l, ongoing, pre) in downs:
            seg = s[p:l + 1]; on = np.where(seg)[0]
            full = (pv[l] / pv[p] - 1) * 100
            if len(on):
                d = int(on[0]); cum = (pv[p + d] / pv[p] - 1) * 100; rem = (pv[l] / pv[p + d] - 1) * 100
                eps.append({"peak": dates[p], "low": dates[l], "first_alarm": dates[p + d], "delay": d,
                            "cum_drop_pct": round(cum, 4), "remain_pct": round(rem, 4), "full_drop_pct": round(full, 4),
                            "on_ratio": round(float(seg.mean()), 4), "on_days": int(seg.sum()), "seg_days": int(len(seg)),
                            "ongoing": bool(ongoing), "half": "front" if dates[p] < SPLIT else "back"})
            else:
                eps.append({"peak": dates[p], "low": dates[l], "first_alarm": None, "delay": None,
                            "cum_drop_pct": round(full, 4), "remain_pct": 0.0, "full_drop_pct": round(full, 4),
                            "on_ratio": 0.0, "on_days": 0, "seg_days": int(len(seg)),
                            "ongoing": bool(ongoing), "half": "front" if dates[p] < SPLIT else "back"})
        out = {"episodes": eps}
        for part in ("all", "front", "back"):
            hm = np.ones(n, bool) if part == "all" else (half == part)
            nd = int(hm.sum())
            tsel = hm[tpos]
            nt = int(tsel.sum()); nre = int((re10 & tsel).sum())
            pe = [e for e in eps if part == "all" or e["half"] == part]
            um = up_flag & hm
            early = um & up_early; late = um & ~up_early
            out[part] = {
                "n_days": nd, "n_trans": nt, "trans_per_yr": round(nt / nd * 252, 4),
                "n_re10": nre, "re10_ratio": (round(nre / nt, 4) if nt else None),
                "W_re10_per_yr": round(nre / nd * 252, 4),
                "n_down_legs": len(pe),
                "D_mean_abs_cum_drop_pct": (round(float(np.mean([abs(e["cum_drop_pct"]) for e in pe])), 4) if pe else None),
                "up_days": int(um.sum()), "up_on_days": int((s & um).sum()),
                "F_up_on_ratio": (round(float((s & um).sum() / um.sum()), 6) if um.sum() else None),
                "up_early_days": int(early.sum()), "up_early_on_days": int((s & early).sum()),
                "up_late_days": int(late.sum()), "up_late_on_days": int((s & late).sum()),
                "on_days": int((s & hm).sum()), "on_ratio": round(float((s & hm).sum() / nd), 4),
            }
        out["all"]["mean_on_run_len"] = (round(float(np.mean(runs)), 3) if runs else None)
        out["all"]["n_on_runs"] = len(runs)
        b = sw_all["base"].values[pos]
        out["all"]["base_on_covered"] = (round(float((s & b).sum() / b.sum()), 4) if b.sum() else None)
        res["models"][m] = out
    return res


def verdict(res, cands):
    EPS = 1e-9
    out = {}
    base = res["models"]["base"]
    for m in cands:
        signs = {}
        for part in ("front", "back"):
            for ax, key in (("W", "W_re10_per_yr"), ("D", "D_mean_abs_cum_drop_pct"), ("F", "F_up_on_ratio")):
                a, b = res["models"][m][part][key], base[part][key]
                if a is None or b is None:
                    signs[(part, ax)] = "na"
                else:
                    signs[(part, ax)] = "better" if a < b - EPS else ("worse" if a > b + EPS else "same")
        na = any(v == "na" for v in signs.values())
        ok = (not na) and all(v in ("better", "same") for v in signs.values()) and \
            all(any(signs[(p, ax)] == "better" for ax in "WDF") for p in ("front", "back"))
        tags = []
        if not ok:
            ax_both_better = [ax for ax in "WDF" if signs[("front", ax)] == "better" and signs[("back", ax)] == "better"]
            ax_both_worse = [ax for ax in "WDF" if signs[("front", ax)] == "worse" and signs[("back", ax)] == "worse"]
            if ax_both_better and ax_both_worse:
                tags.append("맞바꿈(좋아짐 %s / 나빠짐 %s)" % (",".join(ax_both_better), ",".join(ax_both_worse)))
            cross = [ax for ax in "WDF" if {signs[("front", ax)], signs[("back", ax)]} == {"better", "worse"}]
            if cross:
                tags.append("엇갈림(%s)" % ",".join(cross))
            if na:
                tags.append("D 잴 수 없음")
        out[m] = {"signs": {f"{p}_{ax}": v for (p, ax), v in signs.items()},
                  "verdict": "교체 후보" if ok else "기각", "tags": tags}
    out["overall"] = "교체 후보 있음" if any(v["verdict"] == "교체 후보" for v in out.values()) else "현행 유지"
    return out


def main():
    ks, last10_idx = load_index()
    breadth, n_valid, n_univ, last_px = load_breadth()
    sw, r20, br, nv = switches(ks, breadth, n_valid)
    assert ks.index.max() <= CUTOFF and breadth.index.max() <= CUTOFF
    main_end = last_px                     # 주 창 끝 = prices 의 마지막 거래일(후보 C 가 존재하는 마지막 날)
    info = {"cutoff": CUTOFF, "index_first": ks.index[0], "index_last": ks.index[-1],
            "index_daily_last": last10_idx, "prices_last": last_px, "universe_tickers": n_univ,
            "index_dates_missing_in_prices_in_main": [d for d in ks.index if EVAL_START <= d <= main_end and d not in breadth.index],
            "prices_dates_missing_in_index_in_main": [d for d in breadth.index if EVAL_START <= d <= main_end and d not in ks.index],
            "breadth_min_valid_in_main": int(nv[(ks.index >= EVAL_START) & (ks.index <= main_end)].min())}
    main_res = metrics(sw, ks, EVAL_START, main_end, ["base", "A", "B", "C"])
    alt_res = metrics(sw, ks, EVAL_START, last10_idx, ["base", "A", "B", "C"])   # 주 창 끝을 index_daily 마지막 날로 본 변형
    aux_res = metrics(sw, ks, EVAL_START, CUTOFF, ["base", "A", "B"])
    out = {"info": info,
           "main": main_res, "main_verdict": verdict(main_res, ["A", "B", "C"]),
           "main_alt_end_index_last": alt_res, "main_alt_verdict": verdict(alt_res, ["A", "B", "C"]),
           "aux": aux_res, "aux_verdict_reference_only": verdict(aux_res, ["A", "B"])}
    out["info"]["include_initial_stub"] = INCLUDE_INITIAL_STUB
    (HERE / ("recalc_out_stub.json" if INCLUDE_INITIAL_STUB else "recalc_out.json")).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    def show(tag, res, names):
        print(f"== {tag} {res['window']} n={res['n_days']} (앞 {res['n_days_front']} · 뒤 {res['n_days_back']})")
        print("pivots:", [(d, k) for d, k, _ in res["pivots"]], "끝상태", res["zigzag_end_state"])
        for m in names:
            for part in ("all", "front", "back"):
                x = res["models"][m][part]
                print(f"{m:5s}{part:6s} 전환 {x['n_trans']:3d} ({x['trans_per_yr']:.2f}/y) 재전환 {x['n_re10']:3d} 비율 {x['re10_ratio']} "
                      f"W {x['W_re10_per_yr']:.3f} | 하락 {x['n_down_legs']} D {x['D_mean_abs_cum_drop_pct']} | "
                      f"상승 {x['up_days']}일 켜짐 {x['up_on_days']} F {x['F_up_on_ratio']} (20일내 {x['up_early_on_days']}/{x['up_early_days']} · 뒤 {x['up_late_on_days']}/{x['up_late_days']}) | 켜짐 {x['on_ratio']}")
            for e in res["models"][m]["episodes"]:
                print("   ", e["half"], e["peak"], "->", e["low"], "경보", e["first_alarm"], "지연", e["delay"],
                      "누적", e["cum_drop_pct"], "남은", e["remain_pct"], "전체", e["full_drop_pct"], "켜짐비율", e["on_ratio"],
                      "진행중" if e["ongoing"] else "")
            a = res["models"][m]["all"]
            print("    평균 켜짐 길이", a["mean_on_run_len"], "묶음", a["n_on_runs"], "기준선 켜짐 날 덮음", a["base_on_covered"])
    print(json.dumps(info, ensure_ascii=False))
    show("주 창", main_res, ["base", "A", "B", "C"]); print(json.dumps(out["main_verdict"], ensure_ascii=False, indent=1))
    show("주 창 변형(끝=index_daily 마지막)", alt_res, ["base", "A", "B", "C"]); print(json.dumps(out["main_alt_verdict"], ensure_ascii=False))
    show("보조 창", aux_res, ["base", "A", "B"]); print(json.dumps(out["aux_verdict_reference_only"], ensure_ascii=False))


if __name__ == "__main__":
    main()
