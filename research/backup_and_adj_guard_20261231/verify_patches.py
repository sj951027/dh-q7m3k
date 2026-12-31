# -*- coding: utf-8 -*-
"""패치 초안 둘을 지금 HEAD 의 임시 사본에 붙여 시험한다. 실제 저장소·운영 DB·백업 폴더는 읽기만 한다. 2~6분(다른 시험과 겹치면 길다).

사용: python -X utf8 verify_patches.py <임시 폴더> [백업 폴더]      (백업 폴더를 주면 점검표를 실제 자료로도 대조 — 이름·크기만 읽는다)
순서: ① 각각·둘 다 붙는지 ② 새 시험: 고친 뒤 통과 / 고치기 전 실패 ③ 얽힌 기존 시험 ④ 0-diff: 점검표의 기존 줄·경고·되감기, 재조정이 없는 종목의 적재 결과
      ⑤ 감지 규칙을 지난 실행 전부에 되짚기 ⑥ 떼면 원래대로
tests/run_tests.py 의 목록은 패치에 넣지 않았다(두 패치가 이웃 줄을 고쳐 서로 안 붙는다) → 적용할 때 새 시험 이름 셋을 손으로 더한다(REPORT §5).
"""
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DATA = REPO.parent / "dh-q7m3k-data"
P = {"backup": "patch_backup_guard.diff", "adj": "patch_adj_junction.diff"}
NEW = ["test_backup_age.py", "test_backup_reopen.py", "test_adjust_junction.py"]
OLD = ["test_index_source.py", "test_kis_flows_targets.py", "test_earnings_incr.py", "test_backup_verified.py", "test_data_health.py", "test_extra_ohlcv_readjust.py", "test_extra_ohlcv_targets.py", "test_close_revision_detail.py",
       "test_universe_fallback.py", "test_price_krx_failures.py", "test_alert_exit_codes.py", "test_batch_alert_paths.py"]
bad = 0


def say(ok, text, more=""):
    global bad
    bad += not ok
    print(("  ✓ " if ok else "  ✗ ") + text + (f"\n{more}" if more and not ok else ""), flush=True)


def sh(args, cwd=None, **env):
    return subprocess.run(args, cwd=cwd, env={**os.environ, "PYTHONUTF8": "1", **env}, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)


def clone(to):
    """코드·시험만 푼 사본(docs·연구 자료까지 풀면 느리다)."""
    r = sh(["git", "clone", "-q", "--shared", "--no-checkout", str(REPO), str(to)])
    if r.returncode == 0:
        r = sh(["git", "sparse-checkout", "set", "--no-cone", "/*.py", "/*.bat", "/*.txt", "/tests/", "/.github/", "/research/lib/"], to)
    return r if r.returncode else sh(["git", "checkout", "-q"], to)


HEALTH = r"""
import sys, json, os
from pathlib import Path
sys.path.insert(0, sys.argv[1]); RL = Path(sys.argv[2])
import data_health as m
m.SECTOR_CACHE = RL / "sector_cache.json"; m.SKIP_DATES = RL / "skip_dates.txt"; m.DOCS_DIR = RL / "docs"
if hasattr(m, "DART_DIR"): m.DART_DIR = RL / "research" / "dart_history"
r, ref, w = m.run()
print(json.dumps({"rows": r, "ref": ref, "w": w, "tg": m.telegram_lines(), "back": [m.run(asof=a) for a in ("20261006_2359", "20260911_2359", "20261118_2359")]}, ensure_ascii=False))
"""


def main():
    base = Path(sys.argv[1]); bk = sys.argv[2] if len(sys.argv) > 2 else None
    T = Path(tempfile.mkdtemp(prefix="bag_", dir=base))
    try:
        with ThreadPoolExecutor(2) as ex:
            for r in ex.map(clone, (T / "base", T / "new")):
                assert r.returncode == 0, r.stderr
        A, B = T / "base", T / "new"
        print("기준 커밋", sh(["git", "log", "-1", "--format=%h %cd", "--date=iso"], B).stdout.strip())
        for k, f in P.items():
            r = sh(["git", "apply", "--check", str(HERE / f)], B); say(r.returncode == 0, f"{f} 하나만 붙음", r.stderr[:500])
        for f in P.values():
            r = sh(["git", "apply", str(HERE / f)], B); say(r.returncode == 0, f"{f} 차례로 붙음", r.stderr[:500])
        if bad:
            return
        for n in NEW:
            shutil.copyfile(B / "tests" / n, T / n)
        jobs = [(n, "new") for n in NEW + OLD] + [(n, "base") for n in NEW]
        import json
        env = dict(OHLCV_DB=str(DATA / "ohlcv.db"), HISTORY_DB=str(REPO / "history.db"), EARNINGS_DB=str(DATA / "earnings.db"), MARKET_FLOWS_DB=str(DATA / "market_flows_10y.db"), BACKUP_DIR=bk or "", BACKUP_OHLCV="full")
        (T / "h.py").write_text(HEALTH, encoding="utf-8"); hx = ThreadPoolExecutor(2)      # 점검표 대조는 시험과 나란히
        live = [hx.submit(sh, [sys.executable, str(T / "h.py"), str(T / t), str(REPO)], T, **env) for t in ("base", "new")] if bk else []
        with ThreadPoolExecutor(8) as ex:
            R = dict(zip(jobs, ex.map(lambda j: sh([sys.executable, str(T / j[0] if j[1] == "base" else B / "tests" / j[0])], cwd=T / j[1], SF_ROOT=str(T / j[1])), jobs)))
        for n in NEW:
            a, b = R[(n, "new")], R[(n, "base")]; c = lambda r, x: sum(ln.startswith("  " + x) for ln in r.stdout.splitlines())
            say(a.returncode == 0, f"{n} 고친 뒤 통과({c(a, '✓')})", a.stdout[-600:] + a.stderr[-300:])
            say(b.returncode != 0, f"{n} 고치기 전에는 실패(실패해야 정상 — 통과 {c(b, '✓')} · 실패 {c(b, '✗')})")
        for n in OLD:
            a = R[(n, "new")]; say(a.returncode == 0, f"기존 {n} 통과", a.stdout[-500:] + a.stderr[-300:])

        if bk:                                                   # ④ 점검표 — 실제 자료(읽기 전용)
            x, y = (f.result() for f in live)
            say(x.returncode == y.returncode == 0, "점검표 실행", x.stderr[-300:] + y.stderr[-300:])
            a, b = json.loads(x.stdout), json.loads(y.stdout)
            say(b["rows"][:-2] == a["rows"] and [r["key"] for r in b["rows"][-2:]] == ["backup", "dart_copy"], f"점검표: 기존 {len(a['rows'])}줄 같음 · 맨 끝 두 줄만 늘어남")
            say(b["w"][:len(a["w"])] == a["w"] and b["back"] == a["back"], "점검표: 기존 경고와 되감기 3건 같음")
            say(not any(s in y.stdout for s in (bk, Path(bk).parent.name, os.environ.get("USERNAME", "\0"))), "백업 폴더 경로·사용자 이름이 안 나옴")
            for r in b["rows"][-2:]:
                print(f"      지금 자료로는: {r['name']} | {r['status']} | {r['note']}")
            print("      새로 뜨는 경고:", [w for w in b["w"] if w not in a["w"]])

        sys.path.insert(0, str(B)); import universe_ohlcv as U; import pandas as pd            # ⑤ 되짚기: 창 첫날 = 이웃한 두 행의 받은 때가 다른 자리
        con = sqlite3.connect(f"{(DATA / 'ohlcv.db').resolve().as_uri()}?mode=ro", uri=True)
        prev, n, hit, near = {}, 0, [], []
        for t, d, c, g, f in con.execute("SELECT ticker,date,close,change_pct,fetched_at FROM daily_ohlcv ORDER BY ticker,date"):
            p = prev.get(t); prev[t] = (c, f)
            if p and p[0] and c and g is not None and p[1] != f:
                n += 1; df = None
                if abs(c / (1 + g) - p[0]) > U.JUNCTION_WON:
                    hit.append((t, d, c, g))
                elif n % 400 == 0:
                    near.append((t, d, c, g))
        J = lambda r: U.junction_broken(con, r[0], pd.DataFrame({"Close": [r[2]], "Change": [r[3]]}, index=pd.to_datetime([r[1]])))
        want = {ln.split(",")[0] for ln in (HERE / "out" / "breaks.csv").read_text(encoding="utf-8-sig").splitlines()[1:]}
        say({h[0] for h in hit} == want and all(J(h) for h in hit), f"되짚기: 창 경계 {n:,}곳 가운데 걸린 {len(hit)}곳 = breaks.csv 의 종목과 같음(패치 함수로도 True)")
        say(not any(J(r) for r in near), f"되짚기: 안 걸려야 할 경계 표본 {len(near)}곳은 패치 함수도 False")
        con.close(); sys.modules.pop("universe_ohlcv", None)
        for f in reversed(list(P.values())):
            r = sh(["git", "apply", "-R", str(HERE / f)], B); say(r.returncode == 0, f"{f} 떼기", r.stderr[:300])
        say(sh(["git", "status", "--porcelain", "--untracked-files=no"], B).stdout == "", "다 떼면 원래 코드와 같음")
    finally:
        def _ro(fn, path, _):
            os.chmod(path, stat.S_IWRITE); fn(path)
        shutil.rmtree(T, onerror=_ro)
        print("\n" + (f"❌ {bad}건" if bad else "✅ 패치 초안 확인 끝"))


main()
sys.exit(1 if bad else 0)
