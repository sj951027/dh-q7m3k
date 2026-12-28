# -*- coding: utf-8 -*-
"""atlas_lib.py — Event Atlas 공용 도구 (2026-12-28)

제목 색인(kr_events_pilot.db · filing_index · 909,317행 · 종류 B/I/D)을 '규칙 파일'로 분류해 같은 방식으로 센다.
지키는 것: DART 호출 0건(kr_dart 를 import 하지 않는다) · 시세 DB 를 열지 않는다 · 색인 DB 는 읽기 전용(mode=ro).
빠르게 하려고 쪼갠 제목을 로컬 사본 atlas_cache.db(git 제외 · 색인에서 다시 만들 수 있다)에 둔다: `build-cache` 한 번.

제목 쪼개기(모든 규칙이 같은 것을 쓴다):
  raw "[기재정정]주요사항보고서(유상증자결정)"  →  heads=['기재정정'] · body='유상증자결정'
  raw "단일판매ㆍ공급계약체결(자율공시)"          →  heads=[] · body='단일판매공급계약체결' · auto=1
  - 공백과 가운뎃점류(ㆍ · ・ ‧ •)는 모두 지운다 → 규칙의 정규식에 가운뎃점·공백을 쓰지 않는다.
  - 맨 끝의 (자율공시)·(자회사의주요경영사항)·(종속회사의주요경영사항)은 body 에서 뗀다. 중간에 있는 것은 body 에 남는다.
    sub(자회사 줄)·auto(자율공시) 깃발은 제목 어디에 있든 1.
  - '주요사항보고서(XXX)' 는 XXX 로 벗긴다.

규칙 파일(JSON · atlas/rules_<group>.json):
  {"group": "g06_supply_cancel", "label": "단일판매·공급계약 해지",
   "subtypes": [{"key": "cancel", "label": "해지 원공시", "role": "core",   # core=사건 본체 · related=이웃·후속 · noise=섞이면 안 되는 것
                 "ty": ["I"], "include": ["^단일판매공급계약해지"], "exclude": []}]}
  include/exclude 는 body 에 re.search 로 건다. 한 행이 같은 그룹의 여러 subtype 에 걸리면 **앞의 것이 이긴다**.

머리표(heads)와 hk: orig=머리표 없음 · attach_add=[첨부추가]만 · amend=[기재정정]/[첨부정정] 포함 · other=[연장결정] 등.
  n_orig = orig + attach_add · 정정 비율 = amend ÷ n_orig.
  '깨끗한 원공시' = n_orig 에서 자회사 줄과 코넥스(그때 시장 N)를 뺀 것. (회사,날) = 그 가운데 서로 다른 (corp_code, 접수일) 수.
  주의: 머리표·rm·corp_cls·이름은 색인을 받은 날(2026-12-27)의 값이다 — 사건 조건으로 쓰지 않는다.
  그때 시장(mkt): 거래소공시(I)는 자기 rm 의 유/코/넥, B·D 는 같은 회사의 가장 가까운 앞 I 공시(없으면 뒤) · 못 찾으면 '?'.

사용(이 폴더에서):
  python -X utf8 atlas_lib.py build-cache                                       # 사본 만들기(한 번 · 약 1분)
  python -X utf8 atlas_lib.py search "<정규식>" [--ty I,B,D] [--top 80]         # body 사전에서 찾기(변형 발견용)
  python -X utf8 atlas_lib.py eval atlas/rules_<group>.json [--json out.json]    # 표준 집계
  python -X utf8 atlas_lib.py sample atlas/rules_<group>.json <subtype|*> [--n 40] [--seed 1] [--orig]
  python -X utf8 atlas_lib.py residual atlas/rules_<group>.json "<낱말 정규식>"   # 규칙에 안 걸렸는데 낱말이 든 body
파이썬에서: import atlas_lib as A → A.bodies() · A.load_rules(p) · A.classify(g) · A.fetch(bids) · A.stats(rows)
"""
import argparse, bisect, json, os, random, re, sqlite3, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "kr_events_pilot.db")
CACHE = os.path.join(HERE, "atlas_cache.db")
YEARS = [str(y) for y in range(2016, 2027)]
_TAILS = [("auto", re.compile(r"\(자율공시\)$")), ("sub", re.compile(r"\((자회사의주요경영사항|종속회사의주요경영사항)\)$"))]
_WRAP = re.compile(r"^주요사항보고서\((.*)\)$")
_SUB_ANY = re.compile(r"\((자회사의주요경영사항|종속회사의주요경영사항)")
_AUTO_ANY = re.compile(r"\(자율공시")
AMEND_HEADS = ("기재정정", "첨부정정")
COLS = ["rno", "ty", "cc", "name", "cls", "nm", "dt", "rm", "heads", "hk", "sub", "auto", "mkt", "bid"]


def ro(p):
    return sqlite3.connect("file:%s?mode=ro" % p.replace("\\", "/"), uri=True)


def squash(s):
    return re.sub(r"[\s\u00b7\u318d\u30fb\u2027\u2022]+", "", s or "")


def _strip_tails(n):
    again = True
    while again:
        again = False
        for _, pat in _TAILS:
            m = pat.search(n)
            if m:
                n = n[:m.start()]
                again = True
    return n


def split_title(nm):
    """제목 → (heads 목록, body, sub 0/1, auto 0/1)."""
    n = squash(nm)
    heads = []
    while n.startswith("["):
        j = n.find("]")
        if j < 0:
            break
        heads.append(n[1:j])
        n = n[j + 1:]
    sub = 1 if _SUB_ANY.search(n) else 0
    auto = 1 if _AUTO_ANY.search(n) else 0
    n = _strip_tails(n)
    m = _WRAP.match(n)
    if m:
        n = _strip_tails(m.group(1))
    return heads, n, sub, auto


def head_kind(heads):
    if not heads:
        return "orig"
    if any(h in AMEND_HEADS for h in heads):
        return "amend"
    if all(h == "첨부추가" for h in heads):
        return "attach_add"
    return "other"


def build_cache():
    if os.path.exists(CACHE):
        os.remove(CACHE)
    src = ro(DB)
    raw = src.execute("SELECT rcept_no,pblntf_ty,corp_code,corp_name,corp_cls,report_nm,rcept_dt,rm FROM filing_index").fetchall()
    src.close()
    MK = {"유": "Y", "코": "K", "넥": "N"}
    tl = defaultdict(list)
    for rno, ty, cc, name, cls, nm, dt, rm in raw:
        if ty == "I":
            mm = [k for k in "유코넥" if k in (rm or "")]
            if len(mm) == 1:
                tl[cc].append((dt, rno, MK[mm[0]]))
    for cc in tl:
        tl[cc].sort()
    bid_of, out = {}, []
    for rno, ty, cc, name, cls, nm, dt, rm in raw:
        heads, body, sub, auto = split_title(nm)
        key = (ty, body)
        if key not in bid_of:
            bid_of[key] = len(bid_of) + 1
        rm = rm or ""
        mm = [k for k in "유코넥" if k in rm]
        if ty == "I" and len(mm) == 1:
            mkt = MK[mm[0]]
        else:
            lst = tl.get(cc) or []
            if lst:
                i = bisect.bisect_right(lst, (dt, rno, "~"))
                mkt = lst[i - 1][2] if i > 0 else lst[0][2]
            else:
                mkt = "?"
        out.append((rno, ty, cc, name or "", cls or "", nm, dt, rm, "+".join(heads), head_kind(heads), sub, auto, mkt, bid_of[key]))
    con = sqlite3.connect(CACHE)
    con.executescript("""
      CREATE TABLE t(rno TEXT PRIMARY KEY, ty TEXT, cc TEXT, name TEXT, cls TEXT, nm TEXT, dt TEXT, rm TEXT, heads TEXT, hk TEXT,
                     sub INTEGER, auto INTEGER, mkt TEXT, bid INTEGER);
      CREATE TABLE body(bid INTEGER PRIMARY KEY, ty TEXT, body TEXT, n INTEGER, corps INTEGER, y0 TEXT, y1 TEXT);
    """)
    con.executemany("INSERT INTO t VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", out)
    con.execute("CREATE INDEX ix_t_bid ON t(bid)")
    con.execute("CREATE INDEX ix_t_cc ON t(cc, dt)")
    agg = {b: (n, c, y0, y1) for b, n, c, y0, y1 in con.execute(
        "SELECT bid, COUNT(*), COUNT(DISTINCT cc), MIN(substr(dt,1,4)), MAX(substr(dt,1,4)) FROM t GROUP BY bid")}
    con.executemany("INSERT INTO body VALUES(?,?,?,?,?,?,?)", [(b, ty, body) + agg[b] for (ty, body), b in bid_of.items()])
    con.commit()
    print("사본 완성: 행 %d · 몸통 %d종 → %s" % (len(out), len(bid_of), CACHE))
    con.close()


_CON = None


def con():
    global _CON
    if _CON is None:
        if not os.path.exists(CACHE):
            raise SystemExit("atlas_cache.db 가 없다 — 먼저: python -X utf8 atlas_lib.py build-cache")
        _CON = ro(CACHE)
    return _CON


_BODIES = None


def bodies():
    """[(bid, ty, body, n, corps, y0, y1), …] — 몸통 사전 전체(약 1.2만 줄)."""
    global _BODIES
    if _BODIES is None:
        _BODIES = con().execute("SELECT bid, ty, body, n, corps, y0, y1 FROM body ORDER BY n DESC").fetchall()
    return _BODIES


def load_rules(path):
    with open(path, encoding="utf-8") as f:
        g = json.load(f)
    for st in g["subtypes"]:
        st["_inc"] = [re.compile(p) for p in st.get("include", [])]
        st["_exc"] = [re.compile(p) for p in st.get("exclude", [])]
        st.setdefault("role", "core")
        st.setdefault("ty", ["B", "I", "D"])
    return g


def match_body(g, ty, body):
    for st in g["subtypes"]:
        if ty not in st["ty"]:
            continue
        if any(p.search(body) for p in st["_inc"]) and not any(p.search(body) for p in st["_exc"]):
            return st["key"]
    return None


def bids_by_subtype(g):
    out = defaultdict(list)
    for bid, ty, body, n, corps, y0, y1 in bodies():
        k = match_body(g, ty, body)
        if k:
            out[k].append(bid)
    return out


def fetch(bids):
    """몸통 id 목록 → 행(dict) 목록."""
    rs, bids = [], list(bids)
    name = {b[0]: b[2] for b in bodies()}
    for i in range(0, len(bids), 800):
        part = bids[i:i + 800]
        q = "SELECT %s FROM t WHERE bid IN (%s)" % (",".join(COLS), ",".join("?" * len(part)))
        for row in con().execute(q, part):
            d = dict(zip(COLS, row))
            d["body"] = name[d["bid"]]
            rs.append(d)
    return rs


def classify(g):
    """{subtype key: [row dict, …]}"""
    return {k: fetch(b) for k, b in bids_by_subtype(g).items()}


def clean_orig(rs):
    """깨끗한 원공시 = 원공시(orig·attach_add) 가운데 자회사 줄·코넥스를 뺀 것."""
    return [r for r in rs if r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] != "N"]


def stats(rs):
    hk = Counter(r["hk"] for r in rs)
    orig = [r for r in rs if r["hk"] in ("orig", "attach_add")]
    n_orig, amend = len(orig), hk.get("amend", 0)
    own = [r for r in orig if not r["sub"]]
    clean = clean_orig(rs)
    yr = Counter(r["dt"][:4] for r in clean)
    per_corp = Counter(r["cc"] for r in clean)
    top = sorted(per_corp.values(), reverse=True)
    return {
        "n_all": len(rs), "n_orig": n_orig, "n_attach_add": hk.get("attach_add", 0), "n_amend": amend, "n_other_head": hk.get("other", 0),
        "amend_ratio": round(amend / n_orig, 3) if n_orig else None,
        "n_sub_line": sum(1 for r in orig if r["sub"]), "n_auto": sum(1 for r in orig if r["auto"]),
        "mkt_then_own_orig": dict(Counter(r["mkt"] for r in own)), "n_clean": len(clean), "corps_clean": len(per_corp),
        "event_days_clean": len({(r["cc"], r["dt"]) for r in clean}),
        "yearly_clean": {y: yr.get(y, 0) for y in YEARS},
        "share_2026": round(yr.get("2026", 0) / len(clean), 3) if clean else None,
        "top10_corp_share": round(sum(top[:10]) / len(clean), 3) if clean else None,
        "by_ty": dict(Counter(r["ty"] for r in rs)),
        "delisted_now_share": round(sum(1 for r in clean if r["cls"] == "E") / len(clean), 3) if clean else None,
        "top_bodies": Counter(r["body"] for r in rs).most_common(12),
        "n_bodies": len({r["bid"] for r in rs}),
        "other_heads": Counter(r["heads"] for r in rs if r["hk"] == "other").most_common(6),
    }


def fmt_stats(key, label, role, s):
    y = s["yearly_clean"]
    return "\n".join([
        "## %s — %s [%s]" % (key, label, role),
        "  행 %d(몸통 %d종) · 원공시 %d(그중 첨부추가 %d) · 정정 %d(정정 비율 %s) · 다른 머리표 %d %s" % (
            s["n_all"], s["n_bodies"], s["n_orig"], s["n_attach_add"], s["n_amend"], s["amend_ratio"], s["n_other_head"], s["other_heads"] or ""),
        "  자회사 줄 %d · 자율공시 %d · 종류 %s · 그때 시장(자회사 줄 뺀 원공시) %s" % (s["n_sub_line"], s["n_auto"], s["by_ty"], s["mkt_then_own_orig"]),
        "  깨끗한 원공시(자회사 줄·코넥스 뺌) %d · 회사 %d · (회사,날) %d · 2026 비중 %s · 상위 10개사 비중 %s · 지금 상폐(E) 비중 %s" % (
            s["n_clean"], s["corps_clean"], s["event_days_clean"], s["share_2026"], s["top10_corp_share"], s["delisted_now_share"]),
        "  연도별(깨끗한 원공시): " + " ".join("%s:%d" % (k[2:], y[k]) for k in YEARS),
        "  몸통 상위: " + " | ".join("%s(%d)" % tuple(kv) for kv in s["top_bodies"][:8])])


def cmd_search(a):
    pat = re.compile(a.pattern)
    tys = set(a.ty.split(","))
    hit = [b for b in bodies() if b[1] in tys and pat.search(b[2])]
    print("걸린 몸통 %d종 · 행 %d" % (len(hit), sum(b[3] for b in hit)))
    for bid, ty, body, n, corps, y0, y1 in hit[:a.top]:
        print("%s %6d %5d %s~%s %s" % (ty, n, corps, y0, y1, body))
    if len(hit) > a.top:
        print("… 나머지 %d종 · %d행(--top 을 올려 본다)" % (len(hit) - a.top, sum(b[3] for b in hit[a.top:])))


def cmd_eval(a):
    g = load_rules(a.rules)
    cl = classify(g)
    out = {"group": g["group"], "label": g.get("label", ""), "subtypes": {}}
    print("# %s — %s" % (g["group"], g.get("label", "")))
    for st in g["subtypes"]:
        s = stats(cl.get(st["key"], []))
        out["subtypes"][st["key"]] = dict(label=st.get("label", ""), role=st["role"], **s)
        print(fmt_stats(st["key"], st.get("label", ""), st["role"], s))
    core = [r for st in g["subtypes"] if st["role"] == "core" for r in cl.get(st["key"], [])]
    if core:
        s = stats(core)
        out["core_total"] = s
        print(fmt_stats("(core 합)", "role=core 인 것 전부", "core", s))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    return out


def cmd_sample(a):
    g = load_rules(a.rules)
    cl = classify(g)
    keys = [st["key"] for st in g["subtypes"]] if a.subtype == "*" else [a.subtype]
    rnd = random.Random(a.seed)
    for k in keys:
        rs = sorted(cl.get(k, []), key=lambda r: r["rno"])
        if a.orig:
            rs = [r for r in rs if r["hk"] in ("orig", "attach_add")]
        pick = rnd.sample(rs, min(a.n, len(rs)))
        print("## %s — %d행 중 %d" % (k, len(rs), len(pick)))
        for r in sorted(pick, key=lambda x: x["dt"]):
            print("  %s %s %s %s %-12s %s  rm=%s" % (r["rno"], r["dt"], r["ty"], r["mkt"], r["name"][:12], r["nm"].strip(), r["rm"]))


def cmd_residual(a):
    g = load_rules(a.rules)
    pat = re.compile(a.pattern)
    hit = [b for b in bodies() if pat.search(b[2]) and not match_body(g, b[1], b[2])]
    print("규칙 밖인데 낱말이 든 몸통 %d종 · 행 %d" % (len(hit), sum(b[3] for b in hit)))
    for bid, ty, body, n, corps, y0, y1 in hit[:a.top]:
        print("%s %6d %5d %s~%s %s" % (ty, n, corps, y0, y1, body))


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("build-cache")
    p = sp.add_parser("search"); p.add_argument("pattern"); p.add_argument("--ty", default="B,I,D"); p.add_argument("--top", type=int, default=80)
    p = sp.add_parser("eval"); p.add_argument("rules"); p.add_argument("--json", default="")
    p = sp.add_parser("sample"); p.add_argument("rules"); p.add_argument("subtype"); p.add_argument("--n", type=int, default=40)
    p.add_argument("--seed", type=int, default=1); p.add_argument("--orig", action="store_true")
    p = sp.add_parser("residual"); p.add_argument("rules"); p.add_argument("pattern"); p.add_argument("--top", type=int, default=80)
    a = ap.parse_args()
    if a.cmd == "build-cache":
        build_cache()
    else:
        {"search": cmd_search, "eval": cmd_eval, "sample": cmd_sample, "residual": cmd_residual}[a.cmd](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
