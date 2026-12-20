# -*- coding: utf-8 -*-
"""dart_backfill.py 의 연결 실패 분류(2026-12-21 · 이슈 #5) — 가짜 결손 목록·가짜 재무 함수만, 네트워크·운영 DB 미접촉.

사건: 연결 실패를 `dart_annual_status` 에서 찾았는데 그 칸은 실패해도 늘 'not_found' 다(REQUEST_ERROR 는 메시지 칸에만 온다).
      → DART 가 막힌 날에도 전부 '자료없음(정상)'으로 세고, 연속 실패 중단(--max-streak)과 '절반 이상 연결 실패' 경고가 죽어 있었다.
계약:
  A. 연간 메시지에 REQUEST_ERROR → 연결실패로 세고, 연속 --max-streak 종목이면 멈춘다.
  B. 013(자료 없음) 메시지는 종전처럼 '자료없음(정상)' — 멈추지 않는다.
  C. 연간은 자료 없음인데 분기 메시지에 REQUEST_ERROR → 연결실패(분기 응답도 본다).
  D. 재무를 얻은 종목은 '복구' — 연속 실패 수를 0 으로 되돌린다.
  E. 절반 이상이 연결 실패면 경고 줄이 뜬다.
실행: python tests/test_dart_backfill_streak.py
"""
import contextlib
import io
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO)); os.chdir(REPO)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import dart_backfill as B                       # noqa: E402
import stage3_fundamental_momentum_v2_6 as S3   # noqa: E402

P = 0


def check(name, cond, info=""):
    global P
    if not cond:
        print(f"  FAIL  {name}  {info}"); sys.exit(1)
    P += 1; print(f"  ok    {name}")


ERR = "2025 CFS: REQUEST_ERROR after 3 retries: Remote end closed connection"
NODATA = "2024 OFS: 013 조회된 데이타가 없습니다."
GAPS = [(f"{i:06d}", f"종목{i}", f"{i:08d}") for i in range(1, 7)]


def run(annual_by_cc, quarterly_by_cc=None, argv=()):
    """가짜 재무 함수로 main() 을 돌린다 → (종료 코드, 출력, 연간 함수를 부른 종목 수)."""
    seen = []

    def fake_annual(cc, key):
        seen.append(cc)
        a = annual_by_cc(cc)
        return a

    def fake_q(cc, key):
        return (quarterly_by_cc or (lambda c: S3.empty_quarterly(message="2026 Q3 SINGLE: 013 조회된 데이타가 없습니다.")))(cc)
    keep = (B.load_gaps, S3.get_annual_metrics, S3.get_quarterly_yoy, sys.argv, os.environ.get("DART_API_KEY"))
    B.load_gaps = lambda run_id=None, limit=None: ("20261218", GAPS)
    S3.get_annual_metrics, S3.get_quarterly_yoy = fake_annual, fake_q
    sys.argv = ["dart_backfill.py", "--sleep", "0"] + list(argv)
    os.environ["DART_API_KEY"] = "test-key-not-real"
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = B.main()
    finally:
        B.load_gaps, S3.get_annual_metrics, S3.get_quarterly_yoy, sys.argv = keep[:4]
        if keep[4] is None:
            os.environ.pop("DART_API_KEY", None)
        else:
            os.environ["DART_API_KEY"] = keep[4]
    return rc, buf.getvalue(), len(seen)


def ok_annual(cc):
    a = S3.empty_annual(message="연간 영업이익 YoY 계산 성공")
    a["ocf_latest_억"] = 12.3
    return a


print("[전제] 연결 실패여도 상태 칸은 not_found — REQUEST_ERROR 는 메시지 칸에만")
e = S3.empty_annual(message=ERR)
check("empty_annual: 상태 not_found · 메시지에 REQUEST_ERROR", e["dart_annual_status"] == "not_found" and "REQUEST_ERROR" in e["dart_annual_message"])

print("[A] DART 가 막힌 날 — 연속 실패 중단이 걸린다")
rc, out, n = run(lambda cc: S3.empty_annual(message=ERR), argv=["--max-streak", "2"])
check("2종목에서 멈춘다(여섯 중)", n == 2 and "연속 2종목 연결실패" in out, f"{n}\n{out}")
check("요약: 연결실패 2 / 자료없음 0", "복구 0 / 자료없음 0 / 연결실패 2" in out, out)
check("종료 코드는 종전대로 0", rc == 0)

print("[B] 자료 없음(013)은 종전 그대로")
rc, out, n = run(lambda cc: S3.empty_annual(message=NODATA), argv=["--max-streak", "2"])
check("여섯 종목 다 돈다 · 멈춤 없음", n == 6 and "⏹" not in out, f"{n}\n{out}")
check("요약: 자료없음 6 / 연결실패 0 · 경고 없음", "복구 0 / 자료없음 6 / 연결실패 0" in out and "절반 이상 연결 실패" not in out, out)

print("[C] 분기 응답의 REQUEST_ERROR 도 연결 실패")
rc, out, n = run(lambda cc: S3.empty_annual(message=NODATA),
                 lambda cc: S3.empty_quarterly(message="2026 Q3 CFS ALL: REQUEST_ERROR after 3 retries: timeout"), argv=["--max-streak", "3"])
check("3종목에서 멈춘다 · 연결실패 3", n == 3 and "복구 0 / 자료없음 0 / 연결실패 3" in out, f"{n}\n{out}")

print("[D] 복구가 끼면 연속 수가 0 으로")
order = {GAPS[0][2]: "err", GAPS[1][2]: "ok", GAPS[2][2]: "err", GAPS[3][2]: "nodata", GAPS[4][2]: "err", GAPS[5][2]: "err"}
rc, out, n = run(lambda cc: ok_annual(cc) if order[cc] == "ok" else S3.empty_annual(message=ERR if order[cc] == "err" else NODATA),
                 argv=["--max-streak", "2"])
check("실패·복구·실패·자료없음·실패·실패 → 여섯 다 돌고 멈춤 없음", n == 6 and "⏹" not in out, f"{n}\n{out}")
check("요약: 복구 1 / 자료없음 1 / 연결실패 4", "복구 1 / 자료없음 1 / 연결실패 4" in out, out)

print("[E] 절반 이상 연결 실패 경고")
check("D 의 출력에 경고 줄(4/6)", "절반 이상 연결 실패" in out)
rc, out, n = run(lambda cc: ok_annual(cc) if cc != GAPS[0][2] else S3.empty_annual(message=ERR))
check("1/6 이면 경고 없음 · 복구 5 / 연결실패 1", "절반 이상 연결 실패" not in out and "복구 5 / 자료없음 0 / 연결실패 1" in out, out)

print(f"\n✅ test_dart_backfill_streak 통과 ({P}항목)")
