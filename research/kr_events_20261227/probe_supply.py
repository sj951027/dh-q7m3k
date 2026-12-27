# -*- coding: utf-8 -*-
"""probe_supply.py — 단일판매ㆍ공급계약 체결 축 실측 (kr_events_20261227 · tag probe_supply · 예산 220)

하는 일 (수익률·주가는 계산하지 않는다 · 시세 DB 를 열지 않는다):
  A. 색인(kr_events_pilot.db filing_index, 읽기 전용)에서 제목을 분류해 연도별로 센다.
  B. 표본 원문을 받아(raw/supply/ 에 저장 — 다시 돌리면 다시 받지 않는다) 파서 성공률을 잰다.
  C. 정정 공시가 금액을 바꾸는 비율 · 정정→원공시 연결(같은 회사·제출일)이 색인에서 되는지.
  D. 공시 문턱(매출액 대비 %) 분포 · 대규모법인 표시 · 최근 매출액 기준 연도.
결과: out_probe_supply.json

실행: PYTHONIOENCODING=utf-8 python -X utf8 probe_supply.py            (색인 집계 + 표본 수집 + 파싱)
      PYTHONIOENCODING=utf-8 python -X utf8 probe_supply.py --no-fetch (받아 둔 것만 다시 파싱)
"""
import os, sys, json, re, random, sqlite3
from pathlib import Path
from collections import Counter, defaultdict

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["KR_DART_TAG"] = "probe_supply"
os.environ["KR_DART_BUDGET"] = "220"
import kr_dart

RAW = HERE / "raw" / "supply"
RAW.mkdir(parents=True, exist_ok=True)
DB = HERE / "kr_events_pilot.db"
OUT = HERE / "out_probe_supply.json"
SEED = 20261227
YEARS = ["2016", "2018", "2020", "2022", "2024", "2026"]
DOTS = "ㆍ·・･‧∙•.․"


# ---------------------------------------------------------------- 제목 분류
def classify_title(nm):
    """제목 → (kind, flags). kind: sign(체결)·cancel(해지)·other / flags: 정정·자율·자회사·첨부정정 등"""
    t = re.sub(r"\s+", "", nm)
    t2 = re.sub("[%s]" % re.escape(DOTS), "", t)
    if "단일판매공급계약" not in t2:
        return None
    f = {
        "corr": bool(re.search(r"\[(기재정정|첨부정정|정정)\]", t)) or t.startswith("[기재정정]"),
        "corr_tag": (re.findall(r"\[([^\]]+)\]", t) or [""])[0],
        "volunt": "자율공시" in t,
        "subsid": "자회사의주요경영사항" in t2,
        "sub2": "종속회사의주요경영사항" in t2,
    }
    if "해지" in t2:
        kind = "cancel"
    elif "체결" in t2:
        kind = "sign"
    else:
        kind = "other"
    return kind, f


def index_counts(con):
    rows = con.execute(
        "select rcept_no, pblntf_ty, corp_code, corp_name, stock_code, corp_cls, report_nm, rcept_dt, rm "
        "from filing_index where report_nm like '%공급계약%'").fetchall()
    out = []
    excl = Counter()
    for r in rows:
        c = classify_title(r[6])
        if c is None:
            excl[re.sub(r"\s+", "", re.sub(r"\[[^\]]+\]", "", r[6]))] += 1
            continue
        out.append(dict(rcept_no=r[0], ty=r[1], corp_code=r[2], corp_name=r[3], stock_code=r[4], cls=r[5],
                        nm=r[6].strip(), dt=r[7], rm=(r[8] or "").strip(), kind=c[0], **c[1]))
    return out, excl


# ---------------------------------------------------------------- 원문 받기
def get_doc(rn, fetch=True):
    p = RAW / (rn + ".json")
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    if not fetch:
        return None
    d = kr_dart.document(rn)
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d


# ---------------------------------------------------------------- 파서
def _lab(s):
    return re.sub(r"[\s%s\-]" % re.escape(DOTS), "", s)


def _num(s):
    s = s.replace(",", "").strip()
    m = re.fullmatch(r"-?\d+(\.\d+)?", s)
    return float(s) if m else None


def _date(s):
    m = re.search(r"(\d{4})[-./년]\s*(\d{1,2})[-./월]\s*(\d{1,2})", s)
    return "%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3))) if m else None


def parse_supply(xml_text):
    """원문 한 건 → dict. 못 뽑은 칸은 None. 정정 공시면 corr_* 칸도 채운다."""
    rows = kr_dart.html_to_rows(xml_text)
    o = dict(form=None, contract_name=None, amount=None, recent_sales=None, pct=None, large_corp=None,
             counterparty=None, cp_relation=None, start=None, end=None, contract_date=None,
             withhold_reason=None, withhold_until=None, withheld=None, conditional=None,
             sales_basis_year=None, sales_basis_kind=None,
             is_corr=False, corr_date=None, corr_orig_date=None, corr_reason=None, corr_items=[],
             related=[], cancel_amount=None, cancel_pct=None, cancel_reason=None, cancel_date=None)
    # 1) 정정 머리 표
    main_start = 0
    for i, r in enumerate(rows):
        l = _lab(r[0])
        if l.startswith("정정일자") and len(r) > 1:
            o["is_corr"] = True; o["corr_date"] = _date(r[1])
        elif "정정관련공시서류제출일" in l and len(r) > 1:
            o["corr_orig_date"] = _date(r[1])
        elif l.startswith("3정정사유") and len(r) > 1:
            o["corr_reason"] = r[1]
        elif l.startswith("정정항목"):
            j = i + 1
            while j < len(rows) and len(rows[j]) >= 3:
                o["corr_items"].append(rows[j][:3]); j += 1
        if re.match(r"^1(판매공급계약|해지|계약)", l) and "정정" not in l:
            main_start = i
            break
    body = rows[main_start:]
    sect = ""
    cp_seen = False
    for r in body:
        l0 = _lab(r[0])
        m = re.match(r"^(\d{1,2})(\D.*)$", l0)
        if m:
            sect = m.group(2)
        cells = r
        # 라벨-값 쌍을 행 안에서 훑는다
        for k in range(len(cells) - 1):
            l = _lab(cells[k]); v = cells[k + 1].strip()
            if l in ("체결계약명", "세부내용", "해지계약명") or l.endswith("판매공급계약내용"):
                o["contract_name"] = o["contract_name"] or v
            if l in ("계약금액(원)", "계약금액총액(원)", "계약금액") and o["amount"] is None and not cp_seen:
                o["amount"] = _num(v)
                o["form"] = "kosdaq_new" if "총액" in l else (o["form"] or "basic")
            if l in ("최근매출액(원)", "최근매출액") and o["recent_sales"] is None and not cp_seen:
                o["recent_sales"] = _num(v)
            if l in ("매출액대비(%)", "매출액대비") and o["pct"] is None:
                o["pct"] = _num(v)
            if l == "대규모법인여부":
                o["large_corp"] = v
            if l == "조건부계약여부":
                o["conditional"] = v
            if re.match(r"^\d{1,2}계약상대(방)?$", l):
                o["counterparty"] = v; cp_seen = True
            if l == "회사와의관계":
                o["cp_relation"] = v
            if l == "시작일" and o["start"] is None:
                o["start"] = _date(v) or v
            if l == "종료일" and o["end"] is None:
                o["end"] = _date(v) or v
            if re.match(r"^\d{0,2}계약\(수주\)일(자)?$", l):
                o["contract_date"] = _date(v)
            if l == "유보사유":
                o["withhold_reason"] = v
            if l == "유보기한":
                o["withhold_until"] = v
            if l.endswith("관련공시") and "정정" not in l:
                o["related"] = re.findall(r"(\d{4}-\d{2}-\d{2})", v)
            # 해지 서식
            if l in ("해지금액(원)", "해지금액"):
                o["cancel_amount"] = _num(v)
            if re.match(r"^\d{0,2}해지(주요)?사유$", l):
                o["cancel_reason"] = v
            if l.endswith("해지일자"):
                o["cancel_date"] = _date(v)
    w = [x for x in (o["withhold_reason"], o["withhold_until"]) if x and x not in ("-", "")]
    cp = (o["counterparty"] or "")
    o["withheld"] = bool(w) or ("유보" in cp) or ("비공개" in cp)
    full = " ".join(" ".join(r) for r in body)
    m = re.search(r"(20\d{2}|19\d{2})\s*(?:년도?|사업연도|회계연도|\.12\.31|년\s*말)[^.\n]{0,25}?(연결|별도|개별)", full)
    if not m:
        m2 = re.search(r"(?:최근\s*매출액|매출액)[^.]{0,40}?(20\d{2})\s*년", full)
        if m2:
            o["sales_basis_year"] = int(m2.group(1))
        m3 = re.search(r"(연결|별도|개별)\s*(?:재무제표|기준)", full)
        if m3:
            o["sales_basis_kind"] = m3.group(1)
    else:
        o["sales_basis_year"] = int(m.group(1)); o["sales_basis_kind"] = m.group(2)
    return o


def core_ok(o):
    """핵심 칸: 계약금액·최근 매출액·매출액 대비(%) — 셋 다 숫자면 성공. (유보로 비운 건 따로 센다)"""
    return all(o[k] is not None for k in ("amount", "recent_sales", "pct"))


# ---------------------------------------------------------------- 표본 뽑기
def pick_samples(idx):
    rnd = random.Random(SEED)
    by = defaultdict(list)
    for r in idx:
        if r["ty"] != "I":
            continue
        y = r["dt"][:4]
        if r["kind"] == "sign" and not r["corr"] and not r["subsid"] and not r["sub2"]:
            by[("orig", y, r["cls"] if r["cls"] in ("Y", "K") else "E")].append(r)
        elif r["kind"] == "sign" and r["corr"] and not r["subsid"] and not r["sub2"]:
            by[("corr", y)].append(r)
        elif r["kind"] == "cancel" and not r["corr"]:
            by[("cancel",)].append(r)
        elif r["kind"] == "sign" and (r["subsid"] or r["sub2"]) and not r["corr"]:
            by[("subsid",)].append(r)
    plan = []
    for y in YEARS:                      # 원공시 66건 = 6년 × (코스피 5 · 코스닥 5 · 기타(상폐 등) 1)
        for cls, n in (("Y", 5), ("K", 5), ("E", 1)):
            pool = sorted(by.get(("orig", y, cls), []), key=lambda r: r["rcept_no"])
            plan += [("orig", r) for r in rnd.sample(pool, min(n, len(pool)))]
    for y in YEARS:                      # 정정 48건 = 6년 × 8
        pool = sorted(by.get(("corr", y), []), key=lambda r: r["rcept_no"])
        plan += [("corr", r) for r in rnd.sample(pool, min(8, len(pool)))]
    pool = sorted(by.get(("cancel",), []), key=lambda r: r["rcept_no"])
    plan += [("cancel", r) for r in rnd.sample(pool, min(12, len(pool)))]
    pool = sorted(by.get(("subsid",), []), key=lambda r: r["rcept_no"])
    plan += [("subsid", r) for r in rnd.sample(pool, min(10, len(pool)))]
    return plan


def main():
    fetch = "--no-fetch" not in sys.argv
    con = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    scan = con.execute("select pblntf_ty, min(bgn), max(bgn), count(*) from scan_done group by 1").fetchall()
    idx, excl = index_counts(con)
    res = {"scan_done": scan, "excluded_titles_top": excl.most_common(15)}

    # ---- A. 연도별 건수
    tab = defaultdict(Counter)
    for r in idx:
        y = r["dt"][:4]
        if r["ty"] != "I":
            tab[y]["not_I_" + r["ty"]] += 1
            continue
        if r["kind"] == "sign":
            base = "sign_corr" if r["corr"] else "sign_orig"
            tab[y][base] += 1
            if r["volunt"]: tab[y][base + "_volunt"] += 1
            if r["subsid"] or r["sub2"]: tab[y][base + "_subsid"] += 1
            if not r["corr"] and not r["subsid"] and not r["sub2"]:
                tab[y]["clean_orig_own"] += 1
                tab[y]["clean_orig_own_" + r["cls"]] += 1
                if "정" in r["rm"]: tab[y]["clean_orig_later_corrected(rm정)"] += 1
        elif r["kind"] == "cancel":
            tab[y]["cancel_corr" if r["corr"] else "cancel_orig"] += 1
        else:
            tab[y]["other"] += 1
    res["by_year"] = {y: dict(tab[y]) for y in sorted(tab)}
    tot = Counter()
    for y in tab: tot.update(tab[y])
    res["total"] = dict(tot)
    res["corr_tags"] = Counter(r["corr_tag"] for r in idx if r["corr"]).most_common(10)
    dots = Counter()
    for r in idx:
        m = re.search(r"단일판매(.{0,2}?)공급", r["nm"])
        if m: dots[m.group(1)] += 1
    res["dot_variants"] = [[k, [hex(ord(c)) for c in k], v] for k, v in dots.most_common()]
    # 같은 회사가 같은 날 낸 깨끗한 원공시가 여러 건인 비율(한 날 여러 계약)
    cnt = Counter((r["corp_code"], r["dt"]) for r in idx
                  if r["ty"] == "I" and r["kind"] == "sign" and not r["corr"] and not r["subsid"] and not r["sub2"])
    res["same_corp_same_day"] = {"keys": len(cnt), "keys_multi": sum(1 for v in cnt.values() if v > 1),
                                 "filings_in_multi": sum(v for v in cnt.values() if v > 1)}
    corps = Counter(r["corp_code"] for r in idx
                    if r["ty"] == "I" and r["kind"] == "sign" and not r["corr"] and not r["subsid"] and not r["sub2"])
    top = sorted(corps.values(), reverse=True)
    res["corp_concentration"] = {"n_corps": len(corps), "n_filings": sum(top),
                                 "top10pct_corps_share": round(sum(top[:max(1, len(top) // 10)]) / max(1, sum(top)), 3),
                                 "corps_with_1": sum(1 for v in top if v == 1)}

    # ---- B. 표본 원문
    plan = pick_samples(idx)
    by_no = defaultdict(list)       # (corp_code, dt) → 색인의 공급계약 공시들 (정정 연결용)
    for r in idx:
        by_no[(r["corp_code"], r["dt"])].append(r)
    samples = []
    stopped = None
    for grp, r in plan:
        try:
            d = get_doc(r["rcept_no"], fetch)
        except kr_dart.BudgetError as e:
            stopped = str(e); break
        if d is None:
            continue
        if not d:
            samples.append(dict(grp=grp, rcept_no=r["rcept_no"], dt=r["dt"], cls=r["cls"], nm=r["nm"], nodoc=True))
            continue
        txt = max(d.values(), key=len)
        o = parse_supply(txt)
        o.update(grp=grp, rcept_no=r["rcept_no"], dt=r["dt"], cls=r["cls"], corp=r["corp_name"], nm=r["nm"],
                 rm=r["rm"], nfiles=len(d), nbytes=len(txt), nodoc=False,
                 has_rcept_no_in_body=bool(re.search(r"(?<!\d)20\d{12}(?!\d)", re.sub(r"<[^>]+>", " ", txt))))
        # 정정 → 원공시 연결: 같은 회사가 '정정관련 공시서류제출일'에 낸 공급계약 공시가 색인에 몇 건인가
        if o["is_corr"] and o["corr_orig_date"]:
            k = (r["corp_code"], o["corr_orig_date"].replace("-", ""))
            cands = [x for x in by_no.get(k, []) if x["rcept_no"] != r["rcept_no"]]
            o["link_cands"] = len(cands)
            o["link_cands_orig"] = sum(1 for x in cands if not x["corr"])
        samples.append(o)
    res["budget_stop"] = stopped
    res["dart_calls_used_by_tag"] = kr_dart.used()

    def rate(xs, f):
        xs = list(xs)
        return {"n": len(xs), "ok": sum(1 for x in xs if f(x))}

    got = [s for s in samples if not s.get("nodoc")]
    res["nodoc"] = [s["rcept_no"] for s in samples if s.get("nodoc")]
    orig = [s for s in got if s["grp"] == "orig"]
    corr = [s for s in got if s["grp"] == "corr"]
    canc = [s for s in got if s["grp"] == "cancel"]
    subs = [s for s in got if s["grp"] == "subsid"]
    fields = ["contract_name", "amount", "recent_sales", "pct", "counterparty", "start", "end", "contract_date",
              "large_corp", "sales_basis_year"]
    res["parse_orig"] = {"core3": rate(orig, core_ok),
                         "by_field": {f: rate(orig, lambda s, f=f: s[f] is not None) for f in fields},
                         "by_year_core3": {y: rate([s for s in orig if s["dt"][:4] == y], core_ok) for y in YEARS},
                         "by_cls_core3": {c: rate([s for s in orig if s["cls"] == c], core_ok) for c in "YKE"},
                         "withheld": rate(orig, lambda s: s["withheld"]),
                         "conditional_yes": rate(orig, lambda s: (s["conditional"] or "") == "해당"),
                         "form": Counter(s["form"] for s in orig).most_common(),
                         "bytes_avg": round(sum(s["nbytes"] for s in orig) / max(1, len(orig)))}
    res["parse_corr"] = {"core3": rate(corr, core_ok), "linked_head": rate(corr, lambda s: s["corr_orig_date"] is not None)}
    res["parse_subsid"] = {"core3": rate(subs, core_ok)}
    res["parse_cancel"] = {"n": len(canc),
                           "cancel_amount": rate(canc, lambda s: s["cancel_amount"] is not None),
                           "cancel_reason": rate(canc, lambda s: s["cancel_reason"] is not None)}

    # 파서 자기 점검: 금액/매출 ×100 과 공시된 % 가 맞는가(±0.15%p 또는 상대 3%)
    def pct_consistent(s):
        if not core_ok(s) or not s["recent_sales"]:
            return False
        calc = s["amount"] / s["recent_sales"] * 100
        return abs(calc - s["pct"]) <= max(0.15, 0.03 * abs(s["pct"]))
    res["pct_selfcheck_orig"] = rate([s for s in orig if core_ok(s)], pct_consistent)
    res["pct_selfcheck_fail"] = [dict(rcept_no=s["rcept_no"], amount=s["amount"], sales=s["recent_sales"], pct=s["pct"])
                                 for s in orig if core_ok(s) and not pct_consistent(s)]

    # ---- C. 정정이 무엇을 바꾸나
    def corr_kind(s):
        t = _lab(" ".join(" ".join(x) for x in s["corr_items"])) + _lab(s["corr_reason"] or "")
        items = _lab(" ".join(x[0] for x in s["corr_items"]))
        k = set()
        if "계약금액" in items or "매출액대비" in items or "금액" in _lab(s["corr_reason"] or ""):
            k.add("amount")
        if "계약기간" in items or "종료일" in items or "시작일" in items or "기간" in _lab(s["corr_reason"] or "") \
                or "납기" in _lab(s["corr_reason"] or ""):
            k.add("period")
        if "계약상대" in items or "유보" in items or "유보" in _lab(s["corr_reason"] or ""):
            k.add("counterparty_or_withhold")
        return k or {"other"}
    ck = Counter()
    for s in corr:
        for k in corr_kind(s):
            ck[k] += 1
    res["corr_what_changes"] = {"n": len(corr), **dict(ck)}
    res["corr_link"] = {"n": len(corr),
                        "has_orig_date": sum(1 for s in corr if s["corr_orig_date"]),
                        "exactly_1_cand": sum(1 for s in corr if s.get("link_cands") == 1),
                        "0_cand": sum(1 for s in corr if s.get("link_cands") == 0),
                        "2plus_cand": sum(1 for s in corr if (s.get("link_cands") or 0) >= 2),
                        "body_has_rcept_no": sum(1 for s in got if s["has_rcept_no_in_body"]),
                        "body_n": len(got),
                        "related_dates_present": sum(1 for s in got if s["related"])}
    # 정정의 '정정일자 − 계약일자' 간격(일): 오래된 계약을 고치는 정도
    from datetime import date
    def dd(a, b):
        try:
            return (date.fromisoformat(a) - date.fromisoformat(b)).days
        except Exception:
            return None
    gaps = sorted(x for x in (dd(s["dt"][:4] + "-" + s["dt"][4:6] + "-" + s["dt"][6:], s["contract_date"])
                              for s in corr if s["contract_date"]) if x is not None)
    res["corr_gap_days_filing_minus_contract"] = {"n": len(gaps), "median": gaps[len(gaps) // 2] if gaps else None,
                                                  "over_365": sum(1 for g in gaps if g > 365)}
    gaps_o = sorted(x for x in (dd(s["dt"][:4] + "-" + s["dt"][4:6] + "-" + s["dt"][6:], s["contract_date"])
                                for s in orig if s["contract_date"]) if x is not None)
    res["orig_gap_days_filing_minus_contract"] = {"n": len(gaps_o), "dist": dict(Counter(
        "0" if g == 0 else "1" if g == 1 else "2-4" if g <= 4 else "5-30" if g <= 30 else ">30" if g > 30 else "<0"
        for g in gaps_o))}

    # ---- D. 문턱·편향
    def bucket(p):
        return "<2.5" if p < 2.5 else "2.5-5" if p < 5 else "5-10" if p < 10 else "10-20" if p < 20 else \
               "20-50" if p < 50 else ">=50"
    thr = defaultdict(Counter)
    for s in orig:
        if s["pct"] is not None:
            thr[s["cls"]][bucket(s["pct"])] += 1
            if "(자율공시)" in s["nm"].replace(" ", ""): thr[s["cls"]]["volunt"] += 1
    res["pct_buckets_orig"] = {k: dict(v) for k, v in thr.items()}
    res["large_corp_values"] = Counter((s["cls"], s["large_corp"]) for s in orig).most_common()
    res["sales_basis_lag_years"] = Counter(
        (int(s["dt"][:4]) - s["sales_basis_year"]) if s["sales_basis_year"] else None for s in orig).most_common()
    res["sales_basis_by_month"] = Counter(
        ("Q1" if s["dt"][4:6] in ("01", "02", "03") else "Q2-4", (int(s["dt"][:4]) - s["sales_basis_year"])
         if s["sales_basis_year"] else None) for s in orig).most_common()
    res["samples"] = [{k: v for k, v in s.items() if k not in ("corr_items",)} | {"corr_items": s.get("corr_items", [])[:4]}
                      for s in samples]
    res["counter_keys_note"] = "tuple keys stringified"
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    brief = {k: v for k, v in res.items() if k != "samples"}
    print(json.dumps(brief, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
