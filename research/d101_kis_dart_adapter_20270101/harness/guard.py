# -*- coding: utf-8 -*-
"""검수용 자료 읽기 — 읽기 전용 · 소켓 차단 · 2026-11-04 뒤 조회 차단 (SPEC §0)"""
import os
import socket
import sqlite3
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent.parent
ROOT = HERE.parents[1]                                            # 이 폴더가 든 저장소(worktree 일 수 있다)
LAST_DAY = "20261103"                                            # lv_e 2차 판정 창(2026-11-04~)은 열지 않는다
SHADOW_DAYS = ("20261229", "20261230")                           # 예외 — 이 두 날은 BPS·EPS 만
FORBIDDEN = ("history.db", "large_verdict_status", "leaderboard")


def _first(*cands):
    return next((Path(p) for p in cands if p and Path(p).exists()), Path([c for c in cands if c][-1]))


DATA = _first(os.environ.get("D101_DATA_DIR"), ROOT.parent / "dh-q7m3k-data")
OHLCV, MARKET_FLOWS = DATA / "ohlcv.db", DATA / "market_flows_10y.db"
LISTING, SHADOW = DATA / "listing_cache.json", DATA / "shadow_kis_valuation"
DART = _first(os.environ.get("D101_DART_DB"), ROOT / "research/dart_history/dart_hist.db", ROOT.parent / "dh-q7m3k/research/dart_history/dart_hist.db")


def have_data():
    return all(p.exists() for p in (OHLCV, MARKET_FLOWS, LISTING, DART))


class NetworkBlocked(RuntimeError):
    pass


def block_network():
    """이 프로세스에서 바깥으로 나가는 접속을 모두 막는다."""
    def no(*a, **k):
        raise NetworkBlocked("검수 중에는 네트워크를 쓰지 않는다")
    socket.socket.connect = no
    socket.socket.connect_ex = no
    socket.create_connection = no
    socket.getaddrinfo = no


def connect(path):
    """읽기 전용 연결. 점수·판정 파일은 이름으로 거절한다."""
    p = Path(path).resolve()
    if any(w in p.name.lower() for w in FORBIDDEN):
        raise PermissionError(f"열지 않는 파일: {p.name}")
    con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True, timeout=10)
    con.execute("PRAGMA query_only=1")
    return con


def _range(d1, d2):
    if not (len(d1) == len(d2) == 8 and d1 <= d2 <= LAST_DAY):
        raise PermissionError(f"조회 범위 밖: {d1}~{d2} (끝은 {LAST_DAY})")
    return d1, d2


def krx_valuation(d1, d2):
    with connect(OHLCV) as c:
        return pd.read_sql("SELECT ticker,date,UPPER(market) market,pbr,per,div,bps,eps FROM valuation_daily WHERE date BETWEEN ? AND ?", c, params=_range(d1, d2))


def kis_flows(d1, d2):
    with connect(OHLCV) as c:
        return pd.read_sql("SELECT * FROM daily_flows WHERE date BETWEEN ? AND ?", c, params=_range(d1, d2))


def ohlcv(d1, d2):
    """본표 + 보충표(본표 우선)."""
    q = "SELECT ticker,date,open,high,low,close,volume,shares,change_pct,UPPER(market) market FROM {} WHERE date BETWEEN ? AND ?"
    with connect(OHLCV) as c:
        d = pd.concat([pd.read_sql(q.format(t), c, params=_range(d1, d2)) for t in ("daily_ohlcv", "daily_ohlcv_extra")], ignore_index=True)
    return d.drop_duplicates(["ticker", "date"])


def krx_market_flows(d1, d2):
    with connect(MARKET_FLOWS) as c:
        return pd.read_sql("SELECT market,date,investor,buy_val,net_val,net_qty FROM investor_daily WHERE date BETWEEN ? AND ?", c, params=_range(d1, d2))


def shadow_pair(day):
    """KIS 현재가의 BPS·EPS(+ 성공 표시·결산월)와 같은 날 KRX 의 BPS·EPS — 가격 칸은 읽지 않는다."""
    if day not in SHADOW_DAYS:
        raise PermissionError(f"조회 범위 밖: {day}")
    k = pd.read_csv(SHADOW / f"kis_val_{day}.csv", dtype={"ticker": str}, usecols=["ticker", "ok", "bps", "eps", "stac_month"], encoding="utf-8-sig")
    with connect(OHLCV) as c:
        x = pd.read_sql("SELECT ticker,UPPER(market) market,bps krx_bps,eps krx_eps FROM valuation_daily WHERE date=?", c, params=(day,))
    return x.merge(k[k.ok == 1], on="ticker", how="left")


def names():
    """종목 이름(스팩 표시용). 지금 목록이라 그 사이 상장폐지된 종목은 없다."""
    import json
    return {r["code"]: r["name"] for r in json.loads(LISTING.read_text(encoding="utf-8"))["rows"]}


def dart_annual(year=2025, as_of=LAST_DAY):
    """사업보고서의 지배주주 자본·순이익·자본금(연결 우선, 없으면 별도). as_of 뒤에 접수된 것은 뺀다."""
    import json
    with connect(DART) as c:
        rows = c.execute("SELECT stock_code,fs,rcept_no,items FROM reports WHERE year=? AND reprt='Y' AND api='ALL' AND status='000'", (year,)).fetchall()
    best = {}
    for sc, fs, rc, items in rows:
        if str(rc)[:8] > as_of or (sc in best and best[sc]["fs"] == "CFS"):
            continue
        it = json.loads(items or "[]")

        def pick(sj, *ids):
            for a in ids:
                for x in it:
                    if x.get("account_id") == a and x.get("sj_div") in sj:
                        try:
                            return float(str(x["thstrm_amount"]).replace(",", ""))
                        except (KeyError, ValueError):
                            pass
            return None
        total = pick(("BS",), "ifrs-full_Equity")
        best[sc] = {"ticker": sc, "fs": fs, "rcept_dt": str(rc)[:8], "equity_total": total,
                    "equity": pick(("BS",), "ifrs-full_EquityAttributableToOwnersOfParent", "ifrs-full_Equity"),
                    "net_income": pick(("IS", "CIS"), "ifrs-full_ProfitLossAttributableToOwnersOfParent", "ifrs-full_ProfitLoss"),
                    "capital": pick(("BS",), "ifrs-full_IssuedCapital")}
    return pd.DataFrame(best.values()).astype({"equity": float, "equity_total": float, "net_income": float, "capital": float})
