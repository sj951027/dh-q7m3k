# -*- coding: utf-8 -*-
"""verify_stage2_patch.py — 패치 초안을 지금 HEAD 의 임시 사본에 붙여 시험한다(실제 저장소는 읽기만 · 외부 호출 0).

순서: ① 사본 셋(원본 · A · A+B) ② diff 가 붙는지 ③ 새 시험 — 고친 뒤 통과, 고치기 전 실패 ④ 10년 색인 제목 전부로 0-diff
      (B 는 어떤 제목의 등급도 안 바꾼다 · A 는 '정지해제' 제목만 바꾼다) ⑤ 떼면 원래대로
사용: python -X utf8 verify_stage2_patch.py
"""
import os, shutil, sqlite3, stat, subprocess, sys, tempfile, types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
F = "stage2_risk_filter_v2_6.py"
bad = 0


def say(ok, text, more=""):
    global bad
    bad += not ok
    print(("  ✓ " if ok else "  ✗ ") + text + (f"\n{more}" if more and not ok else ""), flush=True)


def sh(args, cwd=None, **env):
    return subprocess.run(args, cwd=cwd, env={**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", **env}, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)


def load(path, name):
    m = types.ModuleType(name)
    exec(compile(path.read_text(encoding="utf-8"), name, "exec"), m.__dict__)
    return m


T = Path(tempfile.mkdtemp(prefix="s2p_"))
try:
    say(sh(["git", "diff", "--quiet", "HEAD", "--", F, "dart_rate.py"], REPO).returncode == 0, "작업 폴더의 stage2 = HEAD (운영 파일 무변경)")
    (T / "base").mkdir()                                   # 저장소 통째 복사는 느려서 시험에 필요한 두 파일만 옮긴다(줄바꿈 그대로)
    for x in (F, "dart_rate.py"):
        shutil.copyfile(REPO / x, T / "base" / x)
    for c in (["init", "-q"], ["config", "core.autocrlf", sh(["git", "config", "core.autocrlf"], REPO).stdout.strip() or "false"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base"]):
        r = sh(["git", *c], T / "base")
        assert r.returncode == 0, r.stderr
    for t in ("a", "ab", "one"):
        shutil.copytree(T / "base", T / t)
    print("기준 커밋", sh(["git", "log", "-1", "--format=%h"], REPO).stdout.strip())
    for t, ds in (("a", ["patch_stage2_a_resume.diff"]), ("ab", ["patch_stage2_a_resume.diff", "patch_stage2_b_mine_obs.diff"]), ("one", ["patch_stage2_risk_flags.diff"])):
        for x in ds:
            r = sh(["git", "apply", str(HERE / x)], T / t)
            say(r.returncode == 0, f"[{t}] {x} 붙음", r.stderr[:500])
    say((T / "ab" / F).read_bytes() == (T / "one" / F).read_bytes(), "A → B 차례로 붙인 것 = 한 번에 붙인 것")
    say(sh(["git", "diff", "--name-only"], T / "ab").stdout.split() == [F], "바뀌는 파일은 stage2 하나")
    test = str(HERE / "test_stage2_risk_flags.py")
    jobs = [("a", "a"), ("ab", "ab"), ("base", "ab"), ("base", "a")]
    with ThreadPoolExecutor(4) as ex:
        R = dict(zip(jobs, ex.map(lambda j: sh([sys.executable, test], S2_ROOT=str(T / j[0]), S2_PARTS=j[1]), jobs)))
    cnt = lambda r, c: sum(ln.startswith("  " + c) for ln in r.stdout.splitlines())
    for j in jobs:
        n = R[j]
        if j[0] == "base":
            say(n.returncode != 0, f"시험({j[1]}) 고치기 전: 통과 {cnt(n, '✓')} · 실패 {cnt(n, '✗')} — 실패해야 정상")
        else:
            say(n.returncode == 0, f"시험({j[1]}) 고친 뒤: 통과 {cnt(n, '✓')} · 실패 {cnt(n, '✗')}", "\n".join(x for x in n.stdout.splitlines() if "✗" in x) + n.stderr[-600:])
    sys.path.insert(0, str(REPO))
    M = {t: load(T / t / F, "s2_" + t) for t in ("base", "a", "ab")}
    db = REPO / "research" / "kr_events_20261227" / "kr_events_pilot.db"
    con = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)
    nms = [x for (x,) in con.execute("SELECT DISTINCT report_nm FROM filing_index")]
    con.close()
    O = {t: [m.check_risk_keywords([{"report_nm": n, "rcept_dt": "d", "rcept_no": "r"}]) for n in nms] for t, m in M.items()}
    strip = lambda d: {k: v for k, v in d.items() if not k.startswith("mine_obs_")}
    say(all(x == strip(y) for x, y in zip(O["a"], O["ab"])), f"B 0-diff: 제목 {len(nms):,}종의 기존 칸 14개가 모두 같다(새 칸 3개만 더해짐)")
    ch = [n for n, x, y in zip(nms, O["base"], O["a"]) if x != y]
    say(bool(ch) and all("정지해제" in n.replace(" ", "") and ("정리매매" in n.replace(" ", "") or ("상장폐지" in n and "기각" in n)) for n in ch), f"A 가 바꾸는 제목은 {len(ch)}종뿐이고 전부 정리매매·기각으로 풀린 정지다")
    r = sh(["git", "apply", "-R", str(HERE / "patch_stage2_risk_flags.diff")], T / "one")
    say(r.returncode == 0 and sh(["git", "status", "--porcelain", "--untracked-files=no"], T / "one").stdout == "", "떼면 원래 코드와 같음", r.stderr[:300])
finally:
    def _ro(fn, path, _):
        os.chmod(path, stat.S_IWRITE)
        fn(path)
    shutil.rmtree(T, onerror=_ro)
print("\n" + ("❌ 실패 %d" % bad if bad else "✅ 패치 초안 검사 통과"))
sys.exit(1 if bad else 0)
