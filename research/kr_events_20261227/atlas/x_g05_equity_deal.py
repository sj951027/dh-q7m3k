# -*- coding: utf-8 -*-
"""x_g05_equity_deal.py — 타법인 주식 취득/처분(g05) 추가 집계 (2026-12-28)

제목 색인(atlas_cache.db · 읽기 전용)만 쓴다. DART 호출 0 · 시세 DB 안 엶 · 수익률 계산 없음.
하는 일:
  1) B(주요사항보고서 양수·양도) ↔ I(거래소공시 취득·처분) 이 같은 일로 두 번 나오는 크기(같은 회사 · 같은 날/±1/±3/±7일)
  2) 둘을 합쳐 겹침을 한 건으로 센 사건 수(회사·방향별 3일 묶음)
  3) 이미 캔 다섯 축 · 희석/지배권/정지 제목과의 같은 날·±3일 동시 발생
  4) 철회 비율 · 되풀이 회사 · '뒤에 정정 붙음' 비중 · 자율공시 빼면 · 원문 호출량 셈 · 운영 classify() 겹침
실행(이 폴더의 부모에서):  python -X utf8 atlas/x_g05_equity_deal.py
결과: atlas/out_x_g05_equity_deal.json
"""
import bisect, datetime, json, os, re, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import atlas_lib as A  # noqa: E402

RULES = os.path.join(HERE, "rules_g05_equity_deal.json")
KNOWN = os.path.join(HERE, "rules_g00_known.json")
OUT = os.path.join(HERE, "out_x_g05_equity_deal.json")
YEARS = A.YEARS
WINS = [0, 1, 3, 7]


def od(d):
    return datetime.date(int(d[:4]), int(d[4:6]), int(d[6:8])).toordinal()


def is_orig(r):
    return r["hk"] in ("orig", "attach_add")


def idx(rows):
    """{cc: 정렬된 날짜 서수 목록}"""
    m = defaultdict(list)
    for r in rows:
        m[r["cc"]].append(od(r["dt"]))
    for k in m:
        m[k].sort()
    return m


def near(ix, cc, o, lo, hi):
    """ix[cc] 안에 o+lo ~ o+hi 날짜가 있으면 가장 가까운 차이(상대 − 나), 없으면 None."""
    lst = ix.get(cc)
    if not lst:
        return None
    i = bisect.bisect_left(lst, o + lo)
    best = None
    while i < len(lst) and lst[i] <= o + hi:
        d = lst[i] - o
        if best is None or abs(d) < abs(best):
            best = d
        i += 1
    return best


def hit(rows, ix, lo, hi):
    return sum(1 for r in rows if near(ix, r["cc"], od(r["dt"]), lo, hi) is not None)


def yr(rows):
    c = Counter(r["dt"][:4] for r in rows)
    return {y: c.get(y, 0) for y in YEARS}


def body_rows(pattern, tys=("B", "I"), only_orig=True, no_sub=True):
    """몸통 정규식으로 색인에서 바로 꺼낸다(이 그룹 규칙 밖의 제목 — 희석·지배권·정지 등)."""
    pat = re.compile(pattern)
    bids = [b[0] for b in A.bodies() if b[1] in tys and pat.search(b[2])]
    rs = A.fetch(bids)
    if only_orig:
        rs = [r for r in rs if is_orig(r)]
    if no_sub:
        rs = [r for r in rs if not r["sub"]]
    return rs


def clusters(rows_b, rows_i, gap=3):
    """회사별로 B·I 원공시를 날짜순으로 놓고, 묶음 첫날에서 gap 일 안이면 같은 사건으로 본다."""
    per = defaultdict(list)
    for r in rows_b:
        per[r["cc"]].append((od(r["dt"]), "B", r))
    for r in rows_i:
        per[r["cc"]].append((od(r["dt"]), "I", r))
    out = []
    for cc, lst in per.items():
        lst.sort(key=lambda x: (x[0], x[1]))
        cur = None
        for o, ty, r in lst:
            if cur is None or o - cur["o0"] > gap:
                cur = {"cc": cc, "o0": o, "dt": r["dt"], "tys": set(), "n": 0, "mkt": r["mkt"], "auto_all": True}
                out.append(cur)
            cur["tys"].add(ty)
            cur["n"] += 1
            if ty == "B" or not r["auto"]:
                cur["auto_all"] = False
    return out


def main():
    g = A.load_rules(RULES)
    cl = A.classify(g)
    res = {"note": "제목 색인만 · 수익률 없음 · 접수일 기준 달력일 차이"}

    O = {k: [r for r in v if is_orig(r)] for k, v in cl.items()}        # 원공시(첨부추가 포함)
    C = {k: A.clean_orig(v) for k, v in cl.items()}                     # 깨끗한 원공시(자회사 줄·코넥스 뺌)
    L = {k: [r for r in v if r["mkt"] in ("Y", "K")] for k, v in C.items()}  # 그때 시장이 유가·코스닥으로 확인된 것

    # ---------- 0. 기본 수 ----------
    base = {}
    for k in ["acq_i", "disp_i", "acq_b", "disp_b", "acq_i_mjr", "disp_i_mjr"]:
        rs = cl.get(k, [])
        base[k] = {
            "rows": len(rs), "orig": len(O[k]), "orig_own": sum(1 for r in O[k] if not r["sub"]), "orig_sub": sum(1 for r in O[k] if r["sub"]),
            "clean": len(C[k]), "clean_listed_YK": len(L[k]), "clean_mkt_unknown": sum(1 for r in C[k] if r["mkt"] == "?"),
            "clean_auto": sum(1 for r in C[k] if r["auto"]), "clean_mandatory": sum(1 for r in C[k] if not r["auto"]),
            "clean_later_amended_rm": sum(1 for r in C[k] if "정" in (r["rm"] or "")),
            "corps_all_rows": len({r["cc"] for r in rs}), "corps_orig": len({r["cc"] for r in O[k]}),
            "yearly_clean_mandatory": yr([r for r in C[k] if not r["auto"]]),
            "yearly_clean_auto": yr([r for r in C[k] if r["auto"]]),
            "mkt_clean": dict(Counter(r["mkt"] for r in C[k])),
        }
    res["base"] = base

    # ---------- 1. B ↔ I 이중 집계 ----------
    dbl = {}
    pairs = {"acq": ("acq_b", ["acq_i", "acq_i_mjr"]), "disp": ("disp_b", ["disp_i", "disp_i_mjr"])}
    for name, (kb, kis) in pairs.items():
        Bc = L[kb]                                             # B 깨끗한 원공시(유가·코스닥)
        I_all_orig = [r for k in kis for r in O[k]]            # I 원공시 전부(자회사 줄·자율 포함)
        I_own = [r for k in kis for r in L[k]]                 # I 깨끗한 원공시(유가·코스닥)
        I_anyrow = [r for k in kis for r in cl.get(k, [])]     # 정정까지
        ix_Io, ix_Iown, ix_Iany, ix_B = idx(I_all_orig), idx(I_own), idx(I_anyrow), idx(Bc)
        d = {"n_B_clean_listed": len(Bc), "n_I_clean_listed": len(I_own)}
        for w in WINS:
            d["B_with_I_own_orig_w%d" % w] = hit(Bc, ix_Iown, -w, w)
            d["B_with_I_any_orig_w%d" % w] = hit(Bc, ix_Io, -w, w)
            d["B_with_I_any_row_w%d" % w] = hit(Bc, ix_Iany, -w, w)
            d["I_with_B_orig_w%d" % w] = hit(I_own, ix_B, -w, w)
        # 날짜 차이 분포(I − B · ±7일 안 가장 가까운 것)
        dd = Counter()
        for r in Bc:
            x = near(ix_Iown, r["cc"], od(r["dt"]), -7, 7)
            if x is not None:
                dd[x] += 1
        d["delta_I_minus_B_within7"] = {str(k): dd[k] for k in sorted(dd)}
        # 연도별(±3일)
        m3 = [r for r in Bc if near(ix_Iown, r["cc"], od(r["dt"]), -3, 3) is not None]
        d["yearly_B"] = yr(Bc)
        d["yearly_B_with_I_w3"] = yr(m3)
        # 겹친 I 쪽의 자율공시 비중
        ixB3 = ix_B
        mi = [r for r in I_own if near(ixB3, r["cc"], od(r["dt"]), -3, 3) is not None]
        d["I_matched_w3_auto"] = sum(1 for r in mi if r["auto"])
        d["I_matched_w3_n"] = len(mi)
        # 그때 시장별 겹침(±3일)
        for mk in ("Y", "K"):
            bb = [r for r in Bc if r["mkt"] == mk]
            d["B_%s_n" % mk] = len(bb)
            d["B_%s_with_I_w3" % mk] = hit(bb, ix_Iown, -3, 3)
        # 우연 겹침 가늠: I 날짜를 180일 밀어서 같은 셈
        ix_shift = {cc: [x + 180 for x in lst] for cc, lst in ix_Iown.items()}
        d["placebo_shift180_w3"] = hit(Bc, ix_shift, -3, 3)
        dbl[name] = d
    # 방향이 반대인 것끼리(우연·맞교환 가늠)
    dbl["cross_acqB_dispI_w3"] = hit(L["acq_b"], idx(L["disp_i"]), -3, 3)
    dbl["cross_dispB_acqI_w3"] = hit(L["disp_b"], idx(L["acq_i"]), -3, 3)
    dbl["same_corp_acq_and_disp_B_w3"] = hit(L["acq_b"], idx(L["disp_b"]), -3, 3)
    res["double_BI"] = dbl

    # ---------- 2. 합쳐서 한 건으로(3일 묶음) ----------
    uni = {}
    for name, (kb, kis) in pairs.items():
        Bc = L[kb]
        Ic = [r for k in kis for r in L[k]]
        cs = clusters(Bc, Ic, 3)
        comp = Counter("+".join(sorted(c["tys"])) for c in cs)
        ycount = Counter(c["dt"][:4] for c in cs)
        per_corp = Counter(c["cc"] for c in cs)
        vals = sorted(per_corp.values(), reverse=True)
        # 같은 방향 앞 사건과의 간격
        gaps = Counter()
        by_cc = defaultdict(list)
        for c in cs:
            by_cc[c["cc"]].append(c["o0"])
        for cc, lst in by_cc.items():
            lst.sort()
            for a, b in zip(lst, lst[1:]):
                gaps["<=30" if b - a <= 30 else ("<=90" if b - a <= 90 else ">90")] += 1
        cs_mand = [c for c in cs if not c["auto_all"]]
        uni[name] = {
            "raw_sum_B_plus_I": len(Bc) + len(Ic), "events_dedup_3d": len(cs), "composition": dict(comp),
            "yearly": {y: ycount.get(y, 0) for y in YEARS}, "corps": len(per_corp),
            "top10_corp_share": round(sum(vals[:10]) / len(cs), 3),
            "corps_1": sum(1 for v in vals if v == 1), "corps_2_4": sum(1 for v in vals if 2 <= v <= 4),
            "corps_5_9": sum(1 for v in vals if 5 <= v <= 9), "corps_10p": sum(1 for v in vals if v >= 10),
            "events_from_corps_10p": sum(v for v in vals if v >= 10),
            "gap_to_prev_same_dir": dict(gaps),
            "events_dedup_excl_auto_only": len(cs_mand),
            "yearly_excl_auto_only": yr([{"dt": c["dt"]} for c in cs_mand]),
            "mkt": dict(Counter(c["mkt"] for c in cs)),
            "share_2026": round(ycount.get("2026", 0) / len(cs), 3),
        }
        uni[name + "_clusters"] = cs
    res["union"] = {k: v for k, v in uni.items() if not k.endswith("_clusters")}

    # ---------- 3. 동시 발생 ----------
    ev = {n: [{"cc": c["cc"], "dt": c["dt"]} for c in uni[n + "_clusters"]] for n in ("acq", "disp")}
    ev["acq_b"] = L["acq_b"]; ev["acq_i"] = L["acq_i"]; ev["disp_b"] = L["disp_b"]; ev["disp_i"] = L["disp_i"]
    # 3-1 이미 캔 다섯 축
    gk = A.load_rules(KNOWN)
    ck = A.classify(gk)
    co = {}
    for kk, rows in ck.items():
        rows = [r for r in rows if is_orig(r) and not r["sub"]]
        ixk = idx(rows)
        co[kk] = {"n_other_orig_own": len(rows)}
        for en, er in ev.items():
            co[kk][en + "_same_day"] = hit(er, ixk, 0, 0)
            co[kk][en + "_w3"] = hit(er, ixk, -3, 3)
    res["cooccur_known5"] = co
    # 3-2 희석·지배권·구조개편·정지
    others = {
        "paid_in(유상증자결정)": r"^유상증자결정",
        "cb(전환사채권발행결정)": r"^전환사채권?발행결[정의]",
        "bw(신주인수권부사채권발행결정)": r"^신주인수권부사채권?발행결정",
        "eb(교환사채권발행결정)": r"^교환사채권?발행결정",
        "ctrl_deal(최대주주변경수반 주식양수도계약체결)": r"^최대주주변경을수반하는주식양수도계약체결",
        "ctrl_change(최대주주변경)": r"^최대주주변경$",
        "merger(회사합병결정)": r"^회사합병결정",
        "split(회사분할결정)": r"^회사분할(합병)?결정",
        "biz_transfer(영업양수·양도결정)": r"^영업양[수도]결정",
        "halt_start(주권매매거래정지 시작)": r"^주권매매거래정지($|\()",
        "halt_backdoor(우회상장 확인 정지)": r"^주권매매거래정지\(우회상장",
        "tang(유형자산 양수·양도·취득·처분)": r"^유형자산(취득|처분|양수|양도)결정",
        "sbond(주권관련사채권 취득·처분)": r"^주권관련사채권(의취득|의처분|양수|양도)결정",
    }
    co2 = {}
    for nm, pat in others.items():
        rows = body_rows(pat)
        ixo = idx(rows)
        co2[nm] = {"n_other_orig_own": len(rows)}
        for en, er in ev.items():
            co2[nm][en + "_same_day"] = hit(er, ixo, 0, 0)
            co2[nm][en + "_w3"] = hit(er, ixo, -3, 3)
            if nm.startswith("halt"):
                co2[nm][en + "_after_0_3"] = hit(er, ixo, 0, 3)
    for en, er in ev.items():
        co2.setdefault("_n_events", {})[en] = len(er)
    res["cooccur_other"] = co2
    # 3-3 희석(유상증자·CB·BW·EB) 가운데 하나라도 ±3일
    dil = body_rows(r"^(유상증자결정|전환사채권?발행결[정의]|신주인수권부사채권?발행결정|교환사채권?발행결정)")
    ixd = idx(dil)
    res["cooccur_any_dilution"] = {en: {"n": len(er), "same_day": hit(er, ixd, 0, 0), "w3": hit(er, ixd, -3, 3), "w30": hit(er, ixd, -30, 30)} for en, er in ev.items()}

    # ---------- 4. 철회 ----------
    wd = {}
    for name, ck_, src in (("acq", "cancel_acq", ("acq_b", "acq_i", "acq_i_mjr")), ("disp", "cancel_disp", ("disp_b", "disp_i", "disp_i_mjr"))):
        can = [r for r in C.get(ck_, []) if r["mkt"] in ("Y", "K")]
        ix_src = idx([r for k in src for r in O[k]])
        wd[name] = {"cancel_clean_listed": len(can), "events_dedup": res["union"][name]["events_dedup_3d"],
                    "ratio": round(len(can) / res["union"][name]["events_dedup_3d"], 4),
                    "cancel_with_prior_decision_730d": hit(can, ix_src, -730, 0),
                    "cancel_with_prior_decision_365d": hit(can, ix_src, -365, 0),
                    "yearly": yr(can)}
    res["withdraw"] = wd

    # ---------- 5. 자회사 줄이 같은 날 남의 본줄과 겹칠 수 있는 크기(연결은 못 함 — 날짜만) ----------
    sub_rows = [r for r in O["acq_i"] if r["sub"]]
    # 지주사 줄이 상장 자회사의 본줄과 같은 일인지: 같은 날 · 다른 회사 · 접수번호가 바로 붙은(차이 3 이하) 본줄이 있는가(이름 연결은 못 함)
    own_by_day = defaultdict(list)
    for k in ("acq_i", "acq_i_mjr"):
        for r in O[k]:
            if not r["sub"]:
                own_by_day[r["dt"]].append((int(r["rno"]), r["cc"]))
    adj = sum(1 for r in sub_rows if any(cc != r["cc"] and abs(n - int(r["rno"])) <= 3 for n, cc in own_by_day.get(r["dt"], [])))
    res["sub_mirror_adjacent_rno"] = {"sub_orig": len(sub_rows), "with_other_corp_own_line_adjacent": adj}
    res["sub_line"] = {"acq_i_sub_orig": len(sub_rows), "corps": len({r["cc"] for r in sub_rows}),
                       "top10_corp_share": round(sum(sorted(Counter(r["cc"] for r in sub_rows).values(), reverse=True)[:10]) / max(1, len(sub_rows)), 3),
                       "yearly": yr(sub_rows),
                       "disp_i_sub_orig": sum(1 for r in O["disp_i"] if r["sub"])}

    # ---------- 6. 비교: 유형자산 B 양수 ↔ I 취득 ----------
    tb = [r for r in body_rows(r"^유형자산양수결정$", tys=("B",)) if r["mkt"] in ("Y", "K")]
    ti = [r for r in body_rows(r"^유형자산취득결정", tys=("I",)) if r["mkt"] in ("Y", "K")]
    tdb = [r for r in body_rows(r"^유형자산양도결정$", tys=("B",)) if r["mkt"] in ("Y", "K")]
    tdi = [r for r in body_rows(r"^유형자산처분결정", tys=("I",)) if r["mkt"] in ("Y", "K")]
    res["tangible_compare"] = {"B_acq": len(tb), "I_acq": len(ti), "B_acq_with_I_w3": hit(tb, idx(ti), -3, 3),
                               "B_disp": len(tdb), "I_disp": len(tdi), "B_disp_with_I_w3": hit(tdb, idx(tdi), -3, 3)}

    # ---------- 7. 공정위 소관(B · rm=공) ----------
    ftc = cl.get("x_ftc_acq", []) + cl.get("x_ftc_disp", [])
    has_i = set(r[0] for r in A.con().execute("SELECT DISTINCT cc FROM t WHERE ty='I'"))
    res["ftc_noise"] = {"rows": len(ftc), "rm": dict(Counter(r["rm"] for r in ftc)), "cls_now": dict(Counter(r["cls"] for r in ftc)),
                        "corps": len({r["cc"] for r in ftc}), "corps_with_any_I_filing": len({r["cc"] for r in ftc if r["cc"] in has_i}),
                        "rows_of_corps_with_I": sum(1 for r in ftc if r["cc"] in has_i)}
    core_b = cl.get("acq_b", []) + cl.get("disp_b", [])
    res["core_B_rm"] = dict(Counter(r["rm"] for r in core_b))

    # ---------- 8. 운영 classify() 가 이 제목을 잡는가 ----------
    EVENT_PATTERNS = [("유무상증자", "paid_bonus_mix"), ("유상증자", "paid_in"), ("무상증자", "bonus"), ("전환사채", "cb"), ("신주인수권부사채", "bw"),
                      ("교환사채", "eb"), ("감자", "reduction"), ("주식소각", "retire"), (r"자기주식.{0,6}취득", "buyback"),
                      (r"자기주식.{0,6}처분", "buyback_sell"), (r"주식\s*분할", "split"), (r"주식\s*병합", "merge")]   # dart_events.py 에서 옮겨 적음(읽기만)

    def op_classify(nm):
        for pat, typ in EVENT_PATTERNS:
            if re.search(pat, nm or ""):
                return typ
        return None
    opc = {}
    for k, rows in cl.items():
        c = Counter((op_classify(r["nm"]), r["ty"]) for r in rows)
        hitc = {"%s/%s" % (a, b): n for (a, b), n in c.items() if a}
        if hitc:
            opc[k] = hitc
    res["ops_classify_hits"] = opc
    res["ops_classify_hits_core_B"] = sum(1 for r in core_b if op_classify(r["nm"]))

    # ---------- 9. 원문 호출량 셈 ----------
    def cnt(keys, f=lambda r: True):
        return sum(1 for k in keys for r in cl.get(k, []) if f(r))
    I_keys, B_keys = ["acq_i", "disp_i", "acq_i_mjr", "disp_i_mjr"], ["acq_b", "disp_b"]
    calls = {
        "I_clean_orig": sum(len(C[k]) for k in I_keys), "I_orig_all(자회사 줄·코넥스 포함)": cnt(I_keys, is_orig), "I_all_rows(정정 포함)": cnt(I_keys),
        "I_clean_mandatory": sum(1 for k in I_keys for r in C[k] if not r["auto"]),
        "B_clean_orig": sum(len(C[k]) for k in B_keys), "B_orig_all": cnt(B_keys, is_orig), "B_all_rows(정정 포함)": cnt(B_keys),
        "B_corps_acq_all_rows": len({r["cc"] for r in cl.get("acq_b", [])}), "B_corps_disp_all_rows": len({r["cc"] for r in cl.get("disp_b", [])}),
        "B_clean_later_amended_rm": sum(1 for k in B_keys for r in C[k] if "정" in (r["rm"] or "")),
        "cancel_orig": cnt(["cancel_acq", "cancel_disp"], is_orig),
    }
    calls["plan_min(깨끗한 원공시 I+B)"] = calls["I_clean_orig"] + calls["B_clean_orig"]
    calls["plan_std(원공시 전부 I+B + 철회)"] = calls["I_orig_all(자회사 줄·코넥스 포함)"] + calls["B_orig_all"] + calls["cancel_orig"]
    calls["plan_max(정정까지 전부)"] = calls["I_all_rows(정정 포함)"] + calls["B_all_rows(정정 포함)"] + cnt(["cancel_acq", "cancel_disp"])
    calls["plan_api_B(회사당 1회 × 양수·양도)"] = calls["B_corps_acq_all_rows"] + calls["B_corps_disp_all_rows"]
    res["calls"] = calls

    # ---------- 10. 표준 서식 밖 긴 꼬리(가늠) ----------
    pat_free = re.compile(r"(지분|주식|경영권)[^()]{0,15}(매각|인수|양수도|양수|양도|취득)")
    pat_head = re.compile(r"^(투자판단관련주요경영사항|기타(주요)?경영사항|수시공시의무관련사항)")
    pat_no = re.compile(r"최대주주|자기주식|가처분|소송|매수선택권|매수청구|타법인|담보|공개매수|보호예수|조회공시|풍문")
    fr = [b for b in A.bodies() if b[1] == "I" and pat_head.search(b[2]) and pat_free.search(b[2]) and not pat_no.search(b[2])]
    res["free_form_tail"] = {"bodies": len(fr), "rows": sum(b[3] for b in fr), "examples": [b[2] for b in fr[:12]]}

    # ---------- 11. 눈 대조용: I 로 낸 양수·양도 원공시 전부 ----------
    eye = []
    for k in ("acq_i_mjr", "disp_i_mjr"):
        for r in sorted(O[k], key=lambda x: x["rno"]):
            eye.append("%s %s %s %s sub=%d %s | %s" % (k, r["rno"], r["dt"], r["mkt"], r["sub"], r["name"], r["nm"].strip()))
    res["eye_i_mjr_orig"] = eye

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    # 화면에는 줄여서
    show = {k: v for k, v in res.items() if k not in ("eye_i_mjr_orig",)}
    print(json.dumps(show, ensure_ascii=False, indent=1))
    print("\n".join(eye))


if __name__ == "__main__":
    main()
