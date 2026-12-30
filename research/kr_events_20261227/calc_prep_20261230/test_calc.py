# -*- coding: utf-8 -*-
"""test_calc.py — 꾸민 가격·사건으로 규칙을 하나씩 확인한다. 진짜 시세를 열지 않는다(lock.seal 이 막는다).   python -X utf8 test_calc.py"""
import ast, datetime as dt, json, math, shutil, sqlite3, sys, tempfile, types
from pathlib import Path
import numpy as np, pandas as pd
import lock
from common import *
import trust_calc as T, retire_calc as R

N = 0


def ok(c, m):
    global N
    assert c, "FAIL: " + m
    N += 1


def raises(f, m, e=lock.Locked):
    try: f()
    except e: return ok(True, m)
    ok(False, m + " — 막히지 않았다")


near = lambda a, b, t=1e-9: abs(a - b) <= t
WK = [d.strftime("%Y%m%d") for d in pd.bdate_range("2018-01-01", "2021-12-31")]


def panel(C, V=None, dates=None, tick=None, dl=(), meta=None):
    """꾸민 tenyr.Panel. C: 날 × 종목."""
    C = np.array(C, float); n, m = C.shape; tick = tick or [f"{100000 + 10 * j:06d}" for j in range(m)]; V = np.full((n, m), 1000.0) if V is None else np.array(V, float); F = pd.DataFrame(C)
    note = ["delisted" if j in dl else "" for j in range(m)]
    for j in dl: F[j] = F[j].ffill()
    M = meta if meta is not None else pd.DataFrame(dict(name="가", market="KOSPI", note=note), index=tick); return types.SimpleNamespace(CU=C, CF=F.values, VU=np.nan_to_num(V), dates=dates or WK[:n], tick=tick, meta=M, ks_r20=np.zeros(n))


def mk(C, V=None, min_ok=1, **k): return Mkt(panel(C, V, **k), min_ok=min_ok)
def flat(n=120, m=5, p=10000.0): return np.full((n, m), p)
def ev(M, rows, **k):
    """rows: (칸 i, 종목 k) → 사건 표"""
    e = pd.DataFrame(dict(i=[r[0] for r in rows], k=[r[1] for r in rows])); e["date"] = [M.dates[i] for i in e.i]; e["month"] = e.date.str[:6]; e["year"] = e.date.str[:4]; e["q"] = e.year + "Q1"; return e.assign(**k)


# ── A. 잠금 ──
class sandbox:
    """잠금이 보는 자리를 전부 임시 폴더로 바꾼다 — 진짜 승인·실행 기록·시세 DB 를 건드리지 않는다(이미 풀린 뒤에 시험을 돌려도 안전하게)."""
    K = ("UNLOCK", "RUNS", "OUT", "PREREG", "REPO", "KR", "HERE", "FILES", "REGISTERED", "PRICE_DB", "_open_db")

    def __enter__(s):
        s.old = {k: getattr(lock, k) for k in s.K}; d = s.d = Path(tempfile.mkdtemp()); s.env = lock.os.environ.pop("OHLCV_10Y_DB", None)
        lock.UNLOCK, lock.RUNS, lock.OUT, lock.REPO, lock.KR, lock.HERE, lock.PRICE_DB, lock._open_db = d / "UNLOCK.json", d / "runs.jsonl", d / "out", d, d, d, (d / "fake_price.db").resolve(), None
        lock.OUT.mkdir(); lock.PRICE_DB.write_bytes(b"1"); (d / "code.py").write_text("a"); (d / "own.py").write_text("a"); (d / "out_prereg_freeze.json").write_text("{}"); lock.FILES = {"trust": [d / "code.py"], "retire": [d / "code.py", d / "own.py"]}; lock.PREREG = {a: d / f"{a}.md" for a in ("trust", "retire")}
        for p in lock.PREREG.values(): p.write_text("# x\n\n## 1. 규칙\n문턱 5\n\n## 11. 결과\n(빈칸)\n" + lock.MEMO + "\n", encoding="utf-8")
        lock.REGISTERED = {**{a: lock.rules_sha(p) for a, p in lock.PREREG.items()}, "sample": lock.sha(d / "out_prereg_freeze.json")}; return d

    def __exit__(s, *a):
        for k, v in s.old.items(): setattr(lock, k, v)
        if s.env is not None: lock.os.environ["OHLCV_10Y_DB"] = s.env
        shutil.rmtree(s.d)


def t_lock():
    import os, socket
    with sandbox() as box:
        for p in ("../x/ohlcv_10y.db", "file:C:/a/dh-q7m3k-data/z.db?mode=ro", "history.db", "HISTORY.DB", b"history.db", Path("a/ohlcv.db"), "history_20261229.db", "file:../../../history.db?mode=ro"): raises(lambda: sqlite3.connect(p), f"시세·운영 DB 봉인 {p}")
        raises(lambda: sqlite3.connect(database="ohlcv.db"), "이름 붙인 인자도 봉인"); c = sqlite3.connect(":memory:"); raises(lambda: c.execute(f"ATTACH DATABASE '{(box / 'ohlcv_t.db').as_posix()}' AS a"), "ATTACH 도 봉인(만들 수 있는 자리여도)", sqlite3.DatabaseError); c.execute("ATTACH DATABASE ':memory:' AS b"); c.close()
        raises(lambda: socket.create_connection(("example.com", 80)), "바깥 연결 봉인"); raises(lambda: socket.getaddrinfo("example.com", 80), "이름 찾기 봉인"); raises(lambda: lock.Token(object(), "trust", "join", "x"), "token 직접 만들기"); raises(lambda: load_real(None), "token 없이 시세판"); raises(lambda: load_real("ok"), "가짜 token"); raises(lambda: tenyr.load_panel(verbose=False), "틀로 바로 열기도 막힘")
        raises(lambda: lock.require("trust", "join"), "표시 없는 결합"); raises(lambda: lock.require("trust", "join", True), "표시만 있는 결합"); a = sys.argv
        for mod in (T, R):
            for s in lock.STAGES:
                sys.argv = ["x", s, "--price-join"]
                try: raises(mod.main, f"{mod.__name__} {s} 명령이 막힘")
                finally: sys.argv = a
        sys.argv = ["x", "count", "--p"]; err = sys.stderr; sys.stderr = open(os.devnull, "w")
        try: raises(T.main, "--price-join 의 줄임말은 안 받는다", SystemExit)
        finally: sys.argv = a; sys.stderr.close(); sys.stderr = err
        ok(not lock.RUNS.exists(), "막힌 시도는 실행 기록을 안 남김")
    with sandbox() as d:
        now = dt.datetime(2027, 1, 9, 10, 0); good = dict(approved_by="user", phrase=lock.PHRASE, approved_date="2027-01-08", lv_e_w2_verdict="VERDICT_20270105_lv_e_w2.md"); put = lambda **k: lock.UNLOCK.write_text(json.dumps({**good, **k}, ensure_ascii=False), encoding="utf-8"); fz = lambda a, r=None: lock.freeze(a, r, verify=False)
        put(); (d / good["lv_e_w2_verdict"]).write_text("x"); code = d / "code.py"; C = lambda a="trust", s="calibrate", f=True, n=now, **k: lock.check(a, s, f, n, **k); ok(any("얼리지" in x for x in C()), "얼리기 전"); fz("trust"); fz("retire")
        ok(C() == [], "조건을 다 채우면 눈금 단계가 열린다"); ok(C(f=False) != [], "표시가 없으면 안 열린다"); ok(any("앞이다" in x for x in C(n=dt.datetime(2027, 1, 3, 10))) and not any("앞이다" in x for x in C(n=dt.datetime(2027, 1, 4, 10))), "1/4 앞이면 안 열린다"); ok(C(n=dt.datetime(2027, 1, 11, 20, 30)) != [], "배치 시간"); ok(C(n=dt.datetime(2027, 1, 11, 22, 41)) == [], "배치 시간 뒤"); ok(C(s="보기") != [], "모르는 단계")
        p = lock.PREREG["trust"]; x = p.read_text(encoding="utf-8"); p.write_text(x.replace(lock.MEMO, ""), encoding="utf-8"); ok(any("보완 메모" in z for z in C()) and any("보완 메모" in z for z in C(s="join")) and C("retire") == [], "보완 메모를 적기 전에는 신탁 눈금도 안 열린다"); p.write_text(x.replace(lock.MEMO, "아직 trust-H2-hold-20261230 는 안 적었다"), encoding="utf-8"); ok(C() != [], "정한 글자가 아니면 안 통한다"); p.write_text(lock.MEMO + x.replace(lock.MEMO, ""), encoding="utf-8"); ok(C() != [], "§11 앞에 적은 것도 안 통한다"); p.write_text(x, encoding="utf-8")
        for n in ("VERDICT_20261104_lv_e.md", "VERDICT_20261231_lv_e_w2.md", "VERDICT_20270105_lv_e_w2_draft.md", "VERDICT_20270109_lv_e_w2.md"): (d / n).write_text("x")
        for k, v in (("approved_by", "claude"), ("phrase", "ok"), ("approved_date", "2027-01-04"), ("approved_date", "2027-01-20"), ("approved_date", "내일"), ("lv_e_w2_verdict", "VERDICT_20261104_lv_e.md"), ("lv_e_w2_verdict", "VERDICT_20261231_lv_e_w2.md"), ("lv_e_w2_verdict", "VERDICT_20270105_lv_e_w2_draft.md"), ("lv_e_w2_verdict", "VERDICT_20270109_lv_e_w2.md"), ("lv_e_w2_verdict", "VERDICT_20270106_lv_e_w2.md")): put(**{k: v}); ok(C() != [], f"승인 파일의 {k} = {v}")
        for x in ("null", "[]", "0", "", "{}", "{"): lock.UNLOCK.write_text(x); ok(any("UNLOCK" in z for z in C()), f"승인 파일 내용이 {x!r}")
        lock.UNLOCK.write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8-sig"); ok(C() == [], "BOM 이 붙어도 읽는다"); lock.UNLOCK.unlink(); ok(any("없다" in x for x in C()), "승인 파일 없음"); put()
        lock.os.environ["OHLCV_10Y_DB"] = str(d / "other.db"); ok(C() != [], "환경 변수가 다른 시세판"); del lock.os.environ["OHLCV_10Y_DB"]
        code.write_text("b"); ok(C() != [], "얼린 뒤 코드가 바뀜"); code.write_text("a"); ok(C() == [], "되돌리면 다시 열림"); code.write_bytes(b"a\r\n"); x = lock.sha(code); code.write_bytes(b"a\n"); ok(lock.sha(code) == x, "줄바꿈만 다른 것은 같은 파일"); code.write_text("a")
        p = lock.PREREG["trust"]; t0 = p.read_text(encoding="utf-8"); p.write_text(t0.replace("문턱 5", "문턱 4"), encoding="utf-8"); ok(C() != [], "사전등록 규칙이 바뀜"); raises(lambda: fz("trust"), "바뀐 규칙으로는 얼리지 못한다"); p.write_text(t0 + "\n눈금 기록\n", encoding="utf-8"); ok(C() == [], "문서 끝에 덧붙이는 것은 괜찮다"); f = d / "out_prereg_freeze.json"; f.write_text("[]"); ok(C() != [], "확정 표본 목록이 바뀜"); raises(lambda: fz("trust"), "바뀐 표본으로는 얼리지 못한다"); f.write_text("{}")
        ok(C(s="join") != [], "눈금·건수 앞의 결합"); h = {a: lock.sha(lock.manifest(a)) for a in ("trust", "retire")}; out = lambda a, s, **k: (lock.OUT / f"{a}_{s}.json").write_text(json.dumps(dict(dict(stop=False, z=a + s, h2_hold=False, metric={q: dict(stop=False, broken=False) for q in ("up5", "T4", "x40")}), **k)))
        for a in h:
            for s in ("calibrate", "count"): out(a, s); lock.log_run(axis=a, stage=s, status="done", code=h[a], price="p")
        ok(any("안 적었다" in x for x in C(s="join")), "문서에 눈금 표시를 안 적음"); w = lambda a: lock.PREREG[a].write_text(t0 + lock.tag(a, "calibrate") + " " + lock.tag(a, "count"), encoding="utf-8"); w("trust"); w("retire"); ok(C(s="join") == [], "순서대로면 신탁 결합이 열린다"); ok(C(s="aux") != [], "주 계산 앞의 병기"); ok(any("신탁" in x for x in C("retire", "join")), "소각이 먼저면 막힘")
        ok(lock.same_price("trust", "join", "p") and not lock.same_price("trust", "join", "q") and lock.same_price("trust", "calibrate", "q"), "눈금·건수 뒤 시세 DB 가 바뀌면 막힘")
        for s in ("calibrate", "count"): out("trust", s, stop=True); w("trust"); ok(any(("멈춤" if s == "calibrate" else "표본 부족") in x for x in C(s="join")), f"{s} 가 멈춤이면 막힘"); out("trust", s)
        met = lambda **k: {q: dict(dict(stop=False, broken=False), **k.get(q, {})) for q in ("up5", "T4", "x40")}; Y = dict(stop=True)
        for nm, k, want in (("H2 만 보류", dict(h2_hold=True, metric=met(x40=Y)), True), ("up5 멈춤인데 표시가 없음", dict(metric=met(up5=Y)), False), ("T4 멈춤", dict(stop=True, metric=met(T4=Y)), False), ("up5+x40", dict(stop=True, h2_hold=True, metric=met(up5=Y, x40=Y)), False), ("보류 표시만", dict(h2_hold=True), False), ("보류 표시 빠짐", dict(metric=met(x40=Y)), False), ("눈금 이상인데 표시가 없음", dict(metric=met(x40=dict(broken=True))), False), ("지표 없음", dict(metric={}), False)):
            out("trust", "calibrate", **k); w("trust"); ok((C(s="join") == []) == want, f"눈금 파일 — {nm}")
        out("trust", "calibrate"); out("trust", "count", stop=None); w("trust"); ok(C(s="join") != [], "멈춤 표시가 비어도 막힘"); out("trust", "count"); w("trust"); lock.log_run(axis="trust", stage="join", status="started", code=h["trust"], price="p"); ok(C(s="join") != [], "끊긴 결합은 사유가 있어야"); ok(C(s="join", resume="정전") == [], "사유를 적으면 이어서")
        raises(lambda: fz("trust"), "돌린 뒤 사유 없이 다시 얼리기"); keep = lock.manifest("trust").read_bytes(); fz("trust", "오타"); ok(any(r["stage"] == "freeze" and r["reason"] == "오타" for r in lock.runs()) and any("지금 코드로" in x for x in C(s="join", resume="x")), "값이 나오기 전에는 사유를 적고 다시 얼린다 — 눈금부터 다시"); lock.manifest("trust").write_bytes(keep)
        out("trust", "join"); ok(C(s="join", resume="또") != [], "결과 파일이 있으면 기록이 없어도 다시 못 돈다"); lock.log_run(axis="trust", stage="join", status="done", code=h["trust"], price="p"); ok(C(s="aux") == [], "신탁 병기"); ok(C("retire", "join") == [], "신탁 뒤 소각"); raises(lambda: fz("trust", "x"), "값이 나온 뒤 다시 얼리기")
        (d / "own.py").write_text("고침"); ok(C(s="aux") == [] and C("retire", "count") != [], "소각 코드만 바뀌면 소각만 막힌다"); fz("retire", "소각 버그"); ok(C("retire", "count") == [], "소각은 사유를 적고 다시 얼릴 수 있다"); r = lock.RUNS.read_text(encoding="utf-8"); lock.RUNS.unlink(); ok(C(s="join") != [], "기록이 지워져도 결과 파일이 막는다"); raises(lambda: fz("trust", "x"), "기록이 지워져도 다시 못 얼린다"); lock.RUNS.write_text(r + '{"반쪽', encoding="utf-8"); raises(lambda: C(), "깨진 실행 기록은 글로 알린다")
        raises(lambda: save("trust", "join", {}), "결합 결과는 덮어쓰지 않는다"); out("trust", "count", pass5=dict(days=3, events=5)); same_n("trust", 3, 5); raises(lambda: same_n("trust", 3, 4), "결합 표본이 미리 센 수와 다르면 멈춤")
    M = mk(flat()); M.token = lock.Token(lock._KEY, "trust", "count", "x"); raises(lambda: T.join(M, None, None), "건수용 시세판으로 결합 못 함"); raises(lambda: R.join(M, None, None), "신탁용으로 소각 못 함"); raises(lambda: T.aux(M, None, None, None), "건수용으로 병기 못 함"); ok(lock.registered() == [], "진짜 사전등록 두 문서와 표본 목록이 등록 때 그대로")


# ── B. 시세판·자르기 ──
def t_panel():
    n = 30; ds = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-08-20", periods=n)]; M = mk(flat(n), dates=ds); ok(M.dates[-1] == "20260911" and M.C.shape[0] == len(M.dates), "2026-09-11 뒤 시세는 남지 않는다")
    M = mk(flat(10, 3), tick=["100000", "052670", "100020"]); ok(M.tick == ["100000", "100020"] and M.C.shape[1] == 2, "깨진 종목은 판에서 빠진다")
    d = Path(tempfile.mkdtemp())
    try:                                                                            # 진짜 틀(tenyr.Panel)을 꾸민 DB 로
        c = sqlite3.connect(d / "syn.db"); c.execute("CREATE TABLE prices(ticker,date,close,volume)"); c.execute("CREATE TABLE meta(ticker,name,market,note)"); c.execute("CREATE TABLE index_daily(series,date,close)")
        for t, nm, mkx, nt in (("100000", "가", "KOSPI", ""), ("100010", "나", "KOSDAQ", "delisted 2018"), ("100020", "다은행", "KOSPI", ""), ("100025", "라우", "KOSPI", ""), ("052670", "마", "KOSPI", ""), ("100030", "바", "KONEX", "")):
            c.execute("INSERT INTO meta VALUES(?,?,?,?)", (t, nm, mkx, nt)); c.executemany("INSERT INTO prices VALUES(?,?,?,?)", [(t, x, 5000 + j, 10) for j, x in enumerate(WK[:40]) if not (t == "100010" and j >= 30)])
        c.executemany("INSERT INTO index_daily VALUES('KOSPI',?,?)", [(x, 2000) for x in WK[:40]]); c.commit(); c.close(); P = tenyr.load_panel(str(d / "syn.db"), verbose=False); raises(lambda: Mkt(P), "진짜 틀로 연 판은 token 없이 못 쓴다"); M = Mkt(P, min_ok=1, token=lock.Token(lock._KEY, "trust", "count", "x"))
        ok(M.tick == ["100000", "100010"], "금융·우선주·코넥스·깨진 종목 뺌"); ok(np.isnan(M.C[35, 1]) and M.F[35, 1] == 5029, "상폐는 마지막 가격"); ok(list(M.dl) == [False, True] and M.last[1] == 29, "상폐 표시와 마지막 시세일")
    finally: shutil.rmtree(d)


# ── C. 사건 칸 배정 ──
def t_place():
    M = mk(flat(200, 3), tick=["100000", "100010", "052670"]); M.meta = pd.DataFrame(dict(name="가", market="KOSPI", note=""), index=["100000", "100010", "052670", "100020", "100030"]); M.meta.loc["100030", "name"] = "가은행"
    rows = [("20180105000001", "100000", "2018-01-05", 1.0), ("20180106000001", "100010", "2018-01-06", 5.0), ("20180108000009", "100010", "2018-01-08", 7.0), ("20171201000001", "100000", "2017-12-01", 1.0), ("20200101000001", "100000", "2020-01-01", 1.0),
            ("20180110000001", "999990", "2018-01-10", 1.0), ("20180110000002", "052670", "2018-01-10", 1.0), ("20180110000003", "100020", "2018-01-10", 1.0), ("20180110000004", "100030", "2018-01-10", 1.0), ("20180212000001", "100000", "2018-02-01", 1.0)]
    e, n, lost = place(pd.DataFrame(rows, columns=["rcept_no", "stock", "dt", "amt"]), M); z = e.set_index("rcept_no")
    ok(M.dates[z.i["20180105000001"]] == "20180105", "거래일 접수 = 그날"); ok(M.dates[z.i["20180106000001"]] == "20180108", "토요일 접수 = 다음 거래일"); ok("20180108000009" not in z.index and z.amt["20180106000001"] == 12.0 and n["같은 거래일 겹침"] == 1, "같은 거래일로 모인 둘은 한 건 · 금액 합")
    ok(n["시작 전"] == 1 and n["끝 뒤"] == 1, "시세 시작 전·끝 뒤는 몰아넣지 않는다"); ok(n["시세표에 없음"] == 1 and n["깨진 종목"] == 1 and n["이름·시장 규칙"] == 1 and n["가격 줄 없음"] == 1 and lost["시세표에 없음"] == ["20180110000001"] and lost["가격 줄 없음"] == ["20180110000003"], "빠진 까닭을 가른다"); ok(M.dates[z.i["20180212000001"]] == "20180212", "접수일과 접수번호 가운데 늦은 쪽")


# ── D. 진입·보유 ──
def t_entry():
    C = flat(); C[11, 0] = 11000; C[16, 0] = 12100; C[51, 0] = 13200; M = mk(C); d = M.day(10, 5); ok(near(d[1][0], 10.0), "진입 t+1 종가 → t+6 종가"); ok(near(M.day(10, 40)[1][0], 20.0), "40일은 t+41 종가"); ok(near(M.day(10, 5, delay=2)[1][0], (10000 / 10000 - 1) * 100), "t+2 진입은 t+7 까지")
    A = C.copy(); A[10, 0] = 12000; ok(near(mk(A).day(10, 5)[1][0], 10.0), "접수일 종가는 수익에 안 들어간다"); A = C.copy(); A[13, 0] = 12000; ok(near(mk(A).day(10, 5)[1][0], 10.0), "중간 가격은 상관없다"); ok(M.day(115, 5) is None and M.day(113, 5) is not None, "보유 끝이 시세판 밖이면 못 잰다")
    ok(list(up([1.0, 0.0, -1.0])) == [100.0, 0.0, 0.0], "up5 는 진입가 '위'(같으면 아님)")
    C = flat(m=4); C[16, 1] = 10500; C[16, 2] = 9500; M = mk(C); X = excess(ev(M, [(10, 1), (10, 2)]), M, 5); D = daily(X); ok(len(D) == 1 and D.n.iloc[0] == 2 and near(D.v.iloc[0], 0) and near(X.b.iloc[0], 0), "같은 날 여러 회사는 평균 하나 · 대조에 사건 종목 포함")
    X = excess(ev(M, [(10, 1)]), M, 5, up); ok(near(X.v.iloc[0], 100) and near(X.b.iloc[0], 25), "up5 차 = 100 − 그날 비율 25"); ok(mk(C, min_ok=5).day(10, 5) is None, "유니버스가 모자란 날은 뺀다")


# ── E. ±35% ──
def t_jump():
    def g(j, f, h=5, i=10, **k):
        C = flat(); C[j:, 0] *= f; d = mk(C).day(i, h, **k); return bool(d[0][0])
    ok(g(10, 1.4), "t 당일의 급등은 창 밖"); ok(not g(11, 1.4), "t+1 의 등락도 창에 든다"); ok(not g(16, 1.4), "t+6 까지 본다(5일)"); ok(g(17, 1.4), "t+7 은 5일 지표를 안 거른다"); ok(not g(17, 1.4, 40), "같은 사건이 40일 지표에서는 빠진다"); ok(not g(51, 0.6, 40) and g(52, 0.6, 40), "40일 창의 끝은 t+41")
    ok(not g(12, 0.6), "아래로도"); ok(g(12, 1.349) and g(12, 0.651), "35% 안쪽은 남는다"); ok(not g(12, 1.351) and not g(12, 0.649), "35% 를 넘으면 뺀다"); ok(g(12, 1.4, jump="none"), "안 뺀 값")
    C = flat(); C[12:15, 0] = np.nan; C[15:, 0] = 15000; ok(not mk(C).day(10, 5)[0][0], "재개일은 정지 전 종가와 견준다"); C = flat(); C[12:15, 0] = np.nan; C[15:, 0] = 13000; ok(mk(C).day(10, 5)[0][0], "정지를 끼어도 35% 안이면 남는다")
    C = flat(m=3); C[12:, 2] = 20000; X = excess(ev(mk(C), [(10, 0)]), mk(C), 5); ok(near(X.b.iloc[0], 0), "대조 종목도 똑같이 뺀다"); X = excess(ev(mk(C), [(10, 0)]), mk(C), 5, jump="none"); ok(near(X.b.iloc[0], 100 / 3), "안 빼면 대조에 든다")
    V = np.full((120, 5), 1000.0); C = flat(); C[14:, 0] *= 0.5; ok(mk(C, V).day(10, 5, jump="real")[0][0] == False, "정지 없이 떨어진 큰 하락은 '진짜 손실' 판에서도 뺀다"); V[13, 0] = 0; ok(mk(C, V).day(10, 5, jump="real")[0][0], "정지 뒤 폭락은 '진짜 손실'로 남긴다")


# ── F. 결손·상폐 ──
def t_missing():
    C = flat(); C[16, 0] = np.nan; M = mk(C); ok(not M.day(10, 5)[0][0] and M.day(10, 40)[0][0], "정지로 끝 가격이 없으면 그 지표에서만 뺀다")
    C = flat(); C[13, 0] = 9000; C[14:, 0] = np.nan; M = mk(C, dl=(0,)); ok(near(M.day(10, 5)[1][0], -10), "보유 중 상폐는 마지막 가격 유지"); ok(not M.day(10, 5, dead="drop")[0][0], "양쪽에서 뺀 값(K41 식)"); ok(near(M.day(10, 5, dead="dead")[1][0], -91), "상폐 −90%")
    e = ev(M, [(10, 0), (10, 1)]); keep = {a for a, k in zip(e.index, e.k) if M.day(10, 5)[0][k]}; ok(gone_counts(e, M, 5, keep) == dict(남음=1, 점프로_빠짐=0, 그밖=0), "상폐 건수 — 남은 것"); ok(gone_counts(e[:1], M, 2, {0}) == dict(남음=0, 점프로_빠짐=0, 그밖=0), "마지막 시세일이 보유 끝날과 같으면 안 센다")
    C[13, 0] = 5000; M = mk(C, dl=(0,)); ok(gone_counts(e[:1], M, 5, set()) == dict(남음=0, 점프로_빠짐=1, 그밖=0), "정리매매 폭락으로 빠진 상폐")
    C = flat(); C[10, 0] = 999; C[:, 1] = 1000; V = np.full((120, 5), 1000.0); V[10, 2] = 0; V[11, 3] = 0; C2 = C.copy(); C2[11, 4] = np.nan; b = mk(C2, V).base(10); ok(list(b) == [False, True, False, False, False], "1,000원 · t·t+1 거래량 · t+1 종가")
    f = funnel(ev(mk(C2, V), [(10, j) for j in range(5)] + [(118, 1)]), mk(C2, V), 5); ok(f["종가 1,000원·거래량"] == 4 and f["통과"] == 1 and f["끝이 시세판 밖"] == 1 and sum(f.values()) == 6, "깔때기 합 = 사건 수"); C3 = flat(); C3[5:20, 0] = np.nan; ok(funnel(ev(mk(C3), [(10, 0)]), mk(C3), 5)["그날 시세 없음"] == 1, "사건일에 가격 줄이 없는 것은 따로 센다")
    V = np.full((120, 5), 1000.0); V[14:18, 0] = 0; ok(frozen_end(ev(mk(flat(), V), [(10, 0), (10, 1)]), mk(flat(), V), 5, {0, 1}) == 1, "끝날 거래량 0 인데 가격이 있어 남은 수")


# ── G. 거래대금·거래 없는 날·금액 ──
def t_amount():
    C, V = flat(), np.full((120, 5), 1000.0); V[70, 0] = 1e9; V[49, 0] = 1e9; M = mk(C, V); ok(near(M.amt[70, 0], 1e7), "20일 평균은 t−20 ~ t−1 (t 와 t−21 은 안 든다)"); V[50, 0] = 21000; ok(near(mk(C, V).amt[70, 0], 2e7), "t−20 은 든다")
    C = flat(); C[50:55, 0] = np.nan; ok(mk(C).amt[70, 0] == mk(C).amt[70, 0], "값 있는 날 15일이면 낸다"); C[55, 0] = np.nan; ok(np.isnan(mk(C).amt[70, 0]), "14일이면 못 낸다")
    def idle(js, t=80, col=0, c=None):
        V = np.full((120, 5), 1000.0); C = flat() if c is None else c
        for j in js: V[j, col] = 0
        return bool(mk(C, V).liquid[t, col])
    ok(idle([30]) and not idle([30, 31]), "거래 없는 날 하루는 두고 이틀이면 뺀다"); ok(idle([19, 20]) and not idle([20, 21]) and idle([79]) and not idle([78, 79]) and idle([79, 80]), "창은 [t−60, t−1]"); C = flat(); C[:40, 0] = np.nan; ok(idle([], c=C), "첫 시세일 앞은 안 센다"); C = flat(); C[50:52, 0] = np.nan; ok(not idle([], c=C), "시세 줄이 없는 날도 센다")
    E = T.events()[0]; z = E[E.rcept_no == "20170811000160"].iloc[0]; ok(E.mkt_later[E.main].sum() <= 13 and z.main and z.amt == 1495246.0 and z.amt <= T.AMT_LO, "1,495,246원은 고치지 않고 '20억 이하' 칸에"); ok("1,495,246" in T.FOOT["20170811000160"] and "014" in T.FOOT["trust_c"], "각주 두 가지")
    M = mk(flat(m=3), np.full((120, 3), 1e5)); e = T.amount_ratio(ev(M, [(70, 0), (70, 1)], amt=[1495246.0, 5e9]), M); ok(near(e.R[0], 1495246 / 1e9) and near(e.R[1], 5.0) and e.pool.all(), "R = 금액 ÷ 20일 평균 거래대금 — 단위 오류도 그대로 흘러간다")
    V = np.zeros((120, 3)); V[70:] = 1; e = T.amount_ratio(ev(mk(flat(m=3), V), [(70, 0)], amt=[1e9]), mk(flat(m=3), V)); ok(np.isnan(e.R[0]) and not e.pool[0], "거래대금 0 이면 R 을 못 낸다(무한대로 두지 않음)")


def t_cells():
    d = pd.bdate_range("2019-01-01", periods=70); e = pd.DataFrame(dict(dt=d.strftime("%Y-%m-%d"), R=np.arange(70.0), pool=True)); c = T.cells(e); ok(c.cell[:60].isna().all() and c.cell[60:].notna().all(), "앞 사건 60건부터"); lo, hi = np.quantile(np.arange(60.0), [1 / 3, 2 / 3]); ok(near(c.lo[60], lo) and near(c.hi[60], hi) and c.cell[60] == "상", "1/3·2/3 분위(선형 보간)")
    f = e.copy(); f.loc[65:, "R"] = -999; ok(T.cells(f).iloc[:65].equals(c.iloc[:65]), "뒤 사건을 바꿔도 앞 칸은 그대로"); f = e.copy(); f.loc[0, "pool"] = False; ok(T.cells(f).cell[60] is None, "조건을 못 채운 사건은 경계에 안 든다")
    g = pd.DataFrame(dict(dt=["2019-01-01"] * 30 + ["2019-01-02"] * 30 + ["2020-01-01", "2020-01-02", "2020-01-02", "2020-01-03"], R=1.0, pool=True)); n = T.cells(g, min_prior=1).n_prior; ok(n[60] == 60 and n[61] == 31 and n[62] == 31 and n[63] == 3, "창은 [d−365, d−1] — 같은 날 사건은 서로 안 본다"); ok(third(1, 1, 2) == "하" and third(2, 1, 2) == "중" and third(2.1, 1, 2) == "상", "경계에 걸린 값")


# ── H. 구간 ──
def t_interval():
    r = np.random.default_rng(1); v = r.normal(1, 5, 400); m = np.array([f"{2016 + j // 80}{1 + (j // 7) % 12:02d}" for j in range(400)])
    tenyr.reset_rng(); a = tenyr.block_ci(v, m); tenyr.reset_rng(); b = np.percentile(block_dist(v, m), [2.5, 97.5]); ok(np.allclose(a, b, atol=1e-9), "월 블록 = tenyr.block_ci")
    A, B = pd.DataFrame(dict(x=v[:200], month=m[:200])), pd.DataFrame(dict(x=v[200:], month=m[200:])); tenyr.reset_rng(); a = tenyr.diff_ci(A, B, col="x"); tenyr.reset_rng(); b = np.percentile(diff_dist(A.x, A.month, B.x, B.month), [2.5, 97.5]); ok(np.allclose(a, b, atol=1e-9), "차이 = tenyr.diff_ci")
    s = (lock.REPO / "research/p29_deep_20261227/core.py").read_text(encoding="utf-8"); f = [n for n in ast.parse(s).body if isinstance(n, ast.FunctionDef) and n.name == "cluster_t"][0]; ns = dict(np=np); exec(ast.unparse(f), ns); y = np.array([x[:4] for x in m]); ok(np.allclose(ns["cluster_t"](v, y), cluster_t(v, y)), "해 묶음 t = p29 core.cluster_t")
    x = np.array([1., 2, 3, 4, 5, 9]); g = np.array(list("aabbcc")); u = [(1 - 4) + (2 - 4), (3 - 4) + (4 - 4), (5 - 4) + (9 - 4)]; se = math.sqrt(1.5 * sum(z * z for z in u)) / 6; lo, hi = cluster_t(x, g); ok(near((hi - lo) / 2, 4.302652729911275 * se, 1e-8), "손으로 셈한 해 묶음"); 
    d = cluster_t_diff(v[:200], y[:200], np.zeros(200), y[200:]); ok(near(sum(d) / 2, v[:200].mean()), "차이의 해 묶음 — 가운데가 평균 차"); a = cluster_t_diff(v[:200], y[:200], v[:200], y[:200]); ok(near(a[1] - a[0], 0), "같은 두 묶음이면 폭 0"); w = cluster_t_diff(v[:200], y[:200], v[200:], y[200:])
    IF = np.r_[(v[:200] - v[:200].mean()) / 200, -(v[200:] - v[200:].mean()) / 200]; ss = sum(IF[np.r_[y[:200], y[200:]] == q].sum() ** 2 for q in np.unique(y)); G = len(np.unique(y)); from scipy.stats import t as td; ok(near((w[1] - w[0]) / 2, td.ppf(.975, G - 1) * math.sqrt(G / (G - 1) * ss)), "차이의 해 묶음 손셈")
    q = np.array([f"{2016 + j // 40}Q{1 + (j // 10) % 4}" for j in range(400)]); z = quarter4(v, q); ok(z == quarter4(v, q), "분기 블록은 부를 때마다 같은 값(seed 7)"); Q, ix = np.unique(q, return_inverse=True); w = np.random.default_rng(7).integers(0, len(Q), (2000, len(Q))); by = [v[ix == j] for j in range(len(Q))]; ms = [np.concatenate([by[j] for j in row]).mean() for row in w]; from scipy.stats import norm as nd
    raw = np.percentile(ms, [2.5, 97.5, 100 * .05 / 6, 100 - 100 * .05 / 6]); k1, k2 = td.ppf(.975, 39) / nd.ppf(.975), td.ppf(1 - .05 / 6, 39) / nd.ppf(1 - .05 / 6); ok(np.allclose(z, [v.mean() + (raw[0] - v.mean()) * k1, v.mean() + (raw[1] - v.mean()) * k1, v.mean() + (raw[2] - v.mean()) * k2, v.mean() + (raw[3] - v.mean()) * k2]), "분기 블록 × t 보정 손셈")
    for i4 in (z, year4(v, y), block4(v.mean(), block_dist(v, m))): ok(i4[2] < i4[0] < v.mean() < i4[1] < i4[3], "98.33% 가 95% 보다 넓다")
    ok(near(A98, 0.05 / 3 / 2 * 100) and FAMILY == 3 and near(QS[2], 0.8333, 1e-4), "분모 3 → 0.833·99.167"); ok(np.allclose(widen(1.0, (0.0, 3.0), 1.5), (-0.5, 4.0)), "폭 넓히기"); ok(all(np.isnan(cluster_t([1., 2], ["a", "a"]))) and all(np.isnan(cluster_t([], []))) and all(np.isnan(quarter4([], []))) and all(np.isnan(year4([], []))), "묶음이 하나거나 비면 구간 없음(멈추지 않음)")
    ok(need_k(1, -1, 3) == 0 and near(need_k(2, 1, 3), 2) and near(need_k(-2, -3, -1), 2), "필요한 배수"); ok(pick_k([0] * 95 + [9] * 5) == 1.0 and pick_k([0] * 94 + [1.21] * 2 + [9] * 4) == 1.25 and pick_k([1.25] * 100) == 1.25 and pick_k([0.] * 90 + [math.inf] * 10) == math.inf, "95% 가 품는 가장 작은 배수 · 0.05 올림")
    h = np.mean([miss(*cluster_t(r.normal(size=80) + np.repeat(r.normal(size=8), 10), np.repeat(np.arange(8), 10))) for _ in range(3000)]); ok(0.035 < h < 0.065, f"해 묶음 t 의 헛잡음 ≈ 5% (잰 값 {h:.3f})")


# ── I. 라벨 ──
def t_label():
    g = dict(days=300, months=60, lo=6., hi=12., lo98=4., front=5., back=5., t4_hi=2., ylo=1.); L = lambda **k: T.label_h1({**g, **k})
    ok(L() == "재확인", "여섯 다"); ok(L(days=199) == L(months=39) == "표본 부족" and L(days=200, months=40) == "재확인", "표본 부족선"); ok(L(days=199, lo=-1, hi=-.5) == "표본 부족", "표본 부족을 맨 먼저"); ok(L(lo=5.0) == "기움", "문턱과 같으면 기움")
    for k in (dict(front=0.), dict(back=-1.), dict(lo98=0.), dict(t4_hi=-.1), dict(ylo=0.)): ok(L(**k) == "기움", f"하나 빠지면 기움 {k}")
    ok(L(t4_hi=0.) == "재확인" and L(t4_hi=float("nan")) == "기움", "T4 는 통째로 0 아래일 때만 · 못 재면 미달"); ok(L(lo=0.) == "노이즈(재확인 못 함)" and L(lo=-1.) == "노이즈(재확인 못 함)" and L(lo=-3., hi=-.1) == "역방향" and L(lo=-3., hi=0.) == "노이즈(재확인 못 함)", "노이즈·역방향")
    g2 = dict(lo=1., hi=3., lo98=.5, ylo=.5, front=1., back=1., layer=True, abs=1.); H = lambda a="기움", **k: T.label_h2({**g2, **k}, a); ok(H() == "얹을 만함" and H("재확인") == "얹을 만함", "H2 여섯 다"); ok(all(H(a).startswith("라벨 없음") for a in ("노이즈(재확인 못 함)", "역방향", "표본 부족")), "H1 이 안 서면 H2 라벨 없음")
    for k in (dict(lo98=0.), dict(ylo=0.), dict(front=0.), dict(back=0.), dict(layer=False), dict(abs=0.), dict(abs=float("nan"))): ok(H(**k) == "기움", f"H2 하나 빠지면 기움 {k}")
    ok(H(lo=0.) == "못 가름" and "작은 쪽" in H(lo=-3., hi=-1.) and H(lo=float("nan")) == "못 가름", "H2 못 가름")
    p = {f"P{j}": True for j in range(1, 7)}; r = dict(days=300, events=400, lo=1., hi=3., P=p); Z = lambda **k: R.label({**r, **k}); ok(Z() == "관측 후보", "P1~P6"); ok(Z(days=199) == Z(events=299) == "표본 부족" and Z(days=200, events=300) == "관측 후보", "소각 표본 부족선")
    ok(Z(hi=.5, lo=-1) == "기각" and Z(hi=.51, lo=-1) == "못 가름" and Z(hi=.4, lo=.1) == "기각", "상단이 비용 이하면 기각(같으면 낮은 쪽)"); ok(Z(lo=0.) == "못 가름" and Z(P={**p, "P6": False}) == "기움", "못 가름·기움"); ok(R.lowest(["기움", "관측 후보", "못 가름"]) == "못 가름" and R.lowest(["기각", "관측 후보"]) == "기각", "구간법이 갈리면 가장 낮은 것")


# ── K. 300종목 미만인 날 ──
def t_thin():
    C = flat(m=6); C[13, 0:2] = np.nan; V = np.full((120, 6), 1000.0); V[20, :3] = 0; C[52, 3:5] = np.nan; M = mk(C, V, min_ok=5); e = ev(M, [(7, 0), (7, 1), (7, 2), (20, 4), (30, 1)]); t = thin_days(M, e, M.dates[5], M.dates[60], (5, 40)); a = {z["date"]: (z["passed"], z["events"]) for z in t["h5"]["list"]}
    ok({z["date"]: z["lost"] for z in t["h5"]["list"] if z["events"]} == {M.dates[7]: 1, M.dates[20]: 1} and t["h5"]["lost"] == 2 == funnel(e, M, 5)["그날 유니버스 부족"], "이 규칙만으로 빠진 사건 = 깔때기의 '그날 유니버스 부족'")
    D = flat(m=6); D[40, 5] = np.nan; D[58:, :2] *= 1.5; Q = mk(D, min_ok=5); z = [x["date"] for x in thin_days(Q, e, Q.dates[30], Q.dates[57], (5,))["h5"]["list"]]; ok(z == Q.dates[52:58] == [Q.dates[i] for i in range(30, 58) if Q.day(i, 5) is None], "꼭 min_ok 종목인 날은 남기고 · ±35% 로 줄어든 날은 넣고 · 창의 끝날도 넣는다")
    ok(a == {M.dates[7]: (4, 3), M.dates[12]: (4, 0), M.dates[13]: (4, 0), M.dates[19]: (3, 0), M.dates[20]: (3, 1), M.dates[46]: (4, 0), M.dates[51]: (4, 0), M.dates[52]: (4, 0)}, f"5일 지표에서 빠진 날·통과 종목·사건 수 {a}"); ok(t["h5"]["days"] == 8 and t["h5"]["event_days"] == 2 and t["h5"]["events"] == 4, "합계"); ok(M.dates[11] in {z["date"] for z in t["h40"]["list"]} and t["h40"]["days"] != 8, "40일 지표는 따로")
    ok(all((M.day(i, 5) is None) == (M.dates[i] in a) for i in range(5, 61)), "목록 = 계산에서 실제로 빠지는 날"); s = thin_note(t); ok(all(d in s for d in a) and "5일 지표 8일" in s and "배정된 사건 4건" in s and "이 규칙만으로 빠진 사건 2건" in s and "5종목 미만" in s, "각주에 날짜와 수가 다 찍힌다"); z = thin_days(mk(flat(m=6), min_ok=5), e, WK[5], WK[60], (5,)); ok(z["h5"]["days"] == 0 and "5일 지표 0일" in thin_note(z), "없으면 0일이라고 적는다"); ok(thin_days(M, e, M.dates[60], "20991231", (40,))["h40"]["days"] >= 0, "시세판 끝을 넘지 않는다")
    ok(T.WINDOW == ("20160101", "20230531") and R.WINDOW == ("20160101", "20251231"), "각주 창")


# ── J. 반복 사건·층 ──
def t_gap():
    E = pd.DataFrame(dict(corp=["a"] * 5 + ["b"], rcept_no=list("123456"))); ok(list(R.keep_gap(E, np.array([10, 51, 52, 92, 93, 20]), 40)) == [True, False, True, False, False, True], "앞에 남긴 사건의 진입 뒤 40거래일 안이면 뺀다(i > last+41)"); ok(list(R.keep_gap(E, np.array([-1, 51, 52, 92, 93, 20]), 40))[:3] == [False, True, False], "시세판 밖 사건은 자리를 안 차지")
    n = 12; X = pd.DataFrame(dict(i=0, k=0, x=[3.] * n + [1.] * n + [5.] * n + [1.] * n + [9.] * 9 + [0.] * n, cell=(["상"] * n + ["하"] * n) * 2 + ["상"] * 9 + ["하"] * n)); lay = ["하"] * 2 * n + ["중"] * 2 * n + ["상"] * (9 + n); it = iter(lay); old = T.amount_layer; T.amount_layer = lambda *a: next(it)
    try: d, m, o = T.layers(X, None)
    finally: T.amount_layer = old
    ok(near(d["하"]["d"], 2) and near(d["중"]["d"], 4) and np.isnan(d["상"]["d"]) and near(m, 3) and o, "10건 미만인 층은 빼고 남은 층의 단순 평균")
    it2 = iter(["하"] * 24); T.amount_layer = lambda *a: next(it2)
    try: ok(T.layers(X[:24], None)[2] is False, "남는 층이 둘 미만이면 못 채운 것")
    finally: T.amount_layer = old


ALL = [t_lock, t_panel, t_place, t_entry, t_jump, t_missing, t_amount, t_cells, t_interval, t_label, t_thin, t_gap]
if __name__ == "__main__":
    for f in ALL: k = N; f(); print(f"  {f.__name__:12s} {N - k}")
    print(f"꾸민 자료 단위 시험 {N}개 통과")
