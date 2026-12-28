# -*- coding: utf-8 -*-
"""x_g01_earnings.py — 영업실적 공정공시(잠정실적) 갈래의 추가 집계 (2026-12-28)

색인(atlas_cache.db · 제목·날짜)만 쓴다. DART 호출 0건 · 시세 DB 를 열지 않는다 · 수익률 계산 없음.
분기 귀속은 '접수일 바로 앞의 분기 말(3·6·9·12월 말)' — 12월 결산을 가정한 어림이다(색인에 결산월·대상 분기가 없다).
법정 마감(분기·반기 45일 · 사업보고서 90일)까지 남은 날 = 정기보고서가 마감일에 나온다고 볼 때의 어림 — 실제 접수일은 색인에 없다(A 종류 없음).
실행: python -X utf8 atlas/x_g01_earnings.py   →  atlas/out_x_g01_earnings.json
"""
import bisect, datetime as dt, json, os, re, statistics, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import atlas_lib as A  # noqa: E402

OUT = {}
G = A.load_rules(os.path.join(HERE, "rules_g01_earnings.json"))
CL = A.classify(G)
CORE = ["prelim_consol", "prelim_sep"]


def d(s):
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def qend_before(day):
    """접수일 바로 앞(같은 날 포함 안 함)의 분기 말."""
    y = day.year
    cands = [dt.date(y - 1, 12, 31), dt.date(y, 3, 31), dt.date(y, 6, 30), dt.date(y, 9, 30), dt.date(y, 12, 31)]
    return max(c for c in cands if c < day)


def pct(a, b):
    return round(100.0 * a / b, 1) if b else None


def quant(xs, qs=(0.1, 0.25, 0.5, 0.75, 0.9)):
    xs = sorted(xs)
    if not xs:
        return {}
    return {str(q): xs[min(len(xs) - 1, int(q * len(xs)))] for q in qs}


def rows_by(pattern, tys):
    pat = re.compile(pattern)
    bids = [b[0] for b in A.bodies() if b[1] in tys and pat.search(b[2])]
    return A.fetch(bids)


def days_set(rs, orig_only=True):
    return {(r["cc"], r["dt"]) for r in rs if (not orig_only or r["hk"] in ("orig", "attach_add"))}


# ---------- 0. 바탕: 회사별 거래소공시(I) 첫날·끝날, 그때 시장 ----------
con = A.con()
life = {cc: (a, b) for cc, a, b in con.execute("SELECT cc, MIN(dt), MAX(dt) FROM t WHERE ty='I' GROUP BY cc")}
mk_tl = defaultdict(list)
for cc, day, mkt in con.execute("SELECT cc, dt, mkt FROM t WHERE ty='I' AND mkt IN ('Y','K','N') ORDER BY cc, dt"):
    mk_tl[cc].append((day, mkt))


def mkt_at(cc, day):
    lst = mk_tl.get(cc)
    if not lst:
        return "?"
    i = bisect.bisect_right(lst, (day, "~"))
    return lst[i - 1][1] if i > 0 else lst[0][1]


core_clean = [r for k in CORE for r in A.clean_orig(CL.get(k, []))]
OUT["core_clean_rows"] = len(core_clean)
ev_days = defaultdict(set)          # (cc, dt) → {subtype}
for k in CORE:
    for r in A.clean_orig(CL.get(k, [])):
        ev_days[(r["cc"], r["dt"])].add(k)
OUT["core_event_days"] = len(ev_days)
OUT["same_day_consol_and_sep"] = sum(1 for v in ev_days.values() if len(v) == 2)
OUT["core_corps"] = len({k[0] for k in ev_days})

# ---------- 1. 분기 귀속 · 분기 말부터 며칠 뒤 · 법정 마감까지 남은 날(어림) ----------
win = defaultdict(list)             # (cc, 분기 말) → [접수일…]
for (cc, day) in ev_days:
    q = qend_before(d(day))
    win[(cc, q)].append(day)
for k in win:
    win[k].sort()
OUT["corp_quarters"] = len(win)
nd = Counter(min(len(v), 4) for v in win.values())
OUT["corp_quarter_by_n_event_days(4=4+)"] = dict(sorted(nd.items()))
first_lag = {"Q4(12월 말)": [], "Q1~Q3": []}
lead = {"Q4(12월 말)": [], "Q1~Q3": []}
late = Counter()
for (cc, q), days in win.items():
    lag = (d(days[0]) - q).days
    typ = "Q4(12월 말)" if q.month == 12 else "Q1~Q3"
    dl = 90 if q.month == 12 else 45
    first_lag[typ].append(lag)
    lead[typ].append(dl - lag)
    if lag > dl:
        late[typ] += 1
OUT["first_filing_lag_days_from_quarter_end"] = {t: {"n": len(v), "quantiles": quant(v), "mean": round(statistics.mean(v), 1)} for t, v in first_lag.items()}
OUT["days_before_statutory_deadline(approx)"] = {t: {"n": len(v), "quantiles": quant(v), "share_ge_7d": pct(sum(1 for x in v if x >= 7), len(v)),
                                                      "share_ge_14d": pct(sum(1 for x in v if x >= 14), len(v)),
                                                      "after_deadline": late[t], "lag_le_4d(귀속 애매)": sum(1 for x in first_lag[t] if x <= 4)} for t, v in lead.items()}

# 분기당 3일 이상 내는 회사(월별 숫자를 보통 제목으로 내는 곳)
per_corp_q = defaultdict(list)
for (cc, q), days in win.items():
    per_corp_q[cc].append(len(days))
monthly_like = {cc for cc, v in per_corp_q.items() if len(v) >= 4 and statistics.median(v) >= 3}
name_of = {}
for r in core_clean:
    name_of[r["cc"]] = r["name"]
ml_rows = sum(1 for r in core_clean if r["cc"] in monthly_like)
OUT["monthly_like_corps(분기당 사건일 중앙 3 이상)"] = {"corps": len(monthly_like), "clean_rows": ml_rows, "share_of_core_clean": pct(ml_rows, len(core_clean)),
                                                "names": sorted(name_of[c] for c in monthly_like)[:40]}
extra_days = sum(len(v) - 1 for v in win.values())
OUT["event_days_beyond_first_in_quarter"] = extra_days

# ---------- 2. 분기 창별 낸 회사 수 ÷ 그때 상장(거래소공시가 앞뒤로 있는) 회사 수 ----------
qends = []
y = 2015
q = dt.date(2015, 12, 31)
while q <= dt.date(2026, 9, 30):
    qends.append(q)
    m = q.month + 3
    yy = q.year + (1 if m > 12 else 0)
    m = m - 12 if m > 12 else m
    last = (dt.date(yy + (1 if m == 12 else 0), 1 if m == 12 else m + 1, 1) - dt.timedelta(days=1))
    q = last
life_d = {cc: (d(a), d(b)) for cc, (a, b) in life.items()}


def active(cc, qq):
    """그 분기 창(분기 말 다음 날~92일 뒤)에 거래소공시가 앞뒤로 걸쳐 있는 회사인가 — 그때 상장의 대리."""
    a, b = life_d[cc]
    return a <= qq + dt.timedelta(days=92) and b >= qq


cov = {}
filed_by_q = defaultdict(set)
for (cc, qq) in win:
    filed_by_q[qq].add(cc)
for qq in qends:
    key = "%d-%02d" % (qq.year, qq.month)
    qs = qq.strftime("%Y%m%d")
    act = {"Y": 0, "K": 0}
    fil = {"Y": 0, "K": 0}
    for cc in life_d:
        if active(cc, qq):
            m = mkt_at(cc, qs)
            if m in act:
                act[m] += 1
                if cc in filed_by_q[qq]:
                    fil[m] += 1
    cov[key] = {"active_Y": act["Y"], "filed_Y": fil["Y"], "pct_Y": pct(fil["Y"], act["Y"]),
                "active_K": act["K"], "filed_K": fil["K"], "pct_K": pct(fil["K"], act["K"]),
                "filed_all": len(filed_by_q[qq])}
OUT["coverage_by_quarter_window"] = cov
yr_cov = {}
for yv in range(2016, 2027):
    # 그 해에 '발표된' 네 창: 전년 12월 말 · 3 · 6 · 9월 말
    ks = ["%d-12" % (yv - 1), "%d-03" % yv, "%d-06" % yv, "%d-09" % yv]
    ks = [k for k in ks if k in cov]
    yr_cov[str(yv)] = {"pct_Y_mean": round(statistics.mean(cov[k]["pct_Y"] for k in ks), 1), "pct_K_mean": round(statistics.mean(cov[k]["pct_K"] for k in ks), 1),
                       "filed_mean": round(statistics.mean(cov[k]["filed_all"] for k in ks))}
OUT["coverage_by_report_year(mean of 4 windows)"] = yr_cov

# ---------- 3. 한 회사가 꾸준히 내는가 ----------
ratio_all, ratio_after = [], []
steady = Counter()
by_corp_q = defaultdict(set)
for (cc, qq) in win:
    by_corp_q[cc].add(qq)
for cc, qs in by_corp_q.items():
    act = [qq for qq in qends if active(cc, qq)]
    if not act:
        continue
    r_all = len([qq for qq in act if qq in qs]) / len(act)
    first = min(qs)
    aft = [qq for qq in act if qq >= first]
    r_aft = len([qq for qq in aft if qq in qs]) / len(aft) if aft else None
    ratio_all.append(r_all)
    if aft and len(aft) >= 8:
        ratio_after.append(r_aft)
        steady["0.9 이상" if r_aft >= 0.9 else "0.75~0.9" if r_aft >= 0.75 else "0.5~0.75" if r_aft >= 0.5 else "0.25~0.5" if r_aft >= 0.25 else "0.25 미만"] += 1
OUT["regularity"] = {
    "corps": len(ratio_all), "ratio_all_quantiles": {k: round(v, 2) for k, v in quant(ratio_all).items()},
    "corps_with_8plus_windows_after_first": len(ratio_after), "ratio_after_first_quantiles": {k: round(v, 2) for k, v in quant(ratio_after).items()},
    "ratio_after_first_bins": dict(steady)}
nq = Counter()
for cc, qs in by_corp_q.items():
    n = len(qs)
    nq["1"] += n == 1
    nq["2~3"] += 2 <= n <= 3
    nq["4~11"] += 4 <= n <= 11
    nq["12~27"] += 12 <= n <= 27
    nq["28~39"] += 28 <= n <= 39
    nq["40~44"] += n >= 40
OUT["corps_by_n_quarters_filed(44 창 가운데)"] = dict(nq)
# 한 해 네 창을 다 낸 회사 수
full = {}
for yv in range(2016, 2027):
    ks = [dt.date(yv - 1, 12, 31), dt.date(yv, 3, 31), dt.date(yv, 6, 30), dt.date(yv, 9, 30)]
    full[str(yv)] = sum(1 for cc, qs in by_corp_q.items() if all(k in qs for k in ks))
OUT["corps_filing_all_4_windows_in_year"] = full
# 4분기만 내는 회사 / 분기도 내는 회사
only_q4 = sum(1 for cc, qs in by_corp_q.items() if all(qq.month == 12 for qq in qs))
OUT["corps_only_q4_window"] = only_q4
OUT["corp_quarters_by_quarter_type"] = dict(Counter("Q4(1~3월 발표)" if qq.month == 12 else "Q%d" % (qq.month // 3) for (_, qq) in win))

# ---------- 4. 요일 · 월 · 날짜 쏠림 ----------
firsts = [(cc, days[0]) for (cc, qq), days in win.items()]
wd = Counter("월화수목금토일"[d(day).weekday()] for _, day in firsts)
OUT["weekday_first_filing"] = {k: wd.get(k, 0) for k in "월화수목금토일"}
mo = Counter(day[4:6] for _, day in firsts)
OUT["month_first_filing"] = {k: mo.get(k, 0) for k in sorted(mo)}
per_day = Counter(day for _, day in firsts)
tot = len(firsts)
OUT["date_concentration"] = {
    "distinct_dates": len(per_day), "max_corps_one_day": max(per_day.values()), "top5_dates": per_day.most_common(5),
    "share_on_days_ge_30_corps": pct(sum(v for v in per_day.values() if v >= 30), tot),
    "share_on_days_ge_10_corps": pct(sum(v for v in per_day.values() if v >= 10), tot),
    "share_on_days_lt_5_corps": pct(sum(v for v in per_day.values() if v < 5), tot)}

# ---------- 5. 예고(결산실적공시예고) · IR 안내 → 잠정실적 ----------
def by_corp_dates(rs):
    out = defaultdict(list)
    for r in rs:
        if r["hk"] in ("orig", "attach_add"):
            out[r["cc"]].append(d(r["dt"]))
    for k in out:
        out[k].sort()
    return out


notice = by_corp_dates(CL.get("notice", []))
irn = by_corp_dates(CL.get("ir_notice", []))


def has_before(tl, cc, day, lo, hi):
    """day 의 lo~hi 일 앞에 같은 회사의 공시가 있는가(lo ≤ 간격 ≤ hi)."""
    lst = tl.get(cc)
    if not lst:
        return False
    i = bisect.bisect_left(lst, day - dt.timedelta(days=hi))
    return i < len(lst) and lst[i] <= day - dt.timedelta(days=lo)


n_f = len(firsts)
pre_notice = sum(1 for cc, day in firsts if has_before(notice, cc, d(day), 1, 45))
pre_notice0 = sum(1 for cc, day in firsts if has_before(notice, cc, d(day), 0, 0))
pre_ir = sum(1 for cc, day in firsts if has_before(irn, cc, d(day), 1, 30))
pre_any = sum(1 for cc, day in firsts if has_before(notice, cc, d(day), 1, 45) or has_before(irn, cc, d(day), 1, 30))
core_tl = defaultdict(list)
for cc, day in firsts:
    core_tl[cc].append(d(day))
for k in core_tl:
    core_tl[k].sort()
gaps = []
n_notice = 0
for cc, lst in notice.items():
    for nd_ in lst:
        n_notice += 1
        c = core_tl.get(cc, [])
        i = bisect.bisect_right(c, nd_)
        if i < len(c) and (c[i] - nd_).days <= 45:
            gaps.append((c[i] - nd_).days)
OUT["notice_link"] = {
    "first_filings": n_f, "preceded_by_notice_1_45d": pre_notice, "pct": pct(pre_notice, n_f), "notice_same_day": pre_notice0,
    "preceded_by_ir_notice_1_30d": pre_ir, "pct_ir": pct(pre_ir, n_f), "preceded_by_either": pre_any, "pct_either": pct(pre_any, n_f),
    "notices_orig": n_notice, "notices_followed_by_core_within_45d": len(gaps), "pct_followed": pct(len(gaps), n_notice), "gap_days_quantiles": quant(gaps)}

# ---------- 6. 손익구조 30% 변동(연간) — 잠정실적과의 관계 ----------
ch = A.clean_orig(CL.get("chg30_over", []))
OUT["chg30_title_by_market"] = dict(Counter(("변동" if "이상변동" in r["body"] else "변경") + "/" + r["mkt"] for r in ch))
OUT["chg30_month"] = dict(sorted(Counter(r["dt"][4:6] for r in ch).items()))
ch_days = {(r["cc"], r["dt"]) for r in ch}
ch_win = defaultdict(list)
for cc, day in ch_days:
    ch_win[(cc, qend_before(d(day)))].append(day)
rel = Counter()
ch_lag = []
for (cc, qq), days in ch_win.items():
    days.sort()
    if qq.month != 12:
        rel["1~3월 밖(다른 창)"] += 1
        continue
    ch_lag.append((d(days[0]) - qq).days)
    cdays = win.get((cc, qq))
    if not cdays:
        rel["잠정실적 없음(손익구조만)"] += 1
    elif cdays[0] == days[0]:
        rel["같은 날"] += 1
    elif cdays[0] < days[0]:
        rel["잠정실적이 먼저"] += 1
    else:
        rel["손익구조가 먼저"] += 1
OUT["chg30_vs_core_in_q4_window"] = dict(rel)
OUT["chg30_lag_days_from_dec31"] = {"n": len(ch_lag), "quantiles": quant(ch_lag), "share_lead_ge_14d_before_90d_deadline": pct(sum(1 for x in ch_lag if 90 - x >= 14), len(ch_lag))}
ch_corps = {r["cc"] for r in ch}
core_corps = set(by_corp_q)
OUT["chg30_corps"] = {"chg30": len(ch_corps), "core": len(core_corps), "both": len(ch_corps & core_corps), "chg30_only": len(ch_corps - core_corps), "core_only": len(core_corps - ch_corps)}
# 4분기 창: 잠정실적 또는 손익구조 가운데 하나라도 낸 회사 ÷ 그때 상장 회사
q4cov = {}
for qq in qends:
    if qq.month != 12:
        continue
    qs = qq.strftime("%Y%m%d")
    either = filed_by_q[qq] | {cc for (cc, q2) in ch_win if q2 == qq}
    act = fil = 0
    for cc in life_d:
        if active(cc, qq) and mkt_at(cc, qs) in ("Y", "K"):
            act += 1
            fil += cc in either
    q4cov[str(qq.year + 1)] = {"active": act, "core_or_chg30": fil, "pct": pct(fil, act), "core_filed": cov["%d-12" % qq.year]["filed_Y"] + cov["%d-12" % qq.year]["filed_K"]}
OUT["q4_window_core_or_chg30_coverage"] = q4cov

# ---------- 7. 같은 회사·같은 날 겹침 ----------
core_set = set(ev_days)
G0 = A.load_rules(os.path.join(HERE, "rules_g00_known.json"))
C0 = A.classify(G0)
ov = {}
for k in ("trust_new", "retire", "supply_new", "cb_issue", "capex", "trust_end"):
    s = days_set(C0.get(k, []))
    ov["g00." + k] = {"days": len(s), "same_day_with_core": len(s & core_set)}
K41 = {"paid_in(유상증자결정)": ("^유상증자결정$", ["B"]), "bonus(무상증자결정)": ("^무상증자결정$", ["B"]), "reduction(감자결정)": ("^감자결정$", ["B"]),
       "bb_direct(자기주식취득결정)": ("^자기주식취득결정$", ["B"]), "bb_sell(자기주식처분결정)": ("^자기주식처분결정$", ["B"])}
k41_all = set()
for k, (p, tys) in K41.items():
    s = days_set(rows_by(p, tys))
    k41_all |= s
    ov["k41." + k] = {"days": len(s), "same_day_with_core": len(s & core_set)}
for k in ("trust_new", "trust_end", "cb_issue"):
    k41_all |= days_set(C0.get(k, []))
ov["k41.8종 합"] = {"days": len(k41_all), "same_day_with_core": len(k41_all & core_set), "pct_of_core_days": pct(len(k41_all & core_set), len(core_set))}
others = {"현금현물배당결정": ("^현금현물배당결정", ["I"]), "주주총회소집결의": ("^주주총회소집결의", ["I"]), "감사보고서제출": ("^감사보고서제출", ["I"])}
for k, (p, tys) in others.items():
    s = days_set(rows_by(p, tys))
    ov["기타." + k] = {"days": len(s), "same_day_with_core": len(s & core_set), "pct_of_core_days": pct(len(s & core_set), len(core_set))}
for k in ("chg30_over", "guidance", "plan", "notice", "ir_notice", "fair_misc", "fair_misc_shret"):
    s = days_set(CL.get(k, []))
    ov["이웃." + k] = {"days": len(s), "same_day_with_core": len(s & core_set), "pct_of_core_days": pct(len(s & core_set), len(core_set))}
g00_all = set()
for k in ("trust_new", "retire", "supply_new", "cb_issue", "capex"):
    g00_all |= days_set(C0.get(k, []))
ov["g00.다섯 축 합"] = {"days": len(g00_all), "same_day_with_core": len(g00_all & core_set), "pct_of_core_days": pct(len(g00_all & core_set), len(core_set))}
OUT["same_day_overlap"] = ov

# ---------- 8. 운영 분류 규칙(dart_events.py EVENT_PATTERNS — 읽어서 옮겨 적은 사본)이 이 갈래 제목을 잡는가 ----------
OPS = ["유무상증자", "유상증자", "무상증자", "전환사채", "신주인수권부사채", "교환사채", "감자", "주식소각", "자기주식.{0,6}취득", "자기주식.{0,6}처분", r"주식\s*분할", r"주식\s*병합"]
ops_hit = {}
for st in G["subtypes"]:
    rs = CL.get(st["key"], [])
    ops_hit[st["key"]] = sum(1 for r in rs if any(re.search(p, r["nm"] or "") for p in OPS))
OUT["ops_classify_title_hits(운영 수집은 B 종류만 — 이 갈래는 전부 I)"] = ops_hit

# ---------- 9. 기간별 건수 · 이미 받아 둔 3년 날짜 목록과 대조 ----------
def n_between(rs, a, b):
    return sum(1 for r in rs if a <= r["dt"] <= b)


OUT["core_clean_by_period"] = {"2016-01~2022-12": n_between(core_clean, "20160101", "20221231"), "2016-01~2023-03": n_between(core_clean, "20160101", "20230402"),
                               "2023-04-03~2026-10-02": n_between(core_clean, "20230403", "20261002"), "2023-06-26~": n_between(core_clean, "20230626", "20991231")}
OUT["chg30_clean_by_period"] = {"2016-01~2022-12": n_between(ch, "20160101", "20221231"), "2023-04-03~2026-10-02": n_between(ch, "20230403", "20261002")}
allcore = [r for k in CORE + ["prelim_monthly"] for r in CL.get(k, [])]
w = [r for r in allcore if "20230403" <= r["dt"] <= "20261002" and r["mkt"] in ("Y", "K")]
allch = [r for k in ("chg30_over", "chg30_under") for r in CL.get(k, [])]
w2 = [r for r in allch if "20230403" <= r["dt"] <= "20261002" and r["mkt"] in ("Y", "K")]
OUT["crosscheck_3y_window(2023-04-03~2026-10-02 · 유가·코스닥 · 정정·자회사 줄 포함 전 행)"] = {
    "prelim_rows": len(w), "prelim_corps": len({r["cc"] for r in w}), "handed_over_prelim": "8,022건(757종목) — DESIGN_right_tail_20261225 §표",
    "chg30_rows": len(w2), "handed_over_chg30": "8,260건"}

# ---------- 10. 정정 · 자회사 줄 ----------
am = [r for k in CORE for r in CL.get(k, []) if r["hk"] == "amend"]
orig_tl = defaultdict(list)
for k in CORE:
    for r in CL.get(k, []):
        if r["hk"] in ("orig", "attach_add"):
            orig_tl[r["cc"]].append(d(r["dt"]))
for k in orig_tl:
    orig_tl[k].sort()
ag = []
for r in am:
    lst = orig_tl.get(r["cc"], [])
    i = bisect.bisect_right(lst, d(r["dt"]))
    if i > 0:
        ag.append((d(r["dt"]) - lst[i - 1]).days)
OUT["amend_gap_days_to_prev_orig"] = {"n_amend": len(am), "linked": len(ag), "quantiles": quant(ag), "same_day": sum(1 for x in ag if x == 0), "within_7d": sum(1 for x in ag if x <= 7)}
subs = [r for k in CORE for r in CL.get(k, []) if r["hk"] in ("orig", "attach_add") and r["sub"]]
sub_days = {(r["cc"], r["dt"]) for r in subs}
OUT["sub_lines"] = {"rows": len(subs), "corps": len({r["cc"] for r in subs}), "corp_days": len(sub_days), "same_day_as_own_core": len(sub_days & core_set),
                    "top_corps": Counter(r["name"] for r in subs).most_common(8), "by_year": dict(sorted(Counter(r["dt"][:4] for r in subs).items()))}
konex = [r for k in CORE for r in CL.get(k, []) if r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] == "N"]
OUT["konex_own_orig"] = len(konex)

# 수시공시의무관련사항(공정공시) — 꼬리가 있는 것의 낱말 분포
fm = [r for k in ("fair_misc", "fair_misc_shret") for r in A.clean_orig(CL.get(k, []))]
bare = sum(1 for r in fm if r["body"] == "수시공시의무관련사항(공정공시)")
kw = Counter()
for r in fm:
    b = r["body"][len("수시공시의무관련사항(공정공시)"):]
    if not b:
        continue
    for name, p in (("배당·주주환원·자기주식", "배당|주주환원|주주가치|자기주식|자사주|소각"), ("대표이사·임원", "대표이사|임원|사임|선임"), ("계약·수주·공급·MOU", "계약|수주|공급|MOU|양해각서|LOI|협약"),
                    ("증자·사채·자금", "증자|사채|자금조달"), ("타법인·양수도·합병·분할", "타법인|양수도|합병|분할|매각|인수"), ("임상·허가·특허·기술", "임상|허가|특허|기술|승인")):
        if re.search(p, b):
            kw[name] += 1
            break
    else:
        kw["그 밖"] += 1
OUT["fair_misc_breakdown(clean)"] = {"total": len(fm), "bare_title(꼬리 없음)": bare, "tail_keywords": dict(kw)}

# ---------- 11. 엄격판(월별 수치를 보통 제목으로 내는 14개사를 뺀 것) · 연도별 회사·분기 · 시장별 앞섬 ----------
strict = {k: v for k, v in win.items() if k[0] not in monthly_like}
OUT["strict(월별형 회사 뺌)"] = {
    "corp_quarters": len(strict), "corps": len({k[0] for k in strict}), "event_days": sum(len(v) for v in strict.values()),
    "clean_rows": len(core_clean) - ml_rows, "corp_quarters_with_2plus_days": sum(1 for v in strict.values() if len(v) >= 2)}
yr_cq = Counter()
for (cc, qq), days in win.items():
    yr_cq[days[0][:4]] += 1
OUT["corp_quarters_by_first_filing_year"] = {y_: yr_cq.get(y_, 0) for y_ in A.YEARS}
lead_m = defaultdict(list)
for (cc, qq), days in strict.items():
    if qq.month == 12:
        continue
    lead_m[mkt_at(cc, days[0])].append(45 - (d(days[0]) - qq).days)
OUT["strict_q1_q3_days_before_45d_deadline_by_market"] = {m: {"n": len(v), "quantiles": quant(v), "share_ge_7d": pct(sum(1 for x in v if x >= 7), len(v)),
                                                              "share_ge_14d": pct(sum(1 for x in v if x >= 14), len(v))} for m, v in lead_m.items()}
own_amend = [r for k in CORE for r in CL.get(k, []) if r["hk"] == "amend" and not r["sub"] and r["mkt"] != "N"]
OUT["core_amend_own(자회사 줄·코넥스 뺀 정정)"] = len(own_amend)
OUT["core_rows_all_for_calls"] = {"clean_orig": len(core_clean), "clean_amend": len(own_amend), "sub_line_orig": len(subs),
                                  "all_rows": sum(len(CL.get(k, [])) for k in CORE)}
# 한 번이라도 낸 회사의 그때 시장(첫 공시 기준) · 꾸준한 회사(첫 공시 뒤 0.9 이상)의 시장
first_mkt = Counter()
for cc, qs in by_corp_q.items():
    fq = min(qs)
    first_mkt[mkt_at(cc, win[(cc, fq)][0])] += 1
OUT["core_corps_by_market_at_first_filing"] = dict(first_mkt)

with open(os.path.join(HERE, "out_x_g01_earnings.json"), "w", encoding="utf-8") as f:
    json.dump(OUT, f, ensure_ascii=False, indent=1, default=str)
print(json.dumps(OUT, ensure_ascii=False, indent=1, default=str))
