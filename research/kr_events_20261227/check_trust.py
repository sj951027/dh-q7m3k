# -*- coding: utf-8 -*-
"""check_trust.py — 'trust' 축 파일럿 독립 재검 (kr_events_20261227 · 2026-12-27)

파일럿 스크립트(pilot_trust*.py)를 import 하지 않는다 — 색인에서 따로 센다.
수익률·주가 계산 없음(시세 DB 를 열지 않는다). 색인·pilot_trust.db 는 mode=ro. 쓰는 곳은 이 폴더뿐.

    python check_trust.py count     # (1) 색인 재집계 + (4) event 표 점검 + (5) 호출 수 대조   (호출 0)
    python check_trust.py sample    # (2) 표본 뽑기(고정 씨앗) → out_check_trust_sample.json   (호출 0)
    python check_trust.py fetch     # 표본 중 원문이 없는 것만 받는다(tag check_trust · 예산 40)
    python check_trust.py eye       # 표본 원문 요약 + DB 값 → out_check_trust_eye.txt        (호출 0)
    python check_trust.py amend     # (3) 정정본 값이 원공시 사건에 붙었는지                     (호출 0)
"""
import bisect
import json
import os
import random
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
IDX = HERE / "kr_events_pilot.db"
PDB = HERE / "pilot_trust.db"
RAW = HERE / "raw" / "trust"
RAWC = HERE / "raw" / "check_trust"
OUT = HERE / "out_check_trust.json"
SAMPLE = HERE / "out_check_trust_sample.json"
EYE = HERE / "out_check_trust_eye.txt"
SEED = 9140227            # 파일럿(20261227)과 다른 씨앗
KEY = "자기주식취득신탁계약체결결정"
BODY = "주요사항보고서(" + KEY + ")"


def ro(p):
    return sqlite3.connect("file:%s?mode=ro" % Path(p).as_posix(), uri=True)


def squash(s):
    return re.sub(r"[\s\u00b7\u318d\u30fb\u2027\u2022]+", "", s or "")


def split_title(nm):
    n = squash(nm)
    heads = []
    while n.startswith("["):
        j = n.find("]")
        if j < 0:
            break
        heads.append(n[1:j])
        n = n[j + 1:]
    return heads, n


def load_out():
    return json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}


def save_out(d):
    OUT.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- (1) 색인 재집계
def index_rows():
    con = ro(IDX)
    rows = con.execute("SELECT rcept_no,pblntf_ty,corp_code,corp_name,stock_code,corp_cls,report_nm,rcept_dt,rm "
                       "FROM filing_index WHERE report_nm LIKE '%신%탁%'").fetchall()
    # 제목 변형을 놓치지 않게: '신탁'이 든 모든 제목의 몸통 분포도 같이 본다
    bodies = Counter()
    mine = []
    for r in rows:
        heads, body = split_title(r[6])
        if "자기주식" in body and "신탁" in body:
            bodies[(r[1], body)] += 1
        if KEY in body:
            mine.append(dict(rno=r[0], ty=r[1], cc=r[2], name=r[3] or "", sc=r[4] or "", cls=r[5] or "", nm=r[6], dt=r[7],
                             rm=r[8] or "", heads=heads, body=body))
    return con, mine, bodies


def market_then(con, ccs):
    """같은 회사의 거래소공시(I) rm 에서 유/코/넥 — 가장 가까운 앞 공시, 없으면 뒤."""
    tl = defaultdict(list)
    ccs = sorted(ccs)
    for i in range(0, len(ccs), 500):
        part = ccs[i:i + 500]
        q = "SELECT corp_code, rcept_dt, rcept_no, rm FROM filing_index WHERE pblntf_ty='I' AND corp_code IN (%s)" % ",".join("?" * len(part))
        for cc, dt, rno, rm in con.execute(q, part):
            rm = rm or ""
            m = [k for k in "유코넥" if k in rm]
            if len(m) == 1:
                tl[cc].append((dt, rno, {"유": "Y", "코": "K", "넥": "N"}[m[0]]))
    for cc in tl:
        tl[cc].sort()
    return tl


def mkt_at(tl, cc, dt, rno):
    lst = tl.get(cc) or []
    if not lst:
        return "", ""
    i = bisect.bisect_right(lst, (dt, rno, "~"))
    if i > 0:
        return lst[i - 1][2], "prev"
    return lst[0][2], "next"


def cmd_count():
    con, mine, bodies = index_rows()
    res = {}
    res["title_bodies_with_자기주식_신탁"] = sorted(([ty, b, n] for (ty, b), n in bodies.items()), key=lambda x: -x[2])
    B = [e for e in mine if e["ty"] == "B" and e["body"] == BODY]
    other = [e for e in mine if not (e["ty"] == "B" and e["body"] == BODY)]
    kind = lambda e: (e["heads"][0] if e["heads"] else "orig")
    res["B_lines"] = len(B)
    res["B_by_kind"] = dict(Counter(kind(e) for e in B))
    res["B_multi_head"] = Counter("".join("[%s]" % h for h in e["heads"]) for e in B if len(e["heads"]) > 1)
    res["other_lines"] = len(other)
    res["other_by_ty_body"] = sorted(([e["ty"], e["body"]] for e in other), key=str)
    res["other_by_ty_body"] = [[k[0], k[1], n] for k, n in Counter(tuple(x) for x in res["other_by_ty_body"]).most_common()]
    yk = defaultdict(Counter)
    for e in B:
        yk[e["dt"][:4]][kind(e)] += 1
    res["B_by_year_kind"] = {y: dict(c) for y, c in sorted(yk.items())}
    res["date_range"] = [min(e["dt"] for e in B), max(e["dt"] for e in B)]

    roots = [e for e in B if kind(e) in ("orig", "첨부추가")]
    tl = market_then(con, {e["cc"] for e in roots})
    for e in roots:
        e["mkt"], e["mkt_from"] = mkt_at(tl, e["cc"], e["dt"], e["rno"])
    res["roots"] = len(roots)
    res["roots_mkt"] = dict(Counter(e["mkt"] for e in roots))
    res["roots_mkt_from"] = dict(Counter(e["mkt_from"] for e in roots))
    res["orig_mkt"] = dict(Counter(e["mkt"] for e in roots if kind(e) == "orig"))
    res["orig_now_E"] = sum(1 for e in roots if kind(e) == "orig" and e["cls"] == "E")
    keep = [e for e in roots if e["mkt"] in ("Y", "K")]
    res["drop_konex"] = sum(1 for e in roots if e["mkt"] == "N")
    res["drop_mkt_unknown"] = sum(1 for e in roots if e["mkt"] == "")
    keep.sort(key=lambda e: (e["dt"], e["rno"]))
    seen, clean, dropped = set(), [], []
    for e in keep:
        k = (e["cc"], e["dt"])
        if k in seen:
            dropped.append(e)
        else:
            seen.add(k)
            clean.append(e)
    res["drop_same_day_2nd"] = len(dropped)
    res["same_day_groups"] = len({(e["cc"], e["dt"]) for e in dropped})
    res["clean_total"] = len(clean)
    res["clean_by_year"] = dict(sorted(Counter(e["dt"][:4] for e in clean).items()))
    res["clean_by_year_orig_title"] = dict(sorted(Counter(e["dt"][:4] for e in clean if kind(e) == "orig").items()))
    res["clean_orig_title_total"] = sum(1 for e in clean if kind(e) == "orig")
    res["clean_corps"] = len({e["cc"] for e in clean})
    res["clean_days"] = len({e["dt"] for e in clean})
    res["clean_mkt"] = dict(Counter(e["mkt"] for e in clean))
    k41 = [e for e in clean if "20230626" <= e["dt"] <= "20261110"]
    res["k41_in"] = len(k41)
    res["k41_before"] = sum(1 for e in clean if e["dt"] < "20230626")
    res["k41_after"] = sum(1 for e in clean if e["dt"] > "20261110")
    res["k41_index_orig"] = sum(1 for e in B if kind(e) == "orig" and "20230626" <= e["dt"] <= "20261110")

    # ---- (4) pilot_trust.db 의 event 표와 견줌
    p = ro(PDB)
    ev = p.execute("SELECT event_id,rule_ver,event_kind,root_rcept_no,root_corp_code,subject_corp_code,event_dt,entry_basis,dup_group,excl_reason "
                   "FROM event").fetchall()
    chk = {}
    chk["event_by_rule_excl"] = [[r, x, n] for (r, x), n in sorted(Counter((e[1], e[9]) for e in ev).items())]
    v1 = [e for e in ev if e[1] == "trust_v1"]
    db_clean = {e[3] for e in v1 if e[9] == ""}
    my_clean = {e["rno"] for e in clean}
    chk["db_clean_n"] = len(db_clean)
    chk["only_db"] = sorted(db_clean - my_clean)
    chk["only_mine"] = sorted(my_clean - db_clean)
    idx_dt = {e["rno"]: e["dt"] for e in mine}
    idx_cc = {e["rno"]: e["cc"] for e in mine}
    idx_kind = {e["rno"]: (e["heads"][0] if e["heads"] else "orig") for e in mine}
    idx_ty = {e["rno"]: e["ty"] for e in mine}
    chk["event_dt_ne_root_rcept_dt"] = [e[0] for e in ev if e[6].replace("-", "") != idx_dt.get(e[3])]
    chk["event_dt_ne_rcept_no_date"] = [e[0] for e in ev if e[6].replace("-", "") != e[3][:8]]
    chk["entry_basis"] = dict(Counter(e[7] for e in ev))
    chk["root_corp_ne_index"] = [e[0] for e in ev if e[4] != idx_cc.get(e[3])]
    chk["subject_ne_root_corp"] = [e[0] for e in ev if e[4] != e[5]]
    chk["root_kind_all_v1"] = dict(Counter(idx_kind.get(e[3], "?") for e in v1))
    chk["root_kind_clean_v1"] = dict(Counter(idx_kind.get(e[3], "?") for e in v1 if e[9] == ""))
    chk["root_ty_v1"] = dict(Counter(idx_ty.get(e[3], "?") for e in v1))
    chk["event_kind"] = dict(Counter(e[2] for e in ev))
    # 같은 회사·같은 날 깨끗한 사건 둘 이상
    c2 = Counter((e[5], e[6]) for e in v1 if e[9] == "")
    chk["clean_same_corp_same_day"] = [list(k) + [n] for k, n in c2.items() if n > 1]
    # 같은 회사 7일 안 다시(이중 집계 의심 — 건수만)
    bycorp = defaultdict(list)
    for e in v1:
        if e[9] == "":
            bycorp[e[5]].append((e[6], e[3]))
    from datetime import date
    near = []
    gaps = Counter()
    for cc, lst in bycorp.items():
        lst.sort()
        for a, b in zip(lst, lst[1:]):
            g = (date.fromisoformat(b[0]) - date.fromisoformat(a[0])).days
            gaps["<=3" if g <= 3 else "<=7" if g <= 7 else "<=30" if g <= 30 else "<=90" if g <= 90 else ">90"] += 1
            if g <= 7:
                near.append([cc, a[1], b[1], g])
    chk["clean_gap_hist"] = dict(gaps)
    chk["clean_pairs_within_7d"] = near
    # 사건의 연도별
    chk["db_clean_by_year"] = dict(sorted(Counter(e[6][:4] for e in v1 if e[9] == "").items()))
    strict = [e for e in ev if e[1] == "trust_v1_strict" and e[9] == ""]
    chk["db_strict_clean_n"] = len(strict)
    chk["db_strict_by_year"] = dict(sorted(Counter(e[6][:4] for e in strict).items()))
    # 원장·분류
    chk["filing_n"] = p.execute("SELECT pblntf_ty,count(*) FROM filing GROUP BY 1").fetchall()
    chk["filing_missing_in_index"] = p.execute("SELECT count(*) FROM filing").fetchone()[0] - len(mine)
    chk["class_prefix"] = p.execute("SELECT prefix_kind,is_sub_filing,count(*) FROM filing_class GROUP BY 1,2").fetchall()
    cls = {r[0]: r[1] for r in p.execute("SELECT rcept_no,mkt_then FROM filing_class WHERE rule_ver='trust_v1'")}
    chk["mkt_then_diff_vs_mine"] = [[e["rno"], cls.get(e["rno"]), e["mkt"]] for e in roots if cls.get(e["rno"]) != e["mkt"]]
    chk["excluded_v1"] = [[e[3], e[9], e[8]] for e in v1 if e[9] != ""]
    chk["link_kinds"] = p.execute("SELECT link_kind,method,n_candidates>0,count(*) FROM filing_link GROUP BY 1,2,3").fetchall()
    chk["fact_src_parser"] = p.execute("SELECT src,parser_ver,flag,count(DISTINCT rcept_no),count(*) FROM filing_fact GROUP BY 1,2,3").fetchall()
    chk["fact_fields"] = p.execute("SELECT field,unit,note FROM fact_field").fetchall()
    res["db_check"] = chk

    # ---- (5) 호출 수 대조
    tags = Counter()
    tot_today = 0
    with open(HERE / "calls.log", encoding="utf-8") as f:
        for ln in f:
            a = ln.rstrip("\n").split("\t")
            if len(a) < 5:
                continue
            if a[0].startswith("2026-12-27"):
                tot_today += 1
            if a[1] in ("pilot_trust", "check_trust", "pilot_retire", "check_retire"):
                tags[(a[1], a[2], a[4])] += 1
    res["calls_log"] = [[k[0], k[1], k[2], n] for k, n in sorted(tags.items())]
    res["calls_log_pilot_trust_total"] = sum(n for k, n in tags.items() if k[0] == "pilot_trust")
    res["calls_log_today_total"] = tot_today
    fs = os.listdir(RAW)
    res["raw_trust_files"] = dict(Counter(x.split("_")[0] for x in fs))
    res["raw_trust_bytes"] = sum((RAW / x).stat().st_size for x in fs)
    res["pilot_db_bytes"] = PDB.stat().st_size
    o = load_out()
    o["count"] = res
    save_out(o)
    short = {k: v for k, v in res.items() if k not in ("db_check",)}
    print(json.dumps(short, ensure_ascii=False, indent=1)[:6000])
    c = dict(chk)
    for k in ("excluded_v1", "fact_fields"):
        c[k] = "(%d줄 — json 참고)" % len(c[k])
    print(json.dumps(c, ensure_ascii=False, indent=1)[:9000])


# ---------------------------------------------------------------- 원문 읽기(내 파서 — 파일럿 것과 따로)
import html as _html

OTHER_RAW = [RAW, RAWC, HERE / "raw" / "probe_buyback_struct", HERE / "raw" / "verify_buyback_struct"]


def doc_path(rno):
    for d in OTHER_RAW:
        f = d / ("doc_%s.json" % rno)
        if f.exists():
            return f
    return None


def doc_text(rno):
    f = doc_path(rno)
    if not f:
        return None
    js = json.loads(f.read_text(encoding="utf-8"))
    if not js:
        return ""
    # 본문 파일 하나(가장 큰 것)
    return max(js.values(), key=len)


def cells_of(xml):
    rows = []
    for tr in re.findall(r"<TR\b[^>]*>(.*?)</TR>", xml, flags=re.S | re.I):
        cs = re.findall(r"<T[DHEU]\b[^>]*>(.*?)</T[DHEU]>", tr, flags=re.S | re.I)
        cs = [re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", c))).strip() for c in cs]
        if cs:
            rows.append(cs)
    return rows


def to_day(s):
    m = re.search(r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})", s or "")
    return "%04d-%02d-%02d" % tuple(int(x) for x in m.groups()) if m else ""


def to_won(s):
    t = re.sub(r"[,\s]", "", s or "")
    m = re.fullmatch(r"-?\d+", t)
    return float(t) if m else None


def read_doc(xml):
    """본문 서식(정정 표 뒤)에서 핵심 칸. 돌려줌: dict + 사람이 읽을 줄들."""
    out = {"has_correction": bool(re.search(r"<CORRECTION>", xml, flags=re.I)), "doc_name": ""}
    m = re.search(r"<DOCUMENT-NAME[^>]*>(.*?)</DOCUMENT-NAME>", xml, flags=re.S)
    if m:
        out["doc_name"] = re.sub(r"\s+", " ", m.group(1)).strip()
    corr = ""
    body = xml
    j = xml.lower().rfind("</correction>")
    if j >= 0:
        corr, body = xml[:j], xml[j:]
    out["corr_rows"] = cells_of(corr)[:14] if corr else []
    mm = re.search(r"최초\s*제출일\s*[:：]?\s*([^<]{4,30})", corr)
    out["first_submit"] = to_day(mm.group(1)) if mm else ""
    rows = cells_of(body)
    out["rows"] = rows
    key = lambda r: squash(r[0]) if r else ""
    amt = None; bgd = edd = pp = inst = prd = bd = bk = ""
    for i, r in enumerate(rows):
        k = key(r)
        if amt is None and re.match(r"^1\.?계약금액", k):
            for c in r[1:]:
                v = to_won(c)
                if v is not None:
                    amt = v
                    break
        if re.match(r"^2\.?계약기간", k) and not bgd:
            blob = " ".join(r[1:])
            if "시작" in blob or "종료" in blob:
                for a, b in zip(r, r[1:]):
                    if "시작" in a: bgd = to_day(b)
                    if "종료" in a: edd = to_day(b)
                if i + 1 < len(rows) and not edd:
                    nr = rows[i + 1]
                    for a, b in zip(nr, nr[1:]):
                        if "종료" in a: edd = to_day(b)
                    if not edd and len(nr) >= 2 and "종료" in nr[0]: edd = to_day(nr[1])
        if re.match(r"^3\.?계약목적", k) and not pp: pp = " ".join(r[1:])
        if re.match(r"^4\.?계약체결기관", k) and not inst: inst = " ".join(r[1:])
        if re.match(r"^5\.?계약체결예정일", k) and not prd: prd = to_day(" ".join(r[1:]))
        if re.match(r"^\d+\.?이사회결의일", k) and not bd: bd = to_day(" ".join(r[1:]))
        if "위탁투자중개업자" in k and not bk: bk = " ".join(r[1:])
    out.update(amt=amt, bgd=bgd, edd=edd, pp=pp, inst=inst, prd=prd, bd=bd, bk=bk)
    return out


def db_facts(p, rno):
    d = {}
    for src, f, n, t, flag in p.execute("SELECT src,field,val_num,val_text,flag FROM filing_fact WHERE rcept_no=?", (rno,)):
        d.setdefault(src, {})[f] = n if n is not None else t
        d[src]["_flag"] = flag
    return d


# ---------------------------------------------------------------- (2) 표본
def cmd_sample():
    p = ro(PDB)
    rnd = random.Random(SEED)
    clean = p.execute("SELECT root_rcept_no,event_dt FROM event WHERE rule_ver='trust_v1' AND excl_reason='' ORDER BY 1").fetchall()
    by = defaultdict(list)
    for r, d in clean:
        by[d[:4]].append(r)
    pick = []
    extra = ["2024", "2026", "2022", "2020", "2023"]      # 건수가 많은 해에 하나씩 더
    for y in sorted(by):
        k = 5 + (1 if y in extra else 0)
        pick += [dict(rno=r, grp="clean", year=y) for r in rnd.sample(by[y], k)]
    assert len(pick) == 60
    ex = p.execute("SELECT root_rcept_no,excl_reason FROM event WHERE rule_ver='trust_v1' AND excl_reason<>'' ORDER BY 1").fetchall()
    kx = [r for r, x in ex if x == "konex"]; sd = [r for r, x in ex if x == "same_day_dup"]
    cls = p.execute("SELECT c.rcept_no,c.prefix_kind,c.is_sub_filing,f.pblntf_ty FROM filing_class c JOIN filing f USING(rcept_no,corp_code) "
                    "WHERE c.rule_ver='trust_v1' ORDER BY 1").fetchall()
    ext = [r for r, k, s, t in cls if t == "B" and k == "연장결정"]
    amd = [r for r, k, s, t in cls if t == "B" and k == "기재정정"]
    att = [r for r, k, s, t in cls if t == "B" and k == "첨부정정"]
    sub = [r for r, k, s, t in cls if t == "I"]
    exc = []
    for name, lst, k in (("konex", kx, 5), ("same_day_dup", sd, 7), ("연장결정", ext, 8), ("기재정정", amd, 5), ("첨부정정", att, 2), ("거래소공시I", sub, 3)):
        exc += [dict(rno=r, grp="excl:" + name, year=r[:4]) for r in rnd.sample(lst, k)]
    assert len(exc) == 30
    allp = pick + exc
    for s in allp:
        s["has_doc"] = doc_path(s["rno"]) is not None
    # 받을 순서(예산 안): 깨끗한 사건 중 원문 없는 것 → 제외 표본 중 원문 없는 것(첨부정정·I 는 안 받음)
    need_clean = [s["rno"] for s in pick if not s["has_doc"]]
    need_excl = [s["rno"] for s in exc if not s["has_doc"] and s["grp"] not in ("excl:첨부정정", "excl:거래소공시I")]
    rnd2 = random.Random(SEED + 1)
    rnd2.shuffle(need_clean)
    SAMPLE.write_text(json.dumps(dict(seed=SEED, sample=allp, need_clean=need_clean, need_excl=need_excl), ensure_ascii=False, indent=1), encoding="utf-8")
    print("clean 60 중 원문 있음", sum(s["has_doc"] for s in pick), "· 없음", len(need_clean))
    print("excl 30:", Counter((s["grp"], s["has_doc"]) for s in exc))
    print("need_excl", len(need_excl))


def cmd_fetch():
    n_clean = int(sys.argv[2]) if len(sys.argv) > 2 else 24
    n_excl = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    extra = sys.argv[4].split(",") if len(sys.argv) > 4 and sys.argv[4] else []
    os.environ["KR_DART_TAG"] = "check_trust"
    os.environ["KR_DART_BUDGET"] = "40"
    sys.path.insert(0, str(HERE))
    import kr_dart
    RAWC.mkdir(parents=True, exist_ok=True)
    sm = json.loads(SAMPLE.read_text(encoding="utf-8"))
    todo = sm["need_clean"][:n_clean] + sm["need_excl"][:n_excl] + extra
    got = 0
    for rno in todo:
        if doc_path(rno):
            continue
        try:
            files = kr_dart.document(rno)
        except kr_dart.BudgetError as e:
            print("BudgetError:", e)
            break
        (RAWC / ("doc_%s.json" % rno)).write_text(json.dumps(files, ensure_ascii=False), encoding="utf-8")
        got += 1
        print(rno, "받음" if files else "빈 응답")
    print("이번에 받은 것", got, "· tag 누적", kr_dart.used(), "· 오늘 합계", kr_dart.day_total())


def fmt_won(v):
    return "-" if v is None else "{:,.0f}".format(v)


def cmd_eye():
    p = ro(PDB); ix = ro(IDX)
    sm = json.loads(SAMPLE.read_text(encoding="utf-8"))
    L = []
    auto = []
    for n, s in enumerate(sm["sample"], 1):
        rno = s["rno"]
        r = ix.execute("SELECT corp_name,corp_code,report_nm,rcept_dt,rm,corp_cls FROM filing_index WHERE rcept_no=?", (rno,)).fetchone()
        ev = p.execute("SELECT event_dt,excl_reason,dup_group,entry_basis FROM event WHERE root_rcept_no=? AND rule_ver='trust_v1'", (rno,)).fetchone()
        st = p.execute("SELECT excl_reason FROM event WHERE root_rcept_no=? AND rule_ver='trust_v1_strict'", (rno,)).fetchone()
        cl = p.execute("SELECT prefix_kind,is_sub_filing,mkt_then FROM filing_class WHERE rcept_no=? AND rule_ver='trust_v1'", (rno,)).fetchone()
        lk = p.execute("SELECT link_kind,to_rcept_no,method,n_candidates FROM filing_link WHERE from_rcept_no=?", (rno,)).fetchall()
        back = p.execute("SELECT from_rcept_no,link_kind FROM filing_link WHERE to_rcept_no=?", (rno,)).fetchall()
        F = db_facts(p, rno)
        L.append("=" * 100)
        L.append("#%d [%s] %s  %s(%s)  접수 %s  rm=%r  지금시장=%s" % (n, s["grp"], rno, r[0], r[1], r[3], r[4], r[5]))
        L.append("   제목: %s" % r[2])
        L.append("   DB: class=%s  event=%s  strict=%s  link→%s  ←%s" % (cl, ev, st[0] if st else None, lk, back))
        for src, d in F.items():
            L.append("   DB fact[%s|%s]: 금액 %s · %s~%s · 결의 %s · 목적 %s(%s) · 기관 %s · 중개 %s" % (
                src, d.get("_flag"), fmt_won(d.get("ctr_prc")), d.get("ctr_pd_bgd"), d.get("ctr_pd_edd"), d.get("bddd"),
                d.get("ctr_pp"), d.get("pp_class"), d.get("ctr_cns_int"), d.get("cs_iv_bk")))
        x = doc_text(rno)
        rec = dict(n=n, rno=rno, grp=s["grp"], has_doc=bool(x))
        if not x:
            L.append("   (원문 없음 — 제목·API 값으로만)")
            # API 원자료에서 이 접수번호의 줄
            af = RAW / ("api_%s.json" % r[1])
            if af.exists():
                for row in (json.loads(af.read_text(encoding="utf-8")).get("list") or []):
                    if row.get("rcept_no") == rno:
                        L.append("   API줄: 금액 %s · %s~%s · 결의 %s · 목적 %s · 기관 %s" % (row.get("ctr_prc"), row.get("ctr_pd_bgd"), row.get("ctr_pd_edd"),
                                                                                  row.get("bddd"), row.get("ctr_pp"), row.get("ctr_cns_int")))
            auto.append(rec)
            continue
        d = read_doc(x)
        L.append("   원문[%s]: 문서이름=%s · 정정표=%s · 최초제출일=%s" % (doc_path(rno).parent.name, d["doc_name"], d["has_correction"], d["first_submit"]))
        for cr in d["corr_rows"]:
            L.append("      정정| " + " | ".join(c[:60] for c in cr))
        full = len(sys.argv) > 2 and sys.argv[2] == "full"
        shown = 0
        etc = ""
        heads = []
        for ri, row in enumerate(d["rows"]):
            k0 = squash(row[0])
            if re.match(r"^\d+\.", k0):
                heads.append(k0[:14])
            if "기타투자판단" in k0 and not etc:
                etc = " ".join(row[1:]) or (" ".join(d["rows"][ri + 1]) if ri + 1 < len(d["rows"]) else "")
            t = " | ".join(c[:90] for c in row)
            if not full or not t.strip() or shown >= 26:
                continue
            L.append("      " + t[:330])
            shown += 1
        L.append("   서식 항목: " + " / ".join(heads)[:150])
        # '기타 투자판단' 뒤의 글(표 칸이 아니라 글로 적히는 일이 많다) — 본문(정정 표 뒤)에서
        j = x.lower().rfind("</correction>")
        plain = re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", x[j if j >= 0 else 0:]))).replace("&cr;", " ")
        m = re.search(r"기타\s*투자판단[^ ]*\s*(?:참고할\s*사항|참고사항)?(.{0,520})", plain)
        etc = m.group(1) if m else ""
        kw = [w for w in ("연장", "만기", "재계약", "재체결", "갱신", "기존", "해지", "변경") if w in plain]
        L.append("   기타: " + etc)
        L.append("   본문 낱말: " + ",".join(kw))
        rec_kw = kw
        L.append("   내파서: 금액 %s · %s~%s · 결의 %s · 예정 %s · 목적 %s · 기관 %s · 중개 %s" % (
            fmt_won(d["amt"]), d["bgd"], d["edd"], d["bd"], d["prd"], d["pp"][:60], d["inst"][:40], d["bk"][:40]))
        # 기계 대조: 사건에 쓰인 값(doc 있으면 doc, 아니면 api_latest)
        use = F.get("doc") or F.get("api_latest") or {}
        cmpv = dict(amt=(d["amt"], use.get("ctr_prc")), bgd=(d["bgd"], use.get("ctr_pd_bgd")), edd=(d["edd"], use.get("ctr_pd_edd")), bd=(d["bd"], use.get("bddd")))
        bad = [k for k, (a, b) in cmpv.items() if (a or None) != (b or None)]
        rec.update(used_src="doc" if "doc" in F else "api_latest" if "api_latest" in F else "", mismatch=bad, kw=rec_kw,
                   doc_amt=d["amt"], db_amt=use.get("ctr_prc"), has_correction=d["has_correction"], first_submit=d["first_submit"])
        L.append("   기계 대조(원문 vs DB %s): %s" % (rec["used_src"], "전부 같음" if not bad else "다름 " + json.dumps({k: cmpv[k] for k in bad}, ensure_ascii=False)))
        auto.append(rec)
    EYE.write_text("\n".join(L), encoding="utf-8")
    o = load_out(); o["eye_auto"] = auto; save_out(o)
    print("줄 수", len(L), "· 원문 있는 표본", sum(1 for a in auto if a["has_doc"]), "/", len(auto))
    print("기계 대조 다름:", [(a["n"], a["rno"], a["grp"], a["mismatch"]) for a in auto if a.get("mismatch")])


# ---------------------------------------------------------------- (3) 정정본 값이 원공시 사건에 붙었나
def cmd_amend():
    p = ro(PDB); ix = ro(IDX)
    res = {}
    roots = p.execute("SELECT root_rcept_no,root_corp_code,event_dt,excl_reason FROM event WHERE rule_ver='trust_v1' ORDER BY 1").fetchall()
    rm = {r[0]: (r[1] or "") for r in ix.execute("SELECT rcept_no,rm FROM filing_index WHERE report_nm LIKE '%신%탁%'")}
    # API 원자료를 내 손으로 읽는다
    api_by_rno = {}
    for f in RAW.glob("api_*.json"):
        js = json.loads(f.read_text(encoding="utf-8"))
        for row in js.get("list") or []:
            api_by_rno[row["rcept_no"]] = row
    n_src = Counter(); miss = []; api_ne = []; doc_ne = []; flagged_but_amended = []; doc_from_other = []
    linked_to = defaultdict(list)
    for frm, kind, to in p.execute("SELECT from_rcept_no,link_kind,to_rcept_no FROM filing_link WHERE to_rcept_no<>''"):
        linked_to[to].append((frm, kind))
    both = []
    for rno, cc, dt, ex in roots:
        F = db_facts(p, rno)
        src = "doc" if "doc" in F else "api_latest" if "api_latest" in F else "none"
        n_src[(src, F.get(src, {}).get("_flag", ""))] += 1
        if src == "none":
            miss.append(rno); continue
        if "api_latest" in F:
            row = api_by_rno.get(rno)
            if row is None:
                api_ne.append([rno, "API 원자료에 이 접수번호 줄이 없는데 api_latest 값이 붙음"])
            else:
                a = to_won(row.get("ctr_prc")); b = F["api_latest"].get("ctr_prc")
                if a != b or to_day(row.get("ctr_pd_bgd")) != (F["api_latest"].get("ctr_pd_bgd") or "") or to_day(row.get("ctr_pd_edd")) != (F["api_latest"].get("ctr_pd_edd") or ""):
                    api_ne.append([rno, "DB api 값 != 원자료", a, b])
            if src == "api_latest" and (linked_to.get(rno) or "정" in rm.get(rno, "")):
                flagged_but_amended.append([rno, rm.get(rno, ""), linked_to.get(rno, [])])
        x = doc_text(rno)
        if x:
            d = read_doc(x)
            if d["first_submit"] and d["has_correction"]:
                doc_from_other.append([rno, d["first_submit"], d["doc_name"]])
            if "doc" in F:
                u = F["doc"]
                bad = [k for k, a, b in (("amt", d["amt"], u.get("ctr_prc")), ("bgd", d["bgd"], u.get("ctr_pd_bgd")), ("edd", d["edd"], u.get("ctr_pd_edd")),
                                         ("bd", d["bd"], u.get("bddd"))) if (a or None) != (b or None)]
                if bad:
                    doc_ne.append([rno, bad, d["amt"], u.get("ctr_prc"), d["bgd"], u.get("ctr_pd_bgd"), d["edd"], u.get("ctr_pd_edd"), d["bd"], u.get("bddd")])
            if "api_latest" in F:
                u = F["api_latest"]
                bad = [k for k, a, b in (("amt", d["amt"], u.get("ctr_prc")), ("bgd", d["bgd"], u.get("ctr_pd_bgd")), ("edd", d["edd"], u.get("ctr_pd_edd")))
                       if (a or None) != (b or None)]
                both.append([rno, bad, "정" in rm.get(rno, ""), bool(linked_to.get(rno))])
    res["root_value_src"] = [[k[0], k[1], n] for k, n in sorted(n_src.items())]
    res["root_no_value"] = miss
    res["api_fact_vs_raw_api_diff"] = api_ne
    res["doc_fact_vs_my_parser_diff"] = doc_ne
    res["root_doc_is_correction_form"] = doc_from_other     # 뿌리의 저장 원문이 정정 서식(최초제출일이 따로 있음)
    res["api_only_roots_with_rm정_or_linked_amend"] = len(flagged_but_amended)
    res["api_only_roots_rm정"] = sum(1 for x in flagged_but_amended if "정" in x[1])
    res["api_only_roots_linked"] = sum(1 for x in flagged_but_amended if x[2])
    res["api_only_roots_linked_kinds"] = dict(Counter(k for x in flagged_but_amended for _, k in x[2]))
    res["api_only_risk_list"] = flagged_but_amended
    res["roots_with_doc_and_api"] = len(both)
    res["roots_with_doc_and_api_diff"] = [b for b in both if b[1]]
    res["roots_with_doc_and_api_rm정"] = sum(1 for b in both if b[2])
    res["roots_with_doc_and_api_rm정_diff"] = [b for b in both if b[2] and b[1]]
    res["roots_with_doc_and_api_linked"] = sum(1 for b in both if b[3])
    # 사슬 중간 정정본의 doc 값이 뿌리 번호 밑에 들어간 적이 있는가: filing_fact(src=doc) 의 rcept_no 가 원문 파일의 번호와 같은지는 구조상 같음 →
    # 대신 뿌리(doc)의 금액이 같은 회사 뒤 정정본(doc)의 금액과 같은데 원문과는 다른 것을 찾는다 = doc_fact_vs_my_parser_diff 로 본다.
    o = load_out(); o["amend"] = res; save_out(o)
    show = dict(res); show["api_only_risk_list"] = show["api_only_risk_list"][:12]
    print(json.dumps(show, ensure_ascii=False, indent=1)[:7000])


# ---------------------------------------------------------------- 연장인데 '체결' 제목으로 낸 것 · 같은 날 묶음
def note_of(x):
    j = x.lower().rfind("</correction>")
    plain = re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", x[j if j >= 0 else 0:]))).replace("&cr;", " ")
    m = re.search(r"기타\s*투자판단[^ ]*\s*(?:참고할\s*사항|참고사항)?(.*?)(?:【\s*자기주식\s*취득금액\s*한도|\[\s*자기주식\s*취득금액\s*한도|$)", plain)
    return (m.group(1) if m else "")[:1500]


RENEW = re.compile(r"연장|재계약|갱신|재체결|만기|만료")


def cmd_renew():
    p = ro(PDB); ix = ro(IDX)
    ev = p.execute("SELECT e.root_rcept_no,e.event_dt,e.excl_reason,e.dup_group,(SELECT excl_reason FROM event s WHERE s.root_rcept_no=e.root_rcept_no AND s.rule_ver='trust_v1_strict') "
                   "FROM event e WHERE e.rule_ver='trust_v1' ORDER BY 1").fetchall()
    name = {r[0]: r[1] for r in ix.execute("SELECT rcept_no,corp_name FROM filing_index WHERE report_nm LIKE '%신%탁%'")}
    title = {r[0]: r[1] for r in ix.execute("SELECT rcept_no,report_nm FROM filing_index WHERE report_nm LIKE '%신%탁%'")}
    L = []
    n_doc = Counter(); n_hit = Counter(); hits = []
    for rno, dt, ex, dg, st in ev:
        if ex:
            continue
        x = doc_text(rno)
        F = db_facts(p, rno)
        grp = "random(api번호 그대로)" if "api_latest" in F else ("첨부추가" if "첨부추가" in squash(title[rno]) else "먹힌 원공시")
        if not x:
            # 원문이 없으면 API 목적 글만
            pp = (F.get("api_latest") or {}).get("ctr_pp") or ""
            n_doc[("no_doc", dt[:4])] += 1
            if RENEW.search(pp):
                hits.append(dict(rno=rno, grp="원문없음(목적 글만)", strict=st, where="목적", text=pp[:200]))
            continue
        n_doc[(grp, "all")] += 1
        d = read_doc(x)
        nt = note_of(x)
        w = []
        if RENEW.search(d["pp"] or ""): w.append("목적")
        if RENEW.search(nt): w.append("기타")
        if w:
            n_hit[grp] += 1
            # 낱말 둘레만
            sn = []
            for m in RENEW.finditer(nt):
                sn.append(nt[max(0, m.start() - 70):m.end() + 60])
                if len(sn) >= 2: break
            hits.append(dict(rno=rno, grp=grp, strict=st, where="+".join(w), pp=(d["pp"] or "")[:80], text=" … ".join(sn)[:420]))
    for h in hits:
        L.append("%s %s [%s] strict=%s (%s) 목적=%s\n      %s" % (h["rno"], name.get(h["rno"]), h["grp"], h["strict"], h["where"], h.get("pp", ""), h["text"]))
    # 같은 날 묶음
    L.append("\n===== 같은 회사·같은 날 묶음")
    groups = defaultdict(list)
    for rno, dt, ex, dg, st in ev:
        if dg:
            groups[dg].append((rno, ex))
    for g, lst in sorted(groups.items()):
        L.append("-- %s" % g)
        for rno, ex in lst:
            F = db_facts(p, rno); u = F.get("doc") or F.get("api_latest") or {}
            x = doc_text(rno)
            L.append("   %s %s excl=%r 금액 %s · %s~%s · 중개 %s · 목적 %s%s" % (rno, name.get(rno), ex, fmt_won(u.get("ctr_prc")), u.get("ctr_pd_bgd"), u.get("ctr_pd_edd"),
                                                                    (u.get("cs_iv_bk") or "")[:22], (u.get("ctr_pp") or "")[:40], ("\n        기타: " + note_of(x)[:260]) if x else ""))
    (HERE / "out_check_trust_renew.txt").write_text("\n".join(L), encoding="utf-8")
    o = load_out()
    o["renew"] = dict(docs_by_group=[[k[0], k[1], n] for k, n in sorted(n_doc.items()) if k[1] == "all"],
                      no_doc=sum(n for k, n in n_doc.items() if k[0] == "no_doc"), hits_by_group=dict(n_hit), hits=hits, n_groups=len(groups))
    save_out(o)
    print(o["renew"]["docs_by_group"], "원문 없음", o["renew"]["no_doc"], "낱말 걸림", dict(n_hit), "원문없음·목적 글 걸림", sum(1 for h in hits if h["grp"].startswith("원문없음")))


# ---------------------------------------------------------------- 그 밖: 이중 집계·rm '정'·구간
def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 1.0)
    ph = k / n
    den = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / den
    h = z * ((ph * (1 - ph) / n + z * z / (4 * n * n)) ** 0.5) / den
    return (max(0.0, c - h), min(1.0, c + h))


def cmd_extra():
    from datetime import date
    p = ro(PDB); ix = ro(IDX)
    rm = {r[0]: (r[1] or "") for r in ix.execute("SELECT rcept_no,rm FROM filing_index WHERE report_nm LIKE '%신%탁%'")}
    ev = p.execute("SELECT root_rcept_no,subject_corp_code,event_dt,excl_reason,dup_group FROM event WHERE rule_ver='trust_v1' ORDER BY 1").fetchall()
    res = {}
    val = {}
    for rno, cc, dt, ex, dg in ev:
        F = db_facts(p, rno)
        u = F.get("doc") or F.get("api_latest") or {}
        val[rno] = (u.get("ctr_prc"), u.get("ctr_pd_bgd"), u.get("ctr_pd_edd"), squash(u.get("cs_iv_bk") or "")[:6], "doc" if "doc" in F else "api")
    # rm '정' 과 값 출처
    c = Counter()
    for rno, cc, dt, ex, dg in ev:
        c[("rm정" if "정" in rm.get(rno, "") else "rm빈값", val[rno][4])] += 1
    res["rm_vs_src"] = [[k[0], k[1], n] for k, n in sorted(c.items())]
    # 같은 날 묶음이 진짜 다른 계약인가
    groups = defaultdict(list)
    for rno, cc, dt, ex, dg in ev:
        if dg:
            groups[dg].append(rno)
    same = [g for g, l in groups.items() if len({val[r][:4] for r in l}) < len(l)]
    res["same_day_groups"] = len(groups)
    res["same_day_groups_with_identical_contract"] = same
    res["same_day_kept_amt_vs_sum"] = [[g, val[l[0]][0], sum(val[r][0] or 0 for r in l)] for g, l in sorted(groups.items())]
    # 깨끗한 사건끼리: 같은 회사 · 같은 금액·시작·끝 (다시 낸 같은 계약)
    by = defaultdict(list)
    for rno, cc, dt, ex, dg in ev:
        if not ex:
            by[cc].append((dt, rno))
    dup = []; near = []
    for cc, lst in by.items():
        lst.sort()
        for i, (d1, r1) in enumerate(lst):
            for d2, r2 in lst[i + 1:]:
                g = (date.fromisoformat(d2) - date.fromisoformat(d1)).days
                if val[r1][:3] == val[r2][:3]:
                    dup.append([r1, r2, g, val[r1][0], val[r1][1], val[r1][2]])
                if g <= 7:
                    near.append([r1, r2, g, list(val[r1][:4]), list(val[r2][:4])])
    res["clean_pairs_identical_amt_period"] = dup
    res["clean_pairs_within_7d"] = near
    # 사건일
    res["event_dt_after_rcept_no_date"] = sum(1 for rno, cc, dt, ex, dg in ev if not ex and dt.replace("-", "") > rno[:8])
    res["known_at"] = p.execute("SELECT min(known_at),max(known_at),count(DISTINCT known_at) FROM event").fetchone()
    # 금액 분포(뿌리 값)
    import statistics
    amts = sorted(val[r][0] for r, cc, dt, ex, dg in ev if not ex)
    q = lambda f: amts[int(f * (len(amts) - 1))]
    res["amt"] = dict(n=len(amts), median=statistics.median(amts), p10=q(0.1), p90=q(0.9), lt_1e9=sum(a < 1e9 for a in amts), ge_1e10=sum(a >= 1e10 for a in amts), lt_1e8=sum(a < 1e8 for a in amts))
    days = []
    for r, cc, dt, ex, dg in ev:
        if not ex and val[r][1] and val[r][2]:
            days.append((date.fromisoformat(val[r][2]) - date.fromisoformat(val[r][1])).days)
    res["period"] = dict(n=len(days), le200=sum(d <= 200 for d in days), le370=sum(200 < d <= 370 for d in days), gt370=sum(d > 370 for d in days), neg=sum(d < 0 for d in days))
    res["wilson"] = dict(clean_1_of_60=wilson(1, 60), clean_1_of_40_doc=wilson(1, 40), excl_0_of_30=wilson(0, 30), random_doc_1_of_160=wilson(1, 160),
                         value_0_of_60=wilson(0, 60))
    o = load_out(); o["extra"] = res; save_out(o)
    print(json.dumps(res, ensure_ascii=False, indent=1)[:5000])


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "count"
    {"count": cmd_count, "sample": cmd_sample, "fetch": cmd_fetch, "eye": cmd_eye, "amend": cmd_amend, "renew": cmd_renew, "extra": cmd_extra}[cmd]()
