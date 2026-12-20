# -*- coding: utf-8 -*-
"""verdict_v32a_official_close_20261220.py — v32a 판정의 **공식 종가 병기 값**을 내는 읽기 전용 스크립트 (D73·D74 · P34)

준비 2026-12-20 — **v32a 의 D20 값을 보기 전에 썼다.** 규칙의 정본은 `research/DESIGN_v32a_official_close_20261220.md`(결과 뒤 변경 금지).
판정 도구 `research/verdict_v32a_20261116.py` 는 고치지 않는다 — 그 함수(바구니·D 표·구간·해석표)를 불러 쓰고, 다른 것은 수익 행렬뿐이다.

무엇을 재나:
  정본 = DB 종가(`daily_ohlcv.close`) 값 — 판정 도구와 같은 함수로 다시 낸다(도구 출력 §1 과 같아야 한다).
  병기 = 공식 종가(`daily_flows.close` 의 지난 날짜 행) 값 — 같은 앵커 · 같은 바구니 · 같은 체결분.
  칸(앵커 × 종목)의 공식 수익 = 파는 날 공식 종가 ÷ 사는 날 공식 종가 − 1. 아래 두 경우는 **그 칸만** DB 수익으로 대신하고 건수를 센다:
    · 빈 칸 — 사는 날 공식 종가가 없거나, 파는 날 쪽에 DB 가 쓴 날짜와 같은 날짜의 공식 종가가 없다
    · 비율 — (DB 종가 ÷ 공식 종가)가 사는 날과 파는 날 사이에 12% 넘게 달라졌다(액면·병합·권리락 — 공식 종가는 수정주가가 아니다)
    · 다시 안 받아진 행 — [2026-12-20 저녁 D77] 수급표의 그 행을 받은 날(`fetched_at`)이 그 날짜보다 뒤가 아니다. 그런 행은 아직 공식 종가가 아니라
      빈 칸으로 본다(10/26~12/17 에 25행 · 97.5% 가 DB 종가와 같았다). 받은 날을 못 읽는 행도 같다.
  '비율'로 걸린 칸에는 '조정으로 보임 / 튐으로 보임 / 못 가름'을 붙여 보여 준다 — **표시일 뿐이고 규칙·값에는 쓰지 않는다**(12% 기준은 애프터마켓에서 크게 튄 날도 잡는다).
  살 수 있었나(체결)는 DB 종가 기준 그대로다. 라벨이 갈리면 낮은 쪽(역작동(유의) < 역작동(유의 아님) < 노이즈 < 기움 < 유의).

쓰는 법 (읽기 전용 · 화면 출력만 · 파일을 만들지 않는다):
  python research/verdict_v32a_official_close_20261220.py --asof 20261221            # 개수만(앵커 수 · 대신한 칸) — 값은 숨긴다
  python research/verdict_v32a_official_close_20261220.py --asof 20261221 --show     # 값 — 판정 날, 독립 계산을 받은 뒤에
  python research/verdict_v32a_official_close_20261220.py --asof 20260930 --model v31d --show   # 리허설(v32a 값이 아니다)
  --drop 20261123   감도: 그 run 을 뺀 값을 한 묶음 더(절차서 3-1·3-2 — 판정 도구와 같은 뜻)
  --asof 는 꼭 준다. 수급표의 마지막 날짜와 같거나 늦으면(그 날의 공식 종가가 아직 없다) 값을 내지 않는다.

순수 함수(official_matrix · ret_matrix_official · jump_kind · basket_fallbacks · lower_label · asof_ok · show_gate) — `tests/test_v32a_official_close.py`.
"""
import argparse
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import verdict_v32a_20261116 as V                      # noqa: E402  판정 도구 — 불러 쓰기만 한다
from lib.verdict_util import parse_drop                # noqa: E402

RATIO_JUMP = 0.12                # D74 ② — 12/17 종가 대조가 액면·병합 조정을 가른 값
WHY_OFFICIAL, WHY_BLANK, WHY_JUMP, WHY_STALE, WHY_NONE = 0, 1, 2, 3, -1
WHY_NAME = {WHY_BLANK: "빈 칸", WHY_JUMP: "비율 12% 초과", WHY_STALE: "다시 안 받아진 행"}
KIND_TOL, KIND_SPAN = 0.06, 5    # 표시 전용('조정/튐') — 애프터마켓 차이의 99% 가 5.8% 안(12/20 검토) · 앞뒤 5거래일
LABEL_ORDER = ["역작동(유의)", "역작동(유의 아님)", "노이즈", "기움", "유의"]   # 낮음 → 높음


# ── 순수 함수 ────────────────────────────────────────────────────────────
def official_matrix(flows, index, columns, with_stale=False):
    """수급표 행(date, ticker, close[, fetched_at]) → DB 종가 행렬과 같은 모양(날짜 × 종목)의 공식 종가 행렬. 0 이하·없음 = NaN(빈 칸).
    [2026-12-20 저녁 D77] `fetched_at` 칸이 있으면 **받은 날이 그 날짜보다 뒤인 행만** 공식 종가로 쓴다 — 그날 받은 그대로인 행(또는 받은 날을
    못 읽는 행)은 아직 공식 종가가 아니므로 빈 칸이 된다. with_stale=True 면 (행렬, 그런 행이 있던 자리의 참/거짓 행렬)을 돌려준다."""
    idx, cols = [str(d) for d in index], [str(c) for c in columns]
    f = flows.copy()
    f["date"] = f["date"].astype(str); f["ticker"] = f["ticker"].astype(str)
    f["close"] = pd.to_numeric(f["close"], errors="coerce")
    f = f[f["close"] > 0].drop_duplicates(["date", "ticker"], keep="last")
    old = f.iloc[0:0]
    if "fetched_at" in f.columns:
        fday = f["fetched_at"].astype(str).str.replace(r"\D", "", regex=True).str[:8]
        fresh = (fday.str.len() == 8) & (fday > f["date"])
        old, f = f[~fresh], f[fresh]
    m = f.pivot(index="date", columns="ticker", values="close").reindex(index=idx, columns=cols).astype(float)
    if not with_stale:
        return m
    st = pd.DataFrame(False, index=idx, columns=cols)
    if len(old):
        o = old.assign(v=1.0).pivot(index="date", columns="ticker", values="v").reindex(index=idx, columns=cols)
        st = o.notna()
    return m, st


def _last_pos(a):
    """각 칸에서 '그 날까지 값이 있던 마지막 줄 번호'(없으면 −1)."""
    n = a.shape[0]
    pos = np.where(np.isfinite(a), np.arange(n)[:, None], -1)
    return np.maximum.accumulate(pos, axis=0)


def jump_kind(c, o, e, xp, j, span=KIND_SPAN, tol=KIND_TOL):
    """'비율 12% 초과'로 걸린 칸이 조정(액면·병합·권리락)으로 보이나, 애프터마켓에서 튄 날로 보이나 — **표시 전용**(규칙·값에 안 쓴다).
    q = DB ÷ 공식. 사는 날(e)과 파는 날 가격의 날짜(xp) 각각에서, 앞뒤 span 거래일 가운데 q 가 그날과 tol 안으로 같은 날이 2일 이상이면
    그 수준이 이어진 것(조정 전·후의 한쪽). 두 쪽 다 그러면 '조정으로 보임', 이웃이 3일 넘게 있는데 한쪽이 혼자 튀어 있으면 '튐으로 보임'."""
    with np.errstate(divide="ignore", invalid="ignore"):
        q = c[:, j] / o[:, j]

    def side(p):
        nb = [k for k in range(max(0, p - span), min(len(q) - 1, p + span) + 1) if k != p and np.isfinite(q[k])]
        return len(nb), sum(abs(q[k] / q[p] - 1) <= tol for k in nb)
    (ne, ke), (nx, kx) = side(e), side(xp)
    if ke >= 2 and kx >= 2:
        return "조정으로 보임"
    if (ne >= 3 and ke < 2) or (nx >= 3 and kx < 2):
        return "튐으로 보임"
    return "못 가름"


def ret_matrix_official(db_close, off_close, ts, h, jump=RATIO_JUMP, stale=None, notes=None):
    """앵커 위치 ts → (R_db, R_off, done, why).
    R_db 는 판정 도구 `ret_matrix` 와 같은 값. R_off 는 공식 종가 수익(%)이되 빈 칸·비율 칸은 R_db 로 대신한다.
    why(앵커 × 종목): 0 공식 수익을 씀 · 1 빈 칸이라 대신 · 2 비율 12% 초과라 대신 · 3 다시 안 받아진 행이라 대신 · −1 값 없음(못 샀거나 창이 안 닫힘).
    stale = official_matrix(with_stale=True) 의 둘째 행렬(없으면 3 은 안 나온다). notes = 빈 dict 를 주면 비율 칸에 {(앵커 번호, 종목 번호): '조정/튐'}을 채운다."""
    R_db, done = V.ret_matrix(db_close, ts, h)
    c = db_close.to_numpy(float); f = db_close.ffill().to_numpy(float)
    o = off_close.to_numpy(float)
    lp_db, lp_off = _last_pos(c), _last_pos(o)
    R_off = R_db.copy()
    why = np.full(R_db.shape, WHY_NONE, dtype=int)
    sm = None if stale is None else np.asarray(stale, bool)
    jj = np.arange(o.shape[1])
    for i, t in enumerate(ts):
        if not done[i]:
            continue
        e, x = t + 1, t + 1 + h
        got = np.isfinite(R_db[i])                                   # DB 기준으로 산 종목
        oe = o[e]
        same_day = (lp_off[x] == lp_db[x]) & (lp_db[x] >= 0)         # 파는 날: DB 가 쓴 날짜와 같은 날짜의 공식 종가가 있다
        xp = np.clip(lp_db[x], 0, None)                               # DB 가 판 가격의 날짜
        ox = np.where(same_day, o[xp, jj], np.nan)
        have = np.isfinite(oe) & (oe > 0) & np.isfinite(ox) & (ox > 0)
        with np.errstate(divide="ignore", invalid="ignore"):
            q_e, q_x = c[e] / oe, f[x] / ox
            moved = np.abs(q_x / q_e - 1) > jump
            r = (ox / oe - 1) * 100
        blank = got & ~have
        jumped = got & have & moved
        use = got & have & ~moved
        R_off[i, use] = r[use]
        why[i, use] = WHY_OFFICIAL; why[i, blank] = WHY_BLANK; why[i, jumped] = WHY_JUMP
        if sm is not None:
            why[i, blank & (sm[e] | sm[xp, jj])] = WHY_STALE          # 행은 있었지만 다시 안 받아져 공식 종가가 아니다
        if notes is not None:
            for j in np.where(jumped)[0]:
                notes[(i, int(j))] = jump_kind(c, o, e, int(xp[j]), int(j))
    return R_db, R_off, done, why


def basket_fallbacks(why, done, rids, baskets, col, models, markets=V.MARKETS, notes=None):
    """바구니에 든 칸 가운데 DB 수익으로 대신한 것 → (센 것 dict, 목록 [(run, 시장, 모델, 종목, 까닭)]). notes 가 있으면 비율 칸의 까닭 뒤에 '조정/튐'을 붙인다."""
    n = dict(cells=0, official=0, blank=0, jump=0, stale=0)
    key = {WHY_BLANK: "blank", WHY_JUMP: "jump", WHY_STALE: "stale"}
    rows = []
    for i, rid in enumerate(rids):
        if not done[i]:
            continue
        for mkt in markets:
            for mid in models:
                for tk in baskets.get((rid, mkt, mid), []):
                    j = col.get(tk)
                    w = WHY_NONE if j is None else int(why[i, j])
                    if w == WHY_NONE:
                        continue
                    n["cells"] += 1
                    if w == WHY_OFFICIAL:
                        n["official"] += 1
                    else:
                        n[key[w]] += 1
                        kind = (notes or {}).get((i, j))
                        rows.append((rid, mkt, mid, tk, WHY_NAME[w] + (f"({kind})" if kind else "")))
    return n, rows


def lower_label(a, b):
    """두 라벨 가운데 낮은 쪽(D73 ③). 순서 밖 라벨(판정불가·판정 전)은 둘이 같을 때만 그대로, 다르면 ValueError."""
    if a == b:
        return a
    if a not in LABEL_ORDER or b not in LABEL_ORDER:
        raise ValueError(f"라벨을 견줄 수 없다: {a!r} / {b!r} — 두 종가의 앵커가 같으므로 한쪽만 이럴 수 없다")
    return a if LABEL_ORDER.index(a) < LABEL_ORDER.index(b) else b


def asof_ok(asof, flows_last):
    """--asof 날의 공식 종가가 채워졌나 = 수급표에 그보다 늦은 날짜의 행이 있다."""
    return bool(asof) and bool(flows_last) and str(asof) < str(flows_last)


def show_gate(show, filled, ready, rehearsal):
    """값을 내도 되나 → (낼지, 종료 코드, 안 내는 까닭). 순서: --show 가 없으면 안 낸다 → --asof 날의 공식 종가가 없으면 안 낸다 → 유효 앵커 40 미만이면(리허설 제외) 안 낸다."""
    if not show:
        return False, 0, "값은 출력하지 않았다(--show 없음). 판정 날, 독립 계산을 받은 뒤에 --show 로 본다."
    if not filled:
        return False, 2, "값은 출력하지 않았다 — --asof 날의 공식 종가가 아직 없다. 다음 배치 뒤에 다시 돌리거나 --asof 를 하루 앞으로."
    if not ready and not rehearsal:
        return False, 0, "값은 출력하지 않았다(유효 앵커 40 미만)."
    return True, 0, ""


# ── 자료 읽기(읽기 전용) ─────────────────────────────────────────────────
def load_official(lb, index, columns):
    con = sqlite3.connect(f"file:{Path(lb.OHLCV_DB)}?mode=ro", uri=True)
    last = con.execute("SELECT MAX(date) FROM daily_flows").fetchone()[0]
    fl = pd.read_sql("SELECT date, ticker, close, fetched_at FROM daily_flows WHERE date >= ? AND date <= ?", con, params=[str(index[0]), str(index[-1])])
    con.close()
    off, stale = official_matrix(fl, index, columns, with_stale=True)
    return off, stale, (str(last) if last else None)


def _block(s20, s10, s40, T20, denoms, dn_use, lab):
    if not s20["n"]:
        print("  D20 산출 가능 앵커 없음"); return
    ok = T20[T20.ok]
    print(f"  D20 n={s20['n']} [{ok.run_id.min()}~{ok.run_id.max()}]  {s20['mean']:+.2f}  (중앙 {np.median(ok.D):+.2f} · 양수 앵커 {100 * (ok.D > 0).mean():.0f}%)")
    print(f"  iid 95% {V.fmt_ci(s20['iid'])}" + "".join(f" · 보정(분모 {dn}) {V.fmt_ci(s20['bonf'][dn])}" for dn in denoms))
    wb = s20["wb"]
    print(f"  주블록 95% {V.fmt_ci(wb[:2]) if wb else '산출 불가(주 < 2)'}" + (f" ({wb[2]}주)" if wb else "") +
          "".join(f" · 주블록 보정(분모 {dn}) {V.fmt_ci(s20['wb_bonf'][dn][:2]) if s20['wb_bonf'][dn] else '—'}" for dn in denoms))
    print(f"  주별 평균 D20 > 0 인 주: {100 * s20['wpos']:.0f}% ({s20['nweeks']}주) — 기준 60%")
    print("  시장별 D20: " + " · ".join(f"{m} {ok[f'D_{m}'].mean():+.2f}" for m in V.MARKETS))
    for nm, s in (("D10", s10), ("D40", s40)):
        print(f"  {nm}: " + (f"n={s['n']}  {s['mean']:+.2f}  iid 95% {V.fmt_ci(s['iid'])}  주블록 {V.fmt_ci(s['wb'][:2]) if s['wb'] else '—'}" if s["n"] else "표본 없음"))
    print(f"  해석표(분모 {dn_use}): **{lab[0]}** — {lab[1]}")


# ── 실행 ─────────────────────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asof", required=True, help="YYYYMMDD — 그날까지의 가격·run 만 쓴다(공식 종가가 채워진 날이어야 한다)")
    ap.add_argument("--show", action="store_true", help="값을 출력한다(판정 날, 독립 계산을 받은 뒤에). 없으면 개수만")
    ap.add_argument("--model", default=V.MODEL, help="리허설용: 다른 v3 모델로 같은 길을 돌린다(v32a 값이 아님)")
    ap.add_argument("--drop", default=None, help="감도: 이 run(YYYYMMDD, 쉼표로 여러 날)을 뺀 값을 한 묶음 더 — 주지표·라벨은 그대로")
    a = ap.parse_args()
    try:
        drops = parse_drop(a.drop)
    except ValueError as e:
        ap.error(str(e))
    import build_v32a_page as pg
    model, rehearsal = a.model, a.model != V.MODEL
    D = V.load(model, V.REF, a.asof)
    lb, close, S, didx, excl, reg = D["lb"], D["close"], D["S"], D["didx"], D["excl"], D["reg"]
    dates = list(close.index)
    col = {t: j for j, t in enumerate(close.columns.astype(str))}
    off, stale, flows_last = load_official(lb, close.index, close.columns)
    stale_np = stale.to_numpy()

    keep = lb.dedupe_by_anchor(S[S.model_id == model], didx, excl, reg=reg)
    rids = sorted(keep, key=lambda r: lb.anchor(r, didx)); ts = [lb.anchor(r, didx) for r in rids]
    weeks = np.array([V.week_of(dates[t]) for t in ts])
    n_valid = len(rids); ready = n_valid >= V.GOAL
    denoms = [V.DEN_PRE] if D["den"] == V.DEN_PRE else sorted({V.DEN_PRE, D["den"]})
    dn_use = max(denoms)
    filled = asof_ok(dates[-1], flows_last)

    print("=" * 100)
    if rehearsal:
        print(f"★★ 리허설 — 모델 {model} 로 같은 길을 돌린 것. **v32a 의 값이 아니다.**")
    print(f"[{model} − {V.REF} 공식 종가 병기] 가격 마지막 {dates[-1]} (--asof {a.asof}) · 수급표 마지막 날짜 {flows_last} · 등록일 {reg}")
    print(f"  유효 앵커 {n_valid}개" + (f" [{rids[0]}~{rids[-1]}]" if rids else "") + f" · {'판정 가능(≥ 40)' if ready else f'유효 앵커 {n_valid}/{V.GOAL} — 판정 아님'}")
    print(f"  공식 종가가 채워졌나: {'예' if filled else '아니오 — 가격 마지막 날의 공식 종가는 다음 수집 뒤에 채워진다(값을 내지 않는다)'}")

    bk = V.build_baskets(S, rids, (model, V.REF), pg.top)
    res = {}
    print(f"\n=== §0 대신한 칸 (바구니에 든 칸만 · 규칙 문서 §3) ===")
    print(f"  (가격 범위 안에서 다시 안 받아진 수급표 행 {int(stale_np.sum())}개 — 빈 칸으로 본다 · D77)")
    for h in (20, 10, 40):
        notes = {}
        R_db, R_off, done, why = ret_matrix_official(close, off, ts, h, stale=stale_np, notes=notes)
        n, rows = basket_fallbacks(why, done, rids, bk, col, (model, V.REF), notes=notes)
        res[h] = dict(R_db=R_db, R_off=R_off, done=done)
        print(f"  h{h}: 완결 앵커 {int(done.sum())} · 바구니 칸 {n['cells']} = 공식 수익 {n['official']} + 빈 칸 {n['blank']} + 다시 안 받아진 행 {n['stale']} + 비율 12% 초과 {n['jump']}")
        if h in (20, 10):
            for r in rows:
                print(f"       h{h} {r[0]} {r[1]} {r[2]} {r[3]} — {r[4]} → DB 수익으로 대신")
    print("  ('조정으로 보임/튐으로 보임'은 표시일 뿐이다 — 규칙은 어느 쪽이든 DB 수익으로 대신한다. '튐'이 있으면 판정문 한계 각주에 그 건수를 적는다.)")

    go, code, why_not = show_gate(a.show, filled, ready, rehearsal)
    if not go:
        print(f"\n  {why_not}")
        return code

    out = {}
    for name, key in (("정본 — DB 종가", "R_db"), ("병기 — 공식 종가", "R_off")):
        T = {h: V.d_table(res[h][key], res[h]["done"], rids, bk, col, models=(model, V.REF)) for h in (20, 10, 40)}
        s = {h: V.summarize(T[h][T[h].ok].D.values, weeks[T[h].ok.to_numpy()], denoms) for h in (20, 10, 40)}
        labs = {dn: V.interpret(n_valid if not rehearsal else max(n_valid, V.GOAL), int(res[20]["done"].sum()), s[20], s[10], dn) for dn in denoms}
        out[key] = dict(T=T, s=s, lab=labs[dn_use], labs=labs)
        print(f"\n=== {name} ===")
        _block(s[20], s[10], s[40], T[20], denoms, dn_use, labs[dn_use])
        if len({v[0] for v in labs.values()}) > 1:
            print("  분모별 라벨: " + " · ".join(f"분모 {dn} {labs[dn][0]}" for dn in denoms) + f" → 큰 분모({dn_use})의 것을 쓴다")

    Tdb, Tof = out["R_db"]["T"][20], out["R_off"]["T"][20]
    both = (Tdb.ok & Tof.ok).to_numpy()
    print(f"\n=== 두 종가 견주기 ===")
    if (Tdb.ok != Tof.ok).any():
        print("  ★ 두 종가의 D20 산출 앵커가 다르다 — 규칙상 같아야 한다. 스크립트 오류로 보고 멈춘다."); return 3
    if both.any():
        d = Tof.D.values[both] - Tdb.D.values[both]
        print(f"  앵커별 D20 차(공식 − DB): 평균 {d.mean():+.3f}%p · 절대값 중앙 {np.median(np.abs(d)):.3f} · 최대 {np.abs(d).max():.3f} (n={int(both.sum())})")
        print("  앵커별: " + " ".join(f"{r}:{x:+.2f}" for r, x in zip(Tdb.run_id.values[both], d)))
    la, lo_ = out["R_db"]["lab"][0], out["R_off"]["lab"][0]
    try:
        low = lower_label(la, lo_)
    except ValueError as e:
        print(f"  ★ {e}"); return 3
    print(f"  라벨: DB 종가 **{la}** · 공식 종가 **{lo_}** → " + ("같다" if la == lo_ else f"갈린다 — 낮은 쪽 **{low}** 가 판정(D73 ③)") + " · 라벨은 사용자 확정")

    if drops:
        dset = set(drops)
        print(f"\n=== 감도 — {', '.join(drops)} 을 뺀 값 (라벨에 쓰지 않음 · 유효 앵커 40 조건은 포함 기준 그대로) ===")
        for name, key in (("DB 종가", "R_db"), ("공식 종가", "R_off")):
            for h in (20, 10):
                T = out[key]["T"][h]
                if not (T.ok & T.run_id.isin(dset)).any():
                    print(f"  {name} D{h}: 계산 대상 없음 — 뺄 run 이 D{h} 산출 앵커에 없다(포함 값과 같다)"); continue
                m = (T.ok & ~T.run_id.isin(dset)).to_numpy()
                sd = V.summarize(T.D.values[m], weeks[m], denoms)
                if not sd["n"]:
                    print(f"  {name} D{h}: 빼고 나면 표본 없음"); continue
                print(f"  {name} D{h}: n={sd['n']}  {sd['mean']:+.2f}  iid 95% {V.fmt_ci(sd['iid'])}" +
                      "".join(f" · 보정(분모 {dn}) {V.fmt_ci(sd['bonf'][dn])}" for dn in denoms) +
                      f" · 주블록 {V.fmt_ci(sd['wb'][:2]) if sd['wb'] else '—'} · 주별 양 {100 * sd['wpos']:.0f}%")

    print("\n  ※ 'DB 종가' 묶음은 판정 도구와 같은 함수로 낸 것이다 — `verdict_v32a_20261116.py --asof 같은날` 의 §1 과 같아야 한다(다르면 멈추고 원인부터).")
    print("  ※ 판정문 자리: 절차서 3-3(두 종가 값 · 두 라벨 · 대신한 칸의 건수와 목록 · 규칙 문서 §7 한계).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
