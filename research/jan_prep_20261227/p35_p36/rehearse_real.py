# -*- coding: utf-8 -*-
"""rehearse_real.py — 정본 스크립트의 main() 을 실제 DB(읽기 전용)로 --show 끝까지 돌려 '돌아가나'만 본다. **값은 어디에도 안 찍는다.**

  lv_e  : 공개된 1차 창(20260901~20261103)만. DB 종가 h20 숫자가 판정문 VERDICT_20261104_lv_e.md 에 있는 글자와 같은지는 예/아니오만.
  ls_t1 : 점수를 run 안에서 종목끼리 뒤섞은 **가짜** 점수 + 실제 가격. 실제 점수로는 한 번도 안 낸다.
출력은 변수로만 받고 종료 코드와 '있어야 할 줄이 있나'만 찍는다. 예외가 나도 종류만 찍는다(메시지로 값이 새지 않게).
실행: python -X utf8 research/jan_prep_20261227/p35_p36/rehearse_real.py [lv_e] [ls_t1]
"""
import contextlib
import io
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verdict_day_notes as N

ASOF = "20261223"          # 공식 종가가 채워진 마지막 날(12/27 현재)
bad = 0


def quiet(fn, argv, prog):
    """main 을 조용히 돌린다 → (종료 코드, 출력 글). 예외는 종류만."""
    buf, keep = io.StringIO(), sys.argv
    try:
        sys.argv = [prog] + argv
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = fn()
    except SystemExit as e:
        rc = f"SystemExit {e.code}"
    except Exception as e:                      # noqa: BLE001
        rc = f"예외 {type(e).__name__}"
    finally:
        sys.argv = keep
    return rc, buf.getvalue()


def say(name, rc, want, txt, need, never=()):
    global bad
    lack = [k for k, p in need.items() if not re.search(p, txt, re.M)]; extra = [p for p in never if re.search(p, txt)]
    good = rc == want and not lack and not extra; bad += not good
    print(f"  {'✓' if good else '✗'} {name}: 종료 {rc}(바라던 것 {want}) · 없는 줄 {lack or '없음'} · 있으면 안 되는 줄 {len(extra)}")


LABEL = r"(유의|기움|노이즈|역작동|대기)"
want = set(sys.argv[1:]) or {"lv_e", "ls_t1"}
if "lv_e" in want:
    print("lv_e — 공개된 1차 창")
    a = ["--start", N.LE.W1_START, "--asof", N.LE.W1_ASOF, "--show"]
    rc, t = quiet(N.LE.main, a, "lv_e")
    say("정본 --show: 1차 창에 남은 '근거 없는 이어짐'(3칸 — 290740·032580)에서 관문이 멈춘다", rc, 4, t, {"건수": r"'근거 없는 이어짐'이 6건 남아"}, (r"라벨: ", r"IC [+-]\d"))
    # 그 뒤의 길을 보려고 **이 연습에서만** 그 칸들을 DB 수익으로 둔다(규칙·MANUAL_ADJ 를 바꾸는 것이 아니다 — 1차 창은 다시 판정하지 않는다)
    org = N.LS.classify_cell; swap = lambda *z, **k: (lambda c: "조정 확인-수동 대조" if c == N.LS.CONT else c)(org(*z, **k)); N.LE.classify_cell = N.VC.classify_cell = swap
    rc, t = quiet(N.LE.main, a, "lv_e")
    say("정본 공식 종가 스크립트 --show(연습용으로 그 칸을 넘긴 뒤)", rc, 0, t, {"1차 창 0-diff": r"0-diff\] 1차 창", "이 창 값 0-diff 일치": r"짝 h20·h10 \(n·평균·날짜 구간\): 정본 도구와 일치", "두 종가 라벨": r"^  공식 종가 라벨: ", "가장 낮은 쪽": r"가장 낮은 쪽: \S+ — 확정은 사용자"}, ("불일치",))
    m = re.search(r"DB 종가 h20: n=\d+  IC ([+-][\d.]+)", t); doc = (N.REPO / "VERDICT_20261104_lv_e.md").read_text(encoding="utf-8")
    if m:
        print(f"    DB 종가 h20 숫자가 공개된 판정문에 있나: {'예' if m[1] in doc or f'{float(m[1]):+.3f}' in doc else '아니오'}")
    rc, t = quiet(lambda: N.main(["--model", "lv_e"] + a + ["--regime", "kospi"]), [], "notes")
    say("보충 스크립트 --show --regime kospi", rc, 0, t, {"국면별 값": r"^  [A-D] .*: n=\d+", "상위 10": r"시장별 상위 10 \d+칸"})
    N.LE.classify_cell = N.VC.classify_cell = org
    rc, t = quiet(N.LE.main, ["--start", N.LE.W1_START, "--asof", ASOF, "--show"], "lv_e")
    say("1차 창 시작 + 2차 창 끝(섞인 창) --show", rc, 2, t, {"안내": r"창이 섞인다"}, (r"라벨: ", r"IC [+-]\d"))

if "ls_t1" in want:
    print("ls_t1 — 뒤섞은 가짜 점수 + 실제 가격")
    real = N.LV.ls_t1_scores

    def fake(con):
        z = real(con).reset_index(drop=True); rng = np.random.default_rng(20261227); z["score"] = z.groupby("run_id")["score"].transform(lambda x: rng.permutation(x.to_numpy())); return z

    N.LV.ls_t1_scores = fake
    try:
        rc, t = quiet(N.LS.main, ["--asof", ASOF, "--drop", "20261118,20261123,20261224", "--show"], "ls_t1")
        say("정본 공식 종가 스크립트 --show", rc, 0, t, {"0-diff 여섯 줄": r"(?s)(요약이 일치.*){6}", "h60 두 종가": rf"^  h60 공식 종가: .*→ {LABEL}", "h60 낮은 쪽": rf"^  h60 두 종가 가운데 낮은 쪽: {LABEL}", "h120 대기": r"^  h120 두 종가 가운데 낮은 쪽: 대기", "11/18 계산 대상 없음": r"20261118: 주간 앵커가 아니다"}, ("불일치",))
        fin = re.search(rf"^  h60 두 종가 가운데 낮은 쪽: {LABEL}", t, re.M)
        big, got = N.do_large, {}
        N.do_large = lambda *a, **k: (lambda o: (got.update(o[1]), o)[1])(big(*a, **k))       # 라벨은 화면에 안 나오므로 반환값에서
        rc, t2 = quiet(lambda: N.main(["--model", "ls_t1", "--asof", ASOF, "--show"]), [], "notes")
        say("보충 스크립트 --show", rc, 0, t2, {"0-diff": r"large_verdict 함수와 일치", "비겹침": r"비겹침 n=\d+", "정한 날 감도": r"정의를 정한 날 앞에 닫힌 앵커를 뺀 값", "9/11 뺀 값": r"h20 20260911 을 뺀 값", "11/18 뺀 값": r"h20 20261118 "}, (r"유의|기움|노이즈|역작동",))
        N.do_large = big; g = got.get(("label", 60)); print(f"    두 스크립트의 h60 가장 낮은 도구 라벨(가짜 점수): {'같음' if fin and g and fin[1] == g[0] else '다름'}")
        bad += not (fin and g and fin[1] == g[0])
    finally:
        N.LV.ls_t1_scores = real
print(f"\n{'통과' if not bad else f'실패 {bad}건'}")
sys.exit(1 if bad else 0)
