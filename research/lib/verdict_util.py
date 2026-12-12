# -*- coding: utf-8 -*-
"""verdict_util.py — 판정 도구들이 같이 쓰는 작은 순수 함수(자리바꿈의 층 나누기). 2026-11-16.

왜 여기: 각주 ④의 '시총 5분위 안에서만 섞는 감도'를 v32a·lv_e 2차 창 도구가 둘 다 쓴다 — 복사하지 않고 한 곳에 둔다(CLAUDE.md 불변 규칙).
정의 출처: `research/handoff/REPLY_20261012_placebo_null.md` — "시장 × 창 안 첫 유효 close×shares 의 5분위 안에서만 섞음. 시총 결측은 별도 6번째 층.
          이름표가 그대로인 경우도 허용하는 일반 순열."
검사: `tests/test_v32a_verdict_rules.py` 7번(1:1 · 같은 층 안 · 결측 6번째 층).
"""
import numpy as np
import pandas as pd


def strata_perm(names, strata, rng):
    """같은 층(strata 값이 같은 것끼리) 안에서 이름표를 1:1 로 뒤섞은 {종목: 종목'}. 제자리도 허용하는 일반 순열."""
    out = {}
    names = np.asarray(names); strata = np.asarray(strata)
    for s in sorted(set(strata.tolist())):
        grp = names[strata == s]
        out.update(dict(zip(grp.tolist(), rng.permutation(grp).tolist())))
    return out


def cap_quintiles(tickers, cap):
    """시총 5분위(1~5), 결측은 6번째 층. cap = {종목: 창 안 첫 유효 close×shares}. 순위 동률은 종목코드 순."""
    s = pd.Series({t: cap.get(t, np.nan) for t in sorted(tickers)}, dtype=float)
    q = pd.Series(6, index=s.index, dtype=int)
    v = s.dropna()
    if len(v) >= 5:
        q.loc[v.index] = (pd.qcut(v.rank(method="first"), 5, labels=False) + 1).astype(int)
    return q


def first_cap(sh, start_date):
    """sh(date, ticker, close, shares) → {종목: start_date 이후 첫 유효(> 0) close×shares}."""
    z = sh[sh.date.astype(str) >= str(start_date)].copy()
    z["cap"] = z.close * z.shares
    return z[z.cap > 0].sort_values("date").groupby("ticker").cap.first().to_dict()


# ── [2026-12-12 · 약속 P23] 결손일 표와 '하루 뺀 값' 인자 ─────────────────────────────────
# 채점 재료가 빠진 채 점수가 동결된 run(다시 계산하지 않는다 — D48·D50·D55). 판정문에는 그대로 넣고 각주 + 뺀 값을 나란히 적는다(절차서 3-1).
# 날짜를 손으로 적는 까닭: 11/26 배치가 11/23 의 ROE 칸을 뒤늦게 채워 '빈 칸'으로는 못 찾는다. v3 쪽은 시험이 보관 파일과 맞춰 본다
# (`tests/test_verdict_util.py` — v3_archive 의 value_source 가 전부 UNAVAILABLE_OFFLINE 인 날이 이 표에 다 있는지).
# 트랙마다 사정이 다르다 — large(ls_t1)의 8/24 행은 그날 밤 정상 적재라 결손일이 아니다(`research/VERDICT_PREP_20261129.md` §2-1).
MISSING_DAYS = {
    "20260824": {"v3": "가치 점수 0 으로 채점(KRX 로그인 실패) — D55",
                 "lowvol": "ROE 중립값으로 채점(KRX 로그인 실패) — D55"},
    "20261123": {"v3": "가치 점수 없이 채점(KRX 로그인 실패) — D48",
                 "lowvol": "ROE 없이(중립값) 채점(KRX 로그인 실패) — D50",
                 "large": "뒤늦게 적재(11/25 23:00) — D48"},
}


def missing_in(track, run_ids):
    """그 트랙의 결손일 중 run_ids 안에 있는 것 → [(날짜, 사유)] 날짜순."""
    have = {str(r) for r in run_ids}
    return [(d, why[track]) for d, why in sorted(MISSING_DAYS.items()) if track in why and d in have]


def parse_drop(arg):
    """'--drop 20261123,20260824' → ['20260824', '20261123'](중복 제거·날짜순). 비었으면 []. 8자리 숫자가 아니면 ValueError."""
    if not arg:
        return []
    out = sorted({x.strip() for x in str(arg).split(",") if x.strip()})
    bad = [x for x in out if not (len(x) == 8 and x.isdigit())]
    if bad:
        raise ValueError(f"--drop 은 YYYYMMDD 를 쉼표로 잇는다: {bad}")
    return out


def missing_note(track, run_ids, tool_hint="--drop"):
    """창 안 결손일 알림 한 줄(없으면 None). 도구가 스스로 알린다 — 절차서 3-1."""
    m = missing_in(track, run_ids)
    if not m:
        return None
    days = ",".join(d for d, _ in m)
    return ("창 안 결손일: " + " · ".join(f"{d}({why})" for d, why in m) +
            f" → 절차서 3-1: 그대로 포함 + 각주 + 뺀 값 병기({tool_hint} {days})")
