# -*- coding: utf-8 -*-
"""7단계: 공공데이터포털 검색(의무보호예수·의무보유·보호예수) — 로그인·키 없이 검색 결과 제목만."""
import re, sys, urllib.parse
sys.path.insert(0, r"C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/research/kr_events_20261227")
from lockup_web import fetch, counts

for kw in sys.argv[1:]:
    url = "https://www.data.go.kr/tcs/dss/selectDataSetList.do?dType=API&keyword=" + urllib.parse.quote(kw) + "&perPage=40"
    st, tx = fetch(url, "datago_%s.html" % kw)
    m = re.search(r"오픈 API\s*\(([\d,]+)건\)", re.sub(r"<[^>]+>", "", tx))
    print("==", kw, st, len(tx), "API 건수:", m.group(1) if m else "?")
    for t, h in re.findall(r'<span class="title">\s*(.*?)\s*</span>|href="(/data/\d+/openapi\.do)"', tx, flags=re.S):
        if t:
            print("   ", re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", t))[:120])
        if h:
            print("   ", h)
print(counts())
