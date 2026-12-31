# -*- coding: utf-8 -*-
"""판정 계산부 Ctx 의 official 인자 — 32% 상한에 걸린 정상 상한가를 되살리는 길(이슈 #15 ②). 꾸민 시세만, 네트워크·운영 DB 미접촉.

계약:
  A. official 을 안 주면 지금과 끝자리까지 같다(하루 등락 표 · 수익 · 순위 상관 · 갈래 수).
  B. 주면 공식 종가로 가격제한폭 안인 날만 상한 위반에서 빠진다. 되살린 칸의 수익은 공식 종가가 아니라 DB 종가 그대로다.
  C. 크게 튄 날, 공식으로도 제한폭 밖인 날, 병합·감자·주식배당락이 겹친 날, 공식 종가가 없는 날, 당일(확정 전) 행은 계속 뺀다.
  D. 상한 안쪽 칸·이미 표본이던 칸은 안 바뀐다. 새로 빠지는 칸이 없고, 되살아난 칸 수 = 상한 초과 칸 수의 차 = 표본이 는 수.
  E. 알려진 한계를 숫자로 고정한다: 배수 변화가 5% 안이면(작은 주식배당) 상한가와 겹친 날을 되살린다 — 수익이 그만큼 어긋난다.
실행: python tests/test_verdict_core_official_cap.py   (다른 폴더의 코드를 시험하려면 환경변수 DQ_ROOT)
"""
import os
import sys
from pathlib import Path

REPO = Path(os.environ.get("DQ_ROOT") or Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(REPO)); sys.path.insert(0, str(REPO / "research")); os.chdir(REPO)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np          # noqa: E402
import pandas as pd         # noqa: E402
from lib import fwd_window as fw, verdict_core as vc   # noqa: E402

lb = vc.lb; P = F = 0


def check(name, cond, info=""):
    global P, F
    if cond:
        P += 1; print(f"  ok    {name}")
    else:
        F += 1; print(f"  FAIL  {name}  {str(info)[:300]}")


DAYS = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-10-01", periods=40)]
N, K, H = len(DAYS), 15, 20                  # K = 사건이 난 날 · H = 보유 거래일
BASE = [f"0001{i:02d}" for i in range(24)]   # 평범한 종목(시장마다 순위 상관의 최소 조건을 채운다)


def event(ret, gap=0.0, factor=1.0):
    """공식 종가는 K 날 ret 만큼 변하고, DB 는 전날이 gap 만큼 낮다. factor = DB 앞쪽 행에만 남은 옛 배수(단절)."""
    o = np.full(N, 10000.0); o[K:] *= 1 + ret; d = o.copy(); d[K - 1] *= 1 + gap; d[:K] *= factor
    return d, o


T = {t: (10000 * np.exp((i - 12) * 0.001 * np.arange(N)),) * 2 for i, t in enumerate(BASE)}
T["상한가"], T["하한가"] = event(0.2999, -0.03), event(-0.2999, 0.05)
T["튄날+상한가"], T["정리매매"], T["제한폭 살짝 밖"] = event(0.2999, -0.20), event(-0.40), event(0.315, -0.03)      # 전날 DB 가 20% 튐 · 공식으로도 제한폭 밖 둘
T["병합"], T["감자"] = event(0.02, factor=1 / 5), event(-0.10, factor=1 / 1.477)
T["배당락8%+상한가"], T["배당락3%+상한가"] = event(0.2999, factor=1 / 1.08), event(0.2999, factor=1 / 1.03)
T["배당락5%만"] = event(0.0, factor=1.05)
T["공식없음"], T["당일행"] = event(0.2999, -0.03), event(0.2999, -0.03)
T["공식없음"] = (T["공식없음"][0], np.full(N, np.nan))
o = T["당일행"][1].copy(); o[K] = np.nan; T["당일행"] = (T["당일행"][0], o)      # load_official 은 그날 받은 행을 빈 칸으로 준다
d, o = event(0.2999, -0.03); d[K + 5:] /= 5; T["상한가+뒤단절"] = (d, o)         # 창 안에 진짜 단절이 하나 더 있다
CLOSE = pd.DataFrame({k: v[0] for k, v in T.items()}, index=DAYS); OFF = pd.DataFrame({k: v[1] for k, v in T.items()}, index=DAYS)
REV = {"상한가", "하한가", "배당락3%+상한가"}

try:
    on = vc.Ctx(CLOSE, official=OFF)
except TypeError:
    print("  FAIL  Ctx 에 official 인자가 없다(고치기 전 코드)"); sys.exit(1)
old = vc.Ctx(CLOSE); now = CLOSE.pct_change(fill_method=None).abs()
anchors = [t for t in range(N) if fw.span(t, H, lb.ENTRY_LAG, N)]; t0 = K - 5
kinds = lambda chg, t: fw.cell_kinds(CLOSE, chg, t, H, lb.ENTRY_LAG, lb.JUMP_CAP, CLOSE.columns)
rng = np.random.default_rng(3)
S = pd.DataFrame([(DAYS[t], m, k, "m", rng.random()) for t in anchors for m, c in (("kospi", CLOSE.columns[::2]), ("kosdaq", CLOSE.columns[1::2])) for k in c],
                 columns=["run_id", "market", "ticker", "model_id", "score"])

print("[A] 기본값 0-diff")
check("하루 등락 표가 지금 식과 같다", old.chg.equals(now) and old.chg.equals(fw.abs_change(CLOSE)))
direct = lambda t: (CLOSE.iloc[t + 1 + H] / CLOSE.iloc[t + 1] - 1).where(now.iloc[t + 2:t + 2 + H].max() <= lb.JUMP_CAP)
check("모든 앵커의 수익이 leaderboard 식과 같다", all(old.fwd(t, H).equals(direct(t)) for t in anchors))
none, keep = vc.Ctx(CLOSE, (), None), vc.anchor_ic(S, S.run_id.unique(), old, H)
check("순위 상관도 같다(official=None 을 적어 줘도)", vc.anchor_ic(S, S.run_id.unique(), none, H)["mkt"].equals(keep["mkt"]) and len(keep["mkt"]) == len(anchors))

print("[B] 되살리는 날")
a, b = old.fwd(t0, H), on.fwd(t0, H)
check("(전제) 지금은 상한가·하한가가 표본에서 빠진다", a[["상한가", "하한가"]].isna().all(), a.to_dict())
check("켜면 든다", b[["상한가", "하한가"]].notna().all(), b.to_dict())
raw = CLOSE.iloc[t0 + 1 + H] / CLOSE.iloc[t0 + 1] - 1
check("되살린 칸의 수익은 DB 종가 그대로", all(b[k] == raw[k] for k in REV))
t1 = K - 1 - lb.ENTRY_LAG                       # 사는 날 = 상한가 전날: DB 와 공식의 전날 종가가 3% 다르다
check("DB 와 공식이 다른 날 사도 DB 수익(공식 수익이 아님)", on.fwd(t1, H)["상한가"] == CLOSE["상한가"].iloc[t1 + 1 + H] / CLOSE["상한가"].iloc[t1 + 1] - 1 != OFF["상한가"].iloc[t1 + 1 + H] / OFF["상한가"].iloc[t1 + 1] - 1)

print("[C] 계속 빼는 날")
for k in ("튄날+상한가", "정리매매", "제한폭 살짝 밖", "병합", "감자", "배당락8%+상한가", "공식없음", "당일행", "상한가+뒤단절"):
    check(f"{k} → 그대로 뺀다", np.isnan(a[k]) and np.isnan(b[k]) and kinds(on.chg, t0)[k] == fw.OVER_CAP, on.chg[k].max())

print("[D] 새로 빼지 않음 · 개수가 맞음")
inn = ~(now > lb.JUMP_CAP)
check("상한 안쪽 칸의 하루 등락은 그대로", ((on.chg == now) | now.isna() | ~inn).all().all())
n_old = n_new = n_rev = u_old = u_new = 0; bad = []
for t in anchors:
    x, y, f, g = kinds(fw.abs_change(CLOSE), t), kinds(on.chg, t), old.fwd(t, H), on.fwd(t, H)
    n_old += int((x == fw.OVER_CAP).sum()); n_new += int((y == fw.OVER_CAP).sum()); u_old += int(f.notna().sum()); u_new += int(g.notna().sum())
    r = set(x.index[(x == fw.OVER_CAP) & (y == fw.USED)]); n_rev += len(r)
    if not r <= REV or not g[f.notna()].equals(f[f.notna()]) or list(y.index[y == fw.USED]) != list(g.index[g.notna()]): bad.append(DAYS[t])
check("앵커마다: 되살아난 것은 정한 종목뿐 · 이미 표본이던 값은 그대로 · cell_kinds 와 jump_ret 의 표본이 같다", not bad, bad)
check("상한 초과 칸이 준 수 = 되살아난 칸 수 = 표본이 는 수(0 아님)", n_old - n_new == n_rev == u_new - u_old > 0, (n_old, n_new, n_rev, u_old, u_new))
c = vc.anchor_ic(S, S.run_id.unique(), on, H)
check("순위 상관에 쓴 종목 수도 그만큼 는다", sum(c["n"].values()) - sum(keep["n"].values()) == n_rev and keep["no_ret"] - c["no_ret"] == n_rev)
check("공식 종가 = DB 종가면(튄 값이 없으면) 표본이 그대로", vc.Ctx(CLOSE[BASE], official=CLOSE[BASE]).chg.equals(now[BASE]))
check("시세보다 긴 공식 종가 표를 줘도 시세 날짜 안에서만 본다(--asof 로 자른 시세)", vc.Ctx(CLOSE.iloc[:K + 1], official=OFF).chg.shape == (K + 1, CLOSE.shape[1]) and vc.Ctx(CLOSE.iloc[:K + 1], official=OFF).chg["상한가"].max() > lb.JUMP_CAP)

print("[E] 알려진 한계")
check("주식배당락만 있는 날(5%)은 상한에 안 걸려 지금도 표본에 든다 — 켜도 같다", a["배당락5%만"] == b["배당락5%만"] == raw["배당락5%만"])
check("배수 변화 3% 가 상한가와 겹치면 되살린다(문턱 5%) — 어긋남은 그 배수만큼", np.isnan(a["배당락3%+상한가"]) and np.isclose((1 + b["배당락3%+상한가"]) / 1.2999, 1.03))

print(f"\n{'❌ 실패 ' + str(F) if F else '✅ test_verdict_core_official_cap 통과'} ({P}/{P + F}항목)")
sys.exit(1 if F else 0)
