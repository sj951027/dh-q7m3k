# -*- coding: utf-8 -*-
"""x_g07_bio_ip.py — g07(임상/품목허가/특허/기술이전) 추가 집계 (2026-12-28)

색인 사본(atlas_cache.db)만 읽는다 · 바깥 호출 0 · 시세 DB 를 열지 않는다 · 수익률 계산 없음.
실행(research/kr_events_20261227 에서): python -X utf8 atlas/x_g07_bio_ip.py
결과: atlas/out_x_g07_bio_ip.json + 화면 요약.

재는 것
  A. 제목 관행이 바뀐 시점 — 서식(틀)별 연도 분포(원공시)
  B. 제목만으로는 안 보이는 곳 — 괄호 없는 '투자판단관련주요경영사항'·'기타경영사항' 원공시 수(전체 · 바이오 사건을 낸 회사만)
  C. 상위 회사 쏠림(깨끗한 원공시 기준 상위 5개사)
  D. 같은 회사·같은 날 겹침 — 이미 캔 다섯 축(rules_g00_known) · K41 8종 제목 · 앞뒤 60일 희석 공시(유상증자·CB·BW·EB 결정)
  E. 거래정지 — 같은 회사가 사건일~3일 안에 '주권매매거래정지' 공시를 낸 비율
  F. 날짜 연결 — 임상 신청→승인 · 허가 신청→승인 · 기술이전 체결→해지(같은 회사 · 물질 코드가 제목에 있으면 코드도 맞춤)
  G. 표준 서식 '임상시험계획승인신청등결정'의 꼬리 방향(승인/반려/안 적힘)
  H. 운영 dart_events.classify() 낱말이 이 축 제목에 걸리는가(낱말 목록만 옮겨 적어 센다 — 운영 모듈은 import 하지 않는다)
  I. 지주사 줄 이중 집계 — 자회사 줄과 날짜·꼬리 글이 같은 다른 회사의 본체 줄
"""
import json, os, re, sys, datetime as dt
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import atlas_lib as A

G = A.load_rules(os.path.join(HERE, "rules_g07_bio_ip.json"))
CL = A.classify(G)
ROLE = {st["key"]: st["role"] for st in G["subtypes"]}
CORE = [st["key"] for st in G["subtypes"] if st["role"] == "core"]
YEARS = A.YEARS
OUT = {}


def d8(s):
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def orig(rs):
    return [r for r in rs if r["hk"] in ("orig", "attach_add")]


def rows_by_body(pattern, tys=("I",), exclude=None):
    pat = re.compile(pattern)
    exc = re.compile(exclude) if exclude else None
    bids = [b[0] for b in A.bodies() if b[1] in tys and pat.search(b[2]) and not (exc and exc.search(b[2]))]
    return A.fetch(bids)


def yr_line(rs):
    c = Counter(r["dt"][:4] for r in rs)
    return {y: c.get(y, 0) for y in YEARS}


# ── A. 서식별 연도 분포(원공시 · 자회사 줄·코넥스 포함) ──
FORMS = [
    ("특허: 유가 서식 '특허권취득'(괄호 글 없음)", r"^특허권취득$"),
    ("특허: '특허권취득(자율공시)(발명 이름)'", r"^특허권취득\("),
    ("특허: '기타경영사항(특허권취득)'(코스닥 · 괄호 글 없음)", r"^기타경영사항\(특허권취득\)$"),
    ("특허: '기타경영사항(특허권취득)(자율공시)(발명 이름)'", r"^기타경영사항\(특허권취득\)\("),
    ("특허: '투자판단관련주요경영사항(…특허권취득)'", r"^투자판단관련주요경영사항(\(자회사의주요경영사항\))?\(특허권?취득\)"),
    ("특허: '기타(주요)경영사항(자율공시)(…특허…)' 자유 글", r"^기타(주요)?경영사항\(자율공시\)\(.*특허"),
    ("임상: 표준 서식 6종(임상시험계획승인신청·등결정·변경승인신청·변경승인·자진취하등·임상시험결과)", r"^투자판단관련주요경영사항(\(자회사의주요경영사항\))?\(임상시험(계획승인신청|계획승인신청등결정|계획변경승인신청|계획변경승인|계획자진취하등|결과)\)"),
    ("임상: 코넥스 서식 '임상시험단계진입종료'", r"^임상시험단계진입종료"),
]
form_tab = {}
all_bodies = A.bodies()
for label, p in FORMS:
    rs = orig(rows_by_body(p))
    form_tab[label] = {"n_orig": len(rs), "yearly": yr_line(rs)}
# 임상 자유 글 = 임상 계열 subtype 원공시에서 표준 6종·코넥스 서식을 뺀 것
clin_keys = [k for k in CL if k.startswith("clin_")]
std_pat = re.compile(FORMS[6][1]); knx_pat = re.compile(FORMS[7][1])
free = [r for k in clin_keys for r in orig(CL[k]) if not std_pat.search(r["body"]) and not knx_pat.search(r["body"])]
form_tab["임상: 자유 글(투자판단·기타경영사항 괄호 안)"] = {"n_orig": len(free), "yearly": yr_line(free)}
OUT["A_forms"] = form_tab

# ── B. 괄호 없는 틀(제목만으로는 내용 모름) ──
bio_keys = [k for k in CL if k.startswith(("clin_", "pa_", "lic_", "reg_", "codev"))]
bio_corps = {r["cc"] for k in bio_keys for r in CL[k]}
blind = {}
for name, p in [("투자판단관련주요경영사항", r"^투자판단관련주요경영사항$"), ("기타경영사항", r"^기타경영사항$"), ("기타주요경영사항", r"^기타주요경영사항$")]:
    rs = orig(rows_by_body(p))
    rb = [r for r in rs if r["cc"] in bio_corps]
    blind[name] = {"n_orig": len(rs), "yearly": yr_line(rs), "n_orig_bio_corps": len(rb), "yearly_bio_corps": yr_line(rb), "corps": len({r["cc"] for r in rs})}
# 틀 전체에서 괄호 글이 있는 비율(연도별)
wrap_all = orig(rows_by_body(r"^(투자판단관련주요경영사항|기타경영사항|기타주요경영사항)"))
tot = Counter(r["dt"][:4] for r in wrap_all)
plain = Counter(r["dt"][:4] for r in wrap_all if "(" not in r["body"])
blind["괄호 글 없는 비율(세 틀 합 · 원공시)"] = {y: (round(plain[y] / tot[y], 3) if tot[y] else None) for y in YEARS}
blind["세 틀 합 원공시"] = {y: tot.get(y, 0) for y in YEARS}
blind["bio_corps_n"] = len(bio_corps)
OUT["B_blind"] = blind

# ── C. 상위 회사 쏠림 ──
top = {}
for k in CORE:
    cl = A.clean_orig(CL.get(k, []))
    c = Counter((r["cc"]) for r in cl)
    nm = {r["cc"]: r["name"] for r in cl}
    top[k] = {"n_clean": len(cl), "top5": [(nm[cc], n) for cc, n in c.most_common(5)], "top5_share": round(sum(n for _, n in c.most_common(5)) / len(cl), 3) if cl else None,
              "corps_with_1": sum(1 for v in c.values() if v == 1), "corps": len(c),
              "mkt": dict(Counter(r["mkt"] for r in cl))}
OUT["C_top"] = top

# ── D. 겹침 ──
G0 = A.load_rules(os.path.join(HERE, "rules_g00_known.json"))
CL0 = A.classify(G0)
known_days = {k: {(r["cc"], r["dt"]) for r in orig(rs)} for k, rs in CL0.items()}
K41_PAT = {"paid_in": r"^유상증자결정", "cb": r"^전환사채권?발행결", "bonus": r"^무상증자결정", "reduction": r"^감자결정",
           "bb_direct": r"^자기주식취득결정", "bb_sell": r"^자기주식처분결정", "bb_trust_new": r"^자기주식취득신탁계약체결결정", "bb_trust_end": r"^자기주식취득신탁계약해지결정"}
k41_days = {k: {(r["cc"], r["dt"]) for r in orig(rows_by_body(p, tys=("B",)))} for k, p in K41_PAT.items()}
dil_rows = orig(rows_by_body(r"^(유상증자결정|유무상증자결정|전환사채권?발행결|신주인수권부사채권?발행결|교환사채권?발행결)", tys=("B",)))
dil_by_corp = defaultdict(list)
for r in dil_rows:
    dil_by_corp[r["cc"]].append(d8(r["dt"]))
halt_rows = orig(rows_by_body(r"^주권매매거래정지", exclude=r"^주권매매거래정지해제"))
halt_by_corp = defaultdict(list)
for r in halt_rows:
    halt_by_corp[r["cc"]].append((d8(r["dt"]), r["body"]))


def near(lst, d, lo, hi):
    return any(lo <= (x - d).days <= hi for x in lst)


ov = {}
for k in CORE + ["(core 합)", "(임상·허가·기술이전 core)"]:
    if k == "(core 합)":
        cl = A.clean_orig([r for kk in CORE for r in CL.get(kk, [])])
    elif k.startswith("(임상"):
        cl = A.clean_orig([r for kk in CORE if kk != "patent" for r in CL.get(kk, [])])
    else:
        cl = A.clean_orig(CL.get(k, []))
    days = {(r["cc"], r["dt"]) for r in cl}
    o = {"event_days": len(days)}
    o["same_day_known5"] = {kk: len(days & v) for kk, v in known_days.items() if len(days & v)}
    o["same_day_known5_any"] = len({x for v in known_days.values() for x in (days & v)})
    o["same_day_k41"] = {kk: len(days & v) for kk, v in k41_days.items() if len(days & v)}
    o["same_day_k41_any"] = len({x for v in k41_days.values() for x in (days & v)})
    o["dilution_before_60d"] = sum(1 for cc, d in days if near(dil_by_corp.get(cc, []), d8(d), -60, -1))
    o["dilution_same_day"] = sum(1 for cc, d in days if near(dil_by_corp.get(cc, []), d8(d), 0, 0))
    o["dilution_after_60d"] = sum(1 for cc, d in days if near(dil_by_corp.get(cc, []), d8(d), 1, 60))
    # E. 거래정지(같은 날~3일 뒤 · 달력일)
    hh = [(cc, d) for cc, d in days if near([x for x, _ in halt_by_corp.get(cc, [])], d8(d), 0, 3)]
    o["halt_0_3d"] = len(hh)
    o["halt_before_10d"] = sum(1 for cc, d in days if near([x for x, _ in halt_by_corp.get(cc, [])], d8(d), -10, -1))
    ov[k] = o
OUT["D_E_overlap_halt"] = ov
halt_reason = Counter()
for k in CORE:
    for r in A.clean_orig(CL.get(k, [])):
        for x, b in halt_by_corp.get(r["cc"], []):
            if 0 <= (x - d8(r["dt"])).days <= 3:
                halt_reason[(k, b[:40])] += 1
OUT["E_halt_reason_top"] = [("%s | %s" % kb, n) for kb, n in halt_reason.most_common(25)]

# ── F. 날짜 연결 ──
TOK = re.compile(r"[A-Za-z]{2,}[-‐]?\d{2,}[A-Za-z0-9]*|[A-Za-z]{1,3}\d{3,}")


def toks(body):
    return {re.sub(r"[-‐]", "", t).upper() for t in TOK.findall(body)} - {"COVID19", "SARSCOV2", "CORONA19"}


def link(src_keys, dst_keys, max_days):
    src = A.clean_orig([r for k in src_keys for r in CL.get(k, [])])
    dst = defaultdict(list)
    for k in dst_keys:
        for r in orig(CL.get(k, [])):
            dst[r["cc"]].append((d8(r["dt"]), toks(r["body"])))
    n_corp = n_tok = n_src_tok = 0
    gaps = []
    for r in src:
        d0, t0 = d8(r["dt"]), toks(r["body"])
        if t0:
            n_src_tok += 1
        cand = [(x, t) for x, t in dst.get(r["cc"], []) if 0 < (x - d0).days <= max_days]
        if cand:
            n_corp += 1
        ct = [(x - d0).days for x, t in cand if t0 and (t0 & t)]
        if ct:
            n_tok += 1
            gaps.append(min(ct))
    gaps.sort()
    return {"n_src": len(src), "n_src_with_code": n_src_tok, "linked_same_corp": n_corp, "linked_corp_and_code": n_tok,
            "gap_days_median_code": gaps[len(gaps) // 2] if gaps else None, "gap_days_p25_p75": [gaps[len(gaps) // 4], gaps[3 * len(gaps) // 4]] if gaps else None,
            "window_days": max_days}


OUT["F_links"] = {
    "임상 신청→승인(365일)": link(["clin_apply"], ["clin_approve"], 365),
    "임상 신청→반려·취하(365일)": link(["clin_apply"], ["clin_reject", "clin_stop"], 365),
    "임상 승인→결과(1500일)": link(["clin_approve"], ["clin_result"], 1500),
    "임상 승인→중단·취하(1500일)": link(["clin_approve"], ["clin_stop"], 1500),
    "허가 신청→승인(900일)": link(["pa_apply"], ["pa_approve"], 900),
    "허가 신청→반려·취하(900일)": link(["pa_apply"], ["pa_neg"], 900),
    "기술이전 체결→해지·반환(4000일)": link(["lic_out"], ["lic_end"], 4000),
    "기술이전 체결→마일스톤 수령(4000일)": link(["lic_out"], ["lic_money"], 4000),
}

# ── G. 표준 서식 '승인신청등결정' 꼬리 ──
gg = Counter()
for r in orig(CL.get("clin_approve", []) + CL.get("clin_reject", []) + CL.get("clin_stop", []) + CL.get("clin_change", [])):
    m = re.match(r"^투자판단관련주요경영사항(?:\(자회사의주요경영사항\))?\(임상시험계획승인신청등결정\)(.*)$", r["body"])
    if not m:
        continue
    tail = m.group(1)
    if not tail:
        gg["꼬리 없음"] += 1
    elif re.search(r"반려|불승인|거절|보류", tail):
        gg["반려·보류"] += 1
    elif re.search(r"승인|숭인|허가|통과", tail):
        gg["승인"] += 1
    else:
        gg["꼬리에 방향 낱말 없음"] += 1
OUT["G_std_decision_tail"] = dict(gg)

# ── H. 운영 classify() 낱말(dart_events.py EVENT_PATTERNS 를 글자만 옮김 · 2026-12-28 읽음) ──
OPS = [("유무상증자", "paid_bonus_mix"), ("유상증자", "paid_in"), ("무상증자", "bonus"), ("전환사채", "cb"), ("신주인수권부사채", "bw"), ("교환사채", "eb"), ("감자", "reduction"),
       ("주식소각", "retire"), ("자기주식.{0,6}취득", "buyback"), ("자기주식.{0,6}처분", "buyback_sell"), (r"주식\s*분할", "split"), (r"주식\s*병합", "merge")]
hit = Counter(); ex = []
tyc = Counter()
for k in CORE:
    for r in CL.get(k, []):
        tyc[r["ty"]] += 1
        for p, t in OPS:
            if re.search(p, r["nm"] or ""):
                hit[t] += 1
                if len(ex) < 8:
                    ex.append((k, r["dt"], r["name"], r["nm"][:80]))
                break
OUT["H_ops_classify"] = {"core_rows_by_ty": dict(tyc), "hits_by_type": dict(hit), "examples": ex,
                         "note": "운영 수집기는 pblntf_ty=B(주요사항보고)만 받는다 → 종류 I 인 이 축은 낱말이 걸려도 운영 표에 없다"}

# ── I. 지주사 줄 이중 집계 ──
def tail_of(body):
    b = body.replace("(자회사의주요경영사항)", "").replace("(종속회사의주요경영사항)", "")
    return b


dup = {}
for k in CORE:
    rs = orig(CL.get(k, []))
    own = defaultdict(set)
    for r in rs:
        if not r["sub"]:
            own[(r["dt"], tail_of(r["body"]))].add(r["cc"])
    subs = [r for r in rs if r["sub"]]
    m = sum(1 for r in subs if own.get((r["dt"], tail_of(r["body"])), set()) - {r["cc"]})
    dup[k] = {"sub_lines": len(subs), "sub_lines_with_same_day_same_text_own_line_elsewhere": m}
OUT["I_holdco_dup"] = dup

# ── J. 같은 회사·같은 날 여러 건(깨끗한 원공시) · subtype 끼리 같은 날 ──
multi = {}
for k in CORE:
    cl = A.clean_orig(CL.get(k, []))
    c = Counter((r["cc"], r["dt"]) for r in cl)
    multi[k] = {"n_clean": len(cl), "event_days": len(c), "days_with_2plus": sum(1 for v in c.values() if v > 1), "max_same_day": max(c.values()) if c else 0}
pair = Counter()
day_sub = defaultdict(set)
for k in CORE:
    for r in A.clean_orig(CL.get(k, [])):
        day_sub[(r["cc"], r["dt"])].add(k)
for s in day_sub.values():
    if len(s) > 1:
        pair[" + ".join(sorted(s))] += 1
OUT["J_multi"] = {"per_subtype": multi, "cross_subtype_same_day": pair.most_common(12)}

# ── K. 묶음별 합(깨끗한 원공시 · 연도별) ──
def pack(keys):
    cl = A.clean_orig([r for k in keys for r in CL.get(k, [])])
    return {"n_clean": len(cl), "corps": len({r["cc"] for r in cl}), "event_days": len({(r["cc"], r["dt"]) for r in cl}), "yearly": yr_line(cl),
            "mkt": dict(Counter(r["mkt"] for r in cl))}


OUT["K_packs"] = {
    "임상 core(신청·승인·결과·중단·반려)": pack(["clin_apply", "clin_approve", "clin_result", "clin_stop", "clin_reject"]),
    "허가 core(신청·승인·반려취하)": pack(["pa_apply", "pa_approve", "pa_neg"]),
    "기술이전 core(체결·해지)": pack(["lic_out", "lic_end"]),
    "특허 취득": pack(["patent"]),
    "임상·허가·기술이전 core 합(특허 뺌)": pack([k for k in CORE if k != "patent"]),
    "나쁜 쪽(임상 중단·반려 + 허가 반려·취하 + 기술이전 해지)": pack(["clin_stop", "clin_reject", "pa_neg", "lic_end"]),
    "좋은 쪽 '결정'(임상 승인 + 허가 승인 + 기술이전 체결)": pack(["clin_approve", "pa_approve", "lic_out"]),
}

with open(os.path.join(HERE, "out_x_g07_bio_ip.json"), "w", encoding="utf-8") as f:
    json.dump(OUT, f, ensure_ascii=False, indent=1)

# 화면 요약
def yl(d):
    return " ".join("%s:%s" % (y[2:], d[y]) for y in YEARS)


print("# A. 서식별 연도 분포(원공시)")
for k, v in OUT["A_forms"].items():
    print("  %5d  %s\n         %s" % (v["n_orig"], k, yl(v["yearly"])))
print("# B. 괄호 없는 틀")
for k in ("투자판단관련주요경영사항", "기타경영사항", "기타주요경영사항"):
    v = blind[k]
    print("  %s 원공시 %d(회사 %d) — %s\n     그중 바이오 사건 낸 회사 %d — %s" % (k, v["n_orig"], v["corps"], yl(v["yearly"]), v["n_orig_bio_corps"], yl(v["yearly_bio_corps"])))
print("  괄호 글 없는 비율: " + yl(blind["괄호 글 없는 비율(세 틀 합 · 원공시)"]))
print("  세 틀 합 원공시:  " + yl(blind["세 틀 합 원공시"]) + "  · 바이오 사건 회사 수 %d" % blind["bio_corps_n"])
print("# C. 상위 회사")
for k, v in top.items():
    print("  %-13s 깨끗 %4d · 회사 %3d(한 건뿐 %3d) · 상위5 %.3f %s · 시장 %s" % (k, v["n_clean"], v["corps"], v["corps_with_1"], v["top5_share"] or 0, v["top5"], v["mkt"]))
print("# D·E. 겹침·거래정지")
for k, v in ov.items():
    print("  %-13s 사건일 %4d · 다섯 축 같은 날 %d %s · K41 8종 같은 날 %d %s · 희석 앞60 %d/같은날 %d/뒤60 %d · 정지 0~3일 %d · 앞10일 %d" % (
        k, v["event_days"], v["same_day_known5_any"], v["same_day_known5"], v["same_day_k41_any"], v["same_day_k41"],
        v["dilution_before_60d"], v["dilution_same_day"], v["dilution_after_60d"], v["halt_0_3d"], v["halt_before_10d"]))
print("  정지 사유 상위:", OUT["E_halt_reason_top"][:12])
print("# F. 날짜 연결")
for k, v in OUT["F_links"].items():
    print("  %s: 출발 %d(코드 있는 것 %d) · 같은 회사 뒤따름 %d · 회사+코드 %d · 간격 중앙 %s일 %s" % (
        k, v["n_src"], v["n_src_with_code"], v["linked_same_corp"], v["linked_corp_and_code"], v["gap_days_median_code"], v["gap_days_p25_p75"]))
print("# G.", OUT["G_std_decision_tail"])
print("# H.", OUT["H_ops_classify"]["core_rows_by_ty"], OUT["H_ops_classify"]["hits_by_type"], OUT["H_ops_classify"]["examples"][:4])
print("# I.", dup)
print("# J.", multi, "\n   ", OUT["J_multi"]["cross_subtype_same_day"])
print("# K.")
for k, v in OUT["K_packs"].items():
    print("  %s: 깨끗 %d · 회사 %d · (회사,날) %d · 시장 %s\n     %s" % (k, v["n_clean"], v["corps"], v["event_days"], v["mkt"], yl(v["yearly"])))
