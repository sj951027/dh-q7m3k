# -*- coding: utf-8 -*-
"""verify_insider_idx.py — 색인(filing_index)만 읽는다(mode=ro). DART 호출 없음."""
import sqlite3, re, json
from pathlib import Path
from collections import Counter
HERE = Path(__file__).resolve().parent
con = sqlite3.connect("file:%s?mode=ro" % (HERE / "kr_events_pilot.db").as_posix(), uri=True)
print("scan_done cols", [r[1] for r in con.execute("pragma table_info(scan_done)")])
rows = con.execute("select * from scan_done where pblntf_ty='D' order by 2").fetchall()
print("D scan_done n", len(rows), "first", rows[:2], "last", rows[-2:])
months = sorted(str(r[1])[:6] for r in rows)
print("D months by year", dict(sorted(Counter(m[:4] for m in months).items())))
# 제목 분포 (D 전체)
tc = Counter()
yc = Counter(); ycorr = Counter(); ycls = Counter()
for nm, dt, cls in con.execute("select report_nm, rcept_dt, corp_cls from filing_index where pblntf_ty='D'"):
    t = re.sub(r"\s+", "", nm or "")
    tc[t] += 1
    if "임원" in t and "소유상황보고서" in t:
        yc[dt[:4]] += 1
        if "정정" in t or t.startswith("["):
            ycorr[dt[:4]] += 1
        ycls[cls] += 1
print("D 제목 종류", len(tc))
for t, n in tc.most_common(30):
    print("  ", n, t)
print("D002 연도", dict(sorted(yc.items())), "합", sum(yc.values()))
print("D002 정정 연도", dict(sorted(ycorr.items())), "합", sum(ycorr.values()))
print("D002 cls", dict(ycls))
# 2026 회사 쏠림
top = con.execute("""select corp_name, count(*) c from filing_index where pblntf_ty='D' and report_nm like '%소유상황보고서%'
 and rcept_dt between '20260101' and '20261231' group by corp_code order by c desc limit 8""").fetchall()
print("2026 top", top)
top = con.execute("""select corp_name, count(*) c from filing_index where pblntf_ty='D' and report_nm like '%소유상황보고서%'
 and rcept_dt between '20250101' and '20251231' group by corp_code order by c desc limit 8""").fetchall()
print("2025 top", top)
# 실측자 표의 회사 색인 대조
for nm, code in [("삼성전자", "00126380"), ("현대자동차", "00164742"), ("제넨바이오", "00408956"), ("한진해운", "00790501"), ("국보디자인", "00253985"), ("리노공업", "00369657")]:
    n = con.execute("select count(*) from filing_index where pblntf_ty='D' and corp_code=? and report_nm like '%소유상황보고서%' and rcept_dt<='20241229'", (code,)).fetchone()[0]
    print(nm, "D002 ~20241229:", n)
# 같은 회사-같은 날 묶음
n_doc, n_cd = con.execute("select count(*), count(distinct corp_code||rcept_dt) from filing_index where pblntf_ty='D' and report_nm like '%소유상황보고서%'").fetchone()
print("문서", n_doc, "회사-날", n_cd)
# 거래계획
print("거래계획", con.execute("select substr(rcept_dt,1,4), count(*) from filing_index where pblntf_ty='D' and report_nm like '%거래계획%' group by 1").fetchall(),
      con.execute("select min(rcept_dt) from filing_index where pblntf_ty='D' and report_nm like '%거래계획%'").fetchone())
# 접수일 요일/월말 쏠림
print("D001 연도", con.execute("select substr(rcept_dt,1,4), count(*) from filing_index where pblntf_ty='D' and report_nm like '%대량보유%' group by 1").fetchall())
