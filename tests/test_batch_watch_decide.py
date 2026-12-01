# -*- coding: utf-8 -*-
"""배치 밖 미실행 감지의 판단 규칙(2026-12-01) — 날짜 계산만, 네트워크·DB·git 미접촉.

사건: GitHub 예약이 늘 6시간 반~14시간 늦게 돈다(최근 12번 실측).
  · 12/01 13:47 에 돈 11/30 감시가 "12/01 배치 미실행"이라는 가짜 경고를 보냈다(옛 규칙: 지금부터 14시간 안).
  · 금요일 감시는 토요일 아침에 돌아 '주말이라 건너뜀'으로 끝났다(11/20 · 11/27) — 금요일 배치를 안 봤다.
계약:
  A. 실제로 돌았던 시각들에서 — 배치가 정상이었으면 정상, 날짜는 그 배치의 날짜.
  B. 언제 돌든 답이 같다: 그날 23:00 부터 다음 평일 23:00 직전까지 같은 날을 본다.
  C. 금요일 배치를 토·일·월 낮에 돌아도 본다. 안 돌았으면 미실행.
  D. skip_dates 에 적은 날은 건너뛴다. 자동 push 가 한 번도 없으면 미실행.
  E. 다음 날 아침 다시 돌린 것도 그날 배치로 친다. 전날 push 로는 통과하지 못한다.
  F. 감시 파일이 이 스크립트를 부르고 옛 규칙이 남아 있지 않다.
실행: python tests/test_batch_watch_decide.py
"""
import importlib.util
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
_spec = importlib.util.spec_from_file_location("batch_watch_decide", REPO / ".github" / "scripts" / "batch_watch_decide.py")
bw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bw)

KST = timezone(timedelta(hours=9))
fails = 0


def check(name, cond):
    global fails
    print(("  ✓ " if cond else "  ✗ ") + name)
    if not cond:
        fails += 1


def T(s):
    """'2026-12-01 13:47'(KST) → epoch."""
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=KST).timestamp()


def D(now, last, skip=()):
    r = bw.decide(T(now), T(last) if last else None, skip)
    return r["verdict"], r["today"]


print("A. 실제로 돌았던 시각(배치는 모두 정상이었다)")
check("12/01(화) 13:47 · 마지막 push 11/30 21:15 → 11/30 정상 (옛 규칙: 가짜 경고)",
      D("2026-12-01 13:47", "2026-11-30 21:15") == ("ok", "20261130"))
check("11/28(토) 07:46 · 마지막 push 11/27 21:03 → 11/27(금) 정상 (옛 규칙: 주말이라 건너뜀)",
      D("2026-11-28 07:46", "2026-11-27 21:03") == ("ok", "20261127"))
check("11/21(토) 06:52 · 마지막 push 11/20 21:46 → 11/20(금) 정상 (옛 규칙: 주말이라 건너뜀)",
      D("2026-11-21 06:52", "2026-11-20 21:46") == ("ok", "20261120"))
check("11/24(화) 10:44 · 마지막 push 11/23 21:20 → 11/23 정상",
      D("2026-11-24 10:44", "2026-11-23 21:20") == ("ok", "20261123"))
check("11/25(수) 08:31 · 마지막 push 11/24 21:06 → 11/24 정상",
      D("2026-11-25 08:31", "2026-11-24 21:06") == ("ok", "20261124"))

print("B. 언제 돌든 같은 날을 본다")
check("제때(월 23:27) → 월요일", D("2026-11-30 23:27", "2026-11-30 21:15") == ("ok", "20261130"))
check("23시간 늦게(화 22:59) → 여전히 월요일", D("2026-12-01 22:59", "2026-11-30 21:15") == ("ok", "20261130"))
check("화 23:00 부터는 화요일 — 화요일 push 가 없으면 미실행",
      D("2026-12-01 23:00", "2026-11-30 21:15") == ("missed", "20261201"))
check("월 22:59(배치 도는 중일 수 있음) → 아직 금요일을 본다",
      D("2026-11-30 22:59", "2026-11-27 21:03") == ("ok", "20261127"))

print("C. 금요일 배치")
check("금요일에 안 돌았으면 토요일 아침에 미실행", D("2026-11-28 07:46", "2026-11-26 21:04") == ("missed", "20261127"))
check("일요일에 손으로 돌려도 금요일을 본다", D("2026-11-29 15:00", "2026-11-27 21:03") == ("ok", "20261127"))
check("월요일 낮에 돌아도 금요일을 본다", D("2026-11-30 13:00", "2026-11-26 21:04") == ("missed", "20261127"))
r = bw.decide(T("2026-11-28 07:46"), T("2026-11-26 21:04"))
check("알림에 쓸 날짜 표기 '11/27(금)' · 마지막 push 표기", r["label"] == "11/27(금)" and r["last"] == "20261126 21:04")

print("D. 건너뛰는 날 · push 없음")
check("skip_dates 에 있는 날 → 건너뜀", D("2026-12-01 08:00", "2026-11-27 21:03", {"20261130"}) == ("skip_listed", "20261130"))
check("skip_dates 에 다른 날만 있으면 그대로 판단", D("2026-12-01 08:00", "2026-11-27 21:03", {"20261005"}) == ("missed", "20261130"))
check("자동 push 가 한 번도 없으면 미실행", D("2026-12-01 08:00", None) == ("missed", "20261130"))
check("skip_dates 읽기: 주석·빈 줄·줄 끝 공백", bw.read_skip_dates("20261005\r\n\n# 메모\n20261009  \nabc\n") == {"20261005", "20261009"})

print("E. 그날 배치의 표식")
check("다음 날 아침 다시 돌린 push 도 그날 배치로 친다", D("2026-12-01 13:47", "2026-12-01 08:30") == ("ok", "20261130"))
check("그날 20:00 전 push(전날 것·낮의 손 push)로는 통과 못 함", D("2026-12-01 08:00", "2026-11-30 19:59") == ("missed", "20261130"))
check("그날 20:00 정각 뒤면 통과", D("2026-12-01 08:00", "2026-11-30 20:00") == ("ok", "20261130"))

print("F. 감시 파일 연결")
yml = (REPO / ".github" / "workflows" / "batch_watch.yml").read_text(encoding="utf-8")
check("감시 파일이 스크립트를 부른다", "python3 .github/scripts/batch_watch_decide.py" in yml)
check("옛 규칙(−6시간 · 14시간 안)이 실행 줄에 남아 있지 않다", "date -d '-6 hours'" not in yml and "AGE_H" not in yml)
check("알림 단계가 verdict == 'missed' 일 때만", "steps.decide.outputs.verdict == 'missed'" in yml)

print(("\n❌ 실패 %d건" % fails) if fails else "\n✅ test_batch_watch_decide 통과")
sys.exit(1 if fails else 0)
