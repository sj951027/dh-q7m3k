# -*- coding: utf-8 -*-
"""자료 읽기(읽기 전용 · 2026-11-03 까지만)와 KRX 표기 규약 — PR #22 의 harness/guard.py · d101/flows.py 에서 필요한 것만 옮겼다."""
import json
import os
import socket
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
MAIN = Path(os.environ.get("DHQ_MAIN", HERE.parents[3] / "dh-q7m3k"))
DATA = MAIN.parent / "dh-q7m3k-data"
OHLCV, MFLOW, DARTDB = DATA / "ohlcv.db", DATA / "market_flows_10y.db", MAIN / "research/dart_history/dart_hist.db"
LAST = "20261103"
FLOW = ("20260513", LAST)
FOREIGN = "외국인합계"
MERGED = ["금융투자", "보험", "투신", "사모", "은행", "기타금융", "연기금", "기타법인", "개인", FOREIGN]
DIRECT = {"금융투자": "secfirm", "보험": "insu", "투신": "trust", "사모": "prveq", "은행": "bank", "연기금": "pension", "개인": "person", FOREIGN: "foreign"}
PARTS = ["secfirm", "insu", "trust", "prveq", "bank", "pension"]
VAL = [f"{n}_net_val" for n in ("person", "foreign", "inst", *PARTS)]
NEED = VAL + [c.replace("_val", "_qty") for c in VAL]


def block_network():
    def no(*a, **k):
        raise RuntimeError("네트워크를 쓰지 않는 단계다")
    socket.socket.connect = socket.socket.connect_ex = socket.create_connection = socket.getaddrinfo = no


def connect(p):
    p = Path(p).resolve()
    if p not in {x.resolve() for x in (OHLCV, MFLOW, DARTDB)}:
        raise PermissionError(f"열지 않는 파일: {p.name}")
    c = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True, timeout=10)
    c.execute("PRAGMA query_only=1")
    return c


def sql(p, q, d1, d2, *more):
    """모든 날짜 조회는 여기로 — 끝 날짜가 LAST 를 넘으면 거절."""
    if not (len(d1) == len(d2) == 8 and d1 <= d2 <= LAST):
        raise PermissionError(f"조회 범위 밖 {d1}~{d2}")
    c = connect(p)
    try:
        return pd.read_sql(q, c, params=(d1, d2, *more))
    finally:
        c.close()


def valuation(d1, d2):
    return sql(OHLCV, "SELECT ticker,date,UPPER(market) market,bps,eps FROM valuation_daily WHERE date BETWEEN ? AND ?", d1, d2)


def flows(d1=FLOW[0], d2=FLOW[1]):
    return sql(OHLCV, f"SELECT ticker,date,{','.join(NEED)} FROM daily_flows WHERE date BETWEEN ? AND ?", d1, d2)


def prices(d1, d2):
    """본표 + 보충표(본표 우선). 주식 수는 받은 날이 11/03 뒤면 비운다(받은 시각 표기가 본표 '2026-11-03 …' · 보충표 '20261103_…' 로 다르다)."""
    q = "SELECT ticker,date,close,volume,CASE WHEN substr(replace(fetched_at,'-',''),1,8)<=? THEN shares END shares,UPPER(market) market FROM {} WHERE date BETWEEN ? AND ?"
    if d2 > LAST:
        raise PermissionError("조회 범위 밖")
    c = connect(OHLCV)
    try:
        d = pd.concat([pd.read_sql(q.format(t), c, params=(LAST, d1, d2)) for t in ("daily_ohlcv", "daily_ohlcv_extra")], ignore_index=True)
    finally:
        c.close()
    d = d.drop_duplicates(["ticker", "date"])
    d["market"] = d.market.where(d.market == "KOSPI", "KOSDAQ")
    return d


def krx_market(d1=FLOW[0], d2=FLOW[1]):
    """(순매수 대금 표, 시장 거래대금). 외국인합계 = 외국인 + 기타외국인."""
    k = sql(MFLOW, "SELECT market,date,investor,buy_val,net_val FROM investor_daily WHERE date BETWEEN ? AND ?", d1, d2)
    w = k.pivot_table(index=["market", "date"], columns="investor", values="net_val")
    w[FOREIGN] = w["외국인"] + w["기타외국인"]
    return w[MERGED].astype(float), k[k.investor == "전체"].set_index(["market", "date"]).buy_val.astype(float)


def market_map():
    """종목 → 시장: 시세 표 위에 가치 표(KRX)를 덮는다. 마지막 시장."""
    m = {}
    for d in (prices(*FLOW), valuation("20260706", LAST)):
        d = d.sort_values("date")
        m.update(zip(d.ticker, d.market))
    return m


def split_sums(f):
    """(market, date) 별 합계 → 열 구분(원). f 에는 market 칸과 VAL 이 있어야 한다."""
    s = f.groupby(["market", "date"])[VAL].sum() * 1e6
    g = pd.DataFrame({k: s[f"{v}_net_val"] for k, v in DIRECT.items()})
    g["기타금융"] = s.inst_net_val - s[[f"{p}_net_val" for p in PARTS]].sum(axis=1)
    g["기타법인"] = -(s.person_net_val + s.foreign_net_val + s.inst_net_val)
    return g[MERGED]


def won(x):
    """주당 값 → 정수 원(0.5 올림), 0 이하는 0, 모르면 NaN."""
    x = np.asarray(x, float)
    return np.where(np.isfinite(x), np.maximum(np.floor(x + .5 + 1e-7), 0), np.nan)


def err(got, want):
    """want>0 인 칸만. 못 낸 칸은 불일치(PR #22 err_stats 와 같은 셈)."""
    got, want = np.asarray(got, float), np.asarray(want, float)
    b = want > 0
    ok = b & (got > 0)
    r = np.abs(got[ok] / want[ok] - 1)
    n = int(b.sum())
    q = lambda p: round(float(np.quantile(r, p)), 5) if len(r) else None
    return {"n": n, "missing": int(n - ok.sum()), "missing_rate": round(1 - ok.sum() / n, 5), "exact": round(float((got[ok] == want[ok]).sum() / n), 5), "hit": int((r <= .01).sum()),
            "within_1pct": round(float((r <= .01).sum() / n), 5), "within_5pct": round(float((r <= .05).sum() / n), 5), "p50": q(.5), "p90": q(.9), "p95": q(.95), "p99": q(.99), "max": q(1)}


def save(name, obj):
    OUT.mkdir(exist_ok=True)
    (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)), encoding="utf-8", newline="\n")
