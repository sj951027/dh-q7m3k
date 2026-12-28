# -*- coding: utf-8 -*-
"""v_g99_rest.py — g99_rest(나머지 전부) 독립 검증 집계 (2026-12-28 · 검증 세션)

지키는 것: DART 등 바깥 호출 0건 · 시세 DB 를 열지 않는다 · 수익률 계산 없음.
원본 색인 kr_events_pilot.db(filing_index)를 읽기 전용으로 열어 **atlas_lib 를 import 하지 않고** 따로 센다
(제목 쪼개기 · 머리표 · 그때 시장 붙이기 · 규칙 적용 모두 여기서 다시 짬). 규칙 파일(JSON)의 정규식만 읽는다.
마지막에 조사자의 out_g99_rest.json 과 맞춰 본다. 도구 사본(atlas_cache.db)은 '어느 행에서 갈리나'를 찾을 때만 읽는다.

실행(kr_events_20261227 에서):  python -X utf8 atlas/v_g99_rest.py [--dump 폴더]
결과: atlas/out_v_g99_rest.json + 화면. --dump 를 주면 가족별 몸통 목록·표본을 그 폴더에 쓴다(눈 대조용).
"""
import argparse
import json
import os
import random
import re
import sqlite3
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DB = os.path.join(ROOT, "kr_events_pilot.db")
CACHE = os.path.join(ROOT, "atlas_cache.db")
RULES = os.path.join(HERE, "rules_g99_rest.json")
OUTJ = os.path.join(HERE, "out_g99_rest.json")
MYOUT = os.path.join(HERE, "out_v_g99_rest.json")
YEARS = [str(y) for y in range(2016, 2027)]

# 가운뎃점류 — 도구가 지우는 다섯(00B7 318D 30FB 2027 2022) + 도구가 안 지우는 변형(검출용으로 따로 센다)
DOTS_TOOL = "\u00b7\u318d\u30fb\u2027\u2022"
DOTS_MORE = "\u2219\u22c5\uff65\u119e\u2024\u25cf\u2981\u30fc\uff0e"
RE_SP = re.compile(r"\s+")
RE_HEAD = re.compile(r"^\[([^\]]*)\]")
RE_TAIL_AUTO = re.compile(r"\(자율공시\)$")
RE_TAIL_SUB = re.compile(r"\((?:자회사의주요경영사항|종속회사의주요경영사항)\)$")
RE_WRAP = re.compile(r"^주요사항보고서\((.*)\)$")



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


def ro(p):
    return sqlite3.connect("file:%s?mode=ro" % p.replace("\\", "/"), uri=True)


def my_split(nm):
    """제목 → (머리표 목록, 몸통, 자회사 줄 0/1, 자율공시 0/1). 도구와 같은 뜻을 다른 코드로."""
    s = RE_SP.sub("", nm or "")
    for ch in DOTS_TOOL:
        s = s.replace(ch, "")
    heads = []
    while True:
        m = RE_HEAD.match(s)
        if not m:
            break
        heads.append(m.group(1))
        s = s[m.end():]
    sub = 1 if ("(자회사의주요경영사항" in s or "(종속회사의주요경영사항" in s) else 0
    auto = 1 if "(자율공시" in s else 0

    def peel(x):
        while True:
            y = RE_TAIL_AUTO.sub("", x)
            y = RE_TAIL_SUB.sub("", y)
            if y == x:
                return x
            x = y
    s = peel(s)
    m = RE_WRAP.match(s)
    if m:
        s = peel(m.group(1))
    return heads, s, sub, auto


def head_kind(heads):
    if not heads:
        return "orig"
    if "기재정정" in heads or "첨부정정" in heads:
        return "amend"
    if set(heads) == {"첨부추가"}:
        return "attach_add"
    return "other"


def load_rules(path):
    with open(path, encoding="utf-8") as f:
        g = json.load(f)
    out = []
    for st in g["subtypes"]:
        out.append(dict(key=st["key"], role=st.get("role", "core"), ty=set(st.get("ty", ["B", "I", "D"])),
                        inc=[re.compile(p) for p in st.get("include", [])], exc=[re.compile(p) for p in st.get("exclude", [])],
                        label=st.get("label", "")))
    return g, out


def assign(rules, ty, body):
    for st in rules:
        if ty not in st["ty"]:
            continue
        ok = False
        for p in st["inc"]:
            if p.search(body):
                ok = True
                break
        if not ok:
            continue
        bad = False
        for p in st["exc"]:
            if p.search(body):
                bad = True
                break
        if not bad:
            return st["key"]
    return None


# 운영 dart_events.py 의 EVENT_PATTERNS — 그 파일을 읽고 글자 그대로 옮김(import 하면 .env 로더가 딸려 와서 안 함)
OPS_PATTERNS = [("유무상증자", "paid_bonus_mix"), ("유상증자", "paid_in"), ("무상증자", "bonus"), ("전환사채", "cb"), ("신주인수권부사채", "bw"),
                ("교환사채", "eb"), ("감자", "reduction"), ("주식소각", "retire"), (r"자기주식.{0,6}취득", "buyback"),
                (r"자기주식.{0,6}처분", "buyback_sell"), (r"주식\s*분할", "split"), (r"주식\s*병합", "merge")]


def ops_classify(nm):
    for pat, typ in OPS_PATTERNS:
        if re.search(pat, nm or ""):
            return typ
    return None


def nrm_name(s):
    s = RE_SP.sub("", s or "")
    return re.sub(r"\(주\)|주식회사|㈜|\(유\)|유한회사", "", s)


def extra(raw, fam_rows, mkt_then, rules, order, role):
    """조사자 노트 §3~§5 의 숫자·겹침 주장을 따로 센다. 행 튜플:
    0 rno 1 ty 2 cc 3 name 4 cls 5 nm 6 dt 7 rm 8 heads 9 hk 10 sub 11 auto 12 body 13 flr"""
    P = print
    X = {}

    def is_orig(r):
        return r[9] in ("orig", "attach_add")

    mcache = {}

    def mk(r):
        if r[0] not in mcache:
            mcache[r[0]] = mkt_then(r[1], r[2], r[6], r[0], r[7])
        return mcache[r[0]]

    def clean(rs):
        return [r for r in rs if is_orig(r) and not r[10] and mk(r) != "N"]

    P("\n════ 추가 점검 ════")
    # A. 손익구조: '이상' 과 '미만'
    ss = clean(fam_rows["sales_swing"])
    under = [r for r in ss if "미만" in r[12]]
    over = [r for r in ss if "미만" not in r[12]]
    yu = Counter(r[6][:4] for r in under)
    X["sales_swing"] = dict(clean=len(ss), over=len(over), under=len(under), under_yearly=dict(sorted(yu.items())),
                            under_corps=len({r[2] for r in under}), under_all_rows=sum(1 for r in fam_rows["sales_swing"] if "미만" in r[12]))
    P("A. sales_swing 깨끗 %d = 이상 %d + 미만 %d(회사 %d · 연도 %s · 정정 포함 전체 행 %d)" % (
        len(ss), len(over), len(under), X["sales_swing"]["under_corps"], dict(sorted(yu.items())), X["sales_swing"]["under_all_rows"]))

    # D. 손익구조 회사·연도 중 그 해 잠정실적이 없는 것 / 그 공시 앞 60일 안에 잠정실적이 없는 것
    earn = defaultdict(list)
    for r in fam_rows["x_g01_earnings"]:
        if "실적" in r[12] and "예고" not in r[12] and is_orig(r):
            earn[r[2]].append(r[6])
    for cc in earn:
        earn[cc].sort()
    import datetime as _dt

    def dd(s):
        return _dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))
    cy = {(r[2], r[6][:4]) for r in ss}
    no_year = sum(1 for cc, y in cy if not any(d[:4] == y for d in earn.get(cc, [])))
    no_60 = 0
    same_day = 0
    never = 0
    for r in ss:
        ds = earn.get(r[2], [])
        if not ds:
            never += 1
        t = dd(r[6])
        if not any(0 <= (t - dd(d)).days <= 60 for d in ds):
            no_60 += 1
        if r[6] in ds:
            same_day += 1
    X["sales_swing"].update(corp_years=len(cy), corp_years_no_prelim_that_year=no_year, rows_no_prelim_prev60d=no_60, rows_same_day_prelim=same_day,
                            rows_corp_never_prelim=never)
    P("D. 회사·연도 %d 중 그 해 잠정실적 없음 %d(%.1f%%) · 공시 행 %d 중 앞 60일(당일 포함) 잠정실적 없음 %d(%.1f%%) · 같은 날 %d · 10년 내내 잠정실적 0인 회사의 행 %d" % (
        len(cy), no_year, 100.0 * no_year / len(cy), len(ss), no_60, 100.0 * no_60 / len(ss), same_day, never))

    # E. 배당 결정
    dv = clean(fam_rows["div_decision"])
    dvd = {(r[2], r[6]) for r in dv}
    ssd = {(r[2], r[6]) for r in ss}
    shm = {(r[2], r[6]) for r in fam_rows["shmeet"] if "소집" in r[12]}
    stock = [r for r in dv if r[12].startswith("주식배당")]
    X["div_decision"] = dict(clean=len(dv), event_days=len(dvd), same_day_sales_swing=len(dvd & ssd), same_day_shmeet_call=len(dvd & shm),
                             feb_mar=sum(1 for r in dv if r[6][4:6] in ("02", "03")), stock_div=len(stock),
                             mkt=dict(Counter(mk(r) for r in dv)))
    P("E. div_decision 깨끗 %d · (회사,날) %d · 같은 날 손익구조 %d(%.1f%%) · 같은 날 주총 소집 %d(%.1f%%) · 2~3월 %.1f%% · 주식배당 %d · 시장 %s" % (
        len(dv), len(dvd), len(dvd & ssd), 100.0 * len(dvd & ssd) / len(dvd), len(dvd & shm), 100.0 * len(dvd & shm) / len(dvd),
        100.0 * X["div_decision"]["feb_mar"] / len(dv), len(stock), X["div_decision"]["mkt"]))
    reit = clean([r for r in fam_rows["reit_spac"] if "배당" in r[12]])
    P("   리츠 가족 안의 배당 결정(부동산투자회사금전배당결정 등) 깨끗 %d · 회사 %d" % (len(reit), len({r[2] for r in reit})))
    X["div_decision"]["reit_div_clean"] = len(reit)

    # B. 풍문: 내용이 제목에 있는가
    rm_ = clean(fam_rows["rumor"])
    kind = Counter()
    topic_y = defaultdict(lambda: [0, 0])
    for r in rm_:
        b = r[12]
        if b.startswith("조회공시요구") and "답변" not in b:
            m = re.match(r"^조회공시요구\((풍문또는보도등?|[^)]*)\)(.*)$", b)
            has = bool(m and (m.group(2) or not m.group(1).startswith("풍문또는보도")))
            kind["요구·내용 있음" if has else "요구·내용 없음"] += 1
            topic_y[r[6][:4]][0 if has else 1] += 1
        elif b.startswith("조회공시요구") or "조회공시" in b:
            m = re.search(r"답변\((미확정|부인|확정)\)(.+)$", b)
            kind["답변·내용 있음" if (m or not b.startswith("조회공시요구")) else "답변·내용 없음"] += 1
        elif b.startswith("풍문또는보도에대한해명"):
            rest = re.sub(r"^풍문또는보도에대한해명(\((미확정|부인|확정|최종답변)\))?", "", b)
            kind["해명·내용 있음" if rest else "해명·내용 없음"] += 1
        else:
            kind["기타"] += 1
    X["rumor"] = dict(clean=len(rm_), kinds=dict(kind), request_topic_by_year={y: v for y, v in sorted(topic_y.items())})
    P("B. rumor 깨끗 %d · %s" % (len(rm_), dict(kind)))
    P("   거래소 요구 — 연도별 [내용 있음, 없음]: %s" % {y: v for y, v in sorted(topic_y.items())})

    rq = [r for r in rm_ if r[12].startswith("조회공시요구") and "답변" not in r[12]]
    self_ = [r for r in rm_ if r[12].startswith("풍문또는보도에대한해명")]
    X["rumor"]["request_mkt"] = dict(Counter(mk(r) for r in rq))
    X["rumor"]["self_explain_mkt"] = dict(Counter(mk(r) for r in self_))
    topics = Counter()
    for r in rq:
        b = r[12]
        t = ("감사·검토의견·회계" if re.search(r"감사|검토의견|회계|분식", b) else "횡령·배임·피소·기소" if re.search(r"횡령|배임|피소|기소|고발|가처분|소제기|구속", b)
             else "파산·부도·회생·잠식·연체" if re.search(r"파산|부도|회생|잠식|연체|워크아웃|영업.{0,6}정지|매출액미달", b)
             else "지분·경영권 매각·인수·합병" if re.search(r"매각|인수|합병|최대주주|경영권|지분", b)
             else "증자·사채 발행" if re.search(r"증자|사채|투자유치|CB", b) else "내용 없음" if re.match(r"^조회공시요구\(풍문또는보도등?\)$", b) else "그 밖")
        topics[t] += 1
    X["rumor"]["request_topics"] = dict(topics)
    P("   거래소 요구 %d — 시장 %s · 내용 묶음 %s" % (len(rq), X["rumor"]["request_mkt"], dict(topics)))
    P("   자진 해명 %d — 시장 %s" % (len(self_), X["rumor"]["self_explain_mkt"]))

    # 부실 가족 안의 '해산사유발생' — 제출인이 스팩·유동화회사·선박/부동산투자회사·비상장인 것
    ds = clean(fam_rows["distress"])
    dis = [r for r in ds if "해산사유" in r[12]]
    fund = [r for r in dis if re.search(r"기업인수목적|스팩|유동화|투자회사|리츠|호$", r[3]) or mk(r) == "?"]
    X["distress"] = dict(clean=len(ds), dissolve=len(dis), dissolve_fund_or_unlisted=len(fund), unlisted=sum(1 for r in ds if mk(r) == "?"))
    P("   distress 깨끗 %d · 그때 시장 못 붙인 것(비상장으로 보임) %d · 해산사유발생 %d 중 스팩·유동화·투자회사·비상장 %d" % (
        len(ds), X["distress"]["unlisted"], len(dis), len(fund)))

    # H. 조회공시(시황변동)
    iq = clean(fam_rows["inquiry_price"])
    req = [r for r in iq if r[12].startswith("조회공시요구") and "답변" not in r[12]]
    ans = [r for r in iq if r not in req]
    ak = Counter()
    for r in ans:
        b = r[12]
        ak["미확정" if "미확정" in b else "중요정보없음" if "중요정보없음" in b else "중요공시대상없음" if "중요공시대상없음" in b else "기타"] += 1
    X["inquiry_price"] = dict(clean=len(iq), request=len(req), answer=len(ans), answer_kind=dict(ak),
                              request_yearly=dict(sorted(Counter(r[6][:4] for r in req).items())))
    P("H. inquiry_price 깨끗 %d · 요구 %d · 답변 %d %s · 요구 연도별 %s" % (len(iq), len(req), len(ans), dict(ak), X["inquiry_price"]["request_yearly"]))

    # C. 의결권 대리행사 권유 — 제출인이 회사가 아닌 것
    px = [r for r in fam_rows["d_proxy"] if is_orig(r) and r[12].startswith("의결권대리행사권유참고서류")]
    own_names = defaultdict(set)
    for rno, ty, cc, name, cls, nm, dt, rm, flr in raw:
        if ty in ("I", "B"):
            own_names[cc].add(nrm_name(flr))
        own_names[cc].add(nrm_name(name))
    out_exact, out_sub = [], []
    for r in px:
        f = nrm_name(r[13])
        names = own_names[r[2]]
        if f and f in names:
            continue
        out_exact.append(r)
        if not any(f and n and (f in n or n in f) for n in names):
            out_sub.append(r)
    fc = Counter(r[13] for r in out_sub)
    X["d_proxy"] = dict(ref_orig=len(px), not_company_exact=len(out_exact), not_company_substr=len(out_sub),
                        corps=len({r[2] for r in out_sub}), corp_years=len({(r[2], r[6][:4]) for r in out_sub}),
                        yearly=dict(sorted(Counter(r[6][:4] for r in out_sub).items())), top_filers=mask_filers(fc.most_common(25)),
                        empty_flr=sum(1 for r in px if not r[13]), feb_mar=sum(1 for r in out_sub if r[6][4:6] in ("02", "03")),
                        clean_rows=sum(1 for r in out_sub if mk(r) in ("Y", "K")))
    P("C. 권유 참고서류 원공시 %d · 제출인≠회사(글자 그대로) %d · (포함 관계까지 빼면) %d · 회사 %d · 회사·연도 %d · 2~3월 %d · 유·코 %d" % (
        len(px), len(out_exact), len(out_sub), X["d_proxy"]["corps"], X["d_proxy"]["corp_years"], X["d_proxy"]["feb_mar"], X["d_proxy"]["clean_rows"]))
    P("   연도별 %s" % X["d_proxy"]["yearly"])
    P("   상위 제출인 %s" % mask_filers(fc.most_common(25)))

    # F. 운영 classify() 겹침 — 색인 B 전체에 대입
    by = defaultdict(Counter)
    by_orig = defaultdict(Counter)
    tot_b = Counter()
    for k in order:
        for r in fam_rows.get(k, []):
            if r[1] != "B":
                continue
            t = ops_classify(r[5])
            tot_b[t] += 1
            if t:
                by[k][t] += 1
                if not r[8]:
                    by_orig[k][t] += 1
    X["ops_overlap_B"] = {k: dict(v) for k, v in by.items()}
    X["ops_overlap_B_nohead"] = {k: dict(v) for k, v in by_orig.items()}
    X["ops_total_B"] = {str(k): v for k, v in tot_b.items()}
    P("F. 운영 classify() 를 색인 B 82,512행에 대입 — 종류별 %s" % dict(tot_b))
    for k in order:
        if k in by:
            P("   %-20s 전체 %s · 머리표 없는 것만 %s" % (k, dict(by[k]), dict(by_orig[k])))
    cbe = [r for r in fam_rows["cb_early"] if r[1] == "B"]
    P("   cb_early B %d행 몸통: %s" % (len(cbe), Counter(r[12] for r in cbe).most_common(8)))
    sm_b = sum(1 for rno, ty, cc, name, cls, nm, dt, rm, flr in raw if ty == "B" and re.search(r"주식\s*(분할|병합)", nm or ""))
    P("   색인 B 에 '주식 분할/병합' 제목 %d행" % sm_b)
    X["split_merge_in_B"] = sm_b
    # 운영 수집은 지금 corp_cls 가 Y/K 이고 종목코드가 있는 것만 — 색인의 corp_cls(받은 날 값)로 어림
    for k, body, lab in (("rights_issue", None, "유상·유무상"), ("cap_reduction", "감자결정", "감자 결정"), ("bond_issue_other", None, "BW·EB")):
        rs = [r for r in fam_rows[k] if r[1] == "B" and ops_classify(r[5]) and r[6] >= "20230601"]
        if body:
            rs = [r for r in rs if r[12] == body]
        e = sum(1 for r in rs if r[4] not in ("Y", "K"))
        hd = sum(1 for r in rs if r[8])
        P("   %s B · 2023-06-01~ · 운영 낱말에 걸림 %d행 — 지금 Y/K 아님 %d(%.1f%%) · 머리표 있는 것(정정 등) %d" % (lab, len(rs), e, 100.0 * e / max(1, len(rs)), hd))
        X["ops_window_" + k] = dict(rows=len(rs), not_yk_now=e, with_head=hd)

    # G. 감자 결정 B 깨끗한 원공시 — K41 창
    cr = [r for r in clean(fam_rows["cap_reduction"]) if r[1] == "B" and r[12] == "감자결정"]
    w1 = [r for r in cr if "20230626" <= r[6] <= "20261110"]
    w2 = [r for r in cr if "20230601" <= r[6] <= "20261110"]
    X["cap_reduction"] = dict(decision_B_clean=len(cr), in_20230626_20261110=len(w1), in_20230601_20261110=len(w2),
                              w1_listed=sum(1 for r in w1 if mk(r) in ("Y", "K")), w1_yk_now=sum(1 for r in w1 if r[4] in ("Y", "K")))
    P("G. 감자 결정(B) 깨끗 %d · 2023-06-26~2026-11-10 %d(그때 유·코 %d · 지금 Y/K %d) · 2023-06-01~ %d" % (
        len(cr), len(w1), X["cap_reduction"]["w1_listed"], X["cap_reduction"]["w1_yk_now"], len(w2)))

    # J. g99 만 쥔 행 — 다른 갈래 규칙 파일 12개(g00~g10)의 어느 subtype 에든 걸리면 '가져감'
    others = []
    for fn in sorted(os.listdir(HERE)):
        if fn.startswith("rules_") and fn.endswith(".json") and fn != "rules_g99_rest.json":
            try:
                g2, r2 = load_rules(os.path.join(HERE, fn))
                others.append((fn, r2))
            except Exception as e:  # noqa
                P("   규칙 못 읽음", fn, e)
    taken_cache = {}

    def taken(ty, body):
        k = (ty, body)
        if k not in taken_cache:
            taken_cache[k] = [fn for fn, r2 in others if assign(r2, ty, body)]
        return taken_cache[k]
    only = Counter()
    orphan = Counter()
    orphan_bodies = defaultdict(Counter)
    for k in order:
        for r in fam_rows.get(k, []):
            t = taken(r[1], r[12])
            if role[k] == "related" and not t:
                only[k] += 1
            if role[k] == "noise" and not t:
                orphan[k] += 1
                orphan_bodies[k][(r[1], r[12])] += 1
    X["g99_only_rows"] = sum(only.values())
    X["g99_only_by_family"] = dict(only)
    X["noise_orphans"] = dict(orphan)
    P("J. 다른 규칙 파일 %d개와 맞춤 — g99 만 쥔 행 %d(%.1f%%) · 표시(noise)했는데 아무도 안 가져간 행 %s 합 %d" % (
        len(others), X["g99_only_rows"], 100.0 * X["g99_only_rows"] / len(raw), dict(orphan), sum(orphan.values())))
    for k in orphan_bodies:
        for (ty, b), n in orphan_bodies[k].most_common(400):
            P("   주인 없는 행: %-20s %s %4d %s" % (k, ty, n, b))

    # M. 같은 회사·같은 날 다섯 축(g00 규칙의 어느 subtype 이든)과 겹침 — 조사자 §5③ 의 두세 숫자만
    g00 = [r2 for fn, r2 in others if fn.startswith("rules_g00")]
    if g00:
        known_days = defaultdict(set)
        for rno, ty, cc, name, cls, nm, dt, rm, flr in raw:
            h, b, s_, a_ = my_split(nm)
            k0 = assign(g00[0], ty, b)
            if k0:
                known_days[k0].add((cc, dt))
        allk = set().union(*known_days.values())
        for k in ("div_decision", "bond_issue_other", "rights_issue", "sales_swing"):
            days = {(r[2], r[6]) for r in clean(fam_rows[k])}
            per = {k0: len(days & v) for k0, v in known_days.items() if len(days & v)}
            P("M. %s (회사,날) %d · 다섯 축과 같은 날 %d(%.1f%%) %s" % (k, len(days), len(days & allk), 100.0 * len(days & allk) / len(days), per))
            X["overlap_known_" + k] = dict(days=len(days), with_known=len(days & allk), per=per)
    # 손익구조 공시 앞 60일 안에 감사보고서 제출이 먼저 있었나('첫 공시' 주장 점검)
    aud = defaultdict(list)
    for r in fam_rows["audit_report"]:
        if is_orig(r):
            aud[r[2]].append(r[6])
    pre_aud = sum(1 for r in ss if any(0 < (dd(r[6]) - dd(d)).days <= 60 for d in aud.get(r[2], [])))
    same_aud = sum(1 for r in ss if r[6] in aud.get(r[2], []))
    P("   손익구조 깨끗 %d 중 앞 1~60일에 감사보고서 제출이 먼저 %d(%.1f%%) · 같은 날 %d" % (len(ss), pre_aud, 100.0 * pre_aud / len(ss), same_aud))
    X["sales_swing"].update(audit_report_before_60d=pre_aud, audit_report_same_day=same_aud)

    # K. 자유 제목 통 — 맨 제목과 시장
    mm = [r for r in fam_rows["misc_mgmt"]]
    bare = [r for r in mm if r[12] in ("기타경영사항", "투자판단관련주요경영사항", "기타주요경영사항", "주요경영사항")]
    X["misc_mgmt"] = dict(rows=len(mm), bare=len(bare), bare_by_rm=dict(Counter(("유" if "유" in r[7] else "코" if "코" in r[7] else "넥" if "넥" in r[7] else "?") for r in bare)))
    th = Counter()
    pats = [("공급계약·수주·낙찰", r"공급계약|수주|낙찰|납품|판매계약"), ("국책과제·정부사업", r"국책|과제|사업선정|협약"), ("기술료·마일스톤·판권", r"마일스톤|기술료|판권|로열티"),
            ("MOU·투자계약·우선협상", r"MOU|양해각서|투자계약|우선협상|의향서|LOI"), ("보고서 미제출·제출 일정", r"보고서미제출|보고서제출|미제출"),
            ("만기연장·채권", r"만기연장|채권"), ("집행정지·처분", r"집행정지|처분|명령")]
    for r in mm:
        if r in bare:
            continue
        hit = False
        for lab, p in pats:
            if re.search(p, r[12]):
                th[lab] += 1
                hit = True
                break
        if not hit:
            th["그 밖"] += 1
    X["misc_mgmt"]["tail_themes"] = dict(th)
    P("K. misc_mgmt %d행 · 맨 제목 %d %s · 괄호 있는 꼬리 %d행의 낱말 묶음 %s" % (len(mm), len(bare), X["misc_mgmt"]["bare_by_rm"], len(mm) - len(bare), dict(th)))

    # L. 자금조달 철회 시장
    rw = clean(fam_rows["raise_withdraw"])
    X["raise_withdraw"] = dict(clean=len(rw), mkt=dict(Counter(mk(r) for r in rw)))
    P("L. raise_withdraw 깨끗 %d · 시장 %s" % (len(rw), X["raise_withdraw"]["mkt"]))

    with open(os.path.join(HERE, "out_v_g99_rest_extra.json"), "w", encoding="utf-8") as f:
        json.dump(X, f, ensure_ascii=False, indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", default="")
    ap.add_argument("--rules", default=RULES)
    ap.add_argument("--out", default=OUTJ)
    ap.add_argument("--extra", action="store_true", help="조사자 노트의 숫자·겹침 주장을 따로 다시 센다")
    a = ap.parse_args()

    con = ro(DB)
    raw = con.execute("SELECT rcept_no,pblntf_ty,corp_code,corp_name,corp_cls,report_nm,rcept_dt,rm,flr_nm FROM filing_index").fetchall()
    con.close()
    print("색인 행:", len(raw))

    # 그때 시장 — I 는 자기 rm(유/코/넥 하나만 있을 때), B·D 는 같은 회사의 가장 가까운 앞 I(없으면 가장 이른 뒤 I)
    mk = {"유": "Y", "코": "K", "넥": "N"}
    line = defaultdict(list)
    for rno, ty, cc, name, cls, nm, dt, rm, flr in raw:
        if ty == "I":
            hit = [k for k in "유코넥" if k in (rm or "")]
            if len(hit) == 1:
                line[cc].append((dt, rno, mk[hit[0]]))
    for cc in line:
        line[cc].sort()

    def mkt_then(ty, cc, dt, rno, rm):
        hit = [k for k in "유코넥" if k in (rm or "")]
        if ty == "I" and len(hit) == 1:
            return mk[hit[0]]
        lst = line.get(cc)
        if not lst:
            return "?"
        prev = None
        for d0, r0, m0 in lst:  # 선형으로 찾는다(도구는 bisect) — 같은 뜻
            if (d0, r0) <= (dt, rno):
                prev = m0
            else:
                break
        return prev if prev is not None else lst[0][2]

    g, rules = load_rules(a.rules)
    order = [st["key"] for st in rules]
    role = {st["key"]: st["role"] for st in rules}

    body_cache = {}
    fam_rows = defaultdict(list)
    n_unmatched = 0
    unmatched_bodies = Counter()
    more_dots = Counter()
    split_cache = {}
    mkt_cache_n = 0
    for rno, ty, cc, name, cls, nm, dt, rm, flr in raw:
        if nm not in split_cache:
            split_cache[nm] = my_split(nm)
            for ch in DOTS_MORE:
                if ch in nm:
                    more_dots[ch] += 0
        heads, body, sub, auto = split_cache[nm]
        for ch in DOTS_MORE:
            if ch in nm:
                more_dots["U+%04X" % ord(ch)] += 1
        k = (ty, body)
        if k not in body_cache:
            body_cache[k] = assign(rules, ty, body)
        fam = body_cache[k]
        if fam is None:
            n_unmatched += 1
            unmatched_bodies[k] += 1
            continue
        fam_rows[fam].append((rno, ty, cc, name or "", cls or "", nm, dt, rm or "", heads, head_kind(heads), sub, auto, body, flr or ""))

    print("몸통 종류(ty,body):", len(body_cache), "· 규칙 밖 행:", n_unmatched, "· 도구가 안 지우는 점 문자가 든 행:", dict(more_dots))
    for (ty, b), n in unmatched_bodies.most_common(20):
        print("  규칙 밖:", ty, n, b)

    try:
        with open(a.out, encoding="utf-8") as f:
            theirs = json.load(f)["subtypes"]
    except Exception as e:  # noqa
        theirs = {}
        print("out json 못 읽음:", e)

    mine = {}
    diffs = []
    tot = 0
    for key in order:
        rs = fam_rows.get(key, [])
        tot += len(rs)
        hk = Counter(r[9] for r in rs)
        orig = [r for r in rs if r[9] in ("orig", "attach_add")]
        clean = []
        mk_own = Counter()
        for r in orig:
            m = mkt_then(r[1], r[2], r[6], r[0], r[7])
            if not r[10]:
                mk_own[m] += 1
            if not r[10] and m != "N":
                clean.append((r, m))
        yr_clean = Counter(r[6][:4] for r, m in clean)
        yr_orig = Counter(r[6][:4] for r in orig)
        s = dict(role=role[key], n_all=len(rs), n_orig=len(orig), n_attach_add=hk.get("attach_add", 0), n_amend=hk.get("amend", 0),
                 n_other_head=hk.get("other", 0), n_sub_line=sum(1 for r in orig if r[10]), n_clean=len(clean),
                 n_clean_listed=sum(1 for r, m in clean if m in ("Y", "K")),
                 corps_clean=len({r[2] for r, m in clean}), event_days_clean=len({(r[2], r[6]) for r, m in clean}),
                 yearly_clean={y: yr_clean.get(y, 0) for y in YEARS}, yearly_orig={y: yr_orig.get(y, 0) for y in YEARS},
                 mkt_then_own_orig=dict(mk_own), by_ty=dict(Counter(r[1] for r in rs)), n_bodies=len({(r[1], r[12]) for r in rs}))
        mine[key] = s
        t = theirs.get(key)
        if t is None:
            diffs.append("%s: out json 에 없음" % key)
            continue
        for f in ("n_all", "n_orig", "n_attach_add", "n_amend", "n_other_head", "n_sub_line", "n_clean", "corps_clean", "event_days_clean", "n_bodies"):
            if s[f] != t.get(f):
                diffs.append("%s.%s: 조사자 %s ≠ 내 %s" % (key, f, t.get(f), s[f]))
        for y in YEARS:
            if s["yearly_clean"][y] != t["yearly_clean"].get(y):
                diffs.append("%s.yearly_clean[%s]: 조사자 %s ≠ 내 %s" % (key, y, t["yearly_clean"].get(y), s["yearly_clean"][y]))
        if s["mkt_then_own_orig"] != t.get("mkt_then_own_orig"):
            diffs.append("%s.mkt_then_own_orig: 조사자 %s ≠ 내 %s" % (key, t.get("mkt_then_own_orig"), s["mkt_then_own_orig"]))
        if s["by_ty"] != t.get("by_ty"):
            diffs.append("%s.by_ty: 조사자 %s ≠ 내 %s" % (key, t.get("by_ty"), s["by_ty"]))
    for k in theirs:
        if k not in mine:
            diffs.append("%s: 내 규칙 읽기에 없음" % k)

    print("\n가족 %d · 합 행 %d (+규칙 밖 %d = %d)" % (len(order), tot, n_unmatched, tot + n_unmatched))
    rel = sum(mine[k]["n_all"] for k in order if role[k] == "related")
    noi = sum(mine[k]["n_all"] for k in order if role[k] == "noise")
    cor = sum(mine[k]["n_all"] for k in order if role[k] == "core")
    print("related 합 %d · noise 합 %d · core 합 %d" % (rel, noi, cor))
    print("\n%-20s %-8s %8s %8s %7s %8s %8s %6s %8s" % ("가족", "role", "행", "원공시", "정정", "깨끗", "유·코", "회사", "(회사,날)"))
    for k in order:
        s = mine[k]
        print("%-20s %-8s %8d %8d %7d %8d %8d %6d %8d" % (k, s["role"], s["n_all"], s["n_orig"], s["n_amend"], s["n_clean"], s["n_clean_listed"],
                                                       s["corps_clean"], s["event_days_clean"]))
    print("\n조사자 out json 과 다른 칸: %d" % len(diffs))
    for x in diffs[:80]:
        print("  ", x)

    # 도구 사본과 행 단위로 맞춰 보기(쪼개기·머리표가 같은가)
    row_diff = {"body": 0, "hk": 0, "sub": 0, "auto": 0}
    ex = []
    if os.path.exists(CACHE):
        cc_ = ro(CACHE)
        tb = {b: body for b, body in cc_.execute("SELECT bid, body FROM body")}
        for rno, nm, hk, sub, auto, bid in cc_.execute("SELECT rno, nm, hk, sub, auto, bid FROM t"):
            heads, body, s2, a2 = split_cache[nm]
            if body != tb[bid]:
                row_diff["body"] += 1
                if len(ex) < 10:
                    ex.append((nm, tb[bid], body))
            if head_kind(heads) != hk:
                row_diff["hk"] += 1
            if s2 != sub:
                row_diff["sub"] += 1
            if a2 != auto:
                row_diff["auto"] += 1
        cc_.close()
    print("\n도구 사본과 행 단위 차이(몸통·머리표·자회사 줄·자율공시):", row_diff)
    for x in ex:
        print("   ", x)

    with open(MYOUT, "w", encoding="utf-8") as f:
        json.dump(dict(group=g["group"], rules=os.path.basename(a.rules), n_rows=len(raw), n_unmatched=n_unmatched, related=rel, noise=noi, core=cor,
                       subtypes=mine, diffs=diffs, row_diff=row_diff), f, ensure_ascii=False, indent=1)

    if a.extra:
        extra(raw, fam_rows, mkt_then, rules, order, role)

    if a.dump:
        os.makedirs(a.dump, exist_ok=True)
        with open(os.path.join(a.dump, "bodies_by_family.txt"), "w", encoding="utf-8") as f:
            for k in order:
                rs = fam_rows.get(k, [])
                c = Counter((r[1], r[12]) for r in rs)
                f.write("\n## %s [%s] 행 %d · 몸통 %d\n" % (k, role[k], len(rs), len(c)))
                for (ty, b), n in c.most_common():
                    f.write("%s %6d %s\n" % (ty, n, b))
        for seed in (7, 13):
            rnd = random.Random(seed)
            with open(os.path.join(a.dump, "sample_seed%d.txt" % seed), "w", encoding="utf-8") as f:
                for k in order:
                    if role[k] == "noise":
                        continue
                    rs = sorted((r for r in fam_rows.get(k, []) if r[9] in ("orig", "attach_add")), key=lambda r: r[0])
                    pick = rnd.sample(rs, min(30, len(rs)))
                    f.write("\n## %s — 원공시 %d 중 %d\n" % (k, len(rs), len(pick)))
                    for r in sorted(pick, key=lambda x: x[6]):
                        f.write("  %s %s %s %-12s %s  rm=%s flr=%s\n" % (r[0], r[6], r[1], r[3][:12], r[5].strip(), r[7], r[13][:14]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
