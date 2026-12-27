# -*- coding: utf-8 -*-
"""익절 청산 인자(paper_engine.simulate 의 take_profit·tp_lag) 합성 시험 — DB 없음, 꾸민 자료만.
실행: python tests/test_paper_engine_takeprofit.py   (다른 폴더의 코드를 시험하려면 환경변수 PE_ROOT)
규칙(research/DRAFT_PREREGISTER_tp20_account_20261121.md §2): 진입가 대비 종가 +20% 이상인 첫 거래일 = 신호 → 다음 거래일 종가 청산, 없으면 40거래일 만기."""
import hashlib
import math
import os
import random
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, os.environ.get("PE_ROOT") or str(Path(__file__).resolve().parent.parent))
import paper_engine as pe

fails = 0


def check(name, fn):
    """fn() 이 참이면 통과. 예외도 실패로 센다(옛 엔진에는 인자가 없어 TypeError)."""
    global fails
    try:
        ok, why = bool(fn()), ""
    except Exception as e:
        ok, why = False, f" [{type(e).__name__}]"
    print(("  ✓ " if ok else "  ✗ ") + name + why)
    fails += not ok


TP = 0.20
D = [f"2026{(i // 28) + 1:02d}{(i % 28) + 1:02d}" for i in range(100)]   # 100 '거래일'
# 추천 D[0] → 진입 D[1](인덱스 1, 종가 100) → 만기 인덱스 41


def path(changes, n=100, base=100.0):
    """changes {인덱스: 값} — 그날부터 다음 변경까지 그 값."""
    v, out = base, []
    for i in range(n):
        v = changes.get(i, v); out.append(v)
    return pd.DataFrame({"A": out}, index=D[:n])


def one(close, picks=None, **kw):
    kw = {"cost": 0.0, "take_profit": TP, **kw}
    nav, led = pe.simulate(list(close.index), close, picks or {D[0]: ["A"]}, **kw)
    return nav, led


def is_exit(led, day, px, reason, sig):
    p = led[0]
    return (p["exit_date"] == D[day] and p["exit_i"] == day and math.isclose(p["exit_px"], px) and p["exit_reason"] == reason
            and p["tp_signal_date"] == (None if sig is None else D[sig]) and p["status"] == "closed")


print("A. 기본 규칙")
check("D10 종가 +25% → 다음 날 D11 종가(130)에 청산 · 신호일 D10 · 까닭 take_profit", lambda: is_exit(one(path({10: 125.0, 11: 130.0}))[1], 11, 130.0, "take_profit", 10))
check("다음 날 도로 내려가도 다음 날 종가(110)로 판다(신호일 가격이 아님)", lambda: is_exit(one(path({10: 125.0, 11: 110.0}))[1], 11, 110.0, "take_profit", 10))
check("한 번도 안 닿으면(+19.9%) 40거래일 만기 · 까닭 hold · 신호일 없음", lambda: is_exit(one(path({10: 119.9}))[1], 41, 119.9, "hold", None))
check("첫 신호만 센다(D10 닿고 D11 더 올라도 신호일 D10)", lambda: one(path({10: 121.0, 11: 150.0}))[1][0]["tp_signal_date"] == D[10])
check("tp_lag=0 이면 신호 당일 종가(125)에 청산", lambda: is_exit(one(path({10: 125.0, 11: 130.0}), tp_lag=0)[1], 10, 125.0, "take_profit", 10))
check("보유일이 40 이 아니어도 까닭이 맞다(hold=20: D10 신호 → D11 익절 · 안 닿으면 D21 만기)", lambda: is_exit(one(path({10: 125.0, 11: 130.0}), hold=20)[1], 11, 130.0, "take_profit", 10)
      and is_exit(one(path({}), hold=20)[1], 21, 100.0, "hold", None))
check("tp_lag=3 이면 신호 3거래일 뒤", lambda: is_exit(one(path({10: 125.0, 13: 90.0}), tp_lag=3)[1], 13, 90.0, "take_profit", 10))
check("수익·비용 식은 만기 청산과 같다(1.3×(1−0.0025)² − 1)", lambda: math.isclose(one(path({10: 125.0, 11: 130.0}), cost=0.005)[1][0]["ret"], 1.3 * (1 - 0.0025) ** 2 - 1, rel_tol=1e-12))
check("NAV: 판 뒤 현금으로 돌아오고 그 뒤 가격 변화의 영향이 없다", lambda: (lambda n: n.loc[11, "n_pos"] == 0 and n.loc[11, "exits"] == 1 and math.isclose(n["nav"].iloc[-1], 1 + 0.025 * 0.3, rel_tol=1e-12))(one(path({10: 125.0, 11: 130.0, 20: 10.0}))[0]))

print("B. 진입일·만기 언저리")
check("추천일 100 → 진입일 130: 기준은 진입가(130)라 진입일은 신호가 아니다", lambda: is_exit(one(path({1: 130.0}))[1], 41, 130.0, "hold", None))
check("진입 바로 다음 날 닿으면 그다음 날 청산", lambda: is_exit(one(path({2: 120.0}))[1], 3, 120.0, "take_profit", 2))
check("만기 이틀 전(D39) 신호 → 만기 전날(D40) 청산 = take_profit", lambda: is_exit(one(path({39: 125.0}))[1], 40, 125.0, "take_profit", 39))
check("만기 전날(D40) 신호 → 만기일(D41) 청산 · 만기와 같은 날이라 까닭은 hold, 신호일은 남긴다", lambda: is_exit(one(path({40: 125.0}))[1], 41, 125.0, "hold", 40))
check("만기일(D41)에 처음 닿으면 그날 만기 청산 · 신호로 세지 않는다", lambda: is_exit(one(path({41: 125.0}))[1], 41, 125.0, "hold", None))
check("집행 지연이 길어도 만기보다 늦어지지 않는다(tp_lag=10, D38 신호 → D41)", lambda: is_exit(one(path({38: 125.0}), tp_lag=10)[1], 41, 125.0, "hold", 38))
check("tp_lag=0 · 만기 전날 신호 → 그날 청산 = take_profit", lambda: is_exit(one(path({40: 125.0}), tp_lag=0)[1], 40, 125.0, "take_profit", 40))
check("표가 신호일에서 끝나면 아직 보유(open) · 신호일은 남고 까닭은 없음", lambda: (lambda p: p["status"] == "open" and p["tp_signal_date"] == D[10] and p["exit_reason"] is None and p["exit_date"] is None)(one(path({10: 125.0}, n=11))[1][0]))

print("C. 문턱 비교 — 정확히 +20%")
check("100 → 120 은 신호, 119.99 는 아님", lambda: is_exit(one(path({10: 120.0}))[1], 11, 120.0, "take_profit", 10) and one(path({10: 119.99}))[1][0]["exit_reason"] == "hold")


def exact(tp, prices):
    k = round(tp * 100)
    for e in prices:
        up = e * (100 + k) // 100
        c = pd.DataFrame({"A": [float(e)] * 5 + [float(up)] * 5, "B": [float(e)] * 5 + [float(up - 1)] * 5}, index=D[:10])
        led = pe.simulate(D[:10], c, {D[0]: ["A", "B"]}, take_profit=tp)[1]
        got = {p["ticker"]: p["tp_signal_date"] for p in led}
        if got != {"A": D[5], "B": None}:
            return False
    return True


check("진입가 여러 개에서 정확히 +20% 는 신호, 1원 모자라면 아님", lambda: exact(0.20, [5, 1005, 5850, 10000, 33335, 123455, 987650, 1999995]))
check("+10%·+15% 도 같다(1.1 곱은 끝자리가 넘쳐 그냥 견주면 놓친다: 30 → 33)", lambda: exact(0.10, [30, 60, 1110, 12300]) and exact(0.15, [20, 100, 12300, 98700]))

print("D. 종가 없는 날 · 거래정지 · 상한가")
nan = float("nan")
check("보유 중 종가 없는 날(D10~14)은 신호가 아니고, 재개일 D15(+30%)가 신호 → D16", lambda: is_exit(one(path({10: nan, 15: 130.0, 16: 128.0}))[1], 16, 128.0, "take_profit", 15))
check("종가 0 도 없는 값으로 친다", lambda: is_exit(one(path({10: 0.0, 15: 130.0}))[1], 16, 130.0, "take_profit", 15))
check("신호 다음 날 종가가 없으면 그날 마지막 유효 종가(신호일 125)로 청산 — 만기 청산과 같은 규칙", lambda: is_exit(one(path({10: 125.0, 11: nan, 20: 90.0}))[1], 11, 125.0, "take_profit", 10))
check("계속 정지(종가 없음)면 만기에 마지막 유효 종가 100", lambda: is_exit(one(path({10: nan}))[1], 41, 100.0, "hold", None))
trd = pd.DataFrame(True, index=D, columns=["A"]); trd.iloc[10, 0] = False
check("신호는 tradable 을 보지 않는다(상한가 +30% 날도 신호)", lambda: is_exit(one(path({10: 130.0}), tradable=trd)[1], 11, 130.0, "take_profit", 10))

print("E. 상폐 감도(gone) · 결제 지연(settle_days)")
check("신호일 다음 날부터 시세 끊김 → gone 이면 청산가 = 125 × 0.1", lambda: (lambda c: is_exit(one(c, gone=pe.gone_dates(c))[1], 11, 12.5, "take_profit", 10) and one(c, gone=pe.gone_dates(c))[1][0]["gone"] is True)(path({10: 125.0, 11: nan})))
check("끊긴 뒤로는 신호가 생기지 않는다(표에 가격이 남아 있어도 깎인 값으로 본다)", lambda: is_exit(one(path({10: 130.0}), gone={"A": D[8]})[1], 41, 13.0, "hold", None))
check("끊기기 전에 이미 판 종목은 gone 의 영향이 없다", lambda: (lambda c: one(c)[0]["nav"].equals(one(c, gone=pe.gone_dates(c))[0]["nav"]))(path({10: 125.0, 12: nan})))
check("gone_ret=0 이면 gone 을 안 준 것과 같다", lambda: (lambda c: one(c)[0]["nav"].equals(one(c, gone={"A": D[8]}, gone_ret=0.0)[0]["nav"]))(path({10: 130.0})))
check("settle_days=2: D11 에 판 돈은 D13 에 현금 · 그동안 NAV 는 그대로", lambda: (lambda n: math.isclose(n.loc[11, "cash"], 0.975) and math.isclose(n.loc[12, "cash"], 0.975) and math.isclose(n.loc[13, "cash"], 0.975 + 0.03125) and math.isclose(n.loc[11, "nav"], 1.00625) and math.isclose(n.loc[12, "nav"], 1.00625))(one(path({10: 125.0}), settle_days=2)[0]))

print("F. 여러 묶음 · 가중 목록 · 판 돈의 쓰임")
two = path({5: 110.0, 10: 125.0, 20: 140.0})
check("같은 종목을 다른 날 사면 각자 진입가로 센다(100 산 것 D10 신호, 110 산 것 D20 신호)", lambda: [(p["entry_date"], p["tp_signal_date"], p["exit_date"]) for p in one(two, {D[0]: ["A"], D[4]: ["A"]})[1]] == [(D[1], D[10], D[11]), (D[5], D[20], D[21])])
check("가중치 목록(dict)·신규 비율과 함께 써도 신호는 같다", lambda: is_exit(one(two, {D[0]: {"A": 1.0}}, new_ratio=0.5)[1], 11, 125.0, "take_profit", 10))
flat = pd.DataFrame({"A": path({10: 125.0})["A"], "B": 100.0})
every = {D[0]: ["A"], **{d: ["B"] for d in D[1:60]}}
check("판 돈이 있어도 하루 투입은 총자산/40 그대로다(한꺼번에 다시 넣지 않는다 — 기존 슬롯 규칙)",
      lambda: (lambda n, l: all(math.isclose(p["invested"], n["nav"].iloc[p["entry_i"] - 1] / 40) for p in l) and n.loc[12, "cash"] > pe.simulate(D, flat, every, cost=0.0)[0].loc[12, "cash"])(*one(flat, every)))
check("아무도 안 닿으면 익절 계좌 NAV = 기본 계좌 NAV", lambda: one(flat, {D[0]: ["B"]})[0].equals(pe.simulate(D, flat, {D[0]: ["B"]}, cost=0.0)[0]))


def rejects(**kw):
    try:
        one(two, **kw)
    except ValueError:
        return True
    return False


check("문턱 0·음수, 음수 지연은 거절(손절·미래 참조로 쓰이지 않게)", lambda: rejects(take_profit=0.0) and rejects(take_profit=-0.1) and rejects(tp_lag=-1))
check("정수가 아닌 지연은 거절(청산일이 어느 날과도 안 맞는다)", lambda: rejects(tp_lag=0.5))

print("G. 인자를 안 주면 옛 엔진(커밋 35f215d)과 비트까지 같다 — 옛 엔진으로 미리 구한 지문과 대조")
OLD_SHA = "d5b7257215ba421a0c58cabd874fc78d489c1cdb16a8fed7ebb54c288eb8ae3b"


def fingerprint(**extra):
    """random.Random(버전이 바뀌어도 같은 수열)으로 꾸민 자료 12벌 → nav 표·원장 전체의 SHA-256."""
    h = hashlib.sha256()
    for seed in range(12):
        r = random.Random(seed); n, tk = 90, [f"T{k}" for k in range(8)]
        col = {}
        for t in tk:
            v, out = r.uniform(1000, 90000), []
            for _ in range(n):
                v *= 1 + r.uniform(-0.08, 0.09); out.append(float("nan") if r.random() < 0.05 else float(round(v)))
            if r.random() < 0.3:
                out[r.randrange(20, n):] = []; out += [float("nan")] * (n - len(out))
            col[t] = out
        c = pd.DataFrame(col, index=D[:n]); trd = pd.DataFrame({t: [r.random() > 0.05 for _ in range(n)] for t in tk}, index=D[:n])
        picks = {d: (lambda s: {t: 1 / len(s) for t in s} if seed % 3 == 2 else s)(r.sample(tk, r.randint(1, 5))) for d in D[:n] if r.random() < 0.8}
        kw = [dict(), dict(gone=pe.gone_dates(c)), dict(settle_days=2), dict(new_ratio=0.6, cost=0.01)][seed % 4]
        nav, led = pe.simulate(D[:n], c, picks, tradable=trd, hold=[40, 15][seed % 2], **kw, **extra)
        h.update(repr([list(nav.columns)] + [[x if isinstance(x, str) else float(x).hex() for x in row] for row in nav.itertuples(index=False)]).encode())
        h.update(repr([[(k, v if isinstance(v, (str, bool, type(None))) else float(v).hex()) for k, v in p.items()] for p in led]).encode())
    return h.hexdigest()


check("NAV 표·원장(열 이름·순서 포함) 지문이 옛 엔진과 같다", lambda: fingerprint() == OLD_SHA)
check("take_profit=None 을 적어도 같다", lambda: fingerprint(take_profit=None) == OLD_SHA)
check("인자를 안 주면 원장에 새 열이 없다", lambda: not {"tp_signal_date", "exit_reason"} & set(pe.simulate(D, two, {D[0]: ["A"]})[1][0]))
check("지문이 무디지 않다: 익절을 켜면 달라진다", lambda: fingerprint(take_profit=TP) != OLD_SHA)

print("\n" + ("❌ 실패 %d" % fails if fails else "✅ 익절 청산 인자 시험 통과"))
sys.exit(1 if fails else 0)
