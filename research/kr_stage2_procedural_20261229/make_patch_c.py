# -*- coding: utf-8 -*-
"""make_patch_c.py — patch_stage2_c_procedural.diff 를 만든다(운영 파일은 읽기만 · 적용 안 함) (2026-12-29)

C: 위험 제목이 '주권매매거래정지(무상증자)'일 때만 위험에서 뺀다. 글자까지 똑같은 제목만 인정하고(모르는 변형은 그대로 위험),
   같은 1년 창에 막는 낱말(유무상증자·감자·최대주주변경·불성실공시법인지정·파산신청·보고서 지연)이 있으면 예외를 쓰지 않는다. 병합·분할·감자·합병·공급계약·사유 없는 정지는 손대지 않는다.
   새 칸을 만들지 않는다(기존 fp_avoided_* 칸에 적힌다). a_resume · b_mine_obs 와 닿는 줄이 겹치지 않는다.
사용: python -X utf8 make_patch_c.py
"""
import difflib
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / "stage2_risk_filter_v2_6.py"

C = [(
'''    "최대주주변경", "대규모손실",
]
''',
'''    "최대주주변경", "대규모손실",
]

# 절차성 정지 예외: 아래 제목과 글자까지 같을 때만 위험에서 뺀다(모르는 변형은 그대로 위험 — 안전한 쪽으로 실패).
#   '주식의 병합, 분할 등' 제목은 넣지 않는다 — 감자가 같은 제목으로 나오고, 2026년 액면병합은 반년 안에 관리종목 우려 공시가 잦다.
#   같은 1년 안에 아래 묶음의 낱말이 모두 든 공시가 하나라도 있으면 예외를 쓰지 않는다(유상증자를 낀 무상증자 · 감자 · 최대주주 변경 · 불성실공시 · 파산신청 · 보고서 지연).
PROC_HALT_EXACT = ("주권매매거래정지(무상증자)",)
PROC_HALT_BLOCKERS = (("유무상증자",), ("감자",), ("자본감소",), ("최대주주변경",), ("불성실공시법인지정",),
                      ("파산신청",), ("보고서", "지연"), ("보고서", "연기"))


def _is_proc_halt(name_norm):
    head = "[기재정정]"
    return (name_norm[len(head):] if name_norm.startswith(head) else name_norm) in PROC_HALT_EXACT
'''), (
'''def check_risk_keywords(disclosures):
''',
'''def check_risk_keywords(disclosures):
    names = [''.join((d.get('report_nm', '') or '').split()) for d in disclosures]
    proc_ok = not any(all(w in n for w in ws) for n in names for ws in PROC_HALT_BLOCKERS)
'''), (
'''                    warning_rcepts.append(rcept_no)
                else:
                    danger_hits.append(entry)
''',
'''                    warning_rcepts.append(rcept_no)
                elif proc_ok and _is_proc_halt(name_norm):
                    false_positive_avoided.append(entry)
                    fp_urls.append(url)
                    fp_rcepts.append(rcept_no)
                else:
                    danger_hits.append(entry)
''')]


def apply(text, edits):
    for old, new in edits:
        assert text.count(old) == 1, ("바꿀 자리가 한 곳이 아니다", text.count(old), old[:70])
        text = text.replace(old, new)
    return text


def build():
    base = SRC.read_bytes().decode("utf-8").replace("\r\n", "\n")
    return base, apply(base, C)


def main():
    a, b = build()
    d = "".join(difflib.unified_diff(a.splitlines(True), b.splitlines(True), "a/" + SRC.name, "b/" + SRC.name))
    (HERE / "patch_stage2_c_procedural.diff").write_bytes(d.encode("utf-8"))
    print("patch_stage2_c_procedural.diff 줄", d.count("\n"))


if __name__ == "__main__":
    main()
