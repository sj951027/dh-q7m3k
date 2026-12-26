# -*- coding: utf-8 -*-
"""이슈 #12 돈 잣대(lv_b·v30) — 동결 파일을 건드리지 않고 보충표를 합친 값을 병기하는 대안(patch12b 대신 쓴다 · patch12a 없이도 돈다).

  DQ_ROOT=저장소 python -X utf8 ops_with_extra.py [--start YYYYMMDD] [--end YYYYMMDD] [--out 폴더]
동결 모듈(research/shadow_ops_portfolio.py)을 그대로 불러 이 프로세스 안에서만 시세 읽기를 '본 표 + 보충표'로 바꿔 끼운다. 같은 계산을 두 번(본 표만 / 합침) 돌려 나란히 적는다.
읽기 전용 · 산출물은 --out(기본 임시 폴더). 판정 창(진입일 ≥ 20260917)은 자료가 2027-05-31 까지 쌓이기 전에는 계산하지 않는다(미리 보지 않기)."""
import argparse, contextlib, importlib.util, io, os, re, sqlite3, sys, tempfile
from pathlib import Path
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(os.environ.get("DQ_ROOT") or Path(__file__).resolve().parents[2]).resolve(); sys.path.insert(0, str(ROOT))
WINDOW, OPEN_AT = "20260917", "20270531"
ap = argparse.ArgumentParser(); ap.add_argument("--start"); ap.add_argument("--end", default="20260916"); ap.add_argument("--out")
a = ap.parse_args()
for k, v in (("--start", a.start), ("--end", a.end)):          # 빈 값·다른 꼴은 막는다 — 동결 모듈은 end 가 비면 끝을 자르지 않아 판정 창까지 계산한다
    if v is not None and not re.fullmatch("[0-9]{8}", v): raise SystemExit(f"{k} 는 YYYYMMDD 여덟 자리로 — 받은 값 {v!r}")
with contextlib.redirect_stdout(io.StringIO()):
    spec = importlib.util.spec_from_file_location("sop", ROOT / "research" / "shadow_ops_portfolio.py"); sop = importlib.util.module_from_spec(spec); spec.loader.exec_module(sop)
import extra_ohlcv
lb = sop.lb; close, mkt = lb.load_ohlcv()
if a.end >= WINDOW and close.index[-1] < OPEN_AT:
    raise SystemExit(f"판정 창(진입일 ≥ {WINDOW})은 자료가 {OPEN_AT} 까지 쌓인 뒤에만 계산한다 — 지금 {close.index[-1]}. --end 20260916 이하로.")
ex = extra_ohlcv.load_extra_close(lb.OHLCV_DB, exclude=set(close.columns))
if ex.empty: raise SystemExit("보충표를 읽지 못함 — 병기 값을 만들지 않는다")
n_old = int(ex.reindex(close.index).iloc[-1].isna().sum())
if n_old: print(f"{'⚠ 보충표 낡음' if ex.index[-1] < close.index[-1] else '· 보충표'}: {close.index[-1]} 시세가 없는 종목 {n_old}/{ex.shape[1]} (보충표 마지막 날짜 {ex.index[-1]})")
con = sqlite3.connect(f"file:{lb.OHLCV_DB}?mode=ro", uri=True); mk_ex = pd.read_sql(f"SELECT ticker, market FROM {extra_ohlcv.TABLE} GROUP BY ticker", con).set_index("ticker").market; con.close()
both = (close.join(ex.reindex(close.index), how="left"), pd.concat([mkt, mk_ex[mk_ex.index.isin(ex.columns)]]))
out = Path(a.out or tempfile.mkdtemp(prefix="ops_extra_")); res = {}
for name, data in (("본 표만(동결 정본)", (close, mkt)), ("보충표 합침(병기)", both)):
    lb.load_ohlcv = lambda d=data: d
    sop.OUT = out / ("main" if data[0] is close else "extra"); sop.OUT.mkdir(parents=True, exist_ok=True)
    with contextlib.redirect_stdout(io.StringIO()): res[name] = sop.run(a.start, a.end)
print(f"돈 잣대 병기 — 진입 {a.start or '등록일'}~{a.end} · 비용 전 E(%p) · 산출물 {out}")
for name, s in res.items():
    for m, r in s.items(): print(f"  {name:14s} {m:5s} 앵커 {r['n']} · E {r['E']:+.3f} · 양(+) {r['pos']:.0%} · 코호트 {r['cohorts']}")
