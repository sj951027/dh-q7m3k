# -*- coding: utf-8 -*-
"""영업이익 자리에 '영업외손익'을 읽지 않는가(이슈 #8) — 가짜 재무 응답만. 네트워크·운영 DB·재무 캐시는 건드리지 않는다.

계약: 영업외손익(dart_NonOperatingProfitLoss)은 어디에 있어도 영업이익으로 집지 않는다 · 진짜 영업이익 id 는 접두어 셋 다 집는다 ·
      id 로 못 찾으면 종전처럼 이름으로 · 다른 표(sj_div)의 같은 id 는 안 집는다 · id 가 없는 주요계정 응답은 종전 그대로 ·
      연간·분기 값(금액·YoY)도 진짜 영업이익 줄에서 나온다 · 영업외손익뿐이면 별도재무·주요계정으로 넘어가고 그래도 없으면 빈칸.
      시험에 쓴 계정 id·이름은 실제 재무 응답에서 나온 것(2026-12-31 전수).
실행: python -X utf8 tests/test_stage3_op_account.py   (다른 폴더의 코드를 시험하려면 환경 변수 DQ_ROOT)
"""
import os
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
REPO = Path(os.environ.get("DQ_ROOT") or Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(REPO))
os.environ["DART_API_KEY"] = ""      # 키 불필요 — 호출하는 함수는 아래에서 전부 가짜로 바꾼다
import stage3_fundamental_momentum_v2_6 as S3   # noqa: E402

fails = 0


def check(name, cond):
    """cond 는 함수 — 예외도 실패로 센다(고치기 전 코드에서도 끝까지 돌게)."""
    global fails
    try:
        ok, info = bool(cond()), ""
    except Exception as e:
        ok, info = False, f"  ({type(e).__name__}: {e})"
    print(("  ✓ " if ok else "  ✗ ") + name + info)
    fails += not ok


def line(aid, nm, now, prev, sj="CIS", **kw):
    return {"account_id": aid, "account_nm": nm, "sj_div": sj, "thstrm_amount": str(now), "frmtrm_amount": str(prev), "frmtrm_q_amount": str(prev), **kw}


E = 10 ** 8
NON = line("dart_NonOperatingProfitLoss", "영업외손익", -30 * E, 10 * E)
DART = line("dart_OperatingIncomeLoss", "영업이익(손실)", 120 * E, 100 * E)
IFRS = line("ifrs-full_ProfitLossFromOperatingActivities", "영업이익", 120 * E, 100 * E)
IFRS_OLD = line("ifrs_ProfitLossFromOperatingActivities", "영업이익", 120 * E, 100 * E)
SELF = line("-표준계정코드 미사용-", "영업이익", 120 * E, 100 * E)
SELF_NO = line("-표준계정코드 미사용-", "Ⅴ.영업이익(손실)", 120 * E, 100 * E)
CONT = line("-표준계정코드 미사용-", "계속영업이익(손실)", 70 * E, 60 * E)
SALES = line("ifrs-full_Revenue", "매출액", 900 * E, 800 * E)
CF = line("ifrs-full_CashFlowsFromUsedInOperatingActivities", "영업활동현금흐름", 90 * E, 80 * E, sj="CF")
find = S3.find_operating_profit

print("[1] 영업외손익이 있어도 진짜 영업이익을 집는다")
check("영업외손익이 앞 · dart 영업이익", lambda: find([SALES, NON, DART]) is DART)
check("영업외손익이 뒤", lambda: find([SALES, DART, NON]) is DART)
check("영업외손익이 앞 · ifrs-full 영업이익", lambda: find([NON, IFRS]) is IFRS)
check("영업외손익이 앞 · ifrs 영업이익(옛 접두어)", lambda: find([NON, IFRS_OLD]) is IFRS_OLD)
check("영업외손익만 id 가 있고 영업이익은 이름으로만", lambda: find([NON, SELF]) is SELF)
check("영업외손익만 id 가 있고 영업이익 이름에 번호가 붙음", lambda: find([NON, SELF_NO]) is SELF_NO)
check("영업외손익만 있으면 None", lambda: find([SALES, NON]) is None)
check("이름이 '영업외수익'·'기타손익'이어도 None", lambda: find([dict(NON, account_nm="영업외수익"), dict(NON, account_nm="기타손익")]) is None)

for nm in ("영업외손익", "기타영업외손익", "영업외손익 합계", "Ⅵ.영업외손익", "영업외순이익(손실)", "영업외이익(손실)", "영업외손실", "순기타수익(비용)", "기타손익", "기타이익및손실", "금융손익", "외환손익"):
    check(f"실제로 나온 이름 '{nm}' 도 안 집고 뒤의 영업이익을 집는다", lambda: find([dict(NON, account_nm=nm)]) is None and find([dict(NON, account_nm=nm), SELF_NO]) is SELF_NO)
for aid in ("DART_NONOPERATINGPROFITLOSS", "dart_nonoperatingprofitloss", " dart_NonOperatingProfitLoss "):
    check(f"영업외손익 id 의 대소문자·공백이 달라도 안 집는다({aid!r})", lambda: find([dict(NON, account_id=aid), DART]) is DART and find([dict(NON, account_id=aid)]) is None)

print("[2] 종전과 같아야 하는 것")
for k in (DART, IFRS, IFRS_OLD):
    check(f"id 가 이름보다 먼저 — 이름이 낯설어도 id 로({k['account_id']})", lambda: find([SELF, dict(k, account_nm="영업활동으로부터의 순손익")])["account_id"] == k["account_id"])
check("이름만 있는 응답(표준계정코드 미사용)", lambda: find([SALES, SELF]) is SELF)
check("정확한 이름이 먼저 — '계속영업이익(손실)'이 앞에 있어도 '영업이익'", lambda: find([SALES, CONT, SELF]) is SELF)
check("같은 id 줄이 둘이면 앞줄", lambda: find([DART, dict(DART, thstrm_amount="1")]) is DART and find([dict(IFRS, account_nm="영업손익"), IFRS])["account_nm"] == "영업손익")
check("현금흐름표·자본변동표에 있는 같은 id 는 안 집는다", lambda: find([dict(DART, sj_div="CF"), dict(DART, sj_div="SCE")]) is None)
check("다른 표의 같은 id 를 지나 손익계산서 줄을 집는다", lambda: find([dict(DART, sj_div="CF"), IFRS]) is IFRS)
check("빈 응답은 None", lambda: find([]) is None and find(None) is None)
single = [{"account_nm": "매출액", "sj_div": "IS", "thstrm_amount": "1"}, {"account_nm": "영업이익", "sj_div": "IS", "thstrm_amount": "2"}]
check("주요계정 응답(account_id 없음)", lambda: find(single) is single[1])
check("주요계정 응답(account_id·sj_div 가 빈 값)", lambda: find([dict(single[1], account_id=None, sj_div="")])["thstrm_amount"] == "2")

for aid in ("dart_operatingincomeloss", " dart_OperatingIncomeLoss", "IFRS-FULL_PROFITLOSSFROMOPERATINGACTIVITIES", "", None, "-표준계정코드 미사용-", "ifrs_GrossProfit", "ifrs-full_Revenue"):
    x = dict(DART, account_id=aid)
    check(f"영업이익 id 가 목록에 없는 꼴({aid!r})이어도 이름으로 집는다", lambda: find([SALES, x]) is x)
check("매출·매출총이익 id 는 이름이 영업이익이 아니면 안 집는다", lambda: find([SALES, line("ifrs-full_GrossProfit", "매출총이익", 1, 1), line("ifrs-full_Revenue", "영업수익", 1, 1)]) is None)

print("[3] 연간·분기 값까지")
S3.REQUEST_SLEEP = 0
S3.fetch_report_single = lambda *a, **k: (None, "013", "없음")
S3.fetch_report_all = lambda corp, year, reprt, key, fs="CFS": (([NON, DART, CF], "000", "정상") if fs == "CFS" else (None, "013", "없음"))
a, q = S3.get_annual_metrics("00000001", ""), S3.get_quarterly_yoy("00000001", "")
check("연간 영업이익 120억 · 전년 100억 · +20%", lambda: (a["annual_latest_억"], a["annual_prev_억"], a["annual_yoy_%"]) == (120.0, 100.0, 20.0))
check("연간 계정 id 가 진짜 영업이익", lambda: a["annual_op_account_id"] == "dart_OperatingIncomeLoss")
check("현금흐름은 그대로 90억", lambda: a["ocf_latest_억"] == 90.0)
check("분기 영업이익 120억 · +20%", lambda: (q["q_latest_억"], q["quarterly_yoy_%"], q["q_op_account_id"]) == (120.0, 20.0, "dart_OperatingIncomeLoss"))
check("이 회사가 '이중적자'·'밸류트랩'으로 몰리지 않는다", lambda: S3.calculate_ocf_score(a["annual_latest_억"], a["ocf_latest_억"])[1] == "현금창출양호")

print("[4] 응답에 영업외손익뿐일 때 · 주요계정으로 넘어갈 때")
S3.fetch_report_all = lambda corp, year, reprt, key, fs="CFS": ([NON, CF], "000", "정상") if fs == "CFS" else ([SELF, CF], "000", "정상")
a, q = S3.get_annual_metrics("00000001", ""), S3.get_quarterly_yoy("00000001", "")
check("연결에 영업외손익뿐이면 별도재무의 영업이익(연간·분기)", lambda: (a["annual_fs_div"], a["annual_latest_억"], q["q_fs_div"], q["q_latest_억"]) == ("OFS", 120.0, "OFS", 120.0))
S3.fetch_report_all = lambda *a, **k: ([NON, CF], "000", "정상")
a, q = S3.get_annual_metrics("00000001", ""), S3.get_quarterly_yoy("00000001", "")
check("어디에도 영업이익이 없으면 빈칸 — 영업외손익으로 채우지 않는다", lambda: a["annual_latest_억"] is None and q["q_latest_억"] is None and "op_account_not_found" in a["dart_annual_message"])
one = {"account_nm": "영업이익", "sj_div": "IS", "thstrm_amount": "12,000,000,000", "frmtrm_amount": "10,000,000,000"}
S3.fetch_report_single = lambda *a, **k: ([dict(one, fs_div="OFS", thstrm_amount="1"), {"account_nm": "매출액", "sj_div": "IS", "fs_div": "CFS", "thstrm_amount": "9"}, dict(one, fs_div="CFS")], "000", "정상")
q = S3.get_quarterly_yoy("00000001", "")
check("분기는 주요계정(id 없음)의 연결 영업이익으로 넘어간다", lambda: (q["q_source_api"], q["q_fs_div"], q["q_latest_억"], q["quarterly_yoy_%"], q["q_op_account_id"]) == ("fnlttSinglAcnt", "CFS", 120.0, 20.0, None))

print("\n" + ("✅ 전부 통과" if not fails else f"❌ 실패 {fails}"))
sys.exit(1 if fails else 0)
