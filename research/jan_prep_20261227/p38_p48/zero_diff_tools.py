"""판정 도구 전후 대조 — 출력은 메모리에서만 견주고 '같음/다름·달라진 줄의 종류와 개수'만 찍는다(값·라벨은 안 찍는다).
사용: python -X utf8 zero_diff_tools.py <임시 작업 폴더> [large]   (large = large_verdict.py 만 · 없으면 나머지 여섯. DB 는 읽기 전용, 도구가 쓰는 파일은 버린다)"""
import re, subprocess, sys, time
from collections import Counter
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8"); HERE = Path(__file__).resolve().parent; S = Path(sys.argv[1]).resolve(); S.mkdir(exist_ok=True)
def clones(W, patch, new):
    """작업 폴더에 고치기 전(base)·후 사본을 만든다(있으면 그대로 쓴다)."""
    for x in ("base", new):
        if not (W / x).exists():
            subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(HERE.parents[2]), str(W / x)], check=True)
            if x == new: subprocess.run(["git", "apply", str(HERE / patch)], cwd=W / x, check=True)
clones(S, "patch48_late_days.diff", "B")
def go(x, args):
    t = time.time(); p = subprocess.run([sys.executable, "-B", "-X", "utf8", str(HERE / "run_ro.py"), str(S / x), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    err = re.findall(r"^(\w*(?:Error|Exception|Changed|Locked))\b", p.stderr, re.M)[-1:]
    return p.returncode, re.sub(r"생성 \d{4}-\d\d-\d\d \d\d:\d\d", "생성 T", p.stdout.replace(str(S / x), "ROOT")).splitlines(), err, time.time() - t
def kind(l):
    for k, r in (("결손일 알림 줄", r"^\s*(\[결손일\] )?창 안 결손일|^\s*결손일:|^\s*\[결손일\]"), ("사후 적재 알림 줄", r"창 안 사후 적재일"), ("인자에 빠진 뺀 값 안내", r"인자에 빠진 뺀 값|--drop 에 없는 결손일"), ("절 제목", r"^#|^==="),
                 ("결손일 감도 — 계산 대상 없음", r"주간 앵커가 아니다 → 계산 대상 없음"), ("사후 적재 — 주간 앵커인지", r"\*\*주간 앵커다\*\*|주간 앵커가 아니다 → 주간 판정"), ("사후 적재 — 창이 아직 안 닫힘", r"일간 · \d{8}: 그 run 의 창이 아직"), ("사후 적재 — 뺀 일간 값", r"일간 · \d{8} 을 뺀 값"), ("빈 줄", r"^\s*$")):
        if re.search(r, l): return k
    return "그 밖"
T = [("large_verdict.py", ["large"])] if "large" in sys.argv else [
    ("lv_e 2차 창 도구(정본) --asof 20261223", ["research/verdict_lv_e_w2_20261116.py", "--asof", "20261223"]),
    ("lv_e 공식 종가 --asof 20261223(값 잠김)", ["research/verdict_lv_e_official_close_20261224.py", "--asof", "20261223"]),
    ("ls_t1 공식 종가 --list(값 잠김)", ["research/verdict_ls_t1_official_close_20261224.py", "--asof", "20261223", "--list"]),
    ("v32a 도구 --asof 20261221(끝난 판정)", ["research/verdict_v32a_20261116.py", "--asof", "20261221", "--perm", "0"]),
    ("공통 틀 lv_e_w2", ["research/verdict_common_20261226.py", "--spec", "lv_e_w2", "--asof", "20261223"]),
    ("공통 틀 v32a", ["research/verdict_common_20261226.py", "--spec", "v32a", "--asof", "20261221"])]
for name, args in T:
    a, b = go("base", args), go("B", args); ca, cb = Counter(a[1]), Counter(b[1]); add, rem = cb - ca, ca - cb
    keep = [l for l in a[1] if not rem[l]] == [l for l in b[1] if not add[l]]
    print(f"[{name}] 종료 {a[0]}→{b[0]} {a[2]}{b[2]} · 줄 {len(a[1])}→{len(b[1])} · 나머지 줄과 순서 {'같음' if keep else '다름'} · {a[3]:.0f}초→{b[3]:.0f}초")
    print("    늘어난 줄:", dict(Counter(kind(l) for l in add.elements())), "| 없어진 줄:", dict(Counter(kind(l) for l in rem.elements())), flush=True)
    if "large" in sys.argv:
        days = Counter((re.search(r"\d{8}", l) or [""])[0] for l in add.elements() if kind(l) not in ("절 제목", "빈 줄")); print("    늘어난 줄의 날짜:", dict(sorted(days.items())), "· 주간 앵커로 적힌 날:", sorted({re.search(r"\d{8}", l)[0] for l in add if "**주간 앵커다**" in l}))
        cut = lambda L: L[:next(i for i, l in enumerate(L) if l.startswith("## 감도 — 결손일"))]; tail = lambda L: L[next(i for i, l in enumerate(L) if l.startswith("## 참고 — 시장별")):]
        print("    판정 표·판정 줄·D44 감도(결손일 절 앞):", "같음" if cut(a[1]) == cut(b[1]) else "다름", "· 시장별 참고 뒤:", "같음" if tail(a[1])[:-1] == tail(b[1])[:-1] else "다름")
