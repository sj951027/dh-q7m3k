# -*- coding: utf-8 -*-
"""패치 초안 다섯을 지금 HEAD 의 임시 사본에 붙여 시험한다. 실제 저장소는 읽기만 한다(운영 DB·네트워크·텔레그램 안 씀).

사용(저장소 맨 위에서):
  python -B -X utf8 research/alert_gaps_20261231/verify_patches.py <임시 폴더>          붙이기 + 새 시험(고친 뒤 통과 · 고치기 전 실패) — 약 1분
  python -B -X utf8 research/alert_gaps_20261231/verify_patches.py <임시 폴더> --old    위 + 얽힌 기존 시험(다섯 모두 붙인 사본) — 몇 분
"""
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
P = {"patch11_kis_empty.diff": "test_gap11_kis_empty.py", "patch12a_scoreboard_alert.diff": "test_gap12_scoreboard_missing.py", "patch12b_extra_display.diff": "test_gap12_extra_display.py",
     "patch13_silent_steps.diff": "test_gap13_silent_steps.py", "patch17_stop_notice.diff": "test_gap17_stop_notice.py"}
OTHERS = ["issue8_15_audit_20261231/patch08_op_account_exact.diff", "issue8_15_audit_20261231/patch15a_stage3_request_error.diff", "issue8_15_audit_20261231/patch15b2_verdict_core_official_cap.diff",
          "backup_and_adj_guard_20261231/patch_backup_guard.diff", "backup_and_adj_guard_20261231/patch_adj_junction.diff"]          # 1월에 따로 넣기로 한 초안(P60 · P69 · 이슈 #8·#15)
LAG = "issue8_15_audit_20261231/patch15c_alpha_beta_entry_lag.diff"          # 12b 와 같은 줄 곁을 고친다 → 15c 를 먼저, 12b 를 나중에
OLD = ["test_alert_exit_codes.py", "test_batch_alert_paths.py", "test_batch_watch_decide.py", "test_data_health.py", "test_kis_flows_targets.py", "test_extra_merge_scoreboard.py", "test_price_krx_failures.py",
       "test_missed_run_warning.py", "test_fin_gap_warning.py", "test_marcap_blank.py", "test_cross_sim_hold.py", "test_backup_verified.py"]
bad = 0


def say(ok, text, more=""):
    global bad
    bad += not ok
    print(("  ✓ " if ok else "  ✗ ") + text + (f"\n{more}" if more and not ok else ""), flush=True)


def sh(args, cwd=None, **env):
    return subprocess.run(args, cwd=cwd, env={**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", **env}, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)


def clone(to):
    """코드·시험만 푼 사본."""
    for a in (["git", "clone", "-q", "--shared", "--no-checkout", str(REPO), str(to)], ["git", "-C", str(to), "sparse-checkout", "set", "--no-cone", "/*.py", "/*.bat", "/*.txt", "/tests/", "/.github/", "/.gitignore", "/research/lib/"], ["git", "-C", str(to), "checkout", "-q"]):
        r = sh(a); assert r.returncode == 0, r.stderr


def main():
    T = Path(tempfile.mkdtemp(prefix="ag_", dir=sys.argv[1])); A, B = T / "base", T / "new"
    try:
        clone(A); clone(B); apply = lambda *a: sh(["git", "apply", *a], B)
        print("기준 커밋", sh(["git", "log", "-1", "--format=%h %cd", "--date=iso"], B).stdout.strip())
        for f in P:
            r = apply("--check", str(HERE / f)); say(r.returncode == 0, f"{f} 하나만 붙음", r.stderr[:400])
        for name, order in (("거꾸로", list(P)[::-1]), ("차례로", list(P))):
            for f in order:
                r = apply(str(HERE / f)); say(r.returncode == 0, f"{name}: {f}", r.stderr[:400])
            if name == "거꾸로":
                first = sh(["git", "diff"], B).stdout; sh(["git", "checkout", "-q", "."], B); sh(["git", "clean", "-fdq", "tests"], B)
        say(first == sh(["git", "diff"], B).stdout, "붙이는 순서가 달라도 결과가 같음")
        for f in OTHERS:
            p = REPO / "research" / f
            if p.exists():
                r = apply("--check", str(p)); say(r.returncode == 0, f"다섯을 붙인 뒤에도 대기 중인 {f.split('/')[1]} 가 붙음", r.stderr[:400])
        p = REPO / "research" / LAG
        if p.exists():
            C = T / "lag"; clone(C); r = sh(["git", "apply", str(p)], C); ok = r.returncode == 0
            for f in P:
                x = sh(["git", "apply", str(HERE / f)], C); ok &= x.returncode == 0; r.stderr += x.stderr
            say(ok, "15c(알파베타 하루 어긋남)를 먼저 넣으면 다섯이 모두 붙음", r.stderr[:400])
        if bad:
            return
        for t in P.values():
            shutil.copyfile(B / "tests" / t, T / t)
        run = lambda t, w: sh([sys.executable, str(T / t)], T, SF_ROOT=str(T / w), OHLCV_DB="", HISTORY_DB="")
        jobs = [(t, w) for t in P.values() for w in ("new", "base")]
        with ThreadPoolExecutor(3) as ex:
            R = dict(zip(jobs, ex.map(lambda j: run(*j), jobs)))
        c = lambda r, x: sum(ln.startswith("  " + x) for ln in r.stdout.splitlines())
        for t in P.values():
            a, b = R[(t, "new")], R[(t, "base")]
            say(a.returncode == 0, f"{t} 고친 뒤 통과({c(a, '✓')})", a.stdout[-600:] + a.stderr[-300:])
            say(b.returncode != 0 and c(b, "✗") > 0, f"{t} 고치기 전에는 실패(실패해야 정상 — 통과 {c(b, '✓')} · 실패 {c(b, '✗')})", b.stderr[-300:])
        if "--old" in sys.argv:
            with ThreadPoolExecutor(3) as ex:
                for t, a in zip(OLD, ex.map(lambda t: sh([sys.executable, str(B / "tests" / t)], B, SF_ROOT=str(B), DQ_ROOT=str(B)), OLD)):
                    say(a.returncode == 0, f"기존 {t} 통과", a.stdout[-500:] + a.stderr[-300:])
        for f in list(P)[::-1]:
            r = apply("-R", str(HERE / f)); say(r.returncode == 0, f"떼기: {f}", r.stderr[:300])
        say(sh(["git", "status", "--porcelain", "--untracked-files=no"], B).stdout == "", "다 떼면 원래 코드와 같음")
    finally:
        shutil.rmtree(T, onerror=lambda fn, path, _: (os.chmod(path, stat.S_IWRITE), fn(path)))
        print("\n" + (f"❌ {bad}건" if bad else "✅ 패치 초안 확인 끝"))


main()
sys.exit(1 if bad else 0)
