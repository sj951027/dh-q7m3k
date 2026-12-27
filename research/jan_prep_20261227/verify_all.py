# -*- coding: utf-8 -*-
"""이 폴더의 패치 다섯을 임시 사본에 붙여 보고 시험한다. 실제 저장소는 복제만 한다(DB 안 읽음).
사용: python -X utf8 research/jan_prep_20261227/verify_all.py [head | stacked]     (둘은 따로 · 동시에 돌려도 된다)
  head    = 지금 HEAD 에 하나씩 · 다섯 함께      stacked = 먼저 들어갈 대기 패치 일곱 뒤에 적용 순서표 차례로
기존 시험 전체(tests/run_tests.py)는 큰 DB 가 있어야 해서 적용한 뒤 실제 저장소에서 돌린다."""
import os, shutil, stat, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent; REPO = HERE.parents[1]; R = REPO / "research"; bad = 0
SF, DQ = R / "silent_failure_patch_20261226", R / "data_quality_patch_20261226"
FIRST = [SF / "patch1_alerts.diff", SF / "patch2b_backup.diff", SF / "patch2a_price_krx.diff", DQ / "patch12a_scoreboard_crosssim.diff", DQ / "patch15b_jump_rule.diff", DQ / "patch08_op_account_exact.diff", DQ / "patch15a_stage3_request_error.diff"]
MINE = [HERE / x for x in ("p38_p48/patch38_backup_age.diff", "p38_p48/patch48_late_days.diff", "p38_p48/patch48_verdict_footnotes.diff", "p23_missing_roe/patch23_missing_roe.diff", "p22_takeprofit/patch22_engine_takeprofit.diff")]
NEW = {"p38_p48": "test_backup_age.py", "p23_missing_roe": "test_missing_roe.py", "p22_takeprofit": "test_paper_engine_takeprofit.py"}
TESTS = ["test_verdict_util.py", "test_data_health.py", "test_paper_engine.py", "test_paper_account_v2.py", "test_large_verdict_rules.py", "test_v32a_verdict_rules.py", "test_v32a_official_close.py", "test_ls_t1_official_close.py",
         "test_lv_e_official_close.py", "test_verdict_core.py", "test_event_day_lib.py", "test_lowvol_score_rules.py", "test_v3_models_rules.py", "test_notify_verdict_rules.py", "test_batch_alert_paths.py", "test_missed_run_warning.py", "test_knowledge_sheets.py"]
mode = sys.argv[1] if len(sys.argv) > 1 else "head"


def sh(a, cwd=None):
    return subprocess.run([str(x) for x in a], cwd=cwd, env={**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "OMP_NUM_THREADS": "1"}, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)


def say(ok, t, more=""):
    global bad
    bad += not ok; print(("  ✓ " if ok else "  ✗ ") + t + (f"\n{more[-500:]}" if more and not ok else ""), flush=True)


T = Path(tempfile.mkdtemp(prefix="janprep_"))
try:
    C = T / "c"; sh(["git", "clone", "-q", "--no-hardlinks", REPO, C]); print(f"[{mode}] 기준 커밋", sh(["git", "log", "-1", "--format=%h"], C).stdout.strip())
    done = []
    for f in FIRST if mode == "stacked" else []:
        r = sh(["git", "apply", f], C); say(r.returncode == 0, f"먼저: {f.name}", r.stderr); done.append(f)
    for m in MINE:
        r = sh(["git", "apply", "--check", m], C); say(r.returncode == 0, f"{m.name} 혼자 붙음", r.stderr)
    if mode != "stacked":                                        # 고치기 전에는 새 시험이 실패해야 한다
        with ThreadPoolExecutor(3) as ex:
            for d, r in zip(NEW, ex.map(lambda d: (shutil.copyfile(HERE / d / NEW[d], C / "tests" / NEW[d]), sh([sys.executable, C / "tests" / NEW[d]], C))[1], NEW)):
                say(r.returncode != 0, f"{NEW[d]} — 고치기 전에는 실패"); (C / "tests" / NEW[d]).unlink()
    for m in MINE:
        r = sh(["git", "apply", m], C); say(r.returncode == 0, f"{m.name} 차례로 붙임", r.stderr); done.append(m)
    nl = lambda p: p.read_bytes().replace(b"\r\n", b"\n")
    say(all(nl(HERE / d / t) == nl(C / "tests" / t) for d, t in NEW.items()), "패치 안의 새 시험 셋 = 이 폴더의 시험")
    extra = ["test_alert_exit_codes.py", "test_backup_verified.py", "test_price_krx_failures.py"] if mode == "stacked" else []
    ts = [*NEW.values(), *TESTS, *extra]
    with ThreadPoolExecutor(5) as ex:
        for t, r in zip(ts, ex.map(lambda t: sh([sys.executable, f"tests/{t}"], C), ts)):
            say(r.returncode == 0, f"{t} 통과", "\n".join(ln for ln in r.stdout.splitlines() if "✗" in ln or "FAIL" in ln)[:400] + r.stderr[-200:])
    for f in reversed(done):
        r = sh(["git", "apply", "-R", f], C); bad += r.returncode != 0
    say(sh(["git", "status", "--porcelain", "--untracked-files=no"], C).stdout == "", "거꾸로 다 떼면 원래 코드와 같음")
finally:
    shutil.rmtree(T, onerror=lambda f, p, _: (os.chmod(p, stat.S_IWRITE), f(p)))
    print(("❌ " + str(bad) + "건") if bad else f"✅ {mode} 확인 끝")
sys.exit(1 if bad else 0)
