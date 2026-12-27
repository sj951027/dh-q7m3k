# -*- coding: utf-8 -*-
"""probe_retire_docs.py — '주식소각결정' 원문 표본 파싱(2)(4)(5) + 같은 날 다른 공시와의 겹침. probe_retire.py docs 로 부른다.
수익률·주가는 보지 않는다."""
import re
import json
import random
from datetime import date

import kr_dart
import probe_retire as P

NUM = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
DATE = re.compile(r"(20\d\d)\s*[-.년/]\s*(\d{1,2})\s*[-.월/]\s*(\d{1,2})")


def num(s):
    m = NUM.search(s or "")
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def dt(s):
    m = DATE.search(s or "")
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    except ValueError:
        return None


def squash(s):
    return re.sub(r"\s+", "", s or "")


def parse(files):
    """원문 → 칸. 정정 공시는 앞에 정정표, 뒤에 고친 본문이 온다 — 같은 이름의 행은 '마지막 것'을 쓴다."""
    rows = []
    text = ""
    for k, v in files.items():
        rows += kr_dart.html_to_rows(v)
        text += v
    o = {"n_rows": len(rows)}
    last = None       # 직전의 '번호 붙은 항목' 이름(다음 줄의 종류주식·종료일이 어디 딸린 것인지)
    corr = {}
    for r in rows:
        c0 = squash(r[0])
        if c0.startswith("3.정정사유") or c0 == "정정사유":
            corr["reason"] = r[-1][:200]
        if re.match(r"^\d+\.", c0):
            last = c0
        key = c0
        if "소각할주식의종류와수" in key:
            o["n_ostk"] = num(r[-1]); last = "N"
        elif "발행주식총수" in key and re.match(r"^\d+\.", key):
            o["tot_ostk"] = num(r[-1]); last = "T"
        elif key.startswith("종류주식") and last == "N":
            o["n_estk"] = num(r[-1])
        elif key.startswith("종류주식") and last == "T":
            o["tot_estk"] = num(r[-1])
        elif "1주당가액" in key:
            o["par"] = num(r[-1])
        elif "소각예정금액" in key:
            o["amount"] = num(r[-1])
        elif "취득예정기간" in key and re.match(r"^\d+\.", key):
            o["acq_bgn"] = dt(r[-1]); o["acq_bgn_raw"] = r[-1][:40]; last = "P"
        elif key.startswith("종료일") and last == "P":
            o["acq_end"] = dt(r[-1])
        elif "소각할주식의취득방법" in key:
            o["acq_mth"] = r[-1][:120]
        elif re.match(r"^\d+\.소각예정일", key):
            o["retire_dt"] = dt(r[-1]); o["retire_dt_raw"] = r[-1][:60]
        elif "이사회결의일" in key and re.match(r"^\d+\.", key):
            o["board_dt"] = dt(r[-1])
        elif re.match(r"^\d+\.기타투자판단", key):
            o["etc"] = r[-1]
    if corr:
        o["corr_reason"] = corr.get("reason")
    etc = squash(o.get("etc", ""))
    mth = squash(o.get("acq_mth", ""))
    # ---- (4) 이익소각 / 감자소각 / 상환주식 가르기
    no_cap = bool(re.search(r"자본금(의|은|이)?(감소|변동)(는|은|가|이)?없", etc)) or "자본금의감소없" in etc or "자본금감소는없" in etc
    law343 = "343조" in etc
    profit = "배당가능이익" in etc or "이익잉여금" in etc or "이익소각" in etc
    redeem = ("상환" in etc and ("우선주" in etc or "상환주" in etc)) or "상환" in mth
    capred = ("감자" in etc or "438조" in etc or "자본감소" in etc) and not no_cap
    if redeem:
        kind = "redeemable_pref"       # 상환(전환)우선주 상환 — 자사주 소각 사건이 아니다
    elif capred:
        kind = "capital_reduction"
    elif no_cap or law343 or profit:
        kind = "profit_retire"
    else:
        kind = "unknown"
    o["kind"] = kind
    o["flags"] = {"no_cap": no_cap, "law343": law343, "profit": profit, "redeem": redeem, "capred": capred}
    # ---- 새로 사서 소각 / 이미 가진 것 소각
    if re.search(r"기취득|기보유|보유(중인|하고있는)?자기주식|旣", mth) or (o.get("acq_bgn") is None and "acq_mth" in o and not re.search(r"장내|장외|신탁|공개매수", mth)):
        o["source"] = "held"
    elif o.get("acq_bgn"):
        o["source"] = "new_buy"
    else:
        o["source"] = "unknown"
    if o.get("n_ostk") and o.get("tot_ostk"):
        o["pct_ostk"] = round(100.0 * o["n_ostk"] / o["tot_ostk"], 3)
    return o


CORE = ["n_any", "tot_ostk", "amount", "board_dt", "kind_known"]


def stage_docs():
    con = P.ro()
    scan_i = con.execute("SELECT MIN(bgn), MAX(end), COUNT(*) FROM scan_done WHERE pblntf_ty='I'").fetchone()
    rng = random.Random(P.SEED)
    rng2 = random.Random(P.SEED + 1)
    sample = []
    for y in P.SAMPLE_YEARS:
        rows = con.execute("SELECT rcept_no, corp_code, corp_name, corp_cls, report_nm, rcept_dt FROM filing_index "
                           "WHERE pblntf_ty='I' AND replace(report_nm,' ','')='주식소각결정' AND rcept_dt LIKE ? ORDER BY rcept_no", (y + "%",)).fetchall()
        ky = [r for r in rows if r[3] == "Y"]
        kk = [r for r in rows if r[3] != "Y"]
        pick = rng.sample(ky, min(P.PER_YEAR // 2, len(ky))) + rng.sample(kk, min(P.PER_YEAR // 2, len(kk)))
        sample += [("orig", y, r, len(rows)) for r in pick]
        # 2차 표본(같은 해 12건 더 — 1차 40건은 그대로 둔다): 비율 추정을 덜 흔들리게
        got = {r[0] for r in pick}
        ky2 = [r for r in ky if r[0] not in got]; kk2 = [r for r in kk if r[0] not in got]
        pick2 = rng2.sample(ky2, min(P.PER_YEAR2 // 2, len(ky2))) + rng2.sample(kk2, min(P.PER_YEAR2 // 2, len(kk2)))
        sample += [("orig", y, r, len(rows)) for r in pick2]
    corr = con.execute("SELECT rcept_no, corp_code, corp_name, corp_cls, report_nm, rcept_dt FROM filing_index "
                       "WHERE pblntf_ty='I' AND report_nm LIKE '%정정%주식소각결정%' AND report_nm NOT LIKE '%자회사%' ORDER BY rcept_no").fetchall()
    sample += [("corr", r[5][:4], r, len(corr)) for r in rng.sample(corr, min(8, len(corr)))]
    sub = con.execute("SELECT rcept_no, corp_code, corp_name, corp_cls, report_nm, rcept_dt FROM filing_index "
                      "WHERE pblntf_ty='I' AND report_nm LIKE '%주식소각결정%' AND (report_nm LIKE '%자회사%' OR report_nm LIKE '%종속회사%') ORDER BY rcept_no").fetchall()
    sample += [("sub", r[5][:4], r, len(sub)) for r in rng.sample(sub, min(4, len(sub)))]

    out = []
    for grp, y, (rc, cc, nm, cls, t, d), pool in sample:
        try:
            files = P.cached_doc(rc)
        except kr_dart.BudgetError as e:
            print("예산 끝:", e)
            break
        p = parse(files) if files else {"n_rows": 0, "kind": "no_doc", "flags": {}, "source": "unknown"}
        p["n_any"] = p.get("n_ostk") or p.get("n_estk")
        p["kind_known"] = p["kind"] not in ("unknown", "no_doc")
        ok = {k: bool(p.get(k)) for k in CORE}
        # 같은 회사·같은 날(±1일 아님 — 같은 접수일) 주요사항보고(B) 제목
        same = [x[0] for x in con.execute("SELECT report_nm FROM filing_index WHERE corp_code=? AND rcept_dt=? AND pblntf_ty='B'", (cc, d))]
        lag = None
        if p.get("retire_dt"):
            lag = (date.fromisoformat(p["retire_dt"]) - date(int(d[:4]), int(d[4:6]), int(d[6:]))).days
        out.append({"grp": grp, "year": y, "rcept_no": rc, "corp": nm, "cls": cls, "title": t, "rcept_dt": d, "pool": pool,
                    "ok": ok, "all_core": all(ok.values()), "same_day_B": same, "lag_decision_to_retire_days": lag,
                    **{k: p.get(k) for k in ("n_ostk", "n_estk", "tot_ostk", "pct_ostk", "par", "amount", "acq_bgn", "acq_bgn_raw", "acq_end",
                                             "acq_mth", "retire_dt", "retire_dt_raw", "board_dt", "kind", "source", "flags", "corr_reason", "n_rows")},
                    "etc_head": (p.get("etc") or "")[:260], "etc_full": (p.get("etc") or "")[:1500]})
    P.save_out("docs", {"scan_I": scan_i, "n": len(out), "summary": summary(out), "rows": out, "calls_used": kr_dart.used()})
    summarize(out)
    print("used", kr_dart.used())


def summarize(out):
    def rate(rows, k):
        return "%d/%d" % (sum(1 for r in rows if r["ok"][k]), len(rows))
    for grp in ("orig", "corr", "sub"):
        rows = [r for r in out if r["grp"] == grp]
        if not rows:
            continue
        print("==", grp, "n=%d" % len(rows), {k: rate(rows, k) for k in CORE}, "all=%d" % sum(r["all_core"] for r in rows))
        print("   retire_dt 있음 %d · kind %s · source %s" % (
            sum(1 for r in rows if r["retire_dt"]),
            json.dumps(_cnt(r["kind"] for r in rows), ensure_ascii=False), json.dumps(_cnt(r["source"] for r in rows), ensure_ascii=False)))
    for r in out:
        print("%s %s %s %-10s %s n=%s/%s pct=%s amt=%s ret=%s(%s) lag=%s kind=%s src=%s mth=%s B=%s" % (
            r["grp"], r["rcept_no"], r["cls"], r["corp"][:10], r["rcept_dt"], r["n_ostk"], r["n_estk"], r["pct_ostk"], r["amount"],
            r["retire_dt"], (r["retire_dt_raw"] or "")[:14], r["lag_decision_to_retire_days"], r["kind"], r["source"],
            (r["acq_mth"] or "")[:18], [b[:26] for b in r["same_day_B"]]))


def _cnt(it):
    d = {}
    for x in it:
        d[x] = d.get(x, 0) + 1
    return d


def _q(v):
    v = sorted(v)
    if not v:
        return None
    return {"n": len(v), "min": v[0], "p25": v[len(v) // 4], "median": v[len(v) // 2], "p75": v[3 * len(v) // 4], "max": v[-1]}


def summary(out):
    """표본 요약 — 원공시(orig)만으로 비율을 낸다."""
    o = [r for r in out if r["grp"] == "orig"]
    res = {"n_orig": len(o)}
    res["core_ok"] = {k: sum(1 for r in o if r["ok"][k]) for k in CORE}
    res["all_core_ok"] = sum(1 for r in o if r["all_core"])
    res["retire_dt_given"] = sum(1 for r in o if r["retire_dt"])
    res["kind"] = _cnt(r["kind"] for r in o)
    res["source"] = _cnt(r["source"] for r in o)
    by = {}
    for r in o:
        d = by.setdefault(r["year"], {"n": 0, "redeemable_pref": 0, "held": 0, "new_buy": 0, "retire_dt_given": 0, "pool": r["pool"]})
        d["n"] += 1
        d["redeemable_pref"] += r["kind"] == "redeemable_pref"
        d["retire_dt_given"] += bool(r["retire_dt"])
        if r["kind"] == "profit_retire":
            d[r["source"]] = d.get(r["source"], 0) + 1
    res["by_year"] = by
    clean = [r for r in o if r["kind"] == "profit_retire"]
    res["n_clean_profit_retire"] = len(clean)
    res["clean_pct_ostk"] = _q([r["pct_ostk"] for r in clean if r["pct_ostk"] is not None])
    res["clean_pct_lt_0p1"] = sum(1 for r in clean if r["pct_ostk"] is not None and r["pct_ostk"] < 0.1)
    res["lag_days_held"] = _q([r["lag_decision_to_retire_days"] for r in clean if r["source"] == "held" and r["lag_decision_to_retire_days"] is not None])
    res["lag_days_new_buy"] = _q([r["lag_decision_to_retire_days"] for r in clean if r["source"] == "new_buy" and r["lag_decision_to_retire_days"] is not None])
    res["new_buy_without_retire_dt"] = sum(1 for r in clean if r["source"] == "new_buy" and not r["retire_dt"])
    res["n_new_buy"] = sum(1 for r in clean if r["source"] == "new_buy")
    res["negative_lag"] = [[r["corp"], r["rcept_dt"], r["retire_dt"]] for r in o if (r["lag_decision_to_retire_days"] or 0) < 0]
    res["board_dt_ne_rcept_dt"] = sum(1 for r in o if r["board_dt"] and r["board_dt"].replace("-", "") != r["rcept_dt"])
    # 소각예정금액의 잣대(본문 설명): 장부가·취득가 / 종가 — 금액÷시총을 그대로 못 쓰는 이유
    def basis(r):
        e = r["etc_full"] if "etc_full" in r else r["etc_head"]
        e = e.replace(" ", "")
        if "장부가" in e or "취득단가" in e or "취득가액" in e or "취득금액" in e:
            return "book_or_cost"
        if "종가" in e:
            return "close_price"
        return "not_stated_in_head"
    res["amount_basis"] = _cnt(basis(r) for r in clean)
    res["same_day_B_any_treasury_buy"] = sum(1 for r in clean if any(("자기주식취득결정" in b or "신탁계약체결" in b) for b in r["same_day_B"]))
    return res
