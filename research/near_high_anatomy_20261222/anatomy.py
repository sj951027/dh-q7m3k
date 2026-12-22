# -*- coding: utf-8 -*-
"""[K53 후속] 코어 밖 '52주 고점 근접' 정밀 해부 — 11년 대리 · 읽기 전용 (2026-12-22 밤)

요청(사용자 12/22): "왜 20일 창(+50% 확률 반감)과 60일 창(+1.50%p 초과)의 방향이 갈리는지(단기 눌림 vs 돌파 추격),
국면별(A·B·C·D)·시총/거래대금 구간별·연도별 성과와 최악 낙폭 · 전반/후반 분할 + 무작위 대조 · 위성 트랙으로 쓸 가치가 있는지 솔직히 판정."
자리: 탐색(사후) — 판정·등록·채택 아님. lv_e 2차 창·ls_t1·v32a 의 값은 계산하지 않는다(11년 대리 `ohlcv_10y.db` 만 · 시총 보조만 `ohlcv.db` 의 주식 수).

§0 결과 전에 고정한 것 (첫 실행 전에 씀 — 뒤에 고치지 않는다)
[정의 — K53(`right_tail_scan_20261222/scan.py`) 그대로]
- 신호일 5거래일 격자 · 시작 i=260 · 가드: 종가 ≥ 1,000원 · t·t+1 거래량 > 0 · 20일 평균 거래대금 ≥ 5억(감도 10억) · 유효 종목 ≥ 300.
- 코어 대리 = 60일 변동성 하위 30% · U = 가드 통과 ∩ 코어 밖 · 깃발 = U 안에서 종가 ÷ 252일 최고 종가(최소 200일) 상위 20%.
- 진입 t+1 종가 → H 거래일 뒤 종가(상폐는 마지막 가격). 가드·코어·깃발은 K53 과 같게 H=60 의 유효 종목으로 정하고, 다른 H 는 그 구성원 중 그 H 의 가격이 있는 것만.
- 급등/폭락 = 그날 가드 통과 종목의 H일 수익 상위/하위 5%(날짜 안). 구간 = 분기 블록 2,000회(tenyr.block_ci · seed 7). 앞 < 2021 ≤ 뒤.
[새로 재는 것]
- 가. 보유일 곡선 H = 5·10·20·40·60·90·120 — 같은 날(120일 뒤 가격이 있는 날)로 맞춘다. K53 의 515일 H=60 값을 따로 재현해 대조한다.
- 나. 20일 '반감'(꼬리 해부 7/14: 3년 · 전 종목 · mom21<10% '아직 안 오른' · 고점 근접 상위 10% · 20일 +50% · 배수 0.52)과 K53 사이를
  한 번에 하나씩 바꿔 본다: 기간(2024-07-17~2026-06-15 ↔ 11년) · 사건(절대 +50% ↔ 날짜 안 상위 5%) · 창(20 ↔ 60) · 모집단(전 종목 ↔ 코어 밖) ·
  깃발 폭(상위 10% ↔ 20%) · '아직 안 오른' 거름 유무. 그리고 변동성 통제: 60일 변동성 5분위 안에서 고점 근접 상위 10% 의 +50% 배수.
  ('20일 내 +50%'는 20일 뒤 종가 수익 ≥ +50% 로 읽는다 — 원 문서가 fw20 분포를 쓴 것에 맞춘 추정.)
- 다. 눌림 대 추격(깃발 안 분해 · 미리 정한 칸): ① 252일 최고 종가를 찍은 뒤 지난 날 ≤5일(돌파 직후) / 6~20일 / 21일+(고점 아래 버팀)
  ② 5일 수익 < 0(눌림) / 0~5% / ≥ +5%(추격) ③ 종가 ÷ 고점 ≥ 0.98(신고가권) / 미만. 각 칸 − U 의 평균 초과(H 5·20·60·120).
- 라. 국면: 신호일 코스피 20일 등락 ≤−5 A / ≤0 B / ≤+5 C / >+5 D (tenyr.cell6 → CELL4). H=60(주)·20.
- 마. 크기: 20일 거래대금 5~10억 / 10~30 / 30~100 / 100억+ 과 시장(코스피/코스닥) — **같은 칸 안의 U 와 견준다**. 시총은 10년 DB 에 주식 수가 없어
  2023-07 이후만 `ohlcv.db` 의 (종가 × 주식 수)로 3분위(보조 · 표본 작음). 10년 DB 거래량은 분할 미조정.
- 바. 연도별(신호일 해) H=60·20.
- 사. 낙폭: ① 앵커 바구니(동일가중 · 사서 그대로 둠)의 60일 보유 중 최저점(종가 · 진입 대비) — 깃발·U·코어·전체 ② 달력 시간 모의: 5거래일마다
  한 묶음씩 사서 60일 보유(겹치는 12묶음 평균 · 묶음 시작 때 왕복 0.35% 차감 = tenyr.COST) → 연환산·최대 낙폭 — 깃발·U·코어·전체·'코어 80 + 깃발 20'.
- 무작위 대조: U 안에서 깃발과 같은 크기의 무작위 깃발 200회(seed 20261222) → 평균 초과의 2.5/97.5% 선(전체·앞·뒤 · H 마다).
  여러 칸을 쪼갠 표(국면 4 · 거래대금 4 · 해 11 · 눌림/추격 9)는 무작위 깃발로 '그 표의 칸 중 최고값'의 97.5% 선을 같이 적는다.
[위성 트랙 가치 판정 기준 — 결과 전에 고정]
 (물음 1) 우측 꼬리를 잡는 도구인가: K53 조건 1 그대로 — 급등 배수 전체 ≥ 1.5 · 앞·뒤 ≥ 1.3 (H=60 · 감도로 H=20·120 도 본다). K53 에서 이미 미달(1.29).
 (물음 2) 기대값이 양인 위성인가 — 아래 여덟 개:
  V1 H=60 평균 초과(깃발 − U): 전체 구간 하단 > 0 · 앞·뒤 각각 평균 > 0 (K53 조건 4 의 앞부분 그대로)
  V2 무작위 같은 크기 깃발의 97.5% 선을 전체·앞·뒤 모두에서 넘는다
  V3 H=60 폭락 배수 ≤ 급등 배수 — 앞·뒤 각각
  V4 한 국면에 기대지 않는다: 네 칸 중 셋 이상에서 초과 > 0 이고, 가장 좋은 칸을 뺀 나머지 날의 평균 초과 > 0
  V5 해마다: 초과 > 0 인 해 ≥ 70% 이고 최악 해의 초과 ≥ −5%p
  V6 달력 모의(비용 뒤): 깃발 연환산 − U 연환산 > 0 이 앞·뒤 각각 · 깃발 최대 낙폭이 U 보다 5%p 넘게 깊지 않다
  V7 유동성: 거래대금 하한 10억에서 평균 초과 구간 하단 > 0 · 거래대금 네 칸 중 셋 이상에서 (같은 칸 U 대비) 초과 > 0
  V8 한 창짜리가 아니다: H=40·60·90 모두 초과 > 0 이고, H=20 초과의 구간 상단이 0 아래로 내려가지 않는다
  읽기: 여덟 개 전부 → "관측 등록을 검토할 만함(채택 아님 · 사후 출신)" / 1~2개 탈락 → "약함 — 등록 보류" / V1 탈락 또는 3개 이상 탈락 → "가치 없음(닫는 쪽)".
  물음 1 이 미달이면 물음 2 를 다 채워도 이름은 '우측 꼬리 트랙'이 아니라 '고점 근접 기대값 위성'이다.
- 기대(결과 전): 60일 초과는 재현(+1.5 안팎)·20일 초과는 0 근처의 작은 양. 20일 '반감'은 대부분 절대 문턱(+50%) × 저변동 구성 효과 — 변동성 5분위 안에서 보면
  배수가 1 가까이로 올라올 것(0.8~1.0). 국면은 C·D(오르는 장)에서 크고 A(급락 뒤)에서 음, 2025~26 이 뒷반을 끌어올렸을 것. 눌림 대 추격은 '돌파 직후'가
  단기에 약하고(되돌림) 60일에 비슷해질 것. 판정은 V4 또는 V5 에서 1~2개 탈락 → '약함'으로 본다.
"""
import sys, json, sqlite3
from pathlib import Path
import numpy as np, pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import tenyr

HS = [5, 10, 20, 40, 60, 90, 120]; HMAX = 120; START = 260; STEP = 5; TOP = 0.05; CORE_Q = 0.30; NRAND = 200
FLOOR = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
OUT = Path(__file__).resolve().parent / "out"; OUT.mkdir(parents=True, exist_ok=True)
TAG = f"floor{int(FLOOR)}"
LOG = open(OUT / f"anatomy_{TAG}.txt", "w", encoding="utf-8")


def say(*a):
    s = " ".join(str(x) for x in a)
    print(s); LOG.write(s + "\n"); LOG.flush()


tenyr.reset_rng()
P = tenyr.load_panel()
c = P.cu; v = P.vu.fillna(0)
ret = c / c.shift(1) - 1
amt20 = (c * v / 1e8).rolling(20, min_periods=15).mean().values
sd60 = ret.rolling(60, min_periods=45).std().values
hi252 = c.rolling(252, min_periods=200).max()
NH = (c / hi252).values
R5 = (c / c.shift(5) - 1).values; R21 = (c / c.shift(21) - 1).values
CFF = pd.DataFrame(P.CF).ffill().values          # 보유 중 경로용(정지 = 마지막 가격)
CUv = P.CU
mkt = P.meta.market.reindex(P.tick).fillna("").values
IS_KOSPI = (mkt == "KOSPI")
TIDX = {t: j for j, t in enumerate(P.tick)}

# 시총 보조(2023-07~ · ohlcv.db 의 종가 × 주식 수)
MCAP = {}
try:
    con = sqlite3.connect(f"file:{tenyr.REPO / '..' / 'dh-q7m3k-data' / 'ohlcv.db'}?mode=ro", uri=True)
    sig_dates = [P.dates[i] for i in range(START, P.N - 61, STEP) if P.dates[i] >= "20230701"]
    for d in sig_dates:
        rows = con.execute("SELECT ticker, close*shares FROM daily_ohlcv WHERE date=? AND shares>0 AND close>0", (d,)).fetchall()
        if rows:
            a = np.full(len(P.tick), np.nan)
            for t, m in rows:
                j = TIDX.get(t)
                if j is not None:
                    a[j] = m
            MCAP[d] = a
    con.close()
except Exception as ex:   # 보조라 실패해도 본 계산은 간다
    say("시총 보조 실패:", ex)


def qlab(d):
    return d[:4] + "Q" + str((int(d[4:6]) - 1) // 3 + 1)


def build(i, need_hmax):
    """한 신호일의 구성원 배열. K53 과 같이 H=60 유효 종목으로 가드·코어·깃발을 정한다."""
    e = CUv[i + 1]; p60 = P.CF[i + 1 + 60]
    ok = (~P.PEN[i]) & (P.VU[i] > 0) & (P.VU[i + 1] > 0) & ~np.isnan(e) & (e > 0) & ~np.isnan(p60) & (amt20[i] >= FLOOR) & ~np.isnan(sd60[i])
    if ok.sum() < 300:
        return None
    idx = np.where(ok)[0]
    sd = sd60[i][idx]; core = sd <= np.quantile(sd, CORE_Q); inU = ~core
    nh = NH[i][idx]; good = ~np.isnan(nh)
    q80 = np.nanquantile(nh[inU & good], 0.8); q90 = np.nanquantile(nh[inU & good], 0.9)
    flag = inU & good & (nh >= q80)
    ee = e[idx]
    fw = {}
    for H in HS:
        if i + 1 + H < P.N:
            fw[H] = P.CF[i + 1 + H][idx] / ee - 1
    # 252일 최고 종가 뒤 지난 날
    win = CUv[i - 251:i + 1][:, idx]
    w2 = np.where(np.isnan(win), -np.inf, win)
    dsh = np.argmax((w2 == w2.max(0))[::-1], axis=0)   # 가장 최근에 252일 최고 종가를 찍은 뒤 지난 거래일 수(0 = 오늘이 최고)
    d = P.dates[i]
    r20k = P.ks_r20.iloc[i]
    cell = tenyr.cell6(r20k)
    D = dict(i=i, date=d, q=qlab(d), year=d[:4], half=("앞" if d < tenyr.SPLIT else "뒤"), cell=(tenyr.CELL4[cell] if cell else None),
             idx=idx, inU=inU, core=core, flag=flag, nh=nh, sd=sd, amt=amt20[i][idx], kospi=IS_KOSPI[idx], dsh=dsh, r5=R5[i][idx], r21=R21[i][idx],
             fw=fw, q90=q90, e=ee)
    if d in MCAP:
        D["mcap"] = MCAP[d][idx]
    return D


# 공통 날(120일 뒤 가격이 있는 날) + K53 재현용 515일
days = [x for x in (build(i, 120) for i in range(START, P.N - HMAX - 1, STEP)) if x is not None]
days60 = [x for x in (build(i, 60) for i in range(START, P.N - 60 - 1, STEP)) if x is not None]
say(f"[{TAG}] 공통 날 {len(days)} ({days[0]['date']}~{days[-1]['date']}) · K53 재현용 날 {len(days60)} ({days60[0]['date']}~{days60[-1]['date']})")
say("  앞/뒤:", sum(d['half'] == '앞' for d in days), sum(d['half'] == '뒤' for d in days), "· 깃발 중앙", int(np.median([d['flag'].sum() for d in days])), "· U 중앙", int(np.median([d['inU'].sum() for d in days])))
sdpct = np.mean([np.mean((d['sd'][:, None] >= d['sd'][d['flag']][None, :]).mean(0)) for d in days[::10]])
say(f"  깃발 종목의 60일 변동성 위치(가드 통과 종목 안 백분위 평균, 낮을수록 조용함): {(1 - sdpct) * 100:.0f} 백분위")


def daydiff(D, H, sel, ctl, stat="mean", minn=5):
    f = D["fw"].get(H)
    if f is None:
        return np.nan
    okf = ~np.isnan(f); s = sel & okf; k = ctl & okf
    if s.sum() < minn or k.sum() < minn:
        return np.nan
    if stat == "mean":
        return (f[s].mean() - f[k].mean()) * 100
    return (np.median(f[s]) - np.median(f[k])) * 100


def summarize(ds, vals):
    vals = np.asarray(vals, float); ql = np.array([d["q"] for d in ds]); hl = np.array([d["half"] for d in ds])
    lo, hi = tenyr.block_ci(vals, ql)
    r = dict(n=int((~np.isnan(vals)).sum()), m=np.nanmean(vals), lo=lo, hi=hi, pos=np.nanmean(vals[~np.isnan(vals)] > 0) * 100)
    for h in ("앞", "뒤"):
        m_ = hl == h
        if m_.sum() and (~np.isnan(vals[m_])).sum():
            l2, h2 = tenyr.block_ci(vals[m_], ql[m_]); r[h] = np.nanmean(vals[m_]); r[h + "lo"] = l2; r[h + "hi"] = h2
        else:
            r[h] = r[h + "lo"] = r[h + "hi"] = np.nan
    return r


def lifts(ds, H, selkey="flag", ctlkey="inU"):
    out = {}
    for name, sub in (("전체", ds), ("앞", [d for d in ds if d["half"] == "앞"]), ("뒤", [d for d in ds if d["half"] == "뒤"])):
        ns = hs = bs = nc = hc = bc = 0
        for d in sub:
            f = d["fw"].get(H)
            if f is None:
                continue
            okf = ~np.isnan(f); hi_t = np.quantile(f[okf], 1 - TOP); lo_t = np.quantile(f[okf], TOP)
            s = d[selkey] & okf; k = d[ctlkey] & okf
            ns += s.sum(); hs += (f[s] >= hi_t).sum(); bs += (f[s] <= lo_t).sum(); nc += k.sum(); hc += (f[k] >= hi_t).sum(); bc += (f[k] <= lo_t).sum()
        out[name] = ((hs / ns) / (hc / nc), (bs / ns) / (bc / nc), int(ns)) if ns and hc and bc else (np.nan, np.nan, 0)
    return out


def fmt(r):
    return f"{r['m']:+.2f} [{r['lo']:+.2f}, {r['hi']:+.2f}] n{r['n']} 양{r['pos']:.0f}% | 앞 {r['앞']:+.2f} [{r['앞lo']:+.2f}, {r['앞hi']:+.2f}] · 뒤 {r['뒤']:+.2f} [{r['뒤lo']:+.2f}, {r['뒤hi']:+.2f}]"


RES = {}
# ---------- K53 재현 ----------
r = summarize(days60, [daydiff(d, 60, d["flag"], d["inU"]) for d in days60]); L = lifts(days60, 60)
say("\n=== 0. K53 재현(515일 · H=60) — 기준 +1.50 [+0.55, +2.50] · 배수 1.29/1.25/1.32 · 폭락 1.18 ===")
say("  평균 초과:", fmt(r)); say("  급등 배수 전체/앞/뒤:", " / ".join(f"{L[k][0]:.2f}" for k in L), "· 폭락 배수:", " / ".join(f"{L[k][1]:.2f}" for k in L))
RES["k53_repro"] = dict(exc=r, lift={k: L[k][:2] for k in L})

# ---------- 무작위 깃발 ----------
rng = np.random.default_rng(20261222)
RAND = []   # rep × day → dict H → diff ; 칸 표용으로 구성원 마스크는 다시 못 쓰니 필요한 값을 여기서 같이 낸다
rand_masks = []
for rep in range(NRAND):
    ms = []
    for d in days:
        u = np.where(d["inU"])[0]; k = int(d["flag"].sum())
        m = np.zeros(len(d["inU"]), bool); m[rng.choice(u, k, replace=False)] = True
        ms.append(m)
    rand_masks.append(ms)


def rand_line(H, ds_filter=None, ctl_fn=None, sel_and=None):
    """무작위 깃발의 평균 초과 분포(전체·앞·뒤). sel_and(d) 가 있으면 무작위 깃발 ∩ 그 마스크, ctl_fn(d) 는 대조."""
    outs = {"전체": [], "앞": [], "뒤": []}
    for ms in rand_masks:
        vals = []; hl = []
        for d, m in zip(days, ms):
            if ds_filter is not None and not ds_filter(d):
                continue
            s = m if sel_and is None else (m & sel_and(d)); k = d["inU"] if ctl_fn is None else ctl_fn(d)
            vals.append(daydiff(d, H, s, k)); hl.append(d["half"])
        vals = np.array(vals); hl = np.array(hl)
        outs["전체"].append(np.nanmean(vals) if (~np.isnan(vals)).any() else np.nan)
        for h in ("앞", "뒤"):
            x = vals[hl == h]; outs[h].append(np.nanmean(x) if len(x) and (~np.isnan(x)).any() else np.nan)
    return {k: (float(np.nanpercentile(v_, 2.5)), float(np.nanpercentile(v_, 97.5))) for k, v_ in outs.items()}, outs


# ---------- 가. 보유일 곡선 ----------
say("\n=== 가. 보유일 곡선 (깃발 − U 평균 초과 %p · 같은 날) ===")
RES["curve"] = {}
for H in HS:
    r = summarize(days, [daydiff(d, H, d["flag"], d["inU"]) for d in days])
    med = np.nanmean([daydiff(d, H, d["flag"], d["inU"], "median") for d in days])
    L = lifts(days, H); rl, _ = rand_line(H)
    core_r = summarize(days, [daydiff(d, H, d["flag"], d["core"]) for d in days])
    say(f"  H={H:>3}: {fmt(r)}")
    say(f"         중앙값 초과 {med:+.2f} · 급등 배수 {L['전체'][0]:.2f}/{L['앞'][0]:.2f}/{L['뒤'][0]:.2f} · 폭락 배수 {L['전체'][1]:.2f}/{L['앞'][1]:.2f}/{L['뒤'][1]:.2f}"
        f" · 무작위 97.5% 선 전체 {rl['전체'][1]:+.2f} 앞 {rl['앞'][1]:+.2f} 뒤 {rl['뒤'][1]:+.2f} · (참고) 깃발 − 코어 {core_r['m']:+.2f} [{core_r['lo']:+.2f}, {core_r['hi']:+.2f}]")
    RES["curve"][H] = dict(exc=r, med=med, lift={k: L[k][:2] for k in L}, rand=rl, vs_core=core_r)
# 구간별 증분(같은 종목 · 앞 창이 끝난 뒤의 추가 수익)
say("  구간별 증분(깃발 − U · 그 구간 안에서 번 것):")
prev = None
for H in HS:
    if prev is None:
        inc = [daydiff(d, H, d["flag"], d["inU"]) for d in days]
    else:
        inc = []
        for d in days:
            f1 = d["fw"][prev]; f2 = d["fw"][H]; g = (1 + f2) / (1 + f1) - 1; okf = ~np.isnan(g)
            s = d["flag"] & okf; k = d["inU"] & okf
            inc.append((g[s].mean() - g[k].mean()) * 100 if s.sum() >= 5 else np.nan)
    r = summarize(days, inc); say(f"    {0 if prev is None else prev:>3}→{H:<3}일: {fmt(r)}"); RES["curve"][H]["inc"] = r; prev = H

# ---------- 나. 20일 '반감'과 K53 사이 ----------
say("\n=== 나. '20일 +50% 반감'(꼬리 해부)에서 K53 까지 — 한 번에 하나씩 ===")


def lift_cfg(ds, H, event, pop, width, cold, period):
    ns = hs = nc = hc = 0
    for d in ds:
        if period == "3y" and not ("20240717" <= d["date"] <= "20260615"):
            continue
        f = d["fw"].get(H)
        if f is None:
            continue
        okf = ~np.isnan(f) & ~np.isnan(d["nh"])
        base = okf if pop == "all" else (okf & d["inU"])
        if cold:
            base = base & (d["r21"] < 0.10)
        if base.sum() < 50:
            continue
        thr = np.quantile(d["nh"][base], 1 - width)
        s = base & (d["nh"] >= thr)
        ev = (f >= 0.5) if event == "abs50" else ((f >= 0.3) if event == "abs30" else (f >= np.quantile(f[~np.isnan(f)], 1 - TOP)))
        ns += s.sum(); hs += (ev & s).sum(); nc += base.sum(); hc += (ev & base).sum()
    return ((hs / ns) / (hc / nc) if ns and hc else np.nan), int(hs), int(ns), (hc / nc * 100 if nc else np.nan)


steps = [
    ("꼬리 해부 설정 흉내: 3년 · 전 종목 · 안 오른 것 · 상위 10% · 20일 +50%", dict(H=20, event="abs50", pop="all", width=0.1, cold=True, period="3y")),
    ("→ 기간만 11년", dict(H=20, event="abs50", pop="all", width=0.1, cold=True, period="all")),
    ("→ '안 오른' 거름 빼기", dict(H=20, event="abs50", pop="all", width=0.1, cold=False, period="all")),
    ("→ 깃발 폭 20%", dict(H=20, event="abs50", pop="all", width=0.2, cold=False, period="all")),
    ("→ 모집단을 코어 밖으로", dict(H=20, event="abs50", pop="U", width=0.2, cold=False, period="all")),
    ("→ 사건을 날짜 안 상위 5% 로(20일)", dict(H=20, event="rel5", pop="U", width=0.2, cold=False, period="all")),
    ("→ 창을 60일로 (= K53)", dict(H=60, event="rel5", pop="U", width=0.2, cold=False, period="all")),
    ("(곁) 60일 · 절대 +50% · 코어 밖 · 20%", dict(H=60, event="abs50", pop="U", width=0.2, cold=False, period="all")),
    ("(곁) 20일 · 절대 +30% · 전 종목 · 10%", dict(H=20, event="abs30", pop="all", width=0.1, cold=False, period="all")),
    ("(곁) 20일 · 상위 5% · 전 종목 · 10%", dict(H=20, event="rel5", pop="all", width=0.1, cold=False, period="all")),
    ("(곁) 3년 · 60일 · 상위 5% · 코어 밖 · 20%", dict(H=60, event="rel5", pop="U", width=0.2, cold=False, period="3y")),
]
RES["bridge"] = []
for name, cfg in steps:
    lf, hs_, ns_, br = lift_cfg(days, **cfg)
    fr = lift_cfg([d for d in days if d["half"] == "앞"], **cfg)[0] if cfg["period"] == "all" else np.nan
    bk = lift_cfg([d for d in days if d["half"] == "뒤"], **cfg)[0] if cfg["period"] == "all" else np.nan
    say(f"  {name}: 배수 {lf:.2f} (앞 {fr:.2f} · 뒤 {bk:.2f}) · 깃발 안 사건 {hs_}/{ns_} · 모집단 기저율 {br:.2f}%")
    RES["bridge"].append(dict(name=name, lift=lf, front=fr, back=bk, hits=hs_, n=ns_, base=br))
# 변동성 통제: 60일 변동성 5분위 안에서 고점 근접 상위 10% 의 20일 +50% 배수(전 종목 · 11년)
say("  변동성 통제 — 60일 변동성 5분위 안에서 고점 근접 상위 10% (전 종목 · 11년):")
RES["volctl"] = {}
for ev_name, Hh in (("abs50", 20), ("rel5", 20), ("rel5", 60), ("abs50", 60)):
    tot = [0, 0, 0, 0]; line = []
    for qi in range(5):
        ns = hs = nc = hc = 0
        for d in days:
            f = d["fw"][Hh]; okf = ~np.isnan(f) & ~np.isnan(d["nh"])
            qs = np.quantile(d["sd"][okf], [0.2, 0.4, 0.6, 0.8]); bin_ = np.searchsorted(qs, d["sd"], side="right")
            base = okf & (bin_ == qi)
            if base.sum() < 30:
                continue
            thr = np.quantile(d["nh"][base], 0.9); s = base & (d["nh"] >= thr)
            ev = (f >= 0.5) if ev_name == "abs50" else (f >= np.quantile(f[~np.isnan(f)], 1 - TOP))
            ns += s.sum(); hs += (ev & s).sum(); nc += base.sum(); hc += (ev & base).sum()
        line.append((hs / ns) / (hc / nc) if ns and hc else np.nan); tot = [tot[0] + ns, tot[1] + hs, tot[2] + nc, tot[3] + hc]
        RES["volctl"][f"{ev_name}_{Hh}_q{qi + 1}"] = dict(lift=line[-1], hits=int(hs), n=int(ns), base=hc / nc * 100 if nc else np.nan)
    pooled = (tot[1] / tot[0]) / (tot[3] / tot[2])
    say(f"    {Hh}일 {ev_name}: 조용한 쪽→시끄러운 쪽 " + " / ".join(f"{x:.2f}" for x in line) + f" · 묶은 값 {pooled:.2f}")
    RES["volctl"][f"{ev_name}_{Hh}_pooled"] = pooled

# ---------- 다. 눌림 대 추격 ----------
say("\n=== 다. 깃발 안 분해 — 눌림 대 추격 (그 칸 − U 평균 초과 %p) ===")
splits = {
    "고점 뒤 ≤5일(돌파 직후)": lambda d: d["dsh"] <= 5, "고점 뒤 6~20일": lambda d: (d["dsh"] > 5) & (d["dsh"] <= 20), "고점 뒤 21일+(버팀)": lambda d: d["dsh"] > 20,
    "5일 수익 < 0(눌림)": lambda d: d["r5"] < 0, "5일 수익 0~5%": lambda d: (d["r5"] >= 0) & (d["r5"] < 0.05), "5일 수익 ≥ +5%(추격)": lambda d: d["r5"] >= 0.05,
    "고점 대비 ≥ 0.98(신고가권)": lambda d: d["nh"] >= 0.98, "고점 대비 < 0.98": lambda d: d["nh"] < 0.98,
}
RES["split"] = {}
for name, fn in splits.items():
    share = np.mean([(d["flag"] & fn(d)).sum() / max(d["flag"].sum(), 1) for d in days]) * 100
    parts = []
    RES["split"][name] = dict(share=share)
    for H in (5, 20, 60, 120):
        r = summarize(days, [daydiff(d, H, d["flag"] & fn(d), d["inU"]) for d in days]); RES["split"][name][H] = r
        parts.append(f"H{H} {r['m']:+.2f} [{r['lo']:+.2f}, {r['hi']:+.2f}] (앞 {r['앞']:+.2f} · 뒤 {r['뒤']:+.2f})")
    L = lifts([dict(d, sel=d["flag"] & fn(d)) for d in days], 60, "sel")
    RES["split"][name]["lift60"] = L["전체"][:2]
    say(f"  {name} (깃발의 {share:.0f}%): " + " · ".join(parts) + f" · 60일 급등/폭락 배수 {L['전체'][0]:.2f}/{L['전체'][1]:.2f}")
mx = {}
for H in (20, 60):
    best = []
    for ms in rand_masks[:100]:
        cellm = []
        for name, fn in splits.items():
            vals = [daydiff(d, H, m & fn(d), d["inU"]) for d, m in zip(days, ms)]; cellm.append(np.nanmean(vals))
        best.append(np.nanmax(cellm))
    mx[H] = float(np.percentile(best, 97.5)); say(f"  무작위 깃발로 같은 8칸 중 최고값의 97.5% 선 — H{H}: {mx[H]:+.2f}")
RES["split_randmax"] = mx


def cell_table(title, keyfn, keys, H, same_bin_ctl=False, binfn=None, ds=None):
    """keyfn(d)→날 단위 칸(국면·해) 또는 binfn(d,key)→종목 마스크(거래대금 칸)."""
    ds = days if ds is None else ds
    say(f"  [{title} · H={H}]"); out = {}
    for k in keys:
        if binfn is None:
            sub = [d for d in ds if keyfn(d) == k]
            if not sub:
                continue
            r = summarize(sub, [daydiff(d, H, d["flag"], d["inU"]) for d in sub]); L = lifts(sub, H)
        else:
            sub = ds
            r = summarize(sub, [daydiff(d, H, d["flag"] & binfn(d, k), d["inU"] & binfn(d, k)) for d in sub])
            L = lifts([dict(d, sel=d["flag"] & binfn(d, k), ctl=d["inU"] & binfn(d, k)) for d in sub], H, "sel", "ctl")
        say(f"    {k}: {r['m']:+.2f} [{r['lo']:+.2f}, {r['hi']:+.2f}] 날{r['n']} 양{r['pos']:.0f}% · 앞 {r['앞']:+.2f} 뒤 {r['뒤']:+.2f} · 급등/폭락 배수 {L['전체'][0]:.2f}/{L['전체'][1]:.2f} · 깃발 종목×날 {L['전체'][2]}")
        out[k] = dict(exc=r, lift=L["전체"][:2], n_obs=L["전체"][2])
    # 무작위 깃발의 '칸 중 최고' 선
    best = []
    for ms in rand_masks[:100]:
        cm = []
        for k in keys:
            if binfn is None:
                vals = [daydiff(d, H, m, d["inU"]) for d, m in zip(days, ms) if keyfn(d) == k]
            else:
                vals = [daydiff(d, H, m & binfn(d, k), d["inU"] & binfn(d, k)) for d, m in zip(days, ms)]
            if len(vals) and (~np.isnan(vals)).any():
                cm.append(np.nanmean(vals))
        best.append(np.nanmax(cm))
    out["_randmax975"] = float(np.percentile(best, 97.5)); say(f"    무작위 깃발의 '칸 중 최고' 97.5% 선: {out['_randmax975']:+.2f}")
    return out


# ---------- 라. 국면 ----------
say("\n=== 라. 국면별 (신호일 코스피 20일 등락) ===")
RES["cell"] = {H: cell_table("국면", lambda d: d["cell"], ["A", "B", "C", "D"], H) for H in (60, 20)}
vals60 = np.array([daydiff(d, 60, d["flag"], d["inU"]) for d in days]); cells = np.array([d["cell"] for d in days])
bestc = max("ABCD", key=lambda k: RES["cell"][60][k]["exc"]["m"] if k in RES["cell"][60] else -9)
ex_best = np.nanmean(vals60[cells != bestc]); say(f"  가장 좋은 칸({bestc})을 뺀 나머지 날의 평균 초과: {ex_best:+.2f}")
RES["cell_ex_best"] = dict(best=bestc, rest=float(ex_best))
# 보유 중 시장이 오른 날/내린 날(사후 — 참고)
umean = np.array([np.nanmean(d["fw"][60][d["inU"]]) for d in days])
say(f"  (참고·사후) 그 뒤 60일 U 평균이 오른 날 {np.nanmean(vals60[umean > 0]):+.2f} (n{(umean > 0).sum()}) · 내린 날 {np.nanmean(vals60[umean <= 0]):+.2f} (n{(umean <= 0).sum()})")
cex = np.array([np.nanmean(d["fw"][60][d["core"]]) - np.nanmean(d["fw"][60]) for d in days]) * 100
fex = np.array([np.nanmean(d["fw"][60][d["flag"]]) - np.nanmean(d["fw"][60]) for d in days]) * 100
say(f"  (참고) 깃발 초과와 코어 초과(둘 다 전체 대비 60일)의 날 단위 상관: {np.corrcoef(cex, fex)[0, 1]:+.2f}")
RES["corr_core"] = float(np.corrcoef(cex, fex)[0, 1]); RES["up_down"] = dict(up=float(np.nanmean(vals60[umean > 0])), down=float(np.nanmean(vals60[umean <= 0])))

# ---------- 마. 크기 ----------
say("\n=== 마. 거래대금·시장·시총 구간 (같은 칸의 U 대비) ===")
AB = {"5~10억": (5, 10), "10~30억": (10, 30), "30~100억": (30, 100), "100억+": (100, 1e9)}
RES["amt"] = {H: cell_table("20일 거래대금", None, list(AB), H, binfn=lambda d, k: (d["amt"] >= AB[k][0]) & (d["amt"] < AB[k][1])) for H in (60, 20)}
RES["mkt"] = {H: cell_table("시장", None, ["코스피", "코스닥"], H, binfn=lambda d, k: d["kospi"] if k == "코스피" else ~d["kospi"]) for H in (60, 20)}
dm = [d for d in days if "mcap" in d]
if dm:
    say(f"  시총 보조: 2023-07 이후 {len(dm)}날 ({dm[0]['date']}~{dm[-1]['date']}) · 시총 있는 U 종목 비율 {np.mean([(~np.isnan(d['mcap'][d['inU']])).mean() for d in dm]) * 100:.0f}%")
    for d in dm:
        mc = d["mcap"]; g = ~np.isnan(mc) & d["inU"]; qs = np.quantile(mc[g], [1 / 3, 2 / 3]); b = np.searchsorted(qs, mc, side="right").astype(float); b[np.isnan(mc)] = -1; d["mbin"] = b
    RES["mcap"] = {}
    for H in (60, 20):
        say(f"  [시총 3분위(U 안) · H={H}]")
        for k, nm in enumerate(["작은 1/3", "가운데", "큰 1/3"]):
            r = summarize(dm, [daydiff(d, H, d["flag"] & (d["mbin"] == k), d["inU"] & (d["mbin"] == k)) for d in dm])
            sh = np.mean([(d["flag"] & (d["mbin"] == k)).sum() / max(d["flag"].sum(), 1) for d in dm]) * 100
            say(f"    {nm}: {r['m']:+.2f} [{r['lo']:+.2f}, {r['hi']:+.2f}] 날{r['n']} · 깃발의 {sh:.0f}%"); RES["mcap"][f"{H}_{nm}"] = dict(exc=r, share=sh)

# ---------- 바. 연도 ----------
say("\n=== 바. 연도별 ===")
years = sorted(set(d["year"] for d in days))
RES["year"] = {H: cell_table("해", lambda d: d["year"], years, H) for H in (60, 20)}

# ---------- 사. 낙폭 ----------
say("\n=== 사. 낙폭 ===")
HP = 60
port = {k: [np.zeros(P.N), np.zeros(P.N)] for k in ("깃발", "U", "코어", "전체")}
mae = {k: [] for k in port}; mae_rel = []; rows = []
for d in days60:
    i = d["i"]; idx = d["idx"]; path = CFF[i + 1:i + 2 + HP][:, idx] / d["e"][None, :]
    bp = {}
    for k, m in (("깃발", d["flag"]), ("U", d["inU"]), ("코어", d["core"]), ("전체", np.ones(len(idx), bool))):
        b = np.nanmean(path[:, m], axis=1); bp[k] = b; mae[k].append((b.min() - 1) * 100)
        dr = b[1:] / b[:-1] - 1; dr[0] -= tenyr.COST
        port[k][0][i + 2:i + 2 + HP] += dr; port[k][1][i + 2:i + 2 + HP] += 1
    rel = (bp["깃발"] / bp["U"]); mae_rel.append((rel.min() - 1) * 100)
    rows.append(dict(date=d["date"], year=d["year"], half=d["half"], cell=d["cell"], flag_end=(bp["깃발"][-1] - 1) * 100, U_end=(bp["U"][-1] - 1) * 100,
                     flag_mae=mae["깃발"][-1], U_mae=mae["U"][-1], core_mae=mae["코어"][-1], rel_min=mae_rel[-1]))
A = pd.DataFrame(rows); A.to_csv(OUT / f"anchors_{TAG}.csv", index=False, encoding="utf-8-sig")
for k in port:
    x = np.array(mae[k]); say(f"  앵커 바구니 60일 보유 중 최저점(진입 대비 %) {k}: 평균 {x.mean():+.1f} · 중앙 {np.median(x):+.1f} · 하위 5% {np.percentile(x, 5):+.1f} · 최악 {x.min():+.1f} ({A.date[int(x.argmin())]})")
x = np.array(mae_rel); say(f"  깃발 ÷ U 상대 경로의 최저점: 평균 {x.mean():+.1f} · 하위 5% {np.percentile(x, 5):+.1f} · 최악 {x.min():+.1f} ({A.date[int(x.argmin())]})")
w = A.sort_values("flag_end").head(5); say("  깃발 60일 수익 최악 앵커 5: " + " · ".join(f"{r.date} {r.flag_end:+.1f}(U {r.U_end:+.1f})" for r in w.itertuples()))
w = A.assign(x=A.flag_end - A.U_end).sort_values("x").head(5); say("  깃발 − U 최악 앵커 5: " + " · ".join(f"{r.date} {r.x:+.1f}" for r in w.itertuples()))
yr = A.assign(x=A.flag_end - A.U_end).groupby("year").agg(깃발=("flag_end", "mean"), U=("U_end", "mean"), 초과=("x", "mean"), 깃발최저=("flag_mae", "min"), U최저=("U_mae", "min"))
say("  해별(앵커 평균 60일 수익 % · 보유 중 최저점의 최악):\n" + yr.round(1).to_string())
RES["mae"] = {k: dict(mean=float(np.mean(mae[k])), p5=float(np.percentile(mae[k], 5)), worst=float(np.min(mae[k]))) for k in mae}
RES["mae_rel"] = dict(mean=float(x.mean()), p5=float(np.percentile(x, 5)), worst=float(x.min()))


def stats(r, dts):
    eq = np.cumprod(1 + r); peak = np.maximum.accumulate(eq); dd = eq / peak - 1; j = int(dd.argmin()); pk = int(np.argmax(eq[:j + 1]))
    yrs = len(r) / 252
    return dict(cagr=(eq[-1] ** (1 / yrs) - 1) * 100, mdd=dd.min() * 100, vol=r.std() * np.sqrt(252) * 100, mdd_from=dts[pk], mdd_to=dts[j])


act = port["깃발"][1] >= 12   # 12묶음이 다 찬 날부터
dts = np.array(P.dates)[act]
PR = {k: (port[k][0][act] / port[k][1][act]) for k in port}
PR["코어80+깃발20"] = 0.8 * PR["코어"] + 0.2 * PR["깃발"]; PR["코어80+U20"] = 0.8 * PR["코어"] + 0.2 * PR["U"]
say(f"  달력 모의(겹치는 12묶음 · 비용 뒤) {dts[0]}~{dts[-1]}:")
RES["cal"] = {}
for k, r_ in PR.items():
    RES["cal"][k] = {}
    parts = []
    for nm, m_ in (("전체", np.ones(len(dts), bool)), ("앞", dts < tenyr.SPLIT), ("뒤", dts >= tenyr.SPLIT)):
        s = stats(r_[m_], dts[m_]); RES["cal"][k][nm] = s
        parts.append(f"{nm} 연 {s['cagr']:+.1f}% · 최대 낙폭 {s['mdd']:.1f}% ({s['mdd_from']}→{s['mdd_to']}) · 변동 {s['vol']:.1f}%")
    say(f"    {k}: " + " | ".join(parts))
say(f"    날 단위 수익 상관: 깃발−코어 {np.corrcoef(PR['깃발'], PR['코어'])[0, 1]:.2f} · U−코어 {np.corrcoef(PR['U'], PR['코어'])[0, 1]:.2f}")
RES["cal_corr"] = dict(flag_core=float(np.corrcoef(PR["깃발"], PR["코어"])[0, 1]), U_core=float(np.corrcoef(PR["U"], PR["코어"])[0, 1]))

# ---------- 덧붙임(첫 결과를 본 뒤 2026-12-22 밤에 넣음 — §0 의 판정 기준·정의는 그대로 · 판정에 쓰지 않는 설명용) ----------
say("\n=== 덧. 결과를 본 뒤 덧붙인 설명용 계산 (판정에 안 씀) ===")
# 덧1 '안 오른 것' 거름 × 변동성 5분위: 20일 +50% 배수(전 종목 · 11년 · 고점 근접 상위 10%)
line = []; tot = [0, 0, 0, 0]; pct_cold = []; pct_all = []
for d in days:
    f = d["fw"][20]; okf = ~np.isnan(f) & ~np.isnan(d["nh"])
    rk = d["sd"].argsort().argsort() / len(d["sd"])
    b_all = okf; b_cold = okf & (d["r21"] < 0.10)
    pct_all.append(rk[b_all & (d["nh"] >= np.quantile(d["nh"][b_all], 0.9))].mean()); pct_cold.append(rk[b_cold & (d["nh"] >= np.quantile(d["nh"][b_cold], 0.9))].mean())
say(f"  고점 근접 상위 10% 종목의 60일 변동성 위치(백분위 평균 · 낮을수록 조용): 거름 없음 {np.mean(pct_all) * 100:.0f} · '안 오른 것'만 {np.mean(pct_cold) * 100:.0f}")
for qi in range(5):
    ns = hs = nc = hc = 0
    for d in days:
        f = d["fw"][20]; okf = ~np.isnan(f) & ~np.isnan(d["nh"]) & (d["r21"] < 0.10)
        qs = np.quantile(d["sd"][okf], [0.2, 0.4, 0.6, 0.8]); base = okf & (np.searchsorted(qs, d["sd"], side="right") == qi)
        if base.sum() < 30:
            continue
        s = base & (d["nh"] >= np.quantile(d["nh"][base], 0.9)); ev = f >= 0.5
        ns += s.sum(); hs += (ev & s).sum(); nc += base.sum(); hc += (ev & base).sum()
    line.append((hs / ns) / (hc / nc) if ns and hc else np.nan); tot = [tot[0] + ns, tot[1] + hs, tot[2] + nc, tot[3] + hc]
say("  '안 오른 것'만 · 변동성 5분위 안 · 20일 +50% 배수: " + " / ".join(f"{x:.2f}" for x in line) + f" · 묶은 값 {(tot[1] / tot[0]) / (tot[3] / tot[2]):.2f} (깃발 안 사건 {tot[1]}/{tot[0]})")
RES["post_cold_vol"] = dict(q=line, pooled=(tot[1] / tot[0]) / (tot[3] / tot[2]), sdpct_all=float(np.mean(pct_all)), sdpct_cold=float(np.mean(pct_cold)))
# 덧2 깃발 안 칸끼리의 차(무작위 8칸 선은 칸 조건이 고점 정보를 품어 대조가 못 된다 — 대신 칸끼리 직접 견준다)
pairs = {"버팀(고점 뒤 21일+) − 돌파 직후(≤5일)": (lambda d: d["dsh"] > 20, lambda d: d["dsh"] <= 5),
         "눌림(5일 수익<0) − 추격(≥+5%)": (lambda d: d["r5"] < 0, lambda d: d["r5"] >= 0.05),
         "고점 대비 <0.98 − ≥0.98": (lambda d: d["nh"] < 0.98, lambda d: d["nh"] >= 0.98)}
RES["post_pairs"] = {}
for name, (fa, fb) in pairs.items():
    parts = []; RES["post_pairs"][name] = {}
    for H in (20, 60, 120):
        r = summarize(days, [daydiff(d, H, d["flag"] & fa(d), d["flag"] & fb(d)) for d in days]); RES["post_pairs"][name][H] = r
        parts.append(f"H{H} {r['m']:+.2f} [{r['lo']:+.2f}, {r['hi']:+.2f}] (앞 {r['앞']:+.2f} · 뒤 {r['뒤']:+.2f})")
    say(f"  {name}: " + " · ".join(parts))
# 덧3 A 칸(급락 뒤)에서 깃발 대 코어
subA = [d for d in days if d["cell"] == "A"]
r = summarize(subA, [daydiff(d, 60, d["flag"], d["core"]) for d in subA]); say(f"  A 칸에서 깃발 − 코어(60일): {r['m']:+.2f} [{r['lo']:+.2f}, {r['hi']:+.2f}] 날{r['n']}"); RES["post_A_vs_core"] = r

json.dump(RES, open(OUT / f"res_{TAG}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))
say("\n끝.")
