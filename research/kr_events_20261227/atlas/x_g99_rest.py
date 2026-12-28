# -*- coding: utf-8 -*-
"""x_g99_rest.py — g99_rest(나머지 전부) 추가 집계 (2026-12-28)

지키는 것: DART 등 바깥 호출 0건 · 시세 DB 를 열지 않는다 · 색인 사본(atlas_cache.db)과 색인 DB(kr_events_pilot.db · 제출인 이름 flr_nm 만)를
읽기 전용(mode=ro)으로 연다 · 수익률 계산 없음. 결과: atlas/out_x_g99_rest.json + 화면.

실행(이 폴더의 부모 = kr_events_20261227 에서):  python -X utf8 atlas/x_g99_rest.py
"""
import datetime as dt
import json
import os
import re
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import atlas_lib as A  # noqa: E402

RULES = os.path.join(HERE, "rules_g99_rest.json")
KNOWN = os.path.join(HERE, "rules_g00_known.json")
OUT = os.path.join(HERE, "out_x_g99_rest.json")
TOTAL_EXPECT = 909317

# 운영 dart_events.py 의 EVENT_PATTERNS 를 글자 그대로 옮긴 것(운영 코드를 import 하지 않으려고 — .env 로더가 딸려 온다).
OPS_PATTERNS = [
    ("유무상증자", "paid_bonus_mix"), ("유상증자", "paid_in"), ("무상증자", "bonus"), ("전환사채", "cb"),
    ("신주인수권부사채", "bw"), ("교환사채", "eb"), ("감자", "reduction"), ("주식소각", "retire"),
    (r"자기주식.{0,6}취득", "buyback"), (r"자기주식.{0,6}처분", "buyback_sell"), (r"주식\s*분할", "split"), (r"주식\s*병합", "merge"),
]



import re as _re_mask
_INST = _re_mask.compile(r"자산운용|파트너스|은행|지부|조합|연금|공단|금융|증권|투자|주식회사|㈜|컴퍼니|홀딩스|캐피탈|보험|펀드|유한|엘엘씨|LLC|Ltd|Inc|노동")


def mask_filers(lst):
    """제출인 이름 목록에서 기관으로 보이는 이름만 남긴다(공개 저장소 — 개인 이름을 파일·화면에 남기지 않는다 · 2026-12-28)."""
    keep, n_other, k_other = [], 0, 0
    for name, n in lst:
        if _INST.search(name or ""):
            keep.append([name, n])
        else:
            n_other += n; k_other += 1
    if k_other:
        keep.append(["(그 밖 %d곳 — 이름 가림)" % k_other, n_other])
    return keep


def ops_classify(nm):
    for pat, typ in OPS_PATTERNS:
        if re.search(pat, nm or ""):
            return typ
    return None


def d(s):
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def is_clean(r):
    return r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] != "N"


def main():
    g = A.load_rules(RULES)
    gk = A.load_rules(KNOWN)
    body_of, fam_of, known_of = {}, {}, {}
    for bid, ty, body, n, corps, y0, y1 in A.bodies():
        body_of[bid] = body
        fam_of[bid] = A.match_body(g, ty, body)
        known_of[bid] = A.match_body(gk, ty, body)
    role = {st["key"]: st["role"] for st in g["subtypes"]}
    order = [st["key"] for st in g["subtypes"]]

    rows = []
    cur = A.con().execute("SELECT rno, ty, cc, nm, dt, hk, sub, auto, mkt, bid, name FROM t")
    for rno, ty, cc, nm, dts, hk, sub, auto, mkt, bid, name in cur:
        rows.append({"rno": rno, "ty": ty, "cc": cc, "nm": nm, "dt": dts, "hk": hk, "sub": sub, "auto": auto, "mkt": mkt,
                     "bid": bid, "name": name, "fam": fam_of[bid], "body": body_of[bid]})
    out = {"n_rows": len(rows)}
    assert len(rows) == TOTAL_EXPECT, len(rows)

    # ── A. 덮은 범위
    by_fam = defaultdict(list)
    for r in rows:
        by_fam[r["fam"]].append(r)
    n_res = len(by_fam.get(None, []))
    cov = {}
    for k in order:
        rs = by_fam.get(k, [])
        cl = [r for r in rs if is_clean(r)]
        cov[k] = {"role": role[k], "n_all": len(rs), "n_clean": len(cl), "corps_clean": len({r["cc"] for r in cl}),
                  "share_all": round(len(rs) / len(rows), 4)}
    n_mine = sum(v["n_all"] for k, v in cov.items() if role[k] == "related")
    n_x = sum(v["n_all"] for k, v in cov.items() if role[k] == "noise")
    out["coverage"] = {"residual_rows": n_res, "residual_share": round(n_res / len(rows), 5), "rows_my_families": n_mine,
                       "rows_other_groups_marked": n_x, "n_my_families": sum(1 for k in order if role[k] == "related"),
                       "n_other_marks": sum(1 for k in order if role[k] == "noise"), "by_family": cov,
                       "by_ty_mine": dict(Counter(r["ty"] for r in rows if r["fam"] and role[r["fam"]] == "related")),
                       "by_ty_other": dict(Counter(r["ty"] for r in rows if r["fam"] and role[r["fam"]] == "noise"))}

    # ── C. 달(월) 쏠림 — 달력성 공시인지
    season = {}
    for k in order:
        cl = [r for r in by_fam.get(k, []) if is_clean(r)]
        if not cl:
            continue
        m = Counter(r["dt"][4:6] for r in cl)
        top = m.most_common(1)[0]
        season[k] = {"share_feb_mar": round((m.get("02", 0) + m.get("03", 0)) / len(cl), 3), "top_month": top[0],
                     "top_month_share": round(top[1] / len(cl), 3), "share_dec_mar": round(sum(m.get(x, 0) for x in ("12", "01", "02", "03")) / len(cl), 3)}
    out["season"] = season

    # ── D. 같은 회사·같은 날: 이미 캔 다섯 축 / K41 8종(B 원공시) 과의 겹침
    known_days = defaultdict(set)
    k41_days = set()
    K41_TYPES = {"paid_in", "cb", "bonus", "reduction", "buyback", "buyback_sell"}
    for r in rows:
        kk = known_of[r["bid"]]
        if kk and is_clean(r) and kk in ("trust_new", "retire", "supply_new", "cb_issue", "capex"):
            known_days[kk].add((r["cc"], r["dt"]))
        if r["ty"] == "B" and not r["nm"].lstrip().startswith("["):
            if ops_classify(r["nm"]) in K41_TYPES:
                k41_days.add((r["cc"], r["dt"]))
    all_known = set().union(*known_days.values())
    overlap = {}
    for k in order:
        if role[k] != "related":
            continue
        days = {(r["cc"], r["dt"]) for r in by_fam.get(k, []) if is_clean(r)}
        if not days:
            continue
        per = {kk: len(days & v) for kk, v in known_days.items()}
        overlap[k] = {"event_days": len(days), "with_known5": len(days & all_known), "share_known5": round(len(days & all_known) / len(days), 3),
                      "by_axis": per, "with_k41_8": len(days & k41_days), "share_k41_8": round(len(days & k41_days) / len(days), 3)}
    out["overlap_same_day"] = overlap

    # ── E. 운영 classify() 가 이미 잡는가 (운영 표는 B 종류·유/코·2023-06~ 만 쌓는다)
    ops = {}
    for k in order:
        if role[k] != "related":
            continue
        rs = by_fam.get(k, [])
        hit = [r for r in rs if ops_classify(r["nm"])]
        hit_b = [r for r in hit if r["ty"] == "B"]
        hit_b_win = [r for r in hit_b if r["dt"] >= "20230601" and r["mkt"] in ("Y", "K", "?")]
        if hit:
            ops[k] = {"n_all": len(rs), "title_hit_any_ty": len(hit), "title_hit_B": len(hit_b), "in_ops_table_est": len(hit_b_win),
                      "types_B": dict(Counter(ops_classify(r["nm"]) for r in hit_b)),
                      "types_I_not_collected": dict(Counter(ops_classify(r["nm"]) for r in hit if r["ty"] == "I"))}
    out["ops_classify_overlap"] = ops

    # ── F. B↔I 이중 줄(같은 회사·같은 날 B 와 I 가 같이)
    dbl = {}
    for k in ("rights_issue", "cap_reduction", "bond_issue_other", "asset_deal", "credit"):
        rs = [r for r in by_fam.get(k, []) if r["hk"] in ("orig", "attach_add")]
        b_days = {(r["cc"], r["dt"]) for r in rs if r["ty"] == "B"}
        i_rows = [r for r in rs if r["ty"] == "I"]
        dbl[k] = {"orig_B": sum(1 for r in rs if r["ty"] == "B"), "orig_I": len(i_rows), "I_sub_line": sum(1 for r in i_rows if r["sub"]),
                  "I_same_day_as_B": sum(1 for r in i_rows if (r["cc"], r["dt"]) in b_days)}
    out["b_i_double"] = dbl

    def per_corp(rs):
        m = defaultdict(list)
        for r in rs:
            m[r["cc"]].append(r)
        for v in m.values():
            v.sort(key=lambda x: (x["dt"], x["rno"]))
        return m

    # ── G1. 조회공시(현저한 시황변동): 요구 → 답변
    iq = [r for r in by_fam.get("inquiry_price", []) if is_clean(r)]
    req = [r for r in iq if "답변" not in r["body"]]
    ans = [r for r in iq if "답변" in r["body"]]
    ans_c = per_corp(ans)
    matched = 0
    lag = Counter()
    for r in req:
        best = None
        for a in ans_c.get(r["cc"], []):
            gap = (d(a["dt"]) - d(r["dt"])).days
            if 0 <= gap <= 4:
                best = gap
                break
        if best is not None:
            matched += 1
            lag[best] += 1

    def ans_kind(b):
        if "미확정" in b:
            return "미확정"
        if "중요정보없음" in b:
            return "중요정보없음"
        if "중요공시대상없음" in b:
            return "중요공시대상없음"
        return "기타"
    out["inquiry_price"] = {"req_clean": len(req), "ans_clean": len(ans), "req_matched_0_4d": matched, "lag_days": dict(sorted(lag.items())),
                            "ans_kind": dict(Counter(ans_kind(r["body"]) for r in ans)),
                            "req_tag_2016_2019": {"주가급등": sum(1 for r in req if "급등" in r["body"]), "주가급락": sum(1 for r in req if "급락" in r["body"]),
                                                  "꼬리표없음": sum(1 for r in req if "급등" not in r["body"] and "급락" not in r["body"])},
                            "req_yearly": dict(sorted(Counter(r["dt"][:4] for r in req).items())),
                            "req_mkt": dict(Counter(r["mkt"] for r in req))}

    # ── G2. 풍문·보도: 종류 · 재공시 사슬
    ru = [r for r in by_fam.get("rumor", []) if is_clean(r)]

    def ru_kind(b):
        if b.startswith("조회공시요구") and "답변" not in b:
            return "거래소 요구"
        if "답변" in b:
            return "요구에 대한 답변(" + ("미확정" if "미확정" in b else "부인" if "부인" in b else "확정" if "확정" in b else "기타") + ")"
        if b.startswith("풍문또는보도에대한해명"):
            return "자진 해명(" + ("미확정" if "미확정" in b else "확정" if "확정" in b else "꼬리표 없음·기타") + ")"
        return "기타"
    rk = Counter(ru_kind(r["body"]) for r in ru)
    # 사슬: 같은 회사의 풍문 공시가 앞 것과 200일 안이면 같은 사슬(미확정 재공시는 1~6개월 뒤가 보통 — 여기서는 어림)
    chains, in_chain_first = 0, 0
    chain_len = Counter()
    for cc, v in per_corp(ru).items():
        last, ln = None, 0
        for r in v:
            if last is None or (d(r["dt"]) - last).days > 200:
                if ln:
                    chain_len[min(ln, 6)] += 1
                chains += 1
                ln = 1
            else:
                ln += 1
            last = d(r["dt"])
        if ln:
            chain_len[min(ln, 6)] += 1
    top_corp = Counter(r["name"] for r in ru).most_common(8)
    out["rumor"] = {"clean": len(ru), "corps": len({r["cc"] for r in ru}), "kinds": dict(rk), "chains_200d": chains,
                    "chain_len_dist(6=6이상)": dict(sorted(chain_len.items())), "yearly_chain_starts_note": "사슬 첫 공시 = 새 풍문 사건의 어림",
                    "mkt": dict(Counter(r["mkt"] for r in ru)), "top_corps": top_corp,
                    "tagged_bodies(괄호에 내용이 적힌 요구)": sum(1 for r in ru if r["body"].startswith("조회공시요구(풍문또는보도)(") or r["body"].startswith("조회공시요구(") and not r["body"].startswith("조회공시요구(풍문또는보도)"))}

    # ── G3. 생산중단 등
    op = [r for r in by_fam.get("ops_shock", []) if is_clean(r)]

    def op_kind(b):
        for k in ("생산중단", "생산재개", "거래처와의거래중단", "영업정지", "중대재해", "재해발생", "수거파기"):
            if k in b:
                return k
        return "기타"
    opk = defaultdict(list)
    for r in op:
        opk[op_kind(r["body"])].append(r)
    stop_c, res_c = per_corp(opk["생산중단"]), per_corp(opk["생산재개"])
    stop_then_resume = 0
    for cc, v in stop_c.items():
        for r in v:
            if any(0 <= (d(x["dt"]) - d(r["dt"])).days <= 365 for x in res_c.get(cc, [])):
                stop_then_resume += 1
    out["ops_shock"] = {"clean": len(op), "kinds": {k: {"n": len(v), "corps": len({r["cc"] for r in v}), "ty": dict(Counter(r["ty"] for r in v)),
                                                        "yearly": dict(sorted(Counter(r["dt"][:4] for r in v).items()))} for k, v in opk.items()},
                        "stop_followed_by_resume_365d": stop_then_resume}

    # ── G4. 배당 결정
    dv = [r for r in by_fam.get("div_decision", []) if is_clean(r)]

    def dv_kind(b):
        if b.startswith("주식배당"):
            return "주식배당"
        if "분기" in b or "중간" in b:
            return "분기·중간(제목에 적힌 것만)"
        return "현금·현물배당(종류는 제목에 없다)"
    cy = Counter((r["cc"], r["dt"][:4]) for r in dv if not r["body"].startswith("주식배당"))
    years_per_corp = Counter(cc for cc, y in cy)
    out["div_decision"] = {"clean": len(dv), "corps": len({r["cc"] for r in dv}), "kinds": dict(Counter(dv_kind(r["body"]) for r in dv)),
                           "month": dict(sorted(Counter(r["dt"][4:6] for r in dv).items())),
                           "corp_years": len(cy), "corp_years_with_2plus": sum(1 for v in cy.values() if v >= 2),
                           "corps_with_5plus_years": sum(1 for v in years_per_corp.values() if v >= 5),
                           "corps_with_10plus_years": sum(1 for v in years_per_corp.values() if v >= 10),
                           "mkt": dict(Counter(r["mkt"] for r in dv)),
                           "month_by_year_dec_mar_share": {y: round(sum(1 for r in dv if r["dt"][:4] == y and r["dt"][4:6] in ("12", "01", "02", "03")) /
                                                                    max(1, sum(1 for r in dv if r["dt"][:4] == y)), 3) for y in A.YEARS}}

    # ── G5. 지분공시(D): 제출인 이름으로 가르기 — 색인 DB 의 flr_nm
    src = A.ro(A.DB)
    flr = {rno: (f or "") for rno, f in src.execute("SELECT rcept_no, flr_nm FROM filing_index WHERE pblntf_ty='D'")}
    src.close()
    sq = A.squash

    def same_party(r):
        a, b = sq(flr.get(r["rno"], "")), sq(r["name"])
        a2, b2 = re.sub(r"\(주\)|주식회사|㈜", "", a), re.sub(r"\(주\)|주식회사|㈜", "", b)
        return bool(a2) and (a2 == b2 or a2 in b2 or b2 in a2)
    px = [r for r in by_fam.get("d_proxy", []) if r["hk"] in ("orig", "attach_add")]
    px_ref = [r for r in px if r["body"].startswith("의결권대리행사권유참고서류")]
    px_other = [r for r in px_ref if not same_party(r)]
    out["d_proxy"] = {"orig": len(px), "ref_docs": len(px_ref), "filer_is_company": len(px_ref) - len(px_other), "filer_not_company": len(px_other),
                      "filer_not_company_corps": len({r["cc"] for r in px_other}),
                      "filer_not_company_yearly": dict(sorted(Counter(r["dt"][:4] for r in px_other).items())),
                      "filer_not_company_corp_years": len({(r["cc"], r["dt"][:4]) for r in px_other}),
                      "opinion_docs": sum(1 for r in px if "의견표명" in r["body"]),
                      "month_feb_mar_share_company": round(sum(1 for r in px_ref if same_party(r) and r["dt"][4:6] in ("02", "03")) / max(1, len(px_ref) - len(px_other)), 3),
                      "sample_other_filers": mask_filers(Counter(flr.get(r["rno"], "") for r in px_other).most_common(12))}

    td = [r for r in by_fam.get("d_tender", []) if r["ty"] == "D" and r["hk"] in ("orig", "attach_add")]
    td_new = [r for r in td if r["body"] == "공개매수신고서"]
    td_res = [r for r in td if r["body"] == "공개매수결과보고서"]
    res_c = per_corp(td_res)
    linked = sum(1 for r in td_new if any(0 <= (d(x["dt"]) - d(r["dt"])).days <= 120 for x in res_c.get(r["cc"], [])))
    out["d_tender"] = {"orig_D": len(td), "new_filings": len(td_new), "new_corps": len({r["cc"] for r in td_new}),
                       "new_yearly": dict(sorted(Counter(r["dt"][:4] for r in td_new).items())),
                       "new_filer_is_target_itself": sum(1 for r in td_new if same_party(r)),
                       "new_mkt": dict(Counter(r["mkt"] for r in td_new)), "result_reports": len(td_res), "new_linked_to_result_120d": linked,
                       "new_amend_rows": sum(1 for r in by_fam.get("d_tender", []) if r["body"] == "공개매수신고서" and r["hk"] == "amend")}

    tp = [r for r in by_fam.get("d_tradeplan", []) if r["hk"] in ("orig", "attach_add")]
    tp_new = [r for r in tp if "철회" not in r["body"]]
    out["d_tradeplan"] = {"orig": len(tp), "plan": len(tp_new), "withdraw": len(tp) - len(tp_new), "plan_corps": len({r["cc"] for r in tp_new}),
                          "first_date": min(r["dt"] for r in tp), "plan_half_yearly": dict(sorted(Counter(r["dt"][:4] + ("H1" if r["dt"][4:6] <= "06" else "H2") for r in tp_new).items())),
                          "plan_mkt": dict(Counter(r["mkt"] for r in tp_new)), "plan_event_days": len({(r["cc"], r["dt"]) for r in tp_new}),
                          "plan_filer_is_company_itself": sum(1 for r in tp_new if same_party(r))}

    p5 = [r for r in by_fam.get("d_5pct", []) if r["hk"] in ("orig", "attach_add")]
    f5 = Counter(flr.get(r["rno"], "") for r in p5)
    out["d_5pct"] = {"orig": len(p5), "kinds": dict(Counter(("일반" if "(일반)" in r["body"] else "약식" if "(약식)" in r["body"] else "기타") for r in p5)),
                     "yearly": dict(sorted(Counter(r["dt"][:4] for r in p5).items())), "distinct_filers": len(f5), "top_filers": mask_filers(f5.most_common(10)),
                     "top10_filer_share": round(sum(n for _, n in f5.most_common(10)) / len(p5), 3),
                     "event_days": len({(r["cc"], r["dt"]) for r in p5})}
    ins = [r for r in by_fam.get("d_insider", []) if r["hk"] in ("orig", "attach_add")]
    out["d_insider"] = {"orig": len(ins), "yearly": dict(sorted(Counter(r["dt"][:4] for r in ins).items())), "event_days": len({(r["cc"], r["dt"]) for r in ins})}

    mh = [r for r in by_fam.get("maj_holder_report", []) if r["hk"] in ("orig", "attach_add")]
    out["maj_holder_report"] = {"orig": len(mh), "mkt": dict(Counter(r["mkt"] for r in mh)), "corps": len({r["cc"] for r in mh}),
                                "yearly": dict(sorted(Counter(r["dt"][:4] for r in mh).items())),
                                "top10_corp_share": round(sum(n for _, n in Counter(r["cc"] for r in mh).most_common(10)) / len(mh), 3)}

    # ── G6. 손익구조 30% 변동
    ss = [r for r in by_fam.get("sales_swing", []) if is_clean(r)]
    earn_days = defaultdict(set)   # 회사 → 잠정실적 공시가 있는 (연도)
    for r in by_fam.get("x_g01_earnings", []):
        if "실적" in r["body"] and "예고" not in r["body"] and r["hk"] in ("orig", "attach_add"):
            earn_days[r["cc"]].add(r["dt"][:4])
    ss_days = {(r["cc"], r["dt"]) for r in ss}
    earn_same_day = {(r["cc"], r["dt"]) for r in by_fam.get("x_g01_earnings", []) if "예고" not in r["body"]}
    div_days = {(r["cc"], r["dt"]) for r in dv}
    ss_cy = Counter((r["cc"], r["dt"][:4]) for r in ss)
    out["sales_swing"] = {"clean": len(ss), "corps": len({r["cc"] for r in ss}), "event_days": len(ss_days),
                          "word": {"변동(이상)": sum(1 for r in ss if "이상변동" in r["body"]), "변경(이상)": sum(1 for r in ss if "이상변경" in r["body"]),
                                   "미만": sum(1 for r in ss if "미만" in r["body"])},
                          "word_by_mkt": {w: dict(Counter(r["mkt"] for r in ss if w in r["body"])) for w in ("이상변동", "이상변경")},
                          "month": dict(sorted(Counter(r["dt"][4:6] for r in ss).items())),
                          "corp_years": len(ss_cy), "corp_years_2plus": sum(1 for v in ss_cy.values() if v >= 2),
                          "corp_years_no_prelim_earnings_that_year": sum(1 for (cc, y) in ss_cy if y not in earn_days.get(cc, set())),
                          "event_days_same_day_prelim_earnings": len(ss_days & earn_same_day),
                          "event_days_same_day_div_decision": len(ss_days & div_days)}
    out["div_decision"]["event_days"] = len(div_days)
    out["div_decision"]["event_days_same_day_sales_swing"] = len(div_days & ss_days)
    out["div_decision"]["event_days_same_day_prelim_earnings"] = len(div_days & earn_same_day)
    shm_days = {(r["cc"], r["dt"]) for r in by_fam.get("shmeet", []) if is_clean(r)}
    out["div_decision"]["event_days_same_day_shmeet"] = len(div_days & shm_days)

    # ── G7. 공정공시(전망 등) · 자금조달 철회 · 감자 · 분할병합 · CB 외 사채
    fo = [r for r in by_fam.get("fair_other", []) if is_clean(r)]

    def fo_kind(b):
        if "전망" in b:
            return "실적 전망"
        if b.startswith("장래사업경영계획"):
            return "장래 사업·경영 계획"
        if b == "수시공시의무관련사항(공정공시)":
            return "수시공시 관련(내용은 제목에 없다)"
        return "수시공시 관련(괄호에 내용)"
    out["fair_other"] = {"clean": len(fo), "kinds": {k: {"n": n} for k, n in Counter(fo_kind(r["body"]) for r in fo).items()},
                         "forecast_corps": len({r["cc"] for r in fo if "전망" in r["body"]}),
                         "forecast_month": dict(sorted(Counter(r["dt"][4:6] for r in fo if "전망" in r["body"]).items())),
                         "forecast_yearly": dict(sorted(Counter(r["dt"][:4] for r in fo if "전망" in r["body"]).items())),
                         "forecast_top10_corp_share": round(sum(n for _, n in Counter(r["cc"] for r in fo if "전망" in r["body"]).most_common(10)) /
                                                            max(1, sum(1 for r in fo if "전망" in r["body"])), 3),
                         "forecast_mkt": dict(Counter(r["mkt"] for r in fo if "전망" in r["body"]))}

    rw = [r for r in by_fam.get("raise_withdraw", []) if is_clean(r)]
    dec_c = per_corp([r for r in rows if r["hk"] in ("orig", "attach_add") and (r["fam"] in ("rights_issue", "bond_issue_other") or known_of[r["bid"]] == "cb_issue")])
    rw_linked = sum(1 for r in rw if any(0 < (d(r["dt"]) - d(x["dt"])).days <= 365 for x in dec_c.get(r["cc"], [])))
    out["raise_withdraw"] = {"clean": len(rw), "corps": len({r["cc"] for r in rw}), "yearly": dict(sorted(Counter(r["dt"][:4] for r in rw).items())),
                             "kind": {"유상증자만": sum(1 for r in rw if "증자" in r["body"] and "사채" not in r["body"]),
                                      "사채만": sum(1 for r in rw if "사채" in r["body"] and "증자" not in r["body"]),
                                      "둘 다": sum(1 for r in rw if "사채" in r["body"] and "증자" in r["body"])},
                             "linked_to_earlier_decision_365d": rw_linked, "mkt": dict(Counter(r["mkt"] for r in rw))}

    cr = [r for r in by_fam.get("cap_reduction", []) if is_clean(r)]
    out["cap_reduction"] = {"clean": len(cr), "decision_B": sum(1 for r in cr if r["ty"] == "B" and r["body"] == "감자결정"),
                            "decision_I": sum(1 for r in cr if r["ty"] == "I" and r["body"].startswith("감자결정")),
                            "done_I": sum(1 for r in cr if r["body"].startswith("감자완료")),
                            "decision_B_yearly": dict(sorted(Counter(r["dt"][:4] for r in cr if r["ty"] == "B" and r["body"] == "감자결정").items())),
                            "decision_B_corps": len({r["cc"] for r in cr if r["ty"] == "B" and r["body"] == "감자결정"}),
                            "decision_B_in_k41_window": sum(1 for r in cr if r["ty"] == "B" and r["body"] == "감자결정" and "20230626" <= r["dt"] <= "20261110")}
    sm = [r for r in by_fam.get("split_merge", []) if is_clean(r)]
    out["split_merge"] = {"clean": len(sm), "split": sum(1 for r in sm if r["body"].startswith("주식분할결정")), "merge": sum(1 for r in sm if r["body"].startswith("주식병합결정")),
                          "ty": dict(Counter(r["ty"] for r in sm)), "merge_yearly": dict(sorted(Counter(r["dt"][:4] for r in sm if r["body"].startswith("주식병합결정")).items())),
                          "split_yearly": dict(sorted(Counter(r["dt"][:4] for r in sm if r["body"].startswith("주식분할결정")).items()))}
    bo = [r for r in by_fam.get("bond_issue_other", []) if is_clean(r)]

    def bo_kind(b):
        for k, lab in (("신주인수권부사채", "BW"), ("교환사채", "EB"), ("조건부자본증권", "조건부자본증권"), ("자본으로인정되는", "영구채(자본 인정 채무증권)"),
                       ("증권예탁증권", "DR"), ("해외증권시장", "해외 상장")):
            if k in b:
                return lab
        return "기타"
    out["bond_issue_other"] = {"clean": len(bo), "kinds": {k: {"n": len(v), "corps": len({r["cc"] for r in v}), "ty": dict(Counter(r["ty"] for r in v))}
                                                           for k, v in ((kk, [r for r in bo if bo_kind(r["body"]) == kk]) for kk in {bo_kind(r["body"]) for r in bo})}}
    ri = [r for r in by_fam.get("rights_issue", []) if is_clean(r)]
    out["rights_issue"] = {"clean": len(ri), "B_decision": sum(1 for r in ri if r["ty"] == "B" and r["body"] == "유상증자결정"),
                           "B_mixed": sum(1 for r in ri if r["ty"] == "B" and r["body"] == "유무상증자결정"),
                           "I_rows": sum(1 for r in ri if r["ty"] == "I"),
                           "title_names_method": sum(1 for r in ri if re.search("제3자배정|주주배정|일반공모", r["body"])),
                           "B_decision_yearly": dict(sorted(Counter(r["dt"][:4] for r in ri if r["ty"] == "B" and r["body"] == "유상증자결정").items())),
                           "B_decision_corps": len({r["cc"] for r in ri if r["ty"] == "B" and r["body"] == "유상증자결정"})}
    so = [r for r in by_fam.get("stock_option", []) if is_clean(r)]
    out["stock_option"] = {"clean": len(so), "corps": len({r["cc"] for r in so}), "mkt": dict(Counter(r["mkt"] for r in so)),
                           "yearly": dict(sorted(Counter(r["dt"][:4] for r in so).items())),
                           "any_grant_title_in_index": sum(1 for r in rows if "주식매수선택권" in r["body"] and "부여" in r["body"])}

    # ── G8. 자유 제목 통 — 제목만으로 내용을 아는 비율
    mm = by_fam.get("misc_mgmt", [])
    bare = [r for r in mm if r["body"] in ("기타경영사항", "투자판단관련주요경영사항", "기타주요경영사항", "주요경영사항")]
    kw = [("계약·수주·공급", "계약|수주|공급|납품|낙찰"), ("국책과제·정부사업", "국책과제|정부|과제선정|사업선정|협약"), ("투자·출자·인수", "투자|출자|인수|지분"),
          ("신사업·제품·개발", "개발|출시|신규사업|사업진출|양산"), ("주주환원·주주가치", "주주환원|주주가치|배당"), ("철회·취소·해제", "철회|취소|해제|해지")]
    par = [r for r in mm if r not in bare] if len(mm) < 50000 else []
    bare_ids = {r["rno"] for r in bare}
    par = [r for r in mm if r["rno"] not in bare_ids]
    kwc = {}
    for lab, pat in kw:
        rx = re.compile(pat)
        kwc[lab] = sum(1 for r in par if rx.search(r["body"]))
    out["misc_mgmt"] = {"rows": len(mm), "bare_title_rows": len(bare), "bare_share": round(len(bare) / len(mm), 3),
                        "bare_by_body": dict(Counter(r["body"] for r in bare)), "bare_auto": sum(1 for r in bare if r["auto"]),
                        "bare_yearly": dict(sorted(Counter(r["dt"][:4] for r in bare).items())),
                        "paren_rows": len(par), "paren_distinct_bodies": len({r["bid"] for r in par}), "paren_keyword_rows(겹쳐 셈)": kwc}

    out["misc_mgmt"]["bare_mkt"] = dict(Counter(r["mkt"] for r in bare))
    out["misc_mgmt"]["paren_mkt"] = dict(Counter(r["mkt"] for r in par))
    # 자유 제목 세 종류(모든 가족에 걸쳐): 머리말 × 그때 시장 × 괄호에 내용이 있는가
    free = defaultdict(Counter)
    for r in rows:
        for pre in ("기타경영사항", "투자판단관련주요경영사항", "기타주요경영사항"):
            if r["body"].startswith(pre):
                free[pre][(r["mkt"], "괄호 있음" if len(r["body"]) > len(pre) else "맨 제목")] += 1
                break
    out["free_title_by_mkt"] = {pre: {"%s·%s" % k: n for k, n in sorted(c.items())} for pre, c in free.items()}
    out["free_title_family_split"] = {pre: dict(Counter(r["fam"] for r in rows if r["body"].startswith(pre)).most_common(12))
                                      for pre in ("기타경영사항", "투자판단관련주요경영사항", "기타주요경영사항")}

    # ── I. 상장사만(그때 시장이 유·코인 것) — B 종류는 비상장 제출인이 섞인다(그때 시장 '?' = 거래소공시가 한 번도 없는 회사)
    listed = {}
    for k in order:
        if role[k] != "related":
            continue
        cl = [r for r in by_fam.get(k, []) if is_clean(r)]
        if cl:
            li = [r for r in cl if r["mkt"] in ("Y", "K")]
            listed[k] = {"clean": len(cl), "clean_listed_YK": len(li), "mkt_unknown": sum(1 for r in cl if r["mkt"] == "?"),
                         "corps_listed": len({r["cc"] for r in li}), "event_days_listed": len({(r["cc"], r["dt"]) for r in li}),
                         "listed_2016_2025": sum(1 for r in li if r["dt"] < "20260101")}
    out["listed_only"] = listed

    def yk_year(rs):
        return dict(sorted(Counter(r["dt"][:4] for r in rs if r["mkt"] in ("Y", "K")).items()))
    out["listed_yearly"] = {
        "rights_issue_B_decision": yk_year([r for r in ri if r["ty"] == "B" and r["body"] == "유상증자결정"]),
        "cap_reduction_B_decision": yk_year([r for r in cr if r["ty"] == "B" and r["body"] == "감자결정"]),
        "bw_issue": yk_year([r for r in bo if bo_kind(r["body"]) == "BW"]),
        "eb_issue": yk_year([r for r in bo if bo_kind(r["body"]) == "EB"]),
        "perp_issue": yk_year([r for r in bo if bo_kind(r["body"]).startswith("영구채")]),
        "biz_halt": yk_year(opk["영업정지"]),
    }

    # ── J. 다른 갈래의 규칙 파일(읽기만 · 이 스크립트를 돌린 때의 판)이 내 가족의 행을 얼마나 가져가는가 — 합칠 때 그쪽이 이긴다
    import glob
    others = {}
    claimed_by = {}       # bid → 가져가는 갈래 이름(먼저 읽힌 것)
    for p in sorted(glob.glob(os.path.join(HERE, "rules_g*.json"))):
        nm_ = os.path.basename(p)[6:-5]
        if nm_.startswith("g99") or nm_.startswith("g00"):
            continue
        try:
            go = A.load_rules(p)
        except Exception as e:  # 다른 세션이 쓰는 중일 수 있다
            others[nm_] = {"error": str(e)[:80]}
            continue
        n_rows_any, per_my = 0, Counter()
        role_o = {st["key"]: st["role"] for st in go["subtypes"]}
        for bid, ty, body, n, corps, y0, y1 in A.bodies():
            ko = A.match_body(go, ty, body)
            if ko:
                n_rows_any += n
                per_my[(fam_of[bid], role_o[ko])] += n
                claimed_by.setdefault(bid, nm_)
        others[nm_] = {"rows_matched_any_role": n_rows_any,
                       "from_my_related_families": {"%s|%s" % (k[0], k[1]): v for k, v in per_my.most_common() if k[0] and role[k[0]] == "related"},
                       "from_my_other_marks": {"%s|%s" % (k[0], k[1]): v for k, v in per_my.most_common() if k[0] and role[k[0]] == "noise"}}
    net = {}
    for k in order:
        rs = by_fam.get(k, [])
        taken = Counter(claimed_by.get(r["bid"]) for r in rs if r["bid"] in claimed_by)
        net[k] = {"role": role[k], "rows": len(rs), "taken_by_others": sum(taken.values()), "net_rows": len(rs) - sum(taken.values()), "taken_by": dict(taken)}
    out["other_groups"] = {"files_read": sorted(others), "by_group": others, "net_by_my_family": net,
                           "rows_claimed_by_any_other_group_or_known": sum(1 for r in rows if r["bid"] in claimed_by or known_of[r["bid"]]),
                           "rows_only_g99_holds": sum(1 for r in rows if r["bid"] not in claimed_by and not known_of[r["bid"]]),
                           "x_mark_rows_not_claimed_by_any_other": {k: v["net_rows"] for k, v in net.items() if role[k] == "noise" and k != "x_g00_known"}}

    # ── H. 가족끼리 같은 회사·같은 날 (후보 가족만 · 깨끗한 원공시)
    cand = ["div_decision", "sales_swing", "fair_other", "rumor", "inquiry_price", "ops_shock", "cap_reduction", "raise_withdraw", "rights_issue",
            "bond_issue_other", "split_merge", "valueup", "stock_option"]
    days_of = {k: {(r["cc"], r["dt"]) for r in by_fam.get(k, []) if is_clean(r)} for k in order}
    pairs = {}
    for k in cand:
        top = sorted(((len(days_of[k] & days_of[j]), j) for j in order if j != k and days_of[j]), reverse=True)[:5]
        pairs[k] = {"event_days": len(days_of[k]), "top_same_day": [[j, n, round(n / max(1, len(days_of[k])), 3)] for n, j in top if n]}
    out["same_day_pairs"] = pairs

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    c = out["coverage"]
    print("행 %d · 남은 행 %d(%.3f%%) · 내 가족 %d개 %d행 · 다른 갈래 표시 %d개 %d행" % (
        out["n_rows"], c["residual_rows"], 100 * c["residual_share"], c["n_my_families"], c["rows_my_families"], c["n_other_marks"], c["rows_other_groups_marked"]))
    for k in ("inquiry_price", "rumor", "ops_shock", "div_decision", "d_proxy", "d_tender", "d_tradeplan", "d_5pct", "maj_holder_report", "sales_swing",
              "fair_other", "raise_withdraw", "cap_reduction", "split_merge", "bond_issue_other", "rights_issue", "stock_option", "misc_mgmt", "b_i_double",
              "free_title_by_mkt", "free_title_family_split", "d_insider", "listed_yearly"):
        print("##", k)
        print(json.dumps(out[k], ensure_ascii=False))
    og = out["other_groups"]
    print("## other_groups — 읽은 파일 %s" % og["files_read"])
    print("  다른 갈래·다섯 축이 가져가는 행 %d · g99 만 쥔 행 %d" % (og["rows_claimed_by_any_other_group_or_known"], og["rows_only_g99_holds"]))
    for k, v in og["net_by_my_family"].items():
        if v["taken_by_others"]:
            print("  %-20s [%s] 행 %6d → 가져감 %6d · 남음 %6d  %s" % (k, v["role"], v["rows"], v["taken_by_others"], v["net_rows"], v["taken_by"]))
    print("## listed_only")
    for k, v in out["listed_only"].items():
        print("  %-20s 깨끗 %6d · 유코 %6d · 시장 모름 %5d · 회사 %5d · (회사,날) %6d · 2016~25 %6d" % (
            k, v["clean"], v["clean_listed_YK"], v["mkt_unknown"], v["corps_listed"], v["event_days_listed"], v["listed_2016_2025"]))
    print("## season")
    for k, v in out["season"].items():
        print("  %-20s 2~3월 %.3f · 12~3월 %.3f · 최다 달 %s(%.3f)" % (k, v["share_feb_mar"], v["share_dec_mar"], v["top_month"], v["top_month_share"]))
    print("## overlap_same_day")
    for k, v in out["overlap_same_day"].items():
        print("  %-20s 사건일 %6d · 다섯 축 %5d(%.3f) %s · K41 8종 %5d(%.3f)" % (k, v["event_days"], v["with_known5"], v["share_known5"], v["by_axis"], v["with_k41_8"], v["share_k41_8"]))
    print("## ops_classify_overlap")
    for k, v in out["ops_classify_overlap"].items():
        print("  %-20s %s" % (k, json.dumps(v, ensure_ascii=False)))
    print("## same_day_pairs")
    for k, v in out["same_day_pairs"].items():
        print("  %-18s %6d  %s" % (k, v["event_days"], v["top_same_day"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
