# -*- coding: utf-8 -*-
"""우측 꼬리(60일 수익 상위 5%) 종목의 '매수 직전' 신호 훑기 — 11년 대리 · 읽기 전용 (2026-12-22)

요청: 사용자 12/22 "방어 코어(lv_e)가 못 잡은 상위 5% 급등 종목들의 매수 직전 공통 신호 … 전반/후반 분할 · 무작위 대조 · 과적합 의심은 버림 · 최대 3개".
자리: 탐색(사후) — 판정·등록·채택 아님. `DESIGN_right_tail_track_20261220.md` 의 A(실적 턴어라운드)는 건드리지 않는다(그 값은 계산하지 않는다).

§0 결과 전에 고정한 것 (이 파일을 처음 돌리기 전에 씀 — 뒤에 고치지 않는다)
- 자료: `ohlcv_10y.db`(tenyr 정리 유니버스 · 2015-01~2026-10) · 신호일 = 5거래일 격자 · 시작 i=260(252일 재료).
- 진입 t+1 종가 → 60거래일 뒤 종가(설계 문서의 주 창). 상폐는 마지막 가격.
- 가드: t 종가 ≥ 1,000원 · t·t+1 거래량 > 0 · 20일 평균 거래대금 ≥ 5억(감도 10억).
- 급등 = 그날 가드 통과 종목 가운데 60일 수익 상위 5%(날짜 안 순위 — 시장 시기 효과를 뺀다). 폭락 = 하위 5%.
- 방어 코어 대리 = 60일 변동성 하위 30%(K49 의 '안정 30%'). lv_e 실제 점수는 2026년뿐이고 2차 창 판정 전이라 쓰지 않는다
  → '코어가 못 잡은' = 코어 대리 밖(나머지 70%). 분석 모집단 U = 가드 통과 ∩ 코어 밖.
- 재료 14개(전부 t 까지의 가격·거래량) × 양 끝 5분위(U 안 순위) = 깃발 28개. 조합 탐색은 하지 않는다.
- 종목별 수급(외국인·기관)은 2026년 자료뿐(K39) → 11년 시험 불가. `upamt20`(오른 날 거래대금 비중)은 수급이 아니라 가격·거래량 대용.
- 실적은 넣지 않는다(11년 분기 재무 표 없음 · 설계 문서 A 가 값 보기 전 조건을 이미 고정 — 여기서 먼저 보면 그 시험을 망친다).
- 구간: 분기 블록 부트스트랩 2,000회(tenyr.block_ci · seed 7). 앞반 < 2021 / 뒷반 ≥ 2021(tenyr.SPLIT).
- 무작위 대조 둘: ① 날짜 안에서 60일 수익을 뒤섞어(300회) '28개 중 가장 좋은 깃발'의 급등 배수 분포 → 95% 선(여러 개를 훑은 값)
  ② 같은 크기의 무작위 깃발(20%) 배수·초과.
- 살아남는 조건(전부):
  1 급등 배수(깃발 안 급등 비율 ÷ U 급등 비율) 전체 ≥ 1.5 · 앞반·뒷반 각각 ≥ 1.3
  2 앞반·뒷반 각각에서 뒤섞기 95% 선을 넘는다
  3 급등 비율 차의 분기 블록 구간 하단 > 0 — 앞반·뒷반 각각
  4 복권이 아니다: 60일 평균 초과(깃발 − U)가 앞반·뒷반 모두 > 0 이고 전체 구간 하단 > 0 · 폭락 배수 < 급등 배수
  5 중앙값 초과(깃발 중앙 − U 중앙) 전체 ≥ 0
  6 급등 비율 차가 양인 해 ≥ 70%
  7 거래대금 하한 10억에서도 배수 ≥ 1.3 이고 평균 초과 > 0
  8 이웃 분위(4분위 또는 2분위)도 같은 방향(배수 > 1) — 한 칸짜리 우연 배제
- 기대(결과 전): 대부분 탈락. 변동성 수준·복권형은 급등과 폭락을 같이 올려 4 에서 탈락(꼬리 해부 선례), 모멘텀·고점 근접은 배수 1.5 미달,
  변동성 수축·거래대금 마름은 배수 1 근처. 여덟 조건을 다 채우는 깃발은 0~1개로 본다.
"""
import sys, json
from pathlib import Path
import numpy as np, pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import tenyr

H = 60; START = 260; STEP = 5; TOP = 0.05; CORE_Q = 0.30; NPERM = 300
FLOOR = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent / "out"
OUT.mkdir(parents=True, exist_ok=True)

tenyr.reset_rng()
P = tenyr.load_panel()
c = P.cu; v = P.vu.fillna(0)
ret = c / c.shift(1) - 1
amt = c * v / 1e8
amt5 = amt.rolling(5, min_periods=4).mean(); amt20 = amt.rolling(20, min_periods=15).mean()
amt60 = amt.rolling(60, min_periods=45).mean(); amt120 = amt.rolling(120, min_periods=90).mean()
halt = ((v == 0) & c.notna()).rolling(130, min_periods=1).sum() >= 2      # 거래량 미조정(분할) 대비 — 정지 낀 종목은 거래대금 비율 재료를 비운다
sd20 = ret.rolling(20, min_periods=15).std(); sd60 = ret.rolling(60, min_periods=45).std(); sd120 = ret.rolling(120, min_periods=90).std()
hi252 = c.rolling(252, min_periods=200).max(); lo252 = c.rolling(252, min_periods=200).min()
up = (amt.where(ret > 0, 0)).rolling(20, min_periods=15).sum() / amt.rolling(20, min_periods=15).sum()
F = {
    "amt_surge(5일/60일 거래대금)": (amt5 / amt60).where(~halt),
    "amt_dry(20일/120일 거래대금)": (amt20 / amt120).where(~halt),
    "amt_lvl(20일 거래대금 수준)": amt20,
    "vol_contr(20일/120일 변동성)": sd20 / sd120,
    "bbw20(20일 가격 폭)": (c.rolling(20, min_periods=15).max() - c.rolling(20, min_periods=15).min()) / c.rolling(20, min_periods=15).mean(),
    "rv20(20일 변동성 수준)": sd20,
    "max1d20(20일 최대 일수익)": ret.rolling(20, min_periods=15).max(),
    "mom60(60일 수익)": c / c.shift(60) - 1,
    "mom120(120일 수익)": c / c.shift(120) - 1,
    "r20(20일 수익)": c / c.shift(20) - 1,
    "near_hi(52주 고점 대비)": c / hi252,
    "off_lo(52주 저점 대비)": c / lo252 - 1,
    "sma120gap(120일 평균 대비)": c / c.rolling(120, min_periods=100).mean() - 1,
    "upamt20(오른 날 거래대금 비중)": up.where(~halt),
}
names = list(F); FV = {k: F[k].values for k in names}
A20 = amt20.values; SD60 = sd60.values
flags = [(k, "상") for k in names] + [(k, "하") for k in names]
NF = len(flags)

days = []   # per day dict
rng = np.random.default_rng(20261222)
for i in range(START, P.N - H - 1, STEP):
    e = P.CU[i + 1]; pH = P.CF[i + 1 + H]
    ok = (~P.PEN[i]) & (P.VU[i] > 0) & (P.VU[i + 1] > 0) & ~np.isnan(e) & (e > 0) & ~np.isnan(pH) & (A20[i] >= FLOOR) & ~np.isnan(SD60[i])
    if ok.sum() < 300:
        continue
    fwd = pH / e - 1
    f_ok = fwd[ok]
    hi_thr = np.quantile(f_ok, 1 - TOP); lo_thr = np.quantile(f_ok, TOP)
    core = ok & (SD60[i] <= np.quantile(SD60[i][ok], CORE_Q))
    U = ok & ~core
    fu = fwd[U]; hit = fu >= hi_thr; bust = fu <= lo_thr
    exc = (fu - f_ok.mean()) * 100
    M = np.zeros((NF, U.sum()), bool); Madj = np.zeros((NF, U.sum()), bool)
    for j, (k, side) in enumerate(flags):
        x = FV[k][i][U]; good = ~np.isnan(x)
        if good.sum() < 100:
            continue
        q = np.nanquantile(x, [0.2, 0.4, 0.6, 0.8])
        if side == "상":
            M[j] = good & (x >= q[3]); Madj[j] = good & (x >= q[2]) & (x < q[3])
        else:
            M[j] = good & (x <= q[0]); Madj[j] = good & (x > q[0]) & (x <= q[1])
    d = P.dates[i]
    days.append(dict(date=d, q=d[:4] + "Q" + str((int(d[4:6]) - 1) // 3 + 1), year=d[:4], half=("앞" if d < tenyr.SPLIT else "뒤"),
                     hit=hit, bust=bust, exc=exc, M=M, Madj=Madj, n_ok=int(ok.sum()), n_core=int(core.sum()),
                     core_hit=int((fwd[core] >= hi_thr).sum()), ok_hit=int((f_ok >= hi_thr).sum()),
                     rand=rng.random(U.sum()) < 0.2))
for d in days:
    d["Mi"] = d["M"].astype(np.int32)
print(f"신호일 {len(days)} · {days[0]['date']}~{days[-1]['date']} · 거래대금 하한 {FLOOR}억 · U 중앙 {int(np.median([len(d['hit']) for d in days]))}종목")
tot_hit = sum(d["ok_hit"] for d in days); core_hit = sum(d["core_hit"] for d in days)
print(f"급등(상위 5%) 가운데 코어 대리(변동성 하위 30%) 안에 있던 비율 {core_hit / tot_hit * 100:.1f}% (코어가 종목의 30%)")


def agg(sel, mat="M"):
    """sel: 날 목록 → 깃발별 (n, hits, busts, U n, U hits, U busts)"""
    n = np.zeros(NF); h = np.zeros(NF); b = np.zeros(NF); nu = hu = bu = 0
    for d in sel:
        m = d[mat].astype(np.int32); n += m.sum(1); h += m @ d["hit"].astype(np.int32); b += m @ d["bust"].astype(np.int32)   # 불리언끼리 @ 는 OR 가 된다(첫 실행의 버그 — 조건은 그대로)
        nu += len(d["hit"]); hu += d["hit"].sum(); bu += d["bust"].sum()
    return n, h, b, nu, hu, bu


def lifts(sel, mat="M"):
    n, h, b, nu, hu, bu = agg(sel, mat)
    with np.errstate(divide="ignore", invalid="ignore"):
        return (h / n) / (hu / nu), (b / n) / (bu / nu), n


halves = {"전체": days, "앞": [d for d in days if d["half"] == "앞"], "뒤": [d for d in days if d["half"] == "뒤"]}
print("날 수:", {k: len(s) for k, s in halves.items()})

# 무작위 대조 ① — 날짜 안 뒤섞기: 28개 중 최고 배수의 분포
prng = np.random.default_rng(7)
null_max = {k: [] for k in halves}
for it in range(NPERM):
    n = {k: np.zeros(NF) for k in halves}; h = {k: np.zeros(NF) for k in halves}; nu = {k: 0 for k in halves}; hu = {k: 0 for k in halves}
    for d in days:
        ph = prng.permutation(d["hit"]).astype(np.int32); mh = d["Mi"] @ ph; mn = d["Mi"].sum(1)
        for k in ("전체", d["half"]):
            n[k] += mn; h[k] += mh; nu[k] += len(ph); hu[k] += ph.sum()
    for k in halves:
        null_max[k].append(np.nanmax((h[k] / n[k]) / (hu[k] / nu[k])))
null95 = {k: float(np.percentile(v_, 95)) for k, v_ in null_max.items()}
print("뒤섞기 '28개 중 최고' 급등 배수의 95% 선:", {k: round(x, 3) for k, x in null95.items()})

# 무작위 대조 ② — 같은 크기 무작위 깃발
rn = rh = 0; ru = uh = 0; rexc = []
for d in days:
    rn += d["rand"].sum(); rh += (d["rand"] & d["hit"]).sum(); ru += len(d["hit"]); uh += d["hit"].sum()
    rexc.append(d["exc"][d["rand"]].mean() - d["exc"].mean())
print(f"무작위 20% 깃발: 급등 배수 {(rh / rn) / (uh / ru):.3f} · 평균 초과 차 {np.mean(rexc):+.3f}%p")

# 깃발별 표
qlab = np.array([d["q"] for d in days]); ylab = np.array([d["year"] for d in days]); hlab = np.array([d["half"] for d in days])
L = {k: lifts(s) for k, s in halves.items()}; Ladj = lifts(days, "Madj")
rows = []
for j, (k, side) in enumerate(flags):
    dh = []; de = []; dm = []
    for d in days:
        m = d["M"][j]
        if m.sum() == 0:
            dh.append(np.nan); de.append(np.nan); dm.append(np.nan); continue
        dh.append((d["hit"][m].mean() - d["hit"].mean()) * 100)
        de.append(d["exc"][m].mean() - d["exc"].mean()); dm.append(np.median(d["exc"][m]) - np.median(d["exc"]))
    dh = np.array(dh); de = np.array(de); dm = np.array(dm)
    r = dict(재료=k, 끝=side, n=int(L["전체"][2][j]),
             배수=L["전체"][0][j], 배수_앞=L["앞"][0][j], 배수_뒤=L["뒤"][0][j], 폭락배수=L["전체"][1][j], 이웃배수=Ladj[0][j])
    for hk, msk in (("앞", hlab == "앞"), ("뒤", hlab == "뒤")):
        lo, hi = tenyr.block_ci(dh[msk], qlab[msk]); r[f"급등차_{hk}"] = np.nanmean(dh[msk]); r[f"급등차_{hk}_하"] = lo; r[f"급등차_{hk}_상"] = hi
        r[f"초과_{hk}"] = np.nanmean(de[msk])
    lo, hi = tenyr.block_ci(de, qlab); r["초과"] = np.nanmean(de); r["초과_하"] = lo; r["초과_상"] = hi
    r["중앙초과"] = np.nanmean(dm)
    ys = sorted(set(ylab)); pos = [np.nanmean(dh[ylab == y]) > 0 for y in ys]; r["양인해"] = sum(pos); r["해수"] = len(ys)
    rows.append(r)
T = pd.DataFrame(rows)
T["c1"] = (T.배수 >= 1.5) & (T.배수_앞 >= 1.3) & (T.배수_뒤 >= 1.3)
T["c2"] = (T.배수_앞 > null95["앞"]) & (T.배수_뒤 > null95["뒤"])
T["c3"] = (T.급등차_앞_하 > 0) & (T.급등차_뒤_하 > 0)
T["c4"] = (T.초과_앞 > 0) & (T.초과_뒤 > 0) & (T.초과_하 > 0) & (T.폭락배수 < T.배수)
T["c5"] = T.중앙초과 >= 0
T["c6"] = T.양인해 / T.해수 >= 0.7
T["c8"] = T.이웃배수 > 1
T["통과수(7 빼고)"] = T[["c1", "c2", "c3", "c4", "c5", "c6", "c8"]].sum(1)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40); pd.set_option("display.float_format", lambda x: f"{x:.2f}")
show = ["재료", "끝", "n", "배수", "배수_앞", "배수_뒤", "폭락배수", "이웃배수", "급등차_앞_하", "급등차_뒤_하", "초과", "초과_하", "초과_앞", "초과_뒤", "중앙초과", "양인해", "c1", "c2", "c3", "c4", "c5", "c6", "c8"]
print(T.sort_values("배수", ascending=False)[show].to_string(index=False))
T.to_csv(OUT / f"flags_floor{int(FLOOR)}.csv", index=False, encoding="utf-8-sig")
json.dump(dict(days=len(days), first=days[0]["date"], last=days[-1]["date"], floor=FLOOR, null95=null95, core_hit_share=core_hit / tot_hit,
               n_half={k: len(s) for k, s in halves.items()}), open(OUT / f"meta_floor{int(FLOOR)}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
