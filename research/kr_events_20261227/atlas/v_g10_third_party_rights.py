# -*- coding: utf-8 -*-
"""v_g10_third_party_rights.py — g10(제3자배정 유상증자) 독립 검증 (2026-12-28)

atlas_lib 를 import 하지 않는다. 원본 색인 kr_events_pilot.db · filing_index 를 읽기 전용으로 열고
제목 쪼개기·머리표 가르기·그때 시장 붙이기를 여기서 따로 짰다.
DART 호출 0건 · 시세 DB 안 엶 · 수익률 계산 없음.

사용: python -X utf8 atlas/v_g10_third_party_rights.py  (research/kr_events_20261227 폴더에서)
결과: atlas/out_v_g10_third_party_rights.json + 화면(눈 대조 표본)
"""
import bisect, datetime as dt, json, os, random, re, sqlite3, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(os.path.dirname(HERE), "kr_events_pilot.db")
OUT = os.path.join(HERE, "out_v_g10_third_party_rights.json")
YEARS = [str(y) for y in range(2016, 2027)]

# ---- 내 제목 쪼개기(도구와 다른 짜임: 정규식 한 번에 머리표를 떼고, 껍데기는 문자열 비교로 벗긴다)
_WS = re.compile(r"[\s\u00b7\u318d\u30fb\u2027\u2022\u22c5\u2219\uff65]+")
_HEAD = re.compile(r"^((?:\[[^\]]*\])*)(.*)$")
SUB_MARK = ("(자회사의주요경영사항)", "(종속회사의주요경영사항)")


def parse(nm):
    s = _WS.sub("", nm or "")
    m = _HEAD.match(s)
    heads = re.findall(r"\[([^\]]*)\]", m.group(1))
    rest = m.group(2)
    return heads, rest


def head_kind(heads):
    if not heads:
        return "orig"
    if any(h in ("기재정정", "첨부정정") for h in heads):
        return "amend"
    if all(h == "첨부추가" for h in heads):
        return "attach_add"
    return "other"


CORE_FORMS = ("유상증자결정", "주요사항보고서(유상증자결정)")


def d2o(s):
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:])).toordinal()


def main():
    con = sqlite3.connect("file:%s?mode=ro" % DB.replace("\\", "/"), uri=True)
    rows = con.execute("SELECT rcept_no,pblntf_ty,corp_code,corp_name,stock_code,corp_cls,report_nm,rcept_dt,rm FROM filing_index").fetchall()
    con.close()
    res = {"index_rows": len(rows), "by_ty": dict(Counter(r[1] for r in rows))}

    # ---- 그때 시장: 거래소공시(I)의 rm 에 유/코/넥 가운데 꼭 하나가 있을 때만 그 회사의 시간표에 넣는다
    MK = {"유": "Y", "코": "K", "넥": "N"}
    tl = defaultdict(list)      # cc -> [(dt, rno, mkt)]
    i_days = defaultdict(list)  # cc -> [ordinal] (거래소공시 전부 — 상장 확인용)
    for rno, ty, cc, name, sc, cls, nm, d, rm in rows:
        if ty != "I":
            continue
        i_days[cc].append(d2o(d))
        hit = [k for k in MK if k in (rm or "")]
        if len(hit) == 1:
            tl[cc].append((d, rno, MK[hit[0]]))
    for cc in tl:
        tl[cc].sort()
    for cc in i_days:
        i_days[cc].sort()

    def mkt_then(cc, d, rno):
        lst = tl.get(cc)
        if not lst:
            return "?"
        i = bisect.bisect_right(lst, (d, rno, "~"))
        return lst[i - 1][2] if i > 0 else lst[0][2]

    def listed_then(cc, d):  # 조사자 정의를 내 코드로: 앞 400일 안 거래소공시(2016-01~03 은 뒤 120일)
        lst = i_days.get(cc)
        if not lst:
            return False
        o = d2o(d)
        i = bisect.bisect_right(lst, o)
        if i > 0 and o - lst[i - 1] <= 400:
            return True
        return d < "20160401" and i < len(lst) and lst[i] - o <= 120

    # ---- 1. core: 종류 B · (머리표 뗀) 제목이 '유상증자결정' 또는 '주요사항보고서(유상증자결정)' 와 글자까지 같음
    core, loose_b, forms = [], Counter(), Counter()
    for rno, ty, cc, name, sc, cls, nm, d, rm in rows:
        heads, rest = parse(nm)
        if ty == "B" and "유상증자" in rest and rest not in CORE_FORMS:
            loose_b[rest] += 1
        if ty == "B" and rest in CORE_FORMS:
            hk = head_kind(heads)
            forms[rest] += 1
            core.append(dict(rno=rno, cc=cc, name=name or "", sc=(sc or "").strip(), cls=cls or "", nm=nm, dt=d, rm=rm or "",
                             heads="+".join(heads), hk=hk, form=rest, mkt=mkt_then(cc, d, rno)))
    hk = Counter(r["hk"] for r in core)
    orig = [r for r in core if r["hk"] in ("orig", "attach_add")]
    clean = [r for r in orig if r["mkt"] != "N"]
    for r in orig:
        r["listed"] = r["mkt"] in ("Y", "K") and listed_then(r["cc"], r["dt"])
    listed = [r for r in orig if r["listed"]]
    A = {
        "n_all": len(core), "raw_forms": dict(forms), "B_titles_with_유상증자_but_not_core_form": dict(loose_b),
        "n_orig_plain": hk["orig"], "n_attach_add": hk["attach_add"], "n_orig": len(orig), "n_amend": hk["amend"], "n_other_head": hk["other"],
        "heads_dist": dict(Counter(r["heads"] for r in core).most_common(12)),
        "amend_ratio_tool_def(amend/n_orig)": round(hk["amend"] / len(orig), 3),
        "amend_ratio_기재정정only/plain_orig": round(sum(1 for r in core if r["heads"] == "기재정정") / hk["orig"], 3),
        "mkt_then_orig": dict(Counter(r["mkt"] for r in orig)),
        "n_clean(원공시 − 코넥스)": len(clean), "corps_clean": len({r["cc"] for r in clean}),
        "event_days_clean": len({(r["cc"], r["dt"]) for r in clean}),
        "yearly_orig": {y: sum(1 for r in orig if r["dt"][:4] == y) for y in YEARS},
        "yearly_clean": {y: sum(1 for r in clean if r["dt"][:4] == y) for y in YEARS},
        "corps_all_rows": len({r["cc"] for r in core}),
        "orig_rm_공": sum(1 for r in orig if "공" in r["rm"]),
        "orig_form_bare(껍데기 없는 '유상증자결정')": sum(1 for r in orig if r["form"] == "유상증자결정"),
        "orig_form_bare_and_rm공": sum(1 for r in orig if r["form"] == "유상증자결정" and "공" in r["rm"]),
        "orig_form_bare_by_mkt": dict(Counter(r["mkt"] for r in orig if r["form"] == "유상증자결정")),
        "orig_stock_code_empty(지금 값)": sum(1 for r in orig if not r["sc"]),
        "orig_cls_now": dict(Counter(r["cls"] for r in orig)),
        "clean_mkt?_share": round(sum(1 for r in clean if r["mkt"] == "?") / len(clean), 3),
    }
    A["listed_then"] = {
        "rows": len(listed), "by_mkt": dict(Counter(r["mkt"] for r in listed)), "corps": len({r["cc"] for r in listed}),
        "event_days": len({(r["cc"], r["dt"]) for r in listed}),
        "yearly": {y: sum(1 for r in listed if r["dt"][:4] == y) for y in YEARS},
        "mktYK_not_listed": sum(1 for r in orig if r["mkt"] in ("Y", "K") and not r["listed"]),
        "cls_now_E_share": round(sum(1 for r in listed if r["cls"] == "E") / len(listed), 3),
        "stock_code_empty(지금 값)": sum(1 for r in listed if not r["sc"]),
        "K41_window_20230601_20261110_rows": sum(1 for r in listed if "20230601" <= r["dt"] <= "20261110"),
        "K41_window_event_days": len({(r["cc"], r["dt"]) for r in listed if "20230601" <= r["dt"] <= "20261110"}),
        "from_20230601_rows": sum(1 for r in listed if r["dt"] >= "20230601"),
        "before_20230601_rows": sum(1 for r in listed if r["dt"] < "20230601"),
    }
    # 정정: 그때 상장 회사의 정정 행 수(조사자 11,042 대조) — 정정 행에도 같은 '그때 상장' 잣대
    am = [r for r in core if r["hk"] == "amend"]
    A["amend_listed_then"] = sum(1 for r in am if r["mkt"] in ("Y", "K") and listed_then(r["cc"], r["dt"]))
    # 다른 잣대의 상장: 지금 종목코드가 있고 지금 Y/K (운영 dart_events.collect 와 같은 꼴 — 단 '지금' 값이라 그때 상장과 다르다)
    A["alt_listed_now_YK_with_code"] = sum(1 for r in orig if r["sc"] and r["cls"] in ("Y", "K"))
    A["alt_code_nonempty_any_cls"] = sum(1 for r in orig if r["sc"])
    # 같은 회사·같은 날 원공시가 둘 이상
    cd = Counter((r["cc"], r["dt"]) for r in listed)
    A["listed_same_day_multi"] = {"days_with_2plus": sum(1 for v in cd.values() if v > 1), "extra_rows": sum(v - 1 for v in cd.values()), "max_on_one_day": max(cd.values())}
    res["A_core"] = A

    # ---- 2. 눈 대조 표본(seed 7 · 13 각 35행 — 원공시)
    srt = sorted(orig, key=lambda r: r["rno"])
    picks = []
    for seed in (7, 13):
        rnd = random.Random(seed)
        picks += [(seed, r) for r in rnd.sample(srt, 35)]
    print("## 눈 대조 표본 70행(seed 7·13) — 접수번호 · 날짜 · 그때시장 · 상장확인 · 지금cls · 종목코드 · 회사 · 제목 · rm")
    for seed, r in sorted(picks, key=lambda x: (x[0], x[1]["dt"])):
        print("  s%-2d %s %s %s %s %s %-6s %-14s %s  rm=%s" % (seed, r["rno"], r["dt"], r["mkt"], "L" if r["listed"] else "-", r["cls"], r["sc"] or "-", r["name"][:14], r["nm"].strip(), r["rm"]))
    uniq = {r["rno"]: r for _, r in picks}.values()
    res["B_eye_sample"] = {"n": len(picks), "n_unique": len(uniq), "form": dict(Counter(r["form"] for r in uniq)),
                           "mkt": dict(Counter(r["mkt"] for r in uniq)), "listed_then": sum(1 for r in uniq if r["listed"]),
                           "rm_공": sum(1 for r in uniq if "공" in r["rm"]), "title_not_core": sum(1 for r in uniq if parse(r["nm"])[1] not in CORE_FORMS)}

    # ---- 3. 놓친 것: 종류와 무관하게 제목(머리표 뗀 것)에 낱말이 든 모든 꼴을 내 손으로 센다
    words = {"유상증자": re.compile("유상증자"), "유무상증자": re.compile("유무상증자"), "3자배정류": re.compile("3자배|제3자|제삼자|삼자배정|3자인수"),
             "증권발행결과": re.compile("증권발행결과"), "발행결과·청약결과": re.compile("발행결과|청약결과"),
             "발행가액": re.compile("발행가액"), "권리락": re.compile("권리락"), "출자전환·현물출자": re.compile("출자전환|현물출자"),
             "투자계약(M&A·조건부)": re.compile("투자계약"), "추가상장유예": re.compile("추가상장")}
    C = {}
    per_ty_rest = defaultdict(Counter)
    for rno, ty, cc, name, sc, cls, nm, d, rm in rows:
        heads, rest = parse(nm)
        for w, pat in words.items():
            if pat.search(rest):
                per_ty_rest[w][(ty, rest)] += 1
    for w, c in per_ty_rest.items():
        C[w] = {"kinds": len(c), "rows": sum(c.values()), "by_ty": dict(Counter({t: 0 for t in "BID"}) + Counter({t: sum(v for (ty, _), v in c.items() if ty == t) for t in "BID"})),
                "top": [[ty, rest, n] for (ty, rest), n in c.most_common(14)]}
    res["C_word_scan"] = C

    # 거래소공시(I) 의 '유상증자결정…' 자기 줄(자회사 꼬리 없음) — 조사자 '방식이 적힌 자기 결정 줄은 2행' 대조
    own_i = Counter()
    sub_i = 0
    for rno, ty, cc, name, sc, cls, nm, d, rm in rows:
        heads, rest = parse(nm)
        if ty == "I" and (rest.startswith("유상증자결정") or rest.startswith("유무상증자결정")):
            if any(m in rest for m in SUB_MARK):
                sub_i += 1
            else:
                own_i[(rest, head_kind(heads))] += 1
    res["C_I_decision_lines"] = {"sub_rows": sub_i, "own_rows": sum(own_i.values()), "own_forms": [[k[0], k[1], v] for k, v in own_i.most_common(20)]}

    # ---- 4. 납입 완료(증권발행결과 + 3자배정 꼬리) 독립 재계산 · 꼬리 낱말 구성 · 시장
    tp = []
    for rno, ty, cc, name, sc, cls, nm, d, rm in rows:
        heads, rest = parse(nm)
        if ty != "I" or not rest.startswith("증권발행결과"):
            continue
        if re.search("회차|CB|BW|EB|사채", rest):
            continue
        if not re.search("3자배[정저]|제3자|출자전환|현물출자", rest):
            continue
        hit = [k for k in MK if k in (rm or "")]
        m = MK[hit[0]] if len(hit) == 1 else mkt_then(cc, d, rno)
        tp.append(dict(rno=rno, cc=cc, dt=d, rest=rest, hk=head_kind(heads), mkt=m, sub=any(x in rest for x in SUB_MARK)))
    tpo = [r for r in tp if r["hk"] in ("orig", "attach_add")]
    tpc = [r for r in tpo if not r["sub"] and r["mkt"] != "N"]
    res["D_tp_result"] = {
        "rows": len(tp), "orig": len(tpo), "clean": len(tpc), "clean_corps": len({r["cc"] for r in tpc}), "clean_mkt": dict(Counter(r["mkt"] for r in tpc)),
        "clean_yearly": {y: sum(1 for r in tpc if r["dt"][:4] == y) for y in YEARS},
        "clean_without_3자배(출자전환·현물출자만)": sum(1 for r in tpc if not re.search("3자배[정저]|제3자", r["rest"])),
        "clean_with_출자전환or현물출자": sum(1 for r in tpc if re.search("출자전환|현물출자", r["rest"])),
        "clean_top_forms": Counter(r["rest"] for r in tpc).most_common(12),
    }
    # 코스피 결과 제목에 방식 꼬리가 있는가(조사자: 0건)
    y_res = Counter()
    for rno, ty, cc, name, sc, cls, nm, d, rm in rows:
        heads, rest = parse(nm)
        if ty == "I" and "유" in (rm or "") and (rest.startswith("유상증자또는주식관련사채등의발행결과") or rest.startswith("증권발행결과")):
            y_res[rest] += 1
    res["D_kospi_result_titles"] = {"kinds": len(y_res), "rows": sum(y_res.values()), "top": y_res.most_common(8),
                                    "with_method_word": sum(v for k, v in y_res.items() if re.search("3자배|제3자|주주배정|일반공모|주주우선", k))}

    # ---- 5. 운영 classify() 를 색인 제목에 그대로 흉내(코드 import 안 함 — 정규식 목록만 옮겨 적음)
    PAT = [("유무상증자", "paid_bonus_mix"), ("유상증자", "paid_in"), ("무상증자", "bonus"), ("전환사채", "cb"), ("신주인수권부사채", "bw"), ("교환사채", "eb"),
           ("감자", "reduction"), ("주식소각", "retire"), ("자기주식.{0,6}취득", "buyback"), ("자기주식.{0,6}처분", "buyback_sell"), (r"주식\s*분할", "split"), (r"주식\s*병합", "merge")]

    def op_classify(nm):
        for p, t in PAT:
            if re.search(p, nm or ""):
                return t
        return None

    paid = Counter()
    paid_rows = 0
    paid_amend = 0
    for rno, ty, cc, name, sc, cls, nm, d, rm in rows:
        if ty == "B" and op_classify(nm) == "paid_in":
            heads, rest = parse(nm)
            paid[rest] += 1
            paid_rows += 1
            if nm.strip().startswith("["):
                paid_amend += 1
    res["E_operational_classify_on_B"] = {"paid_in_rows_all_B(비상장 포함)": paid_rows, "forms": dict(paid), "starts_with_bracket(정정·첨부)": paid_amend,
                                          "note": "운영 수집은 corp_cls Y/K + 종목코드 있는 행만 · 정정도 paid_in 으로 적재(희석 배지는 '정정' 든 제목 제외 · K41 은 '[' 로 시작하면 제외)"}

    # ---- 6. 조사자 주장 되짚기(내 코드로)
    F = {}
    # 6-1. 껍데기 없는 '유상증자결정'(rm 공 = 공정위 소관 비상장 양식)이 '그때 상장' 4,920 에 섞였나
    F["bare_form_in_listed_then"] = sum(1 for r in listed if r["form"] == "유상증자결정")
    F["bare_form_mktYK_orig"] = sum(1 for r in orig if r["form"] == "유상증자결정" and r["mkt"] in ("Y", "K"))
    F["wrapped_form_orig_by_mkt"] = dict(Counter(r["mkt"] for r in orig if r["form"] != "유상증자결정"))
    # 6-2. 운영 표 생존 편향 어림: 운영 수집은 corp_cls Y/K 로 조회 → 지금 E(상장사 아님)인 회사의 옛 공시는 소급 수집에 안 잡혔을 수 있다
    for lab, lo, hi in (("from_20230601", "20230601", "99999999"), ("K41_window", "20230601", "20261110")):
        sel = [r for r in listed if lo <= r["dt"] <= hi]
        F["listed_%s_by_cls_now" % lab] = dict(Counter(r["cls"] for r in sel))
        F["listed_%s_event_days_cls_now_YK" % lab] = len({(r["cc"], r["dt"]) for r in sel if r["cls"] in ("Y", "K")})
    # 6-3. '그 뒤 상폐 25.3%' 는 행 비중 — 회사 기준
    lc = {}
    for r in listed:
        lc[r["cc"]] = r["cls"]
    F["listed_corps_cls_now"] = dict(Counter(lc.values()))
    F["listed_corps_E_share"] = round(sum(1 for v in lc.values() if v == "E") / len(lc), 3)
    # 6-4. 납입 완료(tp) 차이 찾기 — 조사자 규칙은 '증권발행결과 + 3자배정 + 미발행…'을 무산 쪽으로 먼저 보낸다
    F["tp_rows_matching_withdraw_pattern"] = [[r["rest"], r["hk"], r["mkt"], r["dt"]] for r in tp if re.search("3자배[정저].*(미발행|불발행|철회|무효)", r["rest"])]
    # 6-5. 권리락(유상증자)·발행가액 공시의 시장(자기 rm)
    ex = Counter()
    for rno, ty, cc, name, sc, cls, nm, d, rm in rows:
        heads, rest = parse(nm)
        if ty == "I" and re.match(r"^권리락\((\d우)?유상증자\)$", rest):
            ex["".join(k for k in "유코넥" if k in (rm or "")) or "-"] += 1
    F["exrights_paid_by_rm_market"] = dict(ex)

    # 6-6. 사후 가르기(창 180일 · 다음 결정 전날에서 자름) 되짚기 — 그때 상장 결정 사건일
    def kind_of(rest):
        if re.search(r"^기타(주요)?경영사항", rest) and re.search("3자배[정저]", rest) and re.search("철회|취소|미발행|불발행|미납", rest) \
                and not re.search("공개매각|M&A|결정및기존|납입일정정", rest):
            return "tp"
        if re.search(r"^증권발행결과.*3자배[정저].*(미발행|불발행|철회|무효)", rest):
            return "tp"
        if re.search(r"^기타(주요)?경영사항.*(유상증자|유무상증자).*(철회|취소|해제)", rest) and not re.search("공개매각|M&A|매수보상", rest):
            return "withdraw_other"
        bond = re.search("회차|CB|BW|EB|사채", rest)
        if re.search(r"^증권발행결과.*(3자배[정저]|제3자|출자전환|현물출자)", rest) and not bond:
            return "tp"
        if re.search(r"^증권발행결과.*(주주배정|일반공모|주주우선|구주주)", rest) and not bond:
            return "pub"
        if re.search(r"^증권발행결과.*(회차|CB|BW|EB|사채|제\d+회\))", rest) or \
                re.search(r"^유상증자또는주식관련사채등의(발행|청약)결과.*\(.*(회차|CB|BW|EB|WR|전환사채|신주인수권부사채|교환사채)", rest):
            return None
        if re.search(r"^증권발행결과", rest) or re.search(r"^유상증자또는주식관련사채등의발행결과", rest):
            return "bare"
        if re.search(r"^유상증자또는주식관련사채등의청약결과", rest) or re.search(r"^기타(경영|안내)사항.*유상증자.*청약결과", rest):
            return "pub"
        if re.search(r"^유상증자(최종발행가액확정|1차발행가액결정|신주발행가액).*3자배정", rest):
            return "tp"
        if re.search(r"^유상증자(최종발행가액확정|1차발행가액결정|신주발행가액)", rest):
            return "pub"
        if re.match(r"^권리락\((\d우)?유상증자\)$", rest):
            return "pub"
        return None

    mkr = defaultdict(list)
    last_day = max(r[7] for r in rows)
    for rno, ty, cc, name, sc, cls, nm, d, rm in rows:
        if ty != "I":
            continue
        heads, rest = parse(nm)
        if head_kind(heads) not in ("orig", "attach_add") or any(m in rest for m in SUB_MARK):
            continue
        # 도구는 맨 끝의 (자율공시) 를 떼고 규칙을 건다 — 여기서도 끝 꼬리만 뗀다
        body = re.sub(r"(\(자율공시\))+$", "", rest)
        k = kind_of(body)
        if k:
            mkr[cc].append((d2o(d), k))
    for cc in mkr:
        mkr[cc].sort()
    evd = defaultdict(dict)
    for r in listed:
        evd[r["cc"]].setdefault(d2o(r["dt"]), r["mkt"])
    lasto = d2o(last_day)
    tab = {"K": Counter(), "Y": Counter()}
    lag_tp = []
    for cc, dm in evd.items():
        days = sorted(dm)
        for j, d in enumerate(days):
            if d + 180 > lasto:
                continue
            hi = d + 180
            if j + 1 < len(days):
                hi = min(hi, days[j + 1] - 1)
            lst = mkr.get(cc, [])
            i = bisect.bisect_left(lst, (d, ""))
            kinds, first_tp = set(), None
            while i < len(lst) and lst[i][0] <= hi:
                kinds.add(lst[i][1])
                if lst[i][1] == "tp" and first_tp is None:
                    first_tp = lst[i][0] - d
                i += 1
            c = "both" if {"tp", "pub"} <= kinds else "tp" if "tp" in kinds else "pub" if "pub" in kinds else "bare" if "bare" in kinds else \
                "withdraw_only" if "withdraw_other" in kinds else "none"
            tab[dm[d]][c] += 1
            if c == "tp":
                lag_tp.append(first_tp)
    lag_tp.sort()
    F["expost_split_W180_trunc"] = {"last_index_day": last_day, "K": dict(tab["K"]), "Y": dict(tab["Y"]), "K_n": sum(tab["K"].values()), "Y_n": sum(tab["Y"].values()),
                                    "tp_lag_median": lag_tp[len(lag_tp) // 2] if lag_tp else None, "tp_lag_0day": sum(1 for x in lag_tp if x == 0)}
    # 6-7. 결정일 당일에 같은 회사가 낸 다른 공시(종류 I·B)로 방식이 드러나나 — 당일 3자배정 낱말이 든 제목
    same_day = Counter()
    ev_set = {(cc, d) for cc, dm in evd.items() for d in dm}
    for rno, ty, cc, name, sc, cls, nm, d, rm in rows:
        if (cc, d2o(d)) in ev_set:
            heads, rest = parse(nm)
            if rest in CORE_FORMS:
                continue
            if re.search("3자배|제3자|주주배정|일반공모|주주우선", rest) and not any(m in rest for m in SUB_MARK):
                same_day[rest] += 1
    F["decision_day_other_titles_with_method_word"] = {"rows": sum(same_day.values()), "top": same_day.most_common(8)}
    # 6-8. 같은 회사·같은 날 CB 발행 결정 · 감자 결정(조사자 576 · 103) / 납입 완료가 앞 결정에서 88일 안(조사자 87.5%)
    cb_days, red_days = set(), set()
    for rno, ty, cc, name, sc, cls, nm, d, rm in rows:
        if ty != "B":
            continue
        heads, rest = parse(nm)
        if head_kind(heads) not in ("orig", "attach_add"):
            continue
        inner = rest[len("주요사항보고서("):-1] if rest.startswith("주요사항보고서(") and rest.endswith(")") else rest
        if re.match(r"^전환사채권?발행결[정의]$", inner):
            cb_days.add((cc, d2o(d)))
        elif inner == "감자결정":
            red_days.add((cc, d2o(d)))
    F["same_day_cb_issue_decision"] = len(cb_days & ev_set)
    F["same_day_capital_reduction"] = len(red_days & ev_set)
    F["listed_event_days"] = len(ev_set)
    dec_days = defaultdict(list)
    for r in orig:
        dec_days[r["cc"]].append(d2o(r["dt"]))
    for cc in dec_days:
        dec_days[cc].sort()
    lags = []
    tpk = [r for r in tpc if r["mkt"] == "K" and not re.search("3자배[정저].*(미발행|불발행|철회|무효)", r["rest"])]
    for r in tpk:
        lst = dec_days.get(r["cc"], [])
        i = bisect.bisect_right(lst, d2o(r["dt"]))
        if i > 0:
            lags.append(d2o(r["dt"]) - lst[i - 1])
    F["tp_result_K_clean_minus_withdraw_like"] = len(tpk)
    F["tp_result_with_prior_decision"] = len(lags)
    F["tp_result_within_88d_share(앞 결정 있는 것 기준)"] = round(sum(1 for x in lags if x <= 88) / len(lags), 3)
    F["tp_result_within_88d_share(전체 기준)"] = round(sum(1 for x in lags if x <= 88) / len(tpk), 3)
    res["F_claims"] = F

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print("\n## 6. 주장 되짚기")
    print(json.dumps(F, ensure_ascii=False, indent=1))
    print("\n## 요약")
    print(json.dumps({k: res[k] for k in ("index_rows", "by_ty", "A_core", "B_eye_sample", "C_I_decision_lines", "D_tp_result", "D_kospi_result_titles", "E_operational_classify_on_B")}, ensure_ascii=False, indent=1))
    print("\n## 낱말 훑기")
    for w, v in C.items():
        print("-", w, "꼴", v["kinds"], "행", v["rows"], v["by_ty"])
        for ty, rest, n in v["top"]:
            print("    %s %6d %s" % (ty, n, rest))


if __name__ == "__main__":
    main()
