# -*- coding: utf-8 -*-
"""x_g08a_legal.py — 소송·횡령·배임·회계위반 갈래의 추가 집계 (2026-12-28)

색인(atlas_cache.db · 읽기 전용)만 쓴다. DART 호출 0 · 시세 DB 를 열지 않는다 · 수익률 계산 없음.
날짜 차는 전부 '달력 일'(거래일 달력을 열지 않았다). 실행(이 폴더의 한 칸 위에서):
  python -X utf8 atlas/x_g08a_legal.py
산출: atlas/out_x_g08a_legal.json

A. 제기 → 판결 연결(같은 회사 날짜 차) · 꼬리 없는 '판결결정'의 정체
B. 횡령·배임 혐의발생 등 → 거래정지·실질심사·상폐 제목이 따라오는 비율
C. 겹침: 이미 캔 다섯 축(같은 회사·같은 날) · 운영 classify() 종류(같은 날 · 앞 60일 희석) · B↔I 이중 공시
D. 묶음(같은 회사가 잇달아 내는 공시) — 첫 공시만 셌을 때의 수
E. 횡령·배임 사슬(혐의발생 ↔ 진행사항 ↔ 사실확인 ↔ 조회공시)
"""
import bisect
import datetime as dt
import json
import os
import re
import statistics
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import atlas_lib as A  # noqa: E402

RULES = os.path.join(HERE, "rules_g08a_legal.json")
KNOWN = os.path.join(HERE, "rules_g00_known.json")
OUT = os.path.join(HERE, "out_x_g08a_legal.json")


def od(s):
    s = s.replace("-", "")
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8])).toordinal()


def idx(rows):
    """회사별 정렬된 날짜(서수) 목록."""
    m = defaultdict(list)
    for r in rows:
        m[r["cc"]].append(od(r["dt"]))
    for k in m:
        m[k].sort()
    return m


def n_within(ix, cc, t, lo, hi):
    """같은 회사에서 lo ≤ (x − t) ≤ hi 인 행 수."""
    lst = ix.get(cc)
    if not lst:
        return 0
    return bisect.bisect_right(lst, t + hi) - bisect.bisect_left(lst, t + lo)


def first_gap(ix, cc, t, lo=1):
    lst = ix.get(cc)
    if not lst:
        return None
    i = bisect.bisect_left(lst, t + lo)
    return lst[i] - t if i < len(lst) else None


def pct(a, b):
    return round(100.0 * a / b, 1) if b else None


def rows_by_pattern(inc, exc=None, ty="I", no_amend=True):
    inc = re.compile(inc)
    exc = re.compile(exc) if exc else None
    bids = [b[0] for b in A.bodies() if b[1] == ty and inc.search(b[2]) and not (exc and exc.search(b[2]))]
    rs = A.fetch(bids)
    if no_amend:
        rs = [r for r in rs if r["hk"] != "amend"]
    return rs


def main():
    g = A.load_rules(RULES)
    cl = A.classify(g)
    C = {k: A.clean_orig(v) for k, v in cl.items()}          # 깨끗한 원공시
    all_dt = [r["dt"].replace("-", "") for v in cl.values() for r in v]
    out = {"note": "색인만 · 달력 일 · 수익률 없음", "index_first": min(all_dt), "index_last": min(max(all_dt), "99999999")}
    LAST = od(max(all_dt))

    # ───────────── A. 제기 → 판결 ─────────────
    MF, CF = C["mgmt_file"], C["claim_file"]
    RM = C.get("rule_bare", []) + C.get("mgmt_rule_tail", [])
    RC = C.get("claim_rule", [])
    ixMF, ixCF, ixRM, ixRC = idx(MF), idx(CF), idx(RM), idx(RC)
    ixRB, ixRT = idx(C.get("rule_bare", [])), idx(C.get("mgmt_rule_tail", []))

    def forward(files, ixr, label):
        base = [r for r in files if od(r["dt"]) <= LAST - 365]       # 365일 뒤까지 색인이 있는 것만
        gaps = [first_gap(ixr, r["cc"], od(r["dt"])) for r in base]
        got = [x for x in gaps if x is not None and x <= 365]
        res = {"label": label, "n_files_with_365d_followup": len(base)}
        for w in (30, 90, 180, 365):
            res["ruling_within_%dd_pct" % w] = pct(sum(1 for x in gaps if x is not None and x <= w), len(base))
        res["no_ruling_within_365d_pct"] = pct(len(base) - len(got), len(base))
        res["median_gap_days_among_linked"] = statistics.median(got) if got else None
        res["q25_q75_gap_days"] = [statistics.quantiles(got, n=4)[0], statistics.quantiles(got, n=4)[2]] if len(got) >= 4 else None
        for mk in ("Y", "K"):
            b = [(r, x) for r, x in zip(base, gaps) if r["mkt"] == mk]
            res["mkt_%s_n" % mk] = len(b)
            res["mkt_%s_within_365d_pct" % mk] = pct(sum(1 for r, x in b if x is not None and x <= 365), len(b))
        return res

    def backward(rules, ixf, label, look=365):
        base = [r for r in rules if od(r["dt"]) >= od("20160101") + look]
        cnt = Counter()
        for r in base:
            n = n_within(ixf, r["cc"], od(r["dt"]), -look, -1)
            cnt["0" if n == 0 else "1" if n == 1 else "2-3" if n <= 3 else "4+"] += 1
        return {"label": label, "lookback_days": look, "n_rulings": len(base),
                "prior_filings_bucket_pct": {k: pct(cnt[k], len(base)) for k in ("0", "1", "2-3", "4+")}}

    out["A_link"] = {
        "mgmt_forward": forward(MF, ixRM, "경영권 제기 → (꼬리 없는 판결 + 경영권 꼬리 판결) 첫 공시까지"),
        "claim_forward": forward(CF, ixRC, "금액 청구 제기 → 금액 청구 판결 첫 공시까지"),
        "mgmt_backward_365": backward(RM, ixMF, "경영권 쪽 판결 ← 앞 365일 경영권 제기 수"),
        "claim_backward_365": backward(RC, ixCF, "금액 청구 판결 ← 앞 365일 금액 청구 제기 수"),
        "claim_backward_1095": backward(RC, ixCF, "금액 청구 판결 ← 앞 3년 금액 청구 제기 수", look=1095),
    }

    # 꼬리 맞춤(코스닥 쪽: 제기·판결 제목에 같은 사건명이 붙는다)
    def norm_tail(body):
        t = re.sub(r"^소송등의(제기신청|판결결정)", "", body)
        t = t.replace("(경영권분쟁소송)", "")
        t = re.sub(r"[()\-,_.:\[\]]", "", t)
        t = re.sub(r"(신청서|신청|청구의소|의소|청구|소송|허용)", "", t)
        t = re.sub(r"(및|등)", "", t)
        return t
    mf_tail = defaultdict(list)                      # (cc, tail) → 날짜
    for r in MF:
        t = norm_tail(r["body"])
        if t:
            mf_tail[(r["cc"], t)].append(od(r["dt"]))
    for k in mf_tail:
        mf_tail[k].sort()
    RT = [r for r in C.get("mgmt_rule_tail", []) if norm_tail(r["body"])]
    tm = Counter()
    tgap = []
    for r in RT:
        lst = mf_tail.get((r["cc"], norm_tail(r["body"])), [])
        t = od(r["dt"])
        prior = [x for x in lst if 1 <= t - x <= 365]
        tm["0" if not prior else "1" if len(prior) == 1 else "2+"] += 1
        if prior:
            tgap.append(t - max(prior))
    out["A_link"]["tail_match_kosdaq"] = {
        "label": "꼬리 붙은 경영권 판결 ← 같은 회사·같은 꼬리(정규화)·앞 1~365일 제기",
        "n_rulings_with_tail": len(RT),
        "match_bucket_pct": {k: pct(tm[k], len(RT)) for k in ("0", "1", "2+")},
        "median_gap_days_to_nearest_filing": statistics.median(tgap) if tgap else None,
        "q25_q75_gap_days": [statistics.quantiles(tgap, n=4)[0], statistics.quantiles(tgap, n=4)[2]] if len(tgap) >= 4 else None,
        "mf_with_tail": sum(1 for r in MF if norm_tail(r["body"])), "mf_total": len(MF),
        "mf_with_tail_by_year": dict(sorted(Counter(r["dt"][:4] for r in MF if norm_tail(r["body"])).items())),
    }

    # 꼬리 없는 '판결결정' 은 무엇의 판결인가 — 앞 730일 같은 회사 제기 종류
    def identity(rules, label):
        base = [r for r in rules if od(r["dt"]) >= od("20180101")]
        res = {"label": label, "n": len(base)}
        for mk in ("Y", "K", "all"):
            b = [r for r in base if mk == "all" or r["mkt"] == mk]
            c = Counter()
            for r in b:
                t = od(r["dt"])
                m = n_within(ixMF, r["cc"], t, -730, 0) > 0
                a = n_within(ixCF, r["cc"], t, -730, 0) > 0
                c["mgmt_only" if m and not a else "claim_only" if a and not m else "both" if m and a else "neither"] += 1
            res[mk] = {"n": len(b), **{k: pct(c[k], len(b)) for k in ("mgmt_only", "claim_only", "both", "neither")}}
        return res
    out["A_identity"] = {
        "rule_bare": identity(C.get("rule_bare", []), "꼬리 없는 판결결정(2018~) ← 앞 730일 같은 회사 제기 종류"),
        "claim_rule(대조)": identity(RC, "금액 청구 판결(2018~) ← 앞 730일 같은 회사 제기 종류"),
        "mgmt_rule_tail(대조)": identity(C.get("mgmt_rule_tail", []), "경영권 꼬리 판결(2018~) ← 앞 730일 같은 회사 제기 종류"),
    }

    # ───────────── B. 거래정지·실질심사·상폐가 따라오는 비율 ─────────────
    ROUTINE = (r"무상증자|병합|분할|SPAC|자본감소|구주권|합병|영업양수도|영업양도|우회상장|주식교환|단일판매공급계약|주식배당|이익소각|감자|"
               r"자진상장폐지|지정자문인|상장예비심사|불성실공시")
    H_start_all = rows_by_pattern(r"^주권매매거래정지(\(|$)", None)
    H_start_all = [r for r in H_start_all if not re.match(r"^주권매매거래정지(해제|기간변경)", r["body"])]
    H_serious = [r for r in H_start_all if not re.search(ROUTINE, r["body"])]
    H_release = rows_by_pattern(r"^주권매매거래정지해제")
    H_extend = rows_by_pattern(r"^주권매매거래정지기간변경")
    H_brief = rows_by_pattern(r"^매매거래정지및정지해제")
    H_review = rows_by_pattern(r"실질심사")
    H_delist = rows_by_pattern(r"상장폐지|정리매매|개선기간", r"자진상장폐지|SPAC|스팩")
    H_manage = rows_by_pattern(r"관리종목지정", r"우려|해제|해소")
    ixS, ixRv, ixDl, ixMg, ixBr, ixEx = idx(H_serious), idx(H_review), idx(H_delist), idx(H_manage), idx(H_brief), idx(H_extend)
    out["B_halt_sets"] = {
        "serious_halt_start_rows": len(H_serious), "serious_top_bodies": Counter(r["body"] for r in H_serious).most_common(12),
        "review_rows": len(H_review), "delist_rows": len(H_delist), "manage_rows": len(H_manage), "brief_rows": len(H_brief),
        "extend_rows": len(H_extend), "release_rows": len(H_release),
        "def": "serious = '주권매매거래정지(…)' 가운데 해제·기간변경이 아니고 일상 사유(%s)가 아닌 것" % ROUTINE,
    }
    # '정지 중으로 보임'(제목 순서로 미룬 것 · 코스닥·코넥스만 — 유가증권시장은 색인에 '주권매매거래정지' 제목이 0행이다):
    #   켜짐 = 길게 가는 사유의 정지 시작 또는 '기간변경'(일상 사유 뺌) · 꺼짐 = 일상 사유가 아닌 '해제'.
    #   사건일 전(앞 400일 안) 마지막 표시가 켜짐이면 정지 중으로 본다.
    LONG = r"상장폐지사유|실질심사|회계처리기준위반|횡령|배임|회생절차|파산신청|사업보고서미제출|감사의견|투자자보호|중요한영업정지|부도|분산요건"
    ROUT2 = r"변경상장|병합|분할|감자|SPAC|합병|상장예비심사|우회상장|구주권|주식교환|무상증자|자본감소|영업양수도|영업양도|지정자문인|자진상장폐지"
    state = defaultdict(list)
    n_on = n_off = 0
    for r in H_serious:
        if re.search(LONG, r["body"]):
            state[r["cc"]].append((od(r["dt"]), 1)); n_on += 1
    for r in H_extend:
        if not re.search(ROUT2, r["body"]):
            state[r["cc"]].append((od(r["dt"]), 1)); n_on += 1
    for r in H_release:
        if not re.search(ROUT2, r["body"]):
            state[r["cc"]].append((od(r["dt"]), 0)); n_off += 1
    for k in state:
        state[k].sort()
    out["B_halt_sets"]["state_markers_on_off"] = [n_on, n_off]
    out["B_halt_sets"]["mkt_of_rows"] = {
        "주권매매거래정지(시작·전체)": dict(Counter(r["mkt"] for r in H_start_all)),
        "serious": dict(Counter(r["mkt"] for r in H_serious)), "기간변경": dict(Counter(r["mkt"] for r in H_extend)),
        "해제": dict(Counter(r["mkt"] for r in H_release)), "매매거래정지및정지해제(짧은 정지)": dict(Counter(r["mkt"] for r in H_brief)),
        "실질심사": dict(Counter(r["mkt"] for r in H_review)), "상장폐지·정리매매·개선기간": dict(Counter(r["mkt"] for r in H_delist)),
        "관리종목지정": dict(Counter(r["mkt"] for r in H_manage))}

    def halted_before(cc, t):
        lst = state.get(cc)
        if not lst:
            return False
        i = bisect.bisect_left(lst, (t, -1))
        return i > 0 and lst[i - 1][1] == 1 and t - lst[i - 1][0] <= 400

    def follow(rows, label):
        n = len(rows)
        res = {"label": label, "n": n}
        if not n:
            return res
        for w in (0, 1, 3, 7, 30, 90):
            a = b = c = any_ = 0
            for r in rows:
                t = od(r["dt"])
                s = n_within(ixS, r["cc"], t, 0, w) > 0
                v = n_within(ixRv, r["cc"], t, 0, w) > 0
                d_ = n_within(ixDl, r["cc"], t, 0, w) > 0
                a += s; b += v; c += d_; any_ += (s or v or d_)
            res["within_%dd" % w] = {"serious_halt_pct": pct(a, n), "review_pct": pct(b, n), "delist_pct": pct(c, n), "any_pct": pct(any_, n)}
        hb = [halted_before(r["cc"], od(r["dt"])) for r in rows]
        res["halted_before_event_pct(제목 순서로 미룸)"] = pct(sum(hb), n)
        res["extend_title_prior_30d_pct"] = pct(sum(1 for r in rows if n_within(ixEx, r["cc"], od(r["dt"]), -30, -1) > 0), n)
        blocked = 0
        for r, h in zip(rows, hb):
            t = od(r["dt"])
            if h or n_within(ixS, r["cc"], t, 0, 1) > 0 or n_within(ixRv, r["cc"], t, 0, 1) > 0:
                blocked += 1
        res["blocked_at_entry_pct(정지 중 또는 당일·다음날 정지·실질심사)"] = pct(blocked, n)
        res["not_blocked_n"] = n - blocked
        res["brief_halt_same_day_pct"] = pct(sum(1 for r in rows if n_within(ixBr, r["cc"], od(r["dt"]), 0, 1) > 0), n)
        res["manage_within_90d_pct"] = pct(sum(1 for r in rows if n_within(ixMg, r["cc"], od(r["dt"]), 0, 90) > 0), n)
        res["delisted_now_pct(지금 값)"] = pct(sum(1 for r in rows if r["cls"] == "E"), n)
        return res

    B = {}
    for k in ("embz_new", "embz_confirm", "acct_viol", "fine", "mgmt_file", "claim_file"):
        rows = C.get(k, [])
        B[k] = follow(rows, k)
        for mk in ("Y", "K"):
            B["%s_%s" % (k, mk)] = follow([r for r in rows if r["mkt"] == mk], "%s · 그때 시장 %s" % (k, mk))
    # 혐의발생: 그 회사의 첫 혐의발생만(앞 365일에 혐의발생 없음)
    ixEN = idx(C.get("embz_new", []))
    first_en = [r for r in C.get("embz_new", []) if n_within(ixEN, r["cc"], od(r["dt"]), -365, -1) == 0]
    B["embz_new_first_in_365d"] = follow(first_en, "혐의발생 — 앞 365일에 같은 회사 혐의발생 없음")
    B["embz_new_first_in_365d_K"] = follow([r for r in first_en if r["mkt"] == "K"], "위와 같음 · 코스닥")
    out["B_follow"] = B

    # ───────────── C. 겹침 ─────────────
    gk = A.load_rules(KNOWN)
    ck = A.classify(gk)
    known_days = defaultdict(set)
    for k, v in ck.items():
        for r in v:
            if r["hk"] != "amend":
                known_days[(r["cc"], r["dt"])].add(k)
    core_keys = [st["key"] for st in g["subtypes"] if st["role"] == "core"]
    ov = {}
    for k in core_keys:
        c = Counter()
        hit = 0
        for r in C.get(k, []):
            ks = known_days.get((r["cc"], r["dt"]))
            if ks:
                hit += 1
                for x in ks:
                    c[x] += 1
        ov[k] = {"n": len(C.get(k, [])), "same_day_known5_n": hit, "by_axis": dict(c)}
    out["C_known5_same_day"] = ov

    # 운영 dart_events.classify() 의 규칙(읽기만 하고 옮겨 적음 — 2026-12-28 dart_events.py EVENT_PATTERNS)
    EP = [("유무상증자", "paid_bonus_mix"), ("유상증자", "paid_in"), ("무상증자", "bonus"), ("전환사채", "cb"), ("신주인수권부사채", "bw"),
          ("교환사채", "eb"), ("감자", "reduction"), ("주식소각", "retire"), (r"자기주식.{0,6}취득", "buyback"),
          (r"자기주식.{0,6}처분", "buyback_sell"), (r"주식\s*분할", "split"), (r"주식\s*병합", "merge")]

    def op_classify(nm):
        for p, t in EP:
            if re.search(p, nm or ""):
                return t
        return None
    # 이 갈래 제목을 운영 규칙이 잡는가(운영은 종류 B 만 모은다)
    caught = Counter()
    for k, v in cl.items():
        for r in v:
            t = op_classify(r["nm"])
            if t:
                caught[(k, r["ty"], t)] += 1
    out["C_ops_classify_catches_this_group"] = {"%s|%s|%s" % k: n for k, n in caught.items()}
    # 같은 회사의 종류 B 공시 가운데 운영 규칙이 잡는 것(원공시) — 같은 날 · 앞 60일 희석(유상증자·CB·BW·유무상)
    con = A.con()
    brow = con.execute("SELECT cc, dt, nm FROM t WHERE ty='B' AND hk IN ('orig','attach_add')").fetchall()
    op_day = defaultdict(set)
    dil = defaultdict(list)
    for cc, d_, nm in brow:
        t = op_classify(nm)
        if t:
            op_day[(cc, d_)].add(t)
            if t in ("paid_in", "cb", "bw", "paid_bonus_mix"):
                dil[cc].append(od(d_))
    for k in dil:
        dil[k].sort()
    oc = {}
    for k in core_keys:
        rows = C.get(k, [])
        same = Counter()
        hit = d60 = 0
        for r in rows:
            ts = op_day.get((r["cc"], r["dt"]))
            if ts:
                hit += 1
                for x in ts:
                    same[x] += 1
            if n_within(dil, r["cc"], od(r["dt"]), -60, 0) > 0:
                d60 += 1
        oc[k] = {"n": len(rows), "same_day_ops_type_n": hit, "same_day_by_type": dict(same),
                 "dilution_filing_prior_60d_n": d60, "dilution_filing_prior_60d_pct": pct(d60, len(rows))}
    out["C_ops_types_same_day_and_dilution60"] = oc
    # K41 창(2023-06-26~2026-11-10) 안/밖
    out["C_k41_window"] = {k: {"n": len(C.get(k, [])),
                               "in_window": sum(1 for r in C.get(k, []) if "20230626" <= r["dt"].replace("-", "") <= "20261110")}
                           for k in core_keys}
    # B↔I 이중 공시: 주요사항보고서(소송등의제기) 와 같은 회사 ±1일 거래소공시
    FB = [r for r in cl.get("file_b", []) if r["hk"] in ("orig", "attach_add")]
    ixMFall = idx([r for r in cl.get("mgmt_file", []) if r["hk"] != "amend"])
    ixCFall = idx([r for r in cl.get("claim_file", []) if r["hk"] != "amend"])
    c = Counter()
    for r in FB:
        t = od(r["dt"])
        m = n_within(ixMFall, r["cc"], t, -1, 1) > 0
        a = n_within(ixCFall, r["cc"], t, -1, 1) > 0
        c["mgmt" if m and not a else "claim" if a and not m else "both" if m and a else "none"] += 1
    ixFB = idx(FB)
    mf_dup = sum(1 for r in MF if n_within(ixFB, r["cc"], od(r["dt"]), -1, 1) > 0)
    cf_dup = sum(1 for r in CF if n_within(ixFB, r["cc"], od(r["dt"]), -1, 1) > 0)
    out["C_B_I_duplicate"] = {"file_b_orig_n": len(FB), "file_b_with_I_within_1d": {k: c[k] for k in ("mgmt", "claim", "both", "none")},
                              "file_b_with_I_pct": pct(len(FB) - c["none"], len(FB)),
                              "mgmt_file_with_B_within_1d_n": mf_dup, "mgmt_file_with_B_pct": pct(mf_dup, len(MF)),
                              "claim_file_with_B_within_1d_n": cf_dup, "claim_file_with_B_pct": pct(cf_dup, len(CF))}
    # 이 갈래 core 끼리 같은 회사·같은 날
    day_keys = defaultdict(set)
    for k in core_keys:
        for r in C.get(k, []):
            day_keys[(r["cc"], r["dt"])].add(k)
    pair = Counter()
    for ks in day_keys.values():
        ks = sorted(ks)
        for i in range(len(ks)):
            for j in range(i + 1, len(ks)):
                pair["%s+%s" % (ks[i], ks[j])] += 1
    out["C_core_pairs_same_day"] = dict(pair)

    # ───────────── D. 묶음 ─────────────
    D = {}
    for k in core_keys:
        rows = C.get(k, [])
        ixk = idx(rows)
        res = {"n": len(rows), "event_days": len({(r["cc"], r["dt"]) for r in rows})}
        for gap in (30, 90, 365):
            seen = set()
            heads = 0
            yr = Counter()
            for r in sorted(rows, key=lambda x: (x["cc"], x["dt"])):
                key = (r["cc"], r["dt"])
                if key in seen:
                    continue
                seen.add(key)
                if n_within(ixk, r["cc"], od(r["dt"]), -gap, -1) == 0:
                    heads += 1
                    yr[r["dt"][:4]] += 1
            res["first_in_%dd" % gap] = heads
            if gap == 365:
                res["first_in_365d_by_year"] = {y: yr.get(y, 0) for y in A.YEARS}
        per = Counter(r["cc"] for r in rows)
        res["corps"] = len(per)
        res["corps_with_5plus"] = sum(1 for v in per.values() if v >= 5)
        res["rows_in_corps_with_5plus_pct"] = pct(sum(v for v in per.values() if v >= 5), len(rows))
        D[k] = res
    out["D_cluster"] = D

    # ───────────── E. 횡령·배임 사슬 ─────────────
    EN, EP_, ECf = C.get("embz_new", []), C.get("embz_progress", []), C.get("embz_confirm", [])
    INQ = C.get("inquiry_legal", [])
    ixEP, ixEC, ixIQ = idx(EP_), idx(ECf), idx(INQ)
    E = {}
    for mk in ("Y", "K", "all"):
        en = [r for r in EN if mk == "all" or r["mkt"] == mk]
        ec = [r for r in ECf if mk == "all" or r["mkt"] == mk]
        E[mk] = {
            "embz_new_n": len(en),
            "new_then_progress_any_later_pct": pct(sum(1 for r in en if n_within(ixEP, r["cc"], od(r["dt"]), 1, 5000) > 0), len(en)),
            "new_then_confirm_any_later_pct": pct(sum(1 for r in en if n_within(ixEC, r["cc"], od(r["dt"]), 0, 5000) > 0), len(en)),
            "new_with_inquiry_prior_30d_pct": pct(sum(1 for r in en if n_within(ixIQ, r["cc"], od(r["dt"]), -30, 0) > 0), len(en)),
            "embz_confirm_n": len(ec),
            "confirm_with_new_any_earlier_pct": pct(sum(1 for r in ec if n_within(ixEN, r["cc"], od(r["dt"]), -5000, 0) > 0), len(ec)),
            "confirm_with_new_same_day_pct": pct(sum(1 for r in ec if n_within(ixEN, r["cc"], od(r["dt"]), 0, 0) > 0), len(ec)),
        }
    out["E_embz_chain"] = E

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
