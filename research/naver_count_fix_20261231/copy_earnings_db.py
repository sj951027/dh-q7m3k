# -*- coding: utf-8 -*-
"""10년 분기 실적 표(earnings_q_10y.db) 사본 한 벌(2026-12-31 사용자 요청 · P57 도구와 같은 방법): 바이트 그대로 복사하고 크기·행 수·SHA-256·quick_check 를 원본과 대조한다.
원본은 읽기 전용(mode=ro)으로만 연다. 사본이 이미 있으면 덮어쓰지 않는다. --verify 는 복사 없이 대조만.
사용: python -X utf8 research/naver_count_fix_20261231/copy_earnings_db.py [--verify]"""
import hashlib, os, shutil, sqlite3, sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "dart_history" / "earnings_q_10y.db"
DST = Path.home() / "내 드라이브" / "screener" / "backup" / "earnings_q_10y.db"


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def look(p):
    con = sqlite3.connect(p.as_uri() + "?mode=ro&immutable=1", uri=True)   # immutable: 옆에 -shm/-wal 파일을 만들지 않는다
    try:
        con.execute("PRAGMA query_only=1")
        tabs = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        rows = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tabs}
        return rows, con.execute("PRAGMA quick_check").fetchone()[0]
    finally:
        con.close()


side = [s for s in ("-wal", "-journal", "-shm") if Path(str(SRC) + s).exists()]
if side:
    sys.exit(f"멈춤: 원본 옆에 {side} 가 있다(쓰는 중일 수 있음)")
st0, h0 = SRC.stat(), sha(SRC)
if "--verify" not in sys.argv:
    if DST.exists():
        sys.exit("멈춤: 사본이 이미 있다 — 덮어쓰지 않는다(--verify 로 대조만)")
    if shutil.disk_usage(DST.parent).free < 2 * st0.st_size:
        sys.exit("멈춤: 빈 자리 부족")
    with open(SRC, "rb") as a, open(DST, "xb") as b:
        shutil.copyfileobj(a, b, 1 << 22); b.flush(); os.fsync(b.fileno())
    shutil.copystat(SRC, DST)
(r0, q0), (r1, q1) = look(SRC), look(DST)
st1, h1, h0b = DST.stat(), sha(DST), sha(SRC)
out = [f"# earnings_q_10y 사본 대조 — {datetime.now():%Y-%m-%d %H:%M}", "", "| | 원본 | 사본 | 같은가 |", "|---|---|---|---|",
       f"| 크기(B) | {st0.st_size:,} | {st1.st_size:,} | {'같음' if st0.st_size == st1.st_size else '다름'} |",
       f"| SHA-256 | `{h0}` | `{h1}` | {'같음' if h0 == h1 else '다름'} |"]
out += [f"| 행 수 `{t}` | {r0[t]:,} | {r1.get(t, -1):,} | {'같음' if r0[t] == r1.get(t) else '다름'} |" for t in r0]
out += [f"| `quick_check` | {q0} | {q1} | {'같음' if q0 == q1 == 'ok' else '다름'} |",
        f"| 원본 SHA-256(복사 뒤 다시) | `{h0b}` | — | {'그대로' if h0b == h0 else '바뀜'} |"]
ok = st0.st_size == st1.st_size and h0 == h1 == h0b and r0 == r1 and q0 == q1 == "ok"
out += ["", f"원본 `research/dart_history/earnings_q_10y.db` · 사본 `내 드라이브\\screener\\backup\\earnings_q_10y.db` · 결과 **{'모두 일치' if ok else '불일치 있음'}**"]
(HERE / "earnings_copy_table.md").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
print("\n".join(out)); sys.exit(0 if ok else 1)
