# -*- coding: utf-8 -*-
"""15a 뒤 '분기만' 조회에 실패한 종목이 텔레그램 결손 알림에 잡히는가 — 가짜 DB 로 notify_telegram._input_coverage_warnings 를 그대로 부른다. 네트워크·운영 DB 미접촉.
왜: 15a 는 분기 조회가 끊기면 앞 분기 대신 빈 값을 남긴다. 그런데 결손 알림은 ocf_pattern='데이터없음'(연간·현금흐름이 빈 행)만 센다.
실행: python -X utf8 s3_quarter_gap_alert.py
"""
import os, sqlite3, sys, tempfile
from pathlib import Path

ROOT = Path(os.environ.get("DQ_ROOT") or Path(__file__).resolve().parents[2]).resolve()
sys.path.insert(0, str(ROOT)); os.chdir(ROOT); sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import notify_telegram as N
import dart_backfill as B

ERR = "2027 Q1 CFS ALL: REQUEST_ERROR after 3 retries"
for lab, blank_a, blank_q in (("연간·현금흐름이 빈 종목 100", 100, 0), ("분기만 빈 종목 900", 0, 900)):
    with tempfile.TemporaryDirectory() as t:
        con = sqlite3.connect(Path(t) / "history.db")
        con.execute('CREATE TABLE stage3_final(run_id, market, ticker, name, corp_code, supply_fetched, ocf_pattern, "ocf_latest_억", dart_ocf_status, dart_annual_message, dart_q_message, dart_ocf_message)')
        for r in ("20270531", "20270601"):
            for i in range(1000):
                a, q = r == "20270601" and i < blank_a, r == "20270601" and i < blank_q
                con.execute("INSERT INTO stage3_final VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (r, "kosdaq", f"{i:06d}", f"종목{i}", f"{i + 1:08d}", 1, "데이터없음" if a else "현금창출양호", None if a else 1.0, "ok", ERR if a else "ok", ERR if q else "ok", "ok"))
        con.commit(); con.close()
        N.HERE = Path(t); B.DB = Path(t) / "history.db"
        w = [x for x in (N._input_coverage_warnings() or []) if "재무 결손" in x]
        print(f"{lab} / 1000 → 알림 {len(w)}줄 {w} · 백필 대상 {len(B.load_gaps()[1])}")
