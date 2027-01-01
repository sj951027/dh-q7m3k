# -*- coding: utf-8 -*-
"""본 수집의 호출량을 어림할 재료를 로컬 목록(ohlcv.db dart_events, 읽기 전용)과 raw/ 목록 응답으로 잰다. 네트워크 0.
자기주식 유형은 읽지 않는다(kr_events 트랙). 사용: python measure_volume.py <ohlcv.db 경로>"""
import glob
import json
import sqlite3
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from kr_filing_parser.titles import classify  # noqa: E402

con = sqlite3.connect(f"file:{Path(sys.argv[1]).as_posix()}?mode=ro", uri=True)
days = [r[0] for r in con.execute("SELECT DISTINCT date FROM daily_ohlcv WHERE date>='2026-10-01' OR date>='20261001' ORDER BY 1")]
days = sorted({d.replace("-", "") for d in days if d.replace("-", "") >= "20261001" and d.replace("-", "") <= "20261231"})
ev = con.execute("SELECT rcept_no,rcept_dt,ticker,report_nm FROM dart_events WHERE event_type NOT IN ('buyback','buyback_sell','retire')").fetchall()
kinds, need = Counter(), defaultdict(Counter)
base = defaultdict(list)
for no, d, tk, nm in ev:
    t = classify(nm)
    if t.kind in ("PAID_IN", "PAID_BONUS_MIX", "CB", "BW", "EB"):
        kinds[(t.kind, t.correction or "ORIGINAL")] += 1
        if t.needs_document:
            need[d][t.kind] += 1
        if not t.correction:
            base[(tk, t.kind, d)].append(no)
q4 = [sum(need[d].values()) for d in days]
allq = sorted((sum(c.values()) for c in need.values()), reverse=True)
multi = [v for v in base.values() if len(v) > 1]
n_orig = sum(len(v) for v in base.values())
out = dict(
    q4_trading_days=len(days), q4_range=[days[0], days[-1]],
    issue_docs_per_day=dict(q4_mean=round(st.mean(q4), 1), q4_max=max(q4), all_time_max=allq[0], p99=allq[len(allq) // 100]),
    issue_counts={f"{k}/{c}": n for (k, c), n in sorted(kinds.items())},
    correction_share=round(1 - n_orig / sum(kinds.values()), 3),
    same_day_same_kind_originals=dict(groups=len(multi), filings=sum(map(len, multi)), of_originals=n_orig,
                                      share=round(sum(map(len, multi)) / n_orig, 4)),
    rcept_no_date_before_rcept_dt=sum(no[:8] < d for no, d, _, _ in ev), rows=len(ev))
tot = {}
for f in glob.glob(str(HERE / "raw" / "list_*.json")):
    j = json.loads(Path(f).read_text(encoding="utf-8"))
    L = j["list"]
    tot[Path(f).name] = dict(total=j["total_count"], first=L[0]["rcept_dt"], last=L[-1]["rcept_dt"], n=len(L))
out["list_responses"] = tot
(HERE / "out" / "volume.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=1))
