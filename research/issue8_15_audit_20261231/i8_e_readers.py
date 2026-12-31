# -*- coding: utf-8 -*-
"""E. 영업이익을 읽는 다른 자리와 새 규칙이 어긋나는가 — 모든 응답에서 고른 줄을 견준다. 읽기 전용.
  earnings_incr.op_item(실적 배지·earnings.db) ↔ stage3 새 규칙. earnings_flag.rebuild_from_research 안의 op_item 은 함수 안에 있어 못 부른다 → 원문이 earnings_incr 의 것과 글자까지 같은지 본다.
끝에: 분기 칸이 오독으로 표시되지 않았지만 앞선 보고서에서 영업외손익이 잡혔던 행(고치면 보고서가 바뀔 수 있다)."""
import collections, datetime as dt, inspect, re, sys
import pandas as pd
from i8_common import *
import earnings_incr as EI
import earnings_flag as EF

part = sys.argv[1]
if part in ("cache", "new", "old"):
    it = {"cache": cache_responses, "new": hist_responses, "old": lambda: hist_responses(HIST_OLD)}[part](); K, X = collections.Counter(), []
    for api, corp, y, per, fs, items in it:
        if api != "ALL": continue                      # 실적 배지는 전체 재무제표 API 만 쓴다
        a, b = find(items, id_exact), EI.op_item(items); non = bool(b and b.get("account_id") == NON); K["응답"] += 1; K["배지 쪽이 영업외손익을 집음"] += non
        k = "같은 줄" if a is b else "배지 쪽만 못 찾음" if b is None else "stage3 만 못 찾음" if a is None else "다른 줄"
        K[k] += 1
        if a is not b: X.append(dict(종류=k, corp_code=corp, 연도=y, 기간=per, 표=fs, stage3_id=(a or {}).get("account_id"), stage3_이름=(a or {}).get("account_nm"), 배지_id=(b or {}).get("account_id"), 배지_이름=(b or {}).get("account_nm")))
    x = pd.DataFrame(X); x.to_csv(OUT / f"e_readers_{part}.csv", index=False, encoding="utf-8-sig"); print(f"[{part}]", dict(K), "· 회사", x.corp_code.nunique() if len(x) else 0)
    if len(x): print(x.groupby(["종류", "stage3_id", "stage3_이름", "배지_이름"], dropna=False).agg(응답=("corp_code", "size"), 회사=("corp_code", "nunique")).to_string())
else:
    norm = lambda t: re.sub(r"\s+", " ", re.sub(r'"""[\s\S]*?"""', "", t)).strip(); a = inspect.getsource(EI.op_item); f = inspect.getsource(EF.rebuild_from_research); b = f[f.index("    def op_item"):f.index("    con = sqlite3")]
    print("earnings_flag 안의 op_item 과 earnings_incr.op_item 이 같은 코드:", norm(a) == norm(b))
    bad = {(c, y, p) for api, c, y, p, f, it in [*cache_responses(), *hist_responses()] if api == "ALL" and p != "Y" and (find(it, id_old) or {}).get("account_id") == NON}
    a = pd.read_sql("SELECT run_id, ticker, name, corp_code, q_period, dart_q_status st, q_op_account_id q FROM stage3_final WHERE COALESCE(q_op_account_id,'')<>'" + NON + "'", history()); memo = {}
    def ahead(ym, c, q):
        if (ym, c, q) not in memo:
            tr = [f"{y} {p}" for y, p in S3.build_quarterly_attempts(dt.datetime(int(ym[:4]), int(ym[4:]), 15))]; t = tr[:tr.index(q)] if q in tr else tr
            memo[ym, c, q] = ",".join(x for x in t if (str(c).split(".")[0].zfill(8), int(x.split()[0]), x.split()[1]) in bad)
        return memo[ym, c, q]
    a["앞선"] = [ahead(r[:6], c, q) for r, c, q in zip(a.run_id, a.corp_code, a.q_period.fillna("-"))]; h = a[a.앞선.ne("")]
    print(f"분기 칸이 오독으로 표시되지 않은 {len(a):,}행 중 앞선 보고서에서 영업외손익이 잡혔던 행 {len(h)} · {h.ticker.nunique()}종목"); print(h.assign(q_period=h.q_period.fillna("(없음)")).groupby(["ticker", "name", "q_period", "앞선", "st"]).run_id.agg(["size", "min", "max"]).to_string())
