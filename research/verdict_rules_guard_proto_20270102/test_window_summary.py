# -*- coding: utf-8 -*-
"""window_summary.py — 공개 판정문·감사 보고서 숫자 재현 · 합산하면 안 되는 경우."""
import json
from dataclasses import replace

import pytest
from scipy.stats import ttest_1samp

import window_summary as ws

A, B = ws.EXAMPLE


def test_v30_two_windows_match_audit():
    c = ws.combine([A, B])
    assert c["mean"] == pytest.approx(.059, abs=.0005) and c["t"] == pytest.approx(.92, abs=.005) and c["df"] == 1
    assert c["p_upper"] == pytest.approx(.26, abs=.005) and c["sd"] == pytest.approx(.091, abs=.0005)
    assert [round(c["dsr"][n], 2) for n in (1, 4, 15, 28)] == [.72, .36, .15, .10]
    assert c["mixed"] and ws.reading(c) == "0과 구분 안 됨"


# 감사 보고서 §3-3 (SR, T, N_eff 1·4·15·28)
@pytest.mark.parametrize("sr,t,want", [(1.05, 20, (1, 1, .99, .98)), (.98, 5, (.95, .77, .56, .48)), (1.46, 23, (1, 1, 1, 1)), (.65, 2, (.72, .36, .15, .10)),
                                       (2.10, 9, (1, 1, .99, .99)), (2.10, 3.0, (.95, .86, .75, .70))])
def test_dsr_matches_audit_table(sr, t, want):
    for n, w in zip((1, 4, 15, 28), want):
        assert ws.deflated_sharpe(sr, t, n) == pytest.approx(w, abs=.0101)


def test_t_test_matches_scipy():
    v = [.1, .02, .07]
    c = ws.combine([replace(A, name=str(i), mean=m, start=f"2030-0{i}-01", end=f"2030-0{i}-28") for i, m in enumerate(v, 1)])
    r = ttest_1samp(v, 0, alternative="greater")
    assert c["p_upper"] == pytest.approx(r.pvalue) and c["t"] == pytest.approx(r.statistic)
    assert c["ci"] == pytest.approx(tuple(ttest_1samp(v, 0).confidence_interval(.95)))


def test_labels_stay_verbatim_and_come_first():
    line = ws.one_line(ws.combine([B, A]))                                          # 순서를 바꿔 넣어도 시간순
    assert line.startswith("1차 유의(2026-08-09) · 2차 노이즈(2026-10-18) │ 2창 합산 +0.059 · 한쪽 p 0.26 · 0과 구분 안 됨 · DSR 0.72→0.10")
    md = ws.markdown(ws.combine([A, B]))
    assert "| 1차 | 유의 |" in md and "| 2차 | 노이즈 |" in md and "엇갈린다" in md and "못 가렸다" in md


def test_one_window_is_not_combined():
    c = ws.combine([A])
    assert c["p_upper"] is None and "창 1개" in ws.one_line(c) and "창 1개" in ws.markdown(c)


def test_overlap_is_refused_and_touching_is_allowed():
    assert "겹친다" in ws.one_line(ws.combine([A, replace(B, start="2026-08-08")]))
    assert ws.combine([A, replace(B, start=A.end)])["status"] == "합산"
    big = replace(A, end="2026-12-31"); mid = replace(B, name="2차"); last = replace(B, name="3차", start="2026-11-01", end="2026-11-30")
    assert "겹친다" in ws.combine([big, mid, last])["status"]
    inner = [replace(A, name="1차", start="2030-01-01", end="2030-06-30"), replace(A, name="2차", start="2030-07-01", end="2030-07-10"), replace(A, name="3차", start="2030-07-05", end="2030-08-10")]
    assert "겹친다" in ws.combine(inner)["status"]


def test_refusals():
    with pytest.raises(ValueError): ws.combine([])
    with pytest.raises(ValueError): ws.combine([A, replace(B, metric="순위상관 h60")])
    with pytest.raises(ValueError): replace(A, mean=float("nan"))
    with pytest.raises(ValueError): replace(A, start="2026-12-01")
    with pytest.raises(ValueError): ws.deflated_sharpe(1, 1, 4)
    c = ws.combine([A, replace(B, mean=A.mean)])
    assert c["p_upper"] is None and "차이가 0" in c["status"]


def test_reading_edges():
    c = ws.combine([A, B])
    assert [ws.reading({**c, "p_upper": p}) for p in (.0249, .025, .975, .9751)] == ["0보다 큼", "0과 구분 안 됨", "0과 구분 안 됨", "0보다 작음"]
    neg = ws.combine([replace(A, mean=-.100), replace(B, mean=-.101)])
    assert ws.reading(neg) == "0보다 작음" and neg["p_upper"] > .99


def test_same_labels_are_not_called_mixed():
    c = ws.combine([A, replace(B, label="유의")])
    assert not c["mixed"] and "엇갈" not in ws.markdown(c)


def test_cli(tmp_path, capsys):
    f = tmp_path / "w.json"; f.write_text(json.dumps([w.__dict__ for w in (A, B)], ensure_ascii=False), encoding="utf-8")
    ws.main(["--json-in", str(f)]); a = capsys.readouterr().out
    ws.main(["--example"]); assert a == capsys.readouterr().out
    ws.main(["--example", "--markdown", "--n-eff", "4"]); assert "| 0.36 |" in capsys.readouterr().out


# ── 독립 검토 뒤 덧붙인 시험 ──
def test_reading_never_contradicts_interval():
    for v in ((.15, .11), (.04, .14, .10), (.10, .11, .12), (-.10, -.11, -.12), (.2, .19)):
        c = ws.combine([replace(A, name=str(i), mean=m, start=f"2030-0{i}-01", end=f"2030-0{i}-28") for i, m in enumerate(v, 1)])
        lo, hi = c["ci"]
        assert ws.reading(c) == ("0보다 큼" if lo > 0 else "0보다 작음" if hi < 0 else "0과 구분 안 됨")


def test_mixed_date_style_does_not_hide_overlap():
    third = replace(B, name="3차", start="2026-09-01", end="2026-11-16")
    assert "겹친다" in ws.combine([replace(A, end="20260809"), B, third])["status"]
    assert replace(A, end="20260809") == A


def test_dsr_ceiling_with_two_windows():
    assert ws.dsr_ceiling(2) == pytest.approx(.9214, abs=1e-4) and ws.dsr_ceiling(3) > .95
    assert ws.deflated_sharpe(1e6, 2, 1) == pytest.approx(ws.dsr_ceiling(2))
    two, three = ws.combine([A, B]), ws.combine([A, B, replace(B, name="3차", start="2026-10-17", end="2026-12-30")])
    assert "최대 0.92" in ws.one_line(two) and "통상 기준" not in ws.markdown(two)
    assert "최대" not in ws.one_line(three) and "통상 기준" in ws.markdown(three)


def test_other_model_is_refused():
    with pytest.raises(ValueError, match="모델"): ws.combine([A, replace(B, model="lv_b")])
