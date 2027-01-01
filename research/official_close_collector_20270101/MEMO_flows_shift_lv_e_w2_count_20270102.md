# 수급표 종가 밀림이 lv_e 2차 판정 표본에 몇 칸 걸리나 — 개수만 (2027-01-02 · P36)

**가격·수익률·순위 상관·점수·판정 결과는 계산하거나 출력하거나 열지 않았다.** 판정 스크립트는 코드만 읽었고 실행하지 않았다.
점수 표에서는 (run, 시장, 종목, 모델 이름)만 읽었다. 종가는 밀렸는지 견주는 데만 메모리에서 썼다. 두 DB 는 읽기 전용, 네트워크 0건.

밀림 = `daily_flows.close` 의 그날 행에 **다음 거래일 종가**가 들어 있는 것.

> **사전 결정(사용자 · 2027-01-02 · 판정 값을 보기 전)**: 밀림에 걸린 칸만 공식 종가 대신 **DB 종가 수익으로 대체**한다 — D92 의 공식 종가 결측(빈 칸) 처리와 같다. 판정문 각주에 걸린 칸 수 · 종목(지금 3종목) · 미판별 칸 수 · 미확정(빈 칸) 수를 함께 적는다. 상한에만 든 칸과 미판별 칸은 대체하지 않고 건수만 적는다. 적용과 재집계는 1/4 판정 날 한 번에 한다.

## 결과 (12/30 까지의 자료)

판정 칸 = 종목 × 앵커. 공식 종가는 칸마다 두 날짜(사는 날 · 파는 날)에서 쓰인다. lv_e 와 짝 lv_b 는 개수가 같다.

| | 닫힌 앵커 | 판정 칸 | **밀림에 걸린 칸** | 비율 | 종목 | 앵커 | 상한 |
|---|---|---|---|---|---|---|---|
| h20 (주지표) | 19 | 4,820 | **7** | 0.15% | 3 | 7 | 9 |
| h10 (재현) | 29 | 5,661 | **11** | 0.19% | 3 | 11 | 15 |

- 밀린 날짜 구간: h20 은 2026-11-13 ~ 12-14, h10 은 2026-11-13 ~ 12-21.
- 수급표 칸(종목 × 날짜)으로는 판정에 쓰이는 13,944칸 중 **22칸(0.16%) · 3종목**. 11칸은 증인이 직접 확인했고, 11칸은 확인된 칸들 사이에 끼어 그 칸만으로는 가릴 수 없는 칸이다.
- 수급표 전체로는 11/04 이후 108,011칸 중 558칸(0.52%) · 27종목.
- 각주용 종목: 000490 · 090370 · 348370.
- 상한 = 밀림 구간 바로 바깥의 못 가린 칸과, 모양은 밀림인데 3번이 안 돼 안 센 칸까지 넣은 것.

### 확인하지 못한 칸
| | 둘 다 제 날짜로 봄 | 빈 칸 | 나머지(못 가림) |
|---|---|---|---|
| h20 | 4,457 | 122 | 232 |
| h10 | 5,465 | 46 | 135 |

- 빈 칸은 모두 12/30 행이다. 그날 받은 뒤 아직 다시 받아지지 않아 공식 종가로 치지 않는 행이다.
- '나머지'에 밀린 칸이 더 있을 수 있다. 상한에도 들어 있지 않다.

## 어떻게 셌나
9/14 부터 시세 DB 종가는 공식 종가가 아니라 증인이 될 수 없다. 대신 **KRX 의 PER × EPS · PBR × BPS**(`valuation_daily`)로 그날 공식 종가의 구간을 되짚었다.
- 수급표 종가가 그날 구간에는 안 맞고 다음 거래일 구간에는 맞으면 밀림의 증거다. 증거가 3번 넘게 나오고 그 사이에 반대 증거가 없을 때만 센다.
- KRX 값이 없는 칸은 시세 DB 의 그날 저가~고가를 보조 증인으로 썼다. 위의 22칸은 모두 KRX 증인이 있는 칸이다.

**판정 구간을 보기 전에 2026-07-06 ~ 09-10 에서 방법을 확인하고 고정했다**(그때는 DB 종가가 공식 종가다). 735칸 · 75종목을 찾았고, 수정주가 배수와 무관한 방법으로 다시 보니 진짜 69종목 · 오탐 1 · 모름 5 였다. DB 종가로 센 373칸 중 22칸(12종목)은 놓쳤다.

## 정정 — 어제 적은 '29종목 422칸(0.19%)'은 적게 센 숫자다
`README.md`·PR 본문·`check_flows_shift.py` 의 그 숫자(2026-04-28 ~ 09-11)는 시세 DB 종가와 바로 견준 것이라, 그 사이 분할·권리락으로 **DB 의 수정주가 기준이 달라진 종목을 놓쳤다.**
새 방법으로는 더 짧은 07-06 ~ 09-10 에만 735칸(126,235칸의 0.58%)이다. 지시대로 메모 1개만 더해, 그 파일들은 고치지 않았다.

## 판정 날 할 일
1. **1/4 배치 뒤 다시 센다.** 앵커가 더 닫히고 12/30 행이 채워져 위 개수가 바뀐다.
2. 걸린 칸에 맨 위의 **사전 결정**을 적용한다(2027-01-02 에 정함). 판정 본 스크립트에는 아직 넣지 않았다.
3. 병기 스크립트가 이 칸들을 이미 다른 까닭(조정 확인 등)으로 DB 수익 쪽에 두는지는 보지 않았다. 하루 상한 32% 로 표본에서 빠지는 칸도 가려내지 않았다 — 둘 다 수익률을 계산해야 알 수 있다. 그래서 위 숫자는 실제로 쓰이는 칸보다 많을 수 있다.

<details><summary>센 코드(개수만 출력 · 이 폴더에서 <code>--window</code> 를 붙여 실행)</summary>

```python
# 수급표 종가의 1거래일 밀림 — 개수만. 가격·수익률·점수는 출력하지 않는다(점수 열은 읽지도 않는다). 두 DB 모두 mode=ro.
import sqlite3, sys
import numpy as np, pandas as pd
ROOT = "../../../"      # 저장소들이 모인 폴더
sys.path.insert(0, ROOT + "dh-q7m3k"); sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8")
import leaderboard as lb                                  # 앵커 고르는 함수 셋만 쓴다(build_gates · dedupe_by_anchor · anchor)
o = sqlite3.connect(f"file:{ROOT}dh-q7m3k-data/ohlcv.db?mode=ro", uri=True)
h = sqlite3.connect(f"file:{ROOT}dh-q7m3k/history.db?mode=ro", uri=True)
A, W2 = "20260706", "20261104"                            # KRX PER·PBR 표가 시작하는 날 · 2차 창 시작
dates = [d for (d,) in o.execute("SELECT DISTINCT date FROM daily_ohlcv ORDER BY 1")]
D = [d for d in dates if d >= A]; pos = {d: i for i, d in enumerate(D)}
wide = lambda q: (lambda x: {c: x.pivot(index="ticker", columns="date", values=c).reindex(columns=D) for c in x.columns[2:]})(pd.read_sql(q, o))
F = wide(f"SELECT ticker, date, close f FROM daily_flows WHERE date>='{A}' AND close>0 AND substr(replace(replace(fetched_at,'-',''),'_',''),1,8)>date")["f"]
V = wide(f"SELECT ticker, date, per, eps, pbr, bps FROM valuation_daily WHERE date>='{A}'")
R = wide(f"SELECT ticker, date, low, high, close, volume FROM daily_ohlcv WHERE date>='{A}'")
T = F.index; n = len(D)
g = lambda m: m.reindex(T).to_numpy(float)
f = g(F)
# 증인 = KRX 의 PER×EPS · PBR×BPS 로 되짚은 그날 공식 종가의 구간(둘째 자리 반올림·버림 폭 0.0101)
lo, hi = np.full(f.shape, -np.inf), np.full(f.shape, np.inf)
for a, b in (("per", "eps"), ("pbr", "bps")):
    r, k = g(V[a]), g(V[b]); ok = (r > 0) & (k > 0)
    lo = np.where(ok, np.maximum(lo, (r - .0101) * k - 1.01), lo); hi = np.where(ok, np.minimum(hi, (r + .0101) * k + 1.01), hi)
has = np.isfinite(lo) & np.isfinite(hi) & (lo <= hi)
in0 = has & (f >= lo) & (f <= hi)
in1 = np.zeros_like(in0); in1[:, :-1] = has[:, 1:] & (f[:, :-1] >= lo[:, 1:]) & (f[:, :-1] <= hi[:, 1:])
both = np.isfinite(f) & has; both[:, :-1] &= has[:, 1:]; both[:, -1] = False
good_day = np.array([in0[both[:, j], j].mean() > .9 if both[:, j].sum() > 100 else False for j in range(n)])
# KRX 표가 없는 칸(또는 그 표가 제 날짜 것이 아닌 날)은 시세 DB 의 그날 저가~고가를 보조 증인으로 쓴다(장외까지 합친 넓은 범위라 '가릴 수 없음'이 많다)
main = has & good_day[None, :]
rl, rh = g(R["low"]), g(R["high"]); rok = (rl > 0) & (rh >= rl)
lo, hi = np.where(main, lo, np.where(rok, rl - 1.01, np.nan)), np.where(main, hi, np.where(rok, rh + 1.01, np.nan))
has = np.isfinite(lo) & np.isfinite(hi)
in0 = has & (f >= lo) & (f <= hi)
in1 = np.zeros_like(in0); in1[:, :-1] = has[:, 1:] & (f[:, :-1] >= lo[:, 1:]) & (f[:, :-1] <= hi[:, 1:])
can = np.isfinite(f) & has; can[:, :-1] &= has[:, 1:]; can[:, -1] = False
yes, no, odd = can & ~in0 & in1, can & in0 & ~in1, can & ~in0 & ~in1


def blocks(yes, no, odd):
    """밀림 구간: 증인이 '밀림'이라고 한 칸이 3번 넘게 나오고 그 사이에 '제 날짜'도 '둘 다 아님'도 없다. 구간 안의 가릴 수 없는 칸도 센다."""
    out = np.zeros_like(yes)
    for i in np.where(yes.sum(1) >= 3)[0]:
        run = []
        for j in range(n + 1):
            if j == n or no[i, j] or odd[i, j]:
                if len(run) >= 3: out[i, run[0]:run[-1] + 1] = True
                run = []
            elif yes[i, j]: run.append(j)
    return out & np.isfinite(f)


S = blocks(yes, no, odd)
pct = lambda a, b: f"{a:,}/{b:,} ({a / b:.2%})" if b else "0/0"
print(f"[증인] 쓸 수 있는 날 {int(good_day.sum())}/{n} · 못 쓰는 날 {[d for d, x in zip(D, good_day) if not x]}")
# ── 검증: 9/11 까지는 시세 DB 종가가 공식 종가다 ──
c = g(R["close"]); pre = np.array([d < "20260911" for d in D])[None, :]
tr = np.zeros_like(S); tr[:, :-1] = (abs(f[:, :-1] - c[:, 1:]) <= 1.01) & (abs(f[:, :-1] - c[:, :-1]) > 1.01)
for i in range(len(T)):                                   # 3칸 넘게 이어진 것만(check_flows_shift.py 와 같은 정의)
    j = 0
    while j < n:
        k = j
        while k < n and tr[i, k]: k += 1
        if k > j and k - j < 3: tr[i, j:k] = False
        j = max(k, j + 1)
P = pre & np.isfinite(f)
same = (abs(f[:, :] - c) <= 1.01)
# 배수와 무관한 확인: 구간 안에서 수급표 ÷ 다음날 DB 종가가 한 배수로 일정하고 ÷ 그날 DB 종가는 아니면 진짜 밀림
def spread(x):
    x = x[np.isfinite(x)]; return np.median(abs(x / np.median(x) - 1)) if len(x) > 2 else np.inf


real = fake = unsure = 0
for i in np.where((S & P).any(1))[0]:
    k = np.where(S[i] & P[i])[0]; a, b = spread(f[i, k] / c[i, k]), spread(f[i, k] / c[i, k + 1])
    real += b < .002 and a > 3 * max(b, 1e-9); fake += a < .002; unsure += not (b < .002 and a > 3 * max(b, 1e-9)) and not a < .002
miss = tr & ~S & P
print(f"[검증 {D[0]}~20260910] 이 방법 {int((S & P).sum())}칸·{int((S & P).any(1).sum())}종목(전체 {int(P.sum()):,}칸) | 종목별로 배수와 무관하게 다시 확인: 진짜 {real} · 오탐 {fake} · 모름 {unsure} | DB 종가로 센 밀림 {int((tr & P).sum())}칸 가운데 놓친 것 {int(miss.sum())}칸·{int(miss.any(1).sum())}종목")
if "--window" not in sys.argv: sys.exit()
# ── 판정 표본: 점수는 읽지 않고 (run, 종목)만 ──
LV = pd.read_sql(f"SELECT run_id, market, ticker, model_id FROM lowvol_scores WHERE model_id IN ('lv_e','lv_b') AND run_id>='{W2}'", h)
LV["ticker"] = LV.ticker.astype(str).str.zfill(6); LV["run_id"] = LV.run_id.astype(str)
part, dbl, didx = lb.build_gates(h, dates); excl = part | dbl
off0 = dates.index(D[0]); N = len(dates); row = {t: i for i, t in enumerate(T)}; priced = set(R["close"].index)
late = np.array([d >= W2 for d in D])[None, :]
al = np.isfinite(f) & late
print(f"[수급표 전체 {W2}~{D[-1]}] 밀린 칸 {pct(int((S & late).sum()), int(al.sum()))} · 종목 {int((S & late).any(1).sum())}/{int(al.any(1).sum())}")
uses, cells = set(), {}
for mid in ("lv_e", "lv_b"):
    s = LV[LV.model_id == mid]; keep = sorted(lb.dedupe_by_anchor(s, didx, excl, reg=W2))
    for hz in (20, 10):
        tot = hit = e_hit = x_hit = blind = 0; ts, run, where = set(), set(), []
        for rid, tk in s[s.run_id.isin(keep)][["run_id", "ticker"]].itertuples(index=False):
            e = lb.anchor(rid, didx) + lb.ENTRY_LAG; x = e + hz
            if x >= N or tk not in priced: continue
            tot += 1
            i = row.get(tk)
            if i is None: blind += 1; continue
            a, b = S[i, e - off0], S[i, x - off0]
            uses |= {(i, e - off0), (i, x - off0)}
            blind += not all(can[i, z] and (yes | no | S)[i, z] for z in (e - off0, x - off0))
            if a or b: hit += 1; e_hit += bool(a); x_hit += bool(b); ts.add(tk); run.add(rid); where += [D[j - off0] for j, z in ((e, a), (x, b)) if z]
        done = len([r for r in keep if lb.anchor(r, didx) + lb.ENTRY_LAG + hz < N])
        print(f"[{mid} h{hz}] 유효 앵커 {len(keep)} · 닫힌 앵커 {done} | 걸린 판정 칸 {pct(hit, tot)} · 종목 {len(ts)} · 앵커 {len(run)} | 사는 날 {e_hit} · 파는 날 {x_hit} | 밀린 날짜 {min(where, default='-')}~{max(where, default='-')} | 증인이 한쪽이라도 못 가린 칸 {pct(blind, tot)}")
        cells[(mid, hz)] = ts
U = np.zeros_like(S)
for i, j in uses: U[i, j] = True
j = np.where((S & U).any(0))[0]
print(f"[수급표 칸으로] 판정에 쓰이는 (종목×날짜) {int((U & np.isfinite(f)).sum()):,}칸 중 밀린 칸 {pct(int((S & U).sum()), int((U & np.isfinite(f)).sum()))} · 종목 {int((S & U).any(1).sum())} · 날짜 {D[j[0]] + '~' + D[j[-1]] if len(j) else '-'} · 그중 증인이 직접 확인 {int((yes & S & U).sum())} · 사이에 낀 칸 {int((~yes & S & U).sum())} · KRX 증인이 있는 칸 {int((main & S & U).sum())}")
print("[최소 요약] 종목코드:", " ".join(sorted({T[i] for i in np.where((S & U).any(1))[0]})) or "없음")
# ── 못 가린 칸 풀어 보기 + 상한 ──
amb = can & in0 & in1                                     # 두 날 모두와 맞아 그 칸만으로는 못 가림
near_no, near_yes = np.zeros((2,) + S.shape, bool), np.zeros((2,) + S.shape, bool)
for k, order in enumerate((range(n), range(n - 1, -1, -1))):       # 앞쪽·뒤쪽에서 가장 가까운 '가려진' 칸이 무엇인가
    st = np.zeros(len(T), int)
    for j in order:
        st = np.where(no[:, j], 1, np.where(yes[:, j], 2, np.where(odd[:, j], 3, st)))
        near_no[k][:, j], near_yes[k][:, j] = st == 1, st == 2
fin = np.isfinite(f); blank = ~fin
edge = fin & ~S & ~no & ~odd & ((near_yes[0] | near_yes[1]) & np.any(S, 1)[:, None])        # 밀림 구간 바로 바깥의 못 가린 칸
single = yes & ~S                                         # 밀림 모양이지만 3번이 안 돼 안 센 칸
clear = no | (fin & ~yes & ~odd & near_no[0] & near_no[1])                                  # 제 날짜이거나, 앞뒤로 가장 가까운 확인이 모두 제 날짜
for hz in (20, 10):
    s = LV[LV.model_id == "lv_e"]; keep = sorted(lb.dedupe_by_anchor(s, didx, excl, reg=W2)); c_ = dict.fromkeys(("밀림", "상한(가장자리·1~2번짜리까지)", "빈 칸(아직 다시 안 받은 행)", "둘 다 제 날짜로 봄", "나머지"), 0)
    for rid, tk in s[s.run_id.isin(keep)][["run_id", "ticker"]].itertuples(index=False):
        e = lb.anchor(rid, didx) + lb.ENTRY_LAG; x = e + hz
        if x >= N or tk not in priced: continue
        i = row.get(tk); z = [e - off0, x - off0]
        if i is None: c_["빈 칸(아직 다시 안 받은 행)"] += 1; continue
        if S[i, z].any(): c_["밀림"] += 1
        if (S | edge | single)[i, z].any(): c_["상한(가장자리·1~2번짜리까지)"] += 1
        elif blank[i, z].any(): c_["빈 칸(아직 다시 안 받은 행)"] += 1
        elif clear[i, z].all(): c_["둘 다 제 날짜로 봄"] += 1
        else: c_["나머지"] += 1
    print(f"[풀어 보기 h{hz}] " + " · ".join(f"{k} {v:,}" for k, v in c_.items()))
print("[빈 칸 날짜]", {D[j]: int((blank & U)[:, j].sum()) for j in np.where((blank & U).any(0))[0]})
```

</details>
