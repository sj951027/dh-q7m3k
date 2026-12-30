# -*- coding: utf-8 -*-
"""krx_public.py — pykrx 를 **로그인 없이** 쓰는 단 하나의 입구 (2026-12-24 · P50)

왜: KRX Data Marketplace 가 2026-12-25 부터 통계 화면 조회를 회원가입·로그인 없이 열고, 구매 이력 없는 회원 정보를 파기했다(공지).
    그런데 pykrx 1.2.8 은 KRX_ID/KRX_PW 가 환경 변수에 있으면
      ① import 하는 순간(website/comm/webio.py) 한 번,
      ② 그게 실패하면 **조회 한 번마다 또**(website/comm/auth.get_auth_session) 로그인을 시도한다.
    없는 계정으로 배치마다 로그인 요청이 수십 번 나가게 되므로 두 길을 모두 막는다.
어떻게: 이 프로세스의 환경 변수에서 두 값을 지운 뒤 import 한다(.env 파일은 읽지도 고치지도 않는다).
    두 값이 없으면 pykrx 는 세션 없이 바로 조회한다 — pykrx 가 원래 지원하는 길이고, 내부 함수는 바꾸지 않는다.
    import 때 찍는 "KRX 로그인 실패: … 환경 변수가 설정되지 않았습니다" 는 사실과 다른 경고로 읽히므로 감춘다.

사용: from krx_public import load_stock;  stock = load_stock()
주의: 운영·연구 코드에서 `from pykrx import …` 를 직접 쓰지 않는다(tests/test_krx_public.py 가 지킨다).
    load_stock() 뒤에 .env 를 다시 읽어 두 값을 환경 변수에 올리지 않는다 — pykrx 가 조회 때마다 환경 변수를 새로 보므로 로그인이 되살아난다.
    KRX 이용수칙은 자동 수집을 금지한다 — 호출을 늘리지 않는다."""
import contextlib
import io
import os

LOGIN_KEYS = ("KRX_ID", "KRX_PW")


def _kind(r):
    """응답 하나의 종류를 짧은 말로. 'ok' = 행이 있는 JSON. 예외를 내지 않는다."""
    try:
        if r.status_code != 200:
            return f"HTTP {r.status_code}"
        try:
            d = r.json()
        except ValueError:
            return "점검 화면 추정"          # 200 인데 JSON 이 아님 — 2026-12-24 KRX 점검일의 꼴
        return "ok" if isinstance(d, dict) and any(isinstance(v, list) and v for v in d.values()) else "빈 표"
    except Exception:
        return "응답을 못 읽음"


@contextlib.contextmanager
def watch():
    """[이슈 #18-2 · #17-5] `with watch() as seen:` 안에서 오간 KRX 응답의 종류를 seen 에 차례로 적는다.
    왜: pykrx 는 JSON 이 아닌 응답도 삼키고 빈 표를 돌려줘서, 점검인지 휴장일인지 부르는 쪽이 알 수 없다.
    보기만 한다 — 요청을 늘리지 않고, 응답·예외는 그대로 넘긴다. 나가면 원래대로 되돌린다. 스레드에서 겹쳐 쓰지 않는다."""
    import requests
    seen, real = [], requests.Session.request

    def spy(self, method, url, *a, **k):
        try:
            r = real(self, method, url, *a, **k)
        except Exception as e:
            seen.append(f"접속 실패 {type(e).__name__}")
            raise
        seen.append(_kind(r))
        return r

    requests.Session.request = spy
    try:
        yield seen
    finally:
        requests.Session.request = real


def reason(seen):
    """watch() 의 기록 → 못 받은 까닭 한 마디(첫 이상 응답). 응답은 멀쩡했는데 값이 0 뿐이면 '값이 비어 있음'."""
    return next((s for s in seen if s != "ok"), "값이 비어 있음" if seen else "요청 없음")


def load_stock():
    """로그인 없이 pykrx.stock 을 돌려준다. pykrx 가 없으면 ImportError 그대로."""
    for k in LOGIN_KEYS:
        os.environ.pop(k, None)
    with contextlib.redirect_stdout(io.StringIO()):
        from pykrx import stock
    return stock
