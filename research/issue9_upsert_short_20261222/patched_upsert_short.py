# -*- coding: utf-8 -*-
"""이슈 #9 — kis_flows.upsert_short 의 고친 안(제안 · 운영 파일에는 아직 안 넣음 · 2026-12-22).

바뀌는 것은 이 함수 하나다. 행 전체를 다시 쓰는 INSERT OR REPLACE 대신,
같은 (ticker, date) 행이 있으면 칸별로 갱신하되 **신용 세 칸만** 새 값이 비어 있을 때 있던 값을 지킨다.
공매도·대차·fetched_at 은 종전과 똑같이 새 값으로 쓴다(새 값이 비어 있으면 빈 값 — 종전 동작 그대로).

kis_flows.py 에 넣을 때는 아래 함수 본문으로 기존 upsert_short 를 바꾼다(SHORT_COLS 는 그 파일의 것을 쓴다).
"""

SHORT_COLS = ["short_qty", "short_vol_ratio", "short_val",
              "credit_bal_qty", "credit_bal_amt", "credit_bal_rate",
              "loan_bal_qty", "loan_bal_amt", "loan_chg"]


def upsert_short(con, ticker, by_date, fetched_at):
    """short_flows 적재. 반환 (신규, 재기록).
    [이슈 #9] 신용 칸(credit_bal_*)은 새 값이 비어 있으면 있던 값을 지킨다 — 신용 API 는 최근 30건만 줘서,
    행 전체를 다시 쓰면 30거래일보다 오래된 날짜의 신용 값이 매일 지워졌다. 공매도·대차 칸은 종전대로 새 값."""
    if not by_date:
        return 0, 0
    have = {d for (d,) in con.execute(
        "SELECT date FROM short_flows WHERE ticker=?", (ticker,))}
    new = sum(1 for d in by_date if d not in have)
    cols = ["date"] + SHORT_COLS + ["fetched_at"]
    placeholders = ",".join(["?"] * (len(cols) + 1))
    col_sql = ",".join(['ticker'] + [f'"{c}"' for c in cols])
    payload = [tuple([ticker, dt] + [vals.get(c) for c in SHORT_COLS] + [fetched_at])
               for dt, vals in by_date.items()]
    set_sql = ",".join(
        (f'"{c}"=COALESCE(excluded."{c}", short_flows."{c}")' if c.startswith("credit_bal_")
         else f'"{c}"=excluded."{c}"')
        for c in SHORT_COLS + ["fetched_at"])
    con.executemany(
        f"INSERT INTO short_flows ({col_sql}) VALUES ({placeholders}) "
        f"ON CONFLICT(ticker, date) DO UPDATE SET {set_sql}", payload)
    con.commit()
    return new, len(by_date) - new
