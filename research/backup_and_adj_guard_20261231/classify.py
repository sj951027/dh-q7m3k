# -*- coding: utf-8 -*-
"""끊긴 42종목(43자리)의 원인 분류 + 다시 받을 순서(읽기 전용 · 개수만 — 점수 값·수익은 읽지도 찍지도 않는다).

원인 근거 등급: 가 = 공개 자료를 열어 비율·날짜를 확인하고 이론 배수를 다시 계산해 맞음(두 번째 조사자가 반박 시도) ·
               나 = 공시 표(dart_events) 제목 + 뒤에 바뀐 상장주식수가 배수와 맞음 · 다 = 공시 표 제목과 날짜만 맞음(비율은 확인 안 함)
순서: 1 = 아직 안 끝난 판정·관측에 닿는다(ls_t1 h120 보유 창 · ld_a 120일 창 · v30/v32a/lv_b/lv_e 상위 10 의 40일 창이 끊긴 날을 걸치고 그 창이 아직 열려 있다)
      (lv_e 2차 창의 전체 행 20일 창에는 114810 9칸·282880 2칸도 걸치지만, 그 판정이 끝난 뒤 다시 받는 것이 전제라 1에 안 넣었다)
      2 = 1은 아니지만 끊긴 날이 최근 60거래일 안이다(저변동 60일 창이 지금도 틀어진다)
      3 = 252일 창(52주 고점 등)만 남았다   ·   못 함 = 상장목록에 없어 --tickers 로 안 받아진다
실행: python -X utf8 classify.py   (scan_breaks.py · fresh_compare.py · late_fixed_scan.py 뒤)  → out/classified.csv
"""
import bisect
import collections
import csv
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = ROOT.parent / "dh-q7m3k-data"
BONUS, MIX, PAID, SDIV, SPIN, CUT, RESET = "무상증자", "유무상증자", "유상증자 권리락", "주식배당", "인적분할", "감자", "장기 정지 뒤 기준가 재설정"
CAUSE = {t: BONUS for t in "183300 008470 476830 494120 002070 327260 340570 000500 004270 240600 024850".split()}
CAUSE.update({t: MIX for t in "356860 348340 008830 052710".split()})
CAUSE.update({t: PAID for t in "210980 208640 321370 047920 255220 012200 012205 466100 115180 114810 042940 187660 199800 207940".split()})
CAUSE.update({t: SDIV for t in "001530 012280 282880 038070 111110 045300 036810".split()})
CAUSE.update({"051360": SPIN, "000880": SPIN, "066790": CUT, "089150": RESET, "465320": RESET, "468760": RESET})
WEB = set("001530 012280 282880 038070 111110 045300 036810 051360 000880 066790 208640 210980 089150 465320 468760 012200 012205 207940".split())
NAMES = {"465320": "교보15호스팩", "468760": "유진스팩10호", "089150": "케이씨티", "012205": "계양전기우", "045300": "성우테크론", "282880": "코윈테크(코윈로보틱스)"}


def ro(p):
    c = sqlite3.connect(f"{Path(p).resolve().as_uri()}?mode=ro", uri=True); c.execute("PRAGMA query_only=1")
    return c


def main():
    rd = lambda n: list(csv.DictReader(open(HERE / "out" / n, encoding="utf-8-sig")))
    br, fresh, late = rd("breaks.csv"), {r["ticker"]: r for r in rd("fresh_compare.csv")}, rd("late_fixed.csv")
    assert {b["ticker"] for b in br} == set(CAUSE), sorted({b["ticker"] for b in br} ^ set(CAUSE))
    o, h = ro(DATA / "ohlcv.db"), ro(ROOT / "history.db")
    days = [d for (d,) in o.execute("SELECT DISTINCT date FROM daily_ohlcv ORDER BY date")]; at = {d: i for i, d in enumerate(days)}; last = len(days) - 1
    live = {t for (t,) in o.execute("SELECT ticker FROM daily_ohlcv WHERE date=?", (days[-1],))}
    pos = lambda d: bisect.bisect_right(days, str(d)) - 1

    def crosses(run, bd, hold):
        """run 다음 날 사서 hold 거래일 들고 있는 창이 끊긴 자리(전날→그날)를 걸치고, 그 창이 아직 안 닫혔나."""
        e = pos(run) + 1
        return e < at[bd] <= e + hold and e + hold > last
    T = tuple(CAUSE); q = ",".join("?" * len(T)); cells = collections.defaultdict(collections.Counter); top = {}
    for tbl, col, model in (("v3_scores", "final_score_v3", "v30"), ("v3_scores", "final_score_v3", "v32a"), ("lowvol_scores", "lowvol_score", "lv_b"), ("lowvol_scores", "lowvol_score", "lv_e")):
        # 순위만 구한다(점수 값은 밖으로 안 나온다)
        top[model] = h.execute(f"SELECT run_id, ticker FROM (SELECT run_id, ticker, ROW_NUMBER() OVER (PARTITION BY run_id, lower(market) ORDER BY {col} DESC, ticker) r FROM {tbl} WHERE model_id=? AND {col}>-999) WHERE r<=10", (model,)).fetchall()
    big = h.execute(f"SELECT run_id, ticker FROM large_final WHERE run_id>='20260806' AND ticker IN ({q})", T).fetchall()
    lead = h.execute(f"SELECT run_id, ticker FROM lead_picks WHERE model_id='ld_a' AND ticker IN ({q})", T).fetchall()
    recent = collections.Counter(str(t).zfill(6) for (t,) in h.execute("SELECT ticker FROM stage1_oversold WHERE run_id >= ?", (days[-20],)))
    rows = []
    for b in br:
        t, bd = b["ticker"], b["break_date"]; f = fresh[t]
        c = {m: sum(1 for r, x in top[m] if str(x).zfill(6) == t and crosses(r, bd, 40)) for m in top}
        c["ls_t1 h120"] = sum(1 for r, x in big if str(x).zfill(6) == t and crosses(r, bd, 120)); c["ld_a 120일"] = sum(1 for r, x in lead if str(x).zfill(6) == t and crosses(r, bd, 120))
        age = last - at[bd]; hit = {k: v for k, v in c.items() if v}
        sh = float(b["shares_factor"]) if b["shares_factor"] else None
        # 상장주식수의 계단(앞 ÷ 뒤): 끊기기 전 값에서 바로 간 것과 이어진 계단끼리(유무상증자는 유상분·무상분이 따로 상장된다) 가운데 배수에 가장 가까운 것
        step = [int(b["shares_before"])] + [s for (s,) in o.execute("SELECT shares FROM daily_ohlcv WHERE ticker=? AND date>=? AND shares>0 ORDER BY date", (t, bd))]
        step = [s for i, s in enumerate(step) if i == 0 or s != step[i - 1]]
        sf = min([step[0] / s for s in step[1:]] + [a / z for a, z in zip(step, step[1:])], key=lambda x: abs(x - float(b["factor"])), default=None)
        grade = "가" if t in WEB else "나" if CAUSE[t] in (BONUS, MIX) and sf and abs(sf - float(b["factor"])) < 0.01 else "다"
        pr = "못 함" if t not in live else "1" if hit else "2" if age <= 60 else "3"
        rows.append(dict(priority=pr, ticker=t, name=NAMES.get(t, b["name"]), cause=CAUSE[t], evidence=grade, gap_pct=b["gap_pct"], factor=b["factor"], shares_factor=round(sf, 5) if sf else "", break_date=bd, first_seen_run=b["first_seen_run"], first_seen_sure=b["first_seen_sure"],
                         in_issue10=b["in_issue10"], fresh_ok=int(f["result"] == "받음" and float(f["post_same"]) == 1 and int(f["breaks_in_fresh"]) == 0), old_rows=f["n_pre"], vol_factor=f["vol_pre_med"], trading_days_since=age, out_of_60d_after=max(0, 60 - age), out_of_252d_after=max(0, 252 - age),
                         in_stage1_last20=recent[t], hit=" ".join(f"{k}:{v}" for k, v in hit.items())))
    rows.sort(key=lambda r: ({"1": 1, "2": 2, "3": 3}.get(r["priority"], 9), -abs(float(r["gap_pct"]))))
    with open(HERE / "out" / "classified.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    C = collections.Counter
    print("전체:", dict(C(r["cause"] for r in rows))); i10 = [r for r in rows if r["in_issue10"] == "1"]
    print("이슈 #10 33종목:", len(i10), dict(C(r["cause"] for r in i10))); print("5% 이하:", dict(C(r["cause"] for r in rows if abs(float(r["gap_pct"])) <= 5)))
    print("근거:", dict(C(r["evidence"] for r in rows)), "· 다시 받으면 이어짐", sum(r["fresh_ok"] for r in rows), "/", len(rows), "· 옛 배수 행", sum(int(r["old_rows"]) for r in rows), "· 뒤늦게 고쳐진 자리", [(x["ticker"], x["break_date"]) for x in late])
    w2 = h.execute(f"SELECT run_id, ticker FROM lowvol_scores WHERE model_id='lv_e' AND run_id>='20261104' AND ticker IN ({q})", T).fetchall()
    old = {r["ticker"] for r in i10}; bd = {b["ticker"]: b["break_date"] for b in br}; span = lambda r, t, n: pos(r) + 1 < at[bd[t]] <= pos(r) + 1 + n
    tp = [(r, str(t).zfill(6)) for r, t in top["lv_e"] if str(r) >= "20261104" and str(t).zfill(6) in bd]
    print(f"lv_e 2차 창(11/04~{days[-1]}) 칸 수만: 점수 행 {len(w2)}(33종목 몫 {sum(t in old for _, t in w2)}) · 20일 창이 끊긴 자리를 걸치는 칸 {sum(span(r, t, 20) for r, t in w2)}(33종목 몫 {sum(span(r, t, 20) for r, t in w2 if t in old)})"
          f" · 상위 10 칸 {len(tp)} {dict(C(t for _, t in tp))} · 그중 끊긴 날 이후 run {sum(str(r) >= bd[t] for r, t in tp)} · 상위 10 에서 20일 창이 걸치는 칸 {sum(span(r, t, 20) for r, t in tp)}")
    for p in ("1", "2", "3", "못 함"):
        g = [r for r in rows if r["priority"] == p]; print(f"\n[{p}] {len(g)}종목:", ",".join(r["ticker"] for r in g))
        for r in g:
            print(f"  {r['ticker']} {r['name']} | {r['cause']}({r['evidence']}) | {r['gap_pct']}% | 주식수비 {r['shares_factor']} | 끊긴 행 {r['break_date']} · 처음 {r['first_seen_run']} | {r['trading_days_since']}일 지남 | 최근20run {r['in_stage1_last20']} | {r['hit']}")


if __name__ == "__main__":
    main()
