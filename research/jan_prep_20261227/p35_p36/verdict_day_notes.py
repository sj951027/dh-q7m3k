# -*- coding: utf-8 -*-
"""verdict_day_notes.py — 판정 날 **보충** 숫자 **초안** (ls_t1 h60 = P05·P35 · lv_e 2차 창 = P07·P36 · 읽기 전용 · 화면 출력만 · 2026-12-27)

★ 라벨·값의 정본이 아니다. 정본 = `verdict_ls_t1_official_close_20261224.py` · `verdict_lv_e_official_close_20261224.py` · `verdict_lv_e_w2_20261116.py` · `large_verdict.py`.
  여기 있는 것은 판정문에 적기로 정했는데 그 도구들에 **내는 길이 없는 것**뿐이다. 규칙·상수·계산은 전부 정본과 `research/lib/` 에서 불러 쓴다.
  거래정지 칸 건수(D111 ①)는 `verdict_common_20261226.py --spec ls_t1 --asof …` 가 이미 낸다 → 여기 없다.

개수(언제 돌려도 된다 — 점수는 '있나 없나'와 상위 10 순서만 본다. 수익과 만나지 않는다)
  ls_t1 : 단절 33종목 칸(D114) · 운반값 나이(P40) · 늦은 적재 시각(D97) · 정한 날 앞에 닫힌 앵커 수(D44 규칙 6)
  lv_e  : 상위 10 에 든 단절 33종목(P42) · 33종목 칸 · A~D 국면별 앵커 수(P31·D98) · 본표 밖 칸 가운데 보충표에 있는 것 · 늦은 적재 시각(D56)
값(`--show` — 판정 날, 독립 계산을 받은 뒤. 관문은 정본의 show_gate 그대로)
  ls_t1 : 비겹침 구간(D111 ③ · D121 을 읽을 재료 — **숫자만, 라벨은 찍지 않는다** · D125) · 정한 날 앞 앵커를 뺀 감도의 두 종가 값(D44 규칙 6) · 일간 참고값에서 하루 뺀 값(D97·P27·D84·D48 — DB 종가만)
  lv_e  : 국면별 IC(`--regime` 을 준 때만 — 코스피·코스닥 라벨로 한 번씩, 둘 다 적는다 — D125)

사용: python -X utf8 verdict_day_notes.py --model ls_t1 --asof YYYYMMDD [--list] [--show]
      python -X utf8 verdict_day_notes.py --model lv_e  --asof YYYYMMDD --drop 20261118,20261123,20261224 --drop-set 미달run들 [--regime kospi|kosdaq] [--list] [--show]
종료 코드(정본과 같다): 0 끝 · 2 자료·인자가 맞지 않아 멈춤 · 3 정본 계산과 어긋남 · 4 근거 없는 이어짐이 남음
"""
import argparse
import csv
import dataclasses
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[3]
for _p in (REPO, REPO / "research"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import regime_ad                                                                                  # noqa: E402
import verdict_common_20261226 as VC                                                              # noqa: E402
import verdict_ls_t1_official_close_20261224 as LS                                                # noqa: E402
import verdict_lv_e_official_close_20261224 as LE                                                 # noqa: E402
from lib import event_day as ed, fwd_window as fw, ops_panel as op, verdict_core as vc            # noqa: E402
from lib.verdict_util import late_in, missing_in, parse_drop                                      # noqa: E402

LV, lb = VC.LV, VC.lb
BREAKS_CSV = REPO / "research" / "issue_impact_audit_20261222" / "out" / "i10_breaks.csv"         # 이슈 #10 의 33종목(12/22 에 센 목록 — 다시 고르지 않는다)
D97_DAILY = "20260911"                 # D97 ② — 사후 적재 표(LATE_DAYS)에 아직 없는 날(P48)
AGE_BINS = ((0, "당일"), (30, "1~30일"), (90, "31~90일"))                                            # P40 이 센 칸 그대로
TOP_N = 10                             # 상위 10(P42)


# ── 개수: 순수 함수 ──────────────────────────────────────────────────────
def load_breaks(path=BREAKS_CSV):
    """{종목: 끊긴 날}. 한 종목에 두 번 있으면 멈춘다(지금 자료는 33자리 = 33종목)."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = [(str(r["ticker"]).zfill(6), ed.ymd(r["date"])) for r in csv.DictReader(f)]
    if len({t for t, _ in rows}) != len(rows):
        raise ValueError("단절 목록에 같은 종목이 두 번 있다")
    return dict(rows)


def in_window(day, d_e, d_x):
    """끊긴 날이 보유 창 안인가 — 사는 날 < 끊긴 날 ≤ 파는 날(사는 날 종가가 이미 끊긴 뒤 값이면 수익에 안 걸린다)."""
    return d_e < day <= d_x


def break_cells(D, model, rids, h, brk):
    """창 닫힌 앵커의 칸 가운데 단절 종목. 반환 dict(앵커 · 점수칸 · 표본칸 · 단절_점수칸 · 단절_표본칸 · 창안 [(run, 종목, 표본인가)])."""
    ctx = D["ctx"]; s = D["by"][model]; s = s[s.run_id.isin(rids) & s.score.notna()]
    out = dict(앵커=0, 점수칸=0, 표본칸=0, 단절_점수칸=0, 단절_표본칸=0, 창안=[])
    for rid, g in s.groupby("run_id"):
        if not ctx.closed(rid, h):
            continue
        t = ctx.at(rid); k = fw.cell_kinds(ctx.close, ctx.chg, t, h, lb.ENTRY_LAG, lb.JUMP_CAP, g.ticker); d_e, d_x = ctx.dates[t + lb.ENTRY_LAG], ctx.dates[t + lb.ENTRY_LAG + h]
        out["앵커"] += 1; out["점수칸"] += len(k); out["표본칸"] += int((k == fw.USED).sum())
        for tk in [z for z in k.index if z in brk]:
            used = k[tk] == fw.USED; out["단절_점수칸"] += 1; out["단절_표본칸"] += used
            if in_window(brk[tk], d_e, d_x):
                out["창안"].append((rid, tk, bool(used)))
    return out


def top_slots(s, brk, top=TOP_N):
    """run × 시장마다 점수 상위 top 의 칸 수와 단절 종목이 든 칸 [(run, 시장, 종목)] — 12/22 에 센 것과 같은 정렬(점수 내림 · 종목코드 오름)."""
    z = s[s.score.notna()].sort_values(["score", "ticker"], ascending=[False, True]).groupby(["run_id", "market"]).head(top)
    hit = z[z.ticker.isin(brk)]
    return len(z), sorted(zip(hit.run_id, hit.market, hit.ticker))


def age_bin(run_id, src):
    """운반값 나이의 칸(P40). src = stage3_src_run. run 보다 뒤면 '뒤 run(!)'."""
    if src is None or src != src or not str(src).strip():
        return "없음"
    a, b = ed.ymd(run_id), ed.ymd(src)
    d = (pd.Timestamp(a) - pd.Timestamp(b)).days
    if d < 0:
        return "뒤 run(!)"
    return next((n for m, n in AGE_BINS if d <= m), "90일 넘음")


def late_loads(stamps):
    """{run: 적재 시각 글} → 적재한 날이 run 날짜보다 뒤인 것 [(run, 시각)]."""
    return sorted((r, str(v)) for r, v in stamps.items() if ed.ymd(str(v)[:10].split("_")[0]) > r)


def regime_split(rids, cells):
    """앵커를 A~D 로 나눈다 → {칸: [run]}. cells = {run: 'A'~'D'}. 못 찾은 날은 '없음'."""
    out = {}
    for r in sorted(rids):
        c = cells.get(r); out.setdefault(c if c in regime_ad.ORDER else "없음", []).append(r)
    return out


# ── 값: 정본 함수로만 ────────────────────────────────────────────────────
def rule_label(st, non, tool):
    """대형 한 정의의 통계 → 규약 §2 로 읽은 라벨(D111 ③) + D44 규칙 3(D121). 표는 `verdict_core.label_rules` 하나 — 여기서 새로 정하는 것은 없다."""
    if tool == "대기":
        return "대기"
    c = tuple(st["ci"]); lab, _ = vc.label_rules(dict(ci=c, wb=c + (st["n"],), bonf={1: c}, wpos=st["pos"], mean=st["ic"]), [1])     # 한 주 = 한 앵커 · 분모 1
    ok = non["n"] >= 2 and non["ci"][0] is not None and non["ci"][0] > 0
    return "기움" if lab == "유의" and not ok else lab


def closes(D):
    """{종가 이름: 수익 함수(앵커 위치, h)}."""
    return {"DB 종가": D["ctx"].fwd, "공식 종가": lambda t, h: VC.official_split(D, t, h)[0]}


def large_stats(D, rids, h, fwd_fn):
    """{정의: (주간 통계, 비겹침 통계)} — 정본 스크립트의 ic_from_fwd · 표본과 최소 조건은 DB 수익."""
    ctx = D["ctx"]; s = D["by"][D["spec"].model]; sub = lambda r: s[s.run_id.isin(r)]; ss = LV.nonoverlap_subset(rids, ctx.didx, h)
    a = LS.ic_from_fwd(sub(rids), set(rids), ctx.N, ctx.didx, [h], fwd_fn, lb, gate_fn=ctx.fwd); b = LS.ic_from_fwd(sub(ss), set(ss), ctx.N, ctx.didx, [h], fwd_fn, lb, gate_fn=ctx.fwd)
    return {d: (LV._boot_stat(a[d][h]), LV._boot_stat(b[d][h])) for d in ("pooled", "mkt")}


def large_block(D, rids, h, P):
    """정의 둘 × 종가 둘의 숫자를 찍는다. 라벨은 화면에 안 낸다(D125 — 라벨은 기존 도구로만). 반환 (도구 쪽 가장 낮은 것, 규약 쪽 가장 낮은 것)은 시험이 정본과 맞춰 보는 데만 쓴다."""
    tools, rules = [], []; ncl = LV.closed_count(rids, D["ctx"].didx, D["ctx"].N, h); oos = len(D["valid"])
    for cname, fn in closes(D).items():
        for d, (st, no) in large_stats(D, rids, h, fn).items():
            tool, _ = LV.label_one(st, ncl, no, oos); rule = rule_label(st, no, tool); tools.append(tool); rules.append(rule)
            P(f"    {cname} · {'전 유니버스' if d == 'pooled' else '시장별 평균'}: {LV._fmt(st)} n={st['n']} · 비겹침 n={no['n']} {LV._fmt(no)[:2]}")
    t = "대기" if "대기" in tools else min(tools, key=LV.LABEL_ORDER.get); r = "대기" if "대기" in rules else vc.lowest(rules)
    P(f"    닫힌 앵커 {ncl}"); return t, r


def daily_drops(D):
    """일간 참고값에서 하루씩 뺄 날 → {날짜: 까닭}. 표(사후 적재·결손일)와 정본의 11/18, 표에 아직 없는 9/11."""
    v = D["valid"]; out = {D97_DAILY: "9/12 11:55 적재 — D97"} if D97_DAILY in v else {}
    out.update({d: w for d, w in LE.D84_DAYS.items() if d in v}); out.update(late_in("large", v)); out.update(missing_in("large", v)); return dict(sorted(out.items()))


# ── ls_t1 ────────────────────────────────────────────────────────────────
def large_info(rids_all, db=None):
    """large_final 에서 적재 시각과 운반값 칸만 읽는다(점수 성분은 안 읽는다)."""
    con = sqlite3.connect(f"file:{db or lb.DB}?mode=ro", uri=True); lo, hi = min(rids_all), max(rids_all)
    z = pd.read_sql("SELECT run_id, run_timestamp, ticker, stage3_src_run, quality_gate, roe_value, supply20_net FROM large_final WHERE run_id BETWEEN ? AND ?", con, params=[lo, hi]); con.close()
    z["run_id"] = z.run_id.astype(str); z["ticker"] = z.ticker.astype(str).str.zfill(6); return z[z.run_id.isin(rids_all)]


def carry_lines(z, name):
    b = pd.Series([age_bin(r, x) for r, x in zip(z.run_id, z.stage3_src_run)], dtype=object).value_counts(); order = [n for _, n in AGE_BINS] + ["90일 넘음", "없음", "뒤 run(!)"]
    return f"  {name} {len(z):,}칸: " + " · ".join(f"{k} {int(b.get(k, 0)):,}" for k in order) + " | 빈 칸 " + " · ".join(f"{c} {int(z[c].isna().sum()):,}" for c in ("quality_gate", "roe_value", "supply20_net"))


def do_large(D, brk, info, filled, show=False, want_list=False, P=print):
    ctx = D["ctx"]; m = D["spec"].model; wk, dy = D["rids"], D["valid"]; res = {}
    P(f"[ls_t1 보충 · --asof {D['asof']}] 일간 앵커 {len(dy)} · 주간 앵커 {len(wk)} · 창 닫힌 주간 앵커 " + " · ".join(f"h{h} {ctx.n_closed(wk, h)}" for h in LS.JUDGE_HS) + f" · 공식 종가 채워짐 {'예' if filled else '아니오 — DB 종가로 세는 개수만 낸다'}")
    P(f"\n[단절 33종목 — D114] 목록 {len(brk)}종목({BREAKS_CSV.name})")
    for h in LS.JUDGE_HS:
        c = res[("break", h)] = break_cells(D, m, wk, h, brk); by = pd.Series([t for _, t, _ in c["창안"]], dtype=object).value_counts()
        P(f"  h{h}: 닫힌 주간 앵커 {c['앵커']} · 점수 칸 {c['점수칸']:,}(표본 {c['표본칸']:,}) 가운데 단절 종목 {c['단절_점수칸']}(표본 {c['단절_표본칸']}) · 보유 창 안에 끊긴 날이 든 칸 {len(c['창안'])}(표본 {sum(u for *_, u in c['창안'])})" +
          (" — " + " · ".join(f"{t} {n}" for t, n in sorted(by.items(), key=lambda kv: (-kv[1], kv[0]))) if len(by) else ""))
        if want_list:
            for r in c["창안"]: P("     ", h, *r[:2], "표본" if r[2] else "표본 밖")
    cl = sorted(r for r in wk if ctx.closed(r, 60)); sc = D["by"][m]; have = set(zip(sc.run_id[sc.score.notna()], sc.ticker[sc.score.notna()]))
    P(f"\n[운반값 나이 — P40] h60 이 닫힌 주간 앵커 {len(cl)}개")
    z = info[info.run_id.isin(cl)]; res["carry"] = z
    if len(z):
        P(carry_lines(z, "전체")); P(carry_lines(z[[k in have for k in zip(z.run_id, z.ticker)]], "점수 있는 칸"))
    P("  ls_t1 점수식의 네 성분은 per·pbr·rim_spread·div_yield(large_verdict.ls_t1_scores · PREREGISTER_ls_t1 '스펙')라 운반값(ocf·수급·YoY)은 들어가지 않는다")
    st = info.groupby("run_id").run_timestamp.max().to_dict(); res["late"] = late_loads(st)
    P(f"\n[적재한 날이 run 날짜보다 뒤 — D97·D111 ②·P27] {len(res['late'])}개 (DB 에는 마지막 적재 시각만 있다 — 9/07 의 '저녁 적재 → 같은 값으로 다시 쓰기'는 D111 ② 의 글을 쓴다)")
    for r, v in res["late"]:
        P(f"  {r} → {v} · {'주간 앵커' if r in wk else '일간 앵커(주간 아님)' if r in dy else '쓰는 앵커 아님'} · 창 닫힘 " + " ".join(f"h{h} {'예' if ctx.closed(r, h) else '아니오'}" for h in LV.HS) + (" · 같은 값 다시 쓰기 — 사후 적재로 세지 않는다(P27)" if r == "20261202" else ""))
    P(f"\n[정의를 정한 날({LV.DECISION_DATE}) 앞에 닫힌 주간 앵커 — D44 규칙 6]")
    for h in LS.JUDGE_HS:
        pre = res[("pre", h)] = LV.pre_decision_set(wk, ctx.didx, ctx.dates, ctx.N, h); P(f"  h{h}: {len(pre)}개 {sorted(pre)} → 뺀 뒤 닫힌 앵커 {LV.closed_count(wk - pre, ctx.didx, ctx.N, h)}")
    P("\n[일간 참고값에서 하루 뺄 날]")
    plan = res["plan"] = [(d, w, h, vc.drop_reason(d, h, dy, ctx)) for d, w in daily_drops(D).items() for h in (20, 60)]
    for d, w, h, why in plan: P(f"  {d}({w}) h{h}: " + (why + " → 계산 대상 없음" if why else "뺀 값을 낸다(--show 때)"))
    if not filled:
        P("\n--asof 날의 공식 종가가 아직 없다" + (" — 값은 내지 않고 멈춘다." if show else ".")); return (2 if show else 0), res
    n_cont = sum(len(VC.count_cells(D, m, wk, h)["cont"]) for h in LS.JUDGE_HS)
    go, code, msg = LS.show_gate(show, n_cont)
    if not go:
        P("\n" + msg); return code, res

    # 값 — 판정 날에만. 먼저 정본 계산과 같은지(일치/불일치만)
    s = D["by"][m]; same = True
    for h in LS.JUDGE_HS:
        q = s[s.run_id.isin(wk)]; a = large_stats(D, wk, h, ctx.fwd); lb.HORIZONS = LV.HS
        same &= a["pooled"][0] == LV.pooled_ic(q, ctx.close, ctx.N, ctx.didx, ctx.excl, reg=D["spec"].start)["pooled"][h] and a["mkt"][0] == lb.model_ic(q, ctx.close, ctx.N, ctx.didx, ctx.excl, reg=D["spec"].start)[h]
    P(f"\n[0-diff] 주간 h60·h120 DB 종가 요약: large_verdict 함수와 {'일치' if same else '불일치'}")
    if not same:
        P("  값을 내지 않고 멈춘다."); return 3, res
    P("\n=== 병기 숫자 — 주간 구간과 비겹침 구간(라벨은 공식 종가 스크립트의 줄로만 · D125) ===")
    for h in LS.JUDGE_HS:
        P(f"  h{h}"); res[("label", h)] = large_block(D, wk, h, P)
    P("\n=== 감도 — 정의를 정한 날 앞에 닫힌 앵커를 뺀 값(D44 규칙 6 · 라벨에 안 쓴다) ===")
    for h in LS.JUDGE_HS:
        P(f"  h{h} 뺀 앵커 {len(res[('pre', h)])}"); large_block(D, wk - res[("pre", h)], h, P)
    P("\n=== 일간 참고값(판정 조건 아님 · DB 종가만) ===")
    def daily(rids, h):
        x = LS.ic_from_fwd(s[s.run_id.isin(rids)], set(rids), ctx.N, ctx.didx, [h], ctx.fwd, lb); return {d: LV._boot_stat(x[d][h]) for d in ("pooled", "mkt")}
    line = lambda n, x: P(f"  {n}: 전 유니버스 {LV._fmt(x['pooled'])[:2]} n={x['pooled']['n']} · 시장별 평균 {LV._fmt(x['mkt'])[:2]} n={x['mkt']['n']}")
    for h in (20, 60):
        line(f"h{h} 넣은 값", daily(dy, h))
        for d, w, hh, why in plan:
            if hh == h: line(f"h{h} {d} 을 뺀 값", daily(dy - {d}, h)) if why is None else P(f"  h{h} {d}: 계산 대상 없음")
    return 0, res


# ── lv_e ─────────────────────────────────────────────────────────────────
def do_lowvol(D, brk, cells, stamps, extra_tk, filled, regime=None, drops=(), drop_set=(), show=False, want_list=False, P=print, code_consts=None, boot=None):
    """cells = {'kospi': {날짜: 칸}, 'kosdaq': …} · stamps = {run: 적재 시각} · extra_tk = 보충표 종목."""
    ctx, spec = D["ctx"], D["spec"]; m = spec.model; dy = D["valid"]; hs = spec.hs; res = {}; s = D["by"][m]; win = s[s.run_id >= spec.start]
    P(f"[lv_e 보충 · 창 {spec.start}~ · --asof {D['asof']}] 유효 앵커 {len(dy)} · 창 닫힘 " + " ".join(f"h{h} {ctx.n_closed(dy, h)}" for h in hs) + f" · 공식 종가 채워짐 {'예' if filled else '아니오 — DB 종가로 세는 개수만 낸다'}")
    n, hit = res["top"] = top_slots(win[win.run_id.isin(dy)], brk); after = [x for x in hit if x[0] >= brk[x[2]]]
    P(f"\n[단절 33종목 — P42] 유효 앵커의 시장별 상위 {TOP_N} {n}칸 가운데 {len(hit)}칸(종목 {sorted({x[2] for x in hit})}) · 끊긴 날 뒤 run {len(after)}칸")
    for h in hs:
        cl = [x for x in hit if ctx.closed(x[0], h)]; inw = [x for x in cl if in_window(brk[x[2]], ctx.dates[ctx.at(x[0]) + lb.ENTRY_LAG], ctx.dates[ctx.at(x[0]) + lb.ENTRY_LAG + h])]
        c = res[("break", h)] = break_cells(D, m, dy, h, brk)
        P(f"  h{h}: 상위 {TOP_N} 가운데 창 닫힌 것 {len(cl)}칸(보유 창 안에 끊긴 날 {len(inw)}) | 전체 점수 칸 {c['점수칸']:,}(표본 {c['표본칸']:,}) 가운데 단절 종목 {c['단절_점수칸']}(표본 {c['단절_표본칸']}) · 창 안에 끊긴 날 {len(c['창안'])}")
    if want_list:
        for x in hit: P("     ", *x)
    P("\n[본표에 시세가 없어 표본 밖인 칸] 정본 스크립트가 센 것 가운데 보충표에는 있는 것")
    base = set(D["panel"].base_cols)
    for h in hs:
        q = s[s.run_id.isin([r for r in dy if ctx.closed(r, h)])]; o = q[~q.ticker.isin(base)]; res[("off", h)] = (len(o), int(o.ticker.isin(extra_tk).sum())); P(f"  h{h}: {len(o):,}칸({o.ticker.nunique()}종목) · 그중 보충표에 있음 {res[('off', h)][1]:,}칸")
    n_t, off_t = top_slots(win[win.run_id.isin(dy)], set(win.ticker) - base); res["top_off"] = len(off_t); P(f"  상위 {TOP_N} {n_t}칸 가운데 본표 밖 {len(off_t)}칸")
    res["late"] = [x for x in late_loads(stamps) if x[0] in dy]
    P(f"\n[적재한 날이 run 날짜보다 뒤] {res['late'] or '없음'}  (12/02 는 같은 날 밤 다시 적재 — D56 · 정본 도구의 '[사후 적재]' 줄)")
    P("\n[A~D 진입 국면별 앵커 수 — P31·D98] 라벨 = `regime_ad.cell_series`(앵커 날까지의 지수로 다시 계산) · 두 시장 라벨을 다 적는다(D125)")
    for mk in regime_ad.SERIES:
        g = regime_split(dy, cells[mk]); res[("regime", mk)] = g
        P(f"  {regime_ad.NAMES[mk]} 라벨: " + " · ".join(f"{c} {len(g.get(c, []))}(h20 닫힘 {sum(ctx.closed(r, 20) for r in g.get(c, []))})" for c in regime_ad.ORDER + (("없음",) if "없음" in g else ())))
        if want_list: P("     " + " ".join(f"{r[4:]}:{cells[mk].get(r)}" for r in sorted(dy)))
    both = sum(cells["kospi"].get(r) == cells["kosdaq"].get(r) for r in dy); P(f"  두 시장 라벨이 같은 앵커 {both}/{len(dy)}"); res["both"] = both
    if not filled:
        P("\n--asof 날의 공식 종가가 아직 없다" + (" — 값은 내지 않고 멈춘다." if show else ".")); return (2 if show else 0), res
    n_cont = sum(len(VC.count_cells(D, k, r, h)["cont"]) for k, r in ((spec.model, D["rids"]), (spec.pair, D["pair_rids"])) for h in LE.HS_JUDGE)
    cov = D["cov_fn"](s, sorted(dy)); low = [r for r, v in cov.items() if not v >= LE.COV_MIN]
    go, code, msg = LE.show_gate(show, len(dy), n_cont, LE.window_ok(spec.start, D["asof"]), LE.lack_drops(LE.missing_days(dy), low, drops, drop_set))
    if not go:
        P("\n" + msg); return code, res
    if regime is None:
        P("\n국면별 값은 내지 않았다 — `--regime kospi|kosdaq` 가 없다(두 시장을 한 번씩 돌려 둘 다 적는다 — D125)."); return 0, res
    tc, cn = code_consts or LE.tool_code(LE.TOOL.read_text(encoding="utf-8")); ns = LE.make_ns(tc, cn, ctx.close, D["s"], ctx.didx, ctx.excl, lb, **({"BOOT": boot} if boot else {})); ic = ns["per_anchor_ic"](m, spec.start, h=20)
    P(f"\n=== 국면별 h20 IC(각주용 · DB 종가 · {regime_ad.NAMES[regime]} 라벨 · 라벨·창·규칙과 무관) ===")
    for c, rs in sorted(regime_split(ic.index, cells[regime]).items()):
        x = ic[rs]; P(f"  {c} {regime_ad.CELLS.get(c, '')}: n={len(x)}" + (f"  IC {x.mean():+.4f}  CI95[{ns['boot_ci'](x.values)[0]:+.4f},{ns['boot_ci'](x.values)[1]:+.4f}]" if len(x) >= 3 else "  (3개 미만 — 개수만)"))
    return 0, res


# ── 자료 ─────────────────────────────────────────────────────────────────
def main(argv=None):
    ap = argparse.ArgumentParser(description="판정 날 보충 숫자(초안)")
    ap.add_argument("--model", required=True, choices=("ls_t1", "lv_e")); ap.add_argument("--asof", required=True, help="YYYYMMDD — 정본 스크립트와 같은 기준일")
    ap.add_argument("--start", default=LE.W2_START, help="lv_e 창 시작(기본 2차 창)"); ap.add_argument("--regime", choices=tuple(regime_ad.SERIES), default=None, help="lv_e 국면 라벨을 읽을 시장(한 번씩 · D125)")
    ap.add_argument("--drop", default=None); ap.add_argument("--drop-set", default=None); ap.add_argument("--list", action="store_true"); ap.add_argument("--show", action="store_true", help="값을 낸다 — 판정 날, 독립 계산을 받은 뒤")
    a = ap.parse_args(argv)
    try:
        drops, dset = parse_drop(a.drop), parse_drop(a.drop_set); parse_drop(a.asof); parse_drop(a.start)
    except ValueError as e:
        ap.error(str(e))
    print("★ 보충 초안 — 라벨과 값의 정본이 아니다"); brk = load_breaks()
    if a.model == "ls_t1":
        D = VC.prepare(VC.load(VC.SPECS["ls_t1"], a.asof)); filled = VC.asof_ok(a.asof, D["flows_last"])
        return do_large(D, brk, large_info(D["valid"]), filled, a.show, a.list)[0]
    D = VC.prepare(VC.load(dataclasses.replace(VC.SPECS["lv_e_w2"], start=a.start), a.asof)); filled = VC.asof_ok(a.asof, D["flows_last"]); dy = sorted(D["valid"])
    days = {r: D["ctx"].dates[D["ctx"].at(r)] for r in dy}; ser = regime_ad.cell_series(sorted(set(days.values())), str(lb.OHLCV_DB)); cells = {mk: {r: ser[mk].get(d) for r, d in days.items()} for mk in regime_ad.SERIES}
    con = sqlite3.connect(f"file:{lb.DB}?mode=ro", uri=True); stamps = dict(con.execute("SELECT run_id, MAX(frozen_at) FROM lowvol_scores WHERE model_id='lv_e' AND run_id >= ? AND run_id <= ? GROUP BY run_id", [a.start, a.asof]).fetchall()); con.close()
    ocon = op.connect(lb.OHLCV_DB); extra_tk = {str(r[0]).zfill(6) for r in ocon.execute("SELECT DISTINCT ticker FROM daily_ohlcv_extra")}; ocon.close()
    return do_lowvol(D, brk, cells, stamps, extra_tk, filled, a.regime, drops, dset, a.show, a.list)[0]


if __name__ == "__main__":
    sys.exit(main())
