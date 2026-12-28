# -*- coding: utf-8 -*-
"""v_g06_supply_cancel.py — g06(단일판매·공급계약 해지) 독립 검증 (2026-12-28)

atlas_lib 의 classify/stats/split_title 을 쓰지 않는다. 원본 색인 kr_events_pilot.db 의 filing_index 를 읽기 전용으로 열어
제목을 따로 쪼개고 따로 센다. DART 호출 0 · 시세 DB 열지 않음 · 수익률 계산 없음.

  python -X utf8 atlas/v_g06_supply_cancel.py            # 건수 대조 + 변형 찾기 + 표본
산출: atlas/out_v_g06_supply_cancel.json (검증자 집계)
"""
import json, os, random, re, sqlite3, sys, unicodedata
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DB = os.path.join(ROOT, "kr_events_pilot.db")
OUT_INV = os.path.join(HERE, "out_g06_supply_cancel.json")
OUT_ME = os.path.join(HERE, "out_v_g06_supply_cancel.json")
YEARS = [str(y) for y in range(2016, 2027)]


def ro(p):
    return sqlite3.connect("file:%s?mode=ro" % p.replace("\\", "/"), uri=True)


# ── 내 식 제목 쪼개기 (공용 도구와 다르게 짰다) ──────────────────────────────
#  1) NFKC 로 전각·호환 글자를 편다  2) 한글·영숫자·괄호·대괄호·쉼표만 남기고 나머지(공백·가운뎃점류·기타 기호)를 지운다
#  3) 맨 앞의 [..] 를 모두 머리표로 뗀다  4) 자회사 줄 = '자회사의주요경영사항|종속회사의주요경영사항' 이 어디든 있음
KEEP = re.compile(r"[^0-9A-Za-z가-힣ㄱ-ㆎ\(\)\[\],&]")
HEAD = re.compile(r"^\[([^\]]*)\]")


def my_split(nm):
    s = unicodedata.normalize("NFKC", nm or "")
    s = s.replace("ㆍ", "").replace("·", "")
    s = KEEP.sub("", s)
    heads = []
    while True:
        m = HEAD.match(s)
        if not m:
            break
        heads.append(m.group(1))
        s = s[m.end():]
    sub = 1 if re.search(r"(자회사|종속회사)의?주요경영사항", s) else 0
    auto = 1 if "자율공시" in s else 0
    return heads, s, sub, auto


def kind(heads):
    if not heads:
        return "orig"
    if any(("정정" in h) for h in heads):
        return "amend"
    if all(h == "첨부추가" for h in heads):
        return "attach_add"
    return "other"


def ops_patterns():
    """운영 dart_events.py 의 EVENT_PATTERNS 를 '실행하지 않고' 글자로 읽는다(ast) — import 하지 않는다."""
    import ast
    src = open(os.path.join(os.path.dirname(os.path.dirname(ROOT)), "dart_events.py"), encoding="utf-8").read()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "EVENT_PATTERNS" for t in node.targets):
            return ast.literal_eval(node.value)
    raise SystemExit("EVENT_PATTERNS 를 못 찾음")


def ordn(s):
    import datetime
    return datetime.date(int(s[:4]), int(s[4:6]), int(s[6:8])).toordinal()


def part2(rows, out):
    """조사자 추가 집계(§4)의 굵은 숫자를 따로 다시 센다 + 단정 점검용 수."""
    import bisect, statistics
    P = ops_patterns()
    print("\n[4] 운영 classify() 정규식 %d개: %s" % (len(P), [p for p, _ in P]))

    def ops(nm):
        for pat, typ in P:
            if re.search(pat, nm or ""):
                return typ
        return None

    recs = []
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        heads, body, sub, auto = my_split(nm)
        recs.append((rno, ty, cc, name, cls, nm, dt, rm or "", kind(heads), body, sub))
    is_o = lambda r: r[8] in ("orig", "attach_add")
    nonkonex = lambda r: not (len([k for k in "유코넥" if k in r[7]]) == 1 and "넥" in r[7])
    grp = {
        "core 해지": lambda r: r[1] == "I" and r[9].startswith("단일판매공급계약해지"),
        "거래처 거래중단": lambda r: r[9].startswith("거래처와의거래중단"),
        "생산중단": lambda r: r[9].startswith("생산중단"),
        "생산재개": lambda r: r[9].startswith("생산재개"),
        "자유 제목 해지류": lambda r: re.match(r"^(기타주요경영사항|기타경영사항|투자판단관련주요경영사항|수시공시의무관련사항)", r[9]) and re.search(
            r"(공급|판매|수출|총판|대리점|임가공|유통|수주|납품).*(해지|철회|취소|해제|종료|미이행)", r[9]) and not re.search(r"품목허가|판매중지|소송|판결|가처분|거래정지처분", r[9]),
    }
    res = {}
    for k, f in grp.items():
        hit = [r for r in recs if f(r)]
        oc = Counter(ops(r[5]) for r in hit)
        res[k] = {"rows": len(hit), "ops_hit": {str(a): b for a, b in oc.items()}, "ty": dict(Counter(r[1] for r in hit))}
        print("  %-12s 행 %5d · 종류 %s · 운영 classify 결과 %s" % (k, len(hit), dict(Counter(r[1] for r in hit)), dict(oc)))
    out["ops_overlap"] = res

    # 회사별 색인
    can_clean = [r for r in recs if grp["core 해지"](r) and is_o(r) and not r[10] and nonkonex(r)]
    new_o = defaultdict(list); new_a = defaultdict(list); unf = defaultdict(list); unf_flip = defaultdict(list); can_o = defaultdict(list)
    new_clean = []
    halt = []
    for r in recs:
        if r[1] != "I":
            continue
        b = r[9]
        if b.startswith("단일판매공급계약체결") and not r[10]:
            if is_o(r):
                new_o[r[2]].append(ordn(r[6]))
                if nonkonex(r):
                    new_clean.append(r)
            elif r[8] == "amend":
                new_a[r[2]].append(ordn(r[6]))
        elif b.startswith("불성실공시법인지정예고") and is_o(r):
            unf[r[2]].append(ordn(r[6]))
            if "공시번복" in b or "공시변경" in b:
                unf_flip[r[2]].append(ordn(r[6]))
        elif b.startswith("주권매매거래정지(단일판매공급계약") and is_o(r):
            halt.append(r)
    for d in (new_o, new_a, unf, unf_flip):
        for cc in d:
            d[cc].sort()
    nb = lambda lst, lo, hi: bisect.bisect_right(lst, hi) - bisect.bisect_left(lst, lo)

    # A. 앞선 체결 후보 수
    ncand, gaps = [], []
    for r in can_clean:
        o = ordn(r[6]); lst = new_o.get(r[2], [])
        j = bisect.bisect_left(lst, o)
        ncand.append(j)
        if j:
            gaps.append(o - lst[j - 1])
    c0 = sum(1 for x in ncand if x == 0); c1 = sum(1 for x in ncand if x == 1); c25 = sum(1 for x in ncand if 2 <= x <= 5); c6 = sum(1 for x in ncand if x >= 6)
    A = {"n": len(can_clean), "has_prior": len(gaps), "cand0": c0, "cand1": c1, "cand2_5": c25, "cand6p": c6, "gap_median": statistics.median(gaps)}
    print("\n[5] A 앞선 체결(같은 회사·원공시·자회사 줄 아님): %s" % A)
    out["A"] = A

    # B. 같은 날
    days = sorted({(r[2], ordn(r[6])) for r in can_clean})
    sd_new = sum(1 for cc, o in days if nb(new_o.get(cc, []), o, o))
    sd_am = sum(1 for cc, o in days if nb(new_a.get(cc, []), o, o))
    sd_any = sum(1 for cc, o in days if nb(new_o.get(cc, []), o, o) or nb(new_a.get(cc, []), o, o))
    pm3_any = sum(1 for cc, o in days if nb(new_o.get(cc, []), o - 3, o + 3) or nb(new_a.get(cc, []), o - 3, o + 3))
    B = {"event_days": len(days), "same_day_new_orig": sd_new, "same_day_new_amend": sd_am, "same_day_new_or_amend": sd_any, "pm3_new_or_amend": pm3_any}
    print("[5] B 같은 회사·같은 날: %s" % B)
    out["B"] = B

    # D. 불성실 지정예고
    new_days = sorted({(r[2], ordn(r[6])) for r in new_clean})
    def aft(evs, ix, lo, hi):
        return sum(1 for cc, o in evs if nb(ix.get(cc, []), o + lo, o + hi))
    Dd = {"cancel_days": len(days), "new_days": len(new_days)}
    for lab, lo, hi in (("same_day", 0, 0), ("d1_30", 1, 30), ("d0_90", 0, 90), ("before_90", -90, -1)):
        a, a2, b = aft(days, unf, lo, hi), aft(days, unf_flip, lo, hi), aft(new_days, unf, lo, hi)
        Dd[lab] = {"cancel_unf": a, "share": round(a / len(days), 3), "cancel_unf_flip": a2, "flip_share": round(a2 / len(days), 3), "base_new": b, "base_share": round(b / len(new_days), 3)}
    print("[5] D 불성실 지정예고: %s" % Dd)
    # 시장별 — 코스닥과 유가를 갈라 본다(공시번복 규정이 시장마다 다를 수 있어서)
    mk_of = {}
    for r in can_clean:
        mk_of[(r[2], ordn(r[6]))] = [k for k in "유코넥" if k in r[7]][0]
    for m in "유코":
        dm = [d for d in days if mk_of[d] == m]
        a = aft(dm, unf, 0, 90); a2 = aft(dm, unf_flip, 0, 90)
        Dd["mkt_" + m] = {"days": len(dm), "unf_0_90": a, "share": round(a / len(dm), 3), "flip": a2}
        print("     시장 %s: 해지 회사·날 %d · 0~90일 지정예고 %d (%.1f%%) · 그중 번복·변경 %d" % (m, len(dm), a, 100 * a / len(dm), a2))
    out["D"] = Dd

    # C. 공급계약 매매거래정지
    hc = Counter()
    for r in halt:
        o = ordn(r[6])
        hc["같은 날 체결 원공시" if nb(new_o.get(r[2], []), o, o) else ("체결 정정만" if nb(new_a.get(r[2], []), o, o) else "없음")] += 1
    print("[5] C 주권매매거래정지(단일판매공급계약) 원공시 %d: %s" % (len(halt), dict(hc)))
    out["C"] = {"n": len(halt), "same_day": dict(hc)}

    # E. 365일 안 첫 해지 · 지금 상폐 비중(바탕과 연도별)
    by_cc = defaultdict(list)
    for cc, o in days:
        by_cc[cc].append(o)
    first365 = sum(1 for cc, lst in by_cc.items() for i, o in enumerate(lst) if i == 0 or o - lst[i - 1] > 365)
    e_can = Counter(); n_can = Counter(); e_new = Counter(); n_new = Counter()
    for r in can_clean:
        n_can[r[6][:4]] += 1; e_can[r[6][:4]] += (r[4] == "E")
    for r in new_clean:
        n_new[r[6][:4]] += 1; e_new[r[6][:4]] += (r[4] == "E")
    E = {"first_in_365": first365, "delisted_now_cancel": round(sum(e_can.values()) / len(can_clean), 3), "delisted_now_new_base": round(sum(e_new.values()) / len(new_clean), 3),
         "by_year": {y: {"cancel": "%d/%d" % (e_can[y], n_can[y]), "new": "%d/%d" % (e_new[y], n_new[y])} for y in YEARS}}
    print("[5] E 365일 안 첫 해지 %d · 지금 상폐(E) 비중 해지 %.3f vs 체결 바탕 %.3f" % (first365, E["delisted_now_cancel"], E["delisted_now_new_base"]))
    print("     연도별 상폐/건수:", {y[2:]: (E["by_year"][y]["cancel"], E["by_year"][y]["new"]) for y in YEARS})
    out["E"] = E
    top19 = Counter(r[3] for r in can_clean if r[6][:4] == "2019").most_common(8)
    print("     2019 많이 낸 회사:", top19)
    out["top2019"] = top19

    # 자유 제목 해지 — 같은 회사가 표준 해지 서식도 같이 냈나(±3일) · 같은 일을 두 서식으로 냈나
    can_any = defaultdict(list)
    for r in recs:
        if grp["core 해지"](r):
            can_any[r[2]].append(ordn(r[6]))
    for cc in can_any:
        can_any[cc].sort()
    free = [r for r in recs if grp["자유 제목 해지류"](r)]
    print("[5] 자유 제목 해지류 %d행(정정 포함) — 표준 해지 서식이 ±3일 안에 있나" % len(free))
    fr = []
    for r in sorted(free, key=lambda x: x[6]):
        o = ordn(r[6]); near = nb(can_any.get(r[2], []), o - 3, o + 3)
        fr.append((r[6], r[3], r[8], near, r[5].strip()[:90]))
        print("     %s %-10s %-6s 표준해지±3일=%d  %s" % (r[6], (r[3] or "")[:10], r[8], near, re.sub(r"\s+", " ", r[5].strip())[:95]))
    out["free_cancel"] = fr
    evs = {(r[2], r[6]) for r in free if is_o(r)}
    print("     원공시 %d · 서로 다른 (회사,날) %d" % (sum(1 for r in free if is_o(r)), len(evs)))


def main():
    con = ro(DB)
    rows = con.execute("SELECT rcept_no,pblntf_ty,corp_code,corp_name,corp_cls,report_nm,rcept_dt,rm FROM filing_index").fetchall()
    con.close()
    print("색인 행 %d" % len(rows))
    out = {}

    # ── 1. core: 몸통이 '단일판매공급계약해지' 로 시작 (거래소공시 I) ───────────
    core, core_anyty = [], Counter()
    contains_not_start = []
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        heads, body, sub, auto = my_split(nm)
        if body.startswith("단일판매공급계약해지"):
            core_anyty[ty] += 1
            if ty == "I":
                core.append(dict(rno=rno, cc=cc, name=name, cls=cls, nm=nm, dt=dt, rm=rm or "", heads=heads, hk=kind(heads), body=body, sub=sub, auto=auto))
        elif "공급계약해지" in body or "단일판매" in body and "해지" in body:
            contains_not_start.append((ty, dt, name, nm))
    hk = Counter(r["hk"] for r in core)
    orig = [r for r in core if r["hk"] in ("orig", "attach_add")]
    amend = [r for r in core if r["hk"] == "amend"]
    # 그때 시장: I 공시의 rm 에 든 유/코/넥 (내 식 — 하나만 있을 때)
    def mk(r):
        mm = [k for k in "유코넥" if k in r["rm"]]
        return mm[0] if len(mm) == 1 else "?"
    clean = [r for r in orig if not r["sub"] and mk(r) != "넥"]
    yr_orig = Counter(r["dt"][:4] for r in orig)
    yr_clean = Counter(r["dt"][:4] for r in clean)
    me = {
        "n_all": len(core), "n_orig": len(orig), "n_amend": len(amend), "n_other_head": hk.get("other", 0), "n_attach_add": hk.get("attach_add", 0),
        "n_sub_line": sum(r["sub"] for r in orig), "n_auto": sum(r["auto"] for r in orig),
        "mkt_own_orig": dict(Counter(mk(r) for r in orig if not r["sub"])),
        "n_clean": len(clean), "corps_clean": len({r["cc"] for r in clean}), "event_days_clean": len({(r["cc"], r["dt"]) for r in clean}),
        "yearly_orig": {y: yr_orig.get(y, 0) for y in YEARS}, "yearly_clean": {y: yr_clean.get(y, 0) for y in YEARS},
        "by_ty_any": dict(core_anyty), "heads": dict(Counter("+".join(r["heads"]) for r in core)),
        "raw_titles": Counter(r["nm"].strip() for r in core).most_common(40),
        "mkt_unknown_rows": [(r["rno"], r["name"], r["rm"]) for r in orig if mk(r) == "?"],
    }
    out["core_me"] = me
    print("\n[1] core 독립 집계")
    for k in ("n_all", "n_orig", "n_amend", "n_other_head", "n_attach_add", "n_sub_line", "n_auto", "mkt_own_orig", "n_clean", "corps_clean", "event_days_clean", "by_ty_any", "heads"):
        print("  %-18s %s" % (k, me[k]))
    print("  연도별 원공시     " + " ".join("%s:%d" % (y[2:], me["yearly_orig"][y]) for y in YEARS))
    print("  연도별 깨끗한     " + " ".join("%s:%d" % (y[2:], me["yearly_clean"][y]) for y in YEARS))
    print("  날 제목 종류:")
    for t, n in me["raw_titles"]:
        print("    %5d  %s" % (n, t))
    print("  시장 못 가린 원공시:", me["mkt_unknown_rows"])
    print("  '공급계약해지'가 들었지만 맨 앞이 아닌 제목 %d행:" % len(contains_not_start))
    for x in contains_not_start[:40]:
        print("    ", x)
    out["contains_not_start"] = contains_not_start

    # 조사자 out json 과 대조
    inv = json.load(open(OUT_INV, encoding="utf-8"))["subtypes"]["cancel"]
    cmp_keys = [("n_all", "n_all"), ("n_orig", "n_orig"), ("n_amend", "n_amend"), ("n_sub_line", "n_sub_line"), ("n_auto", "n_auto"),
                ("n_clean", "n_clean"), ("corps_clean", "corps_clean"), ("event_days_clean", "event_days_clean")]
    diffs = []
    print("\n[1-b] 조사자 out json 대조")
    for a, b in cmp_keys:
        d = me[a] - inv[b]
        print("  %-18s 검증 %6d · 조사자 %6d · 차 %d" % (a, me[a], inv[b], d))
        if d:
            diffs.append((a, me[a], inv[b]))
    for y in YEARS:
        d = me["yearly_clean"][y] - inv["yearly_clean"][y]
        if d:
            diffs.append(("yearly_clean_" + y, me["yearly_clean"][y], inv["yearly_clean"][y]))
    print("  연도별 깨끗한 원공시 차이:", [x for x in diffs if x[0].startswith("yearly")] or "없음")
    out["diffs_vs_investigator"] = diffs

    # ── 2. 잘못 걸린 것 볼 자료 ────────────────────────────────────────────
    orig_sorted = sorted(orig, key=lambda r: r["rno"])
    picked = {}
    for seed in (7, 13):
        rnd = random.Random(seed)
        for r in rnd.sample(orig_sorted, 40):
            picked[r["rno"]] = r
    print("\n[2] 눈 대조 표본 (seed 7·13 · 각 40 · 서로 다른 %d행)" % len(picked))
    for r in sorted(picked.values(), key=lambda x: x["dt"]):
        print("  %s %s %-14s %s  rm=%s" % (r["rno"], r["dt"], (r["name"] or "")[:14], r["nm"].strip(), r["rm"]))
    out["eye_sample_n"] = len(picked)
    out["eye_sample"] = [(r["rno"], r["dt"], r["name"], r["nm"].strip(), r["rm"]) for r in sorted(picked.values(), key=lambda x: x["dt"])]

    # 2-b 같은 회사·같은 날 여러 건 / 지주사 줄과 자회사 본인 줄의 이중 집계
    by_cd = defaultdict(list)
    for r in clean:
        by_cd[(r["cc"], r["dt"])].append(r)
    multi = {k: v for k, v in by_cd.items() if len(v) > 1}
    print("\n[2-b] 깨끗한 원공시 중 같은 회사·같은 날 2건 이상: %d일 · %d건" % (len(multi), sum(len(v) for v in multi.values())))
    sub_rows = [r for r in orig if r["sub"]]
    days_clean = defaultdict(set)
    for r in clean:
        days_clean[r["dt"]].add(r["name"])
    same_day_any = sum(1 for r in sub_rows if days_clean.get(r["dt"]))
    print("  자회사 줄 %d건 가운데 같은 날 다른 회사의 깨끗한 해지가 있는 것: %d (이중 집계 '후보' — 이름 대조는 아래)" % (len(sub_rows), same_day_any))
    for r in sub_rows[:80]:
        if days_clean.get(r["dt"]):
            print("    %s %s(지주) ↔ 같은 날 해지 낸 회사 %s" % (r["dt"], r["name"], sorted(days_clean[r["dt"]])[:6]))
    out["multi_same_day"] = {"days": len(multi), "rows": sum(len(v) for v in multi.values())}

    # 2-c rm 표시
    rmc = Counter()
    for r in orig:
        for ch in r["rm"]:
            rmc[ch] += 1
    print("  원공시 rm 글자 분포:", dict(rmc))

    # ── 3. 놓친 것: 낱말로 넓게 훑기(모든 종류) ─────────────────────────────
    print("\n[3] 변형 찾기 — 몸통(내 식) 기준, 표준 해지 제목이 아닌 것만")
    pats = {
        "A 공급/판매/수주/납품/발주/용역/도급/공사 + 해지류": r"(공급|판매|수주|납품|발주|용역|도급|공사|구매|매출|임가공|OEM|ODM|총판|대리점|수출).{0,30}(해지|해제|취소|철회|파기|무효|종료|중단|만료)",
        "B 계약해지류(어떤 계약이든)": r"계약(의)?(해지|해제|취소|파기|무효|종료|만료|철회)",
        "C 단일판매(체결 표준 제목이 아닌 것)": r"단일판매",
        "D 거래중단/거래종료/거래정지(거래처)": r"(거래처|매출처|고객사|납품처).{0,12}(중단|종료|단절|정지|해지)",
        "E 생산/영업/조업 중단·재개": r"(생산|조업|영업|가동|공장).{0,6}(중단|정지|재개|중지)",
        "F 영문": r"(?i)(terminat|cancel|rescission|supply)",
        "G 수주취소/계약취소/발주취소": r"(수주|발주|주문|계약|낙찰)(의)?(취소|철회|무효|해제)",
        "H 불성실 + 공급/판매/수주/단일": r"불성실.*(공급|판매|수주|단일)",
        "I 해지 든 주요사항보고(B)·지분공시(D)": r"해지",
    }
    agg = {k: defaultdict(lambda: [0, set(), "9999", "0000", set()]) for k in pats}
    cp = {k: re.compile(v) for k, v in pats.items()}
    std_new = re.compile(r"^단일판매공급계약(체결|해지)")
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        heads, body, sub, auto = my_split(nm)
        if body.startswith("단일판매공급계약해지"):
            continue
        for k, p in cp.items():
            if k.startswith("C") and std_new.match(body):
                continue
            if k.startswith("I") and ty == "I":
                continue
            if p.search(body):
                a = agg[k][(ty, body)]
                a[0] += 1; a[1].add(cc); a[2] = min(a[2], dt[:4]); a[3] = max(a[3], dt[:4])
                a[4].add(kind(heads))
    res3 = {}
    for k in pats:
        items = sorted(agg[k].items(), key=lambda kv: -kv[1][0])
        tot = sum(v[0] for _, v in items)
        print("\n  ── %s : 몸통 %d종 · 행 %d" % (k, len(items), tot))
        res3[k] = {"bodies": len(items), "rows": tot, "top": [(ty, b, v[0], len(v[1]), v[2], v[3]) for (ty, b), v in items[:400]]}
        for (ty, b), v in items[:int(os.environ.get("TOP", "60"))]:
            print("    %s %5d %4d %s~%s %s" % (ty, v[0], len(v[1]), v[2], v[3], b[:110]))
    out["variants"] = res3

    part2(rows, out)
    with open(OUT_ME, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=list)
    print("\n→ %s" % OUT_ME)


if __name__ == "__main__":
    main()
