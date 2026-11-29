# -*- coding: utf-8 -*-
"""칸별 수익 경로 — 메모 RESEARCH_path_by_cell_20261129.md §0 조건 그대로. 읽기 전용 · 공통 틀 research/lib/tenyr.py.
신호 다음 날 종가 매수 → 1·3·5·7·10·20·30·40거래일 뒤, 전 종목 바구니 / 과매도 대리 / 초과. 비용은 빼지 않는다(경로).
실행: python research/path_by_cell_20261129.py → research/out_path_by_cell/*.csv"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import tenyr

OUT = Path(__file__).resolve().parent / "out_path_by_cell"; OUT.mkdir(exist_ok=True)
HS = (1, 3, 5, 7, 10, 20, 30, 40)


def main():
    tenyr.reset_rng()
    P = tenyr.load_panel()
    H = tenyr.H
    rows = []
    for i in range(tenyr.START, P.N - H - 1, tenyr.STEP):
        r = P.R20[i]
        v0 = (P.VU[i] == 0) | (P.VU[i + 1] == 0)
        e = P.CU[i + 1]; pH = P.CF[i + 1 + H]
        ok = ~np.isnan(r) & ~v0 & ~P.PEN[i] & ~np.isnan(e) & (e > 0) & ~np.isnan(pH)      # tenyr.signal_days 와 같은 조건(같은 종목으로 전 기간을 본다)
        if ok.sum() < tenyr.MIN_OK:
            continue
        thr = np.quantile(r[ok], 0.20); os_ = ok & (r <= thr)
        d = P.dates[i]
        row = dict(date=d, month=d[:6], half=("앞" if d < tenyr.SPLIT else "뒤"), r20=P.ks_r20.iloc[i], cell=tenyr.cell6(P.ks_r20.iloc[i]), n_all=int(ok.sum()), n_os=int(os_.sum()))
        for h in HS:
            ph = P.CF[i + 1 + h]                                                           # 상폐는 마지막 가격 유지
            g = ph / e - 1
            m = ok & ~np.isnan(ph)
            row[f"all{h}"] = np.nanmean(g[m]) * 100
            row[f"os{h}"] = np.nanmean(g[os_ & m]) * 100
            row[f"exc{h}"] = row[f"os{h}"] - row[f"all{h}"]
        rows.append(row)
    R = pd.DataFrame(rows); R["cell4"] = R.cell.map(tenyr.CELL4)
    R.to_csv(OUT / "days.csv", index=False, encoding="utf-8-sig")
    print(f"신호일 {len(R)} · {R.date.min()}~{R.date.max()} · 월 {R.month.nunique()}")
    # tenyr 와 같은 자인지: 40일 초과가 tenyr.signal_days 와 같은가(비용은 양쪽에서 같이 빠지므로 초과는 같아야 한다)
    T = tenyr.signal_days(P)
    j = R.merge(T[["date", "exc", "all40"]], on="date")
    print(f"틀 대조: 신호일 {len(j)}/{len(T)} · 40일 초과 최대 차 {np.abs(j.exc40 - j.exc).max():.6f} · 전 종목 40일 차(비용 0.35 만큼이어야) 평균 {(j.all40_x - j.all40_y).mean():.4f}" if "all40_x" in j else
          f"틀 대조: 신호일 {len(j)}/{len(T)} · 40일 초과 최대 차 {np.abs(j.exc40 - j.exc).max():.6f}")

    def fmt(sub, col):
        lo, hi = tenyr.block_ci(sub[col], sub.month)
        return f"{sub[col].mean():+.2f} [{lo:+.2f}, {hi:+.2f}]"

    out = []
    for name, key, cells in (("A2 가장 많이 빠진 축(≤−10)", "cell", ["A2"]), ("A1 크게 빠진 편(−10~−5)", "cell", ["A1"]), ("A 합(≤−5)", "cell4", ["A"]),
                             ("B 보통 약세(−5~0)", "cell4", ["B"]), ("C 보통 강세(0~+5)", "cell4", ["C"]), ("D 합(>+5)", "cell4", ["D"]), ("전체", None, None)):
        sub = R if key is None else R[R[key].isin(cells)]
        if len(sub) < 5:
            continue
        for kind, label in (("all", "전 종목 바구니"), ("exc", "과매도 − 전 종목")):
            r = {"칸": name, "날": len(sub), "월": sub.month.nunique(), "무엇": label}
            for h in HS:
                r[f"{h}일"] = fmt(sub, f"{kind}{h}")
            out.append(r)
        r = {"칸": name, "날": len(sub), "월": sub.month.nunique(), "무엇": "전 종목 플러스인 날 %"}
        for h in HS:
            r[f"{h}일"] = f"{(sub[f'all{h}'] > 0).mean() * 100:.0f}%"
        out.append(r)
        r = {"칸": name, "날": len(sub), "월": sub.month.nunique(), "무엇": "초과 플러스인 날 %"}
        for h in HS:
            r[f"{h}일"] = f"{(sub[f'exc{h}'] > 0).mean() * 100:.0f}%"
        out.append(r)
    T1 = pd.DataFrame(out); T1.to_csv(OUT / "path_table.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 320); pd.set_option("display.max_columns", 30)
    print(T1.to_string(index=False))

    print("\n== A 칸: 40일 값 가운데 h일까지 쌓인 몫(평균끼리의 비)")
    A = R[R.cell4 == "A"]
    for kind, label in (("all", "전 종목"), ("os", "과매도"), ("exc", "초과")):
        print(label, " · ".join(f"{h}일 {A[f'{kind}{h}'].mean() / A[f'{kind}40'].mean() * 100:.0f}%" for h in HS))
    print("\n== A 칸 앞반/뒤반(2021 기준) — 초과")
    for hf in ("앞", "뒤"):
        s = A[A.half == hf]
        print(hf, len(s), "날 ·", " · ".join(f"{h}일 {fmt(s, f'exc{h}')}" for h in (5, 10, 20, 40)))
    print("\n== A 칸에서 가장 나빴던 구간: 전 종목 바구니의 h일 수익 최저값과 그 날")
    for h in (5, 10, 20, 40):
        k = A[f"all{h}"].idxmin()
        print(f"{h}일 최저 {A.loc[k, f'all{h}']:+.1f}% ({A.loc[k, 'date']}) · 하위 10% 값 {A[f'all{h}'].quantile(0.1):+.1f}%")


if __name__ == "__main__":
    main()
