# -*- coding: utf-8 -*-
"""price_jump.py — 32% 상한에 걸린 날 가운데 '공식 종가로는 가격제한폭 안인 날'만 되살리는지(이슈 #15 ②). 꾸민 시세·임시 DB 만, 네트워크·운영 DB 미접촉.

계약:
  A. 공식 종가를 안 주면 지금 식(close.pct_change().abs())과 글자 그대로 같다(0-diff).
  B. 공식 종가로는 가격제한폭 안인 날(공식 ±30.5% 안 · 비율 수준이 이어짐 — 상한가·하한가가 아니어도)은 되살린다 — 판정식의 표본에 다시 든다.
  C. 진짜 병합·분할 단절 · 공식도 크게 뛴 날 · 애프터마켓에서 크게 튄 값 · 공식 종가 없음 · 당일 행(확정 전)은 지금처럼 뺀다.
  D. 새로 빼는 일이 없다. 상한 안쪽 칸의 값은 바뀌지 않는다(32% 아래 단절 = 이슈 #10 의 자리는 그대로).
  E. 공식 종가는 확정된 행만 읽는다.  F. 문턱 네 개와 앞뒤 구간은 사전등록에 적힐 숫자다 — 바로 안은 되살리고 바로 밖은 뺀다.
실행: python tests/test_price_jump_rule.py   (다른 폴더의 코드를 시험하려면 환경변수 DQ_ROOT)
"""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

REPO = Path(os.environ.get("DQ_ROOT") or Path(__file__).resolve().parent.parent)
sys.path.insert(0, str(REPO)); os.chdir(REPO)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np          # noqa: E402
import pandas as pd         # noqa: E402
import leaderboard as L     # noqa: E402
try:
    import price_jump as PJ  # noqa: E402
except ImportError:
    print("  FAIL  price_jump.py 가 없다(고치기 전 코드)"); sys.exit(1)

P = F = 0


def check(name, cond, info=""):
    global P, F
    if cond:
        P += 1; print(f"  ok    {name}")
    else:
        F += 1; print(f"  FAIL  {name}  {str(info)[:300]}")


DAYS = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-10-01", periods=16)]
K = 8                                       # 사건이 난 날


def series(off_ret=0.0, pre_gap=0.0, day_gap=0.0, base=10000.0):
    """공식 종가(K 날 off_ret 만큼 변함) · DB 종가(전날 pre_gap · 그날 day_gap 만큼 공식과 다름)."""
    o = np.full(16, base); o[K:] = base * (1 + off_ret); d = o.copy()
    d[K - 1] *= 1 + pre_gap; d[K] *= 1 + day_gap
    return d, o


T = {"상한가": series(0.2999, -0.03), "하한가": series(-0.30, 0.05), "평범": series(0.05, 0.01), "정리매매": series(-0.55), "공식31.5%": series(0.315, -0.03),
     "튄날": series(-0.05, -0.03, 0.40), "되튐": series(0.0, -0.34)}
d, o = series(0.02); d[:K] /= 5; T["병합단절"] = (d, o)                       # 5:1 병합이 DB 앞쪽에 반영되지 않음
d, o = series(0.28); d[:K] *= 0.93; T["작은단절+급등"] = (d, o)               # 급등 28% + 수준 이동 7.5%
d, o = series(0.2999, -0.03); o = o.copy(); o[K - 1] = np.nan; T["전날공식없음"] = (d, o)
d, o = series(0.2999, -0.03); o = np.full(16, np.nan); T["공식전혀없음"] = (d, o)
d, o = series(0.2999, -0.03); d = d / 5; T["나중분할"] = (d, o)               # 뒤에 분할돼 DB 만 통째로 1/5 — 비율 수준은 앞뒤가 같다
# 문턱 바로 안·밖(F)
T["전날튐11%"], T["전날튐13%"], T["그날튐11%"], T["그날튐13%"] = series(0.20, -0.11), series(0.17, -0.13), series(0.20, 0.0, 0.11), series(0.17, 0.0, 0.13)
for g in (4, 6):
    d, o = series(0.28); d[:K] /= 1 + g / 100; T[f"수준{g}%"] = (d, o)
for nm, keep in (("앞확정하루", [K - 1, *range(K, 16)]), ("앞확정이틀", [K - 2, K - 1, *range(K, 16)]), ("앞하루+엿새전", [K - 6, K - 1, *range(K, 16)]),
                 ("뒤확정하루", [*range(K), K]), ("뒤확정이틀", [*range(K), K, K + 1]), ("뒤하루+엿새뒤", [*range(K), K, K + 5])):
    d, o = series(0.2999, -0.03); m = np.full(16, np.nan); m[keep] = o[keep]; T[nm] = (d, m)
d, o = series(0.0); d[:K] *= 0.8; T["10번이슈"] = (d, o)   # 25% 단절(상한 아래)
close = pd.DataFrame({k: v[0] for k, v in T.items()}, index=DAYS); off = pd.DataFrame({k: v[1] for k, v in T.items()}, index=DAYS)
now = close.pct_change(fill_method=None).abs()
new = PJ.daily_change(close, off)
over, left = now > L.JUMP_CAP, new > L.JUMP_CAP
revived = set(close.columns[(over & ~left).any()])

print("[A] 기본값")
check("공식 종가를 안 주면 지금 식과 같은 표", PJ.daily_change(close).equals(now))
check("상한 숫자는 leaderboard.JUMP_CAP 과 같다", PJ.CAP == L.JUMP_CAP == 0.32)
check("넘겨받은 시세 표를 고치지 않는다", close.equals(pd.DataFrame({k: v[0] for k, v in T.items()}, index=DAYS)))
print("[B] 되살리는 날")
check("(전제) 지금 규칙은 상한가·하한가 날을 뺀다", over.loc[DAYS[K], ["상한가", "하한가", "나중분할"]].all(), now.loc[DAYS[K]].to_dict())
check("정상 상한가 · 하한가 · 뒤에 분할된 종목의 상한가를 되살린다", {"상한가", "하한가", "나중분할"} <= revived, revived)


def fwd(pct, e, h):          # leaderboard.model_ic · 판정 도구의 fwd_ret 과 같은 식
    f = close.iloc[e + h] / close.iloc[e] - 1
    return f.where(pct.iloc[e + 1:e + h + 1].max() <= L.JUMP_CAP)


a, b = fwd(now, 5, 6), fwd(new, 5, 6)
check("판정식 표본: 지금은 빠지고(빈 값), 켜면 든다", np.isnan(a["상한가"]) and np.isfinite(b["상한가"]))
print("[C] 지금처럼 빼는 날")
for k in ("병합단절", "작은단절+급등", "정리매매", "공식31.5%", "튄날", "되튐", "전날공식없음", "공식전혀없음"):
    check(f"{k} → 그대로 뺀다", over[k].any() and k not in revived and np.isnan(b[k]), new[k].max())
print("[D] 새로 빼지 않음")
check("새로 상한을 넘은 칸 0", not (left & ~over).any().any())
check("상한 안쪽 칸의 값은 그대로(32% 아래 단절도 지금처럼 통과)", ((new == now) | now.isna() | over).all().all() and np.isfinite(b["10번이슈"]) == np.isfinite(a["10번이슈"]))
rng = np.random.default_rng(1); R = pd.DataFrame(10000 * np.exp(np.cumsum(rng.normal(0, .15, (300, 40)), 0))); G = R * np.exp(rng.normal(0, .05, R.shape))
G = G.mask(rng.random(R.shape) < .1); x, y = R.pct_change(fill_method=None).abs() > .32, PJ.daily_change(R, G) > .32
check("마구잡이 시세 12,000칸에서도 새로 빼는 칸 0 · 되살린 칸은 있음", not (y & ~x).any().any() and (x & ~y).any().any(), int((x & ~y).sum().sum()))

print("[F] 문턱과 구간")
check("숫자 다섯 개: 공식 30.5% · 수준 5% · 튐 12% · 앞뒤 5일 · 최소 2일", (PJ.OFFICIAL_LIMIT, PJ.LEVEL_TOL, PJ.SPIKE_TOL, PJ.SPAN, PJ.MIN_OBS) == (0.305, 0.05, 0.12, 5, 2))
for yes, no in (("전날튐11%", "전날튐13%"), ("그날튐11%", "그날튐13%"), ("수준4%", "수준6%"), ("앞확정이틀", "앞확정하루"), ("앞확정이틀", "앞하루+엿새전"), ("뒤확정이틀", "뒤확정하루"), ("뒤확정이틀", "뒤하루+엿새뒤")):
    check(f"{yes} → 되살림 · {no} → 뺌", over.loc[DAYS[K], [yes, no]].all() and yes in revived and no not in revived, (new.loc[DAYS[K], [yes, no]].to_dict()))
check("공식 종가 표의 날짜·종목 순서가 달라도, 남는 종목이 있어도 같은 결과", PJ.daily_change(close, off.assign(딴종목=1.0).iloc[::-1, ::-1]).equals(new))

print("[E] 공식 종가 읽기 — 확정된 행만")
db = os.path.join(tempfile.mkdtemp(), "o.db"); con = sqlite3.connect(db)
con.execute("CREATE TABLE daily_flows (ticker TEXT, date TEXT, close REAL, fetched_at TEXT)")
for i, dd in enumerate(DAYS):
    nxt = DAYS[i + 1] if i + 1 < len(DAYS) else dd
    con.execute("INSERT INTO daily_flows VALUES (?,?,?,?)", ("상한가", dd, off["상한가"].iloc[i], f"{nxt}_2030"))             # 다음 날 다시 받음
    con.execute("INSERT INTO daily_flows VALUES (?,?,?,?)", ("하한가", dd, off["하한가"].iloc[i], f"{dd}_2030" if i == K else f"{nxt}_2030"))   # K 날 행만 당일 값 그대로
    con.execute("INSERT INTO daily_flows VALUES (?,?,?,?)", ("평범", dd, 0, f"{nxt}_2030"))
con.commit(); con.close()
g = PJ.load_official(db, close)
check("모양이 시세 표와 같다 · 마지막 날(당일 받은 행)은 빈 칸", g.shape == close.shape and np.isnan(g["상한가"].iloc[-1]) and np.isfinite(g["상한가"].iloc[-2]))
check("0 원은 빈 칸", g["평범"].isna().all())
z = PJ.daily_change(close, g) > L.JUMP_CAP
check("그날 공식 값이 확정 전이면 안 되살리고, 확정된 종목만 되살린다", not z["상한가"].any() and z["하한가"].any())

print(f"\n{'❌ 실패 ' + str(F) if F else '✅ test_price_jump_rule 통과'} ({P}/{P + F}항목)")
sys.exit(1 if F else 0)
