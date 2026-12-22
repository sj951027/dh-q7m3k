# -*- coding: utf-8 -*-
"""진입 방식 × 보유·출구 조합 — 11년 과매도 대리 · 소액 계좌(300만·600만원) 모의 계산 (2026-12-22 · 읽기 전용)

사용자 질문: 진입(당일 종가 / 익일 시가 / 시가 −1% 지정가 / +2.5% 추격 방지) × 출구(10·20·40·60거래일 / +5% 절반 익절 + 추적 손절 −5%·−7% / 손절 −7%·−10%)
를 왕복 비용 0.23% 로 비교, 연환산·MDD·회전율·체감 승률로 상위 3개.

=== §0 결과 전에 고정한 조건 (첫 실행 전에 적음 · 완화 금지) ===
[신호] tenyr 과매도 대리: 정리 유니버스에서 20일 수익 하위 20%(유효 종목 ≥300 인 날). K31·K32·K50 과 같은 신호. 다른 신호 없음.
  - 종목 조건(이 스크립트): 신호일 i 에 20일 수익 있음 · i 와 i+1 거래량 > 0 · i 동전주 아님 · i·i+1 종가와 i+1 시가 있음.
    (틀은 i+1+40 종가가 있는 종목만 쓴다 — 여기서는 보유 기간이 여럿이라 그 조건을 빼고, 못 파는 날은 아래 규칙으로 처리. 틀과의 대조는 '재현 확인'에서 틀의 조건 그대로 따로.)
  - 계좌 모의는 매 거래일 신호(실제 목록이 매일 나오므로) · 거래 단위 표는 틀과 같은 5거래일 격자.
[진입 — 신호일 i 의 종가로 신호가 만들어진다]
  EB 기준   : i+1 종가(지금 방식 · K31·K50 결론)
  E0 당일종가: i 종가 — 신호가 그 종가로 만들어져 실제로는 못 사는 값일 수 있다 → **참고 열 · 추천 대상에서 뺀다**
  E1 익일시가: i+1 시가
  E2 지정가  : i+1 시가 × 0.99 에 당일 지정가. i+1 저가 ≤ 그 값이면 그 값에 체결, 아니면 미체결(그 자리는 그날 빈다). 호가 단위 무시.
  E3 추격방지: i+1 시가 ≤ i 종가 × 1.025 일 때만 i+1 시가에 산다. 넘으면 그 종목은 건너뛰고 다음 후보.
  - 못 사는 날: 시가 진입은 한 가격 상한 잠김(고가=저가 · 전일 대비 ≥ +14%)이면, 종가 진입은 종가=고가 · 전일 대비 ≥ +29% 면 못 산다(건너뜀).
[출구 — 보유일은 진입일 e 부터 센다]
  X10·X20·X40·X60: e+H 종가.
  XS7·XS10 손절: 진입가 대비 −7%/−10% 에 닿으면 판다(시가가 이미 아래면 시가에) · 안 닿으면 e+40 종가.
  XT5·XT7 절반 익절 + 추적 손절: 진입가 +5% 에 닿으면 절반을 판다(시가가 이미 위면 시가에). 그 뒤 남은 절반은 익절 뒤 최고가에서 −5%/−7% 내려오면 판다. 익절 전에는 손절 없음. 끝은 e+40 종가.
  - 일봉이라 장중 순서를 모른다 → **불리한 쪽 먼저**: 같은 날 손절·추적선과 고가가 같이 닿으면 손절 먼저 · 익절한 날 저가가 (익절가 × (1−폭)) 아래면 남은 절반도 그날 그 값에 판 것으로 · 추적 최고가는 그날 손절 확인 뒤에 올린다.
  - 시가 진입(E1·E3)은 진입일 장중 고가·저가도 본다. 지정가(E2)는 진입일 저가만 보고 고가는 안 본다(체결 전 고가일 수 있다). 종가 진입(EB·E0)은 다음 날부터.
  - 못 파는 날(거래량 0 · 한 가격 하한 잠김: 고가=저가 · 전일 대비 ≤ −14%)은 건너뛰고 다음 팔 수 있는 날 종가(예정 출구) — 끝까지 못 팔면(상폐) 마지막 가격.
[비용] 왕복 0.23%(사용자 값 — 살 때·팔 때 절반씩). 감도: 0.50% · 1.00%(K46 호가 차 어림 0.5~1.2% · K34). 세금·호가 차는 따로 안 넣는다(0.23% 에 들었다고 본다).
[계좌] 시작 300만원 · 600만원 · 자리 5개 · 한 자리 예산 = (그날 종가 기준 총자산 ÷ 5) · 1주 단위 내림(예산 ÷ 신호일 종가) · 0주면 건너뛰고 다음 후보 · 현금 수익 0 ·
  매 거래일 빈 자리만큼 그날 과매도 대리 종목에서 **무작위 순서**로 채운다(이미 든 종목 제외) · 무작위 씨앗 30개의 중앙값을 적는다(조합끼리 같은 씨앗 = 같은 후보 순서).
  판 돈은 그날부터 쓴다. 절반 익절은 주식 수 절반(내림) — 1주면 익절 없이 남은 쪽 규칙을 따른다. 가격은 수정주가라 1주 단위 내림은 어림이다.
[지표] 연환산(시작~마지막 신호일) · MDD(일별 총자산) · 회전율(연간 산 금액 ÷ 평균 총자산) · 거래 승률(비용 뒤 > 0) · 달 승률(달 끝 총자산이 전달보다 는 달의 비율) — '체감 승률'은 이 둘을 같이 적는다.
[기준] EB × X40. 겉보기 순위 = 연환산 ÷ |MDD|(300만원 · 비용 0.23% · 씨앗 중앙값).
[추천이라 부르는 조건 — E0 을 뺀 31개 조합 각각, 다섯 다 충족]
  c1 기준 대비 연환산 차(달 로그수익 차의 평균 × 12 · 씨앗 평균 줄 · 분기 블록 부트스트랩 2,000회 · seed 7)의 95% 하단 > 0 — 300만·600만 둘 다
  c2 그 차가 '31개 중 최고'의 95% 선(차 줄을 평균 0 으로 맞춘 뒤 같은 분기 재표집으로 31개 중 최댓값 분포의 95번째 백분위)보다 크다 — 300만
  c3 앞(~2020)·뒤(2021~) 둘 다 차 > 0 — 300만
  c4 연환산 ÷ |MDD| 가 기준보다 크다 — 300만
  c5 비용 0.50%·1.00% 에서도 차 > 0 — 300만
  통과가 3개보다 적으면 적은 대로(0개면 0개). '겉보기 상위 3'은 조건과 무관하게 따로 적고 추천이라 부르지 않는다.
[무작위 대조] 같은 규칙을 과매도가 아닌 '그날 유효 종목에서 무작위로 고른 같은 수의 종목'에 적용(씨앗 10 · 300만) — 차이가 과매도에만 있는지 본다(조건 아님 · 병기).
[기대 — 결과 전] 통과 0~1개. 겉보기 상위는 짧은 보유(10·20일) 쪽에 몰릴 것(자본을 자주 돌려서 · 비용이 0.23% 로 낮아서). 손절(XS)은 기준 아래. 지정가(E2)는 오르는 종목을 놓쳐 기준 아래.
  익일 시가(E1)와 기준의 차는 K50(+0.09%p/거래)처럼 0 근처. 추격 방지(E3)는 E1 과 거의 같음.

실행: python -X utf8 research/entry_exit_sim_20261222/sim.py   → 같은 폴더 out/
"""
import sys, sqlite3, json, time
from pathlib import Path
import numpy as np, pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import tenyr

OUT = Path(__file__).resolve().parent / "out"; OUT.mkdir(exist_ok=True)
COST = 0.0023; COSTS_SENS = (0.0050, 0.0100)
SLOTS = 5; CAPS = (3_000_000, 6_000_000); SEEDS = 30; SEEDS_CTRL = 10
HMAX_PATH = 40; HLONG = 60
ENTRIES = ("EB", "E0", "E1", "E2", "E3")
EXITS = ("X10", "X20", "X40", "X60", "XS7", "XS10", "XT5", "XT7")
PLAIN = {"X10": 10, "X20": 20, "X40": 40, "X60": 60}
BASE = ("EB", "X40")
LIMIT_OFF = 0.01; CHASE = 0.025; TP = 0.05
NAME_E = {"EB": "익일 종가(기준)", "E0": "당일 종가(참고)", "E1": "익일 시가", "E2": "시가 −1% 지정가", "E3": "+2.5% 추격 방지"}
NAME_X = {"X10": "10일", "X20": "20일", "X40": "40일", "X60": "60일", "XS7": "손절 −7%(40일)", "XS10": "손절 −10%(40일)",
          "XT5": "+5% 절반+추적 −5%", "XT7": "+5% 절반+추적 −7%"}


def load_ohl(P):
    con = sqlite3.connect(f"file:{tenyr.DB}?mode=ro", uri=True)
    px = pd.read_sql("SELECT ticker, date, open, high, low FROM prices", con); con.close()
    out = []
    for c in ("open", "high", "low"):
        a = px.pivot_table(index="date", columns="ticker", values=c, aggfunc="last").reindex(index=P.dates, columns=P.tick)
        out.append(a.where(a > 0).values)
    return out


class Data:
    def __init__(self):
        P = tenyr.load_panel(); self.P = P
        self.O, self.H, self.L = load_ohl(P)
        self.C = P.CU; self.V = P.VU; self.N = P.N; self.dates = P.dates
        self.CF = pd.DataFrame(self.C).ffill().values                      # 평가용(마지막 가격 유지)
        prev = np.vstack([np.full((1, self.C.shape[1]), np.nan), self.CF[:-1]])
        chg = self.C / prev - 1
        one = (self.H == self.L)
        traded = (self.V > 0) & ~np.isnan(self.C)
        self.sell = traded & ~(one & (chg <= -0.14))
        self.buy_open = traded & ~np.isnan(self.O) & ~(one & (chg >= 0.14))
        self.buy_close = traded & ~((self.C >= self.H) & (chg >= 0.29))
        nts = np.full(self.C.shape, -1, dtype=np.int32)
        nts[-1] = np.where(self.sell[-1], self.N - 1, -1)
        for d in range(self.N - 2, -1, -1):
            nts[d] = np.where(self.sell[d], d, nts[d + 1])
        self.nts = nts
        self.imax = self.N - 1 - 1 - HLONG                                   # i+1+60 ≤ N-1

    def eligible(self, i):
        P = self.P
        r = P.R20[i]
        ok = (~np.isnan(r) & (self.V[i] > 0) & (self.V[i + 1] > 0) & ~P.PEN[i] & ~np.isnan(self.C[i]) & (self.C[i] > 0)
              & ~np.isnan(self.C[i + 1]) & ~np.isnan(self.O[i + 1]))
        return ok, r

    def sched(self, d_abs, idx):
        """예정 출구(종가): 그날부터 처음 팔 수 있는 날. 없으면 그날의 마지막 가격."""
        d_abs = np.minimum(d_abs, self.N - 1)
        x = self.nts[d_abs, idx]
        xi = np.where(x >= 0, x, d_abs)
        return xi.astype(np.int32), self.CF[xi, idx]

    def eval_day(self, i, idx):
        """신호일 i · 종목 idx → 진입별 (fill, e, p0) 와 경로 출구별 (i1, r1, i2, r2). 단순 보유 출구는 sched 로 그때 낸다."""
        n = len(idx); w = 1 + HMAX_PATH + 2
        Os = self.O[i:i + w][:, idx]; Hs = self.H[i:i + w][:, idx]; Ls = self.L[i:i + w][:, idx]; Sl = self.sell[i:i + w][:, idx]
        c0 = self.C[i, idx]; c1 = self.C[i + 1, idx]; o1 = self.O[i + 1, idx]
        ent = {}
        ent["EB"] = (self.buy_close[i + 1, idx].copy(), 1, c1, 2, True)        # (fill, e_off, p0, 경로 시작 off, 진입일 고가 사용)
        ent["E0"] = (self.buy_close[i, idx].copy(), 0, c0, 1, True)
        ent["E1"] = (self.buy_open[i + 1, idx].copy(), 1, o1, 1, True)
        lim = o1 * (1 - LIMIT_OFF)
        ent["E2"] = (self.buy_open[i + 1, idx] & (self.L[i + 1, idx] <= lim), 1, lim, 1, False)
        ent["E3"] = (self.buy_open[i + 1, idx] & (o1 <= c0 * (1 + CHASE)), 1, o1, 1, True)
        res = {}
        for en, (fill, eo, p0, st, hi_ok) in ent.items():
            if en == "E3":
                res[en] = dict(fill=fill, eo=eo, p0=p0, path=res["E1"]["path"]); continue
            path = {}
            for s, key in ((0.07, "XS7"), (0.10, "XS10")):
                path[key] = self._stop(i, idx, eo, p0, st, s, Os, Ls, Sl)
            for t, key in ((0.05, "XT5"), (0.07, "XT7")):
                path[key] = self._trail(i, idx, eo, p0, st, hi_ok, t, Os, Hs, Ls, Sl)
            res[en] = dict(fill=fill, eo=eo, p0=p0, path=path)
        return res

    def _stop(self, i, idx, eo, p0, st, s, Os, Ls, Sl):
        n = len(idx); done = np.zeros(n, bool); xi = np.zeros(n, np.int32); xr = np.zeros(n)
        stop = p0 * (1 - s)
        for d in range(st, eo + HMAX_PATH + 1):
            a = ~done & Sl[d]
            gap = a & (Os[d] <= stop)
            hit = a & ~gap & (Ls[d] <= stop)
            xr[gap] = (Os[d] / p0)[gap]; xr[hit] = 1 - s
            m = gap | hit; xi[m] = i + d; done |= m
        si, sp = self.sched(np.full(n, i + eo + HMAX_PATH), idx)
        xi = np.where(done, xi, si); xr = np.where(done, xr, sp / p0)
        return (xi.astype(np.int32), xr.astype(np.float32), xi.astype(np.int32), xr.astype(np.float32))

    def _trail(self, i, idx, eo, p0, st, hi_ok, t, Os, Hs, Ls, Sl):
        n = len(idx)
        tpd = np.zeros(n, bool); d2 = np.zeros(n, bool)
        i1 = np.zeros(n, np.int32); r1 = np.zeros(n); i2 = np.zeros(n, np.int32); r2 = np.zeros(n)
        peak = np.full(n, np.nan); tp = p0 * (1 + TP)
        for d in range(st, eo + HMAX_PATH + 1):
            a = Sl[d]
            m = tpd & ~d2 & a                                                  # 익절 뒤 남은 절반 — 손절 먼저
            stopv = peak * (1 - t)
            gap = m & (Os[d] <= stopv); hit = m & ~gap & (Ls[d] <= stopv)
            r2[gap] = (Os[d] / p0)[gap]; r2[hit] = (stopv / p0)[hit]
            mm = gap | hit; i2[mm] = i + d; d2 |= mm
            m2 = tpd & ~d2 & a
            peak[m2] = np.fmax(peak[m2], Hs[d][m2])
            if d > eo or hi_ok:                                                # 새 익절
                nn = ~tpd & a
                g = nn & (Os[d] >= tp) & (d > eo)
                h = nn & ~g & (Hs[d] >= tp)
                new = g | h
                base = np.where(g, Os[d], tp)
                r1[new] = (base / p0)[new]; i1[new] = i + d; tpd |= new
                stv = base * (1 - t)
                sd = new & (Ls[d] <= stv)                                      # 같은 날 불리한 쪽
                r2[sd] = (stv / p0)[sd]; i2[sd] = i + d; d2 |= sd
                keep = new & ~sd
                peak[keep] = np.fmax(base[keep], Hs[d][keep])
        si, sp = self.sched(np.full(n, i + eo + HMAX_PATH), idx)
        rest2 = ~d2; i2 = np.where(rest2, si, i2); r2 = np.where(rest2, sp / p0, r2)
        no1 = ~tpd; i1 = np.where(no1, i2, i1); r1 = np.where(no1, r2, r1)
        return (i1.astype(np.int32), r1.astype(np.float32), i2.astype(np.int32), r2.astype(np.float32))

    def legs(self, rec, en, ex, i, idx):
        """조합의 (fill, e_abs, p0, i1, r1, i2, r2) — 종목 벡터."""
        r = rec[en]; e = i + r["eo"]
        if ex in PLAIN:
            xi, xp = self.sched(np.full(len(idx), e + PLAIN[ex]), idx)
            rr = (xp / r["p0"]).astype(np.float32)
            return r["fill"], e, r["p0"], xi, rr, xi, rr
        a = r["path"][ex]
        return r["fill"], e, r["p0"], a[0], a[1], a[2], a[3]


def build(D):
    """매 거래일: 과매도 대리 종목과 무작위 대조 종목의 진입·출구 기록."""
    t0 = time.time(); days = {}
    rs = np.random.default_rng(20261222)
    for i in range(tenyr.START, D.imax + 1):
        ok, r = D.eligible(i)
        if ok.sum() < tenyr.MIN_OK:
            continue
        thr = np.quantile(r[ok], 0.20)
        os_ = np.where(ok & (r <= thr))[0]
        rnd = np.sort(rs.choice(np.where(ok)[0], size=len(os_), replace=False))
        days[i] = dict(os=(os_, D.eval_day(i, os_)), rnd=(rnd, D.eval_day(i, rnd)))
    print(f"기록 {len(days)}일 · {D.dates[min(days)]}~{D.dates[max(days)]} · {time.time()-t0:.0f}s", flush=True)
    return days


# ---------------------------------------------------------------- 거래 단위 표(5거래일 격자)
def trade_table(D, days, cost=COST):
    grid = [i for i in range(tenyr.START, D.N - tenyr.H - 1, tenyr.STEP) if i in days]
    rows = []; series = {}
    for en in ENTRIES:
        for ex in EXITS:
            dd = []
            for i in grid:
                idx, rec = days[i]["os"]
                fill, e, p0, i1, r1, i2, r2 = D.legs(rec, en, ex, i, idx)
                if fill.sum() == 0:
                    dd.append((D.dates[i], np.nan, 0.0, np.nan, np.nan, np.nan)); continue
                ret = (0.5 * r1 + 0.5 * r2 - 1 - cost)[fill] * 100
                hold = (0.5 * (i1 - e) + 0.5 * (i2 - e))[fill]
                dd.append((D.dates[i], ret.mean(), fill.mean() * 100, hold.mean(), (ret > 0).mean() * 100, np.nanmean(fill * np.where(fill, (0.5 * r1 + 0.5 * r2 - 1 - cost), 0)) * 100))
            df = pd.DataFrame(dd, columns=["date", "ret", "fill", "hold", "win", "ret_slot"]); df["month"] = df.date.str[:6]
            series[(en, ex)] = df
    base = series[BASE]
    for (en, ex), df in series.items():
        lo, hi = tenyr.block_ci(df.ret, df.month)
        d = df.ret - base.ret
        dlo, dhi = tenyr.block_ci(d, df.month)
        rows.append(dict(진입=en, 출구=ex, 신호일=len(df), 체결률=df.fill.mean(), 거래당수익=df.ret.mean(), 하한=lo, 상한=hi, 평균보유일=df.hold.mean(),
                         하루당수익=df.ret.mean() / df.hold.mean(), 거래승률=df.win.mean(), 자리당수익_미체결0=df.ret_slot.mean(),
                         기준대비=d.mean(), 기준대비하한=dlo, 기준대비상한=dhi,
                         앞=d[df.date < tenyr.SPLIT].mean(), 뒤=d[df.date >= tenyr.SPLIT].mean()))
    T = pd.DataFrame(rows); T.to_csv(OUT / "trade_level.csv", index=False, encoding="utf-8-sig")
    return T, len(grid)


def repro_check(D):
    """틀의 조건 그대로(i+1+40 종가 있는 종목 · 비용 0.35%): 틀의 os40 재현 · K50(시초가 − 종가) 재현."""
    def extra(P, i, ok):
        r = P.R20[i]; thr = np.quantile(r[ok], 0.20); os0 = ok & (r <= thr)
        c1 = P.CU[i + 1]; o1 = D.O[i + 1]; c0 = P.CU[i]; pH = P.CF[i + 1 + tenyr.H]; p20 = P.CF[i + 1 + 20]
        ok2 = os0 & ~np.isnan(o1) & ~np.isnan(c0) & (c0 > 0)
        out = dict(chk=float((pH / c1 - 1 - tenyr.COST)[os0].mean() * 100),
                   k50=float(((pH / o1) - (pH / c1))[ok2].mean() * 100))
        m20 = os0 & ~np.isnan(p20)
        out["h20"] = float((p20 / c1 - 1 - tenyr.COST)[m20].mean() * 100)
        return out
    R = tenyr.signal_days(D.P, extra=extra)
    lo, hi = tenyr.block_ci(R.k50, R.month)
    d2040 = R.h20 - R.os40; l2, h2 = tenyr.block_ci(d2040, R.month)
    return dict(신호일=len(R), 틀대조_최대차=float((R.chk - R.os40).abs().max()), K50_시초가빼기종가=float(R.k50.mean()), K50_하한=lo, K50_상한=hi,
                h20빼기h40_거래당=float(d2040.mean()), h20빼기h40_하한=l2, h20빼기h40_상한=h2, os40=float(R.os40.mean()), os20=float(R.h20.mean()))


# ---------------------------------------------------------------- 계좌 모의
def simulate(D, days, en, ex, cap, seed, cost, pool="os", SLOTS=SLOTS):
    N = D.N; C = D.C; CF = D.CF
    sig = sorted(days); d0 = sig[0]; dl = sig[-1]
    ev = np.zeros(N + 2)
    cash = float(cap); pos = []                      # [j, e, i1, i2, n, n1, p]
    eq = np.zeros(dl - d0 + 1); inv = np.zeros(dl - d0 + 1)
    buy_notional = 0.0; rets = []; zero = 0; unfilled = 0; skipped = 0; tried = 0
    hb = cost / 2
    for d in range(d0, dl + 1):
        if ev[d]:
            cash += ev[d]
        if pos:
            pos = [p for p in pos if p[3] > d]
        v = 0.0
        for j, e, i1, i2, n, n1, p in pos:
            if d < e: v += n * p
            elif d < i1: v += n * CF[d, j]
            else: v += (n - n1) * CF[d, j]
        equity = cash + v
        eq[d - d0] = equity; inv[d - d0] = v
        free = SLOTS - len(pos)
        if free > 0 and d in days:
            idx, rec = days[d][pool]
            fill, e, p0, i1a, r1a, i2a, r2a = D.legs(rec, en, ex, d, idx)
            held = {p[0] for p in pos}
            budget = equity / SLOTS
            perm = np.random.default_rng([seed, d]).permutation(len(idx))
            for k in perm:
                if free == 0:
                    break
                j = int(idx[k])
                if j in held:
                    continue
                n = int(budget // C[d, j])
                if n < 1:
                    zero += 1; continue
                tried += 1
                if not fill[k]:
                    if en == "E2":
                        unfilled += 1; free -= 1                 # 주문은 냈고 안 됐다 — 그 자리는 오늘 빈다
                    else:
                        skipped += 1
                    continue
                p = float(p0[k]); unit = p * (1 + hb)
                if n * unit > cash:
                    n = int(cash // unit)
                    if n < 1:
                        break
                i1 = int(i1a[k]); i2 = int(i2a[k]); r1 = float(r1a[k]); r2 = float(r2a[k])
                n1 = n // 2 if ex in ("XT5", "XT7") else 0          # [고침 1] 같은 날 익절+추적 손절이어도 절반은 익절가에 판다
                cash -= n * unit
                s1 = n1 * p * r1 * (1 - hb); s2 = (n - n1) * p * r2 * (1 - hb)
                if n1: ev[i1] += s1
                ev[i2] += s2
                pos.append([j, int(e), i1, i2, n, n1, p]); held.add(j)
                buy_notional += n * p; rets.append((s1 + s2) / (n * unit) - 1)
                free -= 1
    dates = D.dates[d0:dl + 1]
    years = len(eq) / 252
    cagr = (eq[-1] / cap) ** (1 / years) - 1
    mdd = float((eq / np.maximum.accumulate(eq) - 1).min())
    s = pd.Series(eq, index=[x[:6] for x in dates]).groupby(level=0).last()
    ml = np.log(s / s.shift(1).fillna(cap))
    rets = np.array(rets) if rets else np.array([np.nan])
    return dict(cagr=cagr * 100, mdd=mdd * 100, turn=buy_notional / eq.mean() / years, expo=float((inv / eq).mean() * 100), ntr=len(rets) / years,
                win=float((rets > 0).mean() * 100), mwin=float((ml > 0).mean() * 100), avg_tr=float(np.nanmean(rets) * 100), zero=zero / years, unfilled=unfilled / max(tried, 1) * 100,
                skipped=skipped / max(tried, 1) * 100, ml=ml)


def run_grid(D, days, cap, cost, seeds, pool="os", tag="", slots=SLOTS):
    t0 = time.time(); rows = []; ML = {}
    for en in ENTRIES:
        for ex in EXITS:
            rs = [simulate(D, days, en, ex, cap, s, cost, pool, slots) for s in range(seeds)]
            ml = pd.concat([r["ml"] for r in rs], axis=1).mean(axis=1); ML[(en, ex)] = ml
            row = dict(진입=en, 출구=ex)
            for k in ("cagr", "mdd", "turn", "expo", "ntr", "win", "mwin", "avg_tr", "zero", "unfilled", "skipped"):
                a = np.array([r[k] for r in rs]); row[k] = float(np.median(a))
                if k in ("cagr", "mdd"):
                    row[k + "_p10"] = float(np.percentile(a, 10)); row[k + "_p90"] = float(np.percentile(a, 90))
            row["ann_log"] = float(ml.mean() * 12 * 100)
            rows.append(row)
        print(f"  {tag} {en} 끝 · {time.time()-t0:.0f}s", flush=True)
    return pd.DataFrame(rows), ML


def qblock(months):
    q = np.array([m[:4] + "Q" + str((int(m[4:6]) - 1) // 3 + 1) for m in months])
    uq = np.unique(q); return q, uq


def diff_stats(ML, k=2000, seed=7):
    """기준 대비 연환산 로그수익 차(%p) · 분기 블록 CI · 앞/뒤 · '후보 중 최고'의 95% 선."""
    base = ML[BASE]; months = np.array(base.index)
    q, uq = qblock(months)
    cand = [c for c in ML if c != BASE and c[0] != "E0"]
    allc = [c for c in ML if c != BASE]
    Dm = np.column_stack([(ML[c] - base).values for c in allc])
    rng = np.random.default_rng(seed)
    gi = {u: np.where(q == u)[0] for u in uq}
    means = np.zeros((k, Dm.shape[1])); cent = Dm - Dm.mean(axis=0)
    ci_cand = [allc.index(c) for c in cand]; mx = np.zeros(k)
    for b in range(k):
        ix = np.concatenate([gi[u] for u in rng.choice(uq, len(uq))])
        means[b] = Dm[ix].mean(axis=0) * 1200
        mx[b] = (cent[ix].mean(axis=0) * 1200)[ci_cand].max()
    out = {}
    front = months < tenyr.SPLIT[:6]
    for n_, c in enumerate(allc):
        out[c] = dict(diff=float(Dm[:, n_].mean() * 1200), lo=float(np.percentile(means[:, n_], 2.5)), hi=float(np.percentile(means[:, n_], 97.5)),
                      front=float(Dm[front, n_].mean() * 1200), back=float(Dm[~front, n_].mean() * 1200))
    return out, float(np.percentile(mx, 95)), len(months), len(uq)


def main():
    tenyr.reset_rng()
    D = Data()
    meta = dict(cost=COST, slots=SLOTS, seeds=SEEDS, 날수=D.N, 종목=len(D.P.tick))
    rep = repro_check(D); meta["재현확인"] = rep
    print("재현 확인:", json.dumps(rep, ensure_ascii=False), flush=True)
    days = build(D)
    meta["신호일_매일"] = len(days); meta["과매도_중앙"] = float(np.median([len(days[i]["os"][0]) for i in days]))
    meta["기간"] = [D.dates[min(days)], D.dates[max(days)]]
    tenyr.reset_rng()
    T, ng = trade_table(D, days); meta["격자_신호일"] = ng
    print(T.round(2).to_string(), flush=True)
    # 코스피 참고
    ks = D.P.ks.reindex(D.dates).ffill().values[min(days):max(days) + 1]
    meta["코스피_연환산"] = float(((ks[-1] / ks[0]) ** (252 / len(ks)) - 1) * 100); meta["코스피_MDD"] = float((ks / np.maximum.accumulate(ks) - 1).min() * 100)

    res = {}
    for cap in CAPS:
        A, ML = run_grid(D, days, cap, COST, SEEDS, tag=f"{cap//10000}만")
        st, line, nm, nq = diff_stats(ML)
        for c, v in st.items():
            m = (A.진입 == c[0]) & (A.출구 == c[1])
            for k_, x in v.items():
                A.loc[m, k_] = x
        A["calmar"] = A.cagr / A.mdd.abs()
        A.to_csv(OUT / f"account_{cap//10000}.csv", index=False, encoding="utf-8-sig")
        pd.DataFrame({f"{a}_{b}": s for (a, b), s in ML.items()}).to_csv(OUT / f"monthly_log_{cap//10000}.csv", encoding="utf-8-sig")
        res[cap] = (A, line); meta[f"최고선_{cap//10000}"] = line; meta["달수"] = nm; meta["분기수"] = nq
        print(f"\n== 계좌 {cap//10000}만원 · '후보 중 최고' 95% 선 {line:+.2f}%p\n", A.round(2).to_string(), flush=True)

    sens = {}
    for cs in COSTS_SENS:
        A, ML = run_grid(D, days, CAPS[0], cs, SEEDS, tag=f"비용{cs*100:.2f}")
        st, line, _, _ = diff_stats(ML)
        for c, v in st.items():
            m = (A.진입 == c[0]) & (A.출구 == c[1]); A.loc[m, "diff"] = v["diff"]; A.loc[m, "lo"] = v["lo"]; A.loc[m, "hi"] = v["hi"]
        A.to_csv(OUT / f"account_300_cost{int(cs*10000)}.csv", index=False, encoding="utf-8-sig"); sens[cs] = A
        print(f"\n== 비용 {cs*100:.2f}%\n", A[["진입", "출구", "cagr", "mdd", "diff", "lo", "hi"]].round(2).to_string(), flush=True)

    Actl, MLc = run_grid(D, days, CAPS[0], COST, SEEDS_CTRL, pool="rnd", tag="무작위")
    stc, linec, _, _ = diff_stats(MLc)
    for c, v in stc.items():
        m = (Actl.진입 == c[0]) & (Actl.출구 == c[1]); Actl.loc[m, "diff"] = v["diff"]; Actl.loc[m, "lo"] = v["lo"]; Actl.loc[m, "hi"] = v["hi"]
    Actl.to_csv(OUT / "account_300_random_pool.csv", index=False, encoding="utf-8-sig")
    print("\n== 무작위 대조(유효 종목에서 무작위)\n", Actl[["진입", "출구", "cagr", "mdd", "diff", "lo", "hi"]].round(2).to_string(), flush=True)

    # [사후 추가 · 참고 — 첫 실행을 본 뒤 넣음 · 조건 아님] 자리 10개(600만원): 자리 수가 결과를 얼마나 좌우하는지
    A10, ML10 = run_grid(D, days, CAPS[1], COST, SEEDS, tag="자리10", slots=10)
    st10, line10, _, _ = diff_stats(ML10)
    for c, v in st10.items():
        m = (A10.진입 == c[0]) & (A10.출구 == c[1]); A10.loc[m, "diff"] = v["diff"]; A10.loc[m, "lo"] = v["lo"]; A10.loc[m, "hi"] = v["hi"]
    A10["calmar"] = A10.cagr / A10.mdd.abs()
    A10.to_csv(OUT / "account_600_slots10.csv", index=False, encoding="utf-8-sig"); meta["최고선_자리10"] = line10
    print("\n== 자리 10개 · 600만원(사후 추가 · 참고)\n", A10[["진입", "출구", "cagr", "mdd", "calmar", "turn", "win", "mwin", "zero", "diff", "lo", "hi"]].round(2).to_string(), flush=True)

    # 조건 판정
    A3, line3 = res[CAPS[0]]; A6, _ = res[CAPS[1]]
    b3 = A3[(A3.진입 == BASE[0]) & (A3.출구 == BASE[1])].iloc[0]
    rows = []
    for _, r in A3.iterrows():
        c = (r.진입, r.출구)
        if c == BASE:
            continue
        r6 = A6[(A6.진입 == c[0]) & (A6.출구 == c[1])].iloc[0]
        s5 = [float(sens[cs][(sens[cs].진입 == c[0]) & (sens[cs].출구 == c[1])]["diff"].iloc[0]) for cs in COSTS_SENS]
        c1 = (r.lo > 0) and (r6.lo > 0); c2 = r["diff"] > line3; c3 = (r.front > 0) and (r.back > 0); c4 = r.calmar > b3.calmar; c5 = all(x > 0 for x in s5)
        rows.append(dict(진입=c[0], 출구=c[1], 참고열=(c[0] == "E0"), diff=r["diff"], lo=r.lo, hi=r.hi, lo600=r6.lo, front=r.front, back=r.back, calmar=r.calmar,
                         diff_cost50=s5[0], diff_cost100=s5[1], c1=c1, c2=c2, c3=c3, c4=c4, c5=c5, 통과수=int(c1) + int(c2) + int(c3) + int(c4) + int(c5),
                         추천=(c1 and c2 and c3 and c4 and c5 and c[0] != "E0")))
    J = pd.DataFrame(rows).sort_values("diff", ascending=False); J.to_csv(OUT / "judge.csv", index=False, encoding="utf-8-sig")
    print(f"\n== 조건 판정(기준 calmar {b3.calmar:.3f} · 최고선 {line3:+.2f})\n", J.round(2).to_string(), flush=True)
    meta["기준_calmar"] = float(b3.calmar); meta["추천수"] = int(J.추천.sum()); meta["무작위대조_최고선"] = linec
    json.dump(meta, open(OUT / "meta.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("끝", flush=True)


if __name__ == "__main__":
    main()
