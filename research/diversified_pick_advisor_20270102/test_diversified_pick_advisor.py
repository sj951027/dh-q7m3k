# -*- coding: utf-8 -*-
"""diversified_pick_advisor.py — 꾸민 자료만 쓴다(DB·네트워크 안 읽음)."""
import copy
import json
import subprocess
import sys
from itertools import combinations
from pathlib import Path

import numpy as np
import pytest

import diversified_pick_advisor as dpa
from diversified_pick_advisor import advise, render

HERE = Path(__file__).resolve().parent
T = 60


def basis(m, days=T, seed=0):
    """평균 0 · 서로 정확히 직교하는 수열 m 개 — 상관을 원하는 값으로 정확히 만들려고 쓴다."""
    x = np.random.default_rng(seed).standard_normal((days, m))
    q, _ = np.linalg.qr(x - x.mean(0))
    return q.T


def stock(i, score, returns, sector=None, **kw):
    return {"ticker": f"{i:06d}", "name": f"종목{i}", "score": score, "sector": sector,
            "returns": None if returns is None else [float(v) * .1 for v in returns], **kw}


def one_factor(scores, rho, sectors=None):
    """모든 쌍의 상관이 정확히 rho."""
    b = basis(len(scores) + 1)
    return [stock(i + 1, s, np.sqrt(rho) * b[0] + np.sqrt(1 - rho) * b[i + 1], (sectors or [None] * len(scores))[i])
            for i, s in enumerate(scores)]


def pair_then(scores, rho=.8, sectors=None):
    """1·2위만 상관 rho, 나머지는 모두와 무상관."""
    b = basis(len(scores))
    rows = [b[0], rho * b[0] + np.sqrt(1 - rho ** 2) * b[1], *b[2:]]
    return [stock(i + 1, s, r, (sectors or [None] * len(scores))[i]) for i, (s, r) in enumerate(zip(scores, rows))]


def ranks(opt):
    return [p["rank"] for p in opt["picks"]]


# ── 요청된 여섯 ──────────────────────────────────────────
def test_all_highly_correlated_keeps_original():
    r = advise(one_factor([.9, .89, .88, .87, .86, .85], .9), k=3)
    assert r["status"] == "keep_no_better"
    assert r["change"]["avg_corr"]["before"] == pytest.approx(.9, abs=1e-4)
    assert ranks(r["options"]["diversified"]) == [1, 2, 3] and r["options"]["diversified"]["same_as_original"]
    assert r["options"]["original"]["metrics"]["strong_pairs"] == 3
    assert "그대로가 낫습니다" in r["message"][1] and "분산안" not in r["choices"]


def test_fully_uncorrelated_is_clean():
    r = advise(one_factor([.9, .8, .7, .6], 0, ["가", "나", "다", "라"]), k=3)
    assert r["status"] == "clean" and r["swaps"] == [] and r["options"]["original"]["overlaps"] == []
    assert r["change"]["avg_corr"]["before"] == pytest.approx(0, abs=1e-6)
    assert r["choices"] == ["원래대로", "직접 조합"] and "-0.00" not in render(r)


def test_extreme_score_gap_says_keep():
    r = advise(pair_then([.90, .89, .20, .10]), k=2)
    assert r["status"] == "keep_score_gap" and r["swaps"] == []
    assert "여기선 그냥 상위권 그대로가 낫습니다" in r["message"][1] and "3위(종목3)" in r["message"][1]
    assert "77.5% 낮아집니다(상한 15%)" in r["message"][1]                      # (0.89-0.20)/0.89


def test_held_overlap():
    c = pair_then([.9, .89, .88, .87], rho=0)
    r = advise(c, held=["000001"], k=2)
    o = r["options"]["original"]["overlaps"]
    assert [(x["a"]["rank"], x["b"]["held"], x["level"]) for x in o] == [(1, True, "held")]
    assert r["message"][0].startswith("1위(종목1)는 이미 보유 중인 종목입니다.")
    assert r["contains_held"] is True and ranks(r["options"]["original"]) == [1, 2]
    assert r["status"] == "proposal" and ranks(r["options"]["diversified"]) == [2, 3]


def test_empty_input():
    r = advise([], k=5)
    assert r["status"] == "empty" and r["message"] == ["오늘은 살펴볼 후보가 없습니다."] and r["choices"] == []
    assert r["options"]["original"]["picks"] == []
    json.dumps(r, allow_nan=False)
    render(r)


def test_reproducible_and_input_untouched():
    c = dpa.sample_candidates()
    before = copy.deepcopy(c)
    a = json.dumps(advise(c, k=3, held=["000006"], pick=["000001", "000005"]), ensure_ascii=False, allow_nan=False)
    b = json.dumps(advise(c, k=3, held=["000006"], pick=["000001", "000005"]), ensure_ascii=False, allow_nan=False)
    assert a == b and c == before
    runs = {subprocess.run([sys.executable, "-B", "-X", "utf8", str(HERE / "diversified_pick_advisor.py"), "--sample", "--json"],
                           capture_output=True, check=True).stdout for _ in range(2)}
    assert len(runs) == 1


# ── 순위 보존 ────────────────────────────────────────────
@pytest.mark.parametrize("seed", range(40))
def test_invariants_on_random_lists(seed):
    """어떤 입력에서도: 원래안 = 앞 K 개 그대로 · 상한 지킴 · 겹침은 줄고 평균 상관은 안 는다."""
    g = np.random.default_rng(seed)
    n, k = int(g.integers(3, 16)), int(g.integers(1, 7))
    f = g.normal(size=(3, T))
    sc = np.sort(g.uniform(.5, 1, n))[::-1]
    c = [stock(i + 1, float(sc[i]), .1 * (f[g.integers(3)] * g.uniform(0, 2) + g.normal(size=T)), str(g.integers(5))) for i in range(n)]
    held = [f"{int(g.integers(1, n + 1)):06d}"] if seed % 3 == 0 else []
    r = advise(c, held=held, k=k)
    o, d = r["options"]["original"], r["options"]["diversified"]
    assert ranks(o) == list(range(1, min(n, k) + 1))
    assert len(d["picks"]) == len(o["picks"]) and ranks(d) == sorted(set(ranks(d)))
    for p in o["picks"] + d["picks"]:
        assert p["score"] == c[p["rank"] - 1]["score"] and p["ticker"] == c[p["rank"] - 1]["ticker"]
    assert r["change"]["avg_score"]["given_up_pct"] <= 10 + 1e-6
    assert all(s["score_drop_pct"] <= 15 + 1e-6 and s["in"] not in held for s in r["swaps"])
    if r["status"] == "proposal":
        def cum(x):
            m = x["metrics"]
            return np.cumsum([m["held_same"] + m["strong_pairs"], m["warn_pairs"], m["group_only_pairs"]])
        assert (cum(d) <= cum(o)).all() and (cum(d) < cum(o)).any() and len(d["overlaps"]) <= len(o["overlaps"])
        for m in ("avg_corr", "avg_corr_with_held"):
            if r["change"][m]["diff"] is not None:
                assert r["change"][m]["diff"] <= 1e-4
        assert r["choices"] == ["원래대로", "분산안", "직접 조합"]
    else:
        assert d["same_as_original"] and "분산안" not in r["choices"]
    assert 1 <= len(r["message"]) <= 3
    json.dumps(r, allow_nan=False)


def test_input_order_is_the_rank_even_if_scores_disagree():
    c = one_factor([.5, .9, .7], 0)
    r = advise(c, k=2)
    assert ranks(r["options"]["original"]) == [1, 2] and [p["score"] for p in r["options"]["original"]["picks"]] == [.5, .9]
    assert any("입력 순서" in w for w in r["warnings"])


# ── 상관 ─────────────────────────────────────────────────
def test_correlation_matches_numpy():
    g = np.random.default_rng(3)
    c = [stock(i + 1, 1 - i / 10, g.normal(size=T) * .2) for i in range(4)]
    bk = dpa._Book(c, None, dpa.Options(k=2))
    ref = np.corrcoef([x["returns"] for x in c])
    for i, j in combinations(range(4), 2):
        assert bk.pair(i, j)["corr"] == pytest.approx(ref[i, j], abs=1e-12)


@pytest.mark.parametrize("rho,level", [(.59, None), (.60, "warn"), (.74, "warn"), (.75, "strong"), (-.9, None)])
def test_thresholds(rho, level):
    bk = dpa._Book(pair_then([.9, .8], rho=rho), None, dpa.Options(k=2))
    assert bk.pair(0, 1)["corr"] == pytest.approx(rho) and bk.pair(0, 1)["level"] == level


def dated(vals, start=0):
    days = [f"2026{m:02d}{d:02d}" for m in range(1, 13) for d in range(1, 29)]
    return {days[start + i]: float(v) for i, v in enumerate(vals)}


def test_dates_are_matched_not_positions():
    x = np.random.default_rng(1).normal(size=80) * .02
    a = {"ticker": "000001", "name": "가", "score": 2, "returns": dated(x)}
    b = {"ticker": "000002", "name": "나", "score": 1, "returns": dated(x[5:], 5)}     # 5일 늦게 상장 — 같은 날짜엔 같은 값
    r = advise([a, b], k=2)
    assert r["change"]["avg_corr"]["before"] == pytest.approx(1) and r["asof"] == max(dated(x))
    assert r["options"]["original"]["overlaps"][0]["n_days"] == 60


def test_only_last_window_is_used():
    g = np.random.default_rng(2)
    old, x, y = g.normal(size=60) * .02, g.normal(size=60) * .02, g.normal(size=60) * .02
    c = [{"ticker": t, "score": 1, "returns": dated(np.r_[old, v])} for t, v in (("000001", x), ("000002", y))]
    assert advise(c, k=2)["change"]["avg_corr"]["before"] == pytest.approx(np.corrcoef(x, y)[0, 1], abs=1e-4)


def test_short_history_is_unknown_not_zero():
    c = pair_then([.9, .89, .88], rho=.8)
    c[1]["returns"] = c[1]["returns"][:30] + [None] * 30
    r = advise(c, k=2)
    assert r["change"]["avg_corr"]["before"] is None and r["options"]["original"]["metrics"]["pairs_unknown"] == 1
    assert r["status"] == "unmeasured" and "판단할 자료가 모자랍니다" in r["message"][0]
    c = pair_then([.9, .89, .88], rho=.8)                # 대체 후보의 자료가 없으면 '안 겹친다'고 치지 않는다
    c[2]["returns"] = None
    assert advise(c, k=2)["status"] == "keep_unmeasurable"


def test_halted_stock_is_not_called_diversified():
    c = pair_then([.9, .89, .88], rho=.8)
    c[2]["returns"] = [0.0] * 45 + c[2]["returns"][45:]
    r = advise(c, k=2)
    assert r["status"] == "keep_unmeasurable" and any("움직이지 않은 날" in w for w in r["warnings"])


def test_price_break_day_is_dropped():
    c = pair_then([.9, .89, .88], rho=.8)
    for s in c[:2]:
        s["returns"][10] = -.8
    r = advise(c, k=2)
    assert r["options"]["original"]["overlaps"][0]["n_days"] == 59 and sum("35%" in w for w in r["warnings"]) == 2


# ── 고르는 규칙 ──────────────────────────────────────────
def test_higher_ranked_stays_and_near_equal_candidate_prefers_higher_rank():
    r = advise(pair_then([.90, .89, .88, .87, .86]), k=2)
    assert [(s["out_rank"], s["in_rank"]) for s in r["swaps"]] == [(2, 3)]


def test_same_sector_counts_even_with_low_corr_but_unknown_sector_does_not():
    r = advise(one_factor([.9, .89, .88], 0, ["반도체", "반도체", "보험"]), k=2)
    assert r["status"] == "proposal" and r["change"]["sector_count"] == {"before": 1, "after": 2, "diff": 1, "unknown_before": 0, "unknown_after": 0}
    assert "같은 업종(반도체)입니다(최근 상관 0.00 — 경고선 0.60 아래)" in r["message"][0]
    for u in ("미분류", "", None, "nan"):
        assert advise(one_factor([.9, .89, .88], 0, [u, u, "보험"]), k=2)["status"] == "clean"


def test_shared_theme():
    c = one_factor([.9, .89, .88], 0)
    c[0]["themes"], c[1]["themes"] = ["HBM", "AI"], "HBM"
    r = advise(c, k=2)
    assert r["options"]["original"]["overlaps"][0]["shared_themes"] == ["HBM"] and "같은 테마(HBM)" in r["message"][0]


def test_loss_caps_are_options():
    c = pair_then([1.0, 1.0, .80, .5])                   # 그 자리 -20%, 평균 -10%
    assert advise(c, k=2)["status"] == "keep_score_gap"
    r = advise(c, k=2, max_swap_drop=None)
    assert r["status"] == "proposal" and r["change"]["avg_score"]["given_up_pct"] == pytest.approx(10)
    assert advise(c, k=2, max_swap_drop=None, max_avg_loss=.09)["status"] == "keep_score_gap"
    assert advise(c, k=2, max_swap_drop=None, max_swaps=0)["status"] == "keep_swaps_off"


def test_one_bad_pick_cannot_hide_in_the_average():
    """10개 가운데 하나만 형편없는 종목으로 바꾸면 평균은 10% 안쪽이지만 내지 않는다."""
    c = pair_then([.9] * 10 + [.2])
    assert (.9 - .2) / 10 / .9 < .10
    assert advise(c, k=10)["status"] == "keep_score_gap"


def test_held_neighbour_is_not_offered():
    b = basis(4)
    c = [stock(1, .9, b[0]), stock(2, .89, .8 * b[0] + .6 * b[1]), stock(3, .88, b[2]), stock(4, .87, b[3])]
    held = [{"ticker": "000099", "name": "보유X", "returns": [float(v) * .1 for v in .9 * b[2] + np.sqrt(.19) * b[1]]}]
    assert [s["in_rank"] for s in advise(c, k=2)["swaps"]] == [3]
    assert [s["in_rank"] for s in advise(c, k=2, held=held)["swaps"]] == [4]


def test_sentinel_and_nonpositive_scores():
    c = pair_then([.9, .89, -999.0])
    assert advise(c, k=2)["status"] == "keep_unmeasurable"  # 제외 표시 종목은 대안으로 내지 않는다
    assert advise(pair_then([.9, -999.0, -999.0]), k=2)["status"] == "keep_score_unusable"
    assert advise(pair_then([-.1, -.2, -.3]), k=2)["status"] == "keep_score_unusable"
    for sc in ([.9, 0, 0, 0], [.9, -.1, -.11, -.12], [.9, .8, -.1, .75]):       # 하나만 0 이하여도 비율로 말하지 않는다
        assert advise(pair_then(sc), k=3)["status"] == "keep_score_unusable"
    assert "%" not in advise(pair_then([.9, .1, -.1, -.2]), k=2)["message"][1]


def test_no_pool_and_short_list():
    r = advise(pair_then([.9, .89]), k=5)
    assert r["status"] == "keep_no_pool" and r["k"] == 2 and any("2개로 봤다" in w for w in r["warnings"])
    assert advise(pair_then([.9, .89])[:1], k=5)["status"] == "clean"


# ── 독립 검토에서 나온 것 (2027-01-02) ───────────────────
def from_corr(scores, corr, sectors=None):
    """{(순위, 순위): 상관} 을 정확히 갖는 목록. 안 적은 쌍은 0."""
    m = len(scores)
    c = np.eye(m)
    for (i, j), v in corr.items():
        c[i - 1, j - 1] = c[j - 1, i - 1] = v
    rows = np.linalg.cholesky(c) @ basis(m)
    return [stock(i + 1, s, rows[i], (sectors or [f"업종{x}" for x in range(m)])[i]) for i, s in enumerate(scores)]


def test_held_without_returns_does_not_block_and_is_disclosed():
    c = pair_then([.9, .89, .88, .87])
    r = advise(c, k=2, held=["000099"])
    assert r["status"] == "proposal" and [s["in_rank"] for s in r["swaps"]] == [3]
    assert any("000099" in w for w in r["warnings"]) and "보유 종목과의 상관 2쌍" in r["message"][0]
    r = advise(one_factor([.9, .89, .88], 0, ["가", "나", "다"]), k=2, held=["000099"])
    assert r["status"] == "clean" and "잴 수 있는 범위에서는" in r["message"][0] and "보유 종목과의 상관 2쌍" in r["message"][0]
    assert r["change"]["avg_corr_with_held"]["before"] is None


def test_top_stock_without_returns_does_not_block_other_fixes():
    c = pair_then([.9, .89, .885, .88, .87])
    c[2]["returns"] = None
    r = advise(c, k=3)
    assert [(s["out_rank"], s["in_rank"]) for s in r["swaps"]] == [(2, 4)] and "상관 2쌍" in r["message"][0]


def test_duplicate_held_keeps_the_one_with_returns():
    c = from_corr([.9, .89, .88], {})
    h = {"ticker": "000099", "name": "X", "returns": c[0]["returns"]}
    for held in (["000099", h], [h, "000099"]):
        assert advise(c, k=2, held=held)["options"]["original"]["metrics"]["strong_pairs"] == 1


def test_nothing_known_is_not_called_clean():
    c = [{"ticker": f"00000{i}", "name": str(i), "score": 1 - i / 10} for i in range(1, 5)]
    r = advise(c, k=3, pick=["000001", "000002"])
    assert r["status"] == "unmeasured" and "겹치지 않습니다" not in render(r) and "이유가 보이지" not in render(r)
    assert "자료가 모자랍니다" in r["options"]["custom"]["message"][1]
    r = advise(one_factor([.9, .8, .7], 0), k=2)
    assert r["status"] == "clean" and "업종 2개" in r["message"][0]


def test_held_twin_is_not_averaged_as_perfect_correlation():
    c = from_corr([.9, .89, .88, .87], {(1, 3): .4, (2, 3): .4})
    r = advise(c, k=2, held=["000001"])
    assert r["change"]["avg_corr"] == {"before": 0, "after": 0, "diff": 0} and [s["in_rank"] for s in r["swaps"]] == [4]
    m = r["options"]["original"]["metrics"]
    assert (m["held_same"], m["strong_pairs"], m["avg_corr_with_held"]) == (1, 0, None)
    r = advise(from_corr([.9, .89], {(1, 2): .8}), k=2, held=["000001"])        # 같은 관계를 두 번 세지 않는다
    assert len(r["options"]["original"]["overlaps"]) == 2


def test_picks_own_correlation_may_not_rise():
    """보유 종목과의 겹침을 풀어도 고른 종목끼리 더 닮아지면 내지 않는다."""
    c = from_corr([.9, .89, .88, .5], {(1, 3): .5, (2, 4): .7})
    held = [{"ticker": "000099", "returns": c.pop()["returns"]}]
    r = advise(c, k=2, held=held)
    assert r["status"] == "keep_no_better" and "후보 1개 가운데 보유 종목까지 넣은 평균 상관" in r["message"][1]


def test_overlap_count_never_grows():
    c = from_corr([.90, .89, .88, .87], {(1, 2): .76, (1, 3): .5, (2, 3): .55, (1, 4): .6, (3, 4): .6, (2, 4): .5})
    assert advise(c, k=3)["status"] == "keep_no_better"


def test_worst_pair_is_said_first_and_leftover_is_named():
    c = from_corr([.9, .89, .5, .5, .49, .3], {(1, 2): .95, (3, 4): .61})
    r = advise(c, k=4)
    assert r["message"][0] == ("상위 1·2위(종목1·종목2)는 업종은 달라도 최근 상관 0.95로 강하게 같이 흔들립니다. "
                               "상위 3·4위(종목3·종목4)는 업종은 달라도 최근 상관 0.61로 같이 흔들립니다.")
    assert r["message"][1].endswith("겹치는 쌍은 2 → 1개로 줄지만, 가장 심한 것으로 종목1·종목2 쌍(상관 0.95)이 남습니다.")
    assert "[달라지는 것] 평균 상관 0.26 → 0.16 | 업종 4 → 4개 | 평균 점수 0.70 → 0.69" in render(r)


def test_priority_strong_then_warn_then_cost():
    c = from_corr([.90, .89, .88, .87], {(1, 2): .8, (1, 3): .65, (2, 3): .5})
    assert [s["in_rank"] for s in advise(c, k=2)["swaps"]] == [4]               # 3위는 경고가 남고 4위는 다 푼다
    c = from_corr([.90, .89, .89, .88], {(1, 2): .8, (1, 3): .5})
    assert [s["in_rank"] for s in advise(c, k=2)["swaps"]] == [4]               # 상관 차가 점수 차보다 크다
    c = from_corr([.90, .89, .89, .80], {(1, 2): .8, (1, 3): .03})
    assert [s["in_rank"] for s in advise(c, k=2)["swaps"]] == [3]               # 점수 차가 상관 차보다 크다


def test_fewer_overlaps_beat_lower_average():
    c = from_corr([.90, .89, .88, .87, .86], {(1, 2): .8, (1, 4): .6, (3, 4): -.6, (2, 4): .48, (1, 5): .1, (3, 5): .1})
    assert [s["in_rank"] for s in advise(c, k=3)["swaps"]] == [5]               # 4위는 평균이 더 낮지만 경고 쌍을 새로 만든다


def test_average_with_holdings_may_not_rise():
    c = from_corr([.9, .89, .88, .5], {(1, 2): .8, (2, 4): -.5, (1, 3): .5, (2, 3): .4, (3, 4): .4})
    held = [{"ticker": "000099", "returns": c.pop()["returns"]}]
    assert advise(c, k=2)["status"] == "proposal" and advise(c, k=2, held=held)["status"] == "keep_no_better"


def test_held_stock_is_never_offered_and_is_said_first():
    c = from_corr([.9, .89, .88, .87], {(1, 3): .8, (2, 3): .8, (1, 2): .5})
    assert advise(c, k=3)["status"] == "proposal" and advise(c, k=3, held=["000004"])["status"] == "keep_unmeasurable"
    r = advise(c, k=3, held=["000002"])
    assert r["message"][0].startswith("2위(종목2)는 이미 보유 중인 종목입니다.")


def test_two_swaps_and_cumulative_cap():
    two = {(1, 2): .8, (3, 4): .8}
    r = advise(from_corr([1, 1, 1, 1, .9, .9], two), k=4)
    assert {s["out_rank"] for s in r["swaps"]} == {2, 4} and r["change"]["avg_score"]["given_up_pct"] == pytest.approx(5)
    assert all(s["score_drop_pct"] == pytest.approx(10) for s in r["swaps"])
    r = advise(from_corr([1, 1, 1, 1, .79, .79], two), k=4, max_swap_drop=None)  # 한 번은 5.25%, 두 번은 10.5%(지금 묶음 기준이면 5.5%)
    assert len(r["swaps"]) == 1 and len(advise(from_corr([1, 1, 1, 1, .9, .9], two), k=4, max_swaps=1)["swaps"]) == 1


def test_sector_only_overlap_with_holding_and_sector_from_candidate():
    c = from_corr([.9, .89, .88, .87], {}, ["보험", "통신", "식료품", "보험"])
    for held in (["000004"], [{"ticker": "000099", "sector": "보험"}]):
        o = advise(c, k=2, held=held)["options"]["original"]
        assert o["metrics"]["group_only_pairs"] == 1 and o["overlaps"][0]["same_sector"] == "보험" and o["overlaps"][0]["b"]["held"]


def test_unknown_sector_does_not_count_as_fixing_sector_overlap():
    r = advise(from_corr([.9, .89, .88, .87], {}, ["보험", "보험", None, "통신"]), k=2)
    assert [s["in_rank"] for s in r["swaps"]] == [4]
    r = advise(from_corr([.9, .89, .88], {(1, 2): .8}, ["보험", "통신", None]), k=2)
    assert "업종은 2 → 1개(모름 0 → 1개)로 줄고" in r["message"][1]


def test_unknown_sector_reason_is_said():
    r = advise(from_corr([.9, .89, .88], {}, ["보험", "보험", None]), k=2)
    assert r["status"] == "keep_no_better" and "1개는 업종을 몰라 판단을 미뤘습니다" in r["message"][1] and "낫습니다" not in r["message"][1]
    r = advise(from_corr([.9, .89, .88, .3], {}, ["보험", "보험", None, "통신"]), k=2)
    assert r["status"] == "keep_score_gap" and r["message"][1].startswith("업종을 몰라 미룬 후보 1개를 빼면, ")
    c = from_corr([.9, .89, .88], {}, [None, None, None])                       # 테마만 겹칠 때는 업종을 몰라도 바꿀 수 있다
    c[0]["themes"] = c[1]["themes"] = ["HBM"]
    assert advise(c, k=2)["status"] == "proposal"
    r = advise(from_corr([.9, .89, .88], {(1, 2): .8}, ["보험", "보험", None]), k=2)
    assert "업종은 1개 그대로이고(모르는 종목 0 → 1개), " in r["message"][1]


def test_single_slot_wording():
    c = from_corr([.9, .8, .7], {(2, 3): .9})
    x = {"ticker": "000099", "name": "X", "returns": from_corr([1, 1, 1, 1], {})[3]["returns"]}
    assert advise(c, k=1)["message"][0] == "1위(종목1) 하나만 봐서 서로 견줄 종목이 없습니다."
    r = advise(c, k=1, held=[x])
    assert r["status"] == "clean" and r["message"][0].startswith("1위(종목1)는 보유 종목과 크게 겹치지 않습니다")
    assert advise(c, k=1, held=["000099"])["status"] == "unmeasured"
    assert "평균 상관 0.90(원래는 잴 수 없음)" in render(advise(c, k=1, pick=["000002", "000003"]))


def test_rejected_on_merit_is_not_called_unmeasurable():
    c = from_corr([.9, .89, .88], {}, ["보험"] * 3)
    c[1]["returns"] = c[1]["returns"][:45] + [None] * 15
    c[2]["returns"] = [None] * 10 + c[2]["returns"][10:]
    assert advise(c, k=2)["status"] == "keep_no_better"


def test_score_gain_is_said_as_gain():
    c = from_corr([.9, .5, .8], {(1, 2): .8})
    r = advise(c, k=2)
    assert "평균 점수는 오히려 0.15(21.4%) 높아요." in r["message"][1]


def test_held_driven_swap_reports_both_averages():
    c = from_corr([.9, .89, .88, .5], {(2, 4): .7})
    held = [{"ticker": "000099", "name": "X", "returns": c.pop()["returns"]}]
    r = advise(c, k=2, held=held)
    assert r["message"][0] == "2위(종목2)는 보유 종목(X)과 최근 상관 0.70으로 같이 흔들립니다."
    assert "평균 상관은 0.00으로 그대로이고, 보유 종목까지 넣은 평균 상관이 0.23 → 0.00으로 확 줄고" in r["message"][1]


def test_many_swaps_stay_short():
    sc = list(np.linspace(1, .95, 20))
    r = advise(from_corr(sc, {(i, i + 1): .8 for i in range(1, 11, 2)}), k=10)
    assert len(r["swaps"]) == 5 and "5자리를 바꾸면(" in r["message"][1] and len(r["message"][1]) < 200


def test_shown_number_and_warning_agree():
    for rho, level in ((.5949, None), (.5951, "warn"), (.7449, "warn"), (.7451, "strong")):
        bk = dpa._Book(pair_then([.9, .8], rho=rho), None, dpa.Options(k=2))
        assert bk.pair(0, 1)["level"] == level


def test_json_numbers():
    c = from_corr([.9, .89, .88], {(1, 2): .6, (1, 3): .1, (2, 3): .2})
    o = advise(c, k=3)["options"]["original"]
    assert o["metrics"]["max_corr"] == pytest.approx(.6) and o["metrics"]["avg_corr"] == pytest.approx(.3)
    assert o["overlaps"][0]["corr_ci95"] == [.41, .74] and o["overlaps"][0]["n_days"] == 60


@pytest.mark.parametrize("days,known", [(39, False), (40, True)])
def test_min_obs_edge(days, known):
    c = pair_then([.9, .8])
    c[1]["returns"] = c[1]["returns"][:days] + [None] * (T - days)
    assert (advise(c, k=2)["change"]["avg_corr"]["before"] is not None) == known


def test_halt_and_break_edges():
    for zeros, known in ((30, True), (31, False)):
        c = pair_then([.9, .8])
        c[1]["returns"] = [0.0] * zeros + [v or 1e-4 for v in c[1]["returns"][zeros:]]
        assert (advise(c, k=2)["change"]["avg_corr"]["before"] is not None) == known
    for move, n in ((.34, 60), (.36, 59)):
        c = pair_then([.9, .8])
        c[1]["returns"][3] = move
        assert dpa._Book(c, None, dpa.Options(k=2)).pair(0, 1)["n_days"] == n


# ── 2단 브리핑: 교체안은 BUY 안에서만 · WAIT 은 참고 한 줄 (2027-01-02 사용자) ──
def tag(c, buckets):
    for x, b in zip(c, buckets):
        x["bucket"] = {"B": "BUY", "W": "WAIT", "O": "OBSERVE", "-": None}[b]
    return c


REF = "참고 · WAIT(반전 미확인 대기)"


def test_swap_comes_from_buy_even_if_wait_is_better():
    r = advise(tag(pair_then([.9, .89, .95, .94, .80]), "BBWWB"), k=2)
    assert [s["in_rank"] for s in r["swaps"]] == [5] and r["message"][1].startswith("BUY 안에서 2위(종목2) 대신 5위(종목5)로")
    assert r["reference_wait"] == [] and REF not in render(r) and not r["warnings"]


def test_wait_is_only_a_labelled_reference_line():
    c = tag(pair_then([.9, .89, .88, .87, .86], sectors=["반도체", "반도체", "보험", "통신", "식료품"]), "BBWWW")
    r = advise(c, k=2)
    assert r["status"] == "keep_no_buy" and r["swaps"] == [] and "분산안" not in r["choices"]
    assert r["options"]["diversified"]["same_as_original"] and [x["rank"] for x in r["reference_wait"]] == [3, 4]
    assert r["message"][1:] == [
        "3위부터는 매수(BUY) 후보가 없어 교체안은 내지 않았습니다.",
        "원래대로 / 직접 조합 중 어느 쪽으로 보실래요?",
        REF + ": [대기] 3위 종목3(보험, 상위 2개와 평균 상관 0.00) / [대기] 4위 종목4(통신, 상위 2개와 평균 상관 0.00) — 교체안이 아니라 지켜볼 종목입니다."]


def test_reference_only_when_overlap_remains_without_proposal():
    ind = ["가", "나", "다", "라"]
    assert advise(tag(one_factor([.9, .8, .7, .6], 0, ind), "BBWW"), k=2)["reference_wait"] == []          # 겹침이 없다
    r = advise(tag(pair_then([.9, .89, .2, .5], sectors=ind), "BBBW"), k=2)                               # BUY 는 점수 차가 커서 안 된다
    assert r["status"] == "keep_score_gap" and [x["rank"] for x in r["reference_wait"]] == [4]
    assert r["message"][1].startswith("BUY 안에서 ")


def test_reference_must_really_differ():
    """상위권·보유 종목과 겹치거나, 업종을 모르거나, 못 쟀거나, 이미 보유한 WAIT 은 참고로도 안 낸다."""
    ind = ["가", "나", "가", None, "라", "마", "바", "사"]
    c = tag(from_corr([.9, .89, .88, .87, .86, .85, .84, .83], {(1, 2): .8, (1, 5): .6, (2, 5): .5}, ind), "BBWWWWWW")
    c[5]["returns"] = None
    assert [x["rank"] for x in advise(c, k=2)["reference_wait"]] == [7, 8]
    assert [x["rank"] for x in advise(c, k=2, held=["000007"])["reference_wait"]] == [8]
    assert advise(c, k=2, held=[{"ticker": "000099", "sector": "바"}])["reference_wait"][0]["rank"] == 8
    c = tag(from_corr([.9, .89, .88], {(1, 2): .1, (1, 3): .3, (2, 3): .3}, ["가", "가", "나"]), "BBW")     # 상위권끼리보다 더 닮았다
    assert advise(c, k=2)["reference_wait"] == []


def test_weak_overlap_does_not_go_far():
    def c(near, buckets=None):
        ind = ["보험", "보험"] + (["보험"] * 2 if not near else ["통신"] * 2) + ["식료품", "화학"]
        x = from_corr([.9, .89, .88, .87, .86, .85], {}, ind)
        return tag(x, buckets) if buckets else x
    r = advise(c(False), k=2)                            # K=2 → 4위까지만. 풀 수 있는 것은 5·6위뿐
    assert r["status"] == "keep_too_far" and "4위보다 아래로 내려가지는 않았습니다" in r["message"][1] and "낫습니다" in r["message"][1]
    assert [s["in_rank"] for s in advise(c(True), k=2)["swaps"]] == [3]
    assert [s["in_rank"] for s in advise(c(False), k=2, weak_rank_limit=5)["swaps"]] == [5]
    r = advise(c(False, "BBWWWW"), k=2)                  # 참고 종목도 같은 선을 지킨다
    assert r["status"] == "keep_no_buy" and r["reference_wait"] == []


def test_strong_overlap_may_go_far_but_not_for_an_extra_weak_one():
    far = from_corr([.9, .89, .88, .87, .86], {(1, 2): .8, (1, 3): .8, (1, 4): .8, (2, 3): .7, (2, 4): .7, (3, 4): .7})
    assert [s["in_rank"] for s in advise(far, k=2)["swaps"]] == [5]
    c = from_corr([.9, .89, .88, .87, .86], {(1, 2): .8}, ["보험", "보험", "보험", "보험", "통신"])
    assert [s["in_rank"] for s in advise(c, k=2)["swaps"]] == [3]               # 5위는 업종 겹침까지 풀지만 멀다


def test_bucket_edges():
    c = tag(pair_then([.9, .89, .88, .87]), "BBO-")
    r = advise(c, k=2)
    assert r["status"] == "keep_no_buy" and r["reference_wait"] == [] and any("표시가 없는 후보 1개" in w for w in r["warnings"])
    c = tag(pair_then([.9, .99, .88]), "BWW")            # 상위 K 안의 WAIT 은 빼지 않고 알린다
    r = advise(c, k=2, pick=["000001", "000003"])
    assert ranks(r["options"]["original"]) == [1, 2] and "2위 종목2[대기]" in render(r)
    assert r["warnings"] == ["상위 2개 가운데 WAIT(반전 미확인 대기): 2위 종목2"]
    assert r["options"]["custom"]["message"][2] == "이 가운데 WAIT(반전 미확인 대기) 종목: 3위(종목3)"
    c[0]["bucket"] = 1
    with pytest.raises(ValueError):
        advise(c, k=2)


def test_too_far_reason_is_true():
    same = ["보험"] * 4 + ["통신"]
    assert advise(from_corr([.9, .89, .88, .87, .5], {}, same), k=2)["status"] == "keep_too_far"            # 멀고 점수도 낮다
    c = from_corr([.9, .89, .88, .87, .86], {}, same)
    c[0]["returns"] = None                               # 못 잰 상관을 '높지 않다'고 하지 않는다
    r = advise(c, k=2)
    assert r["status"] == "keep_too_far" and "상관은 못 잰 쌍이 있지만" in r["message"][1] and "경고선 아래" not in r["message"][1]
    c = from_corr([1.0, .80, .79, .78, .77, .76, .75], {}, ["가"] + ["보험"] * 5 + ["통신"])                 # 더 센 겹침이 있으면 '약한 겹침'이라 하지 않는다
    r = advise(c, k=3, held=["000001"])
    assert r["status"] == "keep_score_gap" and "약한 겹침이라" not in r["message"][1] and "6위보다 아래로" in r["message"][1]


def test_two_references_differ_from_each_other():
    c = tag(from_corr([.9, .89, .88, .87, .86], {(1, 2): .8, (3, 4): .9}, ["가", "가", "나", "다", "라"]), "BBWWW")
    assert [x["rank"] for x in advise(c, k=2, weak_rank_limit=9)["reference_wait"]] == [3, 5]


def test_reference_says_how_many_were_measured():
    c = tag(from_corr([.95, .94, .93, .92, .91, .90], {}, ["가", "가", "다", "라", "마", "바"]), "BBBBBW")
    c[1]["returns"] = c[2]["returns"] = None
    assert "상위 5개 중 잰 3개와 평균 상관" in advise(c, k=5)["message"][-1]
    c[3]["returns"] = None                               # 절반도 못 쟀으면 내지 않는다
    assert advise(c, k=5)["reference_wait"] == []
    c = tag(from_corr([.9, .89, .88], {(1, 2): .8}, ["가", "나", "다"]), "BBW")
    c[1]["returns"] = c[1]["returns"][:45] + [None] * 15
    c[2]["returns"] = [None] * 15 + c[2]["returns"][15:]                                                  # 2위와 함께 거래된 날이 30일
    assert advise(c, k=2)["reference_wait"] == []


def test_unlabelled_top_stock_is_named():
    r = advise(tag(from_corr([.9, .89, .88], {(1, 2): .8}), "-BB"), k=2)
    assert r["status"] == "proposal" and r["warnings"] == ["상위 2개 가운데 BUY/WAIT 표시 없음: 1위 종목1"]


@pytest.mark.parametrize("seed", range(40))
def test_bucket_invariants_on_random_lists(seed):
    """어떤 목록에서도: 들이는 종목은 BUY 뿐 · WAIT 은 교체안이 없을 때만 최대 2개 · 원래안은 그대로."""
    g = np.random.default_rng(1000 + seed)
    n, k = int(g.integers(4, 22)), int(g.integers(2, 6))
    f, nb = g.normal(size=(3, T)), int(g.integers(0, n + 1))
    c = [stock(i + 1, float(g.uniform(.7, 1)), .1 * (f[g.integers(3)] * g.uniform(0, 2) + g.normal(size=T)), str(g.integers(6))) for i in range(n)]
    r = advise(tag(c, "B" * nb + "W" * (n - nb)), k=k)
    assert ranks(r["options"]["original"]) == list(range(1, min(n, k) + 1))
    assert all(s["in_rank"] <= nb for s in r["swaps"])
    ref = r["reference_wait"]
    assert len(ref) <= 2 and all(x["bucket"] == "WAIT" and x["rank"] > k and x["max_corr_to_top"] < .6 for x in ref)
    assert not (ref and r["swaps"]) and (REF in r["message"][-1]) == bool(ref) and len(r["message"]) <= 4
    json.dumps(r, allow_nan=False)


# ── 직접 조합 · 문장 · 입력 오류 ─────────────────────────
def test_custom_pick_is_compared_with_original():
    r = advise(pair_then([.9, .89, .88, .5]), k=2, pick=["000004", "000001"])
    c = r["options"]["custom"]
    assert ranks(c) == [1, 4] and c["change"]["avg_corr"]["after"] == pytest.approx(0, abs=1e-6)
    assert c["change"]["avg_score"]["given_up"] == pytest.approx(.195) and "직접 고르신 2개" in render(r)
    for bad in (["999999"], ["000001", "000001"], []):
        with pytest.raises(ValueError):
            advise(pair_then([.9, .89, .88]), k=2, pick=bad)


def test_message_matches_requested_shape():
    c = pair_then([.91, .90, .60, .50, .895], rho=.78, sectors=["반도체", "반도체", "보험", "통신", "식료품"])
    r = advise(c, k=2)
    assert r["message"] == [
        "상위 1·2위(종목1·종목2)는 같은 업종(반도체)에 최근 상관 0.78로 강하게 같이 흔들립니다.",
        "2위(종목2) 대신 5위(종목5)로 바꾸면 평균 상관이 0.78 → 0.00으로 확 줄고, 업종은 1 → 2개가 되고, 평균 점수 차이는 0.002(0.3%)뿐이에요.",
        "원래대로 / 분산안 / 직접 조합 중 어느 쪽으로 보실래요?"]


@pytest.mark.parametrize("v,s", [(.70, "0.70으로"), (.71, "0.71로"), (.73, "0.73으로"), (.76, "0.76으로"), (.78, "0.78로"), (.79, "0.79로")])
def test_particles(v, s):
    assert dpa._ro(dpa._c(v)) == s


def test_bad_inputs():
    ok = pair_then([.9, .8, .7])
    for breaker in (lambda c: c[0].update(ticker=1), lambda c: c[1].update(ticker="000001"), lambda c: c[0].update(score=float("nan")),
                    lambda c: c[0].update(score="0.9"), lambda c: c[0].update(score=10 ** 400),
                    lambda c: c[0].update(themes=5), lambda c: c[0].update(returns=5), lambda c: c[0].update(returns=["0.01"] * T), lambda c: c[0].update(returns=c[0]["returns"][1:]),
                    lambda c: c[0].update(returns={"20261103": .01}), lambda c: c[0].update(returns={"어제": .01}),
                    lambda c: c[0].update(returns={"20261103": .01, "2026-11-03": .02}),
                    lambda c: [s.update(returns=[v * 1000 for v in s["returns"]]) for s in c]):
        c = copy.deepcopy(ok)
        breaker(c)
        with pytest.raises(ValueError):
            advise(c, k=2)
    for kw in ({"k": 0}, {"k": True}, {"k": 2.0}, {"min_obs": 61}, {"warn_corr": .8}, {"max_avg_loss": 10}, {"max_swaps": -1}):
        with pytest.raises(ValueError):
            advise(ok, **kw)
    for held in ("000001", 5, {"ticker": "000001"}):
        with pytest.raises(ValueError):
            advise(ok, k=2, held=held)


def test_cli(tmp_path, capsys):
    f = tmp_path / "c.json"
    f.write_text(json.dumps({"candidates": pair_then([.9, .89, .88]), "held": []}), encoding="utf-8")
    assert dpa.main(["--input", str(f), "--k", "2", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "proposal"
    assert dpa.main(["--input", str(f), "--k", "2", "--held", "000003", "--pick", "000001,000003"]) == 0
    assert "직접 고르신" in capsys.readouterr().out
    args = ["--input", str(f), "--k", "2", "--json"]

    def run(*more):
        assert dpa.main([*args, *more]) == 0
        return json.loads(capsys.readouterr().out)
    assert run("--held", "000001")["options"]["original"]["metrics"]["held_same"] == 1
    assert run("--max-swaps", "0")["status"] == "keep_swaps_off"
    assert run("--max-avg-loss", "0")["status"] == "keep_score_gap" == run("--max-swap-drop", "0")["status"]
    f.write_text("\ufeff" + json.dumps({"candidates": pair_then([.9, .89, .88]), "held": ["000002"]}), encoding="utf-8")
    assert run()["options"]["original"]["metrics"]["held_same"] == 1
    f.write_text("{}", encoding="utf-8")
    assert dpa.main(["--input", str(f)]) == 2 and "candidates" in capsys.readouterr().err
    assert dpa.main(["--input", str(tmp_path / "없음.json")]) == 2


def test_module_reads_no_db_or_network():
    src = (HERE / "diversified_pick_advisor.py").read_text(encoding="utf-8")
    assert not any(w in src for w in ("sqlite3", "requests", "urllib", "history.db", "large_verdict_status"))
