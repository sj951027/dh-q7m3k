# -*- coding: utf-8 -*-
"""data_health.py — 자료 건강 점검표 (2026-10-18 도입, 표시·알림 전용 — 점수·판정·게이트 무관)

왜: 자료가 조용히 멈춘 사고가 세 번 있었다(지수 9/17 · 보충표 10/02 · 수급 9/11). 셋 다 며칠 뒤에 사람이 발견했다.
    갈래마다 "마지막 날짜가 기준일(시세 본표 마지막 날짜)보다 몇 거래일 뒤처졌나"와 "마지막 날 건수가 평소의 절반 밑인가"를
    매일 한 표로 본다. 갈래별 '정상 지연'은 실측으로 정했다(아래 BRANCHES 주석).

무엇을 보나 (갈래 = 표 또는 표의 열 하나):
  시세 본표 · 보충표(대형 136종목) · 수급(KIS) · 공매도 · 대차잔고 · 신용잔고(정상 3거래일 지연) · PER/PBR ·
  지수 코스피·코스닥 · 컨센서스(주 1회) · DART 공시 · 상장 변화 · 실적 증분 수집 · 점수 run

출력:
  python data_health.py            → docs/data_health.json · docs/data_health.md 갱신 + 콘솔 표. 항상 종료코드 0(감시 도구가 배치를 막지 않게).
  notify_telegram._freshness_warnings 가 telegram_lines() 를 불러 ⚠️ 줄만 싣는다(정상이면 아무 줄도 없음).
읽기 전용(mode=ro). 되감기: collect(asof='YYYYMMDD_HHMM') 은 fetched_at 이 있는 표(보충표·수급·공매도·신용·대차)를 그 시점 상태로 본다 —
  과거 사고를 그대로 재현해 시험하는 데 쓴다(tests/test_data_health.py).
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
OHLCV_DB = os.environ.get("OHLCV_DB", str(HERE / ".." / "dh-q7m3k-data" / "ohlcv.db"))
HISTORY_DB = os.environ.get("HISTORY_DB", str(HERE / "history.db"))
EARNINGS_DB = os.environ.get("EARNINGS_DB", str(HERE / ".." / "dh-q7m3k-data" / "earnings.db"))
DOCS = HERE / "docs"

COUNT_DROP = 0.5          # 마지막 날 건수 < 직전 날들 중앙값 × 0.5 → 건수 급감
# [2026-12-25 D104 · 이슈 #11 표시 부분] KIS 5갈래는 평소의 90% 밑이면 알린다. 11/18 에 수급 17.5%·공매도 45.5% 종목이 실패했는데
#   건수가 평소의 79%·54% 라 '절반 미만'에 안 걸려 '이상 없음'으로 나갔다. 점검표가 찍힌 배치 로그 49일(10/19~12/24)에서 11/18 을 뺀
#   최저는 95.2%(수급)·98.5% 이상(나머지) — 90% 면 11/18 하루만 걸린다. 수급은 거래정지 종목 때문에 평소에도 96% 안팎이다.
KIS_KEYS = ("flows", "flows_extra", "short", "loan", "credit")
COUNT_DROP_KIS = 0.9
KIS_MIN_MED = 100         # 평소 건수가 이보다 적으면(지난 날짜로 되감아 몇 행만 남은 표 등) 종전 0.5 를 쓴다
HIST_DAYS = 10            # 중앙값을 낼 직전 날짜 수
LOOKBACK_CAL_DAYS = 60    # 조회 범위(달력일) — 큰 표를 통째로 훑지 않게

# 갈래 정의: (키, 이름, 허용 지연(거래일), 건수 검사 여부)
#   허용 지연 실측(2026-10-18, 10/16 배치 뒤): 시세·보충표·수급·공매도·대차·PER/PBR·지수·실적수집·run = 0
#   신용잔고 credit_bal_rate = 3거래일(10/13 값이 10/16 에 마지막) → 허용 4 · 컨센서스 = 6~10 달력일 간격 → 허용 10거래일
#   DART 공시·상장 변화 = 거래일마다 있으나 0건인 날이 있을 수 있어 허용 1, 건수 검사 안 함
BRANCHES = [
    ("ohlcv",      "시세 본표",        0, True),
    ("extra",      "보충표(대형 136)", 0, True),
    ("flows",      "수급(KIS)",        0, True),
    # [2026-10-18 추가] 보충표(대형 136) 종목만의 수급 — 전체 건수로는 136종목이 빠져도 '절반 미만'이 아니라 못 잡는다(9/14~10/08 사고 · Codex 점검 F6)
    ("flows_extra", "수급(보충표 종목)", 0, True),
    ("short",      "공매도",           0, True),
    ("loan",       "대차잔고",         0, True),
    ("credit",     "신용잔고",         4, True),
    ("valuation",  "PER/PBR",          0, True),
    ("idx_kospi",  "지수 코스피",      0, False),
    ("idx_kosdaq", "지수 코스닥",      0, False),
    ("consensus",  "컨센서스",        10, True),
    ("dart",       "DART 공시",        1, False),
    ("uni_events", "상장 변화",        1, False),
    ("earn_fetch", "실적 증분 수집",   1, False),
    ("runs",       "점수 run",         0, False),
    # [2026-10-18 추가] 업종 분류(sector_cache.json, DART 산업코드 → 업종 버킷 · diversify_picks 가 씀). 파일 날짜는 새 종목이 있을 때만 바뀌어
    #   지연 허용 30. 대신 '최신 run 종목 중 업종 있는 비율'(cover)이 90% 밑이면 ⚠️ — 조용히 비는 것을 잡는다.
    ("sector",     "업종 분류",       30, False),
    # [2026-11-01 추가 J14] 시장 수급(KRX 투자자별 11구분, market_flows_10y.db — market_flows_obs.py 가 배치에서 매일 덧붙임). 하루 = 2시장 × 12행 = 24.
    #   같은 배치 안에서 시세 뒤에 받으므로 허용 지연 0. 조용히 멈추면(로그인·KRX 변경) 이 갈래가 lag 로 잡힌다 — 비치명 단계라 로그 ⚠ 줄만으론 놓치기 쉽다.
    ("mkt_flows",  "시장 수급(KRX)",   0, True),
    # [2026-11-07 F3] 산출물 자체의 상태 — 입력 DB 가 최신이어도 JSON 쓰기 실패·오래된 산출을 못 잡던 공백(Codex 운영 검토 F3).
    #   배치 순서: 수급 JSON(66행) → … → 모의 계좌 JSON(128행) → 이 점검표(129행) 이므로 같은 배치 안에서 검사할 수 있다. 건수 검사 없음.
    ("flows_json", "수급 산출(JSON)",  0, False),
    ("paper_json", "모의 계좌 산출(JSON)", 0, False),
]
DOCS_DIR = HERE / "docs"
MARKET_FLOWS_DB = os.environ.get("MARKET_FLOWS_DB", str(HERE / ".." / "dh-q7m3k-data" / "market_flows_10y.db"))
SECTOR_CACHE = HERE / "sector_cache.json"
SKIP_DATES = HERE / "skip_dates.txt"
COVER_MIN = 0.9
ALLOWED = {k: a for k, _, a, _ in BRANCHES}
NAMES = {k: n for k, n, _, _ in BRANCHES}
CHECK_COUNT = {k: c for k, _, _, c in BRANCHES}


# ──────────────────────────────────────────────── 순수 함수 ────────────────────────────────────────────────
def trading_lag(last_date, ref_date, calendar):
    """last_date 이후 ref_date 까지의 거래일 수(달력 = 거래일 날짜 집합). last_date 가 없으면 None.
    달력에 없는 날짜(주말 행 등)도 '그 사이 거래일 수'로 센다. last_date >= ref_date 면 0."""
    if not last_date:
        return None
    if last_date >= ref_date:
        return 0
    return sum(1 for d in calendar if last_date < d <= ref_date)


def count_floor(key, n_med):
    """건수 급감 기준 비율 — KIS 5갈래 0.9(평소 건수가 KIS_MIN_MED 이상일 때), 나머지 0.5. 순수 함수."""
    return COUNT_DROP_KIS if key in KIS_KEYS and n_med and n_med >= KIS_MIN_MED else COUNT_DROP


def price_stop_note(run_date, ref_date, skip=()):
    """[2026-12-25 D104 · 이슈 #18-1] 이번 run 날짜가 시세 본표 마지막 날보다 뒤면 문구, 아니면 ''. 순수 함수(예외 없음).
    왜: 기준일이 시세 본표의 마지막 날이라, 시세가 어제에서 멈추면 모든 갈래가 '지연 0'으로 보였다(어제 종가 점수에 오늘 run 번호가 붙는다).
    skip = skip_dates.txt 의 휴장일 — 휴장일 뒤 주말·새벽에 손으로 돌리면 run 날짜가 그 휴장일이 되므로 뺀다.
    문구에 부등호를 쓰지 않는다(텔레그램 HTML 전송이 거절될 수 있다 — 이슈 #17-2)."""
    r, d = str(run_date or "")[:8], str(ref_date or "")[:8]
    if len(r) != 8 or len(d) != 8 or r <= d or r in set(skip or ()):
        return ""
    return f"{_md(d)}에서 멈춤 — 이번 run {_md(r)} 점수는 {_md(d)} 종가로 계산됨"


def _skip_dates():
    """skip_dates.txt 의 날짜 집합(없거나 못 읽으면 빈 집합)."""
    try:
        return {ln.strip()[:8] for ln in SKIP_DATES.read_text(encoding="utf-8-sig").splitlines() if ln.strip()}
    except Exception:
        return set()


def assess(branches, ref_date, calendar, skip=()):
    """branches = {key: {"last": 'YYYYMMDD'|None, "n_last": int|None, "n_hist": [int,...]}} → 행 목록.
    각 행: key·name·last·lag·allowed·n_last·n_med·status('ok'|'lag'|'count'|'missing')·note. 순수 함수(예외 없음)."""
    rows = []
    for key, name, allowed, check_count in BRANCHES:
        b = (branches or {}).get(key) or {}
        last = b.get("last")
        n_last = b.get("n_last")
        hist = [x for x in (b.get("n_hist") or []) if x is not None]
        n_med = sorted(hist)[len(hist) // 2] if hist else None
        lag = trading_lag(last, ref_date, calendar)
        # [2026-11-07 F1] 부분(시장별) 마지막 날짜 — 한쪽만 멈추면 전체 마지막 날짜·건수로는 못 잡는다(24행 중 12행 = 정확히 절반이라 '절반 미만'에 안 걸림)
        parts = {k: v for k, v in (b.get("parts_last") or {}).items()}
        part_lags = {k: trading_lag(v, ref_date, calendar) for k, v in parts.items()}
        stale_parts = [k for k, lg in part_lags.items() if lg is None or lg > allowed]
        status, note = "ok", ""
        if last is None:
            status, note = "missing", "자료 없음(표가 비었거나 읽기 실패)"
        elif lag is not None and lag > allowed:
            status, note = "lag", f"{lag}거래일 뒤처짐(허용 {allowed})"
        elif stale_parts:
            status, note = "lag", "일부만 갱신 — " + " · ".join(f"{k} 마지막 {parts.get(k) or '없음'}" for k in stale_parts)
        elif b.get("state"):                                     # [F3] 산출물 상태 플래그(예: 수급 갱신 partial/failed)
            status, note = "state", str(b["state"])
        elif check_count and n_last is not None and n_med and n_last < count_floor(key, n_med) * n_med:
            fl = count_floor(key, n_med)
            status, note = "count", f"마지막 날 건수 {n_last} — 평소 {n_med}의 " + ("절반 미만" if fl == COUNT_DROP else f"{fl:.0%} 미만")
        elif b.get("cover") is not None and float(b["cover"]) < COVER_MIN:
            status, note = "count", f"최신 run 종목 중 {float(b['cover']):.0%}만 값 있음(기준 {COVER_MIN:.0%})"
        rows.append({"key": key, "name": name, "last": last, "lag": lag, "allowed": allowed,
                     "n_last": n_last, "n_med": n_med, "status": status, "note": note})
    stop = price_stop_note(((branches or {}).get("runs") or {}).get("last"), ref_date, skip)
    if stop:                                                     # 첫 갈래(시세 본표)에 적는다 — 텔레그램 4줄 제한에도 남는다
        rows[0].update(status="state", note=stop + (f" · {rows[0]['note']}" if rows[0]["note"] else ""))   # 건수 급감 등 앞 문구도 남긴다
    return rows


def _md(d):
    return f"{d[4:6]}/{d[6:8]}" if d and len(d) >= 8 else "없음"


def warning_lines(rows, ref_date):
    """⚠️ 줄 목록(정상이면 빈 목록). 텔레그램·콘솔 공용.
    [2026-12-25 D104] KIS 갈래의 건수 급감이 둘 이상이면 한 줄로 묶는다 — 11/18 꼴이면 다섯 줄이 되어 텔레그램 4줄 제한에서
    PER/PBR·시장 수급 경고를 밀어낸다. 하나뿐이면 종전 꼴 그대로."""
    out = []
    kis = [r for r in rows if r["status"] == "count" and r["key"] in KIS_KEYS]
    for r in rows:
        if len(kis) > 1 and r in kis:
            if r is kis[0]:
                out.append("⚠️ 자료 건수 급감: KIS " + " · ".join(f"{x['name']} {x['n_last']}/{x['n_med']}" + ("" if x["last"] == r["last"] else f"({_md(x['last'])})") for x in kis) + f" ({_md(r['last'])})")   # 날짜가 다른 갈래(신용은 정상 3거래일 지연)는 제 날짜를 붙인다
            continue
        if r["status"] == "lag":
            out.append(f"⚠️ 자료 뒤처짐: {r['name']} 마지막 {_md(r['last'])} (시세 {_md(ref_date)} · {r['note']})")
        elif r["status"] == "count":
            out.append(f"⚠️ 자료 건수 급감: {r['name']} {r['note']} ({_md(r['last'])})")
        elif r["status"] == "missing":
            out.append(f"⚠️ 자료 없음: {r['name']}")
        elif r["status"] == "state":
            out.append(f"⚠️ 산출 상태: {r['name']} {r['note']} ({_md(r['last'])})")
    return out


def _asof_ts(asof):
    """[2026-11-07 F5] 되감기 인자 'YYYYMMDD_HHMM' → 'YYYY-MM-DD HH:MM:59' (fetched_at 이 그 형식인 표용).
    종전엔 형식이 달라 문자열 비교가 어긋나 미래 적재분이 과거 조회에 섞였다(Codex 운영 검토 F5). 형식이 아니면 None."""
    s = str(asof or "")
    if len(s) >= 13 and s[8] == "_" and s[:8].isdigit() and s[9:13].isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]} {s[9:11]}:{s[11:13]}:59"
    return None


def to_markdown(rows, ref_date, asof_text):
    lines = [f"# 자료 건강 점검표 — 기준 시세 {ref_date} (생성 {asof_text})", "",
             "갈래마다 마지막 날짜가 시세 본표보다 몇 거래일 뒤처졌는지(허용값 초과 = ⚠️)와 마지막 날 건수가 평소(직전 10일 중앙값)의 절반 밑(KIS 5갈래는 90% 밑)인지를 본다. 표시·알림 전용.",
             "", "| 갈래 | 마지막 날짜 | 지연(허용) | 건수(마지막일 / 평소) | 상태 |", "|---|---|---|---|---|"]
    mark = {"ok": "✅", "lag": "⚠️ 뒤처짐", "count": "⚠️ 건수 급감", "missing": "⚠️ 없음", "state": "⚠️ 산출 상태"}
    for r in rows:
        lag = "—" if r["lag"] is None else f"{r['lag']}({r['allowed']})"
        cnt = ("—" if r["n_last"] is None else f"{r['n_last']:,}") + (f" / {r['n_med']:,}" if r["n_med"] else "")
        lines.append(f"| {r['name']} | {r['last'] or '없음'} | {lag} | {cnt} | {mark[r['status']]} {r['note']} |")
    lines += ["", "정상 지연 실측(2026-10-18): 신용잔고 3거래일 · 컨센서스 주 1회 · 나머지 0. 되감기 시험: `tests/test_data_health.py`."]
    return "\n".join(lines) + "\n"


# ──────────────────────────────────────────────── 수집(읽기 전용) ────────────────────────────────────────────────
def _ro(path):
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def _hist(con, sql, params=()):
    """[(date, n), ...] 최신이 앞 → (last, n_last, n_hist). 표가 없거나 조회가 실패하면 그 갈래만 '자료 없음'(다른 갈래에 번지지 않게 — 검토 8)."""
    try:
        rows = con.execute(sql, params).fetchall()
    except Exception:
        return {"last": None, "n_last": None, "n_hist": []}
    if not rows:
        return {"last": None, "n_last": None, "n_hist": []}
    return {"last": str(rows[0][0]), "n_last": int(rows[0][1]), "n_hist": [int(r[1]) for r in rows[1:1 + HIST_DAYS]]}


def earn_branch(hist, last_end):
    """[2026-12-14] 실적 증분 수집의 '마지막 날' = 행이 저장된 마지막 날과 수집기가 **조회에 성공한** 마지막 날 중 늦은 쪽.
    사건: 12/14 배치에서 수집은 정상으로 돌았는데(DART 호출 2 · 마지막 조회일 20261214) 새 정기보고서가 없어 저장된 행이 없었고,
    이 갈래가 '행이 저장된 날'(12/10)만 봐서 "2거래일 뒤처짐"으로 텔레그램 제목이 '확인 필요'가 됐다 — 보고서가 드문 12~2월엔 매일 뜬다.
    last_end = `earnings_meta.last_end`(earnings_incr 가 목록 조회에 성공했을 때만 올린다 — 한도 020·오류·키 없음이면 그대로) 라서,
    수집이 정말 멈추면 종전처럼 뒤처짐으로 잡힌다. 순수 함수(예외 없음). 조회만 한 날의 건수는 0 으로 적는다(이 갈래는 건수 검사 없음)."""
    try:
        le = str(last_end)[:8] if last_end else ""
        cur = (hist or {}).get("last")
        if len(le) == 8 and le.isdigit() and (cur is None or le > str(cur)):
            prev = ([hist["n_last"]] if hist and hist.get("n_last") is not None else []) + list((hist or {}).get("n_hist") or [])
            return {"last": le, "n_last": 0, "n_hist": prev[:HIST_DAYS]}
    except Exception:
        pass
    return hist


def uni_branch(con, hist, cal):
    """[2026-12-14] 상장 변화의 '마지막 날' — 변화가 없던 날은 행이 없는 것이 정상이다(실적 증분과 같은 종류의 구멍을 미리 막음).
    `universe_events` 는 본 시세 표의 '전 거래일 대비 차이'(사라짐·재등장·거래정지·재개·신규)를 적는 표다(`universe_events.diff_one`).
    그래서 행이 있는 마지막 날 뒤의 거래일마다 **같은 계산을 읽기 전용으로 해 보고, 적을 변화가 하나도 없던 날은 '거기까지 끝난 날'로 친다**.
    적을 변화가 있었는데 행이 없는 날을 만나면 거기서 멈춘다(수집이 멈춘 것 — 종전대로 뒤처짐으로 잡힌다).
    cal = 거래일 오름차순. 행이 하나도 없으면(자료 없음) 손대지 않는다. 실패하면 종전 값(예외 없음). 건너뛴 날의 건수는 0."""
    try:
        from universe_events import diff_one
        last = (hist or {}).get("last")
        days = sorted(str(d) for d in (cal or []))
        if not last or len(days) < 2:
            return hist
        adv = str(last)
        for p, d in zip(days[:-1], days[1:]):
            if d <= adv:
                continue
            if diff_one(con, p, d):
                break
            adv = d
        if adv != str(last):
            prev = ([hist["n_last"]] if hist.get("n_last") is not None else []) + list(hist.get("n_hist") or [])
            return {"last": adv, "n_last": 0, "n_hist": prev[:HIST_DAYS]}
    except Exception:
        pass
    return hist


def collect(ohlcv_db=OHLCV_DB, history_db=HISTORY_DB, earnings_db=EARNINGS_DB, asof=None):
    """갈래별 {last, n_last, n_hist} 와 기준일·거래일 달력. asof='YYYYMMDD_HHMM' 이면 fetched_at 이 있는 표는 그 시점으로 되감고,
    시세 본표·지수·run 은 날짜 ≤ asof 날짜로 자른다(본표 fetched_at 은 재수집 때 덮어써져 되감기에 못 쓴다). 실패한 갈래는 비워 둔다."""
    out, ref, cal = {}, None, []
    asof_d = asof[:8] if asof else None
    lim = (datetime.strptime(asof_d, "%Y%m%d") if asof_d else datetime.now()) - timedelta(days=LOOKBACK_CAL_DAYS)
    lower = lim.strftime("%Y%m%d")
    try:
        con = _ro(ohlcv_db)
        try:
            # 기준일·달력: 시세 본표 날짜(최근 60달력일)
            dsql = "SELECT date, COUNT(*) FROM daily_ohlcv WHERE date >= ?" + (" AND date <= ?" if asof_d else "") + " GROUP BY date ORDER BY date DESC"
            dp = (lower, asof_d) if asof_d else (lower,)
            drows = con.execute(dsql, dp).fetchall()
            if drows:
                ref = str(drows[0][0])
                cal = sorted(str(r[0]) for r in drows)
                out["ohlcv"] = {"last": ref, "n_last": int(drows[0][1]), "n_hist": [int(r[1]) for r in drows[1:1 + HIST_DAYS]]}
            fa = " AND fetched_at <= ?" if asof else ""
            fp = (lower, asof) if asof else (lower,)
            out["extra"] = _hist(con, f"SELECT date, COUNT(*) FROM daily_ohlcv_extra WHERE date >= ?{fa} GROUP BY date ORDER BY date DESC", fp)
            out["flows"] = _hist(con, f"SELECT date, COUNT(*) FROM daily_flows WHERE date >= ?{fa} GROUP BY date ORDER BY date DESC", fp)
            # 보충표 종목만(최신 보충표 날짜의 종목 집합) — 그 종목들의 수급 마지막 날짜·건수
            try:
                ex_sql = "SELECT DISTINCT ticker FROM daily_ohlcv_extra WHERE date = (SELECT MAX(date) FROM daily_ohlcv_extra" + (" WHERE fetched_at <= ?" if asof else "") + ")" + (" AND fetched_at <= ?" if asof else "")
                ex = [str(r[0]) for r in con.execute(ex_sql, ((asof, asof) if asof else ()))]
                if ex:
                    q = ",".join("?" * len(ex))
                    out["flows_extra"] = _hist(con, f"SELECT date, COUNT(*) FROM daily_flows WHERE ticker IN ({q}) AND date >= ?{fa} GROUP BY date ORDER BY date DESC",
                                               tuple(ex) + fp)
            except Exception:
                pass
            out["short"] = _hist(con, f"SELECT date, COUNT(short_qty) FROM short_flows WHERE date >= ?{fa} GROUP BY date HAVING COUNT(short_qty) > 0 ORDER BY date DESC", fp)
            out["loan"] = _hist(con, f"SELECT date, COUNT(loan_bal_qty) FROM short_flows WHERE date >= ?{fa} GROUP BY date HAVING COUNT(loan_bal_qty) > 0 ORDER BY date DESC", fp)
            out["credit"] = _hist(con, f"SELECT date, COUNT(credit_bal_rate) FROM short_flows WHERE date >= ?{fa} GROUP BY date HAVING COUNT(credit_bal_rate) > 0 ORDER BY date DESC", fp)
            vd = " AND date <= ?" if asof_d else ""
            vp = (lower, asof_d) if asof_d else (lower,)
            out["valuation"] = _hist(con, f"SELECT date, COUNT(*) FROM valuation_daily WHERE date >= ?{vd} GROUP BY date ORDER BY date DESC", vp)
            for key, series in (("idx_kospi", "KOSPI"), ("idx_kosdaq", "KOSDAQ")):
                out[key] = _hist(con, f"SELECT date, COUNT(*) FROM market_daily WHERE series = ? AND date >= ?{vd} GROUP BY date ORDER BY date DESC",
                                 ((series, lower, asof_d) if asof_d else (series, lower)))
            out["consensus"] = _hist(con, f"SELECT date, COUNT(*) FROM consensus_daily WHERE date >= ?{vd} GROUP BY date ORDER BY date DESC",
                                     vp)
            out["dart"] = _hist(con, f"SELECT rcept_dt, COUNT(*) FROM dart_events WHERE rcept_dt >= ?{' AND rcept_dt <= ?' if asof_d else ''} GROUP BY rcept_dt ORDER BY rcept_dt DESC", vp)
            out["uni_events"] = _hist(con, f"SELECT date, COUNT(*) FROM universe_events WHERE date >= ?{vd} GROUP BY date ORDER BY date DESC", vp)
            out["uni_events"] = uni_branch(con, out["uni_events"], cal)   # [2026-12-14] 변화가 없던 날은 정상(같은 계산으로 확인)
        finally:
            con.close()
    except Exception:
        pass
    try:
        con = _ro(history_db)
        try:
            sql = "SELECT run_id, COUNT(*) FROM stage1_oversold WHERE run_id >= ?" + (" AND run_id <= ?" if asof_d else "") + " GROUP BY run_id ORDER BY run_id DESC"
            out["runs"] = _hist(con, sql, (lower, asof_d) if asof_d else (lower,))
            # 업종 분류 — 파일 날짜 + 최신 run 종목의 커버 비율
            try:
                last_run = (out.get("runs") or {}).get("last")
                if SECTOR_CACHE.exists() and last_run:
                    sec = json.loads(SECTOR_CACHE.read_text(encoding="utf-8"))
                    have = {str(k).zfill(6) for k, v in (sec or {}).items() if v and v != "미분류"}
                    ticks = {str(r[0]).zfill(6) for r in con.execute("SELECT DISTINCT ticker FROM stage1_oversold WHERE run_id = ?", (last_run,))}
                    mdate = datetime.fromtimestamp(SECTOR_CACHE.stat().st_mtime).strftime("%Y%m%d")
                    cov = (len(ticks & have) / len(ticks)) if ticks else None
                    out["sector"] = {"last": mdate, "n_last": len(have), "n_hist": [], "cover": cov}
            except Exception:
                pass
        finally:
            con.close()
    except Exception:
        pass
    try:
        con = _ro(earnings_db)
        try:
            sql = "SELECT substr(fetched_at,1,8) AS d, COUNT(*) FROM earnings_raw WHERE fetched_at >= ?" + (" AND fetched_at <= ?" if asof else "") + " GROUP BY d ORDER BY d DESC"
            out["earn_fetch"] = _hist(con, sql, (lower, asof) if asof else (lower,))
            if not asof:   # [2026-12-14] 조회에 성공한 날도 본다(earn_branch). 되감기에는 안 쓴다 — last_end 는 지금 값 하나뿐이라 과거 시점으로 못 되돌린다
                try:
                    r = con.execute("SELECT value FROM earnings_meta WHERE key='last_end'").fetchone()
                    out["earn_fetch"] = earn_branch(out["earn_fetch"], r[0] if r else None)
                except Exception:
                    pass
        finally:
            con.close()
    except Exception:
        pass
    try:                                                     # [J14] 시장 수급(KRX) — 파일이 없거나 표가 없으면 비워 둠(missing)
        con = _ro(MARKET_FLOWS_DB)
        try:
            ts = _asof_ts(asof)                                 # [F5] fetched_at 은 'YYYY-MM-DD HH:MM:SS' 형식 → 되감기 인자를 같은 형식으로, date 상한도 함께
            fa = " AND fetched_at <= ? AND date <= ?" if ts else ""
            prm = (lower, ts, asof_d) if ts else (lower,)
            out["mkt_flows"] = _hist(con, f"SELECT date, COUNT(*) FROM investor_daily WHERE date >= ?{fa} GROUP BY date ORDER BY date DESC", prm)
            if out.get("mkt_flows"):                            # [F1] 시장별 마지막 날짜 — 한쪽만 멈춘 것을 잡는다
                parts = dict(con.execute(f"SELECT market, MAX(date) FROM investor_daily WHERE date >= ?{fa} GROUP BY market", prm).fetchall())
                out["mkt_flows"]["parts_last"] = {mk: parts.get(mk) for mk in ("KOSPI", "KOSDAQ")}
        finally:
            con.close()
    except Exception:
        pass
    # [F3] 산출물 상태 — docs/market_flows_obs.json · docs/paper_account.json (되감기 땐 검사하지 않음: 파일은 현재 상태뿐)
    if not asof:
        try:
            j = json.loads((DOCS_DIR / "market_flows_obs.json").read_text(encoding="utf-8"))
            mk = j.get("markets") or {}
            dates = [str((mk.get(m) or {}).get("data_as_of") or "") for m in ("KOSPI", "KOSDAQ")]
            st = str((j.get("refresh_status") or {}).get("status") or "")
            cal_txt = str(j.get("calendar") or "")
            st_txt = (f"수급 갱신 {st}" if st not in ("ok", "skipped") else "") or ("달력 없이 행 기준 계산" if cal_txt.startswith("달력 없음") else "")   # [중간점검 F4③]
            out["flows_json"] = {"last": min(dates) if all(dates) else (max(dates) if any(dates) else None), "n_last": None, "n_hist": [],
                                 "parts_last": {"KOSPI": dates[0] or None, "KOSDAQ": dates[1] or None}, "state": st_txt}
        except Exception:
            pass
        try:
            j = json.loads((DOCS_DIR / "paper_account.json").read_text(encoding="utf-8"))
            n_acc = len(j.get("accounts") or {}); gen = str(j.get("generated") or "")[:10].replace("-", ""); end = str(j.get("end") or "")
            # [중간점검 F3 잔여] 날짜만 같고 내용이 빈 산출, 또는 생성일이 기준일보다 앞선(전날 산출이 남은) 경우를 잡는다
            st_txt = ("계좌 0장" if n_acc == 0 else "") or (f"생성일 {gen} < 기준 {end}" if gen and end and gen < end else "")
            out["paper_json"] = {"last": end or None, "n_last": n_acc, "n_hist": [], "state": st_txt}
        except Exception:
            pass
    return out, ref, cal


def run(asof=None):
    """수집 + 판정 → (rows, ref, warnings). ref 를 못 구하면 빈 결과(예외 없음)."""
    try:
        branches, ref, cal = collect(asof=asof)
        if not ref:
            return [], None, ["⚠️ 자료 없음: 시세 본표(기준일을 못 구함)"]
        rows = assess(branches, ref, cal, _skip_dates())
        return rows, ref, warning_lines(rows, ref)
    except Exception as e:
        return [], None, [f"⚠️ 자료 점검표 실행 실패({e.__class__.__name__})"]


def telegram_lines(max_lines=4):
    """텔레그램에 실을 ⚠️ 줄(정상이면 빈 목록). 많으면 앞 max_lines 줄 + 'docs/data_health.md 참고'."""
    try:
        _, _, warns = run()
        if len(warns) > max_lines:
            warns = warns[:max_lines] + [f"⚠️ 자료 경고 {len(warns) - max_lines}건 더 — docs/data_health.md"]
        return warns
    except Exception:
        return []


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    rows, ref, warns = run()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    try:
        DOCS.mkdir(exist_ok=True)
        (DOCS / "data_health.json").write_text(json.dumps(
            {"generated": now, "ref_date": ref, "rows": rows, "warnings": warns}, ensure_ascii=False, indent=1), encoding="utf-8")
        if ref:
            (DOCS / "data_health.md").write_text(to_markdown(rows, ref, now), encoding="utf-8")
    except Exception as e:
        print(f"[data_health] docs 쓰기 실패: {e}")
    print(f"[data_health] 기준 시세 {ref} · 갈래 {len(rows)} · 경고 {len(warns)}")
    for r in rows:
        print(f"  {r['name']:<14} {r['last'] or '없음':<9} 지연 {('-' if r['lag'] is None else r['lag']):>2}(허용 {r['allowed']})  건수 {r['n_last']}/{r['n_med']}  {r['status']} {r['note']}")
    for w in warns:
        print("  " + w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
