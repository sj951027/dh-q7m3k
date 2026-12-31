# -*- coding: utf-8 -*-
"""코드 사본 하나로 '오늘의 과매도 목록' 페이지·텔레그램 글·수급 JSON 을 실제 자료로 만들어 <출력 폴더>에 둔다. verify_patches.py 가 고치기 전/후로 한 번씩 부른다.

사용: python -B -X utf8 dump_outputs.py <코드 사본> <출력 폴더> <저장소>
실제 저장소·DB 는 읽기만 한다(SQLite 는 모두 mode=ro 로 바꿔 연다 · 네트워크·텔레그램 안 씀 · 쓰는 곳은 출력 폴더뿐).
눈가림: research/large_verdict_status.md 와 성적·판정 파일은 읽지 않는다. scoreboard.json 에서는 텔레그램 🚦 가 쓰는 buy_context(시장 전체 과거 기록)만 꺼낸다.
"""
import contextlib
import io
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

CODE, OUT, REPO = (Path(a).resolve() for a in sys.argv[1:4])
DATA = REPO.parent / "dh-q7m3k-data"
OUT.mkdir(parents=True, exist_ok=True); (OUT / "docs").mkdir(exist_ok=True)
os.environ["OHLCV_DB"] = str(DATA / "ohlcv.db"); os.environ["OHLCV_10Y_DB"] = str(DATA / "ohlcv_10y.db")
_connect = sqlite3.connect


def ro(path, *a, **k):
    """무엇을 열든 읽기 전용으로."""
    p = str(path)
    return _connect(p if p.startswith("file:") else f"file:{Path(p).resolve().as_posix()}?mode=ro", uri=True)


sqlite3.connect = ro
os.chdir(OUT); sys.path.insert(0, str(CODE))
load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
save = lambda name, o: (OUT / name).write_text(o if isinstance(o, str) else json.dumps(o, ensure_ascii=False, indent=1, sort_keys=True, default=str), encoding="utf-8")

# ── 1. 오늘의 과매도 목록(docs/index.html · docs/data.json)
import build_dashboard as bd
bd.DB_PATH = REPO / "history.db"; bd.V3_DIR = REPO / "v3_archive"
if hasattr(bd, "SECTOR_CACHE"):
    bd.SECTOR_CACHE = REPO / "sector_cache.json"
log = io.StringIO()
with contextlib.redirect_stdout(log):
    payload = bd.build_data_payload()
stamp = payload.pop("generated_at")
save("payload.json", payload)
save("index.html", bd.HTML_TEMPLATE.replace("__DATA__", json.dumps({"generated_at": "-", **payload}, ensure_ascii=False, default=str)))

# ── 2. 지난 날짜 전부: 순위 목록(상위 30)과, 고친 코드면 업종 중복 줄까지
snap = {p.stem[-8:]: load(p) for p in sorted((DATA / "sector_snapshots").glob("sector_cache_*.json"))}
now_map = load(REPO / "sector_cache.json"); hist = {}; dup = []
for f in sorted(bd.V3_DIR.glob("v3_*_20*.csv")):
    mkt, d = re.fullmatch(r"v3_(kospi|kosdaq)_(\d{8})", f.stem).groups() if re.fullmatch(r"v3_(kospi|kosdaq)_(\d{8})", f.stem) else (None, None)
    if not mkt:
        continue
    t = bd.load_v3_top(mkt, run_id=d)
    if t is None:
        t = bd.load_v3_top(mkt, run_id=d, buckets=("BUY", "WAIT", "OBSERVE", "WATCH"))
    if t is None:
        continue
    before = t.fillna("-").to_dict(orient="records")
    if hasattr(bd, "sector_dup_text"):
        dup.append([d, mkt, "그날" if d in snap else "지금", bd.sector_dup_text(t["ticker"], snap.get(d, now_map))])
        assert t.fillna("-").to_dict(orient="records") == before, "목록이 바뀌었다"
    hist[f"{d} {mkt}"] = before
save("lists.json", hist); save("dup_history.json", dup)

# ── 3. 수급 JSON(docs/market_flows_obs.json) — 새로 받지 않고 DB 에서 다시 계산
import market_flows_obs as mo
mo.__file__ = str(REPO / "market_flows_obs.py")          # 거래일 달력(ohlcv.db)을 찾는 기준 폴더
con = ro(DATA / "market_flows_10y.db"); fj = mo.build_json(con, {"status": "skipped"}); con.close(); fj.pop("generated_at")
save("flows.json", fj)

# ── 4. 텔레그램 글(보내지 않는다). 모델 현황 칸은 가짜 한 줄 — 실제 leaderboard.json 은 읽지 않는다
import notify_telegram as nt
D = OUT / "docs"; nt.HERE = OUT; nt.LARGE_STATUS_MD = OUT / "없음.md"
for fn in ("_freshness_warnings", "_input_coverage_warnings", "_value_missing_warning", "_value_stale_warning", "_backup_warning", "_krx_password_reminder", "_failed_steps"):
    setattr(nt, fn, lambda *a, **k: [])
nt._uni_latest2 = lambda m: (None, None); nt._date_head_v3 = lambda: str(payload["latest"]["kospi"]["meta"].get("run_id"))
W = lambda n, o: (D / n).write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")
W("data.json", {"regime_ad": payload.get("regime_ad")}); W("scoreboard.json", {"buy_context": load(REPO / "docs" / "scoreboard.json").get("buy_context")})
W("leaderboard.json", {"status": "ok", "min_oos": 40, "models": [{"model": "가짜", "track": "v3", "oos_days": 1}]})
W("market_flows_obs.json", load(REPO / "docs" / "market_flows_obs.json"))
save("telegram.txt", nt.build_message())
k = load(D / "market_flows_obs.json")["markets"]["KOSPI"]; same = k["data_as_of"] == ((payload.get("regime_ad") or {}).get("kospi") or {}).get("date")
save("expect.json", {"lines": 2 if same and k.get("w60") else 0, "same_date": same, "w60": bool(k.get("w60"))})
# 합성 예시: 코스피 등락만 −7.0% 로 바꾼 날(라벨이 '진입 유리'가 되는 날의 모습)
crash = json.loads(json.dumps(payload["regime_ad"])); crash["kospi"]["r20_pct"] = -7.0
W("data.json", {"regime_ad": crash}); save("telegram_crash.txt", "\n".join(nt._regime_block() or [])); W("data.json", {"regime_ad": payload["regime_ad"]})
(D / "market_flows_obs.json").unlink()
save("telegram_no_flows.txt", nt.build_message())
