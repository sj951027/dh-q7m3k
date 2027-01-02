# -*- coding: utf-8 -*-
"""어긋남 원인 확인(맞대기 뒤에만 실행). recalc.py 를 고치지 않고 불러서 두 군데만 바꿔 다시 돌린다.

 1) 참고 4번의 난수 호출을 원본 방식(구간마다 '과매도−저변동 차'에 block_ci 한 번)으로 바꾸면
    참고 주기의 부트스트랩 구간이 원본과 같아지는가  → 같아지면 어긋남은 난수 호출 순서뿐.
 2) 저변동 정지 종목 비율을 '매수일에 살 수 있는 종목' 기준(원본 방식)으로 내면 원본 값이 되는가.

DB 는 recalc.load() → tenyr.load_panel() 로만 연다(읽기 전용). 결과 파일은 verify_tmp/ 에 쓴다(recalc_out.json 을 덮지 않는다).
실행:  PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1 python verify_causes.py
"""
import json
from pathlib import Path

import numpy as np

import recalc
from lib import tenyr

HERE = Path(__file__).resolve().parent
TMP = HERE / "verify_tmp"
TMP.mkdir(exist_ok=True)
S = json.loads((HERE.parent / "out" / "summary.json").read_text(encoding="utf-8"))
LOG = []


def P(s=""):
    LOG.append(s)
    print(s)


keep = {}
_bb = recalc.build_baskets


def bb(close, vol, N):
    out = _bb(close, vol, N)
    keep.update(close=close, vol=vol, N=N, baskets=out)
    return out


def ref4_one_call(sig, dates, held_px, baskets, st_cur, st_a, segs):
    """recalc.ref4 와 같은 줄을 만들되, 난수는 구간마다 '차'에 한 번만 쓴다(원본 switch_money.forward_reference 와 같은 호출 수)."""
    N = len(dates)
    out = {}
    for seg in recalc.SEGS:
        a, b = segs[seg]
        rows = []
        for i in sig:
            if not (a <= i <= b) or st_cur[i] == st_a[i] or i + 1 + recalc.HOLD > N - 1:
                continue
            B = baskets[i]
            f = {side: float((held_px[i + 1 + recalc.HOLD, B[side + "_buy"]] / held_px[i + 1, B[side + "_buy"]] - 1.0).mean() * 100.0)
                 for side in ("os", "lv")}
            rows.append((dates[i][:6], f["os"], f["lv"]))
        o = {"n": len(rows)}
        if len(rows) >= 2:
            mon = np.array([r[0] for r in rows])
            d = np.array([r[1] - r[2] for r in rows])
            lo, hi = tenyr.block_ci(d, mon)
            o.update(os_minus_lv_pp=round(float(d.mean()), 2), ci=[round(lo, 2), round(hi, 2)])
        out[seg] = o
    keep["sig"] = list(sig)
    keep["segs"] = segs
    return out


recalc.build_baskets = bb
recalc.ref4 = ref4_one_call
recalc.HERE = TMP
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()):
    recalc.main()
R = json.loads((TMP / "recalc_out.json").read_text(encoding="utf-8"))

P("[1] 참고 4번 난수 호출을 원본과 같은 수로 맞춘 뒤 — 부트스트랩 구간을 원본과 다시 맞댐(소수 3자리)")
COSTS = (("0.0000", "0.00%"), ("0.0025", "0.25%"), ("0.0050", "0.50%"), ("0.0080", "0.80%"))
tot = same = 0
bad = []
for so, ro in (("main_step5", "main_5day_8slots"), ("ref_step1", "reference_daily_40slots")):
    n0, s0 = tot, same
    pairs = [(f"{cr} {h}", S[so]["by_cost"][co]["A_vs_CUR"][h], R[ro]["costs"][cr][h]["A_minus_current"]) for co, cr in COSTS for h in recalc.SEGS]
    pairs += [(f"상계 없음 {h}", S[so]["no_netting_reference_cost_main"][h], R[ro]["no_offset_0.50%"][h]) for h in recalc.SEGS]
    for tag, o, r in pairs:
        for ko, kr in (("d_ci", "ci_month"), ("d_ci_quarter_block", "ci_quarter"), ("d_sharpe_ci", "sharpe_ci_month")):
            tot += 1
            if [round(v, 3) for v in o[ko]] == [round(v, 3) for v in r[kr]]:
                same += 1
            else:
                bad.append((so, tag, ko, o[ko], r[kr]))
    P(f"  {so}: 구간 {tot - n0}개 중 원본과 같음 {same - s0}개")
for b in bad:
    P(f"    다름: {b}")
P("  참고 4번 '차'의 구간(소수 2자리):")
for h in recalc.SEGS:
    o, r = S["differ_days_forward_reference"][h], R["ref4_differ_days_forward_main_grid"][h]
    P(f"    {h:5s} 원본 {o['os_minus_lv']} {o['ci']} | 재계산(한 번 호출) {r.get('os_minus_lv_pp')} {r.get('ci')}  → {'같음' if o['ci'] == r.get('ci') else '다름'}")

P("\n[2] 저변동 정지 종목 비율(주 격자 · 평가 창 신호일 평균) — 분모를 바꿔 가며")
close, vol, baskets, sig = keep["close"], keep["vol"], keep["baskets"], keep["sig"]
a_all = keep["segs"]["all"][0]
v_basket, v_buy = [], []
for i in sig:
    if i < a_all:
        continue
    z = (vol[i - 59:i + 1] == 0).sum(axis=0)
    v_basket.append(baskets[i]["lv_halted_share"])                      # 재계산 방식: 거르기 전 저변동 바구니
    v_buy.append(float((z[baskets[i]["lv_buy"]] > 20).mean()))          # 원본 방식: 매수일에 살 수 있는 종목만
P(f"  (가) 거르기 전 저변동 바구니 기준      평균 {np.mean(v_basket) * 100:.4f}%   (재계산 보고 {0.405}%)")
P(f"  (나) 매수일에 살 수 있는 종목 기준     평균 {np.mean(v_buy) * 100:.4f}%   (원본 summary {S['main_step5']['info']['lv_stale_share_mean'] * 100:.3f}%)")

(HERE / "verify_causes_log.txt").write_text("\n".join(LOG) + "\n", encoding="utf-8")
