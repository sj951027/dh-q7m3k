# -*- coding: utf-8 -*-
"""stage3 의 DART 응답 처리(2026-12-21 · 이슈 #6) — 가짜 응답·임시 캐시 폴더만, 네트워크·운영 DB·운영 캐시 미접촉.

사건: 재시도 목록이 ('1020', …) 였다 — DART 의 요청 제한 코드는 '020' 이라 한 번도 재시도되지 않았고,
      020 응답이 '자료 없음'과 같은 길로 캐시에 저장돼 12~72시간 동안 네트워크 없이 020 을 돌려줬다.
계약:
  A. 020 이 세 번 이어지면: 세 번 호출(1초·3초 기다림) 뒤 REQUEST_ERROR(메시지에 020) · 캐시 파일 없음.
  B. 그 뒤 같은 실행의 다른 호출은 네트워크 없이 REQUEST_ERROR(요청 제한이 이미 확인됨) — 남은 종목 수만큼 기다리지 않는다.
  C. 013(조회된 데이터 없음)은 종전처럼 (None, '013', 메시지) 로 돌려주고 캐시한다 — 두 번째 호출은 캐시 적중.
  D. 000 은 종전처럼 목록을 돌려주고 캐시한다 — 두 번째 호출은 캐시 적중.
  E. 900 한 번 뒤 000 이면 재시도로 살아난다. 800(재시도 대상 아님)은 한 번 호출 뒤 REQUEST_ERROR · 캐시 없음.
  F. earnings_incr.fetch_json 도 020 을 재시도한다(같은 오타였다) — 세 번 호출 뒤 그 응답을 그대로 돌려준다(한도 처리는 호출부).
실행: python tests/test_stage3_dart_status.py
"""
import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO)); os.chdir(REPO)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CACHE = tempfile.mkdtemp()
os.environ["DART_CACHE_DIR"] = CACHE          # 운영 캐시(dart_cache/)를 건드리지 않는다
os.environ.pop("DART_NO_CACHE", None)

import stage3_fundamental_momentum_v2_6 as S3  # noqa: E402
import earnings_incr as E                      # noqa: E402

P = 0


def check(name, cond, info=""):
    global P
    if not cond:
        print(f"  FAIL  {name}  {info}"); sys.exit(1)
    P += 1; print(f"  ok    {name}")


class Resp:
    def __init__(self, d):
        self.d = d

    def json(self):
        return self.d


class FakeTime:
    """S3.time / E.time 자리에 끼운다 — sleep 은 기록만 하고 기다리지 않는다."""

    def __init__(self, real):
        self._real = real
        self.sleeps = []

    def sleep(self, s):
        self.sleeps.append(s)

    def __getattr__(self, k):
        return getattr(self._real, k)


def cache_files():
    d = Path(CACHE) / "fin"
    return sorted(p.name for p in d.glob("*.json")) if d.exists() else []


def run(answers, params, fn=None):
    """answers 를 차례로 돌려주는 가짜 requests.get 으로 _request_json 을 부른다 → (반환, 호출 수, 기다린 초)."""
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append(1)
        return Resp(answers[min(len(calls) - 1, len(answers) - 1)])
    real_get, real_time, real_wait = S3.requests.get, S3.time, S3._drate.wait
    ft = FakeTime(real_time)
    S3.requests.get = fake_get; S3.time = ft; S3._drate.wait = lambda: None
    try:
        out = S3._request_json("https://example.invalid/api", dict(params, crtfc_key="SECRET"))
    finally:
        S3.requests.get, S3.time, S3._drate.wait = real_get, real_time, real_wait
    return out, len(calls), ft.sleeps


LIMIT = {"status": "020", "message": "요청 제한을 초과하였습니다."}
NODATA = {"status": "013", "message": "조회된 데이타가 없습니다."}
OK = {"status": "000", "message": "정상", "list": [{"account_nm": "영업이익", "thstrm_amount": "1"}]}

print("[A] 020 세 번 → 재시도 뒤 REQUEST_ERROR · 캐시 없음")
check("평소 요청 제한 표시는 꺼져 있다", S3._LIMIT_HIT["on"] is False)
out, n, sleeps = run([LIMIT, LIMIT, LIMIT], {"corp_code": "A", "bsns_year": "2025"})
check("세 번 호출 · 1초·3초 기다림", n == 3 and sleeps == [1, 3], f"{n} {sleeps}")
check("반환 = (None, 'REQUEST_ERROR', 020 이 든 메시지)", out[0] is None and out[1] == "REQUEST_ERROR" and "020" in out[2], str(out))
check("캐시 파일을 만들지 않는다", cache_files() == [], str(cache_files()))
check("2차 시도·백필이 보는 기준(메시지 칸의 REQUEST_ERROR)에 걸린다",
      "REQUEST_ERROR" in S3.empty_annual(message=f"2025 CFS: {out[1]} {out[2]}")["dart_annual_message"])

print("[B] 요청 제한이 확인된 뒤 — 같은 실행의 다른 호출은 네트워크 없이")
check("표시가 켜졌다", S3._LIMIT_HIT["on"] is True)
out, n, sleeps = run([OK], {"corp_code": "B", "bsns_year": "2025"})
check("호출 0번 · 기다림 없음 · REQUEST_ERROR(020)", n == 0 and sleeps == [] and out[1] == "REQUEST_ERROR" and "020" in out[2], f"{n} {out}")
check("여전히 캐시 없음", cache_files() == [])
S3._LIMIT_HIT["on"] = False                    # 아래 시험을 위해 끈다(운영에서는 실행이 끝나면 사라진다)

print("[C] 013 은 종전 그대로 — 반환 모양·캐시")
out, n, sleeps = run([NODATA], {"corp_code": "C", "bsns_year": "2025"})
check("한 번 호출 · 반환 = (None, '013', 메시지)", n == 1 and out == (None, "013", NODATA["message"]), str(out))
check("캐시 파일 1개", len(cache_files()) == 1)
out2, n2, _ = run([OK], {"corp_code": "C", "bsns_year": "2025"})
check("두 번째는 캐시 적중(호출 0번 · 같은 값)", n2 == 0 and tuple(out2) == out, f"{n2} {out2}")
check("013 으로는 요청 제한 표시가 켜지지 않는다", S3._LIMIT_HIT["on"] is False)

print("[D] 000 은 종전 그대로")
out, n, _ = run([OK], {"corp_code": "D", "bsns_year": "2025"})
check("한 번 호출 · 목록 반환", n == 1 and out == (OK["list"], "000", "정상"), str(out))
out2, n2, _ = run([LIMIT], {"corp_code": "D", "bsns_year": "2025"})
check("두 번째는 캐시 적중(호출 0번 · 같은 값) · 캐시 파일 2개", n2 == 0 and (out2[0], out2[1], out2[2]) == out and len(cache_files()) == 2)
check("캐시 키에 API 키가 들어가지 않는다", all("SECRET" not in (Path(CACHE) / "fin" / f).read_text(encoding="utf-8") for f in cache_files()))

print("[E] 일시 오류 재시도 · 재시도 대상이 아닌 코드")
out, n, sleeps = run([{"status": "900", "message": "정의되지 않은 오류"}, OK], {"corp_code": "E", "bsns_year": "2025"})
check("900 한 번 뒤 000 → 두 번 호출 · 1초 기다림 · 정상 반환", n == 2 and sleeps == [1] and out[1] == "000", f"{n} {sleeps} {out}")
before = cache_files()
out, n, sleeps = run([{"status": "800", "message": "시스템 점검"}], {"corp_code": "F", "bsns_year": "2025"})
check("800 → 한 번 호출 · 기다림 없음 · REQUEST_ERROR(800) · 캐시 그대로", n == 1 and sleeps == [] and out[1] == "REQUEST_ERROR" and "800" in out[2] and cache_files() == before, str(out))
check("800 으로는 요청 제한 표시가 켜지지 않는다", S3._LIMIT_HIT["on"] is False)
out, n, sleeps = run([{"status": "900", "message": "x"}] * 3, {"corp_code": "G", "bsns_year": "2025"})
check("900 세 번 → 세 번 호출 뒤 REQUEST_ERROR(900) · 캐시 그대로", n == 3 and out[1] == "REQUEST_ERROR" and "900" in out[2] and cache_files() == before)

print("[F] earnings_incr.fetch_json — 같은 오타")
import requests as RQ  # noqa: E402
calls = []


def fake_get2(url, params=None, timeout=None):
    calls.append(1)
    return Resp(LIMIT)


real_get, real_time, real_wait = RQ.get, E.time, E._drate.wait
ft = FakeTime(real_time)
RQ.get = fake_get2; E.time = ft; E._drate.wait = lambda: None
try:
    d = E.fetch_json("https://example.invalid/api", {"corp_code": "A"}, "SECRET")
finally:
    RQ.get, E.time, E._drate.wait = real_get, real_time, real_wait
check("020 세 번 호출 · 1초·3초 기다림 · 그 응답을 그대로 돌려준다", len(calls) == 3 and ft.sleeps == [1, 3] and d.get("status") == "020", f"{len(calls)} {ft.sleeps} {d}")

print(f"\n✅ test_stage3_dart_status 통과 ({P}항목)")
