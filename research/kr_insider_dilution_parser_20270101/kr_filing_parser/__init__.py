# -*- coding: utf-8 -*-
"""한국판 Form 4 + 424B5 — DART 지분변동·희석 공시 해석기(시제품). 네트워크·DB 쓰기 없음, 표준 라이브러리만 쓴다.

원칙: 모르면 추측하지 않는다(UNKNOWN·None·needs_review). 정정 전 값은 읽지 않는다. 사유가 적힌 본문 없이 '매수'라고 하지 않는다.
"""
PARSER_VER = "0.3"


class ParseError(ValueError):
    """문서를 해석할 수 없음 — 부르는 쪽이 실패로 기록한다(빈 결과로 넘기지 않는다)."""
