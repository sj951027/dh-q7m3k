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
    "20261224": {"v3": "가치 점수 없이 채점(KRX 정보데이터 점검 503 — 가치·시장 수급 미수신) — D95",
                 "lowvol": "ROE 없이(중립값) 채점(KRX 정보데이터 점검 503 — lv_e·lv_b 147행 모두 빈 칸) — D95",
                 "large": "그날 미적재(KRX 점검으로 가치 자료 없음) — 복구 뒤 뒤늦게 적재(D94 · 적재하면 날짜를 여기에 적는다)"},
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
    bad = [x for x in out if not (len(x) == 8 and x.isdigit() and _is_date(x))]   # [2026-12-12 P32] 달력에 없는 날짜(20261399)도 막는다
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


# ── [2026-12-12 · 약속 P32 · Codex 12/12 검토에서 나온 보완] 사후 적재일과 '고치기 전 점수' ─────────────
def _is_date(x):
    import datetime as _dt
    try:
        _dt.date(int(x[:4]), int(x[4:6]), int(x[6:8])); return True
    except Exception:
        return False


# 점수가 그날이 아니라 **나중에 다시 적재된** run. 결손일(MISSING_DAYS)과 다르다 — 재료는 있었고 뒤에 고쳐 다시 얼렸다(절차서 3-2).
#   v3 20261204: 그날 빠진 수급을 넣어 12/05 12:17 에 다시 얼림(D58 · P28) → 넣은 값/뺀 값 + '고치기 전 사본 점수'로 낸 참고값.
#   large 20261204: 12/05 에 적재(P27) → 일간 값에 포함/제외 병기(주간 앵커는 그 주의 첫 run 이라 영향 없음).
#   lowvol 20261202: 본 표가 섞인 날의 점수를 다시 적재(D56) → 판정문에 **사실만** 적는다(뺀 값·사본 값을 요구하지 않는다).
LATE_DAYS = {
    "20261202": {"lowvol": "다시 적재한 값(D56) — 판정문에 사실만 적는다"},
    "20261204": {"v3": "12/05 에 수급을 넣어 다시 얼림(D58 · P28) — 넣은 값/뺀 값 + 고치기 전 사본 값",
                 "large": "12/05 적재(P27) — 일간 값에 포함/제외 병기"},
}
# 고치기 전 점수 사본(저장소 기준 경로). 판정 도구가 `--before-fix` 로 읽는다 — 원 DB 는 건드리지 않는다.
BEFORE_FIX = {"v3": {"20261204": "research/frozen_snapshots/v3_scores_20261204_before_fix.csv"}}


def late_in(track, run_ids):
    """그 트랙의 사후 적재일 중 run_ids 안에 있는 것 → [(날짜, 사유)] 날짜순."""
    have = {str(r) for r in run_ids}
    return [(d, why[track]) for d, why in sorted(LATE_DAYS.items()) if track in why and d in have]


def late_note(track, run_ids):
    """창 안 사후 적재일 알림 한 줄(없으면 None) — 절차서 3-2."""
    m = late_in(track, run_ids)
    if not m:
        return None
    return "창 안 사후 적재일: " + " · ".join(f"{d}({why})" for d, why in m) + " → 절차서 3-2"


def swap_scores(S, alt, run_id, models):
    """S(run_id, market, ticker, model_id, score) 에서 run_id 의 models 행을 alt(같은 열) 의 행으로 바꾼 사본. 다른 run·다른 모델은 그대로.
    alt 에 그 run 의 어느 모델 행이 하나도 없으면 ValueError(두 모델을 같은 사본으로 바꿔야 한다 — 절차서 3-2)."""
    run_id = str(run_id); models = tuple(models)
    a = alt[(alt.run_id.astype(str) == run_id) & alt.model_id.isin(models)]
    lack = [m for m in models if not (a.model_id == m).any()]
    if lack:
        raise ValueError(f"고치기 전 사본에 {run_id} 의 {lack} 행이 없다")
    keep = S[~((S.run_id.astype(str) == run_id) & S.model_id.isin(models))]
    return pd.concat([keep, a[list(S.columns)]], ignore_index=True)
