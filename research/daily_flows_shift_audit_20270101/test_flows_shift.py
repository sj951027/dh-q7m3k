# -*- coding: utf-8 -*-
"""수급표 종가 1거래일 밀림 회귀 시험 — 임시 DB · 꾸민 응답만(네트워크·운영 DB 없음).

종가 자리에는 가격이 아니라 '거래일 번호 꼬리표'(기준값 + 그날이 며칠째인가)를 넣는다. 그래서 어느 날 값이 들어 있는지 바로 보인다.
적재는 운영 코드의 parse_rows · upsert_flows 를 그대로 부른다."""
import sqlite3
from datetime import date, timedelta

import pandas as pd
import pytest

import detect_shift
import guard as G
import kis_flows as K
import restore_dryrun as R
import shift_core as sc

DAYS = [d.strftime("%Y%m%d") for d in (date(2026, 9, 21) + timedelta(n) for n in range(140)) if d.weekday() < 5]
POS = {d: i for i, d in enumerate(DAYS)}


def tag(t, i):
    """종목 t 의 i 번째 거래일 꼬리표. 거래정지 동안은 멈추기 전 마지막 날 것이 이어진다."""
    while (t, i) in HALT:
        i -= 1
    return 10000 * (1 + sum(map(ord, t)) % 7) + 10 * i          # 하루 차이 10 — 반올림 허용 폭(1)과 안 섞이게


HALT = set()


@pytest.fixture(autouse=True)
def _clean():
    HALT.clear()


def halt(t, a, b):
    HALT.update((t, i) for i in range(a, b + 1))


def kis_response(t, n):
    """KIS 응답(output2) 흉내: 수집일이 n 번째 거래일. 그날 정지인 종목은 행이 전날부터 시작하고 종가만 한 칸 앞 것이 붙는다."""
    gap = int((t, n) in HALT)
    return [{"stck_bsop_date": DAYS[n - gap - k], "stck_clpr": str(tag(t, n - k)), "frgn_ntby_qty": str(0 if (t, n - gap - k) in HALT else n - gap - k),
             "orgn_ntby_qty": "0", "prsn_ntby_qty": "0"} for k in range(sc.WINDOW) if n - gap - k >= 0]


def make_db(path, tickers, last):
    con = sqlite3.connect(path)
    con.execute("PRAGMA synchronous=OFF")
    con.execute("PRAGMA journal_mode=MEMORY")
    K.ensure_table(con)
    con.execute("CREATE TABLE daily_ohlcv (ticker TEXT, date TEXT, close INTEGER, volume INTEGER, PRIMARY KEY (ticker, date))")
    con.executemany("INSERT INTO daily_ohlcv VALUES (?,?,?,?)",
                    [(t, DAYS[i], tag(t, i), 0 if (t, i) in HALT else 100) for t in tickers for i in range(last + 1)])
    con.commit()
    return con


def run_day(con, t, n, guard=None):
    rows = K.parse_rows(kis_response(t, n), DAYS[n] + "_2016")
    K.upsert_flows(con, t, guard.filter(t, rows) if guard else rows)


def stored(con, t):
    return {d: c for d, c in con.execute("SELECT date, close FROM daily_flows WHERE ticker=? ORDER BY date", (t,))}


def truth(con, t, upto):
    return {d: float(tag(t, POS[d])) for d in stored(con, t) if POS[d] <= upto}


def scan(path):
    return detect_shift.scan(path)


def scenario(tmp_path, guarded=False, first=40, last=80):
    """AAA 는 계속 거래 · BBB 는 50~70 번째 날 정지 뒤 재개 · CCC 는 75 번째 날부터 계속 정지."""
    halt("BBB", 50, 70), halt("CCC", 75, 200)
    path = tmp_path / "t.db"
    con = make_db(path, ["AAA", "BBB", "CCC"], last)
    for n in range(first, last + 1):
        g = G.CloseGuard(con, DAYS[n]) if guarded else None
        for t in ("AAA", "BBB", "CCC"):
            run_day(con, t, n, g)
    return path, con


# ── 원인: 밀린 값은 응답에 들어 있고 우리 파서는 행을 그대로 옮긴다 ──
def test_parser_keeps_each_row_together():
    halt("BBB", 50, 70)
    raw = kis_response("BBB", 60)
    rows = K.parse_rows(raw, "x")
    assert [(r["date"], r["close"]) for r in rows] == [(r["stck_bsop_date"], float(r["stck_clpr"])) for r in raw]
    assert rows[0]["date"] == DAYS[59] and len(rows) == sc.WINDOW


def test_halted_fetch_leaves_next_day_close_and_recovers_only_inside_window(tmp_path):
    _, con = scenario(tmp_path)
    got, want = stored(con, "BBB"), truth(con, "BBB", 80)
    wrong = {POS[d] for d in got if got[d] != want[d]}
    # 정지 중 수집(50~70일째)은 20~69 를 덮어쓰고, 재개한 71일째 정상 응답이 42~71 을 고쳐 쓴다 → 20~41 이 밀린 채 굳는다
    assert wrong == set(range(20, 42))
    assert all(got[DAYS[i]] == want[DAYS[i + 1]] for i in wrong)
    assert stored(con, "AAA") == truth(con, "AAA", 80)


def test_flow_quantities_keep_their_own_day(tmp_path):
    _, con = scenario(tmp_path)
    for t, d, q in con.execute("SELECT ticker, date, foreign_net_qty FROM daily_flows"):
        assert q == (0 if (t, POS[d]) in HALT else POS[d])


# ── 탐지기 ──
def test_detector_finds_exactly_the_shifted_cells(tmp_path):
    path, con = scenario(tmp_path)
    f, _, p = scan(path)
    wrong = {(t, d) for t in ("AAA", "BBB", "CCC") for d, c in stored(con, t).items() if c != truth(con, t, 80)[d]}
    assert wrong and set(zip(p.ticker[p.changed], p.date[p.changed])) == wrong
    assert set(f.ticker[f.kind == "밀림"]) == {"BBB", "CCC"}
    assert set(p.ticker[~p.settled]) == {"CCC"}


def test_detector_does_not_use_prices(tmp_path):
    path, con = scenario(tmp_path)
    before = scan(path)[0].kind.tolist()
    con.execute("UPDATE daily_ohlcv SET close = 7")
    con.commit()
    assert scan(path)[0].kind.tolist() == before


def test_clean_table_reports_nothing(tmp_path):
    con = make_db(tmp_path / "t.db", ["AAA"], 80)
    for n in range(40, 81):
        if n not in (55, 56):                       # 배치가 빠진 날이 있어도 정상이다
            run_day(con, "AAA", n)
    assert detect_shift.main(["--db", str(tmp_path / "t.db")]) == 0


def test_weekend_and_daytime_fetch_use_previous_trading_day():
    assert sc.asof_day("20261212_1027", DAYS) == "20261211"           # 토요일
    assert sc.asof_day("20261214_0104", DAYS) == "20261211"           # 월요일 새벽
    assert sc.asof_day("20261214_2016", DAYS) == "20261214"
    assert sc.asof_day("2026-12-14 20:16:00", DAYS) == "20261214"


def test_short_history_halted_ticker_is_caught_by_its_last_response(tmp_path):
    halt("NEW", 10, 20)
    con = make_db(tmp_path / "t.db", ["NEW"], 15)
    for n in range(5, 16):
        run_day(con, "NEW", n)
    f, _, p = scan(tmp_path / "t.db")
    assert p.changed.any() and len(f) < sc.WINDOW


def test_delisted_ticker_without_price_row_is_not_called_shifted(tmp_path):
    """실제 반례: 상장폐지 뒤 받은 응답은 수집일 행이 없지만 종가는 제 날짜였다."""
    con = make_db(tmp_path / "t.db", ["DEL", "AAA"], 60)
    con.execute("DELETE FROM daily_ohlcv WHERE ticker='DEL' AND date>=?", (DAYS[60],))
    rows = [{"stck_bsop_date": DAYS[59 - k], "stck_clpr": str(tag("DEL", 59 - k))} for k in range(30)]
    K.upsert_flows(con, "DEL", K.parse_rows(rows, DAYS[60] + "_2016"))
    f, _, p = scan(tmp_path / "t.db")
    assert set(f.kind) == {"제날짜"} and p.empty
    existing = {r["stck_bsop_date"]: (float(r["stck_clpr"]), DAYS[60] + "_2016") for r in rows}
    parsed = K.parse_rows(rows, DAYS[61] + "_2016")
    assert G.check(parsed, existing, DAYS[61], listed=False) == G.OK
    assert G.check(parsed, {}, DAYS[61], listed=False) == G.SUSPECT


def test_backfill_with_a_past_base_day_is_not_called_shifted(tmp_path):
    """지난 기준일로 오늘 받은 정상 응답은 나이가 30 을 넘는다 — 밀림으로 몰아 고치면 맞는 값이 망가진다."""
    con = make_db(tmp_path / "t.db", ["AAA"], 80)
    for back in (45, 79):                                  # 하나는 값으로, 하나는 나이로 걸러져야 한다
        con.execute("DELETE FROM daily_flows")
        K.upsert_flows(con, "AAA", K.parse_rows(kis_response("AAA", back), DAYS[80] + "_2016"))
        f, _, p = scan(tmp_path / "t.db")
        assert set(f.kind) == {"제날짜"} and p.empty
    con.execute("UPDATE daily_ohlcv SET close = 7")
    con.execute("DELETE FROM daily_flows")
    K.upsert_flows(con, "AAA", K.parse_rows(kis_response("AAA", 45), DAYS[80] + "_2016"))
    f, _, p = scan(tmp_path / "t.db")
    assert set(f.kind) == {"못가림"} and p.empty
    assert detect_shift.main(["--db", str(tmp_path / "t.db")]) == 3


def test_a_night_when_everyone_looks_shifted_is_not_repaired(tmp_path, monkeypatch):
    path, con = scenario(tmp_path)
    monkeypatch.setattr(sc, "MAX_HALTED", 0)
    f, _, p = scan(path)
    assert "못가림" in set(f.kind) and p.empty


def test_detector_refuses_a_calendar_with_a_missing_day(tmp_path):
    path, con = scenario(tmp_path)
    con.execute("DELETE FROM daily_ohlcv WHERE date=?", (DAYS[60],))
    con.commit()
    with pytest.raises(ValueError):
        scan(path)


def test_short_history_damage_stays_visible_after_the_guard_runs(tmp_path):
    halt("NEW", 10, 30)
    con = make_db(tmp_path / "t.db", ["NEW"], 16)
    for n in range(5, 16):
        run_day(con, "NEW", n)
    con.execute("INSERT INTO daily_flows (ticker, date, close, fetched_at) VALUES ('NEW', ?, NULL, ?)", (DAYS[16], DAYS[17] + "_2016"))
    con.commit()
    assert scan(tmp_path / "t.db")[2].changed.any()


def test_empty_closes_are_not_counted(tmp_path):
    con = make_db(tmp_path / "t.db", ["AAA"], 60)
    K.upsert_flows(con, "1040", [{"date": DAYS[59 - k], "close": None, "fetched_at": DAYS[60] + "_2016"} for k in range(30)])
    f, _, p = scan(tmp_path / "t.db")
    assert set(f.kind) == {"빈칸"} and p.empty


# ── 가드 ──
def test_guard_is_zero_diff_on_normal_responses():
    rows = K.parse_rows(kis_response("AAA", 60), "x")
    con = sqlite3.connect(":memory:")
    K.ensure_table(con)
    con.execute("CREATE TABLE daily_ohlcv (ticker TEXT, date TEXT)")
    con.execute("INSERT INTO daily_ohlcv VALUES ('AAA', ?)", (DAYS[60],))
    assert G.CloseGuard(con).filter("AAA", rows) is rows


def test_guard_stops_the_shift_from_ever_landing(tmp_path):
    path, con = scenario(tmp_path, guarded=True)
    for t in ("AAA", "BBB", "CCC"):
        got, want = stored(con, t), truth(con, t, 80)
        assert {d for d in got if got[d] is not None and got[d] != want[d]} == set()
    assert not scan(path)[2].changed.any()
    # 수급은 계속 들어오고, 정지 중 새 날짜의 종가도 같은 응답에서 되밀어 채운다(빈 칸 없음)
    assert None not in stored(con, "CCC").values() and POS[max(stored(con, "CCC"))] == 79


def test_guard_confirms_a_same_day_close_only_with_the_right_value(tmp_path):
    """당일 행의 종가는 확정값이 아니다. 정지 첫날의 밀린 응답에서 되민 값으로 바꾸고 표시(g)를 붙인다."""
    halt("CCC", 60, 70)
    con = make_db(tmp_path / "t.db", ["CCC"], 60)
    run_day(con, "CCC", 59)
    con.execute("UPDATE daily_flows SET close=1 WHERE date=?", (DAYS[59],))            # 밤에 받은 당일 값은 확정 종가와 다르다
    run_day(con, "CCC", 60, G.CloseGuard(con, DAYS[60]))
    got = con.execute("SELECT close, fetched_at FROM daily_flows WHERE date=?", (DAYS[59],)).fetchone()
    assert got == (tag("CCC", 59), DAYS[60] + "_2016g")
    assert con.execute("SELECT fetched_at FROM daily_flows WHERE date=?", (DAYS[58],)).fetchone()[0] == DAYS[59] + "_2016"


def test_guard_blanks_instead_of_refilling_when_values_look_aligned():
    """KIS 가 그날 행을 늦게 낸 밤(값은 제 날짜): 되밀지 않고 비운다 — 다음 날 정상 응답이 채운다."""
    existing = {DAYS[i]: (float(tag("AAA", i)), DAYS[58] + "_2016") for i in range(30, 58)}
    rows = [{"date": DAYS[i], "close": float(tag("AAA", i)), "fetched_at": DAYS[60] + "_2016"} for i in range(30, 60)]
    con = make_guard_db(existing, "AAA", DAYS[60])
    g = G.CloseGuard(con, DAYS[60])
    out = {r["date"]: r["close"] for r in g.filter("AAA", rows)}
    assert out[DAYS[59]] is None and out[DAYS[57]] == tag("AAA", 57)
    assert "⚠️" in g.summary()


def make_guard_db(existing, t, last):
    con = sqlite3.connect(":memory:")
    K.ensure_table(con)
    con.executemany("INSERT INTO daily_flows (ticker, date, close, fetched_at) VALUES (?,?,?,?)", [(t, d, c, at) for d, (c, at) in existing.items()])
    con.execute("CREATE TABLE daily_ohlcv (ticker TEXT, date TEXT)")
    con.executemany("INSERT INTO daily_ohlcv VALUES (?,?)", [(t, d) for d in DAYS if d <= last])
    return con


def test_guard_passes_a_backfill_for_a_past_base_day():
    """--date 로 지난 기준일을 다시 받은 정상 응답을 막지 않는다."""
    con = make_guard_db({}, "AAA", DAYS[80])
    rows = K.parse_rows(kis_response("AAA", 60), "x")
    assert G.CloseGuard(con, DAYS[60]).filter("AAA", rows) is rows


def test_same_day_closes_are_not_evidence():
    existing = {DAYS[i]: (float(tag("AAA", i)), DAYS[i] + "_2016") for i in range(30, 59)}
    rows = [{"date": DAYS[i], "close": float(tag("AAA", i + 1))} for i in range(30, 58)]
    assert G.compare(rows, existing) == (0, 0)
    assert G.compare(rows[:4], {d: (c, "20991231") for d, (c, _) in existing.items()}) == (0, 3)


def test_two_coincidences_are_not_enough():
    existing = {DAYS[i]: (float(tag("AAA", i)), "20991231") for i in range(30, 61)}
    rows = [{"date": DAYS[i], "close": float(tag("AAA", i + 1)) if i < 32 else 1.0} for i in range(30, 61)]
    assert G.check(rows, existing, DAYS[60], listed=True) == G.OK


def test_guard_catches_shift_even_when_base_row_is_present():
    """모양이 달라져도(수집일 행이 있는데 종가가 밀림) 이미 확정된 값과 견줘 잡는다."""
    existing = {DAYS[i]: (float(tag("AAA", i)), DAYS[i + 1] + "_2016") for i in range(30, 59)}
    rows = [{"date": DAYS[i], "close": float(tag("AAA", i + 1)), "fetched_at": "x"} for i in range(31, 61)]
    assert G.check(rows, existing, DAYS[60], listed=True) == G.SUSPECT


def test_guard_lets_correct_values_heal_old_damage(tmp_path):
    """이미 밀려 있는 표에 정상 응답이 오면 막지 않는다."""
    _, con = scenario(tmp_path)
    g = G.CloseGuard(con, DAYS[80])
    rows = K.parse_rows(kis_response("AAA", 80), "x")
    con.execute("UPDATE daily_flows SET close = close + 10 WHERE ticker='AAA'")     # 표 쪽이 하루 밀려 있다
    assert g.filter("AAA", rows) is rows


def test_guard_ignores_split_rescaling():
    """분할로 창 전체의 종가가 한 배수로 바뀐 정상 응답은 통과."""
    existing = {DAYS[i]: (float(tag("AAA", i)), DAYS[59] + "_2016") for i in range(30, 59)}
    rows = [{"date": DAYS[i], "close": tag("AAA", i) / 5, "fetched_at": "x"} for i in range(31, 61)]
    assert G.check(rows, existing, DAYS[60], listed=True) == G.OK


def test_guard_works_when_price_table_is_a_day_behind(tmp_path):
    """값이 평평해 값으로는 못 가리는 정지 종목 — 앞 종목 응답에서 본 새 날짜가 기준이 돼야 잡힌다."""
    halt("BBB", 20, 70)
    con = make_db(tmp_path / "t.db", ["AAA", "BBB"], 59)                # 시세표에 60번째 날이 아직 없다
    g = G.CloseGuard(con, DAYS[60])
    run_day(con, "AAA", 60, g)
    g._listed = {"AAA", "BBB"}
    run_day(con, "BBB", 60, g)
    assert g.base_day == DAYS[60] and g.held[G.SHIFTED] == ["BBB"]


# ── 복구(사본에서만) ──
def test_plan_restores_truth_or_blanks_never_guesses(tmp_path):
    path, con = scenario(tmp_path)
    p = scan(path)[2]
    for r in p[p.changed].itertuples():
        assert pd.isna(r.new_close) or r.new_close == tag(r.ticker, POS[r.date])
    assert (p.how == "비움").sum() == 2                                # BBB·CCC 밀림 구간의 첫 칸(앞 칸이 밀리지 않아 참값을 모름)


def test_old_copy_fills_the_first_cell(tmp_path):
    halt("BBB", 50, 70)
    a = make_db(tmp_path / "old.db", ["BBB"], 49)
    for n in range(40, 50):
        run_day(a, "BBB", n)
    a.close()
    path, _ = scenario(tmp_path)
    p = sc.plan(scan(path)[0], [sc.witness_from_copy(tmp_path / "old.db")])
    first = p[(p.ticker == "BBB")].sort_values("date").iloc[0]
    assert first.how == "옛사본" and first.new_close == tag("BBB", POS[first.date])


def test_apply_twice_changes_nothing_and_undo_returns_original(tmp_path):
    path, con = scenario(tmp_path)
    original = con.execute("SELECT * FROM daily_flows ORDER BY 1, 2").fetchall()
    n = R.apply_plan(con, scan(path)[2], "t1")
    assert n > 0 and not scan(path)[2].changed.any()
    assert R.apply_plan(con, scan(path)[2], "t2") == 0
    assert R.undo(con, "t1") == (n, 0)
    assert con.execute("SELECT * FROM daily_flows ORDER BY 1, 2").fetchall() == original
    assert not sc.has_table(con, sc.FIX_TABLE)


def test_apply_is_all_or_nothing_when_a_cell_moved(tmp_path):
    path, con = scenario(tmp_path)
    p = scan(path)[2]
    last = p[p.changed].iloc[-1]
    con.execute("UPDATE daily_flows SET fetched_at='later' WHERE ticker=? AND date=?", (last.ticker, last.date))
    con.commit()
    before = con.execute("SELECT * FROM daily_flows ORDER BY 1, 2").fetchall()
    with pytest.raises(RuntimeError):
        R.apply_plan(con, p, "t1")
    assert con.execute("SELECT * FROM daily_flows ORDER BY 1, 2").fetchall() == before and not sc.has_table(con, sc.FIX_TABLE)


def test_undo_leaves_cells_the_batch_rewrote(tmp_path):
    path, con = scenario(tmp_path)
    n = R.apply_plan(con, scan(path)[2], "t1")
    t, d = con.execute(f"SELECT ticker, date FROM {sc.FIX_TABLE} ORDER BY date DESC").fetchone()
    con.execute("UPDATE daily_flows SET close=5, fetched_at='later' WHERE ticker=? AND date=?", (t, d))
    con.commit()
    assert R.undo(con, "t1") == (n - 1, 1)
    assert con.execute("SELECT close FROM daily_flows WHERE ticker=? AND date=?", (t, d)).fetchone()[0] == 5


def test_next_night_after_restore_guard_keeps_it_and_no_guard_breaks_it(tmp_path):
    path, con = scenario(tmp_path)
    R.apply_plan(con, scan(path)[2], "t1")
    good = stored(con, "CCC")
    con.executemany("INSERT INTO daily_ohlcv VALUES (?,?,?,0)", [("CCC", DAYS[81], 1)])
    con.commit()
    run_day(con, "CCC", 81, G.CloseGuard(con, DAYS[81]))
    assert {d: stored(con, "CCC")[d] for d in good} == good
    run_day(con, "CCC", 81)
    assert {d: stored(con, "CCC")[d] for d in good} != good


def official(monkeypatch):
    monkeypatch.setattr(sc, "OFFICIAL_UNTIL", "20991231")       # 꾸민 시세표의 종가는 모두 공식 종가로 친다


@pytest.mark.parametrize("scale, spoil, how", [(1, 0, "시세표"), (5, 0, "시세표"), (1, 7, "비움")])
def test_price_table_fills_the_first_cell_only_when_everything_fits(tmp_path, monkeypatch, scale, spoil, how):
    """배수가 있어도(분할) 안쪽이 전부 맞으면 쓴다 · 한 칸이라도 어긋나면 비운다."""
    official(monkeypatch)
    path, con = scenario(tmp_path)
    con.execute("UPDATE daily_ohlcv SET close = close * ?", (scale,))
    con.execute("UPDATE daily_ohlcv SET close = close + ? WHERE date=?", (spoil, DAYS[30]))
    con.commit()
    p = scan(path)[2]
    first = p[p.ticker == "BBB"].sort_values("date").iloc[0]
    assert first.how == how and (how == "비움" or first.new_close == tag("BBB", 20))


def test_cells_at_a_split_boundary_are_held_and_stay_held(tmp_path):
    path, con = scenario(tmp_path)
    con.execute("UPDATE daily_flows SET close = close / 5 WHERE ticker='BBB' AND date BETWEEN ? AND ?", (DAYS[20], DAYS[24]))
    con.commit()
    p = scan(path)[2]
    held = set(p.date[p.how == "보류"])
    assert held == {DAYS[i] for i in range(21, 26)} and "보류 5칸" in detect_shift.report(scan(path)[0], p)
    R.apply_plan(con, p, "t1")
    again = scan(path)[2]
    assert set(again.date[again.how == "보류"]) == held and not again.changed.any()


def test_old_copy_gives_only_confirmed_normal_values(tmp_path):
    path, con = scenario(tmp_path)
    w = sc.witness_from_copy(path)
    assert ("AAA", DAYS[80]) not in w.index and ("AAA", DAYS[79]) in w.index      # 당일 행은 확정이 아니다
    assert ("BBB", DAYS[30]) not in w.index                                         # 밀린 칸은 증거가 아니다


def test_full_rehearsal_on_a_small_file(tmp_path, monkeypatch):
    official(monkeypatch)
    path, con = scenario(tmp_path)
    con.close()
    (tmp_path / "work").mkdir()
    before = R.file_sha(path)
    res = R.rehearse(path, tmp_path / "work", log=lambda *_: None)
    assert len(res) == 11 and all(res.values()), res
    assert R.file_sha(path) == before


def test_last_response_is_found_after_the_guard_is_live(tmp_path):
    path, con = scenario(tmp_path, guarded=True)
    con.close()
    resp = R.last_responses(path)
    assert len(resp["AAA"]) == sc.WINDOW


def test_rehearsal_fails_when_restored_values_are_wrong(tmp_path, monkeypatch):
    official(monkeypatch)
    path, con = scenario(tmp_path)
    con.close()
    (tmp_path / "work").mkdir()
    real = sc.plan

    def spoiled(f, w=()):
        p = real(f, w)
        p.loc[p.how == "안쪽", "new_close"] += 3 * (p.index[p.how == "안쪽"] % 2)
        return p
    monkeypatch.setattr(sc, "plan", spoiled)
    assert not R.rehearse(path, tmp_path / "work", log=lambda *_: None)["되돌린 값이 바깥 값(옛 사본·시세표)과 맞다"]


def test_rehearsal_refuses_the_database_folder(tmp_path):
    path, con = scenario(tmp_path)
    con.close()
    with pytest.raises(RuntimeError):
        R.rehearse(path, tmp_path, log=lambda *_: None)
