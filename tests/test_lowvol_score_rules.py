# -*- coding: utf-8 -*-
"""lowvol_score 점수 규칙 회귀 테스트 (합성 데이터 — DB 불필요, 어디서든 즉시 실행)

고정하는 규칙(전부 과거 실측·사건으로 확정된 것):
  1. 핵심 팩터(factors[0]) NaN 종목은 점수 NaN(제외) — 0.5 희석 금지(IC 0.199→0.119 사건)
  2. 보조 팩터 NaN 은 0.5 중립
  3. 점수 = run×시장 내 백분위 순위합 (방향은 FACTORS 의 ascending)
  4. spec_hash 골든 — 등록 모델 10종의 해시 불변(스펙 드리프트 감지).
     ⚠ 새 모델 추가는 허용(목록에 추가만) — 기존 해시가 바뀌면 그건 스펙 변경 사고다.
실행: python tests/test_lowvol_score_rules.py  (PTW test_positions.py 와 동일한 plain-script 스타일)
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd
import lowvol_score as lv

P = 0
def check(n, c, info=""):
    global P
    assert c, f"FAIL: {n} {info}"
    P += 1
    print(f"  ok  {n}" + (f"  [{info}]" if info else ""))

print("[1] pct_rank — NaN 보존·방향")
s = pd.Series([1.0, 2.0, None, 4.0])
r = lv.pct_rank(s, ascending=False)   # 낮을수록 좋음 → 1.0 이 최고 백분위
check("NaN 유지", pd.isna(r[2]))
check("낮은 값이 높은 순위(asc=False)", r[0] == r.dropna().max() and r[3] == r.dropna().min(),
      f"{list(r)}")

print("\n[2] score_run — 핵심/보조 NaN 규칙")
df = pd.DataFrame({
    "realized_vol": [0.01, 0.02, None, 0.04],   # 핵심(낮을수록 좋음) — 3번째 NaN
    "roe_value":    [10.0, None, 30.0, 40.0],   # 보조(높을수록 좋음) — 2번째 NaN
})
sc = lv.score_run(df, ["realized_vol", "roe"])
check("핵심 NaN 종목은 점수 NaN(제외)", pd.isna(sc[2]))
check("나머지는 점수 산출", sc.drop(2).notna().all())
# 보조 NaN=0.5: 2번째 종목 = rv순위(2/3중 중간) + 0.5
rv = lv.pct_rank(df["realized_vol"], False)
check("보조 NaN → 0.5 중립 합산", abs(sc[1] - (rv[1] + 0.5)) < 1e-12, f"{sc[1]} vs {rv[1]+0.5}")
check("최저변동+최고ROE 가 1위", sc.idxmax() == 0)

print("\n[3] score_run — 순위합 정합(전 팩터 실측 시)")
df2 = pd.DataFrame({"realized_vol": [0.01, 0.02, 0.03], "roe_value": [5.0, 15.0, 25.0]})
sc2 = lv.score_run(df2, ["realized_vol", "roe"])
exp = lv.pct_rank(df2["realized_vol"], False) + lv.pct_rank(df2["roe_value"], True)
check("순위합 일치", (sc2 - exp).abs().max() < 1e-12)

print("\n[4] spec_hash 골든 — 등록 10종 불변")
GOLDEN = {  # 2026-08-29 동결 (변경되면 스펙 드리프트 — 절대 이 골든을 고치지 말고 원인 규명 먼저)
    "lv_a": "3e47e1d5b706", "lv_b": "b7d6bd0b51d9", "lv_c": "46879e4d1896",
    "lv_d": "5eafceace283", "lv_a3": "8ca0e58a36a9", "lv_short": "37757d4562ae",
    "hv_a": "d698f6ad3d60", "sm_a": "844193565faa", "mom_a": "395395b9081d",
    "mom_b": "147021a88bb0",
}
for m, h in GOLDEN.items():
    check(f"spec_hash({m})", lv.spec_hash(m) == h, lv.spec_hash(m))

print("\n[5] 보호 run(20260824·20261123) — --run/--full/증분 어느 길로도 지우지도 새로 쓰지도 않는다 (2026-11-26 D50 · 2026-11-29 D55)")
import os, sqlite3, tempfile, io, contextlib
check("20260824·20261123 이 PROTECTED_RUNS 에 있음", {"20260824", "20261123"} <= lv.PROTECTED_RUNS)
check("20261224(KRX 점검일 · D95)도 PROTECTED_RUNS 에 있음", "20261224" in lv.PROTECTED_RUNS)
_td = tempfile.mkdtemp()
_db = os.path.join(_td, "t.db")
_c = sqlite3.connect(_db)
_rows = []
for rid in ("20260824", "20261123", "20261124"):
    for mkt in ("kospi", "kosdaq"):
        for i in range(12):
            _rows.append({"market": mkt, "run_id": rid, "ticker": f"{i:06d}", "oversold_score": 50.0,
                          "amt_avg_1m_억": 50.0, "realized_vol": 10.0 + i, "roe_value": float(i),
                          "drawdown_52w_high_%": -20.0, "return_1w_%": 1.0, "vs_SMA20_%": 0.0,
                          "return_1m_%": 1.0, "vol_1w_vs_1m_ratio": 1.0})
pd.DataFrame(_rows).to_sql("stage3_final", _c, index=False)
lv.ensure_table(_c)
_c.execute("INSERT INTO lowvol_scores VALUES ('20261123','kospi','000000','lv_b','x',9.99,12,'FROZEN')")
_c.execute("INSERT INTO lowvol_scores VALUES ('20260824','kosdaq','000001','lv_a','x',8.88,12,'FROZEN0824')")
_c.commit(); _c.close()
_old = (lv.DB, lv.OHLCV_DB)
lv.DB, lv.OHLCV_DB = _db, os.path.join(_td, "none.db")
def _state():
    c = sqlite3.connect(_db)
    r = c.execute("SELECT run_id, COUNT(*) FROM lowvol_scores GROUP BY run_id ORDER BY run_id").fetchall()
    s = c.execute("SELECT lowvol_score, frozen_at FROM lowvol_scores WHERE run_id IN ('20260824','20261123') ORDER BY run_id").fetchall()
    c.close()
    return dict(r), s
try:
    for label, kw in (("--run 20261123", {"only_run": "20261123"}), ("--run 20260824", {"only_run": "20260824"}), ("증분", {}), ("--full", {"mode_full": True}),
                      ("--full + 확인 인자", {"mode_full": True, "force_full": True})):
        with contextlib.redirect_stdout(io.StringIO()):
            lv.run(**kw)
        cnt, s = _state()
        check(f"{label}: 8/24·11/23 행 그대로(각 1행·점수·동결시각)", s == [(8.88, "FROZEN0824"), (9.99, "FROZEN")], f"{cnt}")
    check("다른 날(20261124)은 평소대로 적재됨", _state()[0].get("20261124", 0) > 0)

    print("\n[6] --full 은 이미 점수가 있으면 멈춘다 — 확인 인자를 줘야 돈다 · 빈 표(최초 백필)는 그대로 (2026-12-12 D67)")
    def _live():
        c = sqlite3.connect(_db)
        r = c.execute("SELECT run_id, market, ticker, model_id, lowvol_score, frozen_at FROM lowvol_scores ORDER BY 1,2,3,4").fetchall()
        c.close()
        return r
    _before = _live()
    with contextlib.redirect_stdout(io.StringIO()) as _buf:
        _ret = lv.run(mode_full=True)
    check("확인 인자 없이 --full: False 를 돌려주고 한 행도 안 바뀜(동결 시각까지)", _ret is False and _live() == _before, f"{_ret}")
    check("멈춘 까닭을 알린다(K45 · D67 · 확인 인자 이름)", all(w in _buf.getvalue() for w in ("--full 멈춤", "K45", "D67", "--i-know-frozen-scores-change")))
    with contextlib.redirect_stdout(io.StringIO()):
        _ret2 = lv.run()
    check("증분(평소 배치)은 멈춤과 무관 — False 아님 · 행 그대로", _ret2 is not False and _live() == _before)
    import time as _t; _t.sleep(0.01)
    with contextlib.redirect_stdout(io.StringIO()):
        _ret3 = lv.run(mode_full=True, force_full=True)
    _after = _live()
    check("확인 인자를 주면 다시 만든다(20261124 행 수 같고 동결 시각은 새로) · 보호 run 은 그대로",
          _ret3 is not False and len(_after) == len(_before)
          and [r[:5] for r in _after] == [r[:5] for r in _before]
          and any(a[5] != b[5] for a, b in zip(_after, _before) if a[0] == "20261124")
          and all(a == b for a, b in zip(_after, _before) if a[0] in ("20260824", "20261123")))
    _c = sqlite3.connect(_db); _c.execute("DELETE FROM lowvol_scores WHERE run_id NOT IN ('20260824','20261123')"); _c.commit(); _c.close()
    with contextlib.redirect_stdout(io.StringIO()):
        _ret4 = lv.run(mode_full=True)
    check("지워질 점수가 없으면(최초 백필) 확인 인자 없이도 --full 이 돈다", _ret4 is not False and _state()[0].get("20261124", 0) > 0)
finally:
    lv.DB, lv.OHLCV_DB = _old

print(f"\n✅ lowvol_score 규칙 {P}개 체크 통과")
