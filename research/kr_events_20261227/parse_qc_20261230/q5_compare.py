# -*- coding: utf-8 -*-
"""q5_compare.py <읽은 값 json> — 파서 값을 모르고 읽은 표본(out_q4_sample.json)을 파서 값과 칸마다 맞춘다."""
import json, sys
from collections import Counter
import qc_lib as L
def main():
    import pilot_retire as pr, trust_renew_rule as tr, collect_main_check as cc
    reads = json.loads(open(sys.argv[1], encoding="utf-8").read()); S = json.loads((L.QC / "out_q4_sample.json").read_text(encoding="utf-8"))
    P = {r: json.loads(j) for r, j in L.sqlite3.connect("file:%s?mode=ro" % (L.QC / "qc_parsed.db").as_posix(), uri=True).execute("SELECT rcept_no, js FROM parsed")}
    raw = L.ro("raw_main.db")
    def ren(r):
        z = raw.execute("SELECT zip FROM doc WHERE rcept_no=? AND status='000'", (r,)).fetchone(); return bool(tr.is_renewal(tr.text(cc.unzip(z[0]) if z else cc.old_doc(r))))
    M = {"trust": {"amount": "ctr_prc", "start": "ctr_pd_bgd", "end": "ctr_pd_edd", "board": "bddd"}, "retire": {"n_common": "n_ostk", "total_common": "tot_ostk", "amount": "amount", "board": "board_dt", "retire_date": "retire_dt", "how": "source"},
         "supply": {k: k for k in ("amount", "recent_sales", "pct", "start", "end", "contract_date", "withheld")}}
    n, ok, diff, seen = Counter(), Counter(), [], {a: set() for a in M}
    for blk in reads:
        a = blk["file"].split("_")[0]
        for x in blk["rows"]:
            r = x["rcept_no"]; seen[a].add(r); o = pr.parse(pr.load_doc(r)) if a == "retire" else P[r]
            pairs = [(k, x[k], o.get(p)) for k, p in M[a].items()] + ([("renewal", x["renewal"], ren(r))] if a == "trust" else [])
            for k, h, p in pairs:
                if k in ("start", "end") and p in ("-", ""): p = None
                if k == "how": h = {"unclear": "unknown"}.get(h, h)
                s = abs(h - p) < 1e-6 * max(1, abs(p)) if isinstance(h, (int, float)) and isinstance(p, (int, float)) and not isinstance(h, bool) else h == p
                n[a + "." + k] += 1; ok[a + "." + k] += s
                if not s: diff.append([a, r, k, h, p, x.get("note", "")])
    out = {"cells": sum(n.values()), "same": sum(ok.values()), "by_field": {k: [ok[k], n[k]] for k in n}, "not_read": {a: sorted(set(S[a]) - seen[a]) for a in S}, "extra": {a: sorted(seen[a] - set(S[a])) for a in S}, "diff": diff}
    (L.QC / "out_q5_compare.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8"); print(json.dumps(out, ensure_ascii=False))
if __name__ == "__main__": main()
