# -*- coding: utf-8 -*-
"""lv_e 공식 종가 병기 스크립트(research/verdict_lv_e_official_close_20261224.py) 규칙 시험 (꾸민 자료 — DB 불필요 · 실제 lv_e 값 안 씀 · 파일 안 씀)

고정하는 규칙 (D92 = D90·D91·D93 + 같은 표본 + 짝 차이도 두 종가 · D89):
  1. 정본 도구의 함수·상수를 글에서 꺼낸다 — 없어지거나 이름이 바뀌면 멈춘다.
  2. 공식 = DB 이면 두 종가 줄이 같다 · --show 없이는 값 줄이 없다 · 유효 앵커 40 미만이면 --show 여도 값 없음.
  3. 근거 없는 분할 + --show → 종료 4 · 주식수가 맞는 분할 → DB 수익(공식 줄 = DB 줄).
  4. --drop: 유효 앵커 아님 / 창 안 닫힘 → 계산 대상 없음 · 닫힘 → 날짜마다 따로 · --drop-set 은 한 묶음.
  5. 두 종가 표본 동일 · 다르면 멈춤 · 도구와 개수·값이 다르면 종료 3(값 없음).
  6. 라벨(VERDICT_RULES §2 — 보정은 분모 둘 다) · 낮은 쪽(한꺼번에 뺀 묶음 D89 까지 · 결손일을 하루씩 뺀 값은 참고만 — D99) · 승격 조건은 두 종가 모두 충족해야 충족.
  7. 갈래별로 쓰는 수익: 튐 → 공식 종가 그대로(D90) · 공시·수동 대조로 확인된 조정, 다시 안 받아진 행 → DB 수익(D91·D93·D77).
  8. 정해진 뺀 값(결손일 --drop · 회전율 90% 미만 run --drop-set)이 인자에 빠지면 --show 여도 값 없이 종료 2.
실행: python -X utf8 tests/test_lv_e_official_close.py
"""
import importlib.util, re, sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "research"))
spec = importlib.util.spec_from_file_location("verdict_lv_e_official_close_20261224", ROOT / "research" / "verdict_lv_e_official_close_20261224.py")
M = importlib.util.module_from_spec(spec); spec.loader.exec_module(M)
import leaderboard as L
import verdict_ls_t1_official_close_20261224 as LS

PASS = 0
def check(n, c, info=""):
    global PASS
    assert c, f"FAIL: {n} {info}"
    PASS += 1
    print(f"  ok  {n}" + (f"  [{info}]" if info else ""))

# ── 1 도구 글에서 함수 꺼내기 ────────────────────────────────────────────
TXT = M.TOOL.read_text(encoding="utf-8")
CODE, CONSTS = M.tool_code(TXT)
check("정본 도구에서 함수 여섯·상수 넷을 꺼낸다", CONSTS == {"BOOT": 4000, "MID": "lv_e", "PAIR": "lv_b", "DEN_PRE": 11})
def stops(t):
    try: M.tool_code(t); return False
    except M.ToolChanged: return True
check("함수 이름이 바뀌면 멈춘다(여섯 모두)", all(stops(TXT.replace(f"def {f}(", f"def {f}_x(")) for f in M.FUNCS))
check("상수가 사라지면 멈춘다", stops(TXT.replace("DEN_PRE = 11", "DEN_PRX = 11")))
check("갈래 규칙은 ls_t1 스크립트의 것 그대로(복사 아님)", M.classify_cell is LS.classify_cell and M.MANUAL_ADJ is LS.MANUAL_ADJ and M.window_split is LS.window_split)

# ── 꾸민 자료 ────────────────────────────────────────────────────────────
NDAY = 70
DATES = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-11-04", periods=NDAY)]
TKS = {"kospi": [f"{i:06d}" for i in range(1, 13)], "kosdaq": [f"{i:06d}" for i in range(101, 113)]}
ALL = TKS["kospi"] + TKS["kosdaq"]
rng = np.random.default_rng(20261224)
CLOSE = pd.DataFrame(1000.0 * np.exp(np.cumsum(rng.normal(0.0005, 0.01, size=(NDAY, len(ALL))), axis=0)), index=DATES, columns=ALL)
LVD = pd.DataFrame([(d, mk, tk, mid, float(rng.random())) for d in DATES for mk, tks in TKS.items() for tk in tks + (["999999"] if mk == "kosdaq" else []) for mid in ("lv_e", "lv_b")],
                   columns=["run_id", "market", "ticker", "model_id", "score"])       # 999999 = 본표에 시세가 없는 종목
DIDX = {d: i for i, d in enumerate(DATES)}
START = DATES[0]
BOOT = 200

def fake_tool(close, start, shift=0.0, dn=0):
    """꾸민 자료로 만든 '도구 출력' — 도구의 찍는 꼴 그대로(정규식 시험을 겸한다). shift·dn 은 일부러 틀리게."""
    ns = M.make_ns(CODE, CONSTS, close, LVD, DIDX, set(), L, BOOT=BOOT)
    ke, kb = ns["keep_set"]("lv_e", start)[1], ns["keep_set"]("lv_b", start)[1]
    out = [f"[창] 시작 {start} · 유효 앵커 {len(ke) + dn}개 [a~b] · 가격 날짜 차 1거래일", f"[짝] lv_b 유효 앵커 {len(kb)}개 · 공통 {len(ke & kb)}개",
           f"[완결] h20 완결 앵커 {M.done_count(ke, DIDX, NDAY, 20, L)} · h10 완결 {M.done_count(ke, DIDX, NDAY, 10, L)} · h40 완결 0 (개수만 — 값 아님)"]
    v = M.my_vals(M.bundle(ns, M.all_series(ns, start), ()))
    nm = {"lv_e": "lv_e", "lv_b": "lv_b(11/04~)"}
    out.append("\n=== ① h20 주지표 (iid CI) ===")
    for m in nm:
        if (m, 20) in v:
            n, a, lo, hi = v[(m, 20)]; a = f"{float(a) + shift:+.4f}"
            out += [f"  {nm[m]:13s} n={n:2d} [{START}~{START}]  IC {a} (중앙 +0.1000 · 양수 50%)  CI95[{lo},{hi}]  주별양 50%(5주)", "     앵커별: 1104:+0.100"]
    out.append("\n=== ② h10 재현(사후 출신 조건) · h5 보조 ===")
    for m in nm:
        if (m, 10) in v:
            n, a, lo, hi = v[(m, 10)]
            out += [f"  {nm[m]:13s} h10: n={n}  IC {a}  CI95[{lo},{hi}]  주블록(5)[-0.1000,+0.1000]", f"  {nm[m]:13s} h 5: n=99  IC +0.9999  CI95[+0.9999,+0.9999]"]
    out.append("\n=== ③ 짝비교 lv_e − lv_b (같은 앵커) ===")
    for h in (20, 10):
        if ("pair", h) in v:
            n, a, lo, hi = v[("pair", h)]
            out += [f"  h{h} 각자 유니버스: n={n}  diff {a}  CI95[{lo},{hi}]  주블록(5)[-0.1000,+0.1000]", f"  h{h} 같은 종목 교집합(감도): n=99  diff +0.9999  CI95[+0.9999,+0.9999]"]
    return "\n".join(out + ["\n=== ④ 주블록 ===", "  끝"])
TOOL_TXT = {START: fake_tool(CLOSE, START)}

def run(off=None, sh=None, ev=None, stale=None, manual=None, start=START, tool=None, cov=None, miss=None, **kw):
    """miss: 결손일 {날짜: 까닭}(기본 없음 — 꾸민 날짜에 실제 결손일이 끼어 있어서) · 'table' = 스크립트의 실제 표."""
    if start not in TOOL_TXT: TOOL_TXT[start] = fake_tool(CLOSE, start)
    D = dict(code=CODE, consts=CONSTS, close=CLOSE, off=CLOSE.copy() if off is None else off, stale=pd.DataFrame(False, index=DATES, columns=ALL) if stale is None else stale,
             sh=pd.DataFrame(1000.0, index=DATES, columns=ALL) if sh is None else sh, ev=ev or {}, LV=LVD, didx=DIDX, excl=set(), lb=L, den_real=12, boot=BOOT, manual=manual or {},
             cov_fn=lambda s, rids: {r: (cov or {}).get(r, 0.95) for r in rids}, tool_fn=lambda: TOOL_TXT[start] if tool is None else tool, after_asof=1)
    if miss != "table": D["miss_fn"] = lambda keep: miss or {}
    out = []
    code = M.core(D, start, DATES[-1], P=lambda *a: out.append(" ".join(str(z) for z in a)), **kw)
    return code, "\n".join(out)
VAL = re.compile(r"IC [+-]|CI95|차이 [+-]|라벨:|승격 조건|낮은 쪽|=== ")
def no_val(txt): return not VAL.search(txt)
def rows(txt, head):
    """묶음 하나에서 {종가: [그 종가의 줄들(종가 이름 뗀 것)]}."""
    blk = txt.split(f"=== {head}", 1)[1].split("\n===", 1)[0]
    return {c: [ln.strip()[len(c):] for ln in blk.splitlines() if ln.strip().startswith(c)] for c in ("DB 종가", "공식 종가")}
INC = "넣은 값(정본 표본)"

# ── 2 공식 = DB · 값 숨김 ────────────────────────────────────────────────
code, out = run()
check("공식 = DB: 종료 0 · 개수 0-diff 일치 · --show 없이는 값 줄이 없다", code == 0 and "정본 도구와 일치" in out and no_val(out) and "--show 없음" in out)
check("  본표에 시세가 없는 종목을 표본 밖으로 센다(h20 앵커 49 × 1)", "h20 lv_e: 창 닫힌 앵커 49" in out and "본표에 시세가 없어 표본 밖인 칸 49" in out)
code, out = run(show=True)
r0 = rows(out, INC)
check("공식 = DB + --show: 두 종가의 다섯 줄이 같다", code == 0 and len(r0["DB 종가"]) == 5 and r0["DB 종가"] == r0["공식 종가"])
check("  보정 구간은 분모 11 과 실측(12) 둘 다", "Bonf(분모 11)" in out and "Bonf(분모 12)" in out)
base = r0["DB 종가"]
code, out = run(show=True, start=DATES[NDAY - 39])
check("유효 앵커 39 → --show 여도 값 없음", code == 0 and "유효 앵커 39/40" in out and no_val(out))
code, out = run(show=True, start=DATES[NDAY - 40])
check("유효 앵커 40 → 관문 통과(값이 나온다)", code == 0 and INC in out)

# ── 3 분할 ───────────────────────────────────────────────────────────────
K = 45
def split_off(tk="000003"):
    o = CLOSE.copy(); o.iloc[:K, o.columns.get_loc(tk)] *= 2.0
    return o
code, out = run(off=split_off(), show=True)
n_c = int(re.search(r"'근거 없는 이어짐' 칸: (\d+)건", out)[1])
check("근거 없는 분할 + --show → 종료 4 · 값 없음 · 건수는 나온다(lv_e·lv_b 20+10 창 = 60)", code == 4 and n_c == 60 and no_val(out), f"{n_c}건")
code, out = run(off=split_off(), want_list=True)
lst = out.split("[목록]")[1]
check("  --list: h·앵커·모델·종목·갈래뿐(소수점·부호 없는 줄)", code == 0 and "000003 확인 안 됨-이어짐" in lst and not re.search(r"\d\.\d|%", lst) and no_val(out))
shx = pd.DataFrame(1000.0, index=DATES, columns=ALL); shx.iloc[K:, shx.columns.get_loc("000003")] = 2000.0
code, out = run(off=split_off(), sh=shx, show=True)
check("주식수가 같이 두 배 → DB 수익 · 이어짐 0 · 공식 줄 = DB 줄 = 처음 값", code == 0 and "'근거 없는 이어짐' 칸: 0건" in out and rows(out, INC)["공식 종가"] == base and not re.search(r"조정 확인-주식수 0 ", out.split("h20 lv_e")[1].split("\n")[1]))
blank = CLOSE.copy(); blank["000005"] = np.nan
code, out = run(off=blank, show=True)
check("공식 종가가 통째로 빈 종목 → 그 칸만 DB 수익(표본 그대로)", code == 0 and rows(out, INC)["공식 종가"] == base and "빈 칸 49 " in out)

# 튐: 공식 종가가 하루(K)만 50% 높다 → 그날 사거나 파는 칸만 '튐' = 공식 수익 그대로(D90 · D92 — v32a 의 '전부 DB 수익'과 다른 점)
def oracle(off):
    """표본은 DB, 수익은 모든 칸 공식 종가 — 스크립트의 split() 을 쓰지 않고 따로 낸 기댓값(찍히는 꼴 그대로)."""
    ns = M.make_ns(CODE, CONSTS, CLOSE, LVD, DIDX, set(), L, BOOT=BOOT); f_db = ns["fwd_ret"]
    ns["fwd_ret"] = lambda t, h: (off.iloc[t + L.ENTRY_LAG + h] / off.iloc[t + L.ENTRY_LAG] - 1).where(f_db(t, h).notna())
    return M.my_vals(M.bundle(ns, M.all_series(ns, START), ()))
def off_vals(txt):
    """공식 종가 줄(h20 · h10 · 짝 h20 · 짝 h10)의 (평균, 하단, 상단)."""
    return [re.search(r"(?:IC|차이) ([+-][\d.]+)  CI95\[([+-][\d.]+),([+-][\d.]+)\]", ln).groups() for ln in rows(txt, INC)["공식 종가"][:4]]
spike = CLOSE.copy(); spike.iloc[K, spike.columns.get_loc("000003")] *= 1.5
code, out = run(off=spike, show=True)
want = oracle(spike)
check("튐 칸(하루만 튄 공식 종가) → 공식 종가 수익 그대로(따로 낸 기댓값과 같고 DB 줄과 다르다)", code == 0 and "확인 안 됨-튐 2 " in out.split("h20 lv_e")[1].split("\n")[1]
      and off_vals(out) == [want[k][1:] for k in (("lv_e", 20), ("lv_e", 10), ("pair", 20), ("pair", 10))] and rows(out, INC)["공식 종가"] != base and rows(out, INC)["DB 종가"] == base)
h20_cats = lambda txt: txt.split("h20 lv_e")[1].split("\n")[1]
code, out = run(off=split_off(), ev={"000003": [DATES[K - 5]]}, show=True)
check("공시로 확인된 분할 → DB 수익(공식 줄 = 처음 값)", code == 0 and "조정 확인-공시 20 " in h20_cats(out) and rows(out, INC)["공식 종가"] == base)
code, out = run(off=split_off(), manual={"000003": (DATES[K], "시험")}, show=True)
check("수동 대조로 확인된 분할 → DB 수익(공식 줄 = 처음 값)", code == 0 and "조정 확인-수동 대조 20 " in h20_cats(out) and rows(out, INC)["공식 종가"] == base)
hole = CLOSE.copy(); hole.iloc[K, hole.columns.get_loc("000003")] = np.nan
stl = pd.DataFrame(False, index=DATES, columns=ALL); stl.iloc[K, stl.columns.get_loc("000003")] = True
code, out = run(off=hole, stale=stl, show=True)
check("다시 안 받아진 행을 낀 칸 → DB 수익(공식 줄 = 처음 값) · 빈 칸과 따로 센다", code == 0 and "빈 칸 0 · 다시 안 받아진 행 2 " in h20_cats(out) and rows(out, INC)["공식 종가"] == base)

# ── 4 --drop · --drop-set ───────────────────────────────────────────────
d_a, d_b, d_h10, d_open, d_no = DATES[3], DATES[10], DATES[55], DATES[-1], "20261103"
code, out = run(show=True, drops=[d_a, d_b, d_h10, d_open, d_no])
nn = lambda head, i=0: int(re.search(r"n=(\d+)", rows(out, head)["DB 종가"][i])[1])
n20, n10 = int(re.search(r"n=(\d+)", base[0])[1]), int(re.search(r"n=(\d+)", base[1])[1])
check("--drop: 유효 앵커가 아닌 날 → 계산 대상 없음(두 h)", out.count(f"{d_no} 하루를 뺀 값 · h") == 2 and out.count("유효 앵커가 아니다 → 계산 대상 없음") == 2)
check("--drop: 창이 안 닫힌 날 → 계산 대상 없음", out.count(f"{d_open} 하루를 뺀 값 · h") == 2 and "h20·h10 모두 계산 대상 없음" in out.split(f"=== {d_open}")[1].split("\n===")[0])
check("--drop: 닫힌 날은 날짜마다 따로(각각 −1)", all(nn(f"{d} 하루를 뺀 값") == n20 - 1 and nn(f"{d} 하루를 뺀 값", 1) == n10 - 1 and nn(f"{d} 하루를 뺀 값", 2) == n20 - 1 for d in (d_a, d_b)))
check("--drop: h10 만 닫힌 날 → h10 만 −1 · h20 은 넣은 값과 같다고 적는다", nn(f"{d_h10} 하루를 뺀 값") == n20 and nn(f"{d_h10} 하루를 뺀 값", 1) == n10 - 1 and "넣은 값과 같다" in rows(out, f"{d_h10} 하루를 뺀 값")["DB 종가"][0])
code, out = run(show=True, drop_set=[d_a, d_b, d_open], cov={d_a: 0.88, d_b: 0.899})
hd = f"3일을 한꺼번에 뺀 값({d_a},{d_b},{d_open})"
check("--drop-set: 묶음 하나 · 닫힌 두 날을 한꺼번에(−2)", out.count("한꺼번에 뺀 값(") and out.count("=== 3일을") == 1 and nn(hd) == n20 - 2 and nn(hd, 1) == n10 - 2)
check("  회전율 90% 미만 run 을 세고 묶음과 견준다", "90% 미만 2개" in out and "묶음에 없는 run 없음" in out and f"90% 미만이 아닌 run ['{d_open}']" in out)
code, out = run(show=True, drop_set=[d_a], cov={d_a: 0.88, DATES[20]: 0.899})
check("회전율 90% 미만 run 이 --drop-set 에 빠짐 + --show → 종료 2 · 값 없음 · 빠진 날을 적는다", code == 2 and f"--drop-set 에 없는 회전율 90% 미만 run {DATES[20]}" in out and no_val(out))
code, out = run(show=True, miss="table", drops=["20261118", "20261224"])
check("결손일(실제 표 + D84 의 11/18)이 --drop 에 빠짐 + --show → 종료 2 · 값 없음 · 빠진 날만 적는다", code == 2 and "--drop 에 없는 결손일 20261123." in out and "D84" in out and "D50" in out and no_val(out))
code, out = run(miss="table")
check("  --show 없이는 멈추지 않고 알리기만 한다", code == 0 and "--drop 에 없는 결손일 20261118,20261123,20261224 " in out and no_val(out))
code, out = run(show=True, miss={d_a: "시험"}, drops=[d_a], drop_set=[d_b], cov={d_b: 0.88})
check("  정해진 뺀 값이 다 있으면 값이 나온다", code == 0 and "★" not in out and "가장 낮은 쪽" in out)
check("결손일은 유효 앵커 안의 것만", list(M.missing_days({"20261118", "20261123"})) == ["20261118", "20261123"] and M.missing_days({"20261119"}) == {})
code, out = run(drops=[d_a], drop_set=[d_a, d_b])
check("--show 없이 --drop·--drop-set → 계획만", code == 0 and "뺀 값을 낸다(--show 때)" in out and no_val(out))

# ── 5 같은 표본 · 도구와 어긋남 ──────────────────────────────────────────
code, out = run(off=CLOSE * (1 + rng.normal(0, 0.01, size=CLOSE.shape)), show=True)
r = rows(out, INC); ns_ = lambda z: re.findall(r"n=(\d+)", " ".join(z))
check("공식 종가가 1% 쯤 다르면 값은 달라지고 n 은 같다 · DB 줄은 그대로", code == 0 and r["DB 종가"] == base and r["공식 종가"] != base and ns_(r["DB 종가"]) == ns_(r["공식 종가"]))
flat = CLOSE.copy(); flat[TKS["kospi"]] = 1000.0                       # 공식 수익이 코스피 전 종목 0 → 서로 다른 값 1개
code, out = run(off=flat, show=True)
check("공식 수익이 전부 같은 값이 되면(서로 다른 값 3개 조건이 갈림) → 멈춘다(3) · 값 없음", code == 3 and "표본" in out and no_val(out))
code, out = run(tool=fake_tool(CLOSE, START, dn=1), show=True)
check("도구와 유효 앵커 수가 다르면 종료 3 · 값 없음", code == 3 and "불일치" in out and no_val(out))
code, out = run(tool=fake_tool(CLOSE, START, shift=0.001), show=True)
check("도구와 h20 평균이 다르면 --show 도 종료 3 · 값 없음", code == 3 and "불일치" in out and no_val(out))
code, out = run(tool="", show=True)
check("도구 출력을 못 읽으면 종료 3", code == 3 and no_val(out))

# ── 6 라벨 · 낮은 쪽 · 승격 조건 ─────────────────────────────────────────
def B(ci=(0.05, 0.2), ic=0.1, w=0.8, bf=(0.01, 0.3), bf12=None, wb=(0.01, 0.3), h10=(0.01, 0.2), pair=(0.01, 0.1)):
    st = lambda c: dict(n=20, ic=0.1, ci=c)
    return dict(h20=dict(n=20, ic=ic, ci=ci, wpos=w, bonf={11: bf, 12: bf12 or bf}, wb=wb + (5,)), h10=st(h10), pair={20: st(pair), 10: st(pair)})
lab = lambda **k: M.label_of(B(**k), (11, 12))[0]
check("라벨: 전부 충족 → 유의", lab() == "유의")
check("라벨: 주별·보정·주블록·h10·짝 하나라도 미달 → 기움", all(lab(**k) == "기움" for k in (dict(w=0.59), dict(bf=(-0.01, 0.3)), dict(wb=(-0.01, 0.3)), dict(h10=(-0.01, 0.2)), dict(pair=(-0.01, 0.1)))))
check("라벨: 보정은 분모 둘 다 맞아야 한다(한쪽만 미달이어도 기움 · 역작동도 같다)", lab(bf12=(-0.01, 0.3)) == "기움" and lab(bf=(-0.01, 0.3), bf12=(0.01, 0.3)) == "기움"
      and lab(ci=(-0.2, -0.05), bf=(-0.3, -0.01), bf12=(-0.3, 0.01), wb=(-0.3, -0.01)) == "역작동(유의 아님)")
check("라벨: 구간이 0 을 걸침 → IC > 0.03·하단 > −0.02 면 기움, 아니면 노이즈", lab(ci=(-0.01, 0.2)) == "기움" and lab(ci=(-0.03, 0.2)) == "노이즈" and lab(ci=(-0.01, 0.05), ic=0.02) == "노이즈" and lab(ci=(-0.2, 0.01), ic=-0.1) == "노이즈")
check("라벨: 상단 < 0 → 보정·주블록까지 전부면 역작동(유의)", lab(ci=(-0.2, -0.05), bf=(-0.3, -0.01), wb=(-0.3, -0.01)) == "역작동(유의)" and lab(ci=(-0.2, -0.05), bf=(-0.3, 0.01), wb=(-0.3, -0.01)) == "역작동(유의 아님)")
check("낮은 쪽", M.lowest(["유의", "기움"]) == "기움" and M.lowest(["노이즈", "역작동(유의 아님)", "유의"]) == "역작동(유의 아님)" and M.lowest(["유의", "판정불가"]) == "판정불가")
check("승격 조건 한 종가: 짝 h20 하단 > 0", M.promo_ok(B()) and not M.promo_ok(B(pair=(0.0, 0.1))) and not M.promo_ok(dict(pair={20: None})))
# core 에서: 라벨 함수만 갈아 끼워 두 종가를 갈리게 한다(모음 줄이 낮은 쪽·둘 다 충족 규칙을 따르는지)
keep_fn = (M.label_of, M.promo_ok)
noisy = CLOSE * (1 + rng.normal(0, 0.01, size=CLOSE.shape))
ic_db = float(re.search(r"IC ([+-][\d.]+)", base[0])[1])
is_db = lambda b: f"{b['h20']['ic']:+.4f}" == f"{ic_db:+.4f}"
M.label_of = lambda b, d: ("유의", []) if is_db(b) else ("노이즈", [])
M.promo_ok = is_db
code, out = run(off=noisy, show=True)
check("두 종가가 갈리면 낮은 쪽 라벨 · 승격 조건은 한쪽만 충족이면 미충족", code == 0 and "넣은 값 · 두 종가: 낮은 쪽 노이즈 · 승격 조건 미충족" in out and "가장 낮은 쪽: 노이즈 — 확정은 사용자" in out)
M.promo_ok = lambda b: True
code, out = run(off=noisy, show=True)
check("  둘 다 충족이면 충족", "넣은 값 · 두 종가: 낮은 쪽 노이즈 · 승격 조건 충족" in out)
# 한꺼번에 뺀 묶음의 라벨은 모음에 들어가고(D89) 하루씩 뺀 값은 안 들어간다(D99): 넣은 값은 두 종가 모두 기움, '뺀 값 × 한 종가'만 노이즈
seen = []
def only_low(ic_low):
    def f(b, d):
        seen.append(tuple(d)); return ("노이즈", []) if f"{b['h20']['ic']:+.4f}" == ic_low else ("기움", [])
    return f
def ic_of(txt, head, c): return re.search(r"IC ([+-][\d.]+)", rows(txt, head)[c][0])[1]
hs_, hd_ = f"2일을 한꺼번에 뺀 값({d_a},{d_b})", f"{d_a} 하루를 뺀 값"
_, ref = run(off=noisy, show=True, drops=[d_a], drop_set=[d_a, d_b])
ics = {(hh_, c): ic_of(ref, hh_, c) for hh_ in (INC, hs_, hd_) for c in ("DB 종가", "공식 종가")}
check("  (준비) 묶음 셋 × 종가 둘의 평균이 서로 다르다", len(set(ics.values())) == 6)
for c in ("DB 종가", "공식 종가"):
    M.label_of = only_low(ics[(hs_, c)])
    code, out = run(off=noisy, show=True, drops=[d_a], drop_set=[d_a, d_b])
    check(f"회전율 미달 묶음을 뺀 값만 낮으면({c}) 낮은 쪽으로 간다(D89)", code == 0 and "넣은 값 · 두 종가: 낮은 쪽 기움" in out and "+ 한꺼번에 뺀 묶음(D89): 낮은 쪽 노이즈" in out and "가장 낮은 쪽: 노이즈 — 확정은 사용자" in out and "다른 것이 있다" in out)
    M.label_of = only_low(ics[(hd_, c)])
    code, out = run(off=noisy, show=True, drops=[d_a], drop_set=[d_a, d_b])
    check(f"결손일을 하루 뺀 값만 낮으면({c}) 라벨은 그대로고 다르다고만 적는다(D99)", code == 0 and "+ 한꺼번에 뺀 묶음(D89): 낮은 쪽 기움" in out and "가장 낮은 쪽: 기움 — 확정은 사용자" in out and "참고(D99" in out and "다른 것이 있다" in out)
M.label_of = lambda b, d: ("기움", [])
M.promo_ok = lambda b: f"{b['h20']['ic']:+.4f}" != ics[(hd_, "DB 종가")]
code, out = run(off=noisy, show=True, drops=[d_a], drop_set=[d_a, d_b])
check("승격 조건도 하루 뺀 값에 흔들리지 않는다(D99) · 라벨이 다 같으면 '모두 같다'", code == 0 and "+ 한꺼번에 뺀 묶음(D89): 낮은 쪽 기움 · 승격 조건 충족" in out and "모두 같다" in out)
check("라벨에 넘기는 분모는 사전등록 11 과 실측 12 둘 다", set(seen) == {(11, 12)})
M.label_of, M.promo_ok = keep_fn

# ── 관문(순수 함수) ──────────────────────────────────────────────────────
g = lambda *a: M.show_gate(*a)[:2]
check("관문 순서: --show 없음 → 40 미만 → 이어짐 → 통과", g(False, 40, 0) == (False, 0) and g(True, 39, 5) == (False, 0) and g(True, 40, 1) == (False, 4) and g(True, 40, 0) == (True, 0))
check("  뺀 값 인자가 빠지면 마지막 관문에서 멈춘다(2) — 40 미만·이어짐이 먼저", g(True, 40, 0, True, ["x"]) == (False, 2) and g(True, 39, 0, True, ["x"]) == (False, 0) and g(True, 40, 1, True, ["x"]) == (False, 4) and g(False, 40, 0, True, ["x"]) == (False, 0))
check("1차 창 시작으로 2차 창 앵커까지 끌어 40을 채우는 길은 막는다", not M.window_ok("20260901", "20261223") and M.window_ok("20260901", "20261103") and M.window_ok("20261104", "20261223") and g(True, 60, 0, False) == (False, 2))

print(f"\n✅ test_lv_e_official_close 통과 ({PASS}개)")
