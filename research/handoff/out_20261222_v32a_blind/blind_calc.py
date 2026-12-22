# -*- coding: utf-8 -*-
"""v32a 판정 값의 독립 계산 (눈가림 · 읽기 전용).

근거로 본 글: PREREGISTER_v32a.md §2~§4 · VERDICT_RULES.md §1 · REQUEST_20261220_v32a_blind_calc.md
실행: python -X utf8 research/handoff/out_20261222_v32a_blind/blind_calc.py
산출: 같은 폴더의 tables.md (답 문서에 넣을 표) · baskets.csv · cells.csv
DB 는 mode=ro 로만 연다. 다른 저장소 코드를 import 하지 않는다.
"""
import sqlite3, os, sys, csv, datetime as dt, statistics
from collections import defaultdict
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
H = os.path.join(ROOT, "history.db").replace("\\", "/")
O = os.path.abspath(os.path.join(ROOT, "..", "dh-q7m3k-data", "ohlcv.db")).replace("\\", "/")

REG = "20261026"
CUT = "20261221"
NEW, PAIR = "v32a", "v30"
MARKETS = ("kospi", "kosdaq")
TOPN = 10
NBOOT, SEED = 4000, 7
DENOM_PREREG = 8
QTOL = 0.12
PRICE_FROM = "20260901"

out = []
def P(*a):
    s = " ".join(str(x) for x in a)
    out.append(s)
    print(s)

h = sqlite3.connect(f"file:{H}?mode=ro", uri=True)
o = sqlite3.connect(f"file:{O}?mode=ro", uri=True)

# ---------------------------------------------------------------- 자를 날짜 확인
n_fl_next = o.execute("select count(*) from daily_flows where date='20261222'").fetchone()[0]
if n_fl_next == 0:
    print("daily_flows 에 20261222 행이 없다 — 계산하지 않는다.")
    sys.exit(0)

# ---------------------------------------------------------------- 달력·가격
daycnt = o.execute("select date,count(*),sum(case when volume>0 then 1 else 0 end) from daily_ohlcv where date>=? and date<=? group by 1 order by 1",
                   (PRICE_FROM, CUT)).fetchall()
cal = [d for d, n, nv in daycnt]
calpos = {d: i for i, d in enumerate(cal)}
px = {}   # (ticker,date) -> (close, is_suspended, volume)
for t, d, c, s, v in o.execute("select ticker,date,close,is_suspended,volume from daily_ohlcv where date>=? and date<=?", (PRICE_FROM, CUT)):
    px[(t, d)] = (c, s, v)
fl = {}   # (ticker,date) -> (close, fetched_at)
for t, d, c, f in o.execute("select ticker,date,close,fetched_at from daily_flows where date>=? and date<=?", (PRICE_FROM, CUT)):
    fl[(t, d)] = (c, f)
fl_tickers = {t for (t, d) in fl}

# ---------------------------------------------------------------- run·게이트
runs_new = [r[0] for r in h.execute("select distinct run_id from v3_scores where model_id=? and run_id>=? and run_id<=? order by 1", (NEW, REG, CUT))]
runs_pair = {r[0] for r in h.execute("select distinct run_id from v3_scores where model_id=? and run_id>=? and run_id<=?", (PAIR, REG, CUT))}
distinct_models = [r[0] for r in h.execute("select distinct model_id from v3_scores order by 1")]
DENOM_REAL = len(distinct_models)

# 부분실행: stage1 행 수 < 중앙값 × 0.3 (run 합계 기준 · 중앙값은 CUT 까지 전체 run)
s1 = defaultdict(dict)
for rid, m, n in h.execute("select run_id,market,count(*) from stage1_oversold where run_id<=? group by 1,2", (CUT,)):
    s1[rid][m] = n
s1tot = {rid: sum(d.values()) for rid, d in s1.items()}
med_all = statistics.median(s1tot.values())
med_mkt = {m: statistics.median([d[m] for d in s1.values() if m in d]) for m in MARKETS}
s1_ts = defaultdict(set)
for rid, ts in h.execute("select distinct run_id,run_timestamp from stage1_oversold where run_id>=? and run_id<=?", (REG, CUT)):
    s1_ts[rid].add(ts)

def parse_ts(s):
    try:
        return dt.datetime.fromisoformat(s)
    except Exception:
        return None

frozen = defaultdict(lambda: defaultdict(set))
for mid, rid, fa in h.execute("select distinct model_id,run_id,frozen_at from v3_scores where model_id in (?,?) and run_id>=? and run_id<=?", (NEW, PAIR, REG, CUT)):
    frozen[mid][rid].add(fa)

excluded = []   # (run, 까닭)
kept = []
for rid in runs_new:
    why = []
    tot = s1tot.get(rid)
    if tot is None:
        why.append("stage1 행 없음")
    else:
        if tot < med_all * 0.3:
            why.append(f"부분실행(stage1 {tot} < 중앙값 {med_all:.0f}×0.3)")
        for m in MARKETS:
            n = s1[rid].get(m, 0)
            if n < med_mkt[m] * 0.3:
                why.append(f"부분실행-시장({m} stage1 {n} < 중앙값 {med_mkt[m]:.0f}×0.3)")
    for mid in (NEW, PAIR):
        ts = sorted(x for x in (parse_ts(f) for f in frozen[mid].get(rid, ())) if x)
        if len(ts) >= 2 and (ts[-1] - ts[0]).total_seconds() >= 3600:
            why.append(f"이중실행({mid} frozen_at 간격 {(ts[-1]-ts[0]).total_seconds()/60:.0f}분)")
    if rid not in runs_pair:
        why.append("v30 행 없음")
    if why:
        excluded.append((rid, " · ".join(why)))
    else:
        kept.append(rid)

# 앵커 = run 날짜 이하의 마지막 거래일. 같은 앵커가 둘이면 run_id == 앵커 인 것을 남기고, 없으면 가장 이른 run.
def anchor_of(rid):
    c = [d for d in cal if d <= rid]
    return c[-1] if c else None

by_anchor = defaultdict(list)
for rid in kept:
    by_anchor[anchor_of(rid)].append(rid)
anchors = []      # (anchor_date, run_id)
dedup_dropped = []
for a in sorted(by_anchor):
    rs = sorted(by_anchor[a])
    keep = a if a in rs else rs[0]
    anchors.append((a, keep))
    for r in rs:
        if r != keep:
            dedup_dropped.append((r, a, keep))

first_pos = calpos[anchors[0][0]]
last_pos = calpos[anchors[-1][0]]
missing_days = [d for d in cal[first_pos:last_pos + 1] if d not in by_anchor]
weekday_nontrading = []
d0 = dt.date(int(REG[:4]), int(REG[4:6]), int(REG[6:]))
d1 = dt.date(int(CUT[:4]), int(CUT[4:6]), int(CUT[6:]))
x = d0
while x <= d1:
    s = x.strftime("%Y%m%d")
    if x.weekday() < 5 and s not in calpos:
        weekday_nontrading.append(s)
    x += dt.timedelta(days=1)

# ---------------------------------------------------------------- 바구니
def basket(mid, rid, m):
    rows = h.execute("select ticker,final_score_v3 from v3_scores where model_id=? and run_id=? and market=? and final_score_v3>-999",
                     (mid, rid, m)).fetchall()
    rows.sort(key=lambda r: (-r[1], r[0]))
    tie = len(rows) > TOPN and rows[TOPN - 1][1] == rows[TOPN][1]
    return [r[0] for r in rows[:TOPN]], len(rows), tie

baskets = {}   # (anchor, m, mid) -> tickers
bask_meta = {}
for a, rid in anchors:
    for m in MARKETS:
        for mid in (NEW, PAIR):
            b, n, tie = basket(mid, rid, m)
            baskets[(a, m, mid)] = b
            bask_meta[(a, m, mid)] = (n, tie)

# ---------------------------------------------------------------- 칸 수익
def db_cell(t, a, hz):
    """DB 종가 칸. 반환 dict 또는 None(창 안 닫힘)."""
    ep = calpos[a] + 1
    xp = ep + hz
    if xp >= len(cal):
        return None
    e, xdate = cal[ep], cal[xp]
    r0 = px.get((t, e))
    if r0 is None or r0[0] is None or r0[0] <= 0:
        return dict(t=t, buy=e, filled=False, why="진입일 종가 없음" if r0 is None else "진입일 종가 0 이하")
    p0 = r0[0]
    sell, p1, how = None, None, "청산일 종가"
    r1 = px.get((t, xdate))
    if r1 is not None and r1[0] is not None and r1[0] > 0:
        sell, p1 = xdate, r1[0]
    else:
        how = "마지막 가격"
        for k in range(xp - 1, ep - 1, -1):
            rr = px.get((t, cal[k]))
            if rr is not None and rr[0] is not None and rr[0] > 0:
                sell, p1 = cal[k], rr[0]
                break
    susp_buy = bool(r0[1]) or (r0[2] is not None and r0[2] == 0)
    susp_sell = False
    rs = px.get((t, sell))
    if rs is not None:
        susp_sell = bool(rs[1]) or (rs[2] is not None and rs[2] == 0)
    return dict(t=t, buy=e, sell=sell, p0=p0, p1=p1, r=p1 / p0 - 1, filled=True, how=how,
                susp_buy=susp_buy, susp_sell=susp_sell)

def fl_valid(t, d):
    """(값, 상태) 상태: ok / none(행 없음·값 없음) / stale(다시 안 받아짐)"""
    r = fl.get((t, d))
    if r is None or r[0] is None:
        return None, "none"
    f = r[1]
    fd = (f or "")[:10].replace("-", "")[:8] if f else ""
    if len(fd) != 8 or not fd.isdigit():
        return None, "stale"
    if not (fd > d):
        return None, "stale"
    return r[0], "ok"

def off_cell(c):
    """공식 종가 수익. 반환 (r, 대체 까닭 또는 None)"""
    t = c["t"]
    fb, sb = fl_valid(t, c["buy"])
    fs, ss = fl_valid(t, c["sell"])
    if sb == "stale" or ss == "stale":
        return c["r"], "다시 안 받아진 행(" + ("사는 날" if sb == "stale" else "") + ("·" if sb == "stale" and ss == "stale" else "") + ("파는 날" if ss == "stale" else "") + ")"
    if sb == "none":
        return c["r"], "빈 칸(사는 날 공식 종가 없음" + (" · 수급표에 없는 종목" if t not in fl_tickers else "") + ")"
    if fb <= 0:
        return c["r"], "빈 칸(사는 날 공식 종가 0 이하)"
    if ss == "none":
        return c["r"], "빈 칸(파는 날 공식 종가 없음)"
    if fs <= 0:
        return c["r"], "빈 칸(파는 날 공식 종가 0 이하)"
    qb, qs = c["p0"] / fb, c["p1"] / fs
    if abs(qs / qb - 1) > QTOL:
        return c["r"], f"비율(q사는날 {qb:.4f} · q파는날 {qs:.4f})"
    return fs / fb - 1, None

cells = []      # 기록용
subs = []       # 대체 칸

def anchor_D(a, hz, official=False, suspended_as_cash=False):
    """반환 (D 또는 None, {market: (d, r_new, r_pair, nfill_new, nfill_pair)}, 까닭)"""
    res, why = {}, []
    for m in MARKETS:
        mv = {}
        for mid in (NEW, PAIR):
            rs = []
            for t in baskets[(a, m, mid)]:
                c = db_cell(t, a, hz)
                if c is None:
                    return None, {}, "창 안 닫힘"
                if not c["filled"]:
                    if not official and not suspended_as_cash:
                        cells.append((a, hz, m, mid, t, c["buy"], "", "", "", "", c["why"], ""))
                    continue
                if suspended_as_cash and c["susp_buy"]:
                    continue
                if official:
                    r, sw = off_cell(c)
                    if sw:
                        subs.append((a, hz, m, mid, t, c["buy"], c["sell"], sw))
                    rs.append(r)
                else:
                    rs.append(c["r"])
                    if not suspended_as_cash:
                        cells.append((a, hz, m, mid, t, c["buy"], c["sell"], c["p0"], c["p1"], round(c["r"], 6), c["how"],
                                      ("진입일 정지/거래량0 " if c["susp_buy"] else "") + ("청산일 정지/거래량0" if c["susp_sell"] else "")))
            mv[mid] = (float(np.mean(rs)) if rs else None, len(rs))
        if mv[NEW][0] is None or mv[PAIR][0] is None:
            res[m] = None
            why.append(f"{m}: 체결 0 바구니({NEW} {mv[NEW][1]}·{PAIR} {mv[PAIR][1]})")
        else:
            res[m] = (mv[NEW][0] - mv[PAIR][0], mv[NEW][0], mv[PAIR][0], mv[NEW][1], mv[PAIR][1])
    if any(v is None for v in res.values()):
        return None, res, " / ".join(why)
    return float(np.mean([res[m][0] for m in MARKETS])), res, ""

# ---------------------------------------------------------------- 통계
def week_key(a):
    d = dt.date(int(a[:4]), int(a[4:6]), int(a[6:]))
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"

def boot_iid(v, lo, hi, legacy=False):
    v = np.asarray(v, float)
    n = len(v)
    if n == 0:
        return (float("nan"), float("nan"))
    if legacy:
        rs = np.random.RandomState(SEED)
        idx = rs.randint(0, n, size=(NBOOT, n))
    else:
        rng = np.random.default_rng(SEED)
        idx = rng.integers(0, n, size=(NBOOT, n))
    means = v[idx].mean(axis=1)
    return tuple(float(x) for x in np.percentile(means, [lo, hi]))

def boot_week(items, lo, hi, legacy=False):
    """items: [(anchor, d)]"""
    g = defaultdict(list)
    for a, d in items:
        g[week_key(a)].append(d)
    wk = sorted(g)
    k = len(wk)
    if k < 2:
        return (float("nan"), float("nan"))
    arrs = [np.asarray(g[w], float) for w in wk]
    sums = np.array([x.sum() for x in arrs]); cnts = np.array([len(x) for x in arrs])
    if legacy:
        rs = np.random.RandomState(SEED)
        idx = rs.randint(0, k, size=(NBOOT, k))
    else:
        rng = np.random.default_rng(SEED)
        idx = rng.integers(0, k, size=(NBOOT, k))
    means = sums[idx].sum(axis=1) / cnts[idx].sum(axis=1)
    return tuple(float(x) for x in np.percentile(means, [lo, hi]))

def pct(x):
    return "nan" if x != x else f"{x*100:+.3f}%"

def ci(t):
    return f"[{pct(t[0])}, {pct(t[1])}]"

def stats_block(tag, d20, d10, d10_same):
    """d20/d10: [(anchor, D)]"""
    v = [d for _, d in d20]
    r = {}
    r["n"] = len(v)
    r["mean"] = float(np.mean(v)) if v else float("nan")
    r["median"] = float(np.median(v)) if v else float("nan")
    r["iid"] = boot_iid(v, 2.5, 97.5)
    r["iid_legacy"] = boot_iid(v, 2.5, 97.5, legacy=True)
    r["bonf"] = {}
    for den in sorted({DENOM_PREREG, DENOM_REAL}):
        al = 0.05 / den
        r["bonf"][den] = (boot_iid(v, 100 * al / 2, 100 * (1 - al / 2)), boot_iid(v, 100 * al / 2, 100 * (1 - al / 2), legacy=True))
    r["wk"] = boot_week(d20, 2.5, 97.5)
    r["wk_legacy"] = boot_week(d20, 2.5, 97.5, legacy=True)
    g = defaultdict(list)
    for a, d in d20:
        g[week_key(a)].append(d)
    r["weeks"] = {w: (float(np.mean(x)), len(x)) for w, x in sorted(g.items())}
    r["wk_pos"] = sum(1 for m, _ in r["weeks"].values() if m > 0)
    r["wk_n"] = len(r["weeks"])
    r["wk_ratio"] = r["wk_pos"] / r["wk_n"] if r["wk_n"] else float("nan")
    v10 = [d for _, d in d10]
    r["d10_n"] = len(v10)
    r["d10_mean"] = float(np.mean(v10)) if v10 else float("nan")
    r["d10_iid"] = boot_iid(v10, 2.5, 97.5)
    r["d10_iid_legacy"] = boot_iid(v10, 2.5, 97.5, legacy=True)
    v10s = [d for _, d in d10_same]
    r["d10s_n"] = len(v10s)
    r["d10s_mean"] = float(np.mean(v10s)) if v10s else float("nan")
    r["d10s_iid"] = boot_iid(v10s, 2.5, 97.5)
    return r

def label(r, n_valid, n_h20_closed, den, legacy=False, d10key="d10_iid"):
    iid = r["iid_legacy"] if legacy else r["iid"]
    bonf = r["bonf"][den][1 if legacy else 0]
    wk = r["wk_legacy"] if legacy else r["wk"]
    d10 = r["d10_iid_legacy"] if (legacy and d10key == "d10_iid") else r[d10key]
    if n_valid < 40:
        return "(유효 앵커 40 미만 — 해석표 적용 전 · 기본값 노이즈)", []
    if n_h20_closed == 0 or r["n"] == 0:
        return "판정불가", []
    wk_ok = wk[0] == wk[0]
    if iid[0] > 0:
        miss = []
        if not r["wk_ratio"] >= 0.6: miss.append("주별 양 < 60%")
        if not bonf[0] > 0: miss.append("보정 하단 ≤ 0")
        if not d10[0] > 0: miss.append("D10 iid 하단 ≤ 0")
        if not (wk_ok and wk[0] > 0): miss.append("주블록 하단 ≤ 0(또는 산출 불가)")
        return ("유의" if not miss else "기움"), miss
    if iid[0] <= 0 <= iid[1]:
        return "노이즈", []
    if iid[1] < 0:
        if wk_ok and bonf[1] < 0 and wk[1] < 0:
            return "역작동(유의)", []
        if (bonf[0] <= 0 <= bonf[1]) or (wk_ok and wk[0] <= 0 <= wk[1]):
            return "역작동(유의 아님)", []
        return "노이즈(나머지 칸)", ["iid 상단 < 0 이나 보정·주블록이 표의 칸과 맞지 않음"]
    return "노이즈(나머지 칸)", []

# ================================================================ 출력
P("## 가. 표본")
P("")
P(f"- 등록일 {REG} ~ 자른 날 {CUT}. `v3_scores` 의 v32a run(날짜 ≤ {CUT}) **{len(runs_new)}개**.")
P(f"- 거래일 달력 = `daily_ohlcv` 에 행이 있는 날짜({cal[0]}~{cal[-1]}, {len(cal)}일). 그 기간 평일인데 달력에 없는 날(휴장으로 봄): {', '.join(weekday_nontrading) if weekday_nontrading else '없음'}.")
P(f"- 부분실행 게이트: `stage1_oversold` run 별 행 수(두 시장 합)의 중앙값 {med_all:.0f}(run_id ≤ {CUT} 전체 {len(s1tot)} run) × 0.3 = {med_all*0.3:.0f} 미만이면 제외. 시장별로도 같은 잣대(코스피 중앙 {med_mkt['kospi']:.0f} · 코스닥 중앙 {med_mkt['kosdaq']:.0f})를 겹쳐 봤다.")
P(f"- 이중실행 게이트: 같은 모델·같은 run 의 `frozen_at` 최대−최소 ≥ 60분이면 제외(v32a·v30 둘 다 봄).")
P(f"- 게이트로 제외한 run: {('; '.join(f'{r}({w})' for r, w in excluded)) if excluded else '**없음**'}.")
P(f"- 중복 제거(앵커 = run 날짜 이하 마지막 거래일): {('; '.join(f'{r}→앵커 {a}(남긴 run {k})' for r, a, k in dedup_dropped)) if dedup_dropped else '겹친 앵커 **없음**(모든 run 날짜가 거래일이고 하루 한 run)'}.")
multi_ts = {r: sorted(v) for r, v in s1_ts.items() if len(v) > 1}
def _gapmin(v):
    t = [dt.datetime.strptime(x, "%Y%m%d_%H%M") for x in v]
    return (max(t) - min(t)).total_seconds() / 60
try:
    gaps = [_gapmin(v) for v in multi_ts.values()]
    P(f"- 참고: 등록 후 run 가운데 `stage1_oversold.run_timestamp` 가 둘인 run {len(multi_ts)}개 — 간격 최대 {max(gaps):.0f}분(시장별로 따로 찍힌 것으로 추정 · 이중실행으로 보지 않음)." if gaps else "- 참고: `run_timestamp` 가 둘 이상인 run 없음.")
except Exception as e:
    P(f"- 참고: run_timestamp 가 둘 이상인 run {len(multi_ts)}개(간격 계산 실패 {e}).")
P(f"- 첫 앵커~마지막 앵커 사이 거래일인데 앵커가 없는 날(빠진 날): {', '.join(missing_days) if missing_days else '**없음**'}.")
P(f"- **유효 앵커 {len(anchors)}개** ({anchors[0][0]} ~ {anchors[-1][0]}). 가격 날짜 차(마지막 가격일 위치 − 첫 앵커 위치) = {calpos[CUT]-first_pos}.")
P("")

rowsA = []
D20, D10 = {}, {}
D20o, D10o = {}, {}
det20, det10, det20o, det10o = {}, {}, {}, {}
why20, why10 = {}, {}
for a, rid in anchors:
    D20[a], det20[a], why20[a] = anchor_D(a, 20)
    D10[a], det10[a], why10[a] = anchor_D(a, 10)
nsub_before = 0
for a, rid in anchors:
    D20o[a], det20o[a], _ = anchor_D(a, 20, official=True)
    D10o[a], det10o[a], _ = anchor_D(a, 10, official=True)
D20s = {a: anchor_D(a, 20, suspended_as_cash=True)[0] for a, _ in anchors}

closed20 = [a for a, _ in anchors if calpos[a] + 21 < len(cal)]
closed10 = [a for a, _ in anchors if calpos[a] + 11 < len(cal)]
ok20 = [a for a in closed20 if D20[a] is not None]
ok10 = [a for a in closed10 if D10[a] is not None]
bad20 = [(a, why20[a]) for a in closed20 if D20[a] is None]
bad10 = [(a, why10[a]) for a in closed10 if D10[a] is None]
P(f"- 20거래일 창이 닫힌 앵커(앵커 위치+21 ≤ {CUT} 위치) **{len(closed20)}개**(마지막 {closed20[-1] if closed20 else '-'}) · 10거래일 창 **{len(closed10)}개**(마지막 {closed10[-1] if closed10 else '-'}).")
P(f"- D20 을 낼 수 있는 앵커 **{len(ok20)}개** · D10 **{len(ok10)}개**.")
P(f"- 창은 닫혔는데 D 를 못 내는 앵커: D20 {bad20 if bad20 else '없음'} · D10 {bad10 if bad10 else '없음'}. 창이 안 닫혀 못 내는 앵커: D20 {len(anchors)-len(closed20)}개({', '.join(a for a,_ in anchors if a not in closed20)}) · D10 {len(anchors)-len(closed10)}개.")
P("")
short = [(k, len(v), bask_meta[k][0]) for k, v in baskets.items() if len(v) < TOPN]
P(f"- 10개가 안 되는 바구니: {('; '.join(f'{a} {m} {mid} {n}개(적격 {e})' for (a,m,mid),n,e in short)) if short else '**없음**'}.")
ties = [k for k, v in bask_meta.items() if v[1]]
P(f"- 10위와 11위 점수가 같은(동점 규칙이 실제로 쓰인) 바구니: {len(ties)}개{(' — ' + '; '.join(f'{a} {m} {mid}' for a,m,mid in ties[:30])) if ties else ''}.")
P("")
P("### 가-3. 바구니 (앵커 · run · 시장 · 모델 · 종목 코드 — 점수 내림차순)")
P("")
P("| 앵커 | 시장 | v32a | v30 | 겹침 |")
P("|---|---|---|---|---|")
for a, rid in anchors:
    for m in MARKETS:
        b1, b2 = baskets[(a, m, NEW)], baskets[(a, m, PAIR)]
        P(f"| {a} | {m} | {' '.join(b1)}{' **('+str(len(b1))+'개)**' if len(b1)<TOPN else ''} | {' '.join(b2)}{' **('+str(len(b2))+'개)**' if len(b2)<TOPN else ''} | {len(set(b1)&set(b2))} |")
P("")

def anchor_table(Dh20, deth20, Dh10):
    P("| 앵커 | 주 | 코스피 D20 | 코스닥 D20 | D20 | D10 | 체결 수(v32a/v30 코스피 · 코스닥) |")
    P("|---|---|---|---|---|---|---|")
    for a, rid in anchors:
        d = deth20.get(a) or {}
        def f(m):
            x = d.get(m)
            return pct(x[0]) if x else "-"
        def nf(m):
            x = d.get(m)
            return f"{x[3]}/{x[4]}" if x else "-"
        P(f"| {a} | {week_key(a)} | {f('kospi')} | {f('kosdaq')} | {pct(Dh20[a]) if Dh20[a] is not None else '-'} | {pct(Dh10[a]) if Dh10[a] is not None else '-'} | {nf('kospi')} · {nf('kosdaq')} |")
    P("")

def stats_out(r, tag, n_valid, n_closed):
    P(f"| 항목 | 값({tag}) |")
    P("|---|---|")
    P(f"| D20 앵커 수 | {r['n']} |")
    P(f"| D20 평균 | {pct(r['mean'])} |")
    P(f"| D20 중앙값 | {pct(r['median'])} |")
    P(f"| iid 95% (4,000회 · seed 7 · numpy default_rng) | {ci(r['iid'])} |")
    P(f"| 〃 (numpy RandomState(7).randint 구현) | {ci(r['iid_legacy'])} |")
    for den, (c1, c2) in r["bonf"].items():
        P(f"| Bonferroni 분모 {den} — (1−0.05/{den}) 양측 | {ci(c1)} (RandomState: {ci(c2)}) |")
    P(f"| 주블록 95% (달력 주 {r['wk_n']}개 복원추출) | {ci(r['wk'])} (RandomState: {ci(r['wk_legacy'])}) |")
    P(f"| 주별 평균 > 0 인 주 | {r['wk_pos']} / {r['wk_n']} = {r['wk_ratio']*100:.1f}% |")
    P(f"| D10 평균 (h10 닫힌 앵커 전부 n={r['d10_n']}) | {pct(r['d10_mean'])} · iid 95% {ci(r['d10_iid'])} (RandomState: {ci(r['d10_iid_legacy'])}) |")
    P(f"| D10 평균 (D20 과 같은 앵커만 n={r['d10s_n']}) | {pct(r['d10s_mean'])} · iid 95% {ci(r['d10s_iid'])} |")
    P("")
    P("주별 평균 D20: " + " · ".join(f"{w} {pct(m)}(n={n})" for w, (m, n) in r["weeks"].items()))
    P("")
    labs = {}
    for den in r["bonf"]:
        for leg in (False, True):
            for dk in ("d10_iid", "d10s_iid"):
                labs[(den, leg, dk)] = label(r, n_valid, n_closed, den, leg, dk)
    uniq = {v[0] for v in labs.values()}
    l0, miss0 = labs[(max(r["bonf"]), False, "d10_iid")]
    P(f"**해석표 칸({tag})**: **{l0}**" + (f" — 미달: {', '.join(miss0)}" if miss0 else "") + f". (분모 {sorted(r['bonf'])} · 난수 구현 2종 · D10 표본 2종 어느 조합으로도 {'같은 칸' if len(uniq)==1 else '칸이 갈림: ' + str(sorted(uniq))})")
    P("")
    return l0, uniq

P("## 나. DB 종가 값 (정본 · 가격 = `daily_ohlcv.close`)")
P("")
P("### 나-1. 앵커별")
P("")
anchor_table(D20, det20, D10)
d20_items = [(a, D20[a]) for a in ok20]
d10_items = [(a, D10[a]) for a in ok10]
d10_same = [(a, D10[a]) for a in ok20 if D10[a] is not None]
R = stats_block("DB", d20_items, d10_items, d10_same)
P("### 나-2~4. 요약")
P("")
labDB, uDB = stats_out(R, "DB 종가", len(anchors), len(closed20))
for m in MARKETS:
    v = [det20[a][m][0] for a in ok20]
    P(f"- 참고(시장별, 라벨 불사용): {m} D20 평균 {pct(float(np.mean(v))) if v else 'nan'} (n={len(v)})")
vs = [D20s[a] for a in ok20 if D20s[a] is not None]
P(f"- 감도(글 밖 · 라벨 불사용): 진입일에 정지 표시(is_suspended=1)거나 거래량 0 인 종목을 '못 산 것(현금)'으로 보면 D20 평균 {pct(float(np.mean(vs))) if vs else 'nan'} (n={len(vs)}).")
P("")

P("## 다. 공식 종가 값 (병기 · 가격 = `daily_flows.close`)")
P("")
# 대체 칸 집계 (D 를 낸 앵커에 든 칸만)
sub20 = [s for s in subs if s[1] == 20 and s[0] in ok20]
sub10 = [s for s in subs if s[1] == 10 and s[0] in ok10]
ncell20 = sum(1 for c in cells if c[1] == 20 and c[0] in ok20 and c[6] != "")
ncell10 = sum(1 for c in cells if c[1] == 10 and c[0] in ok10 and c[6] != "")
def kind(s):
    return "비율" if s[7].startswith("비율") else ("다시 안 받아진 행" if s[7].startswith("다시") else "빈 칸")
for tag, sb, nc in (("h20", sub20, ncell20), ("h10", sub10, ncell10)):
    k = defaultdict(int)
    for s in sb:
        k[kind(s)] += 1
    uq = len({(s[0], s[2], s[4]) for s in sb})
    P(f"- {tag}: 체결 칸(앵커×시장×모델×종목) {nc}개 가운데 DB 종가 수익으로 대신한 칸 **{len(sb)}개**(빈 칸 {k['빈 칸']} · 다시 안 받아진 행 {k['다시 안 받아진 행']} · 비율 {k['비율']}) — 두 모델 바구니에 같이 든 종목을 한 번만 세면 {uq}개.")
P("")
P("### 다-0. 대체한 칸 목록 (h20)")
P("")
if sub20:
    P("| 앵커 | 시장 | 모델 | 종목 | 사는 날 | 파는 날 | 까닭 |")
    P("|---|---|---|---|---|---|---|")
    for s in sub20:
        P(f"| {s[0]} | {s[2]} | {s[3]} | {s[4]} | {s[5]} | {s[6]} | {s[7]} |")
else:
    P("없음.")
P("")
P("### 다-0b. 대체한 칸 목록 (h10)")
P("")
if sub10:
    P("| 앵커 | 시장 | 모델 | 종목 | 사는 날 | 파는 날 | 까닭 |")
    P("|---|---|---|---|---|---|---|")
    for s in sub10:
        P(f"| {s[0]} | {s[2]} | {s[3]} | {s[4]} | {s[5]} | {s[6]} | {s[7]} |")
else:
    P("없음.")
P("")
# 비율로 걸린 종목의 q 모양
ratio_keys = sorted({(s[4], s[5], s[6]) for s in sub20 + sub10 if kind(s) == "비율"})
P("### 다-0c. 비율로 걸린 칸의 q(= DB 종가 ÷ 공식 종가) 모양 — 값에는 쓰지 않음")
P("")
if not ratio_keys:
    P("비율로 걸린 칸 없음.")
for t, b, s_ in ratio_keys:
    lo = max(0, calpos[b] - 5); hi = min(len(cal) - 1, calpos[s_] + 5)
    qs = []
    for k in range(lo, hi + 1):
        d = cal[k]
        p = px.get((t, d)); f = fl.get((t, d))
        if p and f and f[0] and f[0] > 0 and p[0]:
            qs.append((d, p[0] / f[0]))
    # 수준이 바뀐 날 찾기
    chg = [(qs[i][0], qs[i - 1][1], qs[i][1]) for i in range(1, len(qs)) if abs(qs[i][1] / qs[i - 1][1] - 1) > 0.02]
    qv = [q for _, q in qs]
    if len(chg) == 0:
        shape = "구간 내내 같은 수준(추정: 구간 밖에서 바뀜)"
    elif len(chg) == 1:
        shape = f"{chg[0][0]} 에 한 번 수준이 바뀌고 그 뒤 계속 그 수준(q {chg[0][1]:.4f}→{chg[0][2]:.4f}) — 계속 다른 수준"
    elif len(chg) == 2 and abs(chg[1][2] / chg[0][1] - 1) < 0.02 and calpos[chg[1][0]] - calpos[chg[0][0]] <= 2:
        shape = f"{chg[0][0]} 하루(이틀)만 튀고 되돌아옴(q {chg[0][1]:.4f}→{chg[0][2]:.4f}→{chg[1][2]:.4f})"
    else:
        shape = "여러 번 바뀜: " + ", ".join(f"{d} {x:.4f}→{y:.4f}" for d, x, y in chg[:8])
    P(f"- {t} (사는 날 {b} · 파는 날 {s_}): {shape}. q 범위 {min(qv):.4f}~{max(qv):.4f} ({qs[0][0]}~{qs[-1][0]}, {len(qs)}일).")
P("")
P("### 다-1. 앵커별")
P("")
anchor_table(D20o, det20o, D10o)
o20_items = [(a, D20o[a]) for a in ok20]
o10_items = [(a, D10o[a]) for a in ok10]
o10_same = [(a, D10o[a]) for a in ok20 if D10o[a] is not None]
RO = stats_block("공식", o20_items, o10_items, o10_same)
P("### 다-2~4. 요약")
P("")
labOF, uOF = stats_out(RO, "공식 종가", len(anchors), len(closed20))
for m in MARKETS:
    v = [det20o[a][m][0] for a in ok20]
    P(f"- 참고(시장별, 라벨 불사용): {m} D20 평균 {pct(float(np.mean(v))) if v else 'nan'} (n={len(v)})")
P("")

P("## 라. 견주기")
P("")
diff = np.array([D20o[a] - D20[a] for a in ok20])
if len(diff):
    imax = int(np.argmax(np.abs(diff)))
    P(f"- 앵커별 D20 차(공식 − DB), n={len(diff)}: 평균 {diff.mean()*100:+.4f}%p · 절대값 중앙 {np.median(np.abs(diff))*100:.4f}%p · 절대값 최대 {np.abs(diff).max()*100:.4f}%p(앵커 {ok20[imax]}, 차 {diff[imax]*100:+.4f}%p).")
    P(f"- 차가 정확히 0 인 앵커 {int((diff==0).sum())}개 · |차| > 0.1%p 인 앵커 {int((np.abs(diff)>0.001).sum())}개.")
diff10 = np.array([D10o[a] - D10[a] for a in ok10])
if len(diff10):
    P(f"- 앵커별 D10 차(공식 − DB), n={len(diff10)}: 평균 {diff10.mean()*100:+.4f}%p · 절대값 중앙 {np.median(np.abs(diff10))*100:.4f}%p · 절대값 최대 {np.abs(diff10).max()*100:.4f}%p.")
P(f"- 라벨: DB 종가 = **{labDB}** · 공식 종가 = **{labOF}** → {'**같다**' if labDB == labOF else '**다르다**(어느 쪽이 판정인지는 사용자가 확정)'}.")
P("")

# ---------------------------------------------------------------- 이상 자료 점검
P("## 마-2. 계산하다 본 자료 (자동 점검)")
P("")
c20 = [c for c in cells if c[1] == 20 and c[0] in ok20]
cash = sorted({(c[0], c[2], c[3], c[4], c[10]) for c in c20 if c[6] == ""})
P(f"- 진입일 종가가 없거나 0 이하라 현금으로 둔 칸(h20): {len(cash)}개{(' — ' + '; '.join(f'{a} {m} {mid} {t}({w})' for a,m,mid,t,w in cash)) if cash else ''}.")
lastp = sorted({(c[0], c[2], c[3], c[4], c[6]) for c in c20 if c[10] == "마지막 가격"})
P(f"- 청산일 종가가 없어 마지막 가격을 쓴 칸(h20): {len(lastp)}개{(' — ' + '; '.join(f'{a} {m} {mid} {t}(마지막 {d})' for a,m,mid,t,d in lastp)) if lastp else ''}.")
sb = sorted({(c[0], c[2], c[4]) for c in c20 if "진입일 정지" in c[11]})
ss = sorted({(c[0], c[2], c[4]) for c in c20 if "청산일 정지" in c[11]})
P(f"- 진입일에 정지 표시/거래량 0 인데 종가가 있어 '산 것'으로 둔 칸(h20, 앵커×종목): {len(sb)}개{(' — ' + '; '.join(f'{a} {t}' for a,m,t in sb[:40])) if sb else ''}.")
P(f"- 청산일에 정지 표시/거래량 0 인 칸(h20, 앵커×종목): {len(ss)}개{(' — ' + '; '.join(f'{a} {t}' for a,m,t in ss[:40])) if ss else ''}.")
big = sorted({(c[4], c[5], c[6], c[9]) for c in c20 if c[9] != "" and abs(c[9]) > 0.5}, key=lambda x: -abs(x[3]))
P(f"- h20 수익 절댓값 > 50% 인 칸(종목 · 사는 날 · 파는 날 · 수익): {len(big)}개{(' — ' + '; '.join(f'{t} {b}→{s} {r*100:+.1f}%' for t,b,s,r in big[:30])) if big else ''}.")
# 보유 중 하루 등락 > 32% (점프컷은 쓰지 않지만 튀는 값 확인)
jumps = []
seen = set()
for c in c20:
    if c[6] == "" or (c[4], c[5], c[6]) in seen:
        continue
    seen.add((c[4], c[5], c[6]))
    prev = None
    for k in range(calpos[c[5]], calpos[c[6]] + 1):
        r_ = px.get((c[4], cal[k]))
        if r_ and r_[0] and r_[0] > 0:
            if prev and abs(r_[0] / prev - 1) > 0.32:
                jumps.append((c[4], cal[k], r_[0] / prev - 1))
            prev = r_[0]
jumps = sorted(set(jumps))
P(f"- 보유 중 하루 종가 등락 절댓값 > 32% 인 종목·날짜(DB 종가 — 점프컷은 글대로 쓰지 않음): {len(jumps)}건{(' — ' + '; '.join(f'{t} {d} {r*100:+.1f}%' for t,d,r in jumps[:30])) if jumps else ''}.")
nofl = sorted({c[4] for c in c20 if c[4] not in fl_tickers})
P(f"- 바구니 종목 가운데 수급표에 한 줄도 없는 종목: {len(nofl)}개{(' — ' + ' '.join(nofl)) if nofl else ''}.")
# 수급표 20261221 행의 받은 날
st = defaultdict(int)
for (t, d), (c_, f) in fl.items():
    if d == CUT:
        st[(f or '')[:8]] += 1
P(f"- 수급표 {CUT} 행의 `fetched_at` 앞 여덟 자리 분포: {dict(st)} · 20261222 행 수 {n_fl_next}.")
P(f"- `v3_scores` distinct model_id 실측 {DENOM_REAL}개({', '.join(distinct_models)}) · 사전등록 분모 {DENOM_PREREG}.")
P("")

with open(os.path.join(HERE, "tables.md"), "w", encoding="utf-8") as f:
    f.write("\n".join(out) + "\n")
with open(os.path.join(HERE, "baskets.csv"), "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f)
    w.writerow(["anchor", "run_id", "market", "model", "n_eligible", "tickers"])
    rid_of = dict(anchors)
    for (a, m, mid), b in sorted(baskets.items()):
        w.writerow([a, rid_of[a], m, mid, bask_meta[(a, m, mid)][0], " ".join(b)])
with open(os.path.join(HERE, "cells.csv"), "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f)
    w.writerow(["anchor", "h", "market", "model", "ticker", "buy", "sell", "p_buy", "p_sell", "ret_db", "how", "note"])
    w.writerows(cells)
