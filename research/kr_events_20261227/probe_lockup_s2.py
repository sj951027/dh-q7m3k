# -*- coding: utf-8 -*-
"""2단계: PC 화면 정의(xml)에서 의무보유 메뉴를 찾는다. 인자: url 이름 [grep정규식]"""
import re, sys
sys.path.insert(0, r"C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/research/kr_events_20261227")
from lockup_web import fetch, counts

url, name = sys.argv[1], sys.argv[2]
pat = sys.argv[3] if len(sys.argv) > 3 else "의무|보호예수"
st, tx = fetch(url, name)
print(st, len(tx))
for m in re.finditer(pat, tx):
    s = max(0, m.start() - 200); e = min(len(tx), m.end() + 300)
    print("...", re.sub(r"\s+", " ", tx[s:e]))
    print("-----")
if len(sys.argv) > 4:
    print(tx[:int(sys.argv[4])])
print(counts())
