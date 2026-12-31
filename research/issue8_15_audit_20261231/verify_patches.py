# -*- coding: utf-8 -*-
"""패치 초안 다섯을 지금 HEAD 의 임시 사본에 붙여 보고 새 시험을 돌린다. 실제 저장소는 읽기만 한다(git clone). 1분 안팎.

사용: python -X utf8 research/issue8_15_audit_20261231/verify_patches.py [--patches 08,15a,15a2]
확인: ① 따로 붙는지(15a2 는 15a 위에) ② 적용 순서대로 함께 붙는지 ③ 새 시험 — 고친 뒤 통과 · 고치기 전 실패(구멍 재현)
      ④ 거꾸로 떼면 원래대로인지 ⑤ 1월에 붙이기로 한 다른 초안(P63 · P69 · P48)과 같이 붙는지
이미 적용한 패치는 '따로 붙음'이 실패한다 — 그때는 --patches 로 남은 것만 준다.
기존 시험 전체(tests/run_tests.py)와 실제 자료 대조는 큰 DB 가 있어야 해서 여기서 돌리지 않는다.
"""
import argparse, os, shutil, stat, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent; REPO = HERE.parents[1]
P = {"08": ("patch08_op_account_exact.diff", "test_stage3_op_account.py"),
     "15a": ("patch15a_stage3_request_error.diff", "test_stage3_request_error_fallback.py"),
     "15a2": ("patch15a2_newyear_annual.diff", "test_stage3_newyear_annual.py"),
     "15b2": ("patch15b2_verdict_core_official_cap.diff", "test_verdict_core_official_cap.py"),
     "15c": ("patch15c_alpha_beta_entry_lag.diff", "test_alpha_beta_entry_lag.py")}
PENDING = ["kr_atlas_quickwins_20261229/patch_stage2_a_resume.diff", "kr_stage2_gaps_20261229/patch_stage2_d3_pages.diff",
           "backup_and_adj_guard_20261231/patch_backup_guard.diff", "backup_and_adj_guard_20261231/patch_adj_junction.diff",
           "jan_prep_20261227/p22_takeprofit/patch22_engine_takeprofit.diff", "jan_prep_20261227/p23_missing_roe/patch23_missing_roe.diff"]
ap = argparse.ArgumentParser(); ap.add_argument("--patches", default=",".join(P)); want = ap.parse_args().patches.split(",")
if not set(want) <= set(P): raise SystemExit(f"--patches 는 {','.join(P)} 가운데서")
bad = 0


def say(ok, text, more=""):
    global bad
    bad += not ok; print(("  ✓ " if ok else "  ✗ ") + text + (f"\n{more}" if more and not ok else ""), flush=True)


def sh(args, cwd=None, **env):
    return subprocess.run(args, cwd=cwd, env={**os.environ, "PYTHONUTF8": "1", **env}, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)


def lf(p): return p.read_bytes().replace(b"\r\n", b"\n")
def test(k, tree): return sh([sys.executable, str(HERE / P[k][1])], DQ_ROOT=str(T / tree))


T = Path(tempfile.mkdtemp(prefix="dq2_"))
try:
    for t in ("base", "only15a", "new"):
        r = sh(["git", "clone", "-q", "--no-hardlinks", "-c", "core.autocrlf=false", str(REPO), str(T / t)]); assert r.returncode == 0, r.stderr
    for k in P: (T / P[k][0]).write_bytes(lf(HERE / P[k][0]))
    print("기준 커밋", sh(["git", "log", "-1", "--format=%h %cd", "--date=iso"], T / "new").stdout.strip())
    prev = "base"      # 15a2 의 '고치기 전' = 15a 만 붙은 코드
    if "15a2" in want:
        if "15a" in want: r = sh(["git", "apply", str(T / P["15a"][0])], T / "only15a"); say(r.returncode == 0, "15a2 의 바탕(15a) 준비", r.stderr[:400])
        prev = "only15a"
    for k in want:
        r = sh(["git", "apply", "--check", str(T / P[k][0])], T / (prev if k == "15a2" else "base")); say(r.returncode == 0, f"패치 {k} 따로 붙음" + (" (15a 위에)" if k == "15a2" else ""), r.stderr[:600])
    for k in want:
        r = sh(["git", "apply", str(T / P[k][0])], T / "new"); say(r.returncode == 0, f"패치 {k} 차례로 적용", r.stderr[:600])
        if k != "15a2" or r.returncode == 0: say(lf(HERE / P[k][1]) == lf(T / "new" / "tests" / P[k][1]) or (k == "15a" and "15a2" in want), f"패치 {k} 안의 시험 = 이 폴더의 {P[k][1]}")
    if not bad:
        after = {k: (HERE / P[k][1] if k != "15a" or "15a2" not in want else T / "new" / "tests" / P[k][1]) for k in want}      # 15a2 는 15a 시험에 날짜 고정 두 줄을 더한다
        with ThreadPoolExecutor(4) as ex:
            A = {k: ex.submit(sh, [sys.executable, str(after[k])], DQ_ROOT=str(T / "new")) for k in want}
            B = {k: ex.submit(test, k, prev if k == "15a2" else "base") for k in want}
        for k in want:
            n, b = A[k].result(), B[k].result()
            say(n.returncode == 0, f"{P[k][1]} — 고친 뒤 통과 · {(n.stdout.strip().splitlines() or ['?'])[-1]}", n.stdout[-1500:] + n.stderr[-600:])
            say(b.returncode != 0, f"{P[k][1]} — 고치기 전 실패(실패해야 정상 — 구멍이 재현된 것)")
        for f in PENDING:
            q = HERE.parent / f
            if not q.exists(): print("  – 없음", f); continue
            (T / "p.diff").write_bytes(lf(q)); r = sh(["git", "apply", "--check", str(T / "p.diff")], T / "new")
            if sh(["git", "apply", "--check", str(T / "p.diff")], T / "base").returncode: print("  – 이미 적용됐거나 HEAD 에 안 붙음(이 묶음과 무관)", f); continue
            say(r.returncode == 0, f"다른 초안과 같이 붙음 · {f}", r.stderr[:400])
        for k in reversed(want):
            r = sh(["git", "apply", "-R", str(T / P[k][0])], T / "new"); say(r.returncode == 0, f"패치 {k} 떼기", r.stderr[:400])
        left = sh(["git", "status", "--porcelain"], T / "new").stdout.strip(); say(left == "", "다 떼면 원래 코드와 같음", left)
finally:
    def _ro(fn, path, _): os.chmod(path, stat.S_IWRITE); fn(path)
    shutil.rmtree(T, onerror=_ro); print("\n" + (f"❌ {bad}건" if bad else "✅ 패치 초안 확인 끝"))
sys.exit(1 if bad else 0)
