# -*- coding: utf-8 -*-
"""KRX 저장값 대 어댑터 1:1 검수 — python harness/reconcile.py (네 부분을 따로 띄워 동시에 돌린다)
결과: out/reconcile.json · out/reconcile.md. 기준은 SPEC.md §5 를 그대로 옮긴 GATES — 결과를 보고 고치지 않는다.

**이 파일은 첫 결과(out/locked_*)를 본 뒤 고친 판이다**(REPORT §2) — 공식 성적은 잠근 판이고, 이 판의 통과는 참고값이다. 잠근 판 코드는 커밋 0b97e34."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from d101 import aggregate_flows, build_anchor, build_valuation, carry, dart_per_share, event_factor, full_days, pbr, per, turnover_coverage   # noqa: E402
from d101.flows import FOREIGN, MERGED      # noqa: E402
from harness import guard                   # noqa: E402

OUT = HERE / "out"
DEV, CONF = ("20260706", "20260831"), ("20260901", "20261103")
FLOW = ("20260513", "20261103")
GATES = {"pbr_ok": .99, "per_ok": .98, "carry_1pct": .99, "flag_diff": .005, "dart_1pct": .95, "kis_1pct": .95,
         "flow_med": .01, "flow_corr": .99, "flow_sign": .02, "missing": .005}


# ---------------------------------------------------------------- 오차 요약(순수)
def err_stats(got, want):
    """want>0 인 칸만. 절대·상대 오차 분포와 결측률."""
    got, want = np.asarray(got, float), np.asarray(want, float)
    base = want > 0
    miss = base & ~(got > 0)
    ok = base & ~miss
    a = np.abs(got[ok] - want[ok])
    r = a / want[ok]
    q = lambda x: {k: (round(float(np.quantile(x, p)), 6) if len(x) else None) for k, p in (("p50", .5), ("p90", .9), ("p95", .95), ("p99", .99), ("max", 1))}
    n = int(base.sum())
    return {"n": n, "missing": int(miss.sum()), "missing_rate": round(float(miss.sum() / n), 6) if n else None, "abs": q(a), "rel": q(r),
            "within_1pct": round(float((r <= .01).sum() / n), 6) if n else None, "within_5pct": round(float((r <= .05).sum() / n), 6) if n else None,
            "exact": round(float((a == 0).sum() / n), 6) if n else None}


def flag_diff(got, want, f):
    return round(float((f(got) != f(want)).mean()), 6)


# ---------------------------------------------------------------- 주식 수 사건(과거 재구성)
def find_events(k, vol, broken=None, pb=None):
    """k = 수정종가 ÷ 그날 종가 (날짜순 배열). 계단처럼 바뀌어 그대로 이어지는 날만 사건으로 본다. 반환 [(위치, 배수, 정지 여부)].
    broken: 저장된 수정종가가 그날 끊긴 자리(사건이 아니라 적재 흔적) → 사건으로 세지 않는다.
    pb: 그날 PBR. 그날 종가를 PBR×BPS 로 되살리면 PBR 반올림만큼(0.005 ÷ PBR) 배수가 흐려진다 → 그 폭 안의 정수배로 맞춘다."""
    out, n = [], len(k)
    with np.errstate(invalid="ignore", divide="ignore"):
        jump = np.abs(np.diff(np.log(k))) > np.log(1.08)
    for i in np.flatnonzero(jump) + 1:
        if broken is not None and broken[i]:
            continue
        halt = bool(vol[i - 1] == 0)
        if n - i < 3 and not halt:                                # 끝자락 하루이틀의 튐은 계단인지 알 수 없다
            continue
        lo = max(0, i - 5)
        if broken is not None and broken[lo + 1:i].any():
            lo = lo + 1 + int(np.flatnonzero(broken[lo + 1:i])[-1])
        m = np.nanmedian(k[lo:i]) / np.nanmedian(k[i:min(n, i + 5)])
        if abs(np.log(m)) > np.log(1.08) and not (out and i - out[-1][0] < 5):
            if pb is not None and pb[i - 1] > 0:
                c = float(round(m)) if m > 1 else 1 / round(1 / m)
                m = c if c != 1 and abs(m / c - 1) <= .015 + .005 / pb[i - 1] else m
            out.append((int(i), float(m), halt))
    return out


def load_valuation(fix_rounding=True):
    """KRX 가치 표에 그날 종가·사건 정보를 붙인 긴 표."""
    v = guard.krx_valuation(DEV[0], CONF[1]).sort_values(["ticker", "date"]).reset_index(drop=True)
    f = guard.kis_flows(DEV[0], CONF[1])[["ticker", "date", "close"]].rename(columns={"close": "kis"})
    o = guard.ohlcv(DEV[0], CONF[1])[["ticker", "date", "close", "volume", "change_pct"]].rename(columns={"close": "adj"})
    v = v.merge(f, on=["ticker", "date"], how="left").merge(o, on=["ticker", "date"], how="left")
    # 그날 밤 종가: KRX 값이 가리키는 종가(PER×EPS, 없으면 PBR×BPS)와 반올림 폭 안에서 같으면 KIS 종가가 그때 값 그대로다
    base, mult = np.where(v.eps > 0, v.eps, v.bps), np.where(v.eps > 0, v.per, v.pbr)
    implied = np.where(base > 0, base * mult, np.nan)
    same = np.abs(v.kis - implied) <= .0051 * base + 1
    raw = np.where(same, v.kis, implied)
    v["k"] = v.adj / raw
    prev = v.groupby("ticker").adj.shift()
    halted = v.groupby("ticker").volume.shift() == 0
    v["broken"] = (((v.adj / (1 + v.change_pct)) / prev - 1).abs() > .05) & ~halted   # 등락률이 가리키는 전날 종가와 저장된 전날 종가가 다르다(정지 뒤 재개일은 진짜 사건이라 뺀다)
    v["later"], v["fac"] = 1.0, 1.0
    ev = []
    for t, g in v.groupby("ticker", sort=False):
        k = g.k.to_numpy()
        if np.isfinite(k).sum() < 2 or np.nanmax(k) / np.nanmin(k) < 1.08:
            continue
        for i, m, sus in find_events(k, g.volume.to_numpy(), g.broken.to_numpy(), g.pbr.to_numpy() if fix_rounding else None):
            ev.append((t, g.date.iloc[i], m, sus))
            v.loc[g.index[:i], "later"] *= m
    ev = pd.DataFrame(ev, columns=["ticker", "date", "mult", "suspended"])
    # 나중에 거슬러 고쳐진 KIS 종가를 그날 밤 값으로 되돌린다 — 되돌린 쪽이 KRX 가 가리키는 종가에 더 가까울 때만
    back = v.kis / v.later
    redone = (v.later != 1) & ((back / raw - 1).abs() < (v.kis / raw - 1).abs())
    v["night"] = np.where(redone, back, v.kis)
    return v, ev


def factor_at(anchor, ev, d0, d1):
    """d0 에 저장해 둔 종가와 d1 에 다시 받은 같은 날 종가를 흉내 내 어댑터의 event_factor 에 넣는다."""
    e = ev[(ev.date > d0) & (ev.date <= d1)]
    if e.empty:
        return {}, {}
    g = e.groupby("ticker").agg(mult=("mult", "prod"))
    k, why = event_factor(1000.0, 1000.0 * g.mult.to_numpy())
    return dict(zip(g.index, k)), dict(zip(g.index, why))


def run_carry(v, ev, d0, days, price="night"):
    """d0 에서 KRX 가 끊겼다고 치고 days 의 가치 표를 만든다. price='kis' 면 거슬러 고쳐진 종가를 되돌리지 않고 그대로 쓴다."""
    day0 = v[v.date == d0]
    px0 = day0.night.where(day0.night > 0, day0.adj / day0.later)
    anchor = build_anchor(day0, dict(zip(day0.ticker, px0)))
    out = []
    for d in days:
        x = v[v.date == d]
        fac, _ = factor_at(anchor, ev, d0, d)
        backup = dict(zip(x.ticker, x.adj / x.later))
        t = build_valuation(x[["ticker", "market"]], carry(anchor, fac), dict(zip(x.ticker, x[price])), backup)
        out.append(x.merge(t.drop(columns="market"), on="ticker"))
    return pd.concat(out, ignore_index=True)


FLAGS = {"PBR<1": ("PBR", "pbr", lambda s: (s > 0) & (s < 1)), "PER>0": ("PER", "per", lambda s: s > 0), "DIV>2": ("DIV", "div", lambda s: s > 2)}


def compare(r):
    return {**{c: err_stats(r[c], r[c.lower()]) for c in ("BPS", "EPS", "PBR", "PER", "DIV")},
            "flags": {k: flag_diff(r[a], r[b], f) for k, (a, b, f) in FLAGS.items()},
            "krx_zero_but_filled": {c: int(((r[c.lower()] == 0) & (r[c] > 0)).sum()) for c in ("BPS", "EPS")}, "cells": len(r), "tickers": int(r.ticker.nunique())}


def sec_valuation():
    v, ev = load_valuation()
    days = sorted(v.date.unique())
    dev, conf = [d for d in days if d <= DEV[1]], [d for d in days if d >= CONF[0]]
    nm = guard.names()
    res = {}
    # ① 산식
    def formula(x):
        a, b = x[x.bps > 0], x[x.eps > 0]
        dp, de = (pbr(a.kis, a.bps) - a.pbr).abs(), (per(b.kis, b.eps) - b.per).abs()
        return {"pbr_n": len(a), "pbr_exact": round(float((dp < .001).mean()), 6), "pbr_ok": round(float((dp <= .0101).mean()), 6), "pbr": err_stats(pbr(a.kis, a.bps), a.pbr),
                "per_n": len(b), "per_exact": round(float((de < .001).mean()), 6), "per_ok": round(float(((de <= .0101) | (de / b.per <= .001)).mean()), 6), "per": err_stats(per(b.kis, b.eps), b.per)}
    res["formula"] = {n: {"all": formula(v[v.date.isin(ds)]), "no_later_event": formula(v[v.date.isin(ds) & (v.later == 1)])} for n, ds in (("dev", dev), ("conf", conf))}
    # ②③⑦ 이월
    runs = {"dev": run_carry(v, ev, DEV[0], dev[1:]), "conf": run_carry(v, ev, DEV[1], conf), "long": run_carry(v, ev, DEV[0], conf)}
    res["carry"] = {n: compare(r) for n, r in runs.items()}
    naive = v[v.date == DEV[1]].set_index("ticker")
    v0, ev0 = load_valuation(fix_rounding=False)
    plain, asis = run_carry(v0, ev0, DEV[1], conf), run_carry(v, ev, DEV[1], conf, "kis")
    res["carry"]["conf_without_rounding_fix"] = {k: err_stats(plain[k], plain[k.lower()])["within_1pct"] for k in ("BPS", "EPS")}
    res["carry"]["conf_stored_close_as_is"] = {"PBR_1pct": err_stats(asis.PBR, asis.pbr)["within_1pct"], "flags": compare(asis)["flags"], "restored_cells": int((v.kis.notna() & (v.night != v.kis))[v.date >= CONF[0]].sum())}
    age = lambda r: [{"day": i + 1, "date": d, **{k: err_stats(g[k], g[k.lower()])["within_1pct"] for k in ("BPS", "EPS")}, **{k: flag_diff(g[a], g[b], f) for k, (a, b, f) in FLAGS.items()}} for i, (d, g) in enumerate(r.groupby("date"))]
    res["carry"]["by_age"] = {"from_0831": age(runs["conf"]), "from_0706": age(pd.concat([runs["dev"], runs["long"]]))}
    c = runs["conf"]
    res["carry"]["conf_no_factor"] = {k: err_stats(c.ticker.map(naive[k.lower()]), c[k.lower()]) for k in ("BPS", "EPS")}
    res["carry"]["src_cells"] = c.src.value_counts().to_dict()
    res["carry"]["close_src_cells"] = c.close_src.value_counts().to_dict()
    bad = c[(c.bps > 0) & ~((c.BPS / c.bps - 1).abs() <= .01)]
    stepped = set(ev[ev.date >= CONF[0]].ticker)
    cause = np.select([bad.src == "없음(0)", bad.ticker.isin(stepped)], ["기준일 뒤 새로 상장·새로 산출", "주식 수 사건 종목(배수·시점 어긋남)"], "가격 조정 없이 KRX 가 바꿈(재무 갱신·소폭 증자 등)")
    res["carry"]["bps_miss_causes"] = {k: {"cells": int(n), "tickers": int(bad[cause == k].ticker.nunique())} for k, n in pd.Series(cause).value_counts().items()}
    last = runs["long"][runs["long"].date == conf[-1]]
    res["carry"]["long_last_day"] = compare(last)
    # 부분집합(확인 구간)
    dart = guard.dart_annual(2025).set_index("ticker")
    eq, cap, tot = (c.ticker.map(dart[k]) for k in ("equity", "capital", "equity_total"))
    chg = v.assign(p=v.groupby("ticker").bps.shift()).query("p==p and bps!=p and date>=@CONF[0]")
    subs = {"코스피": c.market == "KOSPI", "코스닥": c.market == "KOSDAQ", "적자(KRX EPS 0·BPS>0)": (c.eps == 0) & (c.bps > 0),
            "자본잠식 완전(지배주주 자본≤0)": eq <= 0, "자본잠식 부분(자본총계<자본금)": (tot > 0) & (tot < cap),
            "분할·병합·증자(KRX BPS 가 바뀐 종목)": c.ticker.isin(chg.ticker), "스팩": c.ticker.map(nm).fillna("").str.contains("스팩"),
            "우선주": c.ticker.str[-1] != "0", "새로 상장(기준일에 없음)": ~c.ticker.isin(naive.index), "거래 없는 날": c.volume == 0}
    res["subsets"] = {k: {"cells": int(m.sum()), "tickers": int(c[m].ticker.nunique()), "krx_bps_zero": round(float((c[m].bps == 0).mean()), 4) if m.any() else None,
                          "krx_eps_zero": round(float((c[m].eps == 0).mean()), 4) if m.any() else None, **{x: err_stats(c[m][x], c[m][x.lower()]) for x in ("BPS", "EPS", "PBR", "PER")},
                          "flags": {n: flag_diff(c[m][a], c[m][b], f) for n, (a, b, f) in FLAGS.items()} if m.any() else None} for k, m in subs.items()}
    # 주식 수 사건: KRX 가 BPS 를 바꾼 건마다 어댑터가 같은 날 따라갔나
    def events(lo, hi, run):
        x = v.assign(p=v.groupby("ticker").bps.shift())
        x = x[(x.date >= lo) & (x.date <= hi) & (x.p > 0) & (x.bps != x.p)]
        rows = []
        for r in x.itertuples():
            got = run[(run.ticker == r.ticker) & (run.date == r.date)]
            e = ev[(ev.ticker == r.ticker) & (ev.date == r.date)]
            ratio = r.bps / r.p
            rows.append({"ticker": r.ticker, "date": r.date, "ratio": ratio, "follow": bool(len(got) and abs(got.BPS.iloc[0] / r.bps - 1) <= .01) if r.bps > 0 else False,
                         "seen": len(e) > 0, "halt": bool(e.suspended.iloc[0]) if len(e) else None, "clean": bool(abs(ratio - 1) > .08)})
        d = pd.DataFrame(rows)
        if d.empty:
            return {"n": 0}
        big = d[d.clean]
        return {"n": len(d), "big_n": len(big), "big_follow": int(big.follow.sum()), "big_seen_in_prices": int(big.seen.sum()), "big_seen_halt": int((big.halt == True).sum()),   # noqa: E712
                "small_n": len(d) - len(big), "small_follow": int(d[~d.clean].follow.sum()), "missed": big.loc[~big.follow, ["ticker", "date", "ratio", "seen", "halt"]].round(3).to_dict("records")[:40]}
    res["events"] = {"dev": events(DEV[0], DEV[1], runs["dev"]), "conf": events(CONF[0], CONF[1], runs["conf"])}
    fx = ev[ev.date >= CONF[0]]
    krx_chg = set(zip(chg.ticker, chg.date))
    res["events"]["conf_price_steps"] = {"n": len(fx), "halt": int(fx.suspended.sum()), "halt_without_krx_change_same_day": int(sum((r.ticker, r.date) not in krx_chg for r in fx[fx.suspended].itertuples())),
                                         "no_halt": int((~fx.suspended).sum()), "no_halt_same_day": int(sum((r.ticker, r.date) in krx_chg for r in fx[~fx.suspended].itertuples())),
                                         "not_followed_by_krx": [[r.ticker, r.date, round(r.mult, 3), r.suspended] for r in fx.itertuples() if (r.ticker, r.date) not in krx_chg]}
    g, f0 = res["carry"]["conf"], res["formula"]["conf"]["no_later_event"]
    res["gates"] = {"① 산식 PBR": [f0["pbr_ok"], ">=", GATES["pbr_ok"]], "① 산식 PER": [f0["per_ok"], ">=", GATES["per_ok"]],
                    "② 이월 BPS 1% 안": [g["BPS"]["within_1pct"], ">=", GATES["carry_1pct"]], "② 이월 EPS 1% 안": [g["EPS"]["within_1pct"], ">=", GATES["carry_1pct"]],
                    **{f"③ {k} 다른 칸": [x, "<=", GATES["flag_diff"]] for k, x in g["flags"].items()},
                    **{f"⑦ {k} 결측": [g[k]["missing_rate"], "<=", GATES["missing"]] for k in ("BPS", "EPS", "PBR", "PER")}}
    return res


def listed_shares(day):
    """보통주 코드(끝자리 0) → 같은 회사 보통주 + 우선주 상장주식수 합."""
    o = guard.ohlcv(day, day)
    s = o.assign(fam=o.ticker.str[:5]).groupby("fam").shares.sum()
    return {t: float(s[t[:5]]) for t in o.ticker if t[-1] == "0"}


def sec_dart():
    day = CONF[1]
    x = guard.krx_valuation(day, day)
    d = guard.dart_annual(2025)
    cold = dart_per_share(d, listed_shares(day))
    m = x.merge(cold.rename(columns={"bps": "BPS", "eps": "EPS"}), on="ticker", how="left").merge(d[["ticker", "equity", "equity_total", "net_income", "capital", "fs"]], on="ticker", how="left")
    sh = m.ticker.map(listed_shares(day))
    eff = (m.equity / m.bps.where(m.bps > 0)) / sh                # 유효 주식수 ÷ 상장주식수
    e = eff[eff > 0]
    p = m[(m.bps > 0) & (m.BPS > 0)]
    res = {"day": day, "BPS": err_stats(m.BPS, m.bps), "EPS": err_stats(m.EPS, m.eps),
           "bias": {"bps_lower_share": round(float((p.BPS < p.bps * .9).sum() / max(((p.BPS / p.bps - 1).abs() > .1).sum(), 1)), 4), "off_10pct": int(((p.BPS / p.bps - 1).abs() > .1).sum())},
           "effective_shares_ratio": {k: round(float(e.quantile(q)), 4) for k, q in (("p05", .05), ("p25", .25), ("p50", .5), ("p75", .75), ("p95", .95))},
           "sign": {"krx_profit_dart_loss": int(((m.eps > 0) & (m.net_income <= 0)).sum()), "krx_zero_dart_profit": int(((m.bps > 0) & (m.eps == 0) & (m.net_income > 0)).sum()),
                    "krx_zero_dart_loss": int(((m.bps > 0) & (m.eps == 0) & (m.net_income <= 0)).sum())},
           "impaired": {"full": int((m.equity <= 0).sum()), "full_krx_bps_zero": int(((m.equity <= 0) & (m.bps == 0)).sum()), "partial": int(((m.equity_total > 0) & (m.equity_total < m.capital)).sum())}}
    res["gates"] = {"④ DART 직접 BPS 1% 안": [res["BPS"]["within_1pct"], ">=", GATES["dart_1pct"]]}
    return res


def sec_shadow():
    res, nm = {}, guard.names()
    for day in guard.SHADOW_DAYS:
        m = guard.shadow_pair(day)
        r = {"BPS": err_stats(m.bps, m.krx_bps), "EPS": err_stats(m.eps, m.krx_eps), "no_kis_row": int(m.bps.isna().sum()), "krx_bps_pos_kis_zero": int(((m.krx_bps > 0) & (m.bps == 0)).sum()),
             "krx_bps0_kis_pos": int(((m.krx_bps == 0) & (m.bps > 0)).sum()), "krx_bps0_kis_pos_spac": int(((m.krx_bps == 0) & (m.bps > 0) & m.ticker.map(nm).fillna("").str.contains("스팩")).sum()),
             "krx_eps0_kis_neg": int(((m.krx_eps == 0) & (m.eps < 0)).sum()), "krx_eps0_kis_pos": int(((m.krx_eps == 0) & (m.krx_bps > 0) & (m.eps > 0)).sum()),
             "krx_eps_pos_kis_le0": int(((m.krx_eps > 0) & (m.eps <= 0)).sum()), "kis_bps_neg": int((m.bps < 0).sum())}
        dec = m.stac_month.astype(str).str.replace(".0", "", regex=False).str.zfill(2) == "12"
        r["BPS_dec"], r["BPS_nondec"] = err_stats(m[dec].bps, m[dec].krx_bps), err_stats(m[~dec].bps, m[~dec].krx_bps)
        res[day] = r
    w = res[guard.SHADOW_DAYS[-1]]
    res["gates"] = {"⑤ KIS 현재가 BPS 1% 안": [w["BPS"]["within_1pct"], ">=", GATES["kis_1pct"]], "⑤ KIS 현재가 EPS 1% 안": [w["EPS"]["within_1pct"], ">=", GATES["kis_1pct"]]}
    return res


def market_map():
    """종목 → 시장. 가치 표(KRX) → 시세 표 순. 이동한 종목은 마지막 시장."""
    a = guard.krx_valuation(DEV[0], CONF[1])[["ticker", "date", "market"]]
    b = guard.ohlcv(*FLOW)[["ticker", "date", "market"]]
    b = b.assign(market=b.market.where(b.market == "KOSPI", "KOSDAQ"))           # KOSDAQ GLOBAL 도 코스닥
    m = {}
    for d in (b, a):
        d = d.sort_values("date")
        m.update(zip(d.ticker, d.market))
    return m


def flow_cell(a, b, T, qa, qb):
    """구분 하나의 날짜별 어댑터 a 대 KRX b."""
    r, sg = (a - b).abs() / b.abs(), np.sign(a) != np.sign(b)
    return {"n": len(a), "rel_p50": round(float(r.median()), 6), "rel_p95": round(float(r.quantile(.95)), 6), "abs_p50_억": round(float((a - b).abs().median() / 1e8), 3), "abs_max_억": round(float((a - b).abs().max() / 1e8), 2),
            "pct_of_turnover_max": round(float(((a - b).abs() / T).max() * 100), 4), "corr": round(float(np.corrcoef(a, b)[0, 1]), 6), "sign_diff": round(float(sg.mean()), 4), "sign_diff_days": int(sg.sum()),
            "qty_rel_p50": round(float(((qa - qb).abs() / qb.abs()).median()), 6)}


FULL = .99        # 거래대금 기준으로 이만큼은 수급 행이 있어야 '온전한 날'


def sec_flows():
    f = guard.kis_flows(*FLOW)
    mk = market_map()
    agg = aggregate_flows(f, mk)
    k = guard.krx_market_flows(*FLOW)
    w = k.pivot_table(index=["market", "date"], columns="investor", values="net_val")
    w[FOREIGN] = w["외국인"] + w["기타외국인"]
    wq = k.pivot_table(index=["market", "date"], columns="investor", values="net_qty")
    wq[FOREIGN] = wq["외국인"] + wq["기타외국인"]
    buy = k[k.investor == "전체"].set_index(["market", "date"]).buy_val
    g = agg.pivot_table(index=["market", "date"], columns="investor", values="net_val")
    gq = agg.pivot_table(index=["market", "date"], columns="investor", values="net_qty")
    o = guard.ohlcv(*FLOW)
    full, why = full_days(f, o, mk, FULL)
    cov = turnover_coverage(f, o, mk)
    unk = f[f.ticker.map(mk).isna()]
    res = {"days_krx": int(len(w) / 2), "unmapped_short_codes": int(unk[unk.ticker.str.len() < 6].ticker.nunique()), "unmapped_other": int(unk[unk.ticker.str.len() == 6].ticker.nunique()), "cells": {}, "gates": {}}
    res["coverage"] = {m: {"min": round(float(cov.loc[m].min()), 4), "days": len(cov.loc[m]), "full_days": sum(k[0] == m for k in full), "not_full": {k[1]: x for k, x in sorted(why.items()) if k[0] == m}} for m in ("KOSPI", "KOSDAQ")}
    # 가치 표 없이 시세 표로만 시장을 알 때: 새 종목이 든 날을 걸러 내는가
    only = dict(zip(o.ticker, o.market.where(o.market == "KOSPI", "KOSDAQ")))
    res["price_table_only"] = {"full_days": {m: sum(k[0] == m for k in full_days(f, o, only, FULL)[0]) for m in ("KOSPI", "KOSDAQ")}}
    res["cells_full"] = {}
    for m in ("KOSPI", "KOSDAQ"):
        idx = w.loc[m].index
        res.setdefault("missing_days", {})[m] = [d for d in idx if (m, d) not in g.index]
        have = [d for d in idx if (m, d) in g.index]
        for inv in MERGED:
            for name, ds in (("cells", have), ("cells_full", [d for d in have if (m, d) in full])):
                T = buy.loc[m].reindex(ds)
                res[name][f"{m} {inv}"] = flow_cell(g.loc[m][inv].reindex(ds), w.loc[m][inv].reindex(ds), T, gq.loc[m][inv].reindex(ds), wq.loc[m][inv].reindex(ds))
            s = res["cells_full"][f"{m} {inv}"]
            res["gates"][f"⑥ {m} {inv} 상대차 중앙"] = [s["rel_p50"], "<=", GATES["flow_med"]]
            res["gates"][f"⑥ {m} {inv} 상관"] = [s["corr"], ">=", GATES["flow_corr"]]
            res["gates"][f"⑥ {m} {inv} 부호 다름"] = [s["sign_diff"], "<=", GATES["flow_sign"]]
    # 20일 누적 순매수 ÷ 거래대금(화면에 쓰는 값)으로 보면 얼마나 다른가 — 분모는 KRX 값 그대로
    roll = {}
    for m in ("KOSPI", "KOSDAQ"):
        T = buy.loc[m].rolling(20).sum()
        for inv in ("개인", FOREIGN, "연기금", "금융투자"):
            d = (g.loc[m][inv].reindex(T.index).rolling(20).sum() - w.loc[m][inv].rolling(20).sum()) / T * 100
            roll[f"{m} {inv}"] = {"n": int(d.notna().sum()), "max_abs_pp": round(float(d.abs().max()), 4)}
    res["roll20_pct"] = roll
    # 분모 후보: 종가×거래량 · (시고저종 평균)×거래량
    o = o.assign(market=o.ticker.map(mk), a=o.close * o.volume, b=(o.open + o.high + o.low + o.close) / 4 * o.volume)
    t = o.groupby(["market", "date"])[["a", "b"]].sum()
    res["turnover_ratio_to_krx"] = {f"{m} {n}": {k: round(float((t.loc[m][c] / buy.loc[m]).quantile(q)), 4) for k, q in (("min", 0), ("p50", .5), ("max", 1))} for m in ("KOSPI", "KOSDAQ") for c, n in (("a", "종가×거래량"), ("b", "시고저종평균×거래량"))}
    return res


SECTIONS = {"valuation": sec_valuation, "dart": sec_dart, "shadow": sec_shadow, "flows": sec_flows}


def passed(g):
    v, op, lim = g
    return v is not None and (v >= lim if op == ">=" else v <= lim)


def to_md(R):
    L = ["# 검수 결과 — 고친 판(참고값 · 자동 생성 `python harness/reconcile.py`)", "", "공식 성적은 잠근 판 `locked_reconcile.md` 다. 이 판은 확인 구간을 본 뒤 규칙과 재구성을 고쳤고, ⑥ 은 거래대금 99% 이상이 수급 표에 있는 날만 센다.", "", "| 기준 | 값 | 기준선 | 결과 |", "|---|---|---|---|"]
    for s in SECTIONS:
        for k, g in R[s]["gates"].items():
            L.append(f"| {k} | {g[0]} | {g[1]} {g[2]} | {'통과' if passed(g) else '**미달**'} |")
    def row(n, s):
        return f"| {n} | {s['n']} | {s['missing_rate']} | {s['exact']} | {s['within_1pct']} | {s['within_5pct']} | {s['abs']['p50']} / {s['abs']['p95']} / {s['abs']['max']} | {s['rel']['p50']} / {s['rel']['p95']} / {s['rel']['p99']} / {s['rel']['max']} |"
    head = ["| 무엇 | KRX>0 칸 | 결측률 | 똑같음 | 1% 안 | 5% 안 | 절대오차 중앙/95%/최대 | 상대오차 중앙/95%/99%/최대 |", "|---|---|---|---|---|---|---|---|"]
    V = R["valuation"]
    for t, k in (("이월 · 확인 구간(기준일 8/31)", "conf"), ("이월 · 개발 구간(기준일 7/06)", "dev"), ("긴 이월(7/06 → 9/01~11/03)", "long")):
        L += ["", f"## {t}", *head, *[row(c, V["carry"][k][c]) for c in ("BPS", "EPS", "PBR", "PER", "DIV")]]
    L += ["", "## 배수 보정을 안 했다면(확인 구간)", *head, *[row(c, V["carry"]["conf_no_factor"][c]) for c in ("BPS", "EPS")]]
    f = V["formula"]["conf"]
    L += ["", "## 같이 볼 값", f"- ① 은 뒤에 주식 수 사건이 있는 칸을 뺀 값이다. 빼지 않으면 PBR {f['all']['pbr_ok']} · PER {f['all']['per_ok']}.",
          f"- 검수용 반올림 보정을 끄면 이월 1% 안: BPS {V['carry']['conf_without_rounding_fix']['BPS']} · EPS {V['carry']['conf_without_rounding_fix']['EPS']}.",
          f"- 거슬러 고쳐진 종가 {V['carry']['conf_stored_close_as_is']['restored_cells']}칸을 되돌리지 않으면: PBR 1% 안 {V['carry']['conf_stored_close_as_is']['PBR_1pct']} · 점수 입력 {V['carry']['conf_stored_close_as_is']['flags']}."]
    for t, k in (("8/31", "from_0831"), ("7/06", "from_0706")):
        L += ["", f"## 이월한 날수별 — 기준일 {t}", "| 거래일째 | 날짜 | BPS 1% 안 | EPS 1% 안 | PBR<1 다름 | PER>0 다름 | DIV>2 다름 |", "|---|---|---|---|---|---|---|"]
        A = V["carry"]["by_age"][k]
        L += [f"| {a['day']} | {a['date']} | {a['BPS']} | {a['EPS']} | {a['PBR<1']} | {a['PER>0']} | {a['DIV>2']} |" for i, a in enumerate(A) if a["day"] % 5 == 0 or i in (0, len(A) - 1)]
    L += ["", "## 부분집합(확인 구간)", "| 부분집합 | 칸 | 종목 | KRX BPS 0 | KRX EPS 0 | BPS 1% 안 | EPS 1% 안 | PBR 1% 안 | PER 1% 안 | BPS 결측률 |", "|---|---|---|---|---|---|---|---|---|---|"]
    L += [f"| {k} | {s['cells']} | {s['tickers']} | {s['krx_bps_zero']} | {s['krx_eps_zero']} | {s['BPS']['within_1pct']} | {s['EPS']['within_1pct']} | {s['PBR']['within_1pct']} | {s['PER']['within_1pct']} | {s['BPS']['missing_rate']} |" for k, s in V["subsets"].items()]
    L += ["", "## DART 직접 계산(11/03) · KIS 현재가(12/29·12/30)", *head, row("DART BPS", R["dart"]["BPS"]), row("DART EPS", R["dart"]["EPS"])]
    L += [row(f"KIS {d[4:]} {c}", R["shadow"][d][c]) for d in guard.SHADOW_DAYS for c in ("BPS", "EPS")]
    for t, k in (("온전한 날만", "cells_full"), ("모든 날 5/13~11/03", "cells")):
        L += ["", f"## 시장 수급 · {t} (순매수 대금)", "| 시장·구분 | 날 | 상대차 중앙 | 95% | 차이 중앙(억) | 최대(억) | 거래대금 대비 최대 % | 상관 | 부호 다른 날 |", "|---|---|---|---|---|---|---|---|---|"]
        L += [f"| {n} | {s['n']} | {s['rel_p50']} | {s['rel_p95']} | {s['abs_p50_억']} | {s['abs_max_억']} | {s['pct_of_turnover_max']} | {s['corr']} | {s['sign_diff_days']} |" for n, s in R["flows"][k].items()]
    return "\n".join(L) + "\n"


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    OUT.mkdir(exist_ok=True)
    if len(sys.argv) > 1:
        guard.block_network()
        print(json.dumps(SECTIONS[sys.argv[1]](), ensure_ascii=False, default=str))
        return 0
    procs = {s: subprocess.Popen([sys.executable, "-X", "utf8", __file__, s], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8") for s in SECTIONS}
    R = {}
    for s, p in procs.items():
        o, e = p.communicate(timeout=300)
        if p.returncode:
            print(f"[실패] {s}\n{e[-2000:]}")
            return 1
        R[s] = json.loads(o.strip().splitlines()[-1])
    (OUT / "reconcile.json").write_text(json.dumps(R, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    (OUT / "reconcile.md").write_text(to_md(R), encoding="utf-8", newline="\n")
    G = {k: g for s in SECTIONS for k, g in R[s]["gates"].items()}
    bad = [f"{k}: {g[0]} ({g[1]} {g[2]})" for k, g in G.items() if not passed(g)]
    print(f"기준 {len(G)}개 중 통과 {len(G) - len(bad)} · 미달 {len(bad)}")
    print("\n".join("  미달 " + b for b in bad))
    return 0


if __name__ == "__main__":
    sys.exit(main())
