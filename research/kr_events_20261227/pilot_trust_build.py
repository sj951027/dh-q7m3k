# -*- coding: utf-8 -*-
"""pilot_trust_build.py — pilot_trust.py 의 build 단계(호출 0): 원문 파싱 → 사슬 연결 → pilot_trust.db 적재 → 집계.

수익률·주가 없음. 시세 DB 를 열지 않는다. 스키마(schema.sql)는 읽기만 — 거부되면 고치지 않고 schema_fit 에 적는다.
"""
import hashlib
import html as _h
import json
import re
import sqlite3
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pilot_trust as P  # noqa: E402

ATTACH = ("첨부정정", "첨부추가")
FIELDS = [("ctr_prc", "원", "신탁 계약 금액"), ("ctr_pd_bgd", "날짜", "계약 기간 시작"), ("ctr_pd_edd", "날짜", "계약 기간 끝"),
          ("ctr_pp", "글", "계약 목적 원문"), ("pp_class", "글", "목적 분류(파서가 만든 값)"), ("ctr_cns_int", "글", "계약 체결 기관"),
          ("ctr_cns_prd", "날짜", "계약 체결 예정일"), ("bddd", "날짜", "이사회 결의일"), ("cs_iv_bk", "글", "위탁 투자중개업자"),
          ("aq_wtn_div_ostk", "주", "계약 전 자기주식(배당가능범위 내 · 보통주)"), ("aq_wtn_div_ostk_rt", "%", "〃 비율"),
          ("aqpln_stk_ostk", "주", "취득 예정 주식(보통주 · 2026 새 서식 원문에만)")]


def utc(ts=None):
    d = datetime.now(timezone.utc) if ts is None else datetime.fromtimestamp(ts, timezone.utc)
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def iso8(s):
    return "%s-%s-%s" % (s[:4], s[4:6], s[6:8])


def d8(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def to_date(s):
    if not s:
        return None
    m = re.findall(r"\d+", str(s))
    try:
        if len(m) >= 3:
            return date(int(m[0]), int(m[1]), int(m[2]))
        if len(m) == 1 and len(m[0]) == 8:
            return date(int(m[0][:4]), int(m[0][4:6]), int(m[0][6:]))
    except ValueError:
        return None
    return None


def to_num(s):
    if s is None:
        return None
    t = re.sub(r"[,\s원주%]", "", str(s))
    if t in ("", "-"):
        return None
    try:
        return float(t)
    except ValueError:
        return None


def clean(s):
    return re.sub(r"\s+", " ", (s or "").replace("&cr;", " ")).strip()


BROKER_MAP = [("엔에이치", "NH"), ("케이비", "KB"), ("아이비케이", "IBK"), ("디비", "DB"), ("에스케이", "SK"), ("디에스", "DS"),
              ("비엔케이", "BNK"), ("대우증권", "미래"), ("KDB대우", "미래"), ("현대증권", "KB"), ("동부", "DB"), ("우리투자", "NH"),
              ("이베스트", "LS"), ("엘에스", "LS"), ("하이투자", "iM"), ("아이엠", "iM")]


def broker_key(s):
    t = clean(s)
    t = re.sub(r"\([^)]*\)", "", t)
    t = re.sub(r"주식회사|㈜|\s", "", t)
    for a, b in BROKER_MAP:
        t = t.replace(a, b)
    return t[:2].upper()


def pp_class(s):
    t = re.sub(r"\s", "", s or "")
    tags = []
    if "소각" in t:
        tags.append("소각")
    if re.search(r"주가(의)?안정|주가부양|주가방어|가격(의)?안정|주가관리|주가(의)?안정|주가하락", t):
        tags.append("주가안정")
    if re.search(r"주주가치|주주환원|주주이익|주주친화", t):
        tags.append("주주가치")
    if re.search(r"임직원|성과|상여|스톡|보상|우리사주|인센티브", t):
        tags.append("임직원보상")
    return "+".join(tags) if tags else "기타"


def doc_rows(files):
    rows = []
    for n, t in files.items():
        if n == "__empty__":
            continue
        for tr in re.findall(r"<TR[^>]*>(.*?)</TR>", t, flags=re.S | re.I):
            cells = re.findall(r"<T[DHEU][^>]*>(.*?)</T[DHEU]>", tr, flags=re.S | re.I)
            cells = [clean(_h.unescape(re.sub(r"<[^>]+>", " ", c))) for c in cells]
            if cells:
                rows.append(cells)
    return rows


def parse_doc(files):
    """원문에서 계약 금액·기간·목적·기관·중개업자·결의일·보유 비율. 돌려주는 것: (값 dict, 못 읽은 칸 목록)."""
    rows = doc_rows(files)
    v = {}

    # 정정 공시는 앞에 '정정 전/정정 후' 표가 있고 그 뒤에 고친 서식 전체가 온다 → 서식은 '귀중' 줄 뒤에서만 찾는다
    start = 0
    for i, c in enumerate(rows):
        if any("귀중" in x for x in c):
            start = i
            break
    hdr = None
    before = set()
    for c in rows[:start]:
        flat = [re.sub(r"\s", "", x) for x in c]
        if "정정전" in flat:
            hdr = flat.index("정정전")
            continue
        if hdr is not None and len(c) > hdr:
            for m in re.findall(r"(\d{4})\s*[.\-년]\s*(\d{1,2})\s*[.\-월]\s*(\d{1,2})", c[hdr]):
                try:
                    before.add(date(int(m[0]), int(m[1]), int(m[2])))
                except ValueError:
                    pass
    if before:
        v["before_dates"] = sorted(before)

    def first_row(pat):
        for i in range(start, len(rows)):
            c = rows[i]
            if re.match(pat, re.sub(r"\s", "", c[0])):
                return i, c
        return None, None

    i, c = first_row(r"^1\.?계약금액")
    if c is not None:
        v["amt_label"] = c[0]
        for x in c[1:]:
            n = to_num(x)
            if n is not None:
                v["ctr_prc"] = n
                break
        if "ctr_prc" in v and "원" in c[0] and re.search(r"백만|천원|억", c[0]):
            v["amt_unit_odd"] = c[0]
    i, c = first_row(r"^2\.?계약기간")
    if c is not None:
        for cc in rows[i:i + 3]:
            line = " | ".join(cc)
            if "시작일" in line and "ctr_pd_bgd" not in v:
                d = to_date(line.split("시작일", 1)[1])
                if d:
                    v["ctr_pd_bgd"] = d
            if "종료일" in line and "ctr_pd_edd" not in v:
                d = to_date(line.split("종료일", 1)[1])
                if d:
                    v["ctr_pd_edd"] = d
    for key, pat in (("ctr_pp", r"^3\.?계약목적"), ("ctr_cns_int", r"^4\.?계약체결기관"), ("cs_iv_bk", r"^8\.?위탁투자중개업자")):
        i, c = first_row(pat)
        if c is not None and len(c) > 1 and c[1] not in ("", "-"):
            v[key] = c[1]
    for key, pat in (("ctr_cns_prd", r"^5\.?계약체결예정일"), ("bddd", r"^7\.?이사회결의일")):
        i, c = first_row(pat)
        if c is not None and len(c) > 1:
            d = to_date(c[1])
            if d:
                v[key] = d
    i, c = first_row(r"^6\.?계약전")
    if c is not None:
        for j, x in enumerate(c):
            if x.replace(" ", "") == "보통주식" and j + 1 < len(c):
                n = to_num(c[j + 1])
                if n is not None:
                    v["aq_wtn_div_ostk"] = n
            if "비율" in x and j + 1 < len(c) and "aq_wtn_div_ostk_rt" not in v:
                n = to_num(c[j + 1])
                if n is not None:
                    v["aq_wtn_div_ostk_rt"] = n
    i, c = first_row(r"^9\.?취득예정주식")          # 2026년 새 서식에만 있는 칸(구조화 API 에는 없다)
    if c is not None:
        v["has_new_form"] = True
        for j, x in enumerate(c):
            if x.replace(" ", "") == "보통주식" and j + 1 < len(c):
                n = to_num(c[j + 1])
                if n is not None:
                    v["aqpln_stk_ostk"] = n
    miss = [k for k in ("ctr_prc", "ctr_pd_bgd", "ctr_pd_edd", "ctr_pp", "ctr_cns_int", "cs_iv_bk", "bddd") if k not in v]
    return v, miss, len(rows)


def api_vals(r):
    v = {}
    n = to_num(r.get("ctr_prc"))
    if n is not None:
        v["ctr_prc"] = n
    for k in ("ctr_pd_bgd", "ctr_pd_edd", "ctr_cns_prd", "bddd"):
        d = to_date(r.get(k))
        if d:
            v[k] = d
    for k in ("ctr_pp", "ctr_cns_int", "cs_iv_bk"):
        t = clean(r.get(k))
        if t and t != "-":
            v[k] = t
    for k in ("aq_wtn_div_ostk", "aq_wtn_div_ostk_rt"):
        n = to_num(r.get(k))
        if n is not None:
            v[k] = n
    return v


def pct(a, b):
    return round(100.0 * a / b, 1) if b else None


def main():
    t0 = time.time()
    now = utc()
    con, ev = P.load_index()
    ms = P.main_set(ev)
    side = [e for e in ev if not (e["ty"] == "B" and e["body"] == "주요사항보고서(%s)" % P.TITLE)]
    idx = {e["rcept_no"]: e for e in ev}
    ccs = sorted({e["corp_code"] for e in ms})
    api = P.api_rows_all(ccs)
    api_by_rno = {}
    for cc, lst in api.items():
        for r in lst:
            api_by_rno[str(r["rcept_no"])] = r
    R = {"made_at": now, "note": "수익률·주가 없음 · 시세 DB 를 열지 않음 · 건수는 색인 기준(시세·유니버스 거름 없음)"}

    # ───── 1. 제목 가르기(연도별)
    yk = defaultdict(Counter)
    for e in ms:
        yk[e["rcept_dt"][:4]][e["kind"]] += 1
    R["title_by_year"] = {y: dict(yk[y]) for y in sorted(yk)}
    R["title_total"] = dict(Counter(e["kind"] for e in ms))
    R["title_side"] = {"%s|%s|%s" % k: n for k, n in Counter((e["ty"], e["body"], e["kind"]) for e in side).items()}

    # ───── 2. 구조화 API
    st = Counter()
    for cc in ccs:
        js = P.api_cached(cc)
        st[str(js.get("status")) if js else "미수신"] += 1
    R["api"] = dict(companies=len(ccs), status=dict(st), rows=len(api_by_rno),
                    rows_in_index=sum(1 for r in api_by_rno if r in idx),
                    rows_not_in_index_by_year=dict(Counter(r[:4] for r in api_by_rno if r not in idx)),
                    rows_by_index_kind=dict(Counter(idx[r]["kind"] for r in api_by_rno if r in idx)),
                    kind_in_api={k: [sum(1 for e in ms if e["kind"] == k), sum(1 for e in ms if e["kind"] == k and e["rcept_no"] in api_by_rno)]
                                 for k in ("orig", "기재정정", "첨부정정", "첨부추가", "연장결정")})

    # ───── 3. 원문 파싱
    origs = [e for e in ms if e["kind"] == "orig"]
    eaten = [e for e in origs if e["rcept_no"] not in api_by_rno]
    docs = {}
    doc_meta = {}
    for f in sorted(P.RAW.glob("doc_*.json")):
        rno = f.name[4:18]
        files = json.loads(f.read_text(encoding="utf-8"))
        body = "".join(files[k] for k in sorted(files) if k != "__empty__").encode("utf-8")
        doc_meta[rno] = dict(fetched_at=utc(f.stat().st_mtime), status="000" if body else "EMPTY",
                             sha256=hashlib.sha256(body).hexdigest() if body else "", bytes=len(body))
        v, miss, nrows = parse_doc(files)
        docs[rno] = dict(v=v, miss=miss, nrows=nrows)
    eat_doc = [e for e in eaten if e["rcept_no"] in docs]
    miss_c = Counter()
    for e in eat_doc:
        for k in docs[e["rcept_no"]]["miss"]:
            miss_c[k] += 1
    fail_ex = [dict(rcept_no=e["rcept_no"], corp=e["corp_name"], miss=docs[e["rcept_no"]]["miss"], nrows=docs[e["rcept_no"]]["nrows"])
               for e in eat_doc if docs[e["rcept_no"]]["miss"]]
    # 파서 확인: API 에 원공시 번호가 그대로 있는 것의 원문 값 = API 값인가
    chk = [rno for rno in docs if rno in api_by_rno and rno in idx and idx[rno]["kind"] == "orig" and idx[rno]["ty"] == "B"]
    agree = Counter()
    disagree = []
    for rno in chk:
        dv, av = docs[rno]["v"], api_vals(api_by_rno[rno])
        for k in ("ctr_prc", "ctr_pd_bgd", "ctr_pd_edd", "bddd"):
            ok = dv.get(k) == av.get(k)
            agree[k + ("_same" if ok else "_diff")] += 1
            if not ok:
                disagree.append(dict(rcept_no=rno, field=k, doc=str(dv.get(k)), api=str(av.get(k))))
        ok = broker_key(dv.get("cs_iv_bk", "")) == broker_key(av.get("cs_iv_bk", ""))
        agree["broker" + ("_same" if ok else "_diff")] += 1
        if not ok:
            disagree.append(dict(rcept_no=rno, field="cs_iv_bk", doc=dv.get("cs_iv_bk"), api=av.get("cs_iv_bk")))
        ok = pp_class(dv.get("ctr_pp", "")) == pp_class(av.get("ctr_pp", ""))
        agree["pp_class" + ("_same" if ok else "_diff")] += 1
    R["doc"] = dict(eaten_orig=len(eaten), eaten_fetched=len(eat_doc), eaten_not_fetched=len(eaten) - len(eat_doc),
                    eaten_not_fetched_by_year=dict(Counter(e["rcept_dt"][:4] for e in eaten if e["rcept_no"] not in docs)),
                    empty_docs=sum(1 for m in doc_meta.values() if m["status"] != "000"),
                    eaten_all7_parsed=sum(1 for e in eat_doc if not docs[e["rcept_no"]]["miss"]),
                    eaten_miss_by_field=dict(miss_c), fail_examples=fail_ex[:30],
                    unit_odd=[rno for rno in docs if "amt_unit_odd" in docs[rno]["v"]],
                    check_n=len(chk), check_agree=dict(agree), check_disagree=disagree[:40])

    # ───── 4. 원공시 시점 값
    R["doc"]["by_kind"] = {k: dict(n=sum(1 for rno in docs if rno in idx and idx[rno]["kind"] == k),
                                   all7=sum(1 for rno in docs if rno in idx and idx[rno]["kind"] == k and not docs[rno]["miss"]),
                                   miss=dict(Counter(m for rno in docs if rno in idx and idx[rno]["kind"] == k for m in docs[rno]["miss"])))
                           for k in ("orig", "첨부추가", "기재정정")}
    R["doc"]["new_form_2026"] = dict(Counter(rno[:4] for rno in docs if docs[rno]["v"].get("has_new_form")))
    R["doc"]["docs_by_year_orig"] = dict(Counter(rno[:4] for rno in docs if rno in idx and idx[rno]["kind"] == "orig"))
    val0 = {}       # rcept_no → (값, 출처)
    for e in ms:
        rno = e["rcept_no"]
        if rno in api_by_rno:
            val0[rno] = (api_vals(api_by_rno[rno]), "api_eq_orig")
        elif rno in docs:
            val0[rno] = (docs[rno]["v"], "doc")
        else:
            val0[rno] = ({}, "none")

    # ───── 5. 그때 시장(B 의 rm 에는 유/코/넥이 없다 → 같은 회사의 가장 가까운 거래소공시(I) rm)
    cur = con.cursor()
    MK = {"유": "Y", "코": "K", "넥": "N"}
    mkt = {}
    mkt_how = Counter()
    for e in ms + side:
        own = MK.get(e["rm"][:1])
        if own:
            mkt[e["rcept_no"]] = (own, "own_rm")
            mkt_how["own_rm"] += 1
            continue
        r = cur.execute("SELECT rm FROM filing_index WHERE corp_code=? AND pblntf_ty='I' AND rcept_dt<=? ORDER BY rcept_dt DESC, rcept_no DESC LIMIT 1",
                        (e["corp_code"], e["rcept_dt"])).fetchone()
        how = "prev_I"
        if not r:
            r = cur.execute("SELECT rm FROM filing_index WHERE corp_code=? AND pblntf_ty='I' AND rcept_dt>? ORDER BY rcept_dt, rcept_no LIMIT 1",
                            (e["corp_code"], e["rcept_dt"])).fetchone()
            how = "next_I"
        m = MK.get((r[0] or "")[:1]) if r else None
        if m:
            mkt[e["rcept_no"]] = (m, how)
            mkt_how[how] += 1
        else:
            mkt[e["rcept_no"]] = ("", "none")
            mkt_how["none"] += 1
    R["mkt_then"] = dict(how=dict(mkt_how),
                         orig_by_mkt=dict(Counter(mkt[e["rcept_no"]][0] or "모름" for e in origs)),
                         orig_how=dict(Counter(mkt[e["rcept_no"]][1] for e in origs)),
                         orig_corp_cls_now=dict(Counter(e["corp_cls"] for e in origs)),
                         now_vs_then=dict(Counter("%s→지금 %s" % (mkt[e["rcept_no"]][0] or "모름", e["corp_cls"]) for e in origs)))

    # ───── 6. 사슬 연결(회사별 시간 순 걷기)
    # 뿌리 = 원공시 + '제목만 [첨부추가]로 바뀐 원공시'. 딸린 줄 = 기재정정·첨부정정·연장결정(+ 앞 원공시를 다시 낸 첨부추가).
    # 구조화 API 에 번호가 남아 있는 원공시는 뒤에 정정·연장이 없다(실측) → 딸린 줄의 후보는 '먹힌 뿌리'뿐.
    by_cc = defaultdict(list)
    for e in ms:
        by_cc[e["corp_code"]].append(e)
    links = []           # (from, kind, to, method, n_cand)
    link_stat = defaultdict(Counter)
    chains_all = []
    cont_chk = Counter()
    attach_stat = Counter()
    D45 = timedelta(days=45)

    def bk_of(v):
        return broker_key(v.get("cs_iv_bk") or v.get("ctr_cns_int") or "")

    def new_chain(e):
        v, src = val0[e["rcept_no"]]
        b, ed = v.get("ctr_pd_bgd"), v.get("ctr_pd_edd")
        if b and ed and ed < b:
            ed = None                       # 끝 날짜가 시작보다 앞(원문 오타) — 모르는 것으로
        in_api = e["rcept_no"] in api_by_rno
        rd = d8(e["rcept_dt"])
        return dict(root=e, v=v, src=src, amt=v.get("ctr_prc"), amt_cur=v.get("ctr_prc"), bgd=b, bgds={b} if b else set(),
                    dur=(ed - b).days + 1 if b and ed else None, ends=[(rd, ed)] if ed else [], poss=[ed] if ed else [],
                    broker=bk_of(v), eaten=not in_api, closed=in_api, last=rd, members=[], n_ext=0)

    for cc in ccs:
        lst = sorted(by_cc[cc], key=lambda e: (e["rcept_dt"], e["rcept_no"]))
        chains = []
        for e in lst:
            rno = e["rcept_no"]
            d = d8(e["rcept_dt"])
            in_api = rno in api_by_rno
            mv = api_vals(api_by_rno[rno]) if in_api else (docs[rno]["v"] if rno in docs else None)
            if e["kind"] == "orig":
                chains.append(new_chain(e))
                continue
            prior = [c for c in chains if c["root"]["rcept_no"] < rno]
            method = "chain_walk"
            rule = "time"
            if e["kind"] == "첨부추가":
                same = [c for c in prior if mv and c["amt"] is not None and c["amt"] == mv.get("ctr_prc") and mv.get("ctr_pd_bgd") in c["bgds"]
                        and 0 <= (d - d8(c["root"]["rcept_dt"])).days <= 90]
                if mv and mv.get("ctr_prc") is not None and not same:
                    chains.append(new_chain(e))          # 제목만 바뀐 원공시 → 뿌리
                    attach_stat["root"] += 1
                    attach_stat["root_bddd_eq_rcept" if mv.get("bddd") == d else "root_bddd_other"] += 1
                    continue
                attach_stat["refiling_of_prior" if same else "no_values"] += 1
                pool = same
                method = "amount_broker_enddt"
            elif e["kind"] == "첨부정정":           # 원문이 안 온다(014) — 가까운 앞 공시의 계약에만 붙인다
                pool = [c for c in prior if 0 <= (d - c["last"]).days <= 30]
            else:
                op = [c for c in prior if c["eaten"] and not c["closed"]]
                pool = []
                if mv:
                    bd = set(mv.get("before_dates") or [])
                    mb = mv.get("ctr_pd_bgd")
                    s1 = [c for c in op if mb and mb in c["bgds"]]
                    s2 = [c for c in op if mb and any(-1 <= (mb - x).days <= 3 for x in c["poss"])]
                    s0 = [c for c in op if bd and (c["bgds"] & bd or any(x in bd for x in c["poss"]))]
                    for nm, s in (("start_eq", s1), ("start_follows_end", s2), ("before_dates", s0)):
                        if s:
                            pool, method, rule = s, "amount_broker_enddt", nm
                            break
                if not pool:
                    if e["kind"] == "연장결정":
                        pool = [c for c in op if not c["poss"] or any(abs((d - x).days) <= 45 for x in c["poss"])]
                    else:
                        pool = [c for c in op if not c["poss"] or d <= max(c["poss"]) + D45]
                if len(pool) > 1 and mv:
                    for test in (lambda c: c["amt_cur"] is not None and c["amt_cur"] == mv.get("ctr_prc"),
                                 lambda c: c["broker"] and c["broker"] == bk_of(mv)):
                        p2 = [c for c in pool if test(c)]
                        if p2 and len(p2) < len(pool):
                            pool, method = p2, "amount_broker_enddt"
                        if len(pool) == 1:
                            break
                if len(pool) > 1 and e["kind"] != "연장결정":
                    p2 = [c for c in pool if 0 <= (d - c["last"]).days <= 30]
                    if len(p2) == 1:
                        pool = p2
            lk = "extends" if e["kind"] == "연장결정" else "amends"
            if len(pool) == 1:
                c = pool[0]
                links.append((rno, lk, c["root"]["rcept_no"], method, 1))
                link_stat[e["kind"]]["linked"] += 1
                c["members"].append(rno)
                c["last"] = d
                if e["kind"] in ("연장결정", "기재정정"):
                    if in_api:
                        cont_chk["%s|%s|%s" % (e["kind"], rule, "금액 같음" if (c["amt_cur"] is not None and c["amt_cur"] == mv.get("ctr_prc")) else "금액 다름")] += 1
                        if c["amt"] is not None and mv.get("ctr_prc") is not None:
                            cont_chk["terminal_vs_root_amt_%s" % ("same" if c["amt"] == mv["ctr_prc"] else "diff")] += 1
                    if e["kind"] == "연장결정":
                        c["n_ext"] += 1
                    ne = mv.get("ctr_pd_edd") if mv else None
                    nb = mv.get("ctr_pd_bgd") if mv else None
                    if ne and (not nb or ne >= nb):
                        c["poss"] = [ne]
                        c["ends"].append((d, ne))
                        if nb:
                            c["bgds"].add(nb)
                    elif e["kind"] == "연장결정" and c["poss"]:
                        adds = {182, 365} | ({c["dur"]} if c["dur"] else set())
                        c["poss"] = sorted({x + timedelta(days=a) for x in c["poss"] for a in adds if x + timedelta(days=a) > d})[:12]
                    if mv and mv.get("ctr_prc") is not None:
                        c["amt_cur"] = mv["ctr_prc"]
                    if in_api:
                        c["closed"] = True
            else:
                links.append((rno, lk, "", "chain_walk" if not pool else method, len(pool)))
                link_stat[e["kind"]]["none(후보 0)" if len(pool) == 0 else "ambiguous(후보 둘 이상)"] += 1
                if len(pool) == 0:
                    why = "뿌리가 창 안에 없음(앞 원공시 0)" if not prior else (
                        "열린 사슬 없음(앞 원공시는 정정·연장이 안 붙은 것뿐)" if not [c for c in prior if c["eaten"] and not c["closed"]] else "날짜·값이 안 맞음")
                    link_stat[e["kind"]]["none: " + why] += 1
        chains_all += chains
    eaten_ch = [c for c in chains_all if c["eaten"]]
    n_member = len(links)
    R["link"] = dict(by_kind={k: dict(v) for k, v in link_stat.items()},
                     members=n_member, linked=sum(1 for x in links if x[4] == 1), none=sum(1 for x in links if x[4] == 0),
                     ambiguous=sum(1 for x in links if x[4] > 1),
                     method=dict(Counter(x[3] for x in links if x[4] == 1)),
                     by_year={y: [sum(1 for x in links if x[0][:4] == y), sum(1 for x in links if x[0][:4] == y and x[4] == 1)] for y in sorted(yk)},
                     attach=dict(attach_stat),
                     eaten_chains=len(eaten_ch), eaten_with_member=sum(1 for c in eaten_ch if c["members"]),
                     eaten_closed_by_api_row=sum(1 for c in eaten_ch if c["closed"]),
                     eaten_no_member_examples=[(c["root"]["rcept_no"], c["root"]["corp_name"]) for c in eaten_ch if not c["members"]][:15],
                     terminal_rows=dict(total=sum(1 for e in ms if e["kind"] in ("연장결정", "기재정정") and e["rcept_no"] in api_by_rno),
                                        linked=sum(1 for x in links if x[4] == 1 and x[0] in api_by_rno and idx[x[0]]["kind"] in ("연장결정", "기재정정"))),
                     continuity_check=dict(cont_chk),
                     ext_per_chain=dict(Counter(min(c["n_ext"], 6) for c in eaten_ch)))

    # ───── 7. 사건(뿌리 = 원공시 + 제목만 바뀐 원공시) · 제외 사유 · 재계약 의심
    roots = sorted((c for c in chains_all), key=lambda c: (c["root"]["rcept_dt"], c["root"]["rcept_no"]))
    dup = defaultdict(list)
    for c in roots:
        dup[(c["root"]["corp_code"], c["root"]["rcept_dt"])].append(c["root"])
    events = []
    prev_by_cc = defaultdict(list)     # 그 회사의 앞 계약들 — 재계약 의심 판단용
    for c in roots:
        e, v, src = c["root"], c["v"], c["src"]
        rno = e["rcept_no"]
        g = dup[(e["corp_code"], e["rcept_dt"])]
        m = mkt[rno][0]
        if m == "N":
            ex = "konex"
        elif m == "":
            ex = "mkt_unknown"
        elif len(g) > 1 and g[0]["rcept_no"] != rno:
            ex = "same_day_dup"
        elif v.get("ctr_prc") is None:
            ex = "amount_unread"
        else:
            ex = ""
        # 재계약 의심: 같은 회사·같은 중개업자의 앞 계약이 이 계약 시작일 ±10일에 끝난다(사건일 전에 공시된 끝 날짜만 — 원공시·정정·연장)
        ren = False
        b = v.get("ctr_pd_bgd")
        ed0 = d8(e["rcept_dt"])
        if b:
            for pc in prev_by_cc[e["corp_code"]]:
                if pc["root"]["rcept_dt"] == e["rcept_dt"] or pc["broker"] != c["broker"]:
                    continue
                if any(seen < ed0 and abs((b - x).days) <= 10 for (seen, x) in pc["ends"]):
                    ren = True
        prev_by_cc[e["corp_code"]].append(c)
        events.append(dict(e=e, v=v, src=src, excl=ex, ren=ren, dup_group=("%s:%s" % (e["corp_code"], e["rcept_dt"])) if len(g) > 1 else "",
                           pp=pp_class(v.get("ctr_pp", "")) if v.get("ctr_pp") else "모름"))
    clean_ev = [x for x in events if x["excl"] == ""]
    strict_ev = [x for x in clean_ev if not x["ren"]]
    years = [str(y) for y in range(2016, 2027)]
    in_k41 = lambda x: P.K41_LO <= x["e"]["rcept_dt"] <= P.K41_HI

    def by_year(lst):
        c = Counter(x["e"]["rcept_dt"][:4] for x in lst)
        return {y: c.get(y, 0) for y in years}

    dupg = [g for g in dup.values() if len(g) > 1]
    dup_diff_broker = 0
    for g in dupg:
        ks = {broker_key(val0[e["rcept_no"]][0].get("cs_iv_bk", "")) for e in g}
        if len(ks) > 1:
            dup_diff_broker += 1
    amts = sorted(x["v"]["ctr_prc"] for x in clean_ev)
    gaps = []
    last = {}
    for x in clean_ev:
        cc = x["e"]["corp_code"]
        d = d8(x["e"]["rcept_dt"])
        if cc in last:
            gaps.append((d - last[cc]).days)
        last[cc] = d
    per_cc = Counter(x["e"]["corp_code"] for x in clean_ev)
    R["events"] = dict(
        title_rows=len(ms), orig=len(origs), attach_roots=sum(1 for x in events if x["e"]["kind"] == "첨부추가"), roots=len(events),
        attach_roots_by_year=by_year([x for x in events if x["e"]["kind"] == "첨부추가"]),
        clean_orig_title_only=sum(1 for x in clean_ev if x["e"]["kind"] == "orig"),
        clean_orig_title_only_by_year=by_year([x for x in clean_ev if x["e"]["kind"] == "orig"]),
        excl=dict(Counter(x["excl"] or "clean" for x in events)),
        clean=len(clean_ev), clean_by_year=by_year(clean_ev), orig_by_year=by_year(events),
        renewal_suspect=sum(1 for x in clean_ev if x["ren"]), renewal_by_year=by_year([x for x in clean_ev if x["ren"]]),
        strict=len(strict_ev), strict_by_year=by_year(strict_ev),
        k41=dict(window="%s~%s" % (P.K41_LO, P.K41_HI), index_orig_in=sum(1 for x in events if in_k41(x)),
                 clean_in=sum(1 for x in clean_ev if in_k41(x)), clean_out=sum(1 for x in clean_ev if not in_k41(x)),
                 clean_before=sum(1 for x in clean_ev if x["e"]["rcept_dt"] < P.K41_LO), clean_after=sum(1 for x in clean_ev if x["e"]["rcept_dt"] > P.K41_HI),
                 strict_in=sum(1 for x in strict_ev if in_k41(x)), strict_out=sum(1 for x in strict_ev if not in_k41(x)), k41_used=1033),
        amount_src=dict(Counter(x["src"] for x in events)),
        amount_read_at_orig=[sum(1 for x in events if x["v"].get("ctr_prc") is not None), len(events)],
        amount_src_by_year={y: dict(Counter(x["src"] for x in events if x["e"]["rcept_dt"][:4] == y)) for y in years},
        amount=dict(n=len(amts), median=statistics.median(amts) if amts else None, p10=amts[len(amts) // 10] if amts else None,
                    p90=amts[len(amts) * 9 // 10] if amts else None, min=amts[0] if amts else None, max=amts[-1] if amts else None,
                    lt_1e9=sum(1 for a in amts if a < 1e9), ge_1e10=sum(1 for a in amts if a >= 1e10), lt_1e8=sum(1 for a in amts if a < 1e8),
                    median_by_year={y: (statistics.median([x["v"]["ctr_prc"] for x in clean_ev if x["e"]["rcept_dt"][:4] == y]) if any(x["e"]["rcept_dt"][:4] == y for x in clean_ev) else None) for y in years},
                    smallest=[(x["e"]["rcept_no"], x["e"]["corp_name"], x["v"]["ctr_prc"], x["src"]) for x in sorted(clean_ev, key=lambda x: x["v"]["ctr_prc"])[:8]],
                    largest=[(x["e"]["rcept_no"], x["e"]["corp_name"], x["v"]["ctr_prc"], x["src"]) for x in sorted(clean_ev, key=lambda x: -x["v"]["ctr_prc"])[:8]]),
        purpose=dict(Counter(x["pp"] for x in clean_ev).most_common()),
        purpose_tag=dict(Counter(t for x in clean_ev for t in x["pp"].split("+"))),
        purpose_other_examples=[x["v"].get("ctr_pp") for x in clean_ev if x["pp"] == "기타"][:25],
        period_days=dict(Counter(("~100" if d <= 100 else "~200" if d <= 200 else "~370" if d <= 370 else "370+") for d in
                                 [(x["v"]["ctr_pd_edd"] - x["v"]["ctr_pd_bgd"]).days for x in clean_ev if x["v"].get("ctr_pd_bgd") and x["v"].get("ctr_pd_edd")])),
        noise=dict(
            note="깨끗한 사건 안에 남은 '새 체결이 아닐 수 있는 것' — 빼지 않고 센다(엄격판 trust_v1_strict 는 재계약 의심만 뺀다)",
            renewal_suspect=sum(1 for x in clean_ev if x["ren"]),
            purpose_says_extend=sum(1 for x in clean_ev if re.search(r"연장|만기", x["v"].get("ctr_pp", ""))),
            purpose_says_extend_examples=[(x["e"]["rcept_no"], x["e"]["corp_name"], x["v"].get("ctr_pp")) for x in clean_ev if re.search(r"연장|만기", x["v"].get("ctr_pp", ""))][:12],
            start_before_rcept_8d_plus=sum(1 for x in clean_ev if x["v"].get("ctr_pd_bgd") and (d8(x["e"]["rcept_dt"]) - x["v"]["ctr_pd_bgd"]).days >= 8),
            start_vs_rcept=dict(Counter(("시작이 8일+ 앞" if g <= -8 else "시작이 1~7일 앞" if g < 0 else "같은 날" if g == 0 else "1~7일 뒤" if g <= 7 else "8~30일 뒤" if g <= 30 else "31일+ 뒤")
                                        for g in [(x["v"]["ctr_pd_bgd"] - d8(x["e"]["rcept_dt"])).days for x in clean_ev if x["v"].get("ctr_pd_bgd")])),
            bddd_before_rcept_8d_plus=sum(1 for x in clean_ev if x["v"].get("bddd") and (d8(x["e"]["rcept_dt"]) - x["v"]["bddd"]).days >= 8),
            amount_lt_1e8=sum(1 for x in clean_ev if x["v"]["ctr_prc"] < 1e8),
            end_before_start=sum(1 for x in clean_ev if x["v"].get("ctr_pd_bgd") and x["v"].get("ctr_pd_edd") and x["v"]["ctr_pd_edd"] < x["v"]["ctr_pd_bgd"]),
            title_now_attach=sum(1 for x in clean_ev if x["e"]["kind"] == "첨부추가"),
            any_flag=sum(1 for x in clean_ev if x["ren"] or re.search(r"연장|만기", x["v"].get("ctr_pp", ""))
                         or (x["v"].get("ctr_pd_bgd") and (d8(x["e"]["rcept_dt"]) - x["v"]["ctr_pd_bgd"]).days >= 8) or x["v"]["ctr_prc"] < 1e8),
            any_flag_by_year=by_year([x for x in clean_ev if x["ren"] or re.search(r"연장|만기", x["v"].get("ctr_pp", ""))
                                      or (x["v"].get("ctr_pd_bgd") and (d8(x["e"]["rcept_dt"]) - x["v"]["ctr_pd_bgd"]).days >= 8) or x["v"]["ctr_prc"] < 1e8])),
        period_read=[sum(1 for x in clean_ev if x["v"].get("ctr_pd_bgd") and x["v"].get("ctr_pd_edd")), len(clean_ev)],
        companies=len(per_cc), event_days=len({x["e"]["rcept_dt"] for x in clean_ev}),
        per_company=dict(Counter(min(n, 6) for n in per_cc.values())),
        regap=dict(n=len(gaps), median=statistics.median(gaps) if gaps else None, lt_90=sum(1 for g in gaps if g < 90),
                   lt_200=sum(1 for g in gaps if g < 200), d200_400=sum(1 for g in gaps if 200 <= g < 400), ge_400=sum(1 for g in gaps if g >= 400)),
        same_day=dict(groups=len(dupg), rows_removed=sum(len(g) - 1 for g in dupg), groups_diff_broker=dup_diff_broker),
        mkt_clean=dict(Counter(mkt[x["e"]["rcept_no"]][0] for x in clean_ev)),
        later_amended=dict(note="뒤에 정정·연장이 붙은 원공시(미래 정보 — 조건으로 쓰지 않는다, 참고용)",
                           clean_eaten=sum(1 for x in clean_ev if x["src"] == "doc"),
                           rm_jung=sum(1 for x in clean_ev if "정" in x["e"]["rm"])),
        bddd_vs_rcept=dict(Counter(("같은 날" if x["v"]["bddd"] == d8(x["e"]["rcept_dt"]) else "결의가 앞" if x["v"]["bddd"] < d8(x["e"]["rcept_dt"]) else "결의가 뒤")
                                   for x in clean_ev if x["v"].get("bddd"))),
    )

    # 눈으로 볼 표본(난수 씨 고정) — out_pilot_trust_eye.txt
    import random as _r
    rng = _r.Random(P.SEED)
    eye = []

    def line(x):
        v = x["v"]
        return "%s %s %s | %s | %s원 | %s~%s | %s | %s | 값:%s%s" % (
            x["e"]["rcept_dt"], x["e"]["rcept_no"], x["e"]["corp_name"], x["e"]["report_nm"].strip()[:40], format(int(v.get("ctr_prc", 0)), ","),
            v.get("ctr_pd_bgd"), v.get("ctr_pd_edd"), (v.get("ctr_pp") or "")[:40], (v.get("cs_iv_bk") or v.get("ctr_cns_int") or "")[:16], x["src"],
            " | 재계약 의심" if x["ren"] else "")
    eye.append("## 깨끗한 사건 무작위 30")
    eye += [line(x) for x in rng.sample(clean_ev, 30)]
    eye.append("## 재계약 의심 무작위 15")
    eye += [line(x) for x in rng.sample([x for x in clean_ev if x["ren"]], 15)]
    eye.append("## 제목이 지금 [첨부추가]인 뿌리 무작위 12")
    eye += [line(x) for x in rng.sample([x for x in clean_ev if x["e"]["kind"] == "첨부추가"], 12)]
    eye.append("## 같은 날 중복으로 뺀 것 전부")
    eye += [line(x) for x in events if x["excl"] == "same_day_dup"]
    (HERE / "out_pilot_trust_eye.txt").write_text("\n".join(eye), encoding="utf-8")

    # ───── 8. 스키마에 적재
    fit = Counter()
    fit_ex = {}
    if P.DB.exists():
        P.DB.unlink()          # 이 파일럿이 만든 파생 DB — 다시 만들 때는 통째로 새로(덧붙이기 전용이라 고칠 수 없다)
    db = sqlite3.connect(P.DB.as_posix())
    db.executescript((HERE / "schema.sql").read_text(encoding="utf-8"))

    def ins(table, sql, args):
        try:
            db.execute(sql, args)
            fit[table + ":ok"] += 1
            return True
        except sqlite3.Error as ex:
            key = "%s:REJECT:%s" % (table, str(ex)[:80])
            fit[key] += 1
            fit_ex.setdefault(key, [str(a)[:60] for a in args][:8])
            return False

    allf = ms + side
    fs = [e["first_seen_at"] for e in allf]
    run_id = "pilot_trust_from_index_20261227"
    ins("ledger_run", "INSERT INTO ledger_run VALUES(?,?,?,?,?,?,?,?,?,?)",
        (run_id, min(fs), max(fs), "backfill", "dart_list",
         "B·I 제목에 '%s' 2016-01-04~2026-12-24 (색인 kr_events_pilot.db 에서 옮김)" % P.TITLE, len(allf), len(allf), 0, 0))
    for e in allf:
        ins("filing", "INSERT INTO filing VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (e["rcept_no"], e["corp_code"], e["ty"], e["stock_code"], e["corp_name"], e["corp_cls"], e["report_nm"], e["rm"],
             iso8(e["rcept_dt"]), e["first_seen_at"], e["seen_mode"], run_id))
        is_main = e["ty"] == "B" and e["body"] == "주요사항보고서(%s)" % P.TITLE
        is_sub = 1 if "자회사" in e["body"] else 0
        wd = 1 if "철회" in e["body"] else 0
        kind = "trust_new" if is_main else ("trust_new_sub" if is_sub else ("trust_withdraw" if wd else "trust_new_exch"))
        suffix = "".join(re.findall(r"\((?:자회사의주요경영사항|연장결정)\)", e["body"]))
        m, how = mkt[e["rcept_no"]]
        ins("filing_class", "INSERT INTO filing_class VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (e["rcept_no"], e["corp_code"], P.RULE, e["body"], "buyback", kind, e["kind"], e["prefix_raw"], suffix, is_sub, 0, wd,
             m, "rm" if m else "", now))
    for (frm, lk, to, method, n) in links:
        ins("filing_link", "INSERT INTO filing_link VALUES(?,?,?,?,?,?,?)", (frm, lk, to, method, n, P.RULE, now))
    for rno, m in doc_meta.items():
        ins("filing_doc", "INSERT INTO filing_doc VALUES(?,?,?,?,?)", (rno, m["fetched_at"], m["status"], m["sha256"], m["bytes"]))
    for (f, u, n) in FIELDS:
        ins("fact_field", "INSERT INTO fact_field VALUES(?,?,?,?)", ("buyback", f, u, n))

    def put_facts(rno, v, parser, src, flag):
        vv = dict(v)
        if vv.get("ctr_pp"):
            vv["pp_class"] = pp_class(vv["ctr_pp"])
        for (f, u, n) in FIELDS:
            x = vv.get(f)
            if x is None:
                continue
            if isinstance(x, date):
                num, txt = None, x.isoformat()
            elif isinstance(x, (int, float)):
                num, txt = float(x), None
            else:
                num, txt = None, str(x)
            ins("filing_fact", "INSERT INTO filing_fact VALUES(?,?,?,?,?,?,?,?,?,?)", (rno, parser, src, 0, "buyback", f, num, txt, flag, now))

    for rno, d in docs.items():
        put_facts(rno, d["v"], P.PARSER, "doc", "parse_miss:" + ",".join(d["miss"]) if d["miss"] else "")
    n_api_skip = 0
    for rno, r in api_by_rno.items():
        if rno not in idx:
            n_api_skip += 1
            fit["filing_fact:SKIP(API 행의 접수번호가 원장에 없음 — 2015년분)"] += 1
            continue
        put_facts(rno, api_vals(r), "trust_api_v1", "api_latest", "rcept_eq_orig" if idx[rno]["kind"] == "orig" else "")
    for rule, lst_ok in ((P.RULE, None), (P.RULE + "_strict", "strict")):
        for x in events:
            e = x["e"]
            ex = x["excl"]
            if lst_ok == "strict" and ex == "" and x["ren"]:
                ex = "renewal_suspect"
            ins("event", "INSERT INTO event VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("%s:%s#0" % (e["rcept_no"], e["corp_code"]), rule, "trust_new", e["rcept_no"], e["corp_code"], e["corp_code"],
                 e["stock_code"], "seen" if e["stock_code"] else "", iso8(e["rcept_dt"]), now, "assumed_next_day", x["dup_group"], ex, now))
    db.commit()
    # 보기로 다시 세기(스키마가 실제로 답을 주는가)
    q = lambda s, a=(): db.execute(s, a).fetchall()
    R["schema_fit"] = dict(
        inserts=dict(fit), reject_examples=fit_ex,
        counts={t: q("SELECT count(*) FROM %s" % t)[0][0] for t in ("ledger_run", "filing", "filing_class", "filing_link", "filing_doc", "fact_field", "filing_fact", "event")},
        v_run_check=q("SELECT * FROM v_run_check"),
        v_orig_candidates_by_kind=q("SELECT event_kind, pblntf_ty, count(*) FROM v_orig_candidates GROUP BY 1,2"),
        event_clean_by_rule=q("SELECT rule_ver, count(*) FROM event WHERE excl_reason='' GROUP BY 1"),
        v_event_dup_suspect=q("SELECT rule_ver, count(*) FROM v_event_dup_suspect GROUP BY 1"),
        v_event_fact_amount=q("SELECT e.rule_ver, count(DISTINCT e.event_id) FROM event e JOIN v_event_fact x ON x.event_id=e.event_id AND x.rule_ver=e.rule_ver "
                              "WHERE e.excl_reason='' AND x.field='ctr_prc' GROUP BY 1"),
        api_latest_amount_on_clean_root=q("SELECT count(DISTINCT e.event_id) FROM event e JOIN filing_fact x ON x.rcept_no=e.root_rcept_no "
                                          "WHERE e.rule_ver=? AND e.excl_reason='' AND x.src='api_latest' AND x.field='ctr_prc'", (P.RULE,)),
        api_rows_skipped_not_in_ledger=n_api_skip)
    db.close()

    # ───── 9. 호출·시간·용량
    calls = Counter()
    first = last_t = None
    with open(HERE / "calls.log", encoding="utf-8") as f:
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) >= 5 and p[1] == "pilot_trust":
                calls[(p[2], p[4])] += 1
                first = first or p[0]
                last_t = p[0]
    raw_files = list(P.RAW.glob("*.json"))
    R["cost"] = dict(calls={"%s:%s" % k: n for k, n in calls.items()}, calls_total=sum(calls.values()), budget=1900,
                     first_call=first, last_call=last_t,
                     reused_from_earlier=dict(api=sum(1 for cc in ccs for d in P.OLD_RAW if (d / ("%s_%s.json" % (P.API, cc))).exists()),
                                              doc=sum(1 for f in P.RAW.glob("doc_*.json") for d in P.OLD_RAW if (d / f.name).exists())),
                     raw_files=len(raw_files), raw_bytes=sum(f.stat().st_size for f in raw_files),
                     raw_api_bytes=sum(f.stat().st_size for f in raw_files if f.name.startswith("api_")),
                     raw_doc_bytes=sum(f.stat().st_size for f in raw_files if f.name.startswith("doc_")),
                     db_bytes=P.DB.stat().st_size, build_sec=round(time.time() - t0, 1))
    P.OUT.write_text(json.dumps(R, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    for k in ("title_total", "api", "doc", "mkt_then", "link", "events", "schema_fit", "cost"):
        print("==", k)
        print(json.dumps(R[k], ensure_ascii=False, default=str)[:6000])


if __name__ == "__main__":
    main()
