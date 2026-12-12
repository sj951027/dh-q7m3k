# -*- coding: utf-8 -*-
"""매물대 — 위에 쌓인 거래가 적은 과매도 종목이 더 잘 되도는가. 메모 RESEARCH_overhead_supply_20261212.md §0 조건 그대로(결과 전 고정).
읽기 전용 · 공통 틀 research/lib/tenyr.py(import — 복사 금지).
실행: python -X utf8 research/overhead_supply_20261212.py → research/out_overhead_supply/*.csv"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import tenyr

OUT = Path(__file__).resolve().parent / "out_overhead_supply"; OUT.mkdir(exist_ok=True)
L = 120            # 매물대를 보는 창(거래일)
MIN_DAYS = 100     # 창 안 유효(거래량 > 0) 날 최소
NEAR = 1.15        # 가까운 매물대 = 지금 값 위 15% 안
MIN_N = 30         # 3분위를 나눌 최소 종목 수
MIN_SIZE = 1.0     # 통과 기준 3 (%p)
VARS = ["ovw", "near", "otw", "conc", "dd"]


def _rank(a):
    return pd.Series(a).rank().to_numpy()


def spread(x, g):
    """x 3분위: 낮은 묶음의 g 평균 − 높은 묶음의 g 평균(%p). 종목이 모자라면 NaN."""
    m = ~np.isnan(x) & ~np.isnan(g)
    if m.sum() < MIN_N:
        return np.nan
    x, g = x[m], g[m]
    o = np.argsort(x, kind="stable"); k = len(o) // 3
    return float((g[o[:k]].mean() - g[o[-k:]].mean()) * 100)


def spread_within(ctrl, x, g):
    """ctrl 3분위로 먼저 나누고 각 묶음 안에서 spread(x) → 세 묶음 평균(이중 정렬)."""
    m = ~np.isnan(x) & ~np.isnan(g) & ~np.isnan(ctrl)
    if m.sum() < 3 * MIN_N:
        return np.nan
    ctrl, x, g = ctrl[m], x[m], g[m]
    o = np.argsort(ctrl, kind="stable"); k = len(o) // 3
    parts = [o[:k], o[k:len(o) - k], o[-k:]]
    v = [spread(x[p], g[p]) for p in parts]
    return float(np.mean(v)) if not any(np.isnan(v)) else np.nan


def ic(x, g):
    m = ~np.isnan(x) & ~np.isnan(g)
    if m.sum() < MIN_N:
        return np.nan
    return float(np.corrcoef(_rank(x[m]), _rank(g[m]))[0, 1])


def main():
    tenyr.reset_rng()
    P = tenyr.load_panel()
    H, cost = tenyr.H, tenyr.COST

    def extra(P_, i, ok):
        r = P_.R20[i]; thr = np.quantile(r[ok], 0.20); os_ = ok & (r <= thr)
        W = P_.CU[i - L + 1:i + 1]; V = P_.VU[i - L + 1:i + 1]; c0 = P_.CU[i]
        has = ~np.isnan(W); valid = has & (V > 0); nvalid = valid.sum(0)
        Vv = np.where(valid, V, 0.0); tot = Vv.sum(0)
        above = valid & (W > c0[None, :]); nearm = above & (W <= NEAR * c0[None, :])
        with np.errstate(divide="ignore", invalid="ignore"):
            ovw = (Vv * above).sum(0) / tot; near = (Vv * nearm).sum(0) / tot
            otw = above.sum(0) / nvalid
            dd = c0 / np.nanmax(np.where(has, W, np.nan), axis=0) - 1
        z = has & (V == 0)                                   # 가격은 있는데 거래량 0
        halt = (z[1:] & z[:-1]).any(0)                        # 이틀 이상 이어짐 = 거래정지 창(분할·병합 등)
        g = P_.CF[i + 1 + H] / P_.CU[i + 1] - 1 - cost
        base = os_ & (nvalid >= MIN_DAYS) & (tot > 0)
        main_ = base & ~halt
        X = dict(ovw=ovw, near=near, otw=otw, conc=ovw - otw, dd=dd)
        out = dict(n_os=int(os_.sum()), n_base=int(base.sum()), n_main=int(main_.sum()), halt_share=float((base & halt).sum() / max(base.sum(), 1)),
                   os40_chk=float(g[os_].mean() * 100), main40=float(g[main_].mean() * 100) if main_.any() else np.nan,
                   ovw_med=float(np.nanmedian(ovw[main_])) if main_.any() else np.nan, otw_med=float(np.nanmedian(otw[main_])) if main_.any() else np.nan,
                   rho_ovw_dd=ic(ovw[main_], dd[main_]), rho_ovw_otw=ic(ovw[main_], otw[main_]))
        gm = g[main_]
        for v in VARS:
            out[f"d_{v}"] = spread(X[v][main_], gm); out[f"ic_{v}"] = ic(X[v][main_], gm)
        for v in ("ovw", "near", "conc"):
            out[f"ds_{v}"] = spread_within(dd[main_], X[v][main_], gm)          # 낙폭을 맞춘 값
        out["ds_dd_in_ovw"] = spread_within(ovw[main_], dd[main_], gm)          # 거꾸로: 매물대를 맞춘 뒤의 낙폭
        out["d_ovw_withhalt"] = spread(ovw[base], g[base])                       # 감도: 거래정지 창 포함
        return out

    R = tenyr.signal_days(P, extra=extra)
    R.to_csv(OUT / "signal_days.csv", index=False, encoding="utf-8-sig")
    print(f"신호일 {len(R)} · 월 {R.month.nunique()} · {R.date.min()}~{R.date.max()}")
    print("[온전성] ① 틀 os40 과 최대 차 %.6f · ② 과매도 종목 수 중앙 %d → 주 계산 %d(창 100일 미만·거래정지 창 제외) · ③ 거래정지 창 비율 평균 %.3f · ④ ovw 중앙 %.2f · otw 중앙 %.2f · ⑤ 순위 상관 ovw~낙폭 %.2f · ovw~날 수 비중 %.2f"
          % (np.nanmax(np.abs(R.os40 - R.os40_chk)), R.n_os.median(), R.n_main.median(), R.halt_share.mean(), R.ovw_med.median(), R.otw_med.median(), R.rho_ovw_dd.mean(), R.rho_ovw_otw.mean()))

    COLS = ["d_ovw", "ds_ovw", "d_near", "ds_near", "d_otw", "d_conc", "ds_conc", "d_dd", "ds_dd_in_ovw", "d_ovw_withhalt", "ic_ovw", "ic_near", "ic_otw", "ic_conc", "ic_dd"]   # 부트스트랩 순서 고정
    groups = [("전체", R)] + [(f"절반:{h}", R[R.half == h]) for h in ("앞", "뒤")] + [(f"칸:{c}", R[R.cell4 == c]) for c in ("A", "B", "C", "D")]
    rows = []
    for gname, sub in groups:
        for c in COLS:
            lo, hi = tenyr.block_ci(sub[c], sub.month)
            rows.append(dict(묶음=gname, 지표=c, 날수=int(sub[c].notna().sum()), 월수=sub.month.nunique(), 평균=sub[c].mean(), 하한=lo, 상한=hi, 양수비율=(sub[c] > 0).mean() * 100))
    S = pd.DataFrame(rows); S.to_csv(OUT / "summary.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 200); pd.set_option("display.max_rows", 300)
    print(S.round(3).to_string(index=False))

    get = lambda g_, c_: S[(S.묶음 == g_) & (S.지표 == c_)].iloc[0]
    a = get("전체", "d_ovw"); f = get("절반:앞", "d_ovw"); b = get("절반:뒤", "d_ovw"); ds = get("전체", "ds_ovw")
    c1 = not (a.하한 <= 0 <= a.상한); c2 = (f.평균 > 0) == (b.평균 > 0); c3 = abs(a.평균) >= MIN_SIZE
    c4 = ((ds.평균 > 0) == (a.평균 > 0)) and not (ds.하한 <= 0 <= ds.상한)
    print("\n[통과 기준 — 메모 §0-5] d_ovw(낮은 매물대 − 높은 매물대, 40일 %%p) %+.2f [%+.2f, %+.2f]" % (a.평균, a.하한, a.상한))
    print("  1. 구간 0 밖: %s · 2. 앞(%+.2f)·뒤(%+.2f) 같은 부호: %s · 3. 크기 ≥ %.1f: %s · 4. 낙폭을 맞춘 값 %+.2f [%+.2f, %+.2f] 같은 부호·0 밖: %s"
          % (c1, f.평균, b.평균, c2, MIN_SIZE, c3, ds.평균, ds.하한, ds.상한, c4))
    print("  → " + (("후보(위 물량이 적은 쪽이 더 되돈다)" if a.평균 > 0 else "역방향(위 물량이 많은 쪽이 더 되돈다)") if (c1 and c2 and c3 and c4) else "못 가름"))


if __name__ == "__main__":
    main()
