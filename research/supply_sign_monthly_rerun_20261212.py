# -*- coding: utf-8 -*-
"""수급 외국인/기관 부호 월별 표 — 다시 돌리기 (약속 P03 · 2026-12-12 · 읽기 전용 · 채택 아님).

11/8 의 두 스크립트를 **한 글자도 고치지 않고** 그대로 실행한다. 바꾸는 것은 출력 폴더 이름 하나뿐
(`out_early_rise_scan` → `out_supply_sign_20261212`) — 11/8 산출물(저장소에 올라가 있는 기준 파일)을 덮어쓰지 않으려고.
  1) `early_rise_scan_20261108.py` 를 패널 저장(`S3.to_pickle`)까지만 실행 → 새 폴더에 panel.pkl (지금까지 쌓인 stage3·가격으로 다시 만든 패널)
  2) `supply_sign_monthly_20261108.py` 를 그대로 실행 → 새 폴더에 supply_sign_monthly.csv + 표준출력
실행: python -X utf8 research/supply_sign_monthly_rerun_20261212.py > research/out_supply_sign_20261212/stdout.txt"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD, NEW = "out_early_rise_scan", "out_supply_sign_20261212"
(HERE / NEW).mkdir(exist_ok=True)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

scan = (HERE / "early_rise_scan_20261108.py").read_text(encoding="utf-8")
cut = scan.index('S3.to_pickle(OUT / "panel.pkl")') + len('S3.to_pickle(OUT / "panel.pkl")')
assert scan.count(OLD) >= 1
g1 = {"__file__": str(HERE / "early_rise_scan_20261108.py"), "__name__": "__p03_scan__"}
exec(compile(scan[:cut].replace(OLD, NEW), "early_rise_scan_20261108.py(패널까지)", "exec"), g1)
S3 = g1["S3"]
print(f"[P03] 패널 다시 만듦: 행 {len(S3):,} · run {S3.run_id.astype(str).min()}~{S3.run_id.astype(str).max()} · run 수 {S3.run_id.nunique()}")
del g1

mon = (HERE / "supply_sign_monthly_20261108.py").read_text(encoding="utf-8")
g2 = {"__file__": str(HERE / "supply_sign_monthly_20261108.py"), "__name__": "__p03_monthly__"}
exec(compile(mon.replace(OLD, NEW), "supply_sign_monthly_20261108.py", "exec"), g2)
