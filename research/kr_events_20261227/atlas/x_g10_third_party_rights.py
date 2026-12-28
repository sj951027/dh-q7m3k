# -*- coding: utf-8 -*-
"""x_g10_third_party_rights.py — 제3자배정 유상증자 갈래의 추가 집계 (2026-12-28)

읽는 것: atlas_cache.db(제목 색인 사본 · 읽기 전용)뿐. DART 호출 0 · 시세 DB 안 연다 · 수익률 없음.
실행(이 폴더의 위 폴더에서):  python -X utf8 atlas/x_g10_third_party_rights.py
결과: atlas/out_x_g10_third_party_rights.json + 화면 요약.

재는 것
 A. 유상증자 결정(B) 원공시 가운데 '그때 상장'이던 것(그때 시장 유/코 + 앞 400일 안에 거래소공시가 있음).
 B. (가) 결정 뒤에 따라오는 제목으로 배정 방식을 사후에 가를 수 있는 비율 — **미래 참조**(결정 시점에는 모른다).
    3자배정 표지 = 증권발행결과(제3자배정…)·발행가액확정(제3자배정…)·제3자배정 철회
    공모 표지    = 권리락(유상증자)·발행가액 1차/최종/안내·청약결과·증권발행결과(주주배정/일반공모…)
 C. 소거법(공모 절차 표지가 없으면 3자배정)의 검증 — 코스닥에서 결과 제목에 방식이 적힌 것만으로.
 D. 정정이 많은 까닭을 날짜로: 원공시마다 정정 수 · 원공시→정정 간격 · 방식별 차이 · 결정→납입 완료 간격.
 E. 겹침: 운영 표(2023-06~ B 유상증자) · 희석 60거래일 창 · 이미 캔 다섯 축과 같은 회사·같은 날 · 이웃 사건.
 F. 본 수집 호출량 셈.
"""
import bisect, datetime as dt, json, os, re, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import atlas_lib as A

RULES = os.path.join(HERE, "rules_g10_third_party_rights.json")
KNOWN = os.path.join(HERE, "rules_g00_known.json")
OUT = os.path.join(HERE, "out_x_g10_third_party_rights.json")
W_MAIN, W_ALT = 180, 365          # 뒤따르는 공시를 찾는 창(달력일)
LOOKBACK_LISTED = 400             # '그때 상장' 확인: 앞 400일 안에 거래소공시(I)가 있나
FLAG_DAYS = 88                    # 희석 60거래일 ≈ 달력 88일(60×365/250 올림)
TP_M = ("tp_result", "tp_price", "withdraw_tp")
PUB_PROC = ("subscr_result", "pub_price", "exrights")     # 공모 '절차' 표지(방식 낱말 없이도 뜨는 것)
PUB_M = PUB_PROC + ("pub_result",)


def o(d):
    return dt.date(int(d[:4]), int(d[4:6]), int(d[6:8])).toordinal()


def qtile(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))]


def dist(xs):
    return {"n": len(xs), "p25": qtile(xs, .25), "p50": qtile(xs, .5), "p75": qtile(xs, .75), "p90": qtile(xs, .9),
            "max": max(xs) if xs else None}


def share(a, b):
    return round(a / b, 3) if b else None


def is_orig(r):
    return r["hk"] in ("orig", "attach_add")


def main():
    g = A.load_rules(RULES)
    cl = A.classify(g)
    con = A.con()
    max_o = o(con.execute("SELECT MAX(dt) FROM t").fetchone()[0])

    # 회사별 거래소공시(I) 날짜 — '그때 상장' 확인용
    i_days = defaultdict(set)
    for cc, d in con.execute("SELECT cc, dt FROM t WHERE ty='I'"):
        i_days[cc].add(o(d))
    i_days = {k: sorted(v) for k, v in i_days.items()}

    def listed_then(cc, d):
        lst = i_days.get(cc)
        if not lst:
            return False
        i = bisect.bisect_right(lst, d)
        if i > 0 and d - lst[i - 1] <= LOOKBACK_LISTED:
            return True
        # 색인이 2016-01 에 시작해 뒤돌아볼 수 없는 첫 석 달은 뒤 120일 안의 거래소공시로 갈음
        if d < o("20160401") and i < len(lst) and lst[i] - d <= 120:
            return True
        return False

    out = {"note": "색인만 · 수익률 없음 · 창 %d일(감도 %d일)" % (W_MAIN, W_ALT)}

    # ---------- A. 결정 원공시의 갈래 ----------
    dec_all = cl["decision"]
    dec_orig = [r for r in dec_all if is_orig(r)]
    for r in dec_all:
        r["o"] = o(r["dt"])
        r["listed"] = r["mkt"] in ("Y", "K") and listed_then(r["cc"], r["o"])
    A_ = {"orig_all": len(dec_orig), "by_mkt_tool": dict(Counter(r["mkt"] for r in dec_orig)),
          "rm_gong(공정위 소관 표시)": sum(1 for r in dec_orig if "공" in (r["rm"] or "")),
          "mktYK_but_no_I_within_400d": sum(1 for r in dec_orig if r["mkt"] in ("Y", "K") and not r["listed"]),
          "mktYK_not_listed_by_year": dict(sorted(Counter(r["dt"][:4] for r in dec_orig if r["mkt"] in ("Y", "K") and not r["listed"]).items()))}
    D = [r for r in dec_orig if r["listed"]]
    ev = sorted({(r["cc"], r["o"]) for r in D})
    mkt_of = {}
    for r in D:
        mkt_of[(r["cc"], r["o"])] = r["mkt"]
    A_.update({"listed_orig": len(D), "listed_by_mkt": dict(Counter(r["mkt"] for r in D)), "listed_corps": len({r["cc"] for r in D}),
               "listed_event_days": len(ev), "listed_same_day_extra_rows": len(D) - len(ev),
               "listed_yearly": {y: sum(1 for r in D if r["dt"][:4] == y) for y in A.YEARS},
               "listed_yearly_Y": {y: sum(1 for r in D if r["dt"][:4] == y and r["mkt"] == "Y") for y in A.YEARS},
               "listed_yearly_K": {y: sum(1 for r in D if r["dt"][:4] == y and r["mkt"] == "K") for y in A.YEARS},
               "listed_delisted_now_share": share(sum(1 for r in D if r["cls"] == "E"), len(D)),
               "listed_top10_corp_share": share(sum(sorted(Counter(r["cc"] for r in D).values(), reverse=True)[:10]), len(D))})
    out["A_decisions"] = A_

    # ---------- B. 뒤따르는 제목으로 방식 가르기(미래 참조) ----------
    mk = defaultdict(list)                       # cc → [(ord, kind)]
    for k in TP_M + PUB_M + ("result_bare", "withdraw_other"):
        for r in cl.get(k, []):
            if is_orig(r) and not r["sub"]:
                mk[r["cc"]].append((o(r["dt"]), k))
    for cc in mk:
        mk[cc].sort()
    bond_dec = defaultdict(list)                 # 같은 회사의 사채 발행 결정(B) 날
    pat_bond = re.compile(r"^(전환사채권?|신주인수권부사채권?|교환사채권?)발행결[정의]$")
    bond_bids = [b[0] for b in A.bodies() if b[1] == "B" and pat_bond.search(b[2])]
    for r in A.fetch(bond_bids):
        if is_orig(r):
            bond_dec[r["cc"]].append(o(r["dt"]))
    for cc in bond_dec:
        bond_dec[cc].sort()
    ev_by_cc = defaultdict(list)
    for cc, d in ev:
        ev_by_cc[cc].append(d)

    def label(cc, d, W, trunc):
        hi = d + W
        if trunc:
            lst = ev_by_cc[cc]
            i = bisect.bisect_right(lst, d)
            if i < len(lst):
                hi = min(hi, lst[i] - 1)
        lst = mk.get(cc, [])
        i = bisect.bisect_left(lst, (d, ""))
        kinds, first = set(), {}
        while i < len(lst) and lst[i][0] <= hi:
            kinds.add(lst[i][1])
            first.setdefault(lst[i][1], lst[i][0] - d)
            i += 1
        tp, pub = any(k in kinds for k in TP_M), any(k in kinds for k in PUB_M)
        if tp and pub:
            c = "both"
        elif tp:
            c = "tp"
        elif pub:
            c = "pub"
        elif "result_bare" in kinds:
            c = "bare"
        elif "withdraw_other" in kinds:
            c = "withdraw_only"
        else:
            c = "none"
        return c, kinds, first

    def has_bond(cc, lo, hi):
        lst = bond_dec.get(cc, [])
        i = bisect.bisect_left(lst, lo)
        return i < len(lst) and lst[i] <= hi

    B_ = {}
    for W in (W_MAIN, W_ALT):
        for trunc in (True, False):
            key = "W%d_%s" % (W, "trunc" if trunc else "lenient")
            full = [(cc, d) for cc, d in ev if d <= max_o - W]
            tab = {"Y": Counter(), "K": Counter()}
            yr = defaultdict(Counter)
            bare_bond = Counter()
            for cc, d in full:
                c, kinds, first = label(cc, d, W, trunc)
                m = mkt_of[(cc, d)]
                tab[m][c] += 1
                if W == W_MAIN and trunc:
                    yr[dt.date.fromordinal(d).year][m + "_" + c] += 1
                if c in ("bare", "none"):
                    bare_bond[m + "_" + c + ("_bond_near" if has_bond(cc, d - 60, d + W) else "_no_bond")] += 1
            B_[key] = {"n_events_complete_window": len(full),
                       "Y": dict(tab["Y"]), "K": dict(tab["K"]),
                       "K_share": {k: share(v, sum(tab["K"].values())) for k, v in tab["K"].items()},
                       "Y_share": {k: share(v, sum(tab["Y"].values())) for k, v in tab["Y"].items()},
                       "bare_none_with_bond_decision_near": dict(bare_bond)}
            if W == W_MAIN and trunc:
                B_[key]["yearly"] = {str(y): dict(c) for y, c in sorted(yr.items())}
    out["B_expost_split"] = B_

    # 방식이 드러나기까지 걸리는 날(본 창 · 잘라 붙이기)
    lag_tp, lag_pub, lag_bare = [], [], []
    lab = {}
    for cc, d in ev:
        if d > max_o - W_MAIN:
            continue
        c, kinds, first = label(cc, d, W_MAIN, True)
        lab[(cc, d)] = c
        if c == "tp":
            lag_tp.append(min(first[k] for k in TP_M if k in first))
        elif c == "pub":
            lag_pub.append(min(first[k] for k in PUB_M if k in first))
        elif c == "bare":
            lag_bare.append(first["result_bare"])
    out["B_lag_days_to_first_marker"] = {"tp": dist(lag_tp), "pub": dist(lag_pub), "bare": dist(lag_bare)}

    # ---------- C. 소거법 검증(코스닥 · 결과 제목에 방식이 적힌 사건만) ----------
    conf = Counter()
    for cc, d in ev:
        if d > max_o - W_MAIN or mkt_of[(cc, d)] != "K":
            continue
        c, kinds, first = label(cc, d, W_MAIN, True)
        t_tp, t_pub = "tp_result" in kinds, "pub_result" in kinds
        if t_tp == t_pub:
            continue
        proc = any(k in kinds for k in PUB_PROC)
        conf[("title_tp" if t_tp else "title_pub") + ("_proc" if proc else "_noproc")] += 1
    noproc = conf["title_tp_noproc"] + conf["title_pub_noproc"]
    proc = conf["title_tp_proc"] + conf["title_pub_proc"]
    out["C_elimination_check_K"] = {"table": dict(conf),
                                    "no_proc_marker→title_tp": share(conf["title_tp_noproc"], noproc),
                                    "proc_marker→title_pub": share(conf["title_pub_proc"], proc)}
    # 소거법을 전부에 적용: 공모 표지가 하나도 없는 결정의 비중(= 3자배정 비중의 [추정] 상한 쪽)
    elim = {"Y": Counter(), "K": Counter()}
    for (cc, d), c in lab.items():
        elim[mkt_of[(cc, d)]]["pub_marked" if c in ("pub", "both") else "no_pub_marker"] += 1
    out["C_elimination_applied"] = {m: dict(v, no_pub_share=share(v["no_pub_marker"], sum(v.values()))) for m, v in elim.items()}
    yr_e = defaultdict(Counter)
    for (cc, d), c in lab.items():
        yr_e[dt.date.fromordinal(d).year]["pub_marked" if c in ("pub", "both") else "no_pub_marker"] += 1
    out["C_elimination_yearly"] = {str(y): dict(v) for y, v in sorted(yr_e.items())}

    # ---------- D. 정정이 많은 까닭(날짜로) ----------
    by_cc = defaultdict(list)
    for r in dec_all:
        by_cc[r["cc"]].append(r)
    n_am = Counter()                 # orig rno → 붙은 정정 수
    gaps = defaultdict(list)         # 갈래 → [원공시→정정 간격]
    orphan = 0
    orig_grp = {}
    amend_days = defaultdict(list)   # orig rno → 정정 날
    for cc, rs in by_cc.items():
        rs.sort(key=lambda r: (r["o"], r["rno"]))
        cur = None
        for r in rs:
            if is_orig(r):
                cur = r
                orig_grp[r["rno"]] = ("listed_" + r["mkt"]) if r["listed"] else ("konex" if r["mkt"] == "N" else "unlisted_or_unknown")
                n_am[r["rno"]] += 0
            elif r["hk"] == "amend":
                if cur is None:
                    orphan += 1
                    continue
                n_am[cur["rno"]] += 1
                gaps[orig_grp[cur["rno"]]].append(r["o"] - cur["o"])
                amend_days[cur["rno"]].append(r["o"])
    D_ = {"amend_rows": sum(1 for r in dec_all if r["hk"] == "amend"), "amend_without_prior_orig_in_index": orphan, "by_group": {}}
    rm_flag = defaultdict(lambda: [0, 0])
    for r in dec_orig:
        gname = orig_grp[r["rno"]]
        rm_flag[gname][0] += 1
        rm_flag[gname][1] += 1 if "정" in (r["rm"] or "") else 0
    for gname in sorted(set(orig_grp.values())):
        ns = [n_am[k] for k, v in orig_grp.items() if v == gname]
        gp = gaps[gname]
        D_["by_group"][gname] = {
            "n_orig": len(ns), "amend_assigned": sum(ns), "amend_per_orig": round(sum(ns) / len(ns), 3),
            "share_orig_with_amend": share(sum(1 for n in ns if n > 0), len(ns)),
            "share_orig_rm_jeong(지금 값)": share(rm_flag[gname][1], rm_flag[gname][0]),
            "n_amend_dist": {"0": sum(1 for n in ns if n == 0), "1": sum(1 for n in ns if n == 1), "2": sum(1 for n in ns if n == 2),
                             "3-5": sum(1 for n in ns if 3 <= n <= 5), "6-10": sum(1 for n in ns if 6 <= n <= 10), "11+": sum(1 for n in ns if n > 10),
                             "max": max(ns)},
            "gap_days_orig_to_amend": dist(gp),
            "gap_share": {"<=7d": share(sum(1 for x in gp if x <= 7), len(gp)), "8-30d": share(sum(1 for x in gp if 8 <= x <= 30), len(gp)),
                          "31-90d": share(sum(1 for x in gp if 31 <= x <= 90), len(gp)), "91-180d": share(sum(1 for x in gp if 91 <= x <= 180), len(gp)),
                          ">180d": share(sum(1 for x in gp if x > 180), len(gp))}}
    # 방식별(사후 라벨 · 같은 날 한 건뿐인 사건만 — 원공시와 사건을 1:1 로 잇기 위해)
    cnt_day = Counter((r["cc"], r["o"]) for r in D)
    by_lab = defaultdict(list)
    for r in D:
        key = (r["cc"], r["o"])
        if cnt_day[key] == 1 and key in lab:
            by_lab[r["mkt"] + "_" + lab[key]].append(r)
    pub_days = defaultdict(set)
    for k in ("pub_price", "subscr_result"):
        for r in cl.get(k, []):
            pub_days[r["cc"]].add(o(r["dt"]))
    D_["by_expost_label"] = {}
    for k, rs in sorted(by_lab.items()):
        ns = [n_am[r["rno"]] for r in rs]
        gp = [x - r["o"] for r in rs for x in amend_days[r["rno"]]]
        ent = {"n_orig": len(rs), "amend_per_orig": round(sum(ns) / len(ns), 3), "share_with_amend": share(sum(1 for n in ns if n > 0), len(ns)),
               "share_3plus": share(sum(1 for n in ns if n >= 3), len(ns)), "gap_days": dist(gp)}
        if k.endswith("_pub"):
            hit = tot = 0
            for r in rs:
                for x in amend_days[r["rno"]]:
                    tot += 1
                    if any((x + j) in pub_days[r["cc"]] for j in (-1, 0, 1)):
                        hit += 1
            ent["amend_within_1d_of_price_or_subscription_filing"] = share(hit, tot)
        D_["by_expost_label"][k] = ent
    # 3자배정으로 드러난 사건: 결정→납입 완료(증권발행결과) 간격을 정정 수로 갈라 본다
    lag_by_n = defaultdict(list)
    for r in by_lab.get("K_tp", []):
        c, kinds, first = label(r["cc"], r["o"], W_MAIN, True)
        if "tp_result" in first:
            n = n_am[r["rno"]]
            lag_by_n["0" if n == 0 else ("1-2" if n <= 2 else "3+")].append(first["tp_result"])
    D_["K_tp_days_decision_to_result_by_n_amend"] = {k: dict(dist(v), share_gt30=share(sum(1 for x in v if x > 30), len(v)),
                                                             share_gt90=share(sum(1 for x in v if x > 90), len(v))) for k, v in sorted(lag_by_n.items())}
    out["D_amend"] = D_

    # ---------- E. 겹침 ----------
    E_ = {}
    lo, hi = o("20230601"), o("20261110")
    E_["listed_orig_from_20230601(운영 dart_events 의 paid_in 과 같은 제목)"] = sum(1 for r in D if r["o"] >= lo)
    E_["listed_orig_K41_window_20230601_20261110"] = sum(1 for r in D if lo <= r["o"] <= hi)
    E_["listed_event_days_K41_window(회사·날 묶음)"] = len({(r["cc"], r["o"]) for r in D if lo <= r["o"] <= hi})
    E_["mktYK_orig_K41_window(상장 확인 없이 도구의 그때 시장만)"] = sum(1 for r in dec_orig if r["mkt"] in ("Y", "K") and lo <= r["o"] <= hi)
    E_["listed_orig_before_20230601(운영 표에 없는 앞 기간)"] = sum(1 for r in D if r["o"] < lo)
    # 3자배정 결과 공시가 앞 결정의 희석 창(60거래일≈88일) 안에 드는가
    lags, no_prior = [], 0
    for r in cl["tp_result"]:
        if not is_orig(r) or r["sub"] or r["mkt"] != "K":
            continue
        d = o(r["dt"])
        lst = ev_by_cc.get(r["cc"], [])
        i = bisect.bisect_right(lst, d)
        if i == 0:
            no_prior += 1
        else:
            lags.append(d - lst[i - 1])
    E_["tp_result_K_orig"] = len(lags) + no_prior
    E_["tp_result_no_prior_decision_in_index"] = no_prior
    E_["tp_result_lag_from_last_decision"] = dist(lags)
    E_["tp_result_within_%dd_of_decision(희석 창 안)" % FLAG_DAYS] = share(sum(1 for x in lags if x <= FLAG_DAYS), len(lags) + no_prior)
    # 이미 캔 다섯 축과 같은 회사·같은 날
    gk = A.load_rules(KNOWN)
    ck = A.classify(gk)
    evset = set(ev)
    same = {}
    for st in gk["subtypes"]:
        s = {(r["cc"], o(r["dt"])) for r in ck.get(st["key"], []) if is_orig(r) and not r["sub"]}
        same[st["key"]] = {"known_event_days": len(s), "same_corp_same_day_with_decision": len(s & evset)}
    E_["same_day_with_known_axes"] = same
    E_["same_day_any_known_axis"] = len({k for st in gk["subtypes"] for k in
                                         ({(r["cc"], o(r["dt"])) for r in ck.get(st["key"], []) if is_orig(r) and not r["sub"]} & evset)})
    # 이웃 사건(같은 날 · 색인 제목)
    neigh = {"사채 발행 결정(CB·BW·EB · B)": ("B", r"^(전환사채권?|신주인수권부사채권?|교환사채권?)발행결[정의]$"),
             "무상증자 결정(B)": ("B", r"^무상증자결정$"), "감자 결정(B)": ("B", r"^감자결정$"),
             "타법인 주식 취득 결정(I)": ("I", r"^타법인주식및출자증권취득결정$"),
             "최대주주 변경을 수반하는 주식양수도 계약(I)": ("I", r"^최대주주변경을수반하는주식양수도계약체결"),
             "최대주주 변경(I)": ("I", r"^최대주주변경$")}
    nb = {}
    tp_res_days = {(r["cc"], o(r["dt"])) for r in cl["tp_result"] if is_orig(r) and not r["sub"] and r["mkt"] == "K"}
    for name, (ty, pat) in neigh.items():
        p = re.compile(pat)
        bids = [b[0] for b in A.bodies() if b[1] == ty and p.search(b[2])]
        s = {(r["cc"], o(r["dt"])) for r in A.fetch(bids) if is_orig(r) and not r["sub"]}
        ent = {"neighbor_event_days": len(s), "same_day_with_decision": len(s & evset)}
        if name.startswith("최대주주 변경(I)"):
            near = sum(1 for cc, d in tp_res_days if any((cc, d + j) in s for j in range(0, 8)))
            ent["tp_result_followed_within_7d"] = near
            ent["tp_result_event_days"] = len(tp_res_days)
        nb[name] = ent
    E_["same_day_neighbors"] = nb
    out["E_overlap"] = E_

    # ---------- F. 호출량 ----------
    am_listed = sum(1 for r in dec_all if r["hk"] == "amend" and r["listed"])
    F_ = {"orig_docs_listed": len(D), "amend_docs_listed": am_listed, "orig_plus_amend_listed": len(D) + am_listed,
          "structured_api_calls(회사 수 × 1 — 상장)": len({r["cc"] for r in D}),
          "orig_docs_all_incl_unlisted_konex": len(dec_orig), "all_rows_incl_amend": len(dec_all),
          "corps_all": len({r["cc"] for r in dec_all}),
          "mix_b_orig": sum(1 for r in cl["mix_b"] if is_orig(r)), "mix_b_all": len(cl["mix_b"]),
          "listed_orig_from_20230601": sum(1 for r in D if r["o"] >= lo), "listed_orig_before_20230601": sum(1 for r in D if r["o"] < lo)}
    out["F_calls"] = F_

    # ---------- G. 그 밖(도구 한계 · 결과 제목에 꼬리를 다는 비율) ----------
    G_ = {}
    wrap = [b for b in A.bodies() if b[2].startswith("유상증자결정)(") or b[2].startswith("유무상증자결정)(")]
    G_["wrap_bug_bodies(괄호가 어긋난 몸통)"] = {"kinds": len(wrap), "rows": sum(b[3] for b in wrap), "examples": [b[2] for b in wrap[:3]]}
    tail = defaultdict(Counter)        # 코스닥 결과 공시: 해마다 꼬리(방식·회차)를 단 것과 민짜
    for k in ("tp_result", "pub_result", "result_bond", "result_bare"):
        for r in cl.get(k, []):
            if is_orig(r) and not r["sub"] and r["mkt"] == "K" and r["body"].startswith("증권발행결과"):
                tail[r["dt"][:4]]["bare" if r["body"] == "증권발행결과" else k] += 1
    G_["K_result_title_by_year"] = {y: dict(c, bare_share=share(c["bare"], sum(c.values()))) for y, c in sorted(tail.items())}
    G_["Y_result_titles_with_method_tail"] = sum(1 for r in cl.get("result_bare", []) + cl.get("tp_result", []) + cl.get("pub_result", [])
                                                 if r["mkt"] == "Y" and r["body"] not in ("유상증자또는주식관련사채등의발행결과",))
    G_["marker_orig_rows_by_mkt"] = {k: dict(Counter(r["mkt"] for r in cl.get(k, []) if is_orig(r) and not r["sub"]))
                                     for k in TP_M + PUB_M + ("result_bare", "withdraw_other")}
    # 한눈 표: 창 180일 · 잘라 붙이기
    main_tab = B_["W%d_trunc" % W_MAIN]
    tot = main_tab["n_events_complete_window"]
    kk, yy = Counter(main_tab["K"]), Counter(main_tab["Y"])
    G_["headline_W180_trunc"] = {
        "events": tot, "K": sum(kk.values()), "Y": sum(yy.values()),
        "revealed_tp_or_pub": kk["tp"] + kk["pub"] + yy["tp"] + yy["pub"], "revealed_share": share(kk["tp"] + kk["pub"] + yy["tp"] + yy["pub"], tot),
        "revealed_share_K": share(kk["tp"] + kk["pub"], sum(kk.values())), "revealed_share_Y": share(yy["tp"] + yy["pub"], sum(yy.values())),
        "tp_confirmed": kk["tp"] + yy["tp"], "tp_confirmed_share": share(kk["tp"] + yy["tp"], tot),
        "tp_confirmed_share_K": share(kk["tp"], sum(kk.values())), "pub_confirmed": kk["pub"] + yy["pub"],
        "both": kk["both"] + yy["both"], "unrevealed(bare·none·withdraw_only)": tot - (kk["tp"] + kk["pub"] + yy["tp"] + yy["pub"] + kk["both"] + yy["both"])}
    out["G_misc"] = G_

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps(out["G_misc"], ensure_ascii=False, indent=1))
    print("yearly(W180 trunc):")
    for y, c in B_["W%d_trunc" % W_MAIN]["yearly"].items():
        print(y, " ".join("%s:%d" % (k, c.get(k, 0)) for k in ("K_tp", "K_pub", "K_both", "K_bare", "K_none", "K_withdraw_only", "Y_tp", "Y_pub", "Y_bare", "Y_none")))
    print("저장:", OUT)


if __name__ == "__main__":
    main()
