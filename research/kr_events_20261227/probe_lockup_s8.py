# -*- coding: utf-8 -*-
"""8단계: KIND — robots · 메인 메뉴의 보호예수/의무보유 항목 · 상세검색 제목 건수.
usage: probe_lockup_s8.py menu | search <키워드> <from> <to>"""
import re, sys
sys.path.insert(0, r"C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/research/kr_events_20261227")
from lockup_web import fetch, counts

if sys.argv[1] == "menu":
    st, tx = fetch("https://kind.krx.co.kr/robots.txt", "kind_robots.txt")
    print("robots", st, len(tx)); print(tx[:800])
    st, tx = fetch("https://kind.krx.co.kr/main.do?method=loadInitPage&scrnmode=1", "kind_main.html")
    print("main", st, len(tx))
    for m in re.finditer(r"보호예수|의무보유|매각제한", tx):
        print("  ", re.sub(r"\s+", " ", tx[max(0, m.start() - 250):m.end() + 100]))
elif sys.argv[1] == "search":
    kw, d1, d2 = sys.argv[2], sys.argv[3], sys.argv[4]
    data = {"method": "searchDetailsSub", "currentPageSize": "100", "pageIndex": "1", "orderMode": "1", "orderStat": "D",
            "forward": "details_sub", "disclosureType01": "", "disclosureType02": "", "disclosureType03": "",
            "reportNm": kw, "reportNmTemp": kw, "fromDate": d1, "toDate": d2, "searchCodeType": "", "repIsuSrtCd": "",
            "searchCorpName": "", "business": "", "marketType": "", "settlementMonth": "", "securities": "",
            "submitOblgNm": "", "enterprise": "", "reportCd": "", "reportNmPop": "", "bfrDsclsType": "on"}
    st, tx = fetch("https://kind.krx.co.kr/disclosure/details.do", "kind_s_%s_%s_%s.html" % (kw, d1, d2), method="POST", data=data,
                   headers={"Referer": "https://kind.krx.co.kr/disclosure/details.do?method=searchDetailsMain",
                            "X-Requested-With": "XMLHttpRequest"})
    plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", tx))
    m = re.search(r"전체\s*([\d,]+)\s*건", plain)
    print(kw, d1, d2, st, len(tx), "전체건수:", m.group(1) if m else "?")
    from collections import Counter
    c = Counter(re.sub(r"\s+", "", t) for t in re.findall(r"openDisclsViewer\('\d+',''\)\"[^>]*>\s*(?:<[^>]+>\s*)*([^<]+)<", tx))
    for t, n in c.most_common(15):
        print("   ", n, t)
    if not c:
        print(plain[:700])
print(counts())
