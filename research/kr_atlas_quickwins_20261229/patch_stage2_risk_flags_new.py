# -*- coding: utf-8 -*-
"""patch_stage2_risk_flags_new.py — stage2 패치 초안의 diff 를 만든다(운영 파일은 읽기만 · 적용 안 함) (2026-12-29)

만드는 것(이 폴더에만)
  patch_stage2_a_resume.diff      A: '정지해제' 구멍만 막는다 — 정리매매 개시·재개, 가처분 기각으로 풀린 정지는 호재로 보지 않는다.
  patch_stage2_b_mine_obs.diff    B: 새 깃발(불성실공시 예고·지정 · 감사보고서 지연)을 **관측 칸으로만** 적는다. risk_level 은 그대로. A 를 적용한 파일 위에 얹는다.
  patch_stage2_risk_flags.diff    A+B 를 한 번에(원본 → 둘 다).
바꿀 자리가 정확히 한 곳이 아니면 멈춘다(운영 파일이 그 사이 바뀐 것).
사용: python -X utf8 patch_stage2_risk_flags_new.py [--write-dir 폴더]   (--write-dir 는 적용된 사본을 그 폴더에 stage2_base/a/ab.py 로 둔다 — 시험·재생용)
"""
import argparse, difflib
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / "stage2_risk_filter_v2_6.py"

A = [(
'''    "정지해제",        # 거래정지 → 해제 (호재)
]
''',
'''    "정지해제",        # 거래정지 → 해제 (호재)
]

# '정지해제'가 호재가 아닌 경우: 정리매매를 하려고 정지를 푸는 것, 상장폐지를 막는 가처분이 기각돼 풀리는 것.
#   한 묶음의 낱말이 모두 있으면 '정지해제'로 위험을 지우지 않는다(사실무근 등 다른 제외 낱말은 그대로).
RESUME_BAD_PATTERNS = [("정리매매",), ("상장폐지", "기각")]
'''), (
'''        has_strong = any(ex.replace(' ', '') in name_norm for ex in STRONG_EXCLUDE_PATTERNS)
''',
'''        resume_bad = any(all(w in name_norm for w in ws) for ws in RESUME_BAD_PATTERNS)
        has_strong = any(ex.replace(' ', '') in name_norm for ex in STRONG_EXCLUDE_PATTERNS
                         if not (ex == "정지해제" and resume_bad))
''')]

B = [(
'''

# ============================================================
# OpenDART API (V1과 동일)
''',
'''

# 지뢰 깃발(관측 전용): 위 위험·주의 낱말이 못 잡는 경고 제목. 세어서 칸에 적기만 하고
#   risk_level·danger/warning 수에는 넣지 않는다(목록·점수 불변). 승격은 따로 검증한 뒤에.
#   mine_obs_count 는 사건 수가 아니라 최근 365일 '제목 수'다 — 예고와 지정, 정정본이 따로 세지고, 예고가 '미지정'으로 끝나도 남는다.
MINE_PATTERNS = [
    ("unf_notice", re.compile(r"불성실공시법인지정예고")),
    ("unf_desig", re.compile(r"^(\\[[^\\]]*\\])*불성실공시법인지정(?!예고)")),
    ("audit_delay", re.compile(r"(감사|검토)보고서\\)?(의)?(제출)?(지연|연기)(?!.*(제재면제|해소|철회))")),
]
MINE_EXCLUDE = ("자회사의주요경영사항", "종속회사의주요경영사항")   # 남의 회사 일


def mine_flag(report_name):
    """제목 → 'unf_notice' | 'unf_desig' | 'audit_delay' | None."""
    n = re.sub(r"\\s+", "", report_name or "")
    if any(x in n for x in MINE_EXCLUDE):
        return None
    for key, pat in MINE_PATTERNS:
        if pat.search(n):
            return key
    return None


# ============================================================
# OpenDART API (V1과 동일)
'''), (
'''import io
import zipfile
''',
'''import io
import re
import zipfile
'''), (
'''    soft_downgraded, soft_urls, soft_rcepts = [], [], []

''',
'''    soft_downgraded, soft_urls, soft_rcepts = [], [], []
    mine_hits, mine_keys = [], []   # 지뢰 깃발(관측 전용)

'''), (
'''        entry, url, rcept_no = _disc_entry(disc)

''',
'''        entry, url, rcept_no = _disc_entry(disc)
        mine_key = mine_flag(report_name)
        if mine_key:
            mine_hits.append(entry)
            mine_keys.append(mine_key)

'''), (
'''        'warning_rcept_nos': ' || '.join([r for r in warning_rcepts[:3] if r]),
    }
''',
'''        'warning_rcept_nos': ' || '.join([r for r in warning_rcepts[:3] if r]),
        'mine_obs_count': len(mine_hits),
        'mine_obs_kinds': ','.join(sorted(set(mine_keys))),
        'mine_obs_details': ' || '.join(mine_hits[:3]),
    }
'''), (
'''    for col in ['danger_count', 'warning_count', 'fp_avoided_count', 'soft_downgraded_count']:
''',
'''    for col in ['danger_count', 'warning_count', 'fp_avoided_count', 'soft_downgraded_count', 'mine_obs_count']:
''')]


def apply(text, edits):
    for old, new in edits:
        assert text.count(old) == 1, ("바꿀 자리가 한 곳이 아니다", text.count(old), old[:70])
        text = text.replace(old, new)
    return text


def diff(a, b):
    out = []
    for ln in difflib.unified_diff(a.splitlines(True), b.splitlines(True), "a/" + SRC.name, "b/" + SRC.name):
        out.append(ln)
    return "".join(out)


def build():
    raw = SRC.read_bytes().decode("utf-8")
    base = raw.replace("\r\n", "\n")
    a = apply(base, A)
    ab = apply(a, B)
    return raw, base, a, ab


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write-dir")
    args = ap.parse_args()
    raw, base, a, ab = build()
    for name, x, y in (("patch_stage2_a_resume.diff", base, a), ("patch_stage2_b_mine_obs.diff", a, ab), ("patch_stage2_risk_flags.diff", base, ab)):
        (HERE / name).write_bytes(diff(x, y).encode("utf-8"))
        print(name, "줄", diff(x, y).count("\n"))
    print("운영 파일 줄바꿈:", "CRLF" if "\r\n" in raw else "LF")
    if args.write_dir:
        w = Path(args.write_dir)
        w.mkdir(parents=True, exist_ok=True)
        for n, t in (("stage2_base", base), ("stage2_a", a), ("stage2_ab", ab)):
            (w / f"{n}.py").write_text(t, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
