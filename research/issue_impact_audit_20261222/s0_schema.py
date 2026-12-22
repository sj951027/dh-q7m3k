# -*- coding: utf-8 -*-
"""읽기 전용 — 표·열·캐시 모양 확인(값 판정 아님)."""
import sqlite3, os, json, glob, sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
h = sqlite3.connect(f"file:{os.path.join(ROOT, 'history.db')}?mode=ro", uri=True)
print("tables:", [r[0] for r in h.execute("select name from sqlite_master where type='table' order by 1")])
for t in ("stage3_final", "v3_scores", "lowvol_scores", "wu_scores", "large_final", "large_universe", "stage1_oversold"):
    try:
        cols = [r[1] for r in h.execute(f"pragma table_info({t})")]
        n = h.execute(f"select count(*) from {t}").fetchone()[0]
        print(f"\n[{t}] rows={n} cols({len(cols)})={cols}")
    except Exception as e:
        print(t, "ERR", e)
print("\nstage3 runs:", h.execute("select min(run_id),max(run_id),count(distinct run_id) from stage3_final").fetchall())
print("v3 models:", h.execute("select model_id,min(run_id),max(run_id),count(distinct run_id),count(*) from v3_scores group by 1").fetchall())
d = os.path.join(ROOT, "dart_cache")
print("\ndart_cache subdirs:", [(x, len(os.listdir(os.path.join(d, x)))) for x in os.listdir(d) if os.path.isdir(os.path.join(d, x))])
fs = sorted(glob.glob(os.path.join(d, "fin", "*")))[:3]
for f in fs:
    print(os.path.basename(f), os.path.getsize(f))
    try:
        j = json.load(open(f, encoding="utf-8"))
        print("  keys:", list(j.keys())[:10] if isinstance(j, dict) else type(j))
        for k, v in (j.items() if isinstance(j, dict) else []):
            if isinstance(v, list) and v:
                print("  list", k, len(v), list(v[0].keys()))
            elif not isinstance(v, (list, dict)):
                print("  ", k, str(v)[:100])
            elif isinstance(v, dict):
                print("  dict", k, list(v.keys())[:10])
    except Exception as e:
        print("  ERR", e)
