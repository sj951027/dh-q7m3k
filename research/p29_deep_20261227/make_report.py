# -*- coding: utf-8 -*-
"""REPORT.src.md 의 {{T#}} 자리에 out/tables.md 의 표를 끼워 REPORT.md 를 만든다."""
import re
from pathlib import Path
H = Path(__file__).resolve().parent; t = (H / "out" / "tables.md").read_text(encoding="utf-8"); s = (H / "REPORT.src.md").read_text(encoding="utf-8")
for k, b in re.findall(r"^(T\d)\n((?:\|.*\n?)+)", t, re.M): s = s.replace("{{%s}}" % k, b.strip())
assert not re.search(r"\{\{T\d", s); (H / "REPORT.md").write_text(s, encoding="utf-8", newline="\n"); print(len(s))
