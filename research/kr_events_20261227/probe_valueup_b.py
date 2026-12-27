# -*- coding: utf-8 -*-
"""probe_valueup_b.py — 원문 꼴 미리 보기(본공시 2건·예고 1건). raw/probe_valueup/ 에 저장하고 글자만 뽑아 앞부분 출력."""
import os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["KR_DART_TAG"] = "probe_valueup"; os.environ["KR_DART_BUDGET"] = "150"
import kr_dart
RAW = os.path.join(HERE, "raw", "probe_valueup"); os.makedirs(RAW, exist_ok=True)


def text(html):
    html = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
    html = re.sub(r"(?i)</(tr|p|div|table)>|<br\s*/?>", "\n", html)
    html = re.sub(r"(?i)</t[dh]>", " | ", html)
    t = re.sub(r"<[^>]+>", "", html)
    t = t.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    t = re.sub(r"[ \t\r]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()


for no in sys.argv[1:]:
    p = os.path.join(RAW, no + ".txt")
    if not os.path.exists(p):
        files = kr_dart.document(no)
        open(p, "w", encoding="utf-8").write("\n\n=====FILE=====\n".join("%s\n%s" % (k, v) for k, v in files.items()))
    raw = open(p, encoding="utf-8").read()
    t = text(raw)
    print("=====", no, "raw", len(raw), "text", len(t), "files", raw.count("=====FILE=====") + 1)
    print(t[:3500])
print("used", kr_dart.used())
