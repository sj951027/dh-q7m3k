# -*- coding: utf-8 -*-
"""본 시세 표(daily_ohlcv)에서 가격 배수가 끊긴 자리를 문턱 없이 다시 뽑는다(읽기 전용 · 네트워크 없음 · 수익/모델 값 안 봄).

원리: change_pct 는 그날 받은 응답 안에서 계산된 등락이다. 그래서 `그날 종가 / (1 + change_pct)` = 그 응답이 말하는 전날 종가.
      이것이 DB 에 저장된 전날 종가와 다르면 두 행이 서로 다른 배수로 저장된 것이다. 상한가·급등은 두 값이 같으므로 여기 안 걸린다.
      종가는 정수라 반올림으로 ±0.5원까지 어긋날 수 있어 0.6원 · 0.02% 를 넘는 것만 센다.
끊긴 자리의 날짜는 사건 날짜가 아니다 — 재확인 창(7일)의 첫날이다. 새 배수가 처음 보인 실행은 그 행의 fetched_at(마지막으로 다시 쓴 실행)이거나,
      끊긴 날 바로 앞이 평일 휴일이면 그보다 한 번 앞이다(같은 첫 행을 두 실행이 이어서 쓴다). 9/23 부터는 종가 정정 상세 기록의 첫 실행을 쓴다.
출력: out/breaks.csv (저장 값은 배수·날짜·주식수·공시 제목) + 화면 요약
실행: python -X utf8 scan_breaks.py
"""
import collections
import csv
import datetime as dt
import re
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DB = ROOT.parent / "dh-q7m3k-data" / "ohlcv.db"
ISSUE10 = ROOT / "research" / "issue_impact_audit_20261222" / "out" / "i10_breaks.csv"


REV = ROOT / "logs" / "close_revisions_detail.csv"
# 휴일이 끼어 fetched_at 으로는 못 가르는 것 가운데 다른 자료로 정한 것: 7/27 실행의 stage1 가격·1주 등락을 거꾸로 풀면 7/20 종가가 이미 새 배수(012205 는 같은 증자)
FIXED = {"012200": "20260727", "012205": "20260727"}


def first_seen(t, prev, bd, seen):
    """(새 배수가 처음 보인 실행 날짜, 확실한가)."""
    if REV.exists():
        g = collections.Counter(r["run_started_at"][:10].replace("-", "") for r in csv.DictReader(open(REV, encoding="utf-8")) if r["ticker"] == t and abs(float(r["pct"])) > 0.3)
        runs = sorted(d for d, n in g.items() if n >= 2)          # 하루만 바뀐 것은 애프터마켓 임시 종가의 정정
        if runs:
            return runs[0], 1
    if t in FIXED:
        return FIXED[t], 1
    a, b = (dt.datetime.strptime(x, "%Y%m%d").date() for x in (prev, bd))
    return seen, int(not any((a + dt.timedelta(days=k)).weekday() < 5 for k in range(1, (b - a).days)))   # 사이에 평일 휴일이 없으면 확실


def ro(p):
    c = sqlite3.connect(f"{Path(p).resolve().as_uri()}?mode=ro", uri=True)
    c.execute("PRAGMA query_only=1")
    return c


def find_breaks(con, table="daily_ohlcv"):
    """[(종목, 전날, 그날, 저장된 전날 종가, 그날 종가, 배수, 전날 행 받은 때, 그날 행 받은 때)] — 배수 = 옛 행에 곱해야 이어지는 값."""
    prev, out, n = {}, [], 0
    for t, d, c, chg, fa in con.execute(f"SELECT ticker,date,close,change_pct,fetched_at FROM {table} ORDER BY ticker,date"):
        p = prev.get(t); prev[t] = (c, d, fa)
        if p and p[0] and c and chg is not None and chg > -1:
            n += 1
            w = c / (1 + chg)
            if abs(w - p[0]) > 0.6 and abs(w / p[0] - 1) > 0.0002:
                out.append((t, p[1], d, p[0], c, w / p[0], p[2], fa))
    return out, n


def main():
    con = ro(DB)
    br, n = find_breaks(con)
    ex, nx = find_breaks(con, "daily_ohlcv_extra")
    print(f"본 표: 이웃한 두 날 {n:,}쌍 · 끊긴 자리 {len(br)} · 종목 {len({b[0] for b in br})} | 보충표: {nx:,}쌍 · 끊긴 자리 {len(ex)}")
    issue = set()
    if ISSUE10.exists():
        issue = {r["ticker"].zfill(6) for r in csv.DictReader(open(ISSUE10, encoding="utf-8-sig"))}
    now = {b[0] for b in br}
    print(f"이슈 #10 목록 {len(issue)}종목 · 지금도 있음 {len(issue & now)} · 사라짐 {sorted(issue - now)} · 새로 잡힘 {sorted(now - issue)}")
    names = {}
    for t, nm in con.execute("SELECT ticker, corp_name FROM dart_events WHERE corp_name IS NOT NULL ORDER BY rcept_dt"):
        names[t] = nm
    rows = []
    for t, p, d, c0, c1, k, f0, f1 in br:
        seen, sure = first_seen(t, p, d, re.sub(r"\D", "", f1)[:8])
        sh = con.execute("SELECT date, shares FROM daily_ohlcv WHERE ticker=? AND shares IS NOT NULL ORDER BY date", (t,)).fetchall()
        s0 = [s for x, s in sh if x < d][-1]
        after = [(x, s) for x, s in sh if x >= d and s != s0]
        s1, s1d = (after[0][1], after[0][0]) if after else (None, None)
        ev = con.execute("SELECT rcept_dt, event_type, report_nm FROM dart_events WHERE ticker=? AND rcept_dt BETWEEN strftime('%Y%m%d', substr(?,1,4)||'-'||substr(?,5,2)||'-'||substr(?,7,2), '-200 day') "
                         "AND ? AND event_type IN ('bonus','paid_in','paid_bonus_mix','reduction') ORDER BY rcept_dt", (t, seen, seen, seen, seen)).fetchall()
        rows.append(dict(ticker=t, name=names.get(t, ""), prev_date=p, break_date=d, first_seen_run=seen, first_seen_sure=sure, prev_close=c0, close=c1, factor=round(k, 5), gap_pct=round((k - 1) * 100, 2),
                         in_issue10=int(t in issue), shares_before=s0, shares_next=s1 or "", shares_next_date=s1d or "",
                         shares_factor=round(s0 / s1, 5) if s1 else "", dart=" | ".join(f"{a} {b} {' '.join(c.split())}" for a, b, c in ev)))
    rows.sort(key=lambda r: abs(r["gap_pct"]), reverse=True)
    (HERE / "out").mkdir(exist_ok=True)
    with open(HERE / "out" / "breaks.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print("크기:", dict(collections.Counter("5% 초과" if abs(r["gap_pct"]) > 5 else "1.5~5%" if abs(r["gap_pct"]) > 1.5 else "1.5% 이하" for r in rows)))
    print("처음 보인 달:", dict(sorted(collections.Counter(r["first_seen_run"][:6] for r in rows).items())))
    # 겉보기 급등락(하루 32% 초과)인데 배수는 이어지는 날 — 등락 크기로 찾는 방식이면 섞였을 것
    dates = [x for (x,) in con.execute("SELECT DISTINCT date FROM daily_ohlcv WHERE date>='20260601' ORDER BY date")]
    keys = {(b[0], b[2]) for b in br}; prev = {}; jump = collections.Counter()
    for t, d, c, v in con.execute("SELECT ticker,date,close,volume FROM daily_ohlcv WHERE date>=? ORDER BY ticker,date", (dates[0],)):
        p = prev.get(t); prev[t] = c
        if p and c and abs(c / p - 1) > 0.32:
            jump["끊긴 자리" if (t, d) in keys else "배수는 이어짐(실제 급등락·재개일 등)"] += 1
    print("2026-06~ 하루 |등락| 32% 초과:", dict(jump))
    for r in rows:
        print(r["ticker"], r["name"], "|", r["break_date"], "처음", r["first_seen_run"], "| 배수", r["factor"], "| 주식수", r["shares_factor"], r["shares_next_date"], "| 이슈10", r["in_issue10"], "|", r["dart"][:230])


if __name__ == "__main__":
    main()
