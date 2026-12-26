# -*- coding: utf-8 -*-
"""research/lib 의 사건일 배정 · 운영 시세판 · 수익/거래정지/상한 규칙 시험 (꾸민 자료 — DB 불필요, 파일 안 씀)

고정하는 규칙:
  A. 사건일 배정: 시작 전 사건을 첫 거래일로 몰지 않는다(11/10 에 당한 것) · 휴장일은 다음/앞 거래일 · 달력 끝 뒤는 배정 안 함 · 개수의 합 = 입력
  B. 접수일과 접수번호가 다르면 늦은 쪽 · 정정 가르기 · 같은 종목 간격 · 최근 사건 표시
  C. 보충표 세 가지(off·fill·union)가 겹치는 종목·본표에 없는 날짜에서 어떻게 갈리나 · 기본값 없음
  D. 신호일 조건은 앞날을 안 본다(뒤를 바꿔도 같다) · 다음 날 조건은 따로
  E. 수익 두 가지(점프컷·마지막 종가)와 칸 갈래 — 갈래 '표본' ⇔ 수익 값 있음 · 상한은 절댓값(오른 쪽·내린 쪽)
  F. 거래정지 세기 · 상한가 굳음
실행: python tests/test_event_day_lib.py"""
import datetime as dt
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "research"))
from lib import event_day as ed, fwd_window as fw, ops_panel as op

n = 0


def ok(c, msg):
    global n
    assert c, f"FAIL: {msg}"
    n += 1


def raises(f, exc=ValueError):
    try:
        f()
    except exc:
        return True
    return False


# ── A ────────────────────────────────────────────────────────────────────
CAL = ["20261221", "20261222", "20261223", "20261224", "20261228", "20261229"]      # 12/25(휴장)·주말이 빠진 달력
pos, why = ed.assign_days(CAL, ["20230601", "20261220", "20261221", "20261225", "20261226", "20261229", "20261230", "20260230", None, "2026-12-22"])
ok(list(pos) == [-1, -1, 0, 4, 4, 5, -1, -1, -1, 1], "on_or_next 위치")
ok(list(why) == [ed.BEFORE, ed.BEFORE, ed.OK, ed.MOVED, ed.MOVED, ed.OK, ed.AFTER, ed.BAD, ed.BAD, ed.OK], "on_or_next 까닭 — 시작 전 사건은 첫 거래일로 가지 않는다")
naive = np.searchsorted(CAL, ["20230601", "20261220"])
ok(list(naive) == [0, 0], "(비교) 맨 searchsorted 는 시작 전 사건을 0번 칸에 넣는다 — 이 함정을 막는 것이 이 모듈의 까닭")
pos, why = ed.assign_days(CAL, ["20261221", "20261224", "20261225", "20261229", "20261220"], "next")
ok(list(pos) == [1, 4, 4, -1, -1] and why[0] == ed.OK and why[1] == ed.OK and why[2] == ed.MOVED and why[3] == ed.AFTER, "next: 당일은 안 쓰고 그 뒤 첫 거래일 · 거래일의 다음은 '옮김'이 아니다")
pos, why = ed.assign_days(CAL, ["20261220", "20261221", "20261226", "20261227", "20270103", "20270104"], "on_or_prev")
ok(list(pos) == [-1, 0, 3, 3, 5, -1] and why[5] == ed.FAR, "on_or_prev: 직전 거래일 · 달력 5일까지(6일은 '너무 멂')")
ok(list(ed.assign_days(CAL, ["20261225"], max_days=2)[1]) == [ed.FAR], "max_days 를 주면 on_or_next 도 막는다")
ok(raises(lambda: ed.spaced([-1, 50], 120)), "배정 안 된(−1) 사건은 간격 계산에 못 들어온다")
ok(ed.assign_days(CAL[:4], ["20261225"], "on_or_prev")[0][0] == 3 and ed.assign_days(CAL[:4], ["20261225"])[0][0] == -1, "자른 달력: on_or_prev 만 마지막 거래일로 간다(머리말의 예외)")
ok(raises(lambda: ed.assign_days(CAL, ["20261221"], "nearest")), "모르는 규칙은 오류")
ok(raises(lambda: ed.assign_days(CAL[::-1], ["20261221"])) and raises(lambda: ed.assign_days(CAL + CAL[-1:], [])) and raises(lambda: ed.assign_days([], [])), "거꾸로·겹침·빈 달력은 오류")
ok(raises(lambda: ed.assign_days(["2026-12-21"], ["20261221"])), "달력 꼴이 YYYYMMDD 가 아니면 오류(글자 비교가 틀어진다)")
ok(ed.ymd(20261221) == "20261221" and ed.ymd(20261221.0) == "20261221" and ed.ymd(float("nan")) is None and ed.ymd(dt.date(2026, 12, 21)) == "20261221" and
   ed.ymd(pd.NaT) is None and ed.ymd("") is None and ed.ymd("２０２６１２２１") is None and ed.ymd("202612") is None, "ymd 꼴")

EV = pd.DataFrame(dict(rcept_dt=["20230601", "20261221", "20261225", "20261230", "x", "20261222"], ticker=["000010"] * 5 + ["999999"], rcept_no=["20230601000001"] * 6), index=[7, 3, 9, 1, 0, 5])
e, c = ed.assign_events(EV, CAL, tickers=["000010"])
ok(list(e.index) == [3, 9] and list(e.i) == [0, 4], "배정된 행만 · 원래 순서와 색인 유지")
ok(sum(c.values()) == len(EV) and c[ed.BEFORE] == 1 and c[ed.AFTER] == 1 and c[ed.BAD] == 1 and c["시세표에 없는 종목"] == 1 and c[ed.OK] == 1 and c[ed.MOVED] == 1, "개수의 합 = 입력")
ok("i" not in EV.columns, "입력 표는 안 바뀐다")
ok(ed.assign_events(EV.iloc[0:0], CAL)[0].empty, "빈 표도 된다")

# ── B ────────────────────────────────────────────────────────────────────
ok(ed.receipt_day("20240101", "20250828000123") == "20250828" and ed.receipt_day("20250702", "20250701000441") == "20250702", "접수번호가 늦으면 번호 날짜 · 접수일이 늦으면 접수일")
ok(ed.receipt_day("20240101") == "20240101" and ed.receipt_day("20240101", "없음") == "20240101" and ed.receipt_day(None, "20250828000123") is None, "번호가 없거나 꼴이 아니면 접수일 · 접수일이 없으면 없음")
z = pd.DataFrame(dict(rcept_dt=["20261221"], ticker=["000010"], rcept_no=["20261228000001"]))
ok(list(ed.assign_events(z, CAL)[0].i) == [0] and list(ed.assign_events(z, CAL, no_col="rcept_no")[0].i) == [4], "no_col 을 주면 늦은 쪽으로 배정")
ok(ed.is_original("전환사채권발행결정") and not ed.is_original(" [기재정정]유상증자결정") and ed.is_original(None), "정정 가르기")
ok(list(ed.spaced([10, 11, 131, 132, 253], 120)) == [True, False, False, True, False], "간격: 앞에 남긴 사건의 진입 뒤 120일 안은 뺀다(경계 131 은 빠지고 132 는 남는다)")
ok(list(ed.spaced([132, 10, 11], 120)) == [True, True, False] and list(ed.spaced([], 5)) == [], "순서가 섞여 있어도 이른 것부터")
F = ed.recent_flag(pd.DataFrame(dict(i=[1, 4], ticker=["A", "B"])), 6, ["A", "B", "C"], 3)
ok(F[:, 0].tolist() == [0, 1, 1, 1, 0, 0] and F[:, 1].tolist() == [0, 0, 0, 0, 1, 1] and not F[:, 2].any(), "최근 사건 표시 — 사건 앞날은 안 켜진다 · 달력 끝에서 잘린다")
ok(raises(lambda: ed.recent_flag(pd.DataFrame(dict(i=[-1], ticker=["A"])), 6, ["A"], 3)), "배정 안 된(−1) 사건을 넣으면 오류(음수 색인으로 끝에 찍히지 않게)")

# ── C ────────────────────────────────────────────────────────────────────
_Q = pd.DataFrame(dict(date=["d2", "d1", "d1", "d3", "d1"], ticker=["A", "B", "A", "C", "A"], v=[1, 2, 3, None, 4]))
ok(op._pivot_last(_Q, "v").equals(_Q.pivot_table(index="date", columns="ticker", values="v", aggfunc="last").sort_index()) and op._pivot_last(_Q, "v").loc["d1", "A"] == 4, "빠른 표 만들기 = pivot_table(겹치면 뒤 행 · 빈 종목은 빠짐)")
mk = lambda rows: pd.DataFrame(rows, columns=["ticker", "date", "close", "volume"])
MAIN = mk([("A", "d1", 10, 1), ("A", "d3", 12, 1), ("B", "d1", 20, 1), ("B", "d2", 21, 1), ("B", "d3", 22, 1)])
EXT = mk([("A", "d2", 999, 1), ("X", "d1", 30, 1), ("X", "d2", 31, 0), ("X", "d9", 39, 1)])
g = {m: op.combine(MAIN, EXT, m, ("close", "volume")) for m in op.EXTRA}
ok(list(g["off"][0]["close"].columns) == ["A", "B"], "off: 본표만")
f_ = g["fill"][0]["close"]
ok(list(f_.columns) == ["A", "B", "X"] and list(f_.index) == ["d1", "d2", "d3"] and np.isnan(f_.loc["d2", "A"]) and f_.loc["d2", "X"] == 31, "fill: 본표에 있는 종목의 빈 날은 메우지 않는다 · 날짜는 본표 날짜")
u_ = g["union"][0]["close"]
ok(list(u_.index) == ["d1", "d2", "d3", "d9"] and u_.loc["d2", "A"] == 999, "union: 이어 붙인다(종목·날짜 모두)")
ok(all(v[0]["volume"].shape == v[0]["close"].shape and list(v[0]["volume"].columns) == list(v[0]["close"].columns) for v in g.values()) and g["fill"][1] == ["A", "B"], "칸마다 모양이 같다 · 본표 종목 목록")
ok(raises(lambda: op.combine(MAIN, EXT, "yes", ("close",))) and raises(lambda: op.load_ops(), TypeError) and raises(lambda: op.load_ops(None)), "보충표 선택은 기본값이 없다")
P = op.OpsPanel(g["fill"][0], pd.Series(dtype=object), g["fill"][1], "fill")
ok(P.N == 3 and P.didx["d3"] == 2 and P.col["X"] == 2 and raises(lambda: P["shares"], KeyError), "가격판 — 안 읽은 칸은 오류")
ok(op.clean_names(["005930", "005935", "055550", "123450", "0126Z0"], ["KOSPI", "KOSPI", "KOSPI", "KONEX", "KOSDAQ"], ["삼성전자", "삼성전자우", "신한지주", "가", "나"]).tolist() == [True, False, False, False, True], "정리 유니버스(tenyr 규칙)")

# ── D ────────────────────────────────────────────────────────────────────
C = np.array([[1000., 999., 2000., np.nan], [1100., 1200., 2100., 50.], [1200., 1300., np.nan, 60.]]); V = np.array([[5., 5., 0., 5.], [5., 0., 5., 5.], [5., 5., 5., 5.]]); S = np.zeros((3, 4)); S[1, 0] = 1
a = op.signal_ok(C, V, S)
ok(a.tolist() == [[True, False, False, False], [False, False, True, False], [True, True, False, False]], "신호일 조건: 1,000원은 남고 999원은 빠짐 · 거래량 0 · 정지 표시 · 빈 종가")
C2, V2 = C.copy(), V.copy(); C2[1:] = 7; V2[1:] = 0
ok((op.signal_ok(C2, V2, S)[0] == a[0]).all(), "신호일 조건은 뒤 날을 바꿔도 같다(앞날을 안 본다)")
ok(op.entry_ok(C, V).tolist() == [[True, False, True, True], [True, True, False, True], [False] * 4], "다음 날 조건: 종가 있고 거래량 > 0 · 마지막 날은 거짓")

# ── E ────────────────────────────────────────────────────────────────────
D9 = [f"2026010{i}" for i in range(1, 8)]
W = pd.DataFrame({"정상": [100, 100, 110, 120, 121, 122, 123.], "급등": [100, 100, 140, 140, 140, 140, 140.], "급락": [100, 100, 60, 60, 60, 60, 60.], "경계": [100, 100, 131.9, 131.9, 131.9, 131.9, 131.9],
                  "진입없음": [100, np.nan, 100, 100, 100, 100, 100.], "청산없음": [100, 100, 100, 100, np.nan, 100, 100.], "중간빔": [100, 100, np.nan, np.nan, 100, 100, 100.],
                  "창밖급등": [100, 200, 200, 200, 200, 900, 900.]}, index=D9)
chg = fw.abs_change(W); r = fw.jump_ret(W, chg, 0, 3, 1, 0.32); k = fw.cell_kinds(W, chg, 0, 3, 1, 0.32, list(W.columns) + ["없는종목"])
ok(k.tolist() == [fw.USED, fw.OVER_CAP, fw.OVER_CAP, fw.USED, fw.NO_ENTRY, fw.NO_EXIT, fw.NO_CHG, fw.USED, fw.NO_TABLE], "칸 갈래: 상한은 양쪽 · 31.9% 는 남음 · 사는 날까지의 급등과 파는 날 뒤 급등은 창 밖")
ok(((k[list(W.columns)] == fw.USED).values == r.notna().values).all() and abs(r["정상"] - 0.21) < 1e-12, "'표본' ⇔ 수익 값 있음 · 수익 = 파는 날 ÷ 사는 날 − 1")
ok(fw.jump_ret(W, chg, 3, 3, 1, 0.32) is None and fw.jump_ret(W, chg, 2, 3, 1, 0.32) is not None, "창 끝이 달력 마지막 날이면 닫힌 것 · 하루 넘으면 없음")
ok(raises(lambda: fw.span(-1, 3, 1, 7)), "배정 안 된 앵커(−1)는 오류")
R, done = fw.hold_ret(W, [0, 3], 3)
j = {c_: i for i, c_ in enumerate(W.columns)}
ok(done.tolist() == [True, False] and np.isnan(R[1]).all() and abs(R[0, j["급등"]] - 40) < 1e-9 and np.isnan(R[0, j["진입없음"]]) and abs(R[0, j["청산없음"]]) < 1e-9, "바구니 수익: 점프컷 없음 · 파는 날이 비면 마지막 종가 · 사는 날이 비면 못 삼")

# ── F ────────────────────────────────────────────────────────────────────
vol = pd.DataFrame(5.0, index=D9, columns=W.columns); vol.iloc[1, j["정상"]] = 0; vol.iloc[4, j["경계"]] = 0; vol.iloc[2, j["창밖급등"]] = 0; vol.iloc[1, j["급등"]] = 0
H = op.halted(vol); hc = fw.halt_counts(k, H, 0, 3, 1, j)
ok(hc == dict(표본=3, 사는날정지=1, 파는날정지=1, 창안정지=3, 파는날종가없음=1, 사는날종가없음=1, 점수칸_사는날정지=2, 겹침=0), "거래정지는 **표본에 든 칸**만 센다(상한으로 빠진 '급등'의 정지는 '점수칸' 쪽에만)")
ok(op.halted([1.0, 0.0, np.nan, 5.0], [0, 0, 0, 1]).tolist() == [False, True, True, True], "정지 = 거래량 0·빈 값·정지 표시")
L = pd.DataFrame({"굳음": [100, 130.], "거래됨": [100, 130.], "못미침": [100, 128.], "무거래": [100, 130.]}, index=["a", "b"]); Hi = L.copy(); Lo = L.copy(); Lo.loc["b", "거래됨"] = 120
ok(fw.locked_up(L, Hi, Lo, np.array([[1, 1, 1, 1], [1, 1, 1, 0]])).tolist() == [[False] * 4, [True, False, False, False]], "상한가 굳음: 고가=저가 · +29% 이상 · 거래된 날만")

# ── G 시세 읽기(임시 DB) ──────────────────────────────────────────────────
import sqlite3
import tempfile
with tempfile.TemporaryDirectory() as td:
    db = str(Path(td) / "t.db"); con = sqlite3.connect(db)
    for t in ("daily_ohlcv", "daily_ohlcv_extra"): con.execute(f"CREATE TABLE {t}(ticker TEXT, date TEXT, market TEXT, close INTEGER)")
    con.executemany("INSERT INTO daily_ohlcv VALUES ('000010',?,'KOSPI',100)", [("20251230",), ("20260102",), ("20261222",), ("20261223",), ("20261224",)]); con.commit()
    ok(all(op.load_ops("off", asof=a_, db=db).dates[-1] == "20261223" for a_ in ("20261223", "2026-12-23", dt.date(2026, 12, 23), 20261223)), "asof 는 꼴이 달라도 같은 날에서 잘린다")
    ok(raises(lambda: op.load_ops("off", asof="202612", db=db)) and op.load_ops("off", asof="20261223", db=db).after_asof == 1, "asof 가 날짜가 아니면 오류 · 뒤에 남은 날 수")
    ok(raises(lambda: op.load_ops("fill", db=db), RuntimeError), "보충표가 비었으면 멈춘다")
    con.execute("DROP TABLE daily_ohlcv_extra"); con.commit(); con.close(); ro = op.connect(db)
    ok(raises(lambda: op.load_ops("union", db=db), RuntimeError) and raises(lambda: ro.execute("DELETE FROM daily_ohlcv"), sqlite3.OperationalError), "보충표가 없어도 멈춘다 · 쓰기는 안 된다"); ro.close()

print(f"OK test_event_day_lib: {n}항목")
