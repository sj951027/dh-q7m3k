# -*- coding: utf-8 -*-
"""120거래일 안에 종가가 두 배(+100%)가 된 종목의 직전 모습(DNA) — 탐색(~2022) / 확인(2023~2026-10) 분리 · 읽기 전용 (2026-12-31)

자리: 탐색 연구 — 판정·등록·채택 아님. DB 는 mode=ro + query_only. 외부 호출 0. 중간 산출물은 저장소 밖(--out).
안 여는 것: history.db · large_verdict_status.md · 2026-11-04 이후 시세(쓰는 시세 DB 는 2026-10-21 에서 끝난다 — 코드가 확인하고 멈춘다).

═══ §0 결과를 보기 전에 고정한 설계 (이 머리말이 든 커밋 뒤로 고치지 않는다 — 고치면 REPORT 에 적는다) ═══

[이미 본 것 — 정직하게]
  이 11년 시세는 K30·K49·K53·K57·K58·K59 가 앞반·뒷반 모두 써 버렸다. 그래서 2023~2026-10 은 '아무도 안 본' 자료가 아니라
  '이번 탐색에는 안 쓴' 자료다. 새로 만든 정의(적자 축소·자본총계·두 조건 묶음)에 대해서만 처음 보는 셈이다.

[유니버스 U] tenyr 정리 유니버스(코스피·코스닥 보통주 · 금융·스팩·리츠 제외 · **폐지 종목 포함**) − 가격이 깨진 다섯(K57·K58 목록).
  D = 사는 날(종가). 재료는 전부 D−1 종가까지. D 는 5거래일 격자.
  조건: D−1 종가 ≥ 1,000원 · D−1·D 거래됨 · 직전 253일 종가 다 있음 · 직전 252일에 하루 ±35% 초과 없음(수정 안 된 병합·분할)
  · D 가 상한가 잠김(고=저 & +29%↑)이 아님. 거래대금 하한은 주 분석에 없다(5억 이상은 따로 잰다).

[사건] 급등(UP) = D 종가 대비 D+1~D+120 종가 최고 ≥ +100%. 반토막(DN) = 같은 창 종가 최저 ≤ −50%(로그로 급등과 대칭).
  끝 수익 r120 = D+120 종가 ÷ D 종가 − 1 − 0.35%. 폐지 종목은 마지막 가격 유지(감도: 폐지 뒤 0원).
  창 안에 위로 +35% 초과, 또는 정지·정리매매가 아닌데 아래로 −35% 초과가 있으면 자료 오류로 보고 그 칸을 뺀다(건수 기재 · 안 뺀 값 병기).
  에피소드 = 같은 종목의 급등 칸을 120거래일 안쪽 간격이면 하나로 묶은 것.

[가르기] 탐색 = D 와 창 끝(D+120)이 모두 2022-12-31 이전. 확인 = D ≥ 2023-01-01 이고 창 끝 ≤ 2026-10-21.
  탐색 끝과 확인 시작 사이의 D(창이 2023 에 걸치는 것)는 어느 쪽에도 안 쓴다. **confirm 은 explore 가 고른 목록 파일이 있어야만 돈다.**

[재료 — D−90 ~ D−1 (52주 고점만 252일)]
  v20  = 최근 20일 평균 거래대금 ÷ 그 앞 60일 평균         (연속 이틀 이상 거래 0 이 낀 종목은 비움 — 분할이 거래량에 안 고쳐져 있다)
  v60  = 최근 60일 평균 거래대금 ÷ 그 앞 120일 평균        (같음)
  atrc = ATR20(%) ÷ 최근 90일 ATR20(%) 평균               (낮을수록 수축)
  rng  = 20일 고저폭 ÷ 최근 90일 가운데 20일 고저폭의 최저   (1 = 지금이 90일 최저)
  nh   = 종가 ÷ 252일 최고 종가
  eq   = 자본총계(그날까지 공개된 최근 보고서) — **시총 대용**. 10년 자료에 주식 수가 없다(K39).
  amt  = 20일 평균 거래대금 — 크기의 둘째 대용
  fin  = D−90~D−1 에 숫자가 다 공개된(avail_dt) 가장 최근 분기: turn = 전년 동기 영업적자 → 흑자 · narrow = 둘 다 적자인데 적자가 줄어듦
[깃발] 연속 재료 7개 × 그날 U 안 상·하 20% = 14 + turn·narrow = **홑 16개**. 서로 다른 묶음(거래대금/수축/고점/크기/실적)끼리 두 개씩 **짝 100개**. 셋 묶음은 안 한다.

[잣대] 배수 = 깃발 안 사건 수 ÷ 기대 사건 수(같은 날 · 그 재료 값이 있는 U 종목의 사건 비율로 계산).
  변동성 맞춘 배수 = 기대를 같은 날 × 60일 변동성 5분위 칸의 비율로 계산 — '원래 많이 흔들리는 종목'의 몫을 뺀다.
  비대칭 = 급등 배수 ÷ 반토막 배수. 초과 = 날마다 (깃발 평균 r120 − U 평균 r120)의 평균.
  구간 = 분기 블록 부트스트랩 2,000회 95%. 종목 이름표를 뒤섞은 가짜 깃발로 헛잡음률을 재서 5% 를 넘으면 로그 폭을 1.1, 1.2 … 배로 넓혀 5% 이하가 되는 첫 값을 쓴다.
  뒤섞기 p = 종목 이름표 뒤섞기 2,000회(종목별 시간 흐름은 유지) · 탐색은 116개 전체의 최댓값 기준(여러 개 훑은 값).

[탐색에서 고르는 조건 — 전부]
  E1 깃발 칸 ≥ 3,000 · 급등 에피소드 ≥ 60      E2 급등 배수 ≥ 1.5            E3 비대칭 ≥ 1.25
  E4 변동성 맞춘 배수 ≥ 1.2 이고 구간 하단 > 1   E5 초과 > 0                    E6 배수 > 1 인 해 ≥ 5(7해 중)
  E7 거래대금 5억 이상에서 배수 ≥ 1.3 · 비대칭 ≥ 1   E8 최댓값 기준 뒤섞기 p < 0.05
  통과한 것을 변동성 맞춘 배수 순으로 늘어놓고, 앞의 것과 급등 칸이 절반 넘게 겹치면(자카드 > 0.5) 버리며 **최대 5개**. 모자라도 풀지 않는다.
[확인에서 남는 조건 — 전부]  (k = 넘어온 개수)
  C1 급등 배수 ≥ 1.3 이고 (1−0.05/k) 구간 하단 > 1   C2 비대칭 > 1   C3 변동성 맞춘 배수의 95% 구간 하단 > 1
  C4 초과 > 0   C5 배수 > 1 인 해 ≥ 3(4해 중)   C6 5억 이상에서 배수 ≥ 1.3   C7 뒤섞기 p < 0.05/k
  C8 짝이면: 두 홑 깃발 중 나은 쪽 배수의 1.1배 이상 — 탐색·확인 둘 다(아니면 아는 홑 신호의 되풀이)
[홑 16개의 '재현' 라벨 — 고르기와 별개] 탐색 구간이 1 을 벗어나고, 확인 구간도 같은 쪽으로 1 을 벗어나면 '살아남음' · 확인이 1 을 걸치거나 반대면 '사라짐' · 탐색부터 1 을 걸치면 '처음부터 없음'.
[기존 지식과 겹침 — 결과와 무관하게 미리 정함 · 겹치면 살아남아도 후보로 안 올린다]
  홑: v20·v60(K53 거래대금 급증) · atrc·rng(K53 수축) · nh(K53 고점 근접·ld_a) · amt(K53·K25·K30) · turn(K59)  → 안 겹치는 홑은 eq · narrow 뿐
  짝: 수축 하 × nh 상(K58) · v20/v60 상 × nh 상(K58 의 '횡보 뺀 판') · turn × nh 상(K59 결론 3) · amt 상 × nh 상(K30·ld_a)
[후보] 확인 여덟을 다 채우고 안 겹치는 것만, 최대 3개. **0개도 정당한 결과다.** 후보여도 등록이 아니라 '새 자료로만 시험할 가설'이다.
[기대(결과 전)] 후보 0개 65% · 1개 25% · 2개 이상 10%. 까닭: 급등을 더 고르는 것은 반토막도 더 고른다(K53) · 고점 근접은 살아남되 1.5배 미달이고 겹침 ·
  크기 작은 쪽·적자 축소는 배수는 나오나 비대칭에서 탈락 · 수축은 1 아래.
[감도 — 라벨을 바꾸지 않음] 창 끝 2026-09-11 까지만(그 뒤 DB 종가가 공식 종가와 조금 다르다) · 폐지 뒤 0원 · ±35% 창 안 뺌 · 격자 시작 다섯 가지 · 반기 블록.
"""
import argparse, hashlib, itertools, json, pickle, sqlite3, sys, time
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
from lib import tenyr

EQDB = ROOT / "research" / "dart_history" / "earnings_q_10y.db"
LAST_OK = "20261021"; H = 120; STEP = 5; START = 260; COST = tenyr.COST; JUMP = 0.35; PEN = 1000.0; FLOOR = 5e8
EXP_END = "20221231"; CON_BEG = "20230101"; SEED = 7; NB = 2000; NP = 2000
BAD = ("084440", "052670", "036220", "101970", "198940")          # 열 밀림 · 재개일 수백 배 · 중간이 빈 셋(base_breakout_20261226.py 와 같음)
CONT = ["v20", "v60", "atrc", "rng", "nh", "eq", "amt"]
FAM = dict(v20="V", v60="V", atrc="C", rng="C", nh="N", eq="S", amt="S", turn="E", narrow="E")
SINGLES = [f"{c}{s}" for c in CONT for s in ("↑", "↓")] + ["turn", "narrow"]
fam = lambda f: FAM[f.rstrip("↑↓")]
PAIRS = [(a, b) for a, b in itertools.combinations(SINGLES, 2) if fam(a) != fam(b)]
ALL = SINGLES + [f"{a}×{b}" for a, b in PAIRS]
DUP = {"v20↑": "K53", "v20↓": "K53", "v60↑": "K53", "v60↓": "K53", "atrc↑": "K53", "atrc↓": "K53", "rng↑": "K53", "rng↓": "K53", "nh↑": "K53·ld_a", "nh↓": "K53",
       "amt↑": "K53·K30", "amt↓": "K53·K25", "turn": "K59", "atrc↓×nh↑": "K58", "rng↓×nh↑": "K58", "v20↑×nh↑": "K58", "v60↑×nh↑": "K58", "nh↑×turn": "K59", "nh↑×amt↑": "K30·ld_a"}


# ───────────── 자료 → 행렬(날 × 종목) ─────────────
def load():
    con = sqlite3.connect(f"file:{tenyr.DB}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
    assert con.execute("SELECT max(date) FROM prices").fetchone()[0] <= LAST_OK, "시세가 2026-10-21 을 넘는다 — 멈춤"
    meta = pd.read_sql("SELECT ticker, name, market, note FROM meta", con).set_index("ticker")
    keep = [t for t in meta.index if tenyr._is_universe(t, meta.market[t], meta.loc[t, "name"] or "") and t not in BAD]
    px = pd.read_sql("SELECT ticker, date, high, low, close, volume FROM prices", con); con.close()
    px = px[px.ticker.isin(keep) & (px.close > 0)]
    M = {c: px.pivot(index="date", columns="ticker", values=c).sort_index() for c in ("high", "low", "close", "volume")}
    C = M["close"]; tick = list(C.columns)
    return dict(dates=np.array(C.index, dtype=str), tick=np.array(tick, dtype=str), C=C.values, V=M["volume"].fillna(0).values, Hi=M["high"].values, Lo=M["low"].values,
                dl=meta.note.reindex(tick).fillna("").str.contains("delisted").values, name=meta.name.reindex(tick).fillna("").values)


def features(D, eq_rows=None):
    """행 i = i 종가까지의 정보. 쓰는 쪽이 D−1 행을 읽는다."""
    C = pd.DataFrame(D["C"]); T = pd.DataFrame(D["V"] > 0) & C.notna(); V = pd.DataFrame(D["V"]).where(C.notna()); p = C.shift(1); r = C / p - 1
    val = C * V; F = {}
    m = lambda x, w, k: x.rolling(w, min_periods=int(w * k)).mean()
    halt2 = (~T & ~T.shift(1, fill_value=True) & C.notna() & p.notna()).astype(float)                 # 가격은 있는데 이틀 연속 거래 0
    F["amt"] = m(val, 20, .75)
    F["v20"] = (F["amt"] / m(val, 60, .75).shift(20)).where(halt2.rolling(80, min_periods=1).sum() == 0)
    F["v60"] = (m(val, 60, .75) / m(val, 120, .75).shift(60)).where(halt2.rolling(180, min_periods=1).sum() == 0)
    Hi = pd.DataFrame(D["Hi"]).where(T); Lo = pd.DataFrame(D["Lo"]).where(T & (pd.DataFrame(D["Lo"]) > 0))
    tr = pd.DataFrame(np.fmax(Hi.values, p.values) - np.fmin(Lo.values, p.values)).where(Hi.notna() & Lo.notna() & p.notna()) / p
    atr = m(tr, 20, .75); F["atrc"] = atr / m(atr, 90, .75)
    rg = (Hi.rolling(20, min_periods=15).max() - Lo.rolling(20, min_periods=15).min()) / C
    F["rng"] = rg / rg.rolling(90, min_periods=68).min()
    F["nh"] = C / C.rolling(252, min_periods=200).max()
    F["vol60"] = r.rolling(60, min_periods=45).std()
    F = {k: v.values for k, v in F.items()}
    full = (C.notna().astype(float).rolling(253).sum() == 253).values
    clean = ((r.abs() > JUMP).astype(float).rolling(252).sum() == 0).values
    F["base"] = full & clean & T.values & (D["C"] >= PEN)
    F.update(fin(D, eq_rows)); return F


def fin(D, rows=None):
    """실적 상태와 자본총계 — 숫자가 다 공개된 날(avail_dt) 이후에만. avail_dt 가 거래일이 아니면 그 다음 거래일 행부터."""
    if rows is None:
        con = sqlite3.connect(f"file:{EQDB}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
        rows = pd.read_sql("SELECT ticker, year, reprt_ord, q_op, q_op_prev, equity, avail_dt FROM earnings_q_10y WHERE avail_dt IS NOT NULL AND avail_dt <= ?", con, params=(LAST_OK,)); con.close()
    n, m = D["C"].shape; dates = D["dates"]; col = {t: j for j, t in enumerate(D["tick"])}
    st = np.zeros((n, m), np.int8); eq = np.full((n, m), np.nan)                                       # st: 0 모름 · 1 turn · 2 narrow · 3 그 밖
    rows = rows[rows.ticker.isin(col)].assign(per=lambda x: x.year * 10 + x.reprt_ord).sort_values(["ticker", "avail_dt", "per"])
    for t, g in rows.groupby("ticker"):
        j = col[t]; best = -1; ev = []
        for per, a, q, qp, e in zip(g.per, g.avail_dt, g.q_op, g.q_op_prev, g.equity):
            if per <= best:                                                                           # 더 늦은 분기가 이미 나왔으면 뒤늦은 옛 분기는 안 쓴다
                continue
            best = per; ev.append((int(np.searchsorted(dates, a)), q, qp, e))
        for k, (i, q, qp, e) in enumerate(ev):
            end = ev[k + 1][0] if k + 1 < len(ev) else n
            if np.isfinite(q) and np.isfinite(qp):
                st[i:min(end, i + 90), j] = 1 if (qp < 0 < q) else 2 if (q < 0 and qp < 0 and q > qp) else 3
            if e is not None and np.isfinite(e):
                eq[i:min(end, i + 250), j] = e
    return dict(st=st, eq=eq)


def paths(D, dead0=False, nojump=False):
    """행 d = D 일 종가에 사서 D+1~D+120. up·dn·r120 과 자료 오류 창."""
    C0 = pd.DataFrame(D["C"]); n, m = C0.shape; dl = D["dl"]; T = D["V"] > 0
    F = C0.copy(); F.loc[:, dl] = F.loc[:, dl].ffill(); gone = F.notna().values & C0.isna().values
    if dead0:
        F = F.where(~gone, 0.0)
    r = (C0 / C0.ffill().shift(1) - 1).values
    left = C0.notna()[::-1].cumsum()[::-1].values; halted = np.vstack([np.zeros((1, m), bool), ~T[:-1]])
    with np.errstate(invalid="ignore"):
        upj = r > JUMP; J = upj | ((r < -JUMP) & ~halted & ~(dl[None, :] & (left <= 15)))
        lock = T & (D["Hi"] == D["Lo"]) & (r >= 0.29)
    cj = np.vstack([np.zeros((1, m)), np.cumsum(J, 0)])
    fw = F[::-1].rolling(H, min_periods=H).max()[::-1].shift(-1).values; lw = F[::-1].rolling(H, min_periods=H).min()[::-1].shift(-1).values
    out = {k: np.full((n, m), np.nan) for k in ("mfe", "mae", "r")}; a = np.arange(0, n - H); E = D["C"][a]
    buy = T[a] & ~lock[a] & np.isfinite(E); bad = (cj[a + H + 1] - cj[a + 1]) > 0
    ok = buy & np.isfinite(F.values[a + H]) & (np.ones_like(bad) if nojump else ~bad)
    with np.errstate(all="ignore"):
        out["mfe"][a] = np.where(ok, fw[a] / E - 1, np.nan); out["mae"][a] = np.where(ok, lw[a] / E - 1, np.nan); out["r"][a] = np.where(ok, F.values[a + H] / E - 1 - COST, np.nan)
    out["bad"] = np.zeros((n, m), bool); out["bad"][a] = buy & bad
    return out


# ───────────── 격자 자료 ─────────────
def grid(D, F, P, part, offset=0, cut=LAST_OK, floor=0.0):
    """part: 'E' 탐색 / 'C' 확인. 여기서만 기간을 자른다."""
    dates = D["dates"]; n = len(dates); idx = []
    for d in range(START + 1 + offset, n - H, STEP):
        if part == "E" and dates[d + H] <= EXP_END: idx.append(d)
        if part == "C" and dates[d] >= CON_BEG and dates[d + H] <= cut: idx.append(d)
    idx = np.array(idx); t = idx - 1
    U = F["base"][t] & np.isfinite(P["mfe"][idx]) & np.isfinite(P["mae"][idx]) & np.isfinite(F["vol60"][t]) & (F["amt"][t] >= floor)
    keep = U.sum(1) >= tenyr.MIN_OK; idx, t, U = idx[keep], t[keep], U[keep]
    G = dict(idx=idx, U=U, up=U & (P["mfe"][idx] >= 1 - 1e-9), dn=U & (P["mae"][idx] <= -.5 + 1e-9), r=np.where(U, P["r"][idx], np.nan), mfe=np.where(U, P["mfe"][idx], np.nan),
             X={k: np.where(U, F[k][t], np.nan) for k in CONT}, st=np.where(U, F["st"][t], 0), bad=F["base"][t] & P["bad"][idx], date=dates[idx])
    G["q"] = np.array([d[:4] + "Q" + str((int(d[4:6]) + 2) // 3) for d in G["date"]]); G["h"] = np.array([d[:4] + ("a" if d[4:6] <= "06" else "b") for d in G["date"]]); G["y"] = np.array([d[:4] for d in G["date"]])
    G["vq"] = np.where(U, np.minimum(np.floor(pd.DataFrame(np.where(U, F["vol60"][t], np.nan)).rank(axis=1, pct=True, method="first").values * 5 - 1e-9), 4), -1).astype(int)
    G["rk"] = {k: pd.DataFrame(G["X"][k]).rank(axis=1, pct=True).values for k in CONT}
    return G


def flag(G, name):
    """(깃발, 그 재료 값이 있는 칸)"""
    if "×" in name:
        a, b = name.split("×"); fa, aa = flag(G, a); fb, ab = flag(G, b); return fa & fb, aa & ab
    if name in ("turn", "narrow"):
        return G["st"] == (1 if name == "turn" else 2), G["st"] > 0
    rk = G["rk"][name[:-1]]; av = np.isfinite(rk)
    with np.errstate(invalid="ignore"):
        return (rk > .8 if name[-1] == "↑" else rk <= .2) & av, av


def expect(ev, av, vq=None):
    """칸마다 기대 확률: 같은 날(또는 같은 날 × 변동성 5분위) 그 재료가 있는 종목의 사건 비율."""
    if vq is None:
        s = av.sum(1, keepdims=True); return np.where(av, (ev & av).sum(1, keepdims=True) / np.maximum(s, 1), 0.0)
    out = np.zeros(ev.shape)
    for k in range(5):
        c = av & (vq == k); out += np.where(c, (ev & c).sum(1, keepdims=True) / np.maximum(c.sum(1, keepdims=True), 1), 0.0)
    return out


def blocks(x, lab):
    u = np.unique(lab); return np.array([x[lab == b].sum() for b in u])


def ratio_ci(num, den, alpha=.05, wid=1.0, seed=SEED):
    rng = np.random.default_rng(seed); k = len(num); ix = rng.integers(0, k, (NB, k)); a, b = num[ix].sum(1), den[ix].sum(1)
    with np.errstate(all="ignore"):
        L = np.log(np.maximum(a, 1e-9) / b)
    c = np.log(max(num.sum(), 1e-9) / den.sum()); lo, hi = np.nanpercentile(L, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return float(np.exp(c + (lo - c) * wid)), float(np.exp(c + (hi - c) * wid))


def episodes(G, mask):
    n = 0
    for j in np.flatnonzero(mask.any(0)):
        k = G["idx"][mask[:, j]]; n += 1 + int((np.diff(k) > H).sum())
    return n


def measure(G, name, wid=1.0, alpha=.05, lab="q"):
    f, av = flag(G, name); up, dn = G["up"], G["dn"]; q = G[lab]; f = f & av
    eu, ed, ev = expect(up, av), expect(dn, av), expect(up, av, G["vq"]); evd = expect(dn, av, G["vq"])
    s = lambda x: (x * f).sum(1).astype(float)
    U_, EU, DN_, ED, EV, EVD = s(up), s(eu), s(dn), s(ed), s(ev), s(evd)
    div = lambda a, b: float(a.sum() / b.sum()) if b.sum() > 0 else np.nan
    with np.errstate(all="ignore"):
        import warnings; warnings.simplefilter("ignore")
        base = np.nanmean(np.where(av, G["r"], np.nan), 1); fx = np.nanmean(np.where(f, G["r"], np.nan), 1); ex = (fx - base) * 100
        md = (np.nanmedian(np.where(f, G["r"], np.nan), 1) - np.nanmedian(np.where(av, G["r"], np.nan), 1)) * 100
    ys = np.unique(G["y"]); yl = {y: div(U_[G["y"] == y], EU[G["y"] == y]) for y in ys}
    lo, hi = ratio_ci(blocks(U_, q), blocks(EU, q), alpha, wid); vlo, vhi = ratio_ci(blocks(EV * 0 + U_, q), blocks(EV, q), .05, wid)
    dlo, dhi = ratio_ci(blocks(DN_, q), blocks(ED, q), .05, wid)
    n = int(f.sum())
    return dict(깃발=name, n=n, 에피=episodes(G, f & up), 급등률=float(U_.sum() / max(n, 1) * 100), 배수=div(U_, EU), 하=lo, 상=hi, 반토막배수=div(DN_, ED), 반하=dlo, 반상=dhi, 비대칭=float(np.divide(div(U_, EU), div(DN_, ED) or np.nan)),
                변동배수=div(U_, EV), 변하=vlo, 변상=vhi, 변동반토막=div(DN_, EVD), 초과=float(np.nanmean(ex)), 중앙초과=float(np.nanmean(md)), 양해=sum(v > 1 for v in yl.values()), 해=len(ys), 해별={k: round(v, 2) for k, v in yl.items()})


# ───────────── 종목 이름표 뒤섞기 ─────────────
def perm_lifts(G, names, npm=NP, seed=SEED):
    """깃발의 열(종목)을 통째로 다른 종목에 붙인다. 반환: 뒤섞은 배수 (npm × 깃발)."""
    m = G["U"].shape[1]; rng = np.random.default_rng(seed); perms = np.array([rng.permutation(m) for _ in range(npm)]); ar = np.arange(m); out = np.full((npm, len(names)), np.nan)
    for k, nm in enumerate(names):
        f, av = flag(G, nm); ff = f.astype(np.float32); A = ff.T @ (G["up"] & av).astype(np.float32); B = ff.T @ expect(G["up"], av).astype(np.float32)
        out[:, k] = [A[p, ar].sum() / B[p, ar].sum() for p in perms]
    return out


def calibrate(G, names, npm=300, seed=11):
    """가짜 깃발에서 분기 블록 95% 구간이 1 을 놓치는 비율 → 폭 배수."""
    m = G["U"].shape[1]; rng = np.random.default_rng(seed); ar = np.arange(m); uq = np.unique(G["q"]); recs = []
    for nm in names:
        f, av = flag(G, nm); ff = f.astype(np.float32); e = expect(G["up"], av).astype(np.float32); u = (G["up"] & av).astype(np.float32); ps = [rng.permutation(m) for _ in range(npm)]
        a = np.zeros((npm, len(uq))); b = np.zeros((npm, len(uq)))
        for z, qq in enumerate(uq):
            s = G["q"] == qq; A = ff[s].T @ u[s]; B = ff[s].T @ e[s]
            for i, p in enumerate(ps): a[i, z] = A[p, ar].sum(); b[i, z] = B[p, ar].sum()
        for i in range(npm):
            c = a[i].sum() / b[i].sum(); lo, hi = ratio_ci(a[i], b[i]); recs.append((np.log(c), np.log(lo / c), np.log(hi / c)))
    R = np.array(recs); fp = {}
    for w in np.round(np.arange(1, 3.01, .1), 1):
        fp[float(w)] = float(((R[:, 0] + R[:, 1] * w > 0) | (R[:, 0] + R[:, 2] * w < 0)).mean())
        if fp[float(w)] <= .05: break
    return float(w), fp


# ───────────── 단계 ─────────────
def describe(G, D):
    """사건 대 같은 날 시장 중앙값 · 사건의 재료 순위."""
    U, up = G["U"], G["up"]; dl = D["dl"][None, :]; o = {}
    yr = [dict(해=y, 칸=int(U[s].sum()), 급등칸=int(up[s].sum()), 급등률=up[s].sum() / U[s].sum() * 100, 반토막률=G["dn"][s].sum() / U[s].sum() * 100,
               시장중앙_r120=float(np.mean([np.nanmedian(x) for x in G["r"][s]]) * 100), 에피=episodes(dict(idx=G["idx"][s]), up[s])) for y in np.unique(G["y"]) for s in [G["y"] == y]]
    o["해별"] = yr; o["날"] = [len(G["idx"]), G["date"][0], G["date"][-1]]; o["급등률"] = float(up.sum() / U.sum() * 100); o["반토막률"] = float(G["dn"].sum() / U.sum() * 100)
    o["에피"] = episodes(G, up); o["급등종목수"] = int(up.any(0).sum()); o["둘다"] = float((up & G["dn"]).sum() / up.sum() * 100)
    o["폐지"] = dict(칸비중=float((U & dl).sum() / U.sum() * 100), 급등비중=float((up & dl).sum() / up.sum() * 100), 폐지_급등률=float((up & dl).sum() / (U & dl).sum() * 100), 폐지_반토막률=float((G["dn"] & dl).sum() / (U & dl).sum() * 100),
                  폐지빼면_급등률=float((up & ~dl).sum() / (U & ~dl).sum() * 100), 폐지빼면_반토막률=float((G["dn"] & ~dl).sum() / (U & ~dl).sum() * 100), 종목=int((U & dl).any(0).sum()))
    med = np.nanmedian(G["r"], 1, keepdims=True); mm = np.nanmedian(G["mfe"], 1, keepdims=True); one = np.ones_like(G["r"])
    o["사건_끝수익중앙"] = float(np.median(G["r"][up]) * 100); o["같은날시장_끝수익중앙"] = float(np.median((med * one)[up]) * 100); o["사건_최고중앙"] = float(np.median(G["mfe"][up]) * 100); o["같은날시장_최고중앙"] = float(np.median((mm * one)[up]) * 100)
    o["사건_끝에도두배"] = float((G["r"][up] >= 1 - COST).mean() * 100); o["자료오류로뺀칸"] = int(G["bad"].sum())
    first = np.zeros_like(up)
    for j in np.flatnonzero(up.any(0)):
        w = np.flatnonzero(up[:, j]); k = G["idx"][w]; first[w[np.r_[True, np.diff(k) > H]], j] = True
    rows = []
    for c in CONT:
        x, rk = G["X"][c], G["rk"][c]; a = up & np.isfinite(rk); f1 = first & np.isfinite(rk); md = np.nanmedian(x, 1, keepdims=True) * one
        qs = [blocks(np.where(a, rk - .5, 0).sum(1), G["q"]), blocks(a.sum(1).astype(float), G["q"])]; ix = np.random.default_rng(SEED).integers(0, len(qs[0]), (NB, len(qs[0]))); b = qs[0][ix].sum(1) / qs[1][ix].sum(1)
        rows.append(dict(재료=c, 사건중앙=float(np.median(x[a])), 같은날시장중앙=float(np.median(md[a])), 순위평균=float(rk[a].mean() * 100), 하=float(np.percentile(b, 2.5) * 100 + 50), 상=float(np.percentile(b, 97.5) * 100 + 50), 출발일순위=float(rk[f1].mean() * 100), 있음=float(np.isfinite(rk[U]).mean() * 100), 폐지있음=float(np.isfinite(rk[U & dl]).mean() * 100)))
    k = G["st"] > 0
    for nm, v in (("turn", 1), ("narrow", 2)):
        rows.append(dict(재료=nm, 사건중앙=float((G["st"][up & k] == v).mean() * 100), 같은날시장중앙=float(expect(G["st"] == v, k)[up & k].mean() * 100), 있음=float(k[U].mean() * 100), 폐지있음=float(k[U & dl].mean() * 100)))
    o["DNA"] = rows; return o


def table(rows):
    cols = ["깃발", "n", "에피", "급등률", "배수", "하", "상", "반토막배수", "비대칭", "변동배수", "변하", "변상", "초과", "중앙초과", "양해", "해"]
    print(pd.DataFrame(rows)[cols].to_string(index=False, float_format=lambda x: f"{x:.2f}"), flush=True)


def sensitivity(D, F, P, part, names):
    out = {}
    def run(tag, **kw):
        pp = kw.pop("P", P); G = grid(D, F, pp, part, **kw); out[tag] = {n: {k: v for k, v in measure(G, n).items() if k in ("n", "배수", "하", "상", "비대칭", "변동배수", "초과", "반토막배수")} for n in names}
    run("5억이상", floor=FLOOR); run("폐지뒤0원", P=paths(D, dead0=True)); run("자료오류창안뺌", P=paths(D, nojump=True))
    for o in range(1, STEP): run(f"격자{o}", offset=o)
    if part == "C": run("20260911까지", cut="20260911")
    G = grid(D, F, P, part); out["반기블록"] = {n: {k: v for k, v in measure(G, n, lab="h").items() if k in ("배수", "하", "상", "변하", "변상")} for n in names}
    return out


def explore(D, F, P, out):
    G = grid(D, F, P, "E"); assert D["dates"][G["idx"].max() + H] <= EXP_END
    desc = describe(G, D); w, fp = calibrate(G, SINGLES); print("구간 폭 배수", w, fp, flush=True)
    R = [measure(G, n, w) for n in ALL]; pl = perm_lifts(G, ALL); mu, sd = np.nanmean(pl, 0), np.nanstd(pl, 0); mx = np.nanmax((pl - mu) / sd, 1)
    G5 = grid(D, F, P, "E", floor=FLOOR)
    for k, r in enumerate(R):
        r["뒤섞기p"] = float((1 + (pl[:, k] >= r["배수"]).sum()) / (NP + 1)); r["최대p"] = float((1 + (mx >= (r["배수"] - mu[k]) / sd[k]).sum()) / (NP + 1))
        r5 = measure(G5, r["깃발"], w); r["배수5억"] = r5["배수"]; r["비대칭5억"] = r5["비대칭"]
        r["E"] = [r["n"] >= 3000 and r["에피"] >= 60, r["배수"] >= 1.5, r["비대칭"] >= 1.25, r["변동배수"] >= 1.2 and r["변하"] > 1, r["초과"] > 0, r["양해"] >= 5, r["배수5억"] >= 1.3 and r["비대칭5억"] >= 1, r["최대p"] < .05]
        r["E"] = [bool(x) for x in r["E"]]
    pas = sorted([r for r in R if all(r["E"])], key=lambda r: -r["변동배수"]); picks = []
    for r in pas:
        a = flag(G, r["깃발"])[0] & G["up"]
        if all((a & b).sum() / (a | b).sum() <= .5 for b in (flag(G, p)[0] & G["up"] for p in picks)): picks.append(r["깃발"])
        if len(picks) == 5: break
    json.dump(dict(desc=desc, wid=w, fp=fp, rows=R, passed=[r["깃발"] for r in pas], picks=picks), open(out / "explore.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in desc.items() if k != "DNA"}, ensure_ascii=False)); print(pd.DataFrame(desc["DNA"]).to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    table(R[:len(SINGLES)]); print("\n짝 — 배수 상위 25"); table(sorted(R[len(SINGLES):], key=lambda r: -r["배수"])[:25])
    print("\n조건별 통과 수", np.array([r["E"] for r in R]).sum(0).tolist(), "/", len(R)); print("통과", [r["깃발"] for r in pas], "→ 넘기는 것", picks)


def confirm(D, F, P, out):
    J = json.load(open(out / "explore.json", encoding="utf-8")); picks = J["picks"]; k = max(len(picks), 1); ex = {r["깃발"]: r for r in J["rows"]}
    G = grid(D, F, P, "C"); assert min(G["date"].tolist()) >= CON_BEG; desc = describe(G, D); w, fp = calibrate(G, SINGLES); print("구간 폭 배수", w, fp, flush=True)
    names = SINGLES + [p for p in picks if p not in SINGLES]; R = [measure(G, n, w) for n in names]; by = {r["깃발"]: r for r in R}; pl = perm_lifts(G, names); G5 = grid(D, F, P, "C", floor=FLOOR)
    for z, r in enumerate(R):
        r["뒤섞기p"] = float((1 + (pl[:, z] >= r["배수"]).sum()) / (NP + 1)); r5 = measure(G5, r["깃발"], w); r["배수5억"] = r5["배수"]; r["비대칭5억"] = r5["비대칭"]
        e = ex[r["깃발"]]; side = lambda x: 1 if x["하"] > 1 else -1 if x["상"] < 1 else 0
        r["재현"] = "처음부터 없음" if side(e) == 0 else "살아남음" if side(r) == side(e) else "사라짐"; r["겹침"] = DUP.get(r["깃발"], "")
        if r["깃발"] in picks:
            a = measure(G, r["깃발"], w, .05 / k); r["하k"] = a["하"]; r["상k"] = a["상"]; inc = True
            if "×" in r["깃발"]:
                p, q = r["깃발"].split("×"); inc = r["배수"] >= 1.1 * max(by[p]["배수"], by[q]["배수"]) and e["배수"] >= 1.1 * max(ex[p]["배수"], ex[q]["배수"])
            r["C"] = [bool(x) for x in [r["배수"] >= 1.3 and a["하"] > 1, r["비대칭"] > 1, r["변하"] > 1, r["초과"] > 0, r["양해"] >= 3, r["배수5억"] >= 1.3, r["뒤섞기p"] < .05 / k, inc]]
            r["후보"] = all(r["C"]) and not r["겹침"]
    json.dump(dict(desc=desc, wid=w, fp=fp, rows=R, picks=picks), open(out / "confirm.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({k_: v for k_, v in desc.items() if k_ != "DNA"}, ensure_ascii=False)); print(pd.DataFrame(desc["DNA"]).to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    table(R); [print(r["깃발"], r["재현"], r["겹침"], r.get("C"), r.get("후보")) for r in R]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("stage", choices=["prep", "count", "explore", "confirm", "sensE", "sensC"]); ap.add_argument("--out", required=True); a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True); t0 = time.time(); pk = out / "cache.pkl"
    if a.stage == "prep" or not pk.exists():                                                           # 행렬만 저장해 뒤 단계를 나란히 돌린다
        D = load(); F = features(D); P = paths(D); pickle.dump((D, F, P), open(pk, "wb"), protocol=5)
    D, F, P = pickle.load(open(pk, "rb"))
    print("sha256", hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16], "· 종목", len(D["tick"]), "· 폐지", int(D["dl"].sum()), "· 날", len(D["dates"]), D["dates"][-1], f"· {time.time()-t0:.0f}s", flush=True)
    if a.stage.startswith("sens"):                                                                     # 감도는 explore 가 고른 목록이 있어야 돈다
        pc = json.load(open(out / "explore.json", encoding="utf-8"))["picks"]; res = sensitivity(D, F, P, a.stage[-1], SINGLES + [p for p in pc if p not in SINGLES])
        json.dump(res, open(out / f"{a.stage}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(pd.DataFrame({k: {n: round(v["배수"], 2) for n, v in d.items()} for k, d in res.items()}).to_string())
    elif a.stage == "count":                                                                             # 사건 비율을 안 본다 — 칸 수와 재료 채움률만
        for part in "EC":
            G = grid(D, F, P, part); print(part, len(G["idx"]), G["date"][0], G["date"][-1], "칸", int(G["U"].sum()), "하루 중앙", int(np.median(G["U"].sum(1))), "분기", len(np.unique(G["q"])),
                                           {n: int(flag(G, n)[0].sum()) for n in SINGLES}, "빈 재료%", {c: round(float(np.isnan(G["rk"][c][G["U"]]).mean() * 100), 1) for c in CONT})
    elif a.stage != "prep":
        (explore if a.stage == "explore" else confirm)(D, F, P, out)
    print(f"끝 {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
