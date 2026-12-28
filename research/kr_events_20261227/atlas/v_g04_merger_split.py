# -*- coding: utf-8 -*-
"""v_g04_merger_split.py — g04(합병/회사분할) 독립 검증 (2026-12-28)

지키는 것: DART 호출 0 · 시세 DB 안 엶 · 색인 원본 kr_events_pilot.db 를 읽기 전용(mode=ro)으로만 연다.
atlas_lib 의 classify/stats/split_title 을 쓰지 않는다(제목 쪼개기를 여기서 따로 짠다). 규칙 파일도 읽지 않는다.

사용(research/kr_events_20261227 에서):
  python -X utf8 atlas/v_g04_merger_split.py count      # 1. 건수 독립 재계산 + out json 대조
  python -X utf8 atlas/v_g04_merger_split.py variants   # 3. 원제목 변형 사전(낱말이 든 원제목 전부 · 종류별)
  python -X utf8 atlas/v_g04_merger_split.py sample 7 13   # 2. 다른 seed 표본
  python -X utf8 atlas/v_g04_merger_split.py attach     # [첨부추가] 가 새 사건인지
  python -X utf8 atlas/v_g04_merger_split.py checks     # 4. 조사자 단정 몇 가지를 따로 세기
"""
import bisect, json, os, random, re, sqlite3, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(os.path.dirname(HERE), "kr_events_pilot.db")
OUT = os.path.join(HERE, "out_g04_merger_split.json")
YEARS = [str(y) for y in range(2016, 2027)]

# 내 쪼개기: 공백·가운뎃점을 지우고, 앞의 [..] 들을 떼고, 남은 것을 '통째로' 본다(꼬리 떼기·벗기기를 하지 않는다).
_WS = re.compile(r"[\s\u00b7\u318d\u30fb\u2027\u2022]+")
_HEAD = re.compile(r"^\[([^\]]*)\]")

# core 네 가지 — 원제목 꼴을 낱낱이 적는다(도구처럼 벗기지 않는다).
CORE = {
    "merger": {"주요사항보고서(회사합병결정)", "회사합병결정", "주요사항보고서(합병결정)", "합병결정"},
    "split": {"주요사항보고서(회사분할결정)", "회사분할결정"},
    "split_merger": {"주요사항보고서(회사분할합병결정)", "회사분할합병결정", "주요사항보고서(분할(분할합병)결정)", "분할(분할합병)결정"},
    "stock_exch": {"주요사항보고서(주식교환이전결정)", "주식교환이전결정"},
}
KEYS = ["merger", "split", "split_merger", "stock_exch"]


def ro(p):
    return sqlite3.connect("file:%s?mode=ro" % p.replace("\\", "/"), uri=True)


def cut(nm):
    s = _WS.sub("", nm or "")
    heads = []
    while True:
        m = _HEAD.match(s)
        if not m:
            break
        heads.append(m.group(1))
        s = s[m.end():]
    return heads, s


def kind(heads):
    if not heads:
        return "orig"
    if "기재정정" in heads or "첨부정정" in heads:
        return "amend"
    if set(heads) == {"첨부추가"}:
        return "attach"
    return "other"


def load():
    c = ro(DB)
    rows = c.execute("SELECT rcept_no,pblntf_ty,corp_code,corp_name,corp_cls,report_nm,rcept_dt,rm FROM filing_index").fetchall()
    c.close()
    return rows


def market_timeline(rows):
    """회사별 거래소공시(I) 의 (날짜, 접수번호, 시장) — rm 에 유/코/넥 가운데 하나만 있을 때."""
    tl = defaultdict(list)
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty != "I":
            continue
        ks = [k for k in ("유", "코", "넥") if k in (rm or "")]
        if len(ks) == 1:
            tl[cc].append((dt, rno, ks[0]))
    for cc in tl:
        tl[cc].sort()
    return tl


def mkt_then(tl, cc, dt, rno):
    lst = tl.get(cc)
    if not lst:
        return "?"
    i = bisect.bisect_right(lst, (dt, rno, "\uffff"))
    return lst[i - 1][2] if i > 0 else lst[0][2]


def core_rows(rows):
    out = defaultdict(list)
    for r in rows:
        rno, ty, cc, name, cls, nm, dt, rm = r
        if ty != "B":
            continue
        heads, s = cut(nm)
        for k in KEYS:
            if s in CORE[k]:
                out[k].append(dict(rno=rno, cc=cc, name=name or "", cls=cls or "", nm=nm, dt=dt, rm=rm or "", heads=heads, hk=kind(heads), s=s))
                break
    return out


def summarize(rs, tl):
    hk = Counter(r["hk"] for r in rs)
    orig = [r for r in rs if r["hk"] in ("orig", "attach")]
    for r in orig:
        r["mkt"] = mkt_then(tl, r["cc"], r["dt"], r["rno"])
    clean = [r for r in orig if r["mkt"] != "넥"]   # core 는 B 본체뿐 — 자회사 줄 꼬리가 붙은 제목은 CORE 집합에 없다
    yr = Counter(r["dt"][:4] for r in clean)
    return {"n_all": len(rs), "n_orig": len(orig), "n_attach_add": hk["attach"], "n_amend": hk["amend"], "n_other_head": hk["other"],
            "n_clean": len(clean), "corps_clean": len({r["cc"] for r in clean}), "event_days_clean": len({(r["cc"], r["dt"]) for r in clean}),
            "yearly_clean": {y: yr.get(y, 0) for y in YEARS},
            "yearly_orig": {y: Counter(r["dt"][:4] for r in orig).get(y, 0) for y in YEARS},
            "forms": dict(Counter(r["s"] for r in rs))}


def cmd_count():
    rows = load()
    tl = market_timeline(rows)
    cr = core_rows(rows)
    theirs = json.load(open(OUT, encoding="utf-8"))
    cmp_keys = ["n_all", "n_orig", "n_attach_add", "n_amend", "n_other_head", "n_clean", "corps_clean", "event_days_clean"]
    diffs = []
    allrs = []
    for k in KEYS + ["core_total"]:
        if k == "core_total":
            mine = summarize(allrs, tl)
            th = theirs["core_total"]
        else:
            mine = summarize(cr[k], tl)
            allrs += cr[k]
            th = theirs["subtypes"][k]
        print("## %s" % k)
        for ck in cmp_keys:
            flag = "" if mine[ck] == th[ck] else "   <-- 다름"
            if flag:
                diffs.append((k, ck, mine[ck], th[ck]))
            print("  %-18s 내 것 %6d · out json %6d%s" % (ck, mine[ck], th[ck], flag))
        for y in YEARS:
            if mine["yearly_clean"][y] != th["yearly_clean"][y]:
                diffs.append((k, "yearly_clean " + y, mine["yearly_clean"][y], th["yearly_clean"][y]))
        print("  연도별 깨끗한 원공시(내 것): " + " ".join("%s:%d" % (y[2:], mine["yearly_clean"][y]) for y in YEARS))
        print("  연도별 원공시 전부(내 것):   " + " ".join("%s:%d" % (y[2:], mine["yearly_orig"][y]) for y in YEARS))
        print("  원제목 꼴: %s" % mine["forms"])
    print("\n다른 칸 %d개: %s" % (len(diffs), diffs))


def cmd_variants():
    """낱말이 든 원제목(머리표만 뗀 것)을 종류별로 전부 — 도구의 body 사전과 무관하게."""
    rows = load()
    pat = re.compile(r"합병|분할|주식교환|주식이전|포괄적|영업양|영업의양|기업인수목적|SPAC|스팩|우회상장|merger|M&A|인수합병|피흡수|흡수|지주회사|해산사유|spin|Split|Merger", re.I)
    cnt = Counter()
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        heads, s = cut(nm)
        if pat.search(s):
            cnt[(ty, s)] += 1
    print("낱말이 든 원제목 %d종 · 행 %d" % (len(cnt), sum(cnt.values())))
    for (ty, s), n in sorted(cnt.items(), key=lambda kv: (kv[0][0], -kv[1])):
        print("%s %6d %s" % (ty, n, s))


def cmd_sample(seeds):
    rows = load()
    tl = market_timeline(rows)
    cr = core_rows(rows)
    for seed in seeds:
        rnd = random.Random(seed)
        for k in KEYS:
            orig = sorted([r for r in cr[k] if r["hk"] in ("orig", "attach")], key=lambda r: r["rno"])
            pick = rnd.sample(orig, min(20, len(orig)))
            print("## seed %d · %s — 원공시 %d 중 %d" % (seed, k, len(orig), len(pick)))
            for r in sorted(pick, key=lambda x: x["dt"]):
                print("  %s %s %s %s %-14s | %s | rm=%s" % (r["rno"], r["dt"], mkt_then(tl, r["cc"], r["dt"], r["rno"]), r["cls"], r["name"][:14], r["nm"], r["rm"]))


def cmd_attach():
    """[첨부추가] 만 붙은 줄이 새 사건인지: 같은 회사·같은 종류의 머리표 없는 원공시가 앞 0~N일 안에 있는가."""
    rows = load()
    cr = core_rows(rows)
    from datetime import date

    def d(s):
        return date(int(s[:4]), int(s[4:6]), int(s[6:]))
    for k in KEYS:
        rs = cr[k]
        plain = defaultdict(list)
        for r in rs:
            if r["hk"] == "orig":
                plain[r["cc"]].append(r["dt"])
        att = [r for r in rs if r["hk"] == "attach"]
        gaps = []
        none = 0
        for r in att:
            prev = [x for x in plain.get(r["cc"], []) if x <= r["dt"]]
            if not prev:
                none += 1
                continue
            gaps.append((d(r["dt"]) - d(max(prev))).days)
        b = Counter("0일" if g == 0 else "1~7" if g <= 7 else "8~30" if g <= 30 else "31~120" if g <= 120 else "120+" for g in gaps)
        gongs = sum(1 for r in att if "공" in r["rm"])
        print("%s: 첨부추가 %d · 같은 회사에 앞선 맨 원공시 없음 %d · 앞 원공시와의 간격 %s · rm 에 '공' %d" % (k, len(att), none, dict(b), gongs))
        # (회사,날) 로 접을 때 첨부추가가 새 (회사,날) 을 만드는 수
        days_plain = {(r["cc"], r["dt"]) for r in rs if r["hk"] == "orig"}
        new_days = {(r["cc"], r["dt"]) for r in att} - days_plain
        print("   첨부추가가 만드는 새 (회사,날) %d · 맨 원공시 (회사,날) %d" % (len(new_days), len(days_plain)))


def cmd_checks():
    rows = load()
    tl = market_timeline(rows)
    cr = core_rows(rows)
    # (가) 공정위 줄: rm 에 '공' + 맨 제목이 같이 가는가
    for k in KEYS:
        orig = [r for r in cr[k] if r["hk"] in ("orig", "attach")]
        bare = [r for r in orig if not r["s"].startswith("주요사항보고서(")]
        gong = [r for r in orig if "공" in r["rm"]]
        both = [r for r in bare if "공" in r["rm"]]
        listed_now = Counter(r["cls"] for r in bare)
        print("%s: 원공시 %d · 맨 제목 %d · rm 공 %d · 둘 다 %d · 맨 제목의 지금 corp_cls %s" % (k, len(orig), len(bare), len(gong), len(both), dict(listed_now)))
    # (나) 그때 시장 분포(원공시)
    for k in KEYS:
        orig = [r for r in cr[k] if r["hk"] in ("orig", "attach")]
        print("%s 그때 시장: %s" % (k, dict(Counter(mkt_then(tl, r["cc"], r["dt"], r["rno"]) for r in orig))))
    # (다) SPAC 결정 날 정지 제목 ↔ 같은 날 합병결정(B)
    md = {(r["cc"], r["dt"]) for r in cr["merger"]}
    md_orig = {(r["cc"], r["dt"]) for r in cr["merger"] if r["hk"] in ("orig", "attach")}
    halt = []
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty != "I":
            continue
        heads, s = cut(nm)
        if s.startswith("주권매매거래정지(SPAC합병(예비심사청구대상") and kind(heads) in ("orig", "attach"):
            halt.append((cc, dt))
    print("SPAC 결정 날 정지 원공시 %d · 같은 날 같은 회사 합병결정(B 원공시) %d · (정정 포함 B) %d" % (
        len(halt), sum(1 for x in halt if x in md_orig), sum(1 for x in halt if x in md)))
    # (라) 제목에 '물적분할'·'인적분할' 이 든 행(전 종류)
    c1 = c2 = 0
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        s = _WS.sub("", nm)
        c1 += "물적분할" in s
        c2 += "인적분할" in s
    print("제목에 물적분할 %d행 · 인적분할 %d행" % (c1, c2))
    # (마) 호출량 산식: 상장 일반+SPAC = 그때 시장이 유/코 인 원공시(공정위 줄 제외)
    for k in KEYS:
        orig = [r for r in cr[k] if r["hk"] in ("orig", "attach")]
        yk = [r for r in orig if mkt_then(tl, r["cc"], r["dt"], r["rno"]) in ("유", "코") and "공" not in r["rm"]]
        am = [r for r in cr[k] if r["hk"] == "amend" and mkt_then(tl, r["cc"], r["dt"], r["rno"]) in ("유", "코") and "공" not in r["rm"]]
        print("%s: 그때 유/코 이고 rm 에 공 없음 — 원공시 %d(맨 원공시 %d · 첨부추가 %d) · 정정 %d" % (
            k, len(yk), sum(1 for r in yk if r["hk"] == "orig"), sum(1 for r in yk if r["hk"] == "attach"), len(am)))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "count"
    if cmd == "count":
        cmd_count()
    elif cmd == "variants":
        cmd_variants()
    elif cmd == "sample":
        cmd_sample([int(x) for x in sys.argv[2:]] or [7, 13])
    elif cmd == "attach":
        cmd_attach()
    elif cmd == "checks":
        cmd_checks()
