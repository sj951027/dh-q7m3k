# -*- coding: utf-8 -*-
"""q3_parse.py — 고정된 파서·규칙 그대로 신탁·소각·공급계약을 다시 읽고 00_CRITERIA.md 의 깃발을 센다(표본·규칙을 바꾸지 않음)."""
import json, re
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date
import qc_lib as L
def D(s):
    try: return date.fromisoformat(s) if "-" in s else date(int(s[:4]), int(s[4:6]), int(s[6:8]))
    except Exception: return None
def gap(a, b): return (a - b).days if a and b else None
def retire_one(rc):
    import pilot_retire as pr
    f = pr.load_doc(rc)
    if not f: return rc, None
    o = pr.parse(f); o["fffd"] = "".join(f.values()).count("\ufffd"); return rc, o
def main():
    import collect_main_check as cc, trust_renew_rule as tr, collect_main as cm
    fz = json.loads((L.KR / "out_prereg_freeze.json").read_text(encoding="utf-8")); out = {}
    P = defaultdict(dict)
    for r, a, j in L.sqlite3.connect("file:%s?mode=ro" % (L.QC / "qc_parsed.db").as_posix(), uri=True).execute("SELECT * FROM parsed"): P[a][r] = json.loads(j)
    # ── 신탁
    c = L.ro("pilot_trust.db"); ev = {r[0]: r[1:] for r in c.execute("SELECT root_rcept_no,event_dt,excl_reason,subject_corp_code FROM event WHERE rule_ver='trust_v1'")}
    fact = defaultdict(dict)
    for r, f, s, n, t in c.execute("SELECT rcept_no,field,src,val_num,val_text FROM filing_fact"): fact[r].setdefault(f, {})[s] = n if n is not None else t
    raw = L.ro("raw_main.db"); hit = set(); nodoc = []; ff = {}
    for r in ev:
        z = raw.execute("SELECT zip FROM doc WHERE rcept_no=? AND status='000'", (r,)).fetchone(); f = cc.unzip(z[0]) if z else cc.old_doc(r)
        if not f: nodoc.append(r); continue
        ff[r] = "".join(f.values()).count("\ufffd")
        if tr.is_renewal(tr.text(f)): hit.add(r)
    win = sorted(r for r, v in ev.items() if v[1] == "" and v[0] <= "2023-05-31"); ro_ = [r for r in win if r in hit]; main_ = sorted(set(win) - hit)
    S = set(fz["trust"]["main_list"]); assert set(main_) == S, "신탁 확정 표본이 다르다"
    import hashlib
    sha = lambda l: hashlib.sha256("\n".join(sorted(l)).encode()).hexdigest()
    def tflag(r, o):
        F = []; dt = D(ev[r][0]); a = o.get("ctr_prc"); b, e, bd = (D(o.get(k) or "") for k in ("ctr_pd_bgd", "ctr_pd_edd", "bddd"))
        F += ["T1:" + m for m in o["miss"]]
        if a is not None and (a < 1e8 or a > 5e11): F.append("T2")
        if o.get("amt_unit_odd"): F.append("T3")
        if b and e and (e <= b or (e - b).days < 80 or (e - b).days > 1830): F.append("T4")
        if b and abs(gap(b, dt)) > 30: F.append("T5")
        if bd and (bd > dt or (dt - bd).days > 7): F.append("T6")
        if (o.get("aq_wtn_div_ostk_rt") or 0) > 30: F.append("T7")
        for k in ("ctr_prc", "ctr_pd_bgd", "ctr_pd_edd", "bddd"):
            for s, v in fact[r].get(k, {}).items():
                same = abs(float(v) - o[k]) < .5 if k == "ctr_prc" and k in o else str(v) == str(o.get(k))
                if not same: F.append("T8:%s/%s" % (k, s))
        if ff.get(r): F.append("X1")
        return F
    TF = {r: tflag(r, P["trust_a"][r]) for r in ev}
    am = sorted(P["trust_a"][r]["ctr_prc"] for r in main_)
    q = lambda v: [v[int(len(v) * p)] for p in (0, .01, .1, .25, .5, .75, .9, .99)] + [v[-1]]
    grp = defaultdict(list)
    for r, v in ev.items():
        if v[1] in ("", "same_day_dup"): grp[(v[2], v[0])].append(r)
    out["trust"] = {"roots": len(ev), "nodoc": nodoc, "window": len(win), "renewal": len(ro_), "sha_renewal": sha(ro_), "main": len(main_), "sha_main": sha(main_),
        "sha_ok": [sha(ro_) == fz["trust"]["sha256_out"], sha(main_) == fz["trust"]["sha256_main"]], "flags_roots": Counter(x for r in ev for x in TF[r]), "flags_main": Counter(x for r in main_ for x in TF[r]),
        "flag_rows_main": sum(bool(TF[r]) for r in main_), "amount_q": q(am), "fact_pairs_main": sum(len(fact[r].get(k, {})) for r in main_ for k in ("ctr_prc", "ctr_pd_bgd", "ctr_pd_edd", "bddd")),
        "same_day_main": {r: [[x, P["trust_a"][x]["ctr_prc"]] for x in grp[(ev[r][2], ev[r][0])]] for r in main_ if len(grp[(ev[r][2], ev[r][0])]) > 1},
        "period_days": Counter(round(gap(D(P["trust_a"][r]["ctr_pd_edd"]), D(P["trust_a"][r]["ctr_pd_bgd"])) / 30.4) for r in main_ if P["trust_a"][r].get("ctr_pd_edd") and P["trust_a"][r].get("ctr_pd_bgd")).most_common(8),
        "list": {r: [TF[r], {k: P["trust_a"][r].get(k) for k in ("ctr_prc", "ctr_pd_bgd", "ctr_pd_edd", "bddd", "aq_wtn_div_ostk_rt")}, ev[r][0]] for r in main_ if TF[r]}}
    # ── 소각
    c = L.ro("pilot_retire.db"); evr = {r[0]: r[1:] for r in c.execute("SELECT root_rcept_no,event_dt,excl_reason FROM event WHERE rule_ver='retire_r1'")}
    allr = [r[0] for r in c.execute("SELECT rcept_no FROM filing")]; rf = defaultdict(dict)
    for r, f, n, t in c.execute("SELECT rcept_no,field,val_num,val_text FROM filing_fact WHERE src='doc'"): rf[r][f] = n if n is not None else t
    with ProcessPoolExecutor(6) as ex: R = dict(ex.map(retire_one, allr, chunksize=60))
    kinds = Counter((o or {"kind": "no_doc"})["kind"] for o in R.values())
    def rflag(r, o):
        F = ["R1:" + k for k in ("n_ostk", "tot_ostk", "amount", "board_dt", "retire_dt") if o.get(k) in (None, "")]; dt = D(evr[r][0]); n, t, a = o.get("n_ostk"), o.get("tot_ostk"), o.get("amount")
        if n and t and (n >= t or n / t > .1): F.append("R2")
        if n and a is not None and not 100 <= a / n <= 2e6: F.append("R3")
        bd, rd = D(o.get("board_dt") or ""), D(o.get("retire_dt") or "")
        if bd and (bd > dt or (dt - bd).days > 7): F.append("R4")
        if rd and rd < dt: F.append("R5")
        for k in set(rf[r]) | {x for x in o if x in {f[0] for f in __import__("pilot_retire").FIELDS}}:
            v, w = o.get(k), rf[r].get(k)
            if v in (None, "") and w in (None, ""): continue
            if not (abs(float(v) - float(w)) < 1e-9 if isinstance(w, float) and v is not None else str(v) == str(w)): F.append("R6:" + k)
        if o["fffd"] or not o["n_rows"]: F.append("X1")
        return F
    RF = {r: rflag(r, R[r]) for r in evr if R.get(r)}
    M = fz["retire"]["main_list"]; body = [r for r, v in evr.items() if v[1] == "" and v[0] <= "2025-12-31"]
    out["retire"] = {"docs": len(allr), "nodoc": [r for r in allr if not R.get(r)], "kinds_all": kinds, "excl": Counter(v[1] for v in evr.values()), "clean": sum(v[1] == "" for v in evr.values()), "body": len(body), "main": len(M),
        "sha_ok": sha(M) == fz["retire"]["sha256_main"], "main_all_clean": all(evr[r][1] == "" for r in M), "main_kind": Counter(R[r]["kind"] for r in M), "main_source": Counter(R[r]["source"] for r in M),
        "pct_ge_floor": all(R[r]["pct_ostk"] >= .1 for r in M), "pct_q": q(sorted(R[r]["pct_ostk"] for r in M)), "flags_body": Counter(x for r in body for x in RF[r]), "flags_main": Counter(x for r in M for x in RF[r]), "flag_rows_main": sum(bool(RF[r]) for r in M),
        "below_floor_body": [[r, R[r]["pct_ostk"]] for r in body if R[r]["pct_ostk"] < .1],
        "list": {r: [RF[r], {k: R[r].get(k) for k in ("n_ostk", "tot_ostk", "pct_ostk", "par", "amount", "board_dt", "retire_dt_raw", "kind", "source")}, evr[r][0]] for r in M if RF[r]}}
    # ── 공급계약
    idx = {r[0]: r[1:] for r in L.ro("kr_events_pilot.db").execute("SELECT rcept_no,rcept_dt,report_nm,rm,corp_name FROM filing_index WHERE report_nm LIKE '%공급계약%'")}
    U = P["supply"]; xq = {r: 1 for r, f in json.loads((L.QC / "out_q2_store.json").read_text(encoding="utf-8")).get("fffd", [])}
    def sflag(r, o):
        F = []; dt = D(idx[r][0]); a, s, p = o["amount"], o["recent_sales"], o["pct"]
        m = [k for k in ("amount", "recent_sales", "pct") if o[k] is None]
        if m: F.append("S1:%s:%s" % ("+".join(m), "유보" if o["withheld"] else "유보아님"))
        if o["pct_ok"] is False: F.append("S2")
        if o["core3"] and o["pct_ok"] is None: F.append("S2:매출0")
        if (a is not None and a <= 0) or (s is not None and s <= 0) or (p is not None and (p <= 0 or p > 1000)): F.append("S3")
        b, e = o["start"], o["end"]; bd, ed = D(b or ""), D(e or "")
        if bd and ed and ed < bd: F.append("S4:끝<시작")
        if (b and not bd) or (e and not ed): F.append("S4:날짜아님")
        if b is None or e is None: F.append("S4:칸없음")
        cd = D(o["contract_date"] or "")
        if cd is None: F.append("S5:없음")
        elif cd > dt: F.append("S5:접수뒤")
        elif (dt - cd).days > 30: F.append("S5:30일넘게앞")
        if r in xq: F.append("X1")
        return F
    SF = {r: sflag(r, o) for r, o in U.items()}
    yr = defaultdict(Counter)
    for r, f in SF.items():
        y = idx[r][0][:4]; yr[y]["n"] += 1
        for x in {z.split(":")[0] + (":" + z.split(":")[-1] if z.startswith("S1") else "") for z in f}: yr[y][x] += 1
    ex = defaultdict(list)
    for r in sorted(SF):
        for x in SF[r]:
            ex[x].append([r, idx[r][3], {k: U[r][k] for k in ("amount", "recent_sales", "pct", "start", "end", "contract_date", "withheld", "form")}, idx[r][0]])
    cor = Counter((idx[r][3], idx[r][0]) for r in U)
    out["supply"] = {"n": len(U), "flags": Counter(x for f in SF.values() for x in f), "by_year": {y: dict(yr[y]) for y in sorted(yr)}, "form": Counter(o["form"] for o in U.values()), "nfiles": Counter(o["nfiles"] for o in U.values()),
        "is_corr": sum(o["is_corr"] for o in U.values()), "same_corp_day_rows": sum(v for v in cor.values() if v > 1), "konex": sum("넥" in (idx[r][2] or "") for r in U),
        "dup_same_values": sum(v - 1 for v in Counter((idx[r][3], U[r]["contract_date"], U[r]["amount"], U[r]["contract_name"]) for r in U if U[r]["amount"]).values() if v > 1), "examples": {k: v[:60] for k, v in ex.items()}}
    (L.QC / "out_q3_parse.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    for a in out: print(a, json.dumps({k: v for k, v in out[a].items() if k not in ("list", "examples", "same_day_main")}, ensure_ascii=False, default=str), "\n")
if __name__ == "__main__": main()
