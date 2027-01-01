# -*- coding: utf-8 -*-
"""시장 수급 어댑터 — KIS 종목별 순매수를 더해 KRX 11구분 꼴로 (순수 · 네트워크·DB 없음)

채울 수 있는 것: 순매수 대금·수량. 못 채우는 것: 매수·매도 총액, '외국인'과 '기타외국인'의 구분(합계만 된다).
거래대금(비율의 분모)은 여기서 만들지 않는다 — 저장된 자료에 KRX 와 같은 값이 없다(REPORT 참고)."""
import pandas as pd

KRX_DETAIL = ["금융투자", "보험", "투신", "사모", "은행", "기타금융", "연기금", "기타법인", "개인", "외국인", "기타외국인", "전체"]
FOREIGN = "외국인합계"                       # = KRX 외국인 + 기타외국인
MERGED = ["금융투자", "보험", "투신", "사모", "은행", "기타금융", "연기금", "기타법인", "개인", FOREIGN]
DIRECT = {"금융투자": "secfirm", "보험": "insu", "투신": "trust", "사모": "prveq", "은행": "bank", "연기금": "pension", "개인": "person", FOREIGN: "foreign"}
INST_PARTS = ["secfirm", "insu", "trust", "prveq", "bank", "pension"]
SOURCE = "KIS daily_flows sum (FHPTJ04160001)"
VAL_UNIT = 1_000_000                        # daily_flows 의 대금 단위는 백만원 → 원


def aggregate_flows(flows, market):
    """종목별 표 → (market, date, investor, net_val 원, net_qty 주, n_tickers). market: {ticker: 'KOSPI'|'KOSDAQ'}.
    시장을 모르는 종목은 빼고 attrs['unmapped'] 에 코드로 남긴다. 세부 칸이 빈 행이 하나라도 있는 날은 빼고 attrs['bad_dates'] 에 남긴다
    (빈 칸을 0 으로 더하면 기타금융·기타법인이 조용히 틀린다)."""
    f = flows.copy()
    f["market"] = f.ticker.map(market)
    unmapped = sorted(f.loc[f.market.isna(), "ticker"].unique())
    f = f[f.market.notna()]
    names = ["person", "foreign", "inst", *INST_PARTS]
    cols = [f"{n}_net_{u}" for u in ("val", "qty") for n in names]
    holes = f[cols].isna().any(axis=1)
    bad = sorted(f.loc[holes, "date"].unique())
    f = f[~f.date.isin(bad)]
    g = f.groupby(["market", "date"])
    s = g[cols].sum()
    out = []
    for inv in MERGED:
        r = pd.DataFrame(index=s.index)
        for u, mul in (("val", VAL_UNIT), ("qty", 1)):
            col = lambda n: s[f"{n}_net_{u}"]
            if inv in DIRECT:
                x = col(DIRECT[inv])
            elif inv == "기타금융":
                x = col("inst") - sum(col(n) for n in INST_PARTS)
            else:                                                # 기타법인 = 나머지(시장 전체 순매수 합은 0)
                x = -(col("person") + col("foreign") + col("inst"))
            r[f"net_{u}"] = x * mul
        out.append(r.assign(investor=inv, n_tickers=g.size()).reset_index())
    d = pd.concat(out, ignore_index=True) if out else pd.DataFrame()
    d.attrs["unmapped"], d.attrs["bad_dates"] = unmapped, bad
    return d


def coverage(flows, date, prev_date):
    """그날 들어온 종목 수 ÷ 직전 거래일 종목 수 — 배치 저녁에는 95% 쯤만 들어온다(다음 배치에서 채워진다)."""
    a, b = set(flows.loc[flows.date == date, "ticker"]), set(flows.loc[flows.date == prev_date, "ticker"])
    return (len(a & b) / len(b)) if b else 0.0


def to_investor_rows(agg, fetched_at):
    """investor_daily 의 행 꼴(market, date, investor, buy, sell, net 대금 · buy, sell, net 수량, is_aggregate, fetched_at, source).
    매수·매도는 None. 외국인 합계는 '외국인' 칸에 넣지 않고 '외국인합계'(is_aggregate=1)로 둔다 — 옛 KRX 행의 '외국인'과 정의가 달라 섞이면 안 된다."""
    return [(r.market, r.date, r.investor, None, None, int(round(r.net_val)), None, None, int(round(r.net_qty)), 1 if r.investor == FOREIGN else 0, fetched_at, SOURCE)
            for r in agg.itertuples()]
