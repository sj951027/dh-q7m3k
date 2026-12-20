# -*- coding: utf-8 -*-
"""텔레그램 재무 결손 경고 기준(2026-10-02) — 합성 입력만, 네트워크·운영 DB 미접촉.

계약:
  A. 시장별 결손률이 FIN_GAP_WARN 이상이면 그 시장 이름·건수·비율로 경고 한 줄. 미만이면 없음.
  B. 두 시장을 합치면 10% 아래로 희석되는 날(KOSDAQ 만 빔)도 잡는다 — 2026-10-02 20:10 배치가 그 사례.
  C. 전일도 나빴던 '연속 결손일'에도 울린다(종전 '전일의 2배' 조건 없음).
  D. 시장별 종목 수가 FIN_GAP_MIN_N 미만이면 판단하지 않는다. 입력이 비거나 깨져도 예외 없음.
  E. 경고 줄은 ⚠️ 로 시작한다 → build_message 첫 줄이 '확인 필요'가 된다.
  F. [2026-12-20 D76] 문구는 '연결 실패'와 '자료 없음'을 가른다 — 경고가 뜨는 기준은 그대로(가르는 재료가 있든 없든 같은 날 같은 줄 수).
  G. [2026-12-20 저녁 D78] '자료 없음'은 DART 가 013 으로 답한 행만. 다른 오류 코드는 코드별로 따로 적는다. 코드가 없던 날의 문구는 F 그대로.
실행: python tests/test_fin_gap_warning.py
"""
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


F = nt._fin_gap_lines
print("A. 기준선")
check("상수: 5% · 시장별 30종목", nt.FIN_GAP_WARN == 0.05 and nt.FIN_GAP_MIN_N == 30)
check("평소(1/289, 4/334) → 경고 없음", F({"kospi": (289, 1), "kosdaq": (334, 4)}, {"kospi": (325, 1), "kosdaq": (394, 6)}) == [])
check("평소 최대(7/421 = 1.7%) → 경고 없음", F({"kosdaq": (421, 7)}) == [])
r = F({"kospi": (276, 1), "kosdaq": (296, 50)}, {"kospi": (289, 1), "kosdaq": (334, 4)})
check("KOSDAQ 50/296 → 한 줄", len(r) == 1)
check("  시장·건수·비율·전일", r and "KOSDAQ 50/296 (17%, 전일 1%)" in r[0])
check("  ⚠️ 로 시작(첫 줄 '확인 필요' 조건)", r and r[0].startswith("⚠️ 재무 결손"))
check("경계: 정확히 5%(15/300) → 경고", len(F({"kosdaq": (300, 15)})) == 1)
check("경계 바로 아래(14/300) → 없음", F({"kosdaq": (300, 14)}) == [])

print("B. 합산하면 희석되는 날")
now = {"kospi": (276, 1), "kosdaq": (296, 46)}
tot = sum(v[1] for v in now.values()) / sum(v[0] for v in now.values())
check(f"합산 결손률 {tot:.1%} < 10%(종전 기준 미달)", tot < 0.10)
check("새 기준은 KOSDAQ 으로 잡는다", len(F(now, {"kospi": (289, 1), "kosdaq": (334, 4)})) == 1)

print("C. 연속 결손일")
r = F({"kospi": (224, 0), "kosdaq": (647, 68)}, {"kospi": (220, 0), "kosdaq": (610, 70)})   # 9/03, 전일 9/02 도 11%
check("전일도 나빴어도 울린다(9/03 사례)", len(r) == 1 and "전일 11%" in r[0])

print("D. 가드")
check("시장별 30종목 미만은 판단 안 함(18종목 중 9개)", F({"kospi": (18, 9), "kosdaq": (4, 4)}) == [])
check("두 시장 모두 나쁘면 두 줄(시장 이름순)", [x.split()[3] for x in F({"kosdaq": (300, 60), "kospi": (300, 30)})] == ["KOSDAQ", "KOSPI"])
check("전일 정보 없음 → '전일' 표기 생략", "전일" not in F({"kosdaq": (300, 60)})[0])
check("빈 입력·None", F({}) == [] and F(None) == [] and F({"kosdaq": (300, 60)}, None) != [])
check("깨진 값은 건너뛴다(예외 없음)", F({"kosdaq": (None, None), "kospi": ("x", 1)}) == [])
check("결손 수 None 은 0 으로", F({"kosdaq": (300, None)}) == [])

print("F. 연결 실패 / 자료 없음 가르기(D76)")
now = {"kospi": (55, 3), "kosdaq": (300, 60)}
r0 = F(now)
check("가르는 재료가 없으면 '원인 미확인'", len(r0) == 2 and all("원인 미확인" in x for x in r0))
r = F(now, None, {"kosdaq": 60})                       # kospi 는 연결 실패 행이 없어 사전에 없다 → 0
check("12/15 사례(KOSPI 3/55 · 연결 실패 0) → '자료 없음 3(연결 실패 0)'", "KOSPI 3/55" in r[1] and "DART 에 자료 없음 3(연결 실패 0)" in r[1])
check("  자료 없음뿐이면 '백필이 채움'을 적지 않는다", "백필" not in r[1] and "연결 실패 추정" not in r[1])
check("전부 연결 실패(60/60) → '연결 실패 60' + 백필", "DART 연결 실패 60 ·" in r[0] and "백필이 다음날 채움" in r[0] and "자료 없음" not in r[0])
r = F({"kosdaq": (300, 60)}, None, {"kosdaq": 45})
check("섞인 날 → 둘 다 적는다", "DART 연결 실패 45 · 자료 없음 15" in r[0] and "연결 실패분은 백필이" in r[0])
check("기준은 그대로: 재료가 있어도 줄 수가 같다", len(F(now, None, {"kosdaq": 60})) == len(r0) and F({"kosdaq": (300, 14)}, None, {"kosdaq": 14}) == [])
check("연결 실패 수가 결손 수보다 커도 넘치지 않는다", "연결 실패 60 ·" in F({"kosdaq": (300, 60)}, None, {"kosdaq": 99})[0])
check("모든 줄이 ⚠️ 재무 결손 으로 시작", all(x.startswith("⚠️ 재무 결손") for x in r0 + r))
import sqlite3
mem = sqlite3.connect(":memory:")
mem.execute("CREATE TABLE stage3_final (run_id, market, ocf_pattern, dart_annual_message, dart_q_message, dart_ocf_message)")
mem.executemany("INSERT INTO stage3_final VALUES (?,?,?,?,?,?)", [
    ("R", "KOSDAQ", "데이터없음", "2024 OFS: REQUEST_ERROR after 3 retries", None, None),
    ("R", "KOSDAQ", "데이터없음", "2024 OFS: 013 조회된 데이타가 없습니다.", "REQUEST_ERROR x", None),
    ("R", "KOSDAQ", "데이터없음", "2024 OFS: 013 조회된 데이타가 없습니다.", None, None),
    ("R", "KOSPI", "데이터없음", "2024 OFS: 013 조회된 데이타가 없습니다.", None, None),
    ("R", "KOSPI", "정상", "REQUEST_ERROR 이지만 결손 행이 아님", None, None),
    ("Q", "KOSDAQ", "데이터없음", "REQUEST_ERROR 다른 run", None, None)])
check("연결 실패 세기: 그 run 의 결손 행만 · 세 메시지 칸 어디든", nt._fin_gap_conn(mem, "R") == {"kosdaq": 2, "kospi": 0})
bad = sqlite3.connect(":memory:"); bad.execute("CREATE TABLE stage3_final (run_id, market, ocf_pattern)")
check("메시지 칸이 없으면 None(못 가름) — 예외 없음", nt._fin_gap_conn(bad, "R") is None)

print("G. 오류 코드별로 따로(D78)")
W = nt._fin_gap_why
check("코드가 없으면 F 의 세 문구 그대로", W(3, 0, {}) == W(3, 0) and W(60, 60, None) == W(60, 60) and W(60, 45, {}) == W(60, 45))
r = W(43, 0, {"020": 40})
check("한도 초과(020) 40 + 자료 없음 3 → 섞지 않는다", r.startswith("DART 오류 코드 020 40 · 자료 없음 3 ·") and "백필" not in r)
check("  '자료 없음 43' 으로 뭉치지 않는다", "자료 없음 43" not in r and "연결 실패 0" not in r)
r = W(50, 5, {"020": 40, "800": 2})
check("연결 실패 + 코드 둘 + 자료 없음 → 넷 다 · 코드는 번호순", r.startswith("DART 연결 실패 5 · 오류 코드 020 40 · 오류 코드 800 2 · 자료 없음 3 ·") and r.endswith("연결 실패분은 백필이 다음날 채움"))
check("코드를 못 읽은 행은 '코드 없는 오류'", "코드 없는 오류 2" in W(5, 0, {"?": 2}) and "자료 없음 3" in W(5, 0, {"?": 2}))
check("전부 다른 코드면 '자료 없음'을 적지 않는다", "자료 없음" not in W(40, 0, {"020": 40}))
check("건수가 결손 수를 넘어도 넘치지 않는다", "오류 코드 020 5 ·" in W(5, 0, {"020": 99}) and "자료 없음" not in W(5, 0, {"020": 99}))
r = F({"kosdaq": (300, 60), "kospi": (55, 3)}, None, {"kosdaq": 0, "kospi": 0}, {"kosdaq": {"020": 60}})
check("줄 만들기: 시장별로 코드가 붙는다 · 기준은 그대로(두 줄)", len(r) == 2 and "오류 코드 020 60" in r[0] and "DART 에 자료 없음 3(연결 실패 0)" in r[1])
mem.executemany("INSERT INTO stage3_final VALUES (?,?,?,?,?,?)", [
    ("R", "KOSDAQ", "데이터없음", "2024 OFS: 020 요청 제한을 초과하였습니다.", None, None),
    ("R", "KOSDAQ", "데이터없음", "2024 OFS: 020 요청 제한을 초과하였습니다.", None, None),
    ("R", "KOSPI", "데이터없음", "연간 영업이익을 찾지 못함", None, None),
    ("R", "KOSPI", "데이터없음", "2024 CFS: 0130 아님", None, None)])
c2, o2 = nt._fin_gap_kinds(mem, "R")
check("세기: 연결 실패는 그대로 · 013 은 따로 안 센다 · 020 은 코드별 · 코드 못 읽으면 '?'", c2 == {"kosdaq": 2, "kospi": 0} and o2 == {"kosdaq": {"020": 2}, "kospi": {"?": 2}})
check("_fin_gap_conn 은 첫째 값과 같다", nt._fin_gap_conn(mem, "R") == c2)
check("칸이 없으면 (None, None)", nt._fin_gap_kinds(bad, "R") == (None, None))

print(("\n❌ 실패 %d건" % fails) if fails else "\n✅ test_fin_gap_warning 통과")
sys.exit(1 if fails else 0)
