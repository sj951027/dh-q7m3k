# -*- coding: utf-8 -*-
"""
fetch_valuation.py  (댁의 PC에서 실행 — 네트워크 필요 · KRX 로그인 없음)
==================================================================
pykrx로 KOSPI/KOSDAQ 전종목의 PBR/PER/배당수익률을 받아
v3_rescore.py 가 자동으로 읽는 파일을 만든다:

    valuation_kospi_{run_id}.csv
    valuation_kosdaq_{run_id}.csv

컬럼: ticker, PBR, PER, DIV, BPS, EPS

설치(한 번만):
    pip install pykrx

KRX 로그인: 쓰지 않는다 (2026-12-24 · P50)
  KRX 가 2026-12-25 부터 통계 조회를 로그인 없이 열고 구매 이력 없는 회원 정보를 파기했다.
  pykrx 는 krx_public.load_stock() 으로만 불러온다(import·조회 때의 자동 로그인을 막는다).
  0으로 채워진 빈 표가 오면 '무효'로 보고 저장하지 않는다(점수 오염 방지).

실행:
    python fetch_valuation.py
    python fetch_valuation.py --date 20260603
"""
import argparse
import datetime as dt
import json
import os
import sys

import pandas as pd


# 종료코드 [이슈 #18-2]: 0 = 두 시장 모두 받음 · 2 = 한 시장만 · 3 = 하나도 못 받음(불러오기 실패 포함). v3_daily 는 어느 쪽이든 계속 간다.
LOAD_ERR = ""
try:
    from krx_public import load_stock, reason, watch
    stock = load_stock()      # 로그인 없이(2026-12-24 · P50)
except ImportError:
    raise SystemExit("pykrx가 필요합니다.  pip install pykrx")
except Exception as e:        # 불러오는 순간의 다른 오류 — 긴 오류 글 대신 main 에서 한 줄
    LOAD_ERR = f"불러오기 오류 {type(e).__name__}"

STATUS_PATH = os.path.join("logs", "valuation_status.json")   # 시장별 결과 — 텔레그램이 읽는다(표시 전용)
WHY = {}                      # {시장: 요청한 날짜의 값을 못 받은 까닭}


def _valid(df):
    """받은 펀더멘털이 '실데이터'인지. 전부 0/NaN 이면 무효."""
    if df is None or len(df) == 0 or "PBR" not in df.columns:
        return False
    pbr = pd.to_numeric(df["PBR"], errors="coerce").fillna(0)
    return (pbr > 0).sum() >= max(5, int(len(df) * 0.1))


def _try_one(date_str, market):
    with watch() as seen:
        try:
            df = stock.get_market_fundamental(date_str, market=market)
        except Exception:
            df = None
    if _valid(df):
        return df
    WHY.setdefault(market, reason(seen))       # 첫 시도 = 요청한 날짜
    return None


def fetch_one(req_date, market, lookback=10):
    base = dt.datetime.strptime(req_date, "%Y%m%d")
    for i in range(lookback):
        ds = (base - dt.timedelta(days=i)).strftime("%Y%m%d")
        f = _try_one(ds, market)
        if f is not None:
            f = f.reset_index()
            f = f.rename(columns={f.columns[0]: "ticker"})
            f["ticker"] = f["ticker"].astype(str).str.zfill(6)
            keep = [c for c in ["ticker", "PBR", "PER", "DIV", "BPS", "EPS"]
                    if c in f.columns]
            return f[keep], ds
    return None, None


def write_status(run_id, markets):
    """시장별 결과를 logs/valuation_status.json 에 남긴다(못 써도 비치명)."""
    try:
        os.makedirs("logs", exist_ok=True)
        with open(STATUS_PATH + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"run_id": run_id, "markets": markets}, f, ensure_ascii=False)
        os.replace(STATUS_PATH + ".tmp", STATUS_PATH)
    except Exception as e:
        print(f"[참고] 결과 파일을 못 씀(비치명): {type(e).__name__}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None, help="YYYYMMDD (기본: 오늘)")
    args = ap.parse_args()
    req_date = args.date or dt.date.today().strftime("%Y%m%d")

    if LOAD_ERR:
        print(f"[중단] pykrx 를 불러오지 못함({LOAD_ERR}). value 없이 진행.")
        write_status(req_date, {m: {"used": None, "why": LOAD_ERR} for m in ("kospi", "kosdaq")})
        return 3
    markets = {}
    for mkt_key, mkt_api in [("kospi", "KOSPI"), ("kosdaq", "KOSDAQ")]:
        df, used = fetch_one(req_date, mkt_api)
        markets[mkt_key] = {"used": used, "why": WHY.get(mkt_api, "")}
        if df is None:
            print(f"[건너뜀] {mkt_api}: {req_date} 부근에서 유효 데이터를 못 받음 "
                  f"({WHY.get(mkt_api)}). value 없이 진행.")
            continue
        out = f"valuation_{mkt_key}_{req_date}.csv"
        df.to_csv(out, index=False, encoding="utf-8-sig")
        med = pd.to_numeric(df["PBR"], errors="coerce").replace(0, pd.NA).median()
        note = "" if used == req_date else f"  (실데이터일: {used} · {req_date} 는 {WHY.get(mkt_api)})"
        print(f"[OK] {out}  ({len(df)} 종목)  PBR 중앙값={med:.2f}{note}")

    write_status(req_date, markets)
    n_ok = sum(1 for m in markets.values() if m["used"])
    if not n_ok:
        print("두 시장 모두 유효 데이터를 못 받았습니다. data.krx.co.kr 이 열리는지(점검·이용 제한) 확인하세요.")
    return {2: 0, 1: 2, 0: 3}[n_ok]


if __name__ == "__main__":
    sys.exit(main())
