# -*- coding: utf-8 -*-
"""'이만큼 빠졌던 때 과거엔 어땠나' 3줄 표시(2026-10-20 밤) — 합성 입력만, DB·네트워크 없음, 전송 없음.

계약:
  A. cell6: 여섯 칸 경계(−10 은 A2, −5 는 A1, 0 은 B, +5 는 C, +10 은 D1), NaN/None/문자 → None.
  B. stats: 40일 끝난 날만 · 사건 = 같은 칸의 날을 40거래일 간격으로 센 것 · '더 빠진 뒤 올랐음' 셈.
  C. lines/block: 사용자 확정 3줄 형식. 사건 5개 미만이면 '표본 부족' 두 줄. 사건의 과반이 손해(플러스 < 50%)일 때만 '과거엔 좋은 자리 아니었음'(평균만 마이너스면 안 붙임).
  D. notify_telegram._regime_block: 성적표 buy_context 없으면 종전 한 줄로 폴백(예외 없음).
실행: python tests/test_buy_context.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
import buy_context as bc

fails = 0


def check(name, cond):
    global fails
    print(("  ✓ " if cond else "  ✗ ") + name)
    if not cond:
        fails += 1


print("A. 칸")
check("경계값", bc.cell6(-17.3) == "A2" and bc.cell6(-10) == "A2" and bc.cell6(-9.9) == "A1" and bc.cell6(-5) == "A1"
      and bc.cell6(-4.2) == "B" and bc.cell6(0) == "B" and bc.cell6(3) == "C" and bc.cell6(5) == "C" and bc.cell6(7) == "D1"
      and bc.cell6(10) == "D1" and bc.cell6(11) == "D2")
check("깨진 입력 → None", bc.cell6(None) is None and bc.cell6(float("nan")) is None and bc.cell6("x") is None)

print("B. 통계")
D = [f"d{i:04d}" for i in range(300)]
r20 = pd.Series(0.0, index=D); b40 = pd.Series(1.0, index=D); idx = pd.Series(100.0, index=D)
for s in (20, 120, 220):
    r20.iloc[s:s + 10] = -12.0; b40.iloc[s:s + 10] = 8.0
b40.iloc[120:130] = -2.0          # 둘째 사건 마이너스
idx.iloc[21:40] = 90.0            # 첫 사건 뒤 20일 안 −10% 더 빠짐
b40.iloc[280:] = np.nan           # 미완결
st = bc.stats(D, r20, b40, idx)
a2 = st["A2"]
check("A2 날 30 · 사건 3 · 플러스 2", a2["n_days"] == 30 and a2["n_events"] == 3 and a2["events_pos"] == 2)
check("더 빠진 사건 1 · 그중 올라온 1", a2["further_n"] == 1 and a2["further_then_up"] == 1)
check("평균 = 사건 평균((8 + −2 + 8)/3) · 전 날 평균은 mean_days", abs(a2["mean"] - (8 - 2 + 8) / 3) < 1e-9 and abs(a2["mean_days"] - (8 * 20 - 2 * 10) / 30) < 1e-9)
check("미완결 20일은 B 에서 빠짐", st["B"]["n_days"] == 270 - 20)
check("없는 칸은 키 없음", "D2" not in st)
check("부모 칸 A = A2+A1 합산", st["A"]["n_days"] == 30 and st["A"]["n_events"] == 3)

print("C. 문구")
st_k = {"events_n": 6, "events_pos": 5, "mean": 12.0, "further_n": 2, "further_then_up": 2}
st_q = {"events_n": 10, "events_pos": 4, "mean": -1.0, "further_n": 7, "further_then_up": 3}
out = bc.block({"kospi": {"r20_pct": -17.3}, "kosdaq": {"r20_pct": -4.2}}, {"kospi": {"A2": st_k}, "kosdaq": {"B": st_q}})
check("코스피 1줄", out[0] == "🧭 코스피 -17.3%")
check("코스피 라벨 줄(시장 전체 기준 표기)", out[1] == "가장 많이 빠진 축 · 시장 전체 기준")
check("코스피 성적 줄(평균)과 플러스 횟수 줄은 따로(2026-11-27 — 휴대폰에서 꺾이지 않게)", out[2] == "· 3년간 6번 → 40일 뒤 평균 +12%" and out[3] == "· 6번 중 5번 플러스")
check("코스피 단서 줄", out[4] == "· 단 2번은 더 떨어진 뒤 올랐음")
check("두 시장 사이 빈 줄", out[5] == "")
check("코스닥 1줄", out[6] == "🧭 코스닥 -4.2%" and out[7] == "보통 수준의 약세 · 시장 전체 기준")
check("코스닥 성적 줄 + 플러스 횟수 + 좋은 자리 아니었음(각각 한 줄)", out[8] == "· 3년간 10번 → 40일 뒤 평균 -1%" and out[9] == "· 10번 중 4번 플러스" and out[10] == "· 과거엔 좋은 자리 아니었음")
check("코스닥 단서 줄(반반이면 풀어 씀)", out[11] == "· 더 떨어진 7번 중 3번만 플러스" and len(out) == 12)
check("전부 플러스면 'N번 다 플러스'", bc.lines("kospi", -17.3, {"events_n": 10, "events_pos": 10, "mean": 8.0})[3] == "· 10번 다 플러스")
_w = lambda s: sum(2 if ord(c) > 0x2E7F else 1 for c in s)   # 어림 폭(한글·전각 2, 그 밖 1)
_big = {"events_n": 61, "events_pos": 34, "mean": -12.4, "further_n": 18, "further_then_up": 10}
check("줄마다 어림 폭 34 이하(11/27 휴대폰에서 34 는 안 꺾임) — 두 자리 숫자·12년", all(_w(x) <= 34 for mk in ("kospi", "kosdaq") for r in (-25, -7, -3, 3, 7, 12) for x in bc.lines(mk, r, _big, years="12년", pos10=9.9)))
check("표본 부족", bc.lines("kospi", 12.0, {"events_n": 3})[2].endswith("표본 부족"))
check("통계 없음 → 과거 기록 아직 없음", bc.lines("kospi", 12.0, None)[2] == "· 과거 기록 아직 없음")
st_a = {"events_n": 9, "events_pos": 9, "mean": 6.8, "further_n": 4, "further_then_up": 4}
outp = bc.block({"kospi": {"r20_pct": -17.3}}, {"kospi": {"A2": {"events_n": 4, "events_pos": 4, "mean": 6.7}, "A": st_a}})
check("사건 4개뿐이면 부모 칸(≤−5%)으로 대체·말도 넓힘(범위 말은 따로 한 줄)", outp[2] == "· 5% 넘게 빠졌던 때 기준" and outp[3] == "· 3년간 9번 → 40일 뒤 평균 +7%" and outp[4] == "· 9번 다 플러스")
check("평균만 마이너스(과반 플러스)면 '좋은 자리 아니었음' 안 붙임", not any("좋은 자리" in x for x in bc.lines("kosdaq", -4.2, {"events_n": 16, "events_pos": 11, "mean": -0.7})))
check("years 인자", bc.block({"kospi": {"r20_pct": -17.3}}, {"kospi": {"A2": st_k}}, years="2년")[2] == "· 2년간 6번 → 40일 뒤 평균 +12%")
check("빈 입력 → []", bc.block({}, {}) == [] and bc.block(None, None) == [])
check("점수 있으면 첫 줄에 9.8/10", bc.block({"kospi": {"r20_pct": -17.3, "pos10": 9.8}}, {"kospi": {"A2": st_k}})[0] == "🧭 코스피 9.8/10 · -17.3%")
check("점수 깨지면 생략", bc.block({"kospi": {"r20_pct": -17.3, "pos10": "x"}}, {"kospi": {"A2": st_k}})[0].startswith("🧭 코스피 -17.3%"))
check("점수 NaN 도 생략", bc.block({"kospi": {"r20_pct": -17.3, "pos10": float("nan")}}, {"kospi": {"A2": st_k}})[0].startswith("🧭 코스피 -17.3%"))
check("깨진 r20 → 건너뜀", bc.block({"kospi": {"r20_pct": "x"}}, {}) == [])

print("D. 텔레그램 폴백")
import notify_telegram as nt
check("_regime_block 은 리스트 또는 None(예외 없음)", isinstance(nt._regime_block(), (list, type(None))))
check("종전 한 줄 함수 유지", nt._regime_ad_text({"kospi": {"r20_pct": -13.0, "label": "급락 뒤", "days": 7}}) == "🧭 시장국면: 코스피 -13.0% 급락 뒤 7일째")

print("E. 🚦 오늘 자리 (2026-12-07 D60 — 텔레그램에서 🧭 두 덩어리를 대신)")
import re
CTX = {"kospi": {"A2": {"events_n": 10, "events_pos": 10, "mean": 8.3}, "A1": {"events_n": 28, "events_pos": 20, "mean": 3.7},
                 "B": {"events_n": 55, "events_pos": 37, "mean": 1.2}, "C": {"events_n": 61, "events_pos": 38, "mean": 2.1},
                 "D1": {"events_n": 34, "events_pos": 21, "mean": 2.2}, "D2": {"events_n": 14, "events_pos": 10, "mean": 3.1}}}
sig = lambda kp, kq=None, ctx=CTX: bc.signal_block({"kospi": {"r20_pct": kp}, **({"kosdaq": {"r20_pct": kq}} if kq is not None else {})}, ctx)
check("칸 → 상태(급락 뒤 win · 급등 뒤 lose · 사이 na · 모르는 칸 None)",
      [bc.signal_state(k) for k in ("A2", "A1", "B", "C", "D1", "D2", "X", None)] == ["win", "win", "na", "na", "lose", "lose", None, None])
check("사이 칸(사용자 확정 문구 12/07)", sig(4.0, 10.5) == [
    "⚪ 오늘은 급락도 급등도 아님", "과거 기준으로 좋지도 나쁘지도 않음", "코스피 +4.0% · 코스닥 +10.5%", "(20거래일 전 대비)",
    "· 과매도 종목이 시장과 비슷했음", "· 시장 자체는 61번 중 38번 플러스"])
check("급락 뒤", sig(-5.9, 2.4) == [
    "🟢 오늘은 급락 뒤", "과거 기준으로 사기 좋았던 자리", "코스피 -5.9% · 코스닥 +2.4%", "(20거래일 전 대비)",
    "· 과매도 종목이 시장보다 +1.9%p", "· 시장 자체는 28번 중 20번 플러스", "· 그래도 손실인 때가 있었음"])
check("급등 뒤", sig(5.5, 16.4) == [
    "🔴 오늘은 급등 뒤", "과거 기준으로 사기 안 좋았던 자리", "코스피 +5.5% · 코스닥 +16.4%", "(20거래일 전 대비)",
    "· 과매도 종목이 시장보다 -1.0%p", "· 시장 자체는 34번 중 21번 플러스"])
deep = sig(-10.9, 0.3)
check("깊은 급락 — 전부 플러스였으면 '손실인 때가 있었음' 대신 '보장은 없음'", deep[4] == "· 과매도 종목이 시장보다 +7.3%p"
      and deep[5] == "· 시장 자체는 10번 다 플러스" and deep[6] == "· 다음에도 그렇다는 보장은 없음" and len(deep) == 7)
check("경계: −5.0 은 급락 뒤 · +5.0 은 사이 · +5.1 은 급등 뒤", sig(-5.0)[0].startswith("🟢") and sig(5.0)[0].startswith("⚪") and sig(5.1)[0].startswith("🔴"))
check("코스닥만 급락이면 주의 한 줄 · 둘 다 급락이면 없음", sig(-3.8, -8.5)[-1] == "· 코스닥만 급락 — 판단 어려움" and not any("코스닥만" in x for x in sig(-6.0, -8.5)))
check("코스닥 값이 없으면 코스피만", sig(4.0)[2] == "코스피 +4.0%")
check("성적표 통계가 없거나 사건 5개 미만이면 '시장 자체는' 줄만 빠짐",
      sig(4.0, 1.0, None) == sig(4.0, 1.0, {}) == sig(4.0, 1.0, {"kospi": {"C": {"events_n": 4, "events_pos": 4}}})
      and len(sig(4.0, 1.0, None)) == 5 and sig(-6.0, 1.0, None)[-1] == "· 그래도 손실인 때가 있었음")
check("사건이 적은 칸은 부모 칸 통계로(종전 pick 규칙)", sig(-12.0, 0.0, {"kospi": {"A2": {"events_n": 3, "events_pos": 3}, "A": {"events_n": 30, "events_pos": 22}}})[5] == "· 시장 자체는 30번 중 22번 플러스")
check("코스피가 없거나 깨지면 [] (부르는 쪽이 🧭 로 물러남)", bc.signal_block({"kosdaq": {"r20_pct": 3.0}}, CTX) == [] and bc.signal_block(None, None) == []
      and bc.signal_block({"kospi": {"r20_pct": "x"}}, CTX) == [] and bc.signal_block({"kospi": {"r20_pct": float("nan")}}, CTX) == [] and bc.signal_block({"kospi": "oops"}, CTX) == [])
_big_ctx = {"kospi": {k: {"events_n": 61, "events_pos": 38} for k in ("A2", "A1", "B", "C", "D1", "D2")}}
check("줄마다 어림 폭 34 이하 — 두 자리 등락·두 자리 횟수", all(_w(x) <= 34 for kp in (-25.5, -12.3, -7.0, -3.0, 3.0, 7.0, 12.5) for kq in (-15.5, 10.5) for x in sig(kp, kq, _big_ctx)))
check("'사라/사지 마라' 같은 지시 말이 없다", not any(w in x for kp in (-12, -7, -3, 3, 7, 12) for x in sig(kp, -9.0) for w in ("사라", "사세요", "사지 마", "매수하")))
js = (REPO / "docs" / "signal_board.js").read_text(encoding="utf-8")
e1 = {m.group(1): (float(m.group(2)), float(m.group(3)), float(m.group(4)))
      for m in re.finditer(r"(A2|A1|B|C|D1|D2):\{n:\d+,mo:\d+,exc:(-?[\d.]+),lo:(-?[\d.]+),hi:(-?[\d.]+)", js)}
check("칸별 숫자가 성적표 🚦 카드(docs/signal_board.js 의 E1)와 같다", e1 == bc.SIGNAL_E1 and len(e1) == 6)
import notify_telegram as nt2, json as _json, tempfile
_old = nt2.HERE
with tempfile.TemporaryDirectory() as td:
    (Path(td) / "docs").mkdir()
    (Path(td) / "docs" / "data.json").write_text(_json.dumps({"regime_ad": {"kospi": {"r20_pct": 4.0, "pos10": 3.7}, "kosdaq": {"r20_pct": 10.5, "pos10": 0.6}}}), encoding="utf-8")
    (Path(td) / "docs" / "scoreboard.json").write_text(_json.dumps({"buy_context": dict(CTX, years="12년")}), encoding="utf-8")
    nt2.HERE = Path(td)
    try:
        rb = nt2._regime_block()
        (Path(td) / "docs" / "data.json").write_text(_json.dumps({"regime_ad": {"kosdaq": {"r20_pct": 10.5, "pos10": 0.6}}}), encoding="utf-8")
        (Path(td) / "docs" / "scoreboard.json").write_text(_json.dumps({"buy_context": {"years": "12년", "kosdaq": {"D2": {"events_n": 23, "events_pos": 18, "mean": 4.4}}}}), encoding="utf-8")
        rb2 = nt2._regime_block()
    finally:
        nt2.HERE = _old
check("텔레그램 블록이 🚦 로 나간다(0~10 점수·🧭 없음)", rb == sig(4.0, 10.5) and not any("🧭" in x or "/10" in x for x in rb))
check("코스피 값이 없는 날은 종전 🧭 형식으로 물러난다", bool(rb2) and rb2[0] == "🧭 코스닥 0.6/10 · +10.5%")

print("\n" + ("❌ 실패 %d" % fails if fails else "✅ test_buy_context 통과"))
sys.exit(1 if fails else 0)
