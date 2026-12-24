# -*- coding: utf-8 -*-
"""ls_t1 공식 종가 병기 스크립트(research/verdict_ls_t1_official_close_20261224.py) 규칙 시험 (꾸민 자료 — DB 불필요, 파일 안 씀)

고정하는 규칙 (research/DRAFT_official_close_ls_t1_lv_e_20261224.md 1부 + 덧붙임 — D90·D91·D93):
  1. 주식수 근거: 가격 배수와 주식수 하루 배수(뒷날 ÷ 앞날)가 10% 안으로 맞아야 한다 · 창은 사는 날 −20 ~ 파는 날 +30(자른 끝까지).
  2. 공시 근거: 사는 날 120달력일 전 ~ 파는 날(양끝 포함).
  3. 칸 가르기: 빈 칸 · 다시 안 받아진 행 · 12% 이하는 공식 · 주식수 → 공시 → 수동 대조 순 · 확인 안 되면 이어짐/튐.
     유상증자(주식수만 늘고 두 종가 비율은 그대로)는 걸리지 않는다.
  4. 상한 32% 로 빠진 칸과 '창 안 등락을 잴 수 없어 빠진 칸'을 따로 센다.
  5. 공식 = DB 이면: 0-diff 일치 · 전부 '공식' · --show 의 두 종가 줄이 같다.
  6. --show 관문(D91 ③): 판정 대상에 '근거 없는 이어짐' 칸이 있으면 값을 내지 않고 종료 4. 수동 대조(D93)에 넣으면 값이 나오고 DB 줄과 같다.
  7. --show 없이는 값 줄이 없다(개수만).
  8. 주식수가 같이 바뀐 분할 → '조정 확인-주식수' · 공시만 있는 조정 → '조정 확인-공시' — 둘 다 DB 수익이라 공식 줄 = DB 줄.
  9. --drop: 주간 앵커가 아닌 날 · 창이 안 닫힌 날은 '계산 대상 없음' · 닫힌 주간 앵커는 그 하루를 뺀 묶음(닫힌 앵커 수 −1)을 날짜마다 따로.
 10. 표본은 두 종가에서 같다(공식 종가가 빈 칸이어도 종목이 빠지지 않는다 — 그 칸은 DB 수익).
실행: python tests/test_ls_t1_official_close.py
"""
import importlib.util, re, sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "research"))
if "verdict_ls_t1_official_close_20261224" in sys.modules:           # (임시 실행기가 먼저 올려 둔 경우)
    M = sys.modules["verdict_ls_t1_official_close_20261224"]
else:
    spec = importlib.util.spec_from_file_location("verdict_ls_t1_official_close_20261224", ROOT / "research" / "verdict_ls_t1_official_close_20261224.py")
    M = importlib.util.module_from_spec(spec); spec.loader.exec_module(M)
import large_verdict as LV
import verdict_v32a_official_close_20261220 as O
L = LV.L
L.BOOT = min(L.BOOT, 300)          # 시험에서는 부트스트랩 횟수를 줄인다(두 종가에 같은 횟수 — 비교에는 무관)

PASS = 0
def check(n, c, info=""):
    global PASS
    assert c, f"FAIL: {n} {info}"
    PASS += 1
    print(f"  ok  {n}" + (f"  [{info}]" if info else ""))

# ── 1·2 순수 함수 ────────────────────────────────────────────────────────
sh = np.array([100.0] * 30 + [200.0] * 30)                       # 30번째 날에 주식수 두 배
check("주식수 두 배 + 가격 배수 2 → 맞음", M.share_match(sh, 25, 35, 2.0, 60))
check("주식수 두 배 + 가격 배수 2.19 → 맞음(10% 안)", M.share_match(sh, 25, 35, 2.19, 60))
check("주식수 두 배 + 가격 배수 2.3 → 안 맞음", not M.share_match(sh, 25, 35, 2.3, 60))
check("주식수 두 배 + 가격 배수 0.5(방향 반대) → 안 맞음", not M.share_match(sh, 25, 35, 0.5, 60))
check("주식수가 바뀐 날이 사는 날 21거래일 전 → 창 밖", not M.share_match(sh, 51, 55, 2.0, 60))
check("주식수가 바뀐 날이 사는 날 20거래일 전(e−20·e−19 쌍) → 창 안", not M.share_match(sh, 50, 55, 2.0, 60) and M.share_match(sh, 49, 55, 2.0, 60))
check("주식수가 바뀐 날이 파는 날 30거래일 뒤 → 창 안 · 31일 뒤 → 창 밖", M.share_match(sh, -5 + 5, 0, 2.0, 60) and not M.share_match(np.array([100.0] * 32 + [200.0] * 28), 0, 1, 2.0, 60))
check("자른 끝(n) 뒤의 변화는 못 본다", not M.share_match(sh, 20, 25, 2.0, 30))
check("공시: 사는 날 120일 전 당일 → 맞음 · 121일 전 → 아님", M.event_match(["20260409"], "20260807", "20261101") and not M.event_match(["20260408"], "20260807", "20261101"))
check("공시: 파는 날 당일 → 맞음 · 다음 날 → 아님", M.event_match(["20261101"], "20260807", "20261101") and not M.event_match(["20261102"], "20260807", "20261101"))
check("수동 대조: 사는 날 < 그 날 ≤ 파는 날", M.manual_match("20260825", "20260807", "20261101") and not M.manual_match("20260825", "20260825", "20261101")
      and M.manual_match("20260825", "20260807", "20260825") and not M.manual_match(None, "20260807", "20261101"))
check("한화(000880)는 수동 대조 목록에 있다(D93)", M.MANUAL_ADJ.get("000880", ("",))[0] == "20260825")

# ── 3 칸 가르기 ──────────────────────────────────────────────────────────
ND = 60
DT = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-08-03", periods=ND)]
def cell(ratio_before=1.0, k=30, shares=None, ev=(), blank=None, stale_at=None, spike=None, manual=None, e=20, x=40):
    """한 종목. 공식 = 100 고정, DB = 공식 × (k 전에는 ratio_before, 뒤에는 1). spike=(날, 배수) 는 그 하루만 DB 를 튀게."""
    o = np.full((ND, 1), 100.0); c = o.copy(); c[:k, 0] *= ratio_before
    if spike: c[spike[0], 0] *= spike[1]
    st = np.zeros((ND, 1), bool)
    if blank is not None: o[blank, 0] = np.nan
    if stale_at is not None: o[stale_at, 0] = np.nan; st[stale_at, 0] = True
    s = np.full((ND, 1), 1000.0) if shares is None else np.array(shares, float).reshape(ND, 1)
    return M.classify_cell(c, o, st, s, ev, DT, e, x, 0, O.jump_kind, manual_day=manual)
check("두 종가가 같다 → 공식", cell() == "공식")
check("비율 11.9% → 공식 · 12.1% → 걸림", cell(1 / 1.119) == "공식" and cell(1 / 1.121) != "공식")
check("사는 날 공식 종가 없음 → 빈 칸", cell(blank=20) == "빈 칸")
check("파는 날 행이 다시 안 받아짐 → 다시 안 받아진 행", cell(stale_at=40) == "다시 안 받아진 행")
check("2 대 1 분할 + 주식수 두 배 → 조정 확인-주식수", cell(0.5, shares=[1000.0] * 30 + [2000.0] * 30) == "조정 확인-주식수")
check("분할인데 주식수 그대로 · 공시 있음 → 조정 확인-공시", cell(0.5, ev=["20260801"]) == "조정 확인-공시")
check("분할인데 근거 없음 → 확인 안 됨-이어짐", cell(0.5) == "확인 안 됨-이어짐")
check("근거 없음 + 수동 대조 날이 창 안 → 조정 확인-수동 대조", cell(0.5, manual=DT[30]) == "조정 확인-수동 대조")
check("수동 대조 날이 창 밖 → 그대로 이어짐", cell(0.5, manual=DT[45]) == "확인 안 됨-이어짐")
check("파는 날 하루만 튐 → 확인 안 됨-튐", cell(spike=(40, 1.2)) == "확인 안 됨-튐")
check("유상증자(주식수 +30% · 두 종가 비율 그대로) → 공식", cell(shares=[1000.0] * 30 + [1300.0] * 30) == "공식")
check("둘 다 조정 전(사는 날·파는 날 모두 k 앞) → 공식", cell(0.5, e=5, x=25) == "공식")

# ── 4 상한·잴 수 없는 칸 ─────────────────────────────────────────────────
w = pd.DataFrame({"A": [100.0, 101, 102, 103, 104], "B": [100.0, 150, 100, 100, 100], "C": [100.0, np.nan, np.nan, np.nan, 100], "D": [np.nan, 100, 100, 100, 100]}, index=list("abcde"))
f, n_over, n_nojump = M.window_split(w, w.pct_change(fill_method=None).abs(), 0, 4, 0.32)
check("상한 넘은 칸 1(B) · 등락을 잴 수 없는 칸 1(C) · 사는 날 종가 없는 D 는 어느 쪽도 아님", (n_over, n_nojump) == (1, 1) and f.notna().sum() == 1 and f.index[f.notna()][0] == "A")

# ── 5~10 꾸민 자료로 core() ──────────────────────────────────────────────
NDAY = 150
DATES = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-03-02", periods=NDAY)]
TKS = {"kospi": [f"K{i:02d}" for i in range(12)], "kosdaq": [f"Q{i:02d}" for i in range(12)]}
ALL = TKS["kospi"] + TKS["kosdaq"]
rng = np.random.default_rng(20261224)
ret = rng.normal(0.0005, 0.01, size=(NDAY, len(ALL)))
CLOSE = pd.DataFrame(1000.0 * np.exp(np.cumsum(ret, axis=0)), index=DATES, columns=ALL)
rows = []
for d in DATES:
    for mk, tks in TKS.items():
        for tk in tks:
            rows.append((d, mk, tk, float(rng.random())))
S = pd.DataFrame(rows, columns=["run_id", "market", "ticker", "score"])
DIDX = {d: i for i, d in enumerate(DATES)}
KEEP_D = L.dedupe_by_anchor(S, DIDX, set(), reg=None)
KEEP_W = LV.weekly_subset(KEEP_D, DIDX, DATES)
check("꾸민 자료: 일간 앵커 150 · 주간 앵커 30 · h60 닫힌 주간 앵커 8개 이상", len(KEEP_D) == NDAY and len(KEEP_W) == 30 and LV.closed_count(KEEP_W, DIDX, NDAY, 60) >= 8)

def run(off=None, sh=None, ev=None, stale=None, manual=None, **kw):
    off = CLOSE.copy() if off is None else off
    D = dict(close=CLOSE, off=off, stale=pd.DataFrame(False, index=DATES, columns=ALL) if stale is None else stale,
             sh=pd.DataFrame(1000.0, index=DATES, columns=ALL) if sh is None else sh, ev=ev or {}, s=S, keep_daily=KEEP_D, keep_weekly=KEEP_W,
             didx=DIDX, excl=set(), reg=None, base_cols=set(ALL) - {"Q11"}, L=L, LV=LV, kind_fn=O.jump_kind, after_asof=1, manual=manual or {})
    out = []
    code = M.core(D, DATES[-1], P=lambda *a: out.append(" ".join(str(z) for z in a)), **kw)
    return code, "\n".join(out)
VAL = ("전 유니버스", "두 종가 가운데 낮은 쪽", "=== 주간 앵커(정본) ===")
def pairs(txt, head="=== 주간 앵커(정본) ==="):
    """값 묶음에서 (h, 'DB 종가' 줄 뒤쪽, '공식 종가' 줄 뒤쪽) — 종가 이름 뒤의 글이 같으면 두 값이 같다."""
    blk = txt.split(head, 1)[1].split("\n===", 1)[0]
    got = {}
    for ln in blk.splitlines():
        m = re.match(r"\s+h(\d+) (DB 종가|공식 종가): (.*)", ln)
        if m: got.setdefault(m.group(1), {})[m.group(2)] = m.group(3)
    return got

code, out = run()
check("공식 = DB: 종료 0 · 0-diff 여섯 줄 모두 일치", code == 0 and out.count("요약이 일치") == 6 and "불일치" not in out)
check("  --show 없이는 값 줄이 없다 · 안내가 있다", not any(v in out for v in VAL) and "--show 없음" in out)
check("  h60 갈래는 전부 '공식' · 보충표 종목(Q11) 칸을 센다", re.search(r"h60: 창 닫힌 주간 앵커 \d+ · 칸 [\d,]+\(보충표 종목 [1-9]", out) and "조정 확인-주식수 0 · 조정 확인-공시 0 · 조정 확인-수동 대조 0 · 확인 안 됨-이어짐 0" in out)
code, out = run(show=True)
p = pairs(out)
check("공식 = DB + --show: 값이 나오고 h60 두 종가 줄이 같다", code == 0 and p["60"]["DB 종가"] == p["60"]["공식 종가"] and "→" in p["60"]["DB 종가"])
base60 = p["60"]["DB 종가"]
ncl0 = int(re.search(r"닫힌 앵커 (\d+)", base60).group(1))
check("  닫힌 앵커 수가 8 이상이라 '대기'가 아니다", ncl0 >= 8 and "대기" not in base60)

# 분할을 낀 종목: 공식 종가는 조정 전 값(= DB 의 두 배)으로 남아 있다
KSPLIT = 75
def split_off(tk="K03"):
    o = CLOSE.copy(); o.iloc[:KSPLIT, o.columns.get_loc(tk)] *= 2.0
    return o
code, out = run(off=split_off(), show=True)
n_cont = int(re.search(r"\[D91 ③\] h60 '근거 없는 이어짐' 칸: (\d+)건", out).group(1))
check("근거 없는 분할 + --show → 종료 4 · 값 줄 없음 · 건수는 나온다", code == 4 and n_cont >= 1 and not any(v in out for v in VAL) and "D91 ③" in out, f"이어짐 {n_cont}건")
code, out = run(off=split_off())
check("  --show 없이는 종료 0(개수만)", code == 0 and not any(v in out for v in VAL))
code, out = run(off=split_off(), show=True, manual={"K03": (DATES[KSPLIT], "시험")})
p = pairs(out)
check("수동 대조에 넣으면 값이 나오고(종료 0) 공식 줄 = DB 줄 = 처음 값", code == 0 and p["60"]["공식 종가"] == p["60"]["DB 종가"] == base60 and "조정 확인-수동 대조 0" not in out.split("h60:")[1].split("\n")[1])
shx = pd.DataFrame(1000.0, index=DATES, columns=ALL); shx.iloc[KSPLIT:, shx.columns.get_loc("K03")] = 2000.0
code, out = run(off=split_off(), sh=shx, show=True)
p = pairs(out)
check("주식수가 같이 두 배 → 조정 확인-주식수 · 이어짐 0 · 공식 줄 = DB 줄", code == 0 and "h60 '근거 없는 이어짐' 칸: 0건" in out and p["60"]["공식 종가"] == base60
      and not re.search(r"조정 확인-주식수 0 ", out.split("h60:")[1].split("\n")[1]))
code, out = run(off=split_off(), ev={"K03": [DATES[KSPLIT - 5]]}, show=True)
p = pairs(out)
check("공시만 있는 조정 → 이어짐 0 · 공식 줄 = DB 줄(사는 날이 공시 120일 창을 벗어난 칸이 없을 때)", code == 0 and "h60 '근거 없는 이어짐' 칸: 0건" in out and p["60"]["공식 종가"] == base60)

# 애프터마켓 수준의 차이: 공식 종가가 DB 와 1% 쯤 다르면 공식 줄이 DB 줄과 달라진다(표본은 같다)
noisy = CLOSE * (1 + rng.normal(0, 0.01, size=CLOSE.shape))
code, out = run(off=noisy, show=True)
p = pairs(out)
n_db = re.findall(r"n=(\d+)", p["60"]["DB 종가"]); n_of = re.findall(r"n=(\d+)", p["60"]["공식 종가"])
check("공식 종가가 조금 다르면 값은 달라지고 계산분 n 은 같다", code == 0 and p["60"]["DB 종가"] == base60 and p["60"]["공식 종가"] != base60 and n_db == n_of)
blank = CLOSE.copy(); blank["K05"] = np.nan
code, out = run(off=blank, show=True)
p = pairs(out)
check("공식 종가가 통째로 빈 종목 → 빈 칸으로 세고 DB 수익 · 표본 그대로(공식 줄 = DB 줄)", code == 0 and p["60"]["공식 종가"] == base60 and not re.search(r"· 빈 칸 0 ·", out.split("h60:")[1].split("\n")[1]))

# 9 --drop
wk = sorted(KEEP_W, key=lambda r: DIDX[r])
d_closed, d_open = wk[0], wk[-1]
d_notwk = next(d for d in DATES if d not in KEEP_W)
code, out = run(show=True, drops={d_closed, d_open, d_notwk})
check("--drop: 주간 앵커가 아닌 날 → 계산 대상 없음", f"[결손일] {d_notwk}: 주간 앵커가 아니다" in out and f"결손일 {d_notwk} 를 뺀 값" not in out)
check("--drop: 창이 안 닫힌 주간 앵커 → 계산 대상 없음(h60·h120)", out.count(f"[결손일] {d_open} h") == 2 and out.count("아직 안 닫혔다") >= 2 and f"결손일 {d_open} 를 뺀 값" not in out)
head = f"=== 감도 — 결손일 {d_closed} 를 뺀 값(주간 앵커를 고른 뒤에 뺌 · 라벨에 쓰지 않음) ==="
check("--drop: 닫힌 주간 앵커 → 그 하루를 뺀 묶음이 h 마다 따로 나온다", out.count(head) == 2)
pd_ = pairs(out, head)
ncl1 = int(re.search(r"닫힌 앵커 (\d+)", pd_["60"]["DB 종가"]).group(1))
check("  뺀 묶음의 닫힌 앵커 수 = 정본 − 1 · 값이 정본과 다르다", ncl1 == ncl0 - 1 and pd_["60"]["DB 종가"] != base60, f"{ncl0} → {ncl1}")
code, out = run(drops={d_closed, d_open, d_notwk})
check("--drop + --show 없음 → 계획만 찍고 값 묶음 없음", code == 0 and "[결손일]" in out and "=== 감도" not in out and not any(v in out for v in VAL))
plan = M.drop_plan({"20261118", "20261123"}, {"20261123"}, {"20261123": 10}, 20, L)
check("drop_plan: 11/18(주간 앵커 아님) 한 줄 · 11/23(창 안 닫힘) h60·h120 두 줄 — 모두 '계산 대상 없음'", len(plan) == 3 and all(w_ and "계산 대상 없음" in w_ for _, _, w_ in plan))

# 12 값 관문(순수 함수)
check("show_gate: --show 없음 → 안 냄(0) · 이어짐 1건 → 안 냄(4) · 0건 → 냄", M.show_gate(False, 0)[:2] == (False, 0) and M.show_gate(True, 1)[:2] == (False, 4) and M.show_gate(True, 0)[:2] == (True, 0))

print(f"\n✅ test_ls_t1_official_close 통과 ({PASS}개)")
