# -*- coding: utf-8 -*-
"""verdict_ls_t1_official_close_20261224.py — ls_t1(대형) 판정의 **공식 종가 병기 값** (읽기 전용 · P35 · D75·D90·D91·D93)

규칙 문서: research/DRAFT_official_close_ls_t1_lv_e_20261224.md 1부(확정 12/24 — 값을 보기 전) + 덧붙임 · 바탕 D74·D77.
  정본 = DB 종가 값(`large_verdict.py` 그대로 — 이 스크립트는 그 도구를 고치지 않고 함수만 불러 쓴다).
  병기 = 공식 종가(`daily_flows.close` 의 다시 받아진 지난 날짜 행) 값 — **같은 앵커 · 같은 종목 표본**(표본·상한 32% 제외·최소 조건은 DB 종가 기준).
  칸(종목 × 앵커 × h)마다:
    · 공식 종가가 없거나(빈 칸) 다시 안 받아진 행이면 → 그 칸만 DB 수익
    · 두 종가 비율이 12% 넘게 갈렸고(|m − 1| > 0.12, m = q파는날 ÷ q사는날, q = DB ÷ 공식) **조정이 확인되면** → DB 수익
        (가) 주식수: 사는 날 20거래일 전 ~ 파는 날 30거래일 뒤(**--asof 로 자른 끝까지** — D93) 사이 본표 주식수의 하루 배수(뒷날 ÷ 앞날)가 m 과 10% 안으로 맞는 날이 있다
        (나) 공시: 사는 날 120달력일 전 ~ 파는 날 사이에 무상증자·유무상증자·감자 결정 공시(정정 포함)
        (다) 수동 대조: 사용자가 공식 공시를 직접 대조해 조정으로 확인한 사건(MANUAL_ADJ — D93)을 낀 칸
    · 갈렸는데 확인이 안 되면 → 공식 종가 수익 그대로(D90). 그 가운데 '이어짐'(D77 덧붙임 2 의 '조정으로 보임') 칸은 **건수부터 센다**(D91 ③)
      — 판정 대상(h60·h120 주간 앵커)에 이어짐 칸이 1건이라도 남아 있으면 `--show` 는 값을 내지 않는다(스스로 정하지 않는다).
  기본 출력은 **개수만**. 순위 상관·구간·라벨은 `--show` 를 줘야 나온다(판정 날, 독립 계산을 받은 뒤).

사용: python research/verdict_ls_t1_official_close_20261224.py --asof YYYYMMDD [--drop 20261118,20261123] [--list] [--show]
"""
import argparse
import datetime as dt
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO)); sys.path.insert(0, str(HERE))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

RATIO_JUMP = 0.12        # D74 ② 그대로 — 걸리는 문턱
MULT_TOL = 0.10          # D91 ② — 주식수 배수와 가격 배수가 맞는 허용 폭
SH_BEFORE, SH_AFTER = 20, 30   # D91 ② — 주식수 창(거래일): 사는 날 −20 ~ 파는 날 +30(자른 끝까지)
EV_DAYS = 120            # D91 ② — 공시 창(달력일): 사는 날 −120 ~ 파는 날
EV_WORDS = ("무상증자결정", "유무상증자결정", "감자결정")
# D93(2026-12-24 · 값을 보기 전) — 사용자가 공식 공시를 직접 대조해 조정으로 확인한 사건. 종목 → (조정이 가격에 반영된 날, 까닭).
#   사는 날 < 그 날 ≤ 파는 날 인 칸에만 쓴다. 여기에 줄을 더하는 것은 사용자 결정(결정 이력에 번호)이 있을 때만.
MANUAL_ADJ = {
    "000880": ("20260825", "한화 인적분할(존속 0.7563533 : 신설 0.2436467 · 공시 2026-01-14·정정 05-14 · 거래정지 07-30~08-24 · 변경상장 08-25) — 사용자 대조 D93"),
}
CATS = ["공식", "빈 칸", "다시 안 받아진 행", "조정 확인-주식수", "조정 확인-공시", "조정 확인-수동 대조",
        "확인 안 됨-이어짐", "확인 안 됨-튐", "확인 안 됨-못 가름"]
USE_DB = {"빈 칸", "다시 안 받아진 행", "조정 확인-주식수", "조정 확인-공시", "조정 확인-수동 대조"}
CONT = "확인 안 됨-이어짐"
JUDGE_HS = (60, 120)     # 판정에 쓰는 보유 일수(large_verdict 와 같다)


# ── 순수 함수 ────────────────────────────────────────────────────────────
def share_match(sh_col, e, x, m, n, tol=MULT_TOL, before=SH_BEFORE, after=SH_AFTER):
    """(가) 주식수 근거. sh_col = 한 종목의 주식수(날짜 순 · 빈 날은 앞 값으로 메운 것 · --asof 로 자른 것). 하루 배수(뒷날 ÷ 앞날)가 m 과 tol 안으로 맞는 날이 있나."""
    lo, hi = max(1, e - before + 1), min(n - 1, x + after)
    for k in range(lo, hi + 1):
        a, b = sh_col[k - 1], sh_col[k]
        if np.isfinite(a) and np.isfinite(b) and a > 0 and b > 0 and a != b:
            if abs((b / a) / m - 1) <= tol:
                return True
    return False


def event_match(ev_days, d_e, d_x, days=EV_DAYS):
    """(나) 공시 근거. ev_days = 그 종목의 조정 공시 접수일(YYYYMMDD) 목록."""
    lo = (dt.datetime.strptime(d_e, "%Y%m%d") - dt.timedelta(days=days)).strftime("%Y%m%d")
    return any(lo <= d <= d_x for d in ev_days)


def manual_match(manual_day, d_e, d_x):
    """(다) 수동 대조. 조정이 가격에 반영된 날이 사는 날 뒤 ~ 파는 날(포함) 사이인가."""
    return bool(manual_day) and d_e < manual_day <= d_x


def classify_cell(c, o, st, sh, ev_days, dates, e, x, j, kind_fn, manual_day=None):
    """한 칸의 처리 갈래(CATS 가운데 하나). c·o·st·sh = 날짜×종목 배열(DB 종가 · 공식 종가 · 다시 안 받아진 행 · 주식수)."""
    oe, ox = o[e, j], o[x, j]
    if not (np.isfinite(oe) and np.isfinite(ox)):
        return "다시 안 받아진 행" if ((not np.isfinite(oe) and st[e, j]) or (not np.isfinite(ox) and st[x, j])) else "빈 칸"
    m = (c[x, j] / ox) / (c[e, j] / oe)
    if not np.isfinite(m) or abs(m - 1) <= RATIO_JUMP:
        return "공식"
    if share_match(sh[:, j], e, x, m, len(dates)):
        return "조정 확인-주식수"
    if event_match(ev_days, dates[e], dates[x]):
        return "조정 확인-공시"
    if manual_match(manual_day, dates[e], dates[x]):
        return "조정 확인-수동 대조"
    k = kind_fn(c, o, e, x, j)
    return {"조정으로 보임": CONT, "튐으로 보임": "확인 안 됨-튐"}.get(k, "확인 안 됨-못 가름")


def window_split(close, chg, e, x, cap):
    """사는 날 e · 파는 날 x 의 DB 수익과 표본 가르기. 반환 (수익[표본 밖은 NaN], 상한을 넘어 빠진 종목 수, 창 안 등락을 잴 수 없어 빠진 종목 수).
    표본 = 두 날 종가가 있고 창 안 하루 등락 최대가 cap 이하 — `large_verdict.pooled_ic`·`leaderboard.model_ic` 와 같은 식."""
    f = close.iloc[x] / close.iloc[e] - 1
    jmax = chg.iloc[e + 1:x + 1].max()
    both = f.notna()
    over = both & (jmax > cap)
    nojump = both & jmax.isna()
    return f.where(jmax <= cap), int(over.sum()), int(nojump.sum())


def ic_from_fwd(scores, keep, N, didx, hs, fwd_fn, L, gate_fn=None):
    """`large_verdict.pooled_ic`(전 유니버스) 와 `leaderboard.model_ic`(시장별 평균) 의 순위 상관을 같은 순서로 — 수익만 바깥(fwd_fn)에서 받는다.
    gate_fn 을 주면 종목 표본과 최소 조건(종목 수 · 서로 다른 값 3개)을 **그 수익(DB)으로** 정하고 상관은 fwd_fn 수익으로 낸다(두 종가에 같은 표본 — 규칙 1-6 순서 2).
    반환 {'pooled': {h: [앵커별 값]}, 'mkt': {h: [...]}}."""
    out = {"pooled": {h: [] for h in hs}, "mkt": {h: [] for h in hs}}
    for h in hs:
        for rid, g in scores.groupby("run_id"):
            rid = str(rid)
            if rid not in keep:
                continue
            t = L.anchor(rid, didx)
            if t is None or t + L.ENTRY_LAG + h >= N:
                continue
            fwd = fwd_fn(t, h)
            gate = fwd if gate_fn is None else gate_fn(t, h)
            parts, ics, n_mk = [], [], 0
            for mk, gm in g.groupby("market"):
                n_mk += 1
                s = gm.set_index("ticker")["score"].astype(float); s.index = s.index.astype(str)
                bg = gate.reindex(s.index)
                m = s.notna() & bg.notna()
                if m.sum() < L.MIN_GROUP or s[m].nunique() < 3 or bg[m].nunique() < 3:
                    continue
                b = fwd.reindex(s.index)[m]
                if b.isna().any():
                    raise AssertionError(f"표본이 두 종가에서 다르다: run {rid} h{h} {mk}")
                parts.append((s[m], b))
                ics.append(float(np.corrcoef(s[m].rank(), b.rank())[0, 1]))
            if ics:
                out["mkt"][h].append(float(np.mean(ics)))
            if n_mk >= 2 and len(parts) == n_mk:
                S = pd.concat([p[0] for p in parts]); B = pd.concat([p[1] for p in parts])
                out["pooled"][h].append(float(np.corrcoef(S.rank(), B.rank())[0, 1]))
    return out


def show_gate(show, n_cont):
    """값을 내도 되나 → (낼지, 종료 코드, 안 내는 까닭). D91 ③: 판정 대상에 '근거 없는 이어짐' 칸이 남아 있으면 값을 내지 않는다."""
    if not show:
        return False, 0, "값은 출력하지 않았다(--show 없음). 판정 날, 독립 계산을 받은 뒤에 --show 로 본다."
    if n_cont > 0:
        return False, 4, (f"값은 출력하지 않았다 — 판정 대상(h60·h120 주간 앵커)에 '근거 없는 이어짐' 칸이 {n_cont}건 남아 있다(D91 ③). "
                          "건수만 사용자에게 알리고 처리를 묻는다 — 답을 결정 이력에 적은 뒤 MANUAL_ADJ 에 반영하고 다시 돌린다.")
    return True, 0, ""


def drop_plan(drops, keep_weekly, didx, N, L, hs=JUDGE_HS):
    """결손일 감도의 계획 — large_verdict.run() 의 결손일 절과 같은 가르기. 날짜마다 (날짜, h, 까닭 또는 None) 목록.
    까닭이 None 이면 그 (날짜, h) 는 '주간 앵커에서 그 하루를 뺀 값'을 계산한다."""
    plan = []
    for d in sorted(drops):
        if d not in keep_weekly:
            plan.append((d, None, "주간 앵커가 아니다 → 계산 대상 없음(주간 판정 값에 들어 있지 않다)"))
            continue
        t = L.anchor(d, didx)
        for h in hs:
            end = t + L.ENTRY_LAG + h
            plan.append((d, h, None if end < N else f"주간 앵커이지만 그 창이 아직 안 닫혔다(앞으로 {end - N + 1}거래일 뒤) → 계산 대상 없음"))
    return plan


# ── 계산(자료는 바깥에서 받는다 — 시험이 꾸민 자료로 부른다) ────────────
def core(D, asof, drops=(), want_list=False, show=False, P=print):
    """D: close·off·stale·sh(날짜×종목 · 색인·열 문자열) · ev{종목: [접수일]} · s(run_id·market·ticker·score) · keep_daily · keep_weekly · didx ·
    excl · reg · base_cols · L · LV · kind_fn · after_asof(시세 표에 asof 뒤로 더 있는 거래일 수) · manual(없으면 MANUAL_ADJ). 반환 = 종료 코드."""
    close, off, stale, sh, ev, s = D["close"], D["off"], D["stale"], D["sh"], D["ev"], D["s"]
    keep_daily, keep_weekly, didx, excl, reg = D["keep_daily"], D["keep_weekly"], D["didx"], D["excl"], D["reg"]
    L, LV, kind_fn, base_cols = D["L"], D["LV"], D["kind_fn"], D["base_cols"]
    manual = D.get("manual", MANUAL_ADJ)
    HS = LV.HS; L.HORIZONS = HS
    dates = list(close.index); N = len(dates)
    C, Oa, St, Sh = close.to_numpy(float), off.to_numpy(float), stale.to_numpy(bool), sh.to_numpy(float)
    col = {t: j for j, t in enumerate(close.columns)}
    chg = close.pct_change(fill_method=None).abs()
    cache = {}

    def split(t, h):
        if (t, h) not in cache:
            e, x = t + L.ENTRY_LAG, t + L.ENTRY_LAG + h
            fd, n_over, n_nojump = window_split(close, chg, e, x, L.JUMP_CAP)
            out = fd.copy(); cat = {}
            for tk in fd.index[fd.notna()]:
                j = col[tk]
                k = classify_cell(C, Oa, St, Sh, ev.get(tk, ()), dates, e, x, j, kind_fn, manual_day=(manual.get(tk) or (None,))[0])
                cat[tk] = k
                if k not in USE_DB:
                    out[tk] = Oa[x, j] / Oa[e, j] - 1
            cache[(t, h)] = (fd, out, cat)
        return cache[(t, h)]

    def fwd_db(t, h):
        return split(t, h)[0]

    def fwd_off(t, h):
        return split(t, h)[1]

    def sub(rids):
        return s[s["run_id"].astype(str).isin(rids)]

    # ① DB 수익을 넣으면 판정 도구의 함수와 같은가 — 일치/불일치만 찍는다(값은 안 찍는다)
    ok_all = True
    for tag, rids in (("주간", keep_weekly), ("일간", keep_daily)):
        mine = ic_from_fwd(sub(rids), set(rids) - set(excl), N, didx, HS, fwd_db, L)
        ref_p = LV.pooled_ic(sub(rids), close, N, didx, excl, reg=reg)["pooled"]
        ref_m = L.model_ic(sub(rids), close, N, didx, excl, reg=reg)
        for h in HS:
            same = (LV._boot_stat(mine["pooled"][h]) == ref_p[h]) and (LV._boot_stat(mine["mkt"][h]) == ref_m[h])
            ok_all &= same
            P(f"[0-diff] {tag} h{h}: 같은 시세(--asof 로 자른 것)를 넣은 판정 도구 함수와 요약이 {'일치' if same else '불일치'} (계산분 {len(mine['pooled'][h])}·{len(mine['mkt'][h])})")
    P(f"  ※ 자른 시세 기준의 일치다. 시세 표에는 --asof 뒤로 {D.get('after_asof', 0)}거래일이 더 있다 — 그날 창이 닫히는 앵커는 상태 파일(자르지 않은 시세)에는 있고 여기에는 없다. "
      "판정문의 DB 종가 값도 같은 --asof 로 낸 이 스크립트의 'DB 종가' 줄을 쓴다.")
    if not ok_all:
        P("  DB 수익으로 판정 도구를 재현하지 못했다 — 멈춘다(값·건수를 내지 않는다)."); return 3

    # ② 개수 — 주간 앵커(정본) 기준
    sw = sub(keep_weekly); notes = []; n_cont = 0
    P(f"\n[개수] 주간 앵커 {len(keep_weekly)}개(일간 {len(keep_daily)}) · 결손일 감도 {sorted(drops) or '없음'}")
    for h in HS:
        tot = {k: 0 for k in CATS}; ext = n_over = n_nojump = nanch = 0
        for rid, g in sw.groupby("run_id"):
            rid = str(rid)
            if rid not in keep_weekly:
                continue
            t = L.anchor(rid, didx)
            if t is None or t + L.ENTRY_LAG + h >= N:
                continue
            nanch += 1
            cat = split(t, h)[2]
            tks = [tk for tk in g["ticker"].astype(str) if tk in col]
            e, x = t + L.ENTRY_LAG, t + L.ENTRY_LAG + h
            _, o_, nj_ = window_split(close[tks], chg[tks], e, x, L.JUMP_CAP)
            n_over += o_; n_nojump += nj_
            for tk in tks:
                if tk in cat:
                    tot[cat[tk]] += 1; ext += tk not in base_cols
                    if cat[tk] != "공식":
                        notes.append((h, rid, tk, cat[tk]))
        P(f"  h{h}: 창 닫힌 주간 앵커 {nanch} · 칸 {sum(tot.values()):,}(보충표 종목 {ext:,}) · 상한 32% 를 넘어 빠진 칸 {n_over:,} · 창 안 등락을 잴 수 없어 빠진 칸 {n_nojump:,}")
        P("       " + " · ".join(f"{k} {tot[k]:,}" for k in CATS))
        if h in JUDGE_HS:
            n_cont += tot[CONT]
            P(f"  → [D91 ③] h{h} '근거 없는 이어짐' 칸: {tot[CONT]}건")
    plan = drop_plan(drops, keep_weekly, didx, N, L)
    for d, h, why in plan:
        P(f"  [결손일] {d}" + (f" h{h}" if h else "") + ": " + (why or "주간 앵커에서 이 하루를 뺀 값을 낸다(--show 때)"))
    if want_list:
        P("\n[목록] h · 앵커 · 종목 · 갈래 (값 없음)")
        for r in sorted(notes):
            P("   ", *r)

    ok, code, msg = show_gate(show, n_cont)
    if not ok:
        P("\n" + msg); return code

    # ③ 값 — 정의 둘 × 종가 둘, 가장 낮은 라벨(D44·D75). 판정 날에만.
    oos = len(keep_daily)

    def block(name, rids, hs):
        P(f"\n=== {name} ===")
        for h in hs:
            labs = []
            ss = LV.nonoverlap_subset(rids, didx, h)
            ncl = LV.closed_count(rids, didx, N, h)
            for cname, fn in (("DB 종가", fwd_db), ("공식 종가", fwd_off)):
                w = ic_from_fwd(sub(rids), set(rids), N, didx, [h], fn, L, gate_fn=fwd_db)
                no = ic_from_fwd(sub(ss), set(ss), N, didx, [h], fn, L, gate_fn=fwd_db)
                sp, sm = LV._boot_stat(w["pooled"][h]), LV._boot_stat(w["mkt"][h])
                lp, _ = LV.label_one(sp, ncl, LV._boot_stat(no["pooled"][h]), oos)
                lm, _ = LV.label_one(sm, ncl, LV._boot_stat(no["mkt"][h]), oos)
                lab = LV.combine(lp, lm); labs.append(lab)
                P(f"  h{h} {cname}: 전 유니버스 {LV._fmt(sp)} n={sp['n']} [{lp}] · 시장별 평균 {LV._fmt(sm)} n={sm['n']} [{lm}] · 닫힌 앵커 {ncl} → {lab}")
            fin = "대기" if "대기" in labs else min(labs, key=lambda z: LV.LABEL_ORDER[z])
            P(f"  h{h} 두 종가 가운데 낮은 쪽: {fin}")

    block("주간 앵커(정본)", keep_weekly, list(JUDGE_HS))
    for d, h, why in plan:
        if why is None:
            block(f"감도 — 결손일 {d} 를 뺀 값(주간 앵커를 고른 뒤에 뺌 · 라벨에 쓰지 않음)", keep_weekly - {d}, [h])
    return 0


# ── 자료 읽기(읽기 전용) ─────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asof", required=True, help="두 종가·주식수·점수를 이 날까지 자른다(공식 종가가 채워진 마지막 날)")
    ap.add_argument("--drop", default="", help="결손일 감도 — 주간 앵커를 고른 뒤 하루씩 뺀다(쉼표 · P23 · D48 · D84)")
    ap.add_argument("--list", action="store_true", help="대신한 칸·확인 안 된 칸의 목록(종목·앵커·갈래 — 비율·수익 값 없음)")
    ap.add_argument("--show", action="store_true", help="순위 상관·구간·라벨을 낸다 — 판정 날에만")
    a = ap.parse_args()

    import large_verdict as LV
    import verdict_v32a_official_close_20261220 as O      # official_matrix · jump_kind · asof_ok — 불러 쓰기만
    L = LV.L
    full = LV.load_close_with_extra()
    base_cols = set(str(c) for c in L.load_ohlcv()[0].columns)
    full.index = full.index.astype(str); full.columns = full.columns.astype(str)
    close = full.loc[:a.asof]
    dates = list(close.index)
    off, stale, flows_last = O.load_official(L, close.index, close.columns)
    filled = O.asof_ok(a.asof, flows_last)
    print(f"[자료] --asof {a.asof} · 자른 시세 마지막 {dates[-1]} · 수급표 마지막 {flows_last} · 공식 종가 채워짐 {'예' if filled else '아니오'} · "
          f"종목 {close.shape[1]:,}(보충표 {close.shape[1] - len(base_cols & set(close.columns))})")
    if not filled:
        print("  --asof 날의 공식 종가가 아직 없다(수급표에 그 다음 거래일 행이 없다) — 멈춘다."); return 2

    ocon = sqlite3.connect(f"file:{Path(L.OHLCV_DB)}?mode=ro", uri=True)
    shl = pd.read_sql("SELECT date, ticker, shares FROM daily_ohlcv WHERE date >= ? AND date <= ?", ocon, params=[dates[0], dates[-1]])
    evl = pd.read_sql("SELECT ticker, rcept_dt, report_nm FROM dart_events", ocon)
    ocon.close()
    shl["date"] = shl["date"].astype(str); shl["ticker"] = shl["ticker"].astype(str)
    sh = shl.pivot_table(index="date", columns="ticker", values="shares", aggfunc="last").reindex(index=dates, columns=close.columns).astype(float).ffill()
    evl = evl[evl["report_nm"].astype(str).apply(lambda z: any(w in z for w in EV_WORDS))]
    ev = {str(k): sorted(v.astype(str).str.replace(r"\D", "", regex=True).str[:8]) for k, v in evl.groupby(evl["ticker"].astype(str))["rcept_dt"]}

    hcon = sqlite3.connect(f"file:{L.DB}?mode=ro", uri=True)
    partial, dbl, didx = L.build_gates(hcon, dates)
    excl = partial | dbl
    s = LV.ls_t1_scores(hcon); hcon.close()
    s = s[s["run_id"].astype(str) <= str(a.asof)]          # --asof 뒤의 run 은 쓰지 않는다(뒷날 run 이 asof 날 앵커로 끌려오지 않게)
    reg = L.REG_DATE.get(LV.MODEL)
    keep_daily = L.dedupe_by_anchor(s, didx, excl, reg=reg)
    keep_weekly = LV.weekly_subset(keep_daily, didx, dates)
    drops = {d.strip() for d in a.drop.split(",") if d.strip()}
    D = dict(close=close, off=off, stale=stale, sh=sh, ev=ev, s=s, keep_daily=keep_daily, keep_weekly=keep_weekly, didx=didx, excl=excl, reg=reg,
             base_cols=base_cols, L=L, LV=LV, kind_fn=O.jump_kind, after_asof=len(full.index) - len(dates))
    return core(D, a.asof, drops=drops, want_list=a.list, show=a.show)


if __name__ == "__main__":
    sys.exit(main())
