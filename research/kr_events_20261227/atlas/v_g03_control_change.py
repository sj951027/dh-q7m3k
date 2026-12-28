# -*- coding: utf-8 -*-
"""v_g03_control_change.py — g03(최대주주 변경) 독립 검증 (2026-12-28)

조사자 결과를 믿지 않고 원본 색인(kr_events_pilot.db · filing_index)을 읽기 전용으로 직접 읽어 다시 센다.
atlas_lib 의 classify/stats/split_title 을 쓰지 않는다(import 하지 않음). 제목 쪼개기도 여기서 따로 짰다.
지킨 것: 바깥 호출 0 · 시세 DB 안 엶 · 수익률 계산 없음 · DB 는 mode=ro.
실행(research/kr_events_20261227 에서): python -X utf8 atlas/v_g03_control_change.py
"""
import ast, bisect, json, os, random, re, sqlite3, statistics, sys
from collections import Counter, defaultdict
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(ROOT))
DB = os.path.join(ROOT, "kr_events_pilot.db").replace("\\", "/")
OUT = {}

con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
RAW = con.execute("SELECT rcept_no, pblntf_ty, corp_code, corp_name, corp_cls, report_nm, rcept_dt, rm FROM filing_index").fetchall()
con.close()
print("색인 행:", len(RAW), dict(Counter(r[1] for r in RAW)))
OUT["index_rows"] = len(RAW)

# ── 내 방식의 제목 쪼개기 ─────────────────────────────────────────
# 공백류와 가운뎃점류를 지운다. 도구보다 넓게 잡는다(∙ ⋅ ･ 도 포함) — 도구가 못 지운 변형이 있는지 보려는 것.
DOTS = "\u00b7\u318d\u30fb\u2027\u2022\u2219\u22c5\uff65\u0387\u16eb\u2024"
_TR = {ord(c): None for c in DOTS}
HEAD = re.compile(r"^\[([^\]]*)\]")
TAIL = re.compile(r"\((자율공시|자회사의주요경영사항|종속회사의주요경영사항)\)$")
WRAP = re.compile(r"^주요사항보고서\((.*)\)$")


def my_split(nm):
    s = "".join((nm or "").split()).translate(_TR)
    heads = []
    while True:
        m = HEAD.match(s)
        if not m:
            break
        heads.append(m.group(1))
        s = s[m.end():]
    sub = 1 if ("(자회사의주요경영사항" in s or "(종속회사의주요경영사항" in s) else 0
    while TAIL.search(s):
        s = TAIL.sub("", s)
    m = WRAP.match(s)
    if m:
        s = m.group(1)
        while TAIL.search(s):
            s = TAIL.sub("", s)
    return heads, s, sub


def hk_of(heads):
    if not heads:
        return "orig"
    if "기재정정" in heads or "첨부정정" in heads:
        return "amend"
    if set(heads) == {"첨부추가"}:
        return "attach_add"
    return "other"


def mkt_of(ty, rm):
    rm = rm or ""
    ks = [k for k in "유코넥" if k in rm]
    return ks[0] if (ty == "I" and len(ks) == 1) else "?"


ROWS = []
for rno, ty, cc, name, cls, nm, dt, rm in RAW:
    heads, body, sub = my_split(nm)
    ROWS.append(dict(rno=rno, ty=ty, cc=cc, name=name or "", cls=cls or "", nm=nm or "", dt=dt, rm=rm or "",
                     heads=heads, hk=hk_of(heads), body=body, sub=sub, mkt=mkt_of(ty, rm)))
BY_CORP = defaultdict(list)
for r in ROWS:
    BY_CORP[r["cc"]].append(r)
for v in BY_CORP.values():
    v.sort(key=lambda r: (r["dt"], r["rno"]))
MAXDT = max(r["dt"] for r in ROWS)
YEARS = [str(y) for y in range(2016, 2027)]


def D(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def gap(a, b):
    return (D(b) - D(a)).days


def is_orig(r):
    return r["hk"] in ("orig", "attach_add")


def clean(rs):
    return [r for r in rs if is_orig(r) and not r["sub"] and r["mkt"] != "넥"]


def count(rs):
    o = [r for r in rs if is_orig(r)]
    c = clean(rs)
    yr_o = Counter(r["dt"][:4] for r in o)
    yr_c = Counter(r["dt"][:4] for r in c)
    return dict(n_all=len(rs), n_orig=len(o), n_attach_add=sum(1 for r in rs if r["hk"] == "attach_add"),
                n_amend=sum(1 for r in rs if r["hk"] == "amend"), n_other=sum(1 for r in rs if r["hk"] == "other"),
                n_clean=len(c), corps_clean=len({r["cc"] for r in c}), days_clean=len({(r["cc"], r["dt"]) for r in c}),
                mkt_orig=dict(Counter(r["mkt"] for r in o if not r["sub"])),
                yearly_orig={y: yr_o.get(y, 0) for y in YEARS}, yearly_clean={y: yr_c.get(y, 0) for y in YEARS},
                delisted_now=sum(1 for r in c if r["cls"] == "E"))


# ── 1. 건수 독립 재계산 ──────────────────────────────────────────
def pick(pat, tys=("I",)):
    p = re.compile(pat)
    return [r for r in ROWS if r["ty"] in tys and p.search(r["body"])]


MINE = {
    "chg": pick(r"^최대주주변경$") + pick(r"^최대주주변경\(법원"),
    "chg_exact_only": pick(r"^최대주주변경$"),
    "spa_sign": pick(r"^최대주주변경을수반하는주식양수도계약체결$"),
    "spa_cancel": pick(r"^최대주주변경을수반하는주식양수도계약해제취소등$") + pick(r"^최대주주변경을수반하는주식양수도계약체결\(계약해제취소\)$"),
    "pledge_sign": pick(r"^최대주주변경을수반하는주식담보제공계약체결$"),
    "pledge_cancel": pick(r"^최대주주변경을수반하는주식담보제공계약해제취소등$"),
    "ctrl_sign": pick(r"^경영권변경등에관한계약체결($|\()"),
    "own_chg": pick(r"^최대주주등소유주식변동신고서\(최대주주변경시\)$"),
    "shell_chg": pick(r"^최대주주인명목회사(조합등)?의최대주주변경"),
    "tender_file": pick(r"^공개매수신고서$", ("D",)),
    "ceo_chg": pick(r"^대표이사변경$") + pick(r"^대표이사\(대표집행임원\)변경\(안내공시\)$") + pick(r"^대표집행임원변경$") + pick(r"^대표이사변경\("),
}
OUT["mine"] = {k: count(v) for k, v in MINE.items()}
THEIRS = json.load(open(os.path.join(HERE, "out_g03_control_change.json"), encoding="utf-8"))
print("\n== 1. 건수 대조 (내 코드 대 조사자 out json) ==")
print("%-14s %8s %8s %8s %8s %8s %8s | 조사자: 행/원/정/깨끗/회사/날" % ("subtype", "행", "원공시", "정정", "깨끗", "회사", "회사날"))
diffs = []
for k in ["chg", "spa_sign", "spa_cancel", "pledge_sign", "pledge_cancel", "ctrl_sign", "own_chg", "shell_chg", "tender_file", "ceo_chg"]:
    m = OUT["mine"][k]
    t = THEIRS["subtypes"].get(k, {})
    tt = (t.get("n_all"), t.get("n_orig"), t.get("n_amend"), t.get("n_clean"), t.get("corps_clean"), t.get("event_days_clean"))
    mm = (m["n_all"], m["n_orig"], m["n_amend"], m["n_clean"], m["corps_clean"], m["days_clean"])
    flag = "" if tt == mm else "  <-- 다름"
    if k == "tender_file":
        flag += " (D 는 '그때 시장'을 도구가 앞 I 공시로 메운다 — 깨끗한 수는 비교 대상 아님)"
    print("%-14s %8d %8d %8d %8d %8d %8d | %s%s" % ((k,) + mm + (tt, flag)))
    if tt != mm:
        diffs.append((k, mm, tt))
    ydiff = {y: (m["yearly_clean"][y], t.get("yearly_clean", {}).get(y)) for y in YEARS if m["yearly_clean"][y] != t.get("yearly_clean", {}).get(y)}
    if ydiff and k != "tender_file":
        print("   연도별 깨끗한 원공시가 다른 해:", ydiff)
        diffs.append((k + "_yearly", ydiff))
OUT["diffs"] = [str(x) for x in diffs]
m = OUT["mine"]["chg"]
print("core chg 연도별 원공시(코넥스 포함):", m["yearly_orig"])
print("core chg 연도별 깨끗한 원공시     :", m["yearly_clean"])
print("core chg 그때 시장(원공시):", m["mkt_orig"], "· 첨부추가", m["n_attach_add"], "· 다른 머리표", m["n_other"], "· 지금 상폐", m["delisted_now"])
print("core chg rm 분포(전체 행):", Counter(r["rm"] for r in MINE["chg"]).most_common(8))
print("core chg 머리표 분포:", Counter("+".join(r["heads"]) for r in MINE["chg"]).most_common(8))

# ── 1-b. core 안의 수상한 줄 ─────────────────────────────────────
print("\n== 1-b. core 안의 수상한 줄 ==")
odd = [r for r in MINE["chg"] if r["body"] != "최대주주변경"]
for r in odd:
    print("  꼬리 붙은 줄:", r["rno"], r["dt"], r["name"], repr(r["nm"]), "rm=" + r["rm"], "hk=" + r["hk"])
    for x in BY_CORP[r["cc"]]:
        if abs(gap(r["dt"], x["dt"])) <= 40 and "최대주주" in x["body"]:
            print("      이웃:", x["rno"], x["dt"], x["nm"].strip())
OUT["odd_tail_rows"] = [dict(rno=r["rno"], dt=r["dt"], nm=r["nm"], hk=r["hk"]) for r in odd]
chg_orig = sorted([r for r in MINE["chg"] if is_orig(r)], key=lambda r: r["rno"])
chg_plain_by = defaultdict(list)
for r in chg_orig:
    if r["hk"] == "orig":
        chg_plain_by[r["cc"]].append(r["dt"])
aa = [r for r in MINE["chg"] if r["hk"] == "attach_add"]
aa_dup = 0
for r in aa:
    prev = [d for d in chg_plain_by.get(r["cc"], []) if 0 <= gap(d, r["dt"]) <= 30]
    aa_dup += 1 if prev else 0
    print("  [첨부추가]:", r["rno"], r["dt"], r["name"], "rm=" + r["rm"], "· 앞 30일 안 머리표 없는 본체:", prev)
OUT["attach_add"] = dict(n=len(aa), has_plain_orig_within_30d_before=aa_dup)
# 같은 회사 본체 원공시가 0~7일 안에 또 나온 것(같은 사건의 다시 내기일 수 있음)
cl = sorted(clean(MINE["chg"]), key=lambda r: (r["cc"], r["dt"], r["rno"]))
rep = Counter()
for a, b in zip(cl, cl[1:]):
    if a["cc"] == b["cc"]:
        g = gap(a["dt"], b["dt"])
        rep["같은 날" if g == 0 else "1~7일" if g <= 7 else "8~30일" if g <= 30 else "31일+"] += 1
print("  깨끗한 본체에서 같은 회사 앞 건과의 사이:", dict(rep))
OUT["repeat_gap"] = dict(rep)
first_in_365 = 0
last_by = {}
for r in cl:
    p = last_by.get(r["cc"])
    if p is None or gap(p, r["dt"]) > 365:
        first_in_365 += 1
    last_by[r["cc"]] = r["dt"]
print("  앞 365일 안에 본체가 없던 깨끗한 본체:", first_in_365)
OUT["chg_no_prior_365"] = first_in_365

# ── 2. 눈 대조용 표본 (seed 7 · 13 각 35행 = 70행) ───────────────
print("\n== 2. core 원공시 표본 70행 (seed 7·13 각 35) — 같은 회사 같은 날·앞뒤 1일의 다른 제목을 곁에 ==")
seen = set()
SAMPLE = []
for seed in (7, 13):
    rnd = random.Random(seed)
    pool = [r for r in chg_orig if r["rno"] not in seen]
    for r in rnd.sample(pool, 35):
        seen.add(r["rno"])
        SAMPLE.append((seed, r))
for seed, r in sorted(SAMPLE, key=lambda x: x[1]["dt"]):
    nb = [x for x in BY_CORP[r["cc"]] if x["rno"] != r["rno"] and abs(gap(r["dt"], x["dt"])) <= 1]
    nbs = " | ".join(sorted({x["nm"].strip()[:40] for x in nb}))[:230]
    print("  s%-2d %s %s %s %-10s %s  rm=%s\n        곁: %s" % (seed, r["rno"], r["dt"], r["mkt"], r["name"][:10], r["nm"].strip(), r["rm"], nbs or "-"))
OUT["sample_n"] = len(SAMPLE)

# ── 3. 놓친 것: 조사자 규칙을 내 몸통에 걸어(앞의 것이 이김) 규칙 밖을 본다 ──
RULES = json.load(open(os.path.join(HERE, "rules_g03_control_change.json"), encoding="utf-8"))
SUBS = [(st["key"], st.get("role", "core"), set(st.get("ty", ["B", "I", "D"])), [re.compile(p) for p in st.get("include", [])],
         [re.compile(p) for p in st.get("exclude", [])]) for st in RULES["subtypes"]]
_memo = {}


def rule_of(ty, body):
    k = (ty, body)
    if k not in _memo:
        hit = None
        for key, role, tys, inc, exc in SUBS:
            if ty in tys and any(p.search(body) for p in inc) and not any(p.search(body) for p in exc):
                hit = key
                break
        _memo[k] = hit
    return _memo[k]


for r in ROWS:
    r["rule"] = rule_of(r["ty"], r["body"])
print("\n== 3. 놓친 것 ==")
by_rule = Counter(r["rule"] for r in ROWS if r["rule"])
print("규칙별 행 수(내 몸통에 조사자 규칙을 건 것):", dict(by_rule))
OUT["rule_rows_by_my_body"] = dict(by_rule)


def left(pat, label, exclude=None, top=45, tys=("B", "I", "D")):
    p = re.compile(pat)
    e = re.compile(exclude) if exclude else None
    c, corps, yrs = Counter(), defaultdict(set), defaultdict(list)
    for r in ROWS:
        if r["rule"] is None and r["ty"] in tys and p.search(r["body"]) and not (e and e.search(r["body"])):
            k = (r["ty"], r["body"])
            c[k] += 1
            corps[k].add(r["cc"])
            yrs[k].append(r["dt"][:4])
    print("\n-- %s: 규칙 밖 몸통 %d종 · 행 %d --" % (label, len(c), sum(c.values())))
    for (ty, body), n in c.most_common(top):
        print("   %s %5d %4d %s~%s %s" % (ty, n, len(corps[(ty, body)]), min(yrs[(ty, body)]), max(yrs[(ty, body)]), body[:110]))
    OUT.setdefault("left", {})[label] = dict(bodies=len(c), rows=sum(c.values()), top=[[ty, b, n] for (ty, b), n in c.most_common(top)])
    return c


left(r"최대주주|최다출자|최대출자|최다액출자|지배주주|대주주|주요주주변경", "가. 최대주주·대주주 낱말", exclude=r"^임원주요주주|경영권분쟁소송")
left(r"경영권", "나. 경영권 낱말(분쟁소송 뺌)", exclude=r"경영권분쟁소송|^소송등")
left(r"공개매수|경영지배인", "다. 공개매수·경영지배인 낱말")
left(r"M&A|인수합병|인수예정자|우선협상|공개매각|매각주간|매각추진|인수의향|조건부투자|투자계약|인수계약|회생계획인가|스토킹호스",
     "라. 회생 M&A·매각 추진 낱말", exclude=r"신주인수권|재매각|타법인|자회사|종속회사")
left(r"주식양수도|주식매매계약|지분매각|주식양도|지분양수도|주식및경영권", "마. 양수도·매매계약 낱말", exclude=r"신주인수권|재매각|타법인주식및출자증권")
left(r"대표이사|대표집행임원", "바. 대표이사 낱말(구속·횡령 줄 포함)", top=12)
left(r"[A-Za-z]{5,}.*(hareholder|ontrol|ender|cquisition)|(hareholder|ontrol|ender ?offer|cquisition)", "사. 영문 제목")

# 종류별로 같은 사건이 다른 제목으로 있는지
print("\n-- B(주요사항보고) 안에서 최대주주·경영권·공개매수가 든 몸통 --")
cb = Counter((r["body"]) for r in ROWS if r["ty"] == "B" and re.search(r"최대주주|경영권|공개매수|대주주", r["body"]))
print("   ", cb.most_common(10) or "0건")
OUT["B_ctrl_bodies"] = cb.most_common(10)
print("-- D(지분공시) 몸통 전부 --")
cd = Counter(r["body"] for r in ROWS if r["ty"] == "D")
for b, n in cd.most_common(40):
    print("   D %6d %s%s" % (n, b, "" if rule_of("D", b) else "   <- 규칙 밖"))
OUT["D_bodies"] = cd.most_common(40)

# 쪼개기 차이 점검: 글자·숫자·한글만 남긴 '센 뭉개기'로 '최대주주변경'이 든 행을 다시 세어 규칙 밖을 본다
HARD = re.compile(r"[^0-9A-Za-z가-힣]")
hard_hit = [r for r in ROWS if "최대주주변경" in HARD.sub("", r["nm"])]
print("\n-- 센 뭉개기로 '최대주주변경'이 든 행: %d · 종류 %s · 그중 규칙 밖 %d --" % (
    len(hard_hit), dict(Counter(r["ty"] for r in hard_hit)), sum(1 for r in hard_hit if r["rule"] is None)))
for (ty, b), n in Counter((r["ty"], r["body"]) for r in hard_hit if r["rule"] is None).most_common(30):
    print("   %s %4d %s" % (ty, n, b[:120]))
OUT["hard_squash_chg"] = dict(rows=len(hard_hit), outside_rules=sum(1 for r in hard_hit if r["rule"] is None))
# 도구가 못 지우는 가운뎃점 변형이 실제로 있는가
extra = Counter(ch for r in ROWS for ch in r["nm"] if ch in "\u2219\u22c5\uff65\u0387\u16eb\u2024")
print("-- 도구의 가운뎃점 목록에 없는 변형 글자가 든 횟수:", dict(extra) or "0")
OUT["extra_dot_chars"] = {hex(ord(k)): v for k, v in extra.items()}
# 본체 낱말로 시작하지만 core 가 아닌 I 몸통
print("-- '최대주주변경'으로 시작하는 몸통 전부(종류·규칙) --")
for (ty, b, ru), n in Counter((r["ty"], r["body"], r["rule"]) for r in ROWS if r["body"].startswith("최대주주변경")).most_common(40):
    print("   %s %5d [%s] %s" % (ty, n, ru, b[:100]))

# ── 4. 단정 점검용 재계산 ────────────────────────────────────────
print("\n== 4. 단정 점검 ==")


def dates_by(rs):
    m = defaultdict(list)
    for r in rs:
        m[r["cc"]].append(r["dt"])
    for k in m:
        m[k].sort()
    return m


def first_ge(lst, dt, strict=False):
    if not lst:
        return None
    i = bisect.bisect_right(lst, dt) if strict else bisect.bisect_left(lst, dt)
    return lst[i] if i < len(lst) else None


def near(lst, dt, lo, hi):
    """lst 안에 dt+lo..dt+hi 일(닫힌 구간)인 날이 있는가."""
    if not lst:
        return False
    for x in lst:
        g = gap(dt, x)
        if lo <= g <= hi:
            return True
    return False


CHG_C = clean(MINE["chg"])
chg_by = dates_by([r for r in MINE["chg"] if is_orig(r)])
SIGN_C = clean(MINE["spa_sign"])
ff_cancel = [r for r in ROWS if r["rule"] == "ff_cancel" and is_orig(r)]
cancel_by = dates_by([r for r in MINE["spa_cancel"] if is_orig(r)] + ff_cancel)
cancel_std_by = dates_by([r for r in MINE["spa_cancel"] if is_orig(r)])


def follow(sign, W, cmap, same_day_chg_counts=True):
    res, gc_l, gx_l = Counter(), [], []
    for r in sign:
        nc = first_ge(chg_by.get(r["cc"]), r["dt"], strict=not same_day_chg_counts)
        nx = first_ge(cmap.get(r["cc"]), r["dt"], strict=True)
        gc = gap(r["dt"], nc) if nc else None
        gx = gap(r["dt"], nx) if nx else None
        ic, ix = gc is not None and gc <= W, gx is not None and gx <= W
        if ic and (not ix or gc <= gx):
            res["chg"] += 1
            gc_l.append(gc)
        elif ix:
            res["cancel"] += 1
            gx_l.append(gx)
        else:
            res["none"] += 1
            if gap(r["dt"], MAXDT) < W:
                res["none_not_yet"] += 1
    return dict(n=len(sign), **res, med_chg=statistics.median(gc_l) if gc_l else None, med_cancel=statistics.median(gx_l) if gx_l else None,
                same_day_chg=sum(1 for g in gc_l if g == 0))


f365 = follow(SIGN_C, 365, cancel_by)
print("가. 양수도 체결 → 365일 안:", f365)
print("    표준 해제만:", follow(SIGN_C, 365, cancel_std_by))
print("    같은 날 변경은 빼고(체결 다음 날부터):", follow(SIGN_C, 365, cancel_by, same_day_chg_counts=False))
SIGN_F = [r for r in SIGN_C if gap(r["dt"], MAXDT) >= 365]
print("    365일이 지난 체결만:", follow(SIGN_F, 365, cancel_by))
OUT["follow365"] = f365
OUT["follow365_followable"] = follow(SIGN_F, 365, cancel_by)
OUT["follow365_excl_same_day"] = follow(SIGN_C, 365, cancel_by, same_day_chg_counts=False)
# 체결 뒤의 변경이 '그 계약' 때문인지 제목으로는 모른다 → 변경 ±3일에 3자배정 증자 발행결과가 낀 것을 따로 센다
iss_all_by = dates_by([r for r in ROWS if r["ty"] == "I" and is_orig(r) and re.search(r"^증권발행결과|^유상증자또는주식관련사채등의발행결과", r["body"])])
iss_3p_by = dates_by([r for r in ROWS if r["ty"] == "I" and is_orig(r) and re.search(r"^증권발행결과.*제3자배정유상증자", r["body"])])
via_issue = 0
for r in SIGN_C:
    nc = first_ge(chg_by.get(r["cc"]), r["dt"])
    nx = first_ge(cancel_by.get(r["cc"]), r["dt"], strict=True)
    if nc and gap(r["dt"], nc) <= 365 and (not nx or gap(r["dt"], nc) <= gap(r["dt"], nx)):
        if near(iss_3p_by.get(r["cc"]), nc, -3, 3):
            via_issue += 1
print("    '변경이 먼저' 가운데 그 변경 ±3일에 3자배정 증자 발행결과가 있는 것:", via_issue)
OUT["follow365_chg_with_3p_issue"] = via_issue

# 나. 까닭 어림 — '증자·사채 발행결과 ±3일' 을 증자와 사채로 가른다
print("나. 본체 ±3일 발행결과 줄의 종류")
iss_rows = [r for r in ROWS if r["ty"] == "I" and is_orig(r) and re.search(r"^증권발행결과|^유상증자또는주식관련사채등의발행결과", r["body"])]
iss_by_corp = defaultdict(list)
for r in iss_rows:
    iss_by_corp[r["cc"]].append(r)
kind = Counter()
n_any = n_3p = n_eq = n_bond_only = 0
for r in CHG_C:
    nb = [x for x in iss_by_corp.get(r["cc"], []) if abs(gap(r["dt"], x["dt"])) <= 3]
    if not nb:
        continue
    n_any += 1
    bodies = {x["body"] for x in nb}
    for b in bodies:
        kind[b] += 1
    has_eq = any("유상증자" in b for b in bodies)
    has_3p = any("제3자배정유상증자" in b for b in bodies)
    n_3p += has_3p
    n_eq += has_eq
    n_bond_only += (not has_eq)
print("    본체 %d 중 ±3일 발행결과 줄 있음 %d · 그중 '유상증자' 글자 있음 %d(3자배정 %d) · 유상증자 글자 없음(사채 등) %d" % (len(CHG_C), n_any, n_eq, n_3p, n_bond_only))
print("    그 줄의 몸통:", kind.most_common(8))
OUT["cause_issue_pm3"] = dict(any=n_any, with_equity=n_eq, with_3p=n_3p, no_equity_word=n_bond_only, bodies=kind.most_common(8))

# 다. 희석 결정(B) ±60일
dil_by = dates_by([r for r in ROWS if r["ty"] == "B" and is_orig(r) and re.search(r"유상증자결정|전환사채권발행결정|신주인수권부사채권발행결정|교환사채권발행결정", r["body"])])
dil_all_by = dates_by([r for r in ROWS if r["ty"] == "B" and re.search(r"유상증자결정|전환사채권발행결정|신주인수권부사채권발행결정|교환사채권발행결정", r["body"])])
for nm_, rs in (("본체", CHG_C), ("양수도 체결", SIGN_C)):
    a = sum(1 for r in rs if near(dil_by.get(r["cc"]), r["dt"], -60, 60))
    b = sum(1 for r in rs if near(dil_by.get(r["cc"]), r["dt"], 0, 0))
    a2 = sum(1 for r in rs if near(dil_all_by.get(r["cc"]), r["dt"], -60, 60))
    print("다. %s %d: 희석 결정 원공시 ±60일 %d(%.1f%%) · 같은 날 %d · 정정까지 넣으면 %d" % (nm_, len(rs), a, 100 * a / len(rs), b, a2))
    OUT["dilution60_" + nm_] = dict(n=len(rs), pm60=a, same_day=b, pm60_incl_amend=a2)

# 라. 유가 본체와 own_chg 같은 날
own_by = dates_by([r for r in MINE["own_chg"] if is_orig(r)])
yu = [r for r in CHG_C if r["mkt"] == "유"]
same = sum(1 for r in yu if near(own_by.get(r["cc"]), r["dt"], 0, 0))
print("라. 유가 본체 %d 중 같은 날 own_chg %d(%.1f%%)" % (len(yu), same, 100 * same / len(yu)))
OUT["kospi_same_day_own_chg"] = dict(n=len(yu), same=same)

# 마. 운영 dart_events.classify() — 파일을 실행하지 않고 EVENT_PATTERNS 글자만 읽어 온다(ast)
src = open(os.path.join(REPO, "dart_events.py"), encoding="utf-8").read()
PATS = None
for node in ast.walk(ast.parse(src)):
    if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "EVENT_PATTERNS":
        PATS = ast.literal_eval(node.value)
print("마. 운영 EVENT_PATTERNS:", PATS)
print("    수집기가 받는 종류: pblntf_ty", re.findall(r'"pblntf_ty":\s*"(\w)"', src))


def op_classify(nm):
    for pat, typ in PATS:
        if re.search(pat, nm or ""):
            return typ
    return None


grp = [r for r in ROWS if r["rule"]]
hit = [(r, op_classify(r["nm"])) for r in grp]
hit = [(r, t) for r, t in hit if t]
print("    규칙에 걸린 %d행 중 운영 패턴에 글자로 걸리는 것 %d · 종류별 %s · subtype별 %s" % (
    len(grp), len(hit), dict(Counter(r["ty"] for r, t in hit)), dict(Counter(r["rule"] for r, t in hit))))
for r, t in hit[:14]:
    print("      ", r["ty"], r["rule"], t, r["nm"].strip()[:90])
core_hit = [1 for r in MINE["chg"] if op_classify(r["nm"])]
print("    core 본체 행 중 운영 패턴에 걸리는 것:", len(core_hit), "· 규칙에 걸린 B 종류 행:", sum(1 for r in grp if r["ty"] == "B"))
OUT["op_classify"] = dict(group_rows=len(grp), hit=len(hit), hit_by_ty=dict(Counter(r["ty"] for r, t in hit)), core_hit=len(core_hit),
                          group_B_rows=sum(1 for r in grp if r["ty"] == "B"))

# 바. 호출량 산식
m_ = OUT["mine"]
o = m_["chg"]["n_orig"] + m_["spa_sign"]["n_orig"] + m_["spa_cancel"]["n_orig"] + m_["ctrl_sign"]["n_orig"]
a = m_["chg"]["n_all"] + m_["spa_sign"]["n_all"] + m_["spa_cancel"]["n_all"] + m_["ctrl_sign"]["n_all"]
c = m_["chg"]["n_clean"] + m_["spa_sign"]["n_clean"] + m_["spa_cancel"]["n_clean"] + m_["ctrl_sign"]["n_clean"]
print("바. 권하는 묶음 호출량: 원공시 %d · 정정까지 %d · 깨끗한 원공시만 %d" % (o, a, c))
OUT["calls"] = dict(orig=o, all=a, clean=c)

# 사. 스팩: 본체 ±30일 안에 '기업인수목적' 줄
spac_by = dates_by([r for r in ROWS if r["ty"] in ("I", "B") and "기업인수목적회사" in r["body"]])
spac_name = sum(1 for r in CHG_C if "스팩" in r["name"] or "기업인수목적" in r["name"])
sp = sum(1 for r in CHG_C if near(spac_by.get(r["cc"]), r["dt"], -30, 30))
print("사. 본체 중 ±30일 스팩 줄 %d · 지금 이름에 스팩이 든 회사의 본체 %d" % (sp, spac_name))
OUT["spac"] = dict(pm30=sp, name_now=spac_name)

# 아. 본체 뒤 365일 안의 상폐·실질심사·관리종목 줄(조사자 26.1%) — 낱말을 내 식으로 잡아 자릿수만 본다
bad_by = dates_by([r for r in ROWS if r["ty"] == "I" and re.search(r"상장폐지|상장적격성실질심사|관리종목지정", r["body"])])
bad_after = sum(1 for r in CHG_C if near(bad_by.get(r["cc"]), r["dt"], 1, 365))
bad_before = sum(1 for r in CHG_C if near(bad_by.get(r["cc"]), r["dt"], -365, -1))
print("아. 본체 %d: 뒤 365일 안 상폐·실질심사·관리 줄 %d(%.1f%%) · 앞 365일 안 %d(%.1f%%) · 지금 상폐 %d(%.1f%%)" % (
    len(CHG_C), bad_after, 100 * bad_after / len(CHG_C), bad_before, 100 * bad_before / len(CHG_C),
    m_["chg"]["delisted_now"], 100 * m_["chg"]["delisted_now"] / len(CHG_C)))
OUT["distress"] = dict(after365=bad_after, before365=bad_before)

# ── 5. 더 본 것 ─────────────────────────────────────────────────
print("\n== 5. 더 본 것 ==")
# 5-1. tender_ff(자유 제목 공개매수) 12행 — 회사가 사는 쪽인지 당하는 쪽인지
print("5-1. tender_ff 에 걸린 행 전부")
for r in sorted([r for r in ROWS if r["rule"] == "tender_ff"], key=lambda r: r["dt"]):
    print("     ", r["ty"], r["dt"], r["name"][:14], "|", r["nm"].strip()[:100])

# 5-2. 까닭 어림을 세 칸으로: 제목에 3자배정 증자·출자전환이 적힘 / 사채만 적힘 / 제목이 종류를 안 밝힘
EQ = re.compile(r"제3자배정|유상증자\)|출자전환|유증")
BOND = re.compile(r"CB|BW|EB|전환사채|신주인수권부사채|교환사채|사채")
AMBI = re.compile(r"^(증권발행결과|유상증자또는주식관련사채등의발행결과)$")
c3 = Counter()
for r in CHG_C:
    nb = [x for x in iss_by_corp.get(r["cc"], []) if abs(gap(r["dt"], x["dt"])) <= 3]
    if not nb:
        continue
    bs = {x["body"] for x in nb}
    if any(EQ.search(b) and not AMBI.match(b) for b in bs):
        c3["제목에 3자배정 증자·출자전환"] += 1
    elif any(AMBI.match(b) for b in bs):
        c3["제목이 종류를 안 밝힘(증자인지 사채인지 모름)"] += 1
    elif all(BOND.search(b) for b in bs):
        c3["제목이 사채뿐"] += 1
    else:
        c3["그 밖"] += 1
print("5-2. 본체 ±3일 발행결과 704건을 세 칸으로:", dict(c3), "· 본체 대비 %", {k: round(100 * v / len(CHG_C), 1) for k, v in c3.items()})
OUT["cause_issue_split3"] = dict(c3)

# 5-3. 표본에서 곁에 또 '최대주주변경'이 있던 세 건과 같은 날 겹친 다섯 쌍
print("5-3. 같은 회사 본체가 0~1일 사이에 또 있는 것(깨끗한 본체)")
seen_pair = 0
for a, b in zip(cl, cl[1:]):
    if a["cc"] == b["cc"] and gap(a["dt"], b["dt"]) <= 1:
        seen_pair += 1
        print("      %s %s rm=%s  /  %s %s rm=%s  %s" % (a["rno"], a["dt"], a["rm"], b["rno"], b["dt"], b["rm"], a["name"][:14]))
OUT["chg_pairs_within_1d"] = seen_pair

# 5-4. 유가 own_chg(변경시 신고서) 가운데 곁에 본체가 없는 것 — 본체 제목 없이 주인이 바뀐 유가 사건 후보
chg_all_by = dates_by([r for r in MINE["chg"]])
own_o = [r for r in MINE["own_chg"] if is_orig(r)]
no7 = [r for r in own_o if not near(chg_all_by.get(r["cc"]), r["dt"], -7, 7)]
no30 = [r for r in own_o if not near(chg_all_by.get(r["cc"]), r["dt"], -30, 30)]
print("5-4. own_chg 원공시 %d 중 ±7일 안에 본체(정정 포함)가 없는 것 %d · ±30일에도 없는 것 %d" % (len(own_o), len(no7), len(no30)))
for r in sorted(no30, key=lambda r: r["dt"])[:12]:
    nb = sorted({x["nm"].strip()[:36] for x in BY_CORP[r["cc"]] if x["rno"] != r["rno"] and abs(gap(r["dt"], x["dt"])) <= 3})
    print("      %s %s %-12s 곁: %s" % (r["dt"], r["mkt"], r["name"][:12], " | ".join(nb)[:170] or "-"))
OUT["own_chg_without_chg"] = dict(n=len(own_o), no_pm7=len(no7), no_pm30=len(no30))

# 5-5. 담보제공계약 체결의 정정
ps = MINE["pledge_sign"]
print("5-5. 담보 체결 머리표:", Counter("+".join(r["heads"]) for r in ps).most_common(5))
first_o = {}
for r in sorted(ps, key=lambda r: r["dt"]):
    if is_orig(r) and r["cc"] not in first_o:
        first_o[r["cc"]] = r["dt"]
ds = [gap(first_o[r["cc"]], r["dt"]) for r in ps if r["hk"] == "amend" and r["cc"] in first_o and r["dt"] >= first_o[r["cc"]]]
print("     정정이 그 회사 첫 원공시로부터 지난 날: n=%d 중앙 %s · 2년 넘음 %.1f%%" % (len(ds), statistics.median(ds), 100 * sum(1 for x in ds if x > 730) / len(ds)))
OUT["pledge_amend"] = dict(n=len(ds), median_days=statistics.median(ds))

# 5-6. 회생·공개매각 M&A 절차 줄(규칙 밖) — 주인이 바뀌는 길인데 g03 규칙에 없다
MNA = re.compile(r"M&A|공개매각|인수예정자|조건부투자계약|매각주간사|인가전M&A")
MNA_X = re.compile(r"신주인수권|재매각|타법인|자회사|종속회사|부동산|투자조합|조회공시|풍문|인수관련|인수를위한|소송")
mna = [r for r in ROWS if r["rule"] is None and r["ty"] == "I" and MNA.search(r["body"]) and not MNA_X.search(r["body"])]
mna_o = [r for r in mna if is_orig(r)]
mna_c = clean(mna)
fol = sum(1 for r in mna_c if near(chg_by.get(r["cc"]), r["dt"], 0, 365))
print("5-6. 회생·공개매각 M&A 절차 줄(규칙 밖): 행 %d · 원공시 %d · 깨끗한 원공시 %d · 회사 %d · 몸통 %d종 · 뒤 365일 안에 본체가 있는 것 %d(%.1f%%)" % (
    len(mna), len(mna_o), len(mna_c), len({r["cc"] for r in mna_c}), len({r["body"] for r in mna}), fol, 100 * fol / max(1, len(mna_c))))
for b, n in Counter(r["body"] for r in mna).most_common(200):
    print("      %3d %s" % (n, b[:105]))
OUT["mna_process_outside_rules"] = dict(rows=len(mna), orig=len(mna_o), clean=len(mna_c), corps=len({r["cc"] for r in mna_c}), chg_within_365=fol)
plan = [r for r in ROWS if r["rule"] is None and r["ty"] == "I" and r["body"] == "회생계획인가" and is_orig(r)]
pf = sum(1 for r in plan if near(chg_by.get(r["cc"]), r["dt"], -30, 180))
print("     '회생계획인가' 원공시 %d 중 −30~+180일 안에 본체가 있는 것 %d" % (len(plan), pf))
OUT["rehab_plan"] = dict(orig=len(plan), chg_m30_p180=pf)

# 5-7. 본체의 '실마리 없음' 786건 가운데 같은 날 대량보유(일반)·임원주요주주 보고가 있는 것(주식이 실제 오간 흔적)
d5_by = dates_by([r for r in ROWS if r["ty"] == "D" and r["body"].startswith("주식등의대량보유상황보고서")])
with5 = sum(1 for r in CHG_C if near(d5_by.get(r["cc"]), r["dt"], -5, 5))
print("5-7. 본체 %d 중 ±5일 안에 대량보유 보고(D)가 있는 것 %d(%.1f%%)" % (len(CHG_C), with5, 100 * with5 / len(CHG_C)))
OUT["chg_with_5pct_report_pm5"] = with5

with open(os.path.join(HERE, "out_v_g03_control_change.json"), "w", encoding="utf-8") as f:
    json.dump(OUT, f, ensure_ascii=False, indent=1)
print("\n저장: atlas/out_v_g03_control_change.json")
