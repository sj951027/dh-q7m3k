# -*- coding: utf-8 -*-
"""test_stage2_risk_flags.py — stage2 '정지해제' 구멍(A)과 지뢰 깃발 관측 칸(B) 시험 (초안 · 외부 호출 0 · DB 안 봄)

적용 전: verify_stage2_patch.py 가 임시 사본에 패치를 붙이고 이 시험을 돌린다(S2_ROOT = 사본 폴더 · S2_PARTS = a / ab, 안 주면 깃발 함수가 있는지로 정한다).
적용 뒤: tests/ 로 옮기고 run_tests.py 목록에 더한다(그때는 S2_ROOT 없이 저장소 루트를 본다).
"""
import contextlib, io, os, sys, tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.dont_write_bytecode = True
ROOT = Path(os.environ.get("S2_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT))
import pandas as pd  # noqa: E402
import requests  # noqa: E402


def _blocked(*a, **k):
    raise RuntimeError("외부 호출 금지")


requests.get = requests.post = requests.Session.request = _blocked
import stage2_risk_filter_v2_6 as S  # noqa: E402

PARTS = os.environ.get("S2_PARTS") or ("ab" if hasattr(S, "mine_flag") else "a")   # A 만 넣은 날에도 tests/ 에서 그대로 돈다
assert Path(S.__file__).resolve().parent == ROOT.resolve(), "다른 폴더의 stage2 를 읽었다"
bad = 0


def ok(c, msg):
    global bad
    bad += not c
    print(("  ✓ " if c else "  ✗ ") + msg)


def disc(nm):
    return {"report_nm": nm, "rcept_dt": "20261201", "rcept_no": "20261201000001"}


def level(nm):
    r = S.check_risk_keywords([disc(nm)])
    return "위험" if r["danger_count"] else "주의" if r["warning_count"] else "지움" if r["fp_avoided_count"] else "없음"


# ---- A. '정지해제' ----
BAD = ["주권매매거래정지해제              (상장폐지에 따른 정리매매 개시)", "[기재정정]주권매매거래정지해제(상장폐지에 따른 정리매매 개시)",
       "주권매매거래정지해제(상장폐지결정등효력정지 가처분신청 기각결정에 따른 정리매매절차 재개)", "주권매매거래정지해제(정리매매절차 재개)",
       "주권매매거래정지해제(상장폐지결정효력정지 등 가처분신청 기각결정)"]
GOOD = ["매매거래정지및정지해제(중요내용공시)              ", "주권매매거래정지해제              (액면병합 주권 변경상장)", "주권매매거래정지해제              (상장유지 결정)",
        "주권매매거래정지해제              (상장폐지 사유 해소)", "주권매매거래정지해제              (상장적격성 실질심사 대상 제외 결정)", "주권매매거래정지해제",
        "주권매매거래정지해제(대법원의 상장폐지결정무효 판결에 따른 주권 매매거래정지해제)", "기타시장안내(주권 상장유지 결정 및 매매거래정지 해제)", "주권매매거래정지해제(주권매매거래재개 가처분 결정에 따른 주권매매거래정지 해제)",
        "주권매매거래정지해제(파산신청 기각결정)", "주권매매거래정지해제(회생절차개시신청 기각)"]
for nm in BAD:
    ok(level(nm) == "위험", f"A 위험으로 남는다: {' '.join(nm.split())}")
for nm in GOOD:
    ok(level(nm) == "지움", f"A 그대로 지운다: {' '.join(nm.split())}")
ok(level("횡령 배임 혐의 사실무근(정리매매)") == "지움", "A 다른 제외 낱말(사실무근)은 건드리지 않는다")

# 그 밖의 등급은 그대로
SAME = {"주권매매거래정지(상장폐지 사유발생)": "위험", "조회공시요구(풍문또는보도)(횡령 배임설)": "주의", "주요사항보고서(유상증자결정)": "주의", "주요사항보고서(전환사채권발행결정)": "주의",
        "감사보고서제출": "없음", "현금ㆍ현물배당결정": "없음", "주권매매거래정지(무상증자)": "위험"}
for nm, want in SAME.items():
    ok(level(nm) == want, f"그대로: {nm} → {want}")

# ---- B. 관측 깃발 ----
if "b" in PARTS:
    FLAG = {"불성실공시법인지정예고              (공시번복)": "unf_notice", "[기재정정]불성실공시법인지정예고(공시불이행)": "unf_notice", "불성실공시법인지정예고(제3자배정 유상증자 결정 철회 2건)": "unf_notice",
            "불성실공시법인지정              (공시불이행 2건)": "unf_desig", "불성실공시법인지정": "unf_desig", "[기재정정]불성실공시법인지정(공시번복)": "unf_desig",
            "기타경영사항(자율공시)              (감사보고서 제출 지연)": "audit_delay", "기타주요경영사항(자율공시)(감사보고서 지연 제출)": "audit_delay", "기타경영사항(자율공시)(감사보고서의 제출 지연)": "audit_delay",
            "기타경영사항(자율공시)(감사보고서 제출 연기에 대한 안내)": "audit_delay", "기타경영사항(자율공시)(2026년 반기보고서(반기검토보고서) 제출 지연)": "audit_delay"}
    NOFLAG = ["불성실공시법인미지정(지정유예)", "불성실공시(의결권공시)", "채권상장법인불성실공시", "주권매매거래정지(불성실공시법인 지정)", "감사보고서제출", "감사보고서제출(자회사의 주요경영사항)",
              "기타경영사항(자율공시)(자회사의 주요경영사항)(감사보고서 제출 지연)", "기타경영사항(자율공시)(사업보고서 등 지연제출에 대한 제재 면제 심사 신청 안내)", "주권매매거래정지(사업보고서 미제출)", "", None]
    for nm, want in FLAG.items():
        ok(S.mine_flag(nm) == want, f"B 깃발 {want}: {' '.join(nm.split())}")
    for nm in NOFLAG:
        ok(S.mine_flag(nm) is None, f"B 깃발 아님: {nm}")
    names = [n for n in FLAG if "유상증자" not in n]   # '유상증자'가 든 제목은 원래 규칙이 '주의'로 센다(깃발 때문이 아님)
    r = S.check_risk_keywords([disc(n) for n in names])
    ok(r["danger_count"] == 0 and r["warning_count"] == 0, "B 깃발은 위험·주의 수에 들어가지 않는다")
    ok(r["mine_obs_count"] == len(names) and r["mine_obs_kinds"] == "audit_delay,unf_desig,unf_notice", "B 관측 칸에는 적힌다")
    ok(S.check_risk_keywords([])["mine_obs_count"] == 0, "B 공시가 없으면 0")

# ---- 끝에서 끝까지: main() 의 결과 파일에서 등급·목록이 깃발에 흔들리지 않는다 ----
# 000005 = 조회 실패(확인불가) · 000006 = 검사 자체가 예외(결과 줄이 빔)
CASES = {"000001": ["감사보고서제출"], "000002": ["불성실공시법인지정예고(공시번복)"], "000003": ["주권매매거래정지해제(상장폐지에 따른 정리매매 개시)"], "000004": ["주요사항보고서(유상증자결정)", "불성실공시법인지정(공시번복)"], "000005": None, "000006": RuntimeError}
WANT = {"000001": "안전", "000002": "안전", "000003": "위험", "000004": "주의"}
old = os.getcwd()
with tempfile.TemporaryDirectory() as td:
    os.chdir(td)
    try:
        pd.DataFrame([{"ticker": t, "name": "종목" + t, "composite_score": 50} for t in CASES]).to_csv("v2_kospi_oversold_20261201_2010.csv", index=False, encoding="utf-8-sig")
        S.DART_API_KEY = "x" * 40
        S.get_corp_code_mapping = lambda key: pd.DataFrame([{"stock_code": t, "corp_code": "00" + t} for t in CASES])

        def fake(cc, key, days=365):
            c = CASES[cc[2:]]
            if c is RuntimeError:
                raise RuntimeError("시험용 예외")
            return ([], "unknown") if c is None else ([disc(n) for n in c], "ok")
        S.fetch_disclosures = fake
        os.environ["V2_INPUT_MARKET"] = "kospi"
        with contextlib.redirect_stdout(io.StringIO()):
            S.main()
        raw = pd.read_csv(next(Path(".").glob("v2_kospi_filtered_all_*.csv")), dtype=str).set_index("ticker")
        al = pd.read_csv(next(Path(".").glob("v2_kospi_filtered_all_*.csv")), dtype={"ticker": str}).set_index("ticker")
        sf = pd.read_csv(next(Path(".").glob("v2_kospi_filtered_safe_*.csv")), dtype={"ticker": str}).set_index("ticker")
    finally:
        os.chdir(old)
for t, w in WANT.items():
    ok(al.loc[t, "risk_level"] == w, f"main(): {CASES[t]} → {w}")
ok(set(sf.index) == {"000001", "000002", "000004"}, "main(): 통과 목록 = 안전·주의(깃발만 있는 종목은 남고 정리매매·확인불가는 빠진다)")
if "b" in PARTS:
    ok(al.loc["000002", "mine_obs_count"] == 1 and al.loc["000002", "mine_obs_kinds"] == "unf_notice" and al.loc["000001", "mine_obs_count"] == 0, "main(): 관측 칸이 파일에 적힌다")
    ok(set(raw["mine_obs_count"]) <= {"0", "1"}, "main(): 검사 예외 종목이 있어도 관측 수는 정수로 적힌다('1.0' 아님)")
print("\n" + ("❌ 실패 %d" % bad if bad else "✅ test_stage2_risk_flags 통과"))
sys.exit(1 if bad else 0)
