# -*- coding: utf-8 -*-
"""probe_buyback_struct.py — 자사주 구조화 API 네 가지 실측 (kr_events_20261227 · 2026-12-27)

재는 것(수익률·주가는 안 본다 — 시세 DB 를 열지 않는다):
  A. 색인(filing_index, 주요사항 B)에서 자사주 4종 제목의 연도별 건수(원공시/기재정정/첨부/연장결정).
  B. 구조화 API 네 가지(tsstkAqDecsn·tsstkDpDecsn·tsstkAqTrctrCnsDecsn·tsstkAqTrctrCcDecsn)를
     회사 10곳(상폐 1 포함)에 20150101~20261231 한 번에 불러 — 2016 년분이 오는지 · 칸 목록 · 채움 비율.
  C. API 가 돌려준 접수번호를 색인의 (원공시/정정/연장) 접수번호와 대조 — 정정본 값인가 원본 값인가.
  D. 이사회 결의일(또는 결정일) vs 접수일 차이.
  E. 10년 본 수집 호출량(색인에 제목이 있는 회사만 부를 때 / 전 회사를 부를 때).

DART 는 kr_dart 로만. 응답은 raw/ 에 저장해 다시 돌릴 때 호출하지 않는다(재현 · 예산).
실행: PYTHONIOENCODING=utf-8 python -X utf8 probe_buyback_struct.py
"""
import collections
import json
import os
import re
import sqlite3
import statistics
import sys
import time
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["KR_DART_TAG"] = "probe_buyback_struct"
os.environ["KR_DART_BUDGET"] = "200"
import kr_dart  # noqa: E402

RAW = HERE / "raw" / "probe_buyback_struct"
RAW.mkdir(parents=True, exist_ok=True)
OUT = HERE / "out_probe_buyback_struct.json"
DB = HERE / "kr_events_pilot.db"
BGN, END = "20150101", "20261231"

APIS = {"aq": "tsstkAqDecsn", "dp": "tsstkDpDecsn", "trust_new": "tsstkAqTrctrCnsDecsn", "trust_end": "tsstkAqTrctrCcDecsn"}
NAME = {"aq": "직접 취득 결정", "dp": "처분 결정", "trust_new": "신탁계약 체결", "trust_end": "신탁계약 해지"}


def classify(report_nm):
    """(종류, 갈래) — 갈래: orig 원공시 · amend 기재정정 · attach 첨부정정/첨부추가 · extend 연장결정 · other."""
    nm = re.sub(r"\s+", "", report_nm or "")
    if "자기주식" not in nm:
        return None, None
    if "신탁계약체결" in nm:
        typ = "trust_new"
    elif "신탁계약해지" in nm:
        typ = "trust_end"
    elif "자기주식취득결정" in nm:
        typ = "aq"
    elif "처분결정" in nm:
        typ = "dp"
    else:
        return None, None
    m = re.match(r"\[([^\]]+)\]", nm)
    if not m:
        kind = "orig"
    elif m.group(1) == "기재정정":
        kind = "amend"
    elif m.group(1) in ("첨부정정", "첨부추가"):
        kind = "attach"
    elif m.group(1) == "연장결정":
        kind = "extend"
    else:
        kind = "other"
    return typ, kind


def load_index():
    con = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    done = con.execute("select min(bgn), max(end), count(*) from scan_done where pblntf_ty='B'").fetchone()
    rows = con.execute("select rcept_no, corp_code, corp_name, stock_code, corp_cls, report_nm, rcept_dt "
                       "from filing_index where pblntf_ty='B' and report_nm like '%자기주식%'").fetchall()
    n_corp_b = con.execute("select count(distinct corp_code) from filing_index where pblntf_ty='B'").fetchone()[0]
    con.close()
    ev = []
    for rno, cc, cn, sc, cls, nm, dt in rows:
        typ, kind = classify(nm)
        if typ:
            ev.append(dict(rcept_no=rno, corp_code=cc, corp_name=cn, stock_code=sc, corp_cls=cls, report_nm=nm, rcept_dt=dt, typ=typ, kind=kind))
    return ev, done, n_corp_b


def pick_companies(ev):
    """정해진 규칙: 2016 년 원공시가 있는 종류 수 + 기재정정 유무 + 2023 년 뒤에도 공시가 있는지 — 점수 높은 순, 같으면 corp_code 순.
    상장(Y·K) 9곳 + 상폐(E) 1곳."""
    by = collections.defaultdict(list)
    for e in ev:
        by[e["corp_code"]].append(e)
    sc = []
    for cc, lst in by.items():
        t16 = {e["typ"] for e in lst if e["rcept_dt"][:4] == "2016" and e["kind"] == "orig"}
        has_am = {e["typ"] for e in lst if e["kind"] == "amend"}
        has_ext = any(e["kind"] == "extend" for e in lst)
        late = any(e["rcept_dt"] >= "20230601" for e in lst)
        score = len(t16) * 3 + len(has_am) * 2 + (2 if has_ext else 0) + (2 if late else 0)
        sc.append((score, cc, lst[0]["corp_cls"], lst[0]["corp_name"], len(lst)))
    live = sorted([s for s in sc if s[2] in ("Y", "K")], key=lambda s: (-s[0], s[1]))[:9]
    dead = sorted([s for s in sc if s[2] == "E"], key=lambda s: (-s[0], s[1]))[:1]
    return live + dead


def call(api, cc):
    f = RAW / ("%s_%s.json" % (api, cc))
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8")), False
    js = kr_dart.api(api, corp_code=cc, bgn_de=BGN, end_de=END)
    f.write_text(json.dumps(js, ensure_ascii=False), encoding="utf-8")
    return js, True


def to_date(s):
    """'2016년 03월 15일' · '2016-03-15' · '20160315' → date. 못 읽으면 None."""
    if not s:
        return None
    m = re.findall(r"\d+", str(s))
    try:
        if len(m) >= 3:
            return date(int(m[0]), int(m[1]), int(m[2]))
        if len(m) == 1 and len(m[0]) == 8:
            return date(int(m[0][:4]), int(m[0][4:6]), int(m[0][6:]))
    except ValueError:
        return None
    return None


def to_num(s):
    if s is None:
        return None
    t = str(s).replace(",", "").strip()
    if t in ("", "-"):
        return None
    try:
        return float(t)
    except ValueError:
        return None


def main():
    t0 = time.time()
    res = {"run_at": time.strftime("%Y-%m-%d %H:%M:%S"), "bgn_de": BGN, "end_de": END}
    ev, done, n_corp_b = load_index()
    res["index_scan_B"] = dict(min_bgn=done[0], max_end=done[1], months=done[2], distinct_corp_all_B=n_corp_b)

    # ---- A. 연도별 건수
    yr = collections.defaultdict(lambda: collections.Counter())
    for e in ev:
        yr[e["typ"]][(e["rcept_dt"][:4], e["kind"])] += 1
    res["A_year_counts"] = {t: {y: {k: yr[t][(y, k)] for k in ("orig", "amend", "attach", "extend", "other")}
                                for y in sorted({a for a, _ in yr[t]})} for t in APIS}
    res["A_totals"] = {t: dict(collections.Counter(e["kind"] for e in ev if e["typ"] == t)) for t in APIS}
    # K41 과 같은 기간(2023-06-26~2026-11-10) 색인 건수 — K41 의 1,033건(유니버스·시세 거른 뒤)과 견줌
    k41 = {t: sum(1 for e in ev if e["typ"] == t and e["kind"] == "orig" and "20230626" <= e["rcept_dt"] <= "20261110") for t in APIS}
    k41_listed = {t: sum(1 for e in ev if e["typ"] == t and e["kind"] == "orig" and "20230626" <= e["rcept_dt"] <= "20261110"
                         and e["corp_cls"] in ("Y", "K")) for t in APIS}
    allp = {t: sum(1 for e in ev if e["typ"] == t and e["kind"] == "orig" and "20160101" <= e["rcept_dt"] <= "20261231") for t in APIS}
    allp_listed = {t: sum(1 for e in ev if e["typ"] == t and e["kind"] == "orig" and e["corp_cls"] in ("Y", "K")) for t in APIS}
    res["A_k41_window_index_orig"] = k41
    res["A_k41_window_index_orig_YK"] = k41_listed
    res["A_2016_2026_index_orig"] = allp
    res["A_2016_2026_index_orig_YK"] = allp_listed
    res["A_corp_cls_orig"] = {t: dict(collections.Counter(e["corp_cls"] for e in ev if e["typ"] == t and e["kind"] == "orig")) for t in APIS}
    # 같은 회사·같은 날 같은 종류 원공시가 둘 이상(중복 후보)
    dup = collections.Counter((e["typ"], e["corp_code"], e["rcept_dt"]) for e in ev if e["kind"] == "orig")
    res["A_same_day_dup_orig"] = {t: sum(v - 1 for (tt, _, _), v in dup.items() if tt == t and v > 1) for t in APIS}

    # ---- E. 호출량
    corp_by = {t: {e["corp_code"] for e in ev if e["typ"] == t} for t in APIS}
    res["E_calls"] = dict(distinct_corp_per_type={t: len(v) for t, v in corp_by.items()},
                          targeted_total=sum(len(v) for v in corp_by.values()),
                          distinct_corp_any=len(set().union(*corp_by.values())),
                          any_x4=4 * len(set().union(*corp_by.values())))

    # ---- B. 구조화 API
    picks = pick_companies(ev)
    res["B_companies"] = [dict(corp_code=p[1], corp_cls=p[2], corp_name=p[3], index_rows=p[4], score=p[0]) for p in picks]
    idx = collections.defaultdict(dict)        # (typ, corp) -> rcept_no -> event
    for e in ev:
        idx[(e["typ"], e["corp_code"])][e["rcept_no"]] = e
    B = []
    keys = collections.defaultdict(collections.Counter)
    filled = collections.defaultdict(collections.Counter)
    nrows = collections.Counter()
    lag = collections.defaultdict(list)
    match = collections.defaultdict(collections.Counter)
    samples = {}
    amend_pairs = []
    budget_hit = None
    new_calls = 0
    for _, cc, cls, cn, _n in picks:
        for t, api in APIS.items():
            try:
                js, fresh = call(api, cc)
            except kr_dart.BudgetError as e:
                budget_hit = str(e)
                break
            new_calls += int(fresh)
            lst = js.get("list") or []
            ix = idx.get((t, cc), {})
            got = {r.get("rcept_no") for r in lst}
            years = sorted({r.get("rcept_no", "")[:4] for r in lst})
            kinds_in_api = collections.Counter(ix[r]["kind"] if r in ix else "not_in_index" for r in got)
            kinds_in_idx = collections.Counter(e["kind"] for e in ix.values())
            miss = collections.Counter(e["kind"] for r, e in ix.items() if r not in got)
            for k, v in kinds_in_api.items():
                match[t]["api_" + k] += v
            for k, v in kinds_in_idx.items():
                match[t]["idx_" + k] += v
            for k, v in miss.items():
                match[t]["idx_missing_from_api_" + k] += v
            B.append(dict(corp_code=cc, corp_cls=cls, corp_name=cn, typ=t, status=js.get("status"), message=js.get("message"),
                          rows=len(lst), years=years, n2015=sum(1 for r in got if r[:4] == "2015"), n2016=sum(1 for r in got if r[:4] == "2016"),
                          api_kinds=dict(kinds_in_api), index_kinds=dict(kinds_in_idx), index_missing_from_api=dict(miss),
                          dup_rcept_in_api=len(lst) - len(got)))
            for r in lst:
                nrows[t] += 1
                for k, v in r.items():
                    keys[t][k] += 1
                    if v not in (None, "", "-"):
                        filled[t][k] += 1
                rd = to_date(r.get("rcept_no", "")[:8])
                bd = None
                for k in ("bddd", "aq_dd", "dp_dd", "ctr_cns_dd", "ctr_cc_dd"):       # 이사회 결의일·결정일 후보 칸
                    if to_date(r.get(k)):
                        bd = to_date(r.get(k))
                        lag[(t, k)].append((rd - bd).days)
                if t not in samples and lst:
                    samples[t] = lst[0]
            # 정정 대조: 색인에 원공시와 기재정정이 둘 다 있고 API 에 한쪽이라도 온 묶음
            ams = sorted([e for e in ix.values() if e["kind"] == "amend"], key=lambda e: e["rcept_no"])
            for am in ams:
                prev = [e for e in ix.values() if e["kind"] in ("orig", "extend") and e["rcept_no"] < am["rcept_no"]]
                if not prev:
                    continue
                og = max(prev, key=lambda e: e["rcept_no"])
                rows_o = [r for r in lst if r.get("rcept_no") == og["rcept_no"]]
                rows_a = [r for r in lst if r.get("rcept_no") == am["rcept_no"]]
                diff = None
                if rows_o and rows_a:
                    diff = sorted(k for k in rows_o[0] if k != "rcept_no" and rows_o[0].get(k) != rows_a[0].get(k))
                amend_pairs.append(dict(typ=t, corp_name=cn, orig=og["rcept_no"], amend=am["rcept_no"],
                                        orig_in_api=bool(rows_o), amend_in_api=bool(rows_a), diff_keys=diff))
        if budget_hit:
            break
    res["budget_hit"] = budget_hit
    res["B_calls"] = B
    res["B_fields"] = {t: [dict(key=k, present=keys[t][k], filled=filled[t][k], rows=nrows[t]) for k in keys[t]] for t in APIS}
    res["B_sample_row"] = samples
    res["C_match"] = {t: dict(match[t]) for t in APIS}
    res["C_amend_pairs"] = amend_pairs
    res["C_amend_summary"] = dict(collections.Counter(
        ("orig_in_api=%s amend_in_api=%s" % (p["orig_in_api"], p["amend_in_api"])) for p in amend_pairs))

    def summ(v):
        if not v:
            return None
        v = sorted(v)
        return dict(n=len(v), min=v[0], median=statistics.median(v), p90=v[int(0.9 * (len(v) - 1))], max=v[-1],
                    zero=sum(1 for x in v if x == 0), one=sum(1 for x in v if x == 1), ge2=sum(1 for x in v if x >= 2),
                    ge5=sum(1 for x in v if x >= 5), neg=sum(1 for x in v if x < 0))
    res["D_lag_days_rcept_minus_decision"] = {"%s.%s" % k: summ(v) for k, v in lag.items()}

    # 파서 성공률(핵심 칸을 숫자·날짜로 읽은 비율) — 원자료 raw 를 다시 읽어 센다
    core = {"aq": [("aqpln_stk_ostk", "n"), ("aqpln_prc_ostk", "n"), ("aqexpd_bgd", "d"), ("aqexpd_edd", "d"), ("aq_pp", "s"), ("aq_mth", "s"), ("aq_dd", "d")],
            "dp": [("dppln_stk_ostk", "n"), ("dppln_prc_ostk", "n"), ("dpprpd_bgd", "d"), ("dpprpd_edd", "d"), ("dp_pp", "s"), ("dp_dd", "d")],
            "trust_new": [("ctr_prc", "n"), ("ctr_pd_bgd", "d"), ("ctr_pd_edd", "d"), ("ctr_pp", "s"), ("ctr_cns_int", "s"), ("ctr_cns_prd", "d"), ("bddd", "d")],
            "trust_end": [("ctr_prc_bfcc", "n"), ("ctr_prc_atcc", "n"), ("ctr_pd_bfcc_bgd", "d"), ("ctr_pd_bfcc_edd", "d"), ("cc_pp", "s"), ("cc_prd", "d"), ("bddd", "d")]}
    parse = {}
    for t, api in APIS.items():
        cnt = collections.Counter(); n = 0
        for _, cc, _c, _n, _x in picks:
            f = RAW / ("%s_%s.json" % (api, cc))
            if not f.exists():
                continue
            for r in json.loads(f.read_text(encoding="utf-8")).get("list") or []:
                n += 1
                for k, kind in core[t]:
                    v = r.get(k)
                    ok = (to_num(v) is not None) if kind == "n" else (to_date(v) is not None) if kind == "d" else (v not in (None, "", "-"))
                    cnt[k] += int(ok)
                    if k not in r:
                        cnt["__absent__" + k] += 1
        parse[t] = dict(rows=n, ok={k: cnt[k] for k, _ in core[t]}, absent={k: cnt["__absent__" + k] for k, _ in core[t] if cnt["__absent__" + k]})
    res["F_parse"] = parse

    res["calls_new_this_run"] = new_calls
    res["calls_used_tag"] = kr_dart._counts_file()[1]
    res["elapsed_s"] = round(time.time() - t0, 1)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")

    # ---- 화면 요약
    print("색인 B 범위:", res["index_scan_B"])
    for t in APIS:
        print("\n[%s] 합계 %s" % (NAME[t], res["A_totals"][t]))
        for y, d in res["A_year_counts"][t].items():
            print("  ", y, d)
    print("\nK41 창 색인 원공시:", k41, " YK만:", k41_listed)
    print("2016~ 색인 원공시:", allp, " YK만:", allp_listed)
    print("같은 날 중복:", res["A_same_day_dup_orig"])
    print("호출량:", res["E_calls"])
    print("\n회사:", [(p["corp_name"], p["corp_cls"]) for p in res["B_companies"]])
    for b in B:
        print("  %-14s %-9s st=%s rows=%-3d y=%s..%s 2015=%d 2016=%d api=%s idx=%s miss=%s dup=%d" % (
            b["corp_name"][:14], b["typ"], b["status"], b["rows"], (b["years"] or ["-"])[0], (b["years"] or ["-"])[-1],
            b["n2015"], b["n2016"], b["api_kinds"], b["index_kinds"], b["index_missing_from_api"], b["dup_rcept_in_api"]))
    print("\n대조 합:", json.dumps(res["C_match"], ensure_ascii=False))
    print("정정 묶음:", res["C_amend_summary"])
    for p in amend_pairs[:40]:
        print("   ", p)
    print("\n결의일→접수일(일):", json.dumps(res["D_lag_days_rcept_minus_decision"], ensure_ascii=False))
    print("\n칸:")
    for t in APIS:
        print(" ", t, [(d["key"], "%d/%d" % (d["filled"], d["rows"])) for d in res["B_fields"][t]])
    print("\n파서:", json.dumps(parse, ensure_ascii=False))
    print("\n표본:", json.dumps(samples, ensure_ascii=False)[:3000])
    print("\n새 호출 %d · tag 합계 %d · %.1fs · budget_hit=%s" % (new_calls, res["calls_used_tag"], res["elapsed_s"], budget_hit))


if __name__ == "__main__":
    main()
