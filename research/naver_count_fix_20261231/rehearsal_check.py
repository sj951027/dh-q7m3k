# -*- coding: utf-8 -*-
"""DB 사본에서 수집 두 단계(universe_ohlcv.py · extra_ohlcv.py)를 돌린 뒤 운영 DB 와 견준다 + 스크리너 폴백 종목이 받아지는지 본다.

새 거래일이 없는 날(12/31 휴장)에 돌렸으므로 받은 때 칸을 뺀 모든 칸이 운영 DB 와 같아야 한다. 운영 DB 는 읽기 전용. 값은 찍지 않는다.
사용: python -X utf8 rehearsal_check.py <사본 자료 폴더> <패치를 붙인 코드 폴더> <안 붙인 코드 폴더>
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIVE, COPY = ROOT.parent / "dh-q7m3k-data" / "ohlcv.db", Path(sys.argv[1]) / "ohlcv.db"
con = sqlite3.connect(f"{COPY.resolve().as_uri()}?mode=ro", uri=True)
con.execute(f"ATTACH DATABASE '{LIVE.resolve().as_uri()}?mode=ro' AS live")
cols = "ticker,date,open,high,low,close,volume,change_pct,shares,is_suspended,market"
for t in ("daily_ohlcv", "daily_ohlcv_extra"):
    a, b = (con.execute(f"SELECT COUNT(*) FROM {s}.{t}").fetchone()[0] for s in ("main", "live"))
    new = con.execute(f"SELECT COUNT(*), COUNT(DISTINCT ticker) FROM main.{t} WHERE fetched_at > (SELECT MAX(fetched_at) FROM live.{t})").fetchone()
    d = [con.execute(f"SELECT COUNT(*) FROM (SELECT {cols} FROM {x}.{t} WHERE date>='20261201' EXCEPT SELECT {cols} FROM {y}.{t} WHERE date>='20261201')").fetchone()[0] for x, y in (("main", "live"), ("live", "main"))]
    print(f"{t}: 행 {a:,} / 운영 {b:,} · 이번에 다시 쓴 행 {new[0]:,}({new[1]}종목) · 12월 행에서 칸이 다른 행 {d[0]} / {d[1]}")
    if any(d):
        for c in cols.split(",")[2:]:
            n = con.execute(f"SELECT COUNT(*) FROM main.{t} m JOIN live.{t} l USING(ticker,date) WHERE m.date>='20261201' AND m.{c} IS NOT l.{c}").fetchone()[0]
            if n:
                print(f"   {c}: {n}")
# 스크리너 폴백: 마지막 run 의 stage1 종목 가운데 본 표에 50행이 안 되는 것 — 종목 이름·점수는 안 찍는다
h = sqlite3.connect(f"{(ROOT / 'history.db').resolve().as_uri()}?mode=ro", uri=True)
run = h.execute("SELECT MAX(run_id) FROM stage1_oversold").fetchone()[0]
have = {t for t, n in con.execute("SELECT ticker, COUNT(*) FROM main.daily_ohlcv WHERE is_suspended=0 AND date>='20251231' GROUP BY 1") if n >= 50}
ts = sorted({str(t).zfill(6) for (t,) in h.execute("SELECT ticker FROM stage1_oversold WHERE run_id=?", (run,))} - have)
CODE = r"""
import sys, io, contextlib
sys.path.insert(0, sys.argv[1]); ts = sys.argv[2].split(",")
with contextlib.redirect_stdout(io.StringIO()):
    import screener_fdr_v2_6 as S
    r = []
    for t in ts:
        try: d = S._get_prices(t, "2025-12-31", "2026-12-31"); r.append(0 if d is None else len(d))
        except Exception: r.append(-1)
print(f"종목 {len(r)} · 50행 이상 받음 {sum(x >= 50 for x in r)} · 빈 응답 {sum(x == 0 for x in r)} · 오류 {sum(x < 0 for x in r)}")
"""
for name, folder in (("패치 붙임", sys.argv[2]), ("안 붙임", sys.argv[3])):
    n = ts if name == "패치 붙임" else ts[:10]           # 안 붙인 쪽은 막힌 요청이라 열 개만
    p = subprocess.run([sys.executable, "-X", "utf8", "-c", CODE, folder, ",".join(n)], cwd=folder, env={**os.environ, "OHLCV_DB": str(COPY)}, capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(f"스크리너 폴백({run} stage1) {name}: {p.stdout.strip() or p.stderr[-300:]}")
