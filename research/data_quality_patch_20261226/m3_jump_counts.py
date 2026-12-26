# -*- coding: utf-8 -*-
"""이슈 #15 ② 실측 — 하루 등락 상한 32% 가 뺀 칸·쌍의 **개수만**(수익·순위 상관·방향은 계산하지도 찍지도 않는다. 읽기 전용).
  ① 시세 칸: 32% 를 넘은 (날짜×종목)을 공식 종가로 갈라 본다(시장 전체 — 9/15 이후는 상승/하락 개수도: 이슈·감사 숫자 대조용)
  ② 판정식 표본: (앵커×채점 종목) 쌍 가운데 상한으로 빠진 쌍과, price_jump 규칙이면 되살아날 쌍 — 모델별
실행: python -X utf8 m3_jump_counts.py    DQ_ROOT = patch15b(price_jump.py)를 적용한 저장소 사본
산출: 화면 + m3_cells.csv(9/14 이후 본표 칸 — 9/17 이후는 등락 값을 지우고, 대형 보충표에만 있는 종목은 개수만) · m3_pairs.csv(모델별 쌍 수)
"""
import os, sys, sqlite3
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("DQ_ROOT") or HERE.parents[1])
os.chdir(ROOT); sys.path.insert(0, str(ROOT))
import leaderboard as L, large_verdict as LV, price_jump as PJ

base, _ = L.load_ohlcv(); close = LV.load_close_with_extra(); dates = list(close.index); N = len(dates); didx = {d: i for i, d in enumerate(dates)}
off = PJ.load_official(L.OHLCV_DB, close)
chg = PJ.daily_change(close); new = PJ.daily_change(close, off)
over = chg.to_numpy() > L.JUMP_CAP; still = new.to_numpy() > L.JUMP_CAP
print("시세", close.shape, dates[0], "~", dates[-1], "· 공식 종가 확정 행", int(off.notna().sum().sum()), off.dropna(how="all").index.min(), "~", off.dropna(how="all").index.max())
print("기본값(official 없음)은 지금 식과 같은 값:", chg.equals(close.pct_change(fill_method=None).abs()), "· 새로 빠지는 칸:", int((still & ~over).sum()), "· 상한 안쪽 칸 값이 바뀐 수:", int(((new.to_numpy() != chg.to_numpy()) & np.isfinite(chg.to_numpy()) & ~over).sum()))

# ── ① 칸
C, O = close.to_numpy(float), off.to_numpy(float); rows = []
for i, j in zip(*np.where(over)):
    oc = O[i, j] / O[i - 1, j] - 1
    q = C[:, j] / O[:, j]
    b, a = PJ._level(q[max(0, i - 5):i]), PJ._level(q[i:i + 5])
    kind = "공식 종가 없음" if not np.isfinite(oc) else "공식도 ±30.5% 밖(정리매매·병합 등)" if abs(oc) > PJ.OFFICIAL_LIMIT else "되살림(공식은 제한폭 안)" if not still[i, j] else \
        "앞뒤 확정 비율이 모자람" if not (np.isfinite(a) and np.isfinite(b)) else "진짜 단절 의심(비율 수준 이동)" if abs(a / b - 1) > 0.15 else "애프터마켓에서 크게 튐"
    rows.append((dates[i], close.columns[j], close.columns[j] in base.columns, C[i, j] / C[i - 1, j] - 1, oc, a / b, q[i - 1] / b, q[i] / a, kind))
D = pd.DataFrame(rows, columns=["date", "ticker", "본표", "db변화", "공식변화", "수준이동", "전날튐", "그날튐", "kind"])
P_ = [("20230101", "20260427", "공식 종가가 없던 때"), ("20260428", "20260911", "공식 종가 있음 · DB 도 정규장 종가"), ("20260914", dates[-1], "애프터마켓 종가")]
print("\n== ① 32% 를 넘은 칸(본표)")
for a, b, lab in P_:
    x = D[D["본표"] & (D.date >= a) & (D.date <= b)]; print(f"  {a}~{b} {lab}: {len(x)}칸 ·", x.kind.value_counts().to_dict())
x = D[D["본표"] & (D.date >= "20260915")]; up = x["db변화"] > 0; ok = x["공식변화"].abs() <= PJ.OFFICIAL_LIMIT
print(f"  9/15~: {len(x)}칸(상승 {int(up.sum())} · 하락 {int((~up).sum())}) · 공식 ±30.5% 안 {int(ok.sum())}(상승 {int((ok & up).sum())}) · 12/22 까지 상승 {int((up & (x.date <= '20261222')).sum())} 중 공식 안 {int((ok & up & (x.date <= '20261222')).sum())}")
print("  보충표(대형 전용)만의 칸 9/14~:", len(D[~D["본표"] & (D.date >= "20260914")]))
x = D[D["본표"] & (D.date >= "20260914")].drop(columns="본표").round(4); x.loc[x.date >= "20260917", ["db변화", "공식변화"]] = np.nan   # 판정 창과 겹치는 날의 종목별 등락은 남기지 않는다
x.to_csv(HERE / "m3_cells.csv", index=False, encoding="utf-8-sig")
r = D[D.kind.str.startswith("되살림")]; rb = r[r["본표"]]; print("  되살린 칸(본표)", len(rb), "= 공식 변화 29% 이상", int((rb["공식변화"].abs() >= .29).sum()), "+ 29% 미만", int((rb["공식변화"].abs() < .29).sum()))
print("  되살린 칸의 최댓값: 공식 변화", round(r["공식변화"].abs().max(), 4), "· 수준 이동", round((r["수준이동"] - 1).abs().max(), 4), "· 이틀의 튐", round((r[["전날튐", "그날튐"]] - 1).abs().max().max(), 4))
z = D[D["본표"] & (D["공식변화"].abs() <= PJ.OFFICIAL_LIMIT)].drop(columns=["본표", "db변화", "공식변화"]); print("  공식은 제한폭 안인데 안 되살린 칸(본표 · 등락 값은 안 찍음):\n", z[~z.kind.str.startswith("되살림")].round(3).to_string(index=False))
sv = (PJ.OFFICIAL_LIMIT, PJ.LEVEL_TOL, PJ.SPIKE_TOL)
def n_res(): return int((over & ~(PJ.daily_change(close, off).to_numpy() > L.JUMP_CAP)).sum())
for nm, vals in (("OFFICIAL_LIMIT", (.3, .3001, .305, .31)), ("LEVEL_TOL", (.02, .035, .05, .08, .15)), ("SPIKE_TOL", (.05, .08, .12, .2))):
    out = []
    for v in vals:
        setattr(PJ, nm, v); out.append((v, n_res()))
    PJ.OFFICIAL_LIMIT, PJ.LEVEL_TOL, PJ.SPIKE_TOL = sv
    print("  문턱 민감도", nm, out)
# 평소 비율이 얼마나 흔들리나(9/14~ · 상한에 안 걸린 칸): 문턱의 근거
q = (close / off).loc["20260914":]; bf = q.rolling(5, min_periods=2).median().shift(1); af = q[::-1].rolling(5, min_periods=2).median()[::-1]
s = (af / bf - 1).abs().stack(); w = (q / af - 1).abs().stack()
print("  평소 칸의 수준 이동 분위 99·99.9·99.99%:", s.quantile([.99, .999, .9999]).round(4).tolist(), "· 하루 튐 99·99.9%:", w.quantile([.99, .999]).round(4).tolist(), "· n", len(s))

# ── ② 쌍
con = sqlite3.connect("file:history.db?mode=ro", uri=True)
partial, dbl, _ = L.build_gates(con, dates); excl = partial | dbl
co, cs = np.vstack([np.zeros(over.shape[1], int), over.cumsum(0)]), np.vstack([np.zeros(over.shape[1], int), still.cumsum(0)])
has = np.vstack([np.zeros(over.shape[1], int), np.isfinite(chg.to_numpy()).cumsum(0)]); col = {t: j for j, t in enumerate(close.columns)}


def load(tb, sc, mid):
    s = pd.read_sql(f"SELECT run_id, market, ticker, {sc} score FROM {tb} WHERE model_id=?", con, params=(mid,))
    s["run_id"] = s.run_id.astype(str); s["ticker"] = s.ticker.astype(str).str.zfill(6); return s.dropna(subset=["score"])


def count(s, keep, h, tradable):
    n = dict(anchors=0, pairs=0, over=0, revive=0, nochg=0, cells=set(), anch_hit=0)
    for rid, g in s[s.run_id.isin(keep)].groupby("run_id"):
        t = L.anchor(rid, didx)
        if t is None or t + L.ENTRY_LAG + h >= N: continue
        e, x = t + L.ENTRY_LAG, t + L.ENTRY_LAG + h; js = np.array([col[k] for k in g.ticker if k in col and k in tradable])
        js = js[np.isfinite(C[e, js]) & np.isfinite(C[x, js])]
        bad = co[x + 1, js] - co[e + 1, js] > 0; left = cs[x + 1, js] - cs[e + 1, js] > 0
        n["anchors"] += 1; n["pairs"] += len(js); n["over"] += int(bad.sum()); n["revive"] += int((bad & ~left).sum()); n["anch_hit"] += int(bad.any())
        n["nochg"] += int((has[x + 1, js] - has[e + 1, js] == 0).sum()); n["cells"] |= set(js[bad & ~left])
    n["revive_tickers"] = len(n.pop("cells")); return n


J = [("v30", "v3_scores", "final_score_v3", "v30", None, None), ("lv_b", "lowvol_scores", "lowvol_score", "lv_b", None, None), ("lv_e 1차 창(9/01~11/03)", "lowvol_scores", "lowvol_score", "lv_e", None, "20261103"),
     ("v32a", "v3_scores", "final_score_v3", "v32a", None, None), ("lv_e 2차 창(11/04~ · 건수만)", "lowvol_scores", "lowvol_score", "lv_e", "20261104", None)]
R = []; tb0 = set(base.columns)
for lab, tb, sc, mid, a, b in J:
    s = load(tb, sc, mid); keep = L.dedupe_by_anchor(s, didx, excl, reg=a or L.REG_DATE.get(mid)); keep = {r for r in keep if not b or r <= b}
    R.append(dict(model=lab, h=20, **count(s, keep, 20, tb0)))
    k2 = {r for r in keep if r >= "20260810"}
    if mid == "v30": R.append(dict(model="  └ v30 8/10~", h=20, **count(s, k2, 20, tb0)))
s = LV.ls_t1_scores(con); s["run_id"] = s.run_id.astype(str); keep = L.dedupe_by_anchor(s, didx, excl, reg=L.REG_DATE["ls_t1"]); wk = LV.weekly_subset(keep, didx, dates)
for lab, k, h in (("ls_t1 일간(건수만)", keep, 20), ("ls_t1 주간(건수만)", wk, 20), ("ls_t1 일간(건수만)", keep, 60), ("ls_t1 주간(건수만)", wk, 60)):
    R.append(dict(model=lab, h=h, **count(s, k, h, set(close.columns))))
T = pd.DataFrame(R).rename(columns=dict(anchors="앵커", pairs="전체 쌍", over="32%로 빠진 쌍", revive="되살아날 쌍", nochg="변화 못 잼", anch_hit="빠진 쌍이 있는 앵커", revive_tickers="되살아날 종목 수"))
T["빠진 %"] = (T["32%로 빠진 쌍"] / T["전체 쌍"] * 100).round(3); T.to_csv(HERE / "m3_pairs.csv", index=False, encoding="utf-8-sig")
print("\n== ② 표본 쌍(점수 있는 종목 · 사는 날·파는 날 DB 종가 있음)"); print(T.to_string(index=False))
