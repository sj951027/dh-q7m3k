# -*- coding: utf-8 -*-
"""P55-나 — 거래정지 재개 뒤 20거래일 안 과매도의 꼬리(SPEC.md §3). 읽기 전용. 사용: python -X utf8 p55b.py <fake|run> --cache <폴더>"""
import argparse, json
from common import *

START = tenyr.START; WIN = 20; SEEN = "20231001"; MIN_C = 20


def halts(M):
    """정지 → 재개: 거래량 0 이 이어지다 다시 거래된 첫날. 직전 60거래일(시세 행 · 최소 40)이 매일 거래된 것만 '정지'(clean)."""
    ev = []
    for j in range(len(M.T)):
        idx = np.where(~np.isnan(M.Vraw[:, j]))[0]; z = M.Vraw[idx, j] == 0
        if not z.any(): continue
        d = np.diff(np.r_[0, z.astype(int), 0]); s, e = np.where(d == 1)[0], np.where(d == -1)[0]
        ev += [(j, int(idx[b]), int(b - a), bool(a >= 40 and not z[max(0, a - 60):a].any())) for a, b in zip(s, e) if b < len(z)]
    return pd.DataFrame(ev, columns=["j", "pos", "len", "clean"])


def resumed(M):
    con = ro(DATA / "ohlcv.db"); u = pd.read_sql("SELECT date, ticker FROM universe_events WHERE event='RESUMED' AND date<=?", con, params=(END,)); con.close()
    u = u[u.ticker.isin(M.tix)]; return pd.DataFrame(dict(j=u.ticker.map(M.tix), pos=np.searchsorted(M.D, u.date.values.astype("U8")), len=0, clean=True))


def grid(M, h):
    """신호일마다 ok · 과매도 · 거르기. 위로 35% 넘게 뛴 보유 구간과 양쪽 35% 넘는 재료 구간은 뺄 자리로 표시."""
    mv = moves(M); G = []
    for i in range(START, M.N - h - 1, STEP):
        r, e, pH = M.R20[i], M.C[i + 1], M.CF[i + 1 + h]; ok = ~np.isnan(r) & (M.V[i] > 0) & (M.V[i + 1] > 0) & ~M.PEN[i] & ~np.isnan(e) & ~np.isnan(pH)
        if ok.sum() < tenyr.MIN_OK: continue
        G.append(SimpleNamespace(i=i, d=str(M.D[i]), ok=ok, os=ok & (r <= np.quantile(r[ok], .20)), bad=bad_rows(mv, i, h), sus=(mv.sus[i + 2 + h] - mv.sus[i + 2]) > 0, crash=(mv.dn[i + 2 + h] - mv.dn[i + 2]) > 0, cell=cell(M.ks20[i])))
    return G


def collect(M, G, ev, h, flt=True, dedup=True, amt=0, whole=False, rng=None, alt=False, sus=False, allev=None):
    """사건 행 고르기 → 사건마다 자기 값과 같은 날 대조. 반환 (사건 표, 대조 원값 목록, 개수)."""
    by = {}
    for n, (j, p) in enumerate(zip(ev.j, ev.pos)): by.setdefault(j, []).append((p, n))
    F = np.zeros((M.N, len(M.T)), bool); ID = np.full((M.N, len(M.T)), -1, np.int32); L = ev["len"].values
    for j, w in by.items():
        for p, n in sorted(w): F[p:p + WIN, j] = True; ID[p:p + WIN, j] = n
    ANY = F.copy()
    for j, p in zip(allev.j, allev.pos): ANY[p:p + WIN, j] = True                       # 조건을 못 갖춘 재개라도 대조에서는 뺀다
    cnt = dict(과매도행=0, 정지뒤_과매도행=0, 첫신호=0, 거르기로_버림=0, 사건=0); rows = []; ctl = []; seen = set(); last = {}; crash = 0
    for g in G:
        base = g.ok if whole else g.os
        if amt:
            with np.errstate(invalid="ignore"): base = base & (M.AMT[g.i] >= amt)
        hit = base & F[g.i]; cnt["과매도행"] += int(base.sum()); cnt["정지뒤_과매도행"] += int(hit.sum())
        keep = []; bad = (g.bad if flt else np.zeros(len(base), bool)) | (g.sus if sus else False)
        for j in np.where(hit)[0]:
            n = ID[g.i, j]
            if dedup and (n in seen or (j in last and g.i <= last[j] + 1 + H)): continue
            seen.add(n); last[j] = g.i; keep.append(j)
        cnt["첫신호"] += len(keep); n0 = len(keep); keep = [j for j in keep if not bad[j]]; cnt["거르기로_버림"] += n0 - len(keep); c = np.where(base & ~ANY[g.i] & ~bad)[0]        # 거르기에 걸린 사건은 버리고 다음 신호일로 넘기지 않는다
        if not keep or len(c) < MIN_C: continue
        if rng is not None: keep = list(rng.choice(c, len(keep), replace=False)); c = np.setdiff1d(c, keep)
        a = np.r_[keep, c].astype(int); W = M.CF[g.i + 2:g.i + 2 + h][:, a] / M.C[g.i + 1, a] - 1; r = (exit_px(M, g.i + 1 + h, M.C[g.i + 1], alt)[a] / M.C[g.i + 1, a] - 1 - COST) * 100; hi, lo = (np.nanmax(W, 0) >= .30) * 100., (np.nanmin(W, 0) <= -.15) * 100.; m = len(keep)
        for q in range(m):
            rows.append(dict(i=g.i, d=g.d, j=int(keep[q]), ticker=M.T[keep[q]], len=int(L[ID[g.i, keep[q]]]) if ID[g.i, keep[q]] >= 0 else 0, kospi=bool(M.kospi[keep[q]]), cell=g.cell, crash=bool(g.crash[keep[q]]), stop=bool(M.V[g.i + 1 + h, keep[q]] == 0 and not np.isnan(M.C[g.i + 1 + h, keep[q]])), cstop=float(((M.V[g.i + 1 + h, c] == 0) & ~np.isnan(M.C[g.i + 1 + h, c])).mean()),
                             e=r[q], c=r[m:].mean(), cmed=np.median(r[m:]), eu=hi[q], cu=hi[m:].mean(), ed=lo[q], cd=lo[m:].mean(), cg=np.maximum(r[m:], 0).mean(), cl=np.maximum(-r[m:], 0).mean(), nc=len(c))); ctl.append(r[m:])
    cnt["사건"] = len(rows); return pd.DataFrame(rows), ctl, cnt


def wq(vals, wts, q):
    o = np.argsort(vals, kind="stable"); w = np.cumsum(wts[o]); return float(vals[o][min(np.searchsorted(w, q * w[-1]), len(o) - 1)])


def q10(T, ctl):
    """사건 10% 분위 − 대조 10% 분위(사건마다 같은 날 대조를 합쳐 무게 1)."""
    ix = T.index.values; v = np.concatenate([ctl[i] for i in ix]); w = np.concatenate([np.full(len(ctl[i]), 1 / len(ctl[i])) for i in ix]); a = wq(T.e.values, np.ones(len(T)), .10); b = wq(v, w, .10); return a, b


def q10_ci(T, ctl, k=1000):
    rng = np.random.default_rng(tenyr.SEED); m = T.d.str[:6].values; u = np.unique(m); by = {x: T.index[m == x].values for x in u}; grid_ = np.linspace(-100, 100, 2001)      # 0.1%p 칸 누적분포로 빠르게
    CE = {x: np.searchsorted(np.sort(T.e.loc[by[x]].values), grid_, side="right").astype(float) for x in u}; CC = {x: sum(np.searchsorted(np.sort(ctl[i]), grid_, side="right") / len(ctl[i]) for i in by[x]) for x in u}; n = {x: len(by[x]) for x in u}; out = []
    for _ in range(k):
        p = rng.choice(u, len(u)); N = sum(n[x] for x in p); a = sum(CE[x] for x in p) / N; b = sum(CC[x] for x in p) / N; out.append(grid_[np.argmax(a >= .10)] - grid_[np.argmax(b >= .10)])
    return float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))


def pf(x):
    return float(np.maximum(x, 0).sum() / max(np.maximum(-x, 0).sum(), 1e-9))


def report(M, tag, rng=None):
    ev = halts(M); cl = ev[ev.clean].reset_index(drop=True); G = {h: grid(M, h) for h in (20, H, 60)}; T, ctl, cnt = collect(M, G[H], cl, H, rng=rng, allev=ev); share = cnt["정지뒤_과매도행"] / cnt["과매도행"]; Z = {}
    print(f"[{tag}] 재개 {len(ev):,}건 중 정지로 센 것 {len(cl):,} · {cnt} · 적용 비율 {share:.2%} · 종목 {T.ticker.nunique()} · {T.d.min()}~{T.d.max()} · 대조 중앙 {T.nc.median():.0f}종목 · 보유 중 −35% 넘는 날 낀 사건 {int(T.crash.sum())} · 만기일 정지 사건 {T.stop.mean():.1%} 대조 {T.cstop.mean():.1%}")
    def put(k, t):
        if len(t) == 0: print(k, "0건"); return
        Z[k] = {c: line(v, t.d, k) for c, v in (("d", t.e - t.c), ("up", t.eu - t.cu), ("dn", t.ed - t.cd))}; r = Z[k]
        r["lv"] = dict(n=len(t), e=float(t.e.mean()), c=float(t.c.mean()), e_med=float(t.e.median()), c_med=float(t.cmed.median()), e_up=float(t.eu.mean()), c_up=float(t.cu.mean()), e_dn=float(t.ed.mean()), c_dn=float(t.cd.mean()), e_pf=pf(t.e.values), c_pf=float(t.cg.sum() / t.cl.sum()))
        v = r["lv"]; print(show(r["d"]) + f" | 평균 {v['e']:+.2f} 대 {v['c']:+.2f} · 중앙 {v['e_med']:+.2f} 대 {v['c_med']:+.2f} · 손익비 {v['e_pf']:.2f} 대 {v['c_pf']:.2f} | +30% {v['e_up']:.1f} 대 {v['c_up']:.1f} [{r['up']['lo']:+.1f}, {r['up']['hi']:+.1f}] | −15% {v['e_dn']:.1f} 대 {v['c_dn']:.1f} [{r['dn']['lo']:+.1f}, {r['dn']['hi']:+.1f}]")
    put("주", T); put("앞반", T[T.d < SPLIT]); put("뒷반", T[T.d >= SPLIT]); put("새 구간(~2023-09)", T[T.d < SEEN]); put("이미 본 구간(2023-10~)", T[T.d >= SEEN])
    for nm, m in (("정지 1일", T.len == 1), ("정지 2~9일", (T.len > 1) & (T.len < 10)), ("정지 10일+", T.len >= 10), ("코스피", T.kospi), ("코스닥", ~T.kospi), ("A칸", T.cell == "A"), ("그 밖", T.cell != "A")): put(nm, T[m])
    for nm, h, x, kw in (("20일 창", 20, cl, {}), ("60일 창", 60, cl, {}), ("거래대금 5억+", H, cl, dict(amt=5)), ("거르기 없음", H, cl, dict(flt=False)), ("중복 안 뺌", H, cl, dict(dedup=False)), ("만기일 정지 = 재개 뒤 값(없으면 −90%)", H, cl, dict(alt=True)), ("분할 의심 급락도 뺌", H, cl, dict(sus=True)), ("RESUMED 정의(2023-07~)", H, resumed(M), {}), ("전 종목(과매도 아님 포함)", H, cl, dict(whole=True))):
        t, tc, n = collect(M, G[h], x, h, rng=rng, allev=ev, **kw); put(nm, t); n["적용"] = n["정지뒤_과매도행"] / n["과매도행"]; z = q10(t, tc); n["하위10%차"] = z[0] - z[1]; Z.setdefault(nm, {})["cnt"] = n
    a, b = q10(T, ctl); lo, hi = q10_ci(T, ctl); Z["하위10%"] = dict(e=a, c=b, d=a - b, lo=lo, hi=hi); print(f"하위 10% 분위: 사건 {a:+.1f} 대 대조 {b:+.1f} · 차 {a-b:+.2f} [{lo:+.2f}, {hi:+.2f}]"); print("해별:", years(T.e - T.c, T.d))
    m = Z["주"]["d"]; c = {"1 차 CI 상단<0": bool(m["hi"] < 0), "2 하위10% 분위 차<0": bool(a - b < 0), "3 적용 ≥1%": bool(share >= .01)}
    lab = "통과(위험 배지 후보까지만)" if all(c.values()) else "닫음(반대)" if m["lo"] > 0 else "닫음(효과 작음)" if m["hi"] >= 0 and m["lo"] > -1 and m["hi"] < 1 else "보류(못 가름)"
    alt = {k: (bool(Z[k]["d"]["hi"] < 0), bool(Z[k]["cnt"]["하위10%차"] < 0)) for k in ("거르기 없음", "만기일 정지 = 재개 뒤 값(없으면 −90%)")}; print("감도(상단<0 · 하위10% 차<0):", alt)
    if any(v != (c["1 차 CI 상단<0"], c["2 하위10% 분위 차<0"]) for v in alt.values()): lab = "보류(못 가름 — 처리 방법에 따라 갈림)" if lab.startswith("통과") else lab + " · 처리 방법에 따라 기준 통과가 달라짐"
    if Z["새 구간(~2023-09)"]["d"]["mean"] > 0 and all(c.values()): lab += " · 3년 한정"
    print("기준:", c, "→", lab); return dict(crit=c, label=lab, counts=cnt, share=share, n_resume=len(ev), n_halt=len(cl), years=years(T.e - T.c, T.d), res=Z), T


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("stage", choices=("fake", "run")); ap.add_argument("--cache", required=True); a = ap.parse_args(); M = load(a.cache)
    if a.stage == "fake": report(M, "가짜 — 대조에서 무작위로 뽑은 종목", np.random.default_rng(3))
    else:
        Z, T = report(M, "본"); json.dump(Z, open(OUT / "p55b.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1); T.to_csv(OUT / "p55b_events.csv", index=False, float_format="%.6g")
