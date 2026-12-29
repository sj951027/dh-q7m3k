# -*- coding: utf-8 -*-
"""test_stage2_gaps.py — stage2 누락 구멍 셋(D) 시험 (초안 · 외부 호출 0 · DB 안 봄)

  d1 치명 낱말 보강 · d2 유무상증자 · d3 공시 목록 둘째 쪽 조회 실패
적용 전: verify_patch_d.py 가 임시 사본에 붙이고 돌린다(S2_ROOT = 사본 폴더 · S2_PARTS = d1,d2,d3 가운데 붙인 것). 적용 뒤: tests/ 로 옮기고 run_tests.py 목록에 더한다.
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
PARTS = (os.environ.get("S2_PARTS") or ",".join(["d1"] * hasattr(S, "GAP_DANGER_RULES") + ["d1y"] * hasattr(S, "GAP_DANGER_KEYWORDS") + ["d2"] * ("유무상증자" in S.WARNING_KEYWORDS) + ["d3"] * ("partial" in (S.fetch_disclosures.__doc__ or "")))).split(",")
bad = 0


def ok(c, msg):
    global bad
    bad += not c
    print(("  ✓ " if c else "  ✗ ") + msg)


def disc(nm, day="20261201", no=1):
    return {"report_nm": nm, "rcept_dt": day, "rcept_no": f"{day}{no:06d}"}


def level(*nms):
    """제목 여럿(제목만 또는 (제목, 날짜[, 그날 번호])) → 회사 등급"""
    r = S.check_risk_keywords([disc(n) if isinstance(n, str) or n is None else disc(*n) for n in nms])
    return "위험" if r["danger_count"] else "주의" if r["warning_count"] else "지움" if r["fp_avoided_count"] else "없음"


# ---- d1(안 풀린 동안만) · d1y(대안 — 365일) ----
D1 = "d1" in PARTS or "d1y" in PARTS
if D1:
    for nm in ["기타시장안내              (상장적격성 실질심사 사유 발생)", "[기재정정]기타시장안내              (상장적격성 실질심사 사유 발생)", "기타시장안내(상장적격성 실질심사 대상 결정)",
               "기타시장안내(실질심사 대상여부 결정을 위한 조사기간 연장 안내)", "기타시장안내(기업심사위원회 심의대상 결정)", "기타시장안내(개선기간 부여 결정)", "기타시장안내(개선기간 종료 및 향후 절차 안내)",
               "상장적격성실질심사관련주요개선계획(자율공시)", "파산신청", "파산신청              (항고)", "파산선고", "부도발생", "대출원리금연체사실발생", "사채원리금미지급발생", "사채원리금 미지급 발생(제1회차 CB)",
               "채권은행등의관리절차개시", "채권은행등의관리절차개시신청", "자본전액잠식사실발생", "자본금전액잠식",
               "투자판단관련주요경영사항              (제3회차 CB 조기상환 청구에 대한 사채원리금 미지급 발생 등 대응조치)"]:
        ok(level(nm) == "위험", f"d1 위험: {' '.join(nm.split())}")
    for nm in ["기타시장안내(상장적격성 실질심사 대상 제외 결정)", "기타시장안내(기업심사위원회 심의대상 제외 결정 안내)", "기타시장안내(유가증권시장 기업심사위원회 심의결과 및 상장유지 결정 안내)",
               "기타시장안내(상장적격성 실질심사 사유 추가 관련 절차 미진행)", "파산신청기각", "파산신청기각              (취하)", "파산신청기각(각하)", "파산신청              (취하)", "채권은행등의관리절차해제", "채권은행등의관리절차종료", "기타주요경영사항(자본전액잠식 등 사유해소 자료제출)",
               # 남의 회사 일
               "파산선고(자회사의 주요경영사항)", "부도발생(자회사의 주요경영사항)", "파산신청(종속회사의 주요경영사항)", "출자법인부도해산사유등발생", "피보증(담보제공포함)법인의 부도등 발생",
               # 일부러 안 넣은 것
               "회계처리기준위반에따른검찰고발등조치", "회계처리기준위반에따른임원의해임권고조치", "해산사유발생", "영업정지", "생산중단", "거래처와의거래중단", "회생계획인가", "감사보고서제출", None, ""]:
        ok(level(nm) == "없음", f"d1 그대로 지나감: {' '.join((nm or '(빈 제목)').split())}")
    R0, OUT, KEEP = ("기타시장안내(상장적격성 실질심사 사유 발생)", "20260917"), ("기타시장안내(기업심사위원회 심의대상 제외 결정 안내)", "20261023"), ("기타시장안내 (유가증권시장 기업심사위원회 심의결과 및 상장유지 결정 안내)", "20260408")
    after = "없음" if "d1" in PARTS else "위험"
    ok(level(R0) == "위험" and level(OUT, R0) == level(R0, OUT) == after, f"d1 풀렸다는 제목이 뒤에 나오면 → {after}(목록 순서와 무관)")
    ok(level((R0[0], "20261023"), OUT) == after, f"d1 같은 날 풀리면 → {after}")
    ok(level(("기타시장안내 (개선기간 부여 결정)", "20250710"), ("기타시장안내 (유가증권시장 상장공시위원회 심의결과 및 상장유지 결정 안내)", "20260514")) == after and level("기타시장안내 (유가증권시장 상장공시위원회 심의결과 및 상장유지 결정 안내)") == "없음", "d1 '실질심사' 글자가 없는 상장유지 결정도 풀림으로 본다(DKME)")
    ok(level(R0, KEEP) == "위험", "d1 풀린 뒤 다시 사유가 나면 다시 위험")
    ok(level(R0, ("파산신청기각", "20261001")) == "위험" and level(("파산신청", "20260727"), OUT) == "위험", "d1 다른 묶음의 풀림은 인정하지 않는다")
    ok(level(R0, ("기타시장안내(상장적격성 실질심사 사유 추가 관련 절차 미진행)", "20261001")) == "위험", "d1 '절차 미진행'은 풀림이 아니다")
    ok(level(("파산신청", "20260727"), ("파산신청기각 (취하)", "20260819")) == after and level(("파산신청", "20260727"), ("파산신청기각 (취하)", "20260819"), ("파산신청", "20260914")) == "위험"
       and level(("파산신청", "20260914"), ("파산신청기각", "20261022"), ("파산신청 (항고)", "20261127")) == "위험", "d1 파산신청 → 기각 → 다시 신청·항고")
    ok(level(("파산신청", "20260727"), ("파산신청기각(자회사의 주요경영사항)", "20260819")) == "위험", "d1 자회사의 기각은 본인 회사 것을 풀지 않는다")
    ok(level(("파산신청", "20260727"), ("소송등의판결ㆍ결정(기각)", "20260819")) == "위험", "d1 묶음 낱말이 없는 '기각'은 풀림이 아니다")
    ok(level(("파산신청기각", "20261030", 1), ("파산신청", "20261030", 2)) == "위험" and level(("파산신청", "20261030", 1), ("파산신청기각", "20261030", 2)) == after, "d1 같은 날이면 접수번호 순서로 본다(KS인더스트리)")
    if "d1" in PARTS:
        ok(level(("파산신청", "20220301"), ("파산신청기각", "20220610"), ("파산신청(파산신청기각에 대한 항고)", "20220622")) == "위험" and level("파산신청('22.11.16일 기각결정에 대한 재항고)") == "위험", "d1 '기각에 대한 항고'는 위험(엠투엔)")
        ok(level(("대출원리금연체사실발생", "20260701"), ("[기재정정]대출원리금연체사실발생(대출원리금 연체 사유 해소)", "20260827")) == "없음" and level(("자본전액잠식사실발생", "20260301"), ("기타주요경영사항(자본전액잠식 등 사유해소 자료제출)", "20260330")) == "위험", "d1 연체는 '사유 해소'로 풀리고, 전액잠식의 '자료 제출'은 풀림이 아니다")
        ok(level(("기타시장안내(상장적격성 실질심사 관련 안내)", "20251101"), ("주권매매거래정지해제(상장적격성 실질심사 미해당(사유발생 해소))", "20251114")) == "지움", "d1 '실질심사 미해당'도 풀림")
    ok(level(("사채원리금미지급발생", "20260701"), ("감사보고서제출", "20260801")) == "위험" and level(("횡령ㆍ배임혐의발생", "20260701"), OUT) == "위험", "d1 풀림 낱말이 없는 묶음과 옛 위험 낱말은 1년 내내 그대로")
    ok(level("조회공시요구(풍문또는보도)(채권자에 의한 파산신청설)") == "주의", "d1 조회공시는 다른 위험 낱말처럼 주의로 내린다")
    ok(level("주권매매거래정지해제(상장적격성 실질심사 대상 제외 결정)") == "지움" and level("주권매매거래정지해제(상장유지 결정)") == "지움", "d1 '정지해제' 제목은 지금처럼 지운다")
    r = S.check_risk_keywords([disc("주권매매거래정지(상장적격성 실질심사 대상(사유발생))")])
    ok(r["danger_count"] == 1, "d1 옛 낱말과 새 낱말이 같이 있어도 한 번만 센다")
# ---- d2 ----
if "d2" in PARTS:
    for nm in ["주요사항보고서(유무상증자결정)", "[기재정정]주요사항보고서(유무상증자결정)", "주요사항보고서(유무상 증자결정)", "유무상증자결정(자회사의 주요경영사항)"]:
        ok(level(nm) == "주의", f"d2 주의: {nm}")
    ok(level("주요사항보고서(무상증자결정)") == "없음" and level("권리락(무상증자)") == "없음", "d2 무상증자만은 그대로 지나감")
# ---- 손대지 않은 등급 ----
for nm, want in {"주요사항보고서(유상증자결정)": "주의", "주요사항보고서(감자결정)": "주의", "주권매매거래정지(무상증자)": "위험" if "PROC_HALT_EXACT" not in vars(S) else "지움", "횡령ㆍ배임혐의발생": "위험", "사실무근(횡령 배임)": "지움", "주요사항보고서(회생절차개시신청)": "위험",
                 "회생절차개시신청(자회사의 주요경영사항)": "위험", "현금ㆍ현물배당결정": "없음", "감사보고서제출": "없음"}.items():
    ok(level(nm) == want, f"그대로: {nm} → {want}")


# ---- d3: 가짜 DART ----
class Resp:
    def __init__(self, js):
        self.js = js

    def json(self):
        if isinstance(self.js, Exception):
            raise self.js
        return self.js


def page(n, total, *nms, fill=0):
    return {"status": "000", "total_page": total, "list": [disc(x) for x in nms] + [disc("임원ㆍ주요주주특정증권등소유상황보고서")] * fill}


CALLS, NAPS = [], []
WAITS, ASKED = [], []
S._drate.wait = lambda: WAITS.append(1)
S.time.sleep = lambda s: NAPS.append(s)


def serve(script):
    """script: {쪽: [첫 응답, 두 번째 응답, …]} — 모자라면 마지막 것을 되풀이한다"""
    CALLS.clear(); NAPS.clear()
    seen = {}

    def get(url, params=None, timeout=None):
        p = params["page_no"]
        ASKED.append(params)
        CALLS.append(p)
        seq = script[p]
        i = seen.get(p, 0)
        seen[p] = i + 1
        x = seq[min(i, len(seq) - 1)]
        if isinstance(x, Exception):
            raise x
        return Resp(x)
    S.requests.get = get
    return S.fetch_disclosures("00000000", "k")


ERR, E9 = {"status": "020", "message": "요청 제한"}, {"status": "900"}
r, st = serve({1: [{"status": "013"}]})
ok((r, st, CALLS) == ([], "ok", [1]), "조회: 공시 없음(013) → ok · 한 번 호출")
r, st = serve({1: [page(1, 1, "감사보고서제출")]})
ok((len(r), st, CALLS) == (1, "ok", [1]), "조회: 한 쪽짜리 → ok · 한 번 호출")
r, st = serve({1: [page(1, 3, fill=100)], 2: [page(2, 3, fill=100)], 3: [page(3, 3, fill=7)]})
ok((len(r), st, CALLS) == (207, "ok", [1, 2, 3]) and not [n for n in NAPS if n >= 1], "조회: 세 쪽 다 성공 → ok · 세 번 호출 · 쉬지 않음(평소 날은 그대로)")
days = lambda q: (pd.to_datetime(q["end_de"]) - pd.to_datetime(q["bgn_de"])).days
ok(len(WAITS) == len(ASKED) and {q["page_count"] for q in ASKED} == {100} and {days(q) for q in ASKED} == {365}, "조회: 부를 때마다 속도 제한을 거치고 100건씩 · 365일치를 묻는다(그대로)")
r, st = serve({1: [ERR]})
ok((r, st, CALLS) == ([], "unknown", [1]), "조회: 첫 쪽 실패 → unknown · 다시 부르지 않음(지금과 같음)")
r, st = serve({1: [ConnectionError("끊김")]})
ok((r, st, CALLS) == ([], "unknown", [1]), "조회: 첫 쪽 끊김 → unknown(지금과 같음)")
r, st = serve({1: [{"status": "000", "total_page": 1, "list": []}]})
ok((r, st) == ([], "ok"), "조회: 첫 쪽이 000 인데 비어 있음 → ok(지금과 같음)")
if "d3" in PARTS:
    r, st = serve({1: [page(1, 2, fill=100)], 2: [ERR]})
    ok((len(r), st, CALLS) == (100, "partial", [1, 2]) and not [n for n in NAPS if n >= 1], "d3 둘째 쪽 020(요청 제한) → partial · 다시 부르지 않는다")
    for lab, tp in {"없음": None, "빈 글자": ""}.items():
        x = page(2, 3, fill=100)
        x.pop("total_page") if tp is None else x.update(total_page=tp)
        r, st = serve({1: [page(1, 3, fill=100)], 2: [x], 3: [page(3, 3, fill=5)]})
        ok((len(r), st, CALLS) == (205, "ok", [1, 2, 3]), f"d3 둘째 쪽 total_page {lab} → 첫 쪽이 알려 준 세 쪽을 끝까지 본다")
    for lab, x in {"900 응답": {"status": "900"}, "013 응답(앞뒤가 안 맞음)": {"status": "013"}, "끊김": ConnectionError("x"), "JSON 아님": ValueError("x"), "빈 쪽": page(2, 2)}.items():
        r, st = serve({1: [page(1, 2, fill=100)], 2: [x]})
        ok((len(r), st, CALLS) == (100, "partial", [1, 2, 2, 2]) and [n for n in NAPS if n >= 1] == [1, 3], f"d3 둘째 쪽 {lab} → partial · 두 번 더 불러 보고 그만둠 · 본 목록은 돌려준다")
    r, st = serve({1: [page(1, 2, fill=100)], 2: [E9, page(2, 2, "횡령ㆍ배임혐의발생")]})
    ok((len(r), st, CALLS) == (101, "ok", [1, 2, 2]), "d3 둘째 쪽이 다시 부르니 됨 → ok · 겹쳐 담지 않음")
    r, st = serve({1: [page(1, 4, fill=100)], 2: [E9, page(2, 4, fill=100)], 3: [E9, page(3, 4, fill=100)], 4: [E9]})
    ok((len(r), st, CALLS) == (300, "partial", [1, 2, 2, 3, 3, 4]), "d3 다시 부르기는 회사 하나에 모두 두 번까지")

# ---- 끝에서 끝까지 ----
SCR = {"000001": {1: [page(1, 1, "감사보고서제출")]}, "000002": {1: [page(1, 2, fill=100)], 2: [ERR]}, "000003": {1: [page(1, 2, "횡령ㆍ배임혐의발생", fill=99)], 2: [ERR]}, "000004": {1: [page(1, 2, "주요사항보고서(유상증자결정)", fill=99)], 2: [E9, page(2, 2, "감사보고서제출")]},
       "000005": {1: [ERR]}, "000006": {1: [page(1, 2, "주요사항보고서(유상증자결정)", fill=99)], 2: [ConnectionError("x")]}, "000007": {1: [page(1, 1, "기타시장안내(상장적격성 실질심사 사유 발생)")]}, "000008": {1: [page(1, 1, "주요사항보고서(유무상증자결정)")]}}
cnt = {}


def get(url, params=None, timeout=None):
    k = (params["corp_code"][2:], params["page_no"])
    cnt[k] = cnt.get(k, 0) + 1
    seq = SCR[k[0]][k[1]]
    x = seq[min(cnt[k], len(seq)) - 1]
    if isinstance(x, Exception):
        raise x
    return Resp(x)


S.requests.get = get
old, buf = os.getcwd(), io.StringIO()
with tempfile.TemporaryDirectory() as td:
    os.chdir(td)
    try:
        pd.DataFrame([{"ticker": t, "name": "종목" + t, "composite_score": 50} for t in SCR]).to_csv("v2_kospi_oversold_20261201_2010.csv", index=False, encoding="utf-8-sig")
        S.DART_API_KEY = "x" * 40
        S.get_corp_code_mapping = lambda key: pd.DataFrame([{"stock_code": t, "corp_code": "00" + t} for t in SCR])
        os.environ["V2_INPUT_MARKET"] = "kospi"
        with contextlib.redirect_stdout(buf):
            S.main()
        al = pd.read_csv(next(Path(".").glob("v2_kospi_filtered_all_*.csv")), dtype={"ticker": str}).set_index("ticker")
        sf = pd.read_csv(next(Path(".").glob("v2_kospi_filtered_safe_*.csv")), dtype={"ticker": str}).set_index("ticker")
    finally:
        os.chdir(old)
want = {"000001", "000004", "000008"} | ({"000002", "000006"} if "d3" not in PARTS else set()) | ({"000007"} if not D1 else set())
ok(set(sf.index) == want, f"main(): 통과 목록 {sorted(sf.index)}")
ok(al.loc["000003", "dart_status"] == "RISK" and al.loc["000005", "dart_status"] == "UNKNOWN", "main(): 본 데까지 위험이 있으면 위험 · 첫 쪽 실패는 확인불가")
ok("_dart_fetch" not in al.columns and set(al["dart_status"]) <= {"SAFE", "RISK", "UNKNOWN"}, "main(): 새 칸·새 값을 만들지 않는다")
if "d3" in PARTS:
    ok(al.loc["000002", "dart_status"] == al.loc["000006", "dart_status"] == "UNKNOWN", "d3 main(): 둘째 쪽을 못 본 종목은 확인불가")
    ok("뒤쪽 조회 실패 2개" in buf.getvalue() and "000002" in buf.getvalue() and "UNKNOWN(확인불가) 3개" in buf.getvalue(), "d3 main(): 로그에 몇 개·어느 종목인지 찍고 확인불가 수에 더한다")
if D1:
    ok(al.loc["000007", "risk_level"] == "위험", "d1 main(): 실질심사 사유 발생 → 위험")
if "d2" in PARTS:
    ok(al.loc["000008", "risk_level"] == "주의", "d2 main(): 유무상증자 → 주의")
print("\n" + ("❌ 실패 %d" % bad if bad else "✅ test_stage2_gaps 통과"))
sys.exit(1 if bad else 0)
