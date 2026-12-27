# -*- coding: utf-8 -*-
"""probe_lockup_idx.py — filing_index(읽기 전용)에서 보호예수 관련 제목을 연도별로 센다. DART 호출 0."""
import json, re, sqlite3, sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
con = sqlite3.connect("file:%s?mode=ro" % (HERE / "kr_events_pilot.db").as_posix(), uri=True)
out = {}
out["scan_done"] = [list(r) for r in con.execute(
    "select pblntf_ty, min(bgn), max(bgn), count(*) from scan_done group by 1")]
out["index_rows"] = [list(r) for r in con.execute(
    "select pblntf_ty, substr(rcept_dt,1,4), count(*) from filing_index group by 1,2 order by 1,2")]
KW = ["의무보유", "보호예수", "매각제한", "보호 예수", "계속보유", "락업", "예탁", "반환", "최대주주등소유주식"]
by = defaultdict(Counter)
titles = defaultdict(Counter)
for ty, nm, dt in con.execute("select pblntf_ty, report_nm, rcept_dt from filing_index"):
    for k in KW:
        if k in nm:
            by[k][(ty, dt[:4])] += 1
            base = re.sub(r"\s+", "", re.sub(r"^\[[^\]]*\]", "", nm.strip()))
            titles[k][(ty, base)] += 1
out["kw_year"] = {k: {"%s_%s" % a: n for a, n in sorted(v.items())} for k, v in by.items()}
out["kw_titles"] = {k: [["%s|%s" % a, n] for a, n in v.most_common(25)] for k, v in titles.items()}
# 상장 관련 제목(증권신고서는 C 라 색인에 없음 — 참고로 I 의 신규상장 관련 제목만)
c = Counter()
for ty, nm, dt in con.execute("select pblntf_ty, report_nm, rcept_dt from filing_index where report_nm like '%상장%'"):
    c[(ty, re.sub(r"\s+", "", re.sub(r"^\[[^\]]*\]", "", nm.strip())))] += 1
out["listing_titles_top"] = [["%s|%s" % a, n] for a, n in c.most_common(30)]
(HERE / "out_probe_lockup_idx.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=1)[:9000])
