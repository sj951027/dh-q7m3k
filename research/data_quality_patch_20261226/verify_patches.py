# -*- coding: utf-8 -*-
"""패치 초안 다섯을 지금 HEAD 의 임시 사본에 붙여 보고 새 시험을 돌린다. 실제 저장소는 읽기만 한다(git clone). 1~3분.

사용: python -X utf8 research/data_quality_patch_20261226/verify_patches.py [--patches 08,15a,15b,12a]
기본은 넷(08 · 15a · 15b · 12a). 12b(돈 잣대 동결 파일을 고치는 안)는 권하지 않아 기본에서 뺐다 — 보려면 --patches 12a,12b.
순서: ① 패치가 하나씩 따로 붙는지 ② 차례로 함께 붙는지 ③ 새 시험 — '후'는 모두 통과, '전'은 실패해야 한다(구멍 재현) ④ 거꾸로 떼면 원래대로인지
기존 시험 전체(tests/run_tests.py)와 실제 자료 대조(d_replay.py · z1_zero_diff_stage3.py · before_after_12.py)는 큰 DB·재무 캐시가 있어야 해서 여기서 돌리지 않는다.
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
REPO = HERE.parents[1]
P = {"08": ("patch08_op_account_exact.diff", "test_stage3_op_account.py"),
     "15a": ("patch15a_stage3_request_error.diff", "test_stage3_request_error_fallback.py"),
     "15b": ("patch15b_jump_rule.diff", "test_price_jump_rule.py"),
     "12a": ("patch12a_scoreboard_crosssim.diff", "test_extra_merge_scoreboard.py"),
     "12b": ("patch12b_shadow_ops.diff", "test_shadow_ops_extra.py")}
ap = argparse.ArgumentParser()
ap.add_argument("--patches", default="08,15a,15b,12a")
want = ap.parse_args().patches.split(",")
if not set(want) <= set(P):
    raise SystemExit(f"--patches 는 {','.join(P)} 가운데서")
bad = 0


def say(ok, text, more=""):
    global bad
    bad += not ok
    print(("  ✓ " if ok else "  ✗ ") + text + (f"\n{more}" if more and not ok else ""), flush=True)


def sh(args, cwd=None, **env):
    return subprocess.run(args, cwd=cwd, env={**os.environ, "PYTHONUTF8": "1", **env}, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)


def lf(p):
    return p.read_bytes().replace(b"\r\n", b"\n") if p.exists() else None


T = Path(tempfile.mkdtemp(prefix="dqp_"))
try:
    for t in ("base", "new"):
        r = sh(["git", "clone", "-q", "--no-hardlinks", str(REPO), str(T / t)])
        assert r.returncode == 0, r.stderr
    # git 이 받아 놓은 폴더 설정(autocrlf)에 따라 diff 가 CRLF 로 풀렸을 수 있어 LF 사본으로 붙인다
    for k in want:
        (T / P[k][0]).write_bytes(lf(HERE / P[k][0]))
    print("기준 커밋", sh(["git", "log", "-1", "--format=%h %cd", "--date=iso"], T / "new").stdout.strip())
    for k in want:
        r = sh(["git", "apply", "--check", str(T / P[k][0])], T / "base")
        say(r.returncode == 0, f"패치 {k} 따로 붙음", r.stderr[:600])
    for k in want:
        r = sh(["git", "apply", str(T / P[k][0])], T / "new")
        say(r.returncode == 0, f"패치 {k} 차례로 적용", r.stderr[:600])
        say(lf(HERE / P[k][1]) == lf(T / "new" / "tests" / P[k][1]), f"패치 {k} 안의 시험 = 이 폴더의 {P[k][1]}")
    if bad:
        raise SystemExit
    jobs = [(k, t) for k in want for t in ("new", "base")]
    with ThreadPoolExecutor(4) as ex:
        R = dict(zip(jobs, ex.map(lambda j: sh([sys.executable, str(HERE / P[j[0]][1])], DQ_ROOT=str(T / j[1])), jobs)))
    for k in want:
        n, b = R[(k, "new")], R[(k, "base")]
        say(n.returncode == 0, f"{P[k][1]} — 고친 뒤 통과", n.stdout[-1500:] + n.stderr[-600:])
        say(b.returncode != 0, f"{P[k][1]} — 고치기 전 실패(실패해야 정상 — 구멍이 재현된 것)")
    for k in reversed(want):
        r = sh(["git", "apply", "-R", str(T / P[k][0])], T / "new")
        say(r.returncode == 0, f"패치 {k} 떼기", r.stderr[:400])
    left = sh(["git", "status", "--porcelain"], T / "new").stdout.strip()
    say(left == "", "다 떼면 원래 코드와 같음", left)
finally:
    def _ro(fn, path, _):
        os.chmod(path, stat.S_IWRITE); fn(path)
    shutil.rmtree(T, onerror=_ro)
    print("\n" + (f"❌ {bad}건" if bad else "✅ 패치 초안 확인 끝"))
sys.exit(1 if bad else 0)
