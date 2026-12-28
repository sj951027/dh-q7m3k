# -*- coding: utf-8 -*-
"""trust_renew_rule.py — '체결' 제목으로 낸 연장을 가르는 낱말 규칙 **제안**(호출 0 · 수익률·시세 없음 · 2026-12-28)

신탁 사전등록 초안 §4 의 빈칸('연장 낱말 규칙')을 채울 후보다 — 확정은 사용자(결정 3).
순서의 어긋남(숨기지 않음): 초안은 '원문을 받기 전에 규칙을 적는다'였는데, 이 규칙은 원문을 받고 읽은 뒤에 썼다. 수익률은 안 봤다.
규칙: 마지막 '귀중' 뒤 글에서 빈칸을 지우고, 이 공시 자체를 연장이라고 말하는 꼴 다섯 가운데 하나라도 있으면 연장.
      그 문장에 별도·별개·다른·신규가 같이 있으면 걸지 않는다.
출력: out_trust_renew_rule.json (뺄 접수번호 목록 + 해시 + 읽어서 고른 24건과의 대조)
"""
import hashlib
import html
import json
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
RULES = [
    r"(?:신탁)?계약(?:체결)?의?(?:기간)?연장에관한(?:사항|공시)",       # …신탁계약의 (기간)연장에 관한 사항/공시
    r"공시한건의연장건",                                                # …공시한 건의 연장건입니다
    r"기간을(?:\d+년간)?(?:추가)?연장하는(?:내용|사항)",                 # 기간을 5년간 연장하는 내용
    r"3\.?계약목적.{0,40}?(?:만기|만료)에따른연장",                      # 목적 칸: 만기에 따른 연장
    r"3\.?계약목적.{0,40}?(?:신탁기간연장|계약기간만기연장)",            # 목적 칸: 신탁기간 연장 · 기간 만기 연장
]
NEG = re.compile(r"별도|별개|다른|신규")
READ24 = """20170420000207 20170911000271 20170920000240 20170925000317 20181113000676 20181116000159 20181119000132 20190422000029
20190917000360 20200820000222 20200928000569 20210225001718 20220725000330 20220728000214 20220916000126 20220916000471 20220919000235
20220921000430 20220922000141 20220927000180 20220928000394 20230330000707 20231004000305 20231117000060""".split()


def text(files):
    p = html.unescape(re.sub(r"<[^>]+>", " ", " ".join(files.values()))).replace("&cr;", " ")
    i = p.rfind("귀중")
    return re.sub(r"\s+", "", p[i:] if i >= 0 else p)


def is_renewal(t):
    for k, r in enumerate(RULES):
        for m in re.finditer(r, t):
            if not NEG.search(t[m.start():m.end() + 25]):
                return k + 1
    return 0


def main():
    import collect_main_check as cc
    ro = cc.ro
    ev = {r[0]: (r[1], r[2]) for r in ro("pilot_trust.db").execute(
        "SELECT root_rcept_no, event_dt, excl_reason FROM event WHERE rule_ver='trust_v1'")}
    new = {r[0]: r[1] for r in ro("raw_main.db").execute("SELECT rcept_no, zip FROM doc WHERE axis='trust_a' AND status='000'")}
    hit, nodoc = {}, []
    for r in sorted(ev):
        f = cc.unzip(new[r]) if r in new else cc.old_doc(r)
        if not f:
            nodoc.append(r); continue
        k = is_renewal(text(f))
        if k:
            hit[r] = k
    clean = sorted(r for r in hit if ev[r][1] == "")
    win = [r for r in clean if ev[r][0] <= "2023-05-31"]
    out = {"rules": RULES, "neg": NEG.pattern, "roots": len(ev), "no_doc": nodoc, "clean_hits": clean, "n_clean": len(clean),
           "by_rule": {str(k): sum(1 for r in clean if hit[r] == k) for k in range(1, len(RULES) + 1)},
           "excluded_hits": sorted(r for r in hit if ev[r][1]),
           "vs_read24": {"miss": sorted(set(READ24) - set(clean)), "extra": sorted(set(clean) - set(READ24))},
           "window_to_20230531": {"clean": sum(1 for v in ev.values() if v[1] == "" and v[0] <= "2023-05-31"), "renewal": len(win), "list": win,
                                  "sha256": hashlib.sha256("\n".join(win).encode()).hexdigest()}}
    (HERE / "out_trust_renew_rule.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k not in ("rules", "clean_hits")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
