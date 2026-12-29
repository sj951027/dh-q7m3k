# -*- coding: utf-8 -*-
"""공통부 — 읽기 전용. 시세판 · 과매도 점수 재현 · 재료 · 순위합. 정의는 DESIGN.md.

앞날 수익은 여기서 계산하지 않는다(s4_returns.py 한 곳에서만)."""
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DATA = REPO.parent / "dh-q7m3k-data"
sys.path.insert(0, str(REPO / "research"))
from lib import ops_panel, tenyr  # noqa: E402

RUN = "20261229"            # 최근 거래일
FEATURE_END = "20261103"    # 안 B·C 재료의 끝(lv_e 2차 창 앞날)
RETURN_END = "20260911"     # 파는 날 한계
DOOR_LO, DOOR_HI = 40.0, 70.0
LIQ = 5.0
TOPN = 10                   # 시장별


def ro(path):
    con = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
    con.execute("PRAGMA query_only=ON")
    return con


def hist():
    return ro(REPO / "history.db")


def norm_mkt(m):
    return "KOSPI" if str(m).upper().startswith("KOSPI") else "KOSDAQ"


def names():
    rows = json.load(open(DATA / "listing_cache.json", encoding="utf-8"))["rows"]
    return {str(r["code"]).zfill(6): r["name"] for r in rows}


def sectors():
    d = json.load(open(DATA / "sector_snapshots" / f"sector_cache_{RUN}.json", encoding="utf-8"))
    return d.get("sectors", d)


def load(asof):
    """본표 + 보충표(본표에 없는 종목만). asof 뒤는 버린다."""
    P = ops_panel.load_ops("fill", ("close", "high", "low", "volume", "shares", "is_suspended"), asof=asof)
    return P


def oversold(P):
    """screener_fdr_v2_6 의 analyze_ticker + calculate_oversold_score 를 표 전체에 — 날짜 × 종목 점수.

    스크리너는 정지 행을 뺀 종목별 행으로 이동창을 돈다. 그래서 종목마다 정지 행을 지운 뒤 계산하고 날짜에 되돌려 놓는다.
    400일(달력) 창은 이동창 길이(최대 252행)보다 길어 252행 고점에만 걸린다 — 행이 252 보다 적으면 있는 행 전부의 고점."""
    C, Hh, Ll, V, S = (P[k].values.astype(float) for k in ("close", "high", "low", "volume", "is_suspended"))
    dates = pd.to_datetime(P.dates, format="%Y%m%d")
    out = np.full(C.shape, np.nan)
    for j in range(C.shape[1]):
        use = ~np.isnan(C[:, j]) & ~(np.nan_to_num(S[:, j]) > 0)
        idx = np.flatnonzero(use)
        if len(idx) < 50:
            continue
        c = pd.Series(C[idx, j]); h = pd.Series(Hh[idx, j]); lo = pd.Series(Ll[idx, j]); v = pd.Series(V[idx, j])
        d = c.diff()
        gain = d.where(d > 0, 0).rolling(14).mean(); loss = (-d.where(d < 0, 0)).rolling(14).mean()
        rsi = (100 - 100 / (1 + gain / loss.replace(0, np.nan))).round(1)
        mid = c.rolling(20).mean(); sd = c.rolling(20).std(); bu, bl = mid + 2 * sd, mid - 2 * sd
        rng = bu - bl
        bb = ((c - bl) / rng.where(rng > 0) * 100).where(rng > 0, 50.0).round(1)
        # 52주 고점: 최근 252행, 단 달력 400일 안
        dt = pd.Series(h.values, index=dates[idx])
        h252 = h.rolling(252, min_periods=1).max().values
        h400 = dt.rolling("401D").max().values
        hi = np.minimum(h252, h400)
        dd = pd.Series((c.values - hi) / hi * 100).round(1)
        r1m = ((c / c.shift(21) - 1) * 100).round(1)
        vm = v.rolling(20).mean(); vr = (v / vm.where(vm > 0)).round(2)
        ln, hn = lo.rolling(14).min(), h.rolling(14).max()
        st = (100 * (c - ln) / (hn - ln).replace(0, np.nan)).round(1)
        s = ((50 - rsi) * 1.5).clip(0, 30).fillna(0) + ((50 - bb) * 0.4).clip(0, 20).fillna(0) + (dd.abs() * 0.4).clip(0, 20).fillna(0) \
            + (r1m.abs() * 0.5).clip(upper=15).where(r1m < 0, 0).fillna(0) + ((vr - 1) * 5).clip(upper=10).where(vr > 1, 0).fillna(0) \
            + ((30 - st) * 0.25).clip(0, 5).fillna(0)
        s = s.round(1); s.iloc[:49] = np.nan
        out[idx, j] = s.values
    return pd.DataFrame(out, index=P["close"].index, columns=P["close"].columns)


def features(P, level_only=False):
    """재료 표(날짜 × 종목). wu_score.compute_frames 와 같은 식인 것은 같은 이름.
    level_only=True 면 변동성·회전율·시총·거래대금·가드만(2026-11-03 뒤를 볼 때 — 지난 등락 재료를 만들지 않는다)."""
    c = P["close"]; v = P["volume"]; sh = P["shares"]; r = c.pct_change(fill_method=None)
    amt = c * v
    F = {}
    F["rv21"] = r.rolling(21, min_periods=8).std()
    F["lv60"] = r.rolling(60, min_periods=30).std()
    F["lv63"] = r.rolling(63, min_periods=30).std()
    F["lv20"] = r.rolling(20, min_periods=10).std()
    F["to20"] = (v / sh.where(sh > 0)).rolling(20, min_periods=10).mean()
    F["amt21"] = amt.rolling(21, min_periods=10).mean() / 1e8
    F["amt20"] = amt.rolling(20, min_periods=10).mean() / 1e8
    F["mcap"] = c * sh / 1e8
    F["flat63"] = (r.abs() < 1e-9).rolling(63, min_periods=20).mean()
    F["jump21"] = r.abs().rolling(21, min_periods=5).max()
    if level_only:
        return F
    F["nh252"] = c / c.rolling(252, min_periods=120).max() - 1
    F["mom12"] = c.shift(21) / c.shift(252) - 1
    F["mom6"] = c.shift(21) / c.shift(126) - 1
    F["dlow52"] = c / c.rolling(252, min_periods=120).min() - 1
    v63 = v.rolling(63, min_periods=30).sum()
    F["obv63"] = (np.sign(r) * v).rolling(63, min_periods=30).sum() / v63.where(v63 > 0)
    F["amtx"] = F["amt20"] / (amt.rolling(120, min_periods=60).mean() / 1e8)
    F["sma20d"] = c / c.rolling(20).mean() - 1
    F["r21"] = c / c.shift(21) - 1
    F["r5"] = c / c.shift(5) - 1
    F["volx"] = v.rolling(5).mean() / v.rolling(21).mean()
    lr = np.log(c.where(c > 0)).diff()
    F["er60"] = lr.rolling(60, min_periods=60).sum() / lr.abs().rolling(60, min_periods=60).sum()
    return F


def universe(P, F, nm):
    """U1(정리 유니버스 재현) · U2(+거래대금 5억) · U2g(+가드). 날짜 × 종목 참/거짓."""
    tick = P.tick
    clean = np.array([bool(tenyr._is_universe(t, "KOSPI" if norm_mkt(P.market[t]) == "KOSPI" else "KOSDAQ", nm.get(t) or "")) for t in tick])
    ok = ops_panel.signal_ok(P["close"], P["volume"], P["is_suspended"]) & clean
    U1 = pd.DataFrame(ok, index=P["close"].index, columns=P["close"].columns)
    U2 = U1 & (F["amt21"] >= LIQ)
    U2g = U2 & (F["rv21"] >= 0.003) & (F["flat63"] <= 0.5) & (F["jump21"] <= 0.30)
    return U1, U2, U2g


def ranksum(parts, mask, mkt=None):
    """parts = [(값 Series, 클수록 좋음?)] · mask = 범위 종목(Index). mkt 를 주면 시장별 순위, 안 주면 통합 순위."""
    tot = None
    for k, (x, up) in enumerate(parts):
        x = x.reindex(mask)
        q = x.groupby(mkt.reindex(mask)).rank(pct=True, ascending=up) if mkt is not None else x.rank(pct=True, ascending=up)
        q = q if k == 0 else q.fillna(0.5)
        tot = q if tot is None else tot + q
    return tot.dropna()


def top(score, mkt, n=TOPN):
    """시장별 상위 n(동점은 종목코드 순) → 종목 집합."""
    d = pd.DataFrame({"s": score, "m": mkt.reindex(score.index), "t": score.index})
    d = d.sort_values(["s", "t"], ascending=[False, True])
    return list(d.groupby("m").head(n).t)


def rel_strength(mom, idx, mkt, sec, mcap):
    """같은 시장 안 같은 업종·같은 시총 절반 중앙값을 뺀 6-1 개월 수익. 5종목 미만이면 업종 → 시장."""
    d = pd.DataFrame({"x": mom.reindex(idx), "m": mkt.reindex(idx), "c": mcap.reindex(idx)})
    d["s"] = [sec.get(t, "?") for t in idx]
    d["b"] = d.c >= d.groupby("m").c.transform("median")
    g1 = d.groupby(["s", "b"]).x; g2 = d.groupby("s").x
    med = g1.transform("median").where(g1.transform("count") >= 5)
    med = med.fillna(g2.transform("median").where(g2.transform("count") >= 5)).where(d.s != "?")
    med = med.fillna(d.groupby("m").x.transform("median"))
    return d.x - med


def score_a(F, d, idx, mkt, roe=None):
    p = [(F["rv21"].loc[d], False)]
    if roe is not None:
        p.append((roe, True))
    p.append((F["to20"].loc[d], False))
    return ranksum(p, idx, mkt)


def score_b(F, d, idx, mkt, sec):
    rs = rel_strength(F["mom6"].loc[d], idx, mkt, sec, F["mcap"].loc[d])
    return ranksum([(rs, True), (F["lv60"].loc[d], False)], idx, mkt)


def score_c(F, d, idx, mkt):
    er = F["er60"].loc[d].reindex(idx); idx = er.index[er > 0]
    return ranksum([(er, True), (F["amtx"].loc[d], False), (F["sma20d"].loc[d], False)], idx, mkt)


def olds(F, d, idx, mkt):
    """비교 모델 — wu 계열은 통합 순위(wu_score 와 같게), mom_b 는 시장별(lowvol_score 와 같게)."""
    g = lambda k: F[k].loc[d]
    big = np.log10(g("mcap").where(lambda x: x > 0))
    m = {
        "px_a": ranksum([(g("lv60"), False), (g("to20"), False), (g("lv20"), False), (g("nh252"), True)], idx),
        "qs_a": ranksum([(g("lv63"), False), (g("nh252"), True), (g("amt20"), False)], idx),
        "wu_a": ranksum([(g("lv63"), False), (g("nh252"), True), (g("mom12"), True), (big, True)], idx),
        "wu_b": ranksum([(g("nh252"), True), (g("mom12"), True)], idx),
        "le_a": ranksum([(g("dlow52"), True), (g("obv63"), False), (g("amt20"), True)], idx),
        "mom_b": ranksum([(g("sma20d"), True), (g("r21"), True), (g("volx"), True), (g("r5"), False)], idx, mkt),
        "nh252": ranksum([(g("nh252"), True)], idx),
    }
    return m


def dump(obj, name):
    def conv(o):
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if np.isnan(o) else float(o)
        if isinstance(o, np.bool_):
            return bool(o)
        return str(o)
    (HERE / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=conv), encoding="utf-8")
