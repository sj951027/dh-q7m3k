# -*- coding: utf-8 -*-
"""probe_insider.py — kr_events_10y 타당성 실측: 임원·주요주주 소유보고(elestock) / 대량보유(majorstock) 축
(연구용 · 2026-12-27 · tag=probe_insider · DART 예산 220건)

재는 것(수익률·주가는 계산하지 않는다 — 시세 DB 를 열지 않는다):
  A. elestock.json / majorstock.json 을 회사 11곳에 1회씩 — 2016년분까지 오는지 · 칸 이름 · 사유 칸 유무
  B. 지분공시 D002(임원ㆍ주요주주특정증권등소유상황보고서) 분기별 total_count(list.json 1쪽씩 44회)
     · D001(대량보유) 은 해마다 2분기만(11회) · 분기 가운데 닷새 창(11회 — 표본 둘째 묶음용)
  C. D002 원문 표본 — 첫 묶음: 분기 1쪽(분기 말 쪽 100행)에서 해마다 6건 = 66건
                      둘째 묶음: 분기 가운데 닷새 창에서 해마다 4건 = 44건 (분기 말 쏠림을 덜려고)
     '세부변동내역' 표에서 사유·변동일·종류·변동전/증감/변동후·단가를 뽑는 파서의 성공률과 사유 분포
  D. 변동일(장내매매는 결제일) → 접수일 지연(달력일) — 미래 참조 주의의 근거

모든 호출 결과는 raw/probe_insider/ 에 캐시한다(다시 돌려도 호출이 늘지 않는다 · raw/ 는 .gitignore —
원문에는 보고자 이름·생년월일·주소가 있으므로 저장소에 올리지 않는다).
실행:  PYTHONIOENCODING=utf-8 python -X utf8 probe_insider.py [A|B|C|all]
결과:  out_probe_insider.json
"""
import os
import sys
import json
import re
import random
import html as _h
from pathlib import Path
from collections import Counter, defaultdict
from datetime import date

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["KR_DART_TAG"] = "probe_insider"
os.environ["KR_DART_BUDGET"] = "220"
import kr_dart  # noqa: E402

RAW = HERE / "raw" / "probe_insider"
RAW.mkdir(parents=True, exist_ok=True)
OUT = HERE / "out_probe_insider.json"

# 회사 11곳: 대형 3 · 중형 4 · 소형 3(상폐 1 포함) + 상폐 대형 1(덤)
CORPS = [
    ("삼성전자", "00126380", "대형"), ("SK하이닉스", "00164779", "대형"), ("현대자동차", "00164742", "대형"),
    ("한솔케미칼", "00140955", "중형"), ("메디톡스", "00580199", "중형"), ("고영", "00579999", "중형"),
    ("리노공업", "00369657", "중형"),
    ("대한약품", "00113128", "소형"), ("국보디자인", "00253985", "소형"), ("제넨바이오", "00408956", "소형·상폐"),
    ("한진해운", "00790501", "상폐(덤)"),
]
YEARS = list(range(2016, 2027))
QTRS = [("0101", "0331"), ("0401", "0630"), ("0701", "0930"), ("1001", "1231")]
MID_MONTHS = ["02", "05", "08", "11"]      # 둘째 묶음: 해마다 돌아가며 한 달의 10~14일
PER_YEAR_1, PER_YEAR_2 = 6, 4
SEED = 20261227


def cached_api(name, key, **params):
    f = RAW / ("%s_%s.json" % (name, key))
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    js = kr_dart.api(name, **params)
    f.write_text(json.dumps(js, ensure_ascii=False), encoding="utf-8")
    return js


def cached_doc(rcept_no):
    f = RAW / ("doc_%s.json" % rcept_no)
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    d = kr_dart.document(rcept_no)
    f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d


def _slim(r):
    return {"rcept_no": r["rcept_no"], "rcept_dt": r["rcept_dt"], "corp_name": r["corp_name"],
            "corp_cls": r["corp_cls"], "report_nm": r["report_nm"].strip()}


# ───────────────────────── A. 요약 API ─────────────────────────
def stage_a():
    res = []
    for name, code, size in CORPS:
        row = {"corp": name, "size": size}
        for api in ("elestock", "majorstock"):
            js = cached_api(api, code, corp_code=code)
            lst = js.get("list") or []
            dts = sorted(str(r.get("rcept_dt", "")).replace("-", "") for r in lst)
            yc = Counter(d[:4] for d in dts)
            row[api] = {
                "status": js.get("status"), "n": len(lst),
                "min_dt": dts[0] if dts else None, "max_dt": dts[-1] if dts else None,
                "by_year": dict(sorted(yc.items())),
                "keys": sorted(lst[0].keys()) if lst else [],
            }
            if api == "majorstock" and lst:
                row[api]["report_resn_filled"] = sum(
                    1 for r in lst if str(r.get("report_resn", "")).strip() not in ("", "-"))
                row[api]["report_resn_examples"] = [str(r.get("report_resn", ""))[:60] for r in lst[:3]]
        # 대조: 같은 회사의 D002 색인(list.json · 회사 지정이라 긴 기간 1회) — 요약 API 가 안 주는 2016~2024-12-29 분
        js = cached_api("list", "D002corp_%s" % code, corp_code=code, bgn_de="20160101", end_de="20241229",
                        pblntf_detail_ty="D002", last_reprt_at="N", page_no=1, page_count=100)
        lst = js.get("list") or []
        row["index_D002_2016_to_20241229"] = {
            "status": js.get("status"), "total": int(js.get("total_count") or 0),
            "max_dt_page1": max((r["rcept_dt"] for r in lst), default=None)}
        res.append(row)
    return res


# ───────────────────────── B. 색인 건수 ─────────────────────────
def stage_b():
    out = {"D002": {}, "D001": {}, "pool1": {}, "pool2": {}, "mid_windows": {}}
    for y in YEARS:
        for qi, (a, b) in enumerate(QTRS, 1):
            bgn, end = "%d%s" % (y, a), "%d%s" % (y, b)
            js = cached_api("list", "D002_%s" % bgn, bgn_de=bgn, end_de=end, pblntf_detail_ty="D002",
                            last_reprt_at="N", page_no=1, page_count=100)
            lst = js.get("list") or []
            out["D002"]["%dQ%d" % (y, qi)] = {
                "total": int(js.get("total_count") or 0), "status": js.get("status"),
                "corr_in_page1": sum(1 for r in lst if "정정" in r.get("report_nm", "")),
                "cls_in_page1": dict(Counter(r.get("corp_cls") for r in lst)),
                "titles_in_page1": dict(Counter(re.sub(r"\s+", "", r.get("report_nm", "")) for r in lst)),
                "page1_dt_range": [min(r["rcept_dt"] for r in lst), max(r["rcept_dt"] for r in lst)] if lst else None,
            }
            out["pool1"].setdefault(str(y), []).extend(_slim(r) for r in lst)
    for y in YEARS:      # D001(대량보유) 은 해마다 2분기만 — 규모 어림용
        bgn, end = "%d0401" % y, "%d0630" % y
        js = cached_api("list", "D001_%s" % bgn, bgn_de=bgn, end_de=end, pblntf_detail_ty="D001",
                        last_reprt_at="N", page_no=1, page_count=10)
        out["D001"]["%dQ2" % y] = int(js.get("total_count") or 0)
    out["D005"] = {}                 # 거래계획보고서(2024-07-24 시행 사전공시) — 세 분기만
    for bgn, end in (("20240701", "20240930"), ("20250401", "20250630"), ("20260401", "20260630")):
        js = cached_api("list", "D005_%s" % bgn, bgn_de=bgn, end_de=end, pblntf_detail_ty="D005",
                        last_reprt_at="N", page_no=1, page_count=100)
        lst = js.get("list") or []
        out["D005"][bgn] = {"status": js.get("status"), "total": int(js.get("total_count") or 0),
                            "titles": dict(Counter(re.sub(r"\s+", "", r.get("report_nm", "")) for r in lst)),
                            "first_dt": min((r["rcept_dt"] for r in lst), default=None)}
    for i, y in enumerate(YEARS):   # 둘째 묶음: 분기 가운데 닷새
        mm = MID_MONTHS[i % 4]
        bgn, end = "%d%s10" % (y, mm), "%d%s14" % (y, mm)
        js = cached_api("list", "D002mid_%s" % bgn, bgn_de=bgn, end_de=end, pblntf_detail_ty="D002",
                        last_reprt_at="N", page_no=1, page_count=100)
        lst = js.get("list") or []
        out["mid_windows"][bgn] = {"total": int(js.get("total_count") or 0), "page1": len(lst),
                                   "corr_in_page1": sum(1 for r in lst if "정정" in r.get("report_nm", ""))}
        out["pool2"][str(y)] = [_slim(r) for r in lst]
    return out


# ───────────────────────── C. 원문 파서 ─────────────────────────
REASONS = [  # (묶음, 정규식) — 앞에서부터 먼저 맞는 것. 원문 사유 칸은 '장내매수(+)' 처럼 정해진 낱말 + 부호다.
    ("장내매수", r"장내매수"), ("장내매도", r"장내매도"),
    ("시간외매매", r"시간외"), ("장외매수", r"장외매수"), ("장외매도", r"장외매도"),
    ("유상신주", r"유상(신주|증자)|신주인수권증서|실권주"), ("무상신주", r"무상(신주|증자)|주식배당"),
    ("스톡옵션·전환 행사", r"주식매수선택권|스톡옵션|신주인수권행사|전환|CB|BW|교환"),
    ("증여·상속", r"증여|수증|상속"),
    ("신규선임·상장", r"신규선임|신규보고|신규상장|임원선임|주요주주"),
    ("임원퇴임", r"퇴임|사임"),
    ("자사주상여·우리사주", r"자기주식|자사주|우리사주|성과|상여|주식보상|RSU|RSA|양도제한"),
    ("액면변경·합병·감자", r"액면|분할|병합|합병|감자|주식이전"),
    ("계약·담보·실명", r"계약|담보|대여|차입|공개매수|실명|명의"),
]


def classify(txt):
    t = re.sub(r"\s+", "", txt or "")
    for name, pat in REASONS:
        if re.search(pat, t):
            return name
    return "기타" if t and t != "-" else "빈칸"


def _clean(c):
    c = c.replace("&cr;", " ")
    return re.sub(r"\s+", " ", _h.unescape(re.sub(r"<[^>]+>", " ", c))).strip()


def tables(xml):
    """원문에서 표를 차례로 — [[[칸…], …], …]"""
    out = []
    for m in re.finditer(r"<TABLE[^>]*>(.*?)</TABLE>", xml, flags=re.S | re.I):
        rows = []
        for tr in re.findall(r"<TR[^>]*>(.*?)</TR>", m.group(1), flags=re.S | re.I):
            cells = [_clean(c) for c in re.findall(r"<T[DHEU][^>]*>(.*?)</T[DHEU]>", tr, flags=re.S | re.I)]
            if cells:
                rows.append(cells)
        out.append(rows)
    return out


def to_int(s):
    s = re.sub(r"[,\s]", "", s or "")
    if s in ("-", ""):
        return None
    m = re.fullmatch(r"([△▲\-]?)\(?(\d+)\)?", s)
    if not m:
        return None
    v = int(m.group(2))
    return -v if (m.group(1) or s.startswith("(")) else v


def to_date(s):
    m = re.search(r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})", s or "")
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def parse_doc(xml):
    """임원ㆍ주요주주 소유상황보고서 한 건을 읽는다.
    머리: 보고의무발생일 · 보고구분(신규/변동) · 등기여부 · 직위 · 주요주주 칸 · 종목코드 · 발행주식총수
    세부변동내역: 머리 행에 '보고사유'와 '변동일'이 같이 있는 표. 정정 공시는 표가 여러 번 나오므로 **마지막 표**를 쓴다.
    행 모양(실측 110건 모두 같음): [사유, 변동일, 종류, 변동전, 증감, 변동후, 단가, 비고]"""
    res = {"n_detail_tables": 0, "rows": [], "head": {}}
    T = tables(xml)
    head = res["head"]
    for rows in T:
        for r in rows:
            j = [c.replace(" ", "") for c in r]
            for k, c in enumerate(j[:-1]):
                v = r[k + 1]
                if c.startswith("보고의무발생일"):
                    d = to_date(v)
                    head["duty_date"] = d.isoformat() if d else None
                elif c == "보고구분":
                    head["report_kind"] = v
                elif c == "임원(등기여부)":
                    head["exec_reg"] = v
                elif c == "직위명":
                    head["position"] = v
                elif c == "주요주주":
                    head["major_holder"] = v
                elif c == "회사코드":
                    head["stock_code"] = v
                elif c.startswith("발행주식총수") and "issued" not in head:
                    head["issued"] = to_int(v)
    detail = [rows for rows in T
              if any("보고사유" in "".join(r).replace(" ", "") and "변동일" in "".join(r) for r in rows[:3])]
    res["n_detail_tables"] = len(detail)
    if not detail:
        return res
    for r in detail[-1]:
        if len(r) < 7:
            continue                       # 머리 둘째 줄 · 합계 줄(칸 6개)
        d = to_date(r[1])
        if d is None:
            continue
        before, delta, after = to_int(r[3]), to_int(r[4]), to_int(r[5])
        price = None
        pm = re.search(r"(\d[\d,]*(\.\d+)?)", r[6])      # 단가 칸은 자유 서식이 섞인다('취득(1,497)' 등) — 첫 숫자
        if pm:
            price = float(pm.group(1).replace(",", ""))
        price_plain = bool(re.fullmatch(r"\s*\d[\d,]*(\.\d+)?\s*(\(\s*-\s*\))?\s*", r[6]))   # 숫자만(또는 '3,649 ( - )')
        res["rows"].append({
            "reason_raw": r[0], "reason": classify(r[0]), "chg_date": d.isoformat(), "kind": r[2],
            "before": before, "delta": delta, "after": after, "price_raw": r[6], "price": price, "price_plain": price_plain,
            "note": r[7] if len(r) > 7 else "",
            "arith_ok": delta is not None and (before or 0) + delta == (after or 0),
        })
    return res


def is_clean_buy(x):
    """'깨끗한 장내매수 한 줄' = 사유 장내매수 · 보통주 · 증감>0 · 단가 있음 · 변동전+증감=변동후"""
    return (x["reason"] == "장내매수" and x["kind"].replace(" ", "") == "보통주" and (x["delta"] or 0) > 0
            and x["price"] is not None and x["arith_ok"])


def pick_sample(pool, per_year, seed):
    rnd = random.Random(seed)
    picks = []
    for y in YEARS:
        cand = sorted(pool.get(str(y), []), key=lambda r: r["rcept_no"])
        picks.extend(rnd.sample(cand, min(per_year, len(cand))))
    return picks


def stage_c(pool1, pool2):
    picks = [dict(p, batch=1) for p in pick_sample(pool1, PER_YEAR_1, SEED)]
    seen = {p["rcept_no"] for p in picks}
    picks += [dict(p, batch=2) for p in pick_sample(pool2, PER_YEAR_2, SEED + 1) if p["rcept_no"] not in seen]
    recs = []
    for p in picks:
        try:
            files = cached_doc(p["rcept_no"])
        except kr_dart.BudgetError as e:
            print("예산 끝:", e)
            break
        xml = "\n".join(files.values())
        pr = parse_doc(xml) if xml else {"n_detail_tables": 0, "rows": [], "head": {}}
        rd = date(int(p["rcept_dt"][:4]), int(p["rcept_dt"][4:6]), int(p["rcept_dt"][6:]))
        lags = [(rd - date.fromisoformat(r["chg_date"])).days for r in pr["rows"]]
        duty = pr["head"].get("duty_date")
        rows = pr["rows"]
        recs.append({
            **p, "doc_ok": bool(xml), "bytes": len(xml), "n_files": len(files),
            "n_detail_tables": pr["n_detail_tables"], "head": pr["head"], "n_rows": len(rows),
            "head_ok": all(pr["head"].get(k) for k in ("duty_date", "report_kind", "stock_code")),
            "all_fields": bool(rows) and all(r["reason"] != "빈칸" and r["delta"] is not None and r["kind"] for r in rows),
            "arith_all_ok": bool(rows) and all(r["arith_ok"] for r in rows),
            "lag_last": min(lags) if lags else None, "lag_first": max(lags) if lags else None,
            "lag_duty": (rd - date.fromisoformat(duty)).days if duty else None,
            "clean_buy_rows": sum(is_clean_buy(x) for x in rows),
            "buy_amount": sum(x["delta"] * x["price"] for x in rows if is_clean_buy(x)),
            "rows": rows})
    return recs


def _q(a, p):
    return a[min(len(a) - 1, int(p * len(a)))] if a else None


def summarize_c(recs):
    n = len(recs)
    s = {"n_docs": n, "doc_ok": sum(r["doc_ok"] for r in recs),
         "table_found": sum(r["n_detail_tables"] > 0 for r in recs),
         "multi_detail_tables": sum(r["n_detail_tables"] > 1 for r in recs),
         "rows_ge1": sum(r["n_rows"] > 0 for r in recs), "head_ok": sum(r["head_ok"] for r in recs),
         "all_fields": sum(r["all_fields"] for r in recs), "arith_all_ok": sum(r["arith_all_ok"] for r in recs),
         "corr_docs": sum("정정" in r["report_nm"] for r in recs),
         "cls": dict(Counter(r["corp_cls"] for r in recs)),
         "avg_bytes": int(sum(r["bytes"] for r in recs) / max(1, n)),
         "max_bytes": max((r["bytes"] for r in recs), default=0),
         "total_rows": sum(r["n_rows"] for r in recs),
         "rows_per_doc": {"p50": _q(sorted(r["n_rows"] for r in recs), .5),
                          "max": max((r["n_rows"] for r in recs), default=0)}}
    rc, doc_rc, kind_c = Counter(), Counter(), Counter()
    price_by = defaultdict(lambda: [0, 0])
    for r in recs:
        kinds = set()
        for x in r["rows"]:
            rc[x["reason"]] += 1
            kinds.add(x["reason"])
            kind_c[x["kind"].replace(" ", "")] += 1
            price_by[x["reason"]][0] += 1
            price_by[x["reason"]][1] += x["price"] is not None
        for g in kinds:
            doc_rc[g] += 1
    s["reason_rows"] = dict(rc.most_common())
    s["reason_docs"] = dict(doc_rc.most_common())
    s["security_kind_rows"] = dict(kind_c.most_common())
    s["price_filled_by_reason"] = {k: "%d/%d" % (v[1], v[0]) for k, v in price_by.items()}
    buy_rows = [x for r in recs for x in r["rows"] if x["reason"] == "장내매수"]
    s["buy_rows_price"] = {"rows": len(buy_rows), "plain_number": sum(x["price_plain"] for x in buy_rows),
                           "free_text_with_number": sum((not x["price_plain"]) and x["price"] is not None for x in buy_rows),
                           "no_number": sum(x["price"] is None for x in buy_rows),
                           "free_text_examples": sorted({x["price_raw"] for x in buy_rows if not x["price_plain"]})[:8]}
    s["other_raw"] = sorted({x["reason_raw"] for r in recs for x in r["rows"] if x["reason"] in ("기타", "빈칸")})[:40]
    s["raw_reason_vocab"] = dict(Counter(re.sub(r"\s+", "", x["reason_raw"]) for r in recs for x in r["rows"]).most_common())

    def anyr(r, g):
        return any(x["reason"] == g for x in r["rows"])
    buy_docs = [r for r in recs if anyr(r, "장내매수")]
    s["docs_any_mkt_buy"] = len(buy_docs)
    s["docs_only_mkt_buy"] = sum(1 for r in buy_docs if all(x["reason"] == "장내매수" for x in r["rows"]))
    s["docs_buy_and_sell"] = sum(1 for r in buy_docs if anyr(r, "장내매도"))
    s["docs_clean_buy"] = sum(1 for r in recs if r["clean_buy_rows"] > 0)
    s["docs_clean_buy_net_positive"] = sum(
        1 for r in recs if r["clean_buy_rows"] > 0
        and sum(x["delta"] or 0 for x in r["rows"] if x["reason"] in ("장내매수", "장내매도")) > 0)
    s["docs_any_mkt_sell"] = sum(1 for r in recs if anyr(r, "장내매도"))
    amt = sorted(r["buy_amount"] for r in recs if r["clean_buy_rows"] > 0)
    s["clean_buy_amount_won"] = {"n": len(amt), "min": amt[0] if amt else None, "p50": _q(amt, .5),
                                 "max": amt[-1] if amt else None,
                                 "lt_10m": sum(1 for v in amt if v < 1e7), "ge_100m": sum(1 for v in amt if v >= 1e8)}
    s["buy_docs_reporter"] = dict(Counter(
        ("주요주주" if (r["head"].get("major_holder") or "-") not in ("-", "") else "") +
        (r["head"].get("exec_reg") or "임원아님") for r in recs if r["clean_buy_rows"] > 0))
    s["buy_docs_report_kind"] = dict(Counter(r["head"].get("report_kind") for r in recs if r["clean_buy_rows"] > 0))
    for name, key in (("lag_last_days", "lag_last"), ("lag_first_days", "lag_first"), ("lag_duty_days", "lag_duty")):
        a = sorted(r[key] for r in recs if r[key] is not None)
        s[name] = {"n": len(a), "min": a[0] if a else None, "p50": _q(a, .5), "p90": _q(a, .9),
                   "max": a[-1] if a else None, "neg": sum(1 for v in a if v < 0),
                   "gt7": sum(1 for v in a if v > 7), "gt30": sum(1 for v in a if v > 30)}
    a = sorted(r["lag_last"] for r in buy_docs if r["lag_last"] is not None)
    s["lag_last_days_buy_docs"] = {"n": len(a), "min": a[0] if a else None, "p50": _q(a, .5), "p90": _q(a, .9),
                                   "max": a[-1] if a else None, "neg": sum(1 for v in a if v < 0),
                                   "gt7": sum(1 for v in a if v > 7)}
    by_year = defaultdict(Counter)
    for r in recs:
        y = r["rcept_dt"][:4]
        by_year[y]["docs"] += 1
        by_year[y]["rows_ge1"] += r["n_rows"] > 0
        by_year[y]["all_fields"] += r["all_fields"]
        by_year[y]["arith_all_ok"] += r["arith_all_ok"]
        by_year[y]["any_mkt_buy"] += anyr(r, "장내매수")
        by_year[y]["clean_buy"] += r["clean_buy_rows"] > 0
    s["by_year"] = {y: dict(c) for y, c in sorted(by_year.items())}
    s["fails"] = [{"rcept_no": r["rcept_no"], "corp": r["corp_name"], "nm": r["report_nm"], "doc_ok": r["doc_ok"],
                   "tables": r["n_detail_tables"], "all_fields": r["all_fields"], "arith": r["arith_all_ok"]}
                  for r in recs if not (r["n_rows"] and r["all_fields"] and r["arith_all_ok"])]
    return s


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    out = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    if what in ("A", "all"):
        out["A_summary_api"] = stage_a()
    if what in ("B", "all"):
        b = stage_b()
        yc = Counter()
        for k, v in b["D002"].items():
            yc[k[:4]] += v["total"]
        p1 = [v for v in b["D002"].values()]
        out["B_index"] = {
            "D002_year": dict(sorted(yc.items())), "D002_total": sum(yc.values()),
            "D002_quarter": {k: v["total"] for k, v in b["D002"].items()},
            "D002_page1_corr": "%d/%d" % (sum(v["corr_in_page1"] for v in p1),
                                          sum(sum(v["cls_in_page1"].values()) for v in p1)),
            "D002_page1_cls": dict(sum((Counter(v["cls_in_page1"]) for v in p1), Counter())),
            "D002_page1_titles": dict(sum((Counter(v["titles_in_page1"]) for v in p1), Counter())),
            "D002_page1_dt_range_example": {k: b["D002"][k]["page1_dt_range"] for k in ("2016Q1", "2021Q2", "2026Q3")},
            "D001_Q2": b["D001"], "D001_Q2_sum": sum(b["D001"].values()),
            "mid_windows": b["mid_windows"],
            "D005_trade_plan": b["D005"],
        }
        (RAW / "sample_pool.json").write_text(
            json.dumps({"pool1": b["pool1"], "pool2": b["pool2"]}, ensure_ascii=False), encoding="utf-8")
    if what in ("C", "all"):
        pool = json.loads((RAW / "sample_pool.json").read_text(encoding="utf-8"))
        recs = stage_c(pool["pool1"], pool["pool2"])
        (RAW / "parsed_sample.json").write_text(json.dumps(recs, ensure_ascii=False, indent=1), encoding="utf-8")
        out["C_parser"] = {"all": summarize_c(recs),
                           "batch1_quarter_end": summarize_c([r for r in recs if r["batch"] == 1]),
                           "batch2_mid_quarter": summarize_c([r for r in recs if r["batch"] == 2])}
    out["calls_used"] = kr_dart.used()
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("calls_used", out["calls_used"])


if __name__ == "__main__":
    main()
