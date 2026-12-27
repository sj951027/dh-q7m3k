# -*- coding: utf-8 -*-
"""판정 도구를 패치 전·후 사본에서 실제 DB(읽기 전용)로 돌려 출력이 글자까지 같은지만 본다.
출력은 메모리에서만 견주고 '같음/다름'·줄 수·종료코드만 찍는다(판정 전 값이 있을 수 있다).
자리바꿈은 50회로 줄인다(정본 2,000회는 한 번에 10분 넘게 걸린다 — 같은 seed 라 같은 길을 덜 돌 뿐).
사용: python -X utf8 zero_diff_tools.py <실제 저장소> <전 사본> <후 사본> [고를 이름 일부]   (환경변수 PRE = 도구 앞에 붙일 명령)"""
import os, re, shlex, subprocess, sys, time
from pathlib import Path
real, base, new = (Path(x).resolve() for x in sys.argv[1:4]); pick = sys.argv[4] if len(sys.argv) > 4 else ""
HERE = Path(__file__).resolve().parent
if any(x == real or real in x.parents for x in (base, new)) or base == new:
    sys.exit("멈춤: <전>·<후> 는 저장소 밖의 서로 다른 임시 사본이어야 한다(이 도구는 사본의 상태 파일·docs json 을 지웠다가 다시 만든다)")
JOBS = [  # (이름, 스크립트, 인자, 도구가 쓰는 파일)
    ("v32a 판정 도구 · 끝난 창 12/21 + 결손일 뺀 값", "research/verdict_v32a_20261116.py", ["--asof", "20261221", "--drop", "20261123", "--perm", "50"], []),
    ("v32a 판정 도구 · 고치기 전 사본 값", "research/verdict_v32a_20261116.py", ["--asof", "20261221", "--before-fix", "--perm", "0"], []),
    ("v32a 공식 종가 · 개수만", "research/verdict_v32a_official_close_20261220.py", ["--asof", "20261221"], []),
    ("ls_t1 판정 도구(상태 파일 포함)", "large_verdict.py", [], ["research/large_verdict_status.md"]),
    ("lv_e 판정 도구 · 끝난 1차 창", "research/verdict_lv_e_w2_20261116.py", ["--start", "20260901", "--asof", "20261103", "--interim", "--drop", "20260911", "--perm", "50"], []),
    ("lv_e 판정 도구 · 2차 창(중간값 없이)", "research/verdict_lv_e_w2_20261116.py", [], []),
    ("ls_t1 공식 종가 · 개수만", "research/verdict_ls_t1_official_close_20261224.py", ["--asof", "20261223"], []),
    ("lv_e 공식 종가 · 개수만", "research/verdict_lv_e_official_close_20261224.py", ["--asof", "20261223"], []),
    ("리더보드 전체(model_ic · 모든 모델)", "leaderboard.py", [], ["docs/leaderboard.json", "docs/leaderboard_history.json"]),
]


def norm(t, root):
    for s in (str(root), root.as_posix(), str(root).replace("\\", "\\\\")):
        t = t.replace(s, "<사본>")
    return re.sub(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d(\.\d+)?)?", "<시각>", t).replace("\r\n", "\n")


def run(root, script, args, files):
    old = {f: (root / f).read_bytes() for f in files if (root / f).exists()}
    for f in files:                                     # 묵은 파일을 '같음'으로 세지 않게 먼저 치운다(끝나면 원래 바이트로 되돌린다)
        (root / f).unlink(missing_ok=True)
    while True:
        r = subprocess.run([*shlex.split(os.environ.get("PRE", "")), sys.executable, "-X", "utf8", str(HERE / "run_ro.py"), str(real), str(root), script, *args], capture_output=True, stdin=subprocess.DEVNULL)
        if r.returncode != 75:                          # 75 = PRE 의 차례 기다리기가 끝난 것 — 다시 줄을 선다
            break
    out = [norm(re.sub(r"^\[heavy\].*\n", "", r.stdout.decode("utf-8", "replace").replace("\r\n", "\n"), flags=re.M), root)]
    made = 0
    for f in files:
        p = root / f
        if p.exists():
            made += 1; out.append(norm(p.read_text(encoding="utf-8"), root)); p.unlink()
    for f, b in old.items():
        (root / f).write_bytes(b)
    return r.returncode, out, made


bad = 0
for name, script, args, files in JOBS:
    if pick and pick not in name:
        continue
    t0 = time.time()
    a, b = run(base, script, args, files), run(new, script, args, files)
    la, lb = ("\n".join(x[1]).split("\n") for x in (a, b))
    same = a == b; ran = a[0] == 0 and b[0] == 0; bad += not (same and ran)
    diff = "" if same else f" · 달라진 줄 {sum(x != y for x, y in zip(la, lb)) + abs(len(la) - len(lb))}"
    print(f"{'✓' if same and ran else '✗'} {name}: {'같음' if same else '다름'} · {len(la)}줄 · 쓴 파일 {a[2]}/{len(files)} · 종료코드 {a[0]}/{b[0]}{diff} · {time.time() - t0:.0f}초", flush=True)
print("✅ 판정 도구 출력 0-diff" if not bad else f"❌ {bad}건")
sys.exit(1 if bad else 0)
