# -*- coding: utf-8 -*-
"""연말 대주주 매도·1월 반등 — 연말에 사면 더 나은가. 메모 RESEARCH_yearend_january_20261210.md §0 조건 그대로(결과 전 고정).
읽기 전용 · 공통 틀 research/lib/tenyr.py(import — 복사 금지).
실행: python -X utf8 research/yearend_january_20261210.py → research/out_yearend_january/*.csv"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import tenyr

OUT = Path(__file__).resolve().parent / "out_yearend_january"; OUT.mkdir(exist_ok=True)
LAST_N = 10          # 연말 창 = 그 해 마지막 10거래일 · 1월 창 = 첫 10거래일
MIN_SIZE = 1.0       # 통과 기준 3 (%p)
MIN_YEARS = 8        # 통과 기준 4 (11개 해 중)


def day_windows(dates):
    """날짜 → 창 이름. 해마다 거래일 순서로 센다(해가 끝까지 있는 해만 연말 창)."""
    s = pd.Series(dates); y = s.str[:4]; m = s.str[4:6]
    rank_first = s.groupby(y).cumcount()                      # 그 해 몇 번째 거래일(0~)
    rank_last = s.groupby(y).cumcount(ascending=False)        # 뒤에서 몇 번째(0 = 마지막 날)
    full = y.map(s.groupby(y).max().str[4:6] == "12")         # 12월까지 자료가 있는 해
    w = pd.Series("그밖", index=s.index)
    w[(m == "11")] = "11월"
    w[(m == "12")] = "12월앞"
    w[(m == "12") & (rank_last < LAST_N) & full] = "연말"
    w[(m == "01") & (rank_first < LAST_N)] = "1월초"
    return dict(zip(s, w))


def run(P, step, is_kq, win):
    def extra(P_, i, ok):
        r = P_.R20[i]; thr = np.quantile(r[ok], 0.20); os_ = ok & (r <= thr)
        g = P_.CF[i + 1 + tenyr.H] / P_.CU[i + 1] - 1 - tenyr.COST
        out = {}
        for nm, mk in (("kp", ~is_kq), ("kq", is_kq)):
            a = ok & mk; o = os_ & mk
            out[f"all40_{nm}"] = float(g[a].mean() * 100) if a.any() else np.nan
            out[f"exc_{nm}"] = float((g[o].mean() - g[a].mean()) * 100) if o.any() and a.any() else np.nan
        return out
    R = tenyr.signal_days(P, step=step, extra=extra)
    R["win"] = R.date.map(win); R["year"] = R.date.str[:4]
    return R


def compare(R, wname, col):
    a = R[R.win == wname]; b = R[R.win != wname]
    lo, hi = tenyr.diff_ci(a, b, col=col)
    return dict(창=wname, 지표=col, 창날수=len(a), 창블록=a.month.nunique(), 창평균=a[col].mean(), 나머지평균=b[col].mean(), 차=a[col].mean() - b[col].mean(), 하한=lo, 상한=hi)


def main():
    tenyr.reset_rng()
    P = tenyr.load_panel()
    mk = P.meta.market.reindex(P.tick).values
    is_kq = np.array([str(m).startswith("KOSDAQ") for m in mk])
    win = day_windows(P.dates)

    R5 = run(P, tenyr.STEP, is_kq, win)                       # 온전성 · 감도(틀의 기본 격자)
    R = run(P, 1, is_kq, win)                                  # 주 계산(매 거래일)
    R.to_csv(OUT / "signal_days_daily.csv", index=False, encoding="utf-8-sig")
    print(f"[온전성] 5거래일 격자 날 수 {len(R5)}(545 여야 함) · 매일 격자 {len(R)} · {R.date.min()}~{R.date.max()}")
    print("창별 날 수(매일):", R.win.value_counts().to_dict(), "· 연말 창 해:", sorted(R[R.win == "연말"].year.unique()))

    COLS = ["all40", "exc", "os40", "all40_kp", "all40_kq", "exc_kp", "exc_kq"]           # 부트스트랩 순서 고정
    rows = []
    for wname in ("연말", "12월앞", "1월초", "11월"):
        for c in COLS:
            rows.append(dict(격자="매일", 묶음="전체", **compare(R, wname, c)))
    for h in ("앞", "뒤"):
        for c in ("all40", "exc"):
            rows.append(dict(격자="매일", 묶음=f"절반:{h}", **compare(R[R.half == h], "연말", c)))
    for c in ("all40", "exc"):
        rows.append(dict(격자="5거래일", 묶음="전체", **compare(R5, "연말", c)))
    S = pd.DataFrame(rows); S.to_csv(OUT / "summary.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 220); pd.set_option("display.max_rows", 200)
    print(S.round(3).to_string(index=False))

    ye = R[R.win == "연말"]; rest = R[R.win != "연말"]
    Y = ye.groupby("year").agg(날수=("date", "size"), 코스피20일=("r20", "mean"), all40=("all40", "mean"), os40=("os40", "mean"), exc=("exc", "mean"),
                               all40_kp=("all40_kp", "mean"), all40_kq=("all40_kq", "mean")).reset_index()
    Y["all40_차"] = Y.all40 - rest.all40.mean(); Y["exc_차"] = Y.exc - rest.exc.mean()
    Y.to_csv(OUT / "by_year.csv", index=False, encoding="utf-8-sig")
    print("\n[해별 — 연말 창] (차 = 그 해 연말 창 평균 − 전체 나머지 평균)")
    print(Y.round(2).to_string(index=False))
    print("\n[연말 창의 코스피 칸 구성]", ye.cell4.value_counts().to_dict(), "· 나머지", rest.cell4.value_counts(normalize=True).round(2).to_dict())

    print("\n[통과 기준 — 메모 §0-5]")
    for q, c in (("Q1 시장(all40)", "all40"), ("Q2 과매도 초과(exc)", "exc")):
        a = S[(S.격자 == "매일") & (S.묶음 == "전체") & (S.창 == "연말") & (S.지표 == c)].iloc[0]
        f = S[(S.묶음 == "절반:앞") & (S.지표 == c)].iloc[0]; b = S[(S.묶음 == "절반:뒤") & (S.지표 == c)].iloc[0]
        same = int(((Y[c + "_차"] > 0) == (a.차 > 0)).sum())
        c1 = not (a.하한 <= 0 <= a.상한); c2 = (f.차 > 0) == (b.차 > 0); c3 = abs(a.차) >= MIN_SIZE; c4 = same >= MIN_YEARS
        print("  %s: 차 %+.2f [%+.2f, %+.2f] · 1.구간 0 밖 %s · 2.앞(%+.2f)·뒤(%+.2f) 같은 부호 %s · 3.크기≥%.1f %s · 4.해 %d/%d ≥%d %s → %s"
              % (q, a.차, a.하한, a.상한, c1, f.차, b.차, c2, MIN_SIZE, c3, same, len(Y), MIN_YEARS, c4, "후보" if (c1 and c2 and c3 and c4) else "못 가름"))


if __name__ == "__main__":
    main()
