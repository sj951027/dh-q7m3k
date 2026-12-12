# -*- coding: utf-8 -*-
"""research/lib/verdict_util.py 의 결손일 표·'하루 뺀 값' 인자 (2026-12-12 · 약속 P23 · 절차서 3-1).
  A. parse_drop — 쉼표 목록 · 중복 제거 · 날짜순 · 8자리 숫자가 아니면 오류
  B. missing_in / missing_note — 트랙마다 다른 결손일(large 의 8/24 는 결손일이 아니다) · 창 안에 없으면 알림 없음
  C. v3 보관 파일과 맞춰 보기 — v3_archive 에서 value_source 가 (있는 시장 모두) 전부 UNAVAILABLE_OFFLINE 인 날이
     MISSING_DAYS 의 'v3' 에 다 있어야 한다. 새 결손일이 생겼는데 표에 안 적으면 여기서 걸린다. 보관 폴더가 없으면 건너뛴다.
`python tests/test_verdict_util.py`"""
import csv, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "research"))
from lib.verdict_util import MISSING_DAYS, missing_in, missing_note, parse_drop

n = 0


def ok(cond, msg):
    global n
    assert cond, msg
    n += 1


# A
ok(parse_drop(None) == [] and parse_drop("") == [], "빈 인자")
ok(parse_drop("20261123") == ["20261123"], "한 날")
ok(parse_drop(" 20261123 ,20260824,20261123 ") == ["20260824", "20261123"], "중복 제거·날짜순·공백")
for bad in ("2026-11-23", "1123", "20261123;20260824", "abcdefgh"):
    try:
        parse_drop(bad); raise AssertionError(f"오류가 나야 한다: {bad}")
    except ValueError:
        n += 1

# B
runs = ["20260821", "20260824", "20261120", "20261123", "20261124"]
ok([d for d, _ in missing_in("v3", runs)] == ["20260824", "20261123"], "v3 두 날")
ok([d for d, _ in missing_in("lowvol", runs)] == ["20260824", "20261123"], "lowvol 두 날")
ok([d for d, _ in missing_in("large", runs)] == ["20261123"], "large 는 11/23 만(8/24 는 그날 밤 정상 적재)")
ok(missing_in("v3", ["20261120", "20261124"]) == [], "창 안에 없으면 빈 목록")
ok(missing_in("v3", [20261123]) != [], "숫자 run_id 도 받는다")
ok(missing_note("v3", ["20261124"]) is None, "없으면 알림 없음")
note = missing_note("lowvol", runs)
ok(note is not None and "20261123" in note and "--drop 20260824,20261123" in note and "3-1" in note and "ROE" in note, "알림 문구")
ok("가치 점수" in missing_note("v3", ["20261123"]) and "ROE" not in missing_note("v3", ["20261123"]), "v3 각주는 가치 점수 — ROE 로 옮겨 적지 않는다")
ok(all(len(d) == 8 and d.isdigit() for d in MISSING_DAYS), "표의 날짜 형식")

# C
arch = REPO / "v3_archive"
if not arch.exists():
    print("SKIP C: v3_archive 없음")
else:
    by_run = {}
    for p in sorted(arch.glob("v3_*_*.csv")):
        parts = p.stem.split("_")
        if len(parts) != 3 or not (len(parts[2]) == 8 and parts[2].isdigit()):
            continue
        with open(p, encoding="utf-8-sig", newline="") as f:
            rd = csv.DictReader(f)
            if "value_source" not in (rd.fieldnames or []):
                continue
            vals = [r.get("value_source") for r in rd]
        if vals:
            by_run.setdefault(parts[2], []).append(all(v == "UNAVAILABLE_OFFLINE" for v in vals))
    found = sorted(r for r, flags in by_run.items() if flags and all(flags))
    table = sorted(d for d, why in MISSING_DAYS.items() if "v3" in why)
    ok(set(found) <= set(table), f"보관 파일에서 찾은 결손일이 표에 없다: {sorted(set(found) - set(table))} — MISSING_DAYS 에 적고 절차서 3-1 을 본다")
    ok(set(table) <= set(found) or not by_run, f"표에 있는데 보관 파일로는 결손이 아닌 날: {sorted(set(table) - set(found))}")
    print(f"  C: 보관 파일 {len(by_run)} run · 결손일 {found}")

print(f"OK test_verdict_util: {n}항목")
