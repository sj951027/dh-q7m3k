# -*- coding: utf-8 -*-
"""v_g09_treasury_direct.py — g09(자기주식 처분/직접 취득) 독립 검증 (2026-12-28 · 검증자)

atlas_lib 의 classify/stats/split_title 을 쓰지 않는다. 원본 색인 kr_events_pilot.db(filing_index)를
읽기 전용으로 열어 제목 쪼개기·머리표·그때 시장·건수를 따로 짠 코드로 센다.
지키는 것: DART 호출 0 · 시세 DB 안 엶 · 수익률 계산 없음 · 쓰는 파일 없음(화면 출력만).
실행(작업 폴더에서): python -X utf8 atlas/v_g09_treasury_direct.py [절 이름 …]
  절: count diag ops cooc chain k41 missed sample  (없으면 전부)
"""
import ast, bisect, os, random, re, sqlite3, sys
from collections import Counter, defaultdict
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DB = os.path.join(ROOT, "kr_events_pilot.db").replace("\\", "/")
REPO = os.path.dirname(os.path.dirname(ROOT))
SECS = set(sys.argv[1:]) or {"count", "diag", "ops", "cooc", "chain", "k41", "missed", "sample"}
YEARS = [str(y) for y in range(2016, 2027)]

con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
ROWS = con.execute("SELECT rcept_no, pblntf_ty, corp_code, corp_name, stock_code, corp_cls, report_nm, rcept_dt, rm FROM filing_index").fetchall()
con.close()
print("색인 행 %d" % len(ROWS))

# ---------- 내 방식의 제목 쪼개기 ----------
_GAP = re.compile(r"[\s\u00b7\u318d\u30fb\u2027\u2022\u2219\u22c5\uff65]+")   # 공백·가운뎃점류(도구보다 넓게)
_HEAD = re.compile(r"^\[([^\]]*)\]")


def my_split(nm):
    s = _GAP.sub("", nm or "")
    heads = []
    while True:
        m = _HEAD.match(s)
        if not m:
            break
        heads.append(m.group(1))
        s = s[m.end():]
    return heads, s


def my_hk(heads):
    if not heads:
        return "orig"
    if "기재정정" in heads or "첨부정정" in heads:
        return "amend"
    if set(heads) == {"첨부추가"}:
        return "attach_add"
    return "other"


CORE = {"주요사항보고서(자기주식처분결정)": "dp", "주요사항보고서(자기주식취득결정)": "aq",
        "자기주식처분결정": "dp", "자기주식취득결정": "aq"}

# ---------- 그때 시장(내 방식): 같은 회사의 접수일 이하 마지막 거래소공시(I)의 rm ----------
MK = {"유": "Y", "코": "K", "넥": "N"}
tl = defaultdict(list)
for rno, ty, cc, name, sc, cls, nm, dt, rm in ROWS:
    if ty == "I":
        mm = [k for k in "유코넥" if k in (rm or "")]
        if len(mm) == 1:
            tl[cc].append((dt, MK[mm[0]]))
for cc in tl:
    tl[cc].sort()
tl_d = {cc: [x[0] for x in v] for cc, v in tl.items()}


def mkt_then(cc, dt):
    """→ (시장, 근거: 'prev'|'next'|'none', 가장 가까운 앞 I 까지 날수 또는 뒤 I 까지 날수)"""
    ds = tl_d.get(cc)
    if not ds:
        return "?", "none", None
    i = bisect.bisect_right(ds, dt)
    if i > 0:
        return tl[cc][i - 1][1], "prev", (d8(dt) - d8(ds[i - 1])).days
    return tl[cc][0][1], "next", (d8(ds[0]) - d8(dt)).days


def d8(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


core = {"dp": [], "aq": []}
for rno, ty, cc, name, sc, cls, nm, dt, rm in ROWS:
    heads, rest = my_split(nm)
    if ty == "B" and rest in CORE:
        m, how, gap = mkt_then(cc, dt)
        core[CORE[rest]].append(dict(rno=rno, cc=cc, name=name or "", sc=(sc or "").strip(), cls=cls or "", nm=nm, dt=dt, rm=rm or "",
                                     heads=heads, hk=my_hk(heads), mkt=m, how=how, gap=gap))


def is_orig(r):
    return r["hk"] in ("orig", "attach_add")


def clean(rs):          # 도구 정의 그대로: 원공시 − 자회사 줄(B 본체엔 없음) − 그때 코넥스
    return [r for r in rs if is_orig(r) and r["mkt"] != "N"]


def yk(rs):
    return [r for r in rs if is_orig(r) and r["mkt"] in ("Y", "K")]


if "count" in SECS:
    print("\n=== [count] core 건수 독립 재계산 ===")
    for k in ("dp", "aq", "both"):
        rs = core["dp"] + core["aq"] if k == "both" else core[k]
        hk = Counter(r["hk"] for r in rs)
        o = [r for r in rs if is_orig(r)]
        c = clean(rs)
        y = Counter(r["dt"][:4] for r in c)
        yo = Counter(r["dt"][:4] for r in o)
        print("%s: 행 %d · 원공시 %d(첨부추가 %d) · 정정 %d(비율 %.3f) · 다른 머리표 %d" % (
            k, len(rs), len(o), hk["attach_add"], hk["amend"], hk["amend"] / len(o), hk["other"]))
        print("   머리표 조합:", Counter("+".join(r["heads"]) for r in rs).most_common(12))
        print("   그때 시장(원공시):", dict(Counter(r["mkt"] for r in o)))
        print("   깨끗한 원공시 %d · 회사 %d · (회사,날) %d · 유·코만 %d(회사 %d)" % (
            len(c), len({r["cc"] for r in c}), len({(r["cc"], r["dt"]) for r in c}), len(yk(rs)), len({r["cc"] for r in yk(rs)})))
        print("   연도별 깨끗한 원공시:", " ".join("%s:%d" % (yy[2:], y[yy]) for yy in YEARS))
        print("   연도별 원공시 전체  :", " ".join("%s:%d" % (yy[2:], yo[yy]) for yy in YEARS))
        print("   회사 수(전체 행) %d · 회사 수(유·코 깨끗한 원공시) %d" % (len({r["cc"] for r in rs}), len({r["cc"] for r in yk(rs)})))

if "diag" in SECS:
    print("\n=== [diag] 깨끗한 원공시 안의 '살 수 없는 줄' 점검 ===")
    for k in ("dp", "aq"):
        rs = core[k]
        c = clean(rs)
        unk = [r for r in c if r["mkt"] == "?"]
        print("%s: 그때 시장 모름 %d · 그중 종목코드 있음 %d · 지금 구분 %s" % (
            k, len(unk), sum(1 for r in unk if r["sc"]), dict(Counter(r["cls"] for r in unk))))
        print("   모름인데 종목코드 있는 회사:", Counter((r["name"], r["sc"], r["cls"]) for r in unk if r["sc"]).most_common(15))
        nx = [r for r in c if r["how"] == "next"]
        b = Counter("≤30일" if r["gap"] <= 30 else ("31~180일" if r["gap"] <= 180 else ">180일") for r in nx)
        print("   앞 거래소공시가 없어 '뒤' 공시로 시장을 붙인 줄 %d: %s" % (len(nx), dict(b)))
        far = [r for r in nx if r["gap"] > 180]
        print("     >180일(상장 전 공시로 보이는 줄) %d · 회사 %d · 예:" % (len(far), len({r["cc"] for r in far})),
              [(r["name"], r["dt"], r["gap"], r["sc"]) for r in sorted(far, key=lambda x: -x["gap"])[:8]])
        mid = [r for r in nx if 30 < r["gap"] <= 180]
        print("     31~180일 %d 예:" % len(mid), [(r["name"], r["dt"], r["gap"]) for r in mid[:6]])
        pv = [r for r in c if r["how"] == "prev"]
        stale = [r for r in pv if r["gap"] > 400]
        # 뒤에도 I 공시가 없는가(상폐 뒤 공시)
        dead = [r for r in stale if bisect.bisect_right(tl_d[r["cc"]], r["dt"]) == len(tl_d[r["cc"]])]
        print("   앞 거래소공시가 400일 넘게 먼 줄 %d · 그 뒤에도 거래소공시가 없는 줄(상폐 뒤로 보임) %d · 예:" % (len(stale), len(dead)),
              [(r["name"], r["dt"], r["gap"], r["cls"]) for r in dead[:8]])
        print("   rm 분포(전체 행):", Counter(r["rm"] for r in rs).most_common(10))
        o = [r for r in rs if is_orig(r)]
        print("   접수번호 앞 8자리≠접수일: 원공시 %d · 깨끗한 %d" % (sum(1 for r in o if r["rno"][:8] != r["dt"]), sum(1 for r in c if r["rno"][:8] != r["dt"])))
        # 첨부추가 = 앞선 원공시의 다시 내기인가
        aa = [r for r in rs if r["hk"] == "attach_add"]
        byc = defaultdict(list)
        for r in rs:
            if r["hk"] == "orig":
                byc[r["cc"]].append(r["dt"])
        dup = 0
        for r in aa:
            if any(0 <= (d8(r["dt"]) - d8(x)).days <= 30 for x in byc[r["cc"]]):
                dup += 1
        print("   첨부추가 %d 가운데 같은 회사 원공시가 앞 30일 안에 있는 것 %d" % (len(aa), dup))
        # 같은 회사·같은 날 원공시 둘 이상
        cd = Counter((r["cc"], r["dt"]) for r in c)
        print("   같은 회사·같은 날 깨끗한 원공시 둘 이상: 묶음 %d · 남는 행 %d" % (sum(1 for v in cd.values() if v > 1), sum(v - 1 for v in cd.values() if v > 1)))
        # 이름으로 본 특수 회사(스팩·리츠·투자회사·우선주 등)
        sp = Counter()
        for r in c:
            for w in ("스팩", "기업인수목적", "리츠", "위탁관리", "투자회사", "인프라", "유한"):
                if w in r["name"]:
                    sp[w] += 1
        print("   이름에 특수 낱말:", dict(sp))
        # 반복 회사
        pc = Counter(r["cc"] for r in yk(rs))
        n5 = [v for v in pc.values() if v >= 5]
        print("   유·코 회사 %d · 한 번만 %d · 5번 이상 %d곳 %d건(%.0f%%)" % (len(pc), sum(1 for v in pc.values() if v == 1), len(n5), sum(n5), 100 * sum(n5) / sum(pc.values())))
        mon = Counter(r["dt"][4:6] for r in c)
        print("   달별 깨끗한 원공시:", " ".join("%s:%d" % (m, mon[m]) for m in sorted(mon)))
        print("   많은 달:", Counter(r["dt"][:6] for r in c).most_common(5))

if "ops" in SECS:
    print("\n=== [ops] 운영 dart_events.EVENT_PATTERNS 를 파일에서 글자 그대로 읽어 대 봄 ===")
    src = open(os.path.join(REPO, "dart_events.py"), encoding="utf-8").read()
    blk = src[src.index("EVENT_PATTERNS = ["):]
    blk = blk[blk.index("["):blk.index("\n]") + 2]
    import warnings
    warnings.simplefilter("ignore")
    PATS = ast.literal_eval(blk)
    print("   패턴:", PATS)

    def ops(nm):
        for pat, typ in PATS:
            if re.search(pat, nm or ""):
                return typ
        return None
    for k in ("dp", "aq"):
        print("   %s 전체 행의 운영 분류:" % k, dict(Counter(ops(r["nm"]) for r in core[k])))
    # 운영 buyback / buyback_sell 로 잡히는 B 제목 전부(본체 말고 무엇이 같은 이름으로 섞이나)
    mix = defaultdict(Counter)
    for rno, ty, cc, name, sc, cls, nm, dt, rm in ROWS:
        if ty == "B":
            t = ops(nm)
            if t in ("buyback", "buyback_sell"):
                mix[t][my_split(nm)[1]] += 1
    for t in mix:
        print("   운영 %s 로 잡히는 주요사항(B) 몸통:" % t, mix[t].most_common(8))

# ---------- 같은 날 동반 ----------
if "cooc" in SECS or "chain" in SECS or "k41" in SECS:
    pass

if "cooc" in SECS:
    print("\n=== [cooc] 같은 회사·같은 날 동반(깨끗한 원공시의 회사·날) ===")
    day = defaultdict(set)      # (cc, dt) → {꼬리표}
    for rno, ty, cc, name, sc, cls, nm, dt, rm in ROWS:
        heads, rest = my_split(nm)
        if my_hk(heads) not in ("orig", "attach_add"):
            continue
        tag = None
        if ty == "B" and "교환사채권발행결정" in rest:
            tag = "eb"
        elif ty == "B" and "전환사채권발행결정" in rest:
            tag = "cb"
        elif ty == "I" and rest.startswith("주식소각결정") and "자회사" not in rest and "종속회사" not in rest:
            tag = "retire"
        elif ty == "B" and rest == "주요사항보고서(자기주식취득신탁계약체결결정)":
            tag = "trust_new"
        elif ty == "B" and rest == "주요사항보고서(자기주식취득신탁계약해지결정)":
            tag = "trust_end"
        if tag:
            day[(cc, dt)].add(tag)
    for k in ("dp", "aq"):
        days = {(r["cc"], r["dt"]) for r in clean(core[k])}
        cnt = Counter()
        for d in days:
            for t in day.get(d, ()):
                cnt[t] += 1
        other = {(r["cc"], r["dt"]) for r in clean(core["aq" if k == "dp" else "dp"])}
        print("   %s 회사·날 %d: %s · 처분↔취득 같은 날 %d" % (k, len(days), dict(cnt), len(days & other)))
        if k == "dp":
            eb_y = Counter(d[1][:4] for d in days if "eb" in day.get(d, ()))
            print("      처분+교환사채 같은 날 연도별:", dict(sorted(eb_y.items())))
            ykd = {(r["cc"], r["dt"]) for r in yk(core[k])}
            print("      유·코만: 회사·날 %d 중 교환사채 %d · 소각 %d" % (len(ykd), sum(1 for d in ykd if "eb" in day.get(d, ())), sum(1 for d in ykd if "retire" in day.get(d, ()))))

if "chain" in SECS:
    print("\n=== [chain] 정정이 뒤에 붙은 원공시(호출량 산식의 1,199 점검) ===")
    for k in ("dp", "aq"):
        rs = sorted(core[k], key=lambda r: (r["cc"], r["dt"], r["rno"]))
        byc = defaultdict(list)
        for r in rs:
            byc[r["cc"]].append(r)
        n400 = n400_yk = nnext = 0
        for cc, lst in byc.items():
            for i, r in enumerate(lst):
                if not is_orig(r):
                    continue
                nxt = next((x["dt"] for x in lst[i + 1:] if is_orig(x)), None)
                am = [x for x in lst[i + 1:] if x["hk"] == "amend" and 0 <= (d8(x["dt"]) - d8(r["dt"])).days <= 400]
                if am:
                    n400 += 1
                    if r["mkt"] in ("Y", "K"):
                        n400_yk += 1
                    if any(nxt is None or x["dt"] <= nxt for x in am):
                        nnext += 1
        print("   %s: 뒤 400일 안에 정정이 있는 원공시 %d(유·코만 %d) · 다음 원공시 전에 정정이 있는 것 %d" % (k, n400, n400_yk, nnext))
        print("      회사 수: 전체 행 %d · 원공시 %d · 유·코 깨끗한 원공시 %d" % (
            len({r["cc"] for r in rs}), len({r["cc"] for r in rs if is_orig(r)}), len({r["cc"] for r in yk(rs)})))

if "k41" in SECS:
    print("\n=== [k41] K41 창(2023-06-26~2026-11-10) 대 그 앞·뒤 (유·코 깨끗한 원공시) ===")
    for k in ("dp", "aq"):
        y = yk(core[k])
        w = Counter("before" if r["dt"] < "20230626" else ("k41" if r["dt"] <= "20261110" else "after") for r in y)
        wc = {x: len({r["cc"] for r in y if ("before" if r["dt"] < "20230626" else ("k41" if r["dt"] <= "20261110" else "after")) == x}) for x in w}
        k41def = [r for r in core[k] if r["hk"] == "orig" and r["mkt"] in ("Y", "K") and "20230626" <= r["dt"] <= "20261110"]
        # 운영 수집기식: 지금 종목코드 있음 + 지금 구분 Y/K(수집 시점 값의 어림)
        now_yk = [r for r in core[k] if r["hk"] == "orig" and r["sc"] and r["cls"] in ("Y", "K") and "20230626" <= r["dt"] <= "20261110"]
        print("   %s: %s · 회사 %s · K41 식(머리표 없음·그때 유·코) 창 안 %d · 지금 구분 유·코+종목코드 창 안 %d" % (k, dict(w), wc, len(k41def), len(now_yk)))

if "missed" in SECS:
    print("\n=== [missed] 넓은 낱말로 전 색인을 훑어 본체 밖에 남은 제목 ===")
    WIDE = re.compile(r"자기주식|자사주|자기주권|자사주식|자기지분|자가주식|自己|자기株|[Tt]reasury|[Bb]uy-?[Bb]ack|바이백|이익소각|주식매수선택권|자기사채|"
                      r"스톡옵션|상여.*주식|주식.*상여|우리사주|주식기준보상|양도제한조건부|RSU|공개매수")
    grp = defaultdict(lambda: [0, set(), "9999", "0000"])
    for rno, ty, cc, name, sc, cls, nm, dt, rm in ROWS:
        heads, rest = my_split(nm)
        if WIDE.search(rest) and not (ty == "B" and rest in CORE):
            g = grp[(ty, rest)]
            g[0] += 1
            g[1].add(cc)
            g[2] = min(g[2], dt[:4])
            g[3] = max(g[3], dt[:4])
    items = sorted(grp.items(), key=lambda kv: -kv[1][0])
    print("   걸린 몸통 %d종 · 행 %d" % (len(items), sum(v[0] for _, v in items)))
    for (ty, rest), v in items[:70]:
        print("   %s %6d %5d %s~%s %s" % (ty, v[0], len(v[1]), v[2], v[3], rest))
    # 본체 제목의 변형(공백·가운뎃점 지운 뒤에도 글자가 다른 것): '자기주식' + (처분|취득|매입|매도|매각|교부|양도|출연) 가 든 모든 종류
    print("   --- '자기주식/자사주' + 동사 낱말이 든 제목 가운데 본체가 아닌 것(종류별) ---")
    VERB = re.compile(r"(자기주식|자사주|자기주권).*(처분|취득|매입|매도|매각|교부|양도|출연|지급)|(처분|취득|매입|매도|매각|교부|양도|출연|지급).*(자기주식|자사주|자기주권)")
    c2 = Counter()
    for (ty, rest), v in items:
        if VERB.search(rest):
            c2[(ty, rest)] = v[0]
    for (ty, rest), n in c2.most_common(60):
        print("   %s %6d %s" % (ty, n, rest))
    print("   종류별 합:", dict(Counter({ty: 0 for ty in "BID"}) + Counter({t: sum(n for (ty, _), n in c2.items() if ty == t) for t in "BID"})))

if "ilines" in SECS or not sys.argv[1:]:
    print("\n=== [ilines] 거래소공시(I)인데 자회사 꼬리가 없는 '자기주식…결정' 줄 — 본인 사건이 I 로만 나온 것인가 ===")
    bday = defaultdict(list)
    for k in ("dp", "aq"):
        for r in core[k]:
            bday[r["cc"]].append((r["dt"], k, r["hk"]))
    trust_b = defaultdict(list)
    for rno, ty, cc, name, sc, cls, nm, dt, rm in ROWS:
        heads, rest = my_split(nm)
        if ty == "B" and rest.startswith("주요사항보고서(자기주식취득신탁계약"):
            trust_b[cc].append((dt, rest[-5:-1], my_hk(heads)))
    for rno, ty, cc, name, sc, cls, nm, dt, rm in ROWS:
        heads, rest = my_split(nm)
        if ty == "I" and re.match(r"^자기주식(처분결정|취득결정|취득신탁계약체결결정|취득신탁계약해지결정)$", rest):
            near = [x for x in bday[cc] + trust_b[cc] if abs((d8(x[0]) - d8(dt)).days) <= 5]
            print("  %s %s %-12s %s rm=%s · 같은 회사 주요사항(B) ±5일: %s" % (rno, dt, (name or "")[:12], nm.strip(), rm, near or "없음"))

if "tender" in SECS or not sys.argv[1:]:
    print("\n=== [tender] 지분공시(D)의 공개매수신고서 — 회사가 제 주식을 공개매수하는 것(직접 취득의 한 방법) ===")
    c2 = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
    td = c2.execute("SELECT rcept_no, corp_code, corp_name, flr_nm, report_nm, rcept_dt FROM filing_index WHERE pblntf_ty='D' AND report_nm LIKE '%공개매수신고서%'").fetchall()
    c2.close()
    aq_days = defaultdict(list)
    for r in core["aq"]:
        if is_orig(r):
            aq_days[r["cc"]].append(r["dt"])
    self_o = [t for t in td if not my_split(t[4])[0] and _GAP.sub("", t[3] or "") == _GAP.sub("", t[2] or "")]
    print("   공개매수신고서 행 %d · 원공시 %d · 그중 제출인=대상회사(자기 공개매수) %d" % (len(td), sum(1 for t in td if not my_split(t[4])[0]), len(self_o)))
    hit = 0
    for t in sorted(self_o, key=lambda x: x[5]):
        near = [x for x in aq_days.get(t[1], []) if abs((d8(x) - d8(t[5])).days) <= 30]
        hit += 1 if near else 0
        print("   %s %s %-14s 제출인=%s · 같은 회사 취득결정(B) ±30일: %s" % (t[0], t[5], (t[2] or "")[:14], t[3], near or "없음"))
    print("   자기 공개매수 %d 가운데 ±30일 안에 취득결정(B)이 있는 것 %d" % (len(self_o), hit))
    gaps = []
    for t in self_o:
        g = [(d8(t[5]) - d8(x)).days for x in aq_days.get(t[1], []) if abs((d8(t[5]) - d8(x)).days) <= 30]
        if g:
            gaps.append(min(g, key=abs))
    print("   취득결정 → 공개매수신고서 날수(가까운 것):", sorted(gaps))
    now_cls = {}
    for rno, ty, cc, name, sc, cls, nm, dt, rm in ROWS:
        now_cls[cc] = cls
    print("   자기 공개매수 회사의 지금 구분:", dict(Counter(now_cls.get(t[1]) for t in self_o)))

if "api" in SECS or not sys.argv[1:]:
    print("\n=== [api] 12/27 에 받아 둔 구조화 API 응답(로컬 파일만 · 새 호출 없음) — 목적 칸 113행·61행 점검 ===")
    import glob, json
    for ep in ("tsstkDpDecsn", "tsstkAqDecsn"):
        fs = sorted(glob.glob(os.path.join(ROOT, "raw", "probe_buyback_struct", ep + "_0*.json")) +
                    glob.glob(os.path.join(ROOT, "raw", "verify_buyback_struct", ep + "_0*.json")))
        per, empty, rows = Counter(), 0, []
        for f in fs:
            d = json.load(open(f, encoding="utf-8"))
            lst = d.get("list") or []
            if not lst:
                empty += 1
            for x in lst:
                per[x.get("corp_name")] += 1
                rows.append(x)
        print("   %s: 파일 %d(자료 없음 %d) · 행 %d · 회사 %d · 회사별 행: %s" % (ep, len(fs), empty, len(rows), len(per), per.most_common(6)))
        if ep == "tsstkDpDecsn":
            def kind(p):
                p = re.sub(r"\s+", "", p or "")
                if re.search(r"교환사채|EB", p):
                    return "교환사채"
                if re.search(r"주식매수선택권|스톡옵션|스탁옵션", p):
                    return "스톡옵션 교부"
                if re.search(r"상여|성과급|포상|보상|우리사주|임직원|근로|복지|인센티브|RSU|양도제한", p):
                    return "임직원 보상"
                if re.search(r"자금|재무|유동성|차입|투자재원|운영", p):
                    return "자금 마련"
                if re.search(r"제휴|인수|취득대가|교환|합병|협력|출자", p):
                    return "제휴·인수"
                return "그 밖"
            print("      목적(내 낱말 규칙):", dict(Counter(kind(x.get("dp_pp")) for x in rows)))
            top = per.most_common(1)[0][0]
            print("      가장 많은 회사(%s) 뺀 목적:" % top, dict(Counter(kind(x.get("dp_pp")) for x in rows if x.get("corp_name") != top)))
            idx = {r["rno"] for r in core["dp"]}
            print("      API 행의 접수번호가 색인 처분 본체에 있는 것 %d/%d(2016 앞 접수 %d)" % (
                sum(1 for x in rows if x["rcept_no"] in idx), len(rows), sum(1 for x in rows if x["rcept_no"] < "2016")))
        else:
            idx = {r["rno"] for r in core["aq"]}
            print("      API 행의 접수번호가 색인 취득 본체에 있는 것 %d/%d(2016 앞 접수 %d)" % (
                sum(1 for x in rows if x["rcept_no"] in idx), len(rows), sum(1 for x in rows if x["rcept_no"] < "2016")))
            ks = [k for k in rows[0].keys()] if rows else []
            print("      칸:", ks)

if "pilot" in SECS or not sys.argv[1:]:
    print("\n=== [pilot] 같은 날 소각 동반이 소각 파일럿의 깨끗한 사건(1,474) 안에 드는가 (pilot_retire.db · 읽기 전용 · 시세 아님) ===")
    p = os.path.join(ROOT, "pilot_retire.db").replace("\\", "/")
    if os.path.exists(p):
        c3 = sqlite3.connect("file:%s?mode=ro" % p, uri=True)
        ev = c3.execute("SELECT subject_corp_code, replace(event_dt,'-',''), excl_reason FROM event").fetchall()
        c3.close()
        ok = {(a, b) for a, b, x in ev if not x}
        allv = {(a, b) for a, b, x in ev}
        print("   파일럿 사건 %d · 깨끗 %d(회사·날 %d)" % (len(ev), sum(1 for e in ev if not e[2]), len(ok)))
        for k in ("dp", "aq"):
            days = {(r["cc"], r["dt"]) for r in clean(core[k])}
            print("   %s: 회사·날 %d 중 파일럿 깨끗한 소각 사건과 같은 날 %d · 뺀 것 포함 %d" % (k, len(days), len(days & ok), len(days & allv)))

if "sample" in SECS:
    print("\n=== [sample] 원공시 표본(조사자와 다른 seed) ===")
    for k, seed, n in (("dp", 7, 40), ("aq", 13, 40), ("dp", 13, 20), ("aq", 7, 20)):
        o = sorted([r for r in core[k] if is_orig(r)], key=lambda r: r["rno"])
        pick = random.Random(seed).sample(o, n)
        print("## %s seed=%d — 원공시 %d 중 %d" % (k, seed, len(o), n))
        for r in sorted(pick, key=lambda x: x["dt"]):
            print("  %s %s %s/%s sc=%-6s %-14s %s  rm=%s how=%s gap=%s" % (r["rno"], r["dt"], r["mkt"], r["cls"], r["sc"], r["name"][:14], r["nm"].strip(), r["rm"], r["how"], r["gap"]))
