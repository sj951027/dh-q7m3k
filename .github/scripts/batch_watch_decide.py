# -*- coding: utf-8 -*-
"""배치 밖 미실행 감지의 판단 규칙 — `.github/workflows/batch_watch.yml` 이 부른다(표준 라이브러리만).

[2026-12-01] 다시 씀. 옛 규칙('지금 − 6시간'의 날짜 · '지금부터 14시간 안' 자동 push)은
GitHub 예약이 늦게 도는 만큼 틀어졌다(실측: 최근 12번 모두 6시간 반~14시간 늦음):
  · 12/01 13:47 에 돈 11/30 감시가 "12/01 배치 미실행"이라는 가짜 경고를 보냄(마지막 push 가 16시간 전).
  · 금요일 감시는 토요일 아침에 돌아 '주말이라 건너뜀'으로 끝남(11/20 · 11/27) — 금요일 배치는 안 봤다.

새 규칙(언제 돌든 답이 같다):
  1. 볼 날 = 지금(KST) 기준 **가장 최근에 끝났어야 할 평일** — 그날 23:00 이 지난 월~금.
  2. 그날이 skip_dates.txt 에 있으면 건너뜀.
  3. 마지막 자동 push('Auto update …' 커밋, docs/)가 **그날 20:00 뒤**면 정상, 아니면 미실행.
     (다음 날 아침 다시 돌린 것도 '그날 20:00 뒤'라 정상으로 친다.)
  4. [이슈 #17-3] push 는 있는데 끝 표식(docs/batch_done.json — 배치가 마지막 올리기 직전에 쓴다)이 그날 20:00 앞이면
     '끝까지 못 감'(unfinished). 배치는 하루 두 번 올려서, 첫 올리기 뒤에 멈춰도 3번만으로는 정상으로 보였다.
     표식 파일이 아직 없거나 못 읽으면 3번 결과를 그대로 쓴다.
스크리너를 돌리지 않는다. 날짜·커밋 시각만 본다.
"""
import json
import os
import subprocess
import sys
import time as _time
from datetime import datetime, time, timedelta, timezone

KST = timezone(timedelta(hours=9))
DUE = time(23, 0)       # 이 시각이 지나야 그날 배치를 '끝났어야 한다'로 본다(배치 20:10 시작 · 보통 21:30 전 push)
START = time(20, 0)     # 그날 이 시각 뒤의 자동 push 가 그날 배치의 표식
LOOKBACK_DAYS = 10
WEEKDAYS = "월화수목금토일"


def batch_day(now_kst):
    """지금 기준 가장 최근에 끝났어야 할 평일(date). 없으면 None."""
    d = now_kst.date()
    for _ in range(LOOKBACK_DAYS):
        if d.weekday() < 5 and datetime.combine(d, DUE, KST) <= now_kst:
            return d
        d -= timedelta(days=1)
    return None


def read_skip_dates(text):
    """skip_dates.txt 내용 → 날짜(YYYYMMDD) 집합. 빈 줄·'#' 주석은 무시."""
    out = set()
    for line in (text or "").splitlines():
        s = line.split("#", 1)[0].strip()
        if len(s) == 8 and s.isdigit():
            out.add(s)
    return out


def decide(now_epoch, last_epoch, skip_dates=(), done_epoch=None):
    """판단 결과(dict): verdict(ok · missed · unfinished · skip_listed · skip_none) · today(YYYYMMDD) · label('11/30(월)') · last."""
    now = datetime.fromtimestamp(now_epoch, KST)
    last = (datetime.fromtimestamp(last_epoch, KST).strftime("%Y%m%d %H:%M")
            if last_epoch is not None else "none")
    d = batch_day(now)
    if d is None:
        return {"verdict": "skip_none", "today": "", "label": "", "last": last}
    ymd = d.strftime("%Y%m%d")
    out = {"today": ymd, "label": f"{d.month}/{d.day}({WEEKDAYS[d.weekday()]})", "last": last}
    if ymd in set(skip_dates):
        out["verdict"] = "skip_listed"
        return out
    start = datetime.combine(d, START, KST).timestamp()
    out["verdict"] = "ok" if (last_epoch is not None and last_epoch >= start) else "missed"
    if out["verdict"] == "ok" and done_epoch is not None and done_epoch < start:
        out["verdict"] = "unfinished"
    return out


def _last_auto_push_epoch():
    """배치 자동 커밋('Auto update …', docs/ 변경)의 마지막 시각(epoch). 없으면 None."""
    try:
        r = subprocess.run(["git", "log", "-1", "--grep=^Auto update", "--format=%at", "--", "docs/"],
                           capture_output=True, text=True)
        s = r.stdout.strip()
        return int(s) if s.isdigit() else None
    except Exception:
        return None


def _done_epoch(path="docs/batch_done.json"):
    """끝 표식의 시각(epoch). 없거나 못 읽으면 None."""
    try:
        with open(path, encoding="utf-8") as f:
            return int(json.load(f)["epoch"])
    except Exception:
        return None


def main():
    skip = set()
    if os.path.exists("skip_dates.txt"):
        with open("skip_dates.txt", encoding="utf-8", errors="replace") as f:
            skip = read_skip_dates(f.read())
    res = decide(_time.time(), _last_auto_push_epoch(), skip, _done_epoch())
    print(f"batch day {res['today'] or '-'} {res['label']} · last auto push (KST): {res['last']} · verdict: {res['verdict']}")
    out_path = os.environ.get("GITHUB_OUTPUT")
    if out_path:
        with open(out_path, "a", encoding="utf-8") as f:
            for k in ("verdict", "today", "label", "last"):
                f.write(f"{k}={res[k]}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
