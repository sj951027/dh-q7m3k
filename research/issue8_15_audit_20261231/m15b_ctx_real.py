# -*- coding: utf-8 -*-
"""고친 verdict_core.Ctx 를 실제 시세에 대 본다 — **개수만**(수익은 표본에 드는지만 보고 값은 안 찍는다. 읽기 전용).
  ① official 을 안 주면 하루 등락 표가 고치기 전과 끝자리까지 같은가  ② 켰을 때 되살아난 칸 수가 m15b_pairs.csv(다른 길로 센 것)와 같은가
  ③ 같은 --asof 로 나중에 다시 돌리면(그 뒤 확정된 공식 종가를 알 때) 답이 달라지는 칸이 있나
실행: DQ_ROOT = patch15b2 를 붙인 저장소, 먼저 m15b_recount.py · 산출 m15b_ctx_real.txt"""
import os, sqlite3, sys
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("DQ_ROOT") or HERE.parents[1]).resolve(); os.chdir(ROOT); sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "research"))
import large_verdict as LV, price_jump as PJ
from lib import fwd_window as fw, verdict_core as vc

lb = vc.lb; out = []


def say(*a):
    out.append(" ".join(map(str, a))); print(out[-1])


full = LV.load_close_with_extra(); base = lb.load_ohlcv()[0]; dates = list(full.index)
con = sqlite3.connect("file:history.db?mode=ro", uri=True); par, dbl, _ = lb.build_gates(con, dates); excl = par | dbl
off = PJ.load_official(lb.OHLCV_DB, full); want = pd.read_csv(HERE / "m15b_pairs.csv").assign(model=lambda d: d.model.str.strip()).set_index(["model", "h"]); bad = 0
CT = {}
for nm, c in (("본표", base), ("대형", full)):
    old, on = vc.Ctx(c, excl), vc.Ctx(c, excl, official=off); CT[nm] = (old, on)
    now = c.pct_change(fill_method=None).abs(); ok = old.chg.equals(now); ch = (on.chg != now) & now.notna(); bad += not ok
    say(f"{nm} {c.shape}: 기본값이 지금 식과 같은 표 = {ok} · 켰을 때 값이 바뀐 칸 {int(ch.sum().sum())} (모두 상한 초과였던 칸 = {bool((now.to_numpy()[ch.to_numpy()] > lb.JUMP_CAP).all())})")


def cells(s, keep, h, ctx):
    old, on = ctx; r = [0, 0, 0, 0]; col = old.close.columns
    for rid, g in s[s.run_id.isin(keep)].groupby("run_id"):
        if not old.closed(rid, h): continue
        t = old.at(rid); a, b = (fw.cell_kinds(old.close, c, t, h, lb.ENTRY_LAG, lb.JUMP_CAP, g.ticker) for c in (old.chg, on.chg)); tk = [z for z in g.ticker if z in col]
        r[0] += int(((a == fw.USED) | (a == fw.OVER_CAP) | (a == fw.NO_CHG)).sum()); r[1] += int((a == fw.OVER_CAP).sum()); r[2] += int(((a == fw.OVER_CAP) & (b == fw.USED)).sum())
        r[3] += int(on.fwd(t, h)[tk].notna().sum() - old.fwd(t, h)[tk].notna().sum())        # 표본이 는 수(값은 안 본다)
    return r


JOBS = [("v30", "v3_scores", "final_score_v3", "v30", None, None), ("lv_b", "lowvol_scores", "lowvol_score", "lv_b", None, None), ("lv_e 1차 창(9/01~11/03)", "lowvol_scores", "lowvol_score", "lv_e", None, "20261103"),
        ("v32a", "v3_scores", "final_score_v3", "v32a", None, None), ("lv_e 2차 창(11/04~ · 건수만)", "lowvol_scores", "lowvol_score", "lv_e", "20261104", None)]
work = []
for lab, tb, sc, mid, a, b in JOBS:
    s = pd.read_sql(f"SELECT run_id, market, ticker, {sc} score FROM {tb} WHERE model_id=?", con, params=(mid,)).dropna(subset=["score"]); s["run_id"] = s.run_id.astype(str); s["ticker"] = s.ticker.astype(str).str.zfill(6)
    work.append((lab, 20, s, {r for r in vc.valid_anchors(s, CT["본표"][0], a or lb.REG_DATE.get(mid)) if not b or r <= b}, "본표"))
s = LV.ls_t1_scores(con); s["run_id"] = s.run_id.astype(str); k = vc.valid_anchors(s, CT["대형"][0], lb.REG_DATE["ls_t1"]); w = vc.weekly_first(k, CT["대형"][0])
work += [(f"ls_t1 {n}(건수만)", h, s, r, "대형") for h in (20, 60) for n, r in (("일간", k), ("주간", w))]
for lab, h, s, keep, nm in work:
    r = cells(s, keep, h, CT[nm]); e = want.loc[(lab, h)]; same = r[:3] == [e["전체 쌍"], e["32%로 빠진 쌍"], e["되살아날 쌍"]] and r[3] == r[2]; bad += not same
    say(f"  {lab} h{h}: 쌍 {r[0]:,} · 빠짐 {r[1]} · 되살아남 {r[2]} · 표본이 는 수 {r[3]} · m15b_pairs 와 {'같음' if same else '★ 다름 ' + str(e.to_dict())}")

say("③ 같은 --asof 로 그날 밤에 돌린 것과 나중에 다시 돌린 것의 차(9/14~ 상한 초과 칸)")
C, O, now = full.to_numpy(float), off.to_numpy(float), CT["대형"][0].chg.to_numpy(); n = {}
for i, j in zip(*np.where(now > lb.JUMP_CAP)):
    if dates[i] < "20260914": continue
    for k in range(0, 7):
        e = i + k
        if e + 1 >= len(dates): continue
        o1 = O[:e + 1, j].copy(); o1[e] = np.nan; p, q = PJ.is_within_limit_day(C[:e + 1, j], o1, i), PJ.is_within_limit_day(C[:e + 1, j], O[:e + 1, j], i); z = n.setdefault(k, [0, 0]); z[0] += 1; z[1] += int(p != q)
say("  자료 끝날 = 사건 +k 거래일 → [칸, 답이 다른 칸]:", n)
say("모두 맞음" if not bad else f"★ 어긋남 {bad}"); (HERE / "m15b_ctx_real.txt").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n"); sys.exit(1 if bad else 0)
