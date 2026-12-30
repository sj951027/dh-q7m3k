# -*- coding: utf-8 -*-
"""백업이 열리는지 확인(이슈 #18-3) — 임시 폴더의 작은 가짜 DB 만. 실제 history.db · 실제 백업 폴더는 건드리지 않는다.

계약: 확인된 백업만 정식 이름으로 남는다 · 실패하면 앞 백업을 하나도 지우지 않고 종료코드 1 + 결과 파일(ok=false) ·
      성공하면 풀었을 때 quick_check ok 이고 모든 표가 원본과 같다 · 보존 개수·같은 날 건너뛰기는 종전대로 ·
      백업 폴더에 남은 오래된 .part 만 치운다(P58).
실행: python tests/test_backup_verified.py   (다른 폴더의 코드를 시험하려면 환경 변수 SF_ROOT)
"""
import contextlib
import datetime as dt
import gzip
import importlib.util
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
REPO = Path(os.environ.get("SF_ROOT") or Path(__file__).resolve().parent.parent).resolve()
fails = 0


def check(name, cond, info=""):
    global fails
    try:
        ok = bool(cond() if callable(cond) else cond)
    except Exception as e:
        ok, info = False, f"{type(e).__name__}: {e}"
    print(("  ✓ " if ok else "  ✗ ") + name + ("" if ok else f"  ({str(info)[:200]})"))
    fails += not ok


def make_db(p, table, rows=4000):
    c = sqlite3.connect(p)
    c.execute(f"CREATE TABLE {table}(run_id TEXT, ticker TEXT, x REAL, note TEXT)"); c.execute("CREATE TABLE other(a INT)")
    c.executemany(f"INSERT INTO {table} VALUES(?,?,?,?)", [("20990101", f"{i:06d}", i * 0.1, "가" * 40) for i in range(rows)])
    c.executemany("INSERT INTO other VALUES(?)", [(i,) for i in range(50)]); c.execute(f"CREATE INDEX ix ON {table}(ticker)"); c.commit(); c.close()


def dump(p):
    c = sqlite3.connect(p)
    try:
        return {t: c.execute(f"SELECT * FROM {t} ORDER BY rowid").fetchall() for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        c.close()


class Box:
    """저장소 흉내: cleanup.py 사본 + 가짜 DB + 앞 백업 n개."""
    def __init__(self, olds=5, bdir=None):
        self.t = Path(tempfile.mkdtemp(prefix="bk_")); self.tmp = self.t / "tmp"; self.tmp.mkdir(); self.r = self.t / "repo"; self.r.mkdir()
        src = (REPO / "cleanup.py").read_text(encoding="utf-8")
        (self.r / "cleanup.py").write_text(re.sub(r"(?m)^BACKUP_WAIT_S = \d+", "BACKUP_WAIT_S = 2", src).replace("time.sleep(2)", "time.sleep(0.2)"), encoding="utf-8")   # 시험에서만 짧게
        make_db(self.r / "history.db", "stage3_final"); make_db(self.t / "o.db", "daily_ohlcv")
        self.b = self.t / "내 드라이브 bk"; self.b.mkdir(); self.bdir = bdir or str(self.b)
        self.olds = [f"history_{dt.date.today() - dt.timedelta(days=k):%Y%m%d}.db.gz" for k in range(olds, 0, -1)]
        for n in self.olds:
            (self.b / n).write_bytes(b"old " + n.encode())
        self.new = f"history_{dt.date.today():%Y%m%d}.db.gz"

    def run(self, mode="off", keep=3):
        env = {**os.environ, "PYTHONUTF8": "1", "BACKUP_DIR": self.bdir, "BACKUP_OHLCV": mode, "OHLCV_DB": str(self.t / "o.db"), "TEMP": str(self.tmp), "TMP": str(self.tmp), "TMPDIR": str(self.tmp)}
        try:
            p = self._run(env, keep)
        except subprocess.TimeoutExpired:
            return "시간초과", ""
        return p.returncode, p.stdout + p.stderr

    def _run(self, env, keep):
        return subprocess.run([sys.executable, "cleanup.py", "--yes", "--no-dart", "--backup-db", "--backup-gap", "1", "--backup-keep", str(keep)], cwd=self.r, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)

    def names(self):
        return sorted(p.name for p in self.b.iterdir())

    def status(self):
        f = self.r / "logs" / "backup_status.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}

    def restore(self, name):
        q = self.t / "restored.db"; q.unlink(missing_ok=True)
        with gzip.open(self.b / name, "rb") as a, open(q, "wb") as b:
            shutil.copyfileobj(a, b)
        return q

    def close(self):
        shutil.rmtree(self.t, ignore_errors=True)


kept = lambda B: B.names() == sorted(B.olds)          # 새 파일·중간 파일 없이 앞 백업만 그대로

print("A. 정상")
B = Box()
rc, out = B.run(mode="full")
q = B.restore(B.new)
c = sqlite3.connect(q); qc = c.execute("PRAGMA quick_check").fetchone()[0]; c.close()
check("종료코드 0 · 풀어서 quick_check ok · 모든 표·행이 원본과 같음", rc == 0 and qc == "ok" and dump(q) == dump(B.r / "history.db"), out)
check("보존 개수대로 오래된 것만 지움(3개) · 중간 파일 없음", [n for n in B.names() if n.startswith("history_")] == sorted(B.olds + [B.new])[-3:] and not [n for n in B.names() if not n.endswith(".db.gz")], B.names())
o = [n for n in B.names() if n.startswith("ohlcv_full_")]
check("시세 DB 전체 백업도 같은 확인을 거침", lambda: len(o) == 1 and dump(B.restore(o[0])) == dump(B.t / "o.db"), out)
check("결과 파일 ok=true · 임시 폴더에 사본이 안 남음", lambda: B.status()["ok"] is True and not list(B.tmp.iterdir()), (B.status(), list(B.tmp.iterdir())))
rc, out = B.run()
check("같은 날 다시 → 건너뜀 · 종료코드 0 · 결과 파일 그대로", lambda: rc == 0 and "건너뜀" in out and B.status()["ok"] is True, out)
B.close()

print("B. 원본이 깨짐")
B = Box()
raw = bytearray((B.r / "history.db").read_bytes()); n = len(raw) // 4096
for k in range(n // 3, n // 3 + 6):
    raw[k * 4096:(k + 1) * 4096] = b"\xff" * 4096
(B.r / "history.db").write_bytes(raw)
rc, out = B.run()
check("새 백업을 남기지 않음 · 앞 백업 5개 그대로(보존 3개여도 안 지움) · 종료코드 1", rc == 1 and kept(B), (rc, B.names()))
check("임시 폴더에 사본이 안 남음", not list(B.tmp.iterdir()), list(B.tmp.iterdir()))
check("결과 파일 ok=false · 로그 한 줄", lambda: B.status()["ok"] is False and "앞 백업은 그대로" in out, B.status())
B.close()

print("B2. 시세 DB 쪽 실패")
B = Box(); fo = [f"ohlcv_full_202001{k:02d}.db.gz" for k in (1, 2, 3)]
for n in fo:
    (B.b / n).write_bytes(b"old")
raw = bytearray((B.t / "o.db").read_bytes()); n = len(raw) // 4096; raw[(n // 3) * 4096:(n // 3 + 6) * 4096] = b"\xff" * (6 * 4096); (B.t / "o.db").write_bytes(raw)
rc, out = B.run(mode="full")
check("시세 DB 만 깨짐 → 옛 시세 백업 3개 그대로 · history 백업은 정상 · 종료코드 1 · failed=['ohlcv']", lambda: rc == 1 and [x for x in B.names() if x.startswith("ohlcv")] == fo and B.new in B.names() and B.status()["failed"] == ["ohlcv"], (rc, B.names(), B.status()))
B.close()
for ko, mode, prep in (("시세 DB 파일이 없음", "full", lambda B: (B.t / "o.db").unlink()), ("core 인데 시세 DB 가 없음", "core", lambda B: (B.t / "o.db").unlink()), ("설정값 오타", "ful", lambda B: None)):
    B = Box(); prep(B); rc, out = B.run(mode=mode)
    check(f"{ko} → 성공으로 적지 않는다", lambda: rc == 1 and B.status()["ok"] is False and B.status()["failed"] == ["ohlcv"] and B.new in B.names(), (rc, B.status()))
    B.close()

print("C. 원본이 빈 파일(quick_check 만으로는 ok 로 나온다)")
B = Box(); (B.r / "history.db").write_bytes(b"")
rc, out = B.run()
check("실패로 잡고 앞 백업을 지킴", rc == 1 and kept(B), (rc, B.names()))
B.close()

print("D. 다른 프로그램이 쓰는 중")
B = Box()
w = sqlite3.connect(B.r / "history.db", isolation_level=None)
w.execute("PRAGMA cache_size=5"); w.execute("BEGIN"); w.execute("UPDATE stage3_final SET note = note || '나나나', x = -1")   # 캐시가 넘쳐 파일이 이미 일부 바뀐 상태
rc, out = B.run()
torn = B.new in B.names() and any(r[2] == -1 for r in (lambda: dump(B.restore(B.new)).get("stage3_final", []))()) if B.new in B.names() else False
check("쓰다 만 내용이 백업으로 남지 않는다", not torn, B.names())
check("실패로 잡고 앞 백업을 지킴", rc == 1 and kept(B), (rc, B.names()))
w.execute("ROLLBACK"); w.close()
rc, out = B.run()
check("쓰기가 끝난 뒤 다시 → 정상 백업 · 결과 파일이 ok 로 바뀜", lambda: rc == 0 and dump(B.restore(B.new)) == dump(B.r / "history.db") and B.status()["ok"] is True, out)
B.close()

print("D2. 오래된 백업을 못 지움 · 도중에 꺼짐")
B = Box(); hold = open(B.b / B.olds[0], "rb")                                # 다른 프로그램이 잡고 있음(윈도우에서는 못 지운다)
rc, out = B.run(); hold.close()
check("새 백업은 성공 → 실패로 적지 않는다", lambda: rc == 0 and B.status()["ok"] is True and B.new in B.names(), (rc, out))
B.close()
B = Box(); (B.r / "logs").mkdir(); (B.r / "logs" / "backup_status.json").write_text('{"ok": true, "at": "20200101_2200"}', encoding="utf-8")
c = (B.r / "cleanup.py").read_text(encoding="utf-8")
(B.r / "cleanup.py").write_text(c.replace("def main():", "gzip.open = lambda *a, **k: os._exit(9)\n\n\ndef main():", 1), encoding="utf-8")   # 압축하는 순간 꺼짐
rc, out = B.run()
check("앞날의 성공 기록이 남지 않고 실패로 남는다 · 앞 백업 그대로", lambda: rc == 9 and B.status()["ok"] is False and kept(B), (rc, B.status(), B.names()))
B.close()

print("E. 백업 폴더에서 끊김 · 폴더가 없음")
B = Box()
sp = importlib.util.spec_from_file_location("cl", B.r / "cleanup.py"); cl = importlib.util.module_from_spec(sp); sp.loader.exec_module(cl)


def cut(name):
    """그 함수만 '뒤가 잘린 파일'을 쓰게 바꿔 backup_db 를 돌린다."""
    real = getattr(cl.shutil, name)

    def bad(a, b, *x, **k):
        if name == "copyfile":
            Path(b).write_bytes(Path(a).read_bytes()[:-2000]); return b
        b.write(a.read()[:-8192])
    setattr(cl.shutil, name, bad)
    os.environ.update(BACKUP_DIR=B.bdir, BACKUP_OHLCV="off")
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            cl.backup_db(keep=3, min_gap_days=1)
    finally:
        setattr(cl.shutil, name, real); os.environ.pop("BACKUP_DIR", None); os.environ.pop("BACKUP_OHLCV", None)


for name, ko in (("copyfile", "폴더로 옮기다 잘림"), ("copyfileobj", "압축하다 잘림")):
    cut(name); check(f"{ko} → 정식 이름으로 안 남고 앞 백업 그대로", kept(B), B.names())
    for p in B.b.iterdir():
        if p.name not in B.olds:
            p.unlink()
B.close()
B = Box(); (B.t / "f").write_text("x"); B.bdir = str(B.t / "f" / "sub")       # 드라이브가 안 붙은 날의 꼴
(B.r / "valuation_kospi_20200101.csv").write_text("x")
rc, out = B.run()
check("백업 폴더를 못 열어도 정리는 하고 · 종료코드 1 · 결과 파일 ok=false", lambda: rc == 1 and "Traceback" not in out and not (B.r / "valuation_kospi_20200101.csv").exists() and B.status()["ok"] is False, out[-200:])
B.close()

print("F. 지난 실행이 백업 폴더에 남긴 .part (P58)")
B = Box()
old_p = [B.olds[0] + ".part", "ohlcv_full_20200101.db.gz.part"]              # 지울 것: 우리 이름 + 하루 지남(배치 간격보다 조금 짧은 23시간)
stay = [B.olds[1] + ".part", "사진.part", "history_20200101.txt.part"]        # 둘 것: 방금 쓴 것 · 우리가 만든 이름이 아닌 것
for n in old_p + stay:
    (B.b / n).write_bytes(b"half")
for n in old_p + stay[1:] + B.olds:                                          # 앞 백업도 오래된 것으로 — 정식 백업까지 지우는 결함을 잡는다
    os.utime(B.b / n, (dt.datetime.now().timestamp() - 23 * 3600,) * 2)
rc, out = B.run(keep=10)
check("오래된 .part 만 치움 · 방금 쓴 것과 다른 이름은 둠 · 앞 백업 그대로 · 종료코드 0", lambda: rc == 0 and B.names() == sorted(B.olds + [B.new] + stay) and all((B.b / n).read_bytes() == b"old " + n.encode() for n in B.olds), (rc, B.names()))
(B.b / old_p[0]).write_bytes(b"half"); os.utime(B.b / old_p[0], (1, 1))
rc, out = B.run(keep=10)
check("백업을 건너뛰는 날에도 치움", lambda: rc == 0 and "건너뜀" in out and old_p[0] not in B.names(), (rc, out[-200:]))
if os.name == "nt":                                                          # 다른 프로그램이 잡고 있으면 못 지운다(윈도우)
    (B.b / old_p[0]).write_bytes(b"half"); os.utime(B.b / old_p[0], (1, 1)); (B.b / B.new).unlink()
    hold = open(B.b / old_p[0], "rb"); rc, out = B.run(keep=10); hold.close()
    check("못 지워도 백업은 성공 · 실패로 적지 않는다", lambda: rc == 0 and B.status()["ok"] is True and B.new in B.names() and "못 지움" in out, (rc, out[-300:]))
B.close()

print("\n" + (f"❌ 실패 {fails}건" if fails else "✅ test_backup_verified 통과"))
sys.exit(1 if fails else 0)
