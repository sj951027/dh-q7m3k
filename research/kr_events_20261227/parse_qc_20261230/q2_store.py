# -*- coding: utf-8 -*-
"""q2_store.py — raw_main.db 손상·중복·대조(파서와 무관)."""
import hashlib, io, json, re, zipfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import qc_lib as L
def one(j):
    r, blob, sha, n = j; f = []
    if hashlib.sha256(blob).hexdigest() != sha: f.append("sha")
    if len(blob) != n: f.append("len")
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            if z.testzip(): f.append("crc")
            names = z.namelist()
            if not names: f.append("empty")
            if not all(r in x for x in names): f.append("name:" + ",".join(names)[:60])
            nf = len(names); raw = b"".join(z.read(x) for x in names)
    except Exception as e: return r, f + ["zip:" + type(e).__name__], 0, 0, ""
    enc = "utf-8"
    try: t = raw.decode("utf-8")
    except UnicodeDecodeError:
        try: t = raw.decode("cp949"); enc = "cp949"
        except UnicodeDecodeError: t = raw.decode("utf-8", "replace"); enc = "broken"
    if "\ufffd" in t: f.append("fffd:%d" % t.count("\ufffd"))
    if not re.search(r"<TR", t, re.I): f.append("no_rows")
    return r, f, nf, len(raw), enc + "|" + hashlib.sha256(re.sub(r"\s+", "", t).encode("utf-8", "replace")).hexdigest()
def main():
    c = L.ro("raw_main.db"); o = {}; o["no_zip"] = c.execute("SELECT rcept_no,axis,status,zip_bytes,fetched_at FROM doc WHERE zip IS NULL").fetchall()
    o["integrity"] = c.execute("PRAGMA integrity_check").fetchall(); o["quick_n"] = c.execute("SELECT count(*), count(DISTINCT rcept_no) FROM doc").fetchone()
    o["axis_status"] = c.execute("SELECT axis,status,count(*) FROM doc GROUP BY 1,2").fetchall()
    o["by_run"] = c.execute("SELECT run_id,axis,count(*),min(fetched_at),max(fetched_at) FROM doc GROUP BY 1,2").fetchall()
    o["runs"] = c.execute("SELECT * FROM run").fetchall(); o["try_log"] = c.execute("SELECT count(*) FROM try_log").fetchone()[0]
    rows = c.execute("SELECT rcept_no, zip, zip_sha256, zip_bytes FROM doc WHERE zip IS NOT NULL").fetchall()
    ax = dict(c.execute("SELECT rcept_no, axis FROM doc"))
    with ProcessPoolExecutor(6) as ex: R = list(ex.map(one, rows, chunksize=200))
    o["flags"] = Counter(re.split(":", x)[0] for r, f, *_ in R for x in f); o["flag_list"] = [[r, ax[r], f] for r, f, *_ in R if f][:80]
    o["fffd"] = [[r, f] for r, f, *_ in R if any(x.startswith("fffd") for x in f)]
    o["nfiles"] = Counter(n for _, _, n, _, _ in R); o["enc"] = Counter(h.split("|")[0] for *_, h in R)
    same = defaultdict(list)
    for r, f, n, b, h in R: same[h.split("|")[-1]].append(r)
    dup = [v for v in same.values() if len(v) > 1]
    o["same_text_groups"] = len(dup); o["same_text_rows"] = sum(map(len, dup)); o["same_text_ex"] = dup[:40]
    z = Counter(s for _, _, s, _ in rows); o["same_zip"] = sum(1 for v in z.values() if v > 1)
    import collect_main as cm
    T = cm.targets(); tg = {r for v in T.values() for r in v}; have = cm.have_docs()
    o["target"] = {k: len(v) for k, v in T.items()}; o["target_dup_across"] = sum(map(len, T.values())) - len(tg)
    o["missing"] = sorted(r for r in tg if r not in ax and r not in have); o["extra"] = [[r, ax[r]] for r in sorted(ax) if r not in tg]; o["both_old_and_new"] = sum(r in have for r in ax)
    calls = Counter(); bad = Counter(); rn = Counter()
    for line in open(L.KR / "calls.log", encoding="utf-8"):
        p = line.rstrip("\n").split("\t")
        if len(p) >= 5 and p[1] == "main_20261228":
            calls[p[0][:10]] += 1; bad[p[4]] += 1; rn[re.search(r"\d{14}", p[3]).group()] += 1
    o["calls"] = {"by_day": calls, "status": bad, "same_rcept_twice": sum(v > 1 for v in rn.values()), "log_not_db": len(set(rn) - set(ax)), "db_not_log": len(set(ax) - set(rn))}
    (L.QC / "out_q2_store.json").write_text(json.dumps(o, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(o, ensure_ascii=False)[:6000])
if __name__ == "__main__": main()
