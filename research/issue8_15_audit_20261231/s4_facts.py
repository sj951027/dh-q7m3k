# -*- coding: utf-8 -*-
"""새해 보완안(15a2)의 근거 셋 — 읽기 전용 · 네트워크 없음.
① 사업보고서는 언제 처음 나오나(12월 결산) → '1~2월에는 없는 것이 정상'이 맞나   ② 12월 결산이 아닌 회사(1월에 작년 보고서가 이미 있을 수 있다)가 몇인가
③ 운영의 '자료 없음'(013) 캐시 유효기간이 실제로 며칠인가(코드 기본 12시간)
실행: python -X utf8 s4_facts.py
"""
import collections, json, os, re, sqlite3, sys, time
from pathlib import Path

ROOT = Path(os.environ.get("DQ_ROOT") or Path(__file__).resolve().parents[2]); sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ro = lambda p: sqlite3.connect(f"file:{Path(p).resolve().as_posix()}?mode=ro", uri=True)
first = {}
for f in ("dart_hist_2016_2022.db", "dart_hist.db"):
    for corp, nm, dt in ro(ROOT / "research" / "dart_history" / f).execute("SELECT corp_code, report_nm, rcept_dt FROM filings WHERE kind='A001'"):
        m = re.search(r"사업보고서.*\((\d{4})\.(\d\d)\)", nm)
        if m: k = (corp, int(m[1]), int(m[2])); first[k] = min(dt, first.get(k, "9"))
print("① 12월 결산 회사의 사업보고서 첫 접수일(그 이듬해 안에 낸 것)")
for y in range(2020, 2026):
    d = [v[4:] for (c, yy, m), v in first.items() if yy == y and m == 12 and v[:4] == str(y + 1)]
    print(f"   {y}년 사업보고서 {len(d)}곳 · 3/1 전 {sum(x < '0301' for x in d)} · 3/10 까지 {sum(x <= '0310' for x in d)} · 3/20 까지 {sum(x <= '0320' for x in d)} · 3/31 까지 {sum(x <= '0331' for x in d)}")
last = {}
for (c, y, m) in sorted(first, key=lambda k: k[1:]): last[c] = m
h = ro(ROOT / "history.db"); RUN = h.execute("SELECT MAX(run_id) FROM stage3_final").fetchone()[0]
cc = lambda q, a=(): {str(x).split(".")[0].zfill(8) for x, in h.execute(q, a) if x}
allc, now = cc("SELECT DISTINCT corp_code FROM stage3_final"), cc("SELECT corp_code FROM stage3_final WHERE run_id=?", (RUN,))
non = {c for c, m in last.items() if m != 12}
print(f"② 결산월이 12월이 아닌 회사: 지금까지 목록에 든 {len(allc)}곳 중 {len(allc & non)} · {RUN} {len(now)}곳 중 {len(now & non)} · 결산월 모름 {len(allc - set(last))}")
end = time.mktime(time.strptime(str(RUN) + "2359", "%Y%m%d%H%M")); n = collections.Counter()
for p in (ROOT / "dart_cache" / "fin").glob("*.json"):
    x = json.load(open(p, encoding="utf-8"))
    if x["v"][1] == "013" and x["k"].split("corp_code=")[1][:8] in now and x["ts"] < end and "bsns_year=2026" in x["k"] or (x["v"][1] == "013" and x["k"].split("corp_code=")[1][:8] in now and "bsns_year=2025||" in x["k"] and "11011" in x["k"]):
        n[time.strftime("%m/%d", time.localtime(x["ts"]))] += 1
print(f"③ {RUN} 배치의 회사가 그날 꼭 봐야 하는 '자료 없음' 답(2026 분기 · 2025 사업보고서)의 받은 날:", dict(sorted(n.items())), "→ 그 배치 날짜가 아닌 것은 24시간이 넘은 답을 그대로 쓴 것(유효기간 12시간이면 0 이어야 한다)")
