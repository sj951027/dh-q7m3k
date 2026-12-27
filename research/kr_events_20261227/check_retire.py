# -*- coding: utf-8 -*-
"""check_retire.py — 'retire' 축 파일럿의 독립 재검(2026-12-27 · tag check_retire).

파일럿 스크립트(pilot_retire*.py)를 불러 쓰지 않는다. 색인(kr_events_pilot.db, 읽기 전용)·
pilot_retire.db(읽기 전용)·raw/retire 저장본·calls.log 만 읽는다. DART 호출 0건. 시세 DB 를 열지 않는다.
쓰는 것: out_check_retire.json · out_check_retire_eye.txt (이 폴더 안).
실행: PYTHONIOENCODING=utf-8 python -X utf8 check_retire.py
"""
import collections
import html
import json
import random
import re
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw" / "retire"
SEED = 20261227
OUT = {}


def ro(name):
    return sqlite3.connect(f"file:{(HERE / name).as_posix()}?mode=ro", uri=True)


def norm(t):
    return re.sub(r"[\s·ㆍ・･]+", "", t or "")


def cells(rcept_no):
    p = RAW / f"doc_{rcept_no}.json"
    if not p.exists():
        return None
    d = json.load(open(p, encoding="utf-8"))
    if not isinstance(d, dict) or not d:
        return []
    t = "\n".join(v for v in d.values() if isinstance(v, str))
    t = re.sub(r"(?is)<style.*?</style>", "", t)
    t = re.sub(r"(?i)<br\s*/?>", " / ", t)
    parts = re.split(r"(?i)</t[dh]>", t)
    out = []
    for x in parts:
        x = html.unescape(re.sub(r"<[^>]+>", "", x))
        x = re.sub(r"[\s\xa0]+", " ", x).strip()
        if x:
            out.append(x)
    return out


def num(s):
    s = re.sub(r"[,\s]", "", s or "")
    m = re.fullmatch(r"-?\d+(\.\d+)?", s)
    return float(s) if m else None


def my_parse(cs):
    """내 식 파서: 칸 이름 다음 칸을 값으로 읽는다."""
    r = {}

    def after(pat, start=0):
        for i in range(start, len(cs)):
            if re.search(pat, norm(cs[i])):
                return i
        return -1

    i = after(r"소각할주식의종류와수")
    if i >= 0:
        seg = cs[i:i + 6]
        for j, c in enumerate(seg[:-1]):
            if norm(c).startswith("보통주식") and "n_o" not in r:
                r["n_o"] = num(seg[j + 1])
            if norm(c).startswith("종류주식") and "n_e" not in r:
                r["n_e"] = num(seg[j + 1])
    i = after(r"발행주식총수")
    if i >= 0:
        seg = cs[i:i + 6]
        for j, c in enumerate(seg[:-1]):
            if norm(c).startswith("보통주식") and "t_o" not in r:
                r["t_o"] = num(seg[j + 1])
            if norm(c).startswith("종류주식") and "t_e" not in r:
                r["t_e"] = num(seg[j + 1])
    i = after(r"소각예정금액\(원\)")
    if i >= 0 and i + 1 < len(cs):
        r["amt"] = num(cs[i + 1])
    i = after(r"소각할주식의취득방법")
    if i >= 0 and i + 1 < len(cs):
        r["mth"] = cs[i + 1]
    i = after(r"^\d*\.?소각예정일")
    if i >= 0 and i + 1 < len(cs):
        r["rdt"] = cs[i + 1]
    i = after(r"기타투자판단")
    r["etc"] = cs[i + 1] if i >= 0 and i + 1 < len(cs) else ""
    r["head"] = cs[0] if cs else ""
    return r


# ───────── (1) 색인에서 따로 세기 ─────────
ix = ro("kr_events_pilot.db")
rows = ix.execute("select rcept_no,pblntf_ty,corp_code,corp_name,stock_code,corp_cls,report_nm,rcept_dt,rm "
                  "from filing_index where replace(replace(report_nm,' ',''),char(160),'') like '%소각%'").fetchall()
allso = [dict(zip("rcept_no ty corp_code corp_name stock_code corp_cls report_nm rcept_dt rm".split(), r)) for r in rows]
hit = [r for r in allso if "주식소각결정" in norm(r["report_nm"])]
other = [r for r in allso if "주식소각결정" not in norm(r["report_nm"])]
OUT["idx_title_hit_by_ty"] = dict(collections.Counter(r["ty"] for r in hit))
OUT["idx_other_sogak_titles"] = collections.Counter(re.sub(r"^(\[[^\]]+\])+", "", norm(r["report_nm"])) for r in other).most_common(15)


def cls(r):
    t = norm(r["report_nm"])
    pre = "".join(re.findall(r"\[[^\]]+\]", t[: t.find("주식소각결정")] if "주식소각결정" in t else t))
    body = re.sub(r"\[[^\]]+\]", "", t)
    sub = ("자회사" in body) or ("종속회사" in body)
    if "정정" in pre:
        kind = "amend"
    elif pre == "":
        kind = "orig"
    else:
        kind = "other:" + pre
    return sub, kind, pre


for r in hit:
    r["sub"], r["kind"], r["pre"] = cls(r)
OUT["idx_funnel"] = {
    "title_hit": len(hit),
    "sub_orig": sum(1 for r in hit if r["sub"] and r["kind"] != "amend"),
    "sub_amend": sum(1 for r in hit if r["sub"] and r["kind"] == "amend"),
    "own_amend_by_prefix": dict(collections.Counter(r["pre"] for r in hit if not r["sub"] and r["kind"] == "amend")),
    "own_orig_bare": sum(1 for r in hit if not r["sub"] and r["kind"] == "orig"),
    "own_other_prefix": dict(collections.Counter(r["pre"] for r in hit if not r["sub"] and r["kind"].startswith("other"))),
}
own_orig = [r for r in hit if not r["sub"] and r["kind"] != "amend"]
OUT["idx_own_orig_total"] = len(own_orig)
OUT["idx_own_orig_by_year"] = dict(sorted(collections.Counter(r["rcept_dt"][:4] for r in own_orig).items()))
OUT["idx_withdraw_titles"] = [(r["rcept_no"], r["report_nm"]) for r in hit if re.search("철회|취소", r["report_nm"])]
OUT["idx_suffix_variants"] = collections.Counter(
    re.sub(r"\[[^\]]+\]", "", norm(r["report_nm"])) for r in own_orig).most_common(10)
idx_by_no = {r["rcept_no"]: r for r in hit}

# ───────── pilot DB 읽기 ─────────
pd = ro("pilot_retire.db")
ev = [dict(zip("event_id rule_ver event_kind root corp subj stock code_src event_dt known_at entry dup excl".split(), r[:13]))
      for r in pd.execute("select * from event")]
OUT["db_event_total"] = len(ev)
OUT["db_event_by_excl"] = dict(collections.Counter(e["excl"] or "(clean)" for e in ev))
clean = [e for e in ev if e["excl"] == ""]
OUT["db_clean_by_year"] = dict(sorted(collections.Counter(e["event_dt"][:4] for e in clean).items()))
OUT["db_orig_by_year"] = dict(sorted(collections.Counter(e["event_dt"][:4] for e in ev).items()))
OUT["set_diff_idx_minus_db"] = sorted(set(r["rcept_no"] for r in own_orig) - set(e["root"] for e in ev))[:20]
OUT["set_diff_db_minus_idx"] = sorted(set(e["root"] for e in ev) - set(r["rcept_no"] for r in own_orig))[:20]
OUT["db_filing_not_in_idx_hit"] = pd.execute("select count(*) from filing").fetchone()[0] - len(hit)

facts = collections.defaultdict(dict)
for rn, f, vn, vt, src in pd.execute("select rcept_no,field,val_num,val_text,src from filing_fact"):
    facts[rn][f] = vn if vn is not None else vt
OUT["db_fact_src"] = dict(pd.execute("select src,count(*) from filing_fact group by 1").fetchall())

# ───────── (2-자동) 원공시 1,602건 전부를 내 파서로 다시 읽어 DB 값과 견줌 ─────────
mis = collections.defaultdict(list)
myp = {}
for e in ev:
    cs = cells(e["root"])
    if not cs:
        mis["no_raw"].append(e["root"])
        continue
    m = my_parse(cs)
    myp[e["root"]] = m
    f = facts.get(e["root"], {})
    for a, b in (("n_o", "n_ostk"), ("t_o", "tot_ostk"), ("n_e", "n_estk"), ("t_e", "tot_estk"), ("amt", "amount")):
        x, y = m.get(a), f.get(b)
        if (x or None) != (y or None):
            mis[b].append((e["root"], x, y, e["excl"]))
    if m.get("n_o") and m.get("t_o") and f.get("pct_ostk") is not None:
        if abs(m["n_o"] / m["t_o"] * 100 - f["pct_ostk"]) > 1e-3:
            mis["pct"].append((e["root"], m["n_o"] / m["t_o"] * 100, f["pct_ostk"]))
    # 머리줄의 날짜 = 접수일인가(저장본이 그 접수번호의 글인가)
    hm = re.search(r"\((\d{4})\.(\d{2})\.(\d{2})\)", m["head"])
    if hm and "-".join(hm.groups()) != e["event_dt"]:
        mis["head_date_ne_event_dt"].append((e["root"], m["head"][:60], e["event_dt"]))
    if not hm:
        mis["head_no_date"].append((e["root"], m["head"][:60]))
    if any(re.search(r"정정신고|정정사항|정정전|정정후", norm(c)) for c in cs[:40]):
        mis["root_doc_has_amend_words"].append(e["root"])
    # 내 분류
    ir = idx_by_no.get(e["root"], {})
    konex = "넥" in (ir.get("rm") or "")
    if konex:
        mk = "konex"
    elif m.get("n_o"):
        mk = "common"
    elif m.get("n_e"):
        mk = "class_only"
    else:
        mk = "none"
    m["mk"] = mk
    pk = {"": "common", "konex": "konex", "rcps": "class_only", "pref_treasury": "class_only",
          "other_kind:unknown_common": "common", "same_day_dup": "common"}[e["excl"]]
    if mk != pk:
        mis["class"].append((e["root"], mk, e["excl"]))
    if e["excl"] == "" and m.get("n_e"):
        mis["clean_with_class_shares_too"].append((e["root"], m.get("n_o"), m.get("n_e")))
OUT["auto_compare_mismatch_counts"] = {k: len(v) for k, v in mis.items()}
OUT["auto_compare_mismatch_examples"] = {k: v[:12] for k, v in mis.items()}
OUT["my_clean_if_keep_unknown3"] = sum(1 for e in ev if myp.get(e["root"], {}).get("mk") == "common" and e["excl"] != "same_day_dup")
OUT["clean_kind_dist"] = dict(collections.Counter(facts[e["root"]].get("kind") for e in clean))
OUT["clean_source_dist"] = dict(collections.Counter(facts[e["root"]].get("source") for e in clean))
OUT["clean_pct_over_100_or_null"] = sum(1 for e in clean if facts[e["root"]].get("pct_ostk") is None or facts[e["root"]]["pct_ostk"] > 100)
# 감자·자본금 감소 낱말이 든 깨끗한 사건
capred = []
for e in clean:
    etc = norm(myp.get(e["root"], {}).get("etc", ""))
    if re.search(r"자본금(의)?감소(가|는)?(있|발생)|감자", etc) and not re.search(r"자본금(의)?감소(는|가)?(없|발생하지)", etc):
        capred.append(e["root"])
OUT["clean_with_capital_reduction_words"] = capred[:20]
OUT["clean_with_capital_reduction_words_n"] = len(capred)

# ───────── (3) 정정본 값이 원공시 사건에 붙었나 ─────────
links = pd.execute("select from_rcept_no,link_kind,to_rcept_no,n_candidates,method from filing_link").fetchall()
am = [(a, b) for a, k, b, n, m_ in links if k == "amends" and b]
OUT["links"] = dict(collections.Counter((k, "linked" if b else "unlinked") for a, k, b, n, m_ in links).items().__iter__()) if False else \
    {f"{k}|{'linked' if b else 'unlinked'}": c for (k, b), c in collections.Counter((k, bool(b)) for a, k, b, n, m_ in links).items()}
roots = set(e["root"] for e in ev)
OUT["event_root_is_amend_filing"] = sorted(set(a for a, b in am) & roots)[:10]
chg = same_as_amend_not_doc = 0
susp = []
for a, b in am:
    fa, fb = facts.get(a, {}), facts.get(b, {})
    if b not in roots or not fa.get("n_ostk") or not fb.get("n_ostk"):
        continue
    if fa["n_ostk"] != fb["n_ostk"]:
        chg += 1
        mo = myp.get(b, {}).get("n_o")
        if mo is not None and mo != fb["n_ostk"]:
            susp.append((b, a, mo, fb["n_ostk"], fa["n_ostk"]))
OUT["amend_changes_n_ostk_linked_to_event_root"] = chg
OUT["root_fact_differs_from_root_raw_where_amend_differs"] = susp[:10]
OUT["v_event_fact_rows_not_from_root"] = pd.execute(
    "select count(*) from v_event_fact v join event e on e.event_id=v.event_id "
    "where not exists(select 1 from filing_fact x where x.rcept_no=e.root_rcept_no and x.field=v.field and x.val_num is v.val_num and x.val_text is v.val_text)").fetchone()[0]

# ───────── (4) 사건일·진입 기준·이중 집계 ─────────
bad_dt = [e["root"] for e in ev if e["root"] in idx_by_no and
          e["event_dt"].replace("-", "") != idx_by_no[e["root"]]["rcept_dt"]]
OUT["event_dt_ne_index_rcept_dt"] = len(bad_dt)
OUT["event_dt_ne_rcept_no_prefix"] = sum(1 for e in ev if e["event_dt"].replace("-", "") != e["root"][:8])
OUT["entry_basis"] = dict(collections.Counter(e["entry"] for e in ev))
OUT["event_roots_distinct"] = len(roots)
g = collections.Counter((e["subj"], e["event_dt"]) for e in clean)
OUT["clean_same_corp_same_day_groups"] = sum(1 for v in g.values() if v > 1)
g2 = collections.defaultdict(list)
for e in ev:
    g2[(e["subj"], e["event_dt"])].append(e)
sd = [v for v in g2.values() if len(v) > 1]
OUT["all_same_corp_same_day_groups"] = len(sd)
OUT["same_day_groups_detail"] = [[(x["root"], x["excl"] or "clean", facts[x["root"]].get("n_ostk"), facts[x["root"]].get("n_estk"),
                                   facts[x["root"]].get("source")) for x in v] for v in sd]
pc = {(r[0], r[1]): r for r in pd.execute("select rcept_no,corp_code,prefix_kind,is_sub_filing,is_withdraw,mkt_then,mkt_src from filing_class")}
OUT["event_root_prefix_kinds"] = dict(collections.Counter(pc[(e["root"], e["corp"])][2] for e in ev))
OUT["event_root_is_sub_filing"] = sum(1 for e in ev if pc[(e["root"], e["corp"])][3])
OUT["event_subject_ne_root_corp"] = sum(1 for e in ev if e["subj"] != e["corp"])
OUT["mkt_then_vs_rm"] = dict(collections.Counter(
    f"{pc[(e['root'], e['corp'])][5]}|{''.join(ch for ch in (idx_by_no[e['root']]['rm'] or '') if ch in '유코넥')}|digit{e['root'][8]}"
    for e in ev))
# 가까운 날 같은 회사·같은 수량(정정이 아니라 다시 낸 것일 수 있음)
by_c = collections.defaultdict(list)
for e in clean:
    by_c[e["subj"]].append(e)
near = []
import datetime as _dt
for v in by_c.values():
    v.sort(key=lambda x: x["event_dt"])
    for a, b in zip(v, v[1:]):
        d = (_dt.date.fromisoformat(b["event_dt"]) - _dt.date.fromisoformat(a["event_dt"])).days
        if d <= 10 and facts[a["root"]].get("n_ostk") == facts[b["root"]].get("n_ostk"):
            near.append((a["root"], b["root"], d, facts[a["root"]].get("n_ostk")))
OUT["clean_near_repeat_same_qty_within_10d"] = near
# 자회사 줄과 본인 공시가 둘 다 사건인가(자회사 줄은 사건이 아니어야)
sub_nos = set(r["rcept_no"] for r in hit if r["sub"])
OUT["sub_filings_in_event"] = len(sub_nos & roots)

# ───────── (5) 호출 수 ─────────
tagc = collections.Counter()
st = collections.Counter()
nos = []
for line in open(HERE / "calls.log", encoding="utf-8", errors="replace"):
    p = line.rstrip("\n").split("\t")
    if len(p) < 5:
        continue
    tagc[p[1]] += 1
    if p[1] == "pilot_retire":
        st[(p[2], p[4])] += 1
        try:
            nos.append(json.loads(p[3]).get("rcept_no"))
        except Exception:
            pass
OUT["calls_pilot_retire"] = tagc["pilot_retire"]
OUT["calls_check_retire"] = tagc["check_retire"]
OUT["calls_pilot_retire_by_api_status"] = {f"{a}|{s}": c for (a, s), c in st.items()}
OUT["calls_pilot_retire_distinct_rcept"] = len(set(nos))
OUT["calls_pilot_retire_not_in_title_hit"] = len(set(nos) - set(idx_by_no))
OUT["calls_today_total_lines"] = sum(tagc.values())
files = list(RAW.glob("doc_*.json"))
OUT["raw_files"] = len(files)
OUT["raw_bytes"] = sum(f.stat().st_size for f in files)
OUT["raw_files_not_fetched_by_pilot_tag"] = len(set(f.stem[4:] for f in files) - set(nos))
OUT["db_bytes"] = (HERE / "pilot_retire.db").stat().st_size
OUT["db_filing_doc_status"] = dict(pd.execute("select status,count(*) from filing_doc group by 1").fetchall())

# ───────── (2-눈) 표본 뽑기: 깨끗 60(연도별 5 + 나머지 5) · 제외 30 ─────────
rng = random.Random(SEED)
by_y = collections.defaultdict(list)
for e in sorted(clean, key=lambda x: x["root"]):
    by_y[e["event_dt"][:4]].append(e)
samp = []
for y in sorted(by_y):
    samp += rng.sample(by_y[y], min(5, len(by_y[y])))
rest = [e for e in sorted(clean, key=lambda x: x["root"]) if e not in samp]
samp += rng.sample(rest, 60 - len(samp))
excl = sorted([e for e in ev if e["excl"]], key=lambda x: x["root"])
samp_x = rng.sample(excl, 30)
OUT["sample_clean"] = [e["root"] for e in samp]
OUT["sample_excl"] = [(e["root"], e["excl"]) for e in samp_x]

with open(HERE / "out_check_retire_eye.txt", "w", encoding="utf-8") as fo:
    for tag, lst in (("CLEAN", samp), ("EXCL", samp_x)):
        for k, e in enumerate(lst, 1):
            cs = cells(e["root"]) or []
            ir = idx_by_no[e["root"]]
            f = facts.get(e["root"], {})
            i11 = next((i for i, c in enumerate(cs) if "기타투자판단" in norm(c)), len(cs))
            body = " ¦ ".join(cs[1:i11])
            body = re.sub(r"\d+\. ?(공정거래위원회|자기주식 취득 위탁).*?(?=¦ \d+\.|$)", "", body)
            etc = (cs[i11 + 1] if i11 + 1 < len(cs) else "")[:330]
            fo.write(f"### {tag}{k} {e['root']} {ir['corp_name']} | {ir['report_nm'].strip()} | rm={ir['rm']} | excl={e['excl'] or '-'}\n")
            fo.write(f"DB: kind={f.get('kind')} src={f.get('source')} n_o={f.get('n_ostk')} t_o={f.get('tot_ostk')} pct={f.get('pct_ostk')} "
                     f"n_e={f.get('n_estk')} t_e={f.get('tot_estk')} amt={f.get('amount')} mth={f.get('acq_mth')} rdt={f.get('retire_dt')}\n")
            fo.write(f"DOC: {cs[0][:50] if cs else ''} ¦ {body[:520]}\nETC: {etc}\n\n")

json.dump(OUT, open(HERE / "out_check_retire.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
for k, v in OUT.items():
    if k.startswith("sample_"):
        continue
    print(k, "=", json.dumps(v, ensure_ascii=False, default=str)[:900])

# ───────── 덧붙임: 감자 낱말 8건 글 · 새로 삼 → 뒤에 '가진 것'으로 다시 낸 것 어림 ─────────
ex = {}
for rn in capred:
    etc = myp[rn]["etc"]
    k = [m.start() for m in re.finditer("감자|자본금", etc)]
    ex[rn] = [etc[max(0, i - 40): i + 60] for i in k[:3]]
OUT["capred_snippets"] = ex
follow = []
for v in by_c.values():
    for i, a in enumerate(v):
        if facts[a["root"]].get("source") != "new_buy":
            continue
        for b in v[i + 1:]:
            d = (_dt.date.fromisoformat(b["event_dt"]) - _dt.date.fromisoformat(a["event_dt"])).days
            if d > 400:
                break
            na, nb = facts[a["root"]].get("n_ostk"), facts[b["root"]].get("n_ostk")
            if facts[b["root"]].get("source") == "held" and na and nb and abs(nb - na) / na <= 0.05:
                follow.append((a["root"], b["root"], d, na, nb))
OUT["newbuy_then_held_same_qty_within_400d"] = follow
OUT["newbuy_then_held_same_qty_n"] = len(follow)
json.dump(OUT, open(HERE / "out_check_retire.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
print("capred_snippets =", json.dumps(ex, ensure_ascii=False)[:2500])
print("follow =", follow)
print("same_day =", json.dumps(OUT["same_day_groups_detail"], ensure_ascii=False))
