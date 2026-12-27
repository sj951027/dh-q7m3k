# -*- coding: utf-8 -*-
"""9단계: KIND 의무보유현황(유가) 목록 — usage: probe_lockup_s9.py from to [pagesize]"""
import re, sys
from collections import Counter
sys.path.insert(0, r"C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/research/kr_events_20261227")
from lockup_web import fetch, counts

d1, d2 = sys.argv[1], sys.argv[2]
ps = sys.argv[3] if len(sys.argv) > 3 else "100"
data = {"method": "searchPrtdepoStatSub", "currentPageSize": ps, "pageIndex": "1", "orderMode": "3", "orderStat": "D",
        "tabType": "1", "searchMode": "", "searchCodeType": "", "searchCorpName": "", "repIsuSrtCd": "", "isurCd": "",
        "prtdepoEndDd": "", "forward": "prtdepoStat_sub", "searchType": "", "searchCorpNameTmp": "", "fromDate": d1, "toDate": d2}
st, tx = fetch("https://kind.krx.co.kr/investwarn/prtdepoStat.do", "kind_prtdepo_%s_%s_%s.html" % (d1, d2, ps), method="POST", data=data,
               headers={"Referer": "https://kind.krx.co.kr/investwarn/prtdepoStat.do?method=searchPrtdepoStatMain",
                        "X-Requested-With": "XMLHttpRequest"})
plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", tx))
m = re.search(r"전체\s*([\d,]+)\s*건", plain)
print(d1, d2, st, len(tx), "전체건수:", m.group(1) if m else "?")
ths = [re.sub(r"<[^>]+>|\s+", " ", x).strip() for x in re.findall(r"<th[^>]*>(.*?)</th>", tx, flags=re.S)]
print("열:", ths)
trs = re.findall(r"<tr[^>]*>(.*?)</tr>", tx, flags=re.S)
rows = []
for tr in trs:
    tds = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", x)).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.S)]
    if len(tds) >= 4:
        rows.append(tds)
print("행:", len(rows))
for r in rows[:6] + rows[-3:]:
    print("  ", r)
dates = [x for r in rows for x in r if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x)]
print("날짜 범위:", min(dates) if dates else None, max(dates) if dates else None)
print("끝 날짜(마지막 날짜 칸) 연도:", dict(sorted(Counter([x for x in r if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x)][-1][:4] for r in rows if any(re.fullmatch(r"\d{4}-\d{2}-\d{2}", x) for x in r)).items())))
if not rows:
    print(plain[:500])
print(counts())
