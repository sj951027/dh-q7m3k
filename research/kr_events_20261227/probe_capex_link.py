# -*- coding: utf-8 -*-
"""probe_capex_link.py — 정정 공시 표본의 '정정관련 공시서류제출일'로 원공시를 색인에서 찾을 수 있는지(호출 0).
out_probe_capex.json 의 sample_rows(정정 30건)를 읽어 out_probe_capex_link.json 에 쓴다."""
import json, sqlite3, collections
from pathlib import Path
HERE = Path(__file__).resolve().parent
r = json.loads((HERE / "out_probe_capex.json").read_text(encoding="utf-8"))
con = sqlite3.connect("file:%s?mode=ro" % (HERE / "kr_events_pilot.db").as_posix(), uri=True)
res = collections.Counter(); detail = []
for x in r["sample_rows"]:
    if x["label"] != "corr":
        continue
    cc = con.execute("select corp_code from filing_index where rcept_no=?", (x["rcept_no"],)).fetchone()[0]
    d = (x.get("corr_orig_date") or "").replace("-", "")
    rows = con.execute("select rcept_no, report_nm, rcept_dt from filing_index where corp_code=? and rcept_dt=? and "
                       "replace(report_nm,' ','') like '%시설투자%'", (cc, d)).fetchall()
    orig = [w for w in rows if not w[1].strip().startswith("[")]
    if d < "20160101":
        k = "원공시가 2016 이전(색인 밖)"
    elif len(orig) == 1:
        k = "원공시 1건 정확히 찾음"
    elif len(orig) > 1:
        k = "같은 날 원공시 여러 건(본문 대조 필요)"
    elif rows:
        k = "그 날짜엔 정정만 있음(제출일 칸이 직전 정정을 가리킴)"
    else:
        k = "그 날짜에 없음"
    res[k] += 1
    detail.append(dict(rcept_no=x["rcept_no"], corp=x["corp_name"], dt=x["dt"], orig_date=d, result=k, n_rows=len(rows)))
out = dict(n=sum(res.values()), result=dict(res), detail=detail)
(HERE / "out_probe_capex_link.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(dict(n=out["n"], result=out["result"]), ensure_ascii=False, indent=1))
for d in detail:
    if "정확히" not in d["result"]:
        print(d)
