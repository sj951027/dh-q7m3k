# -*- coding: utf-8 -*-
"""v32a 공식 종가 병기 스크립트(research/verdict_v32a_official_close_20261220.py) 규칙 시험 (합성 — DB 불필요, 파일 안 씀)

고정하는 규칙 (research/DESIGN_v32a_official_close_20261220.md — D73·D74):
  1. 공식 종가가 DB 종가와 같으면 두 수익 행렬이 똑같다(대신한 칸 0).
  2. 애프터마켓 수준의 차이(몇 %)는 공식 수익을 그대로 쓴다 — DB 수익과 다르다.
  3. 사는 날과 파는 날 사이에 액면분할이 끼면(비율 12% 초과) 그 칸만 DB 수익으로 대신한다. 둘 다 분할 전이면 공식 수익을 쓴다.
  4. 빈 칸(사는 날 공식 종가 없음 · 파는 날 쪽에 같은 날짜의 공식 종가 없음)은 그 칸만 DB 수익으로 대신한다.
  5. 살 수 있었나는 DB 종가 기준 그대로 — DB 로 못 산 칸은 공식 쪽도 값이 없다. 창이 안 닫힌 앵커도 같다.
  6. 경계: 12% 를 넘을 때만 대신한다(11.9% 는 공식 수익 · 12.1% 는 DB 수익).
  7. 바구니 칸 세기 · 라벨의 낮은 쪽 · --asof 날의 공식 종가가 채워졌는지.
  8. 공식 종가 행렬 만들기: 0 이하·없음은 빈 칸, 모양은 DB 행렬과 같다.
  9. 판정 도구의 D 표에 넣으면: 공식 = DB 일 때 D 가 같다.
실행: python tests/test_v32a_official_close.py
"""
import importlib.util, sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "research"))
spec = importlib.util.spec_from_file_location("verdict_v32a_official", ROOT / "research" / "verdict_v32a_official_close_20261220.py")
oc = importlib.util.module_from_spec(spec); spec.loader.exec_module(oc)
V = oc.V

P = 0
def check(n, c, info=""):
    global P
    assert c, f"FAIL: {n} {info}"
    P += 1
    print(f"  ok  {n}" + (f"  [{info}]" if info else ""))

DATES = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-10-26", periods=30)]
TK = ["A", "B", "C", "D", "E", "F"]
H = 5
TS = [0, 1, 2, 26]                     # 26 은 창이 안 닫힌다(26+1+5 = 32 > 29)


def make_db():
    t = np.arange(len(DATES))
    return pd.DataFrame({k: 1000.0 * np.exp(0.002 * (i + 1) * t) for i, k in enumerate(TK)}, index=DATES)


def eq(a, b):
    return np.array_equal(a, b, equal_nan=True)


print("1. 공식 = DB → 똑같다")
db = make_db(); off = db.copy()
R_db, R_off, done, why = oc.ret_matrix_official(db, off, TS, H)
R_tool, done_tool = V.ret_matrix(db, TS, H)
check("DB 수익은 판정 도구의 ret_matrix 와 같다", eq(R_db, R_tool) and eq(done, done_tool))
check("공식 수익 = DB 수익", np.allclose(R_off[:3], R_db[:3]))
check("대신한 칸 0 · 전부 '공식 수익을 씀'", (why[:3] == oc.WHY_OFFICIAL).all())
check("창이 안 닫힌 앵커는 값 없음(두 쪽 모두)", (not done[3]) and np.isnan(R_off[3]).all() and (why[3] == oc.WHY_NONE).all())

print("2. 애프터마켓 수준의 차이는 공식 수익을 쓴다")
off = db.copy(); off.iloc[1, 0] = db.iloc[1, 0] * 0.97          # A 의 사는 날(앵커 0 → e=1) 공식 종가가 3% 낮다
_, R_off, _, why = oc.ret_matrix_official(db, off, TS, H)
exp = (off.iloc[6, 0] / off.iloc[1, 0] - 1) * 100
check("그 칸은 공식 수익", abs(R_off[0, 0] - exp) < 1e-9 and why[0, 0] == oc.WHY_OFFICIAL, f"{R_off[0, 0]:.3f} vs DB {R_db[0, 0]:.3f}")
check("DB 수익과 다르다", abs(R_off[0, 0] - R_db[0, 0]) > 1)
check("다른 종목은 그대로", np.allclose(R_off[0, 1:], R_db[0, 1:]))

print("3. 액면분할(5:1)이 사는 날과 파는 날 사이에 끼면 DB 수익으로")
off = db.copy(); off.iloc[:4, 1] = db.iloc[:4, 1] * 5            # B: 줄 0~3 은 분할 전(공식 = 수정 전 가격 = DB×5), 줄 4~ 는 분할 뒤
_, R_off, _, why = oc.ret_matrix_official(db, off, TS, H)
check("앵커 0(사는 날 1 · 파는 날 6): 비율 초과 → DB 수익", why[0, 1] == oc.WHY_JUMP and R_off[0, 1] == R_db[0, 1])
check("앵커 2(사는 날 3 · 파는 날 8): 비율 초과 → DB 수익", why[2, 1] == oc.WHY_JUMP and R_off[2, 1] == R_db[2, 1])
off2 = db.copy(); off2.iloc[:20, 2] = db.iloc[:20, 2] * 5        # C: 줄 0~19 가 분할 전 — 앵커 0·1·2 는 사는 날·파는 날 둘 다 분할 전
_, R_off2, _, why2 = oc.ret_matrix_official(db, off2, TS, H)
check("둘 다 분할 전이면 공식 수익을 쓴다(수정 전 값끼리의 수익은 맞다)", why2[0, 2] == oc.WHY_OFFICIAL and abs(R_off2[0, 2] - R_db[0, 2]) < 1e-9)

print("4. 빈 칸은 그 칸만 DB 수익으로")
off = db.copy(); off.iloc[1, 3] = np.nan                         # D: 앵커 0 의 사는 날 공식 종가 없음
off.iloc[7, 4] = np.nan                                          # E: 앵커 1 의 파는 날(1+1+5 = 7) 공식 종가 없음
_, R_off, _, why = oc.ret_matrix_official(db, off, TS, H)
check("사는 날 빈 칸 → DB 수익", why[0, 3] == oc.WHY_BLANK and R_off[0, 3] == R_db[0, 3])
check("파는 날 빈 칸(앞 날짜 값이 있어도 그 날짜 것이 아니면 빈 칸) → DB 수익", why[1, 4] == oc.WHY_BLANK and R_off[1, 4] == R_db[1, 4])
check("같은 종목의 다른 앵커는 공식 수익", why[0, 4] == oc.WHY_OFFICIAL and why[2, 3] == oc.WHY_OFFICIAL)
db2 = make_db(); db2.iloc[6:, 5] = np.nan                        # F: 줄 6 부터 DB 가격 없음(정지·상폐) → DB 는 줄 5 의 마지막 가격으로 판다
off = db2.copy()
R_db2, R_off, _, why = oc.ret_matrix_official(db2, off, TS, H)
check("DB 가 마지막 가격(앞 날짜)으로 팔면 공식도 같은 날짜 값으로", why[0, 5] == oc.WHY_OFFICIAL and abs(R_off[0, 5] - R_db2[0, 5]) < 1e-9)
off.iloc[5, 5] = np.nan
_, R_off, _, why = oc.ret_matrix_official(db2, off, TS, H)
check("그 날짜의 공식 종가가 없으면 빈 칸", why[0, 5] == oc.WHY_BLANK)

print("5. 살 수 있었나는 DB 기준")
db3 = make_db(); db3.iloc[1, 0] = np.nan                         # A: 앵커 0 의 사는 날 DB 종가 없음 → 현금
off = make_db()
R_db3, R_off, _, why = oc.ret_matrix_official(db3, off, TS, H)
check("DB 로 못 산 칸은 공식 쪽도 값 없음", np.isnan(R_db3[0, 0]) and np.isnan(R_off[0, 0]) and why[0, 0] == oc.WHY_NONE)
check("두 행렬의 값 있는 칸이 똑같다(같은 체결분)", eq(np.isfinite(R_db3), np.isfinite(R_off)))

print("6. 경계 — 12% 는 넘을 때만")
db4 = pd.DataFrame({"A": [100.0] * 30, "B": [100.0] * 30}, index=DATES)
off = db4.copy(); off.iloc[6, 0] = 100 / 1.119; off.iloc[6, 1] = 100 / 1.121   # 파는 날 비율이 1.119 / 1.121 (정확히 1.12 는 소수 오차로 흔들려 시험하지 않는다)
_, R_off, _, why = oc.ret_matrix_official(db4, off, [0], H)
check("11.9% → 공식 수익을 쓴다", why[0, 0] == oc.WHY_OFFICIAL and abs(R_off[0, 0] - (1 / 1.119 - 1) * 100) < 1e-9, f"{R_off[0, 0]:.2f}%")
check("12.1% → DB 수익으로", why[0, 1] == oc.WHY_JUMP and R_off[0, 1] == 0.0)
check("기준 상수 0.12", oc.RATIO_JUMP == 0.12)

print("7. 바구니 칸 세기 · 낮은 라벨 · 공식 종가가 채워졌나")
off = db.copy(); off.iloc[1, 3] = np.nan; off.iloc[:4, 1] = db.iloc[:4, 1] * 5
_, _, done, why = oc.ret_matrix_official(db, off, TS, H)
rids = ["r0", "r1", "r2", "r3"]; col = {t: j for j, t in enumerate(TK)}
bk = {("r0", "kospi", "v32a"): ["A", "B", "D"], ("r0", "kospi", "v30"): ["A", "C"], ("r3", "kospi", "v32a"): ["A"]}
n, rows = oc.basket_fallbacks(why, done, rids, bk, col, ("v32a", "v30"))
check("칸 5 = 공식 3 + 빈 칸 1 + 비율 1 (창이 안 닫힌 r3 는 세지 않는다)", n == dict(cells=5, official=3, blank=1, jump=1), str(n))
check("목록에 종목과 까닭", sorted(r[3:] for r in rows) == [("B", "비율 12% 초과"), ("D", "빈 칸")])
L = oc.lower_label
check("같으면 그대로", L("노이즈", "노이즈") == "노이즈" and L("판정불가", "판정불가") == "판정불가")
check("유의 vs 기움 → 기움", L("유의", "기움") == "기움" and L("기움", "유의") == "기움")
check("노이즈 vs 역작동(유의 아님) → 역작동(유의 아님)", L("노이즈", "역작동(유의 아님)") == "역작동(유의 아님)")
check("역작동(유의) 가 가장 낮다", all(L("역작동(유의)", x) == "역작동(유의)" for x in oc.LABEL_ORDER))
try:
    L("판정불가", "노이즈"); bad = False
except ValueError:
    bad = True
check("한쪽만 판정불가면 오류", bad)
check("순서표는 사전등록 §3 의 다섯 라벨", oc.LABEL_ORDER == ["역작동(유의)", "역작동(유의 아님)", "노이즈", "기움", "유의"])
check("--asof 가 수급표 마지막 날보다 앞이면 채워짐", oc.asof_ok("20261221", "20261222") and not oc.asof_ok("20261222", "20261222") and not oc.asof_ok("20261223", "20261222"))
check("빈 값은 안 채워짐", not oc.asof_ok("20261221", None) and not oc.asof_ok(None, "20261222"))

print("8. 공식 종가 행렬")
fl = pd.DataFrame(dict(date=["20261026", "20261026", "20261027", "20261027", "20261027"], ticker=["A", "B", "A", "B", "Z"], close=[10, 0, 11, None, 5]))
m = oc.official_matrix(fl, ["20261026", "20261027", "20261028"], ["A", "B", "C"])
check("모양은 DB 행렬과 같다", m.shape == (3, 3) and list(m.columns) == ["A", "B", "C"])
check("0·없음·행 없음은 빈 칸", m.loc["20261026", "A"] == 10 and np.isnan(m.loc["20261026", "B"]) and np.isnan(m.loc["20261027", "B"]) and m.loc["20261028"].isna().all() and m["C"].isna().all())

print("9. 판정 도구의 D 표에 넣기")
off = db.copy()
R_db, R_off, done, _ = oc.ret_matrix_official(db, off, TS, H)
rids = ["r0", "r1", "r2", "r3"]
bk = {}
for r in rids:
    bk[(r, "kospi", "v32a")] = ["A", "B"]; bk[(r, "kospi", "v30")] = ["B", "C"]
    bk[(r, "kosdaq", "v32a")] = ["D", "E"]; bk[(r, "kosdaq", "v30")] = ["E", "F"]
Ta = V.d_table(R_db, done, rids, bk, col); Tb = V.d_table(R_off, done, rids, bk, col)
check("공식 = DB 이면 D 가 같다", np.allclose(Ta.D.values[:3], Tb.D.values[:3]) and list(Ta.ok) == list(Tb.ok) == [True, True, True, False])
off.iloc[1, 0] = db.iloc[1, 0] * 0.97
_, R_off, _, _ = oc.ret_matrix_official(db, off, TS, H)
Tb = V.d_table(R_off, done, rids, bk, col)
check("공식 종가가 다르면 그 앵커의 D 만 다르다", abs(Tb.D.values[0] - Ta.D.values[0]) > 0.1 and np.allclose(Tb.D.values[1:3], Ta.D.values[1:3]))

print(f"\n✅ test_v32a_official_close 통과 ({P}개)")
