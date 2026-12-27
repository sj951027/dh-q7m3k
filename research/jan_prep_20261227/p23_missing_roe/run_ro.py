# -*- coding: utf-8 -*-
"""임시 사본의 스크립트를 실제 DB(읽기 전용)로 돌린다 — 사본에는 history.db 가 없다. 네트워크는 막는다.
사용: python -X utf8 run_ro.py <실제 저장소> <사본> <사본 안 스크립트> [인자...]   (작업 폴더 = 사본)
오류가 나면 종류만 찍고 9 로 끝난다(메시지에 판정 전 값이 섞이지 않게)."""
import os, pathlib, runpy, socket, sqlite3, subprocess, sys
real, root, script = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2]).resolve(), sys.argv[3]
DB = {"history.db": real / "history.db", "ohlcv.db": real.parent / "dh-q7m3k-data" / "ohlcv.db"}
os.environ["OHLCV_DB"] = str(DB["ohlcv.db"])
_connect, _exists = sqlite3.connect, pathlib.Path.exists


def connect(name, *a, **k):
    base = str(name).split("?")[0].replace("\\", "/").rsplit("/", 1)[-1]
    if base in DB:
        k.pop("uri", None)
        con = _connect(f"file:{DB[base].as_posix()}?mode=ro", *a, uri=True, **k)
        con.execute("PRAGMA query_only=1")
        return con
    if str(name) != ":memory:" and real in pathlib.Path(str(name).replace("file:", "").split("?")[0]).resolve().parents:
        raise RuntimeError("실제 저장소의 다른 DB")
    return _connect(name, *a, **k)


def blocked(*a, **k):
    raise OSError("네트워크 막음")


sqlite3.connect = connect
pathlib.Path.exists = lambda self, **k: True if self.name in DB and root in self.parents else _exists(self, **k)
_osexists = os.path.exists
os.path.exists = lambda p: True if os.path.basename(str(p)) in DB else _osexists(p)
socket.socket.connect = blocked; socket.create_connection = blocked; socket.getaddrinfo = blocked
_run = subprocess.run


def run(cmd, *a, **k):                      # 도구가 다른 도구를 자식으로 부르면 그쪽도 같은 길로 (lv_e 공식 종가 → 정본 도구)
    if isinstance(cmd, (list, tuple)) and str(cmd[0]) == sys.executable:
        i = next((i for i, x in enumerate(cmd) if str(x).endswith(".py")), None)
        if i is not None:
            f = pathlib.Path(k.get("cwd") or root, str(cmd[i])).resolve()
            cmd = [*cmd[:i], os.path.abspath(__file__), str(real), str(root), str(f.relative_to(root)), *cmd[i + 1:]]
    return _run(cmd, *a, **k)


subprocess.run = run
os.chdir(root)
path = root / script
sys.path[0] = str(path.parent); sys.argv = [str(path)] + sys.argv[4:]
try:
    runpy.run_path(str(path), run_name="__main__")
except SystemExit:
    raise
except BaseException as e:
    print("오류 종류:", type(e).__name__); sys.exit(9)
