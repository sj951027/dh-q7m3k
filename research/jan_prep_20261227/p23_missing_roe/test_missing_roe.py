# -*- coding: utf-8 -*-
"""결손일 ROE 를 '없음'으로 보는 함수와 연결 (약속 P23 · D69 ②). 꾸민 자료만 쓴다 — 네트워크·운영 DB 없음.
  A. blank_missing_roe — 그날 그 칸만 비고, 나머지·원본은 그대로
  B. ROE_MISSING 이 MISSING_DAYS · v3 보관 파일과 어긋나지 않는지 (새 결손일을 한쪽에만 적으면 여기서 걸린다)
  C. validate_scores.load_picks → compute_ic 끝까지 — 결손일은 ROE 에서만 빠지고 다른 요소는 그대로, DB 는 안 바뀐다
  D. stage3_final 의 ROE 를 다시 읽는 연구 스크립트 셋이 함수를 거치는지
`python tests/test_missing_roe.py`"""
import ast, contextlib, csv, hashlib, io, json, sqlite3, sys, tempfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "research")); sys.path.insert(0, str(REPO))
from lib.verdict_util import MISSING_DAYS

n_ok = n_bad = 0


def check(cond, msg):
    global n_ok, n_bad
    if cond:
        n_ok += 1
    else:
        n_bad += 1
    print(("  ✓ " if cond else "  ✗ ") + msg)


try:
    from lib.verdict_util import ROE_MISSING, blank_missing_roe
except ImportError:
    ROE_MISSING = blank_missing_roe = None

RUNS = ["20260821", "20260824", "20261118", "20261123", "20261124", "20261224"]   # 11/18 은 수급만 빠진 날 — ROE 는 정상
GOOD = ["20260821", "20261118", "20261124"]

print("[A] 함수")
check(blank_missing_roe is not None, "ROE_MISSING · blank_missing_roe 가 있다")
if blank_missing_roe:
    d = pd.DataFrame({"run_id": RUNS, "market": "kospi", "ticker": [f"{i:06d}" for i in range(6)], "roe_value": [1.0, 2.0, 3.0, 4.0, np.nan, 6.0],
                      "roe_gate": 1, "realized_vol": 0.02}, index=[5, 3, 9, 1, 0, 7])
    before = d.copy(deep=True)
    r = blank_missing_roe(d)
    check(r.loc[r.run_id.isin(ROE_MISSING), "roe_value"].isna().all(), "결손일 셋의 ROE 가 비었다")
    check(r.loc[r.run_id.isin(GOOD), "roe_value"].equals(d.loc[d.run_id.isin(GOOD), "roe_value"]), "다른 날의 ROE 는 그대로(원래 빈 칸도 그대로)")
    check(r.drop(columns="roe_value").equals(d.drop(columns="roe_value")) and list(r.columns) == list(d.columns), "다른 열·행 순서·색인은 그대로")
    check(d.equals(before) and r is not d, "원본 표는 바뀌지 않는다")
    g = d[d.run_id.isin(GOOD)]
    check(blank_missing_roe(g).equals(g), "결손일이 없으면 똑같다")
    check(blank_missing_roe(d.assign(run_id=d.run_id.astype(int))).roe_value.equals(r.roe_value), "숫자 run_id 도 같다")
    s = blank_missing_roe(d.rename(columns={"roe_value": "score"}), col="score")
    check(s.score.equals(r.roe_value.rename("score")), "열 이름을 바꿔 읽은 표(col)")
    check(blank_missing_roe(d.iloc[:0]).empty, "빈 표")

print("[B] 두 표와 보관 파일")
if ROE_MISSING:
    check(all("lowvol" in MISSING_DAYS.get(x, {}) for x in ROE_MISSING), "ROE_MISSING 의 날은 모두 결손일 표의 lowvol 에 있다")
    neutral = {x for x, why in MISSING_DAYS.items() if "중립값" in why.get("lowvol", "")}
    check(neutral == set(ROE_MISSING), f"결손일 표가 'ROE 중립값 채점'으로 적은 날과 같다: 차이 {sorted(neutral ^ set(ROE_MISSING))}")
    check("20261118" not in ROE_MISSING, "수급만 빠진 11/18 은 넣지 않는다")
    arch, by = REPO / "v3_archive", {}
    for p in sorted(arch.glob("v3_*_????????.csv")):
        if p.stem.count("_") != 2:
            continue
        with open(p, encoding="utf-8-sig", newline="") as f:
            v = [x.get("value_source") for x in csv.DictReader(f)]
        if v and v[0] is not None:
            by.setdefault(p.stem[-8:], []).append(all(x == "UNAVAILABLE_OFFLINE" for x in v))
    if by:
        found = {k for k, v in by.items() if all(v)}
        check(found == set(ROE_MISSING), f"v3 보관 파일({len(by)}일)에서 가치 자료가 통째로 없던 날과 같다: 차이 {sorted(found ^ set(ROE_MISSING))}")
    else:
        print("  - v3_archive 가 없어 보관 파일 대조는 건너뜀")

print("[C] 읽기 → 점수 적중도 카드 끝까지 (꾸민 DB)")
import compute_ic as ci
import validate_scores as vs

N = 12
rng = np.random.default_rng(0)


class FakePrices:                       # 종목마다 정해진 걸음 — 네트워크·캐시 폴더를 쓰지 않는다
    days = pd.bdate_range("2026-08-03", "2027-03-31")

    def get_close(self, code, start, end):
        seed = sum(ord(c) * 31 ** i for i, c in enumerate(code)) % 2 ** 32
        return pd.Series(100 * np.cumprod(1 + np.random.default_rng(seed).normal(0, .02, len(self.days))), index=self.days)


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
    td = Path(td); db = td / "history.db"
    rows = [(r, "kospi", f"{i:06d}", f"종목{i}", "업종", 1000.0, float(rng.random()), float(rng.random()), float(rng.random())) for r in RUNS for i in range(N)]
    con = sqlite3.connect(db)
    pd.DataFrame(rows, columns=["run_id", "market", "ticker", "name", "sector", "price", "final_score", "oversold_score", "roe_value"]).to_sql("stage3_final", con, index=False)
    pd.DataFrame({"run_id": np.repeat(RUNS, N)}).to_sql("stage1_oversold", con, index=False)
    con.close()
    h0 = hashlib.sha256(db.read_bytes()).hexdigest()
    p = vs.load_picks(str(db))
    raw = pd.DataFrame(rows).rename(columns={0: "run_id", 2: "ticker", 6: "final_score", 7: "oversold_score", 8: "roe_value"})
    check(p[p.run_id.isin(GOOD)].roe_value.tolist() == raw[raw.run_id.isin(GOOD)].roe_value.tolist(), "load_picks: 다른 날의 ROE 는 DB 값 그대로")
    check(p[~p.run_id.isin(GOOD)].roe_value.isna().all(), "load_picks: 결손일 ROE 는 없음")
    check(all(p[c].tolist() == raw[c].tolist() for c in ("run_id", "ticker", "final_score", "oversold_score")), "load_picks: 행과 다른 요소는 그대로")
    t = vs.load_picks(str(db), top=5)
    check(t.groupby("run_id").size().eq(5).all() and set(t.run_id) == set(RUNS), "상위 N 고르기는 그대로(결손일 run 도 남는다)")
    ci.HERE, ci.DOCS = td, td / "docs"
    ci.SUMMARY_PATH, ci.HISTORY_PATH = ci.DOCS / "ic_summary.json", ci.DOCS / "ic_history.json"
    vs.PriceProvider = FakePrices
    with contextlib.redirect_stdout(io.StringIO()):
        ci.main()
    f = {x["name"]: x for x in json.loads(ci.SUMMARY_PATH.read_text(encoding="utf-8"))["factors"]}
    check(f["roe_value"]["n"] == {"5": 3 * N, "20": 3 * N}, f"카드의 ROE 표본 = 결손일 아닌 3일 × {N}종목 (지금 {f['roe_value']['n']})")
    check(f["final_score"]["n"] == f["oversold_score"]["n"] == {"5": 6 * N, "20": 6 * N}, "카드의 다른 요소 표본은 6일 그대로")
    check(hashlib.sha256(db.read_bytes()).hexdigest() == h0, "DB 파일은 한 바이트도 안 바뀐다")

print("[D] 다시 쓰는 연구 스크립트")
# 돌리면 실제 DB 가 필요해 코드 구조로 본다: 결과를 같은 이름에 다시 담는가 · 읽은 직후(가공 앞)인가 · trend_scan 은 roe_value 조건 안에서만인가
def wired(name, var, cond=None, arg=None):
    tree = ast.parse((REPO / "research" / name).read_text(encoding="utf-8")); hit = []
    for nd in ast.walk(tree):
        for body in (getattr(nd, "body", None), getattr(nd, "orelse", None)):
            for i, st in enumerate(body if isinstance(body, list) else []):
                if isinstance(st, ast.Assign) and isinstance(st.value, ast.Call) and getattr(st.value.func, "id", "") == "blank_missing_roe":
                    hit.append((nd, body, i, st))
    if len(hit) != 1:
        return False
    nd, body, i, st = hit[0]; call = st.value
    if ast.unparse(st.targets[0]) != var or [ast.unparse(a) for a in call.args] != [var] or [ast.unparse(k.value) for k in call.keywords] != ([repr(arg)] if arg else []):
        return False
    if cond:                                                     # 조건문 바로 앞이 read_sql
        if not (isinstance(nd, ast.If) and ast.unparse(nd.test) == cond):
            return False
        body, i = next((b, b.index(nd)) for p in ast.walk(tree) for b in [getattr(p, "body", None)] if isinstance(b, list) and nd in b)
    prev = body[i - 1]
    return i > 0 and isinstance(prev, ast.Assign) and ast.unparse(prev.targets[0]) == var and "read_sql" in ast.unparse(prev.value)


for a in (("trend_scan.py", "s", "f == 'roe_value'", "score"), ("factor_zoo.py", "s3"), ("lv_ablation_scan.py", "s3")):
    check(wired(*a), f"research/{a[0]} 가 DB 에서 읽은 직후 함수를 거친다")

print(f"\n{'❌' if n_bad else '✅'} test_missing_roe: 통과 {n_ok} · 실패 {n_bad}")
sys.exit(1 if n_bad else 0)
