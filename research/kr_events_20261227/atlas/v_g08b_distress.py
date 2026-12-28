# -*- coding: utf-8 -*-
"""v_g08b_distress.py — g08b_distress(감사의견·거래정지·관리/상폐·불성실공시·회생) 독립 검증 (2026-12-28)

지킨 것: 바깥 호출 0건 · 시세 DB 를 열지 않음 · 수익률 계산 없음 · 색인 DB(kr_events_pilot.db)는 읽기 전용.
atlas_lib 를 import 하지 않는다 — 제목 쪼개기 · 그때 시장 · 분류 · 집계를 여기서 따로 짰다.
규칙 파일(JSON)의 정규식만 '정의'로 읽는다(도구가 그 정의대로 세는지 보려는 것).

사용(research/kr_events_20261227 폴더에서):
  python -X utf8 atlas/v_g08b_distress.py count            # 1) 건수 독립 재계산 + out json 대조
  python -X utf8 atlas/v_g08b_distress.py sample OUT.txt   # 2) core 원공시 표본(seed 7·13) + core 몸통 사전
  python -X utf8 atlas/v_g08b_distress.py missed OUT.txt   # 3) 규칙 밖에 남은 관련 몸통
  python -X utf8 atlas/v_g08b_distress.py claims           # 4) 노트의 단정 문장을 색인에서 다시 셈
"""
import json, os, random, re, sqlite3, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DB = os.path.join(ROOT, "kr_events_pilot.db")
RULES = os.path.join(HERE, "rules_g08b_distress.json")
OUTJ = os.path.join(HERE, "out_g08b_distress.json")
VOUT = os.path.join(HERE, "out_v_g08b_distress.json")
YEARS = [str(y) for y in range(2016, 2027)]

# ---------- 제목 쪼개기(내 방식: 글자 하나씩 걸러 내고, 꼬리는 문자열 비교로 뗀다) ----------
DROP = set(" \t\r\n\u3000\u00a0\u00b7\u318d\u30fb\u2027\u2022")
TAILS = ("(자율공시)", "(자회사의주요경영사항)", "(종속회사의주요경영사항)")


def my_split(title):
    s = "".join(ch for ch in (title or "") if ch not in DROP and not ch.isspace())
    heads = []
    while s[:1] == "[" and "]" in s:
        k = s.index("]")
        heads.append(s[1:k])
        s = s[k + 1:]
    sub = int("(자회사의주요경영사항" in s or "(종속회사의주요경영사항" in s)
    auto = int("(자율공시" in s)

    def cut(x):
        moved = True
        while moved:
            moved = False
            for t in TAILS:
                if x.endswith(t):
                    x = x[:-len(t)]
                    moved = True
        return x
    s = cut(s)
    if s.startswith("주요사항보고서(") and s.endswith(")"):
        s = cut(s[len("주요사항보고서("):-1])
    if not heads:
        hk = "orig"
    elif "기재정정" in heads or "첨부정정" in heads:
        hk = "amend"
    elif set(heads) == {"첨부추가"}:
        hk = "attach"
    else:
        hk = "other"
    return heads, s, sub, auto, hk


def load_rows():
    con = sqlite3.connect("file:%s?mode=ro" % DB.replace("\\", "/"), uri=True)
    rows = con.execute("SELECT rcept_no, pblntf_ty, corp_code, corp_name, corp_cls, report_nm, rcept_dt, rm FROM filing_index").fetchall()
    con.close()
    return rows


def market_then(rows):
    """그때 시장: I 는 자기 rm(유/코/넥 중 하나만 있을 때) · 그 밖은 같은 회사의 가장 가까운 앞 I(없으면 가장 이른 뒤 I) · 없으면 '?'."""
    MK = {"유": "Y", "코": "K", "넥": "N"}
    own = {}
    line = defaultdict(list)
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty != "I":
            continue
        got = [MK[k] for k in MK if k in (rm or "")]
        if len(got) == 1:
            own[rno] = got[0]
            line[cc].append((dt, rno, got[0]))
    for cc in line:
        line[cc].sort()
    out = {}
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if rno in own:
            out[rno] = own[rno]
            continue
        lst = line.get(cc)
        if not lst:
            out[rno] = "?"
            continue
        prev = None
        for d, r, m in lst:          # 선형 탐색(이분 탐색을 일부러 안 씀 — 도구와 다른 길)
            if (d, r) <= (dt, rno):
                prev = m
            else:
                break
        out[rno] = prev if prev is not None else lst[0][2]
    return out


def load_rules():
    g = json.load(open(RULES, encoding="utf-8"))
    for st in g["subtypes"]:
        st["_i"] = [re.compile(p) for p in st.get("include", [])]
        st["_x"] = [re.compile(p) for p in st.get("exclude", [])]
        st["_ty"] = set(st.get("ty", ["B", "I", "D"]))
    return g


def first_win(g, ty, body):
    for st in g["subtypes"]:
        if ty in st["_ty"] and any(p.search(body) for p in st["_i"]) and not any(p.search(body) for p in st["_x"]):
            return st["key"]
    return None


def prepare(only_market_for=None):
    rows = load_rows()
    g = load_rules()
    cache = {}
    recs = []
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        heads, body, sub, auto, hk = my_split(nm)
        k = cache.get((ty, body))
        if k is None:
            k = first_win(g, ty, body) or ""
            cache[(ty, body)] = k
        recs.append(dict(rno=rno, ty=ty, cc=cc, name=name or "", cls=cls or "", nm=nm, dt=dt, rm=rm or "", heads=heads, body=body, sub=sub, auto=auto, hk=hk, key=k))
    return rows, g, recs


def agg(rs, mk):
    orig = [r for r in rs if r["hk"] in ("orig", "attach")]
    amend = sum(1 for r in rs if r["hk"] == "amend")
    clean = [r for r in orig if not r["sub"] and mk[r["rno"]] != "N"]
    yr = Counter(r["dt"][:4] for r in clean)
    return dict(n_all=len(rs), n_orig=len(orig), n_amend=amend, n_other=sum(1 for r in rs if r["hk"] == "other"),
                n_clean=len(clean), corps=len({r["cc"] for r in clean}), days=len({(r["cc"], r["dt"]) for r in clean}),
                yearly={y: yr.get(y, 0) for y in YEARS}, n_sub=sum(1 for r in orig if r["sub"]),
                mkt=dict(Counter(mk[r["rno"]] for r in orig if not r["sub"])))


def cmd_count():
    rows, g, recs = prepare()
    mk = market_then(rows)
    by = defaultdict(list)
    for r in recs:
        if r["key"]:
            by[r["key"]].append(r)
    theirs = json.load(open(OUTJ, encoding="utf-8"))
    res, diffs = {}, []
    print("subtype              role     행(내/조사자)     원공시          정정        깨끗          회사       (회사,날)   연도별 차이")
    for st in g["subtypes"]:
        k = st["key"]
        a = agg(by.get(k, []), mk)
        t = theirs["subtypes"].get(k, {})
        res[k] = dict(role=st["role"], **a)
        pairs = [("n_all", "n_all"), ("n_orig", "n_orig"), ("n_amend", "n_amend"), ("n_clean", "n_clean"), ("corps", "corps_clean"), ("days", "event_days_clean")]
        d = [(m, a[m], t.get(n)) for m, n in pairs if a[m] != t.get(n)]
        yd = [(y, a["yearly"][y], (t.get("yearly_clean") or {}).get(y)) for y in YEARS if a["yearly"][y] != (t.get("yearly_clean") or {}).get(y)]
        if d or yd:
            diffs.append((k, d, yd))
        print("%-20s %-8s %6d/%-6s %6d/%-6s %5d/%-5s %6d/%-6s %5d/%-5s %5d/%-5s %s" % (
            k, st["role"], a["n_all"], t.get("n_all"), a["n_orig"], t.get("n_orig"), a["n_amend"], t.get("n_amend"), a["n_clean"], t.get("n_clean"),
            a["corps"], t.get("corps_clean"), a["days"], t.get("event_days_clean"), yd or ""))
    core = [r for st in g["subtypes"] if st["role"] == "core" for r in by.get(st["key"], [])]
    a = agg(core, mk)
    t = theirs.get("core_total", {})
    res["core_total"] = a
    print("core 합: 행 %d/%s · 원공시 %d/%s · 정정 %d/%s · 깨끗 %d/%s · 회사 %d/%s · (회사,날) %d/%s · 자회사 줄 %d/%s" % (
        a["n_all"], t.get("n_all"), a["n_orig"], t.get("n_orig"), a["n_amend"], t.get("n_amend"), a["n_clean"], t.get("n_clean"),
        a["corps"], t.get("corps_clean"), a["days"], t.get("event_days_clean"), a["n_sub"], t.get("n_sub_line")))
    print("core 연도별(내): " + " ".join("%s:%d" % (y[2:], a["yearly"][y]) for y in YEARS))
    print("core 연도별(조사자): " + " ".join("%s:%s" % (y[2:], (t.get("yearly_clean") or {}).get(y)) for y in YEARS))
    print("core 그때 시장(내):", a["mkt"], " 조사자:", t.get("mkt_then_own_orig"))
    print("어긋난 subtype 수:", len(diffs), diffs[:20])

    # 두 번째 길: 규칙을 쓰지 않고 원제목(공백만 지움)에 낱말이 '들어 있는지'만 센다 — 규칙의 ^ 고정·ty 제한이 놓친 것을 본다.
    naive = {
        "audit_nonclean": r"반기검토.{0,6}의견부적정",
        "self_flag": r"내부결산시점관리종목지정|자본잠식50%이상또는매출액50억원미만|자본전액잠식사실|자본금전액잠식",
        "audit_delay": r"(감사보고서|검토보고서).{0,12}(지연|연기)",
        "unf_notice": r"불성실공시법인지정예고",
        "unf_desig": r"불성실공시법인지정(?!예고)",
        "rehab_apply": r"회생절차개시신청",
        "bankr_apply": r"파산신청|파산선고",
        "default": r"부도발생|사채원리금미지급|대출원리금연체|채권원리금미지급",
        "workout": r"채권은행등의관리절차개시",
        "halt_any": r"매매거래정지",
    }
    print("\n[두 번째 길] 원제목에 낱말이 든 행(종류별) 대 규칙이 그 subtype 으로 보낸 행")
    nv = {}
    for k, pat in naive.items():
        p = re.compile(pat)
        hit = [r for r in recs if p.search("".join(r["nm"].split()))]
        to = Counter(r["key"] or "(규칙 밖)" for r in hit)
        nv[k] = dict(n=len(hit), by_ty=dict(Counter(r["ty"] for r in hit)), to=dict(to.most_common(12)))
        print("  %-15s 낱말 든 행 %6d %s → %s" % (k, len(hit), nv[k]["by_ty"], nv[k]["to"]))
    json.dump(dict(mine=res, diffs=[(k, d, yd) for k, d, yd in diffs], naive=nv), open(VOUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def cmd_sample(path):
    rows, g, recs = prepare()
    mk = market_then(rows)
    by = defaultdict(list)
    for r in recs:
        if r["key"]:
            by[r["key"]].append(r)
    with open(path, "w", encoding="utf-8") as f:
        for st in g["subtypes"]:
            if st["role"] != "core":
                continue
            k = st["key"]
            rs = sorted([r for r in by[k] if r["hk"] in ("orig", "attach")], key=lambda r: r["rno"])
            f.write("\n#### %s — 원공시 %d\n" % (k, len(rs)))
            f.write("-- 몸통 사전(전부)\n")
            for b, n in Counter((r["ty"], r["body"]) for r in by[k]).most_common():
                f.write("   %5d %s %s\n" % (n, b[0], b[1]))
            for seed in (7, 13):
                pick = random.Random(seed * 1000 + len(k)).sample(rs, min(20, len(rs)))
                f.write("-- seed %d\n" % seed)
                for r in sorted(pick, key=lambda x: x["dt"]):
                    f.write("   %s %s %s %s sub%d %-14s | %s | rm=%s\n" % (r["dt"], r["ty"], mk[r["rno"]], r["cls"], r["sub"], r["name"][:14], r["nm"].strip(), r["rm"]))
    print("표본 →", path)


WORDS = (r"감사|의견거절|부적정|비적정|거래정지|매매정지|불성실|관리종목|상장폐지|상폐|상장페지|실질심사|회생|파산|부도|미지급|연체|잠식|워크아웃|"
         r"채권은행|채권금융기관|채권단|자율협약|환기종목|정리매매|개선기간|영업정지|해산|청산|계속기업|감사인|한정의견|법정관리|화의|기업구조조정|"
         r"구조개선|경영정상화|디폴트|지급불능|기한이익상실|suspension|delist|audit")


def cmd_missed(path):
    rows, g, recs = prepare()
    p = re.compile(WORDS, re.I)
    out = Counter()
    corp = defaultdict(set)
    for r in recs:
        if not r["key"] and p.search(r["body"]):
            out[(r["ty"], r["body"])] += 1
            corp[(r["ty"], r["body"])].add(r["cc"])
    # 규칙의 ty 제한 때문에 빠진 것: 어떤 subtype 의 include 에는 걸리는데 종류가 달라 규칙 밖인 행
    tyblock = Counter()
    for r in recs:
        if r["key"]:
            continue
        for st in g["subtypes"]:
            if r["ty"] not in st["_ty"] and any(q.search(r["body"]) for q in st["_i"]) and not any(q.search(r["body"]) for q in st["_x"]):
                tyblock[(st["key"], r["ty"], r["body"])] += 1
                break
    with open(path, "w", encoding="utf-8") as f:
        f.write("규칙 밖인데 낱말이 든 몸통 %d종 · 행 %d\n" % (len(out), sum(out.values())))
        for (ty, b), n in out.most_common():
            f.write("%s %6d %5d %s\n" % (ty, n, len(corp[(ty, b)]), b))
        f.write("\n[종류(ty) 제한 때문에 규칙 밖] %d종 · 행 %d\n" % (len(tyblock), sum(tyblock.values())))
        for (k, ty, b), n in tyblock.most_common():
            f.write("%-16s %s %5d %s\n" % (k, ty, n, b))
    print("규칙 밖 관련 몸통 %d종 · 행 %d · ty 제한으로 빠진 행 %d →" % (len(out), sum(out.values()), sum(tyblock.values())), path)


def cmd_claims():
    rows, g, recs = prepare()
    mk = market_then(rows)
    nos = lambda s: "".join(s.split())
    # (가) '주권매매거래정지…' 제목의 시장
    halt = [r for r in recs if r["body"].startswith("주권매매거래정지")]
    print("(가) body 가 '주권매매거래정지'로 시작: 행 %d · 몸통 %d종 · 종류 %s · rm 시장 %s" % (
        len(halt), len({r["body"] for r in halt}), dict(Counter(r["ty"] for r in halt)), dict(Counter(mk[r["rno"]] for r in halt))))
    anyhalt = [r for r in recs if "매매거래정지" in r["body"] or "거래정지" in r["body"]]
    print("    '거래정지'가 든 모든 행 %d · 그때 시장 %s" % (len(anyhalt), dict(Counter(mk[r["rno"]] for r in anyhalt))))
    y = Counter(r["body"] for r in anyhalt if mk[r["rno"]] == "Y")
    print("    유가증권 쪽 '거래정지' 몸통 상위:", y.most_common(15))
    # (나) 감사보고서제출 제목의 의견 낱말
    ar = [r for r in recs if r["body"].startswith("감사보고서제출")]
    op = re.compile(r"의견|적정|한정|거절|부적정|비적정")
    print("(나) 감사보고서제출 행 %d · 의견 낱말 든 행 %d · 몸통 %d종" % (len(ar), sum(1 for r in ar if op.search(r["nm"])), len({r["body"] for r in ar})))
    # (다) 관리종목지정 / 환기종목지정 제목
    for w in ("관리종목지정", "관리종목지정해제", "투자주의환기종목지정", "관리종목"):
        hit = [r for r in recs if w in nos(r["nm"])]
        st = Counter(r["body"] for r in hit if r["body"].startswith(w))
        print("(다) 제목에 '%s' 든 행 %d · 그 낱말로 시작하는 몸통 %s" % (w, len(hit), st.most_common(5)))
    # (라) 호출량 산식: 원공시 수
    by = defaultdict(list)
    for r in recs:
        if r["key"]:
            by[r["key"]].append(r)
    keys = ["audit_nonclean", "self_flag", "halt_rumor", "halt_other", "unf_desig", "rehab_apply", "bankr_apply", "default", "workout"]
    no = {k: sum(1 for r in by[k] if r["hk"] in ("orig", "attach")) for k in keys}
    na = {k: sum(1 for r in by[k] if r["hk"] == "amend") for k in keys}
    print("(라) 호출 묶음 원공시:", no, "합", sum(no.values()), "· 정정", na, "합", sum(na.values()))
    core = [st["key"] for st in g["subtypes"] if st["role"] == "core"]
    print("    core 원공시 합", sum(1 for k in core for r in by[k] if r["hk"] in ("orig", "attach")), "· 정정 포함", sum(len(by[k]) for k in core))
    print("    감사보고서제출 원공시", sum(1 for r in by["audit_report"] if r["hk"] in ("orig", "attach")), "· 회사", len({r["cc"] for r in by["audit_report"]}))
    # (마) 운영 dart_events.classify 와의 겹침은 따로(v_g08b_distress.py 는 운영 코드를 import 하지 않는다 — 정규식을 글자로 옮겨 센다)
    ops = [("자기주식취득신탁계약체결", None), ("자기주식취득신탁계약해지", None), ("자기주식취득결정", None), ("자기주식처분결정", None),
           ("유상증자결정", None), ("전환사채권발행결정", None), ("무상증자결정", None), ("감자결정", None)]
    b_rows = [r for r in recs if r["ty"] == "B" and r["key"]]
    print("(마) 이 갈래에 걸린 B 행 %d · 몸통 상위 %s" % (len(b_rows), Counter(r["body"] for r in b_rows).most_common(12)))
    print("    그 가운데 운영 8종 낱말이 든 행:", sum(1 for r in b_rows if any(w in r["body"] for w, _ in ops)))
    # (바) 정정 비율 · SPAC 이름
    spac = re.compile(r"기업인수목적|스팩|SPAC", re.I)
    fund = re.compile(r"리츠|위탁관리부동산|부동산투자회사|선박투자|인프라투융자|맥쿼리|유전개발|자원개발")
    cl = [r for k in core for r in by[k] if r["hk"] in ("orig", "attach") and not r["sub"] and mk[r["rno"]] != "N"]
    print("(바) core 깨끗 %d · SPAC 이름 %d · 리츠/펀드 이름 %d · 뺀 뒤 %d · 회사 %d" % (
        len(cl), sum(1 for r in cl if spac.search(r["name"])), sum(1 for r in cl if fund.search(r["name"]) and not spac.search(r["name"])),
        sum(1 for r in cl if not spac.search(r["name"]) and not fund.search(r["name"])),
        len({r["cc"] for r in cl if not spac.search(r["name"]) and not fund.search(r["name"])})))
    print("    subtype 별 SPAC 이름:", {k: sum(1 for r in by[k] if r["hk"] in ("orig", "attach") and not r["sub"] and mk[r["rno"]] != "N" and spac.search(r["name"])) for k in core})
    # (사) 깨끗한 원공시에 남은 시장 모름
    print("(사) core 깨끗 가운데 시장 모름(?):", dict(Counter(r["key"] for r in cl if mk[r["rno"]] == "?")))
    # (아) 같은 회사·같은 날 겹치기: core 안에서 한 (회사,날)에 여러 subtype
    dd = defaultdict(set)
    for r in cl:
        dd[(r["cc"], r["dt"])].add(r["key"])
    multi = Counter(tuple(sorted(v)) for v in dd.values() if len(v) > 1)
    print("(아) core (회사,날) %d · 두 subtype 이상 겹친 날 %d · 상위 %s" % (len(dd), sum(multi.values()), multi.most_common(8)))


def _ord(d):
    import datetime
    return datetime.date(int(d[:4]), int(d[4:6]), int(d[6:8])).toordinal()


S2_DANGER = ["감사의견거절", "감사의견한정", "관리종목", "상장폐지", "주권매매거래정지", "거래정지", "횡령", "배임", "분식회계", "회생절차", "법정관리", "워크아웃", "자본잠식"]
S2_STRONG = ["사실무근", "정지해제"]
S2_SOFT = ["해명", "부인", "조회공시", "미확정"]
# ↑ stage2_risk_filter_v2_6.py 51~79줄을 눈으로 읽고 옮겨 적은 것(운영 코드를 import 하지 않는다). 낱말이 바뀌면 여기도 고쳐야 한다.


def s2(nm):
    n = (nm or "").replace(" ", "")
    if not any(k in n for k in S2_DANGER):
        return "none"
    if any(k in n for k in S2_STRONG):
        return "fp"
    if any(k in n for k in S2_SOFT):
        return "soft"
    return "danger"


def cmd_extra():
    rows, g, recs = prepare()
    mk = market_then(rows)
    spac = re.compile(r"기업인수목적|스팩|SPAC", re.I)
    fund = re.compile(r"리츠|위탁관리부동산|부동산투자회사|선박투자|인프라투융자|맥쿼리|유전개발|자원개발")
    core = [st["key"] for st in g["subtypes"] if st["role"] == "core"]
    is_orig = lambda r: r["hk"] in ("orig", "attach")
    is_clean = lambda r: is_orig(r) and not r["sub"] and mk[r["rno"]] != "N"
    by = defaultdict(list)
    for r in recs:
        if r["key"]:
            by[r["key"]].append(r)
    out = {}

    # ── A. '소속부변경' — 코스닥 관리종목·환기종목 지정의 다른 제목일 수 있나(날짜로만 본다 · 원문은 안 연다) ──
    sec = [r for r in recs if r["body"].startswith("소속부변경") and is_orig(r)]
    mon = Counter(r["dt"][4:6] for r in sec)
    may_first = sum(1 for r in sec if r["dt"][4:6] == "05" and int(r["dt"][6:8]) <= 7) + sum(1 for r in sec if r["dt"][4:8] in ("0430", "0429", "0428"))
    sec_by_cc = defaultdict(list)
    for r in sec:
        sec_by_cc[r["cc"]].append(_ord(r["dt"]))
    print("[A] 소속부변경 원공시 %d · 회사 %d · 시장 %s · 달별 %s · 4월말~5월 첫주 %d" % (
        len(sec), len(sec_by_cc), dict(Counter(mk[r["rno"]] for r in sec)), dict(sorted(mon.items())), may_first))
    A = {}
    tests = [("주권매매거래정지(관리종목지정사유발생)", lambda r: r["body"] == "주권매매거래정지(관리종목지정사유발생)"),
             ("주권매매거래정지(관리종목지정우려)", lambda r: r["body"] == "주권매매거래정지(관리종목지정우려)"),
             ("주권매매거래정지(상장폐지사유발생)", lambda r: r["body"] == "주권매매거래정지(상장폐지사유발생)"),
             ("주권매매거래정지(상장적격성실질심사대상(사유발생))", lambda r: r["body"] == "주권매매거래정지(상장적격성실질심사대상(사유발생))"),
             ("반기 비적정(audit_nonclean)", lambda r: r["key"] == "audit_nonclean"),
             ("불성실공시법인지정(unf_desig)", lambda r: r["key"] == "unf_desig"),
             ("불성실공시법인지정예고(unf_notice)", lambda r: r["key"] == "unf_notice"),
             ("감사보고서제출(audit_report · 대조군)", lambda r: r["key"] == "audit_report")]
    for name, f in tests:
        ev = {(r["cc"], r["dt"]) for r in recs if r["key"] and f(r) and is_clean(r) and mk[r["rno"]] == "K" and not spac.search(r["name"])}
        hit5 = sum(1 for cc, dt in ev if any(0 <= x - _ord(dt) <= 5 for x in sec_by_cc.get(cc, [])))
        hit30 = sum(1 for cc, dt in ev if any(0 <= x - _ord(dt) <= 30 for x in sec_by_cc.get(cc, [])))
        A[name] = dict(n=len(ev), sec_0_5d=hit5, sec_0_30d=hit30)
        print("    %-44s (회사,날) %5d · 0~5일 안 소속부변경 %4d(%.1f%%) · 0~30일 %4d(%.1f%%)" % (name, len(ev), hit5, 100 * hit5 / max(1, len(ev)), hit30, 100 * hit30 / max(1, len(ev))))
    # 거꾸로: 5월 정기(4/28~5/7)가 아닌 소속부변경 가운데, 같은 회사의 이 갈래 제목(±5일)이 있는 것
    grp_by_cc = defaultdict(list)
    for r in recs:
        if r["key"] and g and r["key"] not in ("audit_report", "mkt_misc"):
            grp_by_cc[r["cc"]].append((_ord(r["dt"]), r["key"]))
    adhoc = [r for r in sec if not (r["dt"][4:6] == "05" and int(r["dt"][6:8]) <= 7) and r["dt"][4:8] not in ("0428", "0429", "0430")]
    near = Counter()
    for r in adhoc:
        ks = {k for o, k in grp_by_cc.get(r["cc"], []) if abs(o - _ord(r["dt"])) <= 5}
        near["어느 것이든"] += bool(ks)
        for k in ks:
            near[k] += 1
    print("    정기(4/28~5/7) 밖 소속부변경 %d · ±5일 안에 이 갈래 제목이 있는 것 %d · 상위 %s" % (len(adhoc), near["어느 것이든"], near.most_common(9)[1:]))
    out["A_section_change"] = dict(n_orig=len(sec), corps=len(sec_by_cc), by_month=dict(sorted(mon.items())), tests=A, adhoc=len(adhoc), adhoc_near=dict(near.most_common(12)))

    # ── B. '2단계 낱말이 못 잡는 제목 = 새 정보' 다시 보기: 같은 회사에 걸리는 제목이 같은 날/앞 365일 안에 있었나 ──
    danger_by_cc = defaultdict(list)
    for r in recs:
        if s2(r["nm"]) == "danger":
            danger_by_cc[r["cc"]].append(_ord(r["dt"]))
    for cc in danger_by_cc:
        danger_by_cc[cc].sort()
    B = {}
    print("[B] 제목이 2단계 '위험' 낱말에 안 걸리는 subtype — (회사,날) 기준, 같은 회사의 '위험' 제목이 있었나(색인 B·I·D 만 — 정기보고서 등은 못 봄)")
    for k in ("unf_notice", "unf_desig", "audit_delay", "audit_rumor", "default", "bankr_apply", "workout"):
        cl = [r for r in by[k] if is_clean(r)]
        title_hit = sum(1 for r in cl if s2(r["nm"]) == "danger")
        ev = {(r["cc"], r["dt"]) for r in cl}
        same = sum(1 for cc, dt in ev if _ord(dt) in danger_by_cc.get(cc, []))
        prior = sum(1 for cc, dt in ev if any(0 <= _ord(dt) - x <= 365 for x in danger_by_cc.get(cc, [])))
        prior_strict = sum(1 for cc, dt in ev if any(1 <= _ord(dt) - x <= 365 for x in danger_by_cc.get(cc, [])))
        B[k] = dict(n_clean=len(cl), title_danger=title_hit, days=len(ev), same_day_danger=same, prior365_incl_same=prior, prior365_before=prior_strict, new=len(ev) - prior)
        print("    %-12s 깨끗 %5d(제목 자체가 걸림 %d) · (회사,날) %5d · 같은 날 위험 제목 %4d · 앞 365일(같은 날 포함) %4d(%.1f%%) · 앞 1~365일 %4d · 정말 새 깃발 %4d" % (
            k, len(cl), title_hit, len(ev), same, prior, 100 * prior / max(1, len(ev)), prior_strict, len(ev) - prior))
    tot_days = sum(v["days"] for v in B.values()); tot_new = sum(v["new"] for v in B.values())
    print("    합: (회사,날) %d 가운데 앞 365일(같은 날 포함)에 위험 제목이 없던 것 %d(%.1f%%) — 조사자의 '새 정보 3,907건'은 제목 수" % (tot_days, tot_new, 100 * tot_new / tot_days))
    # 절차성 정지가 '위험'으로 걸리는 것(운영 낱말의 엇나감 — 사실 확인만)
    hp = [r for r in by["halt_proc"] if is_clean(r)]
    print("    절차성 정지(halt_proc) 깨끗 %d 가운데 제목이 '위험'으로 걸리는 것 %d" % (len(hp), sum(1 for r in hp if s2(r["nm"]) == "danger")))
    df = [r for r in by["delist_final"] if is_clean(r)]
    print("    delist_final 깨끗 %d: %s" % (len(df), dict(Counter(s2(r["nm"]) for r in df))))
    out["B_stage2_new_info"] = B

    # ── C. 불성실공시 사슬 ──
    dn, dd, dnot = defaultdict(set), defaultdict(set), defaultdict(set)
    for k, d in (("unf_notice", dn), ("unf_desig", dd), ("unf_not", dnot)):
        for r in by[k]:
            if is_clean(r):
                d[r["cc"]].add(_ord(r["dt"]))
    lim = _ord("20260930")
    n_ev = [(cc, o) for cc, s in dn.items() for o in s if o <= lim]
    to_d = sum(1 for cc, o in n_ev if any(o < x <= o + 90 for x in dd.get(cc, ())))
    to_n = sum(1 for cc, o in n_ev if any(o < x <= o + 90 for x in dnot.get(cc, ())))
    d_ev = [(cc, o) for cc, s in dd.items() for o in s]
    d_prior = sum(1 for cc, o in d_ev if any(o - 90 <= x < o for x in dn.get(cc, ())))
    print("[C] 불성실 예고 (회사,날) %d(2026-09-30 까지) → 90일 안 지정 %d(%.1f%%) · 미지정 %d(%.1f%%) / 지정 (회사,날) %d 가운데 앞 90일 안 예고 %d" % (
        len(n_ev), to_d, 100 * to_d / len(n_ev), to_n, 100 * to_n / len(n_ev), len(d_ev), d_prior))
    out["C_unf_chain"] = dict(notice_days=len(n_ev), to_desig_90d=to_d, to_not_90d=to_n, desig_days=len(d_ev), desig_with_prior_notice=d_prior)

    # ── D. 경고 제목 뒤 1년 안 '굳은 정지' — 내 정의로 다시(사건 단위 + 회사의 첫 사건만) ──
    HARDW = re.compile(r"상장폐지사유|상장페지사유|실질심사|회생절차|파산|사업보고서미제출|은행관리|자본전액잠식")
    marks, rels = defaultdict(list), defaultdict(list)
    for r in recs:
        if not r["key"] or not is_orig(r):
            continue
        o = _ord(r["dt"])
        if r["key"] == "halt_ext" or (r["key"] == "halt_delist" and HARDW.search(r["body"])):
            marks[r["cc"]].append(o)
        elif r["key"] in ("resume_good", "resume_other", "resume_rumor") or (r["key"] == "delist_final" and "정리매매" in r["body"]):
            rels[r["cc"]].append(o)

    def in_hard(cc, o):
        lh = max([x for x in marks.get(cc, []) if x < o], default=None)
        if lh is None or o - lh > 400:
            return False
        lr = max([x for x in rels.get(cc, []) if x < o], default=None)
        return lr is None or lr < lh

    last_full = _ord("20251224")
    D = {}
    print("[D] 코스닥 · SPAC 이름 뺌 · 2025-12-24 까지 · 그때 굳은 정지 중이 아니던 것 → 뒤 0~365일 안 굳은 정지 표시")
    for k in ("unf_notice", "unf_desig", "audit_delay", "default", "bankr_apply", "audit_rumor", "warn", "self_flag", "audit_nonclean"):
        ev = sorted({(r["cc"], _ord(r["dt"])) for r in by[k] if is_clean(r) and mk[r["rno"]] == "K" and not spac.search(r["name"])}, key=lambda x: x[1])
        free = [(cc, o) for cc, o in ev if o <= last_full and not in_hard(cc, o)]
        hit = sum(1 for cc, o in free if any(o <= x <= o + 365 for x in marks.get(cc, [])))
        hit31 = sum(1 for cc, o in free if not any(o <= x <= o + 30 for x in marks.get(cc, [])) and any(o + 31 <= x <= o + 365 for x in marks.get(cc, [])))
        n31 = sum(1 for cc, o in free if not any(o <= x <= o + 30 for x in marks.get(cc, [])))
        seen, first = set(), []
        for cc, o in ev:
            if cc not in seen:
                seen.add(cc)
                if o <= last_full and not in_hard(cc, o):
                    first.append((cc, o))
        fhit = sum(1 for cc, o in first if any(o <= x <= o + 365 for x in marks.get(cc, [])))
        D[k] = dict(days_free=len(free), hard_1y=hit, first_per_corp=len(first), first_hard_1y=fhit, free_after30=n31, hard_31_365=hit31)
        print("    %-14s 사건 %4d → %4d(%.1f%%) · 회사의 첫 사건만 %4d → %4d(%.1f%%) · 30일 안에 안 멈춘 %4d → 31~365일 %4d(%.1f%%)" % (
            k, len(free), hit, 100 * hit / max(1, len(free)), len(first), fhit, 100 * fhit / max(1, len(first)), n31, hit31, 100 * hit31 / max(1, n31)))
    out["D_hard_halt_1y"] = D

    # ── E. delist_final 의 같은 날 겹침 ──
    dfc = [r for r in by["delist_final"] if is_clean(r)]
    dd2 = defaultdict(list)
    for r in dfc:
        dd2[(r["cc"], r["dt"])].append(r["body"])
    multi = Counter(len(v) for v in dd2.values())
    ex = [(k, v) for k, v in dd2.items() if len(v) >= 3][:3]
    print("[E] delist_final 깨끗 %d · (회사,날) %d · 회사 %d · 한 날의 행 수 분포 %s · 예 %s" % (len(dfc), len(dd2), len({k[0] for k in dd2}), dict(sorted(multi.items())), ex))
    same_title = sum(1 for v in dd2.values() if len(v) > len(set(v)))
    print("    같은 제목이 같은 날 두 번 이상인 (회사,날):", same_title)
    out["E_delist_final_dup"] = dict(n=len(dfc), days=len(dd2), per_day=dict(multi), same_title_days=same_title)

    # ── F. 유가증권시장 줄: 이 갈래에서 유가(rm=유) 회사가 내는/받는 제목(잡음 뺌) ──
    yb = Counter()
    for r in recs:
        if r["key"] and is_clean(r) and mk[r["rno"]] == "Y" and r["ty"] == "I":
            yb[(r["key"], re.sub(r"\(.*", "", r["body"])[:22] + ("(" + r["body"].split("(", 1)[1][:34] if "(" in r["body"] else ""))] += 1
    role = {st["key"]: st["role"] for st in g["subtypes"]}
    print("[F] 유가증권 줄(잡음 subtype 뺌) 상위:")
    for (k, b), n in [x for x in yb.most_common(400) if role[x[0][0]] != "noise" and x[0][0] != "audit_report"][:40]:
        print("    %5d %-15s %s" % (n, k, b))
    ky = Counter(r["key"] for r in recs if r["key"] and is_clean(r) and mk[r["rno"]] == "Y")
    print("    subtype 별 유가 깨끗:", {k: ky[k] for k in ky if role[k] != "noise"})

    # ── G. 표본(seed 7·13 · subtype 마다 20행씩)에 붙인 깃발 ──
    flags = Counter(); n_s = 0
    for st in g["subtypes"]:
        if st["role"] != "core":
            continue
        k = st["key"]
        rs = sorted([r for r in by[k] if is_orig(r)], key=lambda r: r["rno"])
        for seed in (7, 13):
            for r in random.Random(seed * 1000 + len(k)).sample(rs, min(20, len(rs))):
                n_s += 1
                if r["sub"]:
                    flags["자회사 줄(깨끗에서 빠짐)"] += 1
                elif mk[r["rno"]] == "N":
                    flags["코넥스(깨끗에서 빠짐)"] += 1
                elif spac.search(r["name"]):
                    flags["SPAC 이름"] += 1
                elif fund.search(r["name"]):
                    flags["리츠·펀드 이름"] += 1
                elif mk[r["rno"]] == "?":
                    flags["시장 모름(비상장으로 보임)"] += 1
    print("[G] 표본 %d행의 깃발: %s" % (n_s, dict(flags)))
    out["G_sample_flags"] = dict(n=n_s, flags=dict(flags))

    # ── H. core 안에서 같은 사건을 두 번 세는 정도: (회사,날) · 3일 창으로 묶기 ──
    ev = sorted({(r["cc"], _ord(r["dt"])) for k in core for r in by[k] if is_clean(r)})
    cl3 = 0; last = {}
    for cc, o in ev:
        if cc not in last or o - last[cc] > 3:
            cl3 += 1
        last[cc] = o
    print("[H] core 깨끗 %d · (회사,날) %d · 같은 회사 3일 안 이어진 것을 하나로 묶으면 %d" % (sum(1 for k in core for r in by[k] if is_clean(r)), len(ev), cl3))
    out["H_core_dedupe"] = dict(days=len(ev), clusters_3d=cl3)

    # ── I. warn 의 사유(재무 부실이 아닌 것) ──
    w = [r for r in by["warn"] if is_clean(r)]
    nd = re.compile(r"주식분산|거래량미달|분산기준")
    mcap = re.compile(r"시가총액|주가")
    print("[I] warn 깨끗 %d · 주식분산·거래량 사유 %d · 시가총액·주가 사유 %d(그중 2026 %d) · 유가 '상장폐지기준해당' %d" % (
        len(w), sum(1 for r in w if nd.search(r["body"])), sum(1 for r in w if mcap.search(r["body"])),
        sum(1 for r in w if mcap.search(r["body"]) and r["dt"][:4] == "2026"), sum(1 for r in w if "상장폐지기준해당" in r["body"])))
    ad = [r for r in by["audit_delay"] if is_clean(r)]
    print("    audit_delay 깨끗 %d · 연도별 %s · 지금도 상장(cls Y/K) %d" % (len(ad), dict(sorted(Counter(r["dt"][:4] for r in ad).items())), sum(1 for r in ad if r["cls"] in ("Y", "K"))))
    un = [r for r in by["unf_notice"] if is_clean(r)]
    print("    unf_notice 깨끗 %d · 지금도 상장(cls Y/K) %d · 지금 상폐(E) %d" % (len(un), sum(1 for r in un if r["cls"] in ("Y", "K")), sum(1 for r in un if r["cls"] == "E")))
    d = json.load(open(VOUT, encoding="utf-8")) if os.path.exists(VOUT) else {}
    d["extra"] = out
    json.dump(d, open(VOUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def cmd_base():
    """바탕 비율: 해마다 (그 해에 굳은 정지 표시가 처음 붙은 코스닥 회사) ÷ (그 해 코스닥 거래소공시를 낸 회사) — SPAC 이름 뺌."""
    rows, g, recs = prepare()
    mk = market_then(rows)
    spac = re.compile(r"기업인수목적|스팩|SPAC", re.I)
    HARDW = re.compile(r"상장폐지사유|상장페지사유|실질심사|회생절차|파산|사업보고서미제출|은행관리|자본전액잠식")
    filer = defaultdict(set)
    marks = defaultdict(list)
    rels = defaultdict(list)
    for r in recs:
        if r["ty"] == "I" and mk[r["rno"]] == "K" and not spac.search(r["name"]):
            filer[r["dt"][:4]].add(r["cc"])
        if not r["key"] or r["hk"] not in ("orig", "attach") or mk[r["rno"]] != "K" or spac.search(r["name"]):
            continue
        o = _ord(r["dt"])
        if r["key"] == "halt_ext" or (r["key"] == "halt_delist" and HARDW.search(r["body"])):
            marks[r["cc"]].append((o, r["dt"][:4]))
        elif r["key"] in ("resume_good", "resume_other", "resume_rumor") or (r["key"] == "delist_final" and "정리매매" in r["body"]):
            rels[r["cc"]].append(o)
    start = defaultdict(set)
    for cc, ms in marks.items():
        ms.sort()
        prev = None
        for o, y in ms:
            released = prev is not None and any(prev < x < o for x in rels.get(cc, []))
            if prev is None or released or o - prev > 400:
                start[y].add(cc)
            prev = o
    for y in YEARS:
        print("  %s 굳은 정지가 시작된 회사 %3d ÷ 코스닥 공시 회사 %4d = %.1f%%" % (y, len(start[y]), len(filer[y]), 100 * len(start[y]) / max(1, len(filer[y]))))
    # 불성실 예고를 받은 적 없는 회사·해의 바탕(대조): 그 해 예고·지정이 없던 코스닥 회사 가운데 그 해 굳은 정지가 시작된 비율
    unf = defaultdict(set)
    for r in recs:
        if r["key"] in ("unf_notice", "unf_desig") and r["hk"] in ("orig", "attach"):
            unf[r["dt"][:4]].add(r["cc"]); unf[str(int(r["dt"][:4]) + 1)].add(r["cc"])
    a = sum(len(start[y] - unf[y]) for y in YEARS); b = sum(len(filer[y] - unf[y]) for y in YEARS)
    c = sum(len(start[y] & unf[y]) for y in YEARS); d = sum(len(filer[y] & unf[y]) for y in YEARS)
    print("  회사·해 합: 그 해나 앞 해에 불성실 예고·지정이 없던 쪽 %d ÷ %d = %.1f%% · 있던 쪽 %d ÷ %d = %.1f%%" % (a, b, 100 * a / b, c, d, 100 * c / d))


if __name__ == "__main__":
    c = sys.argv[1] if len(sys.argv) > 1 else "count"
    if c == "base":
        cmd_base()
        sys.exit(0)
    if c == "extra":
        cmd_extra()
        sys.exit(0)
    if c == "count":
        cmd_count()
    elif c == "sample":
        cmd_sample(sys.argv[2])
    elif c == "missed":
        cmd_missed(sys.argv[2])
    elif c == "claims":
        cmd_claims()
