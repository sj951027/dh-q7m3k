# -*- coding: utf-8 -*-
"""이슈 #15 ③ 실측 1 — 알파/베타 관측표가 매수 전 하루를 센 건수(건수만 · 수익률은 읽지도 계산하지도 않는다).
시세 표에서는 날짜와 '등락 값이 있는지'만 읽는다. 9/17 뒤의 '달라지는 날'은 두 규칙이 그날 쓰는 바구니가 다른지로 센다.
실행: python -X utf8 research/issue8_15_audit_20261231/c15c_counts.py > .../c15c_counts.txt   (DQ_ROOT 로 저장소 지정)"""
import os, sqlite3, subprocess, sys
from pathlib import Path
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(os.environ.get("DQ_ROOT") or Path(__file__).resolve().parents[2]).resolve()
sys.path.insert(0, str(ROOT))
import build_alpha_beta as ab, leaderboard as lb

CUT = "20260916"
ro = lambda p: sqlite3.connect(f"file:{p}?mode=ro", uri=True)
hc, oc = ro(ROOT / "history.db"), ro(ab.OHLCV)
has = pd.read_sql("SELECT ticker,date FROM daily_ohlcv WHERE date>='20260501' AND change_pct IS NOT NULL", oc)
main_t = {str(r[0]) for r in oc.execute("SELECT DISTINCT ticker FROM daily_ohlcv WHERE date>='20260501'")}
extra_t = {str(r[0]) for r in oc.execute("SELECT DISTINCT ticker FROM daily_ohlcv_extra WHERE date>='20260501'")}
dts = [r[0] for r in oc.execute("SELECT DISTINCT date FROM daily_ohlcv WHERE date>='20260501' ORDER BY 1")]
didx, N = {d: i for i, d in enumerate(dts)}, len(dts)
ok = set(zip(has.ticker.astype(str), has.date))
partial, dbl, _ = lb.build_gates(hc, dts)
print(f"시세 달력 {dts[0]}~{dts[-1]} {N}거래일 · 부분 run {sorted(partial)} · 이중 run {sorted(dbl)}\n")

for name, tb, col, reg in ab.MODELS:
    S = pd.read_sql(f"SELECT run_id,ticker,{col} s,frozen_at f FROM {tb} WHERE model_id=? AND run_id>=?", hc, params=(name, reg))
    S["ticker"] = S.ticker.astype(str); S["run_id"] = S.run_id.astype(str)
    runs = sorted(S.run_id.unique()); off = [r for r in runs if r not in didx]; use = [r for r in runs if r in didx]
    top = {r: list(g.nlargest(ab.TOPN, "s").ticker) for r, g in S.groupby("run_id")}
    bas = {r: [t for t in top[r] if t in main_t] for r in use}
    obs = {lag: {dts[didx[r] + lag]: r for r in use if didx[r] + lag < N and bas[r]} for lag in (1, 2)}   # 수익일 → 신호 run
    print(f"■ {name} (등록 {reg})")
    print(f"  run {len(runs)}개 · 비거래일 run_id {off} (건너뜀) · 등록 뒤 거래일인데 run 이 없는 날 {[d for d in dts if use[0] <= d <= use[-1] and d not in top]}")
    print(f"  지금 관측 {len(obs[1])}일 → 그 가운데 아직 안 산 하루(t→t+1)를 쓴 날 {sum(didx[d] == didx[r] + 1 for d, r in obs[1].items())}일 · 고치면 {len(obs[2])}일")
    for lab, f in ((f"수익일 ~{CUT}", lambda d: d <= CUT), (f"수익일 {CUT} 뒤(건수만)", lambda d: d > CUT)):
        a, b = {d for d in obs[1] if f(d)}, {d for d in obs[2] if f(d)}
        diff = sum(set(bas[obs[1][d]]) != set(bas[obs[2][d]]) for d in a & b)
        print(f"    {lab}: 전 {len(a)}일 · 후 {len(b)}일 · 둘 다 있는 {len(a & b)}일 중 바구니가 다른 날 {diff} · 전에만 {sorted(a - b)} · 후에만 {sorted(b - a)}")
    ds = sorted(obs[1]); w = ds[-40:]
    ov = [len(set(bas[obs[1][d]]) & set(bas[obs[2][d]])) for d in ds if d in obs[2]]
    print(f"  화면 창(최근 40일): 옛 규칙 40일 중 {sum(didx[d] == didx[obs[1][d]] + 1 for d in w)}일이 안 산 하루 · history 줄 {min(60, len(obs[1]) - 14)} → {min(60, len(obs[2]) - 14)} · 하루 사이 겹치는 종목 평균 {sum(ov) / len(ov):.1f}/20")
    bad = [r for r in use if r in partial | dbl]
    f = pd.to_datetime(S.f, errors="coerce", utc=True).dt.tz_convert("Asia/Seoul").groupby(S.run_id).max()
    late = [r for r in use if didx[r] + 1 < N and f[r].strftime("%Y%m%d%H%M") > dts[didx[r] + 1] + "1530"]
    print(f"  판정 표에서는 빼는 부분·이중 run 을 쓴 것 {bad} · 점수를 굳힌 시각이 사는 날(t+1) 15:30 뒤인 run {len(late)}개(첫 적재 때 한꺼번에 굳힌 것 포함) {late}")
    for lab, rs in (("전체", use), ("최근 20 run", use[-20:])):
        miss = [(r, t) for r in rs for t in top[r] if t not in main_t]
        nan = lambda lag: sum((t, dts[didx[r] + lag]) not in ok for r in rs if didx[r] + lag < N for t in bas[r])
        print(f"  [{lab}] 상위 20 칸 {sum(len(top[r]) for r in rs)} · 본 표에 없어 조용히 빠진 칸 {len(miss)}(종목 {len({t for _, t in miss})}개 · 보충표에 있는 칸 {sum(t in extra_t for _, t in miss)})"
              f" · 빠진 칸이 있는 run {len({r for r, _ in miss})}/{len(rs)} · 본 표에 있는데 그날 값이 비어 빠진 칸 전 {nan(1)} · 후 {nan(2)}")
    print()

r = subprocess.run(["git", "log", "--format=%ad", "--date=format:%Y%m%d", "--", "docs/alpha_beta.json"], cwd=ROOT, capture_output=True, text=True)
d = r.stdout.split()
print(f"발행된 화면(docs/alpha_beta.json 이 바뀐 커밋 수 · 내용은 안 봄): {len(d)}번 · {len(set(d))}날 · {min(d)}~{max(d)}" if d else "발행 수: git 이력 없음")
