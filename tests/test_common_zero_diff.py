# -*- coding: utf-8 -*-
"""공용 모듈(research/lib) · 판정 공통 틀 초안이 **옛 스크립트와 끝자리까지 같은가** (실 DB 읽기 전용 · run_tests.py 에는 안 넣음)

  python -X utf8 tests/test_common_zero_diff.py            # 모든 부분(부분마다 따로 프로세스 · 동시에 셋까지)
  python -X utf8 tests/test_common_zero_diff.py --part sv_b # 한 부분만

값은 어디에도 찍지 않는다 — '같음/다름'과 비교한 개수만. 옛 스크립트의 화면 출력은 변수에만 담는다. 파일을 만들지 않는다.
지키는 것: ls_t1 의 점수는 수익과 만나지 않는다(대형 비교는 **난수 점수**로) · lowvol 은 2차 창 시작(20261104) 앞에서 자른 시세로만.
부분: panel(시세판) · events(공시 배정·거르기) · lv_e_w1 · sv_b · v30_w2(2차 창) · px_a · wu · lowvol(8/29) · v32a · large(난수 점수) · large_counts · lv_e_counts(개수만)"""
import argparse
import ast
import contextlib
import dataclasses
import io
import re
import runpy
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO)); sys.path.insert(0, str(REPO / "research")); sys.dont_write_bytecode = True
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import verdict_common_20261226 as VC                                      # noqa: E402
from lib import event_day as ed, fwd_window as fw, ops_panel as op, verdict_core as vc   # noqa: E402

lb, LV = VC.lb, VC.LV
SAFE_LOWVOL = "20261103"                                                  # 이 날 뒤의 lowvol 값은 만들지 않는다
R = []


def same(name, a, b):
    """값을 안 찍고 같은지만. Series 는 색인·값 모두, 나머지는 ==."""
    if isinstance(a, pd.Series) or isinstance(b, pd.Series):
        ok = isinstance(a, pd.Series) and isinstance(b, pd.Series) and list(a.index) == list(b.index) and np.array_equal(a.to_numpy(float), b.to_numpy(float), equal_nan=True)
    elif isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        a, b = np.asarray(a), np.asarray(b); ok = a.shape == b.shape and (np.array_equal(a, b, equal_nan=True) if a.dtype.kind == "f" else np.array_equal(a, b))
    else:
        ok = a == b
    R.append(bool(ok)); print(f"  {'같음' if ok else '★ 다름'}  {name}")


def old_script(name, asof, argv=()):
    """옛 판정 스크립트를 시세를 asof 로 자른 채 그대로 돌리고 (전역 이름, 화면 출력 글)을 돌려준다. 출력은 찍지 않는다."""
    full = lb.load_ohlcv; buf = io.StringIO(); keep = sys.argv

    def cut():
        c, m = full(); return c.loc[:asof], m
    lb.load_ohlcv = cut; sys.argv = [name, *argv]
    try:
        with contextlib.redirect_stdout(buf):
            g = runpy.run_path(str(REPO / "research" / name))
    finally:
        lb.load_ohlcv = full; sys.argv = keep
    return g, buf.getvalue()


def prep(key, asof=None):
    sp = VC.SPECS[key]; D = VC.prepare(VC.load(sp, asof or sp.asof)); same(f"{key}: 자료 끝날 {D['asof']} 에 판정 조건 충족", D["n_ready"] >= sp.goal, True); assert sp.track != "lowvol" or D["asof"] <= SAFE_LOWVOL; return D


def tool_like(g, D, name, key_pair, txt):
    """lv_e·sv_b 꼴의 도구 하나를 통째로: 앵커별 값 · 짝 차이 · 교집합 감도 · 구간 · 주블록 · 보정 · 찍힌 글자."""
    sp = D["spec"]; m, p = sp.model, sp.pair; ser = VC.series(D, "DB"); base, aux = g["base"], g["aux"]
    same("유효 앵커(모델·짝)", (D["valid"], D["pair_rids"]), (set(g["keep_e"]), set(g["keep_b"])))
    for a, b in ((name, m), (key_pair, p)):
        same(f"{b} h20 앵커별 값", ser[(b, 20)]["mkt"], base[a]); same(f"{b} h10 앵커별 값", ser[(b, 10)]["mkt"], aux[(a, 10)])
    same("시세 없는 칸·수익 없는 칸 수", (ser[(m, 20)]["no_table"], ser[(m, 20)]["no_ret"]), (base[name].attrs["dropped"], base[name].attrs["jumped"]))
    r = VC.judge_daily(D, {k: v["mkt"] for k, v in ser.items()}); z = r["main"]
    same("날짜 구간", z["ci"], g["boot_ci"](base[name].values)); same("주블록 구간·주 수", z["wb"], g["week_block_ci"](base[name])); same("재현 h10 구간", r["rep"]["ci"], g["boot_ci"](aux[(name, 10)].values))
    for _, dn in g["DENOM"]:
        a = 0.05 / dn; same(f"보정 구간(분모 {dn}) 날짜·주블록", (z["bonf"][dn], z["wb_bonf"][dn][:2]), (g["boot_ci"](base[name].values, 100 * a / 2, 100 * (1 - a / 2)), g["week_block_ci"](base[name], lo=100 * a / 2, hi=100 * (1 - a / 2))[:2]))
    f = lambda c: f"[{c[0]:+.4f},{c[1]:+.4f}]"
    want = [f"IC {z['mean']:+.4f} (중앙 {z['median']:+.4f} · 양수 {100 * z['pos']:.0f}%)  CI95{f(z['ci'])}  주별양 {100 * z['wpos']:.0f}%({z['nw']}주)"]
    for h in (20, 10):
        q = r["pair"][h]; want.append(f"h{h} 각자 유니버스: n={q['n']}  diff {q['mean']:+.4f}  CI95{f(q['ci'])}  주블록({q['wb'][2]}){f(q['wb'])}  주별양 {100 * q['wpos']:.0f}%  앵커 양 {100 * q['pos']:.0f}%")
    s = D["by"]; t = lambda x: s[x].groupby("run_id").ticker.agg(set); a, b = t(m), t(p); inter = {k: a[k] & b.get(k, set()) for k in D["valid"]}
    for h in (20, 10):
        q = VC.series(D, "DB", None, None, [h], restrict=inter); d = vc.paired(q[(m, h)]["mkt"], q[(p, h)]["mkt"]); want.append(f"h{h} 같은 종목 교집합(감도): n={len(d)}  diff {d.mean():+.4f}  CI95{f(vc.boot_ci(d.values))}")
    w = vc.persistence(s[m], D["valid"]); want.append(f"run 쌍 {w[2]}): 순위 상관 {w[0]:+.3f} · 하루 뒤 같은 종목 비율 {100 * w[1]:.1f}%")
    for h in (20, 10): want.append(f"겹치지 않는 앵커 {len(vc.nonoverlap(ser[(m, h)]['mkt'].index, D['ctx'], h))}개 {vc.nonoverlap(ser[(m, h)]['mkt'].index, D['ctx'], h)}")
    same(f"도구가 찍은 글자(① ② ③ ⑨ — {len(want)}줄)", [x in txt for x in want], [True] * len(want))
    return ser, r


def perm(g, D, name, cap=None):
    """각주 ④ 자리바꿈 — 도구가 남긴 배열(lv_e 평균·짝 차이)과 회차마다 같은가."""
    sp = D["spec"]; e, b = (D["by"][x][D["by"][x].run_id.isin(k)] for x, k in ((sp.model, D["valid"]), (sp.pair, D["pair_rids"])))
    nm = {mk: sorted(set(e[e.market == mk].ticker) | set(b[b.market == mk].ticker)) for mk in ("kospi", "kosdaq")}; pe, pdif = [], []
    for mp in vc.shuffle_maps(nm, g["NPERM"], cap=cap):
        x, y = (vc.anchor_ic(q.assign(ticker=q.ticker.map(mp)), k, D["ctx"], 20)["mkt"] for q, k in ((e, D["valid"]), (b, D["pair_rids"])))
        pe.append(x.mean()); pdif.append((x - y).dropna().mean())
    ks = ("pe", "pdiff") if cap is None else ("pe5", "pd5"); same(f"자리바꿈 {g['NPERM']}회{' · 시총 5분위 안' if cap else ''}: 모델 평균·짝 차이", (np.array(pe).tolist(), np.array(pdif).tolist()), (g[ks[0]].tolist(), g[ks[1]].tolist()))


# 끝난 판정의 정본 라벨(CLAUDE.md 트랙 절 · VERDICT_RULES §2 의 선례) — 틀이 같은 라벨을 내는가
KNOWN = dict(lv_e_w1="유의", sv_b="노이즈", v30_w2="노이즈", px_a="역작동(유의 아님)", wu_a="역작동(유의)", v32a="노이즈")


def in_doc(doc, r, k=4):
    """판정문 글에 주지표 평균·날짜 구간의 글자가 그대로 있나 — 참고(시세가 뒤에 고쳐지면 다를 수 있다. 합격 조건 아님)."""
    t = (REPO / doc).read_text(encoding="utf-8").replace("−", "-").replace(" ", ""); z = r["main"]; w = [f"{z['mean']:+.{k}f}", f"{z['ci'][0]:+.{k}f}", f"{z['ci'][1]:+.{k}f}"]
    print(f"  (참고) {doc} 의 숫자와 {'같음' if all(x in t for x in w) else '다름 — 판정 뒤 시세 정정 가능'}")


# ── 부분 ─────────────────────────────────────────────────────────────────
def part_panel():
    a, mk = lb.load_ohlcv(); P = op.load_ops("off")
    same("본표: 날짜·종목·종가 = leaderboard.load_ohlcv", (list(a.index), list(a.columns), np.array_equal(a.to_numpy(float), P["close"].to_numpy(float), equal_nan=True)), (P.dates, P.tick, True))
    same("종목의 시장", mk.reindex(P.tick).tolist(), P.market.tolist())
    b = LV.load_close_with_extra(); F = op.load_ops("fill", ("volume", "shares", "is_suspended"))
    same("보충표 포함: 날짜·종목·종가 = large_verdict.load_close_with_extra", (list(b.index), list(b.columns), np.array_equal(b.to_numpy(float), F["close"].to_numpy(float), equal_nan=True)), (F.dates, F.tick, True))
    print(f"  (자료) 본표 {P.N}일×{len(P.tick)}종목 · 보충표 포함 {len(F.tick)}종목 · 정지 표시와 거래량 0 이 다른 행 {int(((F['is_suspended'] == 1) != (F['volume'] == 0)).where(F['close'].notna(), False).sum().sum())}")


def _segment(name, start, end):
    t = (REPO / "research" / name).read_text(encoding="utf-8"); i = t.index(start); return t[i:t.index(end, i)]


def _funcs(name, *want):
    tr = ast.parse((REPO / "research" / name).read_text(encoding="utf-8")); return compile(ast.Module([n for n in tr.body if isinstance(n, ast.FunctionDef) and n.name in want], []), name, "exec")


def part_events():
    # K41 스크립트의 글을 그대로 잘라 실행한다(산출물을 쓰는 줄은 빼고)
    f = "event_after_20261110.py"; g = dict(sqlite3=sqlite3, np=np, pd=pd, lb=lb, H5=5, H40=40)
    exec(_funcs(f, "classify"), g); exec(_segment(f, "con = sqlite3.connect", "UP5 ="), g); raw = g["ev"].copy(); exec(_segment(f, "dts = pd.to_datetime(dates)", 'say("공시 건수'), g)
    P = op.load_ops("union", ("volume", "is_suspended")); same("이어 붙인 시세판 = K41", (P.dates, P.tick, np.array_equal(P["close"].to_numpy(float), g["C"], equal_nan=True)), (g["dates"], g["tick"], True))
    e = raw.assign(cls=[g["classify"](a, b or "") for a, b in zip(raw.event_type, raw.report_nm.fillna(""))]).dropna(subset=["cls"]); mine, n = ed.assign_events(e, P.dates, tickers=P.tick)
    same(f"공시 {len(g['ev']):,}건의 거래일 칸 = K41", (list(mine.index), mine.i.tolist()), (list(g["ev"].index), g["ev"].i.tolist())); same("원공시 표시", [ed.is_original(x) for x in mine.report_nm], g["ev"].orig.tolist())
    print("  (개수) " + " · ".join(f"{k} {v:,}" for k, v in n.items() if v))
    late, _ = ed.assign_events(e, P.dates, tickers=P.tick, no_col="rcept_no"); same("dart_events 는 접수번호 날짜를 봐도 칸이 같다", late.i.tolist(), mine.i.tolist())
    c, v = P["close"], P["volume"]; ok = op.signal_ok(c, v, P["is_suspended"]) & op.entry_ok(c, v); same("종목 거르기(신호일 + 다음 날) = K41 base_ok", ok, np.asarray(g["base_ok"]))
    for h, k in ((5, "R5"), (40, "R40")):
        rr = np.full(c.shape, np.nan); x = c.to_numpy(float)
        with np.errstate(all="ignore"): rr[:P.N - 1 - h] = (x[1 + h:] / x[1:P.N - h] - 1) * 100
        same(f"K41 {k} 의 창 = 사는 날 +1 · 파는 날 +1+{h}(fwd_window.span)", (np.array_equal(rr, g[k], equal_nan=True), fw.span(0, h, 1, P.N)), (True, (1, 1 + h)))
    b = "buyback_oversold_3y_20261031.py"; q = dict(np=np, pd=pd, dates=P.dates, N=P.N, tick=P.tick, close=c); w = raw[raw.event_type.isin(["buyback", "buyback_sell"])]; q["ev"] = w.copy()
    exec(_segment(b, "dser = pd.Series", 'ev["kind"]'), q); exec(_funcs(b, "flag_matrix"), q); mb, _ = ed.assign_events(w, P.dates); same("자사주 연구의 거래일 칸", mb.i.tolist(), q["ev"].i.tolist())
    same("직전 20거래일 공시 표시 = 자사주 연구 flag_matrix", ed.recent_flag(mb, P.N, P.tick, 20), q["flag_matrix"](q["ev"], 20).to_numpy())
    # 축 ② 연구: 같은 종목 간격 · 상한가 굳음 줄
    z = dict(np=np, DEDUP=120); exec(_funcs("base_breakout_20261226.py", "dedup"), z); sig = np.random.default_rng(3).random((900, 40)) < 0.02
    same("같은 종목 간격 = 축 ② dedup", sorted((int(i), k) for k in range(40) for i in np.flatnonzero(sig[:, k])[ed.spaced(np.flatnonzero(sig[:, k]), 120)]), [tuple(map(int, x)) for x in z["dedup"](sig)])
    H = op.load_ops("off", ("high", "low", "volume")); D = dict(C=H["close"].to_numpy(float), H=H["high"].to_numpy(float), L=H["low"].to_numpy(float)); T = H["volume"].fillna(0).to_numpy(float) > 0
    src = _segment("base_breakout_20261226.py", 'lock = T & (D["H"]', "\n"); loc = dict(D=D, T=T)
    with np.errstate(all="ignore"): loc["r"] = D["C"] / H["close"].ffill().shift(1).to_numpy(float) - 1; exec(src, loc)
    same("상한가 굳음 = 축 ② lock", fw.locked_up(H["close"], H["high"], H["low"], H["volume"].fillna(0)), loc["lock"])


def part_lv_e_w1():
    # --drop 의 날짜는 1차 창 안의 아무 앵커(감도 절의 길을 같이 돌려 본다)
    g, txt = old_script("verdict_lv_e_w2_20261116.py", SAFE_LOWVOL, ["--start", "20260901", "--asof", SAFE_LOWVOL, "--perm", "12", "--drop", "20260915"]); D = prep("lv_e_w1")
    ser, r = tool_like(g, D, "lv_e", g["LVB"], txt); perm(g, D, "lv_e"); perm(g, D, "lv_e", cap=g["cap"])
    d = VC.judge_daily(D, {k: v["mkt"] for k, v in ser.items()}, lambda h: ("20260915",)); f = lambda c: f"[{c[0]:+.4f},{c[1]:+.4f}]"; z, q = d["main"], d["pair"][20]
    want = [f"h20 lv_e: n={z['n']}(포함 {r['main']['n']})  IC {z['mean']:+.4f}(포함 {r['main']['mean']:+.4f})  CI95{f(z['ci'])}", f"h20 짝 lv_e − lv_b(각자 유니버스): n={q['n']}  diff {q['mean']:+.4f}(포함 {r['pair'][20]['mean']:+.4f})  CI95{f(q['ci'])}"]
    same("하루 뺀 값(감도 절이 찍은 글자)", [x in txt for x in want], [True, True]); same("라벨 = 정본 라벨", r["label"], KNOWN["lv_e_w1"]); in_doc("VERDICT_20261104_lv_e.md", r)
    import verdict_lv_e_official_close_20261224 as O                          # 규약 §2 라벨 함수와 — 정본 스크립트의 label_of
    b = dict(h20=dict(ci=r["main"]["ci"], wpos=r["main"]["wpos"], bonf=r["main"]["bonf"], wb=r["main"]["wb"], ic=r["main"]["mean"]), h10=dict(ci=r["rep"]["ci"]), pair={20: dict(ci=r["pair"][20]["ci"])})
    same("라벨 = 공식 종가 스크립트의 label_of", r["label"], O.label_of(b, D["denoms"])[0]); same("회전율 커버리지(run 별)", [round(x, 12) for x in g["cv"].to20_cov], [round(v, 12) for _, v in sorted(VC.coverage(op.connect(), D["by"]["lv_e"], sorted(D["valid"]), D["panel"].dates, D["panel"].didx, lb).items())])


def part_sv_b():
    g, txt = old_script("verdict_sv_b_20261113.py", VC.SPECS["sv_b"].asof, ["--perm", "0"]); D = prep("sv_b"); _, r = tool_like(g, D, "sv_b", "sv_a(9/14~)", txt); same("라벨 = 정본 라벨", r["label"], KNOWN["sv_b"]); in_doc("VERDICT_20261113_sv_b.md", r)


def _v30_px(key, nm, doc):                                               # 같은 스크립트를 두 판정의 자료 끝날로 각각
    g, _ = old_script("verdict_v30_w2_px_a_20261009.py", VC.SPECS[key].asof); D = prep(key); m = D["spec"].model; ser = {k: v["mkt"] for k, v in VC.series(D, "DB").items()}; r = VC.judge_daily(D, ser); z = r["main"]; b = g["base"][nm]
    same(f"{nm} 앵커별 값", ser[(m, 20)], b); same(f"{nm} 구간·주블록", (z["ci"], z["wb"]), (g["boot_ci"](b.values), g["week_block_ci"](b))); same(f"{nm} h10 앵커별 값", ser[(m, 10)], g["per_anchor_ic"](m, D["spec"].start, h=10))
    for _, dn in g["DENOM"][m]:
        if dn in z["bonf"]: lo, hi = vc.tail(dn); same(f"{nm} 보정(분모 {dn})", z["bonf"][dn], g["boot_ci"](b.values, lo, hi))
    if m == "px_a": same("px_a − sv_a", ser[("sv_a", 20)], g["base"]["sv_a(8/10~)"])
    same(f"{nm} 라벨 = 정본 라벨", r["label"], KNOWN[key]); in_doc(doc, r)


def part_v30_w2(): _v30_px("v30_w2", "v30 W2b", "VERDICT_20261018_v30_w2.md")


def part_px_a(): _v30_px("px_a", "px_a", "VERDICT_20261009_px_a.md")


def part_wu():
    g, _ = old_script("verdict_wu_20260901.py", "20260831"); D = prep("wu_a"); same("wu_a·wu_b 의 유효 앵커", D["valid"], D["pair_rids"])
    for h in (20, 10):
        q = {k: v["mkt"] for k, v in VC.series(D, "DB", hs=(h,)).items()}
        for m in ("wu_a", "wu_b"): same(f"{m} h{h} 앵커별 값", q[(m, h)], g["per_anchor_ic"](m, "20260702", h=h).astype(float))
    r = VC.judge_daily(D, {k: v["mkt"] for k, v in VC.series(D, "DB").items()}); a = g["base"]["wu_a"]; same("wu_a 구간·주블록", (r["main"]["ci"], r["main"]["wb"]), (g["boot_ci"](a.values), g["week_block_ci"](a))); same("짝 차이 구간", r["pair"][20]["ci"], g["boot_ci"](g["d"])); same("라벨 = 정본 라벨", r["label"], KNOWN["wu_a"]); in_doc("VERDICT_20260901_wu.md", r)


def part_lowvol():
    g, _ = old_script("verdict_lowvol_20260829.py", "20260828"); P = op.load_ops("off", asof="20260828"); con = sqlite3.connect(f"file:{lb.DB}?mode=ro", uri=True); par, dbl, _ = lb.build_gates(con, P.dates); con.close()
    ctx = vc.Ctx(P["close"], par | dbl); n = 0; bad = []
    for m in g["MODELS"]:
        s = g["S"][g["S"].model_id == m]; k = vc.valid_anchors(s, ctx, lb.REG_DATE.get(m)); x = vc.anchor_ic(s, k, ctx, 20)["mkt"]; y = g["base"][m]; n += len(y)
        if not (list(x.index) == list(y.index) and np.array_equal(x.values, y.values.astype(float)) and len(k) == len(lb.dedupe_by_anchor(s, ctx.didx, ctx.excl, reg=lb.REG_DATE.get(m)))): bad.append(m)
    same(f"8/29 저변동 {len(g['MODELS'])}모델의 앵커별 값({n}개)", bad, [])


def part_v32a():
    import build_v32a_page as pg; import verdict_v32a_20261116 as V
    D = prep("v32a"); O = V.load("v32a", "v30", D["asof"]); rids = sorted(D["rids"], key=D["ctx"].at); ts = [D["ctx"].at(r) for r in rids]
    same("유효 앵커", set(rids), O["lb"].dedupe_by_anchor(O["S"][O["S"].model_id == "v32a"], O["didx"], O["excl"], reg=O["reg"])); same("분모", D["den"], O["den"])
    bk = V.build_baskets(O["S"], rids, ("v32a", "v30"), pg.top); col = {t: j for j, t in enumerate(O["close"].columns.astype(str))}; wk = np.array([V.week_of(D["ctx"].dates[t]) for t in ts]); S, old = {}, {}
    for h in (20, 10, 40):
        Ro, do = V.ret_matrix(O["close"], ts, h); Rn, dn = fw.hold_ret(D["ctx"].close, ts, h, lb.ENTRY_LAG); same(f"h{h} 바구니 수익 행렬", (np.array_equal(Ro, Rn, equal_nan=True), do.tolist()), (True, dn.tolist()))
        T = V.d_table(Ro, do, rids, bk, col); x = VC.basket_series(D, h); S[("v32a", h)] = x; o = T[T.ok].set_index("run_id").D; same(f"D{h} 앵커별 값", x[o.index], o); old[h] = V.summarize(T[T.ok].D.values, wk[T.ok.to_numpy()], D["denoms"])
    r = VC.judge_daily(D, S); z, o = r["main"], old[20]; same("구간·주블록·보정·주별", (z["ci"], z["wb"], z["bonf"], z["wb_bonf"], z["wpos"], z["nw"]), (o["iid"], o["wb"], o["bonf"], o["wb_bonf"], o["wpos"], o["nweeks"]))
    same("라벨 = 사전등록 해석표(interpret)", r["label"], V.interpret(len(rids), int(do.sum()) or 1, o, old[10], max(D["denoms"]))[0]); same("라벨 = 정본 라벨", r["label"], KNOWN["v32a"]); in_doc("VERDICT_20261222_v32a.md", r, 2)


def _fake_large(official=False):
    """대형 자료 한 벌 — 점수를 난수로 바꿔 넣는다(실제 ls_t1 점수는 어디에도 안 남는다)."""
    sp = dataclasses.replace(VC.SPECS["ls_t1"], official=official); D = VC.load(sp, "20261223"); s = D["s"]; D["s"] = s.assign(score=np.random.default_rng(20261226).random(len(s))); D["spec"] = dataclasses.replace(sp, pending=False)
    D["specs"] = {}; return VC.prepare(D)                                  # specs={} : 난수 점수라 잠금 표를 비운다


def part_large():
    D = _fake_large(); ctx, s = D["ctx"], D["s"]; close = ctx.close; LV.L.HORIZONS = LV.HS
    same("일간·주간 앵커", (D["valid"], D["rids"]), (lb.dedupe_by_anchor(s, ctx.didx, ctx.excl, reg="20260806"), LV.weekly_subset(D["valid"], ctx.didx, ctx.dates)))
    for tag, rids in (("주간", D["rids"]), ("일간", D["valid"])):
        q = s[s.run_id.isin(rids)]; a = lb.model_ic(q, close, ctx.N, ctx.didx, ctx.excl, reg="20260806"); b = LV.pooled_ic(q, close, ctx.N, ctx.didx, ctx.excl, reg="20260806"); m = VC.series(D, "DB", "ls_t1", rids, LV.HS)
        for h in LV.HS:
            z = m[("ls_t1", h)]; same(f"난수 점수 {tag} h{h}: 시장별 평균·전 유니버스·코스피만·코스닥만", [LV._boot_stat(z[k].values) for k in ("mkt", "pooled")] + [LV._boot_stat(v.values) for _, v in sorted(z["by"].items())], [a[h], b["pooled"][h]] + [b[k][h] for k in sorted(b) if k != "pooled" and b[k][h]["n"]])
    for h in (60, 120):
        ss = LV.nonoverlap_subset(D["rids"], ctx.didx, h); same(f"h{h} 비겹침 앵커·닫힌 수", (set(vc.nonoverlap(D["rids"], ctx, h)), ctx.n_closed(D["rids"], h)), (ss, LV.closed_count(D["rids"], ctx.didx, ctx.N, h)))
        q = lambda r, f: f(s[s.run_id.isin(r)], close, ctx.N, ctx.didx, ctx.excl, reg="20260806"); n = LV.closed_count(D["rids"], ctx.didx, ctx.N, h)
        lm = LV.label_one(q(D["rids"], lb.model_ic)[h], n, q(ss, lb.model_ic)[h], len(D["valid"]))[0]; lp = LV.label_one(q(D["rids"], LV.pooled_ic)["pooled"][h], n, q(ss, LV.pooled_ic)["pooled"][h], len(D["valid"]))[0]
        r = VC.judge_large(D, "DB", h, D["rids"]); same(f"난수 점수 h{h} 도구 라벨(둘·합친 것)", (r["pooled"]["tool"], r["mkt"]["tool"], r["tool"]), (lp, lm, LV.combine(lp, lm)))


def part_large_counts():
    import verdict_ls_t1_official_close_20261224 as M; import verdict_v32a_official_close_20261220 as O
    D = _fake_large(True); ctx = D["ctx"]; out = []
    args = dict(close=ctx.close, off=D["off"], stale=D["stale"], sh=D["sh"], ev=D["ev"], s=D["s"], keep_daily=D["valid"], keep_weekly=D["rids"], didx=ctx.didx, excl=ctx.excl, reg="20260806", base_cols=D["panel"].base_cols, L=lb, LV=LV, kind_fn=O.jump_kind)
    lb.BOOT = 50; M.core(args, D["asof"], P=lambda *a: out.append(" ".join(map(str, a)))); txt = "\n".join(out); num = lambda t: [int(x.replace(",", "")) for x in t]
    for h in (60, 120):
        c = VC.count_cells(D, "ls_t1", D["rids"], h); z = c["cells"]; m = re.search(rf"  h{h}: 창 닫힌 주간 앵커 (\d+) · 칸 ([\d,]+)\(보충표 종목 ([\d,]+)\) · 상한 32% 를 넘어 빠진 칸 ([\d,]+) · 창 안 등락을 잴 수 없어 빠진 칸 ([\d,]+)\n(.*)", txt)
        same(f"h{h} 앵커·칸·보충표·상한·등락 못 잼 개수 = 정본 스크립트", [z["앵커"], z[fw.USED], z["보충표"], z[fw.OVER_CAP], z[fw.NO_CHG]], num(m.groups()[:5])); same(f"h{h} 공식 종가 갈래 9가지 개수", " · ".join(f"{k} {v:,}" for k, v in c["cats"].items()), m[6].strip())
    f = lambda a: [LV._boot_stat(x.values) for x in (a["pooled"], a["mkt"])]; from_old = lambda fn: M.ic_from_fwd(D["s"][D["s"].run_id.isin(D["rids"])], D["rids"], ctx.N, ctx.didx, [60], fn, lb, gate_fn=ctx.fwd)
    o = from_old(lambda t, h: VC.official_split(D, t, h)[0]); same("난수 점수 h60 공식 종가 쪽 값(정본의 ic_from_fwd)", f(VC.series(D, "공식", "ls_t1", D["rids"], [60])[("ls_t1", 60)]), [LV._boot_stat(o[k][60]) for k in ("pooled", "mkt")])


def part_lv_e_counts():
    """lv_e 2차 창 — 개수만. 정본 스크립트를 --show 없이(값을 안 내는 길) 돌린 글의 개수와 견준다."""
    t = subprocess.run([sys.executable, "-B", "-X", "utf8", str(REPO / "research" / "verdict_lv_e_official_close_20261224.py"), "--asof", "20261223", "--drop", "20261118,20261123"], capture_output=True, text=True, encoding="utf-8", cwd=str(REPO)).stdout
    D = VC.prepare(VC.load(VC.SPECS["lv_e_w2"], "20261223")); num = lambda x: int(x.replace(",", ""))
    for h in (20, 10):
        for m in ("lv_e", "lv_b"):
            c = VC.count_cells(D, m, D["rids"] if m == "lv_e" else D["pair_rids"], h); z = c["cells"]
            q = re.search(rf"  h{h} {m}: 창 닫힌 앵커 (\d+) · 점수 행 ([\d,]+) = 표본 칸 ([\d,]+) \+ 상한 32% 를 넘어 빠진 칸 ([\d,]+) \+ 등락을 잴 수 없어 빠진 칸 ([\d,]+) \+ 본표에 시세가 없어 표본 밖인 칸 ([\d,]+) \+ 사는 날·파는 날 종가가 비어 빠진 칸 ([\d,]+).*\n(.*)", t)
            same(f"h{h} {m} 개수 일곱 가지", [z["앵커"], z["칸"], z[fw.USED], z[fw.OVER_CAP], z[fw.NO_CHG], z[fw.NO_TABLE], z[fw.NO_ENTRY] + z[fw.NO_EXIT]], [num(x) for x in q.groups()[:7]] if q else None)
            same(f"h{h} {m} 공식 종가 갈래", " · ".join(f"{k} {v:,}" for k, v in c["cats"].items()), q[8].strip() if q else None)


PARTS = {k[5:]: v for k, v in list(globals().items()) if k.startswith("part_")}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--part", choices=sorted(PARTS)); a = ap.parse_args()
    if not (Path(lb.OHLCV_DB).exists() and lb.DB.exists()):
        print("SKIP: DB 없음"); return 0
    if a.part:
        PARTS[a.part](); print(f"{a.part}: {sum(R)}/{len(R)} 같음"); return 0 if R and all(R) else 1
    run = lambda p: subprocess.run([sys.executable, "-B", "-X", "utf8", __file__, "--part", p], capture_output=True, text=True, encoding="utf-8", errors="replace")
    with ThreadPoolExecutor(3) as ex:
        res = dict(zip(PARTS, ex.map(run, PARTS)))
    for p, r in res.items():
        print(f"━━ {p}\n{r.stdout.rstrip()}" + (f"\n{r.stderr.strip()[-1500:]}" if r.returncode else ""))
    bad = [p for p, r in res.items() if r.returncode]; print("\n" + (f"❌ 다른 부분: {bad}" if bad else f"✅ {len(res)}부분 모두 0-diff")); return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
