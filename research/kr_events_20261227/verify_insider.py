# -*- coding: utf-8 -*-
"""verify_insider.py — probe_insider 의 주장을 다른 표본으로 다시 확인(반박 담당 · tag=verify_insider · 예산 70)
수익률·주가는 계산하지 않는다. 시세 DB 를 열지 않는다. 캐시 raw/verify_insider/ (.gitignore).
실행: PYTHONIOENCODING=utf-8 python -X utf8 verify_insider.py
"""
import os, sys, json, re, random
from pathlib import Path
from collections import Counter
from datetime import date

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import probe_insider as P          # 실측자의 파서를 그대로 쓴다(파서 자체를 시험하려고)
os.environ["KR_DART_TAG"] = "verify_insider"      # probe_insider 가 넣은 tag 를 내 것으로 되돌린다
os.environ["KR_DART_BUDGET"] = "70"
import kr_dart

RAW = HERE / "raw" / "verify_insider"
RAW.mkdir(parents=True, exist_ok=True)
OUT = HERE / "out_verify_insider.json"
USED_BY_PROBE = {f.name[4:-5] for f in (HERE / "raw" / "probe_insider").glob("doc_*.json")}
out = {}


def capi(name, key, **params):
    f = RAW / ("%s_%s.json" % (name, key))
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    js = kr_dart.api(name, **params)
    f.write_text(json.dumps(js, ensure_ascii=False), encoding="utf-8")
    return js


def cdoc(no):
    f = RAW / ("doc_%s.json" % no)
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    d = kr_dart.document(no)
    f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d


def run():
    # ── 1. 색인 표본 창(실측자가 안 쓴 날: 분기 말·10~14일을 피한 닷새) ──
    WINS = [("20160118", "20160122", 3), ("20160620", "20160624", 3), ("20170320", "20170324", 3),
            ("20170918", "20170922", 3), ("20180716", "20180720", 2), ("20190415", "20190419", 2),
            ("20200921", "20200925", 2), ("20210118", "20210122", 2), ("20220620", "20220624", 2),
            ("20230320", "20230324", 2), ("20240819", "20240823", 2), ("20250915", "20250919", 2),
            ("20260316", "20260320", 2)]
    rnd = random.Random(777)
    picks, titles, cls, e_corps, win_tot = [], Counter(), Counter(), [], {}
    n_corr = n_e = 0
    for bgn, end, k in WINS:
        js = capi("list", "D002w_%s" % bgn, bgn_de=bgn, end_de=end, pblntf_detail_ty="D002",
                  last_reprt_at="N", page_no=1, page_count=100)
        lst = js.get("list") or []
        win_tot[bgn] = int(js.get("total_count") or 0)
        for r in lst:
            titles[re.sub(r"\s+", "", r["report_nm"])] += 1
            cls[r["corp_cls"]] += 1
            if r["corp_cls"] == "E" and r.get("stock_code", "").strip():
                e_corps.append((r["corp_name"], r["corp_code"], r["rcept_dt"]))
        cand = [r for r in sorted(lst, key=lambda r: r["rcept_no"]) if r["rcept_no"] not in USED_BY_PROBE]
        chosen = []
        corr = [r for r in cand if "정정" in r["report_nm"]]
        ecs = [r for r in cand if r["corp_cls"] == "E"]
        if corr and n_corr < 5:
            chosen.append(rnd.choice(corr)); n_corr += 1
        if ecs and n_e < 5:
            c = rnd.choice(ecs)
            if c not in chosen:
                chosen.append(c); n_e += 1
        rest = [r for r in cand if r not in chosen]
        chosen += rnd.sample(rest, max(0, min(k - len(chosen), len(rest))))
        picks += chosen[:max(k, len(chosen))]
    out["windows_total"] = win_tot
    out["windows_titles"] = dict(titles)
    out["windows_cls"] = dict(cls)

    # ── 2. 요약 API: 새 회사(살아 있는 3 + 상폐 2) ──
    seen, dead = set(), []
    for nm, code, dt in e_corps:
        if code not in seen and dt < "20200101":
            seen.add(code); dead.append((nm, code))
    rnd.shuffle(dead)
    CORPS = [("NAVER", "00266961", "live"), ("셀트리온", "00413046", "live"), ("LG화학", "00356361", "live")] + \
            [(n, c, "E") for n, c in dead[:2]]
    A = []
    for nm, code, kind in CORPS:
        row = {"corp": nm, "kind": kind}
        for api in (("elestock", "majorstock") if nm in ("NAVER",) or kind == "E" else ("elestock",)):
            js = capi(api, code, corp_code=code)
            lst = js.get("list") or []
            dts = sorted(str(r.get("rcept_dt", "")).replace("-", "") for r in lst)
            row[api] = {"status": js.get("status"), "n": len(lst), "min": dts[0] if dts else None,
                        "max": dts[-1] if dts else None, "keys": sorted(lst[0].keys()) if lst else []}
        js = capi("list", "D002corp_%s" % code, corp_code=code, bgn_de="20160101", end_de="20241229",
                  pblntf_detail_ty="D002", last_reprt_at="N", page_no=1, page_count=100)
        row["index_2016_20241229"] = {"status": js.get("status"), "total": int(js.get("total_count") or 0)}
        A.append(row)
    out["A_summary_api"] = A

    # ── 3. 건수: 분기 total 을 달로 쪼개 다시 더한다(2016Q1 · 2026Q2) + 2016Q1 마지막 쪽(가장 이른 접수일) ──
    probe = json.loads((HERE / "out_probe_insider.json").read_text(encoding="utf-8"))
    cnt = {}
    for q, months in (("2016Q1", [("20160101", "20160131"), ("20160201", "20160229"), ("20160301", "20160331")]),
                      ("2026Q2", [("20260401", "20260430"), ("20260501", "20260531"), ("20260601", "20260630")])):
        tot = 0
        for bgn, end in months:
            js = capi("list", "D002m_%s" % bgn, bgn_de=bgn, end_de=end, pblntf_detail_ty="D002",
                      last_reprt_at="N", page_no=1, page_count=100)
            tot += int(js.get("total_count") or 0)
        cnt[q] = {"month_sum": tot, "probe_quarter": probe["B_index"]["D002_quarter"].get(q)}
    js = capi("list", "D002m_20160101_last", bgn_de="20160101", end_de="20160131", pblntf_detail_ty="D002",
              last_reprt_at="N", page_no=99, page_count=100)
    cnt["2016_01_page99_status"] = js.get("status")
    js = capi("list", "D002_first_week", bgn_de="20160101", end_de="20160108", pblntf_detail_ty="D002",
              last_reprt_at="N", page_no=1, page_count=100)
    l = js.get("list") or []
    cnt["2016_first_week"] = {"total": int(js.get("total_count") or 0), "min_dt": min((r["rcept_dt"] for r in l), default=None)}
    # D005: 시행(2024-07-24) 앞 3주에는 0건인가
    js = capi("list", "D005_pre", bgn_de="20240601", end_de="20240723", pblntf_detail_ty="D005",
              last_reprt_at="N", page_no=1, page_count=10)
    cnt["D005_20240601_0723"] = {"status": js.get("status"), "total": int(js.get("total_count") or 0)}
    out["counts"] = cnt

    # ── 4. 원문 파서(새 표본) ──
    recs = []
    for p in picks:
        files = cdoc(p["rcept_no"])
        xml = "\n".join(files.values())
        pr = P.parse_doc(xml) if xml else {"n_detail_tables": 0, "rows": [], "head": {}}
        rows = pr["rows"]
        rd = date(int(p["rcept_dt"][:4]), int(p["rcept_dt"][4:6]), int(p["rcept_dt"][6:]))
        lags = [(rd - date.fromisoformat(r["chg_date"])).days for r in rows]
        duty = pr["head"].get("duty_date")
        # 독립 검산: 세부변동내역 마지막 표의 '합계' 줄 증감 == 뽑은 줄 증감 합
        T = P.tables(xml)
        detail = [t for t in T if any("보고사유" in "".join(r).replace(" ", "") and "변동일" in "".join(r) for r in t[:3])]
        tot_row, short_rows, raw_rows = None, [], []
        if detail:
            for r in detail[-1]:
                raw_rows.append(r)
                if any("합" in c.replace(" ", "") and "계" in c for c in r[:2]):
                    tot_row = r
                elif len(r) < 7:
                    short_rows.append(r)
        tot_delta = None
        if tot_row:
            nums = [P.to_int(c) for c in tot_row]
            nums = [v for v in nums if v is not None]
            tot_delta = nums
        sum_delta = sum(r["delta"] or 0 for r in rows)
        # 표 밖에 '장내매수' 글자가 몇 번 나오는가(파서가 놓친 줄 찾기)
        n_txt_buy = len(re.findall(r"장내매수", xml))
        recs.append({
            "rcept_no": p["rcept_no"], "rcept_dt": p["rcept_dt"], "cls": p["corp_cls"], "corp": p["corp_name"],
            "nm": p["report_nm"].strip(), "doc_ok": bool(xml), "bytes": len(xml), "n_detail": pr["n_detail_tables"],
            "n_rows": len(rows), "head": pr["head"],
            "head_ok": all(pr["head"].get(k) for k in ("duty_date", "report_kind", "stock_code")),
            "all_fields": bool(rows) and all(r["reason"] != "빈칸" and r["delta"] is not None and r["kind"] for r in rows),
            "arith": bool(rows) and all(r["arith_ok"] for r in rows),
            "sum_delta": sum_delta, "total_row_nums": tot_delta,
            "total_match": (tot_delta is not None and sum_delta in tot_delta),
            "short_rows": short_rows[:6], "n_txt_buy": n_txt_buy,
            "n_buy_rows": sum(r["reason"] == "장내매수" for r in rows),
            "n_sell_rows": sum(r["reason"] == "장내매도" for r in rows),
            "clean_buy": sum(P.is_clean_buy(r) for r in rows),
            "buy_amt": sum(r["delta"] * r["price"] for r in rows if P.is_clean_buy(r)),
            "price_free": sum((not r["price_plain"]) for r in rows if r["reason"] == "장내매수"),
            "lag_last": min(lags) if lags else None, "lag_first": max(lags) if lags else None,
            "lag_duty": (rd - date.fromisoformat(duty)).days if duty else None,
            "settle_note": "결제일" in xml, "law_cls": bool(re.search(r"법인구분", xml)),
            "rows": rows, "raw_rows": raw_rows[:14]})
    out["docs"] = recs
    n = len(recs)
    s = {"n": n, "by_year": dict(sorted(Counter(r["rcept_dt"][:4] for r in recs).items())),
         "cls": dict(Counter(r["cls"] for r in recs)), "corr": sum("정정" in r["nm"] for r in recs),
         "doc_ok": sum(r["doc_ok"] for r in recs), "table": sum(r["n_detail"] > 0 for r in recs),
         "rows_ge1": sum(r["n_rows"] > 0 for r in recs), "all_fields": sum(r["all_fields"] for r in recs),
         "arith": sum(r["arith"] for r in recs), "head_ok": sum(r["head_ok"] for r in recs),
         "total_match": sum(r["total_match"] for r in recs),
         "total_row_found": sum(r["total_row_nums"] is not None for r in recs),
         "multi_detail": sum(r["n_detail"] > 1 for r in recs),
         "any_buy": sum(r["n_buy_rows"] > 0 for r in recs), "clean_buy": sum(r["clean_buy"] > 0 for r in recs),
         "buy_lt10m": sum(1 for r in recs if r["clean_buy"] and r["buy_amt"] < 1e7),
         "buy_ge100m": sum(1 for r in recs if r["clean_buy"] and r["buy_amt"] >= 1e8),
         "buy_rows": sum(r["n_buy_rows"] for r in recs), "price_free": sum(r["price_free"] for r in recs),
         "neg_lag": sum(1 for r in recs if r["lag_last"] is not None and r["lag_last"] < 0),
         "duty_gt7": sum(1 for r in recs if r["lag_duty"] is not None and r["lag_duty"] > 7),
         "duty_gt30": sum(1 for r in recs if r["lag_duty"] is not None and r["lag_duty"] > 30),
         "settle_note": sum(r["settle_note"] for r in recs), "law_cls": sum(r["law_cls"] for r in recs),
         "reasons_raw": dict(Counter(re.sub(r"\s+", "", x["reason_raw"]) for r in recs for x in r["rows"]).most_common()),
         "row_len": dict(Counter(len(x) for r in recs for x in r["raw_rows"]))}
    out["summary"] = s


try:
    run()
except kr_dart.BudgetError as e:
    out["budget_stop"] = str(e)
out["calls_used"] = kr_dart.used()
OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
for k in ("windows_total", "windows_titles", "windows_cls", "A_summary_api", "counts", "summary", "budget_stop", "calls_used"):
    print(k, json.dumps(out.get(k), ensure_ascii=False))
print("--- 문서별")
for r in out.get("docs", []):
    print(r["rcept_no"], r["rcept_dt"], r["cls"], r["corp"][:8], r["nm"][:8], "tbl", r["n_detail"], "rows", r["n_rows"],
          "all", int(r["all_fields"]), "arith", int(r["arith"]), "head", int(r["head_ok"]), "tot", r["total_row_nums"],
          "sum", r["sum_delta"], "buy/sell", r["n_buy_rows"], r["n_sell_rows"], "txtbuy", r["n_txt_buy"],
          "lagL/F/D", r["lag_last"], r["lag_first"], r["lag_duty"], "amt", int(r["buy_amt"]), "short", len(r["short_rows"]))
