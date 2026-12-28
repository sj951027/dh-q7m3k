# -*- coding: utf-8 -*-
"""collect_main_check.py — 본 수집 원문의 무결성·파싱 점검 (호출 0 · 수익률·주가 없음 · 시세 DB 안 엶 · 2026-12-28)

  python -X utf8 collect_main_check.py            # raw_main.db + 12/27 원문 → main_parsed.db(git 제외) + out_collect_main.json
읽기 전용: raw_main.db · kr_events_pilot.db · pilot_trust.db. 쓰는 것: main_parsed.db(매번 새로) · out_collect_main.json.
"""
import hashlib
import io
import json
import re
import sqlite3
import sys
import time
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
OUT = HERE / "out_collect_main.json"
PARSED = HERE / "main_parsed.db"
RENEW = re.compile(r"연장|재계약|갱신|재체결|만기|만료|최초\s*(?:설정|체결|계약)")


def ro(name):
    return sqlite3.connect("file:%s?mode=ro" % (HERE / name).as_posix(), uri=True, timeout=60)


def unzip(b):
    out = {}
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        for n in z.namelist():
            raw = z.read(n)
            for e in ("utf-8", "cp949"):
                try:
                    out[n] = raw.decode(e)
                    break
                except UnicodeDecodeError:
                    continue
            else:
                out[n] = raw.decode("utf-8", "replace")
    return out


def old_doc(rno):
    for d in ("trust", "check_trust", "probe_buyback_struct", "verify_buyback_struct", "supply", "verify_supply"):
        for nm in ("doc_%s.json" % rno, "%s.json" % rno):
            p = HERE / "raw" / d / nm
            if p.exists() and p.stat().st_size > 200:
                return json.loads(p.read_text(encoding="utf-8"))
    return None


def plain(files):
    import html
    t = " ".join(files.values())
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)))


def work(job):
    ax, rno, blob, sha = job
    if blob is not None:
        if hashlib.sha256(blob).hexdigest() != sha:
            return ax, rno, {"bad": "sha"}
        files = unzip(blob)
    else:
        files = old_doc(rno)
        if not files:
            return ax, rno, {"bad": "no_doc"}
    if ax == "supply":
        import probe_supply as ps
        o = ps.parse_supply(max(files.values(), key=len))
        o["core3"] = ps.core_ok(o)
        o["nfiles"] = len(files)
        o["pct_ok"] = None
        if o["core3"] and o["recent_sales"]:
            c = o["amount"] / o["recent_sales"] * 100
            o["pct_ok"] = abs(c - o["pct"]) <= max(0.15, 0.03 * abs(o["pct"]))
        return ax, rno, o
    import pilot_trust_build as tb
    v, miss, nrow = tb.parse_doc(files)
    o = {k: (x.isoformat() if hasattr(x, "isoformat") else x) for k, x in v.items() if k != "before_dates"}
    o["miss"] = miss
    o["nrow"] = nrow
    p = plain(files)
    i = p.rfind("귀중")
    body = p[i:] if i >= 0 else p
    o["renew"] = [body[max(0, m.start() - 60):m.end() + 60] for m in RENEW.finditer(body)][:6]
    return ax, rno, o


def main():
    t0 = time.time()
    import collect_main as cm
    T = cm.targets()
    st = ro("raw_main.db")
    got = {r[0]: r[1:] for r in st.execute("SELECT rcept_no, axis, status, zip, zip_sha256 FROM doc")}
    have = cm.have_docs()
    res = {"made_from": {"doc_rows": len(got), "status": Counter("%s/%s" % (v[0], v[1]) for v in got.values()),
                         "try_log": st.execute("SELECT status, COUNT(*) FROM try_log GROUP BY 1").fetchall(),
                         "runs": st.execute("SELECT * FROM run").fetchall()}}
    jobs, cover = [], {}
    for ax, lst in T.items():
        n_new = n_old = 0
        for r in lst:
            if r in got:
                if got[r][1] == "000":
                    jobs.append((ax, r, got[r][2], got[r][3])); n_new += 1
            elif r in have:
                jobs.append((ax, r, None, None)); n_old += 1
        cover[ax] = {"target": len(lst), "new": n_new, "old": n_old, "nodoc": sum(1 for r in lst if r in got and got[r][1] != "000"),
                     "left": sum(1 for r in lst if r not in got and r not in have)}
    res["cover"] = cover
    alltg = {r for l in T.values() for r in l}
    res["rows_not_in_targets"] = sum(1 for r in got if r not in alltg)
    with ProcessPoolExecutor(6) as ex:
        done = list(ex.map(work, jobs, chunksize=100))
    if PARSED.exists():
        PARSED.unlink()
    pc = sqlite3.connect(PARSED)
    pc.execute("CREATE TABLE parsed(rcept_no TEXT PRIMARY KEY, axis TEXT, js TEXT)")
    pc.executemany("INSERT INTO parsed VALUES(?,?,?)", [(r, a, json.dumps(o, ensure_ascii=False)) for a, r, o in done])
    pc.commit(); pc.close()
    res["bad"] = Counter("%s/%s" % (a, o["bad"]) for a, r, o in done if "bad" in o)

    idx = ro("kr_events_pilot.db")
    dt = dict(idx.execute("SELECT rcept_no, rcept_dt FROM filing_index WHERE report_nm LIKE '%공급계약%'"))
    cls = dict(idx.execute("SELECT rcept_no, rm FROM filing_index WHERE report_nm LIKE '%공급계약%'"))
    sup = [(r, o) for a, r, o in done if a == "supply" and "bad" not in o]
    yr = defaultdict(Counter)
    for r, o in sup:
        y = dt[r][:4]
        c = yr[y]
        c["n"] += 1; c["core3"] += o["core3"]; c["pct_ok"] += bool(o["pct_ok"]); c["withheld"] += bool(o["withheld"])
        c["amount"] += o["amount"] is not None; c["contract_date"] += o["contract_date"] is not None
    for r in T["supply"]:
        yr[dt[r][:4]]["target"] += 1
    res["supply_by_year"] = {y: dict(yr[y]) for y in sorted(yr)}
    res["supply_core3_fail"] = [r for r, o in sup if not o["core3"]][:40]
    res["supply_core3_fail_n"] = sum(1 for r, o in sup if not o["core3"])
    res["supply_pct_bad"] = [r for r, o in sup if o["core3"] and o["pct_ok"] is False][:40]
    res["supply_pct_bad_n"] = sum(1 for r, o in sup if o["core3"] and o["pct_ok"] is False)
    res["supply_is_corr_n"] = sum(1 for r, o in sup if o["is_corr"])
    res["supply_mkt"] = Counter("유" if "유" in cls[r] else "코" if "코" in cls[r] else "넥" if "넥" in cls[r] else "?" for r, o in sup)

    pt = ro("pilot_trust.db")
    clean = {r[0] for r in pt.execute("SELECT root_rcept_no FROM event WHERE rule_ver='trust_v1' AND excl_reason=''")}
    strict = {r[0] for r in pt.execute("SELECT root_rcept_no FROM event WHERE rule_ver='trust_v1_strict' AND excl_reason=''")}
    tr = [(r, o) for a, r, o in done if a == "trust_a" and "bad" not in o]
    res["trust"] = {"clean": len(clean), "strict": len(strict), "roots_with_doc": len(tr),
                    "clean_with_doc": sum(r in clean for r, o in tr),
                    "miss_fields": Counter(m for r, o in tr for m in o["miss"]),
                    "renew_word_clean": sum(1 for r, o in tr if r in clean and o["renew"])}
    facts = defaultdict(dict)
    for r, f, v, s in pt.execute("SELECT rcept_no, field, COALESCE(val_num, val_text), src FROM filing_fact WHERE field IN ('ctr_prc','ctr_pd_bgd','ctr_pd_edd')"):
        facts[r].setdefault(f, {})[s] = v
    cmpc = Counter(); diff = []
    for r, o in tr:
        for f in ("ctr_prc", "ctr_pd_bgd", "ctr_pd_edd"):
            a, b = o.get(f), facts.get(r, {}).get(f, {})
            if "api_latest" in b and r in got:
                x = b["api_latest"]
                same = (abs(float(x) - a) < 0.5) if f == "ctr_prc" and a is not None else re.sub(r"\D", "", str(x)) == re.sub(r"\D", "", str(a))
                cmpc["%s/%s" % (f, "same" if same else "diff")] += 1
                if not same:
                    diff.append([r, f, x, a])
    res["trust"]["doc_vs_api"] = cmpc
    res["trust"]["doc_vs_api_diff"] = diff[:40]
    tb = [(r, o) for a, r, o in done if a == "trust_b" and "bad" not in o]
    res["trust_b"] = {"n": len(tb), "miss_fields": Counter(m for r, o in tb for m in o["miss"]),
                      "amount_and_end": sum(1 for r, o in tb if "ctr_prc" in o and "ctr_pd_edd" in o)}
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items()}, ensure_ascii=False, default=str)[:7000])
    print("%.0f초" % (time.time() - t0))


if __name__ == "__main__":
    main()
