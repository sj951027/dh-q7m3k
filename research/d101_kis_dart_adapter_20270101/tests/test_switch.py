# -*- coding: utf-8 -*-
"""전환 diff 초안 — 임시 폴더에 적용해 끝까지 돌려 본다(운영 파일·DB 는 안 건드린다)"""
import contextlib
import io
import json
import os
import re
import runpy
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
    for f in ("v3_daily.py", "run_all_and_diversify.bat", "accumulate_valuation.py", ".gitignore"):
        b = (guard.ROOT / f).read_bytes().replace(b"\r\n", b"\n")
        (repo / f).write_bytes(b)
    subprocess.run(["git", "init", "-q", "."], cwd=repo, check=True)
    (tmp_path / "x.diff").write_bytes(DIFF.read_bytes().replace(b"\r\n", b"\n"))
    r = subprocess.run(["git", "-c", "core.autocrlf=false", "apply", str(tmp_path / "x.diff")], cwd=repo, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    shutil.copytree(guard.HERE / "d101", repo / "research" / guard.HERE.name / "d101", ignore=shutil.ignore_patterns("__pycache__"))
    return repo, data


def run(repo, data, what, day):
    """초안을 이 프로세스에서 그대로 실행한다(파이썬을 새로 띄우지 않아 빠르고, 네트워크 차단도 같이 걸린다)"""
    out, old, cwd = io.StringIO(), (sys.argv, os.environ.get("D101_DATA_DIR")), list(sys.path)
    sys.argv, os.environ["D101_DATA_DIR"] = ["krx_fallback.py", what, "--date", day], str(data)
    try:
        with contextlib.redirect_stdout(out):
            runpy.run_path(str(repo / "krx_fallback.py"), run_name="__main__")
        rc = 0
    except SystemExit as e:
        rc = int(e.code or 0)
    finally:
        sys.argv, sys.path[:] = old[0], cwd
        os.environ.pop("D101_DATA_DIR") if old[1] is None else os.environ.update(D101_DATA_DIR=old[1])
    return rc, out.getvalue()


def run_cli(repo, data, what, day):
    """배치가 부르는 꼴 그대로 — 따로 띄운 파이썬"""
    r = subprocess.run([sys.executable, "-X", "utf8", "krx_fallback.py", what, "--date", day], cwd=repo, capture_output=True, text=True, encoding="utf-8", env={**os.environ, "D101_DATA_DIR": str(data)})
    return r.returncode, r.stdout + r.stderr


def status(repo, day, used):
    (repo / "logs" / "valuation_status.json").write_text('{"run_id": "%s", "markets": {"kospi": {"used": %s}, "kosdaq": {"used": %s}}}' % (day, *[f'"{u}"' if u else "null" for u in used]), encoding="utf-8")


def krx_csv(repo, m, day, rows):
    pd.DataFrame(rows, columns=["ticker", "PBR", "PER", "DIV", "BPS", "EPS"]).to_csv(repo / f"valuation_{m}_{day}.csv", index=False, encoding="utf-8-sig")


def read(repo, m, day):
    return pd.read_csv(repo / f"valuation_{m}_{day}.csv", dtype={"ticker": str}, encoding="utf-8-sig").set_index("ticker")


T = [f"{i:06d}" for i in (*range(1, 21), *range(101, 121))]


def fake_db(data, close, until, stale=(), no_row=(), flows_only=None, holes=()):
    """close: {날짜: {종목: 종가}} — until 저녁까지 받은 상태. stale: 오늘 다시 못 받은 종목(전날 받은 값 그대로) · no_row: 당일 수급 행이 없는 종목
    flows_only: {종목: 종가} 시세 표에 없는 새 종목 · holes: 세부 칸이 빈 종목"""
    con = sqlite3.connect(data / "ohlcv.db")
    for t in ("daily_ohlcv", "daily_ohlcv_extra", "daily_flows"):
        con.execute(f"DROP TABLE IF EXISTS {t}")
    o = pd.DataFrame([(t, d, c, 100, "KOSPI" if int(t) < 100 else "KOSDAQ") for d in DAYS if d <= until for t, c in close[d].items()], columns=["ticker", "date", "close", "volume", "market"])
    o.to_sql("daily_ohlcv", con, index=False)
    con.execute("CREATE TABLE daily_ohlcv_extra AS SELECT * FROM daily_ohlcv WHERE 0")
    f = o[["ticker", "date", "close"]]
    if flows_only:
        f = pd.concat([f, pd.DataFrame([(t, d, c) for t, c in flows_only.items() for d in DAYS if d <= until], columns=f.columns)], ignore_index=True)
    before = max(d for d in DAYS if d < until)
    f = f[~(f.ticker.isin([*stale, *no_row]) & (f.date == until))].copy()
    f["fetched_at"] = [f"{before if t in stale else until}_2016" for t in f.ticker]
    for c in COLS:
        f[f"{c}_net_val"] = f[f"{c}_net_qty"] = {"person": -3.0, "foreign": 1.0, "inst": 1.0}.get(c, 0.0)
    f.loc[f.ticker.isin(holes), "pension_net_val"] = None
    f.to_sql("daily_flows", con, index=False)
    con.commit()
    con.close()


def flat():
    return {d: {t: 1000 + 10 * i for t in T} for i, d in enumerate(DAYS)}


def krx_day(repo, day, price, markets=("kospi", "kosdaq"), special=None):
    """그날 KRX 를 받은 시장의 파일과 상태. 기본 BPS 2000 · EPS 100 · DIV 3%"""
    for m, ts in (("kospi", T[:20]), ("kosdaq", T[20:])):
        if m in markets:
            krx_csv(repo, m, day, [(t, *(special or {}).get(t, (round(price / 2000, 2), round(price / 100, 2), 3.0, 2000, 100))) for t in ts])
    status(repo, day, [day if m in markets else None for m in ("kospi", "kosdaq")])


def blocked(repo, data, day):
    status(repo, day, [None, None])
    rc, out = run(repo, data, "valuation", day)
    assert rc == 0, out
    return pd.concat([read(repo, m, day) for m in ("kospi", "kosdaq")])


def used(repo):
    return {m: v["used"] for m, v in json.loads((repo / "logs" / "valuation_status.json").read_text(encoding="utf-8"))["markets"].items()}


def test_diff_touches_only_expected_lines():
    s = DIFF.read_text(encoding="utf-8")
    want = {".gitignore": 1, "accumulate_valuation.py": 3, "krx_fallback.py": None, "run_all_and_diversify.bat": 2, "v3_daily.py": 2}
    assert re.findall(r"^diff --git a/(\S+)", s, re.M) == list(want)
    for name, n in want.items():
        part = s.split(f"diff --git a/{name}")[1].split("diff --git")[0]
        body = [x for x in part.splitlines() if x[:1] in "+-" and x[:3] not in ("+++", "---")]
        assert all(x[0] == "+" for x in body) and (n is None or len(body) == n)
        if name.endswith(".bat"):
            assert part.isascii()
    assert not re.search(r"^\+\s*(import|from) (requests|urllib|pykrx|kis_flows|krx_public)", s, re.M)


def test_split_is_applied_once(box):
    repo, data = box
    px = flat()
    fake_db(data, px, DAYS[1]); krx_day(repo, DAYS[1], 1010)
    before = (repo / f"valuation_kospi_{DAYS[1]}.csv").read_bytes()
    assert run(repo, data, "valuation", DAYS[1])[0] == 0
    assert (repo / f"valuation_kospi_{DAYS[1]}.csv").read_bytes() == before            # KRX 를 받은 날은 파일을 안 건드린다
    for d in DAYS[:3]:                                                                 # 5주 → 1주 병합: 지난 종가가 거슬러 고쳐져 온다
        px[d]["000001"] *= 5
    px[DAYS[3]]["000001"] = 5150
    fake_db(data, px, DAYS[2])
    for _ in range(2):                                                                 # 같은 날 두 번 돌려도 같다
        a = blocked(repo, data, DAYS[2])
        assert (a.BPS["000001"], a.EPS["000001"], a.PBR["000001"], a.DIV["000001"]) == (10000, 500, .51, 2.97) and (a.BPS["000002"], a.PBR["000002"]) == (2000, .51)
    fake_db(data, px, DAYS[3])
    assert blocked(repo, data, DAYS[3]).BPS["000001"] == 10000                         # 다음 날 또 곱하지 않는다


def test_kis_failure_on_split_day_does_not_double_apply(box):
    repo, data = box
    px = flat()
    for d in DAYS[:3]:
        px[d]["000001"] *= 5
    px[DAYS[3]]["000001"] = 5150
    old = flat()
    fake_db(data, old, DAYS[1]); krx_day(repo, DAYS[1], 1010)
    assert run(repo, data, "valuation", DAYS[1])[0] == 0
    mixed = {d: {**px[d], "000001": old[d]["000001"]} for d in DAYS}                   # 병합 날: KRX 는 정상, KIS 만 000001 을 못 받았다
    fake_db(data, mixed, DAYS[2], stale=["000001"]); krx_day(repo, DAYS[2], 1020, special={"000001": (.51, 10.2, 3.0, 10000, 500)})
    assert run(repo, data, "valuation", DAYS[2])[0] == 0
    fake_db(data, px, DAYS[3])
    a = blocked(repo, data, DAYS[3])
    assert (a.BPS["000001"], a.PBR["000001"]) == (10000, .52)


def test_rerun_after_kis_recovers_same_day(box):
    repo, data = box
    px, old = flat(), flat()
    for d in DAYS[:3]:
        px[d]["000001"] *= 5
    fake_db(data, old, DAYS[1]); krx_day(repo, DAYS[1], 1010); run(repo, data, "valuation", DAYS[1])
    fake_db(data, {**px, DAYS[1]: old[DAYS[1]]}, DAYS[2], stale=T)
    status(repo, DAYS[2], [None, None]); run(repo, data, "valuation", DAYS[2])
    a = blocked(repo, data, DAYS[2])
    assert "000001" not in a.index and a.BPS["000002"] == 2000                         # 배수를 모르는 동안은 틀린 PBR 대신 비운다
    fake_db(data, px, DAYS[2])
    a = blocked(repo, data, DAYS[2])                                                   # 파일을 지우지 않고 그냥 다시 돌린다
    assert (a.BPS["000001"], a.PBR["000001"]) == (10000, .51) and used(repo) == {"kospi": DAYS[1], "kosdaq": DAYS[1]}


def test_kis_failure_on_last_krx_day_still_catches_next_split(box):
    repo, data = box
    old, px = flat(), flat()
    for d in DAYS[:3]:
        px[d]["000001"] *= 5
    px[DAYS[3]]["000001"] = 5150
    fake_db(data, old, DAYS[1]); krx_day(repo, DAYS[1], 1010); run(repo, data, "valuation", DAYS[1])
    fake_db(data, old, DAYS[2], stale=T); krx_day(repo, DAYS[2], 1020)                 # KRX 정상 · KIS 통째 실패
    assert run(repo, data, "valuation", DAYS[2])[0] == 0
    fake_db(data, px, DAYS[3])                                                         # 다음 날 KRX 막힘 + 병합
    a = blocked(repo, data, DAYS[3])
    assert (a.BPS["000001"], a.PBR["000001"], a.BPS["000002"]) == (10000, .52, 2000)


@pytest.mark.parametrize("left", [None, "old"])
def test_missing_or_old_status_file(box, left):
    """pykrx 를 아예 못 불러온 날 — 결과 파일이 없거나 어제 것이다"""
    repo, data = box
    fake_db(data, flat(), DAYS[1]); krx_day(repo, DAYS[1], 1010); run(repo, data, "valuation", DAYS[1])
    fake_db(data, flat(), DAYS[2])
    if left is None:
        (repo / "logs" / "valuation_status.json").unlink()
    assert run(repo, data, "valuation", DAYS[2])[0] == 0
    st = json.loads((repo / "logs" / "valuation_status.json").read_text(encoding="utf-8"))
    assert st["run_id"] == DAYS[2] and used(repo) == {"kospi": DAYS[1], "kosdaq": DAYS[1]}


def test_rerun_of_older_day_keeps_later_state(box):
    repo, data = box
    fake_db(data, flat(), DAYS[1]); krx_day(repo, DAYS[1], 1010); run(repo, data, "valuation", DAYS[1])
    fake_db(data, flat(), DAYS[2]); blocked(repo, data, DAYS[2])
    f = data / "d101_state" / f"state_{DAYS[1]}.csv"
    b = f.read_bytes()
    px = flat(); px[DAYS[0]]["000001"] *= 5; fake_db(data, px, DAYS[2])
    status(repo, DAYS[1], [DAYS[1], DAYS[1]])
    assert "상태는 안 바꿈" in run(repo, data, "valuation", DAYS[1])[1] and f.read_bytes() == b


def test_dividend_survives_missing_kis_row_on_seed_day(box):
    repo, data = box
    fake_db(data, flat(), DAYS[1], no_row=["000002"]); krx_day(repo, DAYS[1], 1010); run(repo, data, "valuation", DAYS[1])
    fake_db(data, flat(), DAYS[2])
    a = blocked(repo, data, DAYS[2])
    assert a.DIV["000002"] == a.DIV["000003"] == 2.97


def test_one_market_only_seeds_and_moved_ticker_is_single(box):
    repo, data = box
    px = flat()
    fake_db(data, px, DAYS[1]); krx_day(repo, DAYS[1], 1010, markets=("kospi",))
    rc, out = run(repo, data, "valuation", DAYS[1])
    assert rc == 1 and "kosdaq" in out and (data / "d101_state" / f"state_{DAYS[1]}.csv").exists()       # 받은 시장의 상태는 남는다
    (data / "d101_state" / f"state_{DAYS[1]}.csv").unlink()
    krx_day(repo, DAYS[1], 1010); run(repo, data, "valuation", DAYS[1])
    fake_db(data, px, DAYS[2]); krx_day(repo, DAYS[2], 1020, markets=("kospi",))
    k = repo / f"valuation_kospi_{DAYS[2]}.csv"                                        # 000101 이 코스닥 → 코스피로 옮겼다
    k.write_bytes(k.read_bytes() + b"000101,0.51,10.2,3.0,2000,100\r\n")
    assert run(repo, data, "valuation", DAYS[2])[0] == 0
    st = pd.read_csv(data / "d101_state" / f"state_{DAYS[2]}.csv", dtype={"ticker": str}, encoding="utf-8-sig")
    assert st.ticker.is_unique and st.set_index("ticker").market["000101"] == "KOSPI"


def test_fallback_is_visible_and_not_stored_as_krx(box, monkeypatch):
    repo, data = box
    fake_db(data, flat(), DAYS[1]); krx_day(repo, DAYS[1], 1010); run(repo, data, "valuation", DAYS[1])
    fake_db(data, flat(), DAYS[2]); blocked(repo, data, DAYS[2])
    assert used(repo) == {"kospi": DAYS[1], "kosdaq": DAYS[1]}
    monkeypatch.syspath_prepend(str(guard.ROOT))
    import notify_telegram as nt
    monkeypatch.setattr(nt, "HERE", repo)
    assert nt._value_stale_warning(DAYS[2]) == ["⚠️ 가치 자료가 10/30 값(코스피·코스닥)"]
    r = subprocess.run([sys.executable, "-X", "utf8", "accumulate_valuation.py"], cwd=repo, capture_output=True, text=True, encoding="utf-8", env={**os.environ, "OHLCV_DB": str(data / "ohlcv.db")})
    assert r.returncode == 0, r.stderr
    con = sqlite3.connect(data / "ohlcv.db")
    assert con.execute("SELECT DISTINCT date FROM valuation_daily").fetchall() == [(DAYS[1],)]
    con.close()
    krx_day(repo, DAYS[2], 1020); run(repo, data, "valuation", DAYS[2])                # 나중에 KRX 를 다시 받으면 표시가 사라져 제대로 쌓인다
    assert not list(repo.glob("*.fallback.csv"))


def test_yesterdays_krx_table_is_left_alone(box):
    repo, data = box
    fake_db(data, flat(), DAYS[1]); krx_day(repo, DAYS[1], 1010); run(repo, data, "valuation", DAYS[1])
    fake_db(data, flat(), DAYS[2]); krx_day(repo, DAYS[2], 1010); status(repo, DAYS[2], [DAYS[1], DAYS[1]])
    b = (repo / f"valuation_kospi_{DAYS[2]}.csv").read_bytes()
    assert run(repo, data, "valuation", DAYS[2])[0] == 0 and (repo / f"valuation_kospi_{DAYS[2]}.csv").read_bytes() == b


def test_first_day_without_state_fails_quietly(box):
    repo, data = box
    fake_db(data, flat(), DAYS[3])
    status(repo, DAYS[3], [None, None])
    rc, out = run(repo, data, "valuation", DAYS[3])
    assert rc == 1 and "건너뜀" in out and not list(repo.glob("valuation_*"))


def flow_rows(data):
    con = sqlite3.connect(data / "market_flows_10y.db")
    t, r = [x[0] for x in con.execute("SELECT name FROM sqlite_master WHERE type='table'")], con.execute("SELECT market, date, COUNT(*) FROM investor_daily_kis GROUP BY 1,2").fetchall()
    con.close()
    return t, r


def test_flows_go_to_their_own_table(box):
    repo, data = box
    fake_db(data, flat(), DAYS[3])
    assert run(repo, data, "flows", DAYS[3])[0] == 0
    t, r = flow_rows(data)
    assert t == ["investor_daily_kis"] and len(r) == 8 and {x[2] for x in r} == {10}


def test_flows_skip_days_with_unknown_new_listing(box):
    repo, data = box
    fake_db(data, flat(), DAYS[3], flows_only={"0013Y0": 50000})
    rc, out = run(repo, data, "flows", DAYS[3])
    assert rc == 0 and "시장 모르는 종목 1" in out and flow_rows(data)[1] == []            # 조용히 빼고 더하지 않는다


def test_flow_day_found_incomplete_later_is_removed(box):
    repo, data = box
    fake_db(data, flat(), DAYS[3]); run(repo, data, "flows", DAYS[3])
    assert len(flow_rows(data)[1]) == 8
    fake_db(data, flat(), DAYS[3], flows_only={"0013Y0": 50000}); run(repo, data, "flows", DAYS[3])        # 늦게 들어온 새 종목의 행
    assert flow_rows(data)[1] == []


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
        f[f.date <= day].assign(fetched_at=f"{day}_2016").to_sql("daily_flows", con, index=False, if_exists="replace")
        con.close()
        x = v[v.date == day]
        if day == DAYS[1]:
            for m in ("kospi", "kosdaq"):
                x[x.market == m.upper()].rename(columns={c: c.upper() for c in ("pbr", "per", "div", "bps", "eps")})[["ticker", "PBR", "PER", "DIV", "BPS", "EPS"]].to_csv(repo / f"valuation_{m}_{day}.csv", index=False, encoding="utf-8-sig")
        status(repo, day, [day, day] if day == DAYS[1] else [None, None])
        rc, out = run_cli(repo, data, "valuation", day)
        assert rc == 0, out
    got = pd.concat([read(repo, m, day) for m in ("kospi", "kosdaq")])
    j = x.set_index("ticker").join(got, how="left")
    p = j[j.bps > 0]
    known = j.index.isin(v[v.date == DAYS[1]].ticker)                                  # 막히기 전에 KRX 표에 있던 종목은 하나도 빠지면 안 된다
    print(f"KRX {len(j)}종목 · 빠진 종목 {int(j.BPS.isna().sum())} · BPS 1% 안 {((p.BPS / p.bps - 1).abs() <= .01).mean():.4f} · PBR 0.01 안 {((p.PBR - p.pbr).abs() <= .0101).mean():.4f}")
    assert j.BPS[known].notna().all() and j.BPS.notna().mean() > .99 and ((p.BPS / p.bps - 1).abs() <= .01).mean() > .99 and ((p.PBR - p.pbr).abs() <= .0101).mean() > .97
