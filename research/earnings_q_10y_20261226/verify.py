# -*- coding: utf-8 -*-
"""earnings_q_10y 정합성·미래 참조 검사 (2026-12-26 · 읽기 전용 · 수익 없음)

가. 불변식: 건수 항등식 · 결산말 < 원본 접수일 ≤ +130일 · 접수일이 연장 신고일이 아님 · avail_dt ≥ rcept_dt · 저장된 표 = 다시 만든 표(0-diff)
나. 시점 되돌리기(전수): 행마다 '그 행의 날짜까지 접수된 공시·값만' 남기고 표를 다시 만들어 같은 값이 나오는지.
    strict_pit=1 은 원본 접수일로, 0 은 avail_dt 로 자른다. 0 인 행을 원본 접수일로 자르면 재현되지 않아야 한다(검사가 살아 있다는 증거).
    ※ 이 시험은 표와 같은 날짜·같은 함수를 쓰므로 '날짜 자체가 틀린 것'은 못 잡는다 → 가6(접수번호 날짜)과 따로 짠 재계산(메모 §4)이 그 몫이다.
다. 일부러 넣은 잘못(연장 신고서를 원본으로 봄)을 검사가 잡는지.
라. 바깥 대조: 운영 earnings.db 의 같은 행(값·접수일) · 다음 해 보고서가 적은 '전년 같은 분기'와의 일치.
사용: python -X utf8 research/earnings_q_10y_20261226/verify.py [--db 경로] [--workers 4] [--part 1|2]   (1 = 가·라, 2 = 나·다 — 둘을 동시에 돌리면 빠르다 · 안 주면 전부)
"""
import argparse, collections as C, multiprocessing as mp, sqlite3, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.dont_write_bytecode = True
import build as B     # noqa: E402

VAL = ("rcept_dt", "q_op", "q_op_prev", "equity", "fs", "value_dt", "avail_dt", "strict_pit")
FAR = "99999999"


def table(db):
    con = B.open_ro(db); con.row_factory = sqlite3.Row
    rows = {(r["ticker"], r["year"], r["reprt"]): dict(r) for r in con.execute("SELECT * FROM earnings_q_10y")}
    exc = {(t, y, r): why for t, y, r, why in con.execute("SELECT * FROM excluded")}
    con.close(); return rows, exc


def one_ticker(job):
    """한 종목의 모든 행을 각자의 날짜로 잘라 다시 만든다 → Counter, 어긋난 예."""
    tick, rows, rep, fil, bug = job; c, ex = C.Counter(), []
    dt = {k: (B.value_date(fil[d["rcept_no"]], d["rcept_no"]) if d["rcept_no"] in fil else FAR) for k, d in rep.items()}
    idx = B.index_filings(fil) if bug else None

    def rebuilt(key, cut):
        f2 = {rc: f for rc, f in fil.items() if f.dt <= cut}
        r2 = {k: d for k, d in rep.items() if dt[k] <= cut and key[1] - 1 <= k[1] <= key[1]}
        if key not in r2:
            return None
        got = [r for r in B.build(r2, {}, f2)[0] if (r["ticker"], r["year"], r["reprt"]) == key]
        return got[0] if got else None

    for key, r in rows.items():
        cut = r["rcept_dt"]
        if bug:                                         # 옛 규칙: 연장 신고서도 원본으로
            e = idx[(tick, B.KIND[key[2]], f"{key[1]}{B.MM[key[2]]}")]["ext"]
            if not e or e >= cut:
                continue
            g = rebuilt(key, e); c["bug_rows"] += 1; c["bug_caught"] += int(g is None); continue
        g = rebuilt(key, cut); same = g is not None and all(g[v] == r[v] for v in VAL)
        if r["strict_pit"]:
            c["strict"] += 1; c["strict_same"] += same
            if not same: ex.append((key, r["rcept_dt"], None if g is None else {v: (r[v], g[v]) for v in VAL if g[v] != r[v]}))
        else:
            c["late"] += 1; c["late_reproduced_at_orig"] += same
            g = rebuilt(key, r["avail_dt"]); ok = g is not None and all(g[v] == r[v] for v in VAL); c["late_same_at_avail"] += ok
            if not ok: ex.append((key, "avail", r["avail_dt"], None if g is None else {v: (r[v], g[v]) for v in VAL if g[v] != r[v]}))
    return c, ex


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--db", default=str(B.OUT)); ap.add_argument("--workers", type=int, default=4); ap.add_argument("--part", type=int, choices=(1, 2)); a = ap.parse_args(); t0 = time.time(); fail = []

    def check(name, ok, info=""):
        print(("PASS " if ok else "FAIL ") + name, info); fail.extend([] if ok else [name])

    rows, exc = table(a.db); fil = B.load_filings(); rep, bad = B.load_reports()
    if a.part != 2:
        invariants(a, rows, exc, fil, rep, bad, check)
    if a.part != 1:
        truncation(a, rows, fil, rep, check)
    print(f"{time.time() - t0:.0f}s ·", "모두 통과" if not fail else f"실패 {fail}")
    return bool(fail)


def invariants(a, rows, exc, fil, rep, bad, check):
    again, exc2 = B.build(rep, bad, fil)
    check("가1 본 표 + 빠짐 = 입력", len(rows) + len(exc) == len(rep) + len(bad) and not set(rows) & set(exc), f"{len(rows):,} + {len(exc):,} = {len(rep) + len(bad):,}")
    check("가2 저장된 표 = 다시 만든 표", {(r["ticker"], r["year"], r["reprt"]): r for r in again} == rows and dict(exc2) == exc)
    check("가3 결산말 < 원본 접수일 ≤ +130일", all(B.EI.in_filing_window(f"{y}{B.MM[r]}", v["rcept_dt"]) for (_, y, r), v in rows.items()))
    ext = [k for k, v in rows.items() if v["ext_dt"]]
    names = C.defaultdict(list)
    for f in fil.values():
        names[(f.stock, f.kind, f.ym, f.dt)].append(f.name)
    check("가4 접수일에 연장·정정 아닌 보고서 행이 실제로 있음", all(any("연장" not in n and "정정" not in n for n in names[(t, B.KIND[r], f"{y}{B.MM[r]}", v["rcept_dt"])]) for (t, y, r), v in rows.items()), f"연장 신고가 있던 행 {len(ext)}")
    check("가5 avail_dt ≥ max(rcept_dt, value_dt) · strict 정의", all(v["avail_dt"] >= max(v["rcept_dt"], v["value_dt"]) and v["strict_pit"] == int(v["avail_dt"] == v["rcept_dt"]) for v in rows.values()))

    con = B.open_ro(a.db); rno = {(t, y, r): n for t, y, r, n in con.execute("SELECT ticker, year, reprt, rcept_no FROM raw_op")}; con.close()
    late = [k for k, v in rows.items() if max(rno[(k[0], int(u[:4]), u[4:])][:8] for u in v["used"].split(",")) > v["avail_dt"]]
    check("가6 쓴 보고서의 접수번호 날짜(목록과 다른 근거) ≤ avail_dt", not late, f"어긋남 {len(late)} {late[:3]}")
    known = {("001740", 2017, "Q3"), ("002880", 2026, "H1"), ("007720", 2024, "Q3"), ("032080", 2019, "Q3"), ("032680", 2022, "Y"), ("039230", 2021, "Y"), ("058820", 2024, "Q1"), ("065150", 2023, "Y"), ("069330", 2020, "Q1"),
             ("073540", 2024, "Q1"), ("102260", 2017, "H1"), ("144620", 2020, "Q1"), ("263540", 2022, "H1"), ("311390", 2022, "Y"), ("323350", 2024, "H1"), ("001740", 2017, "Y"), ("007720", 2024, "Y"), ("032080", 2019, "Y"), ("058820", 2024, "H1"), ("073540", 2024, "H1")}
    check("가7 따로 찾은 단위 오류 20행이 표에 없음", not known & set(rows), f"남은 것 {sorted(known & set(rows))}")

    outside(rows)


def truncation(a, rows, fil, rep, check):
    # 종목별로 쪼갠다
    byr, byd, byf = C.defaultdict(dict), C.defaultdict(dict), C.defaultdict(dict)
    for k, v in rows.items(): byr[k[0]][k] = v
    for k, v in rep.items(): byd[k[0]][k] = v
    for rc, f in fil.items(): byf[f.stock][rc] = f
    jobs = [(t, byr[t], byd[t], byf[t], bug) for bug in (0, 1) for t in byr]
    c, ex = C.Counter(), []
    with mp.Pool(a.workers) as pool:
        for ci, ei in pool.imap_unordered(one_ticker, jobs, chunksize=40):
            c += ci; ex += ei
    check("나1 strict 행 전부가 원본 접수일까지의 자료로 재현(미래 참조 0건)", c["strict"] == c["strict_same"] == sum(v["strict_pit"] for v in rows.values()), f"{c['strict_same']:,}/{c['strict']:,}")
    check("나2 늦은 값 행 전부가 avail_dt 까지의 자료로 재현", c["late_same_at_avail"] == c["late"], f"{c['late_same_at_avail']:,}/{c['late']:,}")
    check("나3 늦은 값 행은 원본 접수일로는 재현 안 됨(검사가 살아 있음)", c["late_reproduced_at_orig"] == 0, f"{c['late_reproduced_at_orig']}/{c['late']:,}")
    check("다 일부러 넣은 잘못(연장 신고일)을 전부 잡음", c["bug_rows"] > 0 and c["bug_caught"] == c["bug_rows"], f"{c['bug_caught']}/{c['bug_rows']}")
    for e in ex[:10]: print("   어긋남:", e)


def outside(rows):
    # 라: 바깥 대조
    con = B.open_ro(B.REPO.parent / "dh-q7m3k-data" / "earnings.db"); d = C.Counter(); dx = []
    for t, y, r, dt, q, qp, s in con.execute("SELECT ticker, year, reprt, rcept_dt, q_op, q_op_prev, source FROM earnings_q"):
        v = rows.get((t, int(y), r)); tag = "incr" if str(s).startswith("incr") else "backfill"
        if v is None:
            d[tag, "표에 없음"] += 1; continue
        same_v = v["q_op"] == q and v["q_op_prev"] == qp; d[tag, "값 같음" if same_v else "값 다름"] += 1
        if v["rcept_dt"] != dt: d[tag, "접수일 다름", "연장" if v["ext_dt"] == dt else "그 밖"] += 1
        if not same_v: dx.append(((t, y, r), q, v["q_op"], qp, v["q_op_prev"], s))
    con.close(); print("라1 운영 earnings.db 와:", dict(d)); [print("   ", x) for x in dx[:6]]
    n = C.Counter()
    for (t, y, r), v in rows.items():
        w = rows.get((t, y + 1, r))
        if w and w["fs"] == v["fs"] and w["prev_src"] != "py":
            a_, b_ = v["q_op"], w["q_op_prev"]; n["짝"] += 1; n["±1% 일치"] += abs(a_ - b_) <= max(1e6, .01 * abs(a_)); n["부호 다름"] += (a_ > 0) != (b_ > 0)
    print("라2 올해 값 ↔ 다음 해 보고서의 전년 값:", dict(n))


if __name__ == "__main__":
    sys.exit(main())
