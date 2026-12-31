# -*- coding: utf-8 -*-
"""표시용 패치 초안 둘을 지금 HEAD 의 임시 사본에 붙여 시험한다. 실제 저장소·DB 는 읽기만 한다(네트워크·텔레그램 안 씀).

사용(저장소 맨 위에서):
  python -B -X utf8 research/display_regime_sector_20261231/verify_patches.py <임시 폴더>          붙이기 · 새 시험 · 실제 자료 0-diff — 30초 안팎
  python -B -X utf8 research/display_regime_sector_20261231/verify_patches.py <임시 폴더> --old    위 + 얽힌 기존 시험 12개를 고치기 전/후로 — 2분 안팎(기존 시험 하나가 80~95초)
  --save 를 더하면 출력 예시를 이 폴더의 out/ 에 다시 쓴다
"""
import difflib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
P = {"patch_a_pension60_line.diff": "test_pension60_line.py", "patch_b_sector_dup_line.diff": "test_sector_dup_line.py"}
TOUCH = {"patch_a_pension60_line.diff": {"market_flows_obs.py", "notify_telegram.py", "tests/test_pension60_line.py"},
         "patch_b_sector_dup_line.diff": {"build_dashboard.py", "tests/test_sector_dup_line.py"}}
# 1월에 따로 넣기로 한 초안(P60 · P63 · P69 · 이슈 #11·#12·#13·#17) — 적는 순서가 넣는 순서
OTHERS = ["issue8_15_audit_20261231/patch08_op_account_exact.diff", "issue8_15_audit_20261231/patch15c_alpha_beta_entry_lag.diff", "issue8_15_audit_20261231/patch15b2_verdict_core_official_cap.diff",
          "issue8_15_audit_20261231/patch15a_stage3_request_error.diff", "issue8_15_audit_20261231/patch15a2_newyear_annual.diff",
          "kr_atlas_quickwins_20261229/patch_stage2_a_resume.diff", "kr_stage2_gaps_20261229/patch_stage2_d3_pages.diff",
          "backup_and_adj_guard_20261231/patch_backup_guard.diff", "backup_and_adj_guard_20261231/patch_adj_junction.diff",
          "alert_gaps_20261231/patch11_kis_empty.diff", "alert_gaps_20261231/patch13_silent_steps.diff", "alert_gaps_20261231/patch17_stop_notice.diff",
          "alert_gaps_20261231/patch12a_scoreboard_alert.diff", "alert_gaps_20261231/patch12b_extra_display.diff"]
OLD = ["test_buy_context.py", "test_telegram_scoreboard.py", "test_regime_ad.py", "test_market_flows_obs.py", "test_fin_gap_warning.py", "test_alert_exit_codes.py", "test_batch_alert_paths.py",
       "test_missed_run_warning.py", "test_price_krx_failures.py", "test_marcap_blank.py", "test_krx_public.py", "test_notify_verdict_rules.py"]
bad = 0


def say(ok, text, more=""):
    global bad
    bad += not ok
    print(("  ✓ " if ok else "  ✗ ") + text + (f"\n{more}" if more and not ok else ""), flush=True)


def sh(args, cwd=None, **env):
    return subprocess.run([str(a) for a in args], cwd=cwd, env={**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", **env}, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)


def clone(to):
    """코드·시험만 푼 사본(research/ 는 lib 만 — 판정 상태 파일은 사본에 없다)."""
    for a in (["git", "clone", "-q", "--shared", "--no-checkout", REPO, to], ["git", "-C", to, "sparse-checkout", "set", "--no-cone", "/*.py", "/*.bat", "/*.txt", "/tests/", "/.github/", "/.gitignore", "/research/lib/"], ["git", "-C", to, "checkout", "-q"]):
        r = sh(a); assert r.returncode == 0, r.stderr


def main():
    T = Path(tempfile.mkdtemp(prefix="dr_", dir=sys.argv[1])); A, B, C = T / "base", T / "new", T / "queue"
    try:
        with ThreadPoolExecutor(3) as ex:
            list(ex.map(clone, (A, B, C)))
        apply = lambda where, *a: sh(["git", "apply", *a], where)
        print("기준 커밋", sh(["git", "log", "-1", "--format=%h %cd", "--date=iso"], B).stdout.strip())
        print("\n[1] 붙이기")
        for f in P:
            r = apply(B, "--check", HERE / f); say(r.returncode == 0, f"{f} 하나만 붙음", r.stderr[:400])
            got = set(sh(["git", "apply", "--numstat", HERE / f], B).stdout.split()[2::3]); say(got == TOUCH[f], f"  고치는 파일이 정해 둔 것뿐: {sorted(got)}")
        for order in (list(P)[::-1], list(P)):
            if order == list(P):
                first = sh(["git", "diff"], B).stdout + "".join((B / "tests" / t).read_text(encoding="utf-8") for t in P.values()); sh(["git", "checkout", "-q", "."], B); sh(["git", "clean", "-fdq", "tests"], B)
            for f in order:
                r = apply(B, HERE / f); say(r.returncode == 0, f"차례로 붙이기: {f}", r.stderr[:400])
        say(first == sh(["git", "diff"], B).stdout + "".join((B / "tests" / t).read_text(encoding="utf-8") for t in P.values()), "붙이는 순서가 달라도 결과가 같음")
        n = 0
        for f in OTHERS:
            p = REPO / "research" / f
            if not p.exists():
                say(False, f"{f} 를 못 찾음"); continue
            r = apply(C, p)
            if r.returncode:
                print(f"  · {f}: 지금 HEAD 에 안 붙음(이미 들어갔거나 순서 문제 — 이 초안과는 무관할 수 있음) {r.stderr.strip()[:160]}")
            n += r.returncode == 0
        for f in P:
            r = apply(C, HERE / f); say(r.returncode == 0, f"대기 중인 초안 {n}/{len(OTHERS)}개를 먼저 넣은 뒤에도 붙음: {f}", r.stderr[:400])

        for w in (A, B):                                       # [4] 가 읽을 파일 — 모델 현황은 가짜, 성적표에서는 buy_context 만
            (w / "docs").mkdir(exist_ok=True); (w / "v3_archive").mkdir(exist_ok=True)
            W = lambda n_, o: (w / "docs" / n_).write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")
            W("leaderboard.json", {"status": "ok", "min_oos": 40, "models": [{"model": "가짜", "track": "v3", "oos_days": 1}]})
            W("scoreboard.json", {"buy_context": json.loads((REPO / "docs" / "scoreboard.json").read_text(encoding="utf-8")).get("buy_context")})
            for x in ("data.json", "market_flows_obs.json", "models_registry.json", "signal_board.js"):
                shutil.copyfile(REPO / "docs" / x, w / "docs" / x)
            for q in [REPO / "v3_archive" / f"v3_{m}_{d_}.csv" for d_ in ("20260824", "20261123", "20261127") for m in ("kospi", "kosdaq")]:
                if q.exists():
                    shutil.copyfile(q, w / "v3_archive" / q.name)

        print("\n[2] 새 시험")
        for t in P.values():
            shutil.copyfile(B / "tests" / t, T / t)
        jobs = [(T / t, w, T) for t in P.values() for w in (B, A)] + [(C / "tests" / t, C, C) for t in P.values()]
        watch = [REPO / "history.db", REPO / "docs" / "data.json", REPO / "docs" / "index.html", REPO / "docs" / "market_flows_obs.json", REPO / "docs" / "market_context.json", REPO / "sector_cache.json",
                 REPO.parent / "dh-q7m3k-data" / "ohlcv.db", REPO.parent / "dh-q7m3k-data" / "market_flows_10y.db"]
        st = lambda: [(p.stat().st_size, p.stat().st_mtime_ns) for p in watch]; s0 = st()
        def py(script, cwd, root, *more):                      # 임시 폴더를 작업마다 따로 — 고정된 임시 파일 이름을 쓰는 시험이 있다(test_regime_ad)
            own = tempfile.mkdtemp(prefix="t_", dir=T)
            t0 = time.time(); x = sh([sys.executable, script, *more], cwd, SF_ROOT=str(root), DQ_ROOT=str(root), TEMP=own, TMP=own); took.append((time.time() - t0, Path(script).name)); return x
        took = []; old = [(w, t) for t in OLD for w in (A, B)] if "--old" in sys.argv else []; t1 = time.time()
        with ThreadPoolExecutor(8) as ex:                      # [2]·[3]·[4] 의 실행을 한꺼번에
            fs = [ex.submit(py, HERE / "dump_outputs.py", None, w, w, T / f"out_{w.name}", REPO) for w in (A, B)]
            fo = {j: ex.submit(py, j[0] / "tests" / j[1], j[0], j[0]) for j in old}
            R = list(ex.map(lambda j: py(j[0], j[2], j[1]), jobs)); rs = [f.result() for f in fs]; O = {j: f.result() for j, f in fo.items()}
        print(f"  (시험·출력 {len(jobs) + len(old) + 2}개 · {time.time() - t1:.0f}초 · 가장 긴 것 " + " · ".join(f"{n_} {s_:.0f}초" for s_, n_ in sorted(took)[:-4:-1]) + ")")
        c = lambda r: sum(ln.startswith("  ✓ ") and "docs/market_context" not in ln for ln in r.stdout.splitlines())
        for k, t in enumerate(P.values()):
            a, b, q = R[2 * k], R[2 * k + 1], R[2 * len(P) + k]
            say(a.returncode == 0, f"{t} 고친 뒤 통과({c(a)}항목)", a.stdout[-600:] + a.stderr[-300:])
            say(b.returncode == 1 and "고치기 전 코드" in b.stdout, f"{t} 고치기 전에는 실패(실패해야 정상)", b.stdout[-300:] + b.stderr[-300:])
            say(q.returncode == 0, f"{t} 대기 중인 초안을 다 넣은 사본에서도 통과", q.stdout[-600:] + q.stderr[-300:])

        print("\n[3] 실제 자료 0-diff (읽기 전용)")
        for r in rs:
            say(r.returncode == 0, "출력 만들기", r.stderr[-900:])
        if any(r.returncode for r in rs):
            return
        rd = lambda w, n: (T / f"out_{w}" / n).read_text(encoding="utf-8")
        pa, pb = json.loads(rd("base", "payload.json")), json.loads(rd("new", "payload.json"))
        lines = {m: pb["latest"][m].pop("sector_dup", None) for m in ("kospi", "kosdaq")}
        say(pa == pb and all(lines.values()), "data.json: 새 키 sector_dup 둘을 빼면 전부 같음(순위·점수·등급·버킷·국면)")
        real = json.loads((REPO / "docs" / "data.json").read_text(encoding="utf-8")); real.pop("generated_at")
        say(json.loads(json.dumps(real, default=str)) == pa, "고치기 전 코드가 지금 공개된 data.json 을 그대로 다시 만든다(대조가 진짜 자료 위에서 돈다는 뜻)")
        say(rd("base", "lists.json") == rd("new", "lists.json"), f"지난 목록 {len(json.loads(rd('base', 'lists.json')))}개(날짜×시장)의 상위 30 이 모두 같음")
        fa, fb = json.loads(rd("base", "flows.json")), json.loads(rd("new", "flows.json")); na, nb = fa.pop("note"), fb.pop("note")
        say(fa == fb and na != nb, "market_flows_obs.json: 설명 글(note) 말고는 같음")
        rf = json.loads((REPO / "docs" / "market_flows_obs.json").read_text(encoding="utf-8")); say(rf["markets"] == fa["markets"], "수급 값도 지금 공개된 JSON 과 같음")
        ta, tb = rd("base", "telegram.txt").splitlines(), rd("new", "telegram.txt").splitlines()
        d = [x for x in difflib.ndiff(ta, tb) if x[0] in "+-"]
        e = json.loads(rd("new", "expect.json"))
        say(len(d) == e["lines"] and all(x[0] == "+" for x in d), f"텔레그램 글: 느는 것은 {len(d)}줄뿐, 빠지거나 바뀐 줄 없음"
            + ("" if e["lines"] else f" — 오늘은 붙지 않는 날(코스피 등락과 같은 날짜 {e['same_date']} · 60일 창 {e['w60']}). 글이 종전과 같으면 정상"), "\n".join(d))
        say(rd("base", "telegram_no_flows.txt") == rd("new", "telegram_no_flows.txt") == rd("base", "telegram.txt"), "수급 파일이 없는 날의 글은 고치기 전과 글자까지 같음")
        say(st() == s0, "실제 DB·공개 파일의 크기와 고친 시각이 그대로")

        print("\n[4] 얽힌 기존 시험" + ("" if old else "(이번엔 안 돌림 — --old)") + " — 고치기 전 사본과 항목별로 견준다(docs/leaderboard.json 은 가짜라 자료가 모자라 못 도는 항목은 두 쪽이 똑같이 걸린다)")
        marks = lambda r: [ln for ln in r.stdout.splitlines() if ln.startswith(("  ✓", "  ✗"))]
        for t in OLD if old else []:
            a, b = O[(A, t)], O[(B, t)]; miss = [x.strip() for x in marks(b) if x.startswith("  ✗")]
            say(marks(a) == marks(b) and a.returncode == b.returncode and (b.returncode == 0 or miss), f"{t} — 두 쪽이 같음 · " + (f"통과 {sum(x.startswith('  ✓') for x in marks(b))}항목" if marks(b) else "종료코드 0") + (f" · 두 쪽 다 못 돎 {len(miss)}: {miss}" if miss else ""),
                "\n".join(difflib.unified_diff(marks(a), marks(b), "고치기 전", "고친 뒤", lineterm="")) + b.stderr[-400:])

        print("\n[5] 떼기")
        for f in list(P)[::-1]:
            r = apply(B, "-R", HERE / f); say(r.returncode == 0, f"떼기: {f}", r.stderr[:300])
        say(sh(["git", "diff", "--name-only", "--", ".", ":!docs"], B).stdout == "" and not any((B / "tests" / t).exists() for t in P.values()), "다 떼면 원래 코드와 같음")

        dup = json.loads(rd("new", "dup_history.json"))
        run = str(pb["latest"]["kospi"]["meta"]["run_id"]); ex_ = [f"# 출력 예시 — {run} run (verify_patches.py --save 가 만든다)", "", "[텔레그램 — 모델 현황 칸은 가짜 자료라 비어 있음 · 태그 뺌]", *[re.sub(r"<[^>]+>", "", x) for x in tb],
               "", "[합성 — 코스피 등락만 -7.0% 로 바꾼 날의 모습(실제 있던 날이 아님)]", *rd("new", "telegram_crash.txt").splitlines()[:7],
               "", "[오늘의 과매도 목록 docs/index.html — 표 바로 위 한 줄]", *[f"{m.upper()}: {lines[m]}" for m in lines], "",
               "[최근 거래일의 업종 중복 줄 — '그날' = 그날 저장한 업종 캐시, '지금' = 지금 캐시로 되짚음]", *[f"{a} {b.upper():6} ({c_}) {x}" for a, b, c_, x in sorted(dup)[-20:]], "",
               "[지난 목록 전체에서 가장 많이 겹친 업종의 종목 수 — 날짜×시장 수]"]
        for m in ("kospi", "kosdaq"):
            cnt = {}
            for a, b, c_, x in dup:
                if b == m:
                    k = max([int(v) for v in re.findall(r" (\d+)개(?= ·| \(|$)", x)] or [1]); cnt[k] = cnt.get(k, 0) + 1
            ex_.append(f"{m.upper()}: " + " · ".join(("겹침 없음" if k == 1 else f"{k}개") + f" {v}일" for k, v in sorted(cnt.items())))
        print("\n" + "\n".join(ex_))
        if "--save" in sys.argv:
            (HERE / "out").mkdir(exist_ok=True); (HERE / "out" / f"example_{run}.txt").write_text("\n".join(ex_) + "\n", encoding="utf-8", newline="\n")
    finally:
        shutil.rmtree(T, onerror=lambda fn, path, _: (os.chmod(path, stat.S_IWRITE), fn(path)))


main()                                                        # 도중에 죽으면 아래 줄이 안 찍힌다(✅ 로 잘못 읽히지 않게)
print("\n" + (f"❌ {bad}건" if bad else "✅ 표시용 초안 확인 끝"))
sys.exit(1 if bad else 0)
