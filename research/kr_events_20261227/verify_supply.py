# -*- coding: utf-8 -*-
"""verify_supply.py — probe_supply(단일판매ㆍ공급계약) 주장 반박 검증 (tag verify_supply · 예산 70)

수익률·주가는 계산하지 않는다 · 시세 DB 를 열지 않는다 · 색인은 읽기 전용.
  1부(호출 0): 색인을 내 분류기로 다시 세고, 실측자의 like '%공급계약%' 가 놓치는 제목을 찾는다.
  2부(호출): 실측자가 안 쓴 접수번호(홀수 해 + 2016·2017)로 원문을 받아 파서·미래 참조 주장을 다시 본다.
실행: PYTHONIOENCODING=utf-8 python -X utf8 verify_supply.py [--no-fetch]
"""
import os, sys, json, re, random, sqlite3
from pathlib import Path
from collections import Counter, defaultdict
from datetime import date

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import probe_supply as ps            # 실측자의 파서를 그대로 시험한다(가져오면 tag 를 바꾸므로 아래에서 다시 넣는다)
os.environ["KR_DART_TAG"] = "verify_supply"
os.environ["KR_DART_BUDGET"] = "70"
import kr_dart

RAW = HERE / "raw" / "verify_supply"
RAW.mkdir(parents=True, exist_ok=True)
DB = HERE / "kr_events_pilot.db"
OUT = HERE / "out_verify_supply.json"
FETCH = "--no-fetch" not in sys.argv
USED_BY_PROBER = {p.stem for p in (HERE / "raw" / "supply").glob("*.json")}
res = {}


def norm(t):
    return re.sub(r"[^0-9A-Za-z가-힣\[\]\(\)]", "", t)


def my_class(nm):
    t = norm(nm)
    if "단일판매" not in t and "공급계약" not in t:
        return None
    d = dict(is_supply="단일판매공급계약" in t,
             corr=bool(re.search(r"\[[^\]]*정정[^\]]*\]", t)),
             tags=re.findall(r"\[([^\]]+)\]", t),
             subsid=("자회사" in t or "종속회사" in t),
             volunt="자율공시" in t,
             sign="체결" in t, cancel="해지" in t)
    return d


# =============================================================== 1부: 색인
con = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
cols = [r[1] for r in con.execute("pragma table_info(filing_index)")]
res["cols"] = cols
res["scan_done"] = con.execute("select pblntf_ty, min(bgn), max(bgn), count(*) from scan_done group by 1").fetchall()
res["dup_rcept_no"] = con.execute(
    "select count(*) from (select rcept_no from filing_index group by 1 having count(*)>1)").fetchone()[0]
rows = con.execute(
    "select rcept_no, pblntf_ty, corp_code, corp_name, stock_code, corp_cls, report_nm, rcept_dt, rm "
    "from filing_index where report_nm like '%단일%판매%' or report_nm like '%공급%계약%' "
    "or report_nm like '%판매%공급%'").fetchall()
res["wide_rows"] = len(rows)
idx = []
missed_by_prober_like = Counter()
not_supply = Counter()
for r in rows:
    c = my_class(r[6])
    if c is None:
        continue
    rec = dict(rcept_no=r[0], ty=r[1], corp_code=r[2], corp=r[3], stock=(r[4] or "").strip(), cls=r[5],
               nm=r[6].strip(), dt=r[7], rm=(r[8] or "").strip(), **c)
    if not c["is_supply"]:
        not_supply[re.sub(r"\[[^\]]+\]", "", norm(r[6]))[:40]] += 1
        continue
    if "공급계약" not in r[6]:
        missed_by_prober_like[r[6].strip()] += 1
    idx.append(rec)
res["not_supply_titles_top"] = not_supply.most_common(12)
res["supply_titles_missed_by_like_공급계약"] = missed_by_prober_like.most_common(20)
res["supply_rows_by_ty"] = Counter(r["ty"] for r in idx).most_common()
I = [r for r in idx if r["ty"] == "I"]


def clean(r):
    return r["sign"] and not r["cancel"] and not r["corr"] and not r["subsid"]


C = [r for r in I if clean(r)]
res["clean_orig_total"] = len(C)
res["clean_by_cls"] = Counter(r["cls"] for r in C).most_common()
res["clean_by_year"] = dict(sorted(Counter(r["dt"][:4] for r in C).items()))
res["clean_by_year_cls"] = {y: dict(Counter(r["cls"] for r in C if r["dt"][:4] == y)) for y in ("2016", "2017", "2024", "2026")}
res["clean_n_corps"] = len({r["corp_code"] for r in C})
res["clean_rm_정"] = sum(1 for r in C if "정" in r["rm"])
res["rm_values_clean"] = Counter(r["rm"] for r in C).most_common(8)
res["sign_orig_incl_subsid"] = sum(1 for r in I if r["sign"] and not r["cancel"] and not r["corr"])
res["sign_subsid_orig"] = sum(1 for r in I if r["sign"] and not r["cancel"] and not r["corr"] and r["subsid"])
res["sign_corr"] = sum(1 for r in I if r["sign"] and not r["cancel"] and r["corr"])
res["cancel_orig"] = sum(1 for r in I if r["cancel"] and not r["corr"])
res["cancel_corr"] = sum(1 for r in I if r["cancel"] and r["corr"])
res["sign_and_cancel_both"] = [r["nm"] for r in I if r["sign"] and r["cancel"]][:10]
res["neither_sign_nor_cancel"] = Counter(re.sub(r"\[[^\]]+\]", "", norm(r["nm"])) for r in I
                                         if not r["sign"] and not r["cancel"]).most_common(10)
res["tags_all"] = Counter(t for r in I for t in r["tags"]).most_common(10)
vol = {}
for y in ("2016", "2017", "2020", "2024", "2026"):
    so = [r for r in I if r["sign"] and not r["cancel"] and not r["corr"] and r["dt"][:4] == y]
    cl = [r for r in so if not r["subsid"]]
    vol[y] = dict(sign_orig=len(so), volunt=sum(1 for r in so if r["volunt"]),
                  clean=len(cl), clean_volunt=sum(1 for r in cl if r["volunt"]))
res["volunt_by_year"] = vol
res["clean_volunt_total"] = sum(1 for r in C if r["volunt"])
res["sign_orig_volunt_total"] = sum(1 for r in I if r["sign"] and not r["cancel"] and not r["corr"] and r["volunt"])
# 미래 참조·누락 점검(색인만)
res["rcept_dt_ne_rcept_no_date"] = sum(1 for r in I if r["dt"] != r["rcept_no"][:8])
res["clean_no_stock_code"] = sum(1 for r in C if not r["stock"])
res["clean_E_no_stock_code"] = sum(1 for r in C if r["cls"] == "E" and not r["stock"])
res["rcept_no_digit9_by_cls"] = {c: dict(Counter(r["rcept_no"][8] for r in C if r["cls"] == c)) for c in "YKNE"}
# 같은 회사·같은 날 원공시와 정정이 함께 나온 날(원공시를 그날 바로 고친 것) · 제목만으로는 못 가르는 중복
cd = defaultdict(list)
for r in I:
    cd[(r["corp_code"], r["dt"])].append(r)
res["clean_same_day_has_corr"] = sum(1 for r in C if any(x["corr"] and x["sign"] for x in cd[(r["corp_code"], r["dt"])]))
# 자회사 공시가 같은 날 자회사 자신의 공시와 겹치는지는 제목으로 못 본다 — 건수만
# 한 달 건수 어림 점검: 2016-01, 2017-06 의 I 전체 건수
res["I_month_counts"] = {m: con.execute("select count(*) from filing_index where pblntf_ty='I' and rcept_dt like ?",
                                        (m + "%",)).fetchone()[0] for m in ("201601", "201706", "202612")}
res["I_max_dt"] = con.execute("select max(rcept_dt) from filing_index where pblntf_ty='I'").fetchone()[0]

# =============================================================== 2부: 원문
rnd = random.Random(977)


def pool(pred):
    return sorted([r for r in I if pred(r) and r["rcept_no"] not in USED_BY_PROBER], key=lambda r: r["rcept_no"])


plan = []
for y, spec in (("2016", (("Y", 2), ("K", 2), ("E", 1))), ("2017", (("Y", 2), ("K", 2), ("E", 1))),
                ("2019", (("Y", 1), ("K", 1), ("E", 1))), ("2021", (("Y", 1), ("K", 1), ("E", 1))),
                ("2023", (("Y", 1), ("K", 1), ("E", 1))), ("2025", (("Y", 1), ("K", 2)))):
    for cls, n in spec:
        p = pool(lambda r: clean(r) and r["dt"][:4] == y and r["cls"] == cls)
        plan += [("orig", r) for r in rnd.sample(p, min(n, len(p)))]
for y in ("2017", "2019", "2021", "2023", "2025", "2017"):      # 1~3월 공시(매출 기준 연도 주장 확인용)
    chosen = {r["rcept_no"] for _, r in plan}
    p = [r for r in pool(lambda r: clean(r) and r["dt"][:4] == y and r["dt"][4:6] in ("01", "02", "03"))
         if r["rcept_no"] not in chosen]
    plan += [("orig_q1", r) for r in rnd.sample(p, 1)]
for y, n in (("2016", 2), ("2017", 3), ("2019", 2), ("2021", 2), ("2023", 2), ("2025", 1)):
    p = pool(lambda r: r["sign"] and not r["cancel"] and r["corr"] and not r["subsid"] and r["dt"][:4] == y)
    plan += [("corr", r) for r in rnd.sample(p, n)]
p = pool(lambda r: r["cancel"] and not r["corr"] and r["dt"][:4] in ("2016", "2017"))
plan += [("cancel", r) for r in rnd.sample(p, 3)]
p = pool(lambda r: r["cancel"] and not r["corr"] and r["dt"][:4] in ("2019", "2021", "2023", "2025"))
plan += [("cancel", r) for r in rnd.sample(p, 3)]
p = pool(lambda r: r["sign"] and not r["cancel"] and not r["corr"] and r["subsid"])
plan += [("subsid", r) for r in rnd.sample(p, 4)]
# 제목이 흔한 꼴이 아닌 것(점 없음·공백·다른 점)
p = pool(lambda r: clean(r) and "단일판매ㆍ공급계약" not in r["nm"].replace(" ", ""))
plan += [("odd_title", r) for r in rnd.sample(p, min(4, len(p)))]
res["plan_n"] = Counter(g for g, _ in plan).most_common()


def get_doc(rn):
    f = RAW / (rn + ".json")
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    if not FETCH:
        return None
    d = kr_dart.document(rn)
    f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d


def my_core(rows):
    """실측자 파서와 따로 — 라벨에 낱말이 들어 있고 바로 옆 칸이 숫자인 첫 행."""
    out = {}
    for key, want in (("amount", "계약금액"), ("recent_sales", "최근매출액"), ("pct", "매출액대비")):
        for r in rows:
            for k in range(len(r) - 1):
                l = re.sub(r"\s", "", r[k])
                if want in l and "상대" not in l and "정정" not in l:
                    v = r[k + 1].replace(",", "").strip()
                    if re.fullmatch(r"-?\d+(\.\d+)?", v):
                        out.setdefault(key, float(v))
            if key in out:
                break
    return out


def dd(a, b):
    try:
        return (date.fromisoformat(a) - date.fromisoformat(b)).days
    except Exception:
        return None


by_cd = defaultdict(list)
for r in idx:
    by_cd[(r["corp_code"], r["dt"])].append(r)
samples = []
stopped = None
try:
    # 2016·2017 하루치 list.json 을 직접 불러 색인과 맞는지(색인이 10년 전을 빠뜨리지 않았나)
    live = {}
    for day in ("20160317", "20170914"):
        got, page = [], 1
        while FETCH:
            js = kr_dart.api("list", bgn_de=day, end_de=day, pblntf_ty="I", last_reprt_at="N", page_no=page, page_count=100)
            got += js.get("list", []) or []
            if page >= int(js.get("total_page", 1) or 1):
                break
            page += 1
        if FETCH:
            n_idx = con.execute("select count(*) from filing_index where pblntf_ty='I' and rcept_dt=?", (day,)).fetchone()[0]
            sup_live = sorted(x["rcept_no"] for x in got if "단일판매공급계약" in norm(x["report_nm"]))
            sup_idx = sorted(r["rcept_no"] for r in I if r["dt"] == day)
            live[day] = dict(live_total=len(got), index_total=n_idx, live_supply=len(sup_live), index_supply=len(sup_idx),
                             same_set=sup_live == sup_idx, keys=sorted(got[0].keys()) if got else [])
    res["live_vs_index"] = live
    for grp, r in plan:
        d = get_doc(r["rcept_no"])
        if d is None:
            continue
        if not d:
            samples.append(dict(grp=grp, rcept_no=r["rcept_no"], dt=r["dt"], cls=r["cls"], nm=r["nm"], nodoc=True))
            continue
        txt = max(d.values(), key=len)
        o = ps.parse_supply(txt)
        rws = kr_dart.html_to_rows(txt)
        mine = my_core(rws)
        o.update(grp=grp, rcept_no=r["rcept_no"], dt=r["dt"], cls=r["cls"], corp=r["corp"], nm=r["nm"], rm=r["rm"],
                 nfiles=len(d), nbytes=len(txt), nodoc=False, mine=mine,
                 has_rn=bool(re.search(r"(?<!\d)20\d{12}(?!\d)", re.sub(r"<[^>]+>", " ", txt))),
                 eye=[x for x in rws if re.search(r"계약\s*금액|최근\s*매출액|매출액\s*대비|계약\s*상대|수주\)|시작일|종료일|"
                                                  r"유보|해지|정정관련|정정일자|대규모", " ".join(x[:1]))][:22])
        iso = "%s-%s-%s" % (r["dt"][:4], r["dt"][4:6], r["dt"][6:])
        o["gap"] = dd(iso, o["contract_date"]) if o["contract_date"] else None
        if o["is_corr"] and o["corr_orig_date"]:
            k = (r["corp_code"], o["corr_orig_date"].replace("-", ""))
            cands = [x for x in by_cd.get(k, []) if x["rcept_no"] != r["rcept_no"]]
            o["link_cands"] = len(cands)
            o["link_cands_orig"] = sum(1 for x in cands if not x["corr"])
            o["link_date_before_2016"] = o["corr_orig_date"] < "2016-01-01"
        samples.append(o)
except kr_dart.BudgetError as e:
    stopped = str(e)
res["budget_stop"] = stopped
res["calls_used"] = kr_dart.used()

got = [s for s in samples if not s.get("nodoc")]
res["nodoc"] = [s["rcept_no"] for s in samples if s.get("nodoc")]


def core_ok(o):
    return all(o[k] is not None for k in ("amount", "recent_sales", "pct"))


def pct_ok(s):
    if not core_ok(s) or not s["recent_sales"]:
        return False
    calc = s["amount"] / s["recent_sales"] * 100
    return abs(calc - s["pct"]) <= max(0.15, 0.03 * abs(s["pct"]))


def agree(s):
    return all(s["mine"].get(k) == s[k] for k in ("amount", "recent_sales", "pct"))


O = [s for s in got if s["grp"] in ("orig", "orig_q1", "odd_title")]
res["orig_n"] = len(O)
res["orig_core3"] = sum(1 for s in O if core_ok(s))
res["orig_core3_by_year"] = {y: [sum(1 for s in O if s["dt"][:4] == y and core_ok(s)), sum(1 for s in O if s["dt"][:4] == y)]
                             for y in sorted({s["dt"][:4] for s in O})}
res["orig_core3_fail"] = [dict(rcept_no=s["rcept_no"], corp=s["corp"], nm=s["nm"], amount=s["amount"],
                               sales=s["recent_sales"], pct=s["pct"], mine=s["mine"], withheld=s["withheld"]) for s in O if not core_ok(s)]
res["orig_pct_selfcheck"] = [sum(1 for s in O if pct_ok(s)), sum(1 for s in O if core_ok(s))]
res["orig_pct_selfcheck_fail"] = [dict(rcept_no=s["rcept_no"], amount=s["amount"], sales=s["recent_sales"], pct=s["pct"])
                                  for s in O if core_ok(s) and not pct_ok(s)]
res["orig_two_parsers_agree"] = [sum(1 for s in O if agree(s)), len(O)]
res["orig_two_parsers_disagree"] = [dict(rcept_no=s["rcept_no"], theirs=[s["amount"], s["recent_sales"], s["pct"]], mine=s["mine"])
                                    for s in O if not agree(s)]
for f in ("contract_name", "counterparty", "start", "end", "contract_date", "large_corp", "sales_basis_year"):
    res["orig_field_" + f] = sum(1 for s in O if s[f] is not None)
res["orig_gap_dist"] = Counter("none" if s["gap"] is None else "<0" if s["gap"] < 0 else str(s["gap"]) if s["gap"] <= 1 else
                               "2-4" if s["gap"] <= 4 else "5-30" if s["gap"] <= 30 else ">30" for s in O).most_common()
res["orig_gap_outliers"] = [dict(rcept_no=s["rcept_no"], dt=s["dt"], contract_date=s["contract_date"], gap=s["gap"], corp=s["corp"])
                            for s in O if s["gap"] is None or s["gap"] < 0 or s["gap"] > 4]
res["orig_withheld"] = [sum(1 for s in O if s["withheld"]), len(O)]
res["orig_withheld_with_amount"] = sum(1 for s in O if s["withheld"] and s["amount"] is not None)
res["orig_forms"] = Counter(s["form"] for s in O).most_common()
res["orig_sales_lag"] = Counter((int(s["dt"][:4]) - s["sales_basis_year"]) if s["sales_basis_year"] else None for s in O).most_common()
res["orig_sales_lag_q1"] = Counter((int(s["dt"][:4]) - s["sales_basis_year"]) if s["sales_basis_year"] else None
                                   for s in O if s["dt"][4:6] in ("01", "02", "03")).most_common()
res["q1_detail"] = [dict(rcept_no=s["rcept_no"], dt=s["dt"], basis_year=s["sales_basis_year"]) for s in O if s["dt"][4:6] in ("01", "02", "03")]
CR = [s for s in got if s["grp"] == "corr"]
res["corr_n"] = len(CR)
res["corr_core3"] = sum(1 for s in CR if core_ok(s))
res["corr_is_corr_flag"] = sum(1 for s in CR if s["is_corr"])
res["corr_has_orig_date"] = sum(1 for s in CR if s["corr_orig_date"])
gaps = sorted(s["gap"] for s in CR if s["gap"] is not None)
res["corr_gap"] = dict(n=len(gaps), median=gaps[len(gaps) // 2] if gaps else None, over_365=sum(1 for g in gaps if g > 365),
                       le_4=sum(1 for g in gaps if g <= 4), all=gaps)
res["corr_link"] = dict(one=sum(1 for s in CR if s.get("link_cands") == 1), zero=sum(1 for s in CR if s.get("link_cands") == 0),
                        many=sum(1 for s in CR if (s.get("link_cands") or 0) >= 2),
                        zero_pre2016=sum(1 for s in CR if s.get("link_cands") == 0 and s.get("link_date_before_2016")))
res["corr_items"] = [dict(rcept_no=s["rcept_no"], items=[x[0][:30] for x in s["corr_items"]][:5], reason=(s["corr_reason"] or "")[:60])
                     for s in CR]
res["body_has_rcept_no"] = [sum(1 for s in got if s["has_rn"]), len(got)]
res["body_has_rcept_no_which"] = [s["rcept_no"] for s in got if s["has_rn"]]
CA = [s for s in got if s["grp"] == "cancel"]
res["cancel"] = dict(n=len(CA), amount=sum(1 for s in CA if s["cancel_amount"] is not None),
                     reason=sum(1 for s in CA if s["cancel_reason"] is not None),
                     by=[(s["rcept_no"], s["cancel_amount"], bool(s["cancel_reason"])) for s in CA])
SB = [s for s in got if s["grp"] == "subsid"]
res["subsid"] = dict(n=len(SB), core3=sum(1 for s in SB if core_ok(s)))
res["bytes_avg_all"] = round(sum(s["nbytes"] for s in got) / max(1, len(got)))
res["nfiles"] = Counter(s["nfiles"] for s in got).most_common()
res["samples"] = [{k: v for k, v in s.items() if k not in ("corr_items", "eye")} for s in samples]
res["eye"] = {s["rcept_no"]: dict(grp=s["grp"], dt=s["dt"], corp=s["corp"], nm=s["nm"],
                                  parsed=[s["amount"], s["recent_sales"], s["pct"], s["counterparty"], s["contract_date"], s["start"], s["end"]],
                                  rows=s["eye"]) for s in got}
OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
brief = {k: v for k, v in res.items() if k not in ("samples", "eye")}
print(json.dumps(brief, ensure_ascii=False, indent=1, default=str))
