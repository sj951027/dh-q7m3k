# -*- coding: utf-8 -*-
"""stage3 연간 조회 — 1~2월에 '작년 사업보고서' 조회가 끊겨도 재작년 값을 잃지 않는지(이슈 #15 ① 보완). 가짜 날짜·가짜 응답·임시 폴더만, 네트워크·운영 DB·캐시 미접촉.

사건: 새해 첫날부터 연간 후보가 [작년, 재작년]으로 바뀌는데 작년 사업보고서는 3월에야 나온다. '조회 실패면 멈춘다'만 있으면
      그 해를 아직 물어본 적 없는 회사(1/4 첫 배치는 전 종목)가 끊긴 날, 캐시에 재작년 값이 있어도 통째로 빈 값이 된다.
계약:
  A. 1~2월 · 작년 사업보고서 · 물어본 적 없거나 지난 답이 '없음'(013) → 이번 조회가 끊겨도 '없음'으로 보고 재작년으로 간다. 메시지에 REQUEST_ERROR 는 남는다.
  B. 그 해 보고서를 한 번이라도 받은 회사 · 재작년 보고서 · 분기 · 3월부터는 종전대로 '조회 실패'(빈 값).
  C. 망이 멀쩡하면 값도 메시지도 그대로.
실행: python tests/test_stage3_newyear_annual.py   (다른 폴더의 코드를 시험하려면 환경변수 DQ_ROOT)
"""
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

REPO = Path(os.environ.get("DQ_ROOT") or Path(__file__).resolve().parent.parent)
sys.path.insert(0, str(REPO)); os.chdir(REPO)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
TMP = Path(tempfile.mkdtemp())
os.environ["DART_CACHE_DIR"] = str(TMP / "cache")     # 운영 캐시(dart_cache/)를 건드리지 않는다
os.environ["DART_NO_CACHE"] = "0"
for k in ("DART_FIN_TTL_DAYS", "DART_NODATA_TTL_HOURS"):
    os.environ.pop(k, None)

import stage3_fundamental_momentum_v2_6 as S3   # noqa: E402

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


class Day(datetime):
    today_ = None

    @classmethod
    def now(cls, tz=None): return cls.today_


S3.time = FakeTime(S3.time); S3._drate.wait = lambda: 0.0; S3.datetime = Day
FIN = TMP / "cache" / "fin"
C, Y, Q3 = "00000001", S3.REPRT_CODES["Y"], S3.REPRT_CODES["Q3"]
HTML = "HTML"      # 점검 화면처럼 JSON 이 아닌 응답
ERR, LIMIT, NODATA = "ERR", {"status": "020", "message": "요청 제한"}, {"status": "013", "message": "조회된 데이타가 없습니다."}


def ok(cur, prev, fs="CFS"):
    amt = dict(thstrm_amount=str(cur * 10**8), frmtrm_amount=str(prev * 10**8), frmtrm_q_amount=str(prev * 10**8), fs_div=fs, account_id="-")
    return {"status": "000", "message": "정상", "list": [dict(amt, sj_div="IS", account_nm="영업이익"), dict(amt, sj_div="CF", account_nm="영업활동현금흐름")]}


def use(table, default=NODATA):
    def get(url, params=None, timeout=None):
        v = table.get((int(params["bsns_year"]), params["reprt_code"], params.get("fs_div") or "SINGLE"), default)
        if v == ERR:
            raise S3.requests.exceptions.ConnectionError("Remote end closed connection")
        if v == HTML:
            raise ValueError("Expecting value: line 1 column 1 (char 0)")
        return type("R", (), {"json": lambda self: v})()
    S3.requests.get = get; S3._LIMIT_HIT["on"] = False


def run(day, cached, net, fn=None):
    """cached = {(연도, 보고서, 연결/별도): (답, 며칠 전)} 를 캐시에 깔고, day 에 net 의 망에서 부른다. → (결과, 캐시가 그대로인가)"""
    for p in FIN.glob("*.json"): p.unlink()
    Day.today_ = datetime.strptime(day, "%Y%m%d")
    for (y, rc, fs), (v, days) in cached.items():
        old = set(FIN.glob("*.json")); use({(y, rc, fs): v}); S3.fetch_report_all(C, y, rc, "k", fs)
        t = S3.time.time() - days * 86400
        for p in set(FIN.glob("*.json")) - old: os.utime(p, (t, t))
    before = {p.name: p.stat().st_mtime for p in FIN.glob("*.json")}
    use(net, default=ERR if net.get("all") == ERR else NODATA)
    r = (fn or S3.get_annual_metrics)(C, "k")
    return r, before == {p.name: p.stat().st_mtime for p in FIN.glob("*.json")}


def failed(r, msg="dart_annual_message", val="annual_year"): return r[val] is None and "REQUEST_ERROR" in str(r[msg])


DEAD = {"all": ERR}
CFS25 = {(2025, Y, "CFS"): (ok(10, 5), 3)}
OFS25 = {(2025, Y, "CFS"): (NODATA, 3), (2025, Y, "OFS"): (ok(7, 5, "OFS"), 3)}

print("[A] 1~2월 · 작년(2026) 사업보고서 조회가 끊긴 날")
for day in ("20270104", "20270228"):
    r, same = run(day, CFS25, DEAD)
    check(f"{day} 처음 묻는 회사 + 2025 연결재무가 캐시에 있음 → 2025 값", r["annual_year"] == 2025 and r["annual_latest_억"] == 10.0 and r["ocf_latest_억"] == 10.0 and r["dart_annual_status"] == "ok", r)
    check("  메시지에 REQUEST_ERROR 가 남는다(2차 시도가 다시 묻는다) · 캐시는 새로 쓰지 않는다", "REQUEST_ERROR" in r["dart_annual_message"] and "제출기한 전" in r["dart_annual_message"] and same, r["dart_annual_message"])
r, _ = run("20270104", OFS25, DEAD)
check("별도재무 회사 → 2025 별도재무 값", r["annual_year"] == 2025 and r["annual_fs_div"] == "OFS", r)
r, _ = run("20270104", CFS25, {(2026, Y, "CFS"): LIMIT, (2026, Y, "OFS"): LIMIT})
check("요청 제한(020)도 같다", r["annual_year"] == 2025 and "020" in r["dart_annual_message"], r)
r, _ = run("20270215", {**CFS25, (2026, Y, "CFS"): (NODATA, 20), (2026, Y, "OFS"): (NODATA, 20)}, DEAD)
check("14일이 넘은 '없음' 답뿐인 회사도 2025 값", r["annual_year"] == 2025, r)
os.environ["DART_NO_CACHE"] = "1"
r, _ = run("20270104", {}, {(2026, Y, "CFS"): ERR, (2026, Y, "OFS"): ERR, (2025, Y, "CFS"): ok(10, 5)})
os.environ["DART_NO_CACHE"] = "0"
check("캐시를 꺼도(DART_NO_CACHE=1) 같다", r["annual_year"] == 2025 and "REQUEST_ERROR" in r["dart_annual_message"], r)

print("[B] 넓어지면 안 되는 곳")
r, _ = run("20270215", {**CFS25, (2026, Y, "CFS"): (ok(12, 10), 15)}, DEAD)
check("2026 보고서를 이미 받아 본 회사(12월 결산이 아닌 회사 등) → 2025 로 안 내려간다", failed(r), r)
r, _ = run("20270104", {(2025, Y, "CFS"): (ok(10, 5), 15)}, DEAD)
check("2025 답도 유효기간이 지났으면 빈 값", failed(r), r)
r, _ = run("20270104", {}, DEAD)
check("아무 답도 없던 회사는 빈 값", failed(r) and r["dart_annual_message"].startswith("2025 CFS"), r)
r, _ = run("20270301", CFS25, DEAD)
check("3월부터는 빈 값(제출이 시작된다)", failed(r), r)
r, _ = run("20261231", {(2024, Y, "CFS"): (ok(10, 5), 3)}, DEAD)
check("12월에는 빈 값", failed(r), r)
r, _ = run("20270104", {(2026, S3.REPRT_CODES["H1"], "CFS"): (ok(3, 2), 3)}, DEAD, S3.get_quarterly_yoy)
check("분기는 1월에도 종전대로 — 앞 분기로 안 내려간다", failed(r, "dart_q_message", "q_period"), r)

r, _ = run("20270401", {(2026, Y, "CFS"): (NODATA, 5)}, {(2026, Y, "CFS"): HTML, (2026, Y, "OFS"): ok(7, 5, "OFS")})
check("점검 화면(JSON 아님)이 와도 14일 안 '없음' 답이 있으면 별도재무 값 · 표시는 남는다", r["annual_year"] == 2026 and r["annual_fs_div"] == "OFS" and "REQUEST_ERROR" in r["dart_annual_message"], r)
r, _ = run("20270104", {(2026, Q3, "CFS"): (NODATA, 5)}, {(2026, Q3, "CFS"): ERR}, S3.get_quarterly_yoy)
check("분기가 끝까지 없는 회사도 앞에서 끊겼던 표시가 남는다(2차 시도가 다시 묻는다)", failed(r, "dart_q_message", "q_period"), r)

print("[C] 망이 멀쩡한 날")
r, _ = run("20270104", CFS25, {})
check("2026 이 정말 없으면 2025 값 · 표시 없음", r["annual_year"] == 2025 and r["dart_annual_message"] == "연간 영업이익 YoY 계산 성공", r)
r, _ = run("20270104", CFS25, {(2026, Y, "CFS"): ok(12, 10)})
check("2026 이 이미 나온 회사는 2026 값", r["annual_year"] == 2026 and r["annual_latest_억"] == 12.0, r)

print(f"\n{'❌ 실패 ' + str(F) if F else '✅ test_stage3_newyear_annual 통과'} ({P}/{P + F}항목)")
sys.exit(1 if F else 0)
