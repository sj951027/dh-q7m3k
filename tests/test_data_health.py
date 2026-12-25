# -*- coding: utf-8 -*-
"""자료 건강 점검표(2026-10-18) — 순수 함수 계약 + 과거 사고 되감기 재현(운영 DB 읽기 전용).

계약:
  A. trading_lag: 거래일 달력으로 센다(주말·휴장 건너뜀). 같은 날이면 0, 자료 없으면 None.
  B. assess: 허용 지연 초과 → 'lag', 마지막 날 건수가 평소 절반 미만 → 'count', 자료 없음 → 'missing', 나머지 'ok'.
     건수 검사를 안 하는 갈래(공시 등)는 건수가 줄어도 'ok'. 신용잔고는 허용 4(정상 3거래일 지연).
  C. 되감기(실제 DB, fetched_at 기준): 보충표 10/06 시점 → 뒤처짐 경고 · 수급 9/11 시점 → 뒤처짐 경고 ·
     현재 시점 → 그 두 갈래는 ok(사고가 고쳐진 상태). DB 가 없으면 C 는 건너뛴다.
  D. telegram_lines 는 예외 없이 목록을 돌려준다.
  H. [2026-12-25 D104] KIS 5갈래는 평소의 90% 밑이면 'count'(11/18 재현), 둘 이상이면 한 줄로 묶는다. 다른 갈래는 종전 50%.
  I. [2026-12-25 D104] run 날짜가 시세 마지막 날보다 뒤면 첫 줄에 ⚠️. skip_dates 의 날짜는 뺀다. 문구에 < > & 없음.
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

print("[G] [2026-12-14] 상장 변화 — 변화가 없던 날은 행이 없는 것이 정상(같은 종류의 구멍을 미리 막음)")
with tempfile.TemporaryDirectory() as td:
    op = os.path.join(td, "ohlcv.db")
    c0 = sqlite3.connect(op)
    c0.executescript("CREATE TABLE daily_ohlcv(ticker TEXT, date TEXT, market TEXT, is_suspended INTEGER);"
                     "CREATE TABLE universe_events(date TEXT, ticker TEXT, event TEXT, market TEXT, PRIMARY KEY(date, ticker, event));")
    cal_g = ["20261208", "20261209", "20261210", "20261211", "20261214"]

    def _day(d, susp=(), drop=()):
        for t in ("000001", "000002", "000003"):
            if t not in drop:
                c0.execute("INSERT INTO daily_ohlcv VALUES(?,?,?,?)", (t, d, "KOSPI", 1 if t in susp else 0))

    _day("20261208"); _day("20261209", susp=("000002",)); _day("20261210", susp=("000002",)); _day("20261211", susp=("000002",)); _day("20261214", susp=("000002",))
    c0.execute("INSERT INTO universe_events VALUES('20261209','000002','SUSPENDED','KOSPI')"); c0.commit()
    hg = {"last": "20261209", "n_last": 1, "n_hist": [2, 3]}
    g1 = dh.uni_branch(c0, dict(hg), cal_g)
    check("12/09 에 변화가 적힌 뒤 12/10~12/14 는 변화 없음 → 마지막 날 12/14 · 건수 0", g1 == {"last": "20261214", "n_last": 0, "n_hist": [1, 2, 3][:dh.HIST_DAYS]})
    check("그 결과로 판정하면 ok(종전엔 3거래일 뒤처짐 → lag)", {r["key"]: r for r in dh.assess({"uni_events": g1}, "20261214", cal_g)}["uni_events"]["status"] == "ok"
          and {r["key"]: r for r in dh.assess({"uni_events": dict(hg)}, "20261214", cal_g)}["uni_events"]["status"] == "lag")
    c0.execute("UPDATE daily_ohlcv SET is_suspended=0 WHERE ticker='000002' AND date>='20261211'"); c0.commit()   # 12/11 에 거래재개 — 그런데 표에 안 적힘
    g2 = dh.uni_branch(c0, dict(hg), cal_g)
    check("12/11 에 적을 변화가 있었는데 행이 없으면 12/10 에서 멈춘다(수집이 멈춘 것)", g2["last"] == "20261210")
    check("그 결과는 12/14 기준 2거래일 뒤처짐 → lag(진짜 멈춤은 그대로 경고)", {r["key"]: r for r in dh.assess({"uni_events": g2}, "20261214", cal_g)}["uni_events"]["status"] == "lag")
    c0.execute("INSERT INTO universe_events VALUES('20261211','000002','RESUMED','KOSPI')"); c0.commit()
    g3 = dh.uni_branch(c0, {"last": "20261211", "n_last": 1, "n_hist": [1]}, cal_g)
    check("그 변화가 적혀 있으면 그 뒤 변화 없는 12/14 까지 간다", g3["last"] == "20261214")
    c0.execute("DELETE FROM daily_ohlcv WHERE ticker='000003' AND date='20261214'"); c0.commit()                  # 12/14 에 한 종목이 사라짐(안 적힘)
    g4 = dh.uni_branch(c0, {"last": "20261211", "n_last": 1, "n_hist": [1]}, cal_g)
    check("종목이 사라진 날도 '적을 변화가 있는 날' → 그 앞에서 멈춘다", g4["last"] == "20261211")
    check("행이 하나도 없으면(자료 없음) 손대지 않는다", dh.uni_branch(c0, {"last": None, "n_last": None, "n_hist": []}, cal_g) == {"last": None, "n_last": None, "n_hist": []})
    check("달력이 비었거나 연결이 이상해도 종전 값(예외 없음)", dh.uni_branch(c0, dict(hg), []) == hg and dh.uni_branch(None, dict(hg), cal_g) == hg)
    c0.close()
if os.path.exists(dh.OHLCV_DB):
    rows_u, ref_u, _ = dh.run()
    un = {r["key"]: r for r in rows_u}.get("uni_events", {})
    print(f"   현재(실 DB): 상장 변화 마지막 {un.get('last')} · 지연 {un.get('lag')} · {un.get('status')}")

print("[H] [2026-12-25] KIS 건수 기준 90% · 한 줄로 묶기 (사건: 11/18 대량 실패가 '이상 없음')")
cal_h = ["20261116", "20261117", "20261118"]


def _kis(vals, d="20261118"):
    """vals = {갈래: (마지막 날 건수, 평소 건수)} — 나머지 갈래는 정상."""
    b = {k: {"last": d, "n_last": 2600, "n_hist": [2600] * 10} for k, *_ in dh.BRANCHES}
    b.update({k: {"last": d, "n_last": n, "n_hist": [m] * 10} for k, (n, m) in vals.items()})
    return b


R1118 = {"flows": (2188, 2763), "flows_extra": (109, 136), "short": (1372, 2521), "loan": (1359, 2500), "credit": (1326, 2430)}
rh = dh.assess(_kis(R1118), "20261118", cal_h)
sh = {r["key"]: r for r in rh}
check("11/18 값(79%·80%·54%·54%·55%) → 5갈래 모두 count", all(sh[k]["status"] == "count" for k in dh.KIS_KEYS))
check("나머지 갈래는 그대로 ok", all(r["status"] == "ok" for r in rh if r["key"] not in dh.KIS_KEYS))
wh = dh.warning_lines(rh, "20261118")
check("다섯이 한 줄로 묶이고 이름·건수가 다 있음", len(wh) == 1 and wh[0].startswith("⚠️") and all(f"{sh[k]['name']} {sh[k]['n_last']}/{sh[k]['n_med']}" in wh[0] for k in dh.KIS_KEYS))
bd = _kis(R1118); bd["credit"]["last"] = "20261116"
wd = dh.warning_lines(dh.assess(bd, "20261118", cal_h), "20261118")
check("날짜가 다른 갈래는 제 날짜를 붙인다(신용 11/16 · 나머지 11/18)", len(wd) == 1 and "1326/2430(11/16)" in wd[0] and wd[0].endswith("(11/18)") and wd[0].count("(11/18)") == 1)
w1 = dh.warning_lines(dh.assess(_kis({"flows": (2188, 2763)}), "20261118", cal_h), "20261118")
check("하나뿐이면 종전 꼴 한 줄(90% 미만이라고 적음)", len(w1) == 1 and "수급(KIS)" in w1[0] and "90% 미만" in w1[0])
check("평소 날(95.2%·98.5%·98.9%) → 경고 없음",
      dh.warning_lines(dh.assess(_kis({"flows": (2640, 2773), "flows_extra": (134, 136), "short": (2494, 2521), "loan": (2476, 2500), "credit": (2404, 2430)}), "20261118", cal_h), "20261118") == [])
check("경계: 정확히 90% 는 ok, 한 건 아래면 count",
      [{r["key"]: r for r in dh.assess(_kis({"short": (n, 2000)}), "20261118", cal_h)}["short"]["status"] for n in (1800, 1799)] == ["ok", "count"])
check("KIS 밖(시세·PER/PBR)은 종전 50% — 79% 는 ok, 49% 는 '절반 미만'",
      all({r["key"]: r for r in dh.assess(_kis({k: (2188, 2763)}), "20261118", cal_h)}[k]["status"] == "ok" for k in ("ohlcv", "valuation", "mkt_flows"))
      and "절반 미만" in {r["key"]: r for r in dh.assess(_kis({"valuation": (1300, 2727)}), "20261118", cal_h)}["valuation"]["note"])
check("평소 건수 100 미만이면 종전 50%(되감은 표)", {r["key"]: r for r in dh.assess(_kis({"flows": (4, 5)}), "20261118", cal_h)}["flows"]["status"] == "ok")
bx = _kis(R1118); bx["valuation"] = {"last": "20261117", "n_last": 2727, "n_hist": [2727] * 10}; bx["mkt_flows"] = {"last": "20261117", "n_last": 24, "n_hist": [24] * 10}
wx = dh.warning_lines(dh.assess(bx, "20261118", cal_h), "20261118")
check("KRX 장애와 겹쳐도 PER/PBR·시장 수급 줄이 4줄 제한 안에 남음", len(wx) == 3 and any("PER/PBR" in x for x in wx[:4]) and any("시장 수급" in x for x in wx[:4]))

print("[I] [2026-12-25] 시세가 run 날짜보다 앞에서 멈춤")
cal_i = ["20261222", "20261223", "20261224"]
bi = _kis({}, "20261224"); bi["runs"]["last"] = "20261228"
ri = dh.assess(bi, "20261224", cal_i, {"20261225"})
wi = dh.warning_lines(ri, "20261224")
check("시세 12/24 · run 12/28 → 첫 줄 하나, 두 날짜가 다 있음", len(wi) == 1 and wi[0].startswith("⚠️") and ri[0]["key"] == "ohlcv" and "12/24" in wi[0] and "12/28" in wi[0])
check("문구에 < > & 없음(텔레그램 HTML)", not any(c in wi[0] for c in "<>&"))
bj = _kis({"ohlcv": (900, 2622)}, "20261224"); bj["runs"]["last"] = "20261228"
wj = dh.warning_lines(dh.assess(bj, "20261224", cal_i), "20261224")
check("멈춤과 건수 급감이 겹치면 한 줄에 둘 다", len(wj) == 1 and "멈춤" in wj[0] and "절반 미만" in wj[0])
bi["runs"]["last"] = "20261225"
check("run 날짜가 skip_dates 의 휴장일이면 경고 없음", dh.warning_lines(dh.assess(bi, "20261224", cal_i, {"20261225"}), "20261224") == [])
check("그 휴장일이 목록에 없으면 경고", len(dh.warning_lines(dh.assess(bi, "20261224", cal_i), "20261224")) == 1)
bi["runs"]["last"] = "20261224"
check("run 날짜 = 시세 마지막 날 → 경고 없음", dh.warning_lines(dh.assess(bi, "20261224", cal_i), "20261224") == [])
check("run 이 시세보다 앞이거나 비면 빈 문구(예외 없음)", dh.price_stop_note("20261223", "20261224") == "" and dh.price_stop_note(None, "20261224") == "" and dh.price_stop_note("20261228", None) == "")
_sk = dh.SKIP_DATES
with tempfile.TemporaryDirectory() as td:
    dh.SKIP_DATES = Path(td) / "skip_dates.txt"
    check("skip_dates 파일이 없으면 빈 집합(예외 없음)", dh._skip_dates() == set())
    dh.SKIP_DATES.write_text("20261225\n\n20261231\n", encoding="utf-8")
    check("skip_dates 파일을 날짜 집합으로 읽음", dh._skip_dates() == {"20261225", "20261231"})
dh.SKIP_DATES = _sk

print("[D] telegram_lines 예외 없음")
check("목록 반환", isinstance(dh.telegram_lines(), list))

print("\n" + ("❌ 실패 %d" % fails if fails else "✅ test_data_health 통과"))
sys.exit(1 if fails else 0)
