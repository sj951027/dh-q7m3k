# -*- coding: utf-8 -*-
"""x_g04_merger_split.py — 합병/회사분할 갈래의 추가 집계 (2026-12-28)

색인 사본(atlas_cache.db · 읽기 전용)만 쓴다. DART 호출 0 · 시세 DB 를 열지 않는다 · 수익률 없음.
실행(research/kr_events_20261227 에서):  python -X utf8 atlas/x_g04_merger_split.py
결과: atlas/out_x_g04_merger_split.json + 화면.

하는 일
 A. core 네 가지의 원공시를 '누가 냈나'로 가른다(위에서부터 먼저 걸리는 것):
    ftc_unlisted  공정위 소관 비상장 줄 — 목록의 rm 에 '공'(맨 제목 '회사합병결정' · 기업집단 소속 비상장사의 중요사항 공시)
    never_exch    거래소공시(I)가 색인 10년 안에 한 번도 없는 회사(그때 시장 '?') — 비상장 사업보고서 제출 법인으로 본다
    konex         코넥스
    out_of_window 그때 상장 창 밖[추정] — 유·코 거래소공시 첫 날보다 앞이거나 마지막 날 + 120일보다 뒤(상장 전·상폐 뒤)
    spac          SPAC 의 합병 — 그 회사가 SPAC 공시 이력이 있고 (결정 ±5일 안에 SPAC 합병 거래정지가 있거나 지금 이름이 SPAC 꼴)
    listed_Y/K    상장 일반(유가·코스닥). SPAC 으로 상장한 뒤 보통 회사가 된 곳의 나중 합병은 여기.
    - SPAC 이력 = 색인 안에서 SPAC 운영 공시·SPAC 합병 정지·SPAC 합병 취소 공시를 한 번이라도 냄.
      (회사 이름은 지금 값이라 합병을 끝낸 SPAC 은 이름으로 안 잡힌다 → 공시 이력으로 잡는다.)
 B. 날짜 연결(같은 회사 · 달력 날): 결정 0~1일 안 거래정지(코스닥식 '주권매매거래정지(' / 유가식 '매매거래정지및정지해제' 를 가름)
    · 0~120일 안 소규모합병 이사회 승인 · 0~540일 안 철회/취소 · 1~365일 안 같은 제목 정정.
 C. 분할: 인적/물적을 제목으로 못 가른다 — 제목에 낱말이 든 줄(자회사 줄 꼬리 · 재상장 예심)을 센다.
 D. 겹침: 같은 회사·같은 날 이미 캔 다섯 축(rules_g00_known) · 운영 dart_events.py 의 EVENT_PATTERNS
    (소스 글자를 ast 로 읽는다 — import 하지 않는다 · 운영 수집기는 실행하지 않는다).
"""
import ast, datetime as dt, json, os, re, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import atlas_lib as A  # noqa: E402

YEARS = A.YEARS
G = A.load_rules(os.path.join(HERE, "rules_g04_merger_split.json"))
CL = A.classify(G)
CORE = ["merger", "split", "split_merger", "stock_exch"]
SPAC_NAME = re.compile(r"기업인수목적|호스팩$|스팩\d+호$")   # '아인스팩씨엔에스' 같은 보통 회사를 피한다
SLACK = 120


def d(s):
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def is_orig(r):
    return r["hk"] in ("orig", "attach_add")


def by_cc(rows):
    m = defaultdict(list)
    for r in rows:
        m[r["cc"]].append(d(r["dt"]))
    for k in m:
        m[k].sort()
    return m


def has_within(m, cc, day, lo, hi):
    return any(lo <= (x - day).days <= hi for x in m.get(cc, ()))


def origs(*keys):
    return [r for k in keys for r in CL.get(k, []) if is_orig(r)]


con = A.con()
# 그때 상장 창: 유·코 거래소공시 첫 날~마지막 날
IWIN = {cc: (d(a), d(b)) for cc, a, b in con.execute(
    "SELECT cc, MIN(dt), MAX(dt) FROM t WHERE ty='I' AND mkt IN ('Y','K') GROUP BY cc")}

# SPAC 이력 회사
SPAC_HIST = {r["cc"] for k in ("spac_admin", "halt_spac", "halt_spac_late", "spac_cancel") for r in CL.get(k, [])}
SPAC_NOW = {cc for cc, nm in con.execute("SELECT DISTINCT cc, name FROM t") if SPAC_NAME.search(nm or "")}

# 거래정지 줄(사유 불문): 코스닥식 시작 줄 / 유가식 '정지 및 정지해제'(한 공시에 정지와 해제가 같이 — 짧은 정지로 본다[추정])
start_bids = [b[0] for b in A.bodies() if b[1] == "I" and re.search(r"^주권매매거래정지\(", b[2])]
brief_bids = [b[0] for b in A.bodies() if b[1] == "I" and re.search(r"^매매거래정지및정지해제", b[2])]
HALT_START = by_cc([r for r in A.fetch(start_bids) if is_orig(r)])
HALT_BRIEF = by_cc([r for r in A.fetch(brief_bids) if is_orig(r)])

M = {k: by_cc(origs(k)) for k in ("halt_spac", "halt_spac_late", "halt_merger", "halt_backdoor", "small_board", "withdraw", "spac_cancel", "resume_cancel")}
M["cancel_any"] = by_cc(origs("withdraw", "spac_cancel", "resume_cancel"))
M["halt_mna"] = by_cc(origs("halt_spac", "halt_merger", "halt_backdoor"))
MG = by_cc(origs("merger"))

# 이미 캔 다섯 축 · 운영 규칙
CK = A.classify(A.load_rules(os.path.join(HERE, "rules_g00_known.json")))
KNOWN = {k: {(r["cc"], r["dt"]) for r in rs if is_orig(r) and not r["sub"]} for k, rs in CK.items()}


def ops_patterns():
    src = open(os.path.join(ROOT, "..", "..", "dart_events.py"), encoding="utf-8").read()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "EVENT_PATTERNS":
            return [(re.compile(p), t) for p, t in ast.literal_eval(node.value)]
    raise SystemExit("EVENT_PATTERNS 를 못 찾음")


OPS = ops_patterns()


def ops_classify(nm):
    for p, t in OPS:
        if p.search(nm or ""):
            return t
    return None


OPS_DAY = defaultdict(set)   # (cc, dt) → 같은 날 운영 규칙이 잡는 주요사항보고(B) 원공시 종류
for cc_, dt_, nm_ in con.execute("SELECT cc, dt, nm FROM t WHERE ty='B' AND hk IN ('orig','attach_add')"):
    t_ = ops_classify(nm_)
    if t_:
        OPS_DAY[(cc_, dt_)].add(t_)

CORE_DAY = defaultdict(set)  # (cc, dt) → 같은 날 낸 core 종류
for k_ in CORE:
    for r_ in origs(k_):
        CORE_DAY[(r_["cc"], r_["dt"])].add(k_)


def who(r):
    if "공" in (r["rm"] or ""):
        return "ftc_unlisted"
    if r["mkt"] == "?":
        return "never_exch"
    if r["mkt"] == "N":
        return "konex"
    w = IWIN.get(r["cc"])
    day = d(r["dt"])
    if not w or day < w[0] or day > w[1] + dt.timedelta(days=SLACK):
        return "out_of_window"
    if r["cc"] in SPAC_HIST | SPAC_NOW and (has_within(M["halt_spac"], r["cc"], day, -5, 5) or SPAC_NAME.search(r["name"] or "")):
        return "spac"
    return "listed_Y" if r["mkt"] == "Y" else "listed_K"


WHO = ["listed_Y", "listed_K", "spac", "konex", "out_of_window", "never_exch", "ftc_unlisted"]


def year_tab(rows):
    c = Counter(r["dt"][:4] for r in rows)
    return {y: c.get(y, 0) for y in YEARS}


def fold(rows):
    """(회사, 날) 단위로 접는다."""
    return sorted({(r["cc"], r["dt"]): r for r in rows}.values(), key=lambda r: (r["cc"], r["dt"]))


out = {"note": "색인만 · DART 호출 0 · 수익률 없음 · '그때 상장 창'과 SPAC 가르기는 어림[추정] · 날짜 차이는 달력 날",
       "slack_days": SLACK,
       "spac_corps": {"by_history": len(SPAC_HIST), "by_name_now": len(SPAC_NOW), "union": len(SPAC_HIST | SPAC_NOW),
                      "history_only_name_missed": len(SPAC_HIST - SPAC_NOW)}, "core": {}}

for key in CORE:
    rows = CL.get(key, [])
    orig = [r for r in rows if is_orig(r)]
    amend = by_cc([r for r in rows if r["hk"] == "amend"])
    grp = defaultdict(list)
    for r in orig:
        grp[who(r)].append(r)
    o = {"n_orig": len(orig),
         "bare_title_orig": sum(1 for r in orig if "주요사항보고서" not in r["nm"]),
         "rm_has_gong_orig": sum(1 for r in orig if "공" in (r["rm"] or "")),
         "bare_and_gong_both": sum(1 for r in orig if "주요사항보고서" not in r["nm"] and "공" in (r["rm"] or "")),
         "who": {}}
    for w in WHO:
        rs = grp.get(w, [])
        o["who"][w] = {"n": len(rs), "corps": len({r["cc"] for r in rs}), "event_days": len({(r["cc"], r["dt"]) for r in rs}), "yearly": year_tab(rs)}
    # 호출량 어림용: 상장 일반 + SPAC 이 낸 원공시·정정 수, 회사 수
    lst = ("listed_Y", "listed_K", "spac")
    o["calls_basis"] = {"orig_listed_spac": sum(o["who"][w]["n"] for w in lst),
                        "amend_listed_spac": sum(1 for r in rows if r["hk"] == "amend" and who(r) in lst),
                        "corps_listed_spac": len({r["cc"] for w in lst for r in grp.get(w, [])}),
                        "orig_all": len(orig), "amend_all": sum(1 for r in rows if r["hk"] == "amend"), "corps_all": len({r["cc"] for r in orig})}
    # 확인: 공정위 줄(rm 공)을 낸 회사가 그날 유·코 상장 창 안이었던 행(0 에 가까워야 '공 = 비상장'이 선다)
    o["ftc_rows_inside_listed_window"] = sum(1 for r in grp.get("ftc_unlisted", []) if r["cc"] in IWIN and IWIN[r["cc"]][0] <= d(r["dt"]) <= IWIN[r["cc"]][1])
    # 같은 회사·같은 날 맨 제목(공정위)과 주요사항보고서 꼴을 둘 다 낸 (회사,날)
    bare_days = {(r["cc"], r["dt"]) for r in orig if "주요사항보고서" not in r["nm"]}
    wrap_days = {(r["cc"], r["dt"]) for r in orig if "주요사항보고서" in r["nm"]}
    o["same_day_bare_and_wrapped"] = len(bare_days & wrap_days)
    ev = fold(grp.get("listed_Y", []) + grp.get("listed_K", []))
    n = len(ev)

    def cnt(f, sub=None):
        base = [r for r in ev if sub is None or r["mkt"] == sub]
        k = sum(1 for r in base if f(r))
        return {"n": k, "of": len(base), "share": round(k / len(base), 3) if base else None}

    def both(f):
        return {"all": cnt(f), "Y": cnt(f, "Y"), "K": cnt(f, "K")}

    f_start = lambda r: has_within(HALT_START, r["cc"], d(r["dt"]), 0, 1)
    f_brief = lambda r: has_within(HALT_BRIEF, r["cc"], d(r["dt"]), 0, 1)
    L = {"event_days": n, "corps": len({r["cc"] for r in ev}), "yearly_event_days": year_tab(ev),
         "by_mkt": dict(Counter(r["mkt"] for r in ev)),
         "yearly_by_mkt": {m: year_tab([r for r in ev if r["mkt"] == m]) for m in ("Y", "K")},
         "halt_start_0_1d": both(f_start),
         "halt_brief_0_1d": both(f_brief),
         "halt_mna_0_1d": both(lambda r: has_within(M["halt_mna"], r["cc"], d(r["dt"]), 0, 1)),
         "small_board_0_120d": both(lambda r: has_within(M["small_board"], r["cc"], d(r["dt"]), 0, 120)),
         "cancel_0_540d": both(lambda r: has_within(M["cancel_any"], r["cc"], d(r["dt"]), 0, 540)),
         "amend_1_365d": both(lambda r: has_within(amend, r["cc"], d(r["dt"]), 1, 365)),
         "same_day_known": {k: sum(1 for r in ev if (r["cc"], r["dt"]) in s) for k, s in KNOWN.items()},
         "same_day_known_any": cnt(lambda r: any((r["cc"], r["dt"]) in s for s in KNOWN.values())),
         "same_day_ops_type": dict(Counter(t for r in ev for t in OPS_DAY.get((r["cc"], r["dt"]), ()))),
         "same_day_ops_any": cnt(lambda r: bool(OPS_DAY.get((r["cc"], r["dt"])))),
         "same_day_other_core": dict(Counter(k for r in ev for k in CORE_DAY.get((r["cc"], r["dt"]), ()) if k != key)),
         "in_ops_window_20230601": sum(1 for r in ev if r["dt"] >= "20230601")}
    per = Counter(r["cc"] for r in ev)
    L["corps_with_2plus"] = sum(1 for v in per.values() if v >= 2)
    L["top10_corp_share"] = round(sum(sorted(per.values(), reverse=True)[:10]) / n, 3) if n else None
    prev, near = {}, 0
    for r in ev:
        day = d(r["dt"])
        if r["cc"] in prev and (day - prev[r["cc"]]).days <= 30:
            near += 1
        prev[r["cc"]] = day
    L["again_within_30d"] = near
    perday = Counter(r["dt"] for r in ev)
    L["events_on_days_with_2plus_listed_corps"] = sum(v for v in perday.values() if v >= 2)
    keep = [r for r in ev if not f_start(r)]
    L["no_halt_start"] = {"event_days": len(keep), "corps": len({r["cc"] for r in keep}), "yearly": year_tab(keep),
                          "by_mkt": dict(Counter(r["mkt"] for r in keep))}
    # 코스닥에서 소규모합병 승인 줄이 안 따라온 것(= 소규모가 아닐 수 있는 것 · 유가는 이 줄 자체가 거의 없다)
    if key == "merger":
        kk = [r for r in keep if r["mkt"] == "K" and not has_within(M["small_board"], r["cc"], d(r["dt"]), 0, 120)]
        L["K_no_halt_no_small_board"] = {"event_days": len(kk), "yearly": year_tab(kk)}
    o["listed_general"] = L
    sp = fold(grp.get("spac", []))
    if sp:
        o["spac"] = {"event_days": len(sp), "corps": len({r["cc"] for r in sp}), "yearly": year_tab(sp),
                     "halt_spac_same_day": sum(1 for r in sp if has_within(M["halt_spac"], r["cc"], d(r["dt"]), 0, 0)),
                     "halt_spac_within_5d": sum(1 for r in sp if has_within(M["halt_spac"], r["cc"], d(r["dt"]), -5, 5)),
                     "halt_start_0_1d": sum(1 for r in sp if f_start(r)),
                     "cancel_0_540d": sum(1 for r in sp if has_within(M["cancel_any"], r["cc"], d(r["dt"]), 0, 540)),
                     "halt_spac_late_0_540d": sum(1 for r in sp if has_within(M["halt_spac_late"], r["cc"], d(r["dt"]), 0, 540)),
                     "name_now_is_spac": sum(1 for r in sp if SPAC_NAME.search(r["name"] or ""))}
    out["core"][key] = o

# 운영 규칙이 이 갈래 제목을 잡는가
titles = Counter()
for key in CORE + ["merger_i", "split_i", "split_merger_i", "stock_exch_i", "biz_sell", "biz_buy", "stock_split"]:
    for r in CL.get(key, []):
        titles[(key, ops_classify(r["nm"]))] += 1
out["ops_classify_on_titles"] = {"%s→%s" % k: v for k, v in sorted(titles.items(), key=lambda kv: str(kv[0]))}

# 소규모합병 이사회 승인 줄에서 거꾸로
sb = [r for r in origs("small_board") if not r["sub"]]
out["small_board_back_link"] = {"n": len(sb), "has_merger_B_before_0_120d": sum(1 for r in sb if has_within(MG, r["cc"], d(r["dt"]), -120, 0)),
                                "by_mkt": dict(Counter(r["mkt"] for r in sb)),
                                "lag_days_median": None}
lags = sorted(min((d(r["dt"]) - x).days for x in MG[r["cc"]] if 0 <= (d(r["dt"]) - x).days <= 120)
              for r in sb if has_within(MG, r["cc"], d(r["dt"]), -120, 0))
if lags:
    out["small_board_back_link"]["lag_days_median"] = lags[len(lags) // 2]
    out["small_board_back_link"]["lag_days_p10_p90"] = [lags[len(lags) // 10], lags[len(lags) * 9 // 10]]

# 제목에 인적·물적·소규모 낱말이 든 줄
tails = Counter()
for key in ("merger_i", "split_i", "split_merger_i", "stock_exch_i"):
    for r in origs(key):
        nm = A.squash(r["nm"])
        tag = "소규모합병" if "소규모합병" in nm else "물적분할" if "물적분할" in nm else "인적분할" if "인적분할" in nm else "꼬리 없음"
        tails[(key, tag)] += 1
out["sub_line_tail"] = {"%s·%s" % k: v for k, v in sorted(tails.items())}
word = Counter()
for bid, ty, body, n_, corps, y0, y1 in A.bodies():
    for w in ("인적분할", "물적분할", "재상장예비심사"):
        if w in body:
            word[w] += n_
out["split_kind_words_all_rows"] = dict(word)

# SPAC 합병 결정 날 정지 → 같은 회사 ±5일 합병결정(B) 원공시
hs = origs("halt_spac")
out["halt_spac_back_link"] = {"n": len(hs), "has_merger_B_same_day": sum(1 for r in hs if has_within(MG, r["cc"], d(r["dt"]), 0, 0)),
                              "has_merger_B_within_5d": sum(1 for r in hs if has_within(MG, r["cc"], d(r["dt"]), -5, 5)), "yearly": year_tab(hs)}
# SPAC 소멸합병 정지 → 앞선 합병결정까지 걸린 날
late = origs("halt_spac_late")
ll = sorted(min((d(r["dt"]) - x).days for x in MG[r["cc"]] if (d(r["dt"]) - x).days >= 0) for r in late
            if any((d(r["dt"]) - x).days >= 0 for x in MG.get(r["cc"], ())))
out["halt_spac_late_lag"] = {"n": len(late), "linked": len(ll), "median_days": ll[len(ll) // 2] if ll else None, "min": ll[0] if ll else None, "max": ll[-1] if ll else None}

with open(os.path.join(HERE, "out_x_g04_merger_split.json"), "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)

if __name__ == "__main__":
    yl = lambda t: " ".join("%s:%d" % (y[2:], t[y]) for y in YEARS)
    print("SPAC 회사:", out["spac_corps"])
    for key in CORE:
        o = out["core"][key]
        print("\n## %s — 원공시 %d · 맨 제목 %d · rm 공 %d · 둘 다 %d" % (key, o["n_orig"], o["bare_title_orig"], o["rm_has_gong_orig"], o["bare_and_gong_both"]))
        for w in WHO:
            x = o["who"][w]
            print("  %-14s n=%4d 회사=%4d (회사,날)=%4d | %s" % (w, x["n"], x["corps"], x["event_days"], yl(x["yearly"])))
        print("  호출 어림:", o["calls_basis"], "· 공정위 줄 중 상장 창 안", o["ftc_rows_inside_listed_window"], "· 같은 날 맨 제목+보고서 꼴", o["same_day_bare_and_wrapped"])
        L = o["listed_general"]
        print("  [상장 일반] (회사,날) %d · 회사 %d · 시장 %s" % (L["event_days"], L["corps"], L["by_mkt"]))
        print("   연도별:", yl(L["yearly_event_days"]), "| 유", yl(L["yearly_by_mkt"]["Y"]), "| 코", yl(L["yearly_by_mkt"]["K"]))
        for k in ("halt_start_0_1d", "halt_brief_0_1d", "halt_mna_0_1d", "small_board_0_120d", "cancel_0_540d", "amend_1_365d"):
            print("   %-20s 전체 %s · 유 %s · 코 %s" % (k, *["%d/%d(%s)" % (L[k][m]["n"], L[k][m]["of"], L[k][m]["share"]) for m in ("all", "Y", "K")]))
        print("   같은 날 다섯 축", L["same_day_known"], L["same_day_known_any"])
        print("   같은 날 운영 종류", L["same_day_ops_type"], L["same_day_ops_any"], "· 2023-06~", L["in_ops_window_20230601"])
        print("   같은 날 다른 core", L["same_day_other_core"])
        print("   2번 이상 회사 %d · 상위10 %s · 30일 안 재공시 %d · 같은 날 상장사 둘 이상인 날의 사건 %d" % (
            L["corps_with_2plus"], L["top10_corp_share"], L["again_within_30d"], L["events_on_days_with_2plus_listed_corps"]))
        nh = L["no_halt_start"]
        print("   코스닥식 정지(0~1일) 없는 것 %d(회사 %d · %s) | %s" % (nh["event_days"], nh["corps"], nh["by_mkt"], yl(nh["yearly"])))
        if "K_no_halt_no_small_board" in L:
            print("   코스닥 · 정지 없음 · 소규모 승인 줄 없음:", L["K_no_halt_no_small_board"]["event_days"], "|", yl(L["K_no_halt_no_small_board"]["yearly"]))
        if "spac" in o:
            s = dict(o["spac"]); y = s.pop("yearly")
            print("  [SPAC]", s, "|", yl(y))
    print("\n운영 규칙이 제목을 잡는가:", out["ops_classify_on_titles"])
    print("소규모합병 이사회 승인 → 앞 합병결정:", out["small_board_back_link"])
    print("자회사 줄 꼬리:", out["sub_line_tail"], "· 낱말 든 행(전체 색인):", out["split_kind_words_all_rows"])
    print("SPAC 결정 날 정지 → 합병결정:", out["halt_spac_back_link"])
    print("SPAC 소멸합병 정지 ← 합병결정:", out["halt_spac_late_lag"])
