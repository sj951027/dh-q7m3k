# -*- coding: utf-8 -*-
"""verdict_lv_e_official_close_20261224.py — lv_e(짝 lv_b) 2차 창 판정의 **공식 종가 병기 값** (읽기 전용 · P36 · D92)

준비 2026-12-24 — **lv_e 2차 창 값을 보기 전에 썼다.** 규칙: research/DRAFT_official_close_ls_t1_lv_e_20261224.md 2부 = D92(조정을 가르는 법은 ls_t1 과 같은 기준 — D90·D91·D93) · 바탕 D74·D77.
  정본 도구 = `research/verdict_lv_e_w2_20261116.py`(고치지 않는다). 그 파일은 최상위에서 바로 계산하므로 import 하지 않고 **글을 ast 로 읽어 함수 정의만**
  (FUNCS) 꺼내 우리가 준 이름공간에서 실행한다 → 계산식이 도구와 같은 글이다. 공식 종가 쪽은 그 이름공간의 `fwd_ret` 하나만 바꾼다.
  칸 = 종목 × 앵커 × h(20 주지표 · 10 재현 조건 · 5 보조) · 모델 둘(lv_e · lv_b). 시세는 본표만(`lb.load_ohlcv`).
  표본·상한 32%·최소 조건은 DB 종가 기준, 두 종가에 같은 표본(D92 ②) — 앵커 집합·시장별 종목 수·최소 조건(서로 다른 값 3개 포함) 통과 여부가 두 종가에서 다르면 멈춘다(종료 3).
  칸마다 공식 종가 수익을 쓰되, 빈 칸·다시 안 받아진 행·조정이 확인된 칸(주식수·공시·수동 대조)만 DB 수익(갈래 이름은 ls_t1 스크립트의 CATS).

기본 출력은 **개수만**. 값은 `--show`(판정 날, 독립 계산을 받은 뒤) — 관문: 유효 앵커 40 미만이면 값 없음 → h20·h10 에 '근거 없는 이어짐'이 1건이라도 있으면 종료 4
  → 결정으로 정해진 뺀 값(창 안 결손일 D50·D84·D95 는 --drop · 회전율 90% 미만 run D89 는 --drop-set)이 인자에 빠져 있으면 종료 2 → 통과.
0-diff: ① 1차 창(20260901~ · --asof 20261103 — 값은 VERDICT_20261104_lv_e.md 에 공개) 도구 출력과 이 스크립트의 DB 종가 계산 ② 이 창의 유효 앵커·완결 개수 ③ --show 때 이 창의 값.
  도구 출력은 변수에만 담고 '일치/불일치'만 찍는다. 불일치면 종료 3.

사용: python -X utf8 research/verdict_lv_e_official_close_20261224.py --asof YYYYMMDD [--start 20261104] [--drop a,b,c] [--drop-set a,b,c] [--list] [--show]
  --drop      날짜마다 **하나씩 따로** 뺀 묶음(결손일 — D50·D84·D95)
  --drop-set  여러 날을 **한꺼번에** 뺀 묶음 하나(회전율 90% 미만 run — D89)
종료 코드: 0 끝 · 2 자료·인자가 맞지 않아 멈춤 · 3 0-diff 또는 같은 표본 확인 실패 · 4 근거 없는 이어짐이 남아 값을 내지 않음
"""
import argparse
import ast
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO)); sys.path.insert(0, str(HERE))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from verdict_ls_t1_official_close_20261224 import (CATS, CONT, EV_WORDS, MANUAL_ADJ, USE_DB, classify_cell,   # noqa: E402  규칙은 한 곳에(복사 금지)
                                                   event_match, manual_match, share_match, window_split)      # noqa: E402,F401
from verdict_v32a_official_close_20261220 import LABEL_ORDER, asof_ok, jump_kind, load_official              # noqa: E402
from lib.verdict_util import missing_in, parse_drop                                                          # noqa: E402

TOOL = HERE / "verdict_lv_e_w2_20261116.py"
FUNCS = ("boot_ci", "keep_set", "fwd_ret", "per_anchor_ic", "weekly", "week_block_ci")
CONSTS = ("BOOT", "MID", "PAIR", "DEN_PRE")
W2_START = "20261104"                          # 2차 창 시작(도구 --start 기본값과 같다)
W1_START, W1_ASOF = "20260901", "20261103"     # 1차 창(공개된 값) — 0-diff 용
GOAL = 40                                      # 유효 앵커 조건(VERDICT_RULES §1)
HS_ALL, HS_JUDGE = (20, 10, 5), (20, 10)
COV_MIN = 0.9                                  # 사전등록 §4 · D89
WEEK_MIN = 0.6                                 # VERDICT_RULES §1
# 11/18 은 결손일처럼 적지만(D84) 결손일 표(verdict_util.MISSING_DAYS)에 넣는 일은 12월 판정 3건 뒤라 여기서만 더한다. 표에 들어가면 이 줄은 겹칠 뿐이다.
D84_DAYS = {"20261118": "수급 대량 실패로 하루 묵은 입력 — D84"}


class ToolChanged(RuntimeError):
    """정본 도구에서 필요한 함수·상수를 찾지 못했다."""


# ── 정본 도구의 함수 꺼내기 ──────────────────────────────────────────────
def tool_code(text, funcs=FUNCS, consts=CONSTS):
    """도구 글 → (함수 정의만 담은 코드, {상수: 값}). 최상위에 그 이름이 정확히 한 번 있어야 한다. 아니면 ToolChanged."""
    tree = ast.parse(text)
    got = {}
    for nd in tree.body:
        if isinstance(nd, ast.FunctionDef) and nd.name in funcs:
            if nd.name in got:
                raise ToolChanged(f"함수 {nd.name} 정의가 둘 이상이다")
            got[nd.name] = nd
    lack = [f for f in funcs if f not in got]
    if lack:
        raise ToolChanged(f"정본 도구에 함수가 없다(이름이 바뀌었나): {lack}")
    cv = {}
    for nd in tree.body:
        if isinstance(nd, ast.Assign) and len(nd.targets) == 1 and isinstance(nd.targets[0], ast.Name) and nd.targets[0].id in consts:
            cv[nd.targets[0].id] = ast.literal_eval(nd.value)
    lack = [c for c in consts if c not in cv]
    if lack:
        raise ToolChanged(f"정본 도구에 상수가 없다: {lack}")
    return compile(ast.Module(body=[got[f] for f in funcs], type_ignores=[]), str(TOOL), "exec"), cv


def make_ns(code, consts, close, LV, didx, excl, lb, **over):
    """도구 함수들이 쓰는 전역 이름을 채운 이름공간. over 로 바꿔 넣는다(시험의 BOOT · 공식 종가의 fwd_ret)."""
    ns = dict(np=np, pd=pd, lb=lb, close=close, N=len(close.index), LV=LV, didx=didx, excl=excl,
              pct=close.pct_change(fill_method=None).abs(), **consts)
    exec(code, ns)
    ns.update(over)
    return ns


# ── 순수 함수 ────────────────────────────────────────────────────────────
def window_ok(start, asof):
    """값을 낼 수 있는 창인가. 1차 창 시작으로 2차 창 앵커까지 끌어다 40을 채우는 길을 막는다(2차 창 값이 40 전에 새지 않게)."""
    return not (str(start) < W2_START <= str(asof))


def missing_days(keep):
    """유효 앵커 안의 결손일 → {날짜: 까닭}. 표(lowvol) + D84 의 11/18."""
    out = {d: w for d, w in D84_DAYS.items() if d in keep}
    out.update(missing_in("lowvol", keep))
    return dict(sorted(out.items()))


def lack_drops(miss, low, drops, drop_set):
    """결정으로 '뺀 값'을 내기로 했는데 인자에 없는 것 → [글]. 결손일은 --drop(하루씩), 회전율 미달 run 은 --drop-set(한 묶음)."""
    a, b = sorted(set(miss) - set(drops)), sorted(set(low) - set(drop_set))
    return ([f"--drop 에 없는 결손일 {','.join(a)}"] if a else []) + ([f"--drop-set 에 없는 회전율 90% 미만 run {','.join(b)}"] if b else [])


def show_gate(show, n_valid, n_cont, win_ok=True, lack=()):
    """값을 내도 되나 → (낼지, 종료 코드, 안 내는 까닭). lack = lack_drops() 결과."""
    if not show:
        return False, 0, "값은 출력하지 않았다(--show 없음). 판정 날, 독립 계산을 받은 뒤에 --show 로 본다."
    if not win_ok:
        return False, 2, f"값은 출력하지 않았다 — 2차 창({W2_START}~)보다 앞에서 시작하면서 --asof 가 2차 창에 들어간다(창이 섞인다)."
    if n_valid < GOAL:
        return False, 0, f"값은 출력하지 않았다(유효 앵커 {n_valid}/{GOAL} — 판정 아님)."
    if n_cont > 0:
        return False, 4, (f"값은 출력하지 않았다 — 판정에 쓰는 h20·h10 칸에 '근거 없는 이어짐'이 {n_cont}건 남아 있다(D91 ③ · D92). "
                          "건수만 사용자에게 알리고 처리를 묻는다.")
    if lack:
        return False, 2, (f"값은 출력하지 않았다 — 결정으로 정해진 뺀 값이 인자에 빠져 있다: {' · '.join(lack)}. "
                          "빠진 채로는 묶음끼리 견줄 수 없다(D89·D92) — 인자에 더해 다시 돌린다.")
    return True, 0, ""


def drop_why(d, h, keep, didx, N, lb):
    """그 run 을 그 h 에서 뺄 수 있나 → None(뺀다) 또는 '계산 대상 없음'의 까닭. keep = 유효 앵커(고른 뒤에 뺀다)."""
    if d not in keep:
        return "유효 앵커가 아니다 → 계산 대상 없음"
    end = lb.anchor(d, didx) + lb.ENTRY_LAG + h
    return None if end < N else f"유효 앵커이지만 그 창이 아직 안 닫혔다(앞으로 {end - N + 1}거래일 뒤) → 계산 대상 없음"


def drop_bundles(drops, drop_set, keep, didx, N, lb, hs=HS_JUDGE):
    """[(이름, 종류 'day'|'set', {h: (뺄 날 목록, [(날, 까닭)])})]. --drop 은 날짜마다 하나씩, --drop-set 은 한 묶음."""
    out = []
    todo = [(f"{d} 하루를 뺀 값", "day", [d]) for d in sorted(set(drops))]
    if drop_set:
        ds = sorted(set(drop_set)); todo.append((f"{len(ds)}일을 한꺼번에 뺀 값({','.join(ds)})", "set", ds))
    for name, kind, days in todo:
        plan = {}
        for h in hs:
            why = [(d, drop_why(d, h, keep, didx, N, lb)) for d in days]
            plan[h] = ([d for d, w in why if w is None], [(d, w) for d, w in why if w is not None])
        out.append((name, kind, plan))
    return out


def label_of(b, denoms):
    """VERDICT_RULES §2 라벨(위에서부터 첫 번째로 맞는 것) → (라벨, 미달 항목). b = bundle() 결과. lv_e 는 사후 출신(h10 재현)·짝 있음. 보정은 준 분모 모두에서 맞아야 한다."""
    s, r, p = b["h20"], b["h10"], b["pair"][20]
    if s is None:
        return "판정불가", ["h20 표본 없음"]
    lo, hi = s["ci"]
    if hi < 0:
        full = all(s["bonf"][d][1] < 0 for d in denoms) and s["wb"][1] < 0
        return ("역작동(유의)", []) if full else ("역작동(유의 아님)", ["보정 또는 주블록 구간이 0 을 걸침"])
    if lo > 0:
        miss = []
        if s["wpos"] < WEEK_MIN: miss.append("주별 양 60% 미만")
        miss += [f"보정(분모 {d}) 하단 ≤ 0" for d in denoms if not s["bonf"][d][0] > 0]
        if r is None or not r["ci"][0] > 0: miss.append("h10 재현 안 됨")
        if p is None or not p["ci"][0] > 0: miss.append("짝 차이 하단 ≤ 0")
        if not s["wb"][0] > 0: miss.append("주블록이 0 을 걸침")
        return ("기움", miss) if miss else ("유의", [])
    if s["ic"] > 0.03 and lo > -0.02:
        return "기움", ["날짜 구간이 0 을 걸침(IC > +0.03 · 하단 > −0.02)"]
    return "노이즈", ["날짜 구간이 0 을 걸침"]


def lowest(labels):
    """가장 낮은 라벨(역작동(유의) < 역작동(유의 아님) < 노이즈 < 기움 < 유의). 하나라도 판정불가면 판정불가."""
    if any(x not in LABEL_ORDER for x in labels):
        return "판정불가"
    return min(labels, key=LABEL_ORDER.index)


def promo_ok(b):
    """승격 조건(짝 lv_e − lv_b 의 h20 날짜 구간 하단 > 0) — 한 종가."""
    p = b["pair"][20]
    return p is not None and p["ci"][0] > 0


# ── 묶음 통계(구간 함수는 도구의 것) ─────────────────────────────────────
def _stat(ns, sr, denoms=()):
    if len(sr) == 0:
        return None
    w = ns["weekly"](sr)
    out = dict(n=len(sr), ic=float(sr.mean()), ci=ns["boot_ci"](sr.values), wpos=float((w > 0).mean()), nw=len(w), wb=ns["week_block_ci"](sr), bonf={}, wb_bonf={})
    for dn in denoms:
        a = 0.05 / dn
        out["bonf"][dn] = ns["boot_ci"](sr.values, 100 * a / 2, 100 * (1 - a / 2))
        out["wb_bonf"][dn] = ns["week_block_ci"](sr, lo=100 * a / 2, hi=100 * (1 - a / 2))
    return out


def bundle(ns, series, denoms, plan=None):
    """series = {(모델, h): 앵커별 IC}. plan = {h: (뺄 날, …)} — 앵커를 고른 뒤 두 모델에서 같은 날을 뺀다. 구간은 도구의 함수로."""
    def cut(mid, h):
        sr = series[(mid, h)]
        return sr if plan is None else sr.drop(labels=[d for d in plan[h][0] if d in sr.index])
    E, B = ns["MID"], ns["PAIR"]
    out = dict(h20=_stat(ns, cut(E, 20), denoms), h10=_stat(ns, cut(E, 10)), ref={h: _stat(ns, cut(B, h)) for h in HS_JUDGE}, pair={})
    for h in HS_JUDGE:
        a, b = cut(E, h), cut(B, h); cm = a.index.intersection(b.index)
        out["pair"][h] = _stat(ns, pd.Series((a[cm] - b[cm]).values, index=cm)) if len(cm) >= 3 else None
    return out


# ── 도구 출력 읽기(변수에만 — 화면·파일에 남기지 않는다) ─────────────────
def run_tool(start, asof):
    """정본 도구를 --perm 0 으로 돌려 표준 출력을 돌려준다. 실패하면 None(출력 원문은 어디에도 찍지 않는다)."""
    r = subprocess.run([sys.executable, "-X", "utf8", str(TOOL), "--perm", "0", "--start", start, "--asof", asof],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO))
    return r.stdout if r.returncode == 0 else None


def parse_counts(txt):
    """(lv_e 유효 앵커, lv_b 유효 앵커, 공통, 완결 h20, 완결 h10) — 못 읽으면 None."""
    a = re.search(r"^\[창\].*?유효 앵커 (\d+)개", txt or "", re.M)
    b = re.search(r"^\[짝\] lv_b 유효 앵커 (\d+)개 · 공통 (\d+)개", txt or "", re.M)
    c = re.search(r"^\[완결\] h20 완결 앵커 (\d+) · h10 완결 (\d+)", txt or "", re.M)
    return tuple(int(x) for x in (a[1], b[1], b[2], c[1], c[2])) if a and b and c else None


_CI = r"\[([+-][\d.]+),([+-][\d.]+)\]"


def parse_vals(txt):
    """도구 ①②③ 절의 n·평균·날짜 구간을 **찍힌 글자 그대로** → {(이름, h): (n, 평균, 하단, 상단)}. 이름 = lv_e · lv_b · pair."""
    out = {}
    sec = {m[1]: m[2] for m in re.finditer(r"^=== ([①②③④]).*?\n(.*?)(?=^=== |\Z)", txt or "", re.M | re.S)}
    for ln in sec.get("①", "").splitlines():
        m = re.match(r"  (lv_[eb])\S*\s+n=\s*(\d+) \[.*?IC ([+-][\d.]+) .*?CI95" + _CI, ln)
        if m: out[(m[1], 20)] = (int(m[2]), m[3], m[4], m[5])
    for ln in sec.get("②", "").splitlines():
        m = re.match(r"  (lv_[eb])\S*\s+h10: n=(\d+)  IC ([+-][\d.]+)  CI95" + _CI, ln)
        if m: out[(m[1], 10)] = (int(m[2]), m[3], m[4], m[5])
    for ln in sec.get("③", "").splitlines():
        m = re.match(r"  h(\d+) 각자 유니버스: n=(\d+)  diff ([+-][\d.]+)  CI95" + _CI, ln)
        if m: out[("pair", int(m[1]))] = (int(m[2]), m[3], m[4], m[5])
    return out


def my_vals(b):
    """bundle(뺀 것 없음) → parse_vals 와 같은 꼴."""
    f = lambda s: None if s is None else (s["n"], f"{s['ic']:+.4f}", f"{s['ci'][0]:+.4f}", f"{s['ci'][1]:+.4f}")
    got = {("lv_e", 20): f(b["h20"]), ("lv_e", 10): f(b["h10"]), ("lv_b", 20): f(b["ref"][20]), ("lv_b", 10): f(b["ref"][10]),
           ("pair", 20): f(b["pair"][20]), ("pair", 10): f(b["pair"][10])}
    return {k: v for k, v in got.items() if v is not None}


def all_series(ns, start, hs=HS_JUDGE):
    return {(mid, h): ns["per_anchor_ic"](mid, start, h=h) for mid in (ns["MID"], ns["PAIR"]) for h in hs}


def done_count(keep, didx, N, h, lb):
    return sum(1 for r in keep if lb.anchor(r, didx) + lb.ENTRY_LAG + h < N)


def sample_table(ns, start, h):
    """{(모델, run, 시장): (쓴 종목 수, 최소 조건 통과)} — per_anchor_ic 의 표본 조건을 그 이름공간의 수익으로 잰 것."""
    lb, out = ns["lb"], {}
    for mid in (ns["MID"], ns["PAIR"]):
        s, keep = ns["keep_set"](mid, start)
        for rid, g in s.groupby("run_id"):
            if rid not in keep or rid in ns["excl"]: continue
            t = lb.anchor(rid, ns["didx"])
            if t is None or t + lb.ENTRY_LAG + h >= ns["N"]: continue
            fwd = ns["fwd_ret"](t, h)
            for mk, gm in g.groupby("market"):
                sc = gm.set_index("ticker")["score"].astype(float); b = fwd.reindex(sc.index); m = sc.notna() & b.notna()
                out[(mid, rid, mk)] = (int(m.sum()), bool(m.sum() >= lb.MIN_GROUP and sc[m].nunique() >= 3 and b[m].nunique() >= 3))
    return out


# ── 계산(자료는 바깥에서 받는다 — 시험이 꾸민 자료로 부른다) ────────────
def core(D, start, asof, drops=(), drop_set=(), want_list=False, show=False, P=print):
    """D: code·consts(tool_code 결과) · close·off·stale·sh(날짜×종목) · ev{종목: [접수일]} · LV(run_id·market·ticker·model_id·score) · didx · excl · lb ·
    den_real · cov_fn(lv_e 행, run 목록)→{run: 커버리지} · tool_fn()→도구 출력 글(같은 창·같은 --asof) · kind_fn · manual(없으면 MANUAL_ADJ) · miss_fn(없으면 missing_days) · after_asof · boot(시험용). 반환 = 종료 코드."""
    close, off, stale, sh, ev, lb, didx = D["close"], D["off"], D["stale"], D["sh"], D["ev"], D["lb"], D["didx"]
    kind_fn, manual = D.get("kind_fn", jump_kind), D.get("manual", MANUAL_ADJ)
    dates = list(close.index); N = len(dates)
    over = {"BOOT": D["boot"]} if D.get("boot") else {}
    db = make_ns(D["code"], D["consts"], close, D["LV"], didx, D["excl"], lb, **over)
    MID, PAIR = db["MID"], db["PAIR"]
    denoms = sorted({db["DEN_PRE"], D["den_real"]})
    C, Oa, St, Sh = close.to_numpy(float), off.to_numpy(float), stale.to_numpy(bool), sh.to_numpy(float)
    col = {t: j for j, t in enumerate(close.columns)}
    cache = {}

    def split(t, h):
        """(공식 종가 쪽 수익, {종목: 갈래}) — 표본(NaN 자리)은 도구의 fwd_ret(DB) 그대로."""
        if (t, h) not in cache:
            e, x = t + lb.ENTRY_LAG, t + lb.ENTRY_LAG + h
            fd = db["fwd_ret"](t, h); out = fd.copy(); cat = {}
            for tk in fd.index[fd.notna()]:
                j = col[tk]
                k = classify_cell(C, Oa, St, Sh, ev.get(tk, ()), dates, e, x, j, kind_fn, manual_day=(manual.get(tk) or (None,))[0])
                cat[tk] = k
                if k not in USE_DB:
                    out[tk] = Oa[x, j] / Oa[e, j] - 1
            cache[(t, h)] = (out, cat)
        return cache[(t, h)]

    of = dict(db); exec(D["code"], of); of.update(over)      # 같은 자료 · 같은 글, 전역만 따로
    of["fwd_ret"] = lambda t, h: split(t, h)[0]

    s_e, keep_e = db["keep_set"](MID, start); s_b, keep_b = db["keep_set"](PAIR, start)
    mine_n = (len(keep_e), len(keep_b), len(keep_e & keep_b), done_count(keep_e, didx, N, 20, lb), done_count(keep_e, didx, N, 10, lb))

    # ② 이 창의 개수가 도구와 같은가
    txt = D["tool_fn"]()
    ok = parse_counts(txt) == mine_n
    P(f"[0-diff] 이 창(--start {start} · --asof {asof}) 유효 앵커(lv_e·lv_b·공통)·완결 h20·h10 개수: 정본 도구와 {'일치' if ok else '불일치'}")
    if not ok:
        P("  개수가 정본 도구와 다르다(또는 도구 출력을 못 읽었다) — 멈춘다."); return 3
    # 같은 표본(D92 ②)
    smp = {h: sample_table(db, start, h) for h in HS_ALL}
    for h in HS_ALL:
        if smp[h] != sample_table(of, start, h):
            P(f"  h{h}: 두 종가의 표본(앵커·시장별 종목 수·최소 조건)이 다르다 — 멈춘다."); return 3
    P("[같은 표본] h20·h10·h5 모두 두 종가의 앵커·시장별 종목 수·최소 조건 통과가 같다")

    # 개수
    P(f"\n[개수] 시작 {start} · 가격 마지막 {dates[-1]}(시세 표에는 --asof 뒤로 {D.get('after_asof', 0)}거래일이 더 있다) · 분모 사전등록 {db['DEN_PRE']}·실측 {D['den_real']}")
    P(f"  유효 앵커 lv_e {len(keep_e)} · lv_b {len(keep_b)} · 공통 {len(keep_e & keep_b)}" + (f" [{min(keep_e)}~{max(keep_e)}]" if keep_e else "") +
      f" · {'판정 조건(40) 충족' if len(keep_e) >= GOAL else f'{len(keep_e)}/{GOAL} — 판정 아님'}")
    notes, cont_cells = [], set(); n_cont = 0
    for h in HS_ALL:
        for mid, s, keep in ((MID, s_e, keep_e), (PAIR, s_b, keep_b)):
            tot = {k: 0 for k in CATS}; n_all = n_over = n_nojump = n_table = n_score = n_end = nanch = n_weak = 0
            for (m_, _, _), (_, passed) in smp[h].items():
                n_weak += (m_ == mid) and not passed
            for rid, g in s.groupby("run_id"):
                if rid not in keep: continue
                t = lb.anchor(rid, didx)
                if t is None or t + lb.ENTRY_LAG + h >= N: continue
                nanch += 1; cat = split(t, h)[1]
                n_all += len(g)
                n_table += int((~g.ticker.isin(col)).sum())
                g = g[g.ticker.isin(col)]; n_score += int(g.score.isna().sum()); tks = list(g.ticker[g.score.notna()])
                e, x = t + lb.ENTRY_LAG, t + lb.ENTRY_LAG + h
                f_, o_, nj_ = window_split(close[tks], db["pct"][tks], e, x, lb.JUMP_CAP)
                n_over += o_; n_nojump += nj_; n_end += int(f_.isna().sum()) - o_ - nj_
                for tk in tks:
                    if tk in cat:
                        tot[cat[tk]] += 1
                        if cat[tk] != "공식": notes.append((h, rid, mid, tk, cat[tk]))
                        if cat[tk] == CONT and h in HS_JUDGE: cont_cells.add((h, rid, tk))
            P(f"  h{h} {mid}: 창 닫힌 앵커 {nanch} · 점수 행 {n_all:,} = 표본 칸 {sum(tot.values()):,} + 상한 32% 를 넘어 빠진 칸 {n_over:,} + 등락을 잴 수 없어 빠진 칸 {n_nojump:,}"
              f" + 본표에 시세가 없어 표본 밖인 칸 {n_table:,} + 사는 날·파는 날 종가가 비어 빠진 칸 {n_end:,} + 점수 빈 칸 {n_score:,}" + (f" · 최소 조건에 못 미친 시장 {n_weak}" if n_weak else ""))
            P("       " + " · ".join(f"{k} {tot[k]:,}" for k in CATS))
            if h in HS_JUDGE: n_cont += tot[CONT]
    P(f"  → [D91 ③ · D92] h20·h10 '근거 없는 이어짐' 칸: {n_cont}건(lv_e·lv_b 따로 셈) · 종목×앵커×h 로는 {len(cont_cells)}건")

    cov = D["cov_fn"](s_e, sorted(keep_e)); low = sorted(r for r, v in cov.items() if not v >= COV_MIN)
    P(f"\n[회전율 커버리지] 직전 20거래일 volume·shares 가 있는 lv_e 종목 비율(도구 ⑥ 과 같은 셈) — 유효 앵커 {len(cov)}개 중 90% 미만 {len(low)}개" +
      (": " + " · ".join(f"{r} {100 * cov[r]:.1f}%" for r in low) if low else ""))
    if low or drop_set:
        ds = set(drop_set)
        P(f"  --drop-set 과 견주기: 90% 미만인데 묶음에 없는 run {sorted(set(low) - ds) or '없음'} · 묶음에 있는데 90% 미만이 아닌 run {sorted(ds - set(low)) or '없음'}")

    miss = D.get("miss_fn", missing_days)(keep_e)
    P("\n[결손일] 유효 앵커 안: " + (" · ".join(f"{d}({w})" for d, w in miss.items()) or "없음"))
    lack = lack_drops(miss, low, drops, drop_set)
    if lack: P(f"  ★ 뺀 값을 내야 하는데 인자에 빠진 것: {' · '.join(lack)} — 이대로면 --show 여도 값을 내지 않는다.")

    bundles = drop_bundles(drops, drop_set, keep_e, didx, N, lb)
    P("\n[뺀 값 계획] 유효 앵커를 고른 뒤에 뺀다(lv_e·lv_b 같은 날)" + ("" if bundles else " — 없음"))
    for name, kind, plan in bundles:
        for h in HS_JUDGE:
            out_, why = plan[h]
            if kind == "day":
                P(f"  {name} · h{h}: " + ("이 하루를 뺀 값을 낸다(--show 때)" if out_ else why[0][1]))
            else:
                P(f"  {name} · h{h}: " + (f"창이 닫힌 {len(out_)}일({','.join(out_)})을 한꺼번에 뺀 값을 낸다(--show 때)" if out_ else "계산 대상 없음"))
                for d, w in why: P(f"       {d}: {w}")
    if want_list:
        P("\n[목록] h · 앵커 · 모델 · 종목 · 갈래 (공식 종가 수익을 그대로 쓰지 않았거나 확인 안 된 칸 — 값 없음)")
        for r in sorted(notes): P("   ", *r)

    go, code, msg = show_gate(show, len(keep_e), n_cont, window_ok(start, asof), lack)
    if not go:
        P("\n" + msg); return code

    # 값 — 여기부터는 판정 날에만
    ser = {"DB 종가": all_series(db, start), "공식 종가": all_series(of, start)}
    for k in ser["DB 종가"]:
        if list(ser["DB 종가"][k].index) != list(ser["공식 종가"][k].index):
            P(f"  {k}: 두 종가의 앵커가 다르다 — 멈춘다."); return 3
    inc = {c: bundle(db, ser[c], denoms) for c in ser}
    ok = parse_vals(txt) == my_vals(inc["DB 종가"])
    P(f"\n[0-diff] 이 창의 h20·h10·짝 h20·h10 (n·평균·날짜 구간): 정본 도구와 {'일치' if ok else '불일치'}")
    if not ok:
        P("  DB 종가 값이 정본 도구와 다르다 — 값을 내지 않고 멈춘다."); return 3

    ci = lambda c: f"[{c[0]:+.4f},{c[1]:+.4f}]"

    def lines(cname, b, plan):
        def tag(h):
            return "" if plan is None or plan[h][0] else " (이 h 는 계산 대상 없음 — 넣은 값과 같다)"
        s, r = b["h20"], b["h10"]
        if s is None: P(f"  {cname} h20: 표본 없음")
        else:
            P(f"  {cname} h20: n={s['n']}  IC {s['ic']:+.4f}  CI95{ci(s['ci'])}  주별양 {100 * s['wpos']:.0f}%({s['nw']}주)" +
              "".join(f"  Bonf(분모 {d}){ci(s['bonf'][d])}" for d in denoms) + f"  주블록({s['wb'][2]}){ci(s['wb'])}" + tag(20))
        P(f"  {cname} h10 재현: " + ("표본 없음" if r is None else f"n={r['n']}  IC {r['ic']:+.4f}  CI95{ci(r['ci'])}  주별양 {100 * r['wpos']:.0f}%  주블록({r['wb'][2]}){ci(r['wb'])}" + tag(10)))
        for h in HS_JUDGE:
            p = b["pair"][h]
            P(f"  {cname} 짝 lv_e−lv_b h{h}: " + ("공통 앵커 부족" if p is None else f"n={p['n']}  차이 {p['ic']:+.4f}  CI95{ci(p['ci'])}  주별양 {100 * p['wpos']:.0f}%  주블록({p['wb'][2]}){ci(p['wb'])}" + tag(h)))
        lab, miss = label_of(b, denoms)
        P(f"  {cname} 라벨: {lab}" + (f" — {' · '.join(miss)}" if miss else "") + f"  |  승격 조건(짝 h20 하단 > 0): {'충족' if promo_ok(b) else '미충족'}")
        return lab, promo_ok(b)

    res = []                                                  # (종류, 라벨, 승격 조건)
    P("\n=== 넣은 값(정본 표본) ===")
    for c in ser: res.append(("inc",) + lines(c, inc[c], None))
    for name, kind, plan in bundles:
        P(f"\n=== {name} ===")
        if not any(plan[h][0] for h in HS_JUDGE):
            P("  h20·h10 모두 계산 대상 없음 — 넣은 값과 같다"); continue
        for c in ser:
            left = [len(ser[c][(MID, h)].index.difference(pd.Index(plan[h][0]))) for h in HS_JUDGE if plan[h][0]]
            if min(left) < 2:
                P(f"  {c}: 빼고 나면 앵커가 2개 미만 — 구간 산출 불가"); continue
            res.append((kind,) + lines(c, bundle(db, ser[c], denoms, plan), plan))

    P("\n=== 라벨 모음 (VERDICT_RULES §2 · 확정은 사용자) ===")
    steps = [("넣은 값 · 두 종가", {"inc"})]
    if any(k == "set" for k, _, _ in res): steps.append(("+ 한꺼번에 뺀 묶음(D89)", {"inc", "set"}))
    for nm, ks in steps:
        P(f"  {nm}: 낮은 쪽 {lowest([l for k, l, _ in res if k in ks])} · 승격 조건 {'충족' if all(p for k, _, p in res if k in ks) else '미충족'}(모두 충족해야 충족)")
    fin = lowest([l for k, l, _ in res if k != "day"])         # D99 — 결손일을 하루씩 뺀 값은 라벨에 쓰지 않는다
    P(f"  가장 낮은 쪽: {fin} — 확정은 사용자.")
    day = [l for k, l, _ in res if k == "day"]
    if day:
        P(f"  참고(D99 — 라벨·승격 조건에 쓰지 않음): 결손일을 하루씩 뺀 값의 라벨은 위와 {'모두 같다' if all(l == fin for l in day) else '다른 것이 있다 → 판정문에 그대로 적는다'}")
    return 0


# ── 자료 읽기(읽기 전용) ─────────────────────────────────────────────────
def coverage(ocon, s_e, rids, dates, didx, lb):
    """run 별 회전율 커버리지 — 도구 ⑥ 과 같은 셈(앵커 포함 직전 20거래일에 volume·shares 가 각각 하나라도 있는 lv_e 종목의 비율)."""
    out = {}
    for rid in rids:
        te = set(s_e[s_e.run_id == rid].ticker); t = lb.anchor(rid, didx)
        q = pd.read_sql("SELECT ticker, COUNT(volume) nv, COUNT(shares) ns FROM daily_ohlcv WHERE date BETWEEN ? AND ? GROUP BY ticker", ocon, params=(dates[max(0, t - 19)], dates[t]))
        q["ticker"] = q.ticker.astype(str).str.zfill(6); ok = q.set_index("ticker").reindex(sorted(te))
        out[rid] = float(((ok.nv > 0) & (ok.ns > 0)).mean()) if te else float("nan")
    return out


def first_window_ok(code, consts, full, LV, excl, lb, ocon):
    """① 1차 창(공개된 값) — 도구 출력과 DB 종가 계산이 같은가 → {항목: 참/거짓}. 값은 돌려주지 않는다."""
    close = full.loc[:W1_ASOF]; dates = list(close.index); didx = {d: i for i, d in enumerate(dates)}
    ns = make_ns(code, consts, close, LV[LV.run_id <= W1_ASOF], didx, excl, lb)
    txt = run_tool(W1_START, W1_ASOF)
    s_e, ke = ns["keep_set"](ns["MID"], W1_START); _, kb = ns["keep_set"](ns["PAIR"], W1_START)
    theirs, mine = parse_vals(txt), my_vals(bundle(ns, all_series(ns, W1_START), ()))
    same = lambda k: k in mine and theirs.get(k) == mine[k]
    cov = coverage(ocon, s_e, sorted(ke), dates, didx, lb)
    m = re.search(r"to20 커버리지.*?최소 ([\d.]+)% .*?90% 미만 run (\d+)개", txt or "")
    return {"유효 앵커·완결 개수": parse_counts(txt) == (len(ke), len(kb), len(ke & kb), done_count(ke, didx, len(dates), 20, lb), done_count(ke, didx, len(dates), 10, lb)),
            "h20(lv_e·lv_b)": same(("lv_e", 20)) and same(("lv_b", 20)), "h10(lv_e·lv_b)": same(("lv_e", 10)) and same(("lv_b", 10)),
            "짝 h20": same(("pair", 20)), "짝 h10": same(("pair", 10)),
            "회전율 커버리지(최소·90% 미만 개수)": bool(m) and (m[1], int(m[2])) == (f"{100 * min(cov.values()):.1f}", sum(not v >= COV_MIN for v in cov.values()))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asof", required=True, help="YYYYMMDD — 시세·주식수·점수·공시를 이 날까지 자른다(공식 종가가 채워진 마지막 날)")
    ap.add_argument("--start", default=W2_START, help="창 시작 run_id(기본 = 2차 창)")
    ap.add_argument("--drop", default=None, help="날짜마다 하나씩 따로 뺀 묶음(쉼표)")
    ap.add_argument("--drop-set", default=None, help="여러 날을 한꺼번에 뺀 묶음 하나(쉼표 — D89)")
    ap.add_argument("--list", action="store_true", help="h·앵커·모델·종목·갈래 목록(비율·수익 없음)")
    ap.add_argument("--show", action="store_true", help="값·라벨을 낸다 — 판정 날에만")
    a = ap.parse_args()
    try:
        drops, dset = parse_drop(a.drop), parse_drop(a.drop_set); parse_drop(a.asof); parse_drop(a.start)
    except ValueError as e:
        ap.error(str(e))
    try:
        code, consts = tool_code(TOOL.read_text(encoding="utf-8"))
    except ToolChanged as e:
        print(f"[멈춤] {e}"); return 3

    import leaderboard as lb
    full, _ = lb.load_ohlcv()                                 # 본표만(정본 도구와 같다)
    close = full.loc[:a.asof]; dates = list(close.index)
    off, stale, flows_last = load_official(lb, close.index, close.columns)
    filled = asof_ok(a.asof, flows_last)
    print(f"[자료] --asof {a.asof} · 자른 시세 마지막 {dates[-1]} · 수급표 마지막 {flows_last} · 공식 종가 채워짐 {'예' if filled else '아니오'} · 본표 종목 {close.shape[1]:,}")
    if not filled:
        print("  --asof 날의 공식 종가가 아직 없다(수급표에 그 다음 거래일 행이 없다) — 멈춘다."); return 2

    hcon = sqlite3.connect(f"file:{REPO / 'history.db'}?mode=ro", uri=True)
    partial, dbl, didx = lb.build_gates(hcon, dates); excl = partial | dbl
    LV = pd.read_sql("SELECT run_id, market, ticker, model_id, lowvol_score AS score FROM lowvol_scores WHERE model_id IN (?,?)", hcon, params=[consts["MID"], consts["PAIR"]])
    den = hcon.execute("SELECT COUNT(DISTINCT model_id) FROM lowvol_scores WHERE run_id <= ?", [a.asof]).fetchone()[0]
    hcon.close()
    LV["ticker"] = LV.ticker.astype(str).str.zfill(6); LV["run_id"] = LV.run_id.astype(str); LV["market"] = LV.market.str.lower()

    ocon = sqlite3.connect(f"file:{Path(lb.OHLCV_DB)}?mode=ro", uri=True)
    w1 = first_window_ok(code, consts, full, LV, excl, lb, ocon)
    print(f"[0-diff] 1차 창(--start {W1_START} --asof {W1_ASOF} · 공개된 값) 정본 도구와: " + " · ".join(f"{k} {'일치' if v else '불일치'}" for k, v in w1.items()))
    if not all(w1.values()):
        print("  DB 종가 계산이 정본 도구를 재현하지 못했다 — 멈춘다."); return 3

    shl = pd.read_sql("SELECT date, ticker, shares FROM daily_ohlcv WHERE date <= ?", ocon, params=[dates[-1]])
    evl = pd.read_sql("SELECT ticker, rcept_dt, report_nm FROM dart_events", ocon)
    sh = shl.pivot_table(index="date", columns="ticker", values="shares", aggfunc="last").reindex(index=dates, columns=close.columns).astype(float).ffill()
    evl["day"] = evl["rcept_dt"].astype(str).str.replace(r"\D", "", regex=True).str[:8]
    evl = evl[evl["report_nm"].astype(str).apply(lambda z: any(w in z for w in EV_WORDS)) & (evl["day"] <= a.asof)]
    ev = {str(k): sorted(v) for k, v in evl.groupby(evl["ticker"].astype(str).str.zfill(6))["day"]}

    D = dict(code=code, consts=consts, close=close, off=off, stale=stale, sh=sh, ev=ev, LV=LV[LV.run_id <= a.asof], didx=didx, excl=excl, lb=lb, den_real=den,
             cov_fn=lambda s_e, rids: coverage(ocon, s_e, rids, dates, didx, lb), tool_fn=lambda: run_tool(a.start, a.asof), after_asof=len(full.index) - len(dates))
    try:
        return core(D, a.start, a.asof, drops=drops, drop_set=dset, want_list=a.list, show=a.show)
    finally:
        ocon.close()


if __name__ == "__main__":
    sys.exit(main())
