# -*- coding: utf-8 -*-
"""qc_lib.py — 파싱 점검 공통(바깥 연결 막기 · 기존 DB 읽기 전용). 시세 DB 를 열지 않는다."""
import socket, sqlite3, sys
from pathlib import Path
def _no(*a, **k): raise RuntimeError("바깥 연결 금지")
socket.socket.connect = _no; socket.socket.connect_ex = _no; socket.create_connection = _no; socket.getaddrinfo = _no
QC = Path(__file__).resolve().parent; KR = QC.parent
sys.path.insert(0, str(KR))
def ro(name):
    p = KR / name
    if Path(str(p) + "-wal").exists() and Path(str(p) + "-wal").stat().st_size: raise RuntimeError("WAL 남음: " + name)
    c = sqlite3.connect("file:%s?mode=ro&immutable=1" % p.as_posix(), uri=True); c.execute("PRAGMA query_only=ON"); return c
