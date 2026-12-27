# -*- coding: utf-8 -*-
"""옛 엔진과 새 엔진이 같은지 견준다. 계좌 수익은 판정 창 값이라 찍지 않는다 — '같음/다름'과 칸 수만.
사용: python -X utf8 zero_diff_engine.py random --old 옛사본 --new 새사본 [--sets 300]      (꾸민 자료 여러 벌, 익절 인자 없음)
      python -X utf8 zero_diff_engine.py live   --old 옛사본 --new 새사본 --out 임시폴더 [--draws 100]   (실제 자료, 모의 계좌 14장 + 감도)
live 는 사본의 paper_account.run 을 그대로 부르되 DB 는 실제 경로를 읽기 전용으로 열고 산출물은 --out 에만 쓴다. 익절 계좌는 계산하지 않는다."""
import argparse, contextlib, hashlib, importlib.util, io, json, os, sqlite3, subprocess, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def load(path, name):
    sp = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m


def cell(v):
    return "nan" if isinstance(v, float) and v != v else v


def same_run(a, b):
    """(nav, 원장) 둘이 열 이름·순서·값까지 완전히 같은가."""
    (na, la), (nb, lb) = a, b
    return na.equals(nb) and list(na.columns) == list(nb.columns) and len(la) == len(lb) and all(
        list(p) == list(q) and all(cell(p[k]) == cell(q[k]) and type(p[k]) is type(q[k]) for k in p) for p, q in zip(la, lb))


def random_sets(old, new, sets):
    import numpy as np, pandas as pd
    A, B = load(Path(old) / "paper_engine.py", "pe_old"), load(Path(new) / "paper_engine.py", "pe_new")
    bad = slots = days = 0
    for seed in range(sets):
        r = np.random.default_rng(seed); n, k = int(r.integers(50, 160)), int(r.integers(3, 40))
        D = [f"{20260000 + i}" for i in range(n)]; T = [f"T{i}" for i in range(k)]
        v = r.uniform(500, 90000, k) * np.cumprod(1 + r.normal(0.002, 0.05, (n, k)).clip(-0.3, 0.3), axis=0)
        v = np.round(v); v[r.random((n, k)) < 0.03] = np.nan
        for j in np.flatnonzero(r.random(k) < 0.15):
            v[int(r.integers(1, n)):, j] = np.nan
        c = pd.DataFrame(v, index=D, columns=T); trd = pd.DataFrame(r.random((n, k)) > 0.04, index=D, columns=T)
        pk = {}
        for d in D:
            if r.random() < 0.85:
                s = [str(x) for x in r.choice(T, int(r.integers(1, min(k, 20) + 1)), replace=False)]
                pk[d] = {t: 1 / len(s) for t in s} if seed % 4 == 3 else s
        kw = dict(slots=int(r.choice([5, 40])), hold=int(r.choice([5, 20, 40])), cost=float(r.choice([0, 0.0035, 0.005, 0.01])), settle_days=int(r.choice([0, 2])),
                  new_ratio=[None, 0.6, {d: float(r.integers(0, 3)) / 2 for d in D}][seed % 3], tradable=trd if seed % 2 else None, gone=A.gone_dates(c) if seed % 5 < 2 else None)
        x, y = A.simulate(D, c, pk, **kw), B.simulate(D, c, pk, **kw)
        bad += not same_run(x, y); slots += len(x[1]); days += len(x[0])
    print(f"꾸민 자료 {sets}벌 · NAV {days:,}일 · 원장 {slots:,}건 — {'모두 같음' if not bad else f'다른 벌 {bad}'}")
    return bad


def one_side(root, out, draws):
    """사본 하나에서 14장을 계산하고, simulate 를 부를 때마다 NAV·원장 지문을 남긴다."""
    sys.path.insert(0, root); sys.dont_write_bytecode = True
    import paper_account as pa
    assert Path(pa.pe.__file__).resolve().parent == Path(root).resolve() and "take_profit" not in str(pa.run.__code__.co_names)
    pa.HERE = REPO                                         # history.db 는 사본에 없다 — 실제 것을 mode=ro 로
    f0, marks = pa.pe.simulate, []

    def spy(*a, **k):
        nav, led = f0(*a, **k); h = hashlib.sha256(repr(list(nav.columns)).encode())
        for c in nav.columns:
            h.update(repr(nav[c].tolist()).encode())
        for p in led:
            h.update(repr(list(p.items())).encode())
        marks.append((len(nav), len(led), h.hexdigest())); return nav, led
    pa.pe.simulate = spy
    with contextlib.redirect_stdout(io.StringIO()):
        s = pa.run(n_draws=draws, out_dir=out)
    json.dump(dict(marks=marks, accounts=len(s)), open(Path(out) / "marks.json", "w"))


def flat(x, pre=""):
    if isinstance(x, dict):
        return {k2: v2 for k, v in x.items() for k2, v2 in flat(v, f"{pre}/{k}").items()}
    if isinstance(x, list):
        return {k2: v2 for i, v in enumerate(x) for k2, v2 in flat(v, f"{pre}/{i}").items()}
    return {pre: x}


def live(a):
    env = {**os.environ, "OHLCV_DB": str((REPO / ".." / "dh-q7m3k-data" / "ohlcv.db").resolve()), "PYTHONDONTWRITEBYTECODE": "1"}
    R = {}
    for t, root in (("old", a.old), ("new", a.new)):
        out = Path(a.out) / t; out.mkdir(parents=True, exist_ok=True)
        r = subprocess.run([sys.executable, "-X", "utf8", __file__, "_side", "--old", str(Path(root).resolve()), "--out", str(out), "--draws", str(a.draws)], env=env, capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            print(f"{t}: 계산 실패 — {(r.stderr.strip().splitlines() or ['?'])[-1].split(':')[0]}"); return 1      # 오류 종류만(값이 새지 않게)
        con = sqlite3.connect(f"file:{(out / 'paper_account.db').as_posix()}?mode=ro", uri=True)
        db = {tb: con.execute(f"SELECT * FROM {tb} ORDER BY 1,2").fetchall() for tb in ("paper_nav", "paper_meta")}; con.close()
        gi = 7                                             # paper_nav 의 generated(만든 시각)는 뺀다
        R[t] = dict(json=flat({k: v for k, v in json.load(open(out / "paper_account.json", encoding="utf-8")).items() if k != "generated"}),
                    nav=[x[:gi] + x[gi + 1:] for x in db["paper_nav"]], meta=[x for x in db["paper_meta"] if x[0] != "generated"], **json.load(open(out / "marks.json")))
    o, n = R["old"], R["new"]; bad = 0
    d = sum(o["json"].get(k, "∅") != n["json"].get(k, "∅") for k in {**o["json"], **n["json"]}); bad += d
    print(f"계좌 {o['accounts']}장 / {n['accounts']}장 · 무작위 {a.draws}벌")
    print(f"산출 JSON {len(o['json']):,}칸 — 다른 칸 {d}")
    for tb in ("nav", "meta"):
        d = abs(len(o[tb]) - len(n[tb])) + sum(cell(x) != cell(y) for p, q in zip(o[tb], n[tb]) for x, y in zip(p, q)); bad += d
        print(f"DB paper_{tb} {len(o[tb]):,}행 — 다른 칸 {d}")
    d = abs(len(o["marks"]) - len(n["marks"])) + sum(x != y for x, y in zip(o["marks"], n["marks"])); bad += d
    print(f"엔진 호출 {len(o['marks']):,}번(감도 포함) · 원장 {sum(m[1] for m in o['marks']):,}건의 NAV·원장 지문 — 다른 호출 {d}")
    print("같음" if not bad else "다름"); return bad


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("mode", choices=["random", "live", "_side"]); ap.add_argument("--old"); ap.add_argument("--new"); ap.add_argument("--out")
    ap.add_argument("--sets", type=int, default=300); ap.add_argument("--draws", type=int, default=100); a = ap.parse_args()
    if a.mode == "_side":
        one_side(a.old, a.out, a.draws); sys.exit(0)
    sys.exit(1 if (random_sets(a.old, a.new, a.sets) if a.mode == "random" else live(a)) else 0)
