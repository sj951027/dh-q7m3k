# -*- coding: utf-8 -*-
"""'이만큼 빠졌던 때 과거엔 어땠나' — 표시 전용 (2026-10-20 밤 초안, 임시 폴더)

지수 20거래일 수익(R20)을 여섯 칸으로 나누고(A~D 를 깊이로 두 번 더 쪼갬), 칸마다 **40일이 끝난 과거 날들**의
전 종목 바구니 수익(다음날 종가 매수 → 40거래일 뒤 종가)을 모아 숫자만 보여 준다. 규칙·신호 아님. 과거형으로만 쓴다.

칸(문턱 ±5·±10 은 A~D 와 같은 관례값 — 결과를 보고 고른 것이 아님):
  A2 ≤ −10%  "3년 중 가장 많이 빠진 축"   A1 (−10, −5]  "크게 빠진 편"
  B  (−5, 0]  "보통 수준의 약세"            C  (0, +5]    "보통 수준의 강세"
  D1 (+5, +10] "많이 오른 편"               D2 > +10%     "3년 중 가장 많이 오른 축"
'사건' = 같은 칸의 날을 시간순으로 보며 직전 사건과 40거래일 이상 떨어진 날만 센 것(독립을 보장하진 않음).
'더 빠진 뒤 올랐음' = 사건의 신호일 종가 대비 20거래일 안에 지수가 5% 더 내려갔는데 40일 뒤 바구니는 플러스.
"""
import math

import numpy as np
import pandas as pd

CELLS6 = (("A2", -10.0, "가장 많이 빠진 축"), ("A1", -5.0, "크게 빠진 편"), ("B", 0.0, "보통 수준의 약세"),
          ("C", 5.0, "보통 수준의 강세"), ("D1", 10.0, "많이 오른 편"), ("D2", math.inf, "가장 많이 오른 축"))   # [2026-10-23] 10년 기준으로 바뀌며 "3년 중" 제거
LABEL6 = {k: lab for k, _, lab in CELLS6}
NAMES = {"kospi": "코스피", "kosdaq": "코스닥"}
MIN_EVENTS = 5       # 이보다 적으면 '표본 부족'
HOLD = 40
FURTHER_DROP = -0.05  # 신호일 종가 대비 20일 안 −5%
FURTHER_WIN = 20


def cell6(r20_pct):
    """R20(%) → 'A2'…'D2'. NaN/None → None. 경계는 아래 칸(−10 은 A2, −5 는 A1, 0 은 B, +5 는 C, +10 은 D1)."""
    try:
        x = float(r20_pct)
    except (TypeError, ValueError):
        return None
    if x != x:
        return None
    for k, hi, _ in CELLS6:
        if x <= hi:
            return k
    return "D2"


def stats(dates, r20_pct, basket_r40, idx_close):
    """dates: 거래일 목록 · r20_pct: Series(date→R20 %) · basket_r40: Series(date→신호일 기준 40일 바구니 수익 %, 미완결 NaN)
    · idx_close: Series(date→지수 종가). 반환 {cell: {n_days, n_events, mean, events_pos, events_n, further_then_up, further_n, worst_event}}.
    40일이 끝난 날만 쓴다(미완결 제외). 순수 함수."""
    dates = [str(d) for d in dates]
    r20 = pd.Series(r20_pct).reindex(dates).astype(float)
    b40 = pd.Series(basket_r40).reindex(dates).astype(float)
    ic = pd.Series(idx_close).reindex(dates).astype(float).to_numpy()
    cells = [cell6(v) for v in r20]
    out = {}
    N = len(dates)
    groups = [(k, (k,)) for k, _, _ in CELLS6] + [("A", ("A2", "A1")), ("D", ("D1", "D2"))]   # 부모 칸 A(≤−5%)·D(>+5%)도 함께
    for k, members in groups:
        days = [i for i in range(N) if cells[i] in members and b40.iloc[i] == b40.iloc[i]]
        if not days:
            continue
        ev, last = [], -10 ** 9
        for i in days:
            if i - last >= HOLD:
                ev.append(i); last = i
        rets_all = b40.iloc[days].to_numpy()
        ev_rets = b40.iloc[ev].to_numpy()
        further, further_up = 0, 0
        for i in ev:
            seg = ic[i + 1:i + 1 + FURTHER_WIN]
            if len(seg) and ic[i] == ic[i] and np.nanmin(seg) / ic[i] - 1 <= FURTHER_DROP:
                further += 1
                if b40.iloc[i] > 0:
                    further_up += 1
        out[k] = dict(n_days=int(len(days)), n_events=int(len(ev)),
                      mean=float(np.nanmean(ev_rets)) if len(ev_rets) else None,    # [검토 P2-2] 문장의 "N번 → 평균"과 같은 모수(사건 평균)
                      mean_days=float(np.nanmean(rets_all)),                          # 참고: 겹치는 전 날짜 평균
                      events_pos=int((ev_rets > 0).sum()), events_n=int(len(ev_rets)),
                      further_n=int(further), further_then_up=int(further_up),
                      worst_event=float(np.nanmin(ev_rets)) if len(ev_rets) else None,
                      first=dates[days[0]], last=dates[days[-1]])
    return out


def _sign(x):
    return f"{x:+.0f}%" if abs(x) >= 0.95 else f"{x:+.1f}%"


PARENT = {"A2": "A", "A1": "A", "D1": "D", "D2": "D"}
PARENT_WHEN = {"A": "5% 넘게 빠졌던 때", "D": "5% 넘게 올랐던 때"}


def pick(stats_mkt, k):
    """칸 k 의 통계. 사건이 MIN_EVENTS 미만이면 부모 칸(A·D)으로 대체 — (통계, 쓴 칸) 반환."""
    st = (stats_mkt or {}).get(k)
    if st and st.get("events_n", 0) >= MIN_EVENTS:
        return st, k
    pk = PARENT.get(k)
    pst = (stats_mkt or {}).get(pk) if pk else None
    if pst and pst.get("events_n", 0) >= MIN_EVENTS:
        return pst, pk
    return st, k


def lines(mkt, r20_pct, st, years="3년", used=None, pos10=None):
    """한 시장의 짧은 줄 묶음(사용자 확정 형식 2026-11-26 D49 — 10/20 의 긴 세 줄은 텔레그램에서 꺾여 들쭉날쭉했다).
    한 줄이 꺾이지 않게 짧게, 줄 머리는 '· '. st = stats()[cell]. 표본 부족이면 세 줄. 숫자·뜻은 10/20 형식과 같다
    (평균 = '다음날 종가에 사서 40거래일 뒤', '더 떨어진' = 산 뒤 20일 안 지수 −5% — 모듈 머리말).
    [2026-11-27 사용자 승인] 11/26 형식의 셋째 줄("… 평균 +8% · 10번 다 플러스")이 휴대폰에서 여전히 꺾여 '평균'과 '몇 번 플러스'를
    두 줄로 나눴다. '단 N번은 더 떨어졌고 그중 M번만 플러스' → '더 떨어진 N번 중 M번만 플러스'(같은 뜻, 짧게).
    부모 칸으로 대체될 때의 범위 말은 따로 한 줄. 어림 폭(한글 2·그 밖 1)으로 34 를 넘지 않게 — 11/27 휴대폰에서 34 는 안 꺾였다.
    예)
    🧭 코스피 9.5/10 · -14.4%
    가장 많이 빠진 축 · 시장 전체 기준
    · 12년간 10번 → 40일 뒤 평균 +8%
    · 10번 다 플러스
    · 단 3번은 더 떨어진 뒤 올랐음
    """
    k = cell6(r20_pct)
    if k is None:
        return None
    nm = NAMES.get(mkt, mkt)
    score = ""
    try:
        if pos10 is not None and math.isfinite(float(pos10)):
            score = f"{float(pos10):.1f}/10 · "          # 0~10 자리 점수(10 = 3년 중 가장 많이 빠진 쪽) — 좋다/나쁘다가 아니라 위치
    except (TypeError, ValueError):
        score = ""
    head = [f"🧭 {nm} {score}{float(r20_pct):+.1f}%",
            f"{LABEL6[k]} · 시장 전체 기준"]                    # [사용자 결정 10/20] v30 아님을 분명히
    if not st:
        return head + ["· 과거 기록 아직 없음"]                  # 통계 자체가 없을 때(배선 전·계산 실패)
    if st.get("events_n", 0) < MIN_EVENTS:
        n = st.get("events_n", 0)
        return head + [f"· 비슷했던 때가 {years}간 {n}번뿐 → 표본 부족"]
    n, pos, mean = st["events_n"], st["events_pos"], st["mean"]
    out = list(head)
    if used in PARENT_WHEN:                                   # 부모 칸으로 대체된 경우만 범위를 말로 밝힌다(둘째 줄 라벨과 다르므로) — 따로 한 줄
        out.append(f"· {PARENT_WHEN[used]} 기준")
    out.append(f"· {years}간 {n}번 → 40일 뒤 평균 {_sign(mean)}")
    out.append(f"· {n}번 다 플러스" if pos == n else f"· {n}번 중 {pos}번 플러스")
    if pos / n < 0.5:                                         # 과반이 손해였을 때만(평균만 마이너스면 숫자가 말하게 둔다)
        out.append("· 과거엔 좋은 자리 아니었음")
    if st.get("further_n", 0):
        fu, fn = st["further_then_up"], st["further_n"]
        if fu == fn:
            out.append(f"· 단 {fn}번은 더 떨어진 뒤 올랐음")
        else:
            out.append(f"· 더 떨어진 {fn}번 중 {fu}번만 플러스")
    return out


# ── 🚦 '오늘 자리' (2026-12-07 D60 한 덩어리 → 2026-12-09 D62 시장별 두 덩어리 — 텔레그램에서 🧭 를 대신한다) ─────────────────────
# 칸별 '과매도 대리(20일 수익 하위 20%) − 같은 날 전 종목' 40일 초과(%p)와 월 블록 95% 구간. 11년 신호일 545.
# research/SIGNAL_BOARD_20261108.md §1 E1 의 **고정값**(매일 다시 계산하지 않는다) — 성적표 🚦 카드(docs/signal_board.js 의 E1)와
# 같은 숫자여야 한다(tests/test_buy_context.py E 가 두 곳을 대조). 표시 전용 — 점수·판정·게이트·모의 계좌에 들어가지 않는다.
SIGNAL_E1 = {"A2": (7.26, 2.67, 10.72), "A1": (1.88, 1.18, 2.53), "B": (0.34, -0.14, 0.81),
             "C": (-0.25, -0.65, 0.13), "D1": (-0.99, -1.57, -0.38), "D2": (-1.32, -2.20, -0.40)}
SIGNAL_ICON = {"A": "🟢", "D": "🔴", "": "⚪"}                                          # 그 시장의 20거래일 등락 ±5% (급락 뒤 / 급등 뒤 / 그 사이)
# [2026-12-09 D65 · GitHub 이슈 2] 코스피 첫 줄 끝의 행동 라벨 — signal_state 와 1:1(새 판단 규칙 아님). 그 자리의 표시이지
# 매수·매도 지시가 아니다. 코스닥 덩어리에는 붙이지 않는다(근거 SIGNAL_E1 이 코스피 등락 칸으로만 만든 값 — K07 · D62 ③).
SIGNAL_ACT = {"win": "진입 유리", "lose": "진입 주의", "na": "관망"}


def signal_state(cell):
    """칸 → 'win'(구간 하한 > 0 — 과매도가 시장보다 높았음) / 'lose'(상한 < 0) / 'na'(0 을 걸침). 모르는 칸 → None.
    성적표 🚦 카드의 bState 와 같은 규칙."""
    e = SIGNAL_E1.get(cell)
    if not e:
        return None
    return "win" if e[1] > 0 else ("lose" if e[2] < 0 else "na")


def signal_block(info_ad, stats_by_mkt=None):
    """🚦 시장별 두 덩어리 → 줄 목록(텔레그램용). [2026-12-09 사용자 승인 D62 · GitHub 이슈 1] 12/07 의 한 덩어리(D60)에서
    코스닥이 숫자만 남고 자리·기록이 사라져, 코스피·코스닥을 다시 따로 보여 준다(0~10 점수는 되살리지 않는다).
    [2026-12-09 밤 사용자 승인 D65 · GitHub 이슈 2] 문구만 바꿈(숫자·통계 정의 그대로): 상황 줄·판단 줄·코스닥 칸 이름 줄을 없애고
    코스피 첫 줄 끝에 행동 라벨(관망 / 진입 유리 / 진입 주의)을 붙였다. 과거 기록은 '두 달 뒤 시장 상승 67% (37/55)' 꼴.
    코스피 덩어리: 색(코스피 20거래일 ±5%)·등락·라벨 + 과매도 줄 + 코스피 칸의 과거 기록 (+ '진입 유리'일 때 경고 한 줄 — D35).
    코스닥 덩어리: 색(코스닥 자체 20거래일 ±5%)·등락 + **코스닥 칸의** 과거 기록 + '단, …' 두 줄. 라벨과 과매도 줄은 붙이지 않는다
      — 그 근거(SIGNAL_E1)는 코스피 등락 칸으로만 만든 값이다(K07 · D62 ③). 코스닥 자기 기록과 라벨이 어긋나는 칸도 있다.
    뜻: '두 달 뒤 시장 상승 67% (37/55)' = 그 칸의 과거 사건 55번 중, 다음 날 종가 매수 → 40거래일 뒤 바구니 수익이 플러스 37번.
        '단, 한 달 내 지수 5% 이상 빠지면 / 두 달 뒤 본전은 32%(6/19)뿐' = 그 사건 중 20거래일 안에 지수가 신호일 종가보다
        5% 이상 더 빠진 것이 19번, 그중 40거래일 뒤 플러스가 6번. '뿐'은 절반에 못 미칠 때만 붙는다(절반 이상이면
        '두 달 뒤 본전 60%(9/15)' — D68). 맨 아래 '(20거래일 전 대비)' 는 첫 줄 등락의 기준.
    info_ad = regime_ad.now() 꼴. stats_by_mkt = scoreboard.json 의 buy_context(없어도 된다 — 과거 기록 줄만 빠진다).
    코스피 값이 없거나 깨졌으면 [] (부르는 쪽이 종전 🧭 형식으로 물러난다).
    낱말: 과거 기록과 자리만 말한다. 첫 줄의 행동 라벨은 그 자리의 표시이고 매수·매도 지시가 아니다 —
      '사라/사세요/사지 마/파세요' 같은 직접 지시는 쓰지 않는다. 한 줄이 꺾이지 않게 어림 폭 34 이하(한글 2·그 밖 1).
    예)
    ⚪ 코스피 -2.1% · 관망
    · 과매도 효과 없음 (시장과 비슷)
    · 두 달 뒤 시장 상승 67% (37/55)

    ⚪ 코스닥 +2.8%
    · 두 달 뒤 시장 상승 63% (39/62)
    · 단, 한 달 내 지수 5% 이상 빠지면
      두 달 뒤 본전은 32%(6/19)뿐
    (20거래일 전 대비)
    """
    def _r(mkt):
        try:
            x = float(((info_ad or {}).get(mkt) or {}).get("r20_pct"))
        except (TypeError, ValueError, AttributeError):
            return None
        return x if math.isfinite(x) else None

    def _hist(mkt, k):
        """그 시장 칸의 과거 기록 → (통계 또는 None, 쓴 칸). 사건이 모자라면 None."""
        try:
            st, used = pick(((stats_by_mkt or {}).get(mkt) or {}), k)
        except Exception:
            return None, k
        if st and st.get("events_n", 0) >= MIN_EVENTS:
            return st, used
        return None, k

    def _plus(st):
        n, pos = int(st["events_n"]), int(st["events_pos"])
        return (pos == n), f"· 두 달 뒤 시장 상승 {round(100 * pos / n)}% ({pos}/{n})"

    def _further(st):
        """'산 뒤 한 달 안에 지수가 5% 더 빠진' 사건의 두 달 뒤 → 두 줄(없으면 [])."""
        fn, fu = int(st.get("further_n", 0) or 0), int(st.get("further_then_up", 0) or 0)
        if fn <= 0:
            return []
        if fu == fn:
            return ["· 단, 한 달 내 지수 5% 이상 빠져도", f"  두 달 뒤 전부({fu}/{fn}) 본전 회복"]
        pct = round(100 * fu / fn)
        # [2026-12-12 D68] '뿐'은 절반에 못 미칠 때만(2*fu < fn) — 60%·83% 에 '뿐'이 붙어 나쁜 숫자처럼 읽혔다(12/10 실제 전송 '60%(9/15)뿐').
        #   절반 이상이면 숫자만 적는다(좋다고도 나쁘다고도 하지 않는다). 0번이면 종전대로 '뿐' 없이.
        return ["· 단, 한 달 내 지수 5% 이상 빠지면",
                f"  두 달 뒤 본전은 {pct}%({fu}/{fn})뿐" if 0 < 2 * fu < fn else f"  두 달 뒤 본전 {pct}%({fu}/{fn})"]

    kp, kq = _r("kospi"), _r("kosdaq")
    k = cell6(kp) if kp is not None else None
    state = signal_state(k)
    if state is None:
        return []
    g = k[0] if k[0] in ("A", "D") else ""
    out = [f"{SIGNAL_ICON[g]} 코스피 {kp:+.1f}% · {SIGNAL_ACT[state]}"]
    exc = SIGNAL_E1[k][0]
    out.append("· 과매도 효과 없음 (시장과 비슷)" if state == "na" else f"· 과매도 초과수익 {exc:+.1f}%p")
    st, _ = _hist("kospi", k)
    all_plus = None
    if st:
        all_plus, line = _plus(st)
        out.append(line)
    if state == "win":                                           # 좋았던 자리도 '안 잃음'으로 읽히지 않게(D35)
        out.append("· 다음에도 그렇다는 보장은 없음" if all_plus else "· 그래도 손실인 때가 있었음")
    kc = cell6(kq) if kq is not None else None
    if kc:                                                       # 코스닥 덩어리 — 자기 등락·자기 기록만(라벨·과매도 줄 없음)
        gq = kc[0] if kc[0] in ("A", "D") else ""
        out += ["", f"{SIGNAL_ICON[gq]} 코스닥 {kq:+.1f}%"]
        rec = []
        try:                                                     # 코스닥 기록이 깨져 있어도 머리 줄과 코스피 덩어리는 나간다
            stq, usedq = _hist("kosdaq", kc)
            if stq:
                head = [f"· {PARENT_WHEN[usedq]} 기준"] if (usedq in PARENT_WHEN and usedq != kc) else []   # 부모 칸 기록을 썼을 때만
                rec = head + [_plus(stq)[1]]                     # 여기서 깨지면 기록 줄 전부 없음
                try:
                    rec += _further(stq)                         # 여기서 깨지면 '단, …' 두 줄만 없음
                except Exception:
                    pass
        except Exception:
            rec = []
        out += rec
    out.append("(20거래일 전 대비)")
    return out


def block(info_ad, stats_by_mkt, years="3년"):
    """두 시장 묶음 → 줄 목록(텔레그램용). info_ad = regime_ad.now() 꼴({'kospi': {'r20_pct': …}, …}). years = 자료 길이 말("3년").
    [2026-12-07] 텔레그램은 signal_block(🚦)을 먼저 쓰고, 그것이 비면 이 종전 형식(🧭)으로 물러난다."""
    out = []
    for mkt in ("kospi", "kosdaq"):
        v = (info_ad or {}).get(mkt)
        if not v or v.get("r20_pct") is None:
            continue
        k = cell6(v["r20_pct"])
        st, used = pick((stats_by_mkt or {}).get(mkt, {}), k) if k else (None, None)
        ls = lines(mkt, v["r20_pct"], st, years=years, used=used, pos10=v.get("pos10"))
        if ls:
            if out:
                out.append("")                                # 두 시장 사이 빈 줄(D49)
            out += ls
    return out
