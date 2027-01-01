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


NEED = [f"{n}_net_{u}" for u in ("val", "qty") for n in ("person", "foreign", "inst", *INST_PARTS)]


def complete_rows(flows):
    """아홉 구분이 다 찬 행만. 빈 칸이 있는 행은 '수급이 없는 종목'으로 본다 — 0 으로 더하면 기타금융·기타법인이 조용히 틀린다."""
    return flows[flows[NEED].notna().all(axis=1)]


def aggregate_flows(flows, market):
    """종목별 표 → (market, date, investor, net_val 원, net_qty 주, n_tickers). market: {ticker: 'KOSPI'|'KOSDAQ'}.
    시장을 모르는 종목과 빈 칸이 있는 행은 더하지 않는다. **그래도 되는 날인지는 full_days() 로 따로 본다.**"""
    if flows.duplicated(["ticker", "date"]).any():
        raise ValueError("같은 종목·날짜가 두 번 들어 있다 — 두 번 더해진다")
    f = complete_rows(flows).copy()
    f["market"] = f.ticker.map(market)
    f = f[f.market.notna()]
    cols = NEED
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
    return pd.concat(out, ignore_index=True)


def turnover_coverage(flows, prices, market):
    """거래된 종목 가운데 수급 행이 있는 종목의 거래대금 비중 — (market, date) 별. prices: ticker, date, close, volume.
    종목 수로 보면 5% 가 빠진 날이 거래대금으로는 30% 가 빠진 날일 수 있다(큰 종목이 빠지면 합계가 통째로 틀린다)."""
    p = prices[(prices.volume > 0) & prices.close.notna()].copy()
    p["market"] = p.ticker.map(market)
    p["v"] = p.close * p.volume
    ok = complete_rows(flows)
    have = set(zip(ok.ticker, ok.date))
    p["got"] = p.v.where([k in have for k in zip(p.ticker, p.date)], 0.0)
    g = p.groupby(["market", "date"])[["got", "v"]].sum()
    return g.got / g.v


def full_days(flows, prices, market, need=.99):
    """합계를 써도 되는 (market, date) 모음과 못 쓰는 까닭. 둘을 다 본다:
    ① 거래된 종목의 거래대금 need 이상에 수급 행이 있다  ② 시장을 모르는데 수급이 0 이 아닌 종목이 없다
    — 새로 상장한 종목은 시세 표에도 없을 수 있어 ① 만으로는 빠진 줄 모른다(2026-10-22 는 ① 이 100% 인데 시세 표가 KRX 거래대금의 70% 였다).
    앞의 0 이 잘린 짧은 코드(6자리 미만)는 온전한 코드의 행이 따로 있는 찌꺼기라 세지 않는다."""
    cov = turnover_coverage(flows, prices, market)
    lost = flows[flows.ticker.map(market).isna() & (flows.ticker.str.len() == 6)]
    lost = lost[(lost[["person_net_val", "foreign_net_val", "inst_net_val"]].fillna(0) != 0).any(axis=1)]
    unknown = lost.groupby("date").ticker.apply(lambda x: sorted(set(x))).to_dict()
    bad = {k: f"수급 행 {c:.1%}" for k, c in cov.items() if c < need}
    bad.update({k: f"시장 모르는 종목 {len(unknown[k[1]])}" for k in cov.index if k[1] in unknown and k not in bad})
    return {k for k in cov.index if k not in bad}, bad


def coverage(flows, date, prev_date):
    """그날 들어온 종목 수 ÷ 직전 거래일 종목 수 — 배치 저녁에는 95% 쯤만 들어온다(다음 배치에서 채워진다)."""
    a, b = set(flows.loc[flows.date == date, "ticker"]), set(flows.loc[flows.date == prev_date, "ticker"])
    return (len(a & b) / len(b)) if b else 0.0


def to_investor_rows(agg, fetched_at):
    """investor_daily 의 행 꼴(market, date, investor, buy, sell, net 대금 · buy, sell, net 수량, is_aggregate, fetched_at, source).
    매수·매도는 None. 외국인 합계는 '외국인' 칸에 넣지 않고 '외국인합계'(is_aggregate=1)로 둔다 — 옛 KRX 행의 '외국인'과 정의가 달라 섞이면 안 된다."""
    return [(r.market, r.date, r.investor, None, None, int(round(r.net_val)), None, None, int(round(r.net_qty)), 1 if r.investor == FOREIGN else 0, fetched_at, SOURCE)
            for r in agg.itertuples()]
