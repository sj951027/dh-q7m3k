# -*- coding: utf-8 -*-
"""1단계: robots · 모바일 해제물량 화면 · PC 메인."""
import re, sys
sys.path.insert(0, r"C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/research/kr_events_20261227")
from lockup_web import fetch, counts

for url, name in [
    ("https://seibro.or.kr/robots.txt", "seibro_robots.txt"),
    ("https://m.seibro.or.kr/robots.txt", "mseibro_robots.txt"),
    ("https://m.seibro.or.kr/cnts/company/selectRelease.do", "m_release_default.html"),
]:
    st, tx = fetch(url, name)
    print("=====", url, st, len(tx))
    if name.endswith(".txt"):
        print(tx[:1500])
    else:
        t = re.sub(r"<script.*?</script>|<style.*?</style>", "", tx, flags=re.S)
        forms = re.findall(r"<form.*?</form>", tx, flags=re.S)
        for f in forms:
            print("FORM:", re.sub(r"\s+", " ", f)[:1500])
        t = re.sub(r"<[^>]+>", " ", t)
        t = re.sub(r"\s+", " ", t)
        print(t[:3000])
print(counts())
