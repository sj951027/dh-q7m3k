# -*- coding: utf-8 -*-
"""밀린 종가 복구 예행연습 — 운영 DB 에는 쓰지 않는다. 사본을 떠서 그 사본에서만 고치고, 확인하고, 되돌려 본다.

    python restore_dryrun.py [--witness 옛사본.db ...] [--keep]
운영 DB 에 적용하는 길은 일부러 만들지 않았다(RUNBOOK.md 의 승인 절차 뒤에 따로 붙인다)."""
import argparse
import hashlib
import shutil
import sqlite3
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import pandas as pd

import shift_core as sc
from guard import CloseGuard

FIX_SQL = f"""CREATE TABLE {sc.FIX_TABLE} (ticker TEXT NOT NULL, date TEXT NOT NULL, fetched_at TEXT,
    old_close REAL, new_close REAL, how TEXT, applied_at TEXT, PRIMARY KEY (ticker, date, applied_at))"""


def file_sha(path):
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def table_names(con):
    return [n for (n,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY 1")]


def diff_rows(path_a, path_b, table, skip=()):
    """두 DB 의 같은 표에서 서로 다른 행 수(한쪽에만 있는 행 포함). 수급표는 (종목, 날짜)로, 나머지는 저장된 자리(rowid)로 짝짓는다."""
    con = sc.open_ro(path_a)
    try:
        con.execute("ATTACH ? AS b", (Path(path_b).resolve().as_uri() + "?mode=ro",))
        cols = [r[1] for r in con.execute(f'PRAGMA main.table_info("{table}")')]
        if cols != [r[1] for r in con.execute(f'PRAGMA b.table_info("{table}")')]:
            return -1
        on = "x.ticker=y.ticker AND x.date=y.date" if table == "daily_flows" else "x.rowid=y.rowid"
        same = " AND ".join(f'x."{c}" IS y."{c}"' for c in cols if c not in skip)
        n = [con.execute(f'SELECT COUNT(*) FROM {db}."{table}"').fetchone()[0] for db in ("main", "b")]
        return max(n) - con.execute(f'SELECT COUNT(*) FROM main."{table}" x JOIN b."{table}" y ON {on} WHERE {same}').fetchone()[0]
    finally:
        con.close()


def diff_all(ex, path_a, path_b, skip_tables=()):
    """표마다 따로 프로세스에서 견준다 → {표: 나중에 받을 다른 행 수}. 표 목록이 다르면 그 표는 -1."""
    con_a, con_b = sc.open_ro(path_a), sc.open_ro(path_b)
    a, b = (set(table_names(c)) - set(skip_tables) for c in (con_a, con_b))
    con_a.close(), con_b.close()
    return {**{t: ex.submit(diff_rows, path_a, path_b, t) for t in a & b}, **{t: ex.submit(int, -1) for t in a ^ b}}


def zero(futures):
    return all(v.result() == 0 for v in futures.values())


def copy_locked(src, dst):
    """읽기 잠금을 쥔 채 파일을 그대로 복사한다 — 그동안 다른 프로그램은 쓰기를 끝낼 수 없다."""
    con = sc.open_ro(src)
    con.isolation_level = None
    try:
        con.execute("BEGIN")
        con.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
        shutil.copyfile(src, dst)
        con.execute("COMMIT")
    finally:
        con.close()


def quick_check(path):
    con = sc.open_ro(path)
    try:
        return con.execute("PRAGMA quick_check").fetchone()[0]
    finally:
        con.close()


def decided(p):
    """기록할 칸 = 값이 바뀌는 칸 + 바깥 증거(옛사본·시세표)로 '그대로 맞다'고 확인한 칸(다음 탐지 때 다시 묻지 않게)."""
    return p[p.changed | p.how.isin(["옛사본", "시세표"])]


def apply_plan(con, p, applied_at):
    """계획을 한 트랜잭션으로 적용한다. 계획을 세운 뒤 값이나 받은 시각이 바뀐 칸이 하나라도 있으면 전부 취소."""
    todo = decided(p)
    con.isolation_level = None
    con.execute("BEGIN IMMEDIATE")
    try:
        if not sc.has_table(con, sc.FIX_TABLE):
            con.execute(FIX_SQL)
        for r in todo.itertuples(index=False):
            new = None if pd.isna(r.new_close) else float(r.new_close)
            n = con.execute("UPDATE daily_flows SET close=? WHERE ticker=? AND date=? AND close IS ? AND fetched_at IS ?",
                            (new, r.ticker, r.date, float(r.old_close), r.fetched_at)).rowcount
            if n != 1:
                raise RuntimeError(f"계획 뒤에 바뀐 칸이 있다({r.ticker} {r.date}) — 전부 취소")
            con.execute(f"INSERT INTO {sc.FIX_TABLE} VALUES (?,?,?,?,?,?,?)", (r.ticker, r.date, r.fetched_at, float(r.old_close), new, r.how, applied_at))
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return len(todo)


def undo(con, applied_at):
    """적용을 거꾸로 돌린다. 그 사이 배치가 다시 쓴 칸은 건드리지 않고 기록에 남긴다. 반환 (되돌린 칸, 남긴 칸)."""
    con.isolation_level = None
    con.execute("BEGIN IMMEDIATE")
    try:
        rows = con.execute(f"SELECT ticker, date, fetched_at, old_close, new_close FROM {sc.FIX_TABLE} WHERE applied_at=?", (applied_at,)).fetchall()
        back = 0
        for t, d, at, old, new in rows:
            n = con.execute("UPDATE daily_flows SET close=? WHERE ticker=? AND date=? AND close IS ? AND fetched_at IS ?", (old, t, d, new, at)).rowcount
            if n:
                con.execute(f"DELETE FROM {sc.FIX_TABLE} WHERE ticker=? AND date=? AND applied_at=?", (t, d, applied_at))
            back += n
        if not con.execute(f"SELECT 1 FROM {sc.FIX_TABLE} LIMIT 1").fetchone():
            con.execute(f"DROP TABLE {sc.FIX_TABLE}")
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return back, len(rows) - back


def last_responses(path):
    """마지막 수집의 응답을 표에서 되살린다(종목 → 행 목록) — 재적재 시험용."""
    con = sc.open_ro(path)
    con.row_factory = sqlite3.Row
    try:
        out = {}
        for r in con.execute("SELECT * FROM daily_flows WHERE fetched_at=(SELECT MAX(fetched_at) FROM daily_flows "
                             "WHERE fetched_at NOT LIKE '%g') ORDER BY ticker, date DESC"):
            out.setdefault(r["ticker"], []).append({k: r[k] for k in r.keys() if k != "ticker"})
        return out
    finally:
        con.close()


def reingest(path, responses, guarded):
    """실제 kis_flows.upsert_flows 로 다시 적재한다(네트워크 없음). 반환 = 가드가 붙잡은 종목."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    import kis_flows
    con = sqlite3.connect(path)
    con.execute("PRAGMA synchronous=OFF")
    con.execute("PRAGMA journal_mode=MEMORY")       # upsert_flows 가 종목마다 commit 한다 — 사본이라 안전보다 속도
    guard = CloseGuard(con)
    try:
        for t, rows in responses.items():
            kis_flows.upsert_flows(con, t, guard.filter(t, rows) if guarded else rows)
    finally:
        con.close()
    return guard.held


def rescan(path, prices):
    con = sc.open_ro(path)
    try:
        return sc.plan(sc.classify(sc.load_flows(con), prices, sc.load_fixed(con))[0])
    finally:
        con.close()


def check_values(path, p, wit):
    """사본에 실제로 들어간 값이 맞나 — 계획과 따로, 바깥 값과 견준다. 반환 (견준 칸, 틀린 칸).
      옛 사본의 정상 값: 안쪽으로 되돌린 칸 · 시세표 종가(9/10 까지): 구간마다 한 배수로 맞아야 한다."""
    con = sc.open_ro(path)
    now = pd.read_sql("SELECT ticker, date, close FROM daily_flows", con).set_index(["ticker", "date"]).close
    con.close()
    s = p[p.how == "안쪽"].copy()
    key = pd.MultiIndex.from_frame(s[["ticker", "date"]])
    s["now"] = now.reindex(key).to_numpy(float)
    seen, bad = pd.Series(False, s.index), pd.Series(False, s.index)
    for w in wit:
        v = pd.Series(w.reindex(key).to_numpy(float), s.index)
        seen |= v.notna()
        bad |= v.notna() & ~((s.now - v).abs() <= sc.TOL)
    use = (s.px > 0) & (s.vol > 0) & (s.date <= sc.OFFICIAL_UNTIL)
    k = (s.now / s.px).where(use).groupby(s.block).transform("median")
    use &= use.groupby(s.block).transform("sum") >= 3
    return int((seen | use).sum()), int((bad | (use & ~((s.now - s.px * k).abs() <= 1.01))).sum())


def rehearse(src, work, witnesses=(), log=print):
    """반환 = {확인 이름: 통과 여부}. src 는 읽기 전용으로만 연다."""
    src, work = Path(src).resolve(), Path(work).resolve()
    if work == src.parent or work in src.parents or list(src.parent.glob(src.name + "-*")):
        raise RuntimeError("작업 폴더가 운영 DB 폴더이거나, 운영 DB 를 누가 쓰는 중이다(-journal/-wal)")
    t0, say = time.time(), log
    log = lambda m: say(f"[{time.time() - t0:3.0f}초] {m}")
    res, stat0 = {}, (src.stat().st_size, src.stat().st_mtime_ns)
    backup, copy, fixed = work / "backup.db", work / "copy.db", work / "fixed.db"
    copy_locked(src, backup)
    shutil.copyfile(backup, copy)
    with ProcessPoolExecutor(4) as ex:
        sha_src, sha0, good = ex.submit(file_sha, src), ex.submit(file_sha, backup), ex.submit(quick_check, backup)
        wit = [ex.submit(sc.witness_from_copy, w) for w in witnesses]
        con = sc.open_ro(backup)
        prices = sc.load_prices(con)
        f = sc.classify(sc.load_flows(con), prices, sc.load_fixed(con))[0]
        con.close()
        wit = [w.result() for w in wit]
        p = sc.plan(f, wit)
        todo = p[p.changed]
        log(f"백업 {backup.stat().st_size / 1e6:,.0f}MB · sha256 {sha0.result()[:16]}…")
        log(f"계획: 밀린 응답이 쓴 칸 {len(p):,} · 고칠 칸 {len(todo):,}({todo.ticker.nunique()}종목) — " + " · ".join(f"{k} {v:,}" for k, v in todo.how.value_counts().items()))
        held_cells, unsure = int((p.how == "보류").sum()), int((f.kind == "못가림").sum())
        log(f"사람이 볼 칸: 보류 {held_cells:,} · 못가림 {unsure:,}")
        res["백업이 온전하고 원본과 지문이 같다"] = good.result() == "ok" and sha_src.result() == sha0.result()

        con = sqlite3.connect(copy)
        apply_plan(con, p, "dryrun")
        con.close()
        others = diff_all(ex, copy, backup, ("daily_flows", sc.FIX_TABLE))
        rest, again = ex.submit(diff_rows, copy, backup, "daily_flows", ("close",)), rescan(copy, prices)
        con = sc.open_ro(copy)
        con.execute("ATTACH ? AS b", (backup.as_uri() + "?mode=ro",))
        diff = set(con.execute("SELECT a.ticker, a.date FROM daily_flows a JOIN b.daily_flows o USING(ticker, date) WHERE a.close IS NOT o.close"))
        con.close()
        res["수급표 말고 다른 표는 그대로"] = zero(others)
        res["수급표의 종가 말고 다른 칸은 그대로"] = rest.result() == 0
        res["바뀐 칸 = 계획한 칸"] = diff == set(zip(todo.ticker, todo.date))
        n, bad = check_values(copy, p, wit)
        log(f"되돌린 값 확인: 바깥 값과 견줄 수 있는 {n:,}칸 중 틀린 칸 {bad:,}")
        res["되돌린 값이 바깥 값(옛 사본·시세표)과 맞다"] = n > 0 and bad == 0
        res["사람이 볼 칸 없음(보류·못가림 0)"] = held_cells == unsure == 0
        res["다시 탐지하면 고칠 칸 0"] = int(again.changed.sum()) == 0

        log("적용·견주기 끝")
        # 재적재: 복구만 한 사본(fixed)과 견준다. 그다음 fixed 에는 가드 없이 적재해 무엇이 다시 밀리는지 센다
        shutil.copyfile(copy, fixed)
        resp = last_responses(backup)
        held = reingest(copy, resp, True)
        res["가드를 켜고 마지막 응답을 다시 적재하면 0-diff"] = diff_rows(copy, fixed, "daily_flows") == 0
        reingest(fixed, resp, False)
        log(f"재적재: 마지막 응답 {len(resp):,}종목 · 가드가 붙잡은 종목 {sum(map(len, held.values()))} · 가드 없이 다시 적재하면 종가가 도로 바뀌는 칸 {diff_rows(fixed, copy, 'daily_flows'):,}")

        con = sqlite3.connect(copy)
        back, left = undo(con, "dryrun")
        con.close()
        res["되돌리면 원본과 내용이 같다"] = left == 0 and back == len(decided(p)) and zero(diff_all(ex, copy, backup))
        shutil.copyfile(backup, copy)
        sha2, now = ex.submit(file_sha, copy), ex.submit(file_sha, src)
        res["백업 파일로 되돌리면 지문이 같다"] = sha2.result() == sha0.result()
        res["운영 DB 는 그대로"] = (src.stat().st_size, src.stat().st_mtime_ns) == stat0 and now.result() == sha_src.result()
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(sc.default_db()))
    ap.add_argument("--witness", nargs="*", default=[], help="밀리기 전 ohlcv.db 사본(압축을 푼 것)")
    ap.add_argument("--keep", action="store_true", help="임시 사본을 지우지 않는다")
    a = ap.parse_args(argv)
    now = datetime.now()
    if now.weekday() < 5 and "2000" <= now.strftime("%H%M") <= "2230":
        raise SystemExit("평일 20:00~22:30 은 배치 시간이다 — 복사하는 동안 배치의 쓰기를 막을 수 있어 돌리지 않는다")
    t = time.time()
    work = Path(tempfile.mkdtemp(prefix="flows_shift_dryrun_"))
    try:
        res = rehearse(a.db, work, a.witness)
    finally:
        if a.keep:
            print("임시 사본:", work)
        else:
            shutil.rmtree(work, ignore_errors=True)
    for k, v in res.items():
        print(("통과 " if v else "실패 ") + k)
    print(f"{time.time() - t:.0f}초 · 운영 DB 쓰기 0")
    return 0 if all(res.values()) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
