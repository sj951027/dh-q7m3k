# -*- coding: utf-8 -*-
"""천장 계산의 '모형 상위 10'이 진짜인지 따져 보기 (2026-12-07 — 첫 결과를 본 뒤 정한 점검, 통과 기준은 메모 §0 그대로).
입력: 환경변수 THREE_GOALS_PRED 의 예측 pickle(ceiling.py 가 만든 것). 읽기 전용."""
import os, sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import tenyr
tenyr.reset_rng()
T = pd.read_pickle(os.environ["THREE_GOALS_PRED"])
T["amt_eok"] = np.exp(T.amt20) / 1e8; T["price"] = np.exp(T.logp)
T["limit"] = (T.r1.abs() >= 0.25)
pd.set_option("display.width", 250)

def run(sub, col, k=10, label="", extra_cost=0.0, show=True):
    out = []
    for di, g in sub.groupby("di"):
        s = g.nlargest(k, col)
        if len(s) < k:
            continue
        out.append(dict(di=di, month=g.month.iloc[0], year=g.year.iloc[0], cell=g.cell.iloc[0], exc40=s.exc40.mean() * 100 - extra_cost, med40=s.exc40.median() * 100 - extra_cost,
                        win40=s.exc40.clip(upper=1.0).mean() * 100 - extra_cost, exc10=s.exc10.mean() * 100 - extra_cost, y3=s.y3.mean(), base=g.y3.mean(), mn=s.minpath.mean() * 100,
                        volrk=s.vol60_rk.mean(), amt=s.amt_eok.median(), price=s.price.median(), r20rk=s.r20_rk.mean(), up250=s.up250.median(), vsurge=s.vsurge.median(),
                        dead=s.dead.mean(), limit=s.limit.mean(), tk=set(s.tk)))
    o = pd.DataFrame(out)
    if not show:
        return o
    def ci(x, m):
        l, h = tenyr.block_ci(x, m); return f"{np.mean(x):+.2f} [{l:+.2f}, {h:+.2f}]"
    f, b = o[o.year <= 2022], o[o.year >= 2023]
    ov = np.mean([len(a & c) / k for a, c in zip(o.tk[:-1], o.tk[1:])])
    print(f"\n■ {label} — 날 {len(o)}")
    print(f"  40일 초과 평균 {ci(o.exc40, o.month)} · 앞 {ci(f.exc40, f.month)} · 뒤 {ci(b.exc40, b.month)}")
    print(f"  종목 중앙값의 날 평균 {ci(o.med40, o.month)} · +100% 에서 자른 평균 {ci(o.win40, o.month)} · 10일 초과 {ci(o.exc10, o.month)}")
    print(f"  Y3 {o.y3.mean()*100:.1f}% vs 기준율 {o.base.mean()*100:.1f}% ({o.y3.mean()/o.base.mean():.2f}배) · 보유 중 최저 {o.mn.mean():.1f}% · 변동 순위 {o.volrk.mean():.2f} · 20일 수익 순위 {o.r20rk.mean():.2f}")
    print(f"  고른 종목: 거래대금 중앙 {o.amt.median():.1f}억 · 가격 중앙 {o.price.median():,.0f}원 · 52주 저점 대비 중앙 {o.up250.median()*100:+.0f}% · 거래량 5/60 중앙 {o.vsurge.median():.2f} · 보유 중 상폐 {o.dead.mean()*100:.1f}% · 다음날 ±25% {o.limit.mean()*100:.1f}% · 5일 뒤 목록 겹침 {ov*100:.0f}%")
    nb = o.iloc[::8]; print(f"  겹치지 않게 8번째 날마다(n={len(nb)}): {ci(nb.exc40, nb.month)} · 이긴 날 {((o.exc40>0).mean()*100):.0f}%")
    print("  해별:", {int(y): round(v, 1) for y, v in o.groupby("year").exc40.mean().items()})
    return o

ok = T[~T.limit]
for col, nm in (("p_exc", "초과 예측"),):
    run(T, col, label=f"{nm} 상위10 · 전 종목(그대로)")
    for fl in (1, 5, 10, 30):
        run(ok[ok.amt_eok >= fl], col, label=f"{nm} 상위10 · 전 종목 · 거래대금 ≥{fl}억 · 다음날 ±25% 제외")
    run(ok[ok.amt_eok >= 5], col, label=f"{nm} 상위10 · 거래대금 ≥5억 · 비용 1.0%p 더 뺌", extra_cost=1.0)
    run(T[T.stable], col, label=f"{nm} 상위10 · 안정30%(그대로)")
    for fl in (1, 5, 10, 30):
        run(ok[ok.stable & (ok.amt_eok >= fl)], col, label=f"{nm} 상위10 · 안정30% · 거래대금 ≥{fl}억")
    run(ok[ok.stable & (ok.amt_eok >= 5)], col, label=f"{nm} 상위10 · 안정30% · ≥5억 · 비용 1.0%p 더 뺌", extra_cost=1.0)
    run(ok[ok.stable & (ok.amt_eok >= 5)], col, k=30, label=f"{nm} 상위30 · 안정30% · ≥5억")
    run(ok[ok.stable & (ok.amt_eok >= 5) & (ok.cell != 'A')], col, label=f"{nm} 상위10 · 안정30% · ≥5억 · A칸 밖 날만")
run(ok[ok.stable & (ok.amt_eok >= 5)], "p_y3", label="Y3 예측 상위10 · 안정30% · ≥5억")

# 예측 10분위별 실제(전 종목 · 안정30%)
for nm, sub in (("전 종목", T), ("안정30%", T[T.stable]), ("안정30% · ≥5억", ok[ok.stable & (ok.amt_eok >= 5)])):
    sub = sub.copy(); sub["dec"] = sub.groupby("di").p_exc.transform(lambda x: np.ceil(x.rank(pct=True) * 10))
    g = sub.groupby("dec").agg(exc40=("exc40", "mean"), exc10=("exc10", "mean"), y3=("y3", "mean"), mn=("minpath", "mean"), vol=("vol60_rk", "mean"), amt=("amt_eok", "median")) * [100, 100, 100, 100, 1, 1]
    print(f"\n■ 예측 10분위별 실제 — {nm}\n", g.round(2).to_string())
