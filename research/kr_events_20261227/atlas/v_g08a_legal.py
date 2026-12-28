# -*- coding: utf-8 -*-
"""v_g08a_legal.py — g08a_legal(소송·횡령·배임·회계위반) 독립 검증 (2026-12-28 · 반박 검증자)

조사자의 atlas_lib.classify/stats 를 쓰지 않는다. 원본 색인 kr_events_pilot.db 의 filing_index 를 읽기 전용으로 열어
제목 쪼개기·분류·세기를 여기서 따로 한다. DART 호출 0 · 시세 DB 안 엶 · 수익률 없음.
(atlas_lib 는 '대조' 단계에서만 import 한다 — 4번 dump 의 규칙 밖 여부 확인용.)

  python -X utf8 atlas/v_g08a_legal.py count            # 1. core 건수 독립 재계산 + out json 대조
  python -X utf8 atlas/v_g08a_legal.py sample [seed n]   # 2. core 원공시 표본(눈 대조용)
  python -X utf8 atlas/v_g08a_legal.py words             # 3. 낱말별 전수 제목 사전(규칙 밖 찾기)
  python -X utf8 atlas/v_g08a_legal.py chars             # 3. 가운뎃점·괄호 변형 문자 점검
  python -X utf8 atlas/v_g08a_legal.py bodies            # 2. core 깨끗한 원공시의 몸통 사전 전부(꼬리 훑기)
  python -X utf8 atlas/v_g08a_legal.py extra [list]      # 4. 노트의 숫자 따로 세기(K41 창·다섯 축·운영 classify·첫 제기·B↔I·정정 표시·규칙 밖 자유 제목)
  python -X utf8 atlas/v_g08a_legal.py extra2            # 4. [첨부추가] 두 번 세기 여부 · 제기→판결 한 숫자 · 운영 희석 배지 창에 가깝게 다시 세기
  python -X utf8 atlas/v_g08a_legal.py extra3            # 4. '막힘'을 단순 정의로 다시 세기(정의 민감도)
운영 dart_events.py 는 import 하지 않고 EVENT_PATTERNS 만 소스에서 읽는다(ast) — .env·네트워크를 건드리지 않는다.
"""
import json, os, random, re, sqlite3, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DB = os.path.join(ROOT, "kr_events_pilot.db")
OUT = os.path.join(HERE, "out_g08a_legal.json")
YEARS = [str(y) for y in range(2016, 2027)]


def load():
    con = sqlite3.connect("file:%s?mode=ro" % DB.replace("\\", "/"), uri=True)
    rows = con.execute("SELECT rcept_no, pblntf_ty, corp_code, corp_name, corp_cls, report_nm, rcept_dt, rm FROM filing_index").fetchall()
    con.close()
    return rows


# ── 내 제목 쪼개기(조사자 도구와 다른 방식: 문자 단위 걸러내기 + 정규식 한 번) ─────────────────────
_DROP = set(" \t\r\n\u3000\u00a0") | set("\u00b7\u318d\u30fb\u2027\u2022")  # 공백류 + 가운뎃점 다섯
_HEAD = re.compile(r"^((?:\[[^\]]*\])*)(.*)$")
_SUBTAG = ("(자회사의주요경영사항)", "(종속회사의주요경영사항)")


def my_split(nm):
    s = "".join(ch for ch in (nm or "") if ch not in _DROP)
    m = _HEAD.match(s)
    heads = re.findall(r"\[([^\]]*)\]", m.group(1))
    rest = m.group(2)
    sub = int(any(t[:-1] in rest for t in _SUBTAG))      # 닫는 괄호 없이도 잡는다(어디에 있든)
    auto = int("(자율공시" in rest)
    changed = True
    while changed:                                       # 맨 끝 꼬리표 떼기
        changed = False
        for t in ("(자율공시)",) + _SUBTAG:
            if rest.endswith(t):
                rest = rest[:-len(t)]
                changed = True
    if rest.startswith("주요사항보고서(") and rest.endswith(")"):
        rest = rest[len("주요사항보고서("):-1]
        for t in ("(자율공시)",) + _SUBTAG:
            if rest.endswith(t):
                rest = rest[:-len(t)]
    if not heads:
        hk = "orig"
    elif any(h in ("기재정정", "첨부정정") for h in heads):
        hk = "amend"
    elif all(h == "첨부추가" for h in heads):
        hk = "attach_add"
    else:
        hk = "other"
    return heads, hk, rest, sub, auto


def mkt_of_I(rm):
    mm = [k for k in "유코넥" if k in (rm or "")]
    return mm[0] if len(mm) == 1 else "?"


# ── core 다섯 종: 조사자 규칙의 '뜻'을 startswith/in 으로 다시 적었다(정규식 복사 아님) ────────────
APPEAL_M = ("항고", "항소", "상고", "이의신청", "가처분이의", "취하")
APPEAL_C = ("항고", "항소", "상고", "이의")
ACCT_SET = {"회계처리기준위반행위로인한증권선물위원회의검찰고발등", "회계처리기준위반행위로인한검찰기소",
            "회계처리기준위반에따른임원의해임권고조치", "회계처리기준위반에따른검찰고발등조치"}


def my_core(ty, body):
    if ty != "I":
        return None
    if body.startswith("소송등의제기신청(경영권분쟁소송"):
        return None if any(w in body for w in APPEAL_M) else "mgmt_file"
    if body.startswith("소송등의제기신청(일정금액이상의청구"):
        tail = body[len("소송등의제기신청(일정금액이상의청구"):]
        if tail.startswith(")") and any(w in tail for w in APPEAL_C):
            return None
        return "claim_file"
    if body.startswith("횡령배임혐의발생"):
        return "embz_new"
    if body in ACCT_SET:
        return "acct_viol"
    if body == "벌금등의부과":
        return "fine"
    return None


def core_rows(rows):
    out = defaultdict(list)
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        heads, hk, body, sub, auto = my_split(nm)
        k = my_core(ty, body)
        if k:
            out[k].append(dict(rno=rno, ty=ty, cc=cc, name=name or "", cls=cls or "", nm=nm, dt=dt, rm=rm or "", hk=hk, body=body,
                               sub=sub, auto=auto, mkt=mkt_of_I(rm), heads="+".join(heads)))
    return out


def my_stats(rs):
    orig = [r for r in rs if r["hk"] in ("orig", "attach_add")]
    amend = [r for r in rs if r["hk"] == "amend"]
    clean = [r for r in orig if not r["sub"] and r["mkt"] != "넥"]
    yr = Counter(r["dt"][:4] for r in clean)
    return dict(n_all=len(rs), n_orig=len(orig), n_amend=len(amend), n_other_head=sum(1 for r in rs if r["hk"] == "other"),
                n_sub_line=sum(1 for r in orig if r["sub"]), n_clean=len(clean), corps_clean=len({r["cc"] for r in clean}),
                event_days_clean=len({(r["cc"], r["dt"]) for r in clean}), yearly_clean={y: yr.get(y, 0) for y in YEARS},
                mkt_unknown=sum(1 for r in orig if r["mkt"] == "?"))


def cmd_count():
    rows = load()
    print("색인 행 %d · 종류 %s" % (len(rows), dict(Counter(r[1] for r in rows))))
    cr = core_rows(rows)
    theirs = json.load(open(OUT, encoding="utf-8"))
    keys = ["mgmt_file", "claim_file", "embz_new", "acct_viol", "fine"]
    diffs = []
    fields = ["n_all", "n_orig", "n_amend", "n_other_head", "n_sub_line", "n_clean", "corps_clean", "event_days_clean"]
    for k in keys + ["(core 합)"]:
        rs = [r for kk in keys for r in cr[kk]] if k == "(core 합)" else cr[k]
        mine = my_stats(rs)
        th = theirs["core_total"] if k == "(core 합)" else theirs["subtypes"][k]
        line = []
        for f in fields:
            flag = "" if mine[f] == th[f] else " ≠ 조사자 %s" % th[f]
            if flag:
                diffs.append((k, f, mine[f], th[f]))
            line.append("%s=%s%s" % (f, mine[f], flag))
        print("## %s\n  %s · 시장 모름 %d" % (k, " · ".join(line), mine["mkt_unknown"]))
        ydiff = [(y, mine["yearly_clean"][y], th["yearly_clean"][y]) for y in YEARS if mine["yearly_clean"][y] != th["yearly_clean"][y]]
        if ydiff:
            diffs.append((k, "yearly", ydiff, None))
        print("  연도별: " + " ".join("%s:%d" % (y[2:], mine["yearly_clean"][y]) for y in YEARS) + ("  ≠ %s" % ydiff if ydiff else "  (연도별 일치)"))
    print("\n차이 %d곳: %s" % (len(diffs), diffs))


def cmd_sample(seeds=(7, 13), n=15):
    rows = load()
    cr = core_rows(rows)
    seen = set()
    for k in ["mgmt_file", "claim_file", "embz_new", "acct_viol", "fine"]:
        rs = sorted([r for r in cr[k] if r["hk"] in ("orig", "attach_add")], key=lambda r: r["rno"])
        for sd in seeds:
            pick = random.Random(sd * 1000 + len(k)).sample(rs, min(n, len(rs)))
            print("## %s seed %d — 원공시 %d 중 %d" % (k, sd, len(rs), len(pick)))
            for r in sorted(pick, key=lambda x: x["dt"]):
                dup = "" if r["rno"] not in seen else " (겹침)"
                seen.add(r["rno"])
                print("  %s %s %s %-12s %s  rm=%s%s" % (r["rno"], r["dt"], r["mkt"], r["name"][:12], r["nm"].strip(), r["rm"], dup))
    print("서로 다른 표본 행 %d" % len(seen))


def cmd_bodies_core():
    """core 원공시의 몸통 사전 전체(꼬리 전수 훑기용)."""
    rows = load()
    cr = core_rows(rows)
    for k in ["mgmt_file", "claim_file", "embz_new", "acct_viol", "fine"]:
        c = Counter(r["body"] for r in cr[k] if r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] != "넥")
        print("## %s 몸통 %d종 (깨끗한 원공시 %d)" % (k, len(c), sum(c.values())))
        for b, n in c.most_common():
            print("  %5d %s" % (n, b))


WORDS = ["소송", "소제기", "제소", "피소", "가처분", "가압류", "압류", "횡령", "배임", "유용", "가장납입", "분식", "회계처리", "감리", "증권선물위원회", "증선위",
         "금융위원회", "금융감독원", "과징금", "과태료", "벌금", "추징", "제재", "시정명령", "공정거래", "고발", "고소", "기소", "구속", "검찰", "경찰", "수사", "압수",
         "혐의", "판결", "항소", "상고", "항고", "중재", "조정", "화해", "합의", "분쟁", "경영권", "직무집행정지", "해임", "주주대표", "집단소송", "손해배상",
         "불공정거래", "미공개", "시세조종", "주가조작", "사기", "위반", "처분결정", "행정처분", "영업정지", "허가취소", "Lawsuit", "lawsuit", "LAWSUIT", "litigation", "injunction"]


def cmd_words():
    """낱말이 든 제목을 조사자 규칙에 대 본다 — 규칙 밖 몸통을 낱말별로 센다."""
    sys.path.insert(0, ROOT)
    import atlas_lib as A  # 대조용으로만
    g = A.load_rules(os.path.join(HERE, "rules_g08a_legal.json"))
    rows = load()
    dic = defaultdict(lambda: [0, set(), "9999", "0000"])
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        heads, hk, body, sub, auto = my_split(nm)
        d = dic[(ty, body)]
        d[0] += 1; d[1].add(cc); d[2] = min(d[2], dt[:4]); d[3] = max(d[3], dt[:4])
    print("몸통 %d종" % len(dic))
    inside = {kb: A.match_body(g, kb[0], kb[1]) for kb in dic}
    for w in WORDS:
        hit = [(kb, v) for kb, v in dic.items() if w in kb[1]]
        out = [(kb, v) for kb, v in hit if not inside[kb]]
        print("\n### '%s' — 든 몸통 %d종 %d행 · 규칙 밖 %d종 %d행" % (w, len(hit), sum(v[0] for _, v in hit), len(out), sum(v[0] for _, v in out)))
        for kb, v in sorted(out, key=lambda x: -x[1][0])[:25]:
            print("   %s %6d %5d %s~%s %s" % (kb[0], v[0], len(v[1]), v[2], v[3], kb[1][:110]))
        if len(out) > 25:
            print("   … 나머지 %d종 %d행" % (len(out) - 25, sum(v[0] for _, v in sorted(out, key=lambda x: -x[1][0])[25:])))


def cmd_chars():
    """관련 제목에 든 글자 가운데 한글·영문·숫자·흔한 괄호가 아닌 것 — 가운뎃점 변형이 빠졌는지."""
    rows = load()
    c, ex = Counter(), {}
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if re.search(r"소\s*송|횡\s*령|배\s*임|벌\s*금|회계처리", nm or ""):
            for ch in nm:
                if not (ch.isalnum() or ch in "[]() "):
                    c[ch] += 1
                    ex.setdefault(ch, nm)
    for ch, n in c.most_common():
        print("U+%04X %r %d  예: %s" % (ord(ch), ch, n, ex[ch][:80]))
    # 띄어쓰기·가운뎃점이 달라 규칙의 ^머리에 안 걸리는 변형이 있는지: 머리 낱말을 느슨하게 찾는다
    loose = Counter()
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        heads, hk, body, sub, auto = my_split(nm)
        if re.search(r"소송등|소송의제기|소송제기|횡령.{0,3}배임|배임.{0,3}횡령|벌금|회계처리기준", body):
            head = re.split(r"\(", body, 1)[0][:40]
            loose[(ty, head)] += 1
    print("\n머리(첫 괄호 앞) 사전:")
    for (ty, h), n in loose.most_common(80):
        print("  %s %6d %s" % (ty, n, h))


def ops_patterns():
    """운영 dart_events.py 의 EVENT_PATTERNS 를 소스에서 그대로 읽는다(모듈 import 안 함 — .env·네트워크를 건드리지 않게)."""
    import ast
    src = open(os.path.join(os.path.dirname(os.path.dirname(ROOT)), "dart_events.py"), encoding="utf-8").read()
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "EVENT_PATTERNS":
            return ast.literal_eval(node.value), ("\"pblntf_ty\": \"B\"" in src)
    raise SystemExit("EVENT_PATTERNS 를 못 찾음")


def od(d):
    import datetime
    return datetime.date(int(d[:4]), int(d[4:6]), int(d[6:8])).toordinal()


def pct(a, b):
    return round(100.0 * a / b, 1) if b else None


def cmd_extra():
    import bisect
    rows = load()
    EP, only_b = ops_patterns()
    print("운영 규칙 %d개 %s · 운영이 list.json 에 pblntf_ty=B 만 넘기는가: %s" % (len(EP), [p for p, _ in EP], only_b))

    def opc(nm):
        for p, t in EP:
            if re.search(p, nm or ""):
                return t
        return None

    P = []  # 전 행을 한 번 쪼갠다
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        heads, hk, body, sub, auto = my_split(nm)
        P.append(dict(rno=rno, ty=ty, cc=cc, name=name or "", cls=cls or "", nm=nm, dt=dt, rm=rm or "", hk=hk, body=body, sub=sub, auto=auto,
                      mkt=mkt_of_I(rm) if ty == "I" else "", k=my_core(ty, body)))
    keys = ["mgmt_file", "claim_file", "embz_new", "acct_viol", "fine"]
    core_all = {k: [r for r in P if r["k"] == k] for k in keys}
    C = {k: [r for r in core_all[k] if r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] != "넥"] for k in keys}
    allC = [r for k in keys for r in C[k]]
    print("깨끗한 원공시:", {k: len(v) for k, v in C.items()}, "합", len(allC))

    # E1 정지 제목의 시장
    c1 = Counter(r["mkt"] for r in P if r["ty"] == "I" and r["hk"] != "amend" and re.match(r"^주권매매거래정지(\(|$)", r["body"]))
    c1b = Counter(r["mkt"] for r in P if r["ty"] == "I" and r["hk"] != "amend" and r["body"].startswith("매매거래정지및정지해제"))
    c1c = Counter(r["mkt"] for r in P if r["ty"] == "I" and "매매거래정지" in r["body"])
    print("\nE1 '주권매매거래정지(…'(시작) 시장별 %s · '매매거래정지및정지해제' %s · '매매거래정지' 든 것 전부 %s" % (dict(c1), dict(c1b), dict(c1c)))

    # E2 K41 창
    k41 = {k: sum(1 for r in C[k] if "20230626" <= r["dt"] <= "20261110") for k in keys}
    print("E2 K41 창 안:", k41, "합", sum(k41.values()), pct(sum(k41.values()), len(allC)))

    # E3 이미 캔 다섯 축과 같은 회사·같은 날 (g00 규칙 파일의 정규식을 내 body 에 건다)
    g0 = json.load(open(os.path.join(HERE, "rules_g00_known.json"), encoding="utf-8"))
    known = defaultdict(set)
    for r in P:
        if r["hk"] == "amend":
            continue
        for st in g0["subtypes"]:
            if r["ty"] in st["ty"] and any(re.search(p, r["body"]) for p in st["include"]):
                known[(r["cc"], r["dt"])].add(st["key"])
                break
    e3 = {}
    for k in keys:
        c = Counter()
        hit = 0
        for r in C[k]:
            ks = known.get((r["cc"], r["dt"]))
            if ks:
                hit += 1
                c.update(ks)
        e3[k] = (hit, dict(c))
    print("E3 다섯 축 같은 날:", e3, "합", sum(v[0] for v in e3.values()))

    # E4 운영 classify 가 이 갈래 제목을 잡는가
    grp_I = [r for r in P if r["ty"] == "I" and re.match(r"^(소송등의|횡령배임|회계처리기준위반|벌금등의부과|증권관련집단소송|가장납입)", r["body"])]
    grp_B = [r for r in P if r["ty"] == "B" and r["body"] == "소송등의제기"]
    cB = Counter(opc(r["nm"]) for r in grp_B)
    cI = Counter(opc(r["nm"]) for r in grp_I)
    cCore = Counter(opc(r["nm"]) for k in keys for r in core_all[k])
    print("\nE4 종류 B '소송등의제기' %d행 → 운영 유형 %s" % (len(grp_B), dict(cB)))
    print("   종류 I 정형 제목(소송·횡령배임·회계위반·벌금·집단소송·가장납입) %d행 → %s" % (len(grp_I), {k: v for k, v in cI.items() if k}))
    print("   그중 core 다섯 종 %d행 → %s" % (sum(len(v) for v in core_all.values()), {k: v for k, v in cCore.items() if k}))
    for r in [r for r in grp_I if opc(r["nm"]) in ("buyback", "buyback_sell", "split", "merge", "retire", "eb", "bonus", "paid_bonus_mix")][:12]:
        print("     ", opc(r["nm"]), r["dt"], r["name"][:10], r["nm"].strip()[:90])
    # 같은 날 B · 앞 60일 희석
    op_day, dil = defaultdict(set), defaultdict(list)
    for r in P:
        if r["ty"] == "B" and r["hk"] in ("orig", "attach_add"):
            t = opc(r["nm"])
            if t:
                op_day[(r["cc"], r["dt"])].add(t)
                if t in ("paid_in", "cb", "bw", "paid_bonus_mix"):
                    dil[r["cc"]].append(od(r["dt"]))
    for k in dil:
        dil[k].sort()

    def within(lst, t, lo, hi):
        return bisect.bisect_right(lst, t + hi) - bisect.bisect_left(lst, t + lo)
    e4 = {}
    for k in keys:
        same = sum(1 for r in C[k] if op_day.get((r["cc"], r["dt"])))
        d60 = sum(1 for r in C[k] if within(dil.get(r["cc"], []), od(r["dt"]), -60, 0) > 0)
        d60x = sum(1 for r in C[k] if within(dil.get(r["cc"], []), od(r["dt"]), -60, -1) > 0)
        e4[k] = dict(same_day_B=same, dil60_incl_same_day=d60, dil60_excl_same_day=d60x, pct=pct(d60, len(C[k])))
    print("   같은 날 운영 유형 B · 앞 60일 희석:", e4)
    print("   합: 같은 날", sum(v["same_day_B"] for v in e4.values()), "· 희석60(그날 포함)", sum(v["dil60_incl_same_day"] for v in e4.values()),
          pct(sum(v["dil60_incl_same_day"] for v in e4.values()), len(allC)), "· (그날 뺌)", sum(v["dil60_excl_same_day"] for v in e4.values()))

    # E5 묶음 — 첫 제기 · 많이 낸 회사
    print("\nE5 묶음")
    for k in keys:
        by = defaultdict(set)
        for r in C[k]:
            by[r["cc"]].add(od(r["dt"]))
        res = {}
        for gap in (30, 90, 365):
            n = 0
            yr = Counter()
            for cc, ds in by.items():
                ds = sorted(ds)
                for i, t in enumerate(ds):
                    if i == 0 or t - ds[i - 1] > gap:
                        n += 1
                        if gap == 365:
                            import datetime
                            yr[datetime.date.fromordinal(t).year] += 1
            res[gap] = n
        per = Counter(r["cc"] for r in C[k])
        ge5 = [v for v in per.values() if v >= 5]
        gt5 = [v for v in per.values() if v > 5]
        print("  %s 첫(30/90/365) %s · 5건 이상 %d개사 %.1f%% · 5건 초과 %d개사 %.1f%%%s" % (
            k, res, len(ge5), 100.0 * sum(ge5) / len(C[k]), len(gt5), 100.0 * sum(gt5) / len(C[k]),
            (" · 365 연도별 %s" % [yr.get(y, 0) for y in range(2016, 2027)]) if k == "mgmt_file" else ""))
    # 경영권 첫 제기 가운데 색인 시작 1년 안(앞 이력을 못 보는 것)
    by = defaultdict(set)
    for r in C["mgmt_file"]:
        by[r["cc"]].add(od(r["dt"]))
    first16 = sum(1 for cc, ds in by.items() if min(ds) < od("20170101"))
    print("  경영권 '첫 제기' 가운데 2016년 것(앞 365일 이력이 색인에 없어 첫 건인지 모름): 회사 %d" % first16)

    # E6 B ↔ I
    FB = [r for r in grp_B if r["hk"] in ("orig", "attach_add")]
    ixI_file, ixI_any = defaultdict(list), defaultdict(list)
    for r in P:
        if r["ty"] == "I" and r["hk"] != "amend":
            if r["body"].startswith("소송등의제기"):
                ixI_file[r["cc"]].append(od(r["dt"]))
            if re.match(r"^(소송등의|횡령배임|회계처리기준위반|벌금등의부과|증권관련집단소송|가장납입)", r["body"]):
                ixI_any[r["cc"]].append(od(r["dt"]))
    for d in (ixI_file, ixI_any):
        for k in d:
            d[k].sort()
    for label, ix in (("I 제기 양식만", ixI_file), ("I 정형 제목 전부", ixI_any)):
        c = Counter()
        for r in FB:
            t = od(r["dt"])
            lst = ix.get(r["cc"], [])
            c["같은 날" if within(lst, t, 0, 0) else "±1" if within(lst, t, -1, 1) else "±2~7" if within(lst, t, -7, 7) else "±7 안에 없음"] += 1
        print("E6 B 소송등의제기 원공시 %d ↔ %s: %s" % (len(FB), label, dict(c)))
    noI = [r for r in FB if not within(ixI_any.get(r["cc"], []), od(r["dt"]), -7, 7)]
    has_any_I = Counter()
    ever_I = defaultdict(int)
    for r in P:
        if r["ty"] == "I":
            ever_I[r["cc"]] += 1
    for r in noI:
        has_any_I["거래소공시(I)를 한 번도 안 낸 회사" if ever_I.get(r["cc"], 0) == 0 else "I 를 내는 회사"] += 1
    print("   ±7일 안에 I 짝이 없는 B %d → %s · 회사 %d · 지금 corp_cls %s" % (
        len(noI), dict(has_any_I), len({r["cc"] for r in noI}), dict(Counter(r["cls"] for r in noI))))
    fbd = {(r["cc"]) for r in FB}
    print("   B 를 낸 회사 %d · 연도별 B 원공시 %s" % (len(fbd), dict(sorted(Counter(r["dt"][:4] for r in FB).items()))))

    # E7 코스닥 혐의발생: 그날 실질심사·정지 시작 제목
    rev, halt = defaultdict(set), defaultdict(set)
    for r in P:
        if r["ty"] == "I" and r["hk"] != "amend":
            if "실질심사" in r["body"]:
                rev[r["cc"]].add(r["dt"])
            if re.match(r"^주권매매거래정지(\(|$)", r["body"]):
                halt[r["cc"]].add(r["dt"])
    ek = [r for r in C["embz_new"] if r["mkt"] == "코"]
    a = sum(1 for r in ek if r["dt"] in rev.get(r["cc"], ()))
    b = sum(1 for r in ek if r["dt"] in halt.get(r["cc"], ()))
    ab = sum(1 for r in ek if r["dt"] in rev.get(r["cc"], ()) or r["dt"] in halt.get(r["cc"], ()))
    print("\nE7 코스닥 혐의발생 %d: 그날 실질심사 제목 %s%% · 그날 주권매매거래정지 시작 제목 %s%% · 둘 중 하나 %s%%" % (len(ek), pct(a, len(ek)), pct(b, len(ek)), pct(ab, len(ek))))
    ey = [r for r in C["embz_new"] if r["mkt"] == "유"]
    print("   유가 혐의발생 %d: 그날 실질심사 제목 %s%%" % (len(ey), pct(sum(1 for r in ey if r["dt"] in rev.get(r["cc"], ())), len(ey))))

    # E8 rm 의 '정'(뒤에 정정이 붙은 원공시 표시 — 색인 받은 날 값)
    print("\nE8 원공시 가운데 rm 에 '정' 이 있는 비율(뒤에 정정이 붙었다는 표시):")
    for k in keys:
        o = [r for r in core_all[k] if r["hk"] in ("orig", "attach_add")]
        print("   %s 원공시 %d · '정' %d (%.1f%%) · 정정 행 %d" % (k, len(o), sum(1 for r in o if "정" in r["rm"]), 100.0 * sum(1 for r in o if "정" in r["rm"]) / len(o),
                                                       sum(1 for r in core_all[k] if r["hk"] == "amend")))

    # E9 검찰기소 — 같은 회사의 앞선 회계위반 공시가 있는가
    av = defaultdict(list)
    for r in C["acct_viol"]:
        av[r["cc"]].append((od(r["dt"]), r["body"]))
    n9 = p9 = 0
    for r in C["acct_viol"]:
        if r["body"].endswith("검찰기소"):
            n9 += 1
            if any(t < od(r["dt"]) and not b.endswith("검찰기소") for t, b in av[r["cc"]]):
                p9 += 1
    print("\nE9 회계위반 가운데 '검찰기소' %d건 · 같은 회사의 앞선 증선위 조치 공시가 있는 것 %d" % (n9, p9))

    # E10 후속 성격 꼬리가 깨끗한 core 원공시에 남은 것
    fu = Counter()
    for k in ("mgmt_file", "claim_file"):
        for r in C[k]:
            tail = r["body"].split(")", 1)[1] if ")" in r["body"] else ""
            if re.search(r"간접강제|준비서면|집행판결|추심명령|\d{4}나\d+|\d{4}[라마]\d+|강제집행정지|재심|소송수계", tail):
                fu[(k, tail)] += 1
    print("\nE10 후속 성격 꼬리(깨끗한 core 원공시 안): %d건 %s" % (sum(fu.values()), dict(fu)))
    tails = sum(1 for r in C["mgmt_file"] if r["body"] != "소송등의제기신청(경영권분쟁소송)")
    print("   경영권 제기 꼬리 붙은 것 %d (2019 까지 %d)" % (tails, sum(1 for r in C["mgmt_file"] if r["body"] != "소송등의제기신청(경영권분쟁소송)" and r["dt"] < "20200101")))
    odd = [r["body"] for k in ("mgmt_file", "claim_file") for r in C[k] if "해고무효" in r["body"]]
    print("   분류 이름과 꼬리가 안 맞는 것(해고무효):", odd)

    # E11 규칙 밖 자유 제목의 법률 낱말
    sys.path.insert(0, ROOT)
    import atlas_lib as A
    g = A.load_rules(os.path.join(HERE, "rules_g08a_legal.json"))
    FREE = re.compile(r"^(기타(주요)?경영사항|투자판단관련주요경영사항|수시공시의무관련사항|조회공시요구|풍문또는보도에대한해명|기타시장안내|기타안내사항)")
    LEG = re.compile(r"의소(제기|접수|취하|\)|$|에|\()|소제기|반소|항소|상고|항고|집행정지|공소|선고결과|압류|조사감리|감리결과|분식회계|판정문|화해권고|청구이의|청구의소")
    cat = Counter()
    ex = defaultdict(list)
    for r in P:
        if r["ty"] != "I" or not FREE.match(r["body"]) or not LEG.search(r["body"]):
            continue
        if A.match_body(g, "I", r["body"]):
            continue
        b = r["body"]
        c = ("특허·무관" if re.search(r"특허권취득|국책과제|FDA|판정장치|판정시스템|적합판정|적격자", b) else
             "상폐 소송(상폐 갈래)" if "상장폐지" in b else "회생·파산 불복(부실 갈래)" if re.search(r"회생|파산", b) else
             "허가·행정처분 불복(규제 갈래)" if re.search(r"품목허가|행정처분|제조|회수|영업정지|입찰참가|시정명령|허가취소", b) else
             "최대주주 주식 압류" if re.search(r"(최대주주|주식).*압류", b) else "이 갈래 것(소송·형사·감리)")
        cat[(c, r["hk"] != "amend")] += 1
        ex[c].append(b[:110])
    if len(sys.argv) > 2 and sys.argv[2] == "list":
        for c in ("이 갈래 것(소송·형사·감리)", "최대주주 주식 압류"):
            print("\n-- %s 몸통 전부" % c)
            for b, n in Counter(ex[c]).most_common():
                print("   %3d %s" % (n, b))
    print("\nE11 규칙 밖 자유 제목 가운데 법률 낱말이 든 행(원공시/정정):")
    for c in sorted({k[0] for k in cat}):
        print("   %s: 원공시 %d · 정정 %d  예 %s" % (c, cat[(c, True)], cat[(c, False)], ex[c][:4]))


def cmd_extra2():
    """[첨부추가] 가 원공시를 두 번 세게 하는가 · 제기→판결 한 숫자 맞춰 보기 · 색인 끝 날짜."""
    import bisect
    rows = load()
    P = []
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        heads, hk, body, sub, auto = my_split(nm)
        P.append(dict(rno=rno, ty=ty, cc=cc, name=name or "", nm=nm, dt=dt, rm=rm or "", hk=hk, body=body, sub=sub,
                      mkt=mkt_of_I(rm) if ty == "I" else "", k=my_core(ty, body)))
    print("색인 날짜 범위 %s ~ %s" % (min(r["dt"] for r in P), max(r["dt"] for r in P)))
    by = defaultdict(list)
    for r in P:
        if r["k"]:
            by[(r["cc"], r["body"])].append(r)
    for r in P:
        if r["k"] and r["hk"] == "attach_add":
            near = [x for x in by[(r["cc"], r["body"])] if x["rno"] != r["rno"] and abs(od(x["dt"]) - od(r["dt"])) <= 7]
            print("  [첨부추가] %s %s %s %s · ±7일 같은 회사·같은 몸통 다른 행: %s" % (
                r["k"], r["dt"], r["name"][:10], r["rm"], [(x["dt"], x["hk"], x["rno"][-6:]) for x in near]))
    # 제기 → 같은 회사 다음 판결(금액 청구 표시가 없는 것) 365일 안
    last = od(max(r["dt"] for r in P))
    rule = defaultdict(list)
    for r in P:
        if r["ty"] == "I" and r["hk"] != "amend" and r["body"].startswith("소송등의판결결정") and "일정금액" not in r["body"]:
            rule[r["cc"]].append(od(r["dt"]))
    for k in rule:
        rule[k].sort()
    mf = [r for r in P if r["k"] == "mgmt_file" and r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] != "넥" and od(r["dt"]) + 365 <= last]
    hit = 0
    for r in mf:
        lst = rule.get(r["cc"], [])
        t = od(r["dt"])
        if bisect.bisect_right(lst, t + 365) - bisect.bisect_left(lst, t) > 0:
            hit += 1
    print("경영권 제기(365일 뒤까지 색인 있음) %d · 같은 회사 판결·결정 공시(금액 청구 표시 없는 것)가 0~365일 안 %s%%" % (len(mf), pct(hit, len(mf))))
    # 운영 희석 배지(dilution_flag.py: 60 '거래일' · paid_in/cb/bw/eb/paid_bonus_mix · 정정 제외)에 가깝게 다시 센다.
    #   거래일 달력(시세 DB)을 열지 않으므로 60거래일 ≈ 달력 87일로 어림한다 [추정].
    EP, _ = ops_patterns()

    def opc(nm):
        for p, t in EP:
            if re.search(p, nm or ""):
                return t
        return None
    dil = {False: defaultdict(list), True: defaultdict(list)}
    for r in P:
        if r["ty"] == "B" and "정정" not in r["nm"]:
            t = opc(r["nm"])
            if t in ("paid_in", "cb", "bw", "paid_bonus_mix"):
                dil[False][r["cc"]].append(od(r["dt"]))
            if t in ("paid_in", "cb", "bw", "paid_bonus_mix", "eb"):
                dil[True][r["cc"]].append(od(r["dt"]))
    core = [r for r in P if r["k"] and r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] != "넥"]
    for eb in (False, True):
        for k in dil[eb]:
            dil[eb][k].sort()
        for span in (60, 87):
            n = sum(1 for r in core if bisect.bisect_right(dil[eb].get(r["cc"], []), od(r["dt"])) - bisect.bisect_left(dil[eb].get(r["cc"], []), od(r["dt"]) - span) > 0)
            print("앞 달력 %d일 안 희석 공시(EB %s): %d / %d = %s%%" % (span, "포함" if eb else "뺌", n, len(core), pct(n, len(core))))


def cmd_extra3():
    """'막힘'을 더 단순한 정의로 다시 센다(조사자의 사유 거르기 없이): 사건 전 마지막 정지 표시가 '시작·기간변경'이고 그 뒤 '해제'가 없음
    (앞 400일) 또는 그날·다음 날 '주권매매거래정지(' 시작·'실질심사' 제목. 제목 순서로 미룬 값 [추정] — 시세로 확인한 것이 아니다."""
    import bisect
    rows = load()
    mark = defaultdict(list)   # cc → [(날, 1 켜짐 / 0 꺼짐)]
    now = defaultdict(list)    # cc → [정지 시작·실질심사 제목 날]
    core = []
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty != "I":
            continue
        heads, hk, body, sub, auto = my_split(nm)
        if hk != "amend":
            if body.startswith("주권매매거래정지해제"):
                mark[cc].append((od(dt), 0))
            elif body.startswith("주권매매거래정지기간변경"):
                mark[cc].append((od(dt), 1))
            elif body.startswith("주권매매거래정지"):
                mark[cc].append((od(dt), 1)); now[cc].append(od(dt))
            if "실질심사" in body:
                now[cc].append(od(dt))
        k = my_core(ty, body)
        if k and hk in ("orig", "attach_add") and not sub and mkt_of_I(rm) != "넥":
            core.append((k, mkt_of_I(rm), cc, od(dt)))
    for d in (mark, now):
        for k in d:
            d[k].sort()

    def blocked(cc, t):
        lst = mark.get(cc, [])
        i = bisect.bisect_left(lst, (t, -1))
        before = i > 0 and lst[i - 1][1] == 1 and t - lst[i - 1][0] <= 400
        nw = now.get(cc, [])
        at = bisect.bisect_right(nw, t + 1) - bisect.bisect_left(nw, t) > 0
        return before, at
    for k in ("embz_new", "acct_viol", "mgmt_file", "claim_file", "fine"):
        for m in ("코", "유"):
            ev = [(cc, t) for kk, mm, cc, t in core if kk == k and mm == m]
            b = [blocked(cc, t) for cc, t in ev]
            print("  %s %s n=%d · 사건 전 정지 중으로 보임 %s%% · 그날·다음 날 정지/심사 제목 %s%% · 둘 중 하나(막힘) %s%% · 안 막힌 수 %d" % (
                k, m, len(ev), pct(sum(x[0] for x in b), len(ev)), pct(sum(x[1] for x in b), len(ev)),
                pct(sum(1 for x in b if x[0] or x[1]), len(ev)), sum(1 for x in b if not (x[0] or x[1]))))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "extra2":
        cmd_extra2()
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "extra3":
        cmd_extra3()
        sys.exit(0)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "count"
    if cmd == "count":
        cmd_count()
    elif cmd == "sample":
        cmd_sample()
    elif cmd == "bodies":
        cmd_bodies_core()
    elif cmd == "words":
        cmd_words()
    elif cmd == "chars":
        cmd_chars()
    elif cmd == "extra":
        cmd_extra()
