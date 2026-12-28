# -*- coding: utf-8 -*-
"""v_g01_earnings.py — g01_earnings(영업실적 공정공시) 독립 검증 (2026-12-28 · 검증자)

지키는 것: 바깥 호출 0건 · 시세 DB 를 열지 않음 · 원본 색인 kr_events_pilot.db 를 읽기 전용(mode=ro)으로만 연다.
atlas_lib 의 classify/stats/split_title 을 쓰지 않는다 — 제목 쪼개기와 세기를 여기서 따로 짰다.
(atlas_lib 는 맨 끝 '대조' 단계에서 out json 을 읽을 때도 import 하지 않는다 — json 파일만 읽는다.)

실행(이 폴더의 위 폴더에서):  python -X utf8 atlas/v_g01_earnings.py [part]
  part = count(기본) · variants · sample · overlap · extra
"""
import json, os, random, re, sqlite3, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DB = os.path.join(ROOT, "kr_events_pilot.db").replace("\\", "/")
OUT = os.path.join(HERE, "out_g01_earnings.json")
YEARS = [str(y) for y in range(2016, 2027)]


def ro():
    return sqlite3.connect("file:%s?mode=ro" % DB, uri=True)


HEAD = re.compile(r"^\s*\[([^\]]*)\]")
WS = re.compile(r"\s+")
DOTS = "\u00b7\u318d\u30fb\u2027\u2022\u2219\u22c5\uff65"


def my_split(nm):
    """제목 → (머리표 목록, 공백·가운뎃점 없는 나머지). atlas_lib.split_title 과 따로 짬(끝 꼬리를 떼지 않는다)."""
    s = nm or ""
    heads = []
    while True:
        m = HEAD.match(s)
        if not m:
            break
        heads.append(WS.sub("", m.group(1)))
        s = s[m.end():]
    s = WS.sub("", s)
    for ch in DOTS:
        s = s.replace(ch, "")
    return heads, s


def kind(heads):
    if not heads:
        return "orig"
    if any(h in ("기재정정", "첨부정정") for h in heads):
        return "amend"
    if all(h == "첨부추가" for h in heads):
        return "attach_add"
    return "other"


CONSOL = "연결재무제표기준영업(잠정)실적(공정공시)"
SEP = "영업(잠정)실적(공정공시)"
MONTHLY = re.compile(r"^\((월별|monthly)\)")
SUBLINE = ("자회사의주요경영사항", "종속회사의주요경영사항")


def my_class(rest):
    """core 두 갈래 + 월별. 그 밖은 None."""
    if rest.startswith(CONSOL):
        tail = rest[len(CONSOL):]
        return "prelim_monthly" if MONTHLY.match(tail) else "prelim_consol"
    if rest.startswith(SEP):
        tail = rest[len(SEP):]
        return "prelim_monthly" if MONTHLY.match(tail) else "prelim_sep"
    return None


def mkt_of(rm):
    mm = [k for k in "유코넥" if k in (rm or "")]
    return mm[0] if len(mm) == 1 else "?"


def load():
    c = ro()
    rows = c.execute("SELECT rcept_no, pblntf_ty, corp_code, corp_name, corp_cls, report_nm, rcept_dt, rm FROM filing_index").fetchall()
    c.close()
    return rows


def summarize(rs):
    """rs: dict 목록(hk, sub, mkt, cc, dt)."""
    hk = Counter(r["hk"] for r in rs)
    orig = [r for r in rs if r["hk"] in ("orig", "attach_add")]
    clean = [r for r in orig if not r["sub"] and r["mkt"] != "넥"]
    yr = Counter(r["dt"][:4] for r in clean)
    pc = Counter(r["cc"] for r in clean)
    top = sorted(pc.values(), reverse=True)
    return {
        "n_all": len(rs), "n_orig": len(orig), "n_attach_add": hk.get("attach_add", 0), "n_amend": hk.get("amend", 0),
        "n_other_head": hk.get("other", 0), "amend_ratio": round(hk.get("amend", 0) / len(orig), 3) if orig else None,
        "n_sub_line": sum(1 for r in orig if r["sub"]),
        "n_clean": len(clean), "corps_clean": len(pc), "event_days_clean": len({(r["cc"], r["dt"]) for r in clean}),
        "yearly_clean": {y: yr.get(y, 0) for y in YEARS},
        "mkt": dict(Counter(r["mkt"] for r in orig if not r["sub"])),
        "share_2026": round(yr.get("2026", 0) / len(clean), 3) if clean else None,
        "top10": round(sum(top[:10]) / len(clean), 3) if clean else None,
        "ty": dict(Counter(r["ty"] for r in rs)),
    }


def classify_all(rows):
    got = defaultdict(list)
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        heads, rest = my_split(nm)
        k = my_class(rest)
        if not k:
            continue
        got[k].append({"rno": rno, "ty": ty, "cc": cc, "name": name, "cls": cls, "nm": nm, "dt": dt, "rm": rm,
                       "hk": kind(heads), "heads": heads, "rest": rest,
                       "sub": 1 if any(t in rest for t in SUBLINE) else 0, "mkt": mkt_of(rm)})
    return got


def part_count(rows):
    got = classify_all(rows)
    mine = {k: summarize(v) for k, v in got.items()}
    mine["core_total"] = summarize(got["prelim_consol"] + got["prelim_sep"])
    with open(OUT, encoding="utf-8") as f:
        theirs = json.load(f)
    tmap = dict(theirs["subtypes"])
    tmap["core_total"] = theirs["core_total"]
    fields = ["n_all", "n_orig", "n_attach_add", "n_amend", "n_other_head", "amend_ratio", "n_sub_line", "n_clean", "corps_clean", "event_days_clean"]
    ndiff = 0
    for k in ["prelim_consol", "prelim_sep", "core_total", "prelim_monthly"]:
        m, t = mine[k], tmap[k]
        print("## %s" % k)
        for f_ in fields:
            flag = "" if m[f_] == t[f_] else "   <-- 다름"
            ndiff += 1 if flag else 0
            print("  %-18s 내 것 %-8s 조사자 %-8s%s" % (f_, m[f_], t[f_], flag))
        for y in YEARS:
            if m["yearly_clean"][y] != t["yearly_clean"][y]:
                ndiff += 1
                print("  연도 %s 내 것 %d 조사자 %d   <-- 다름" % (y, m["yearly_clean"][y], t["yearly_clean"][y]))
        print("  연도별(내 것):", " ".join("%s:%d" % (y[2:], m["yearly_clean"][y]) for y in YEARS))
        print("  그때 시장(내 것):", m["mkt"], "· 조사자:", t.get("mkt_then_own_orig"), "· 종류:", m["ty"])
        print("  2026 비중 %s/%s · 상위10 %s/%s" % (m["share_2026"], t.get("share_2026"), m["top10"], t.get("top10_corp_share")))
    print("\n차이 난 칸 수: %d" % ndiff)
    # 머리표 종류 전부
    hc = Counter("+".join(r["heads"]) for k in ("prelim_consol", "prelim_sep") for r in got[k])
    print("머리표 분포(core):", hc.most_common())
    # rm 분포
    print("rm 분포(core):", Counter(r["rm"] for k in ("prelim_consol", "prelim_sep") for r in got[k]).most_common())
    # 정정 856(자회사 줄·코넥스 뺀 정정) 확인
    am = [r for k in ("prelim_consol", "prelim_sep") for r in got[k] if r["hk"] == "amend"]
    print("정정 전체 %d · 자회사 줄·코넥스 뺀 정정 %d" % (len(am), sum(1 for r in am if not r["sub"] and r["mkt"] != "넥")))
    # 같은 날 연결+별도
    core_clean = [r for k in ("prelim_consol", "prelim_sep") for r in got[k] if r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] != "넥"]
    d = defaultdict(set)
    for k in ("prelim_consol", "prelim_sep"):
        for r in got[k]:
            if r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] != "넥":
                d[(r["cc"], r["dt"])].add(k)
    print("같은 날 연결·별도 둘 다 (회사,날): %d · 전체 사건일 %d" % (sum(1 for v in d.values() if len(v) == 2), len(d)))
    # 같은 (회사,날,갈래)에 원공시 2건 이상
    dd = Counter((r["cc"], r["dt"], "c" if r["rest"].startswith(CONSOL) else "s") for r in core_clean)
    print("같은 회사·날·갈래에 원공시 2건 이상인 묶음: %d (남는 행 %d)" % (sum(1 for v in dd.values() if v > 1), sum(v - 1 for v in dd.values() if v > 1)))
    # 기간별
    a = sum(1 for r in core_clean if "20160101" <= r["dt"] <= "20230331")
    b = sum(1 for r in core_clean if r["dt"][:4] <= "2022")
    print("깨끗한 원공시 2016-01~2023-03: %d · 2016~2022: %d" % (a, b))
    w = [r for k in ("prelim_consol", "prelim_sep") for r in got[k] if "20230403" <= r["dt"] <= "20261002"]
    print("2023-04-03~2026-10-02 core 전 행 %d · 회사 %d | 원공시만 %d · 깨끗한 원공시 %d" % (
        len(w), len({r["cc"] for r in w}), sum(1 for r in w if r["hk"] in ("orig", "attach_add")),
        sum(1 for r in w if r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] != "넥")))
    return got


def part_variants(rows):
    """규칙이 놓쳤을 만한 변형: 정규화한 제목에 낱말이 들었는데 core/월별이 아닌 것."""
    pats = {
        "잠정": re.compile(r"잠정"),
        "영업실적": re.compile(r"영업실적"),
        "실적": re.compile(r"실적"),
        "공정공시": re.compile(r"공정공시"),
        "손익구조": re.compile(r"손익구조"),
        "결산": re.compile(r"결산"),
        "가결산|속보|어닝|earning|preliminary|guidance|IR|NDR": re.compile(r"가결산|속보|어닝|earning|preliminary|guidance|NDR", re.I),
        "매출액": re.compile(r"매출액"),
        "분기|반기": re.compile(r"[0-9]분기|반기|사업연도"),
    }
    by = {k: Counter() for k in pats}
    tyc = {k: Counter() for k in pats}
    full_width = Counter()
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        heads, rest = my_split(nm)
        if my_class(rest):
            continue
        if "（" in (nm or "") or "）" in (nm or ""):
            full_width[rest] += 1
        for k, p in pats.items():
            if p.search(rest):
                by[k][(ty, rest)] += 1
                tyc[k][ty] += 1
    for k in pats:
        print("\n### 낱말 '%s' — core·월별 밖 몸통 %d종 · 행 %d · 종류 %s" % (k, len(by[k]), sum(by[k].values()), dict(tyc[k])))
        for (ty, rest), n in by[k].most_common(45):
            print("  %s %6d %s" % (ty, n, rest))
    print("\n전각 괄호가 든 제목:", full_width.most_common(10))


def part_sample(rows, seeds=(7, 13), n=40):
    got = classify_all(rows)
    for key, seed in (("prelim_consol", seeds[0]), ("prelim_sep", seeds[1])):
        rs = [r for r in got[key] if r["hk"] in ("orig", "attach_add")]
        rs.sort(key=lambda r: r["rno"], reverse=True)   # 조사자와 다른 차례
        rnd = random.Random(seed * 1000 + 17)
        pick = rnd.sample(rs, n)
        # 그 회사가 같은 분기 창에 낸 사건일 수(월별 수치 냄새)
        days = defaultdict(set)
        for r in got["prelim_consol"] + got["prelim_sep"]:
            if r["hk"] in ("orig", "attach_add") and not r["sub"]:
                y, m = int(r["dt"][:4]), int(r["dt"][4:6])
                q = (y, (m - 1) // 3)
                days[(r["cc"], q)].add(r["dt"])
        print("## %s — 원공시 %d행 중 %d (seed %d)" % (key, len(rs), n, seed))
        for r in sorted(pick, key=lambda x: x["dt"]):
            y, m = int(r["dt"][:4]), int(r["dt"][4:6])
            nd = len(days.get((r["cc"], (y, (m - 1) // 3)), ()))
            print("  %s %s %s sub=%d 달력분기 사건일=%d %-14s | %s | rm=%s" % (r["rno"], r["dt"], r["mkt"], r["sub"], nd, (r["name"] or "")[:14], (r["nm"] or "").strip(), r["rm"]))


def _d(s):
    import datetime as dt
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def _qend(day):
    """접수일보다 앞선 가장 가까운 분기 말(조사자와 같은 뜻 · 따로 짬)."""
    import datetime as dt
    y, m = day.year, day.month
    ends = [dt.date(y - 1, 12, 31), dt.date(y, 3, 31), dt.date(y, 6, 30), dt.date(y, 9, 30), dt.date(y, 12, 31)]
    best = None
    for e in ends:
        if e < day:
            best = e
    return best


def _med(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else None


OPS = ["유무상증자", "유상증자", "무상증자", "전환사채", "신주인수권부사채", "교환사채", "감자", "주식소각",
       "자기주식.{0,6}취득", "자기주식.{0,6}처분", r"주식\s*분할", r"주식\s*병합"]   # dart_events.py EVENT_PATTERNS 를 읽고 옮겨 적음(import 안 함)


def part_extra(rows):
    import datetime as dt
    got = classify_all(rows)
    core_all = got["prelim_consol"] + got["prelim_sep"]
    clean = [r for r in core_all if r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] != "넥"]
    days = {(r["cc"], r["dt"]) for r in clean}
    print("[1] 깨끗한 원공시 %d · 사건일 %d" % (len(clean), len(days)))

    # 회사·분기
    win = defaultdict(list)
    for cc, day in days:
        win[(cc, _qend(_d(day)))].append(day)
    for k in win:
        win[k].sort()
    q4 = [k for k in win if k[1].month == 12]
    q13 = [k for k in win if k[1].month != 12]
    print("[2] 회사·분기 %d (1~3분기 %d · 4분기 %d) · 첫 사건일 밖의 사건일 %d" % (len(win), len(q13), len(q4), sum(len(v) - 1 for v in win.values())))
    lag13 = [(_d(win[k][0]) - k[1]).days for k in q13]
    lag4 = [(_d(win[k][0]) - k[1]).days for k in q4]
    print("    분기 말 뒤 며칠(중앙): 1~3분기 %s · 4분기 %s | 1~3분기 마감(45일)보다 14일 이상 앞 %.1f%% · 7일 이상 %.1f%% · 마감 뒤 %d" % (
        _med(lag13), _med(lag4), 100 * sum(1 for x in lag13 if 45 - x >= 14) / len(lag13), 100 * sum(1 for x in lag13 if 45 - x >= 7) / len(lag13), sum(1 for x in lag13 if x > 45)))
    # 월별형
    pcq = defaultdict(list)
    for (cc, q), v in win.items():
        pcq[cc].append(len(v))
    ml = {cc for cc, v in pcq.items() if len(v) >= 4 and sorted(v)[len(v) // 2] >= 3}
    nm = {r["cc"]: r["name"] for r in clean}
    print("[3] 월별형(분기 창 사건일 중앙 3 이상 · 창 4개 이상) 회사 %d · 깨끗한 원공시 %d (%.1f%%)" % (len(ml), sum(1 for r in clean if r["cc"] in ml), 100 * sum(1 for r in clean if r["cc"] in ml) / len(clean)))
    print("    ", sorted(nm[c] for c in ml))
    # 느슨한 잣대: 중앙 2 이상
    ml2 = {cc for cc, v in pcq.items() if len(v) >= 4 and sorted(v)[len(v) // 2] >= 2}
    print("    중앙 2 이상으로 넓히면 회사 %d · 깨끗한 원공시 %d → 더 든 회사: %s" % (len(ml2), sum(1 for r in clean if r["cc"] in ml2), sorted(nm[c] for c in ml2 - ml)))
    # 접수 달 — 분기 실적이 나올 리 없는 달(3·6·9·12월)과 달 초(1~7일 중 분기 첫 달)
    mo = Counter(day[4:6] for cc, day in days)
    off = sum(mo[m] for m in ("03", "06", "09", "12"))
    print("[4] 사건일의 달 분포:", dict(sorted(mo.items())))
    print("    3·6·9·12월 사건일 %d (%.1f%%) — 그중 월별형 %d개사 몫 %d · 3월 %d(4분기 늦은 발표가 섞임)" % (
        off, 100 * off / len(days), len(ml), sum(1 for cc, day in days if day[4:6] in ("03", "06", "09", "12") and cc in ml), mo["03"]))
    off_corp = Counter(nm[cc] for cc, day in days if day[4:6] in ("06", "09", "12") and cc not in ml)
    print("    6·9·12월에 낸 '월별형 밖' 회사 상위:", off_corp.most_common(15), "· 합", sum(off_corp.values()))
    # 한 창에 사건일 2일 이상인 회사·분기(월별형 밖)
    two = [(k, v) for k, v in win.items() if len(v) >= 2 and k[0] not in ml]
    print("    월별형 밖에서 한 창에 사건일 2일 이상인 회사·분기 %d (남는 사건일 %d) · 상위 회사 %s" % (
        len(two), sum(len(v) - 1 for k, v in two), Counter(nm[k[0]] for k, v in two).most_common(12)))

    # [첨부추가] 가 원공시로 세어지는 문제
    orig_days = defaultdict(list)
    for r in core_all:
        if r["hk"] == "orig":
            orig_days[r["cc"]].append(r["dt"])
    aa = [r for r in core_all if r["hk"] == "attach_add"]
    same = sum(1 for r in aa if r["dt"] in orig_days.get(r["cc"], []))
    near = sum(1 for r in aa if any(0 <= (_d(r["dt"]) - _d(x)).days <= 14 for x in orig_days.get(r["cc"], [])))
    print("[5] [첨부추가] %d행: 같은 회사 원공시가 같은 날 %d · 0~14일 앞 %d · 둘 다 없음 %d" % (len(aa), same, near, len(aa) - near))
    # rm '정' 과 머리표
    print("    rm 에 '정' × 머리표:", Counter(("정" if "정" in (r["rm"] or "") else "-", r["hk"]) for r in core_all).most_common())

    # 예고 → 잠정실적
    notice = defaultdict(list)
    chg = []
    audit = []
    halt_days = set()
    k41 = defaultdict(set)
    ops_hit = Counter()
    win3 = 0
    win3_corps = set()
    for rno, ty, cc, name, cls, nm_, dt_, rm in rows:
        heads, rest = my_split(nm_)
        hk = kind(heads)
        cls_ = my_class(rest)
        if cls_ and "20230403" <= dt_ <= "20261002" and mkt_of(rm) in ("유", "코"):
            win3 += 1
            win3_corps.add(cc)
        if cls_ in ("prelim_consol", "prelim_sep") and any(re.search(p, nm_ or "") for p in OPS):
            ops_hit["core"] += 1
        if ty == "I" and rest.startswith("수시공시의무관련사항(공정공시)") and any(re.search(p, nm_ or "") for p in OPS):
            ops_hit["수시공시의무(공정공시)"] += 1
        if ty == "I" and rest.startswith("결산실적공시예고") and hk in ("orig", "attach_add"):
            notice[cc].append(_d(dt_))
        if ty == "I" and rest.startswith("매출액또는손익구조30%") and "이상변" in rest:
            chg.append((cc, dt_, hk, rest, rm))
        if ty == "I" and rest.startswith("감사보고서제출") and hk in ("orig", "attach_add"):
            audit.append((cc, dt_, rm))
        if ty == "I" and "매매거래정지" in rest and "해제" not in rest and hk in ("orig", "attach_add"):
            halt_days.add((cc, dt_))
        if ty == "B" and hk in ("orig", "attach_add"):
            b = rest
            m = re.match(r"^주요사항보고서\((.*)\)$", b)
            if m:
                b = m.group(1)
            for key, pat in (("paid_in", r"^유상증자결정$"), ("bonus", r"^무상증자결정$"), ("reduction", r"^감자결정$"), ("bb_direct", r"^자기주식취득결정$"),
                             ("bb_sell", r"^자기주식처분결정$"), ("trust_new", r"^자기주식취득신탁계약체결결정$"), ("trust_end", r"^자기주식취득신탁계약해지결정$"),
                             ("cb", r"^전환사채권발행결정$")):
                if re.search(pat, b):
                    k41[key].add((cc, dt_))
    firsts = defaultdict(list)
    for (cc, q), v in win.items():
        firsts[cc].append(_d(v[0]))
    for cc in firsts:
        firsts[cc].sort()
    import bisect
    n_not = hit = 0
    gaps = []
    for cc, lst in notice.items():
        c = firsts.get(cc, [])
        for nd in lst:
            n_not += 1
            i = bisect.bisect_right(c, nd)
            if i < len(c) and (c[i] - nd).days <= 45:
                hit += 1
                gaps.append((c[i] - nd).days)
    print("[6] 예고 원공시(자회사 줄·코넥스 안 가림) %d · 45일 안에 잠정실적 첫 공시로 이어짐 %d (%.1f%%) · 간격 중앙 %s" % (n_not, hit, 100 * hit / n_not, _med(gaps)))
    # 손익구조 제목 끝 × 시장
    c2 = Counter(("변동" if "이상변동" in rest else "변경", mkt_of(rm)) for cc, dt_, hk, rest, rm in chg if hk in ("orig", "attach_add") and not any(t in rest for t in SUBLINE))
    print("[7] 손익구조(이상) 원공시·자회사 줄 뺌: 제목 끝 × 시장", c2.most_common())
    chd = {(cc, dt_) for cc, dt_, hk, rest, rm in chg if hk in ("orig", "attach_add") and not any(t in rest for t in SUBLINE) and mkt_of(rm) != "넥"}
    chw = defaultdict(list)
    for cc, day in chd:
        q = _qend(_d(day))
        if q.month == 12:
            chw[(cc, q)].append(day)
    only = sum(1 for k in chw if k not in win)
    print("    4분기 창 (회사,해) %d · 잠정실적 없이 손익구조만 %d (%.1f%%) · 같은 (회사,날) %d (사건일의 %.1f%%)" % (len(chw), only, 100 * only / len(chw), len(chd & days), 100 * len(chd & days) / len(days)))
    # 감사보고서제출
    ay = Counter(dt_[:4] for cc, dt_, rm in audit)
    ad = {(cc, dt_) for cc, dt_, rm in audit}
    print("[8] 감사보고서제출 원공시 %d · 회사 %d · 연도별 %s · 잠정실적과 같은 날 %d" % (len(audit), len({a[0] for a in audit}), dict(sorted(ay.items())), len(ad & days)))
    print("[9] 2023-04-03~2026-10-02 · 유가·코스닥 · core+월별 전 행 %d · 회사 %d (넘겨받은 값 8,022 · 757)" % (win3, len(win3_corps)))
    print("[10] 운영 정규식(EVENT_PATTERNS)이 글자로 걸리는 행:", dict(ops_hit), "(core 는 0 이어야 함)")
    allk = set()
    for k, s in k41.items():
        allk |= s
        print("    K41 %-10s (회사,날) %6d · 잠정실적과 같은 날 %d" % (k, len(s), len(s & days)))
    print("    K41 8종 합 (회사,날) %d · 잠정실적과 같은 날 %d (사건일의 %.1f%%)" % (len(allk), len(allk & days), 100 * len(allk & days) / len(days)))
    print("[11] 잠정실적 사건일과 같은 회사·같은 날 '매매거래정지'(해제 아님) 원공시: %d (사건일의 %.2f%%)" % (len(halt_days & days), 100 * len(halt_days & days) / len(days)))
    # 하루 쏠림
    pd_ = Counter(v[0] for v in win.values())
    tot = sum(pd_.values())
    print("[12] 첫 공시 기준 서로 다른 날 %d · 하루 최다 %s · 30개사 이상인 날 몫 %.1f%%" % (len(pd_), pd_.most_common(1), 100 * sum(v for v in pd_.values() if v >= 30) / tot))
    wd = Counter("월화수목금토일"[_d(v[0]).weekday()] for v in win.values())
    print("    요일:", dict(wd))


def part_audit(rows):
    """조사자가 이웃으로 안 넣은 '감사보고서제출'(I) — 연간 실적이 알려지는 또 하나의 날짜 통로인지 날짜로만 본다."""
    got = classify_all(rows)
    core_all = got["prelim_consol"] + got["prelim_sep"]
    clean = [r for r in core_all if r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] != "넥"]
    first = {}   # (cc, 발표 해) → 4분기 창의 첫 잠정실적 날
    for r in clean:
        q = _qend(_d(r["dt"]))
        if q.month == 12:
            k = (r["cc"], q.year + 1)
            first[k] = min(first.get(k, "9"), r["dt"])
    chg, aud, halts = {}, {}, []
    core_days = {(r["cc"], r["dt"]) for r in clean}
    for rno, ty, cc, name, cls, nm_, dt_, rm in rows:
        if ty != "I":
            continue
        heads, rest = my_split(nm_)
        if kind(heads) not in ("orig", "attach_add") or any(t in rest for t in SUBLINE) or mkt_of(rm) == "넥":
            continue
        if "매매거래정지" in rest and "해제" not in rest and (cc, dt_) in core_days:
            halts.append((dt_, name, rest[:60]))
        q = _qend(_d(dt_))
        if q.month != 12:
            continue
        k = (cc, q.year + 1)
        if rest.startswith("매출액또는손익구조30%") and "이상변" in rest:
            chg[k] = min(chg.get(k, "9"), dt_)
        elif rest.startswith("감사보고서제출"):
            aud[k] = min(aud.get(k, "9"), dt_)
    A_ = set(aud)
    either = set(first) | set(chg)
    print("4분기 창(1~3월) (회사,해): 감사보고서제출 %d · 잠정실적 %d · 손익구조 %d · 둘 중 하나 %d" % (len(A_), len(first), len(chg), len(either)))
    print("  감사보고서제출이 있는 (회사,해) 가운데 잠정실적·손익구조가 둘 다 없는 것 %d (%.1f%%)" % (len(A_ - either), 100 * len(A_ - either) / len(A_)))
    print("  잠정실적·손익구조는 있는데 감사보고서제출이 그 창에 없는 것 %d" % len(either - A_))
    g1 = [(_d(aud[k]) - _d(first[k])).days for k in A_ & set(first)]
    g2 = [(_d(aud[k]) - _d(chg[k])).days for k in A_ & set(chg)]
    print("  감사보고서제출 − 잠정실적 첫 공시(달력일): n %d · 중앙 %s · 감사보고서가 먼저이거나 같은 날 %d" % (len(g1), _med(g1), sum(1 for x in g1 if x <= 0)))
    print("  감사보고서제출 − 손익구조 첫 공시(달력일): n %d · 중앙 %s · 감사보고서가 먼저이거나 같은 날 %d" % (len(g2), _med(g2), sum(1 for x in g2 if x <= 0)))
    lag = [(_d(v) - _d("%d1231" % (k[1] - 1))).days for k, v in aud.items()]
    print("  감사보고서제출: 12월 말 뒤 중앙 %s일" % _med(lag))
    print("잠정실적과 같은 회사·같은 날 매매거래정지(해제 아님) 원공시 %d행:" % len(halts))
    for h in sorted(halts):
        print("   ", h)


def part_more(rows):
    """조사자 숫자 몇 개를 더 다시 센다. 이미 캔 다섯 축(g00)만은 atlas_lib 규칙을 빌린다(core 건수와 무관한 대조용)."""
    got = classify_all(rows)
    core_all = got["prelim_consol"] + got["prelim_sep"]
    clean = [r for r in core_all if r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] != "넥"]
    days = {(r["cc"], r["dt"]) for r in clean}
    ch_rows, div_days, any_i = [], set(), defaultdict(set)
    for rno, ty, cc, name, cls, nm_, dt_, rm in rows:
        if ty != "I":
            continue
        heads, rest = my_split(nm_)
        hk = kind(heads)
        m = mkt_of(rm)
        if m in ("유", "코"):
            any_i[(dt_[:4], m)].add(cc)
        if rest.startswith("매출액또는손익구조30%"):
            ch_rows.append((cc, dt_, hk, rest, m, "이상변" in rest))
        if rest.startswith("현금현물배당결정") and hk in ("orig", "attach_add"):
            div_days.add((cc, dt_))
    w = [x for x in ch_rows if "20230403" <= x[1] <= "20261002" and x[4] in ("유", "코")]
    print("손익구조(이상+미만) 2023-04-03~2026-10-02 · 유가·코스닥 · 전 행 %d (넘겨받은 값 8,260)" % len(w))
    cl = [x for x in ch_rows if x[5] and x[2] in ("orig", "attach_add") and not any(t in x[3] for t in SUBLINE) and x[4] != "넥"]
    print("손익구조(이상) 깨끗한 원공시 %d · 2016~2022 %d · 회사 %d" % (len(cl), sum(1 for x in cl if x[1][:4] <= "2022"), len({x[0] for x in cl})))
    print("현금현물배당결정 원공시 (회사,날) %d · 잠정실적과 같은 날 %d (사건일의 %.1f%%)" % (len(div_days), len(div_days & days), 100 * len(div_days & days) / len(days)))
    # 내는 회사 비율 — 거친 대조: 그 해 깨끗한 원공시를 낸 회사 ÷ 그 해 거래소공시가 한 번이라도 있는 회사(시장별)
    for y in ("2016", "2020", "2025", "2026"):
        out = []
        for m in ("유", "코"):
            f = {r["cc"] for r in clean if r["dt"][:4] == y and r["mkt"] == m}
            out.append("%s %d/%d=%.1f%%" % (m, len(f), len(any_i[(y, m)]), 100 * len(f) / len(any_i[(y, m)])))
        print("  %s 해 단위 내는 회사 비율(한 번이라도): %s" % (y, " · ".join(out)))
    sys.path.insert(0, ROOT)
    import atlas_lib as A
    G0 = A.load_rules(os.path.join(HERE, "rules_g00_known.json"))
    C0 = A.classify(G0)
    allax = set()
    for k in ("trust_new", "retire", "supply_new", "cb_issue", "capex"):
        s = {(r["cc"], r["dt"]) for r in C0.get(k, []) if r["hk"] in ("orig", "attach_add")}
        allax |= s
        print("  g00.%-10s (회사,날) %6d · 잠정실적과 같은 날 %d" % (k, len(s), len(s & days)))
    print("  다섯 축 합 · 잠정실적과 같은 날 %d (사건일의 %.1f%%)" % (len(allax & days), 100 * len(allax & days) / len(days)))


if __name__ == "__main__":
    part = sys.argv[1] if len(sys.argv) > 1 else "count"
    rows = load()
    print("색인 행 수: %d · 종류 %s" % (len(rows), dict(Counter(r[1] for r in rows))))
    if part == "count":
        part_count(rows)
    elif part == "variants":
        part_variants(rows)
    elif part == "sample":
        part_sample(rows)
    elif part == "extra":
        part_extra(rows)
    elif part == "audit":
        part_audit(rows)
    elif part == "more":
        part_more(rows)
