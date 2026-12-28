# -*- coding: utf-8 -*-
"""텔레그램 성적표 줄(2026-10-02) — 합성 입력만, 네트워크·운영 DB 미접촉, 전송 없음.

계약:
  A. _scoreboard_row: 40일 끝난 매수분이 있으면 '모델 +x.x%p · n일 · 쉬운 결론', 없으면 '결과 대기 · 결론'.
     결론 말은 리더보드 첫 화면과 같은 뜻(유의=효과 확인됨·기움=확정 못 함·노이즈=차이 없음·역작동=반대로 감·없음=결론 전).
  B. 본문: [2026-10-20 밤] 매일 알림 기본은 성적표 블록 없음(SCOREBOARD_DAILY_V3=False, 링크로 대체) · 스위치를 켜면 종전대로 나온다 · '최근 1개월' 블록은 없다.
  C. 맨 아래 링크는 성적표가 먼저이고, 표시 모델의 목록 페이지가 뒤따른다.
  D. 깨진 입력에도 예외 없이 None/폴백.
  G. [2026-11-29] KRX 비밀번호 기한 알림: 기한 파일(krx_password_due.txt)의 날짜까지 남은 날 3·2 는 열쇠 표시, 1·0·지남과 금요일은 ⚠️, 그보다 멀거나 파일이 없으면 없음.
  F. [2026-11-29] 그날 v3 가 가치 자료 없이 채점됐으면(보관 파일 value_source 가 전부 UNAVAILABLE_OFFLINE) 경고 한 줄 → 첫 줄이 ⚠️.
  H. [2026-12-25 D104] 리더보드가 pending 이어도 경고 줄(배치 단계 실패 등)이 실리고 제목은 '확인 필요'. status 가 ok 면 이 갈래를 타지 않는다.
  E. [2026-11-27] 대형 트랙(ls_t1)의 '판정 가능'은 거래일 수가 아니라 상태 파일의 h60 라벨로(창 닫힌 주간 앵커 8개 전에는 줄 없음).
실행: python tests/test_telegram_scoreboard.py
"""
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
import notify_telegram as nt

fails = 0


def check(name, cond):
    global fails
    print(("  ✓ " if cond else "  ✗ ") + name)
    if not cond:
        fails += 1


R = nt._scoreboard_row
print("A. 한 줄 만들기")
check("완료분 있음 + 유의", R("v30", {"fix": {"n": 38, "exc_mean": 3.84}, "sealed": {"v": "유의"}}) == "v30    +3.8%p · 38일 · 효과 확인됨")
check("두 자리 수익도 폭 유지", R("le_a", {"fix": {"n": 13, "exc_mean": 10.73}, "sealed": {"v": "노이즈"}}) == "le_a  +10.7%p · 13일 · 차이 없음")
check("음수", R("lv_b", {"fix": {"n": 25, "exc_mean": -1.66}, "sealed": {"v": "기움"}}) == "lv_b   -1.7%p · 25일 · 확정 못 함")
check("역작동", R("mom_b", {"fix": {"n": 11, "exc_mean": -1.1}, "sealed": {"v": "역작동"}}).endswith("반대로 감"))
check("완료분 없음 + 판정 전", R("px_a", {"fix": None, "sealed": None}) == "px_a  결과 대기 · 결론 전")
check("성적표에 없는 모델(None)", R("zz_z", None) == "zz_z  결과 대기 · 결론 전")
check("시장 대비 값은 %p 로 적는다(0 도 +0.0%p)", R("v30", {"fix": {"n": 1, "exc_mean": 0.0}}).startswith("v30    +0.0%p · 1일"))
check("깨진 행은 None(예외 없음)", R("v30", {"fix": {"n": "x", "exc_mean": "y"}}) is None)

print("B·C. 본문")
body = nt._status_lines_v3()
txt = "\n".join(body)
check("매일 알림 기본은 성적표 블록 없음(스위치 off)", nt.SCOREBOARD_DAILY_V3 is False and not any(x.startswith("📊 <b>성적표</b>") for x in body))
nt.SCOREBOARD_DAILY_V3 = True; _body_on = nt._status_lines_v3(); nt.SCOREBOARD_DAILY_V3 = False; txt_on = "\n".join(_body_on)
check("스위치 켜면 성적표 블록 나옴", any(x.startswith("📊 <b>성적표</b>") for x in _body_on))
check("판정 일정은 임박(≤3거래일)·판정 가능만", nt.CALENDAR_NEAR_DAYS == 3)
check("매일 알림에 '최근 1개월' 없음", "최근 1개월" not in txt and nt.MONEY_DAILY_V3 is False)
check("표시 모델이 <pre> 안에 순서대로", all(m in txt_on for m in nt.SHOW_V3)
      and [txt_on.index(f"\n{m}") if f"\n{m}" in txt_on else txt_on.index(m) for m in nt.SHOW_V3] == sorted(
          [txt_on.index(f"\n{m}") if f"\n{m}" in txt_on else txt_on.index(m) for m in nt.SHOW_V3]))
msg = nt.build_message()
link = [x for x in msg.split("\n") if x.startswith("🔎")]
check("링크 줄 하나", len(link) == 1)
hrefs = re.findall(r'href="([^"]+)"', link[0]) if link else []
check("성적표(leaderboard.html)가 첫 링크", hrefs and hrefs[0].endswith("/leaderboard.html"))
check("표시 모델 목록 링크가 뒤따름", [h.rsplit("/", 1)[1] for h in hrefs[1:]] == [nt.MODEL_PAGE_V3[m].rsplit("/", 1)[1] for m in nt.SHOW_V3 if m in nt.MODEL_PAGE_V3])
check("'저변동 종목 보기' 문구 없음", "저변동 종목 보기" not in msg)
check("첫 줄은 ✅ 또는 ⚠️", msg.startswith("✅") or msg.startswith("⚠️"))

print("E. 대형 트랙 판정 일정")
S = nt._large_h60_state
_wait = "## 판정\n- **h60: 대기** (두 정의 중 낮은 쪽) — 전 유니버스 **대기**: 창 닫힌 주간 앵커 4/8 · IC 계산분 4 / 시장별 평균 **대기**: 창 닫힌 주간 앵커 5/8 · IC 계산분 4\n- **h120: 대기** — 창 닫힌 주간 앵커 0/8\n"
_done = _wait.replace("h60: 대기", "h60: 기움").replace("4/8", "8/8").replace("5/8", "9/8")
check("대기 상태를 읽는다(두 정의 중 적게 닫힌 쪽)", S(_wait) == ("대기", 4, 8))
check("라벨이 붙으면 그 라벨", S(_done) == ("기움", 8, 8))
check("못 읽으면 None(예외 없음)", S("") is None and S("엉뚱한 글") is None and S("- **h60: 대기** 숫자 없음") is None)
import json as _json, tempfile as _tf
_lb = _json.loads((REPO / "docs" / "leaderboard.json").read_text(encoding="utf-8"))
_has_large = any(m.get("track") == "large" and not m.get("retired") and m["model"] not in nt.SEALED_V2 for m in _lb.get("models", []))
_orig = nt.LARGE_STATUS_MD
with _tf.TemporaryDirectory() as _d:
    _p = Path(_d) / "s.md"
    _p.write_text(_wait, encoding="utf-8"); nt.LARGE_STATUS_MD = _p
    _t_wait = "\n".join(nt._status_lines_v3())
    _p.write_text(_done, encoding="utf-8")
    _t_done = "\n".join(nt._status_lines_v3())
    nt.LARGE_STATUS_MD = Path(_d) / "none.md"
    _t_none = "\n".join(nt._status_lines_v3())
nt.LARGE_STATUS_MD = _orig
_lg_line = lambda t: [x for x in t.split("\n") if "ls_t1" in x and "판정 가능" in x]
check("대기면 'ls_t1 → 판정 가능' 줄 없음", not _lg_line(_t_wait))
check("상태 파일이 없어도 줄 없음(예외 없음)", not _lg_line(_t_none) and "만들기 실패" not in _t_none)
check("라벨이 붙으면(주간 앵커 8개) '판정 가능' 줄" + ("" if _has_large else " — 현역 대형 모델 없음, 건너뜀"), (not _has_large) or bool(_lg_line(_t_done)))

print("F. 가치 자료 없이 채점된 날 경고")
W = nt._value_missing_warning
_origA = nt.V3_ARCHIVE
with _tf.TemporaryDirectory() as _d:
    nt.V3_ARCHIVE = Path(_d)
    def _mk(rid, mkt, vals):
        (Path(_d) / f"v3_{mkt}_{rid}.csv").write_text("ticker,value_score,value_source\n" + "".join(f"{i:06d},0,{v}\n" for i, v in enumerate(vals)), encoding="utf-8")
    _mk("20990101", "kospi", ["UNAVAILABLE_OFFLINE"] * 3); _mk("20990101", "kosdaq", ["UNAVAILABLE_OFFLINE"] * 4)
    _mk("20990102", "kospi", ["PYKRX"] * 3); _mk("20990102", "kosdaq", ["PYKRX"] * 4)
    _mk("20990103", "kospi", ["UNAVAILABLE_OFFLINE"] * 3); _mk("20990103", "kosdaq", ["PYKRX", "UNAVAILABLE_OFFLINE"])
    _mk("20990104", "kospi", ["UNAVAILABLE_OFFLINE"] * 3)
    (Path(_d) / "v3_kospi_20990105.csv").write_text("ticker,value_score\n000001,0\n", encoding="utf-8")
    check("두 시장 모두 가치 자료 없음 → 경고 한 줄(⚠️ 로 시작)", len(W("20990101")) == 1 and W("20990101")[0].startswith("⚠️"))
    check("평소 날 → 경고 없음", W("20990102") == [])
    check("한 시장만 없음 → 그 시장 이름(이슈 #17-4) · 일부만 없는 시장은 안 적음", W("20990103") == ["⚠️ 가치 자료 없음(코스피)"])
    check("보관 파일이 한 시장뿐이고 그게 전부 없음 → 경고", len(W("20990104")) == 1)
    check("보관 파일 없음·칸 없음 → 판단하지 않음(예외 없음)", W("20990199") == [] and W("20990105") == [])
    check("경고 문구는 어림 폭 34 이하(휴대폰)", sum(2 if ord(c) > 0x2E7F else 1 for c in "🔔 " + W("20990101")[0]) <= 34)
nt.V3_ARCHIVE = _origA
check("실제 보관 파일: 20260824·20261123 은 경고, 20261127 은 없음", bool(W("20260824")) and bool(W("20261123")) and W("20261127") == [])

print("G. KRX 비밀번호 기한 알림")
import datetime as _dt
K = nt._krx_password_reminder
with _tf.TemporaryDirectory() as _d:
    _f = Path(_d) / "due.txt"
    _f.write_text("# KRX 비밀번호 기한\n20270224  # 수요일\n", encoding="utf-8")
    D = lambda y, m, d: _dt.date(y, m, d)
    check("4일 전 → 없음", K(D(2027, 2, 20), _f) == [])
    check("3일 전(일요일) → 열쇠 표시, 첫 줄은 그대로", K(D(2027, 2, 21), _f) == ["🔑 KRX 비밀번호 D-3(2/24)"])
    check("2일 전 → 열쇠 표시", K(D(2027, 2, 22), _f) == ["🔑 KRX 비밀번호 D-2(2/24)"])
    check("하루 전 → ⚠️", K(D(2027, 2, 23), _f) == ["⚠️ KRX 비밀번호 D-1(2/24)"])
    check("당일 → ⚠️ 오늘", K(D(2027, 2, 24), _f) == ["⚠️ KRX 비밀번호 오늘(2/24)"])
    check("지난 뒤 → ⚠️ 지남", K(D(2027, 2, 26), _f) == ["⚠️ KRX 비밀번호 지남(2/24)"])
    _f.write_text("20270222\n", encoding="utf-8")   # 월요일이 기한
    check("기한이 월요일이면 금요일(3일 전)에 ⚠️ — 주말엔 배치가 없다", K(D(2027, 2, 19), _f) == ["⚠️ KRX 비밀번호 D-3(2/22)"])
    check("'-' 가 든 날짜도 읽는다", (_f.write_text("2027-02-22\n", encoding="utf-8"), K(D(2027, 2, 21), _f))[1] == ["⚠️ KRX 비밀번호 D-1(2/22)"])
    check("파일 없음·깨진 내용 → 없음(예외 없음)", K(D(2027, 2, 21), Path(_d) / "none.txt") == [] and (_f.write_text("내일\n", encoding="utf-8"), K(D(2027, 2, 21), _f))[1] == [])
    _w = lambda s: sum(2 if ord(c) > 0x2E7F else 1 for c in s)
    _f.write_text("20271231\n", encoding="utf-8")
    check("문구는 어림 폭 34 이하(가장 긴 날짜 12/31 로)", all(_w("🔔 " + K(D(2027, 12, 31) - _dt.timedelta(days=k), _f)[0]) <= 34 for k in (3, 2, 1, 0, -2)))

print("H. 리더보드 갱신 대기인 날")
_origH, _origF, _origC, _origVal, _origK = nt.HERE, nt._freshness_warnings, nt._input_coverage_warnings, nt._value_missing_warning, nt._krx_password_reminder
with _tf.TemporaryDirectory() as _d:
    nt.HERE = Path(_d); (Path(_d) / "docs").mkdir()
    nt._freshness_warnings = lambda: []; nt._input_coverage_warnings = lambda: []; nt._value_missing_warning = lambda run_id=None: []; nt._krx_password_reminder = lambda *a, **k: []
    _lbp = Path(_d) / "docs" / "leaderboard.json"
    _lbp.write_text(_json.dumps({"status": "pending", "reason": "시험"}), encoding="utf-8")
    _m0 = nt.build_message()
    check("pending 만 → 제목 '확인 필요'", _m0.split("\n")[0].startswith("⚠️") and "확인 필요" in _m0.split("\n")[0] and "갱신 대기중" in _m0)
    check("다른 경고가 없으면 🔔 줄 없음", "🔔" not in _m0)
    (Path(_d) / "batch_failed.flag").write_text(" large_score\n", encoding="utf-8")
    nt._freshness_warnings = lambda: ["⚠️ 자료 뒤처짐: 시험"]
    _m1 = nt.build_message()
    check("pending + 실패 단계 + 자료 경고 → 둘 다 본문에 실림", "배치 단계 실패: large_score" in _m1 and "자료 뒤처짐: 시험" in _m1)
    _lbp.write_text(_json.dumps({"status": "ok", "models": []}), encoding="utf-8")
    check("status 는 ok 인데 모델이 비어도 같은 처리", "배치 단계 실패: large_score" in nt.build_message())
nt.HERE, nt._freshness_warnings, nt._input_coverage_warnings, nt._value_missing_warning, nt._krx_password_reminder = _origH, _origF, _origC, _origVal, _origK

print(("\n❌ 실패 %d건" % fails) if fails else "\n✅ test_telegram_scoreboard 통과")
sys.exit(1 if fails else 0)
