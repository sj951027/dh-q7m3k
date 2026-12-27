# -*- coding: utf-8 -*-
"""probe_lockup_dart.py — DART 발행공시(C)에서 상장 때 의무보유 확약을 뽑는 길의 난이도(읽기만 · 예산 30).
한 달(2026-11) 발행공시 제목 분포 + 증권발행실적보고서 표본 3건 본문에서 '의무보유' 표 유무."""
import os, sys, re, json
from collections import Counter
os.environ["KR_DART_TAG"] = "probe_lockup"
os.environ["KR_DART_BUDGET"] = "30"
sys.path.insert(0, r"C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/research/kr_events_20261227")
import kr_dart

out = {}
rows = []
try:
    pg = 1
    while pg <= 6:
        js = kr_dart.api("list", bgn_de="20261101", end_de="20261130", pblntf_ty="C", page_no=pg, page_count=100, last_reprt_at="N")
        rows += js.get("list", [])
        tp = int(js.get("total_page", 1))
        out["list_total_count"] = js.get("total_count")
        if pg >= tp:
            break
        pg += 1
    def base(nm):
        return re.sub(r"\s+", "", re.sub(r"^\[[^\]]*\]", "", nm.strip()))
    out["titles_C_202611"] = Counter(base(r["report_nm"]) for r in rows).most_common(20)
    cand0 = [r for r in rows if "증권발행실적보고서" in r["report_nm"] and r.get("corp_cls") in ("Y", "K") and "정정" not in r["report_nm"]]
    # 1차 실행(4건)은 전부 증권사 ELS 실적보고서였다 -> 2차: 금융회사 이름을 빼고 코스닥 먼저
    cand = sorted([r for r in cand0 if not re.search(r"증권|투자|금융|은행|캐피탈|카드|지주|스팩|기업인수", r["corp_name"])], key=lambda r: r["corp_cls"] != "K")
    out["n_실적보고서_YK_비금융"] = len(cand)
    out["비금융_회사"] = [r["corp_name"] for r in cand][:40]
    out["n_실적보고서_YK"] = len(cand0)
    smp = []
    for r in cand[:6]:
        files = kr_dart.document(r["rcept_no"])
        tx = " ".join(files.values())
        plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", tx))
        hits = [plain[max(0, m.start() - 120):m.end() + 260] for m in re.finditer(r"의무보유|보호예수|확약", plain)]
        smp.append({"rcept_no": r["rcept_no"], "corp": r["corp_name"], "cls": r["corp_cls"], "title": r["report_nm"], "chars": len(plain),
                    "n_hits": len(hits), "n_tables": tx.count("<TABLE") + tx.count("<table"),
                    "has_ipo_words": bool(re.search(r"기업공개|신규상장|코스닥시장 상장|일반공모", plain)), "hit_sample": hits[:3]})
    out["samples"] = smp
except kr_dart.BudgetError as e:
    out["budget_error"] = str(e)
out["dart_used"] = kr_dart.used()
open(r"C:/Users/SAMSUNG/Documents/GitHub/dh-q7m3k/research/kr_events_20261227/out_probe_lockup_dart.json", "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=1))
print(json.dumps(out, ensure_ascii=False, indent=1)[:6000])
