# -*- coding: utf-8 -*-
"""백업 1세트(최신 history + 최신 ohlcv_full)를 임시 폴더에 복사해 실제로 열어 보고 단계별 시간을 잰다.

읽기 전용: 백업 폴더와 운영 DB 는 읽기만 한다(운영 DB 는 mode=ro + query_only). 푼 파일은 임시 폴더에 두고 끝나면 지운다.
폴더 경로는 출력하지 않는다(저장소가 공개라서). 점수·수익 값도 출력하지 않는다 — 행 수와 같음/다름만.
실행: python -X utf8 verify_backup_set.py <백업 폴더> <임시 폴더> [--all]
  --all = 남아 있는 gz 전부(운영 DB 와의 대조 없이 풀기 + quick_check 만). 셋씩 나란히.
"""
import gzip
import hashlib
import shutil
import sqlite3
import sys
import tempfile
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIVE = {"history": ROOT / "history.db", "ohlcv": ROOT.parent / "dh-q7m3k-data" / "ohlcv.db"}
MUST = {"history": "stage3_final", "ohlcv": "daily_ohlcv"}


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def ro(p):
    c = sqlite3.connect(f"{Path(p).resolve().as_uri()}?mode=ro", uri=True)
    c.execute("PRAGMA query_only=1")
    return c


def counts(p):
    c = ro(p)
    try:
        return {t: c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()}
    finally:
        c.close()


def check(src, tmp, must):
    """복사 → 풀기(gzip CRC) → quick_check. 반환 (결과, 단계별 초, 푼 파일)."""
    t, out = {}, Path(tmp) / (src.name[:-3])
    gz = Path(tmp) / src.name
    a = time.perf_counter(); shutil.copyfile(src, gz); t["복사"] = time.perf_counter() - a
    try:
        a = time.perf_counter()
        with gzip.open(gz, "rb") as f, open(out, "wb") as g:
            shutil.copyfileobj(f, g, 1 << 20)
        t["풀기(CRC)"] = time.perf_counter() - a
        a = time.perf_counter(); c = ro(out)
        try:
            r = c.execute("PRAGMA quick_check(1)").fetchone()[0]
            has = c.execute(f"SELECT 1 FROM {must} LIMIT 1").fetchone()
        finally:
            c.close()
        t["quick_check"] = time.perf_counter() - a
        return ("ok" if r == "ok" and has else f"나쁨: {str(r)[:60]}"), t, out
    except (OSError, EOFError, zlib.error, sqlite3.Error) as e:
        return f"못 엶: {type(e).__name__}", t, out
    finally:
        gz.unlink(missing_ok=True)


def main():
    bdir, base = Path(sys.argv[1]), Path(sys.argv[2])
    tmp = Path(tempfile.mkdtemp(prefix="bkcheck_", dir=base))
    try:
        if "--all" in sys.argv:
            files = sorted(bdir.glob("history_*.db.gz")) + sorted(bdir.glob("ohlcv_full_*.db.gz"))

            def one(p):
                res, t, out = check(p, tmp, MUST[p.name.split("_")[0]])
                out.unlink(missing_ok=True)
                return f"{p.name} | {res} | {sum(t.values()):.1f}초"
            a = time.perf_counter()
            with ThreadPoolExecutor(3) as ex:
                for line in ex.map(one, files):
                    print(line, flush=True)
            print(f"모두 {len(files)}개 · 벽시계 {time.perf_counter() - a:.1f}초(셋씩 나란히)")
            return
        for kind, pat in (("history", "history_*.db.gz"), ("ohlcv", "ohlcv_full_*.db.gz")):
            p = sorted(bdir.glob(pat))[-1]
            res, t, out = check(p, tmp, MUST[kind])
            print(f"\n[{p.name}] {res} · 압축 {p.stat().st_size / 1048576:.1f}MB → 푼 것 {out.stat().st_size / 1048576:.1f}MB")
            print("  " + " · ".join(f"{k} {v:.1f}초" for k, v in t.items()) + f" · 합 {sum(t.values()):.1f}초")
            a = time.perf_counter(); b, l = counts(out), counts(LIVE[kind])
            same = [k for k in b if b[k] == l.get(k)]
            print(f"  표 {len(b)}개 · 운영 DB 와 행 수가 같은 표 {len(same)}개 · 운영에만 있는 표 {sorted(set(l) - set(b))} ({time.perf_counter() - a:.1f}초)")
            for k in b:
                if b[k] != l.get(k):
                    print(f"    다름 {k}: 백업 {b[k]:,} / 운영 {l.get(k)}")
            print("  운영 파일과 지문(sha256):", "같음" if sha(out) == sha(LIVE[kind]) else "다름")
            out.unlink(missing_ok=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
