# -*- coding: utf-8 -*-
"""v_g05_equity_deal.py — g05(타법인 주식 취득/처분) 독립 검증 (2026-12-28 · 검증자)

atlas_lib 의 classify/stats 를 쓰지 않는다. 원본 색인 kr_events_pilot.db(filing_index)를 읽기 전용으로 열어
제목 쪼개기·분류·집계를 여기서 따로 짠다. DART 호출 0 · 시세 DB 안 엶 · 수익률 계산 없음.

사용(research/kr_events_20261227 에서):
  python -X utf8 atlas/v_g05_equity_deal.py count      # 건수 독립 재계산 + out json 대조
  python -X utf8 atlas/v_g05_equity_deal.py sample     # seed 7·13 표본(눈 대조용)
  python -X utf8 atlas/v_g05_equity_deal.py missed     # 규칙 밖 관련 제목 찾기
  python -X utf8 atlas/v_g05_equity_deal.py ops        # 운영 dart_events.classify 정규식 대조
  python -X utf8 atlas/v_g05_equity_deal.py extra      # 그 밖의 점검(rm=공 · 시장 '?' · 같은 날 겹침 등)
"""
import bisect, json, os, random, re, sqlite3, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
DB = os.path.join(BASE, "kr_events_pilot.db")
OUT = os.path.join(HERE, "out_g05_equity_deal.json")
YEARS = [str(y) for y in range(2016, 2027)]

# ── 내 제목 쪼개기(도구와 다른 방식: 문자 단위로 머리표·꼬리를 벗긴다) ──
_DOTS = "\u00b7\u318d\u30fb\u2027\u2022"
SUB_TAGS = ("(자회사의주요경영사항)", "(종속회사의주요경영사항)")
AUTO_TAG = "(자율공시)"


def norm(s):
    return "".join(ch for ch in (s or "") if not ch.isspace() and ch not in _DOTS)


def split(nm):
    n = norm(nm)
    heads = []
    while n[:1] == "[" and "]" in n:
        j = n.index("]")
        heads.append(n[1:j])
        n = n[j + 1:]
    sub = int(any(t[:-1] in n for t in SUB_TAGS))
    auto = int(AUTO_TAG[:-1] in n)

    def strip_tail(x):
        ch = True
        while ch:
            ch = False
            for t in SUB_TAGS + (AUTO_TAG,):
                if x.endswith(t):
                    x = x[:-len(t)]
                    ch = True
        return x

    n = strip_tail(n)
    if n.startswith("주요사항보고서(") and n.endswith(")"):
        n = strip_tail(n[len("주요사항보고서("):-1])
    return heads, n, sub, auto


def hkind(heads):
    if not heads:
        return "orig"
    if "기재정정" in heads or "첨부정정" in heads:
        return "amend"
    if set(heads) == {"첨부추가"}:
        return "attach_add"
    return "other"


BASE_T = "타법인주식및출자증권"
BAD_ACQ = ("철회", "취소", "해제", "해지", "중단", "정정", "완료", "반환", "이행지체")
BAD_DISP = ("철회", "취소", "해제", "해지", "정정", "완료", "변경", "확정")
BAD_MJR = ("철회", "취소", "해제", "해지")


def my_core(ty, body):
    """내 분류 — 규칙 파일을 읽지 않고 '정의'대로 다시 쓴 것. core 가 아니면 None."""
    if not body.startswith(BASE_T):
        return None
    rest = body[len(BASE_T):]
    if ty == "I":
        if rest.startswith("취득결정"):
            return None if any(w in body for w in BAD_ACQ) else "acq_i"
        if rest.startswith("처분결정"):
            return None if any(w in body for w in BAD_DISP) else "disp_i"
        if rest.startswith("양수결정"):
            return None if any(w in body for w in BAD_MJR) else "acq_i_mjr"
        if rest.startswith("양도결정"):
            return None if any(w in body for w in BAD_MJR) else "disp_i_mjr"
    if ty == "B":
        if rest == "양수결정":
            return "acq_b"
        if rest == "양도결정":
            return "disp_b"
    return None


def load():
    con = sqlite3.connect("file:%s?mode=ro" % DB.replace("\\", "/"), uri=True)
    rows = con.execute("SELECT rcept_no,pblntf_ty,corp_code,corp_name,corp_cls,report_nm,rcept_dt,rm FROM filing_index").fetchall()
    con.close()
    # 그때 시장: I 는 자기 rm, B·D 는 같은 회사의 가장 가까운 앞 I(없으면 맨 처음 I)
    tl = defaultdict(list)
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty == "I":
            ks = [k for k in ("유", "코", "넥") if k in (rm or "")]
            if len(ks) == 1:
                tl[cc].append((dt, rno, ks[0]))
    for cc in tl:
        tl[cc].sort()
    out = []
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        heads, body, sub, auto = split(nm)
        rm = rm or ""
        ks = [k for k in ("유", "코", "넥") if k in rm]
        if ty == "I" and len(ks) == 1:
            mkt = ks[0]
        else:
            lst = tl.get(cc)
            if not lst:
                mkt = "?"
            else:
                i = bisect.bisect_right(lst, (dt, rno, "\uffff"))
                mkt = lst[i - 1][2] if i else lst[0][2]
        out.append(dict(rno=rno, ty=ty, cc=cc, name=name or "", cls=cls or "", nm=nm, dt=dt, rm=rm,
                        heads=heads, hk=hkind(heads), body=body, sub=sub, auto=auto, mkt=mkt))
    return out


def summarize(rs):
    orig = [r for r in rs if r["hk"] in ("orig", "attach_add")]
    amend = sum(1 for r in rs if r["hk"] == "amend")
    clean = [r for r in orig if not r["sub"] and r["mkt"] != "넥"]
    yr = Counter(r["dt"][:4] for r in clean)
    return dict(n_all=len(rs), n_orig=len(orig), n_amend=amend,
                n_other_head=sum(1 for r in rs if r["hk"] == "other"),
                amend_ratio=round(amend / len(orig), 3) if orig else None,
                n_sub_line=sum(1 for r in orig if r["sub"]), n_auto=sum(1 for r in orig if r["auto"]),
                n_clean=len(clean), corps_clean=len({r["cc"] for r in clean}),
                event_days_clean=len({(r["cc"], r["dt"]) for r in clean}),
                yearly_clean={y: yr.get(y, 0) for y in YEARS})


CORE_KEYS = ["acq_i", "disp_i", "acq_b", "disp_b", "acq_i_mjr", "disp_i_mjr"]


def cmd_count(rows):
    by = defaultdict(list)
    for r in rows:
        k = my_core(r["ty"], r["body"])
        if k:
            by[k].append(r)
    theirs = json.load(open(OUT, encoding="utf-8"))
    diffs = []
    res = {}
    for k in CORE_KEYS + ["core_total"]:
        rs = by[k] if k != "core_total" else [r for kk in CORE_KEYS for r in by[kk]]
        mine = summarize(rs)
        res[k] = mine
        th = theirs["core_total"] if k == "core_total" else theirs["subtypes"][k]
        line = []
        for f in ["n_all", "n_orig", "n_amend", "n_other_head", "amend_ratio", "n_sub_line", "n_auto", "n_clean", "corps_clean", "event_days_clean"]:
            a, b = mine[f], th.get(f)
            line.append("%s %s/%s%s" % (f, a, b, "" if a == b else " ★다름"))
            if a != b:
                diffs.append((k, f, a, b))
        for y in YEARS:
            a, b = mine["yearly_clean"][y], th["yearly_clean"][y]
            if a != b:
                diffs.append((k, "yearly_" + y, a, b))
        print("## %s (내 것/조사자)" % k)
        print("  " + " · ".join(line))
        print("  연도별 깨끗한 원공시(내 것): " + " ".join("%s:%d" % (y[2:], mine["yearly_clean"][y]) for y in YEARS))
    print("\n차이 %d건: %s" % (len(diffs), diffs))
    # 유가·코스닥 확인분
    core = [r for kk in CORE_KEYS for r in by[kk]]
    orig = [r for r in core if r["hk"] in ("orig", "attach_add") and not r["sub"]]
    print("자회사 줄 뺀 원공시의 그때 시장:", dict(Counter(r["mkt"] for r in orig)))
    print("유가·코스닥 확인분:", sum(1 for r in orig if r["mkt"] in ("유", "코")))
    # 머리표 종류
    print("core 머리표 분포:", Counter("+".join(r["heads"]) for r in core).most_common(12))
    with open(os.path.join(HERE, "out_v_g05_equity_deal.json"), "w", encoding="utf-8") as f:
        json.dump(dict(mine=res, diffs=diffs), f, ensure_ascii=False, indent=1)
    return by


def cmd_sample(rows):
    by = defaultdict(list)
    for r in rows:
        k = my_core(r["ty"], r["body"])
        if k and r["hk"] in ("orig", "attach_add"):
            by[k].append(r)
    plan = [("acq_i", 7, 30), ("acq_i", 13, 30), ("disp_i", 7, 25), ("disp_i", 13, 15), ("acq_b", 7, 20), ("acq_b", 13, 10),
            ("disp_b", 7, 20), ("disp_b", 13, 10)]
    tot = 0
    for k, seed, n in plan:
        rs = sorted(by[k], key=lambda r: r["rno"])
        pick = random.Random(seed).sample(rs, n)
        tot += n
        print("## %s seed %d — %d행 중 %d" % (k, seed, len(rs), n))
        for r in sorted(pick, key=lambda x: x["dt"]):
            print("  %s %s %s %s sub%d auto%d %-10s | %s | rm=%s" % (r["rno"], r["dt"], r["ty"], r["mkt"], r["sub"], r["auto"], r["name"][:10], r["nm"].strip(), r["rm"]))
    print("표본 합 %d" % tot)
    # core 원공시의 '꼬리 있는 몸통' 전부(표본 밖 전수)
    core_o = [r for k in CORE_KEYS for r in by[k]]
    c = Counter((r["ty"], r["body"]) for r in core_o)
    print("\n## core 원공시 몸통 전체 %d종" % len(c))
    for (ty, b), n in c.most_common():
        print("  %s %5d %s" % (ty, n, b))
    # 원제목(raw) 변형: 쪼개기 전 제목 그대로
    c2 = Counter(re.sub(r"\s+", " ", r["nm"].strip()) for r in core_o)
    print("\n## core 원공시 raw 제목 %d종(상위 40)" % len(c2))
    for t, n in c2.most_common(40):
        print("  %5d %s" % (n, t))


def cmd_missed(rows):
    pats = [
        ("타법인|출자증권", r"타법인|출자증권"),
        ("주식(의)?(취득|처분|양수|양도|인수|매각|매수|매도)", r"주식(의)?(취득|처분|양수|양도|인수|매각|매수|매도)"),
        ("지분(의)?(취득|처분|양수|양도|인수|매각|매입|투자|확보)", r"지분(의)?(취득|처분|양수|양도|인수|매각|매입|투자|확보|출자)"),
        ("경영권|인수|M&A|SPA|주식매매계약|주식양수도", r"경영권|인수|M&A|MOU|SPA|주식매매계약|주식양수도|양수도"),
        ("출자|자회사설립|법인설립|합작|JV", r"출자|자회사설립|법인설립|합작|JV|조인트"),
        ("자회사|종속회사|계열회사|계열사", r"자회사|종속회사|계열회사|계열사"),
        ("영업양수|영업양도|자산양수|자산양도", r"영업(의)?양수|영업(의)?양도|자산(의)?양수|자산(의)?양도|영업양수도|자산양수도"),
        ("사채권|주권관련", r"주권관련|사채권(의)?(취득|처분|양수|양도)"),
        ("영문", r"[A-Za-z]{3,}"),
    ]
    agg = defaultdict(lambda: [0, set(), "9999", "0000"])
    for r in rows:
        key = (r["ty"], r["body"])
        a = agg[key]
        a[0] += 1
        a[1].add(r["cc"])
        y = r["dt"][:4]
        a[2] = min(a[2], y)
        a[3] = max(a[3], y)
    # 조사자 규칙에 안 걸린 몸통만 본다(규칙 파일의 정규식을 그대로 옮겨 걸러 봄 — 분류 재현이 아니라 '밖'을 찾기 위한 것)
    g = json.load(open(os.path.join(HERE, "rules_g05_equity_deal.json"), encoding="utf-8"))

    def in_rules(ty, body):
        for st in g["subtypes"]:
            if ty not in st.get("ty", ["B", "I", "D"]):
                continue
            if any(re.search(p, body) for p in st.get("include", [])) and not any(re.search(p, body) for p in st.get("exclude", [])):
                return st["key"]
        return None

    for label, p in pats:
        pat = re.compile(p)
        hit = [(k, v) for k, v in agg.items() if pat.search(k[1]) and not in_rules(*k)]
        hit.sort(key=lambda kv: -kv[1][0])
        print("\n## [%s] 규칙 밖 몸통 %d종 · 행 %d" % (label, len(hit), sum(v[0] for _, v in hit)))
        for (ty, body), v in hit[:int(sys.argv[2]) if len(sys.argv) > 2 else 45]:
            print("  %s %6d %5d %s~%s %s" % (ty, v[0], len(v[1]), v[2], v[3], body[:110]))
    # 종류별 분포: '타법인' 이 든 제목이 D 에 있는가
    print("\n종류별 '타법인' 행:", dict(Counter(r["ty"] for r in rows if "타법인" in r["body"])))
    print("종류별 '출자' 행:", dict(Counter(r["ty"] for r in rows if "출자" in r["body"])))


def cmd_ops(rows):
    # 운영 dart_events.py 의 classify() 를 '읽어서' 그 정규식 문자열을 그대로 가져온다(모듈 import 는 하지 않는다 — 부작용 방지).
    src = open(os.path.join(os.path.dirname(os.path.dirname(BASE)), "dart_events.py"), encoding="utf-8").read()
    i = src.find("def classify")
    print(src[i:i + 2600])


def cmd_extra(rows):
    core = [r for r in rows if my_core(r["ty"], r["body"])]
    # 1) B 취득결정·처분결정(조사자가 noise 로 뺀 것) 의 rm·cls·시장
    for nm in ("취득결정", "처분결정"):
        rs = [r for r in rows if r["ty"] == "B" and r["body"] == BASE_T + nm]
        print("B %s: 행 %d · rm %s · cls %s · mkt %s · 회사 %d" % (nm, len(rs), dict(Counter(r["rm"] for r in rs)), dict(Counter(r["cls"] for r in rs)),
                                                             dict(Counter(r["mkt"] for r in rs)), len({r["cc"] for r in rs})))
        orig = [r for r in rs if r["hk"] in ("orig", "attach_add")]
        print("   원공시 %d · 연도 %s" % (len(orig), dict(sorted(Counter(r["dt"][:4] for r in orig).items()))))
        listed = [r for r in orig if r["mkt"] in ("유", "코")]
        print("   원공시 중 그때 시장 유·코 %d · 그 회사들 %s" % (len(listed), Counter(r["name"] for r in listed).most_common(12)))
    # 2) core B 의 rm 분포
    for k in ("acq_b", "disp_b"):
        rs = [r for r in core if my_core(r["ty"], r["body"]) == k]
        print("%s rm 분포 %s" % (k, Counter(r["rm"] for r in rs).most_common(8)))
    # 3) core I 의 rm 분포
    for k in ("acq_i", "disp_i"):
        rs = [r for r in core if my_core(r["ty"], r["body"]) == k and r["hk"] in ("orig", "attach_add")]
        print("%s 원공시 rm 분포 %s" % (k, Counter(r["rm"] for r in rs).most_common(10)))
    # 4) 같은 회사·같은 날 같은 subtype 원공시가 여럿
    for k in ("acq_i", "disp_i", "acq_b", "disp_b"):
        rs = [r for r in core if my_core(r["ty"], r["body"]) == k and r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] != "넥"]
        c = Counter((r["cc"], r["dt"]) for r in rs)
        print("%s 깨끗한 원공시 %d · (회사,날) %d · 같은 날 2건 이상인 날 %d(최대 %d)" % (k, len(rs), len(c), sum(1 for v in c.values() if v > 1), max(c.values())))
    # 5) B↔I 같은 날·±3일 겹침 독립 재계산(유·코 본줄 원공시)
    import datetime as dtm

    def d(s):
        return dtm.date(int(s[:4]), int(s[4:6]), int(s[6:8]))

    def clean(k, mk=("유", "코")):
        return [r for r in core if my_core(r["ty"], r["body"]) == k and r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] in mk]

    for kb, ki in (("acq_b", "acq_i"), ("disp_b", "disp_i"), ("disp_b", "acq_i"), ("acq_b", "disp_i")):
        bi = defaultdict(list)
        for r in clean(ki):
            bi[r["cc"]].append(d(r["dt"]))
        B = clean(kb)
        for w in (0, 1, 3, 7):
            n = sum(1 for r in B if any(abs((x - d(r["dt"])).days) <= w for x in bi.get(r["cc"], [])))
            print("%s %d건 ↔ %s ±%d일: %d (%.1f%%)" % (kb, len(B), ki, w, n, 100.0 * n / len(B)))
    # 6) acq_b 같은 날 유증/CB/BW/EB
    dil = defaultdict(list)
    pat = re.compile(r"^(유상증자결정|전환사채권발행결정|신주인수권부사채권발행결정|교환사채권발행결정)")
    for r in rows:
        if r["hk"] in ("orig", "attach_add") and not r["sub"] and pat.search(r["body"]):
            dil[r["cc"]].append(d(r["dt"]))
    for k in ("acq_b", "acq_i", "disp_b", "disp_i"):
        B = clean(k)
        for w in (0, 30):
            n = sum(1 for r in B if any(abs((x - d(r["dt"])).days) <= w for x in dil.get(r["cc"], [])))
            print("%s %d건 ↔ 유증·CB·BW·EB ±%d일: %d (%.1f%%)" % (k, len(B), w, n, 100.0 * n / len(B)))
    # 7) 접수번호 날짜 ≠ 접수일
    for k in ("acq_i", "acq_b"):
        rs = [r for r in core if my_core(r["ty"], r["body"]) == k]
        print("%s 접수번호 앞 8자리 ≠ 접수일: %d / %d" % (k, sum(1 for r in rs if r["rno"][:8] != r["dt"]), len(rs)))
    # 8) I 공시가 한 건도 없는 회사의 core B
    has_i = {r["cc"] for r in rows if r["ty"] == "I"}
    for k in ("acq_b", "disp_b"):
        rs = [r for r in core if my_core(r["ty"], r["body"]) == k and r["hk"] in ("orig", "attach_add")]
        no = [r for r in rs if r["cc"] not in has_i]
        print("%s 원공시 %d 중 거래소공시가 한 건도 없는 회사 %d건 · cls %s" % (k, len(rs), len(no), dict(Counter(r["cls"] for r in no))))
    # 9) 시장 '?'가 아닌데 B 접수일이 그 회사 첫 I 공시보다 앞(상장 전 공시일 수 있음)
    first_i = {}
    for r in rows:
        if r["ty"] == "I":
            if r["cc"] not in first_i or r["dt"] < first_i[r["cc"]]:
                first_i[r["cc"]] = r["dt"]
    last_i = {}
    for r in rows:
        if r["ty"] == "I":
            if r["cc"] not in last_i or r["dt"] > last_i[r["cc"]]:
                last_i[r["cc"]] = r["dt"]
    for k in ("acq_b", "disp_b"):
        rs = clean(k)
        pre = [r for r in rs if r["dt"] < first_i.get(r["cc"], "0")]
        post = [r for r in rs if r["dt"] > last_i.get(r["cc"], "9") and (d(r["dt"]) - d(last_i[r["cc"]])).days > 180]
        pre180 = [r for r in pre if (d(first_i[r["cc"]]) - d(r["dt"])).days > 180]
        print("%s 유·코 깨끗한 원공시 %d 중 첫 거래소공시보다 앞 %d(180일 넘게 앞 %d) · 마지막 거래소공시보다 180일 넘게 뒤 %d" % (k, len(rs), len(pre), len(pre180), len(post)))


def cmd_more(rows):
    import datetime as dtm

    def d(s):
        return dtm.date(int(s[:4]), int(s[4:6]), int(s[6:8]))

    core = [(my_core(r["ty"], r["body"]), r) for r in rows]
    core = [(k, r) for k, r in core if k]
    # a) [첨부추가] 가 원공시와 따로 한 행으로 또 있는가(이중 집계 여부)
    by_cc = defaultdict(list)
    for k, r in core:
        by_cc[(r["cc"], k)].append(r)
    aa = [(k, r) for k, r in core if r["hk"] == "attach_add"]
    dup = {0: 0, 3: 0, 30: 0}
    ex = []
    for k, r in aa:
        others = [o for o in by_cc[(r["cc"], k)] if o["hk"] == "orig"]
        for w in dup:
            if any(0 <= (d(r["dt"]) - d(o["dt"])).days <= w for o in others):
                dup[w] += 1
        if any(0 <= (d(r["dt"]) - d(o["dt"])).days <= 3 for o in others) and len(ex) < 8:
            ex.append((r["rno"], r["dt"], r["name"], [(o["rno"], o["dt"]) for o in others if 0 <= (d(r["dt"]) - d(o["dt"])).days <= 3]))
    print("a) core [첨부추가] %d행 · 같은 회사·같은 종류의 머리표 없는 원공시가 앞 0일/3일/30일 안에 또 있는 것 %s" % (len(aa), dup))
    for e in ex:
        print("     ", e)
    # 견줌: 머리표 없는 원공시끼리 같은 회사·같은 종류가 0~3일 안에 또 있는 비율
    oo = [(k, r) for k, r in core if r["hk"] == "orig"]
    n = 0
    for k, r in oo:
        if any(o is not r and 0 <= (d(r["dt"]) - d(o["dt"])).days <= 3 and o["rno"] < r["rno"] for o in by_cc[(r["cc"], k)] if o["hk"] == "orig"):
            n += 1
    print("   견줌: 머리표 없는 원공시 %d 중 같은 회사·종류의 다른 원공시가 앞 0~3일 안에 있는 것 %d (%.1f%%)" % (len(oo), n, 100.0 * n / len(oo)))

    # b) '타법인주식및출자증권' 으로 시작하는데 core 가 아닌 몸통 전부
    c = Counter((r["ty"], r["body"]) for r in rows if r["body"].startswith(BASE_T) and not my_core(r["ty"], r["body"]))
    print("\nb) '타법인주식및출자증권…' 인데 core 밖 %d종 · %d행" % (len(c), sum(c.values())))
    for (ty, b), v in c.most_common():
        print("   %s %5d %s" % (ty, v, b))

    # c) 운영 dart_events.EVENT_PATTERNS 를 소스에서 그대로 읽어(모듈 import 안 함) core raw 제목에 건다
    src = open(os.path.join(os.path.dirname(os.path.dirname(BASE)), "dart_events.py"), encoding="utf-8").read()
    blk = src[src.index("EVENT_PATTERNS = ["):src.index("def classify")]
    pats = re.findall(r'\("([^"]+)",\s*"([a-z_]+)"\)', blk)
    print("\nc) 운영 패턴 %d개: %s" % (len(pats), pats))

    def ops(nm):
        for p, t in pats:
            if re.search(p, nm or ""):
                return t
        return None

    for label, sel in (("core B", lambda k, r: r["ty"] == "B"), ("core I", lambda k, r: r["ty"] == "I")):
        hit = [(ops(r["nm"]), r["nm"].strip()) for k, r in core if sel(k, r) and ops(r["nm"])]
        print("   %s %d행 중 운영 classify 가 잡는 것 %d %s" % (label, sum(1 for k, r in core if sel(k, r)), len(hit), hit[:5]))
    nz = [r for r in rows if r["ty"] == "B" and r["body"] in (BASE_T + "취득결정", BASE_T + "처분결정")]
    print("   noise B(취득·처분결정) %d행 중 %d" % (len(nz), sum(1 for r in nz if ops(r["nm"]))))

    # d) 취득결정(I) 가운데 꼬리가 붙은 행
    acq = [r for k, r in core if k == "acq_i"]
    tail = [r for r in acq if r["body"] != BASE_T + "취득결정"]
    print("\nd) acq_i %d행 중 몸통에 꼬리가 붙은 것 %d행(원공시 %d)" % (len(acq), len(tail), sum(1 for r in tail if r["hk"] in ("orig", "attach_add"))))

    # e) 겹침 합친 사건 수(유·코 본줄 원공시 · 회사·방향별 · 첫날에서 3일 안은 한 사건)
    def cluster(keys):
        ev = defaultdict(list)
        for k, r in core:
            if k in keys and r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] in ("유", "코"):
                ev[r["cc"]].append((d(r["dt"]), r["ty"]))
        n_ev, n_row, kinds = 0, 0, Counter()
        for cc, lst in ev.items():
            lst.sort()
            n_row += len(lst)
            start, tys = None, set()
            for dd, ty in lst:
                if start is None or (dd - start).days > 3:
                    if start is not None:
                        kinds["+".join(sorted(tys))] += 1
                    start, tys = dd, set()
                    n_ev += 1
                tys.add(ty)
            kinds["+".join(sorted(tys))] += 1
        return n_row, n_ev, dict(kinds), len(ev)

    print("\ne) 취득 합친 사건:", cluster(("acq_i", "acq_b", "acq_i_mjr")))
    print("   처분 합친 사건:", cluster(("disp_i", "disp_b", "disp_i_mjr")))

    # f) 정지 시작 공시가 당일~3일 안
    halt = defaultdict(list)
    for r in rows:
        if r["ty"] == "I" and r["body"].startswith("주권매매거래정지") and not r["body"].startswith(("주권매매거래정지해제", "주권매매거래정지기간변경")) and r["hk"] in ("orig", "attach_add"):
            halt[r["cc"]].append((d(r["dt"]), r["body"]))
    for kk in ("acq_b", "acq_i", "disp_b", "disp_i"):
        rs = [r for k, r in core if k == kk and r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] in ("유", "코")]
        hit = [(r, [b for dd, b in halt.get(r["cc"], []) if 0 <= (dd - d(r["dt"])).days <= 3]) for r in rs]
        hit = [(r, b) for r, b in hit if b]
        pre = sum(1 for r in rs if any(-3 <= (dd - d(r["dt"])).days < 0 for dd, b in halt.get(r["cc"], [])))
        print("f) %s %d건 중 정지 시작 공시가 당일~3일 안 %d(%.1f%%) · 사유 %s · (앞 3일 안에 정지 시작 %d)" % (
            kk, len(rs), len(hit), 100.0 * len(hit) / len(rs), Counter(re.sub(r"^주권매매거래정지", "", b[0])[:14] for r, b in hit).most_common(4), pre))

    # g) 공시 때 이미 정지 중이었을 가늠: 가장 가까운 앞 '정지 시작'이 가장 가까운 앞 '정지해제'보다 뒤
    rel = defaultdict(list)
    for r in rows:
        if r["ty"] == "I" and r["body"].startswith("주권매매거래정지해제") and r["hk"] in ("orig", "attach_add"):
            rel[r["cc"]].append(d(r["dt"]))
    for kk in ("acq_b", "acq_i", "disp_b", "disp_i"):
        rs = [r for k, r in core if k == kk and r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] in ("유", "코")]
        n = 0
        for r in rs:
            dd = d(r["dt"])
            hs = [x for x, b in halt.get(r["cc"], []) if x < dd]
            if not hs:
                continue
            h = max(hs)
            rl = [x for x in rel.get(r["cc"], []) if h <= x <= dd]
            if not rl and (dd - h).days <= 730:
                n += 1
        print("g) %s %d건 중 공시일에 '정지 시작 뒤 해제 공시 없음'(2년 안) %d (%.1f%%) — 제목만의 가늠" % (kk, len(rs), n, 100.0 * n / len(rs)))

    # h) 이름으로 본 금융·투자·리츠·스팩(취득이 본업일 수 있는 회사)
    fin = re.compile(r"리츠|스팩|기업인수목적|증권|금융지주|캐피탈|인베스트|창업투자|창투|벤처|자산운용|은행|보험|생명|화재|카드|저축|파트너스|홀딩스|지주")
    fin2 = re.compile(r"리츠|스팩|기업인수목적|증권|금융지주|캐피탈|인베스트|창업투자|창투|벤처투자|자산운용|은행|보험|생명|화재|카드|저축")
    for kk in ("acq_i", "disp_i", "acq_b", "disp_b"):
        rs = [r for k, r in core if k == kk and r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] in ("유", "코")]
        print("h) %s %d건 중 이름에 금융·투자·리츠 낱말 %d(%.1f%%) · 홀딩스·지주까지 %d(%.1f%%) — 이름은 '지금 값'" % (
            kk, len(rs), sum(1 for r in rs if fin2.search(r["name"])), 100.0 * sum(1 for r in rs if fin2.search(r["name"])) / len(rs),
            sum(1 for r in rs if fin.search(r["name"])), 100.0 * sum(1 for r in rs if fin.search(r["name"])) / len(rs)))

    # i) B 접수번호 날짜 < 접수일(다음 영업일로 넘어간 것) 과 요일
    for kk in ("acq_b", "disp_b"):
        rs = [r for k, r in core if k == kk and r["hk"] in ("orig", "attach_add")]
        late = [r for r in rs if r["rno"][:8] != r["dt"]]
        gap = Counter((d(r["dt"]) - d(r["rno"][:8])).days for r in late)
        print("i) %s 원공시 %d 중 접수번호 날짜 ≠ 접수일 %d(%.1f%%) · 날짜 차 %s" % (kk, len(rs), len(late), 100.0 * len(late) / len(rs), dict(sorted(gap.items()))))
    allb = [r for r in rows if r["ty"] == "B"]
    print("   B 전체 %d 중 ≠ %d · I 전체 중 ≠ %d · D 전체 중 ≠ %d" % (len(allb), sum(1 for r in allb if r["rno"][:8] != r["dt"]),
                                                          sum(1 for r in rows if r["ty"] == "I" and r["rno"][:8] != r["dt"]),
                                                          sum(1 for r in rows if r["ty"] == "D" and r["rno"][:8] != r["dt"])))

    # j) noise B(공정위) 가운데 그때 시장이 유·코로 붙은 원공시 — 상장 전 것인가
    first_i = {}
    for r in rows:
        if r["ty"] == "I" and (r["cc"] not in first_i or r["dt"] < first_i[r["cc"]]):
            first_i[r["cc"]] = r["dt"]
    nz = [r for r in rows if r["ty"] == "B" and r["body"] in (BASE_T + "취득결정", BASE_T + "처분결정") and r["hk"] in ("orig", "attach_add") and r["mkt"] in ("유", "코")]
    pre = [r for r in nz if r["dt"] < first_i[r["cc"]]]
    print("\nj) noise B 원공시 중 그때 시장 유·코 %d · 그 회사 첫 거래소공시보다 앞(상장 전으로 보임) %d · 뒤 %d" % (len(nz), len(pre), len(nz) - len(pre)))
    for r in nz:
        if r["dt"] >= first_i[r["cc"]]:
            print("     ", r["rno"], r["dt"], r["name"], r["cls"], r["rm"], "첫 I", first_i[r["cc"]])

    # k) 자유 제목(투자판단·기타경영사항·공정공시)에 남의 회사 지분 거래가 든 것 — 규칙 밖
    g = json.load(open(os.path.join(HERE, "rules_g05_equity_deal.json"), encoding="utf-8"))

    def in_rules(ty, body):
        for st in g["subtypes"]:
            if ty not in st.get("ty", ["B", "I", "D"]):
                continue
            if any(re.search(p, body) for p in st.get("include", [])) and not any(re.search(p, body) for p in st.get("exclude", [])):
                return st["key"]
        return None

    free = re.compile(r"^(투자판단관련주요경영사항|기타(주요)?경영사항|수시공시의무관련사항)")
    deal = re.compile(r"(지분|주식|출자|구주|경영권|자회사|종속회사|계열회사|법인).{0,12}(취득|인수|매입|양수|매각|처분|양도|투자|설립)|주식매매계약|주식양수도|M&A|인수.{0,6}(계약|결정|양해각서|MOU)|매각.{0,6}(계약|결정|양해각서|MOU|우선협상)")
    own = re.compile(r"최대주주|자기주식|자사주|주식매수청구|주식매수선택권|스톡옵션|가처분|신주인수권|전환사채|유상증자|특허|임상|공급계약|소송|보호예수")
    cc = Counter()
    for r in rows:
        if r["ty"] == "I" and free.search(r["body"]) and deal.search(r["body"]) and not own.search(r["body"]) and not in_rules(r["ty"], r["body"]):
            cc[r["body"]] += 1
    print("\nk) 자유 제목 가운데 남의 회사 지분·법인 거래로 읽히는 규칙 밖 몸통 %d종 · %d행(낱말 걸기 — 거칠다)" % (len(cc), sum(cc.values())))
    for b, v in cc.most_common(45):
        print("   %4d %s" % (v, b[:120]))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "count"
    rows = load()
    print("색인 %d행 · 종류 %s" % (len(rows), dict(Counter(r["ty"] for r in rows))))
    {"count": cmd_count, "sample": cmd_sample, "missed": cmd_missed, "ops": cmd_ops, "extra": cmd_extra, "more": cmd_more}[cmd](rows)
