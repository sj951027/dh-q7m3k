# -*- coding: utf-8 -*-
"""자료 건강 점검표(2026-10-18) — 순수 함수 계약 + 과거 사고 되감기 재현(운영 DB 읽기 전용).

계약:
  A. trading_lag: 거래일 달력으로 센다(주말·휴장 건너뜀). 같은 날이면 0, 자료 없으면 None.
  B. assess: 허용 지연 초과 → 'lag', 마지막 날 건수가 평소 절반 미만 → 'count', 자료 없음 → 'missing', 나머지 'ok'.
     건수 검사를 안 하는 갈래(공시 등)는 건수가 줄어도 'ok'. 신용잔고는 허용 4(정상 3거래일 지연).
  C. 되감기(실제 DB, fetched_at 기준): 보충표 10/06 시점 → 뒤처짐 경고 · 수급 9/11 시점 → 뒤처짐 경고 ·
     현재 시점 → 그 두 갈래는 ok(사고가 고쳐진 상태). DB 가 없으면 C 는 건너뛴다.
  D. telegram_lines 는 예외 없이 목록을 돌려준다.
실행: python tests/test_data_health.py
"""
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import data_health as dh  # noqa: E402

fails = 0


def check(name, cond):
    global fails
    print(("  OK  " if cond else "  FAIL") + " " + name)
    if not cond:
        fails += 1


print("[A] trading_lag")
cal = ["20261006", "20261007", "20261008", "20261012", "20261013", "20261014", "20261015", "20261016"]   # 10/9 휴장·주말 없음
check("같은 날 0", dh.trading_lag("20261016", "20261016", cal) == 0)
check("하루 전 1", dh.trading_lag("20261015", "20261016", cal) == 1)
check("주말·휴장 건너뛰고 셈(10/08 → 10/16 = 5거래일)", dh.trading_lag("20261008", "20261016", cal) == 5)
check("달력에 없는 날짜(10/11 토)도 그 사이 거래일로 셈(10/12~16 = 5)", dh.trading_lag("20261011", "20261016", cal) == 5)
check("자료 없음 None", dh.trading_lag(None, "20261016", cal) is None)
check("기준일보다 뒤면 0", dh.trading_lag("20261017", "20261016", cal) == 0)

print("[B] assess")
ok = {"last": "20261016", "n_last": 2600, "n_hist": [2630] * 10}
br = {k: dict(ok) for k, *_ in dh.BRANCHES}
br["credit"] = {"last": "20261013", "n_last": 2416, "n_hist": [2420] * 10}      # 정상 3거래일 지연
br["consensus"] = {"last": "20261012", "n_last": 2515, "n_hist": [2516] * 5}   # 주 1회
rows = dh.assess(br, "20261016", cal)
st = {r["key"]: r["status"] for r in rows}
check("전부 정상이면 전부 ok", all(v == "ok" for v in st.values()))
check("경고 줄 없음", dh.warning_lines(rows, "20261016") == [])
br2 = {k: dict(v) for k, v in br.items()}
br2["extra"] = {"last": "20261008", "n_last": 136, "n_hist": [136] * 10}
br2["credit"] = {"last": "20261007", "n_last": 2400, "n_hist": [2420] * 10}    # 6거래일 → 허용 4 초과
br2["flows"] = {"last": "20261016", "n_last": 900, "n_hist": [2760] * 10}      # 건수 급감
br2["dart"] = {"last": "20261016", "n_last": 1, "n_hist": [23] * 10}           # 건수 검사 안 함
br2["uni_events"] = {"last": None, "n_last": None, "n_hist": []}
rows2 = dh.assess(br2, "20261016", cal)
st2 = {r["key"]: r for r in rows2}
check("보충표 5거래일 뒤처짐 → lag", st2["extra"]["status"] == "lag" and st2["extra"]["lag"] == 5)
check("신용잔고 6거래일 → lag(허용 4)", st2["credit"]["status"] == "lag")
check("수급 건수 절반 미만 → count", st2["flows"]["status"] == "count")
check("공시는 건수 검사 안 함 → ok", st2["dart"]["status"] == "ok")
check("상장 변화 자료 없음 → missing", st2["uni_events"]["status"] == "missing")
w = dh.warning_lines(rows2, "20261016")
check("경고 줄 4개, 전부 ⚠️ 로 시작", len(w) == 4 and all(x.startswith("⚠️") for x in w))
check("경고 문구에 갈래 이름·날짜", any("보충표" in x and "10/08" in x for x in w))
md = dh.to_markdown(rows2, "20261016", "now")
check("markdown 표에 14갈래 행", md.count("\n| ") == len(dh.BRANCHES) + 1)
# [2026-11-01 J14] 시장 수급(KRX) 갈래 — 하루 24행(2시장×12), 멈추면 lag, 반으로 줄면 count
br3 = {k: dict(ok) for k, *_ in dh.BRANCHES}; br3["credit"] = dict(br["credit"]); br3["consensus"] = dict(br["consensus"])
br3["mkt_flows"] = {"last": "20261014", "n_last": 24, "n_hist": [24] * 10}
check("시장 수급 갈래 있음·허용 지연 0·건수 검사", "mkt_flows" in dh.ALLOWED and dh.ALLOWED["mkt_flows"] == 0 and dh.CHECK_COUNT["mkt_flows"])
check("수급 2거래일 멈춤 → lag", {r["key"]: r for r in dh.assess(br3, "20261016", cal)}["mkt_flows"]["status"] == "lag")
br3["mkt_flows"] = {"last": "20261016", "n_last": 10, "n_hist": [24] * 10}
check("건수 절반 미만(10/24) → count", {r["key"]: r for r in dh.assess(br3, "20261016", cal)}["mkt_flows"]["status"] == "count")

print("[C] 되감기 — 과거 사고 재현(실제 DB, 읽기 전용)")
if os.path.exists(dh.OHLCV_DB):
    rows_a, ref_a, w_a = dh.run(asof="20261006_2359")
    ex = {r["key"]: r for r in rows_a}
    check("보충표 10/06 시점: 뒤처짐 경고(실측 마지막 9/23)", ex.get("extra", {}).get("status") == "lag" and ref_a == "20261006")
    rows_b, ref_b, w_b = dh.run(asof="20260911_2359")
    fb = {r["key"]: r for r in rows_b}
    check("수급 9/11 시점: 뒤처짐 경고(실측 마지막 9/09)", fb.get("flows", {}).get("status") == "lag")
    rows_d, ref_d, w_d = dh.run(asof="20261010_2359")
    fd = {r["key"]: r for r in rows_d}
    check("보충표 종목 수급 10/10 시점: 전체 수급은 ok 인데 보충표 종목만 뒤처짐 ⚠️(실측 마지막 8/25 — Codex F6)",
          fd.get("flows", {}).get("status") == "ok" and fd.get("flows_extra", {}).get("status") == "lag")
    rows_c, ref_c, w_c = dh.run()
    fc = {r["key"]: r for r in rows_c}
    check("현재: 보충표·수급·보충표 종목 수급 전부 ok(고쳐진 상태)", fc.get("extra", {}).get("status") == "ok" and fc.get("flows", {}).get("status") == "ok" and fc.get("flows_extra", {}).get("status") == "ok")
    check("현재: 신용잔고 지연이 허용 안(3≤4)", fc.get("credit", {}).get("status") == "ok" and (fc["credit"]["lag"] or 0) <= 4)
    print("   현재 경고:", w_c or "없음")
else:
    print("   (DB 없음 — 건너뜀)")

print("[E] [2026-11-07 F1·F5·F3] 시장별 부분 갱신 · 되감기 시각 형식 · 산출 상태")
cal_e = [f"202611{d:02d}" for d in (2, 3, 4, 5, 6)]
br = {"mkt_flows": {"last": "20261106", "n_last": 12, "n_hist": [24] * 10, "parts_last": {"KOSPI": "20261106", "KOSDAQ": "20261104"}}}
re_ = {r["key"]: r for r in dh.assess(br, "20261106", cal_e)}
check("F1: 전체 마지막 날짜는 최신인데 코스닥만 2일 멈춤 → lag(일부만 갱신)", re_["mkt_flows"]["status"] == "lag" and "KOSDAQ" in re_["mkt_flows"]["note"])
br2 = {"mkt_flows": {"last": "20261106", "n_last": 24, "n_hist": [24] * 10, "parts_last": {"KOSPI": "20261106", "KOSDAQ": "20261106"}}}
check("F1: 두 시장 다 최신 → ok", {r["key"]: r for r in dh.assess(br2, "20261106", cal_e)}["mkt_flows"]["status"] == "ok")
check("F5: 되감기 인자 형식 변환", dh._asof_ts("20261030_2359") == "2026-10-30 23:59:59" and dh._asof_ts(None) is None and dh._asof_ts("20261030") is None)
br3 = {"flows_json": {"last": "20261106", "n_last": None, "n_hist": [], "parts_last": {"KOSPI": "20261106", "KOSDAQ": "20261106"}, "state": "수급 갱신 partial"}}
check("F3: 입력은 최신이어도 산출 상태 플래그 → state 경고", {r["key"]: r for r in dh.assess(br3, "20261106", cal_e)}["flows_json"]["status"] == "state"
      and any("산출 상태" in w for w in dh.warning_lines(dh.assess(br3, "20261106", cal_e), "20261106")))
check("갈래 19개(flows_json·paper_json 추가)", len(dh.BRANCHES) == 19 and {"flows_json", "paper_json"} <= set(dh.ALLOWED))
br4 = {"paper_json": {"last": "20261106", "n_last": 0, "n_hist": [], "state": "계좌 0장"}}
check("[중간점검 F3] 날짜는 같은데 계좌 0장 → state 경고", {r["key"]: r for r in dh.assess(br4, "20261106", cal_e)}["paper_json"]["status"] == "state")
if os.path.exists(dh.OHLCV_DB) and os.path.exists(dh.MARKET_FLOWS_DB):
    rb, _, _ = dh.collect(asof="20261030_2359")
    check("F5 되감기(실 DB): 10/30 시점 시장 수급 마지막 날짜 ≤ 20261030(종전엔 11/2 적재분이 섞였음)", (rb.get("mkt_flows") or {}).get("last", "99999999") <= "20261030")

print("[F] [2026-12-14] 실적 증분 수집 — 조회는 했는데 새 보고서가 없던 날(사건: 12/14 '2거래일 뒤처짐' 가짜 경고)")
import sqlite3  # noqa: E402
import tempfile  # noqa: E402

cal_f = ["20261208", "20261209", "20261210", "20261211", "20261214"]
h0 = {"last": "20261210", "n_last": 1, "n_hist": [1, 3, 2]}
b1 = dh.earn_branch(dict(h0), "20261214")
check("행은 12/10 이 마지막 · 조회 성공은 12/14 → 마지막 날 12/14 · 그날 건수 0 · 앞 건수는 이력으로", b1 == {"last": "20261214", "n_last": 0, "n_hist": [1, 1, 3, 2][:dh.HIST_DAYS]})
check("그 결과로 판정하면 ok(종전엔 lag)", {r["key"]: r for r in dh.assess({"earn_fetch": b1}, "20261214", cal_f)}["earn_fetch"]["status"] == "ok"
      and {r["key"]: r for r in dh.assess({"earn_fetch": dict(h0)}, "20261214", cal_f)}["earn_fetch"]["status"] == "lag")
check("조회 성공일이 행 날짜보다 앞이면 그대로", dh.earn_branch(dict(h0), "20261209") == h0)
check("조회 성공일이 없거나 형식이 틀리면 그대로", dh.earn_branch(dict(h0), None) == h0 and dh.earn_branch(dict(h0), "") == h0 and dh.earn_branch(dict(h0), "어제") == h0)
check("행이 하나도 없어도 조회 성공일이 있으면 그 날", dh.earn_branch({"last": None, "n_last": None, "n_hist": []}, "20261214") == {"last": "20261214", "n_last": 0, "n_hist": []})
b2 = dh.earn_branch(dict(h0), "20261210")
check("수집이 멈춰 조회 성공일이 12/10 에 머물면 12/14 에 뒤처짐으로 잡힌다(진짜 멈춤은 그대로 경고)",
      {r["key"]: r for r in dh.assess({"earn_fetch": b2}, "20261214", cal_f)}["earn_fetch"]["status"] == "lag")
with tempfile.TemporaryDirectory() as td:
    ep = os.path.join(td, "earnings.db")
    c0 = sqlite3.connect(ep)
    c0.executescript("CREATE TABLE earnings_raw(ticker TEXT, fetched_at TEXT); CREATE TABLE earnings_meta(key TEXT PRIMARY KEY, value TEXT);")
    from datetime import datetime as _dt, timedelta as _td  # noqa: E402
    d_old = (_dt.now() - _td(days=6)).strftime("%Y%m%d"); d_new = _dt.now().strftime("%Y%m%d")
    c0.execute("INSERT INTO earnings_raw VALUES('000000', ?)", (d_old + "_2015",))
    c0.execute("INSERT INTO earnings_meta VALUES('last_end', ?)", (d_new,)); c0.commit(); c0.close()
    nope = os.path.join(td, "없는.db")
    out_f, _, _ = dh.collect(ohlcv_db=nope, history_db=nope, earnings_db=ep)
    check("collect: 임시 DB 에서 마지막 날 = earnings_meta.last_end", (out_f.get("earn_fetch") or {}).get("last") == d_new and out_f["earn_fetch"]["n_last"] == 0)
    out_g, _, _ = dh.collect(ohlcv_db=nope, history_db=nope, earnings_db=ep, asof=d_new + "_2359")
    check("collect: 되감기(asof)에는 조회 성공일을 쓰지 않는다(행 날짜 그대로)", (out_g.get("earn_fetch") or {}).get("last") == d_old)
    c1 = sqlite3.connect(ep); c1.execute("DROP TABLE earnings_meta"); c1.commit(); c1.close()
    out_h, _, _ = dh.collect(ohlcv_db=nope, history_db=nope, earnings_db=ep)
    check("collect: earnings_meta 표가 없어도 종전대로(행 날짜)", (out_h.get("earn_fetch") or {}).get("last") == d_old)
if os.path.exists(dh.OHLCV_DB) and os.path.exists(dh.EARNINGS_DB):
    rows_n, ref_n, w_n = dh.run()
    en = {r["key"]: r for r in rows_n}.get("earn_fetch", {})
    print(f"   현재(실 DB): 실적 증분 수집 마지막 {en.get('last')} · 지연 {en.get('lag')} · {en.get('status')}")

print("[D] telegram_lines 예외 없음")
check("목록 반환", isinstance(dh.telegram_lines(), list))

print("\n" + ("❌ 실패 %d" % fails if fails else "✅ test_data_health 통과"))
sys.exit(1 if fails else 0)
