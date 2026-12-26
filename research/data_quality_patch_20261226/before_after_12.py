# -*- coding: utf-8 -*-
"""이슈 #12 전후 대조 — 고치기 전·후 코드로 성적표·따라사기를 만들어 모델별로 '같음/다름'과 달라진 칸 수만 찍는다. 10분 안팎(성적표 생성이 원래 느리다).

  DQ_ROOT=저장소 python -X utf8 before_after_12.py
저장소는 읽기만 한다: 임시 폴더에 git clone 둘 → 하나에 patch12a 적용 → 거기서 만든다(docs 는 임시 사본의 것만 바뀜 · DB 는 원래 자리를 mode=ro 로).
값은 찍지 않는다(게시 값에는 0917 뒤 진입이 섞인다) — 허용 범위 값은 values_12.csv."""
import json, os, shutil, stat, subprocess, sys, tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent; ROOT = Path(os.environ.get("DQ_ROOT") or HERE.parents[1]).resolve()
DATA = ROOT.parent / "dh-q7m3k-data"
ENV = {**os.environ, "PYTHONUTF8": "1", "OHLCV_DB": os.environ.get("OHLCV_DB", str(DATA / "ohlcv.db")), "OHLCV_10Y_DB": os.environ.get("OHLCV_10Y_DB", str(DATA / "ohlcv_10y.db"))}
# 생성기를 그대로 부르되 history.db 만 원래 자리의 것을 읽게 한다(626MB 를 복사하지 않으려고)
DRIVER = r"""
import os, sqlite3, sys
from pathlib import Path
mod, hist = sys.argv[1], sys.argv[2]; sys.path.insert(0, os.getcwd()); real = sqlite3.connect
def connect(p, *a, **k):
    p = str(p); mine = str(Path.cwd() / "history.db")
    if mine in p: p = p.replace(mine, hist)
    assert "mode=ro" in p, "쓰기 연결 금지: " + p
    return real(p, *a, **k)
sqlite3.connect = connect
m = __import__(mod)
if mod == "build_cross_sim": m.OHLCV = Path(os.environ["OHLCV_DB"])
m.main()
"""


def leaves(x, p=""):
    if isinstance(x, dict):
        return {k2: v2 for k, v in x.items() for k2, v2 in leaves(v, f"{p}.{k}" if p else str(k)).items()}
    if isinstance(x, list):
        return {k2: v2 for i, v in enumerate(x) for k2, v2 in leaves(v, f"{p}[{i}]").items()}
    return {p: x}


def diff(x, y):
    x, y = leaves(x), leaves(y); ks = sorted(set(x) | set(y))
    return [k for k in ks if x.get(k, "없음") != y.get(k, "없음")], len(ks)


def word(d): return "같음" if not d[0] else f"다름 {len(d[0])}/{d[1]}칸"


T = Path(tempfile.mkdtemp(prefix="dq12_")); bad = 0
try:
    for t in ("old", "new"):
        subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(T / t)], check=True)
    subprocess.run(["git", "apply", str(HERE / "patch12a_scoreboard_crosssim.diff")], cwd=T / "new", check=True)
    jobs = {(t, m): subprocess.Popen([sys.executable, "-c", DRIVER, m, str(ROOT / "history.db")], cwd=T / t, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
            for t in ("old", "new") for m in ("build_scoreboard", "build_cross_sim")}
    logs = {k: p.communicate()[0] for k, p in jobs.items()}
    for k, p in jobs.items():
        if p.returncode: raise SystemExit(f"{k} 실패\n{logs[k][-1500:]}")
    for m in ("build_scoreboard", "build_cross_sim"):
        print("\n".join(f"[새 코드 로그] {ln.strip()}" for ln in logs[("new", m)].splitlines() if "빠진 칸" in ln or "보충표 낡음" in ln))
    J = {(t, f): json.loads((T / t / "docs" / f).read_text(encoding="utf-8")) for t in ("old", "new") for f in ("scoreboard.json", "cross_sim.json")}
    A, B = ({m["model"]: m for m in J[(t, "scoreboard.json")]["models"]} for t in ("old", "new"))
    groups = [("40일 확정", ("fix",)), ("오늘 가격", ("now", "after", "pending")), ("꾸준함", ("steady",)), ("지금 형세", ("recent",)),
              ("국면별 돈", ("regime_money", "regime_ad_money")), ("국면별 IC", ("regime",)), ("판정·날짜·그 밖", None)]
    used = {k for _, g in groups if g for k in g}
    print("\n성적표 docs/scoreboard.json — 모델별")
    for m in sorted(A):                                    # 이름순 — 성적표의 줄 순서는 성적순이라 그대로 찍으면 모델의 성적 자리가 드러난다
        cells = []
        for name, ks in groups:
            pick = lambda r: {k: v for k, v in r.items() if (k in ks if ks else k not in used)}
            d = diff(pick(A[m]), pick(B[m])); cells.append(f"{name} {word(d)}")
            must_same = m == "ls_t1" or name in ("국면별 IC", "판정·날짜·그 밖"); bad += must_same and bool(d[0])
        print(f"  {m:6s} " + " · ".join(cells))
    rest = {k: diff(J[("old", "scoreboard.json")].get(k), J[("new", "scoreboard.json")].get(k)) for k in J[("new", "scoreboard.json")] if k not in ("models", "generated")}
    print("  모델 밖: " + " · ".join(f"{k} {word(d)}" for k, d in rest.items())); bad += any(d[0] for k, d in rest.items() if k != "ensemble")
    print("  모델 순서(표시 줄 순서): " + ("같음" if list(A) == list(B) else "다름"))
    X, Y = J[("old", "cross_sim.json")], J[("new", "cross_sim.json")]
    tr = lambda j: {r["model"]: r for r in j["trailing"]["rows"]}
    print("\n따라사기 docs/cross_sim.json (소수 첫째 자리로 반올림된 값끼리)")
    for m in tr(Y):
        d = diff(tr(X).get(m), tr(Y)[m]); bad += m == "ls_t1" and bool(d[0]); out = [f"누적·최근 {word(d)}"]
        for p, q in zip(X["panels"], Y["panels"]):
            r0, r1 = ({r["model"]: r for r in z["rows"]}.get(m) for z in (p, q))
            if r1: d = diff(r0, r1); out.append(f"창 {p['start'][4:]} {word(d)}" + (f"({', '.join(d[0])})" if d[0] else ""))
        print(f"  {m:6s} " + " · ".join(out))
    print("  시장 평균(비교): " + word(diff([X["trailing"]["bench"]] + [p["bench_cum"] for p in X["panels"]], [Y["trailing"]["bench"]] + [p["bench_cum"] for p in Y["panels"]]))
          + " · 지수: " + word(diff([X["trailing"]["kosdaq"]] + [p["kospi_cum"] for p in X["panels"]], [Y["trailing"]["kosdaq"]] + [p["kospi_cum"] for p in Y["panels"]])))
    print("\n" + ("✗ 같아야 하는 곳이 다름(ls_t1 · 국면별 IC · 모델 밖)" if bad else "✓ 같아야 하는 곳은 모두 같음(ls_t1 성적표 전체·따라사기 자기 수익 · 전 모델 국면별 IC · buy_context)"))
finally:
    def _w(f, p, _): os.chmod(p, stat.S_IWRITE); f(p)
    shutil.rmtree(T, onerror=_w)
sys.exit(1 if bad else 0)
