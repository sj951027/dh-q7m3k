# -*- coding: utf-8 -*-
"""test_stage2_procedural.py — stage2 절차성 정지 예외(C · 무상증자만) 시험 (초안 · 외부 호출 0 · DB 안 봄)

적용 전: verify_patch_c.py 가 임시 사본에 붙이고 돌린다(S2_ROOT = 사본 폴더). 적용 뒤: tests/ 로 옮기고 run_tests.py 목록에 더한다.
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

assert Path(S.__file__).resolve().parent == ROOT.resolve(), "다른 폴더의 stage2 를 읽었다"
bad = 0


def ok(c, msg):
    global bad
    bad += not c
    print(("  ✓ " if c else "  ✗ ") + msg)


def disc(nm):
    return {"report_nm": nm, "rcept_dt": "20261201", "rcept_no": "20261201000001"}


def level(*nms):
    r = S.check_risk_keywords([disc(n) for n in nms])
    return "위험" if r["danger_count"] else "주의" if r["warning_count"] else "안전"


BONUS = "주권매매거래정지              (무상증자)"
# ---- 풀리는 것 ----
FREE = {(BONUS,): "안전", ("주권매매거래정지(무상증자)",): "안전", ("[기재정정]주권매매거래정지(무상증자)",): "안전",
        (BONUS, "주요사항보고서(무상증자결정)", "감사보고서제출"): "안전", (BONUS, "주요사항보고서(유상증자결정)"): "주의", (BONUS, "주요사항보고서(전환사채권발행결정)"): "주의"}
for nms, want in FREE.items():
    ok(level(*nms) == want, f"푼다 → {want}: {' | '.join(' '.join(n.split()) for n in nms)}")
r = S.check_risk_keywords([disc(BONUS)])
ok(r["fp_avoided_count"] == 1 and "무상증자" in r["fp_avoided_details"], "푼 제목은 기존 fp_avoided 칸에 남는다")
ok(set(r) - {"mine_obs_count", "mine_obs_kinds", "mine_obs_details"} == {f"{a}_{b}" for a in ("danger", "warning") for b in ("count", "details", "urls", "rcept_nos")} | {f"{a}_{b}" for a in ("fp_avoided", "soft_downgraded") for b in ("count", "details", "urls")}, "새 칸을 만들지 않는다")

# ---- 그대로 위험이어야 하는 것 ----
KEEP = ["주권매매거래정지(주식의 병합, 분할 등 전자등록 변경, 말소)", "주권매매거래정지(자본감소)", "주권매매거래정지기간변경(감자 주권 변경상장)", "주권매매거래정지", "주권매매거래정지기간변경",
        "주권매매거래정지(단일판매ㆍ공급계약)", "주권매매거래정지(우회상장여부 및 요건충족 확인)", "주권매매거래정지(영업양수도)", "주권매매거래정지(합병)", "주권매매거래정지(SPAC 소멸합병)", "주권매매거래정지(구주권제출)",
        "주권매매거래정지(풍문 또는 보도 관련)", "주권매매거래정지(투자자보호)", "주권매매거래정지(불성실공시법인 지정)", "주권매매거래정지(상장적격성 실질심사 대상 (사유발생))", "주권매매거래정지(상장폐지 사유발생)",
        "주권매매거래정지(관리종목지정 사유발생)", "주권매매거래정지(회생절차 개시신청)", "주권매매거래정지(중요한 영업정지)", "주권매매거래정지기간변경(개선기간 부여)",
        # 무상증자 낱말이 있어도 글자가 다르면 풀지 않는다
        "주권매매거래정지(무상증자 및 상장폐지 사유발생)", "주권매매거래정지(무상증자결정)", "주권매매거래정지기간변경(무상증자)", "주권매매거래정지(유무상증자)", "주권매매거래정지(무상증자)(자회사의 주요경영사항)", "횡령ㆍ배임혐의발생(무상증자)", "[첨부정정]주권매매거래정지(무상증자)", "[연장결정]주권매매거래정지(무상증자)", "자본잠식50%이상또는매출액50억원미만사실발생"]
for nm in KEEP:
    ok(level(nm) == "위험", f"그대로 위험: {nm}")
# 다른 위험 제목이 하나라도 있으면 회사는 위험
for nm in ("주권매매거래정지(자본감소)", "주권매매거래정지(주식의 병합, 분할 등 전자등록 변경, 말소)", "횡령ㆍ배임혐의발생", "기타시장안내(관리종목지정우려종목)", "주권매매거래정지"):
    ok(level(BONUS, nm) == "위험" and level(nm, BONUS) == "위험", f"무상증자 + {nm} → 위험(순서 무관)")
# 유상증자를 낀 무상증자
for nm in ("주요사항보고서(유무상증자결정)", "[기재정정]주요사항보고서(유무상증자결정)", "주요사항보고서(유무상 증자결정)", "주요사항보고서(유무상\u00a0증자결정)", "주요사항보고서(감자결정)", "최대주주변경", "최대주주 변경을 수반하는 주식양수도 계약 체결",
           "불성실공시법인지정(공시번복)", "불성실공시법인지정예고(공시불이행)", "파산신청", "기타경영사항(자율공시)(감사보고서 제출 지연)", "기타경영사항(자율공시)(감사보고서 제출 연기 안내)"):
    ok(level(BONUS, nm) == "위험" and level(nm, BONUS) == "위험", f"무상증자 + {nm} → 위험(순서 무관)")
ok(level("주요사항보고서(유무상증자결정)") == "안전", "유무상증자결정만 있으면 지금 규칙 그대로(위험·주의로 바꾸지 않는다)")
# 손대지 않은 등급
for nm, want in {"사실무근(횡령 배임)": "안전", "조회공시요구(풍문또는보도)(횡령 배임설)": "주의", "주권매매거래정지해제(액면병합 주권 변경상장)": "안전", "주식병합결정": "주의", "주요사항보고서(감자결정)": "주의", "감사보고서제출": "안전"}.items():
    ok(level(nm) == want, f"그대로: {nm} → {want}")
ok(level() == "안전" and S.check_risk_keywords([{"report_nm": None}])["danger_count"] == 0, "빈 목록·빈 제목에서 멈추지 않는다")

# ---- 끝에서 끝까지 ----
CASES = {"000001": [BONUS], "000002": [BONUS, "주요사항보고서(유무상증자결정)"], "000003": ["주권매매거래정지(자본감소)"], "000004": [BONUS, "주요사항보고서(유상증자결정)"], "000005": None}
WANT = {"000001": "안전", "000002": "위험", "000003": "위험", "000004": "주의"}
old = os.getcwd()
with tempfile.TemporaryDirectory() as td:
    os.chdir(td)
    try:
        pd.DataFrame([{"ticker": t, "name": "종목" + t, "composite_score": 50} for t in CASES]).to_csv("v2_kosdaq_oversold_20261201_2010.csv", index=False, encoding="utf-8-sig")
        S.DART_API_KEY = "x" * 40
        S.get_corp_code_mapping = lambda key: pd.DataFrame([{"stock_code": t, "corp_code": "00" + t} for t in CASES])
        S.fetch_disclosures = lambda cc, key, days=365: ([], "unknown") if CASES[cc[2:]] is None else ([disc(n) for n in CASES[cc[2:]]], "ok")
        os.environ["V2_INPUT_MARKET"] = "kosdaq"
        with contextlib.redirect_stdout(io.StringIO()):
            S.main()
        al = pd.read_csv(next(Path(".").glob("v2_kosdaq_filtered_all_*.csv")), dtype={"ticker": str}).set_index("ticker")
        sf = pd.read_csv(next(Path(".").glob("v2_kosdaq_filtered_safe_*.csv")), dtype={"ticker": str}).set_index("ticker")
    finally:
        os.chdir(old)
for t, w in WANT.items():
    ok(al.loc[t, "risk_level"] == w, f"main(): {t} → {w}")
ok(set(sf.index) == {"000001", "000004"}, "main(): 통과 목록 = 무상증자만인 종목(확인불가·감자·유무상은 빠진다)")
print("\n" + ("❌ 실패 %d" % bad if bad else "✅ test_stage2_procedural 통과"))
sys.exit(1 if bad else 0)
