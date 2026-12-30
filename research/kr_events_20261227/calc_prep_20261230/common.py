# -*- coding: utf-8 -*-
"""common.py — 두 사전등록이 같이 쓰는 셈(시세판 · 사건 칸 배정 · 구간 · 눈금). 규칙 번호 → 코드 대응은 README.md."""
import math, sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import norm, t as tdist

import lock
sys.path.insert(0, str(lock.REPO / "research")); sys.path.insert(0, str(lock.KR))
from lib import event_day as ed, tenyr

CUT = "20260911"                                                    # 시세 끝(두 문서) — lv_e 2차 창(2026-11-04~)은 이 뒤라 메모리에도 안 남긴다
BAD = ("084440", "052670", "036220", "101970", "198940")            # 깨진 종목 다섯
JUMP, PEN, AMT = 0.35, 1000.0, 5e8
W_AMT, MIN_AMT, W_HALT, MAX_HALT = 20, 15, 60, 1                      # 20일 평균(값 15일 이상) · [t−60, t−1] 거래 없는 날 이틀 이상이면 뺌
NB, FAMILY = 2000, 3; A98 = 100 * 0.05 / FAMILY / 2                   # 98.33% 구간의 아래 분위 0.8333
QS = (2.5, 97.5, A98, 100 - A98); SEED_FAKE, N_FAKE, LIMIT = 20261228, 1000, 0.06


def load_real(token, fin=False):
    """진짜 시세판. token 없이는 못 연다. fin=True 면 금융주를 넣은 판(소각 병기 4 만)."""
    if not isinstance(token, lock.Token):
        raise lock.Locked("token 이 없다")
    if Path(tenyr.DB).resolve() != lock.PRICE_DB:
        raise lock.Locked("OHLCV_10Y_DB 가 정한 10년판이 아니다")
    if not fin:
        return Mkt(tenyr.load_panel(db=str(lock.PRICE_DB)), token=token)
    old = tenyr._is_universe
    try:
        tenyr._is_universe = with_fin; return Mkt(tenyr.load_panel(db=str(lock.PRICE_DB)), token=token, rule=with_fin)
    finally:
        tenyr._is_universe = old


def with_fin(t, m, n):
    """금융주를 넣은 유니버스 — 리츠·스팩은 그대로 뺀다. '메리츠'의 '리츠'는 리츠가 아니다."""
    n = (n or "").replace("메리츠", ""); return m in tenyr.MARKETS and t.endswith("0") and not any(k in n.upper() for k in ("REIT", "SPAC")) and not any(k in n for k in ("리츠", "부동산투자", "스팩"))


class Mkt:
    """tenyr.Panel → 2026-09-11 에서 자르고 깨진 종목 다섯을 뺀 판. C 원 종가 · F 상폐는 마지막 가격 유지 · V 거래량."""

    def __init__(s, P, cut=CUT, min_ok=tenyr.MIN_OK, token=None, rule=None):
        if isinstance(P, tenyr.Panel) and not isinstance(token, lock.Token):
            raise lock.Locked("진짜 틀로 연 시세판은 token 이 있어야 쓴다(load_real 로 연다)")
        s.token, s.rule = token, rule or tenyr._is_universe
        n = int(np.searchsorted(np.array(P.dates, dtype="U8"), cut, side="right")); k = np.array([t not in BAD for t in P.tick])
        s.dates = [str(d) for d in P.dates[:n]]; s.tick = [t for t, z in zip(P.tick, k) if z]; s.col = {t: j for j, t in enumerate(s.tick)}
        s.C, s.F, s.V = P.CU[:n][:, k].astype(float), P.CF[:n][:, k].astype(float), P.VU[:n][:, k].astype(float)
        s.meta = P.meta; s.dl = P.meta.note.reindex(s.tick).fillna("").str.contains("delisted").values; s.ks = np.asarray(P.ks_r20, float)[:n]
        s.n, s.m = s.C.shape; s.min_ok = min_ok; has = ~np.isnan(s.C); ix = np.arange(s.n)[:, None]
        s.first = np.where(has.any(0), has.argmax(0), s.n); s.last = np.where(has.any(0), s.n - 1 - has[::-1].argmax(0), -1)
        prev = pd.DataFrame(s.C).ffill().shift(1).values                                  # 그 앞에 시세가 있는 마지막 종가
        with np.errstate(all="ignore"):
            r = s.C / prev - 1; s.up, s.dn = r > JUMP + 1e-9, r < -JUMP - 1e-9             # '넘은' — 꼭 35% 는 남긴다(소수 오차 막기)
        val = pd.DataFrame(s.C * s.V).shift(1); s.amt = val.rolling(W_AMT, min_periods=MIN_AMT).mean().values      # t−20 ~ t−1
        idle = (ix >= s.first) & ((s.V <= 0) | ~has); c = np.vstack([np.zeros((1, s.m), int), np.cumsum(idle, 0)])
        i = np.arange(s.n); s.idle60 = c[i] - c[np.maximum(i - W_HALT, 0)]                                          # [t−60, t−1]
        s.liquid = s.idle60 <= MAX_HALT
        traded = s.V > 0; halted = np.vstack([np.zeros((1, s.m), bool), ~traded[:-1]]); left = has[::-1].cumsum(0)[::-1]
        J = {"excl": s.up | s.dn, "none": np.zeros_like(s.up), "real": s.up | (s.dn & ~halted & ~(s.dl[None] & (left <= 15)))}   # real = base_breakout_20261226.paths 의 '진짜 손실 남김'
        s.cum = {q: np.vstack([np.zeros((1, s.m), int), np.cumsum(v, 0)]) for q, v in {**J, "up": s.up, "dn": s.dn}.items()}
        gone = np.isnan(s.C) & ~np.isnan(s.F); s.P = {"keep": s.F, "drop": s.C, "dead": np.where(gone, s.F * 0.1, s.F)}
        s._c = {}

    def base(s, i, delay=1):
        """§3 종목·날 조건: t 종가 ≥ 1,000 · t·진입일 거래량 > 0 · 진입일 종가 있음."""
        e = i + delay
        return (s.C[i] >= PEN) & (s.V[i] > 0) & (s.V[e] > 0) & ~np.isnan(s.C[e]) if 0 <= i and e < s.n else np.zeros(s.m, bool)

    def day(s, i, h, delay=1, jump="excl", dead="keep"):
        """(통과한 종목 참/거짓, 수익 %) — 진입 t+delay 종가 → h 거래일 뒤 종가. ±35% 는 t+1 ~ 보유 끝. 끝이 시세판 밖이거나 통과 종목이 min_ok 미만이면 None."""
        q = (i, h, delay, jump, dead)
        if q not in s._c:
            x = i + delay + h; out = None
            if i >= 0 and x < s.n:
                p = s.P[dead][x]; ok = s.base(i, delay) & ~np.isnan(p) & (s.cum[jump][x + 1] - s.cum[jump][i + 1] == 0)
                if ok.sum() >= s.min_ok:
                    with np.errstate(all="ignore"):
                        out = ok, np.where(ok, (p / s.C[i + delay] - 1) * 100, np.nan)
            s._c[q] = out
        return s._c[q]


# ── 사건 ──
def place(ev, M, col="dt"):
    """접수일(접수번호 앞 8자리와 견줘 늦은 쪽) → 거래일 칸 i, 종목 칸 k. 못 붙인 까닭을 세고, 합이 입력과 같은지 본다.
    같은 종목이 같은 거래일 칸에 둘이면(휴장일 접수) 접수번호가 앞선 것 하나 · 금액은 합(K41 의 drop_duplicates 와 §3 '그날 합계')."""
    e, n = ed.assign_events(ev, M.dates, date_col=col, no_col="rcept_no", rule="on_or_next"); n = {k: v for k, v in n.items() if v}
    t = e.stock.astype(str); inm = t.isin(M.meta.index.astype(str)); bad = t.isin(BAD); inu = t.isin(M.tick); g = lambda x, c: str(M.meta[c].get(x) or "")
    rule = pd.Series([bool(z) and M.rule(x, g(x, "market"), g(x, "name")) for x, z in zip(t, inm)], index=e.index, dtype=bool)
    lost = {q: sorted(e.rcept_no[z]) for q, z in (("시세표에 없음", ~inm), ("깨진 종목", inm & bad), ("이름·시장 규칙", inm & ~bad & ~rule & ~inu), ("가격 줄 없음", inm & ~bad & rule & ~inu))}; n.update({q: len(v) for q, v in lost.items()})
    if "cls_now" in e: lost["지금 상장 아님"] = sorted(e.rcept_no[(~inm | (inm & ~bad & rule & ~inu)) & (e.cls_now == "E")])          # 시세표에 없음·가격 줄 없음 가운데
    e = e[inu].copy(); e["k"] = [M.col[x] for x in e.stock.astype(str)]; e = e.sort_values("rcept_no"); d = e.duplicated(["k", "i"]); n["같은 거래일 겹침"] = int(d.sum())
    if "amt" in e:
        e["amt"] = e.groupby(["k", "i"]).amt.transform("sum")
    e = e[~d].copy(); n["남음"] = len(e)
    assert sum(v for k, v in n.items() if k not in ("배정", "옮김")) == len(ev), n
    s = pd.Series([M.dates[i] for i in e.i], index=e.index, dtype=object)
    e["date"], e["month"], e["year"] = s, s.str[:6], s.str[:4]; e["q"] = e.year + "Q" + ((s.str[4:6].astype(int) - 1) // 3 + 1).astype(str) if len(e) else s
    return e, n, lost


def excess(ev, M, h, f=None, cond=None, ctrl=None, **kw):
    """사건마다 값 v · 같은 날 대조 평균 b · x = v − b. cond(i) = 사건·대조 똑같이 거는 조건 · ctrl(i, k) = 대조만 좁히는 조건. 통과 못 한 사건은 없다."""
    f = f or (lambda r: r); R = []
    for a, i, k in zip(ev.index, ev.i, ev.k):
        d = M.day(int(i), h, **kw)
        if d is None:
            continue
        ok = d[0] if cond is None else d[0] & cond(i)
        if ok[k]:
            c = ok if ctrl is None else ok & ctrl(i, k)
            if c.any():
                R.append((a, float(f(d[1][k])), float(np.mean(f(d[1][c])))))
    T = pd.DataFrame(R, columns=["ix", "v", "b"]).set_index("ix"); T["x"] = T.v - T.b
    return ev.join(T, how="inner")


def daily(T):
    """사건일 동일가중: 그날 사건 평균 − 그날 대조. 한 줄 = 하루."""
    g = T.groupby("i", sort=True); D = g[["v", "b", "x"]].mean(); D["n"] = g.size()
    return D.join(g[["date", "month", "q", "year"]].first())


up = lambda r: (np.asarray(r) > 0) * 100.0                                    # 진입가 위에 있나(0/100)


def third(x, lo, hi):
    return "하" if x <= lo else "상" if x > hi else "중"


def thirds(v):
    return np.quantile(np.asarray(v, float), [1 / 3, 2 / 3])                  # 선형 보간


# ── 구간 ──
def block_dist(v, b, k=NB):
    """tenyr.block_ci 와 같은 난수·같은 재표집의 평균들(분위만 마음대로 읽으려고 분포를 돌려준다)."""
    v, b = np.asarray(v, float), np.asarray(b); z = ~np.isnan(v); v, b = v[z], b[z]; u, ix = np.unique(b, return_inverse=True); G = len(u)
    if G < 2:
        return np.full(k, np.nan)
    s, n = np.bincount(ix, v), np.bincount(ix); w = tenyr.rng.integers(0, G, (k, G)); return s[w].sum(1) / n[w].sum(1)


def diff_dist(a, ba, b, bb, k=NB):
    """tenyr.diff_ci 와 같은 난수·같은 재표집(두 묶음을 번갈아 따로 뽑는다). 블록 순서는 처음 나온 차례(pandas unique) 그대로."""
    def pre(v, g):
        ix, u = pd.factorize(np.asarray(g)); return np.bincount(ix, np.asarray(v, float)), np.bincount(ix), len(u)
    (sa, na, Ga), (sb, nb, Gb) = pre(a, ba), pre(b, bb); o = np.empty(k)
    for j in range(k):
        x, y = tenyr.rng.integers(0, Ga, Ga), tenyr.rng.integers(0, Gb, Gb); o[j] = sa[x].sum() / na[x].sum() - sb[y].sum() / nb[y].sum()
    return o


def widen(m, q, k):
    """[평균 − k×(평균 − 하단), 평균 + k×(상단 − 평균)]"""
    return tuple(m + k * (x - m) for x in q)


def block4(m, dist, k=1.0):
    return widen(m, [float(x) for x in np.percentile(dist, QS)], k)           # (95 하, 95 상, 98.33 하, 98.33 상)


def cluster_t(v, b, p=0.975):
    """p29_deep_20261227/core.py 의 cluster_t 와 같은 식(분위만 바꿀 수 있게)."""
    v = np.asarray(v, float)
    if not len(v): return float("nan"), float("nan")
    _, ix = np.unique(b, return_inverse=True); G = ix.max() + 1; m = v.mean()
    if G < 2:
        return float("nan"), float("nan")
    u = np.bincount(ix, v - m); c = tdist.ppf(p, G - 1) * np.sqrt(G / (G - 1) * (u ** 2).sum()) / len(v); return float(m - c), float(m + c)


def cluster_t_diff(a, ba, b, bb, p=0.975):
    """두 평균의 차에 같은 식을 쓴 것 — 사건마다의 몫 (x−평균)/n 을 해별로 더해 표준오차를 낸다."""
    a, b = np.asarray(a, float), np.asarray(b, float); w = np.r_[(a - a.mean()) / len(a), -(b - b.mean()) / len(b)]; _, ix = np.unique(np.r_[np.asarray(ba), np.asarray(bb)], return_inverse=True)
    G = ix.max() + 1; m = a.mean() - b.mean()
    if G < 2:
        return float("nan"), float("nan")
    c = tdist.ppf(p, G - 1) * np.sqrt(G / (G - 1) * (np.bincount(ix, w) ** 2).sum()); return float(m - c), float(m + c)


def year4(v, y, k=1.0):
    v = np.asarray(v, float); return widen(v.mean() if len(v) else np.nan, cluster_t(v, y) + cluster_t(v, y, 1 - A98 / 100), k)


def quarter4(v, qd, k=1.0, seed=tenyr.SEED):
    """분기 블록 부트스트랩(2,000회 · seed 7) × (자유도 = 분기 수 − 1 인 t 분위 ÷ 정규 분위)."""
    v = np.asarray(v, float); u, ix = np.unique(qd, return_inverse=True); G = len(u)
    if G < 2:
        return (float("nan"),) * 4
    m = v.mean()
    s, n = np.bincount(ix, v), np.bincount(ix); w = np.random.default_rng(seed).integers(0, G, (NB, G)); q = np.percentile(s[w].sum(1) / n[w].sum(1), QS)
    f = [tdist.ppf(p, G - 1) / norm.ppf(p) for p in (.975, 1 - A98 / 100)]; return tuple(float(m + (x - m) * g * k) for x, g in zip(q, (f[0], f[0], f[1], f[1])))


# ── 눈금 ──
def miss(lo, hi):
    return not lo <= 0 <= hi


def need_k(m, lo, hi):
    """이 벌의 구간이 0 을 품으려면 폭을 몇 배로 해야 하나."""
    if lo <= 0 <= hi:
        return 0.0
    w = (m - lo) if m > 0 else (hi - m); return abs(m) / w if w > 0 else math.inf


def pick_k(need, step=0.05, target=0.95):
    """벌의 95% 이상이 0 을 품는 가장 작은 배수 — 0.05 단위로 올림 · 1 미만으로는 안 줄인다."""
    z = np.sort(np.asarray(need, float)); k = z[max(math.ceil(target * len(z) - 1e-9) - 1, 0)]
    if not math.isfinite(k): return math.inf                                 # 폭이 0 인 구간 — 넓혀서 못 맞춘다(눈금 자체가 이상한 것 — 전체 멈춤)
    return max(1.0, round(math.ceil(k / step - 1e-9) * step, 2))


def gone_counts(ev, M, h, kept):
    """보유 중 상장폐지: 상폐 종목이고 마지막 시세일이 보유 끝날(t+1+h)보다 앞인 사건 — 표본에 남은 것 / ±35% 로 빠진 것 / 그 밖."""
    o = dict(남음=0, 점프로_빠짐=0, 그밖=0)
    for a, i, k in zip(ev.index, ev.i, ev.k):
        x = i + 1 + h
        if x < M.n and M.dl[k] and M.last[k] < x:
            jump = M.base(i)[k] and M.cum["excl"][x + 1, k] - M.cum["excl"][i + 1, k] > 0; o["남음" if a in kept else "점프로_빠짐" if jump else "그밖"] += 1
    return o


def funnel(ev, M, h):
    """사건 하나하나가 어디서 빠졌나(위에서부터 처음 걸린 까닭). 값(수익)은 만들지 않는다."""
    o = {"그날 시세 없음": 0, "종가 1,000원·거래량": 0, "끝이 시세판 밖": 0, "끝 가격 없음(정지)": 0, "±35% 위만": 0, "±35% 아래만": 0, "±35% 둘 다": 0, "그날 유니버스 부족": 0, "통과": 0}
    for i, k in zip(ev.i, ev.k):
        x = i + 1 + h; b = M.base(i)[k]
        if not b: o["그날 시세 없음" if np.isnan(M.C[i, k]) else "종가 1,000원·거래량"] += 1; continue
        if x >= M.n: o["끝이 시세판 밖"] += 1; continue
        if np.isnan(M.F[x, k]): o["끝 가격 없음(정지)"] += 1; continue
        u, d = (M.cum[q][x + 1, k] - M.cum[q][i + 1, k] > 0 for q in ("up", "dn"))
        o["±35% 둘 다" if u and d else "±35% 위만" if u else "±35% 아래만" if d else "그날 유니버스 부족" if M.day(int(i), h) is None else "통과"] += 1
    return o


def frozen_end(ev, M, h, kept):
    """보유 끝날에 거래량이 0 인데 가격 줄이 있어 남은 사건(멈춘 가격으로 잰 것) — 수만 적는다."""
    return int(sum(a in kept and M.V[i + 1 + h, k] <= 0 and not np.isnan(M.C[i + 1 + h, k]) for a, i, k in zip(ev.index, ev.i, ev.k)))


def thin_days(M, ev, lo, hi, hs):
    """유니버스가 min_ok(300)종목 미만이라 빠진 날 — 거래일 lo~hi 를 전부 훑는다. 지표(보유 h)마다 날짜·그날 통과 종목 수·그날 배정된 사건 수(events)·그 가운데 다른 조건은 다 채워 이 규칙만으로 빠진 수(lost). 수익은 만들지 않는다."""
    out = {}
    for h in hs:
        A = []
        for i in range(int(np.searchsorted(M.dates, lo)), int(np.searchsorted(M.dates, hi, side="right"))):
            x = i + 1 + h
            if x >= M.n: break
            ok = M.base(i) & ~np.isnan(M.F[x]) & (M.cum["excl"][x + 1] - M.cum["excl"][i + 1] == 0); c = int(ok.sum()); k = ev.k[ev.i == i].values.astype(int)
            if c < M.min_ok: A.append(dict(date=M.dates[i], passed=c, events=len(k), lost=int(ok[k].sum())))
        out[f"h{h}"] = dict(days=len(A), event_days=sum(z["events"] > 0 for z in A), events=sum(z["events"] for z in A), lost=sum(z["lost"] for z in A), list=A)
    return dict(window=[lo, hi], min_ok=M.min_ok, **out)


def thin_note(t):
    """thin_days 를 각주 한 줄로 — 날짜를 다 적는다."""
    f = lambda k: f"{k[1:]}일 지표 {t[k]['days']}일(사건이 있던 날 {t[k]['event_days']} · 그날 배정된 사건 {t[k]['events']}건 · 이 규칙만으로 빠진 사건 {t[k]['lost']}건)" + (": " + " ".join(f"{z['date']}[통과 {z['passed']}종목·사건 {z['events']}·이 규칙으로 {z['lost']}]" for z in t[k]["list"]) if t[k]["list"] else "")
    return f"유니버스 {t['min_ok']}종목 미만이라 뺀 날(거래일 {t['window'][0]}~{t['window'][1]}) — " + " / ".join(f(k) for k in t if k.startswith("h"))


def same_n(axis, days, events):
    """결합 표본이 미리 센 수와 같은지 — 다르면 멈춘다."""
    import json
    c = json.loads((lock.OUT / f"{axis}_count.json").read_text(encoding="utf-8")); c = c["pass5"] if axis == "trust" else c["passed"]
    if (c["days"], c["events"]) != (days, events): raise lock.Locked(f"결합 표본({events}건·{days}일)이 미리 센 수({c['events']}건·{c['days']}일)와 다르다")


def report(r):
    """각주를 화면(로그)에 — 결과 저장과 '끝남' 기록 뒤에만 부른다(글자 출력이 실패해도 축이 잠기지 않게)."""
    print(*([r["thin_note"]] if "thin_note" in r else r.get("foot", [])), sep="\n", flush=True)


def safe_out():
    """cp949 화면에서도 글자 때문에 죽지 않게."""
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(errors="replace")


def clean(o):
    """json 으로 — numpy 값은 보통 값으로, NaN 은 None 으로."""
    if isinstance(o, dict): return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)): return [clean(v) for v in o]
    if isinstance(o, np.bool_): return bool(o)
    if isinstance(o, np.integer): return int(o)
    if isinstance(o, (float, np.floating)): return None if not math.isfinite(o) else float(o)
    return o


def save(axis, stage, r):
    import json
    lock.OUT.mkdir(exist_ok=True); p = lock.OUT / f"{axis}_{stage}.json"
    if stage == "join" and p.exists(): raise lock.Locked("결합 결과가 이미 있다 — 덮어쓰지 않는다")
    p.write_text(json.dumps(clean(r), ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장 {p.name}" + (f" · 사전등록 문서의 §11 제목 아래(또는 문서 끝)에 적을 표시: {lock.tag(axis, stage)}  (§11 제목 위에 적으면 규칙이 바뀐 것으로 막힌다)" if stage in ("calibrate", "count") else ""))
