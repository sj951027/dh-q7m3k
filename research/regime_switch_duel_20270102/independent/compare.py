# -*- coding: utf-8 -*-
"""recalc_out.json 과 ../out/summary.json · episodes.csv 를 항목별로 대조(읽기만)."""
import json, csv, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
mine = json.loads((HERE / "recalc_out.json").read_text(encoding="utf-8"))
theirs = json.loads((HERE.parent / "out" / "summary.json").read_text(encoding="utf-8"))
print("summary 최상위 키:", list(theirs.keys()))
MAP = [("n_days", "days", 0), ("n_trans", "switches", 0), ("trans_per_yr", "switches_per_year", 0.006),
       ("n_re10", "whipsaw_n", 0), ("re10_ratio", "whipsaw_ratio", 0.0006), ("W_re10_per_yr", "W_whipsaw_per_year", 0.006),
       ("n_down_legs", "episodes", 0), ("D_mean_abs_cum_drop_pct", "D_dd_at_alarm_mean_abs_pct", 0.006),
       ("up_days", "up_days", 0), ("up_on_days", "up_on_days", 0), ("F_up_on_ratio", "F_up_on_share", 0.00006),
       ("up_early_on_days", "up_on_late_days", 0), ("up_late_on_days", "up_on_pure_days", 0), ("on_ratio", "on_share", 0.00006)]
nd = 0; nc = 0
for w, names in (("main", ["base", "A", "B", "C"]), ("aux", ["base", "A", "B"])):
    if w not in theirs:
        print("상대에 없음:", w); continue
    for m in names:
        for part in ("all", "front", "back"):
            a = mine[w]["models"][m][part]; b = theirs[w]["models"][m][part]
            for ka, kb, tol in MAP:
                nc += 1
                va, vb = a.get(ka), b.get(kb)
                if va is None or vb is None:
                    if va != vb: nd += 1; print("DIFF", w, m, part, ka, va, vb)
                elif abs(va - vb) > tol + 1e-12:
                    nd += 1; print("DIFF", w, m, part, ka, va, vb)
        a = mine[w]["models"][m]["all"]; b = theirs[w]["models"][m]
        for ka, va, vb, tol in (("spell_mean", a["mean_on_run_len"], b.get("spell_mean_days"), 0.06), ("spells", a["n_on_runs"], b.get("spells"), 0),
                                ("base_on_kept", a["base_on_covered"], b["all"].get("base_on_kept"), 0.0006)):
            nc += 1
            if va is None or vb is None or abs(va - vb) > tol:
                nd += 1; print("DIFF", w, m, ka, va, vb)
print("요약 지표 대조", nc, "개 중 다름", nd)
# episodes
rows = list(csv.DictReader(open(HERE.parent / "out" / "episodes.csv", encoding="utf-8")))
ne = 0; ncmp = 0
for w in ("main", "aux"):
    for m in mine[w]["models"]:
        me = {e["peak"]: e for e in mine[w]["models"][m]["episodes"]}
        th = {r["peak"]: r for r in rows if r["window"] == w and r["model"] == m}
        if set(me) != set(th):
            ne += 1; print("EP 집합 다름", w, m, sorted(set(me) ^ set(th)))
        for p in sorted(set(me) & set(th)):
            e, r = me[p], th[p]; ncmp += 1
            chk = [e["low"] == r["trough"], e["half"] == r["half"], (e["first_alarm"] or "") == r["alarm"],
                   (e["delay"] is None and r["delay_days"] == "") or (e["delay"] is not None and r["delay_days"] != "" and e["delay"] == float(r["delay_days"])),
                   abs(e["cum_drop_pct"] - float(r["dd_at_alarm_pct"])) <= 0.006, abs(e["full_drop_pct"] - float(r["total_pct"])) <= 0.006,
                   (r["remaining_pct"] == "" and e["first_alarm"] is None) or (r["remaining_pct"] != "" and abs(e["remain_pct"] - float(r["remaining_pct"])) <= 0.006),
                   abs(e["on_ratio"] - float(r["on_share_in_leg"])) <= 0.0006, e["ongoing"] == (r["confirmed"] == "False")]
            if not all(chk):
                ne += 1; print("EP DIFF", w, m, p, chk, e, r)
print("하락 구간 행 대조", ncmp, "개 중 다름", ne)
for k in theirs:
    if k not in ("main", "aux"):
        v = theirs[k]
        print(k, ":", json.dumps(v, ensure_ascii=False)[:1500])
print("내 판정:", json.dumps(mine["main_verdict"], ensure_ascii=False))
