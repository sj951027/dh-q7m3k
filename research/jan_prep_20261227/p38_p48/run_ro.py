"""사본의 도구를 실제 DB(읽기 전용)로 돌리는 껍데기. 인자: <사본> <large|스크립트> [인자…]. 출력은 부모가 메모리로만 받는다."""
import os, pathlib, runpy, sqlite3, sys
RL = pathlib.Path(__file__).resolve().parents[3].as_posix(); root = pathlib.Path(sys.argv[1]).resolve(); what = sys.argv[2]
MAP = {"history.db": f"{RL}/history.db", **{n: f"{RL}/../dh-q7m3k-data/{n}" for n in ("ohlcv.db", "earnings.db", "market_flows_10y.db")}}
_c, _e = sqlite3.connect, pathlib.Path.exists
def connect(db, *a, **k):
    n = str(db).replace("\\", "/").split("?")[0].split("/")[-1]
    if n in MAP: k["uri"] = True; return _c(f"file:{MAP[n]}?mode=ro", *a, **k)
    assert str(db) == ":memory:" or "Temp" in str(db), "막음: 모르는 DB"; return _c(db, *a, **k)
sqlite3.connect = connect; pathlib.Path.exists = lambda s, **k: True if s.name in MAP else _e(s, **k)
_ex = os.path.exists; os.path.exists = lambda p: True if os.path.basename(str(p)) in MAP else _ex(p)
_wt = pathlib.Path.write_text
def wt(self, *a, **k): return 0          # 도구가 파일을 쓰려 하면 버린다(판정 전 값이 디스크에 안 남게)
pathlib.Path.write_text = wt
import subprocess
_run = subprocess.run
def run(a, **k):                          # 도구가 정본 도구를 자식으로 부를 때도 같은 껍데기로
    i = next((j for j, x in enumerate(a) if str(x).endswith(".py")), None)
    if i is not None: a = [sys.executable, "-B", "-X", "utf8", SELF, str(root), str(pathlib.Path(a[i]).resolve().relative_to(root)), *map(str, a[i + 1:])]
    return _run(a, **k)
SELF = str(pathlib.Path(__file__).resolve()); subprocess.run = run
sys.dont_write_bytecode = True; os.chdir(root)
if what == "large":
    sys.path.insert(0, str(root)); sys.argv = ["large_verdict.py"]; import large_verdict as m; sys.exit(m.main())
sys.argv = [str(root / what)] + sys.argv[3:]; sys.path.insert(0, str((root / what).parent)); runpy.run_path(str(root / what), run_name="__main__")
