# -*- coding: utf-8 -*-
"""trust_renew_scan.py — '체결' 제목인데 스스로 연장이라고 적은 신탁 사건 후보 (호출 0 · 수익률 없음 · 2026-12-28)

main_parsed.db(collect_main_check.py 산출) + pilot_trust.db(읽기 전용) → out_trust_renew.json
strong = '이 계약이 연장'이라고 읽히는 문장 꼴(후보) · weak = 연장·만기 낱말만 있음(대개 다른 계약 얘기) — 최종 분류는 글을 읽어서 한다.
"""
import json
import re
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
STRONG = re.compile(r"연장에\s*관한|연장(?:을|를)?\s*(?:하는|한)\s*(?:내용|사항|건|것)|연장\s*(?:건|계약)(?:임|입니다|에\s*해당)|"
                    r"기간(?:을)?\s*(?:만료|만기)에\s*따른\s*(?:재)?(?:연장|계약|체결)|재계약|재체결|갱신|"
                    r"(?:추가|재)\s*연장하|연장\s*및|연장\s*체결|연장(?:을|를)?\s*(?:위|목적|결정)|만기\s*연장|기간\s*연장")
NEG = re.compile(r"신규\s*계약|신규계약|별개|별도의?\s*(?:계약|건)|연장(?:계약)?과는|연장이?\s*아|연장내역은\s*없")


def ro(n):
    return sqlite3.connect("file:%s?mode=ro" % (HERE / n).as_posix(), uri=True)


def main():
    t = ro("pilot_trust.db")
    ev = {r[0]: r[1:] for r in t.execute("SELECT root_rcept_no, event_dt, subject_stock_code FROM event WHERE rule_ver='trust_v1' AND excl_reason=''")}
    strict = {r[0] for r in t.execute("SELECT root_rcept_no FROM event WHERE rule_ver='trust_v1_strict' AND excl_reason=''")}
    out = {"clean": len(ev), "with_doc": 0, "any_word": 0, "strong": [], "weak": []}
    for r, js in ro("main_parsed.db").execute("SELECT rcept_no, js FROM parsed WHERE axis='trust_a' ORDER BY 1"):
        if r not in ev:
            continue
        o = json.loads(js)
        out["with_doc"] += 1
        pp = o.get("ctr_pp") or ""
        s = o["renew"]
        if not s:
            continue
        out["any_word"] += 1
        hit = bool(re.search(r"연장|만기|재계약", pp)) or any(STRONG.search(x) for x in s)
        out["strong" if hit else "weak"].append(dict(rcept_no=r, dt=ev[r][0], code=ev[r][1], in_strict=r in strict,
                                                     neg=any(NEG.search(x) for x in s), bgn=o.get("ctr_pd_bgd"), end=o.get("ctr_pd_edd"),
                                                     purpose=pp[:120], ctx=s))
    (HERE / "out_trust_renew.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: (len(v) if isinstance(v, list) else v) for k, v in out.items()})


if __name__ == "__main__":
    main()
