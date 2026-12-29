# -*- coding: utf-8 -*-
"""verify_patch_d.py — D 초안을 임시 사본에 붙여 확인한다(실제 저장소는 읽기만 · 외부 호출 0 · 주가·수익 안 읽음)

① 운영 파일 무변경 ② 닿는 줄이 a·b·c 와 겹치는지 ③ 붙이는 순서를 모두 바꿔도 같은 결과인지 · 따로 떼어지는지 ④ 새 시험(고친 뒤 통과 · 고치기 전 실패)
⑤ 앞 시험(a·b, c)에서 어긋나는 줄 ⑥ 제목 전부: 조각별로 바뀌는 등급
사용: python -X utf8 verify_patch_d.py            # 바탕 = 지금 작업 폴더(a·d3 등을 하나도 안 넣었을 때)
      python -X utf8 verify_patch_d.py 6da2f4a    # 일부를 이미 넣은 뒤 = 적용 전 커밋을 바탕으로
"""
import itertools, os, re, shutil, stat, subprocess, sys, tempfile, types
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
Q, PR = REPO / "research" / "kr_atlas_quickwins_20261229", REPO / "research" / "kr_stage2_procedural_20261229"
F = "stage2_risk_filter_v2_6.py"
D = {"a": Q / "patch_stage2_a_resume.diff", "b": Q / "patch_stage2_b_mine_obs.diff", "c": PR / "patch_stage2_c_procedural.diff", "d": HERE / "patch_stage2_d_gaps.diff",
     "1": HERE / "patch_stage2_d1_words.diff", "2": HERE / "patch_stage2_d2_yumu.diff", "3": HERE / "patch_stage2_d3_pages.diff", "y": HERE / "patch_stage2_d1_alt365.diff"}
bad = 0


def say(ok, text, more=""):
    global bad
    bad += not ok
    print(("  ✓ " if ok else "  ✗ ") + text + (f"\n{more}" if more and not ok else ""), flush=True)


def sh(args, cwd=None, **env):
    return subprocess.run(args, cwd=cwd, env={**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", **env}, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)


def spans(p):
    """diff → [(운영 파일의 첫 줄, 끝 줄)] 문맥까지 / 실제로 지우거나 끼우는 줄"""
    ctx, core, ln = [], [], 0
    for x in p.read_text(encoding="utf-8").splitlines():
        m = re.match(r"@@ -(\d+)(?:,(\d+))? ", x)
        if m:
            ln = int(m[1])
            ctx.append((ln, ln + int(m[2] or 1) - 1))
        elif x.startswith(("---", "+++")):
            continue
        elif x.startswith("-"):
            core.append(ln); ln += 1
        elif x.startswith("+"):
            core.append(ln - .5)
        else:
            ln += 1
    return ctx, sorted(set(core))


T = Path(tempfile.mkdtemp(prefix="s2d_"))
try:
    say(sh(["git", "diff", "--quiet", "HEAD", "--", F, "dart_rate.py"], REPO).returncode == 0, "작업 폴더의 stage2 = HEAD (운영 파일 무변경)")
    def to_base(k):
        """b 는 a 를 붙인 뒤의 줄 번호로 적혀 있다 → 원래 파일의 줄 번호로 되돌린다"""
        cx, co = spans(D[k])
        if k != "b":
            return cx, co
        back = lambda v: v if v < 73 else min(v - 4, 205) if v < 212 else v - 6
        return [(back(x), back(y)) for x, y in cx], [back(v) for v in co]
    for k in "abc":
        cx, co = to_base(k)
        hit = [(x, y) for x in cx for y in spans(D["d"])[1] if x[0] <= y <= x[1]]
        both = set(co) & set(spans(D["d"])[1])
        print(f"    {k}: 문맥 {cx} · 고치는 줄 {co}\n       └ d 가 고치는 줄이 {k} 의 문맥 안에 드는 곳 {hit or '없음'}")
        say(not both, f"d 와 {k} 가 같은 줄을 고치지 않는다", str(both))
    print("    d:", *spans(D["d"]))
    (T / "base").mkdir()
    for x in (F, "dart_rate.py"):
        if len(sys.argv) > 1:
            (T / "base" / x).write_bytes(subprocess.run(["git", "show", f"{sys.argv[1]}:{x}"], cwd=REPO, capture_output=True, check=True).stdout)
        else:
            shutil.copyfile(REPO / x, T / "base" / x)
    crlf = sh(["git", "config", "core.autocrlf"], REPO).stdout.strip() or "false"
    for c in (["init", "-q"], ["config", "core.autocrlf", crlf], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base"]):
        r = sh(["git", *c], T / "base")
        assert r.returncode == 0, r.stderr

    def build(o):
        shutil.copytree(T / "base", T / o)
        rs = [sh(["git", "apply", str(D[x])], T / o) for x in o]
        return o, all(r.returncode == 0 for r in rs), "".join(r.stderr for r in rs)[:400], (T / o / F).read_bytes()
    valid = lambda p: "a" not in p or "b" not in p or p.index("a") < p.index("b")      # b 는 a 위에 얹는 패치
    orders = ["1", "2", "3", "d", "12", "ab", "ac", "abc"] + ["".join(p) for p in itertools.permutations("123")] + ["".join(p) for p in itertools.permutations("abcd") if valid(p)] + ["ab3c12", "ab3c21", "3ab12c", "12abc3", "ab3", "3ab", "a3b", "a3", "a31", "a31b", "ab31", "a31bc2", "a31b2c", "y", "y23", "aby23c", "ycab32"]
    with ThreadPoolExecutor(8) as ex:
        B = {o: (g, e, b) for o, g, e, b in ex.map(build, orders)}
    say(all(v[0] for v in B.values()), f"{len(orders)}가지 순서로 모두 붙는다", str({o: v[1] for o, v in B.items() if not v[0]}))
    say(len({B[o][2] for o in B if set(o) in ({"1", "2", "3"}, {"d"})}) == 1, "조각 셋을 어느 순서로 붙여도 = d 한 번")
    full = [o for o in B if set(o) in ({*"abcd"}, {*"abc123"})]
    say(len({B[o][2] for o in full}) == 1, f"a·b·c·d 를 붙이는 {len(full)}가지 순서의 결과 파일이 모두 같다")
    say(len({B[o][2] for o in ("ab3", "3ab", "a3b")}) == 1, "a·b·d3 만 먼저 넣는 길도 순서와 무관하다")
    r = sh(["git", "apply", "-R", str(D["d"])], T / "dabc")
    say(r.returncode == 0 and (T / "dabc" / F).read_bytes() == B["abc"][2], "d 만 떼면 a+b+c 로 돌아온다", r.stderr[:300])
    N = HERE / "test_stage2_gaps.py"
    jobs = [("d", N, {"S2_PARTS": "d1,d2,d3"}), ("abcd", N, {"S2_PARTS": "d1,d2,d3"}), ("a31", N, {"S2_PARTS": "d1,d3"}), ("y23", N, {"S2_PARTS": "d1y,d2,d3"}), ("aby23c", N, {"S2_PARTS": "d1y,d2,d3"}), ("ab3", N, {"S2_PARTS": "d3"}), ("12", N, {"S2_PARTS": "d1,d2"}), ("base", N, {"S2_PARTS": "d1,d2,d3"}),
            ("abcd", Q / "test_stage2_risk_flags.py", {"S2_PARTS": "ab"}), ("abcd", PR / "test_stage2_procedural.py", {}), ("ab3", Q / "test_stage2_risk_flags.py", {"S2_PARTS": "ab"}), ("abc", Q / "test_stage2_risk_flags.py", {"S2_PARTS": "ab"})]
    with ThreadPoolExecutor(5) as ex:
        Rr = list(ex.map(lambda j: sh([sys.executable, str(j[1])], S2_ROOT=str(T / j[0]), **j[2]), jobs))
    cnt = lambda r, c: [x for x in r.stdout.splitlines() if x.startswith("  " + c)]
    for j, r in zip(jobs[:7], Rr[:7]):
        say(r.returncode == 0, f"새 시험 [{j[0]} · {j[2]['S2_PARTS']}]: 통과 {len(cnt(r, '✓'))} · 실패 {len(cnt(r, '✗'))}", "\n".join(cnt(r, "✗")) + r.stderr[-800:])
    say(Rr[7].returncode != 0 and len(cnt(Rr[7], "✗")) > 0, f"새 시험 [고치기 전]: 통과 {len(cnt(Rr[7], '✓'))} · 실패 {len(cnt(Rr[7], '✗'))} — 실패해야 정상", Rr[7].stderr[-500:])
    fa, fc, f3, f0 = (cnt(r, "✗") for r in Rr[8:])
    print("    앞 시험에서 어긋나는 줄 — a·b 시험:", fa, "· c 시험:", fc)
    say(fa == f0 and len(fa) == 1 and "무상증자" in fa[0], "a·b 시험: d 때문에 새로 어긋나는 줄 없음(하나 있는 것은 c 때문에 이미 알려진 줄)", Rr[8].stderr[-300:])
    say(len(fc) == 1 and "유무상증자결정만 있으면" in fc[0], "c 시험: 한 줄만 어긋난다 — d2 를 넣는 날 기대값 '안전' 을 '주의' 로 고친다", "\n".join(fc) + Rr[9].stderr[-300:])
    say(not f3 and Rr[10].returncode == 0, "a·b·d3 만 넣으면 a·b 시험은 그대로 통과", "\n".join(f3))

    sys.path.insert(0, str(PR))
    from proc_lib import A, level   # noqa: E402

    def load_mod(o):
        m = types.ModuleType("m_" + o)
        exec(compile((T / o / F).read_text(encoding="utf-8"), o, "exec"), m.__dict__)
        return m
    nms = [n for (n,) in A.con().execute("SELECT DISTINCT nm FROM t")]
    M = {o: load_mod(o) for o in ("base", "1", "y", "2", "3", "abc", "abcd")}
    L = {o: [level(n, m) for n in nms] for o, m in M.items()}
    for o, b in (("1", "base"), ("y", "base"), ("2", "base"), ("3", "base"), ("abcd", "abc")):
        c = Counter(f"{x} → {y}" for x, y in zip(L[b], L[o]) if x != y)
        good = {"1": {"없음 → 위험", "없음 → 주의"}, "y": {"없음 → 위험", "없음 → 주의"}, "2": {"없음 → 주의"}, "3": set(), "abcd": {"없음 → 위험", "없음 → 주의"}}[o]
        say(set(c) <= good, f"제목 {len(nms):,}종 · {b} → {o}: {dict(c) or '바뀌는 것 없음'} (가벼워지는 것 0)", str(c))
finally:
    def _ro(fn, path, _):
        os.chmod(path, stat.S_IWRITE)
        fn(path)
    shutil.rmtree(T, onerror=_ro)
print("\n" + ("❌ 실패 %d" % bad if bad else "✅ D 초안 검사 통과"))
sys.exit(1 if bad else 0)
