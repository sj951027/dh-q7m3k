# -*- coding: utf-8 -*-
"""demo_build_input.py — 데모 1회용 입력 만들기. 2026-11-03 까지의 자료만 읽는다.

    python -B -X utf8 demo_build_input.py --root <저장소 루트> --out <저장소 밖 경로>/demo_input.json

결과를 보기 전에 정한 것: 모델 v30 · run 20261103(11/04 직전 마지막 run) · 코스피 · 화면과 같은 순서(BUY → WAIT, 그 안에서 점수순) ·
앞 20종목 · K=5 · 보유 종목 없음. 결과가 밋밋해도 날짜나 시장을 바꿔 다시 돌리지 않는다.

읽는 것: history.db 의 v3_scores(v30)·stage3_final(이름) · ohlcv.db 의 종가(둘 다 읽기 전용) ·
업종은 지금 캐시가 아니라 그날 밤 배치가 커밋한 표(9bf244d 의 docs/latest_kospi_enriched.csv · 2026-11-03 20:55).
종가는 나중에 소급 수정된 값일 수 있다(날짜는 11/03 까지).
읽지 않는 것: 저변동(lv_*) 점수, 수익·IC 표, research/large_verdict_status.md, docs/leaderboard*, 매매 기록.
종목별 수익률이 든 출력 파일은 저장소에 넣지 않는다.
"""
import argparse
import csv
import io
import json
import sqlite3
import subprocess
from pathlib import Path

SECTOR_COMMIT = "9bf244d"     # 2026-11-03 20:55 자동 커밋
CUTOFF = "20261103"            # 이 날까지만. 2026-11-04 부터는 lv_e 2차 창이라 열지 않는다
MODEL, RUN, MARKET, TOP, DAYS = "v30", "20261103", "kospi", 20, 60


def ro(path):
    return sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)


def returns(con, ticker, asof, days=DAYS):
    """asof 까지의 하루 수익률 {날짜: 값}. 거래정지·거래량 0 인 날과 그 다음 날은 비운다."""
    if asof > CUTOFF:
        raise ValueError(f"{CUTOFF} 뒤 자료는 열지 않는다: {asof}")
    rows = con.execute("SELECT date, close, volume, is_suspended FROM daily_ohlcv WHERE ticker=? AND date<=? ORDER BY date DESC LIMIT ?",
                       (ticker, asof, days + 1)).fetchall()[::-1]
    live = [bool(c and c > 0 and v and not s) for _, c, v, s in rows]
    return {rows[i][0]: rows[i][1] / rows[i - 1][1] - 1 if live[i] and live[i - 1] else None for i in range(1, len(rows))}


def sectors(root, market):
    """기준일에 공개된 업종 {종목코드: 업종}."""
    raw = subprocess.run(["git", "-C", str(root), "show", f"{SECTOR_COMMIT}:docs/latest_{market}_enriched.csv"], capture_output=True, check=True).stdout
    return {r["ticker"].zfill(6): r["sector"] for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))}


def build(root, run=RUN, market=MARKET):
    if run > CUTOFF:
        raise ValueError(f"{CUTOFF} 뒤 run 은 열지 않는다: {run}")
    root = Path(root)
    sector = sectors(root, market)
    h, o = ro(root / "history.db"), ro(root.parent / "dh-q7m3k-data" / "ohlcv.db")
    try:
        rows = h.execute("SELECT s.ticker, MAX(f.name), s.final_score_v3, s.bucket FROM v3_scores s LEFT JOIN stage3_final f "
                         "ON f.run_id=s.run_id AND f.market=s.market AND f.ticker=s.ticker "
                         "WHERE s.model_id=? AND s.run_id=? AND s.market=? AND s.bucket IN ('BUY','WAIT') GROUP BY s.ticker "
                         "ORDER BY CASE s.bucket WHEN 'BUY' THEN 0 ELSE 1 END, s.final_score_v3 DESC, s.ticker LIMIT ?",
                         (MODEL, run, market, TOP)).fetchall()
        cands = [{"ticker": t, "name": n or t, "score": s, "sector": sector.get(t), "bucket": b, "returns": returns(o, t, run)}
                 for t, n, s, b in rows]
    finally:
        h.close()
        o.close()
    return {"model": MODEL, "run_id": run, "market": market, "candidates": cands}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    out = Path(a.out).resolve()
    if Path(__file__).resolve().parents[2] in out.parents or Path(a.root).resolve() in out.parents:
        raise SystemExit("종목별 수익률 파일은 저장소 안에 만들지 않는다 — 바깥 경로를 준다")
    d = build(a.root)
    last = max((x for c in d["candidates"] for x in c["returns"]), default=None)
    assert last is None or last <= CUTOFF
    out.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    print(f"{len(d['candidates'])}종목 · 마지막 날짜 {last}")
