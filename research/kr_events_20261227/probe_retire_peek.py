# -*- coding: utf-8 -*-
"""원문 모양 보기(파서 만들기 전) — python -X utf8 probe_retire_peek.py <rcept_no> [...]"""
import sys
import probe_retire as P
import kr_dart

for rc in sys.argv[1:]:
    files = P.cached_doc(rc)
    print("=====", rc, {k: len(v) for k, v in files.items()})
    for k, v in files.items():
        for row in kr_dart.html_to_rows(v):
            print("  |", " ¦ ".join(row)[:230])
print("used", kr_dart.used())
