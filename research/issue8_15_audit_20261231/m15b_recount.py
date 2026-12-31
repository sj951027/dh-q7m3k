# -*- coding: utf-8 -*-
"""이슈 #15 ② 재실측 — 32% 상한이 뺀 칸·쌍의 **개수만**(읽기 전용 · 수익·성적은 계산하지 않는다).
12/26 의 m3_jump_counts.py 를 그대로 불러 돌리고(결과 파일만 이 폴더로 돌린다) 12/26 표와 나란히 놓는다.
덧붙인 것: ③ 최신 며칠의 분류가 뒤에 바뀌는가 — 그날 밤까지만 알 때의 갈래를 하루씩 늘려 가며 다시 잰다.
실행: python -X utf8 m15b_recount.py     DQ_ROOT = 시험할 저장소(없으면 이 파일의 저장소)
산출: m15b_recount.txt · m15b_cells.csv(9/17 이후 등락 값은 지운 채) · m15b_pairs.csv"""
import contextlib, io, os, runpy, sys
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("DQ_ROOT") or HERE.parents[1]).resolve(); os.environ["DQ_ROOT"] = str(ROOT)
OLD = ROOT / "research" / "data_quality_patch_20261226"
out = []


def say(*a):
    out.append(" ".join(map(str, a))); print(out[-1])


# 12/26 스크립트는 결과를 자기 폴더에 쓴다 — 옛 근거를 덮지 않게 저장 자리만 바꾼다
real, buf = pd.DataFrame.to_csv, io.StringIO()
pd.DataFrame.to_csv = lambda self, p, **k: real(self, HERE / Path(p).name.replace("m3_", "m15b_"), **k)
try:
    with contextlib.redirect_stdout(buf):
        g = runpy.run_path(str(OLD / "m3_jump_counts.py"))
finally:
    pd.DataFrame.to_csv = real
say("\n".join(x for x in buf.getvalue().splitlines() if "상승" not in x))      # 오른 칸·내린 칸 수는 싣지 않는다

PJ, D, close, off, dates = g["PJ"], g["D"], g["close"], g["off"], g["dates"]
say("\n== 12/26 표와 나란히(12/26 → 지금)")
a, b = pd.read_csv(OLD / "m3_pairs.csv"), pd.read_csv(HERE / "m15b_pairs.csv")
assert (a.model == b.model).all() and (a.h == b.h).all()
for (_, x), (_, y) in zip(a.iterrows(), b.iterrows()):
    say(f"  {x.model.strip():26s} h{x.h}: " + " · ".join(f"{c} {x[c]:,} → {y[c]:,}" for c in ("앵커", "전체 쌍", "32%로 빠진 쌍", "되살아날 쌍")))
c0 = pd.read_csv(OLD / "m3_cells.csv", dtype=dict(date=str, ticker=str)); c1 = pd.read_csv(HERE / "m15b_cells.csv", dtype=dict(date=str, ticker=str))
m = c0.merge(c1, on=["date", "ticker"], how="outer", suffixes=("_옛", "_새"), indicator=True)
say(f"  9/14~ 본표 칸: {len(c0)} → {len(c1)} · 옛 표에만 있는 칸 {int((m._merge == 'left_only').sum())}")
z = m[(m._merge == "right_only") | ((m._merge == "both") & (m.kind_옛 != m.kind_새))]
say("  새로 생겼거나 갈래가 바뀐 칸:\n" + z[["date", "ticker", "kind_옛", "kind_새"]].fillna("(없음)").to_string(index=False))

say("\n== ③ 그날 밤까지만 알 때의 갈래가 며칠 뒤 바뀌나(9/14~ 본표 칸 · 지금 저장된 값으로 되짚음)")
# k = 사건 뒤 지난 거래일. 공식 종가는 다음 수집 때 확정되므로 자료 끝날 하루 앞까지만 안다.
C, O = close.to_numpy(float), off.to_numpy(float); col = {t: j for j, t in enumerate(close.columns)}; di = {d: i for i, d in enumerate(dates)}
cells = [(di[r.date], col[r.ticker]) for r in D[D["본표"] & (D.date >= "20260914")].itertuples()]
S = {}
for i, j in cells:
    v = []
    for k in range(7):
        e = i + k                                                            # 자료 끝날
        if e >= len(dates): v.append(None); continue
        o = O[:e + 1, j].copy(); o[e:] = np.nan
        v.append(bool(PJ.is_within_limit_day(C[:e + 1, j], o, i)))
    S[(i, j)] = v
for k in range(7):
    w = [v for v in S.values() if v[k] is not None]; n6 = [v for v in S.values() if v[6] is not None]
    say(f"  자료 끝날 = 사건 +{k}거래일: 되살림 {sum(v[k] for v in w)}/{len(w)}칸 · (6일 뒤까지 있는 {len(n6)}칸만) 6일 뒤 답과 다른 칸 {sum(v[k] != v[6] for v in n6)}")
fl = [(dates[i], close.columns[j], v) for (i, j), v in S.items() if any(p is True and q is False for p, q in zip(v, v[1:]))]
say(f"  한 번 되살렸다가 뒤에 다시 빼는 칸: {len(fl)} {fl}")
last = [(dates[i], close.columns[j], D[(D.date == dates[i]) & (D.ticker == close.columns[j])].kind.iloc[0]) for (i, j), v in S.items() if v[6] is None]
say(f"  아직 6일이 안 지난 칸(갈래가 바뀔 수 있음): {len(last)}\n" + "\n".join("    " + " ".join(x) for x in last))
(HERE / "m15b_recount.txt").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
