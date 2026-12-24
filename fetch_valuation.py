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

import pandas as pd


try:
    from krx_public import load_stock
    stock = load_stock()      # 로그인 없이(2026-12-24 · P50)
except ImportError:
    raise SystemExit("pykrx가 필요합니다.  pip install pykrx")


def _valid(df):
    """받은 펀더멘털이 '실데이터'인지. 전부 0/NaN 이면 무효."""
    if df is None or len(df) == 0 or "PBR" not in df.columns:
        return False
    pbr = pd.to_numeric(df["PBR"], errors="coerce").fillna(0)
    return (pbr > 0).sum() >= max(5, int(len(df) * 0.1))


def _try_one(date_str, market):
    try:
        df = stock.get_market_fundamental(date_str, market=market)
    except Exception:
        return None
    return df if _valid(df) else None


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None, help="YYYYMMDD (기본: 오늘)")
    args = ap.parse_args()
    req_date = args.date or dt.date.today().strftime("%Y%m%d")

    any_ok = False
    for mkt_key, mkt_api in [("kospi", "KOSPI"), ("kosdaq", "KOSDAQ")]:
        df, used = fetch_one(req_date, mkt_api)
        if df is None:
            print(f"[건너뜀] {mkt_api}: {req_date} 부근에서 유효 데이터를 못 받음 "
                  f"(휴장/미게시 또는 KRX 응답 없음·점검). value 없이 진행.")
            continue
        out = f"valuation_{mkt_key}_{req_date}.csv"
        df.to_csv(out, index=False, encoding="utf-8-sig")
        med = pd.to_numeric(df["PBR"], errors="coerce").replace(0, pd.NA).median()
        note = "" if used == req_date else f"  (실데이터일: {used})"
        print(f"[OK] {out}  ({len(df)} 종목)  PBR 중앙값={med:.2f}{note}")
        any_ok = True

    if not any_ok:
        print("두 시장 모두 유효 데이터를 못 받았습니다. data.krx.co.kr 이 열리는지(점검·이용 제한) 확인하세요.")


if __name__ == "__main__":
    main()
