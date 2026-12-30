# -*- coding: utf-8 -*-
"""
extra_ohlcv.py — 시세 보충 표 `daily_ohlcv_extra` (대형 트랙 판정 전용)

왜: 본 시세 수집(universe_ohlcv.py)은 FDR 상장목록에서 Market 이 정확히 KOSPI/KOSDAQ 이고 숫자 6자리 코드인
   종목만 담는다 → 코스닥 글로벌 세그먼트(알테오젠·에코프로 …)·영문 섞인 신규 코드(0126Z0 …)가 시세 DB에 없다.
   대형 트랙(ls_t1)은 그 종목에도 점수가 있어 선행수익을 못 구하면 판정 표본에서 조용히 빠진다
   (코스닥 쪽 시총 40% — research/RESEARCH_ohlcv_gap_large_20261003.md).
어떻게: 본 표(daily_ohlcv)는 건드리지 않는다(lowvol·wu 유니버스 불변 — 현역 모델 spec 동결).
   상장목록 캐시(listing_cache)에 있지만 daily_ohlcv 에 없는 종목만 **별도 표** daily_ohlcv_extra 에 담는다.
   읽는 쪽(leaderboard.py ls_t1 블록·build_large_test.py)은 본 표를 우선하고, 본 표에 없는 종목만 이 표로 채운다.
   사용자 결정 2026-10-03 (a)안.

사용:
  python extra_ohlcv.py                     # 일상 증분(최근 7일 재확인) — run_all_and_diversify.bat 에서 universe_ohlcv 다음
  python extra_ohlcv.py --backfill --years 3
  python extra_ohlcv.py --status
"""
import argparse
import sqlite3
import sys
import os
from datetime import datetime, timedelta

import universe_ohlcv as U          # fetch_ohlcv / _safe_int / DB_PATH 재사용 (본 표에는 쓰지 않음)

TABLE = "daily_ohlcv_extra"
INCREMENTAL_WINDOW = 7
# [2026-12-02 · D57] 상장목록에서 '새 대상'을 받을지. False = 보충표를 지금 있는 종목(136)으로 묶어 둔다.
#   왜: 평소에는 시세 수집이 걸러 낸 목록을 캐시에 먼저 덮어써서 새 대상이 늘 0 이다. 그런데 FDR 이 죽은 날
#   (또는 배치 밖에서 따로 돌릴 때)에는 캐시가 전날 대형 트랙 단계의 넓은 목록이라 신규 코드 종목이 새 대상으로
#   잡힌다(12/02 기준 12종목 — 그중 1종목은 ls_t1 점수 32행). 들어오면 계속 받게 되어 대형 판정(≈12/28) 표본이
#   서버 상태에 따라 달라진다. 신규 코드도 받을지는 대형 판정 뒤에 다시 정한다(PROMISES P26) — 그때 True 로.
ACCEPT_NEW_FROM_LISTING = False

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
    ticker        TEXT NOT NULL,
    date          TEXT NOT NULL,
    open          INTEGER, high INTEGER, low INTEGER, close INTEGER,
    volume        INTEGER,
    change_pct    REAL,
    shares        INTEGER,
    is_suspended  INTEGER DEFAULT 0,
    market        TEXT,
    fetched_at    TEXT,
    PRIMARY KEY (ticker, date)
);
CREATE INDEX IF NOT EXISTS idx_ohlcv_extra_date ON {TABLE}(date);
"""


def _connect(path=None):
    p = path or U.DB_PATH
    if not os.path.exists(p):
        raise SystemExit(f"ohlcv.db 없음: {p} — 본 시세 표가 먼저 있어야 한다")
    con = sqlite3.connect(p)
    con.executescript(SCHEMA)
    return con


def target_tickers(con):
    """보충 대상 = ① 상장목록 캐시(KOSPI/KOSDAQ)에 있고 daily_ohlcv 에 한 번도 없는 종목
                 + ② 이미 이 표에 있는 종목(본 표에 아직 없는 것). 반환 (list of dict, 캐시 시각).
    [2026-10-07] ②를 더했다 — 상장목록 캐시의 출처가 FDR 로 바뀌면서 코스닥 글로벌·영문코드 136종목이 목록에서
    빠져 ①이 0 이 됐고, 그 결과 이 표가 10/02 에서 조용히 멈춰 있었다(10/06·10/07 배치 로그 '보충 대상 0종목').
    이 표에 한 번 들어온 종목은 목록 출처와 무관하게 계속 받는다. 본 표에 생기면 그때 빠진다(읽는 쪽은 본 표 우선)."""
    import listing_cache
    rows, at = listing_cache.load("KRX")
    have = {r[0] for r in con.execute("SELECT DISTINCT ticker FROM daily_ohlcv")}
    out = [r for r in (rows or []) if r.get("market") in ("KOSPI", "KOSDAQ") and r.get("code") and r["code"] not in have]
    n_held = 0
    if not ACCEPT_NEW_FROM_LISTING:
        # 새 대상은 받지 않는다(D57). 이미 보충표에 있는 종목은 아래 ②가 평소 날과 똑같이(표의 마지막 행 기준) 잡는다.
        in_table = {r[0] for r in con.execute(f"SELECT DISTINCT ticker FROM {TABLE}")}
        n_held = sum(1 for r in out if r["code"] not in in_table)
        out = []
    seen = {r["code"] for r in out}
    n_list = len(out)
    for code, market, shares in con.execute(
            f"SELECT t.ticker, t.market, t.shares FROM {TABLE} t "
            f"WHERE t.date = (SELECT MAX(date) FROM {TABLE} WHERE ticker = t.ticker) ORDER BY t.ticker"):
        if code in have or code in seen:
            continue
        out.append({"code": code, "market": market or "", "shares": shares, "name": ""})
        seen.add(code)
    if not out and not rows:
        raise SystemExit("listing_cache 비어 있음 — 배치가 한 번 돌아 캐시가 있어야 한다")
    print(f"  대상 구성: 상장목록 기준 {n_list}종목 + 보충표 기존 {len(out) - n_list}종목"
          + (f" · 상장목록의 새 대상 {n_held}종목은 받지 않음(D57 — 보충표 묶어 둠)" if n_held else ""))
    return out, at


def latest_date(con, ticker):
    r = con.execute(f"SELECT MAX(date) FROM {TABLE} WHERE ticker=?", (ticker,)).fetchone()
    return r[0] if r else None


def _ymd(idx):
    return idx.strftime("%Y%m%d") if hasattr(idx, "strftime") else str(idx).replace("-", "")[:8]


def adjustment_detected(con, code, df, tol=None):
    """[2026-12-21 이슈 #7] 본 표의 U.adjustment_detected 와 같은 검사를 보충표에 — 재확인 창의 겹치는 날짜에서
    보충표 종가와 새 종가가 tol(본 표와 같은 U.ADJ_TOL) 넘게 어긋나면 True(수정주가 재조정: 감자·분할·병합)."""
    tol = U.ADJ_TOL if tol is None else tol
    try:
        dates = [_ymd(idx) for idx in df.index]
        if not dates:
            return False
        old = dict(con.execute(f"SELECT date, close FROM {TABLE} WHERE ticker=? AND date BETWEEN ? AND ?",
                               (code, min(dates), max(dates))).fetchall())
        for idx, r in df.iterrows():
            c_old = old.get(_ymd(idx)); c_new = U._safe_int(r.get("Close"))
            if c_old and c_new and abs(c_new / c_old - 1.0) > tol:
                return True
    except Exception:
        return False
    return False


def shares_map(con, code):
    """보충표에 이미 있는 날짜별 주식수 — 전 기간을 다시 받을 때 그 날짜의 값을 그대로 둔다(본 표 shares_map 대응)."""
    return dict(con.execute(f"SELECT date, shares FROM {TABLE} WHERE ticker=?", (code,)).fetchall())


def full_start_for(con, code, global_start):
    """전 기간 재적재 시작일: 보충표의 가장 오래된 날짜와 백필 기준일 중 더 이른 쪽(옛 배수 행이 남지 않게)."""
    r = con.execute(f"SELECT MIN(date) FROM {TABLE} WHERE ticker=?", (code,)).fetchone()
    first = r[0] if r and r[0] else None
    return min(f"{first[:4]}-{first[4:6]}-{first[6:]}", global_start) if first else global_start


def upsert(con, code, market, shares, df, fetched_at, shares_by_date=None):
    """shares_by_date: {YYYYMMDD: shares} — 전 기간 재적재 때 기존 날짜의 주식수를 보존(없으면 종전과 같다)."""
    rows = []
    for idx, r in df.iterrows():
        d = _ymd(idx)
        vol = U._safe_int(r.get("Volume"))
        rows.append((code, d, U._safe_int(r.get("Open")), U._safe_int(r.get("High")), U._safe_int(r.get("Low")),
                     U._safe_int(r.get("Close")), vol,
                     float(r["Change"]) if "Change" in r and r["Change"] == r["Change"] else None,
                     (shares_by_date.get(d, shares) if shares_by_date else shares),
                     1 if (vol is None or vol == 0) else 0, market, fetched_at))
    if rows:
        con.executemany(f"INSERT OR REPLACE INTO {TABLE} (ticker,date,open,high,low,close,volume,change_pct,"
                        f"shares,is_suspended,market,fetched_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    return len(rows)


def collect(backfill=False, years=3, window=INCREMENTAL_WINDOW, db=None, tickers=None):
    """tickers: [2026-12-21 이슈 #7] 지정한 종목만 전 기간을 다시 받는다(보충표에 있는 종목만 · 날짜별 주식수 보존).
    자동 감지가 못 잡는 것(이미 재확인 창 밖으로 지나간 재조정)을 손으로 고칠 때 — 사용자가 시킬 때만 돌린다."""
    con = _connect(db)
    targets, at = target_tickers(con)
    if tickers:
        want = {str(t).strip() for t in tickers if str(t).strip()}
        missing = sorted(want - {t["code"] for t in targets})
        if missing:
            print(f"  ⚠ 보충표 대상이 아닌 종목은 건너뜀: {', '.join(missing)}")
        targets = [t for t in targets if t["code"] in want]
    today = datetime.now()
    end = today.strftime("%Y-%m-%d")
    fetched_at = today.strftime("%Y%m%d_%H%M")
    global_start = (today - timedelta(days=365 * years)).strftime("%Y-%m-%d")
    print(f"• 보충 대상 {len(targets)}종목 (상장목록 캐시 {at}, daily_ohlcv 에 없는 종목 + 보충표 기존 종목) · "
          f"{'백필 ' + global_start + '~' if backfill else '증분 최근 ' + str(window) + '일'}")
    n_ok = n_skip = n_rows = 0
    for i, t in enumerate(targets, 1):
        code, mkt = t["code"], t["market"]
        smap = None
        if tickers:
            start = full_start_for(con, code, global_start)   # 지정 재적재: 전 기간
        elif backfill:
            start = global_start
        else:
            last = latest_date(con, code)
            if last:
                start = (datetime.strptime(last, "%Y%m%d") - timedelta(days=window)).strftime("%Y-%m-%d")
            else:
                start = global_start          # 새로 생긴 대상(신규 상장 등)은 처음 한 번 전 기간
        df = U.fetch_ohlcv(code, start, end)
        if df is None or isinstance(df, tuple):
            n_skip += 1
            con.execute("INSERT INTO ohlcv_skips(ticker,reason,at_date,fetched_at) VALUES (?,?,?,?)",
                        (code, "extra:" + (df[1] if isinstance(df, tuple) else "empty"), end.replace("-", ""), fetched_at))
            continue
        if tickers:
            smap = shares_map(con, code)                       # 지정 재적재: 기존 날짜의 주식수 보존
            print(f"  ♻️  {code} 지정 재적재 → 전 기간 {len(df)}행")
        elif not backfill and adjustment_detected(con, code, df):
            # [2026-12-21 이슈 #7] 수정주가 재조정 감지 → 전 기간을 다시 받아 옛 배수 행을 전부 교체(주식수는 날짜별 보존).
            #   본 표(universe_ohlcv.py · 2026-09-04)와 같은 보호. 7일 창만 덮어쓰면 그 앞은 옛 배수로 남아 가짜 급등이 생긴다.
            full = U.fetch_ohlcv(code, full_start_for(con, code, global_start), end)
            if full is None or isinstance(full, tuple):
                # 창만 적재하면 창 안이 새 배수로 바뀌어 다음 실행에서는 어긋남이 안 보인다(다시 감지되지 않는다)
                #   → 이번엔 이 종목을 적재하지 않고 그대로 둔다. 다음 실행이 같은 어긋남을 다시 보고 전 기간을 받는다.
                print(f"  ⚠️  {code} 수정주가 재조정 감지했으나 전 기간 재수집 실패 — 이번엔 적재하지 않음(다음 실행에서 다시 감지)")
                n_skip += 1
                con.execute("INSERT INTO ohlcv_skips(ticker,reason,at_date,fetched_at) VALUES (?,?,?,?)",
                            (code, "extra:readjust_full_fetch_failed", end.replace("-", ""), fetched_at))
                continue
            else:
                df = full; smap = shares_map(con, code)
                print(f"  ♻️  {code} 수정주가 재조정 감지(재확인 창 종가 불일치 >{U.ADJ_TOL:.0%}) → 전 기간 {len(df)}행 재적재")
        n_rows += upsert(con, code, mkt, t.get("shares"), df, fetched_at, shares_by_date=smap)
        n_ok += 1
        if i % 50 == 0 or i == len(targets):
            con.commit()
            print(f"  [{i}/{len(targets)}] ok={n_ok} skip={n_skip} rows={n_rows:,}")
    con.commit()
    status(con)
    con.close()
    return n_skip, len(targets)


def status(con=None, db=None):
    own = con is None
    if own:   # [2026-10-03] --status 는 읽기 전용(표를 만들지 않는다)
        p = db or U.DB_PATH
        con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        if not con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone():
            print(f"• {TABLE}: 아직 없음(백필 전)"); con.close(); return
    n, nt, d0, d1 = con.execute(f"SELECT COUNT(*), COUNT(DISTINCT ticker), MIN(date), MAX(date) FROM {TABLE}").fetchone()
    dup = con.execute(f"SELECT COUNT(DISTINCT e.ticker) FROM {TABLE} e WHERE e.ticker IN (SELECT DISTINCT ticker FROM daily_ohlcv)").fetchone()[0]
    print(f"• {TABLE}: {nt}종목 {n:,}행 {d0}~{d1} · 본 표와 겹치는 종목 {dup}(겹치면 읽는 쪽이 본 표 우선)")
    if own:
        con.close()


def load_extra_close(db=None, exclude=()):
    """읽기 전용: date×ticker 종가표. exclude(본 표 종목)에 있는 종목은 뺀다 — 본 표 우선.
    표가 없으면 빈 DataFrame. leaderboard.py(ls_t1 블록)·build_large_test.py 가 쓴다."""
    import pandas as pd
    p = db or U.DB_PATH
    if not os.path.exists(p):
        return pd.DataFrame()
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    try:
        if not con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone():
            return pd.DataFrame()
        px = pd.read_sql(f"SELECT ticker, date, close FROM {TABLE}", con)
    finally:
        con.close()
    if px.empty:
        return pd.DataFrame()
    px["ticker"] = px["ticker"].astype(str)
    px = px[~px["ticker"].isin(set(exclude))]
    return px.pivot_table(index="date", columns="ticker", values="close", aggfunc="last").sort_index()


def merge_extra(wide, db=None):
    """[이슈 #12] 읽기 전용: 본 표 date×ticker 표들({열 이름: 표}, 첫 표가 기준)에 보충표를 합친다 → (합친 표들, 보충 종목의 시장).
    규칙은 paper_account.load_prices 와 같다 — 본 표에 값이 있는 (종목, 날짜)는 본 표 · 달력은 본 표 것(보충표에만 있는 날짜는 버린다) ·
    보충표를 못 읽거나 비어 있으면 조용히 넘기지 않고 예외 · 마지막 날 시세가 없는 종목이 있으면 경고 한 줄. 성적표(build_scoreboard)·따라사기(build_cross_sim)가 쓴다.
    순위 상관 판정(leaderboard.load_ohlcv)과 ls_t1 블록(load_extra_close)은 이 함수를 쓰지 않는다."""
    import pandas as pd
    base = next(iter(wide.values())); days = base.index
    try:
        con = sqlite3.connect(f"file:{db or U.DB_PATH}?mode=ro", uri=True)
        try:
            ex = pd.read_sql(f"SELECT ticker,date,market,{','.join(wide)} FROM {TABLE} WHERE date>=?", con, params=(str(days[0]),))
        finally:
            con.close()
    except Exception as e:
        raise RuntimeError(f"보충표 {TABLE} 를 읽지 못함: {type(e).__name__}") from None
    ex["ticker"] = ex["ticker"].astype(str)
    ex = ex[ex["date"].isin(days)]
    if ex.empty:
        raise RuntimeError(f"보충표 {TABLE} 에 쓸 행이 없음")
    last = ex[~ex["ticker"].isin(base.columns)].groupby("ticker")["date"].max(); n_old = int((last < days[-1]).sum())
    if n_old:                                                          # 수집이 멈추면 따라사기는 마지막 값에 묶이고 성적표는 그 종목을 뺀다
        print(f"   {'⚠ 보충표 낡음' if last.max() < days[-1] else '· 보충표'}: {days[-1]} 시세가 없는 종목 {n_old}/{len(last)} (보충표 마지막 날짜 {last.max()})")
    out = {}
    for c, w in wide.items():
        e = ex.pivot(index="date", columns="ticker", values=c).reindex(days)
        new = e[e.columns.difference(w.columns)]
        m = pd.concat([w, new], axis=1)
        for t in e.columns.intersection(w.columns):                    # 두 표에 다 있는 종목(지금 0): 본 표 행이 없는 날만 채운다
            m[t] = w[t].where(base[t].notna() | w[t].notna(), e[t])
        out[c] = m
    return out, ex.groupby("ticker")["market"].last()


def main():
    ap = argparse.ArgumentParser(description="대형 트랙용 시세 보충 표(daily_ohlcv_extra) 수집")
    ap.add_argument("--backfill", action="store_true")
    ap.add_argument("--years", type=int, default=3)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--db", default=None)
    ap.add_argument("--tickers", default=None, help="쉼표로 구분한 종목만 전 기간 재적재(보충표에 있는 종목만 · 날짜별 주식수 보존)")
    a = ap.parse_args()
    if a.status:
        status(db=a.db); return 0
    n_skip, n_targets = collect(backfill=a.backfill, years=a.years, db=a.db,
                                tickers=[t for t in a.tickers.split(",") if t.strip()] if a.tickers else None)
    if n_targets and n_skip >= n_targets:   # [2026-10-03] 전부 실패 → 배치 FAILED 에 잡히게. 일부 실패는 로그만(한 종목 때문에 전체를 세우지 않음)
        print(f"❌ 보충 수집 전부 실패({n_skip}/{n_targets})"); return 2
    if n_skip: print(f"⚠ 보충 수집 일부 실패 {n_skip}/{n_targets} — 다음 증분에서 재시도")
    return 0


if __name__ == "__main__":
    sys.exit(main())
