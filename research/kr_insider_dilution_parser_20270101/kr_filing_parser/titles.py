# -*- coding: utf-8 -*-
"""공시 목록(list.json)의 보고서명 → 종류. 본문을 받을지(호출 1건) 여기서 정한다.

제목만으로 정하는 것은 '무슨 서식인가'까지다. 희석인지·매수인지는 본문이 정한다.
자기주식(취득·처분·소각·신탁)은 kr_events 트랙의 몫이라 OUT_OF_SCOPE 로 두고 더 나누지 않는다.
"""
import re
from dataclasses import dataclass

_PREFIX = re.compile(r"^\s*\[([^\]]+)\]")
# (정규식, 종류, 본문 필요?) — 위에서부터 처음 맞는 것
RULES = [
    (r"^임원[ㆍ·.]?주요주주특정증권등거래계획", "INSIDER_PLAN", False),
    (r"^임원[ㆍ·.]?주요주주특정증권등소유상황보고서", "INSIDER", True),
    (r"^주식등의대량보유상황보고서", "MAJOR_HOLDER", True),
    (r"^최대주주등소유주식변동신고서", "EXCHANGE_HOLDER_CHANGE", False),      # 소유상황보고서와 같은 거래를 거래소에 한 번 더 낸 것
    (r"^자기(전환사채|신주인수권부사채|교환사채)(권)?매도결정", "BOND_RESALE", False),     # 회사가 되산 사채를 다시 팖 — 새 발행 아님
    (r"^자기(전환사채|신주인수권부사채|교환사채)(권)?만기전취득결정", "BOND_BUYBACK", False),
    (r"(전환사채|신주인수권부사채|교환사채).*(만기전.{0,2}취득)", "BOND_BUYBACK", False),
    (r"(전환사채|신주인수권부사채|교환사채)(권)?매수선택권행사", "BOND_CALL", False),      # 콜옵션 행사·행사자 지정
    (r"자기주식|자사주|주식소각", "OUT_OF_SCOPE", False),
    (r"^유무상증자결정", "PAID_BONUS_MIX", True),
    (r"^유상증자결정", "PAID_IN", True),
    (r"^무상증자결정", "BONUS", False),
    (r"^전환사채(권)?발행결정", "CB", True),
    (r"^신주인수권부사채(권)?발행결정", "BW", True),
    (r"^교환사채(권)?발행결정", "EB", True),
    (r"^(전환가액|신주인수권행사가액|교환가액)[가-힣ㆍ·,]*의?조정", "REPRICE", True),
    (r"^(전환청구권|신주인수권|교환청구권)[가-힣ㆍ·,]*행사", "CONVERSION", True),
    (r"^유상증자최종발행가액확정", "PRICE_FIX", False),
    (r"(청약결과)", "SUBSCRIPTION_RESULT", False),
    (r"^(증권발행결과|유상증자또는주식관련사채등의발행결과)", "ISSUE_RESULT", False),
]
# 발행 철회는 거래소의 '기타주요경영사항(…철회)' 로도 나온다
_ISSUE = re.compile(r"유무상증자|(?<!무상)증자|신주발행|사채|(?<![A-Z])(?:CB|BW|EB)(?![A-Z])|우선주")
_CANCEL = re.compile(r"철회|취소|해제|미발행|불성립")
_BENIGN = re.compile(r"상환전환우선주|채무상환|타법인(주식|증권)?취득|(취득|상환)(자금|목적)")     # 발행의 '목적'일 뿐인 말
_OTHER_OBJECT = re.compile(r"만기전|취득|매도|매수선택권|옵션|소각|상환|담보|청구권|참여|청약|양수도|양도|행사|조정|가액")
_ISSUE_ITSELF = re.compile(r"(권|증권)?(\([^()]*\))?의?(발행)?(을|를|에대한|관련)?(이사회)?(결정|결의|계획|공시|건)?(\([^()]*\))?(을|를|의|건|전체|전부|사항)*")
_BECAUSE = re.compile(r"^.*(따른|인한|의한|위한)")


def withdrawal_scope(text):
    """무엇을 거두는가 → FULL(발행 결정 철회) · PARTIAL(일부거나 무엇을 거두는지 흐림 — 사람이 볼 것) · None(발행 철회가 아님).
    '철회' 바로 앞의 발행 낱말과 그 사이 글만 본다: 사이에 '결정·발행' 같은 말뿐이면 발행 자체의 철회다.
    '유상증자 참여 철회'·'전환사채 취득 결정 철회'·'유상증자 결의 취소 소송' 은 아니다."""
    s = _BENIGN.sub("신주", re.sub(r"\s+", "", text or ""))
    issues, got = list(_ISSUE.finditer(s)), None
    for c in _CANCEL.finditer(s):
        before = [i for i in issues if i.end() <= c.start()]
        if not before or re.match(r"(를|을|의|청구|구하는)*(소송|신청|판결|가처분)", s[c.end():]):
            continue
        mid = _BECAUSE.sub("", s[before[-1].end():c.start()])
        if "일부" in mid:
            got = "PARTIAL"
        elif _ISSUE_ITSELF.fullmatch(mid):
            return "FULL"
        elif not _OTHER_OBJECT.search(mid) and len(mid) <= 40:
            got = "PARTIAL"
    return got


@dataclass(frozen=True)
class Title:
    raw: str
    kind: str                 # RULES 의 종류 · WITHDRAWAL_NOTICE · OTHER
    base: str                 # 머리표·괄호를 뗀 이름
    detail: str               # 뒤쪽 괄호 설명(회차 등)
    prefixes: tuple
    subsidiary: bool          # 종속·자회사 것 → 모회사 주주의 희석이 아니다
    needs_document: bool
    correction: str           # '' | CONTENT(기재정정) | ATTACHMENT(첨부만) | ORDER(당국 정정명령·요구) | TERMS(발행조건확정)
    later_corrected: bool     # rm '정' — 뒤에 정정이 나왔다(수집 시점에 따라 바뀌는 칸)
    withdrawn_mark: bool      # rm '철' — 철회(간주)
    series: int = None


def _correction(prefixes):
    j = " ".join(prefixes)
    if "기재정정" in j:
        return "CONTENT"
    if "발행조건확정" in j:
        return "TERMS"
    if "첨부" in j:
        return "ATTACHMENT"
    if "정정명령" in j or "정정제출요구" in j:
        return "ORDER"
    return ""


def classify(report_nm, rm=""):
    s, prefixes = report_nm or "", []
    while True:
        m = _PREFIX.match(s)
        if not m:
            break
        prefixes.append(m.group(1).strip())
        s = s[m.end():]
    flat = re.sub(r"\s+", "", s)
    sub = bool(re.search(r"\((종속회사|자회사|손자회사)의?주요경영사항\)", flat))
    flat = re.sub(r"\((종속회사|자회사|손자회사)의?주요경영사항\)", "", flat)
    m = re.match(r"^주요사항보고서\(([^()]+)\)(.*)$", flat)
    if m:
        base, detail = m.group(1), m.group(2)
    else:
        m = re.match(r"^([^(]+)(.*)$", flat)
        base, detail = (m.group(1), m.group(2)) if m else (flat, "")
    kind, need = "OTHER", False
    for name in (base, re.sub(r"\([^()]*\)", "", flat)):      # 이름 가운데에 괄호가 낀 것: '전환사채(해외전환사채포함)발행후만기전사채취득'
        hit = next(((k, n) for pat, k, n in RULES if re.search(pat, name)), None)
        if hit:
            kind, need = hit
            break
    if kind == "OTHER" and re.match(r"^(기타(주요)?경영사항|투자판단관련주요경영사항)", base) and withdrawal_scope(detail):
        kind, need = "WITHDRAWAL_NOTICE", True
        sub = sub or bool(re.search(r"종속회사|자회사", detail))
    corr = _correction(prefixes)
    if sub and kind != "OUT_OF_SCOPE":
        need = False
    if corr == "ATTACHMENT":          # 첨부 서류만 바뀜 — 본문을 다시 읽을 까닭이 없다
        need = False
    sr = re.search(r"제?(\d{1,3})회차?", detail)
    return Title(report_nm or "", kind, base, detail.strip(), tuple(prefixes), sub, need, corr,
                 "정" in (rm or ""), "철" in (rm or ""), int(sr.group(1)) if sr else None)
