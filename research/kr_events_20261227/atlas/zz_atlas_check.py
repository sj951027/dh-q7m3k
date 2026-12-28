# -*- coding: utf-8 -*-
"""zz_atlas_check.py — EVENT_ATLAS.md 손글씨 숫자 대조용 찾기 도구(읽기 전용 · DART·시세 DB 안 연다).
사용: python -X utf8 atlas/zz_atlas_check.py <갈래 접두어 예: g07> <낱말1> <낱말2> ...   (낱말은 글자 그대로 찾는다)
      python -X utf8 atlas/zz_atlas_check.py --sec <파일> <절 제목에 든 낱말>          (그 절만 찍기)
"""
import glob, io, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
W = 110


def files(prefix):
    out = []
    for p in sorted(glob.glob(os.path.join(HERE, "*.md"))):
        b = os.path.basename(p)
        if b.startswith(prefix) or b.startswith("verify_" + prefix):
            out.append(p)
    return out


def main():
    a = sys.argv[1:]
    if a[0] == "--sec":
        p = a[1] if os.path.isabs(a[1]) else os.path.join(HERE, a[1])
        key = a[2]
        on = False
        lvl = 0
        for ln in io.open(p, encoding="utf-8"):
            m = re.match(r"^(#+)\s", ln)
            if m:
                if on and len(m.group(1)) <= lvl:
                    on = False
                if (not on) and key in ln:
                    on = True
                    lvl = len(m.group(1))
            if on:
                sys.stdout.write(ln)
        return
    prefix, terms = a[0], a[1:]
    fs = files(prefix) if prefix != "ALL" else sorted(glob.glob(os.path.join(HERE, "*.md")))
    for t in terms:
        print("=== %s" % t)
        n = 0
        for p in fs:
            for i, ln in enumerate(io.open(p, encoding="utf-8"), 1):
                for m in re.finditer(re.escape(t), ln):
                    s = max(0, m.start() - W)
                    e = min(len(ln), m.end() + W)
                    print("  [%s:%d] …%s…" % (os.path.basename(p)[:14], i, ln[s:e].strip().replace("\n", " ")))
                    n += 1
                    if n >= 6:
                        break
                if n >= 6:
                    break
            if n >= 6:
                break
        if n == 0:
            print("  (없음)")


main()
