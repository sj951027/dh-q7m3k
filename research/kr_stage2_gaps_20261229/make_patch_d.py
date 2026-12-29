# -*- coding: utf-8 -*-
"""make_patch_d.py — patch_stage2_d_gaps.diff 와 조각 셋을 만든다(운영 파일은 읽기만 · 적용 안 함) (2026-12-29)

  d1 words : 치명 낱말 보강(실질심사·파산신청 등) — 아직 안 풀린 동안만 위험
  d1_alt365: d1 의 대안(d 묶음에 들지 않음) — 풀린 뒤에도 365일 위험. d1 과 둘 중 하나만 쓴다
  d2 yumu  : '유무상증자' 를 주의 낱말에 — 안전 → 주의
  d3 pages : 공시 목록 둘째 쪽부터의 조회 실패를 '확인불가'로 — 평소 날 결과 그대로
조각은 서로, 그리고 a · b · c 와도 닿는 줄이 겹치지 않게 잡았다(verify_patch_d.py 가 확인).
사용: python -X utf8 make_patch_d.py
"""
import difflib
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / "stage2_risk_filter_v2_6.py"

D1 = [(
'''DANGER_KEYWORDS = [
''',
'''# 치명 낱말 보강: 아래 DANGER_KEYWORDS 와 뜻이 같은데 공시 제목의 글자가 달라 놓치던 것. (낱말들, 풀렸다는 낱말들) 한 줄이 한 묶음.
#   유가증권은 코스닥과 달리 '주권매매거래정지(실질심사 …)' 제목이 따로 안 나와 이 낱말이 없으면 '안전'으로 지나간다.
#   같은 묶음에서 그 뒤에(같은 날이면 접수번호 순서) 풀렸다는 제목이 나오면 더는 위험으로 보지 않는다(풀린 뒤 다시 나면 다시 위험). 자회사 줄은 양쪽 다 세지 않는다.
#   부도·연체는 풀렸다는 제목이 거의 안 나오고 전액잠식은 회사 스스로 낸 '해소 자료'뿐이라, 이 둘은 사실상 365일 위험이다.
GAP_DANGER_RULES = [
    (("실질심사", "기업심사위원회", "개선기간", "상장유지결정"), ("대상제외", "상장유지", "미해당")),   # '상장유지결정'은 푸는 제목을 알아보는 데만 쓰인다
    (("파산신청", "파산선고"), ("기각", "취하")),
    (("채권은행등의관리절차",), ("해제", "종료")),
    (("부도발생", "원리금연체", "원리금미지급"), ("사유해소",)),
    (("전액잠식",), ()),
]
GAP_NOT_DANGER = ("미진행", "해소")
GAP_SUBSIDIARY = ("자회사의주요경영사항", "종속회사의주요경영사항")


def _gap_keywords(disc, disclosures):
    """이 제목이 아직 안 풀린 치명 제목이면 걸린 묶음의 낱말들, 아니면 빈 목록."""
    def norm(d):
        n = (d.get('report_nm', '') or '').replace(' ', '')
        if any(x in n for x in GAP_SUBSIDIARY):
            return ''
        return n.replace('기각에대한', '').replace('기각결정에대한', '')   # '기각에 대한 항고'는 풀린 것이 아니다

    def when(d):
        return (d.get('rcept_dt', '') or '', d.get('rcept_no', '') or '')
    name = norm(disc)
    if any(x in name for x in GAP_NOT_DANGER):
        return []
    for words, clears in GAP_DANGER_RULES:
        if not any(w in name for w in words) or any(c in name for c in clears):
            continue
        if not any(when(d) >= when(disc) and any(w in norm(d) for w in words)
                   and any(c in norm(d) for c in clears) for d in disclosures):
            return list(words)
    return []


DANGER_KEYWORDS = [
'''), (
'''        for kw in DANGER_KEYWORDS:
''',
'''        for kw in DANGER_KEYWORDS + _gap_keywords(disc, disclosures):
''')]

# 대안: 풀린 뒤에도 다른 위험 낱말처럼 365일 내내 위험(짝짓기 없음 · 목록이 훨씬 많이 바뀐다)
D1Y = [(
'''DANGER_KEYWORDS = [
''',
'''# 치명 낱말 보강(365일 방식): 아래 DANGER_KEYWORDS 와 뜻이 같은데 공시 제목의 글자가 달라 놓치던 것. 본인 회사 일만 세고, 제목 자체가 '풀렸다'는 것은 뺀다.
#   유가증권은 코스닥과 달리 '주권매매거래정지(실질심사 …)' 제목이 따로 안 나와 이 낱말이 없으면 '안전'으로 지나간다.
#   한 번 걸리면 다른 위험 낱말과 똑같이 365일 동안 위험이다(뒤에 풀려도 앞 제목은 남는다).
GAP_DANGER_KEYWORDS = ["실질심사", "기업심사위원회", "개선기간", "파산신청", "파산선고", "채권은행등의관리절차",
                       "부도발생", "원리금연체", "원리금미지급", "전액잠식"]
GAP_DANGER_NOT = ("대상제외", "상장유지", "미해당", "기각", "취하", "해제", "관리절차종료",
                  "미진행", "해소", "자회사의주요경영사항", "종속회사의주요경영사항")


def _gap_keywords(name_norm):
    return [] if any(x in name_norm for x in GAP_DANGER_NOT) else GAP_DANGER_KEYWORDS


DANGER_KEYWORDS = [
'''), (
'''        for kw in DANGER_KEYWORDS:
''',
'''        for kw in DANGER_KEYWORDS + _gap_keywords(name_norm):
''')]

D2 = [(
'''    "유상증자", "전환사채", "신주인수권부사채",
''',
'''    "유상증자", "유무상증자", "전환사채", "신주인수권부사채",
''')]

D3 = [(
'''    """DART 공시 목록을 total_page 기준으로 끝까지 조회."""
''',
'''    """DART 공시 목록을 total_page 기준으로 끝까지 조회.

    둘째 값: ok = 끝까지 봄 · partial = 첫 쪽은 봤지만 뒤쪽을 못 봄(목록은 최근 것부터라 오래된 위험이 빠졌을 수 있다) · unknown = 첫 쪽부터 실패.
    """
'''), (
'''    fetch_status = "unknown"   # 정상 응답(000/013) 못 받으면 unknown = 조회 실패(미점검)
''',
'''    fetch_status = "unknown"   # 정상 응답(000/013) 못 받으면 unknown = 조회 실패(미점검)
    retry_waits = [1, 3]       # 둘째 쪽부터만: 실패하면 1초·3초 쉬고 다시(회사 하나에 두 번까지 · 요청 제한 020 은 다시 부르지 않음)
    total_page = 1
'''), (
'''            if status == '013':            # 정상: 기간 내 공시 없음(진짜 깨끗) → 검사 성공
''',
'''            if page > 1 and status != '000':
                if status == '020':
                    break
                raise RuntimeError(f"{page}쪽 응답 {status}")   # 첫 쪽이 더 있다고 했으므로 013 도 실패로 본다
            if status == '013':            # 정상: 기간 내 공시 없음(진짜 깨끗) → 검사 성공
'''), (
'''            fetch_status = "ok"            # 000 = 정상 응답
            disclosures = data.get('list', []) or []
            all_disclosures.extend(disclosures)

            try:
                total_page = int(data.get('total_page', page))
            except Exception:
                total_page = page

            if page >= total_page or len(disclosures) == 0:
                break
''',
'''            disclosures = data.get('list', []) or []
            if page > 1 and len(disclosures) == 0:
                raise RuntimeError(f"{page}쪽이 비어 있음")
            fetch_status = "partial"       # 000 = 정상 응답. 끝 쪽까지 봐야 ok
            all_disclosures.extend(disclosures)

            try:
                total_page = int(data['total_page'])
            except Exception:
                total_page = max(total_page, page)   # 못 읽으면 앞 쪽에서 받은 값

            if page >= total_page or len(disclosures) == 0:
                fetch_status = "ok"
                break
'''), (
'''        except Exception:
            break

    return all_disclosures, fetch_status
''',
'''        except Exception:
            if page > 1 and retry_waits:
                time.sleep(retry_waits.pop(0))
                continue
            break

    return all_disclosures, fetch_status
'''), (
'''    df_final.loc[df_final['_dart_fetch'] == 'unknown', 'dart_status'] = 'UNKNOWN'
''',
'''    df_final.loc[df_final['_dart_fetch'] == 'unknown', 'dart_status'] = 'UNKNOWN'
    # 뒤쪽을 못 본 종목: 본 데까지 위험이 있으면 그대로 위험, 없으면 '위험 없음'이 아니라 확인불가.
    part = (df_final['_dart_fetch'] == 'partial') & (df_final['danger_count'] == 0)
    df_final.loc[part, 'dart_status'] = 'UNKNOWN'
    if part.any():
        print(f"\\n   ⚠️  공시 목록 뒤쪽 조회 실패 {int(part.sum())}개 → 확인불가: "
              + ", ".join(df_final.loc[part, 'ticker'].astype(str).head(20)))
''')]

PARTS = {"d1_words": D1, "d1_alt365": D1Y, "d2_yumu": D2, "d3_pages": D3}


def apply(text, edits):
    for old, new in edits:
        assert text.count(old) == 1, ("바꿀 자리가 한 곳이 아니다", text.count(old), old[:70])
        text = text.replace(old, new)
    return text


def main():
    base = SRC.read_bytes().decode("utf-8").replace("\r\n", "\n")
    out = {f"patch_stage2_{k}.diff": apply(base, v) for k, v in PARTS.items()}
    out["patch_stage2_d_gaps.diff"] = apply(base, D1 + D2 + D3)
    for name, b in out.items():
        d = "".join(difflib.unified_diff(base.splitlines(True), b.splitlines(True), "a/" + SRC.name, "b/" + SRC.name))
        (HERE / name).write_bytes(d.encode("utf-8"))
        print(name, "줄", d.count("\n"))


if __name__ == "__main__":
    main()
