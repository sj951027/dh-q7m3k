# -*- coding: utf-8 -*-
"""verify_patch_c.py — C 초안을 임시 사본에 붙여 확인한다(실제 저장소는 읽기만 · 외부 호출 0 · 주가·수익 안 읽음)

① 운영 파일 무변경 ② a·b·c 를 어느 순서로 붙여도 같은 결과 ③ 새 시험: 고친 뒤 통과 · 고치기 전 실패 ④ 앞 시험(a·b)과의 관계
⑤ 색인 제목 전부: 한 제목씩 넣어 등급이 바뀌는 것은 '무상증자'뿐 ⑥ 되감기: 고친 운영 함수의 결과 = s3 의 R1 규칙
사용: python -X utf8 verify_patch_c.py
"""
import itertools, os, shutil, stat, subprocess, sys, tempfile, types
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
Q = REPO / "research" / "kr_atlas_quickwins_20261229"
F = "stage2_risk_filter_v2_6.py"
D = {"a": Q / "patch_stage2_a_resume.diff", "b": Q / "patch_stage2_b_mine_obs.diff", "c": HERE / "patch_stage2_c_procedural.diff"}
bad = 0


def say(ok, text, more=""):
    global bad
    bad += not ok
    print(("  ✓ " if ok else "  ✗ ") + text + (f"\n{more}" if more and not ok else ""), flush=True)


def sh(args, cwd=None, **env):
    return subprocess.run(args, cwd=cwd, env={**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", **env}, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)


def load_mod(path, name):
    m = types.ModuleType(name)
    exec(compile(path.read_text(encoding="utf-8"), name, "exec"), m.__dict__)
    return m


T = Path(tempfile.mkdtemp(prefix="s2c_"))
try:
    say(sh(["git", "diff", "--quiet", "HEAD", "--", F, "dart_rate.py"], REPO).returncode == 0, "작업 폴더의 stage2 = HEAD (운영 파일 무변경)")
    (T / "base").mkdir()
    for x in (F, "dart_rate.py"):
        shutil.copyfile(REPO / x, T / "base" / x)
    crlf = sh(["git", "config", "core.autocrlf"], REPO).stdout.strip() or "false"
    for c in (["init", "-q"], ["config", "core.autocrlf", crlf], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base"]):
        r = sh(["git", *c], T / "base")
        assert r.returncode == 0, r.stderr
    orders = ["c", "ac", "ca"] + ["".join(p) for p in itertools.permutations("abc") if p.index("a") < p.index("b")]   # b 는 a 위에 얹는 패치
    for o in orders:
        shutil.copytree(T / "base", T / o)
        rs = [sh(["git", "apply", str(D[x])], T / o) for x in o]
        say(all(r.returncode == 0 for r in rs), f"{' → '.join(o)} 차례로 붙는다", "".join(r.stderr for r in rs)[:500])
    same = lambda *os_: len({(T / o / F).read_bytes() for o in os_}) == 1
    say(same("ac", "ca") and same("abc", "acb", "cab"), "붙이는 순서가 달라도 결과 파일이 같다")
    r = sh(["git", "apply", "-R", str(D["c"])], T / "cab")
    shutil.copytree(T / "base", T / "ab")
    for x in "ab":
        sh(["git", "apply", str(D[x])], T / "ab")
    say(r.returncode == 0 and (T / "cab" / F).read_bytes() == (T / "ab" / F).read_bytes(), "C 만 떼면 a+b 로 돌아온다", r.stderr[:300])
    jobs = [("c", HERE / "test_stage2_procedural.py", ""), ("abc", HERE / "test_stage2_procedural.py", ""), ("base", HERE / "test_stage2_procedural.py", ""), ("abc", Q / "test_stage2_risk_flags.py", "ab")]
    with ThreadPoolExecutor(4) as ex:
        R = list(ex.map(lambda j: sh([sys.executable, str(j[1])], S2_ROOT=str(T / j[0]), **({"S2_PARTS": j[2]} if j[2] else {})), jobs))
    cnt = lambda r, c: [ln for ln in r.stdout.splitlines() if ln.startswith("  " + c)]
    for j, r in zip(jobs[:2], R[:2]):
        say(r.returncode == 0, f"새 시험 [{j[0]}]: 통과 {len(cnt(r, '✓'))} · 실패 {len(cnt(r, '✗'))}", "\n".join(cnt(r, "✗")) + r.stderr[-500:])
    say(R[2].returncode != 0, f"새 시험 [고치기 전]: 통과 {len(cnt(R[2], '✓'))} · 실패 {len(cnt(R[2], '✗'))} — 실패해야 정상")
    f = cnt(R[3], "✗")
    say(len(f) == 1 and "주권매매거래정지(무상증자) → 위험" in f[0], f"앞 시험(a·b)은 한 줄만 어긋난다 — C 를 넣는 날 그 기대값을 '지움'으로 고친다: {f}", R[3].stderr[-300:])

    sys.path.insert(0, str(HERE))
    from proc_lib import *            # noqa: F401,F403
    from s3_impact import BLOCK, release
    M0, M1 = load_mod(T / "base" / F, "m0"), load_mod(T / "c" / F, "m1")
    lv, tl = load()
    ch = [n for n in lv if level(n, M0) != level(n, M1)]
    say(sorted({A.split_title(n)[1] for n in ch}) == ["주권매매거래정지(무상증자)"], f"제목 {len(lv):,}종 가운데 등급이 바뀌는 것 {len(ch)}종 — 전부 '주권매매거래정지(무상증자)'")
    t2c, imax = ticker_map()
    t2 = {cc: [x for x in v if lv[x[2]] != "없음" or any(all(k in "".join(x[2].split()) for k in ws) for ws in BLOCK)] for cc, v in tl.items()}
    h = ro(REPO / "history.db")
    lvl = lambda r: "위험" if r["danger_count"] else "주의" if r["warning_count"] else "안전"
    c, diff = Counter(), 0
    for run, t in h.execute("SELECT run_id, ticker FROM stage1_oversold WHERE composite_score>=30"):
        if str(run) > imax:
            continue
        w = window(t2.get(t2c.get(str(t).zfill(6)), []), str(run))
        ds = [{"report_nm": x[2], "rcept_dt": x[0], "rcept_no": x[1]} for x in w]
        a, b = lvl(M0.check_risk_keywords(ds)), lvl(M1.check_risk_keywords(ds))
        c[a + " → " + b] += 1
        diff += (b != a) if a != "위험" else (b != "위험") != release(w, lv, "R1")
    h.close()
    say(diff == 0, f"되감기 {sum(c.values()):,} 종목·날: 원래 통과는 그대로 · 위험은 고친 운영 함수 = R1 규칙 · {dict(c)}")
finally:
    def _ro(fn, path, _):
        os.chmod(path, stat.S_IWRITE)
        fn(path)
    shutil.rmtree(T, onerror=_ro)
print("\n" + ("❌ 실패 %d" % bad if bad else "✅ C 초안 검사 통과"))
sys.exit(1 if bad else 0)
