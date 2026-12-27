# -*- coding: utf-8 -*-
"""probe_buyback_struct2.py — 1차(probe_buyback_struct.py) 뒤 확인 셋 (2026-12-27)

  G. 회사 지정 없이(corp_code 생략) 부르면 오는가 — 오면 본 수집 호출량이 달라진다. (호출 2)
  H. 정정된 공시의 '원본' 원문(document.xml)에서 금액을 읽어 API(정정본 접수번호) 값과 견줌 — API 값이 정정본 값인지. (호출 ≤ 12)
  I. 연장결정 사슬: API 가 준 연장결정 행과 색인의 원공시·연장결정 순서를 나란히 찍음. (호출 0)
  J. 결의일→접수일 차이를 '색인상 원공시인 행'만으로 다시. (호출 0)
  K. 1차에서 API 에 없던 원공시가 전부 '뒤에 같은 종류 정정/연장/첨부가 있는 것'으로 설명되는지. (호출 0)
결과: out_probe_buyback_struct2.json
"""
import collections
import json
import os
import re
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["KR_DART_TAG"] = "probe_buyback_struct"
os.environ["KR_DART_BUDGET"] = "200"
import kr_dart  # noqa: E402
import probe_buyback_struct as p1  # noqa: E402

RAW = p1.RAW
OUT = HERE / "out_probe_buyback_struct2.json"


def cached(name, fn):
    f = RAW / name
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    v = fn()
    f.write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
    return v


def doc_text(rno):
    files = cached("doc_%s.json" % rno, lambda: kr_dart.document(rno))
    txt = "\n".join(files.values())
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"&nbsp;|&#160;", " ", txt)
    return re.sub(r"[ \t\r\n]+", " ", txt)


def amounts_after(txt, label, width=120):
    """label 뒤 width 글자 안의 큰 숫자(쉼표 포함)들."""
    out = []
    for m in re.finditer(label, txt):
        seg = txt[m.end(): m.end() + width]
        out += [s for s in re.findall(r"\d{1,3}(?:,\d{3})+", seg)]
        if out:
            break
    return out


def main():
    res = {}
    ev, done, _ = p1.load_index()
    picks = p1.pick_companies(ev)
    idx = collections.defaultdict(dict)
    for e in ev:
        idx[(e["typ"], e["corp_code"])][e["rcept_no"]] = e

    # ---- G. 회사 지정 없이
    g = {}
    for api, b, e in (("tsstkAqTrctrCnsDecsn", "20160101", "20160331"), ("tsstkAqTrctrCnsDecsn", "20260101", "20260131")):
        js = cached("nocorp_%s_%s.json" % (api, b), lambda: kr_dart.api(api, bgn_de=b, end_de=e))
        g["%s %s~%s" % (api, b, e)] = dict(status=js.get("status"), message=js.get("message"), rows=len(js.get("list") or []))
    res["G_no_corp_code"] = g

    # ---- 1차 raw 다시 읽기
    api_rows = {}
    for _, cc, cls, cn, _n in picks:
        for t, api in p1.APIS.items():
            f = RAW / ("%s_%s.json" % (api, cc))
            api_rows[(t, cc)] = (json.loads(f.read_text(encoding="utf-8")).get("list") or []) if f.exists() else []
    names = {p[1]: p[3] for p in picks}

    # ---- K. 빠진 원공시가 사슬로 설명되는가
    k = collections.Counter(); k_un = []
    not_in_idx = collections.Counter()
    for (t, cc), lst in api_rows.items():
        ix = idx.get((t, cc), {})
        got = {r["rcept_no"] for r in lst}
        for r in got:
            if r not in ix:
                not_in_idx["2015" if r[:4] == "2015" else "2016+"] += 1
        later_mod = sorted(r for r, e in ix.items() if e["kind"] != "orig")
        for r, e in ix.items():
            if e["kind"] == "orig":
                k["orig_total"] += 1
                if r in got:
                    k["orig_in_api"] += 1
                else:
                    if any(m > r for m in later_mod):
                        k["orig_missing_has_later_mod"] += 1
                    else:
                        k["orig_missing_unexplained"] += 1
                        k_un.append(dict(typ=t, corp=names[cc], rcept_no=r, report_nm=e["report_nm"]))
            else:
                k["mod_total_" + e["kind"]] += 1
                if r in got:
                    k["mod_in_api_" + e["kind"]] += 1
    res["K_missing_orig"] = dict(k)
    res["K_unexplained"] = k_un
    res["K_api_rows_not_in_index"] = dict(not_in_idx)
    per_t = {}
    for t in p1.APIS:
        tot = miss = 0
        for (tt, cc), lst in api_rows.items():
            if tt != t:
                continue
            ix = idx.get((t, cc), {}); got = {r["rcept_no"] for r in lst}
            for r, e in ix.items():
                if e["kind"] == "orig":
                    tot += 1; miss += int(r not in got)
        per_t[t] = dict(index_orig=tot, missing_from_api=miss, pct=round(100.0 * miss / tot, 1) if tot else None)
    res["K_by_type"] = per_t

    # ---- J. 결의일→접수일 (색인상 원공시 행만 / 정정·연장 행만)
    lag = collections.defaultdict(list)
    for (t, cc), lst in api_rows.items():
        ix = idx.get((t, cc), {})
        for r in lst:
            e = ix.get(r["rcept_no"])
            if not e:
                continue
            rd = p1.to_date(r["rcept_no"][:8])
            for key in ("bddd", "aq_dd", "dp_dd"):
                bd = p1.to_date(r.get(key))
                if bd:
                    lag[(t, key, "orig" if e["kind"] == "orig" else "mod")].append((rd - bd).days)

    def summ(v):
        v = sorted(v)
        return dict(n=len(v), zero=sum(1 for x in v if x == 0), one=sum(1 for x in v if x == 1), d2_4=sum(1 for x in v if 2 <= x <= 4),
                    ge5=sum(1 for x in v if x >= 5), neg=sum(1 for x in v if x < 0), median=statistics.median(v), max=v[-1])
    res["J_lag"] = {"%s.%s.%s" % kk: summ(v) for kk, v in sorted(lag.items())}
    # 신탁 체결: 계약 시작일(ctr_pd_bgd) − 접수일
    st = []
    for (t, cc), lst in api_rows.items():
        if t != "trust_new":
            continue
        ix = idx.get((t, cc), {})
        for r in lst:
            e = ix.get(r["rcept_no"])
            if e and e["kind"] == "orig":
                a, b = p1.to_date(r.get("ctr_pd_bgd")), p1.to_date(r["rcept_no"][:8])
                if a:
                    st.append((a - b).days)
    res["J_trust_start_minus_rcept_orig"] = dict(n=len(st), neg=sum(1 for x in st if x < 0), zero=sum(1 for x in st if x == 0),
                                                 d1_3=sum(1 for x in st if 1 <= x <= 3), ge4=sum(1 for x in st if x >= 4)) if st else None

    # ---- I. 연장결정 사슬 (대교·한라IMS 신탁 체결)
    chains = {}
    for _, cc, cls, cn, _n in picks:
        ix = idx.get(("trust_new", cc), {})
        if not any(e["kind"] == "extend" for e in ix.values()):
            continue
        got = {r["rcept_no"]: r for r in api_rows[("trust_new", cc)]}
        seq = []
        for r in sorted(set(ix) | set(got)):
            e = ix.get(r); a = got.get(r)
            seq.append(dict(rcept_no=r, index_kind=e["kind"] if e else "(색인 밖)", in_api=bool(a),
                            ctr_prc=a.get("ctr_prc") if a else None, bddd=a.get("bddd") if a else None,
                            ctr_pd=("%s ~ %s" % (a.get("ctr_pd_bgd"), a.get("ctr_pd_edd"))) if a else None))
        chains[cn] = seq
    res["I_extend_chains"] = chains

    # ---- H. 원본 원문 vs API(정정본) 값
    p1res = json.loads((HERE / "out_probe_buyback_struct.json").read_text(encoding="utf-8"))
    pairs = [p for p in p1res["C_amend_pairs"] if p["amend_in_api"] and not p["orig_in_api"]]
    seen = set(); H = []; budget_hit = None
    LABEL = {"trust_new": ("ctr_prc", r"계약금액"), "aq": ("aqpln_prc_ostk", r"취득예정금액"), "dp": ("dppln_prc_ostk", r"처분예정금액"),
             "trust_end": ("ctr_prc_bfcc", r"계약금액")}
    for p in pairs:
        if p["orig"] in seen or len(H) >= 12:
            continue
        seen.add(p["orig"])
        cc = [c for c, n in names.items() if n == p["corp_name"]][0]
        row = [r for r in api_rows[(p["typ"], cc)] if r["rcept_no"] == p["amend"]][0]
        key, lab = LABEL[p["typ"]]
        try:
            t_o = doc_text(p["orig"])
            t_a = doc_text(p["amend"])
        except kr_dart.BudgetError as e:
            budget_hit = str(e); break
        o = amounts_after(t_o, lab); a = amounts_after(t_a, lab)
        api_v = row.get(key)
        H.append(dict(typ=p["typ"], corp=p["corp_name"], orig=p["orig"], amend=p["amend"], api_key=key, api_value=api_v,
                      orig_doc_len=len(t_o), amend_doc_len=len(t_a), orig_doc_first=o[:3], amend_doc_first=a[:6],
                      api_eq_orig_doc=(api_v in o[:1]) if o else None,
                      api_in_amend_doc=(api_v in t_a) if api_v not in (None, "-") else None,
                      api_in_orig_doc=(api_v in t_o) if api_v not in (None, "-") else None,
                      amend_has_before_after=("정정전" in t_a.replace(" ", "") and "정정후" in t_a.replace(" ", ""))))
    res["H_orig_doc_vs_api"] = H

    # ---- L. 색인만으로 어림: 뒤에(400일 안) 같은 회사·같은 종류의 정정/첨부/연장이 붙은 원공시 수 = 원문을 따로 받아야 할 상한 어림
    by = collections.defaultdict(list)
    for e in ev:
        by[(e["typ"], e["corp_code"])].append(e)
    from datetime import timedelta
    L = {}
    for t in p1.APIS:
        tot = hit_any = hit_am = 0
        for (tt, cc), lst in by.items():
            if tt != t:
                continue
            mods = [(m["rcept_no"], p1.to_date(m["rcept_dt"]), m["kind"]) for m in lst if m["kind"] != "orig"]
            for e in lst:
                if e["kind"] != "orig":
                    continue
                tot += 1
                d0 = p1.to_date(e["rcept_dt"])
                near = [m for m in mods if m[0] > e["rcept_no"] and (m[1] - d0) <= timedelta(days=400)]
                hit_any += int(bool(near))
                hit_am += int(any(m[2] in ("amend", "attach") and (m[1] - d0) <= timedelta(days=30) for m in near))
        L[t] = dict(orig=tot, later_mod_400d=hit_any, amend_or_attach_30d=hit_am)
    res["L_index_superseded_upper"] = L
    raw_files = list(RAW.glob("tsstk*.json"))
    res["M_raw_size"] = dict(api_files=len(raw_files), api_bytes=sum(f.stat().st_size for f in raw_files),
                             api_rows=sum(len(v) for v in api_rows.values()),
                             doc_files=len(list(RAW.glob("doc_*.json"))), doc_bytes=sum(f.stat().st_size for f in RAW.glob("doc_*.json")))
    # 처분: 보통주 또는 기타주 예정 금액 가운데 하나라도 숫자인 비율
    dp_rows = [r for (t, cc), lst in api_rows.items() if t == "dp" for r in lst]
    res["N_dp_amount_any"] = dict(rows=len(dp_rows), ok=sum(1 for r in dp_rows if p1.to_num(r.get("dppln_prc_ostk")) is not None or p1.to_num(r.get("dppln_prc_estk")) is not None))
    print("L:", L); print("M:", res["M_raw_size"]); print("N:", res["N_dp_amount_any"])
    res["budget_hit"] = budget_hit
    res["calls_used_tag"] = kr_dart._counts_file()[1]
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")

    print("G:", json.dumps(g, ensure_ascii=False))
    print("K:", json.dumps(res["K_missing_orig"], ensure_ascii=False)); print("  종류별:", per_t)
    print("  설명 안 되는 것:", k_un); print("  색인 밖:", dict(not_in_idx))
    print("J:", json.dumps(res["J_lag"], ensure_ascii=False)); print("  계약 시작−접수:", res["J_trust_start_minus_rcept_orig"])
    for cn, seq in chains.items():
        print("I", cn)
        for s in seq:
            print("    ", s)
    print("H:")
    for h in H:
        print("  ", json.dumps(h, ensure_ascii=False))
    print("tag 합계", res["calls_used_tag"], "budget_hit", budget_hit)


if __name__ == "__main__":
    main()
