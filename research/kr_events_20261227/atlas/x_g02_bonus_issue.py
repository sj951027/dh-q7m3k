# -*- coding: utf-8 -*-
"""x_g02_bonus_issue.py — 무상증자 갈래의 추가 집계 (2026-12-28)

색인(atlas_cache.db · 읽기 전용)만 쓴다. DART 호출 0건 · 시세 DB 를 열지 않는다 · 수익률을 계산하지 않는다.
실행(research/kr_events_20261227 에서):  python -X utf8 atlas/x_g02_bonus_issue.py
결과: atlas/out_x_g02_bonus_issue.json

세는 것
  A. 본체(B 무상증자결정 원공시)의 속 — 그때 시장 · 제목 꼴(주요사항보고서 포장 / 맨 제목) · rm · 그때 상장으로 좁힌 수
  B. 결정 → 권리락(무상증자) 날짜 차(같은 회사 · 달력일과 평일 수) · 거꾸로 권리락 → 앞선 결정
  C. 결정 ↔ 주권매매거래정지(무상증자) 날짜 차
  D. 같은 회사·같은 날(±3일) 다른 사건 — 이미 캔 다섯 축 + 유상증자·배당·실적 등
  E. 한 회사가 되풀이하는 정도
  F. 정정 — 어느 원공시에 붙나 · 결정 뒤 며칠 · 권리락 앞/뒤
  G. 달·요일 분포 · 접수번호 앞 8자리 ≠ 접수일
  H. 운영 표(2023-06~ · Y/K)와 겹치는 범위
  I. 유무상증자 → 권리락(유상/무상)
평일 수 = 월~금만 센 것(공휴일을 빼지 않았다 — 거래일 달력은 시세 DB 에 있어 열지 않았다).
"""
import bisect, json, os, re, sys
from collections import Counter, defaultdict
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import atlas_lib as A  # noqa: E402

RULES = os.path.join(HERE, "rules_g02_bonus_issue.json")
KNOWN = os.path.join(HERE, "rules_g00_known.json")
OUT = os.path.join(HERE, "out_x_g02_bonus_issue.json")


def d8(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def cal_gap(a, b):
    return (d8(b) - d8(a)).days


def wk_gap(a, b):
    """a 다음 날부터 b 까지의 평일(월~금) 수. 공휴일은 빼지 않는다."""
    x, y, n = d8(a), d8(b), 0
    while x < y:
        x += timedelta(days=1)
        if x.weekday() < 5:
            n += 1
    return n


def pct(v, qs=(0, 5, 25, 50, 75, 95, 100)):
    v = sorted(v)
    if not v:
        return {}
    out = {}
    for q in qs:
        i = min(len(v) - 1, max(0, int(round(q / 100 * (len(v) - 1)))))
        out["p%d" % q] = v[i]
    out["n"] = len(v)
    return out


def bucket(v, edges):
    """edges=[(이름, lo, hi)] 닫힌 구간."""
    c = Counter()
    for x in v:
        for nm, lo, hi in edges:
            if lo <= x <= hi:
                c[nm] += 1
                break
        else:
            c["그 밖"] += 1
    return dict(c)


def is_orig(r):
    return r["hk"] in ("orig", "attach_add")


def by_cc(rows):
    m = defaultdict(list)
    for r in rows:
        m[r["cc"]].append(r)
    for k in m:
        m[k].sort(key=lambda r: (r["dt"], r["rno"]))
    return m


def rows_of_body(pattern, tys=("B", "I", "D")):
    pat = re.compile(pattern)
    bids = [b[0] for b in A.bodies() if b[1] in tys and pat.search(b[2])]
    return A.fetch(bids)


def main():
    g = A.load_rules(RULES)
    cl = A.classify(g)
    out = {}

    core_all = cl.get("bonus_decide", [])
    core_orig = [r for r in core_all if is_orig(r)]
    core_amend = [r for r in core_all if r["hk"] == "amend"]
    clean = A.clean_orig(core_all)
    listed = [r for r in clean if r["mkt"] in ("Y", "K")]

    # ---------- A. 본체의 속
    wrapped = sum(1 for r in core_orig if A.squash(r["nm"]).lstrip("[첨부추가]").startswith("주요사항보고서("))
    bare = [r for r in core_orig if "주요사항보고서" not in A.squash(r["nm"])]
    q_rows = [r for r in core_orig if r["mkt"] == "?"]
    yr_listed = Counter(r["dt"][:4] for r in listed)
    yr_mkt = defaultdict(Counter)
    for r in listed:
        yr_mkt[r["dt"][:4]][r["mkt"]] += 1
    per_corp = Counter(r["cc"] for r in listed)
    out["A_core"] = {
        "n_orig": len(core_orig), "n_amend": len(core_amend),
        "mkt_then_orig": dict(Counter(r["mkt"] for r in core_orig)),
        "title_wrapped_주요사항보고서": wrapped, "title_bare": len(bare),
        "bare_rm": dict(Counter(r["rm"] for r in bare)), "bare_mkt": dict(Counter(r["mkt"] for r in bare)),
        "rm_orig": dict(Counter(r["rm"] for r in core_orig)),
        "unknown_mkt_n": len(q_rows), "unknown_mkt_cls_now": dict(Counter(r["cls"] for r in q_rows)),
        "unknown_mkt_rm": dict(Counter(r["rm"] for r in q_rows)),
        "n_clean_tool": len(clean),
        "n_listed_then": len(listed), "corps_listed_then": len(per_corp),
        "event_days_listed_then": len({(r["cc"], r["dt"]) for r in listed}),
        "distinct_dates_listed_then": len({r["dt"] for r in listed}),
        "yearly_listed_then": {y: yr_listed.get(y, 0) for y in A.YEARS},
        "yearly_by_mkt": {y: dict(yr_mkt[y]) for y in A.YEARS},
        "mkt_listed_then": dict(Counter(r["mkt"] for r in listed)),
        "cls_now_listed_then": dict(Counter(r["cls"] for r in listed)),
        "same_corp_same_day_dups": len(listed) - len({(r["cc"], r["dt"]) for r in listed}),
    }

    # ---------- B. 결정 → 권리락(무상증자)
    ex_rows = [r for k in ("bonus_exright", "bonus_exright_div") for r in cl.get(k, []) if is_orig(r)]
    bare_ex = [r for r in cl.get("exright_bare", []) if is_orig(r)]
    ex_by = by_cc(ex_rows)
    bare_by = by_cc(bare_ex)
    dec_by = by_cc(listed)
    WIN = 180
    link = {}          # 결정 rno → (권리락 행, 달력일, 평일)
    used_ex = set()
    for cc, decs in dec_by.items():
        exs = ex_by.get(cc, [])
        for i, d in enumerate(decs):
            nxt = decs[i + 1]["dt"] if i + 1 < len(decs) else "99999999"
            for e in exs:
                if e["dt"] < d["dt"] or e["rno"] in used_ex:
                    continue
                if e["dt"] >= nxt and nxt != d["dt"]:
                    break
                gp = cal_gap(d["dt"], e["dt"])
                if gp > WIN:
                    break
                link[d["rno"]] = (e, gp, wk_gap(d["dt"], e["dt"]))
                used_ex.add(e["rno"])
                break
    def link_stats(rows):
        got = [link[r["rno"]] for r in rows if r["rno"] in link]
        cg = [x[1] for x in got]
        wg = [x[2] for x in got]
        edges = [("0~6", 0, 6), ("7~13", 7, 13), ("14~16", 14, 16), ("17~20", 17, 20), ("21~27", 21, 27), ("28~41", 28, 41),
                 ("42~69", 42, 69), ("70~180", 70, 180)]
        return {"n_decisions": len(rows), "n_linked": len(got), "link_rate": round(len(got) / len(rows), 3) if rows else None,
                "cal_days": pct(cg), "weekdays": pct(wg), "cal_bucket": bucket(cg, edges),
                "weekday_top": Counter(wg).most_common(12)}
    Bout = {"window_days": WIN, "ex_orig_rows": len(ex_rows), "ex_mkt_then": dict(Counter(r["mkt"] for r in ex_rows))}
    for m in ("K", "Y"):
        Bout["decision_%s" % m] = link_stats([r for r in listed if r["mkt"] == m])
    Bout["decision_K_by_year"] = {y: (lambda rs: {"n": len(rs), "linked": sum(1 for r in rs if r["rno"] in link),
                                                  "median_cal": (pct([link[r["rno"]][1] for r in rs if r["rno"] in link]) or {}).get("p50")})(
        [r for r in listed if r["mkt"] == "K" and r["dt"][:4] == y]) for y in A.YEARS}
    # 못 이은 코스닥 결정: 2016 꼬리 없는 권리락/권배락에 닿는가 · 창 끝(색인 끝)에 걸렸는가
    unl = [r for r in listed if r["mkt"] == "K" and r["rno"] not in link]
    bare_hit = 0
    for r in unl:
        for e in bare_by.get(r["cc"], []):
            if 0 <= cal_gap(r["dt"], e["dt"]) <= WIN:
                bare_hit += 1
                break
    Bout["unlinked_K"] = {"n": len(unl), "yearly": dict(Counter(r["dt"][:4] for r in unl)),
                          "hit_bare_exright_2016": bare_hit,
                          "after_20261125": sum(1 for r in unl if r["dt"] >= "20261125"),
                          "has_withdraw_same_corp": 0}
    wd_by = by_cc([r for r in cl.get("bonus_withdraw", [])])
    Bout["unlinked_K"]["has_withdraw_same_corp"] = sum(
        1 for r in unl if any(0 <= cal_gap(r["dt"], w["dt"]) <= WIN for w in wd_by.get(r["cc"], [])))
    Bout["unlinked_K"]["examples"] = [(r["dt"], r["name"]) for r in sorted(unl, key=lambda r: r["dt"])[:25]]
    # 거꾸로: 권리락 → 앞선 결정(무상 B 원공시·정정 · 유무상 B · 코넥스 포함 전부)
    any_dec = by_cc(core_all + cl.get("combo_decide", []))
    core_only = by_cc(core_orig)
    rev = Counter()
    rev_un = []
    for e in ex_rows:
        if e["mkt"] != "K":
            continue
        rev["ex_K"] += 1
        def prior(m):
            return [d for d in m.get(e["cc"], []) if 0 <= cal_gap(d["dt"], e["dt"]) <= WIN]
        if prior(core_only):
            rev["앞에 무상증자결정 원공시"] += 1
        elif prior(by_cc(cl.get("combo_decide", []))):
            rev["앞에 유무상증자결정"] += 1
        elif prior(any_dec):
            rev["앞에 정정본만"] += 1
        else:
            rev["앞선 결정 없음"] += 1
            rev_un.append((e["dt"], e["name"], e["nm"].strip()))
    Bout["reverse_from_exright_K"] = dict(rev)
    Bout["reverse_unmatched_yearly"] = dict(Counter(x[0][:4] for x in rev_un))
    Bout["reverse_unmatched_examples"] = sorted(rev_un)[:20]
    out["B_exright_link"] = Bout

    # ---------- C. 결정 ↔ 주권매매거래정지(무상증자)
    halt_by = by_cc([r for r in cl.get("bonus_halt", []) if is_orig(r)])
    hg = Counter()
    for r in listed:
        if r["mkt"] != "K":
            continue
        gaps = [cal_gap(r["dt"], h["dt"]) for h in halt_by.get(r["cc"], []) if -3 <= cal_gap(r["dt"], h["dt"]) <= 7]
        if not gaps:
            hg["없음"] += 1
        else:
            gp = min(gaps, key=abs)
            hg["%+d일" % gp] += 1
    nK = sum(1 for r in listed if r["mkt"] == "K")
    out["C_halt_link"] = {"n_decisions_K": nK, "halt_gap": dict(hg),
                          "halt_same_day_rate": round(hg.get("+0일", 0) / nK, 3) if nK else None,
                          "halt_rows_orig": sum(len(v) for v in halt_by.values())}
    hy = defaultdict(Counter)
    for r in listed:
        if r["mkt"] != "K":
            continue
        has = any(-3 <= cal_gap(r["dt"], h["dt"]) <= 7 for h in halt_by.get(r["cc"], []))
        hy[r["dt"][:4]]["정지 있음" if has else "정지 없음"] += 1
    out["C_halt_link"]["by_year"] = {y: dict(hy[y]) for y in A.YEARS}

    # ---------- D. 같은 회사·같은 날(±3일) 다른 사건
    kg = A.load_rules(KNOWN)
    kcl = A.classify(kg)
    others = {
        "known_" + k: [r for r in v if is_orig(r)] for k, v in kcl.items()
    }
    extra = {
        "유상증자결정(B)": ("^유상증자결정$", ("B",)),
        "유무상증자결정(B)": ("^유무상증자결정$", ("B",)),
        "주식배당결정(I)": ("^주식배당결정", ("I",)),
        "현금현물배당결정(I)": ("^현금현물배당결정", ("I",)),
        "주식분할결정(I)": ("^주식분할결정", ("I",)),
        "자기주식취득결정(B)": ("^자기주식취득결정$", ("B",)),
        "자기주식처분결정(B)": ("^자기주식처분결정$", ("B",)),
        "영업(잠정)실적(I)": ("^(연결재무제표기준)?영업\\(?잠정\\)?실적", ("I",)),
        "매출액또는손익구조변동(I)": ("^매출액또는손익구조", ("I",)),
        "감자결정(B)": ("^감자결정$", ("B",)),
        "전환청구권행사(I)": ("^전환청구권행사", ("I",)),
        "주권매매거래정지(무상증자)(I)": ("^주권매매거래정지\\(무상증자", ("I",)),
    }
    for nm, (p, tys) in extra.items():
        others[nm] = [r for r in rows_of_body(p, tys) if is_orig(r)]
    D = {"n_events": len(listed)}
    any_known0, any_known3 = set(), set()
    for nm, rows in others.items():
        m = by_cc(rows)
        same = near = 0
        for r in listed:
            gs = [abs(cal_gap(r["dt"], o["dt"])) for o in m.get(r["cc"], []) if abs(cal_gap(r["dt"], o["dt"])) <= 3]
            if any(x == 0 for x in gs):
                same += 1
                if nm.startswith("known_"):
                    any_known0.add(r["rno"])
            if gs:
                near += 1
                if nm.startswith("known_"):
                    any_known3.add(r["rno"])
        D[nm] = {"rows_orig": len(rows), "same_day": same, "within_3d": near}
    D["any_known5_same_day"] = len(any_known0)
    D["any_known5_within_3d"] = len(any_known3)
    out["D_cooccur"] = D

    # ---------- E. 되풀이
    cnt = Counter(per_corp.values())
    gaps = []
    for cc, decs in dec_by.items():
        for a, b in zip(decs, decs[1:]):
            gaps.append(cal_gap(a["dt"], b["dt"]))
    out["E_repeat"] = {"corps": len(per_corp), "times_per_corp": {str(k): cnt[k] for k in sorted(cnt)},
                       "events_from_repeaters": sum(v for v in per_corp.values() if v >= 2),
                       "gap_between_cal_days": pct(gaps),
                       "gap_bucket": bucket(gaps, [("0~29", 0, 29), ("30~179", 30, 179), ("180~299", 180, 299), ("300~430", 300, 430),
                                                   ("431~800", 431, 800), ("801+", 801, 99999)]),
                       "top_corps": [(per_corp[c], next(r["name"] for r in listed if r["cc"] == c)) for c in
                                     sorted(per_corp, key=lambda c: -per_corp[c])[:10]]}

    # ---------- F. 정정
    orig_by = by_cc(core_orig)
    ag, a_un, with_amend = [], 0, set()
    pos = Counter()
    amend_on = Counter()
    for a in core_amend:
        prior = [o for o in orig_by.get(a["cc"], []) if o["dt"] <= a["dt"] and cal_gap(o["dt"], a["dt"]) <= 365]
        if not prior:
            a_un += 1
            continue
        o = prior[-1]
        gp = cal_gap(o["dt"], a["dt"])
        ag.append(gp)
        with_amend.add(o["rno"])
        amend_on[o["rno"]] += 1
        if o["rno"] in link:
            pos["권리락 공시 전(또는 같은 날)" if a["dt"] <= link[o["rno"]][0]["dt"] else "권리락 공시 뒤"] += 1
        else:
            pos["권리락 못 이음"] += 1
    listed_set = {r["rno"] for r in listed}
    out["F_amend"] = {"n_amend": len(core_amend), "linked_to_orig": len(ag), "no_prior_orig_365d": a_un,
                      "origs_with_amend": len(with_amend), "origs_with_amend_share": round(len(with_amend) / len(core_orig), 3),
                      "listed_origs_with_amend": len(with_amend & listed_set),
                      "listed_origs_with_amend_share": round(len(with_amend & listed_set) / len(listed), 3),
                      "amend_rows_on_listed_origs": sum(v for k, v in amend_on.items() if k in listed_set),
                      "amends_per_orig": dict(sorted(Counter(amend_on.values()).items())),
                      "gap_cal_days": pct(ag),
                      "gap_bucket": bucket(ag, [("0", 0, 0), ("1~7", 1, 7), ("8~30", 8, 30), ("31~90", 31, 90), ("91~365", 91, 365)]),
                      "amend_vs_exright": dict(pos),
                      "rm_정_on_orig": sum(1 for r in core_orig if "정" in (r["rm"] or "")),
                      "amend_yearly": dict(sorted(Counter(r["dt"][:4] for r in core_amend).items())),
                      "amend_heads": dict(Counter(r["heads"] for r in core_amend))}

    # ---------- G. 달·요일 · 접수번호
    out["G_calendar"] = {
        "month": {"%02d" % m: sum(1 for r in listed if int(r["dt"][4:6]) == m) for m in range(1, 13)},
        "weekday": {"월화수목금토일"[k]: v for k, v in sorted(Counter(d8(r["dt"]).weekday() for r in listed).items())},
        "rno_date_ne_dt": sum(1 for r in listed if r["rno"][:8] != r["dt"]),
        "rno_date_ne_dt_gap": dict(Counter(cal_gap(r["rno"][:8], r["dt"]) for r in listed if r["rno"][:8] != r["dt"])),
    }

    # ---------- H. 운영 표와 겹치는 범위
    out["H_ops_overlap"] = {
        "listed_then_20230601_onward": sum(1 for r in listed if r["dt"] >= "20230601"),
        "listed_then_before_20230601": sum(1 for r in listed if r["dt"] < "20230601"),
        "listed_then_K41_window_20230626_20261110": sum(1 for r in listed if "20230626" <= r["dt"] <= "20261110"),
        "event_days_before_20230601": len({r["dt"] for r in listed if r["dt"] < "20230601"}),
        "event_days_all": len({r["dt"] for r in listed}),
        "amend_20230601_onward": sum(1 for r in core_amend if r["dt"] >= "20230601"),
    }

    # ---------- I. 유무상증자
    combo = [r for r in A.clean_orig(cl.get("combo_decide", [])) if r["mkt"] in ("Y", "K")]
    paid_ex = by_cc([r for r in cl.get("noise_paid_exright", []) if is_orig(r) and r["body"].startswith(("권리락", "권배락"))])
    ci = Counter()
    g_paid, g_bonus = [], []
    for r in combo:
        if r["mkt"] != "K":
            ci["코스피(권리락 줄 없음)"] += 1
            continue
        ci["K"] += 1
        p = [cal_gap(r["dt"], e["dt"]) for e in paid_ex.get(r["cc"], []) if 0 <= cal_gap(r["dt"], e["dt"]) <= 240]
        b = [cal_gap(r["dt"], e["dt"]) for e in ex_by.get(r["cc"], []) if 0 <= cal_gap(r["dt"], e["dt"]) <= 240]
        if p:
            ci["권리락(유상) 이음"] += 1
            g_paid.append(min(p))
        if b:
            ci["권리락(무상) 이음"] += 1
            g_bonus.append(min(b))
        if p and b:
            ci["둘 다"] += 1
        if not p and not b:
            ci["둘 다 없음"] += 1
    out["I_combo"] = {"n_listed_then": len(combo), "counts": dict(ci), "gap_paid_exright": pct(g_paid), "gap_bonus_exright": pct(g_bonus),
                      "amend_rows": sum(1 for r in cl.get("combo_decide", []) if r["hk"] == "amend")}

    # ---------- J. 이웃 줄 요약(자회사 줄 등)
    ex_I = cl.get("bonus_decide_exch", [])
    out["J_exch_line"] = {"rows": len(ex_I), "sub": sum(1 for r in ex_I if r["sub"]), "auto": sum(1 for r in ex_I if r["auto"]),
                          "mkt": dict(Counter(r["mkt"] for r in ex_I)),
                          "titles": Counter(A.squash(r["nm"]) for r in ex_I).most_common(6)}

    # ---------- K. 상장 전 결정(그 회사의 첫 거래소공시보다 앞선 B) — 도구의 '그때 시장'은 앞 I 가 없으면 뒤 I 를 쓴다
    first_I = dict(A.con().execute("SELECT cc, MIN(dt) FROM t WHERE ty='I' GROUP BY cc"))
    pre = [r for r in listed if first_I.get(r["cc"], "99999999") > r["dt"]]
    pre_set = {r["rno"] for r in pre}
    trad = [r for r in listed if r["rno"] not in pre_set]
    ty_ = Counter(r["dt"][:4] for r in trad)
    tc = Counter(r["cc"] for r in trad)
    no_halt = [r for r in listed if r["mkt"] == "K" and
               not any(-3 <= cal_gap(r["dt"], h["dt"]) <= 7 for h in halt_by.get(r["cc"], []))]
    rep_cc = {c for c, v in per_corp.items() if v >= 2}
    tradK = [r for r in trad if r["mkt"] == "K"]
    has_halt = lambda r: any(-3 <= cal_gap(r["dt"], h["dt"]) <= 7 for h in halt_by.get(r["cc"], []))  # noqa: E731
    # 맨 제목(rm 공) 가운데 그때 상장이던 것: 같은 회사의 포장 제목 결정이 ±10일 안에 있는가(이중 계산)
    wrapped_by = by_cc([r for r in core_orig if "주요사항보고서" in A.squash(r["nm"])])
    bare_listed = [r for r in bare if r["mkt"] in ("Y", "K")]
    bare_dup = [(r["dt"], r["name"], [w["dt"] for w in wrapped_by.get(r["cc"], []) if abs(cal_gap(r["dt"], w["dt"])) <= 10]) for r in bare_listed]
    out["K_prelisting"] = {
        "pre_first_exchange_filing": len(pre), "pre_by_mkt": dict(Counter(r["mkt"] for r in pre)),
        "pre_yearly": dict(sorted(Counter(r["dt"][:4] for r in pre).items())),
        "pre_gap_to_first_I_days": pct([cal_gap(r["dt"], first_I[r["cc"]]) for r in pre if r["cc"] in first_I]),
        "pre_examples": [(r["dt"], r["name"], first_I.get(r["cc"])) for r in sorted(pre, key=lambda r: r["dt"])[:12]],
        "n_tradable_then": len(trad), "corps_tradable_then": len(tc), "distinct_dates_tradable_then": len({r["dt"] for r in trad}),
        "tradable_mkt": dict(Counter(r["mkt"] for r in trad)),
        "yearly_tradable_then": {y: ty_.get(y, 0) for y in A.YEARS},
        "tradable_before_20230601": sum(1 for r in trad if r["dt"] < "20230601"),
        "tradable_dates_before_20230601": len({r["dt"] for r in trad if r["dt"] < "20230601"}),
        "tradable_20230601_onward": sum(1 for r in trad if r["dt"] >= "20230601"),
        "tradable_2016_2025": sum(1 for r in trad if r["dt"] < "20260101"),
        "tradable_top10_share": round(sum(sorted(tc.values(), reverse=True)[:10]) / len(trad), 3),
        "tradable_K_linked_exright": sum(1 for r in tradK if r["rno"] in link), "tradable_K": len(tradK),
        "tradable_K_with_halt": sum(1 for r in tradK if has_halt(r)),
        "tradable_K_unlinked_examples": [(r["dt"], r["name"]) for r in sorted(tradK, key=lambda r: r["dt"]) if r["rno"] not in link],
        "no_halt_K": {"n": len(no_halt), "pre_listing": sum(1 for r in no_halt if r["rno"] in pre_set),
                      "repeater_corp": sum(1 for r in no_halt if r["cc"] in rep_cc and r["rno"] not in pre_set),
                      "linked_exright": sum(1 for r in no_halt if r["rno"] in link),
                      "examples": [(r["dt"], r["name"]) for r in sorted(no_halt, key=lambda r: r["dt"]) if r["rno"] not in pre_set][:30]},
        "bare_title_listed_rows": bare_dup,
        "december_share_tradable": round(sum(1 for r in trad if r["dt"][4:6] == "12") / len(trad), 3),
        "repeater_events_tradable": sum(v for v in tc.values() if v >= 2),
        "dec_events_from_3plus_corps": sum(1 for r in trad if r["dt"][4:6] == "12" and tc[r["cc"]] >= 3),
        "events_from_3plus_corps": sum(v for v in tc.values() if v >= 3),
    }

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
