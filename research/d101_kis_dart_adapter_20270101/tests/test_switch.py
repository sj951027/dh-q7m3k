# -*- coding: utf-8 -*-
"""전환 diff 초안 — 임시 폴더에 적용해 끝까지 돌려 본다(운영 파일·DB 는 안 건드린다)"""
import os
import re
import shutil
import sqlite3
import subprocess
import sys

import pandas as pd
import pytest

from harness import guard

DIFF = guard.HERE / "switch" / "switch_draft.diff"
COLS = ["person", "foreign", "inst", "secfirm", "insu", "trust", "prveq", "bank", "pension"]
DAYS = ["20261029", "20261030", "20261102", "20261103"]


@pytest.fixture()
def box(tmp_path):
    """운영 파일 두 개의 사본 + diff 적용 + 빈 자료 폴더"""
    repo, data = tmp_path / "repo", tmp_path / "dh-q7m3k-data"
    (repo / "logs").mkdir(parents=True)
    data.mkdir()
    for f in ("v3_daily.py", "run_all_and_diversify.bat"):
        b = (guard.ROOT / f).read_bytes().replace(b"\r\n", b"\n")
        (repo / f).write_bytes(b)
    subprocess.run(["git", "init", "-q", "."], cwd=repo, check=True)
    r = subprocess.run(["git", "-c", "core.autocrlf=false", "apply", str(DIFF)], cwd=repo, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    shutil.copytree(guard.HERE / "d101", repo / "research" / guard.HERE.name / "d101", ignore=shutil.ignore_patterns("__pycache__"))
    return repo, data


def run(repo, data, what, day):
    r = subprocess.run([sys.executable, "-X", "utf8", "krx_fallback.py", what, "--date", day], cwd=repo, capture_output=True, text=True, encoding="utf-8", env={**os.environ, "D101_DATA_DIR": str(data)})
    return r.returncode, r.stdout + r.stderr


def status(repo, day, used):
    (repo / "logs" / "valuation_status.json").write_text('{"run_id": "%s", "markets": {"kospi": {"used": %s}, "kosdaq": {"used": %s}}}' % (day, *[f'"{u}"' if u else "null" for u in used]), encoding="utf-8")


def krx_csv(repo, m, day, rows):
    pd.DataFrame(rows, columns=["ticker", "PBR", "PER", "DIV", "BPS", "EPS"]).to_csv(repo / f"valuation_{m}_{day}.csv", index=False, encoding="utf-8-sig")


def read(repo, m, day):
    return pd.read_csv(repo / f"valuation_{m}_{day}.csv", dtype={"ticker": str}, encoding="utf-8-sig").set_index("ticker")


def fake_db(data, close, until):
    """close: {날짜: {종목: 종가}} — until 까지 받은 상태"""
    con = sqlite3.connect(data / "ohlcv.db")
    for t in ("daily_ohlcv", "daily_ohlcv_extra", "daily_flows"):
        con.execute(f"DROP TABLE IF EXISTS {t}")
    o = [(t, d, c, 100, "KOSPI" if int(t) < 100 else "KOSDAQ") for d in DAYS if d <= until for t, c in close[d].items()]
    pd.DataFrame(o, columns=["ticker", "date", "close", "volume", "market"]).to_sql("daily_ohlcv", con, index=False)
    con.execute("CREATE TABLE daily_ohlcv_extra AS SELECT * FROM daily_ohlcv WHERE 0")
    f = pd.DataFrame([(t, d, c) for t, d, c, *_ in o], columns=["ticker", "date", "close"])
    for c in COLS:
        f[f"{c}_net_val"] = f[f"{c}_net_qty"] = {"person": -3.0, "foreign": 1.0, "inst": 1.0}.get(c, 0.0)
    f.to_sql("daily_flows", con, index=False)
    con.commit()
    con.close()


def test_diff_touches_only_expected_lines():
    s = DIFF.read_text(encoding="utf-8")
    assert re.findall(r"^diff --git a/(\S+)", s, re.M) == ["krx_fallback.py", "run_all_and_diversify.bat", "v3_daily.py"]
    for name in ("run_all_and_diversify.bat", "v3_daily.py"):
        part = s.split(f"diff --git a/{name}")[1].split("diff --git")[0]
        body = [x for x in part.splitlines() if x[:1] in "+-" and x[:3] not in ("+++", "---")]
        assert len(body) == 2 and all(x[0] == "+" for x in body)
        if name.endswith(".bat"):
            assert part.isascii()
    assert not re.search(r"^\+.*\b(requests|urllib|pykrx|kis_flows)\b.*import|^\+\s*import (requests|urllib|pykrx|kis_flows)", s, re.M)


def test_end_to_end_with_split(box):
    repo, data = box
    T = [f"{i:06d}" for i in (*range(1, 21), *range(101, 121))]
    px = {d: {t: 1000 + 10 * i for t in T} for i, d in enumerate(DAYS)}
    row = lambda ts, p: [(t, p / 2000, p / 100, 1.0, 2000, 100) for t in ts]
    fake_db(data, px, DAYS[1])
    status(repo, DAYS[1], [DAYS[1], DAYS[1]])
    krx_csv(repo, "kospi", DAYS[1], row(T[:20], 1010)); krx_csv(repo, "kosdaq", DAYS[1], row(T[20:], 1010))
    before = (repo / f"valuation_kospi_{DAYS[1]}.csv").read_bytes()
    assert run(repo, data, "valuation", DAYS[1])[0] == 0
    assert (repo / f"valuation_kospi_{DAYS[1]}.csv").read_bytes() == before            # KRX 를 받은 날은 파일을 안 건드린다
    # 다음 날: KRX 가 막혔고 000001 은 5주 → 1주 병합(지난 종가가 거슬러 고쳐져 온다)
    for d in DAYS[:3]:
        px[d]["000001"] *= 5
    fake_db(data, px, DAYS[2])
    status(repo, DAYS[2], [None, None])
    for _ in range(2):                                                                 # 두 번 돌려도 같다
        rc, out = run(repo, data, "valuation", DAYS[2])
        assert rc == 0, out
        a = read(repo, "kospi", DAYS[2])
        assert (a.BPS["000001"], a.EPS["000001"], a.PBR["000001"]) == (10000, 500, .51) and (a.BPS["000002"], a.PBR["000002"]) == (2000, .51)
        (repo / f"valuation_kospi_{DAYS[2]}.csv").unlink(); (repo / f"valuation_kosdaq_{DAYS[2]}.csv").unlink()
    fake_db(data, px | {DAYS[3]: {**px[DAYS[3]], "000001": 5150}}, DAYS[3])
    status(repo, DAYS[3], [None, None])
    assert run(repo, data, "valuation", DAYS[3])[0] == 0
    assert read(repo, "kospi", DAYS[3]).BPS["000001"] == 10000                         # 다음 날 또 곱하지 않는다


def test_first_day_without_state_fails_quietly(box):
    repo, data = box
    fake_db(data, {d: {"000001": 1000} for d in DAYS}, DAYS[3])
    status(repo, DAYS[3], [None, None])
    rc, out = run(repo, data, "valuation", DAYS[3])
    assert rc == 1 and "건너뜀" in out and not list(repo.glob("valuation_*"))


def test_flows_go_to_their_own_table(box):
    repo, data = box
    fake_db(data, {d: {"000001": 1000, "000101": 1000} for d in DAYS}, DAYS[3])
    assert run(repo, data, "flows", DAYS[3])[0] == 0
    con = sqlite3.connect(data / "market_flows_10y.db")
    assert [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")] == ["investor_daily_kis"]
    assert con.execute("SELECT COUNT(*), COUNT(DISTINCT date) FROM investor_daily_kis").fetchone() == (2 * 4 * 10, 4)
    con.close()


@pytest.mark.skipif(not guard.have_data(), reason="저장된 DB 가 없는 환경")
def test_real_days_against_krx(box):
    """실제 저장값: 10/30 까지 KRX 를 받다가 11/02·11/03 이 막혔다고 치고 만든 파일을 KRX 값과 견준다"""
    repo, data = box
    f, o = guard.kis_flows("20261020", "20261103"), guard.ohlcv("20261020", "20261103")
    v = guard.krx_valuation("20261030", "20261103")
    for day in DAYS[1:]:
        con = sqlite3.connect(data / "ohlcv.db")
        o[o.date <= day].to_sql("daily_ohlcv", con, index=False, if_exists="replace")
        o.head(0).to_sql("daily_ohlcv_extra", con, index=False, if_exists="replace")
        f[f.date <= day].to_sql("daily_flows", con, index=False, if_exists="replace")
        con.close()
        x = v[v.date == day]
        if day == DAYS[1]:
            for m in ("kospi", "kosdaq"):
                x[x.market == m.upper()].rename(columns={c: c.upper() for c in ("pbr", "per", "div", "bps", "eps")})[["ticker", "PBR", "PER", "DIV", "BPS", "EPS"]].to_csv(repo / f"valuation_{m}_{day}.csv", index=False, encoding="utf-8-sig")
        status(repo, day, [day, day] if day == DAYS[1] else [None, None])
        rc, out = run(repo, data, "valuation", day)
        assert rc == 0, out
    got = pd.concat([read(repo, m, day) for m in ("kospi", "kosdaq")])
    j = x.set_index("ticker").join(got, how="left")
    p = j[j.bps > 0]
    print(f"KRX {len(j)}종목 · 빠진 종목 {int(j.BPS.isna().sum())} · BPS 1% 안 {((p.BPS / p.bps - 1).abs() <= .01).mean():.4f} · PBR 0.01 안 {((p.PBR - p.pbr).abs() <= .0101).mean():.4f}")
    assert j.BPS.notna().mean() > .99 and ((p.BPS / p.bps - 1).abs() <= .01).mean() > .99 and ((p.PBR - p.pbr).abs() <= .0101).mean() > .97
