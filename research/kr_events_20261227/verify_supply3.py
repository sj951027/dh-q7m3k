# -*- coding: utf-8 -*-
"""verify_supply3.py — [첨부추가] 공시가 새 사건인지 같은 건의 다시 내기인지(호출 4) + 실측자 표본의 유보 연도 분포(호출 0)."""
import os, sys, json
from pathlib import Path
from collections import Counter
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import probe_supply as ps
os.environ["KR_DART_TAG"] = "verify_supply"
os.environ["KR_DART_BUDGET"] = "70"
import kr_dart
RAW = HERE / "raw" / "verify_supply"
try:
    for rn in ("20160429900581", "20160526900179", "20160526900173", "20160526900177"):
        f = RAW / (rn + ".json")
        if f.exists():
            d = json.loads(f.read_text(encoding="utf-8"))
        else:
            d = kr_dart.document(rn); f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        if not d:
            print(rn, "원문 없음"); continue
        o = ps.parse_supply(max(d.values(), key=len))
        print(rn, "files", len(d), "|", (o["contract_name"] or "")[:40], "|", o["amount"], o["recent_sales"], o["pct"], "|",
              o["counterparty"], "|", o["contract_date"], "| is_corr", o["is_corr"])
except kr_dart.BudgetError as e:
    print("STOP", e)
print("calls used", kr_dart.used())
js = json.loads((HERE / "out_probe_supply.json").read_text(encoding="utf-8"))
o = [s for s in js["samples"] if s.get("grp") == "orig" and not s.get("nodoc")]
print("실측자 원공시 표본 유보 — 연도별:", dict(sorted(Counter(s["dt"][:4] for s in o if s["withheld"]).items())),
      "· 시장별:", Counter(s["cls"] for s in o if s["withheld"]).most_common())
