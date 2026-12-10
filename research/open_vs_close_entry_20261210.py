# -*- coding: utf-8 -*-
"""사는 시각 — 다음 날 시초가 대 종가. 메모 RESEARCH_open_vs_close_entry_20261210.md §0 조건 그대로(결과 전 고정).
읽기 전용 · 공통 틀 research/lib/tenyr.py(import — 복사 금지). 시가는 틀에 없어 같은 DB 에서 따로 읽어 틀의 날짜·종목에 맞춘다.
실행: python -X utf8 research/open_vs_close_entry_20261210.py → research/out_open_vs_close_entry/*.csv"""
import sys, sqlite3
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import tenyr

OUT = Path(__file__).resolve().parent / "out_open_vs_close_entry"; OUT.mkdir(exist_ok=True)
LIMIT_GAP = 0.29          # 시가가 전 종가보다 29% 이상 높으면 상한가 시가로 보고 '못 삼' 감도에서 뺀다(가격제한폭 30%)


def load_open(P):
    con = sqlite3.connect(f"file:{tenyr.DB}?mode=ro", uri=True)
    px = pd.read_sql("SELECT ticker, date, open FROM prices", con); con.close()
    op = px.pivot_table(index="date", columns="ticker", values="open", aggfunc="last").reindex(index=P.dates, columns=P.tick)
    return op.where(op > 0).values


def main():
    tenyr.reset_rng()
    P = tenyr.load_panel()
    OP = load_open(P)
    H, cost = tenyr.H, tenyr.COST
    mk = P.meta.market.reindex(P.tick).values
    is_kq = np.array([str(m).startswith("KOSDAQ") for m in mk])

    def extra(P_, i, ok):
        r = P_.R20[i]
        thr = np.quantile(r[ok], 0.20)
        c0 = P_.CU[i]; c1 = P_.CU[i + 1]; o1 = OP[i + 1]; pH = P_.CF[i + 1 + H]
        ok2 = ok & ~np.isnan(o1) & ~np.isnan(c0) & (c0 > 0)          # 시가가 있는 종목만(두 진입을 같은 종목으로)
        os0 = ok & (r <= thr); os2 = ok2 & (r <= thr)
        G = o1 / c0 - 1; D = c1 / o1 - 1
        gc = pH / c1 - 1 - cost; go = pH / o1 - 1 - cost
        chk = np.nanmax(np.abs((1 + G[ok2]) * (1 + D[ok2]) - c1[ok2] / c0[ok2])) if ok2.any() else np.nan
        out = dict(n_ok=int(ok.sum()), n_ok2=int(ok2.sum()), n_os2=int(os2.sum()), open_missing=float(1 - ok2.sum() / ok.sum()),
                   os40_chk=float(gc[os0].mean() * 100),               # 틀의 os40 과 같아야 한다(온전성 ①)
                   ident_err=float(chk))
        for nm, m in (("os", os2), ("all", ok2), ("os_kp", os2 & ~is_kq), ("os_kq", os2 & is_kq)):
            if m.sum() == 0:
                out.update({f"G_{nm}": np.nan, f"D_{nm}": np.nan, f"c40_{nm}": np.nan, f"o40_{nm}": np.nan}); continue
            out[f"G_{nm}"] = float(G[m].mean() * 100); out[f"D_{nm}"] = float(D[m].mean() * 100)
            out[f"c40_{nm}"] = float(gc[m].mean() * 100); out[f"o40_{nm}"] = float(go[m].mean() * 100)
        lim = os2 & (G >= LIMIT_GAP); nl = os2 & ~(G >= LIMIT_GAP)       # 감도 ③ 상한가 시가 빼기
        out["limit_share_os"] = float(lim.sum() / max(os2.sum(), 1))
        out["d40_os_nolimit"] = float((go[nl].mean() - gc[nl].mean()) * 100) if nl.any() else np.nan
        return out

    R = tenyr.signal_days(P, extra=extra)
    R["d40_os"] = R.o40_os - R.c40_os                                   # 주지표 Δ40(과매도): 시초가 진입 − 종가 진입
    R["d40_all"] = R.o40_all - R.c40_all
    R["d40_exc"] = R.d40_os - R.d40_all
    R["G_exc"] = R.G_os - R.G_all; R["D_exc"] = R.D_os - R.D_all
    R["d40_os_kp"] = R.o40_os_kp - R.c40_os_kp; R["d40_os_kq"] = R.o40_os_kq - R.c40_os_kq
    R.to_csv(OUT / "signal_days.csv", index=False, encoding="utf-8-sig")

    print(f"신호일 {len(R)} · 월 {R.month.nunique()} · {R.date.min()}~{R.date.max()}")
    print("[온전성] ① 틀 os40 과 최대 차 %.6f · ② 시가 결측 비율 평균 %.4f 최대 %.4f · ③ 과매도 중 상한가 시가 비율 평균 %.5f · ④ (1+G)(1+D) 항등 최대 오차 %.2e"
          % (np.nanmax(np.abs(R.os40 - R.os40_chk)), R.open_missing.mean(), R.open_missing.max(), R.limit_share_os.mean(), np.nanmax(R.ident_err)))

    COLS = ["d40_os", "d40_os_nolimit", "d40_all", "d40_exc", "G_os", "D_os", "G_all", "D_all", "G_exc", "D_exc", "d40_os_kp", "d40_os_kq"]   # 부트스트랩 순서 고정
    groups = [("전체", R)] + [(f"절반:{h}", R[R.half == h]) for h in ("앞", "뒤")] + [(f"칸:{c}", R[R.cell4 == c]) for c in ("A", "B", "C", "D")]
    rows = []
    for gname, sub in groups:
        for c in COLS:
            lo, hi = tenyr.block_ci(sub[c], sub.month)
            rows.append(dict(묶음=gname, 지표=c, 날수=len(sub), 월수=sub.month.nunique(), 평균=sub[c].mean(), 하한=lo, 상한=hi, 양수비율=(sub[c] > 0).mean() * 100))
    S = pd.DataFrame(rows); S.to_csv(OUT / "summary.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 200); pd.set_option("display.max_rows", 200)
    print(S.round(3).to_string(index=False))

    a = S[(S.묶음 == "전체") & (S.지표 == "d40_os")].iloc[0]
    f = S[(S.묶음 == "절반:앞") & (S.지표 == "d40_os")].iloc[0]; b = S[(S.묶음 == "절반:뒤") & (S.지표 == "d40_os")].iloc[0]
    c1 = not (a.하한 <= 0 <= a.상한); c2 = (f.평균 > 0) == (b.평균 > 0); c3 = abs(a.평균) >= 0.10
    print("\n[통과 기준 — 메모 §0-5] Δ40(과매도) %+.3f [%+.3f, %+.3f]" % (a.평균, a.하한, a.상한))
    print("  1. 구간이 0 을 안 걸침: %s · 2. 앞(%+.3f)·뒤(%+.3f) 같은 부호: %s · 3. |Δ40| ≥ 0.10%%p: %s" % (c1, f.평균, b.평균, c2, c3))
    verdict = ("종가 진입이 낫다(지금 방식 유지)" if a.평균 < 0 else "시초가 진입이 후보(실제 목록에서 재확인 뒤 사용자에게)") if (c1 and c2 and c3) else "못 가름 — 사는 시각은 상관없다"
    print("  → " + verdict)


if __name__ == "__main__":
    main()
