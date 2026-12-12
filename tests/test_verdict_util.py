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
from lib.verdict_util import LATE_DAYS, BEFORE_FIX, late_in, late_note, swap_scores   # [2026-12-12 P32]

n = 0


def ok(cond, msg):
    global n
    assert cond, msg
    n += 1


# A
ok(parse_drop(None) == [] and parse_drop("") == [], "빈 인자")
ok(parse_drop("20261123") == ["20261123"], "한 날")
ok(parse_drop(" 20261123 ,20260824,20261123 ") == ["20260824", "20261123"], "중복 제거·날짜순·공백")
for bad in ("2026-11-23", "1123", "20261123;20260824", "abcdefgh", "20261399", "20260230"):   # 달력에 없는 날짜도 막는다(P32)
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

# B-2 [2026-12-12 P32] 사후 적재일(결손일과 다른 표) · 고치기 전 사본으로 바꿔 끼우기
import pandas as pd
ok([d for d, _ in late_in("v3", runs + ["20261204"])] == ["20261204"], "v3 사후 적재일은 12/04")
ok([d for d, _ in late_in("large", ["20261204", "20261123"])] == ["20261204"], "large 사후 적재일은 12/04(11/23 은 결손일 표)")
ok([d for d, _ in late_in("lowvol", ["20261202", "20261204"])] == ["20261202"], "lowvol 은 12/02 만(D56 — D58 과 무관)")
ok(late_note("v3", ["20261203"]) is None and "3-2" in late_note("v3", ["20261204"]), "알림은 창 안에 있을 때만 · 절차서 3-2 를 가리킨다")
ok(not (set(LATE_DAYS) & set(MISSING_DAYS)), "한 날짜가 두 표에 같이 있지 않다(결손일 ≠ 사후 적재일)")
ok(all((REPO / p).exists() for t in BEFORE_FIX.values() for p in t.values()), "고치기 전 사본 파일이 저장소에 있다")
_S = pd.DataFrame([("20261203", "kospi", "000001", "v32a", 1.0), ("20261204", "kospi", "000001", "v32a", 2.0), ("20261204", "kospi", "000001", "v30", 3.0),
                   ("20261204", "kospi", "000002", "vXX", 9.0), ("20261205", "kospi", "000001", "v30", 4.0)], columns=["run_id", "market", "ticker", "model_id", "score"])
_A = pd.DataFrame([("20261204", "kospi", "000009", "v32a", 20.0), ("20261204", "kospi", "000009", "v30", 30.0), ("20261203", "kospi", "000009", "v30", 99.0)],
                  columns=["run_id", "market", "ticker", "model_id", "score"])
_W = swap_scores(_S, _A, "20261204", ("v32a", "v30"))
_key = lambda d: sorted(map(tuple, d[["run_id", "ticker", "model_id", "score"]].to_numpy().tolist()))
ok(_key(_W) == sorted([("20261203", "000001", "v32a", 1.0), ("20261204", "000009", "v32a", 20.0), ("20261204", "000009", "v30", 30.0),
                       ("20261204", "000002", "vXX", 9.0), ("20261205", "000001", "v30", 4.0)]),
   "그 run 의 두 모델 행만 사본으로 바뀐다(다른 run·다른 모델·사본의 다른 날짜 행은 그대로)")
ok(len(_S) == 5 and float(_S.score.sum()) == 19.0, "원본 표는 바뀌지 않는다")
try:
    swap_scores(_S, _A[_A.model_id == "v30"], "20261204", ("v32a", "v30")); raise AssertionError("한 모델 행만 있는 사본은 막아야 한다")
except ValueError:
    n += 1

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
