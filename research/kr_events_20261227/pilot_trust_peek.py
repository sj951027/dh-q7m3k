# -*- coding: utf-8 -*-
"""pilot_trust_peek.py — 받은 구조화 응답을 색인과 맞대 보는 탐색(호출 0)."""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pilot_trust as P

con, ev = P.load_index()
ms = P.main_set(ev)
print("신탁 제목 전체", len(ev), "본체(B)", len(ms), Counter(e["kind"] for e in ms))
print("본체 밖:", Counter((e["ty"], e["body"], e["kind"]) for e in ev if e not in ms).most_common(20))
ccs = sorted({e["corp_code"] for e in ms})
rows = P.api_rows_all(ccs)
none_cc = [cc for cc in ccs if not rows.get(cc)]
print("013 회사", len(none_cc))
by_cc = defaultdict(list)
for e in ms:
    by_cc[e["corp_code"]].append(e)
print(" 013 회사의 색인 줄:", Counter((e["kind"], e["rcept_dt"][:4], e["corp_cls"]) for cc in none_cc for e in by_cc[cc]).most_common(40))
api_rno = {}
for cc, lst in rows.items():
    for r in lst:
        api_rno[str(r["rcept_no"])] = r
idx = {e["rcept_no"]: e for e in ev}
print("API 행", len(api_rno), "색인에 있음", sum(1 for r in api_rno if r in idx),
      "없음(연도):", Counter(r[:4] for r in api_rno if r not in idx).most_common())
print("API 행의 색인 종류:", Counter((idx[r]["ty"], idx[r]["kind"]) for r in api_rno if r in idx))
print("색인 종류별 API 에 있는 비율:")
for k in ("orig", "기재정정", "첨부정정", "첨부추가", "연장결정"):
    lst = [e for e in ms if e["kind"] == k]
    print("  ", k, len(lst), sum(1 for e in lst if e["rcept_no"] in api_rno))
origs = [e for e in ms if e["kind"] == "orig"]
eat = [e for e in origs if e["rcept_no"] not in api_rno]
print("먹힌 원공시", len(eat), "그중 013 회사", sum(1 for e in eat if e["corp_code"] in none_cc))
y = Counter(e["rcept_dt"][:4] for e in origs)
ye = Counter(e["rcept_dt"][:4] for e in eat)
for k in sorted(y):
    print("  ", k, y[k], ye[k], "%.0f%%" % (100 * ye[k] / y[k]))
# 회사별: 먹힌 원공시 수 vs API 의 원공시가 아닌 행 수
diff = Counter()
for cc in ccs:
    ne = sum(1 for e in by_cc[cc] if e["kind"] == "orig" and e["rcept_no"] not in api_rno)
    nt = sum(1 for r in rows.get(cc, []) if str(r["rcept_no"]) in idx and idx[str(r["rcept_no"])]["kind"] != "orig")
    diff[(min(ne, 4), min(nt, 4))] += 1
print("회사별 (먹힌 원공시 수, API 의 비원공시 행 수):", sorted(diff.items()))
# 먹힌 원공시 뒤에 같은 회사 비원공시가 있는가
unexpl = 0
for e in eat:
    later = [x for x in by_cc[e["corp_code"]] if x["kind"] != "orig" and x["rcept_no"] > e["rcept_no"]]
    if not later:
        unexpl += 1
        if unexpl <= 10:
            print("   설명 안 됨:", e["rcept_no"], e["corp_name"], e["corp_cls"])
print("먹혔는데 뒤에 정정·연장이 없는 원공시", unexpl)
# 시장: 같은 회사의 거래소공시(I) rm
n_i = 0
mk = Counter()
for e in origs[:0]:
    pass
cur = con.cursor()
for e in origs:
    r = cur.execute("SELECT rm, rcept_dt FROM filing_index WHERE corp_code=? AND pblntf_ty='I' AND rcept_dt<=? ORDER BY rcept_dt DESC LIMIT 1",
                    (e["corp_code"], e["rcept_dt"])).fetchone()
    if r:
        mk["앞:" + (r[0] or "")[:1]] += 1
    else:
        r = cur.execute("SELECT rm, rcept_dt FROM filing_index WHERE corp_code=? AND pblntf_ty='I' AND rcept_dt>? ORDER BY rcept_dt LIMIT 1",
                        (e["corp_code"], e["rcept_dt"])).fetchone()
        mk["뒤:" + ((r[0] or "")[:1] if r else "없음")] += 1
print("원공시의 그때 시장(가까운 거래소공시 rm):", mk)
print("corp_cls 값:", Counter(e["corp_cls"] for e in ev), "stock_code 빈 것", sum(1 for e in ev if not e["stock_code"]))
