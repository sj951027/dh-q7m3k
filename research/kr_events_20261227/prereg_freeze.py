# -*- coding: utf-8 -*-
"""prereg_freeze.py — 두 사전등록의 확정 표본을 접수번호 목록과 해시로 고정한다 (2026-12-28 밤 · 등록 때 1회)

수익률·주가 없음 · 시세 DB 를 열지 않는다 · 바깥 호출 0. 읽는 것(mode=ro): pilot_trust.db · pilot_retire.db · kr_events_pilot.db · out_trust_renew_rule.json.
쓰는 것: out_prereg_freeze.json 하나.  `--check` 면 쓰지 않고 있는 파일과 견준다(다르면 종료코드 1).
해시 = 접수번호를 오름차순으로 줄바꿈(LF)으로 이은 글의 sha256.
"""
import bisect
import datetime as dt
import hashlib
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out_prereg_freeze.json"
import prereg_counts_retire as R  # noqa: E402  (낱말·창 상수만 빌린다)


def ro(n):
    c = sqlite3.connect("file:%s?mode=ro" % (HERE / n).as_posix(), uri=True)
    c.execute("PRAGMA query_only=ON")
    return c


def sha(lst):
    return hashlib.sha256("\n".join(sorted(lst)).encode()).hexdigest()


def D(s):
    s = s.replace("-", "")
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:]))


def trust():
    c = ro("pilot_trust.db")
    ev = c.execute("SELECT root_rcept_no, subject_corp_code, event_dt, excl_reason FROM event WHERE rule_ver='trust_v1'").fetchall()
    strict = {r[0] for r in c.execute("SELECT root_rcept_no FROM event WHERE rule_ver='trust_v1_strict' AND excl_reason=''")}
    cls = {r[0]: (r[1], r[2]) for r in c.execute("SELECT rcept_no, prefix_kind, mkt_then FROM filing_class WHERE rule_ver='trust_v1'")}
    name = {r[0]: (r[1], r[2]) for r in c.execute("SELECT rcept_no, corp_name_seen, corp_cls_seen FROM filing")}
    amt = {}
    for r, s, v in c.execute("SELECT rcept_no, src, val_num FROM filing_fact WHERE field='ctr_prc' AND val_num IS NOT NULL"):
        if s == "doc" or r not in amt:
            amt[r] = v
    have = {r[0] for r in c.execute("SELECT rcept_no FROM filing_fact WHERE field='aq_wtn_div_ostk' AND val_num>0")} & \
           {r[0] for r in c.execute("SELECT rcept_no FROM filing_fact WHERE field='aq_wtn_div_ostk_rt' AND val_num>0")}
    grp = defaultdict(list)
    for r, cc, d, x in ev:
        if x in ("", "same_day_dup"):
            grp[(cc, d)].append(r)
    rule = json.loads((HERE / "out_trust_renew_rule.json").read_text(encoding="utf-8"))
    ext = set(rule["clean_hits"]); ext_all = ext | set(rule["excluded_hits"])
    win = [(r, cc, d) for r, cc, d, x in ev if x == "" and d <= "2023-05-31"]
    out_ = sorted(r for r, cc, d in win if r in ext)
    S = [(r, cc, d) for r, cc, d in win if r not in ext]
    # 연장인 대표와 같은 날 묶인 둘째 건이 연장이 아닌 새 계약인가 · 거꾸로 남긴 대표에 연장인 둘째 건이 붙었나
    mix1 = [r for r, cc, d in win if r in ext and any(o not in ext_all for o in grp[(cc, d)])]
    mix2 = [r for r, cc, d in S if any(o in ext_all for o in grp[(cc, d)])]
    k41c = {cc for r, cc, d, x in ev if x == "" and "2023-06-26" <= d <= "2026-11-10"}
    a = [e for e in S if e[2] < "2020-01-01"]; b = [e for e in S if e[2] >= "2020-01-01"]
    short = [e for e in S if sum(1 for q in S if 1 <= (D(e[2]) - D(q[2])).days <= 365) < 60]
    da = [sum(amt[o] for o in grp[(cc, d)]) for r, cc, d in S]
    bycorp = defaultdict(list)
    for r, cc, d, x in ev:
        if x == "" and r not in ext:
            bycorp[cc].append(d)
    gap = [min([(D(d) - D(p)).days for p in bycorp[cc] if p < d], default=10**6) for r, cc, d in S]
    prev_ext = Counter()
    n = lambda L: {"n": len(L), "days": len({e[2] for e in L}), "months": len({e[2][:7] for e in L})}
    shortn = lambda L: sum(1 for e in L if e not in short)
    return {"window": ["2016-01-01", "2023-05-31"], "before": len(win), "renewal_out": out_, "n_out": len(out_), "sha256_out": sha(out_),
            "main": n(S), "corps": len({e[1] for e in S}), "by_year": dict(sorted(Counter(e[2][:4] for e in S).items())),
            "out_by_year": dict(sorted(Counter(r[:4] for r in out_).items())),
            "front": n(a), "back": n(b), "mkt": Counter(cls[e[0]][1] for e in S), "prefix_attach": sum(cls[e[0]][0] == "첨부추가" for e in S),
            "strict": sum(e[0] in strict for e in S), "renewal_suspect": sum(e[0] not in strict for e in S),
            "now_delisted_E": sum(name[e[0]][1] == "E" for e in S), "rcept_no_ne_dt": sum(e[0][:8] != e[2].replace("-", "") for e in S),
            "m2020_03": sum(e[2][:7] == "2020-03" for e in S), "march_all": sum(e[2][5:7] == "03" for e in S),
            "corps_also_k41": len({e[1] for e in S} & k41c), "events_of_those": sum(e[1] in k41c for e in S),
            "prior_within_90d": sum(g <= 90 for g in gap), "prior_within_180d": sum(g <= 180 for g in gap),
            "same_day_bundles": sum(1 for r, cc, d in S if len(grp[(cc, d)]) > 1), "ext_with_new_sibling": mix1, "main_with_ext_sibling": mix2,
            "h2_short": len(short), "h2_short_last": max(e[2] for e in short), "h2_cap": len(S) - len(short), "h2_front": shortn(a), "h2_back": shortn(b),
            "amt_le20": sum(x <= 2e9 for x in da), "amt_mid": sum(2e9 < x < 5e9 for x in da), "amt_ge50": sum(x >= 5e9 for x in da),
            "shares_derivable": sum(e[0] in have for e in S),
            "main_list": sorted(e[0] for e in S), "sha256_main": sha([e[0] for e in S])}


def retire():
    P, X = ro("pilot_retire.db"), ro("kr_events_pilot.db")
    norm = lambda s: s.replace(" ", "").replace("ㆍ", "").replace("·", "")
    ev = P.execute("SELECT root_rcept_no, subject_corp_code, subject_stock_code, event_dt FROM event WHERE rule_ver='retire_r1' AND excl_reason=''").fetchall()
    pct = dict(P.execute("SELECT rcept_no, val_num FROM filing_fact WHERE field='pct_ostk' AND src='doc'"))
    nm = dict(P.execute("SELECT rcept_no, corp_name_seen FROM filing"))
    same = set()
    for cc, d, t in X.execute("SELECT corp_code, rcept_dt, report_nm FROM filing_index WHERE pblntf_ty='B'"):
        t = norm(t)
        if (not t.startswith("[") or t.startswith("[첨부추가]")) and any(k in t for k in R.K41_KW):      # §2-4 의 고정 정의(맨제목 + 지금 [첨부추가])
            same.add((cc, d))
    cnt = X.execute("SELECT rcept_dt, count(*) FROM filing_index WHERE pblntf_ty='I' GROUP BY 1").fetchall()
    cal = sorted(d for d, n in cnt if D(d).weekday() < 5 and n >= R.MIN_I)
    T = {r: bisect.bisect_left(cal, d.replace("-", "")) for r, cc, code, d in ev}
    keep, last = set(), {}
    for r, cc, code, d in sorted(ev, key=lambda e: (T[e[0]], e[0])):
        if cc not in last or T[r] > last[cc] + 1 + R.GAP:
            keep.add(r); last[cc] = T[r]
    M = [e for e in ev if e[3] <= "2025-12-31"]
    solo = [e for e in M if (e[1], e[3].replace("-", "")) not in same]
    flo = [e for e in solo if pct[e[0]] >= R.FLOOR]
    gapd = [e for e in flo if e[0] in keep]
    fin = lambda e: e[2] in R.FIN_TICKERS or any((k in nm[e[0]].upper()) if k in ("SPAC", "REIT") else (k in nm[e[0]]) for k in R.FIN_KW)
    main_ = [e for e in gapd if not fin(e)]
    allf = [e for e in M if pct[e[0]] >= R.FLOOR and e[0] in keep and not fin(e)]
    return {"window": ["2016-01-01", "2025-12-31"], "funnel": {"clean": len(M), "solo": len(solo), "floor": len(flo), "gap40": len(gapd), "main": len(main_)},
            "main": {"n": len(main_), "days": len({T[e[0]] for e in main_}), "corps": len({e[1] for e in main_})},
            "by_year": dict(sorted(Counter(e[3][:4] for e in main_).items())), "with_companions": len(allf),
            "main_list": sorted(e[0] for e in main_), "sha256_main": sha([e[0] for e in main_]),
            "sha256_floor": sha([e[0] for e in flo]),
            "broken5_in_main": [e[0] for e in main_ if e[2] in ("084440", "052670", "036220", "101970", "198940")]}


def main():
    res = {"made": "2026-12-28", "note": "시세 결합 전 · 수익률 없음 · 간격은 대리 달력", "trust": trust(), "retire": retire()}
    txt = json.dumps(res, ensure_ascii=False, indent=1)
    if "--check" in sys.argv:
        same = OUT.read_text(encoding="utf-8") == txt
        print("같음" if same else "다름"); return 0 if same else 1
    OUT.write_text(txt, encoding="utf-8", newline="\n")
    print(json.dumps({k: {a: b for a, b in v.items() if a not in ("main_list", "renewal_out")} if isinstance(v, dict) else v for k, v in res.items()}, ensure_ascii=False, indent=0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
