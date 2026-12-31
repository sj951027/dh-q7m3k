# -*- coding: utf-8 -*-
"""이슈 #15 ③ 실측 2 — 고치기 전·뒤 값. **수익 날짜 20260916 까지만** (그 뒤는 v30·lv_b 돈 잣대 창 — SQL 에서 자르므로 읽지도 않는다).
이 스크립트의 셈과 DQ_ROOT 의 build_alpha_beta.main() 을 같은 날짜로 자른 임시 DB·임시 docs 에서 돌린 결과가 같은지도 본다(그 콘솔 출력은 버린다).
실행: python -X utf8 research/issue8_15_audit_20261231/c15c_values.py > .../c15c_values.txt"""
import contextlib, io, json, os, shutil, sqlite3, sys, tempfile
from pathlib import Path
import numpy as np, pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(os.environ.get("DQ_ROOT") or Path(__file__).resolve().parents[2]).resolve()
sys.path.insert(0, str(ROOT))
import build_alpha_beta as ab

CUT = "20260916"
ro = lambda p: sqlite3.connect(f"file:{p}?mode=ro", uri=True)
hc, oc = ro(ROOT / "history.db"), ro(ab.OHLCV)
px = pd.read_sql("SELECT ticker,date,close,volume,change_pct FROM daily_ohlcv WHERE date>='20260501' AND date<=?", oc, params=(CUT,))
px["ticker"] = px.ticker.astype(str)
W = {c: px.pivot_table(index="date", columns="ticker", values=c, aggfunc="last") for c in ("close", "volume", "change_pct")}
R = W["change_pct"].reindex(sorted(px.date.unique())); dts = list(R.index); didx = {d: i for i, d in enumerate(dts)}
assert dts[-1] == CUT
amt = (W["close"] * W["volume"]).rolling(20, min_periods=10).mean() / 1e8
S = {n: pd.read_sql(f"SELECT run_id,ticker,model_id,{c} FROM {t} WHERE model_id=? AND run_id>=? AND run_id<=?", hc, params=(n, reg, CUT)).astype({"ticker": str, "run_id": str})
     for n, t, c, reg in ab.MODELS}


def bench(lag):
    """날짜 d 의 시장 수익. 구성은 d 보다 lag 거래일 앞의 거래대금(지금 코드 = 1)."""
    return pd.Series({dts[i]: R.iloc[i][amt.columns[amt.iloc[i - lag] >= 5].intersection(R.columns)].mean() for i in range(lag, len(dts))})


def rets(name, col, lag):
    out = {}
    for r, g in S[name].groupby("run_id"):
        i = didx.get(r, len(dts)) + lag
        if i < len(dts):
            out[dts[i]] = R.iloc[i][[t for t in g.nlargest(ab.TOPN, col).ticker if t in R.columns]].mean()
    return pd.Series(out).sort_index()


def fit(r, b):
    r, b = r[-ab.WINDOW:], b.reindex(r.index)[-ab.WINDOW:]
    be = np.cov(r, b, ddof=1)[0, 1] / np.var(b, ddof=1); al = r.mean() - be * b.mean()
    t = al / ((r - al - be * b).std(ddof=2) / np.sqrt(len(r))); c, bc = ((1 + x).prod() * 100 - 100 for x in (r, b))
    return dict(n=len(r), beta=be, alpha=al * 100, t=t, cum=c, bench=bc, luck=be * bc, pick=c - be * bc)


B1, B2 = bench(1), bench(2)
print(f"수익 날짜 {CUT} 까지 · 최근 {ab.WINDOW}일 창 · 비용 0 · 신뢰구간 없음(관측값) — 이슈 글의 숫자는 창이 달라 비교하지 않는다")
print("| 모델 | 규칙 | n | β | α %/일 | t | 누적 % | 시장 % | 장 덕 %p | 선택 덕 %p |\n|---|---|---|---|---|---|---|---|---|---|")
res = {}
for name, tb, col, reg in ab.MODELS:
    for lag, lab in ((1, "전"), (2, "후")):
        f = res[name, lag] = fit(rets(name, col, lag), B1)
        print(f"| {name} | {lab} | {f['n']} | {f['beta']:.3f} | {f['alpha']:+.3f} | {f['t']:+.2f} | {f['cum']:+.1f} | {f['bench']:+.1f} | {f['luck']:+.1f} | {f['pick']:+.1f} |")
print("\n벤치마크 구성 기준일을 신호일(t)로 하루 더 당기면(고치지 않은 안):")
d = (B1 - B2).dropna()
print(f"  시장 수익 차이 평균 절댓값 {d.abs().mean() * 100:.4f}%p · 최대 {d.abs().max() * 100:.3f}%p (n={len(d)}일)")
for name, tb, col, reg in ab.MODELS:
    f, g = res[name, 2], fit(rets(name, col, 2), B2)
    print(f"  {name}: α {f['alpha']:+.3f} → {g['alpha']:+.3f} · β {f['beta']:.3f} → {g['beta']:.3f}")

T = Path(tempfile.mkdtemp(prefix="ab15c_v_"))
try:
    (T / "docs").mkdir()
    o = sqlite3.connect(T / "o.db"); px.to_sql("daily_ohlcv", o, index=False); o.commit(); o.close()
    h = sqlite3.connect(T / "history.db")
    for n, t, c, _ in ab.MODELS:
        S[n].to_sql(t, h, index=False)
    h.commit(); h.close()
    ab.HERE, ab.OHLCV = T, T / "o.db"
    with contextlib.redirect_stdout(io.StringIO()):
        ab.main()
    j = json.loads((T / "docs" / "alpha_beta.json").read_text(encoding="utf-8"))
    same = {lag: all(j["models"][n]["n"] == res[n, lag]["n"] and j["models"][n]["beta"] == round(res[n, lag]["beta"], 3) and j["models"][n]["alpha_d_pct"] == round(res[n, lag]["alpha"], 3)
                     and j["models"][n]["cum_pct"] == round(res[n, lag]["cum"], 1) and abs(j["models"][n]["alpha_t"] - res[n, lag]["t"]) < 0.02 for n, *_ in ab.MODELS) for lag in (1, 2)}
    print(f"\nDQ_ROOT 코드의 main()(같은 날짜로 자른 임시 DB) = 위 표의 '전' {same[1]} · '후' {same[2]}")
finally:
    shutil.rmtree(T, ignore_errors=True)
