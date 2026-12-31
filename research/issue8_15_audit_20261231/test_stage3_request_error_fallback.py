# -*- coding: utf-8 -*-
"""stage3 재무 조회가 **실패**했을 때 옛 자료로 내려가지 않는지(이슈 #15 ①) — 가짜 응답·임시 폴더만, 네트워크·운영 DB·운영 캐시 미접촉.

사건: 연결이 끊기면 '자료 없음'과 똑같이 다음 후보(별도재무 → 전년도 / 앞 분기)로 내려가고, 거기서 찾으면 '정상'으로 적었다.
      → 메시지에 REQUEST_ERROR 가 안 남아 2차 시도·백필·결손 알림이 모두 못 봤다.
계약:
  A. 연간: 연결 실패·요청 제한(020)이면 멈춘다(빈 값 · 메시지에 REQUEST_ERROR). 013(자료 없음)·계정 못 찾음은 종전대로 내려간다.
  B. 분기: 전체 재무제표(ALL)·주요계정(SINGLE) 둘 다 같은 규칙.
  C. main() 을 통째로: 2차 시도에서 붙으면 최신 값, 끝까지 안 붙으면 '데이터없음'. 정상 종목은 그대로.
  D. 실패로 남은 행을 dart_backfill.load_gaps(분기만 실패한 종목 포함)와 notify_telegram._fin_gap_kinds 가 센다.
  E. 백필은 연간만 얻고 분기가 막힌 종목을 '복구'로 세지 않는다.
  F. 같은 요청에 14일 안의 013(자료 없음) 답이 캐시에 있으면, 이번 조회가 끊겨도 그 답으로 보고 종전대로 내려간다(별도재무만 내는 회사의
     맞는 값을 지킨다). 이때도 메시지에 REQUEST_ERROR 를 남긴다. 14일이 넘은 013 · 유효기간이 지난 정상 답은 쓰지 않는다.
실행: python tests/test_stage3_request_error_fallback.py   (다른 폴더의 코드를 시험하려면 환경변수 DQ_ROOT)
"""
import contextlib
import io
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

REPO = Path(os.environ.get("DQ_ROOT") or Path(__file__).resolve().parent.parent)
sys.path.insert(0, str(REPO)); os.chdir(REPO)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
TMP = Path(tempfile.mkdtemp())
os.environ["DART_CACHE_DIR"] = str(TMP / "cache")     # 운영 캐시(dart_cache/)를 건드리지 않는다
os.environ["DART_NO_CACHE"] = "1"
os.environ["DART_API_KEY"] = "test-key-not-real-" + "0" * 22

import pandas as pd                             # noqa: E402
import stage3_fundamental_momentum_v2_6 as S3   # noqa: E402
import dart_backfill as B                       # noqa: E402
import notify_telegram as N                     # noqa: E402

P = F = 0


def check(name, cond, info=""):
    global P, F
    if cond:
        P += 1; print(f"  ok    {name}")
    else:
        F += 1; print(f"  FAIL  {name}  {str(info)[:300]}")


class FakeTime:
    def __init__(self, real): self._real = real
    def sleep(self, s): pass
    def __getattr__(self, k): return getattr(self._real, k)


S3.time = FakeTime(S3.time); S3._drate.wait = lambda: 0.0
S3.DART_API_KEY = os.environ["DART_API_KEY"]
CY = S3.datetime.now().year
Y1, Y2 = CY - 1, CY - 2                         # 최신 연도 · 전년도
QS = S3.build_quarterly_attempts()              # [(연도, 분기)…] 최신부터 — 실행하는 달에 따라 다르다
CODE = S3.REPRT_CODES
ERR, LIMIT, NODATA = "ERR", {"status": "020", "message": "요청 제한"}, {"status": "013", "message": "조회된 데이타가 없습니다."}


def ok(cur, prev, fs="CFS", nm="영업이익"):
    it = dict(fs_div=fs, sj_div="IS", account_id="-", account_nm=nm, thstrm_amount=str(cur * 10**8), frmtrm_amount=str(prev * 10**8), frmtrm_q_amount=str(prev * 10**8))
    cf = dict(fs_div=fs, sj_div="CF", account_id="-", account_nm="영업활동현금흐름", thstrm_amount=str(cur * 10**8), frmtrm_amount=str(prev * 10**8))
    return {"status": "000", "message": "정상", "list": [it, cf]}


class Net:
    """table: {(corp, 연도, 보고서코드, 'CFS'|'OFS'|'SINGLE'): 응답 또는 [차례대로 줄 응답…]}. 없는 요청은 013."""

    def __init__(self, table): self.t = table; self.calls = []; self.n = {}

    def __call__(self, url, params=None, timeout=None):
        k = (params["corp_code"], int(params["bsns_year"]), params["reprt_code"], params.get("fs_div") or "SINGLE")
        self.calls.append(k)
        v = self.t.get(k, NODATA)
        if isinstance(v, list):
            i = self.n.get(k, 0); self.n[k] = i + 1; v = v[min(i, len(v) - 1)]
        if v == ERR:
            raise S3.requests.exceptions.ConnectionError("Remote end closed connection")

        class R:
            def json(self): return v
        return R()


def use(table):
    n = Net(table); S3.requests.get = n; S3._LIMIT_HIT["on"] = False
    return n


Y, C = CODE["Y"], "00000001"


def annual(t): n = use(t); return S3.get_annual_metrics(C, "k"), n
def quarterly(t): n = use(t); return S3.get_quarterly_yoy(C, "k"), n
def failed(r, msg, val): return r[val] is None and "REQUEST_ERROR" in str(r[msg]) and r[msg.replace("message", "status")] == "not_found"


print("[A] 연간")
r, n = annual({(C, Y1, Y, "CFS"): ERR, (C, Y2, Y, "CFS"): ok(10, 5)})
check("올해 연결재무 연결 실패 + 전년도 정상 → 전년도 값을 쓰지 않는다(빈 값·REQUEST_ERROR)", failed(r, "dart_annual_message", "annual_year") and r["ocf_latest_억"] is None, r)
check("  실패한 요청에서 멈춘다(재시도 세 번 말고 다른 요청 없음)", set(n.calls) == {(C, Y1, Y, "CFS")} and len(n.calls) == 3, n.calls)
r, _ = annual({(C, Y1, Y, "CFS"): ERR, (C, Y1, Y, "OFS"): ok(7, 5, "OFS")})
check("연결재무 연결 실패 + 별도재무 정상 → 별도재무를 쓰지 않는다", failed(r, "dart_annual_message", "annual_fs_div"), r)
r, _ = annual({(C, Y1, Y, "OFS"): ERR, (C, Y2, Y, "CFS"): ok(10, 5)})
check("연결재무 013 + 별도재무 연결 실패 → 전년도로 안 내려간다", failed(r, "dart_annual_message", "annual_year"), r)
os.environ["DART_NO_CACHE"] = "0"                # 020 뒤의 호출은 네트워크 없이 막히므로, 옛 해가 **캐시에 있을 때** 새는지를 본다
use({(C, Y2, Y, "CFS"): ok(10, 5)}); S3.fetch_report_all(C, Y2, Y, "k", "CFS")
r, _ = annual({(C, Y1, Y, "CFS"): LIMIT})
os.environ["DART_NO_CACHE"] = "1"
check("요청 제한(020) + 전년도가 캐시에 있음 → 쓰지 않는다", failed(r, "dart_annual_message", "annual_year") and "020" in str(r["dart_annual_message"]), r)
r, n = annual({(C, Y2, Y, "CFS"): ok(10, 5)})
check("013(자료 없음)이면 종전대로 전년도", r["annual_year"] == Y2 and r["annual_fs_div"] == "CFS" and r["dart_annual_status"] == "ok" and len(n.calls) == 3, r)
r, _ = annual({(C, Y1, Y, "OFS"): ok(7, 5, "OFS")})
check("013 이면 종전대로 별도재무", r["annual_year"] == Y1 and r["annual_fs_div"] == "OFS", r)
r, _ = annual({(C, Y1, Y, "CFS"): ok(7, 5, nm="매출액"), (C, Y1, Y, "OFS"): ok(8, 5, "OFS")})
check("계정을 못 찾은 응답은 종전대로 다음 후보", r["annual_fs_div"] == "OFS" and r["annual_latest_억"] == 8.0, r)
r, _ = annual({(C, Y1, Y, "CFS"): [ERR, ok(12, 6)], (C, Y2, Y, "CFS"): ok(10, 5)})
check("같은 요청의 재시도에서 붙으면 최신 연도 값", r["annual_year"] == Y1 and r["annual_latest_억"] == 12.0, r)

print("[B] 분기")
(q0y, q0p), (q1y, q1p) = QS[0], QS[1]; k0, k1 = CODE[q0p], CODE[q1p]
r, n = quarterly({(C, q0y, k0, "CFS"): ERR, (C, q1y, k1, "CFS"): ok(3, 2)})
check("최신 분기 ALL 연결 실패 + 앞 분기 정상 → 앞 분기를 쓰지 않는다", failed(r, "dart_q_message", "q_period") and set(n.calls) == {(C, q0y, k0, "CFS")}, r)
r, _ = quarterly({(C, q0y, k0, "CFS"): ERR, (C, q0y, k0, "OFS"): ok(3, 2, "OFS")})
check("ALL 연결재무 실패 + 별도재무 정상 → 쓰지 않는다", failed(r, "dart_q_message", "q_period"), r)
r, _ = quarterly({(C, q0y, k0, "SINGLE"): ERR, (C, q1y, k1, "CFS"): ok(3, 2)})
check("주요계정(SINGLE) 연결 실패 + 앞 분기 정상 → 쓰지 않는다", failed(r, "dart_q_message", "q_period") and "SINGLE" in r["dart_q_message"], r)
os.environ["DART_NO_CACHE"] = "0"
use({(C, q1y, k1, "CFS"): ok(3, 2)}); S3.fetch_report_all(C, q1y, k1, "k", "CFS")
r, _ = quarterly({(C, q0y, k0, "CFS"): LIMIT})
os.environ["DART_NO_CACHE"] = "1"
check("요청 제한(020) + 앞 분기가 캐시에 있음 → 쓰지 않는다", failed(r, "dart_q_message", "q_period"), r)
r, _ = quarterly({(C, q1y, k1, "CFS"): ok(3, 2)})
check("013 이면 종전대로 앞 분기", r["q_period"] == f"{q1y} {q1p}" and r["dart_q_status"] == "ok", r)
r, _ = quarterly({(C, q0y, k0, "SINGLE"): ok(4, 2)})
check("013 이면 종전대로 주요계정", r["q_period"] == f"{q0y} {q0p}" and r["q_source_api"] == "fnlttSinglAcnt", r)

print("[F] 끊긴 날, 같은 요청의 지난 013 답")
FIN = Path(os.environ["DART_CACHE_DIR"]) / "fin"


def aged(seed, days, table, fn):
    """seed 를 캐시에 채우고(정상 답은 1일 전, 013 은 days 일 전으로) table 의 망에서 fn 을 부른다."""
    for p in FIN.glob("*.json"): p.unlink()
    os.environ["DART_NO_CACHE"] = "0"; use(seed)
    for (cc, y, rc, fs) in seed: (S3.fetch_report_single(cc, y, rc, "k") if fs == "SINGLE" else S3.fetch_report_all(cc, y, rc, "k", fs))
    for p in FIN.glob("*.json"):
        t = S3.time.time() - 86400 * (days if '"013"' in p.read_text(encoding="utf-8") else 1); os.utime(p, (t, t))
    before = {p.name: p.stat().st_mtime for p in FIN.glob("*.json")}
    use(table); r = fn(C, "k"); same = before == {p.name: p.stat().st_mtime for p in FIN.glob("*.json")}
    os.environ["DART_NO_CACHE"] = "1"
    return r, same


OFSCO = {(C, Y1, Y, "CFS"): NODATA, (C, Y1, Y, "OFS"): ok(7, 5, "OFS")}
for nm, dead in (("연결 실패", ERR), ("요청 제한(020)", LIMIT)):
    r, same = aged(OFSCO, 1, {(C, Y1, Y, "CFS"): dead}, S3.get_annual_metrics)
    check(f"별도재무 회사 · 어제 013 + 별도재무 캐시 · 오늘 {nm} → 별도재무 값 그대로", r["annual_year"] == Y1 and r["annual_fs_div"] == "OFS" and r["annual_latest_억"] == 7.0 and r["dart_annual_status"] == "ok", r)
    check("  지난 답을 썼다는 표시(REQUEST_ERROR)가 남고, 캐시는 새로 쓰지 않는다", "REQUEST_ERROR" in r["dart_annual_message"] and "1일 전" in r["dart_annual_message"] and same, r["dart_annual_message"])
r, _ = aged(OFSCO, 13.9, {(C, Y1, Y, "CFS"): ERR}, S3.get_annual_metrics)
check("13.9일 전 013 은 쓴다", r["annual_fs_div"] == "OFS", r)
r, _ = aged(OFSCO, 14.1, {(C, Y1, Y, "CFS"): ERR}, S3.get_annual_metrics)
check("14.1일 전 013 은 안 쓴다(그 사이 새 보고서가 나왔을 수 있다)", failed(r, "dart_annual_message", "annual_year"), r)
r, _ = aged(OFSCO, 1, OFSCO, S3.get_annual_metrics)
check("망이 멀쩡하면 표시가 안 붙는다(종전과 같은 메시지)", r["annual_fs_div"] == "OFS" and r["dart_annual_message"] == "연간 영업이익 YoY 계산 성공", r["dart_annual_message"])
r, _ = aged({(C, Y1, Y, "CFS"): NODATA, (C, Y1, Y, "OFS"): NODATA, (C, Y2, Y, "CFS"): ok(10, 5)}, 1, {(C, Y1, Y, "CFS"): ERR, (C, Y1, Y, "OFS"): ERR}, S3.get_annual_metrics)
check("최신 연도가 정말 없던 회사 → 전년도 값 + 표시", r["annual_year"] == Y2 and "REQUEST_ERROR" in r["dart_annual_message"], r)
r, _ = aged({(C, Y1, Y, "CFS"): NODATA, (C, Y1, Y, "OFS"): NODATA}, 1, {(C, Y1, Y, "CFS"): ERR, (C, Y1, Y, "OFS"): NODATA}, S3.get_annual_metrics)
check("끝까지 없는 회사도 앞에서 지난 답을 썼으면 표시가 남는다", failed(r, "dart_annual_message", "annual_year"), r)
for p in FIN.glob("*.json"): p.unlink()
os.environ["DART_NO_CACHE"] = "0"; use({(C, Y1, Y, "CFS"): ok(12, 6), (C, Y2, Y, "CFS"): ok(10, 5)}); S3.fetch_report_all(C, Y1, Y, "k", "CFS")
for p in FIN.glob("*.json"): t = S3.time.time() - 15 * 86400; os.utime(p, (t, t))
S3.fetch_report_all(C, Y2, Y, "k", "CFS"); r, _ = annual({(C, Y1, Y, "CFS"): ERR}); os.environ["DART_NO_CACHE"] = "1"
check("최신 연도 정상 답의 유효기간이 지난 날 끊김 → 전년도로 안 내려간다(7/21~8/03 의 모양)", failed(r, "dart_annual_message", "annual_year"), r)
r, _ = aged({(C, q0y, k0, "CFS"): NODATA, (C, q0y, k0, "OFS"): ok(3, 2, "OFS")}, 1, {(C, q0y, k0, "CFS"): ERR}, S3.get_quarterly_yoy)
check("분기: 별도재무 회사의 최신 분기 그대로 + 표시", r["q_period"] == f"{q0y} {q0p}" and r["q_fs_div"] == "OFS" and "REQUEST_ERROR" in r["dart_q_message"], r)
S1 = {(C, q0y, k0, "CFS"): NODATA, (C, q0y, k0, "OFS"): NODATA, (C, q0y, k0, "SINGLE"): NODATA, (C, q1y, k1, "CFS"): ok(3, 2)}
r, _ = aged(S1, 1, {k: ERR for k in S1}, S3.get_quarterly_yoy)
check("분기: 최신 분기가 정말 없던 회사 → 앞 분기 + 표시(주요계정 013 포함)", r["q_period"] == f"{q1y} {q1p}" and "SINGLE" in r["dart_q_message"] and "REQUEST_ERROR" in r["dart_q_message"], r)
r, _ = aged(S1, 1, {k: LIMIT for k in S1}, S3.get_quarterly_yoy)
check("  요청 제한이 확인된 뒤의 (네트워크 없는) 요청도 지난 답을 쓴다", r["q_period"] == f"{q1y} {q1p}" and "호출 생략" in r["dart_q_message"], r)
S2 = {(C, q0y, k0, "CFS"): NODATA, (C, q0y, k0, "OFS"): NODATA, (C, q0y, k0, "SINGLE"): ok(4, 2)}
r, _ = aged(S2, 1, {k: ERR for k in S2}, S3.get_quarterly_yoy)
check("분기: 주요계정으로 찾던 회사 → 같은 값 + 표시", r["q_source_api"] == "fnlttSinglAcnt" and "REQUEST_ERROR" in r["dart_q_message"], r)

for p in FIN.glob("*.json"): p.unlink()
os.environ["DART_NO_CACHE"] = "0"; use({(C, Y1, Y, "CFS"): NODATA}); S3.fetch_report_all(C, Y1, Y, "k", "CFS"); p = next(FIN.glob("*.json"))
p.write_text(p.read_text(encoding="utf-8").replace('"013"', '"020"'), encoding="utf-8"); t = S3.time.time() - 86400; os.utime(p, (t, t))
r, _ = annual({(C, Y1, Y, "CFS"): ERR, (C, Y1, Y, "OFS"): ok(7, 5, "OFS")}); os.environ["DART_NO_CACHE"] = "1"
check("캐시에 남은 답이 013 이 아니면(옛 020 등) 쓰지 않는다", failed(r, "dart_annual_message", "annual_year"), r)

print("[C] main() 통째로 — 2차 시도·남는 행")
CORP = {"정상": "00000011", "나중에붙음": "00000012", "끝까지실패": "00000013", "분기만실패": "00000014", "자료없음": "00000015"}
tbl = {}
for nm, c in CORP.items():
    if nm == "자료없음":
        continue
    tbl[(c, Y1, Y, "CFS")] = ok(20, 10); tbl[(c, Y2, Y, "CFS")] = ok(10, 5)
    tbl[(c, q0y, k0, "CFS")] = ok(6, 3); tbl[(c, q1y, k1, "CFS")] = ok(3, 2)
tbl[(CORP["나중에붙음"], Y1, Y, "CFS")] = [ERR, ERR, ERR, ok(20, 10)]
tbl[(CORP["끝까지실패"], Y1, Y, "CFS")] = ERR
tbl[(CORP["분기만실패"], q0y, k0, "CFS")] = ERR
work = TMP / "work"; work.mkdir()
pd.DataFrame([dict(ticker=f"{i:06d}", name=nm, corp_code=c, sector="화학", oversold_score=60) for i, (nm, c) in enumerate(CORP.items(), 1)]).to_csv(
    work / "v2_kospi_filtered_safe_20990101_0000.csv", index=False, encoding="utf-8-sig")
use(tbl); os.environ["V2_INPUT_MARKET"] = "kospi"; os.chdir(work)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    S3.main()
os.chdir(REPO)
D = pd.read_csv(next(work.glob("v2_kospi_final_*.csv")), dtype={"ticker": str, "corp_code": str}).set_index("name")
check("정상 종목: 최신 연도·최신 분기", D.loc["정상", "annual_year"] == Y1 and D.loc["정상", "q_period"] == f"{q0y} {q0p}", D.loc["정상"].to_dict())
check("2차 시도에서 붙은 종목: 최신 연도(전년도 값이 아니다)", D.loc["나중에붙음", "annual_year"] == Y1 and D.loc["나중에붙음", "annual_latest_억"] == 20, D.loc["나중에붙음"].to_dict())
check("끝까지 실패: 연도 빈 값 · '데이터없음' · 메시지에 REQUEST_ERROR", pd.isna(D.loc["끝까지실패", "annual_year"]) and D.loc["끝까지실패", "ocf_pattern"] == "데이터없음"
      and "REQUEST_ERROR" in str(D.loc["끝까지실패", "dart_annual_message"]), D.loc["끝까지실패"].to_dict())
check("분기만 실패: 연간은 최신 · 분기는 빈 값", D.loc["분기만실패", "annual_year"] == Y1 and pd.isna(D.loc["분기만실패", "q_period"]), D.loc["분기만실패"].to_dict())
check("2차 시도 대상 = 세 종목(붙음·끝까지·분기만)", "DART 연결오류 3종목 2차 시도" in buf.getvalue() and "복구 1/3" in buf.getvalue(), [x for x in buf.getvalue().splitlines() if "2차" in x])

print("[D] 백필 대상·결손 알림")
db = TMP / "h.db"; con = sqlite3.connect(db)
D.reset_index().assign(run_id="20990101", market="kospi").to_sql("stage3_final", con, index=False); con.commit()
keep = B.DB; B.DB = db
gaps = {nm for _, nm, _ in B.load_gaps()[1]}
B.DB = keep
check("load_gaps: 끝까지실패·분기만실패·자료없음(정상 종목은 아님)", gaps == {"끝까지실패", "분기만실패", "자료없음"}, gaps)
conn, other = N._fin_gap_kinds(con, "20990101"); con.close()
check("_fin_gap_kinds: 연결 실패 1(끝까지실패) · 자료없음은 따로", conn == {"kospi": 1} and not (other or {}).get("kospi"), (conn, other))

print("[E] 백필의 셈")
sv = (B.load_gaps, S3.get_annual_metrics, S3.get_quarterly_yoy, sys.argv)
B.load_gaps = lambda run_id=None, limit=None: ("20990101", [(f"{i:06d}", f"종목{i}", f"{i:08d}") for i in range(1, 5)])
S3.get_annual_metrics = lambda cc, key: dict(S3.empty_annual(message="ok"), **{"ocf_latest_억": 1.0})
S3.get_quarterly_yoy = lambda cc, key: S3.empty_quarterly(message="X ALL: REQUEST_ERROR after 3 retries")
sys.argv = ["dart_backfill.py", "--sleep", "0", "--max-streak", "3"]
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    B.main()
B.load_gaps, S3.get_annual_metrics, S3.get_quarterly_yoy, sys.argv = sv
check("연간은 얻고 분기만 막힘 → 연결실패로 세고 연속 3에서 멈춘다", "복구 0 / 자료없음 0 / 연결실패 3" in buf.getvalue() and "⏹" in buf.getvalue(), buf.getvalue()[-300:])

print(f"\n{'❌ 실패 ' + str(F) if F else '✅ test_stage3_request_error_fallback 통과'} ({P}/{P + F}항목)")
sys.exit(1 if F else 0)
