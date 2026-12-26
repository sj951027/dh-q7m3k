# -*- coding: utf-8 -*-
"""verdict_common_20261226.py — 판정 공통 틀 **초안** (DECISIONS_PENDING §14 · 읽기 전용 · 화면 출력만)

★ 정본이 아니다. 12/28 ls_t1 h60 · ≈1/4 lv_e 2차 창의 정본은 이미 정해진 도구들이다
  (`large_verdict.py` · `verdict_ls_t1_official_close_20261224.py` · `verdict_lv_e_w2_20261116.py` · `verdict_lv_e_official_close_20261224.py`).
★ 판정 전 모델(pending)의 값은 이 초안이 **계산하지 않는다**: `--show` 를 줘도 종료 5. 개수만 낸다(점수와 수익을 만나게 하지 않는다).
  끝난 판정을 다시 돌릴 때도 판정 전 창으로 넘어가는 --asof 는 막는다(종료 5). 잠금을 푸는 것은 사용자 결정 뒤 SPECS 의 pending 한 칸.
  잠금과 별개로 한 모델의 두 창을 섞는 --asof 는 늘 막는다(정본 스크립트의 window_ok 와 같은 뜻).

무엇을 한 곳으로 모았나: 모델마다 다른 것은 아래 SPECS 한 줄(표·짝·창 시작·보유 일수·주간 앵커·보충표·분모·횟수)이고, 계산은 전부 `research/lib/`
  (event_day 는 앵커 규칙 확인 · ops_panel 시세 · fwd_window 수익과 정지·상한 · verdict_core 순위 상관·구간·라벨) + leaderboard/large_verdict 의 함수다.
  공식 종가 규칙(D74·D77·D90~D93)은 정본 스크립트의 함수를 불러 쓴다 — 규칙을 두 곳에 두지 않는다.
아직 없는 것(정본 도구에만 있다): 자리바꿈 백분위의 화면 출력 · 돈 관측표 · 국면 분할 · 상위 10 초과 · 정한 날 앞 앵커를 뺀 감도(D44 규칙 6) · 판정문 대조표 안내 ·
  바구니 지표(v32a 꼴)의 공식 종가 · 운반값 나이(P40) · 단절 33종목 칸 수(D114) · 9/07·9/11·9/23 적재 시각(D97 — 손으로 적는다) · 일간 참고값에서 하루 뺀 값(독립 계산 답에서).
라벨 칸의 '규약'은 VERDICT_RULES §2 + D44 규칙 3(비겹침이 모자라거나 어긋나면 '유의'→'기움')이다. 이 읽기로 확정했다(D121 — 값 보기 전).
  §3 표의 글자('기움' 이상 금지)로 읽었을 때 더 낮아지는 칸은 '§3 글자대로면 노이즈'라고 참고로만 찍는다 — 라벨에 쓰지 않는다.

사용: python -X utf8 research/verdict_common_20261226.py --spec ls_t1 --asof 20261223            # 개수만
      python -X utf8 research/verdict_common_20261226.py --spec lv_e_w2 --asof 20261223 --drop 20261118,20261123
      python -X utf8 research/verdict_common_20261226.py --spec sv_b --show                       # 끝난 판정 다시 내기
종료 코드: 0 끝 · 2 자료·인자가 안 맞음 · 4 근거 없는 이어짐이 남음(D91 ③) · 5 판정 전이라 잠김
"""
import argparse
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO)); sys.path.insert(0, str(HERE))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import large_verdict as LV                                                                            # noqa: E402
from lib import event_day as ed, fwd_window as fw, ops_panel as op, verdict_core as vc                # noqa: E402
from lib.verdict_util import late_note, missing_in, parse_drop                                        # noqa: E402
from verdict_ls_t1_official_close_20261224 import CATS, CONT, EV_WORDS, MANUAL_ADJ, USE_DB, classify_cell   # noqa: E402
from verdict_lv_e_official_close_20261224 import COV_MIN, D84_DAYS, coverage                          # noqa: E402
from verdict_v32a_official_close_20261220 import asof_ok, jump_kind, load_official                    # noqa: E402

lb = vc.lb


@dataclass(frozen=True)
class Spec:
    model: str
    track: str                    # v3 · lowvol · wu · large
    start: str                    # 창 시작 run_id
    hs: tuple                     # 주지표, 재현(또는 두 번째) 지평
    asof: str = None              # 끝난 판정의 자료 끝날(판정 전 모델은 없음)
    pair: str = None
    den_pre: int = 1              # 사전등록 분모(실측과 다르면 둘 다)
    need_rep: bool = False        # 사후 출신 → hs[1] 재현 조건
    need_pair: bool = False
    weekly: bool = False          # ISO 주 첫 앵커만(대형)
    extra: str = "off"            # 보충표(ops_panel)
    kind: str = "ic"              # ic(순위 상관) · basket(상위 10 수익 차)
    goal: int = vc.GOAL           # 유효 앵커(주간이면 창 닫힌 주간 앵커) 최소 수
    boot: int = vc.BOOT
    official: bool = False        # 공식 종가 병기
    pending: bool = False         # 판정 전 — 값을 계산하지 않는다


SPECS = {
    "ls_t1":   Spec("ls_t1", "large", "20260806", (60, 120), weekly=True, extra="fill", goal=LV.MIN_WEEKLY, boot=lb.BOOT, official=True, pending=True),
    "lv_e_w2": Spec("lv_e", "lowvol", "20261104", (20, 10), pair="lv_b", den_pre=11, need_rep=True, need_pair=True, official=True, pending=True),
    "lv_e_w1": Spec("lv_e", "lowvol", "20260901", (20, 10), "20261103", pair="lv_b", den_pre=11, need_rep=True, need_pair=True),
    "sv_b":    Spec("sv_b", "wu", "20260914", (20, 10), "20261112", pair="sv_a", den_pre=7, need_rep=True, need_pair=True),
    "v30_w2":  Spec("v30", "v3", "20260810", (20, 10), "20261016", den_pre=7),
    "px_a":    Spec("px_a", "wu", "20260810", (20, 10), "20261008", pair="sv_a", den_pre=6, need_rep=True),
    "wu_a":    Spec("wu_a", "wu", "20260702", (20, 10), "20260831", pair="wu_b", den_pre=11),
    "wu_b":    Spec("wu_b", "wu", "20260702", (20, 10), "20260831", den_pre=11),
    "v32a":    Spec("v32a", "v3", "20261026", (20, 10), "20261221", pair="v30", den_pre=8, need_rep=True, kind="basket"),
}


class Locked(RuntimeError):
    """판정 전 모델의 값을 달라고 했다."""


def lock_reason(spec, asof, specs=None):
    """값을 계산하면 안 되는 까닭(없으면 None). 판정 전 창의 모델·짝이 이 계산에 들어오면 이름이 달라도 막는다."""
    if spec.pending:
        return f"{spec.model} 은 판정 전이다"
    if not asof:
        return "--asof 가 없다"
    table = SPECS if specs is None else specs                                # specs 를 바꿔 주는 것은 꾸민 점수를 넣는 시험뿐이다
    late = [p.start for p in table.values() if p.track == spec.track and p.model == spec.model and spec.start < p.start <= str(asof)]
    if late:
        return f"--asof {asof} 까지면 {spec.model} 의 다음 창({min(late)}~)이 섞인다"
    for p in table.values():                                                 # 대형은 점수 표가 하나라 이름이 달라도 같은 점수다
        hit = p.pending and p.track == spec.track and (p.track == "large" or {spec.model, spec.pair} & ({p.model, p.pair} - {None}))
        if hit and str(asof) >= p.start:
            return f"--asof {asof} 가 판정 전 창({p.model} · {p.start}~)에 들어간다"
    return None


# ── 자료 ─────────────────────────────────────────────────────────────────
def load(spec, asof):
    """자료 한 벌(읽기 전용). 점수는 읽기만 하고 수익과 만나게 하지 않는다."""
    need = ("close", "volume", "is_suspended") + (("shares",) if spec.official else ())
    P = op.load_ops(spec.extra, need, asof=asof)
    con = sqlite3.connect(f"file:{lb.DB}?mode=ro", uri=True); partial, dbl, _ = lb.build_gates(con, P.dates)
    if spec.track == "large":
        s = LV.ls_t1_scores(con).assign(model_id=spec.model); den = 1
    else:
        tb, sc, _ = lb.TRACKS[spec.track]; ids = [m for m in (spec.model, spec.pair) if m]
        s = pd.read_sql(f"SELECT run_id, market, ticker, model_id, {sc} AS score FROM {tb} WHERE model_id IN ({','.join('?' * len(ids))})", con, params=ids)
        den = con.execute(f"SELECT COUNT(DISTINCT model_id) FROM {tb} WHERE run_id <= ?", [str(asof)]).fetchone()[0]
    con.close()
    s["run_id"] = s.run_id.astype(str); s["ticker"] = s.ticker.astype(str).str.zfill(6); s["market"] = s.market.str.lower()
    D = dict(spec=spec, asof=str(asof), panel=P, s=s[s.run_id <= str(asof)], den=den, partial=partial, dbl=dbl, excl=partial | dbl)
    if spec.official:
        D["off"], D["stale"], D["flows_last"] = load_official(lb, P["close"].index, P["close"].columns)
        ocon = op.connect(lb.OHLCV_DB)
        ev = pd.read_sql("SELECT ticker, rcept_dt, report_nm FROM dart_events", ocon)
        ev = ev[ev.report_nm.astype(str).apply(lambda z: any(w in z for w in EV_WORDS))]; ev["day"] = ev.rcept_dt.map(ed.ymd); ev = ev[ev.day.notna() & (ev.day <= str(asof))]
        D["ev"] = {str(k).zfill(6): sorted(v) for k, v in ev.groupby(ev.ticker.astype(str))["day"]}
        sh = P["shares"].astype(float).copy(); sh.loc[:, [t for t in sh.columns if t not in P.base_cols]] = np.nan; D["sh"] = sh.ffill()   # 보충표 주식수는 안 바뀐다 → 근거로 안 쓴다
        if spec.track == "lowvol":
            D["cov_fn"] = lambda se, rids: coverage(ocon, se, rids, P.dates, P.didx, lb)
    return D


def prepare(D):
    """앵커를 고른다. rids = 판정에 쓰는 앵커(대형은 주간), valid = 유효 앵커(일간)."""
    spec, P = D["spec"], D["panel"]; ctx = vc.Ctx(P["close"], D["excl"]); s = D["s"]
    D["ctx"] = ctx; D["by"] = {m: s[s.model_id == m] for m in (spec.model, spec.pair) if m}
    D["valid"] = vc.valid_anchors(D["by"][spec.model], ctx, spec.start)
    D["rids"] = vc.weekly_first(D["valid"], ctx) if spec.weekly else set(D["valid"])
    D["pair_rids"] = vc.valid_anchors(D["by"][spec.pair], ctx, spec.start) if spec.pair else set()
    D["denoms"] = sorted({spec.den_pre, D["den"]}); D["split"] = {}
    bad = [r for r in D["valid"] if ed.assign_days(P.dates, [r], "on_or_prev")[0][0] != ctx.at(r)]
    if bad:
        raise AssertionError(f"앵커 배정이 leaderboard.anchor 와 다르다: {bad}")
    D["n_ready"] = ctx.n_closed(D["rids"], spec.hs[0]) if spec.weekly else len(D["valid"])
    return D


def official_split(D, t, h):
    """(공식 종가 쪽 수익, {종목: 갈래}) — 표본은 DB 종가 그대로. 갈래 규칙은 정본 스크립트의 classify_cell."""
    if (t, h) not in D["split"]:
        ctx = D["ctx"]; e, x = t + lb.ENTRY_LAG, t + lb.ENTRY_LAG + h; f = ctx.fwd(t, h).copy(); cat = {}
        if "np" not in D:
            D["np"] = (ctx.close.to_numpy(float), D["off"].to_numpy(float), D["stale"].to_numpy(bool), D["sh"].to_numpy(float))
        C, O, St, Sh = D["np"]; man = D.get("manual", MANUAL_ADJ); col = D["panel"].col
        for tk in f.index[f.notna()]:
            j = col[tk]; k = cat[tk] = classify_cell(C, O, St, Sh, D["ev"].get(tk, ()), ctx.dates, e, x, j, jump_kind, manual_day=(man.get(tk) or (None,))[0])
            if k not in USE_DB:
                f[tk] = O[x, j] / O[e, j] - 1
        D["split"][(t, h)] = (f, cat)
    return D["split"][(t, h)]


# ── 개수 (값 없음) ───────────────────────────────────────────────────────
def count_cells(D, model, rids, h):
    """창 닫힌 앵커들의 칸을 센다 → dict. 점수는 '있나 없나'만 본다. halt 는 D111 ①(사는 날 정지 · 파는 날 종가 없음)."""
    ctx, P = D["ctx"], D["panel"]; s = D["by"][model]; s = s[s.run_id.isin(rids) & s.score.notna()]
    if "halt" not in D:
        D["halt"] = op.halted(P["volume"], P["is_suspended"])
    out = dict(앵커=0, 칸=0, 보충표=0, **{k: 0 for k in fw.KINDS}); halt, cats, cont = {}, {k: 0 for k in CATS}, []
    for rid, g in s.groupby("run_id"):
        if not ctx.closed(rid, h) or rid in ctx.excl:
            continue
        t = ctx.at(rid); k = fw.cell_kinds(ctx.close, ctx.chg, t, h, lb.ENTRY_LAG, lb.JUMP_CAP, g.ticker); out["앵커"] += 1; out["칸"] += len(k)
        for a, b in k.value_counts().items(): out[a] += int(b)
        used = k.index[(k == fw.USED).values]; out["보충표"] += sum(z not in P.base_cols for z in used)
        for a, b in fw.halt_counts(k, D["halt"], t, h, lb.ENTRY_LAG, P.col).items(): halt[a] = halt.get(a, 0) + b
        if D["spec"].official:
            cat = official_split(D, t, h)[1]
            for z in used:
                cats[cat[z]] += 1
                if cat[z] == CONT: cont.append((h, rid, z))
    return dict(cells=out, halt=halt, cats=cats, cont=cont)


def counts(D, drops=(), drop_set=(), P=print):
    """개수 절 — 어느 모델이든 언제 돌려도 된다. 반환 dict(시험·대조용)."""
    spec, ctx = D["spec"], D["ctx"]; dates = ctx.dates; hs = spec.hs; res = dict(cells={}, cont=[], lack=[])
    runs = sorted(r for r in D["by"][spec.model].run_id.unique() if r >= spec.start); have = set(runs)
    P(f"[{spec.model} · 창 {spec.start}~ · --asof {D['asof']}] 가격 마지막 {dates[-1]}(뒤로 {D['panel'].after_asof}거래일 더 있음) · 보충표 {spec.extra} · 분모 사전등록 {spec.den_pre} · 실측 {D['den']}")
    P(f"  유효 앵커 {len(D['valid'])}" + (f" [{min(D['valid'])}~{max(D['valid'])}]" if D["valid"] else "") + (f" · 주간 앵커 {len(D['rids'])}" if spec.weekly else "") +
      " · 창 닫힘 " + " ".join(f"h{h} {ctx.n_closed(D['rids'], h)}" for h in hs) + f" · 조건 {D['n_ready']}/{spec.goal}{' 충족' if D['n_ready'] >= spec.goal else ' — 판정 아님'}")
    P(f"  run 없는 거래일 {[d for d in dates if d >= spec.start and d not in have] or '없음'} · 게이트로 뺀 run {[r for r in runs if r in ctx.excl] or '없음'}")
    if spec.pair:
        P(f"  짝 {spec.pair}: 유효 앵커 {len(D['pair_rids'])} · 공통 {len(D['valid'] & D['pair_rids'])}")
    if spec.kind == "ic":
        for h in hs:
            for m in [m for m in (spec.model, spec.pair) if m]:
                c = res["cells"][(m, h)] = count_cells(D, m, D["rids"] if m == spec.model else D["pair_rids"], h); z = c["cells"]; q = c["halt"]
                P(f"  h{h} {m}: 닫힌 앵커 {z['앵커']} · 칸 {z['칸']:,} = " + " + ".join(f"{k} {z[k]:,}" for k in fw.KINDS) + (f" · 표본 가운데 보충표 {z['보충표']:,}" if spec.extra != "off" else ""))
                P(f"       [거래정지 — 건수만] 표본 가운데 사는 날 정지 {q.get('사는날정지', 0)} · 파는 날 정지 {q.get('파는날정지', 0)} · 창 안에 정지가 낀 칸 {q.get('창안정지', 0)} · 파는 날 종가가 없어 빠진 칸 {q.get('파는날종가없음', 0)}"
                  f"(그중 사는 날도 정지 {q.get('겹침', 0)}) · 빠진 칸까지 합친 사는 날 정지 {q.get('점수칸_사는날정지', 0)}")
                if spec.official:
                    P("       [공식 종가] " + " · ".join(f"{k} {v:,}" for k, v in c["cats"].items())); res["cont"] += [(m,) + r for r in c["cont"]]
    track = spec.track; miss = dict(missing_in(track, D["valid"]))
    if track in ("lowvol", "large"):
        miss.update({d: w for d, w in D84_DAYS.items() if d in D["valid"]})
    P("  결손일: " + (" · ".join(f"{d}({w})" for d, w in sorted(miss.items())) or "없음")); note = late_note(track, D["valid"])
    if note: P("  " + note)
    low = []
    if D.get("cov_fn"):
        cov = D["cov_fn"](D["by"][spec.model], sorted(D["valid"])); low = sorted(r for r, v in cov.items() if not v >= COV_MIN)
        P(f"  회전율 커버리지 90% 미만 run: {low or '없음'}")
    if spec.official:
        res["lack"] = [f"--drop {d}" for d in sorted(set(miss) - set(drops))] + [f"--drop-set {d}" for d in sorted(set(low) - set(drop_set))]
        P(f"  근거 없는 이어짐: {len(res['cont'])}칸" + (f" {res['cont'][:20]}" if res["cont"] else "") + (f" · 인자에 빠진 뺀 값: {', '.join(res['lack'])}" if res["lack"] else ""))
    for d in list(drops) + [x for x in drop_set if x not in drops]:
        P(f"  뺄 run {d}: " + " · ".join(f"h{h} {vc.drop_reason(d, h, D['rids'], ctx) or '이 하루를 뺀 값을 낼 수 있다'}" for h in hs))
    res.update(low=low, miss=miss); return res


# ── 값 ───────────────────────────────────────────────────────────────────
def series(D, close_kind, model=None, rids=None, hs=None, restrict=None):
    """{(모델, h): anchor_ic 결과}. 판정 전이면 Locked — 점수와 수익이 만나는 길은 여기와 basket_series 둘뿐이다."""
    spec = D["spec"]; why = lock_reason(spec, D["asof"], D.get("specs"))
    if why:
        raise Locked(why)
    ctx = D["ctx"]; kw = {} if close_kind == "DB" else dict(fwd_fn=lambda t, h: official_split(D, t, h)[0], gate_fn=ctx.fwd)
    out = {}
    for m in ([model] if model else [m for m in (spec.model, spec.pair) if m]):
        use = rids if rids is not None else (D["rids"] if m == spec.model else D["pair_rids"])
        for h in hs or spec.hs:
            out[(m, h)] = vc.anchor_ic(D["by"][m], use, ctx, h, restrict=restrict, **kw)
    return out


def basket_series(D, h, top_fn=None):
    """상위 10 바구니 수익 차의 앵커별 값(%p) — v32a 의 D 꼴. 바구니 규칙은 build_v32a_page.top 하나."""
    spec = D["spec"]; why = lock_reason(spec, D["asof"], D.get("specs"))
    if why:
        raise Locked(why)
    if top_fn is None:
        from build_v32a_page import top as top_fn
    ctx = D["ctx"]; rids = sorted(D["rids"], key=ctx.at); mm = (spec.model, spec.pair); s = D["s"]; s = s[s.run_id.isin(rids) & s.score.notna()]
    bk = {k: list(top_fn(g.rename(columns={"score": "final_score_v3"}), n=10)["ticker"]) for k, g in s.groupby(["run_id", "market", "model_id"])}
    R, done = fw.hold_ret(ctx.close, [ctx.at(r) for r in rids], h, lb.ENTRY_LAG); return vc.basket_diff(R, done, rids, bk, D["panel"].col, mm)


def judge_daily(D, ser, cut=lambda h: ()):
    """일간 앵커 모델(lv_e·sv_b·v30…)의 한 묶음 → 통계와 규약 §2 라벨. ser = {(모델, h): Series}. cut(h) = 뺄 run 들(두 모델에서 같이)."""
    spec = D["spec"]; h0, h1 = spec.hs; f = lambda m, h: ser[(m, h)].drop(labels=[d for d in cut(h) if d in ser[(m, h)].index]); B = spec.boot
    wk = (lambda sr: vc.week_key([D["ctx"].dates[D["ctx"].at(r)] for r in sr.index])) if spec.kind == "basket" else (lambda sr: None)
    main, rep = f(spec.model, h0), f(spec.model, h1)
    out = dict(main=vc.summary(main, D["denoms"], B, wk(main)), rep=vc.summary(rep, D["denoms"], B, wk(rep)), pair={}, ref={})
    if spec.pair and spec.kind == "ic":
        for h in (h0, h1):
            b = f(spec.pair, h); out["ref"][h] = vc.summary(b, (), B); out["pair"][h] = vc.summary(vc.paired(f(spec.model, h), b), (), B)
    out["label"], out["miss"] = vc.label_rules(out["main"], D["denoms"], out["rep"], out["pair"].get(h0), spec.need_rep, spec.need_pair, near=spec.kind == "ic")
    return out


def judge_large(D, close_kind, h, rids):
    """대형의 한 묶음(지평 하나 · 종가 하나) → 정의 둘의 통계 · 도구 라벨(large_verdict 함수 그대로 · D44 규칙 3·4) · 규약 §2 로 읽은 라벨(D111 ③)."""
    ctx = D["ctx"]; m = D["spec"].model; a = series(D, close_kind, m, rids, [h])[(m, h)]; ss = set(vc.nonoverlap(rids, ctx, h)); b = series(D, close_kind, m, ss, [h])[(m, h)]
    ncl = ctx.n_closed(rids, h); out = dict(n_closed=ncl, nonoverlap=len(ss), by={k: LV._boot_stat(v.values) for k, v in a["by"].items()})
    for d in ("pooled", "mkt"):
        st, no = LV._boot_stat(a[d].values), LV._boot_stat(b[d].values); tool, why = LV.label_one(st, ncl, no, len(D["valid"]))
        if tool == "대기":
            rule, miss = "대기", []
        else:
            z = dict(ci=tuple(st["ci"]), wb=tuple(st["ci"]) + (st["n"],), bonf={1: tuple(st["ci"])}, wpos=st["pos"], mean=st["ic"])   # 한 주 = 한 앵커 · 분모 1 → 주블록·보정 구간이 날짜 구간과 같다
            rule, miss = vc.label_rules(z, [1])
            if rule == "유의" and not (no["n"] >= 2 and no["ci"][0] is not None and no["ci"][0] > 0):
                rule, miss = "기움", ["비겹침 앵커 구간 하단 > 0 아님(D44 규칙 3)"]
        bad_no = not (no["n"] >= 2 and no["ci"][0] is not None and no["ci"][0] > 0)
        out[d] = dict(stat=st, non=no, tool=tool, why=why, rule=rule, miss=miss, strict="노이즈" if rule in ("유의", "기움") and bad_no else rule)   # strict = §3 표를 글자대로
    out["strict"] = vc.lowest([out["pooled"]["strict"], out["mkt"]["strict"]])
    out["tool"] = LV.combine(out["pooled"]["tool"], out["mkt"]["tool"]); out["rule"] = vc.lowest([out["pooled"]["rule"], out["mkt"]["rule"]]); return out


def _ci(c, k=4):
    return "—" if c is None or c[0] is None else f"[{c[0]:+.{k}f},{c[1]:+.{k}f}]"


def _line(name, s, k=4):
    if s is None:
        return f"  {name}: 표본 없음"
    return (f"  {name}: n={s['n']}  {s['mean']:+.{k}f}  95%{_ci(s['ci'], k)}  주별양 {100 * s['wpos']:.0f}%({s['nw']}주)  주블록{_ci(s['wb'], k)}" +
            "".join(f"  보정(분모 {d}){_ci(b, k)}" for d, b in s["bonf"].items()))


def show(D, drops=(), drop_set=(), P=print):
    """값과 라벨. 판정 전이면 series/basket_series 가 Locked 를 낸다."""
    spec, ctx = D["spec"], D["ctx"]; kinds = ["DB"] + (["공식"] if spec.official else []); res = {}
    if spec.kind == "basket" and spec.official:
        raise NotImplementedError("바구니 지표의 공식 종가는 이 초안에 없다 — verdict_v32a_official_close_20261220.py 를 쓴다")
    sets = [("넣은 값", ())] + [(f"{d} 하루를 뺀 값", (d,)) for d in drops] + ([(f"{len(drop_set)}일을 한꺼번에 뺀 값", tuple(drop_set))] if drop_set else [])
    if spec.weekly:
        for name, cut in sets:
            for h in spec.hs:
                out_ = {d for d in cut if vc.drop_reason(d, h, D["rids"], ctx) is None}
                if cut and not out_:
                    P(f"\n[{name}] h{h}: 계산 대상 없음"); continue
                P(f"\n[{name}] h{h}"); fin = []
                for c in kinds:
                    r = res[(name, h, c)] = judge_large(D, c, h, D["rids"] - out_); fin.append(r)
                    for d, nm in (("pooled", "전 유니버스"), ("mkt", "시장별 평균")):
                        z = r[d]; P(f"  {c} 종가 · {nm}: n={z['stat']['n']} {z['stat']['ic']} {z['stat']['ci']} 양 {z['stat']['pos']} · 비겹침 n={z['non']['n']} {z['non']['ci']} → 규약 {z['rule']} · 도구 {z['tool']}" + ("" if z["strict"] == z["rule"] else f" · §3 글자대로면 {z['strict']}"))
                tl = [r["tool"] for r in fin]; low = "대기" if "대기" in tl else min(tl, key=LV.LABEL_ORDER.get)
                P(f"  가장 낮은 쪽: 규약 §2·D44 **{vc.lowest([r['rule'] for r in fin])}** · 도구 {low} · §3 글자대로 {vc.lowest([r['strict'] for r in fin])} (닫힌 앵커 {fin[0]['n_closed']})")
        return res
    if spec.kind == "basket":
        ser = {"DB": {(spec.model, h): basket_series(D, h) for h in spec.hs}}
    else:
        ser = {c: {k: v["mkt"] for k, v in series(D, c).items()} for c in kinds}
    k = 2 if spec.kind == "basket" else 4; labs = {}
    for name, cut in sets:
        P(f"\n[{name}]")
        for c in kinds:
            if cut and not any(d in ser[c][(spec.model, h)].index for d in cut for h in spec.hs):
                P(f"  {c} 종가: 계산 대상 없음"); continue
            left = [len(ser[c][(spec.model, h)].index.difference(pd.Index(cut))) for h in spec.hs if set(cut) & set(ser[c][(spec.model, h)].index)]
            if left and min(left) < 2:                                       # 정본 스크립트와 같다 — 라벨 모음에 안 넣는다
                P(f"  {c} 종가: 빼고 나면 앵커가 2개 미만 — 구간 산출 불가"); continue
            r = res[(name, c)] = judge_daily(D, ser[c], lambda h: cut); labs[(name, c)] = r["label"]
            P(_line(f"{c} 종가 h{spec.hs[0]}", r["main"], k)); P(_line(f"{c} 종가 h{spec.hs[1]}", r["rep"], k))
            for h, z in r["pair"].items(): P(_line(f"{c} 종가 짝 차이 h{h}", z, k))
            P(f"  {c} 종가 라벨: **{r['label']}**" + (f" — {' · '.join(r['miss'])}" if r["miss"] else ""))
    use = [v for (n, _), v in labs.items() if "하루를" not in n]                     # D99 — 하루씩 뺀 값은 라벨에 안 쓴다 · D89 — 한꺼번에 뺀 묶음은 낮은 쪽에 넣는다
    P(f"\n  가장 낮은 쪽: **{vc.lowest(use)}** — 확정은 사용자" + ("" if spec.official else " · DB 종가만의 라벨이다")); return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="판정 공통 틀 초안")
    ap.add_argument("--spec", required=True, choices=sorted(SPECS)); ap.add_argument("--asof", default=None, help="YYYYMMDD — 판정 전 모델은 꼭 준다. 끝난 판정은 기본값이 그 판정의 자료 끝날")
    ap.add_argument("--drop", default=None, help="하루씩 따로 뺀다(쉼표)"); ap.add_argument("--drop-set", default=None, help="한꺼번에 뺀다(쉼표 — D89)"); ap.add_argument("--show", action="store_true")
    a = ap.parse_args(argv); spec = SPECS[a.spec]; asof = a.asof or spec.asof
    try:
        drops, dset = parse_drop(a.drop), parse_drop(a.drop_set)
    except ValueError as e:
        ap.error(str(e))
    if asof is None or ed.ymd(asof) != asof:
        ap.error("--asof YYYYMMDD 를 준다")
    print("★ 초안 — 판정의 정본 도구가 아니다")
    if a.show:                                                         # 자료를 읽기 전에 막는다
        why = lock_reason(spec, asof)
        if why:
            print(f"값은 계산하지 않았다 — {why}. 개수는 --show 없이 본다."); return 5
    D = prepare(load(spec, asof))
    if spec.official and not asof_ok(D["panel"].dates[-1], D["flows_last"]):
        print(f"--asof 날의 공식 종가가 아직 없다(수급표 마지막 {D['flows_last']}) — 멈춘다."); return 2
    c = counts(D, drops, dset)
    if not a.show:
        return 0
    if D["n_ready"] < spec.goal:
        print("값은 내지 않았다 — 앵커 조건 미달."); return 0
    if c["cont"]:
        print("값은 내지 않았다 — 근거 없는 이어짐이 남아 있다(D91 ③)."); return 4
    if c["lack"]:
        print("값은 내지 않았다 — 정해진 뺀 값이 인자에 빠져 있다."); return 2
    show(D, drops, dset); return 0


if __name__ == "__main__":
    sys.exit(main())
