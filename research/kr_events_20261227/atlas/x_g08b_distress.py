# -*- coding: utf-8 -*-
"""x_g08b_distress.py — g08b(감사의견·거래정지·관리/상폐·불성실공시·회생) 추가 집계 (2026-12-28)

제목 색인(atlas_cache.db · 읽기 전용)만 쓴다. DART 호출 0건 · 시세 DB 를 열지 않는다 · 수익률 계산 없음.
운영 코드는 import 하지 않고 글자로만 읽는다(ast 로 상수 목록만 꺼냄):
  - stage2_risk_filter_v2_6.py 의 DANGER/WARNING/STRONG/SOFT 낱말 목록 → 제목이 그 낱말에 걸리는지
  - dart_events.py 의 EVENT_PATTERNS → classify() 가 이 갈래 제목을 잡는지
실행(이 폴더의 한 칸 위에서): python -X utf8 atlas/x_g08b_distress.py
결과: atlas/out_x_g08b_distress.json + 화면 요약
"""
import ast, bisect, datetime, json, os, re, statistics, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                       # research/kr_events_20261227
REPO = os.path.dirname(os.path.dirname(ROOT))      # 저장소
sys.path.insert(0, ROOT)
import atlas_lib as A                               # noqa: E402

RULES = os.path.join(HERE, "rules_g08b_distress.json")
KNOWN = os.path.join(HERE, "rules_g00_known.json")
OUT = os.path.join(HERE, "out_x_g08b_distress.json")

SPAC = re.compile(r"기업인수목적|스팩|SPAC", re.I)
FUND = re.compile(r"리츠|부동산투자|선박투자|인프라투융자|유전개발")


def ordn(dt):
    return datetime.date(int(dt[:4]), int(dt[4:6]), int(dt[6:8])).toordinal()


def orig(rs):
    return [r for r in rs if r["hk"] in ("orig", "attach_add")]


def const_lists(path, names):
    """파이썬 파일을 실행하지 않고 맨 위 대입문의 목록 상수만 꺼낸다."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in names:
                out[node.targets[0].id] = ast.literal_eval(node.value)
    return out


def main():
    g = A.load_rules(RULES)
    cl = A.classify(g)
    role = {st["key"]: st["role"] for st in g["subtypes"]}
    core = [st["key"] for st in g["subtypes"] if st["role"] == "core"]
    clean = {k: A.clean_orig(v) for k, v in cl.items()}
    res = {"group": g["group"], "note": "제목 색인만 · 수익률 없음 · 이름·corp_cls 는 색인을 받은 날(2026-12-27) 값"}

    # ── 1. 이름으로 본 SPAC·리츠/선박펀드 섞임(깨끗한 원공시) ──────────────────────────
    t1, tot = {}, Counter()
    for k in core:
        rs = clean.get(k, [])
        sp = [r for r in rs if SPAC.search(r["name"])]
        fu = [r for r in rs if FUND.search(r["name"]) and not SPAC.search(r["name"])]
        rest = [r for r in rs if not SPAC.search(r["name"]) and not FUND.search(r["name"])]
        t1[k] = {"n_clean": len(rs), "spac": len(sp), "fund": len(fu), "rest": len(rest),
                 "rest_corps": len({r["cc"] for r in rest}), "rest_days": len({(r["cc"], r["dt"]) for r in rest}),
                 "spac_share": round(len(sp) / len(rs), 3) if rs else None,
                 "spac_top_bodies": Counter(r["body"] for r in sp).most_common(5)}
        tot["n_clean"] += len(rs); tot["spac"] += len(sp); tot["fund"] += len(fu); tot["rest"] += len(rest)
    core_rest = [r for k in core for r in clean.get(k, []) if not SPAC.search(r["name"]) and not FUND.search(r["name"])]
    tot["rest_corps"] = len({r["cc"] for r in core_rest}); tot["rest_days"] = len({(r["cc"], r["dt"]) for r in core_rest})
    yr = Counter(r["dt"][:4] for r in core_rest)
    tot_y = {y: yr.get(y, 0) for y in A.YEARS}
    res["t1_spac_fund_by_name"] = {"by_subtype": t1, "core_total": dict(tot), "core_rest_yearly": tot_y}
    # warn 을 몸통별로(2026 새 규칙 · SPAC)
    wb = defaultdict(lambda: Counter())
    for r in clean.get("warn", []):
        b = re.sub(r"\d", "#", r["body"])
        wb[b]["n"] += 1
        wb[b]["spac"] += 1 if SPAC.search(r["name"]) else 0
        wb[b]["y2026"] += 1 if r["dt"][:4] == "2026" else 0
    res["t1_warn_bodies"] = sorted(([b, c["n"], c["spac"], c["y2026"]] for b, c in wb.items()), key=lambda x: -x[1])[:14]
    hb = defaultdict(lambda: Counter())
    for r in clean.get("halt_delist", []):
        hb[r["body"]]["n"] += 1
        hb[r["body"]]["spac"] += 1 if SPAC.search(r["name"]) else 0
    res["t1_halt_delist_bodies"] = sorted(([b, c["n"], c["spac"]] for b, c in hb.items()), key=lambda x: -x[1])[:12]

    # ── 2. stage2 위험 낱말에 제목이 걸리는가(운영 2단계 필터 — 글자만 읽음) ────────────────
    s2 = const_lists(os.path.join(REPO, "stage2_risk_filter_v2_6.py"),
                     {"DANGER_KEYWORDS", "WARNING_KEYWORDS", "STRONG_EXCLUDE_PATTERNS", "SOFT_EXCLUDE_PATTERNS"})

    def stage2(nm):
        n = (nm or "").replace(" ", "")
        strong = any(x.replace(" ", "") in n for x in s2["STRONG_EXCLUDE_PATTERNS"])
        soft = any(x.replace(" ", "") in n for x in s2["SOFT_EXCLUDE_PATTERNS"])
        if any(k.replace(" ", "") in n for k in s2["DANGER_KEYWORDS"]):
            return "fp_avoided" if strong else ("soft_to_warning" if soft else "danger")
        if not strong and not soft and any(k.replace(" ", "") in n for k in s2["WARNING_KEYWORDS"]):
            return "warning"
        return "none"

    t2 = {}
    for k in core + ["halt_proc", "resume_proc", "intraday_notice", "audit_report", "unf_not", "halt_ext", "review", "delist_follow"]:
        rs = clean.get(k, [])
        c = Counter(stage2(r["nm"]) for r in rs)
        t2[k] = {"role": role[k], "n_clean": len(rs), **{x: c.get(x, 0) for x in ("danger", "soft_to_warning", "fp_avoided", "warning", "none")}}
    res["t2_stage2_keywords"] = {"lists": s2, "by_subtype": t2}

    # ── 3. 운영 dart_events.classify() 가 이 갈래 제목을 잡는가 ───────────────────────────
    pats = const_lists(os.path.join(REPO, "dart_events.py"), {"EVENT_PATTERNS"})["EVENT_PATTERNS"]

    def dclass(nm):
        for p, t in pats:
            if re.search(p, nm or ""):
                return t
        return None

    t3 = {"B_rows_in_group": 0, "B_rows_caught": 0, "I_rows_would_match": Counter(), "B_caught_examples": []}
    for k, rs in cl.items():
        for r in rs:
            t = dclass(r["nm"])
            if r["ty"] == "B":
                t3["B_rows_in_group"] += 1
                if t:
                    t3["B_rows_caught"] += 1
                    if len(t3["B_caught_examples"]) < 5:
                        t3["B_caught_examples"].append([k, r["nm"], t])
            elif t and role[k] == "core":
                t3["I_rows_would_match"][k + ":" + t] += 1
    t3["I_rows_would_match"] = dict(t3["I_rows_would_match"])
    res["t3_dart_events_classify"] = t3

    # ── 4. 이미 캔 다섯 축과 같은 회사·같은 날 ──────────────────────────────────────────
    g0 = A.load_rules(KNOWN)
    cl0 = {k: A.clean_orig(v) for k, v in A.classify(g0).items()}
    known_days = {k: {(r["cc"], r["dt"]) for r in v} for k, v in cl0.items()}
    any_known = set().union(*known_days.values()) if known_days else set()
    t4 = {}
    for k in core:
        days = {(r["cc"], r["dt"]) for r in clean.get(k, [])}
        t4[k] = {"days": len(days), "any_known": len(days & any_known), **{k0: len(days & d0) for k0, d0 in known_days.items()}}
    core_days = {(r["cc"], r["dt"]) for k in core for r in clean.get(k, [])}
    t4["(core)"] = {"days": len(core_days), "any_known": len(core_days & any_known), **{k0: len(core_days & d0) for k0, d0 in known_days.items()}}
    res["t4_same_day_known_axes"] = t4

    # ── 5. 정지·해제 시간표(회사별) — 코스닥 제목만(유가증권 정지 제목은 색인에 없다) ────────────
    # 굳은 정지의 표시(mark) = ① 정지 시작 제목의 사유가 상폐 사유·실질심사·회생/파산·사업보고서 미제출 등(hard)
    #                        ② '주권매매거래정지기간변경'(ext — 이미 멈춘 종목에만 붙는다 · 절차성 기간변경은 규칙에서 따로 뺐다)
    #   실측: '상장폐지사유발생'은 정지 시작(181행)보다 기간변경(492행 · 정정 포함 전체 행)으로 더 많이 나온다 — 풍문 정지로 먼저 멈춘 뒤 사유가 붙기 때문.
    # 짧은 정지(short) = 관리종목 지정 우려/사유·중요한 영업정지·회계위반 — 해제 공시가 따로 없다. 풍문·사유 없는 정지(rumor/bare)는 어느 쪽인지 제목으로 모른다.
    HARD = re.compile("상장폐지사유|상장페지사유|실질심사|회생절차|파산|사업보고서미제출|은행관리|자본전액잠식")
    TAG = {"halt_rumor": "rumor", "halt_unfaithful": "unf", "halt_other": "bare", "halt_proc": "proc", "halt_ext": "ext", "halt_ext_proc": "ext_proc",
           "resume_good": "resume", "resume_other": "resume_bare", "resume_rumor": "resume_rumor", "resume_proc": "resume_proc"}
    tl = defaultdict(list)          # cc -> [(ord, rno, tag, body, mkt)]
    for k in ("halt_delist", "halt_rumor", "halt_unfaithful", "halt_other", "halt_proc", "halt_ext", "halt_ext_proc",
              "resume_good", "resume_rumor", "resume_proc", "resume_other", "delist_final"):
        for r in orig(cl.get(k, [])):
            if k == "delist_final":
                tag = "liq" if "정리매매" in r["body"] else "delist_decide"
            elif k == "halt_delist":
                tag = "hard" if HARD.search(r["body"]) else "short"
            else:
                tag = TAG[k]
            tl[r["cc"]].append((ordn(r["dt"]), r["rno"], tag, r["body"], r["mkt"]))
    for cc in tl:
        tl[cc].sort()
    names = {}
    for k in cl:
        for r in cl[k]:
            names[r["cc"]] = r["name"]
    MARK = ("hard", "ext")
    REL = {"resume", "resume_bare", "resume_rumor", "liq"}
    EXPIRY = 400                    # 마지막 표시 뒤 400일이 지나면 '정지 중'으로 보지 않는다(가정 — 기한 없는 값도 같이 낸다)

    def state(cc, o):
        lh = lr = None
        nh = nr = ns = False
        for (oo, rno, tag, body, mkt) in tl.get(cc, []):
            if oo < o:
                if tag in MARK:
                    lh = oo
                elif tag in REL:
                    lr = oo
            elif oo <= o + 3:
                nh = nh or tag in MARK
                nr = nr or tag in ("rumor", "bare")
                ns = ns or tag in ("short", "unf")
        in_hard = lh is not None and (lr is None or lr < lh)
        return in_hard, (in_hard and o - lh <= EXPIRY), nh, nr, ns

    def mark_after(cc, o, lo, hi):
        return any(tag in MARK and o + lo <= oo <= o + hi for (oo, rno, tag, body, mkt) in tl.get(cc, []))

    early_keys = ["audit_nonclean", "self_flag", "audit_rumor", "audit_delay", "unf_notice", "unf_desig", "rehab_apply", "bankr_apply",
                  "default", "warn", "halt_unfaithful", "halt_rumor"]
    LAST_FULL = ordn("20251224")    # 뒤 365일이 색인 안에 다 들어오는 마지막 날
    t5a, t5d = {}, {}
    for k in early_keys:
        rs = [r for r in clean.get(k, []) if r["mkt"] == "K" and not SPAC.search(r["name"])]
        days = sorted({(r["cc"], r["dt"]) for r in rs})
        c, d = Counter(), Counter()
        for cc, dt in days:
            o = ordn(dt)
            ih, ih400, nh, nr, ns = state(cc, o)
            c["in_hard_no_expiry"] += ih
            if ih400:
                c["in_hard_400d"] += 1
            elif nh:
                c["hard_mark_0_3d"] += 1
            elif nr:
                c["rumor_or_bare_halt_0_3d"] += 1
            elif ns:
                c["short_halt_0_3d"] += 1
            else:
                c["no_halt_title"] += 1
            if not ih400 and o <= LAST_FULL:            # 그때 굳은 정지 중이 아니던 사건의 뒤 1년
                d["n"] += 1
                if mark_after(cc, o, 0, 30):
                    d["hard_0_30d"] += 1
                elif mark_after(cc, o, 31, 365):
                    d["hard_31_365d"] += 1
        n = len(days)
        t5a[k] = {"kosdaq_days_ex_spac": n, **{x: c[x] for x in ("in_hard_no_expiry", "in_hard_400d", "hard_mark_0_3d", "rumor_or_bare_halt_0_3d", "short_halt_0_3d", "no_halt_title")},
                  "enterable_est": c["short_halt_0_3d"] + c["no_halt_title"],
                  "enterable_share": round((c["short_halt_0_3d"] + c["no_halt_title"]) / n, 3) if n else None}
        free = d["n"] - d["hard_0_30d"]
        t5d[k] = {"not_in_hard_n": d["n"], "hard_0_30d": d["hard_0_30d"], "hard_31_365d": d["hard_31_365d"],
                  "p_hard_0_365d": round((d["hard_0_30d"] + d["hard_31_365d"]) / d["n"], 3) if d["n"] else None,
                  "p_hard_31_365d_given_not_within_30d": round(d["hard_31_365d"] / free, 3) if free else None}
    res["t5a_tradeable_state_kosdaq"] = t5a
    res["t5d_hard_halt_within_1y_after_flag"] = t5d

    # 5b. 굳은 정지 한 묶음: 첫 표시(hard/ext) → 다음 재개/정리매매. 표시 앞 30일 안에 풍문·짧은 정지 시작이 있으면 그날을 시작으로 본다.
    ep, short_n = [], Counter()
    for cc, evs in tl.items():
        if SPAC.search(names.get(cc, "")):
            continue
        open_ep, pending = None, None
        for (o, rno, tag, body, mkt) in evs:
            if mkt != "K":
                continue
            if tag == "short":
                short_n[body] += 1
            if tag in ("rumor", "bare", "short"):
                if open_ep is None:
                    pending = (o, tag)
            elif tag in MARK:
                if open_ep is None:
                    st, via = o, tag
                    if pending and o - pending[0] <= 30:
                        st, via = pending[0], pending[1] + "→" + tag
                    open_ep = {"cc": cc, "start": st, "mark": o, "body": body, "via": via, "ext": 0}
                else:
                    open_ep["ext"] += 1
            elif tag in REL:
                pending = None
                if open_ep is not None:
                    open_ep["end"] = o
                    open_ep["out"] = "liq" if tag == "liq" else "resume"
                    ep.append(open_ep)
                    open_ep = None
        if open_ep is not None:
            open_ep["out"] = "none"
            ep.append(open_ep)

    def reason(b):
        for w, lab in (("실질심사", "실질심사"), ("상장폐지사유|상장페지사유|상장폐지기준", "상장폐지 사유"), ("회생|파산|은행관리", "회생·파산"),
                       ("개선기간", "개선기간(앞 단계 제목 없음)"), ("풍문", "풍문 미해소"), ("사업보고서", "사업보고서 미제출")):
            if re.search(w, b):
                return lab
        return "기타·사유 없음"

    t5b = {}
    end_of_index = ordn("20261224")
    for lab in sorted({reason(e["body"]) for e in ep}) + ["(전체)"]:
        es = [e for e in ep if lab == "(전체)" or reason(e["body"]) == lab]
        c = Counter(e["out"] for e in es)
        d_res = [e["end"] - e["start"] for e in es if e["out"] == "resume"]
        d_liq = [e["end"] - e["start"] for e in es if e["out"] == "liq"]
        t5b[lab] = {"episodes": len(es), "corps": len({e["cc"] for e in es}), "resume": c["resume"], "liq": c["liq"], "none": c["none"],
                    "none_started_within_last_2y": sum(1 for e in es if e["out"] == "none" and end_of_index - e["start"] <= 730),
                    "median_days_to_resume": statistics.median(d_res) if d_res else None,
                    "median_days_to_liq": statistics.median(d_liq) if d_liq else None,
                    "resume_within_30d": sum(1 for x in d_res if x <= 30), "resume_over_365d": sum(1 for x in d_res if x > 365)}
    res["t5b_hard_halt_episodes_kosdaq_ex_spac"] = t5b
    res["t5b_episode_entry_via"] = dict(Counter(e["via"] for e in ep).most_common())
    res["t5b_short_halt_counts"] = short_n.most_common(8)
    ey = Counter(datetime.date.fromordinal(e["start"]).strftime("%Y") for e in ep)
    res["t5b_episodes_yearly"] = {y: ey.get(y, 0) for y in A.YEARS}
    # 바탕 비율: 해마다 (그 해 굳은 정지 묶음이 시작된 코스닥 회사 수) ÷ (그 해 코스닥 거래소공시를 한 번이라도 낸 회사 수)
    kq = dict(A.con().execute("SELECT substr(dt,1,4), COUNT(DISTINCT cc) FROM t WHERE ty='I' AND mkt='K' GROUP BY 1").fetchall())
    hy = defaultdict(set)
    for e in ep:
        hy[datetime.date.fromordinal(e["start"]).strftime("%Y")].add(e["cc"])
    res["t5d_base_rate_yearly"] = {y: {"kosdaq_corps_filing": kq.get(y, 0), "corps_hard_halt_start": len(hy.get(y, ())),
                                       "share": round(len(hy.get(y, ())) / kq[y], 4) if kq.get(y) else None} for y in A.YEARS}

    # 5e. 풍문·투자자보호 정지(코스닥)의 60일 안 다음 일
    c5e = Counter()
    for cc, evs in tl.items():
        if SPAC.search(names.get(cc, "")):
            continue
        for i, (o, rno, tag, body, mkt) in enumerate(evs):
            if tag != "rumor" or mkt != "K":
                continue
            c5e["n"] += 1
            nxt = next((t2 for (o2, r2, t2, b2, m2) in evs[i + 1:] if o2 <= o + 60 and t2 in MARK + ("resume_rumor", "resume", "resume_bare", "liq")), None)
            c5e["next_" + (nxt or "none")] += 1
    res["t5e_rumor_halt_next_60d"] = dict(c5e)

    # 5c. 굳은 정지 전에 다른 경고 제목이 있었나 — 회사별 첫 묶음의 시작일 기준(코스닥 · SPAC 이름 뺌)
    ev_by_cc = defaultdict(list)
    for k in early_keys:
        if k == "halt_rumor":
            continue
        for r in orig(cl.get(k, [])):
            ev_by_cc[r["cc"]].append((ordn(r["dt"]), k))
    first_hard = {}
    for e in sorted(ep, key=lambda x: x["start"]):
        first_hard.setdefault(e["cc"], e["start"])
    c = Counter(); by = Counter(); by30 = Counter()
    for cc, o in first_hard.items():
        ks365 = {k for (oo, k) in ev_by_cc.get(cc, []) if o - 365 <= oo <= o - 1}
        ks30 = {k for (oo, k) in ev_by_cc.get(cc, []) if o - 365 <= oo <= o - 30}
        ks_same = {k for (oo, k) in ev_by_cc.get(cc, []) if oo == o}
        c["n"] += 1
        c["any_365_1"] += bool(ks365)
        c["any_365_30"] += bool(ks30)
        c["only_same_day"] += (not ks365 and bool(ks_same))
        c["nothing"] += (not ks365 and not ks_same)
        for k in ks365:
            by[k] += 1
        for k in ks30:
            by30[k] += 1
    res["t5c_first_hard_halt_prior_flags"] = {**dict(c), "by_subtype_365_1": dict(by.most_common()), "by_subtype_365_30": dict(by30.most_common())}

    # ── 6. 감사보고서 제출 뒤 3일 안의 정지·감사의견 안내(코스닥) — 제목 연결로 '비적정'을 짐작할 수 있는 건수 ──
    af = defaultdict(list)
    for r in orig(cl.get("audit_follow", [])):
        af[r["cc"]].append(ordn(r["dt"]))
    ar = [r for r in clean.get("audit_report", []) if r["mkt"] == "K" and not SPAC.search(r["name"])]
    ar_days = sorted({(r["cc"], r["dt"]) for r in ar})
    c6 = Counter(); c6r = Counter(); c6y = Counter()
    for cc, dt in ar_days:
        o = ordn(dt)
        near = [(tag, b) for (oo, rno, tag, b, mkt) in tl.get(cc, []) if o <= oo <= o + 3 and tag in ("hard", "ext", "short")]
        delist = [x for x in near if x[0] in ("hard", "ext") and re.search("상장폐지사유|상장페지사유", x[1])]
        mgmt = [x for x in near if x[0] == "short" and "관리종목" in x[1]]
        if delist:                                  # 상폐 사유(정지 시작 또는 기간변경) — 연간 비적정의 제목상 흔적(사유가 감사의견인지는 제목에 없다)
            c6["delist_reason_0_3d"] += 1
            c6y[dt[:4]] += 1
            c6r["start" if any(x[0] == "hard" for x in delist) else "ext_only"] += 1
        elif mgmt:
            c6["mgmt_reason_short_halt_0_3d"] += 1
        elif near:
            c6["other_halt_mark_0_3d"] += 1
        if any(o <= oo <= o + 7 for oo in af.get(cc, [])):
            c6["audit_follow_0_7d"] += 1
    res["t6_audit_report_link_kosdaq"] = {"report_days_kosdaq_ex_spac": len(ar_days), **dict(c6), "delist_reason_via": dict(c6r),
                                          "delist_reason_yearly": {y: c6y.get(y, 0) for y in A.YEARS}}
    res["t6_audit_report_title_has_opinion_word"] = sum(1 for r in cl.get("audit_report", []) if re.search("의견|적정|한정|거절", r["body"]))

    # ── 7. 달 쏠림 ────────────────────────────────────────────────────────────────────
    t7 = {}
    for k in core:
        m = Counter(r["dt"][4:6] for r in clean.get(k, []))
        n = sum(m.values())
        top = m.most_common(3)
        t7[k] = {"top3_months": [[mm, round(v / n, 3)] for mm, v in top] if n else []}
    res["t7_month_concentration"] = t7

    # ── 8. 불성실공시: 예고 → 지정/미지정 · 지정 → 하루 정지 · 사유 ────────────────────────
    def days_of(k, flt=lambda r: True):
        d = defaultdict(list)
        for r in orig(cl.get(k, [])):
            if not r["sub"] and r["mkt"] != "N" and flt(r):
                d[r["cc"]].append(ordn(r["dt"]))
        for cc in d:
            d[cc].sort()
        return d

    dn, dd, dnot, dh = days_of("unf_notice"), days_of("unf_desig"), days_of("unf_not"), days_of("halt_unfaithful")
    c8 = Counter()
    for cc, lst in dn.items():
        for o in lst:
            if o > ordn("20260930"):       # 뒤 90일이 색인 끝을 넘는 예고는 뺀다
                c8["notice_too_recent"] += 1
                continue
            c8["notice"] += 1
            to_d = any(o < x <= o + 90 for x in dd.get(cc, []))
            to_n = any(o < x <= o + 90 for x in dnot.get(cc, []))
            c8["to_desig_90d"] += to_d
            c8["to_not_90d"] += (to_n and not to_d)
            c8["neither_90d"] += (not to_d and not to_n)
    for cc, lst in dd.items():          # 거꾸로: 지정 앞 90일 안에 예고가 있었나
        for o in lst:
            c8["desig"] += 1
            c8["desig_with_notice_prior_90d"] += any(o - 90 <= x < o for x in dn.get(cc, []))
    mk = Counter()
    for r in clean.get("unf_desig", []):
        o = ordn(r["dt"])
        mk[r["mkt"] + "_n"] += 1
        if any(o <= x <= o + 3 for x in dh.get(r["cc"], [])):
            mk[r["mkt"] + "_halt_0_3d"] += 1
        b = r["body"]
        for w in ("공시불이행", "공시번복", "공시변경"):
            if w in b:
                mk["reason_" + w] += 1
        if not re.search("공시불이행|공시번복|공시변경", b):
            mk["reason_none_in_title_" + r["mkt"]] += 1
    res["t8_unfaithful"] = {"notice_flow": dict(c8), "desig": dict(mk)}

    # ── 9. 회사 단위 ──────────────────────────────────────────────────────────────────
    cc_keys = defaultdict(set)
    for k in core:
        for r in clean.get(k, []):
            if not SPAC.search(r["name"]) and not FUND.search(r["name"]):
                cc_keys[r["cc"]].add(k)
    nk = Counter(len(v) for v in cc_keys.values())
    cls_now = {}
    for k in core:
        for r in clean.get(k, []):
            cls_now[r["cc"]] = r["cls"]
    res["t9_company_level"] = {"corps_ex_spac_fund": len(cc_keys), "corps_with_1_subtype": nk.get(1, 0),
                               "corps_with_2_3": sum(v for n, v in nk.items() if 2 <= n <= 3), "corps_with_4plus": sum(v for n, v in nk.items() if n >= 4),
                               "now_delisted_E": sum(1 for cc in cc_keys if cls_now.get(cc) == "E")}

    # ── 10. B 와 I 가 같은 날 겹치는 사건(회생 신청·부도·채권단) ─────────────────────────────
    t10 = {}
    for k in ("rehab_apply", "default", "workout", "bankr_apply"):
        d = defaultdict(set)
        for r in clean.get(k, []):
            d[(r["cc"], r["dt"])].add(r["ty"])
        t10[k] = {"days": len(d), "both_B_and_I_same_day": sum(1 for v in d.values() if len(v) == 2), "unlisted_mkt_unknown_rows": sum(1 for r in clean.get(k, []) if r["mkt"] == "?")}
    res["t10_B_I_same_day"] = t10

    # ── 11. 상장폐지 확정 단계(delist_final) 가운데 자진 상폐로 보이는 것 — 같은 회사의 자진 상폐 제목이 앞 400일~뒤 5일 안에 있나 ──
    vol = defaultdict(list)
    for r in orig(cl.get("vol_delist", [])):
        if re.search(r"^상장폐지승인|^상장폐지결정$|자진상장폐지|상장폐지신청", r["body"]):
            vol[r["cc"]].append(ordn(r["dt"]))
    for r in orig(cl.get("halt_proc", [])):
        if "자진상장폐지" in r["body"]:
            vol[r["cc"]].append(ordn(r["dt"]))
    dfc = clean.get("delist_final", [])
    df_days = sorted({(r["cc"], r["dt"]) for r in dfc})
    df_corps = {cc for cc, dt in df_days}
    vol_days = [(cc, dt) for cc, dt in df_days if any(ordn(dt) - 400 <= x <= ordn(dt) + 5 for x in vol.get(cc, []))]
    liq_corps = {r["cc"] for r in dfc if "정리매매" in r["body"]}
    res["t11_delist_final_voluntary_link"] = {"days": len(df_days), "corps": len(df_corps), "days_voluntary_linked": len(vol_days),
                                              "corps_voluntary_linked": len({cc for cc, dt in vol_days}),
                                              "corps_with_liquidation_title": len(liq_corps),
                                              "corps_liq_not_voluntary": len(liq_corps - {cc for cc, dt in vol_days}),
                                              "by_mkt_rows": dict(Counter(r["mkt"] for r in dfc))}

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)

    # ── 화면 요약 ─────────────────────────────────────────────────────────────────────
    P = print
    P("[1] 이름으로 본 SPAC·펀드(깨끗한 원공시)")
    for k, v in t1.items():
        P("  %-16s n=%5d spac=%4d(%s) fund=%3d rest=%5d corps=%4d days=%5d %s" % (k, v["n_clean"], v["spac"], v["spac_share"], v["fund"], v["rest"], v["rest_corps"], v["rest_days"], v["spac_top_bodies"][:2]))
    P("  (core)", dict(tot)); P("  core rest yearly", tot_y)
    P("  warn 몸통:", res["t1_warn_bodies"])
    P("  halt_delist 몸통:", res["t1_halt_delist_bodies"])
    P("[2] stage2 낱말"); P("  ", s2)
    for k, v in t2.items():
        P("  %-16s %-7s n=%5d danger=%5d soft=%4d fp=%4d warning=%4d none=%5d" % (k, v["role"], v["n_clean"], v["danger"], v["soft_to_warning"], v["fp_avoided"], v["warning"], v["none"]))
    P("[3] dart_events.classify", t3)
    P("[4] 이미 캔 축 같은 날")
    for k, v in t4.items():
        P("  %-16s" % k, v)
    P("[5a] 코스닥·SPAC 뺀 (회사,날)의 정지 상태")
    for k, v in t5a.items():
        P("  %-16s" % k, v)
    P("[5b] 정지 묶음")
    for k, v in t5b.items():
        P("  %-12s" % k, v)
    P("  짧은 정지 건수", res["t5b_short_halt_counts"])
    P("  묶음 들어간 길", res["t5b_episode_entry_via"], "연도별", res["t5b_episodes_yearly"])
    P("[5e] 풍문 정지 뒤 60일", res["t5e_rumor_halt_next_60d"])
    P("[5c]", res["t5c_first_hard_halt_prior_flags"])
    P("[5d] 경고 뒤 1년 안 굳은 정지")
    for k, v in t5d.items():
        P("  %-16s" % k, v)
    P("  바탕 비율", res["t5d_base_rate_yearly"])
    P("[6]", res["t6_audit_report_link_kosdaq"], "제목에 의견 낱말:", res["t6_audit_report_title_has_opinion_word"])
    P("[7]", {k: v["top3_months"] for k, v in t7.items()})
    P("[8]", res["t8_unfaithful"])
    P("[9]", res["t9_company_level"])
    P("[10]", t10)
    P("[11]", res["t11_delist_final_voluntary_link"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
