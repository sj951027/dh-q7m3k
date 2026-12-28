# -*- coding: utf-8 -*-
"""x_g06_supply_cancel.py — 단일판매·공급계약 해지 갈래의 추가 집계 (2026-12-28)

색인(atlas_cache.db · 읽기 전용)만 쓴다. DART 호출 0 · 시세 DB 를 열지 않는다 · 수익률 계산 없음.
넘겨받은 표본(out_probe_supply.json · out_verify_supply.json 의 해지 원문 18건)은 읽기만 한다.
실행(이 폴더의 위 폴더에서):  python -X utf8 atlas/x_g06_supply_cancel.py
결과: atlas/out_x_g06_supply_cancel.json + 화면.

재는 것
 A. 해지 ↔ 앞선 체결(같은 회사) 연결: 앞선 체결 원공시가 있는 비율 · 후보 수 · 가장 가까운 앞 체결까지 날짜 차
    (제목만으로는 '어느 계약'의 해지인지 모른다 — 가장 가까운 앞 체결까지의 날짜 차는 실제 체결→해지 간격의 아래쪽 어림일 뿐이다)
 B. 같은 회사·같은 날 동시 발생(체결 원공시·체결 정정·공급계약 매매거래정지·불성실·이미 캔 다섯 축·K41 식 주요사항보고)
 C. 주권매매거래정지(단일판매공급계약) 가 체결·해지 어느 쪽과 같은 날 나오나
 D. 해지 뒤 30·90일 안의 불성실공시 지정예고·나쁜 거래정지(체결 원공시 뒤와 견줌) · 해지 무렵 거래정지 중으로 보이는 비율
 E. 같은 회사 반복(같은 날 여러 건 · 30일 안 재발 · 365일 안 첫 해지)
 F. 희석 공시 60일(달력일) 안 동반
 G. 이웃: 거래처 거래중단 · 생산중단→생산재개
 H. 넘겨받은 원문 표본 18건으로 본 '계약 시작일→해지 접수일' 과 색인 연결의 대조
"""
import bisect, datetime as dt, json, os, re, statistics as st, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import atlas_lib as A  # noqa: E402

OUT = os.path.join(HERE, "out_x_g06_supply_cancel.json")


def D(s):
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8])).toordinal()


def is_orig(r):
    return r["hk"] in ("orig", "attach_add")


def q(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    i = (len(xs) - 1) * p
    lo, hi = int(i), min(int(i) + 1, len(xs) - 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (i - lo), 1)


def dist(xs):
    return {"n": len(xs), "min": min(xs) if xs else None, "p10": q(xs, .10), "p25": q(xs, .25), "median": q(xs, .5), "p75": q(xs, .75),
            "p90": q(xs, .90), "max": max(xs) if xs else None}


def buckets(xs, edges, labels):
    c = Counter()
    for x in xs:
        c[labels[bisect.bisect_left(edges, x)]] += 1
    return {k: c.get(k, 0) for k in labels}


def share(a, b):
    return round(a / b, 3) if b else None


# ---------- 자료 ----------
g = A.load_rules(os.path.join(HERE, "rules_g06_supply_cancel.json"))
cl = A.classify(g)
k = A.load_rules(os.path.join(HERE, "rules_g00_known.json"))
kc = A.classify(k)

cancel = cl["cancel"]
can_orig = [r for r in cancel if is_orig(r)]
can_clean = A.clean_orig(cancel)
new_all = kc["supply_new"]
new_orig = [r for r in new_all if is_orig(r)]
new_amend = [r for r in new_all if r["hk"] == "amend"]
new_clean = A.clean_orig(new_all)

res = {"note": "색인만 · DART 0 · 시세 0 · 수익률 없음", "counts": {
    "cancel_rows": len(cancel), "cancel_orig": len(can_orig), "cancel_clean": len(can_clean),
    "cancel_clean_corps": len({r["cc"] for r in can_clean}), "cancel_clean_event_days": len({(r["cc"], r["dt"]) for r in can_clean}),
    "supply_new_rows": len(new_all), "supply_new_orig": len(new_orig), "supply_new_amend": len(new_amend),
    "supply_new_clean": len(new_clean), "supply_new_clean_corps": len({r["cc"] for r in new_clean})}}

# 회사별 전체 공시(관련 회사만) — 동시 발생·후속을 세는 데 쓴다
corps = sorted({r["cc"] for r in can_orig} | {r["cc"] for r in new_orig}
               | {r["cc"] for key in ("customer_stop", "prod_stop", "prod_resume", "halt_supply") for r in cl.get(key, [])})
body_of = {b[0]: b[2] for b in A.bodies()}
allrows = defaultdict(list)
for i in range(0, len(corps), 500):
    part = corps[i:i + 500]
    for rno, ty, cc, nm, d, hk, sub, mkt, bid in A.con().execute(
            "SELECT rno,ty,cc,nm,dt,hk,sub,mkt,bid FROM t WHERE cc IN (%s)" % ",".join("?" * len(part)), part):
        allrows[cc].append({"rno": rno, "ty": ty, "cc": cc, "nm": nm, "dt": d, "hk": hk, "sub": sub, "mkt": mkt, "body": body_of[bid], "o": D(d)})
for cc in allrows:
    allrows[cc].sort(key=lambda r: (r["o"], r["rno"]))
res["counts"]["corps_loaded"] = len(corps)
res["counts"]["rows_loaded"] = sum(len(v) for v in allrows.values())


def idx(rows, pred):
    """회사별 {cc: 정렬된 날짜(ordinal) 목록} — pred 를 만족하는 행만."""
    out = defaultdict(list)
    for cc, rs in rows.items():
        for r in rs:
            if pred(r):
                out[cc].append(r["o"])
    return out


def n_between(lst, lo, hi):
    """lo <= x <= hi 인 개수."""
    return bisect.bisect_right(lst, hi) - bisect.bisect_left(lst, lo)


P_NEW = re.compile(r"^단일판매공급계약체결")
P_CAN = re.compile(r"^단일판매공급계약해지")
P_HALT_SUP = re.compile(r"^주권매매거래정지\(단일판매공급계약")
P_UNF_PRE = re.compile(r"^불성실공시법인지정예고")
P_UNF_SET = re.compile(r"^불성실공시법인지정(?!예고)")
P_UNF_ANY = re.compile(r"^불성실공시")
P_BADHALT = re.compile(r"^주권매매거래정지\(+(불성실공시|상장폐지|관리종목|상장적격성|투자자보호|회생|파산|감사의견|자본전액잠식|사업보고서미제출|회계처리|풍문|중요한영업정지|은행관리|코넥스주권상장폐지)")
P_ANYHALT = re.compile(r"^주권매매거래정지\(")
P_RESUME = re.compile(r"^(주권매매거래정지해제|매매거래정지및정지해제)")
P_MGMT = re.compile(r"^(관리종목지정|상장폐지사유발생|상장적격성실질심사|기타시장안내\(.*상장폐지)")
# 운영 dart_events.py 의 EVENT_PATTERNS 를 그대로 옮겨 적었다(세는 데만 — 운영 코드를 import 하지 않는다)
EVENT_PATTERNS = [("유무상증자", "paid_bonus_mix"), ("유상증자", "paid_in"), ("무상증자", "bonus"), ("전환사채", "cb"), ("신주인수권부사채", "bw"),
                  ("교환사채", "eb"), ("감자", "reduction"), ("주식소각", "retire"), ("자기주식.{0,6}취득", "buyback"),
                  ("자기주식.{0,6}처분", "buyback_sell"), (r"주식\s*분할", "split"), (r"주식\s*병합", "merge")]


def ops_type(nm):
    for pat, typ in EVENT_PATTERNS:
        if re.search(pat, nm or ""):
            return typ
    return None


own = lambda r: not r["sub"]
ix_new_orig_own = idx(allrows, lambda r: r["ty"] == "I" and P_NEW.search(r["body"]) and is_orig(r) and own(r))
ix_new_amend_own = idx(allrows, lambda r: r["ty"] == "I" and P_NEW.search(r["body"]) and r["hk"] == "amend" and own(r))
ix_new_any_own = idx(allrows, lambda r: r["ty"] == "I" and P_NEW.search(r["body"]) and own(r))
ix_can_orig_own = idx(allrows, lambda r: r["ty"] == "I" and P_CAN.search(r["body"]) and is_orig(r) and own(r))
ix_halt_sup = idx(allrows, lambda r: P_HALT_SUP.search(r["body"]) and is_orig(r))
ix_unf_pre = idx(allrows, lambda r: P_UNF_PRE.search(r["body"]) and is_orig(r))
ix_unf_pre_flip = idx(allrows, lambda r: P_UNF_PRE.search(r["body"]) and is_orig(r) and ("공시번복" in r["body"] or "공시변경" in r["body"]))
ix_unf_set = idx(allrows, lambda r: P_UNF_SET.search(r["body"]) and "미지정" not in r["body"] and is_orig(r))
ix_unf_any = idx(allrows, lambda r: P_UNF_ANY.search(r["body"]))
ix_badhalt = idx(allrows, lambda r: P_BADHALT.search(r["body"]) and is_orig(r))
ix_mgmt = idx(allrows, lambda r: P_MGMT.search(r["body"]) and is_orig(r))
ix_cust = idx(allrows, lambda r: r["body"].startswith("거래처와의거래중단") and is_orig(r))
ix_pstop = idx(allrows, lambda r: r["body"].startswith("생산중단") and is_orig(r))
ix_presume = idx(allrows, lambda r: r["body"].startswith("생산재개") and is_orig(r))
ix_dilute = idx(allrows, lambda r: r["ty"] == "B" and not r["nm"].lstrip().startswith("[") and ops_type(r["nm"]) in ("paid_in", "paid_bonus_mix", "cb", "bw", "eb"))
ix_ops_any = idx(allrows, lambda r: r["ty"] == "B" and not r["nm"].lstrip().startswith("[") and ops_type(r["nm"]) is not None)
K41 = ("paid_in", "cb", "bonus", "reduction", "buyback", "buyback_sell")
ix_k41 = idx(allrows, lambda r: r["ty"] == "B" and not r["nm"].lstrip().startswith("[") and ops_type(r["nm"]) in K41)

# ---------- A. 해지 ↔ 앞선 체결 ----------
gaps, ncand, has_amend_only, none_at_all = [], [], 0, 0
by_year = defaultdict(lambda: [0, 0])
within = Counter()
same_day_new = 0
for r in can_clean:
    o, cc = D(r["dt"]), r["cc"]
    lst = ix_new_orig_own.get(cc, [])
    j = bisect.bisect_left(lst, o)          # 접수일이 해지보다 앞선 체결 원공시 수
    ncand.append(j)
    y = r["dt"][:4]
    by_year[y][1] += 1
    if n_between(lst, o, o):
        same_day_new += 1
    if j:
        gp = o - lst[j - 1]
        gaps.append(gp)
        by_year[y][0] += 1
        for lim in (30, 90, 180, 365, 730, 1095):
            if gp <= lim:
                within[lim] += 1
    else:
        am = ix_new_any_own.get(cc, [])
        if bisect.bisect_left(am, o):
            has_amend_only += 1               # 앞선 체결 '정정'만 있다 — 원계약이 색인(2016-01~) 앞이라는 간접 표시
        else:
            none_at_all += 1
nC = len(can_clean)
res["A_link"] = {
    "basis": "깨끗한 해지 원공시(자회사 줄·코넥스 뺌) · 같은 회사 · 자회사 줄이 아닌 체결 원공시 · 접수일이 해지보다 앞(같은 날은 따로)",
    "n_cancel": nC, "has_prior_new_orig": len(gaps), "has_prior_share": share(len(gaps), nC),
    "no_prior_but_prior_new_amend": has_amend_only, "no_prior_new_at_all": none_at_all,
    "n_candidates": buckets(ncand, [0, 1, 5, 20], ["0", "1", "2~5", "6~20", "21+"]),
    "gap_days_to_nearest_prior": dist(gaps),
    "gap_buckets": buckets(gaps, [30, 90, 180, 365, 730, 1095], ["~30", "31~90", "91~180", "181~365", "366~730", "731~1095", "1096+"]),
    "within_share_of_all_cancel": {str(kk): share(within[kk], nC) for kk in (30, 90, 180, 365, 730, 1095)},
    "by_year_has_prior": {y: {"cancel": by_year[y][1], "has_prior": by_year[y][0], "share": share(by_year[y][0], by_year[y][1])} for y in A.YEARS},
    "cancel_with_same_day_new_orig": same_day_new,
}
# 거꾸로: 체결 원공시(깨끗한 것) 뒤에 같은 회사 해지 원공시가 나오는 비율(회사 단위 위쪽 어림)
fw = Counter()
for r in new_clean:
    o = D(r["dt"])
    lst = ix_can_orig_own.get(r["cc"], [])
    for lim in (365, 730, 1095, 99999):
        if n_between(lst, o + 1, o + lim):
            fw[lim] += 1
nN = len(new_clean)
corps_new = {r["cc"] for r in new_clean}
corps_can = {r["cc"] for r in can_clean}
ny = Counter(r["dt"][:4] for r in new_clean)
cy = Counter(r["dt"][:4] for r in can_clean)
res["A_reverse"] = {
    "n_new_clean": nN, "followed_by_cancel_same_corp": {("ever" if kk == 99999 else str(kk)): {"n": fw[kk], "share": share(fw[kk], nN)} for kk in (365, 730, 1095, 99999)},
    "corps_new": len(corps_new), "corps_new_with_any_cancel": len(corps_new & corps_can), "corps_share": share(len(corps_new & corps_can), len(corps_new)),
    "cancel_corps_without_any_new_orig": len(corps_can - {r["cc"] for r in new_orig}),
    "ratio_cancel_per_new_by_year": {y: {"new": ny.get(y, 0), "cancel": cy.get(y, 0), "ratio": share(cy.get(y, 0), ny.get(y, 0))} for y in A.YEARS},
    "ratio_total": share(len(can_clean), nN),
    "note": "회사 단위라 '그 계약'이 해지됐다는 뜻이 아니다 — 위쪽 어림",
}

# ---------- B. 같은 회사·같은 날 동시 발생 (깨끗한 해지의 (회사,날)) ----------
days = sorted({(r["cc"], D(r["dt"])) for r in can_clean})
known_ix = {}
for key in ("trust_new", "retire", "supply_new", "cb_issue", "capex"):
    d0 = defaultdict(list)
    for r in kc.get(key, []):
        if is_orig(r):
            d0[r["cc"]].append(D(r["dt"]))
    for cc in d0:
        d0[cc].sort()
    known_ix[key] = d0


def co(ixmap, lo=0, hi=0):
    return sum(1 for cc, o in days if n_between(ixmap.get(cc, []), o + lo, o + hi))


nD = len(days)
B = {"n_event_days": nD,
     "same_day": {
         "supply_new_orig_own": co(ix_new_orig_own), "supply_new_amend_own": co(ix_new_amend_own), "halt_supply": co(ix_halt_sup),
         "unfaithful_any": co(ix_unf_any), "bad_halt": co(ix_badhalt), "customer_stop": co(ix_cust), "prod_stop": co(ix_pstop),
         "ops_classify_any_B_orig": co(ix_ops_any), "k41_6types_B_orig": co(ix_k41),
         **{"known_" + key: co(known_ix[key]) for key in known_ix}},
     "within_pm5_days": {"k41_6types_B_orig": co(ix_k41, -5, 5), "ops_classify_any_B_orig": co(ix_ops_any, -5, 5),
                         **{"known_" + key: co(known_ix[key], -5, 5) for key in known_ix}}}
B["same_day_share"] = {kk: share(v, nD) for kk, v in B["same_day"].items()}
res["B_cooccur"] = B

# ---------- C. 공급계약 매매거래정지의 방향 ----------
hs = [r for r in cl.get("halt_supply", []) if is_orig(r)]
cnt = Counter()
for r in hs:
    cc, o = r["cc"], D(r["dt"])
    a = n_between(ix_new_orig_own.get(cc, []), o, o) > 0
    b = n_between(ix_new_amend_own.get(cc, []), o, o) > 0
    c = n_between(ix_can_orig_own.get(cc, []), o, o) > 0
    lab = "+".join(n for n, f in (("체결원공시", a), ("체결정정", b), ("해지원공시", c)) if f) or "같은 날 공급계약 공시 없음"
    cnt[lab] += 1
res["C_halt_supply"] = {"n_orig": len(hs), "same_day_with": dict(cnt.most_common()),
                        "by_year": dict(sorted(Counter(r["dt"][:4] for r in hs).items())), "mkt": dict(Counter(r["mkt"] for r in hs))}
# 해지 쪽에서 본 것: 해지 (회사,날) 중 같은 날 공급계약 매매거래정지가 붙은 비율 — 2018 이후 코스닥만
can_k = sorted({(r["cc"], D(r["dt"])) for r in can_clean if r["mkt"] == "K" and r["dt"] >= "20180101"})
res["C_halt_supply"]["cancel_days_kosdaq_2018on"] = len(can_k)
res["C_halt_supply"]["cancel_days_kosdaq_2018on_with_halt"] = sum(1 for cc, o in can_k if n_between(ix_halt_sup.get(cc, []), o, o))


# ---------- D. 해지 뒤 후속 · 해지 무렵 거래정지 ----------
def after(evs, ixmap, lo, hi):
    return sum(1 for cc, o in evs if n_between(ixmap.get(cc, []), o + lo, o + hi))


new_days = sorted({(r["cc"], D(r["dt"])) for r in new_clean})
Dd = {"n_cancel_days": nD, "n_new_days(base)": len(new_days)}
for name, ixm in (("unfaithful_pre_notice", ix_unf_pre), ("unfaithful_pre_notice_flip_or_change", ix_unf_pre_flip),
                  ("unfaithful_designated", ix_unf_set), ("bad_halt", ix_badhalt), ("mgmt_or_delist_notice", ix_mgmt)):
    row = {}
    for lab, lo, hi in (("same_day", 0, 0), ("d1_30", 1, 30), ("d0_90", 0, 90), ("before_90", -90, -1)):
        a, b = after(days, ixm, lo, hi), after(new_days, ixm, lo, hi)
        row[lab] = {"cancel": a, "cancel_share": share(a, nD), "new_base": b, "new_base_share": share(b, len(new_days))}
    Dd[name] = row
# 거래정지 중으로 보이는가: 해지일(포함) 앞에서 가장 가까운 '나쁜 거래정지' 또는 '정지 해제' 가운데 마지막이 나쁜 거래정지인 경우
# 넓은 판 = 나쁜 거래정지 전부(하루짜리 불성실·풍문 정지도 들어가 부풀 수 있다) · 좁은 판 = 오래가는 사유만
P_LONGHALT = re.compile(r"^주권매매거래정지\(+(상장폐지|상장적격성|회생|파산|감사의견|자본전액잠식|사업보고서미제출|회계처리|코넥스주권상장폐지)")
P_HALT_EXT = re.compile(r"^주권매매거래정지기간변경")


def halted_proxy(evrows, pat):
    n, by_mkt, by_year, why = 0, Counter(), Counter(), Counter()
    for r in evrows:
        last, body = None, None
        for a in allrows[r["cc"]]:
            if a["o"] > D(r["dt"]):
                break
            if not is_orig(a):
                continue
            if pat.search(a["body"]):
                last, body = "halt", a["body"]
            elif P_RESUME.search(a["body"]):
                last = "resume"
        if last == "halt":
            n += 1
            by_mkt[r["mkt"]] += 1
            by_year[r["dt"][:4]] += 1
            why[body] += 1
    return {"n": n, "by_mkt": dict(by_mkt), "by_year": dict(sorted(by_year.items())), "last_halt_reason_top": why.most_common(8)}


ev_can = list({(x["cc"], x["dt"]): x for x in can_clean}.values())
ev_new = list({(x["cc"], x["dt"]): x for x in new_clean}.values())
hb, hs_, nb, ns = halted_proxy(ev_can, P_BADHALT), halted_proxy(ev_can, P_LONGHALT), halted_proxy(ev_new, P_BADHALT), halted_proxy(ev_new, P_LONGHALT)
Dd["halted_at_cancel_proxy"] = {
    "broad": dict(hb, share=share(hb["n"], nD)), "strict_long_reasons": dict(hs_, share=share(hs_["n"], nD)),
    "base_new_broad_share": share(nb["n"], len(ev_new)), "base_new_strict_share": share(ns["n"], len(ev_new)),
    "note": "색인의 거래정지·해제 공시 순서로 본 어림 — 실제 정지 여부는 시세로 확인해야 한다(여기서는 열지 않음)"}
res["D_followups"] = Dd

# ---------- E. 반복 ----------
per_day = Counter((r["cc"], r["dt"]) for r in can_clean)
multi = {kk: v for kk, v in per_day.items() if v > 1}
by_cc = defaultdict(list)
for cc, o in days:
    by_cc[cc].append(o)
rep30 = rep365 = 0
for cc, lst in by_cc.items():
    for i, o in enumerate(lst):
        if i and o - lst[i - 1] <= 30:
            rep30 += 1
        if i and o - lst[i - 1] <= 365:
            rep365 += 1
per_corp = Counter(r["cc"] for r in can_clean)
name_of = {}
for r in can_clean:
    name_of[r["cc"]] = r["name"]
res["E_repeat"] = {
    "event_days": nD, "days_with_2plus_cancels": len(multi), "filings_in_those_days": sum(multi.values()), "max_same_day": max(per_day.values()),
    "event_days_within_30d_of_prev_cancel": rep30, "event_days_within_365d_of_prev_cancel": rep365,
    "event_days_first_in_365d": nD - rep365, "corps": len(by_cc), "corps_with_1_cancel_day": sum(1 for v in by_cc.values() if len(v) == 1),
    "top10_corps": [(name_of[cc], n) for cc, n in per_corp.most_common(10)],
    "first_in_365d_by_year": None,
}
fy = Counter()
for cc, lst in by_cc.items():
    for i, o in enumerate(lst):
        if not i or o - lst[i - 1] > 365:
            fy[str(dt.date.fromordinal(o).year)] += 1
res["E_repeat"]["first_in_365d_by_year"] = {y: fy.get(y, 0) for y in A.YEARS}

# ---------- F. 희석 60일(달력일) ----------
res["F_dilution"] = {"cancel_days_with_dilutive_B_orig_in_prior_60d": after(days, ix_dilute, -60, 0),
                     "share": share(after(days, ix_dilute, -60, 0), nD),
                     "base_new_days_share": share(after(new_days, ix_dilute, -60, 0), len(new_days)),
                     "note": "운영 EVENT_PATTERNS 를 옮겨 적어 제목으로만 센 것(유상증자·유무상·CB·BW·EB 원공시) · 달력일 60일 — 운영 규칙의 창과 같다고 확인하지 않았다"}

# ---------- G. 이웃 ----------
cs = cl.get("customer_stop", [])
cs_clean = A.clean_orig(cs)
cs_days = sorted({(r["cc"], D(r["dt"])) for r in cs_clean})
cs_amend_per_corp = Counter(r["cc"] for r in cs if r["hk"] == "amend")
ps_clean = A.clean_orig(cl.get("prod_stop", []))
ps_days = sorted({(r["cc"], D(r["dt"])) for r in ps_clean})
G = {"customer_stop": {
        "n_clean": len(cs_clean), "event_days": len(cs_days), "amend_rows": sum(cs_amend_per_corp.values()),
        "amend_top5_corp_share": share(sum(v for _, v in cs_amend_per_corp.most_common(5)), sum(cs_amend_per_corp.values())),
        "amend_corps": len(cs_amend_per_corp),
        "same_day_cancel": after(cs_days, ix_can_orig_own, 0, 0), "same_day_prod_stop": after(cs_days, ix_pstop, 0, 0),
        "same_day_bad_halt": after(cs_days, ix_badhalt, 0, 0), "bad_halt_d0_30": after(cs_days, ix_badhalt, 0, 30),
        "halted_proxy_before_90": after(cs_days, ix_badhalt, -90, -1)},
     "prod_stop": {
        "n_clean": len(ps_clean), "event_days": len(ps_days),
        "resume_within_30": after(ps_days, ix_presume, 1, 30), "resume_within_90": after(ps_days, ix_presume, 1, 90),
        "resume_within_365": after(ps_days, ix_presume, 1, 365),
        "same_day_cancel": after(ps_days, ix_can_orig_own, 0, 0), "same_day_customer_stop": after(ps_days, ix_cust, 0, 0),
        "same_day_bad_halt": after(ps_days, ix_badhalt, 0, 0), "bad_halt_d0_30": after(ps_days, ix_badhalt, 0, 30),
        "mkt": dict(Counter(r["mkt"] for r in ps_clean))}}
res["G_neighbors"] = G

# ---------- H. 넘겨받은 원문 표본(해지 18건)과 색인 연결의 대조 ----------
H = {"source": "out_probe_supply.json · out_verify_supply.json 의 samples 가운데 cancel_amount 가 있는 것(원문은 12/27 에 받은 것 — 오늘 호출 0)"}
smp = []
for fn in ("out_probe_supply.json", "out_verify_supply.json"):
    p = os.path.join(ROOT, fn)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for s in json.load(f).get("samples", []):
                if s.get("cancel_amount") is not None:
                    smp.append(s)
row_of = {r["rno"]: r for r in cancel}
gs, pcts, hit7, hit_any, used = [], [], 0, 0, 0
detail = []
for s in smp:
    r = row_of.get(s.get("rcept_no"))
    try:
        pcts.append(float(s["pct"]))
    except Exception:
        pass
    stt = s.get("start") or ""
    if not r or not re.match(r"^\d{4}-\d{2}-\d{2}$", stt):
        detail.append({"rno": s.get("rcept_no"), "start": stt, "in_index": bool(r)})
        continue
    used += 1
    o, so = D(r["dt"]), D(stt.replace("-", ""))
    gs.append(o - so)
    lst = ix_new_orig_own.get(r["cc"], []) if not r["sub"] else []
    near = n_between(lst, so - 7, so + 7)       # 계약 시작일 ±7일 안에 같은 회사 체결 원공시가 있나(원계약 후보)
    j = bisect.bisect_left(lst, o)
    hit7 += 1 if near else 0
    hit_any += 1 if j else 0
    detail.append({"rno": r["rno"], "dt": r["dt"], "start": stt, "start_to_cancel_days": o - so, "new_orig_within_pm7_of_start": near,
                   "n_prior_new_orig": j, "nearest_prior_gap": (o - lst[j - 1]) if j else None, "start_before_2016": stt < "2016-01-01", "sub": r["sub"]})
H.update({"n_samples": len(smp), "n_with_start_date_and_in_index": used, "start_to_cancel_days": dist(gs),
          "cancel_amount_pct_of_sales": dist(pcts), "new_orig_found_within_pm7_of_contract_start": hit7,
          "has_any_prior_new_orig": hit_any, "detail": detail,
          "note": "start 는 계약 '기간 시작일'이지 체결일이 아니다(체결일 칸은 해지 서식에서 못 읽었다) · 표본 18건이라 비율로 쓰지 않는다"})
res["H_inherited_samples"] = H

with open(OUT, "w", encoding="utf-8") as f:
    json.dump(res, f, ensure_ascii=False, indent=1)

# ---------- 화면 ----------
def show(title, d):
    print("\n## " + title)
    for kk, v in d.items():
        if kk == "detail":
            continue
        print("  %s: %s" % (kk, json.dumps(v, ensure_ascii=False)))


# ---------- I. 운영 classify() 가 이 갈래 제목을 잡는가 ----------
I_ = {}
for st_ in g["subtypes"]:
    rs_ = cl.get(st_["key"], [])
    hit_ = Counter(ops_type(r["nm"]) for r in rs_ if ops_type(r["nm"]))
    I_[st_["key"]] = {"role": st_["role"], "rows": len(rs_), "ops_classify_hit": sum(hit_.values()), "hit_types": dict(hit_),
                      "ty_B_rows": sum(1 for r in rs_ if r["ty"] == "B")}
res["I_ops_classify"] = {"by_subtype": I_, "note": "운영 수집기는 주요사항보고(B)·유가/코스닥만 받는다 — 거래소공시(I) 제목은 규칙에 걸려도 운영 표에 없다"}
print("\n## I_ops_classify")
for kk, v in I_.items():
    if v["ops_classify_hit"] or v["role"] != "noise":
        print("  ", kk, json.dumps(v, ensure_ascii=False))

print("\n## H detail")
for d_ in res["H_inherited_samples"]["detail"]:
    print("  ", json.dumps(d_, ensure_ascii=False))
cc_ = Counter(r["mkt"] for r in can_clean)
res["counts"]["cancel_clean_mkt"] = dict(cc_)
res["counts"]["cancel_clean_auto"] = sum(1 for r in can_clean if r["auto"])
res["counts"]["cancel_orig_sub_line"] = sum(1 for r in can_orig if r["sub"])
res["counts"]["cancel_amend"] = sum(1 for r in cancel if r["hk"] == "amend")
res["counts"]["cancel_clean_rm_has_정"] = sum(1 for r in can_clean if "정" in (r["rm"] or ""))
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(res, f, ensure_ascii=False, indent=1)
for key in ("counts", "A_link", "A_reverse", "B_cooccur", "C_halt_supply", "D_followups", "E_repeat", "F_dilution", "G_neighbors", "H_inherited_samples"):
    show(key, res[key])
print("\n저장:", OUT)
