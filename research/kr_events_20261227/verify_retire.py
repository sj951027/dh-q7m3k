# -*- coding: utf-8 -*-
"""verify_retire.py — 'retire'(자기주식 소각 결정) 축 실측자 답의 반박 검증 (연구용 · 2026-12-27)

수익률·주가는 보지 않는다. 시세 DB 는 열지 않는다. DART 는 kr_dart 로만(tag=verify_retire · 예산 70).
  python -X utf8 verify_retire.py idx    # 색인만(호출 0) — 건수·공백·제목 변형·rm·K41 겹침을 따로 짠 코드로 다시 센다
  python -X utf8 verify_retire.py docs   # 실측자가 안 쓴 해(2017·2018·2020·2021·2023·2025) 원문 + 감자 같은 날 + 정정 짝 + 자회사
  python -X utf8 verify_retire.py api    # 다른 회사로 tsstkAqDecsn 누락률 · list.json 2016 건수 대조
"""
import os
import sys
import json
import re
import sqlite3
import random
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import probe_retire_docs as PD   # 실측자의 파서를 그대로 시험한다 (import 가 tag 를 probe_retire 로 바꾸므로 아래에서 되돌린다)
os.environ["KR_DART_TAG"] = "verify_retire"
os.environ["KR_DART_BUDGET"] = "70"
import kr_dart  # noqa: E402

RAW = HERE / "raw" / "verify_retire"
RAW.mkdir(parents=True, exist_ok=True)
PRAW = HERE / "raw" / "probe_retire"
OUT = HERE / "out_verify_retire.json"
EYE = HERE / "out_verify_retire_eye.txt"
DB = HERE / "kr_events_pilot.db"
SEED = 9241


def ro():
    return sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)


def save(key, val):
    o = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    o[key] = val
    OUT.write_text(json.dumps(o, ensure_ascii=False, indent=1), encoding="utf-8")


def doc(rc):
    fn = RAW / ("doc_%s.json" % rc)
    if fn.exists():
        return json.loads(fn.read_text(encoding="utf-8"))
    files = kr_dart.document(rc)
    fn.write_text(json.dumps(files, ensure_ascii=False), encoding="utf-8")
    return files


def capi(name, **p):
    fn = RAW / ("%s_%s.json" % (name, "_".join(str(v) for v in p.values())))
    if fn.exists():
        return json.loads(fn.read_text(encoding="utf-8"))
    js = kr_dart.api(name, **p)
    fn.write_text(json.dumps(js, ensure_ascii=False), encoding="utf-8")
    return js


def split_title(t):
    """내 방식: 앞의 [..] 머리말들을 떼고, 남은 것의 공백을 모두 지운다."""
    s = t.strip()
    pre = []
    while s.startswith("["):
        j = s.find("]")
        if j < 0:
            break
        pre.append(s[1:j])
        s = s[j + 1:].strip()
    return pre, re.sub(r"\s+", "", s)


def D(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def q(v):
    v = sorted(v)
    if not v:
        return None
    return {"n": len(v), "p25": v[len(v) // 4], "median": v[len(v) // 2], "p75": v[3 * len(v) // 4], "max": v[-1]}


def load_sets(con):
    rows = con.execute("SELECT rcept_no, pblntf_ty, corp_code, corp_name, stock_code, corp_cls, report_nm, rcept_dt, rm "
                       "FROM filing_index WHERE report_nm LIKE '%소각%'").fetchall()
    orig, corr, other_pre, sub, rcps = [], [], [], [], []
    for r in rows:
        if r[1] != "I":
            continue
        pre, b = split_title(r[6])
        if not b.startswith("주식소각결정"):
            continue
        if "자회사" in b or "종속회사" in b:
            sub.append(r); continue
        if b != "주식소각결정":
            rcps.append((r, b)); continue
        if not pre:
            orig.append(r)
        elif any("정정" in p for p in pre):
            corr.append(r)
        else:
            other_pre.append(r)
    return rows, orig, corr, other_pre, sub, rcps


# ---------------------------------------------------------------- idx
def stage_idx():
    con = ro()
    res = {}
    res["scan_done"] = con.execute("SELECT pblntf_ty, COUNT(*), MIN(bgn), MAX(end), SUM(total_count), SUM(rows), SUM(dup) FROM scan_done GROUP BY 1").fetchall()
    res["index_rows_by_ty"] = con.execute("SELECT pblntf_ty, COUNT(*) FROM filing_index GROUP BY 1").fetchall()
    rows, orig, corr, other_pre, sub, rcps = load_sets(con)
    res["n_title_with_retire_all_ty"] = len(rows)
    res["n_title_with_retire_I"] = sum(1 for r in rows if r[1] == "I")
    res["n_title_with_retire_by_ty"] = {}
    for r in rows:
        res["n_title_with_retire_by_ty"][r[1]] = res["n_title_with_retire_by_ty"].get(r[1], 0) + 1
    res["pad_I"] = sum(1 for r in rows if r[1] == "I" and (r[6] != r[6].strip() or "  " in r[6]))
    res["exact_match_I"] = sum(1 for r in rows if r[1] == "I" and r[6] == "주식소각결정")
    res["orig_exact_vs_padded"] = [sum(1 for r in orig if r[6] == "주식소각결정"), sum(1 for r in orig if r[6] != "주식소각결정")]
    res["n_orig"] = len(orig); res["n_corr"] = len(corr); res["n_other_pre"] = len(other_pre); res["n_sub"] = len(sub); res["n_rcps_suffix"] = len(rcps)
    res["rcps_suffix_titles"] = sorted({b for _, b in rcps})
    res["other_pre_kinds"] = {}
    for r in other_pre:
        k = "|".join(split_title(r[6])[0]); res["other_pre_kinds"][k] = res["other_pre_kinds"].get(k, 0) + 1
    res["orig_corps"] = len({r[2] for r in orig})
    by = {}; cls = {}
    for r in orig:
        y = r[7][:4]; by[y] = by.get(y, 0) + 1
        cls[r[5]] = cls.get(r[5], 0) + 1
    res["orig_by_year"] = dict(sorted(by.items())); res["orig_by_cls"] = cls
    res["orig_no_stock_code"] = sum(1 for r in orig if not (r[4] or "").strip())
    res["orig_rcept_prefix_ne_dt"] = sum(1 for r in orig if r[0][:8] != r[7])
    m26 = {}
    for r in orig:
        if r[7][:4] in ("2025", "2026"):
            m26[r[7][:6]] = m26.get(r[7][:6], 0) + 1
    res["orig_2025_2026_by_month"] = dict(sorted(m26.items()))
    res["orig_2026_before_0306"] = sum(1 for r in orig if "20260101" <= r[7] < "20260306")
    res["orig_2026_from_0306"] = sum(1 for r in orig if r[7] >= "20260306")
    # 제목 변형: '소각'이 들었는데 위 다섯 묶음에 안 든 것 (전 종류)
    seen = {r[0] for r in orig + corr + other_pre + sub} | {r[0] for r, _ in rcps}
    var = {}
    for r in rows:
        if r[0] in seen:
            continue
        k = "%s|%s" % (r[1], split_title(r[6])[1])
        var[k] = var.get(k, 0) + 1
    res["other_titles_with_retire"] = sorted(var.items(), key=lambda x: -x[1])[:40]
    # '소각' 낱말 없이 올 수 있는 옛 제목(이익소각 등)은 '소각'을 포함하므로 위에 다 든다. 띄어 쓴 '소 각' 확인:
    res["spaced_variants"] = con.execute("SELECT pblntf_ty, COUNT(*) FROM filing_index WHERE replace(report_nm,' ','') LIKE '%소각%' AND report_nm NOT LIKE '%소각%' GROUP BY 1").fetchall()
    # 같은 회사·같은 날 2건 이상
    dd = {}
    for r in orig:
        dd[(r[2], r[7])] = dd.get((r[2], r[7]), 0) + 1
    res["orig_same_corp_day_extra"] = sum(v - 1 for v in dd.values() if v > 1)
    # 같은 회사의 직전 소각 원공시와의 간격 (사건이 뭉치는 정도)
    bc = {}
    for r in orig:
        bc.setdefault(r[2], []).append(r[7])
    gaps = []
    for v in bc.values():
        v.sort()
        gaps += [(D(b) - D(a)).days for a, b in zip(v, v[1:])]
    res["orig_gap_to_prev_same_corp"] = {"n_pairs": len(gaps), "le_30d": sum(1 for g in gaps if g <= 30), "le_90d": sum(1 for g in gaps if g <= 90), "q": q(gaps)}
    res["orig_events_per_corp"] = q([len(v) for v in bc.values()])
    # rm '정' — '나중에 정정됨' 표시인가
    corr_by = {}
    for r in corr:
        corr_by.setdefault(r[2], []).append(r[7])
    rm_j = [r for r in orig if "정" in (r[8] or "")]
    rm_n = [r for r in orig if "정" not in (r[8] or "")]
    def later(r):
        return any(x >= r[7] for x in corr_by.get(r[2], []))
    res["rm"] = {"orig_rm_jeong": len(rm_j), "of_which_later_corr_in_index": sum(1 for r in rm_j if later(r)),
                 "orig_rm_none": len(rm_n), "of_which_later_corr_in_index": None,
                 "rm_none_but_later_corr": sum(1 for r in rm_n if later(r)),
                 "corr_rows_rm_jeong": sum(1 for r in corr if "정" in (r[8] or "")), "n_corr": len(corr),
                 "rm_values_orig": {}}
    for r in orig:
        k = (r[8] or "").strip(); res["rm"]["rm_values_orig"][k] = res["rm"]["rm_values_orig"].get(k, 0) + 1
    # 정정 간격
    o_by = {}
    for r in orig:
        o_by.setdefault(r[2], []).append(r[7])
    lags = []; noprior = 0
    for r in corr:
        prev = [x for x in o_by.get(r[2], []) if x <= r[7]]
        if prev:
            lags.append((D(r[7]) - D(max(prev))).days)
        else:
            noprior += 1
    res["corr_lag"] = q(lags); res["corr_without_prior_orig"] = noprior
    # ---- K41 겹침: 같은 회사·같은 날 B. 원공시 B 와 정정 B 를 가른다(K41 은 원공시 제목만).
    bmap = {}
    for cc, dt, t in con.execute("SELECT corp_code, rcept_dt, report_nm FROM filing_index WHERE pblntf_ty='B' AND (report_nm LIKE '%자기주식%' OR report_nm LIKE '%감자%')"):
        pre, b = split_title(t)
        bmap.setdefault((cc, dt), []).append((bool(pre), b))
    def tags(r, orig_only):
        s = set()
        for is_pre, b in bmap.get((r[2], r[7]), []):
            if orig_only and is_pre:
                continue
            if "자기주식취득결정" in b: s.add("buy")
            if "신탁계약체결" in b: s.add("trust_sign")
            if "신탁계약해지" in b: s.add("trust_end")
            if "자기주식처분" in b: s.add("dispose")
            if "감자결정" in b: s.add("capred")
        return s
    ov = {}
    for mode in (False, True):
        c = {"none": 0, "buy": 0, "trust_sign": 0, "trust_end": 0, "dispose": 0, "capred": 0, "win": 0, "win_k41type": 0, "win_any_k41_8": 0}
        for r in orig:
            s = tags(r, mode)
            if not s: c["none"] += 1
            for k in s: c[k] += 1
            if "20230601" <= r[7] <= "20261130":
                c["win"] += 1
                if s & {"buy", "trust_sign"}: c["win_k41type"] += 1
                if s: c["win_any_k41_8"] += 1          # 처분·해지·감자도 K41 의 8종에 든다
        ov["B_orig_only" if mode else "B_incl_corr"] = c
    res["k41_overlap"] = ov
    res["outside_window"] = sum(1 for r in orig if not ("20230601" <= r[7] <= "20261130"))
    # ±1 달력일 안의 K41 종류(같은 날이 아닌 것까지)
    near = 0
    for r in orig:
        if not ("20230601" <= r[7] <= "20261130"):
            continue
        d0 = D(r[7]); hit = False
        for k in range(-3, 4):
            dk = date.fromordinal(d0.toordinal() + k).strftime("%Y%m%d")
            for is_pre, b in bmap.get((r[2], dk), []):
                if not is_pre and ("자기주식취득결정" in b or "신탁계약체결" in b):
                    hit = True
        near += hit
    res["k41_win_within_3d_k41type_orig"] = near
    # B 쪽: 자기주식취득결정 제목 수·회사 수(선택 수집 어림 대조)
    bt = con.execute("SELECT report_nm, corp_code FROM filing_index WHERE pblntf_ty='B' AND replace(report_nm,' ','') LIKE '%자기주식취득결정%'").fetchall()
    res["B_buy_titles"] = len(bt); res["B_buy_corps"] = len({x[1] for x in bt})
    save("idx", res)
    print(json.dumps(res, ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- docs
def brief(files):
    rows = []
    for v in files.values():
        rows += kr_dart.html_to_rows(v)
    return rows


def stage_docs():
    con = ro()
    rows, orig, corr, other_pre, sub, rcps = load_sets(con)
    used_by_prober = {p.name[4:-5] for p in PRAW.glob("doc_*.json")}
    rng = random.Random(SEED)
    plan = []
    for y in ("2017", "2018", "2020", "2021", "2023", "2025"):
        pool = [r for r in orig if r[7][:4] == y and r[0] not in used_by_prober]
        ky = [r for r in pool if r[5] == "Y"]; kk = [r for r in pool if r[5] != "Y"]
        plan += [("orig", r) for r in rng.sample(ky, min(2, len(ky))) + rng.sample(kk, min(2, len(kk)))]
    # 같은 날 감자결정(B)이 붙은 건
    capset = {(cc, dt) for cc, dt, t in con.execute("SELECT corp_code, rcept_dt, report_nm FROM filing_index WHERE pblntf_ty='B' AND report_nm LIKE '%감자결정%'")}
    capl = [r for r in orig if (r[2], r[7]) in capset and r[0] not in used_by_prober]
    plan += [("capred_sameday", r) for r in rng.sample(capl, min(4, len(capl)))]
    # 정정 짝: 정정 + 그 회사의 직전 원공시
    o_by = {}
    for r in orig:
        o_by.setdefault(r[2], []).append(r)
    cpool = [r for r in corr if r[0] not in used_by_prober and r[5] != "N"]
    for r in rng.sample(cpool, 4):
        prev = [x for x in o_by.get(r[2], []) if x[7] <= r[7]]
        if prev:
            o = max(prev, key=lambda x: x[0])
            plan.append(("pair_orig", o)); plan.append(("pair_corr", r))
    spool = [r for r in sub if r[0] not in used_by_prober and not split_title(r[6])[0]]
    plan += [("sub", r) for r in rng.sample(spool, 3)]

    out = []; eye = []
    for grp, r in plan:
        rc = r[0]
        try:
            files = doc(rc)
        except kr_dart.BudgetError as e:
            print("예산 끝:", e); break
        if not files:
            out.append({"grp": grp, "rcept_no": rc, "corp": r[3], "cls": r[5], "rcept_dt": r[7], "no_doc": True}); continue
        p = PD.parse(files)
        n_any = p.get("n_ostk") or p.get("n_estk")
        core = {"n_any": bool(n_any), "tot_ostk": bool(p.get("tot_ostk")), "amount": bool(p.get("amount")), "board_dt": bool(p.get("board_dt")),
                "kind_known": p["kind"] != "unknown"}
        rr = brief(files)
        size = sum(len(v.encode("utf-8")) for v in files.values())
        lag = (date.fromisoformat(p["retire_dt"]) - D(r[7])).days if p.get("retire_dt") else None
        out.append({"grp": grp, "rcept_no": rc, "corp": r[3], "cls": r[5], "rcept_dt": r[7], "title": r[6].strip(), "core": core, "all_core": all(core.values()),
                    "bytes": size, "lag": lag, "board_ne_rcept": bool(p.get("board_dt")) and p["board_dt"].replace("-", "") != r[7],
                    **{k: p.get(k) for k in ("n_ostk", "n_estk", "tot_ostk", "tot_estk", "pct_ostk", "amount", "acq_bgn", "acq_end", "acq_mth", "retire_dt", "retire_dt_raw",
                                             "board_dt", "kind", "source", "flags", "corr_reason")},
                    "etc": (p.get("etc") or "")[:700]})
        eye.append("=" * 100)
        eye.append("%s %s %s %s %s | 파서: n_ostk=%s n_estk=%s tot=%s pct=%s amt=%s acq=%s~%s ret=%s board=%s kind=%s src=%s" % (
            grp, rc, r[3], r[5], r[7], p.get("n_ostk"), p.get("n_estk"), p.get("tot_ostk"), p.get("pct_ostk"), p.get("amount"),
            p.get("acq_bgn"), p.get("acq_end"), p.get("retire_dt"), p.get("board_dt"), p["kind"], p["source"]))
        for x in rr[:40]:
            eye.append("   | " + " ¦ ".join(c[:300] for c in x))
    EYE.write_text("\n".join(eye), encoding="utf-8")
    o = [x for x in out if x["grp"] == "orig" and not x.get("no_doc")]
    summ = {"n_plan": len(plan), "n_out": len(out), "n_no_doc": sum(1 for x in out if x.get("no_doc")),
            "orig_n": len(o), "orig_all_core": sum(x["all_core"] for x in o),
            "orig_core_each": {k: sum(x["core"][k] for x in o) for k in ("n_any", "tot_ostk", "amount", "board_dt", "kind_known")},
            "orig_kind": {}, "orig_source": {}, "orig_retire_dt_given": sum(1 for x in o if x["retire_dt"]),
            "orig_board_ne_rcept": sum(x["board_ne_rcept"] for x in o),
            "avg_bytes": round(sum(x["bytes"] for x in out if not x.get("no_doc")) / max(1, sum(1 for x in out if not x.get("no_doc"))))}
    for x in o:
        summ["orig_kind"][x["kind"]] = summ["orig_kind"].get(x["kind"], 0) + 1
        summ["orig_source"][x["source"]] = summ["orig_source"].get(x["source"], 0) + 1
    save("docs", {"summary": summ, "rows": out, "calls_used": kr_dart.used()})
    print(json.dumps(summ, ensure_ascii=False, indent=1))
    for x in out:
        if x.get("no_doc"):
            print(x["grp"], x["rcept_no"], x["corp"], "NO_DOC"); continue
        print("%-14s %s %s %-12s %s core=%s n=%s/%s tot=%s pct=%s amt=%s acq=%s ret=%s(%s) lag=%s kind=%s src=%s mth=%s" % (
            x["grp"], x["rcept_no"], x["cls"], x["corp"][:12], x["rcept_dt"], int(x["all_core"]), x["n_ostk"], x["n_estk"], x["tot_ostk"], x["pct_ostk"], x["amount"],
            x["acq_bgn"], x["retire_dt"], (x["retire_dt_raw"] or "")[:12], x["lag"], x["kind"], x["source"], (x["acq_mth"] or "")[:20]))
    print("used", kr_dart.used())


# ---------------------------------------------------------------- api
PROBER_CORPS = {"00126380", "00121932", "00580199", "00106641", "00164742", "00390365", "01029394"}


def stage_api():
    con = ro()
    res = {}
    # (가) 색인의 2016-02 I 건수가 list.json total_count 와 맞는가 (다른 달로 1회)
    js = capi("list", bgn_de="20170301", end_de="20170331", pblntf_ty="I", last_reprt_at="N", page_no=1, page_count=100)
    n_idx = con.execute("SELECT COUNT(*) FROM filing_index WHERE pblntf_ty='I' AND rcept_dt BETWEEN '20170301' AND '20170331'").fetchone()[0]
    res["list_201703_I"] = {"status": js.get("status"), "total_count": js.get("total_count"), "index_rows": n_idx,
                            "row_keys": sorted((js.get("list") or [{}])[0].keys())}
    # (나) tsstkAqDecsn 누락률 — 실측자와 다른 회사 6곳(B 제목이 5건 넘는 회사에서 무작위 + 지금 상장 아닌 회사 1곳)
    cand = con.execute("SELECT corp_code, MAX(corp_name), MAX(corp_cls), COUNT(*), MIN(rcept_dt) FROM filing_index WHERE pblntf_ty='B' AND "
                       "replace(report_nm,' ','') LIKE '%자기주식취득결정%' GROUP BY 1 HAVING COUNT(*)>=5").fetchall()
    cand = [c for c in cand if c[0] not in PROBER_CORPS]
    rng = random.Random(SEED + 7)
    early = [c for c in cand if c[4] < "20180101" and c[2] != "E"]
    ecls = [c for c in cand if c[2] == "E"]
    pick = rng.sample(early, 5) + rng.sample(ecls, min(1, len(ecls)))
    res["tsstk"] = []
    for cc, nm, cls, n, first in pick:
        try:
            js = capi("tsstkAqDecsn", corp_code=cc, bgn_de="20160101", end_de="20261227")
        except kr_dart.BudgetError as e:
            print("예산 끝:", e); break
        rows = js.get("list") or []
        idx = con.execute("SELECT rcept_no, report_nm, rcept_dt FROM filing_index WHERE corp_code=? AND pblntf_ty='B' AND replace(report_nm,' ','') LIKE '%자기주식취득결정%'", (cc,)).fetchall()
        api_rc = {r["rcept_no"] for r in rows}
        miss = [x for x in idx if x[0] not in api_rc]
        miss_orig = [x for x in miss if not x[1].strip().startswith("[")]
        res["tsstk"].append({"corp_code": cc, "name": nm, "cls": cls, "status": js.get("status"), "api_rows": len(rows), "index_titles": len(idx),
                             "index_orig": sum(1 for x in idx if not x[1].strip().startswith("[")),
                             "missing": len(miss), "missing_orig": len(miss_orig), "missing_list": [[x[0], x[1].strip()[:40]] for x in miss][:8],
                             "api_not_in_index": sorted(api_rc - {x[0] for x in idx})[:5],
                             "years": sorted({r["rcept_no"][:4] for r in rows}),
                             "has_aq_pp": bool(rows) and "aq_pp" in rows[0], "n_retire_pp": sum(1 for r in rows if "소각" in (r.get("aq_pp") or "")),
                             "aq_pp_sample": [r.get("aq_pp") for r in rows[:4]]})
    t = res["tsstk"]
    res["tsstk_total"] = {"index_titles": sum(x["index_titles"] for x in t), "missing": sum(x["missing"] for x in t),
                          "index_orig": sum(x["index_orig"] for x in t), "missing_orig": sum(x["missing_orig"] for x in t)}
    save("api", {**res, "calls_used": kr_dart.used()})
    print(json.dumps(res, ensure_ascii=False, indent=1))
    print("used", kr_dart.used())


if __name__ == "__main__":
    st = sys.argv[1] if len(sys.argv) > 1 else "idx"
    {"idx": stage_idx, "docs": stage_docs, "api": stage_api}[st]()
