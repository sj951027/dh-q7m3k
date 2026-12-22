# -*- coding: utf-8 -*-
"""읽기 전용 — stage3_final 에 저장된 '영업이익으로 읽은 계정'의 분포와 캐시 모양."""
import sqlite3, os, json, glob, collections
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
h = sqlite3.connect(f"file:{os.path.join(ROOT, 'history.db')}?mode=ro", uri=True)
print("== annual_op_account_id (행 · 종목 · 첫 run · 끝 run)")
for r in h.execute("select annual_op_account_id, count(*), count(distinct ticker), min(run_id), max(run_id) from stage3_final group by 1 order by 2 desc"):
    print("  ", r)
print("== q_op_account_id")
for r in h.execute("select q_op_account_id, count(*), count(distinct ticker), min(run_id), max(run_id) from stage3_final group by 1 order by 2 desc"):
    print("  ", r)
print("== 표준계정 미사용/없는 id 의 계정 이름(연간)")
for r in h.execute("select annual_op_account_id, annual_op_account_nm, count(*), count(distinct ticker) from stage3_final where annual_op_account_id is null or annual_op_account_id not like '%Operating%' group by 1,2 order by 3 desc limit 40"):
    print("  ", r)
print("== 같은 것(분기)")
for r in h.execute("select q_op_account_id, q_op_account_nm, count(*), count(distinct ticker) from stage3_final where q_op_account_id is null or q_op_account_id not like '%Operating%' group by 1,2 order by 3 desc limit 40"):
    print("  ", r)
print("== annual_year · q_period 분포")
print(h.execute("select annual_year, count(*), min(run_id), max(run_id) from stage3_final group by 1").fetchall())
print(h.execute("select q_period, q_source_api, count(*), min(run_id), max(run_id) from stage3_final group by 1,2 order by 4").fetchall())

# 캐시 모양
d = os.path.join(ROOT, "dart_cache", "fin")
cnt = collections.Counter(); ex = {}
for f in glob.glob(os.path.join(d, "*.json")):
    try:
        j = json.load(open(f, encoding="utf-8"))
    except Exception:
        cnt["ERR"] += 1; continue
    k = j["k"]; parts = dict(p.split("=", 1) for p in k.split("||")[1:] if "=" in p)
    api = k.split("||")[0].rsplit("/", 1)[-1]
    v = j["v"]
    st = v[1] if isinstance(v, list) and len(v) > 1 else "?"
    key = (api, parts.get("bsns_year"), parts.get("reprt_code"), parts.get("fs_div"), str(st))
    cnt[key] += 1
    ex.setdefault(key, (k, type(v).__name__, [type(x).__name__ for x in v] if isinstance(v, list) else None))
print("== 캐시(api, 연도, 보고서, fs, 상태) 개수")
for k, n in sorted(cnt.items(), key=lambda x: str(x)):
    print("  ", k, n)
k0 = next(iter(ex.values())); print("예:", k0)
