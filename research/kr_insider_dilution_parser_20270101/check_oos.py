# -*- coding: utf-8 -*-
"""처음 보는 공시 22건 — 해석 저장(freeze)과 정답표 대조(compare). 네트워크 0.
  python check_oos.py freeze  <저장할 파일>      지금 파서로 해석해 저장
  python check_oos.py compare <저장된 파일>      out/oos_gold.json 과 대조"""
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_samples import DIL, FIL, TX, stated_price  # noqa: E402

SAMPLE = json.loads((HERE / "out" / "oos_sample.json").read_text(encoding="utf-8"))


def parser_hash():
    return hashlib.sha256(b"".join(p.read_bytes() for p in sorted((HERE / "kr_filing_parser").glob("*.py")))).hexdigest()[:16]


def freeze(path):
    from kr_filing_parser.pipeline import parse_filing
    res = {}
    for r in SAMPLE:
        o = parse_filing(r, (HERE / "raw" / f"doc_{r['rcept_no']}.zip").read_bytes())
        o["title"] = dict(kind=o["title"].kind, correction=o["title"].correction)
        res[r["rcept_no"]] = o
    Path(path).write_text(json.dumps(dict(parser=parser_hash(), result=res), ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def compare(path):
    got = json.loads(Path(path).read_text(encoding="utf-8"))
    gold = json.loads((HERE / "out" / "oos_gold.json").read_text(encoding="utf-8"))
    why = {r["rcept_no"]: r for r in SAMPLE}
    rows, tot = [], {}
    for no, g in sorted(gold.items()):
        o, cells, bad = got["result"][no], 0, []

        def cmp(name, a, b):
            nonlocal cells
            cells += 1
            if a != b:
                bad.append([name, a, b])
        recs = o["dilution"] if "events" in g else ([o["insider"]] if o["insider"] else [])
        if "events" in g:
            cmp("n_event", len(g["events"]), len(recs))
            for i, e in enumerate(g["events"]):
                x = recs[i] if i < len(recs) else {}
                for gk, pk in DIL.items():
                    cmp(f"e{i + 1}.{gk}", e[gk], x.get(pk))
        else:
            for k in FIL:
                cmp(k, g[k], (recs[0] if recs else {}).get(k))
            cmp("n_tx", len(g["txs"]), len(o["insider_tx"]))
            for i, t in enumerate(g["txs"]):
                x = o["insider_tx"][i] if i < len(o["insider_tx"]) else None
                for gk, pk in TX.items():
                    cmp(f"tx{i + 1}.{gk}", t[gk], None if x is None else stated_price(x) if pk == "stated_price" else x[pk])
        review = any(r.get("needs_review") for r in recs) or any(t["needs_review"] for t in o["insider_tx"])
        false_buy = sum(bool(t["is_open_market_buy"]) for t in o["insider_tx"]) - sum(t["is_discretionary_open_market_buy"] for t in g.get("txs", []))
        false_new = sum(bool(e["is_new_dilution"]) for e in o["dilution"]) - sum(e["is_new_potential_dilution"] for e in g.get("events", []))
        st = "FAILED" if o["status"] != "PARSED" else "맞음" if not bad else "틀림"
        rows.append(dict(rcept_no=no, group=why[no]["group"], why=why[no]["why"], outcome=st, needs_review=review, cells=cells, wrong=len(bad),
                         false_buy=max(0, false_buy), false_new_dilution=max(0, false_new), error=o["error"], diff=bad if o["status"] == "PARSED" else []))
    for grp in ("RANDOM", "TARGET"):
        R = [r for r in rows if r["group"] == grp]
        P = [r for r in R if r["outcome"] != "FAILED"]
        tot[grp] = dict(filings=len(R), exact=sum(r["outcome"] == "맞음" for r in R), wrong=sum(r["outcome"] == "틀림" for r in R), failed=len(R) - len(P),
                        flagged_review=sum(r["needs_review"] for r in P), cells_all=sum(r["cells"] for r in R), cells_ok_all=sum(r["cells"] - r["wrong"] for r in P),
                        cells_parsed=sum(r["cells"] for r in P), false_buy=sum(r["false_buy"] for r in R), false_new_dilution=sum(r["false_new_dilution"] for r in R))
    return dict(parser=got["parser"], totals=tot, filings=rows)


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        for no, o in freeze(sys.argv[2]).items():
            print(no, o["status"], o["error"] or "")
    else:
        r = compare(sys.argv[2])
        Path(sys.argv[2]).with_name(Path(sys.argv[2]).stem + "_score.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(r["totals"], ensure_ascii=False, indent=1))
        for x in r["filings"]:
            print(x["rcept_no"], x["group"], x["why"], x["outcome"], "검토요" if x["needs_review"] else "", x["error"] or "")
            for d in x["diff"]:
                print("    ", d)
