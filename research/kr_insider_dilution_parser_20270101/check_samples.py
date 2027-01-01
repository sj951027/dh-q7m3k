# -*- coding: utf-8 -*-
"""실물 표본(raw/, 커밋하지 않음)을 해석해 눈가림 정답표(out/gold_blind.json)와 칸마다 대조한다. 네트워크 0.
정답표는 파서를 보지 않은 보조 세션이 원문만 읽고 만들었다(지분 공시는 두 명이 따로 — 서로 차이 0).
사용: python check_samples.py   → out/accuracy.json"""
import glob
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from kr_filing_parser import dilution, insider  # noqa: E402
from kr_filing_parser.pipeline import parse_filing  # noqa: E402

B_TITLES = {"20261026000363": "[기재정정]주요사항보고서(유상증자결정)", "20261230000874": "[기재정정]주요사항보고서(유상증자결정)",
            "20261208000350": "주요사항보고서(전환사채권발행결정)"}     # 목록 표본에 없던 3건 — 제목은 로컬 dart_events 에서
TX = {"reason_label": "reason_label", "econ_class": "econ_class", "event_date": "event_date", "security": "security",
      "qty_before": "qty_before", "qty_delta": "qty_delta", "qty_after": "qty_after", "unit_price": "stated_price",
      "is_discretionary_open_market_buy": "is_open_market_buy"}
FIL = ["is_correction", "orig_first_filed", "stock_code", "shares_outstanding", "report_kind", "registered_officer",
       "officer_title", "main_shareholder", "net_delta"]
DIL = {"instrument": "instrument", "action": "action", "is_correction": "is_correction", "orig_first_filed": "orig_first_filed",
       "series": "series", "allotment_method": "allotment_method", "new_shares": "new_shares", "shares_before": "shares_before",
       "issue_or_new_price": "price", "prev_price": "prev_price", "convertible_shares_before": "convertible_before",
       "convertible_shares_after": "convertible_after", "proceeds_total": "proceeds_total", "payment_date": "payment_date",
       "board_date": "board_date", "effective_date": "effective_date", "listing_date": "listing_date",
       "remaining_principal": "remaining_principal", "is_new_potential_dilution": "is_new_dilution",
       "dilution_pct_reported": "dilution_pct_reported"}


def stated_price(t):
    """정답표의 단가는 '칸에 적힌 숫자'다. 파서는 주식이 아닌 증권이면 그 숫자를 전환·행사가액 칸에 나눠 담는다."""
    return t["unit_price"] if t["unit_price"] is not None else t["conversion_price"]


def load_meta():
    meta = {}
    for f in glob.glob(str(HERE / "raw" / "list_*.json")):
        for x in json.loads(Path(f).read_text(encoding="utf-8")).get("list", []):
            meta[x["rcept_no"]] = x
    return meta


def parsed():
    meta, out = load_meta(), {}
    first = {r["rcept_no"] for r in json.loads((HERE / "fixtures" / "listing.json").read_text(encoding="utf-8"))}
    for f in sorted((HERE / "raw").glob("doc_*.zip")):
        r = f.stem[4:]
        if r not in first:                     # 2차(처음 보는 공시)는 check_oos.py
            continue
        row = meta.get(r) or dict(rcept_no=r, rcept_dt=r[:8], report_nm=B_TITLES[r], rm="", corp_code=None)
        out[r] = parse_filing(row, f.read_bytes())
    return out


def main():
    gold = json.loads((HERE / "out" / "gold_blind.json").read_text(encoding="utf-8"))
    got, cells, miss = parsed(), 0, []

    def cmp(r, name, g, v):
        nonlocal cells
        cells += 1
        if (g if g != "" else None) != v:
            miss.append(dict(rcept_no=r, field=name, gold=g, parser=v))
    for f in gold["insider_a"]["filings"]:
        o = got[f["rcept_no"]]
        for k in FIL:
            cmp(f["rcept_no"], k, f[k], (o["insider"] or {}).get(k))
        cmp(f["rcept_no"], "n_tx", len(f["txs"]), len(o["insider_tx"]))
        for a, b in zip(f["txs"], o["insider_tx"]):
            for gk, pk in TX.items():
                cmp(f["rcept_no"], f"tx{a['seq']}.{gk}", a[gk], stated_price(b) if pk == "stated_price" else b[pk])
            cmp(f["rcept_no"], f"tx{a['seq']}.event_after_filing", a["event_after_filing_date"], "EVENT_AFTER_FILING" in b["flags"])
    for f in gold["dilution"]["filings"]:
        o = got[f["rcept_no"]]["dilution"]
        cmp(f["rcept_no"], "n_event", 1, len(o))
        for gk, pk in DIL.items():
            cmp(f["rcept_no"], gk, f[gk], (o[0] if o else {}).get(pk))
    # 본문 경로와 구조화 API(JSON) 교차 대조 — 같은 접수번호가 양쪽에 있는 것
    cross = []
    for fp in sorted((HERE / "raw").glob("*.json")):
        src = fp.name.split("_")[0]
        if src == "list":
            continue
        for row in json.loads(fp.read_text(encoding="utf-8")).get("list", []):
            o = got.get(row["rcept_no"])
            if src in ("elestock", "majorstock"):
                j, d, ks = insider.summary_row(row, src), (o or {}).get("insider"), ["net_delta", "holding_after", "holding_pct"]
            else:
                j, d, ks = dilution.from_json(row, src), ((o or {}).get("dilution") or [None])[0], \
                    ["new_shares", "shares_before", "proceeds_total", "allotment_method", "dilution_pct"]
            cross.append(dict(rcept_no=row["rcept_no"], api=src, in_documents=bool(d), warnings=j["warnings"],
                              diff={k: [j[k], d[k]] for k in ks if j[k] != d[k]} if d else None))
    res = dict(documents=len(got), parsed=sum(o["status"] == "PARSED" for o in got.values()), gold_filings=len(got),
               gold_cells=cells, mismatches=miss, api_rows=len(cross), api_matched=sum(c["in_documents"] for c in cross),
               api_diffs=[c for c in cross if c["diff"] or c["warnings"]])
    (HERE / "out" / "accuracy.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 1 if miss else 0


if __name__ == "__main__":
    sys.exit(main())
