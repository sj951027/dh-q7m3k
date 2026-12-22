# -*- coding: utf-8 -*-
"""이슈 #9 — upsert_short 고친 안의 전후 대조 (DB 사본 · 읽기 전용 원본 · 네트워크 없음 · 2026-12-22).

§0 (결과 전에 고정)
- 원본 DB 는 mode=ro 로 열어 short_flows 표만 사본 셋(원본 그대로 O · 옛 함수 A · 고친 함수 B)으로 복사한다.
  사본은 인자로 받은 폴더(스크래치)에 만든다. 운영 DB·운영 코드는 안 건드린다.
- 옛 함수는 kis_flows.py 를 import 하지 않고(부작용·.env 회피) 파일 글에서 upsert_short 정의만 떼어 실행한다.
- KIS 를 부르지 않는다 → 넣는 값(payload)은 **모의**다:
  [가] 내일 배치 흉내: 종목마다 조회 창(20260924~) 안의 지금 DB 행을 그대로 다시 넣되,
       신용 값은 '최근 30건' 흉내로 가장 오래된 신용 날짜(20261106) 하루와 그 앞을 비운다(API 가 안 준 것처럼).
       공매도·대차 값은 DB 값 그대로.
  [나] 값이 바뀌어 오는 경우: 표본 종목 50개에 공매도·대차·신용(빈 값 아님) 값을 바꿔 넣고,
       새 날짜(20261223) 행과 새 종목(ZZ0001) 행을 넣는다.
- 통과 조건(완화 없음):
  1. A 와 B 의 공매도·대차·fetched_at 칸이 전 행에서 같다(다른 칸 0).
  2. B 의 공매도·대차 칸이 '넣은 값'과 같다(= 종전 동작).
  3. B 에서 신용 값이 '있다가 없어진' 행 0. A 에서는 > 0(버그 재현).
  4. A 와 B 가 다른 칸은 전부 'A 는 빈 값 · B 는 원본 값'인 신용 칸뿐이다.
  5. 새 신용 값이 비어 있지 않으면 A·B 모두 새 값이다([나]).
  6. 행 수·(신규, 재기록) 반환값이 A·B 같다.
- 기대: 여섯 다 통과. A 가 잃는 신용 행은 20261106 의 약 2,430 + 그 앞 날짜의 하루 30~35행.
"""
import ast, os, shutil, sqlite3, sys, importlib.util

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.path.join(REPO, "..", "dh-q7m3k-data", "ohlcv.db")
WORK = sys.argv[1]
os.makedirs(WORK, exist_ok=True)
D1 = "20260924"           # 내일(12/23) 기준 조회 창 시작 = 90 달력일 전(--short-days 40 × 2 + 10)
CUT = "20261106"          # 이 날짜와 그 앞의 신용은 '안 온 것'으로
FETCHED = "20261223_2030"
SHORT = ["short_qty", "short_vol_ratio", "short_val"]
CRED = ["credit_bal_qty", "credit_bal_amt", "credit_bal_rate"]
LOAN = ["loan_bal_qty", "loan_bal_amt", "loan_chg"]
ALL = SHORT + CRED + LOAN


def load_old():
    src = open(os.path.join(REPO, "kis_flows.py"), encoding="utf-8").read()
    tree = ast.parse(src)
    ns = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "SHORT_COLS" for t in node.targets):
            exec(compile(ast.Module([node], []), "kis_flows.py", "exec"), ns)
        if isinstance(node, ast.FunctionDef) and node.name == "upsert_short":
            exec(compile(ast.Module([node], []), "kis_flows.py", "exec"), ns)
    assert ns["SHORT_COLS"] == ALL, ns["SHORT_COLS"]
    return ns["upsert_short"]


def load_new():
    p = os.path.join(os.path.dirname(__file__), "patched_upsert_short.py")
    spec = importlib.util.spec_from_file_location("patched", p)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    assert m.SHORT_COLS == ALL
    return m.upsert_short


def make_copy(name):
    p = os.path.join(WORK, name)
    if os.path.exists(p):
        os.remove(p)
    con = sqlite3.connect(p)
    src = sqlite3.connect("file:" + os.path.abspath(SRC).replace("\\", "/") + "?mode=ro", uri=True)
    sql = src.execute("SELECT sql FROM sqlite_master WHERE name='short_flows'").fetchone()[0]
    con.execute(sql)
    cols = ["ticker", "date"] + ALL + ["fetched_at"]
    rows = src.execute(f"SELECT {','.join(cols)} FROM short_flows").fetchall()
    con.executemany(f"INSERT INTO short_flows ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", rows)
    con.commit()
    src.close()
    return con


def build_payloads(con):
    """[가]+[나] 모의 payload. {ticker: {date: {col: val}}} — 실제 _merge_by_date 처럼 없는 칸은 키가 없다."""
    rows = con.execute(
        f"SELECT ticker,date,{','.join(ALL)} FROM short_flows WHERE date>=? ORDER BY ticker,date", (D1,)).fetchall()
    pay = {}
    for r in rows:
        tk, dt = r[0], r[1]
        vals = dict(zip(ALL, r[2:]))
        d = {}
        for c in SHORT + LOAN:
            if vals[c] is not None:
                d[c] = vals[c]
        if dt > CUT:
            for c in CRED:
                if vals[c] is not None:
                    d[c] = vals[c]
        pay.setdefault(tk, {})[dt] = d
    tickers = sorted(pay)
    sample = tickers[::max(1, len(tickers) // 50)][:50]
    changed = []
    for tk in sample:
        dts = sorted(pay[tk])
        late = [d for d in dts if d > CUT]
        if not late:
            continue
        dt = late[len(late) // 2]
        pay[tk][dt]["short_qty"] = 123456.0
        pay[tk][dt]["loan_bal_qty"] = 654321.0
        pay[tk][dt]["credit_bal_rate"] = 9.87          # 빈 값 아닌 새 신용 값
        pay[tk]["20261223"] = {"short_qty": 1.0, "short_vol_ratio": 0.5, "short_val": 2.0,
                               "loan_bal_qty": 3.0, "loan_bal_amt": 4.0, "loan_chg": 5.0}
        changed.append((tk, dt))
    pay["ZZ0001"] = {"20261222": {"short_qty": 7.0}, "20261223": {"short_qty": 8.0, "credit_bal_rate": 1.5}}
    return pay, changed


def run(con, fn, pay):
    n_new = n_rep = 0
    for tk in sorted(pay):
        a, b = fn(con, tk, pay[tk], FETCHED)
        n_new += a; n_rep += b
    return n_new, n_rep


def table(con):
    return {(r[0], r[1]): r[2:] for r in con.execute(
        f"SELECT ticker,date,{','.join(ALL)},fetched_at FROM short_flows")}


def main():
    old_fn, new_fn = load_old(), load_new()
    O = make_copy("short_O.db"); A = make_copy("short_A.db"); B = make_copy("short_B.db")
    pay, changed = build_payloads(O)
    n_payload_rows = sum(len(v) for v in pay.values())
    ra = run(A, old_fn, pay); rb = run(B, new_fn, pay)
    tO, tA, tB = table(O), table(A), table(B)
    iC = [ALL.index(c) for c in CRED]
    iN = [ALL.index(c) for c in SHORT + LOAN] + [len(ALL)]     # 공매도·대차 + fetched_at

    print(f"원본 행 {len(tO):,} · 모의로 넣은 행 {n_payload_rows:,}(종목 {len(pay):,} · 창 {D1}~) · 값 바꾼 표본 {len(changed)}")
    print(f"반환(신규, 재기록): 옛 {ra} · 고친 {rb} · 행 수 옛 {len(tA):,} · 고친 {len(tB):,}")
    ok = []

    # 1. A 대 B — 공매도·대차·fetched_at
    d1 = sum(1 for k in tA for i in iN if tA[k][i] != tB[k][i]) if tA.keys() == tB.keys() else -1
    print(f"[1] 옛 대 고친 — 공매도·대차·fetched_at 다른 칸: {d1}")
    ok.append(d1 == 0)

    # 2. B 의 공매도·대차 = 넣은 값
    d2 = 0
    for tk, bd in pay.items():
        for dt, vals in bd.items():
            row = tB[(tk, dt)]
            for c in SHORT + LOAN:
                if row[ALL.index(c)] != vals.get(c):
                    d2 += 1
    print(f"[2] 고친 쪽 공매도·대차 칸이 넣은 값과 다른 칸: {d2} (검사한 칸 {n_payload_rows * 6:,})")
    ok.append(d2 == 0)
    # 2-1. 창 밖 행은 손대지 않았나(둘 다)
    out_a = sum(1 for k in tO if k[1] not in pay.get(k[0], {}) and tA[k] != tO[k])
    out_b = sum(1 for k in tO if k[1] not in pay.get(k[0], {}) and tB[k] != tO[k])
    print(f"[2-1] 넣지 않은 행이 달라진 수: 옛 {out_a} · 고친 {out_b}")
    ok.append(out_a == 0 and out_b == 0)

    # 3. 신용이 있다가 없어진 행
    lost_a = [k for k in tO if any(tO[k][i] is not None and tA[k][i] is None for i in iC)]
    lost_b = [k for k in tO if any(tO[k][i] is not None and tB[k][i] is None for i in iC)]
    by_date = {}
    for k in lost_a:
        by_date[k[1]] = by_date.get(k[1], 0) + 1
    top = sorted(by_date.items(), key=lambda x: -x[1])[:3]
    print(f"[3] 신용 값이 있다가 없어진 행: 옛 {len(lost_a):,}(날짜 {len(by_date)}개 · 많은 날 {top}) · 고친 {len(lost_b)}")
    ok.append(len(lost_b) == 0 and len(lost_a) > 0)

    # 4. A 대 B 가 다른 칸의 종류
    diff_cells = [(k, i) for k in tA for i in range(len(ALL) + 1) if tA[k][i] != tB[k][i]]
    bad = [(k, i) for k, i in diff_cells if not (i in iC and tA[k][i] is None and tB[k][i] == tO.get(k, (None,) * 10)[i])]
    print(f"[4] 옛 대 고친 다른 칸 {len(diff_cells):,} · 그중 '옛=빈 값 · 고친=원본 신용 값'이 아닌 칸: {len(bad)}")
    ok.append(len(bad) == 0)

    # 5. 새 신용 값이 오면 둘 다 새 값
    i_rate = ALL.index("credit_bal_rate")
    d5 = sum(1 for k in changed if not (tA[k][i_rate] == 9.87 and tB[k][i_rate] == 9.87))
    zz = (tA[("ZZ0001", "20261223")], tB[("ZZ0001", "20261223")])
    print(f"[5] 새 신용 값(9.87)이 안 들어간 표본: {d5}/{len(changed)} · 새 종목 행 같음: {zz[0] == zz[1]}")
    ok.append(d5 == 0 and zz[0] == zz[1])

    # 6. 반환값·행 수
    ok.append(ra == rb and len(tA) == len(tB))
    print(f"[6] 반환값·행 수 같음: {ra == rb and len(tA) == len(tB)}")

    # 참고: 날짜별 신용 채움(창 앞머리)
    for nm, con in (("원본", O), ("옛", A), ("고친", B)):
        r = con.execute("SELECT date,COUNT(credit_bal_rate) FROM short_flows WHERE date BETWEEN '20261103' AND '20261110' GROUP BY date ORDER BY date").fetchall()
        print(f"  신용 채움 {nm}: {r}")
    print("통과" if all(ok) else "실패", ok)
    for c in (O, A, B):
        c.close()


if __name__ == "__main__":
    main()
