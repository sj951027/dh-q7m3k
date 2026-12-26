# -*- coding: utf-8 -*-
"""패치 초안을 지금 HEAD 의 임시 사본에 붙여 보고 시험한다. 실제 저장소는 읽기만 한다(git clone · 0-diff 때 DB 읽기). 1~2분.

사용: python -X utf8 research/silent_failure_patch_20261226/verify_patches.py [--patches 1,2b,2a] [--no-live]
순서: ① 사본 둘(전·후) ② 패치가 붙는지 ③ 새 시험 — '후'는 모두 통과, '전'은 실패해야 한다(구멍 재현) ④ 0-diff 대조 ⑤ 거꾸로 떼면 원래대로인지
기존 시험 전체(tests/run_tests.py)는 큰 DB 가 있어야 해서 여기서 돌리지 않는다 — 적용 뒤 실제 저장소에서 돌린다.
"""
import argparse
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
P = {"1": ("patch1_alerts.diff", "test_alert_exit_codes.py"), "2b": ("patch2b_backup.diff", "test_backup_verified.py"), "2a": ("patch2a_price_krx.diff", "test_price_krx_failures.py")}
ap = argparse.ArgumentParser()
ap.add_argument("--patches", default="1,2b,2a"); ap.add_argument("--no-live", action="store_true")
a = ap.parse_args()
want = [k for k in ("1", "2b", "2a") if k in a.patches.split(",")]
full = want == ["1", "2b", "2a"][:len(want)]             # 앞에서부터 차례로면 그대로, 건너뛰면 시험 목록 파일만 빼고 붙인다
bad = 0


def say(ok, text, more=""):
    global bad
    bad += not ok
    print(("  ✓ " if ok else "  ✗ ") + text + (f"\n{more}" if more and not ok else ""), flush=True)


def sh(args, cwd=None, **env):
    return subprocess.run(args, cwd=cwd, env={**os.environ, "PYTHONUTF8": "1", **env}, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)


T = Path(tempfile.mkdtemp(prefix="sfp_"))
try:
    for t in ("base", "new"):
        r = sh(["git", "clone", "-q", "--no-hardlinks", str(REPO), str(T / t)])
        assert r.returncode == 0, r.stderr
    print("기준 커밋", sh(["git", "log", "-1", "--format=%h %cd", "--date=iso"], T / "new").stdout.strip())
    for k in want:
        ex = [] if full else ["--exclude=tests/run_tests.py"]
        r = sh(["git", "apply", *ex, str(HERE / P[k][0])], T / "new")
        say(r.returncode == 0, f"패치 {k} 적용", r.stderr[:600])
        nl = lambda p: p.read_bytes().replace(b"\r\n", b"\n") if p.exists() else None
        say(nl(HERE / P[k][1]) == nl(T / "new" / "tests" / P[k][1]), f"패치 {k} 안의 시험 = 이 폴더의 {P[k][1]}")
    if bad:
        raise SystemExit
    jobs = [(k, t) for k in want for t in ("new", "base")]
    with ThreadPoolExecutor(3) as ex:
        R = dict(zip(jobs, ex.map(lambda j: sh([sys.executable, str(HERE / P[j[0]][1])], SF_ROOT=str(T / j[1])), jobs)))
    for k in want:
        n, b = R[(k, "new")], R[(k, "base")]
        cnt = lambda r, c: sum(1 for ln in r.stdout.splitlines() if ln.startswith("  " + c))
        say(n.returncode == 0, f"{P[k][1]} — 고친 뒤: 통과 {cnt(n, '✓')} · 실패 {cnt(n, '✗')}", "\n".join(x for x in n.stdout.splitlines() if "✗" in x) + n.stderr[-400:])
        say(b.returncode != 0, f"{P[k][1]} — 고치기 전: 통과 {cnt(b, '✓')} · 실패 {cnt(b, '✗')} (실패해야 정상 — 구멍이 재현된 것)")
    r = sh([sys.executable, str(HERE / "zero_diff_check.py"), "--base", str(T / "base"), "--new", str(T / "new")] + ([] if a.no_live else ["--live", str(REPO)]))
    print(r.stdout.rstrip()); say(r.returncode == 0, "0-diff 대조", r.stderr[-400:])
    for k in reversed(want):
        ex = [] if full else ["--exclude=tests/run_tests.py"]
        r = sh(["git", "apply", "-R", *ex, str(HERE / P[k][0])], T / "new")
        say(r.returncode == 0, f"패치 {k} 떼기", r.stderr[:400])
    say(sh(["git", "status", "--porcelain", "--untracked-files=no"], T / "new").stdout == "", "다 떼면 원래 코드와 같음")
finally:
    def _ro(fn, path, _):
        os.chmod(path, stat.S_IWRITE); fn(path)
    shutil.rmtree(T, onerror=_ro)
    print("\n" + (f"❌ {bad}건" if bad else "✅ 패치 초안 확인 끝"))
sys.exit(1 if bad else 0)
