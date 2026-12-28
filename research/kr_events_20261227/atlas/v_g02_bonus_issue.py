# -*- coding: utf-8 -*-
"""v_g02_bonus_issue.py — 무상증자 갈래 독립 검증 (2026-12-28 · 검증자)

atlas_lib 를 import 하지 않는다. 원본 색인 kr_events_pilot.db(filing_index)를 읽기 전용으로 열어
제목 쪼개기부터 따로 짜서 센다. DART 호출 0 · 시세 DB 를 열지 않는다 · 수익률 계산 없음.

  python -X utf8 atlas/v_g02_bonus_issue.py schema        # 표 구조만
  python -X utf8 atlas/v_g02_bonus_issue.py count         # 본체 건수 독립 재계산 + out json 대조
  python -X utf8 atlas/v_g02_bonus_issue.py eye 7 13      # 본체 원공시 표본(seed 별 35행)
  python -X utf8 atlas/v_g02_bonus_issue.py hunt          # 놓친 변형 찾기(날 제목 기준)
  python -X utf8 atlas/v_g02_bonus_issue.py extra         # 조사자 추가 집계 재확인(시장·상장 전·권리락·정지·K41 창)
"""
import json, os, random, re, sqlite3, sys
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(os.path.dirname(HERE), "kr_events_pilot.db")
OUT = os.path.join(HERE, "out_g02_bonus_issue.json")
YEARS = [str(y) for y in range(2016, 2027)]


def ro():
    return sqlite3.connect("file:%s?mode=ro" % DB.replace("\\", "/"), uri=True)


# ---- 제목 쪼개기(내 방식: 글자를 하나씩 읽는다 — 도구의 정규식과 다르게 짰다) ----
DOTS = set("\u00b7\u318d\u30fb\u2027\u2022")


def my_squash(s):
    return "".join(ch for ch in (s or "") if not ch.isspace() and ch not in DOTS)


def my_split(nm):
    """제목 → (머리표 목록, 몸통, 자회사 줄 여부)"""
    s = my_squash(nm)
    heads = []
    while s[:1] == "[" and "]" in s:
        j = s.index("]")
        heads.append(s[1:j])
        s = s[j + 1:]
    sub = ("(자회사의주요경영사항" in s) or ("(종속회사의주요경영사항" in s)
    changed = True
    while changed:
        changed = False
        for tail in ("(자율공시)", "(자회사의주요경영사항)", "(종속회사의주요경영사항)"):
            if s.endswith(tail):
                s = s[:-len(tail)]
                changed = True
    pre = "주요사항보고서("
    if s.startswith(pre) and s.endswith(")"):
        s = s[len(pre):-1]
        changed = True
        while changed:
            changed = False
            for tail in ("(자율공시)", "(자회사의주요경영사항)", "(종속회사의주요경영사항)"):
                if s.endswith(tail):
                    s = s[:-len(tail)]
                    changed = True
    return heads, s, sub


def my_kind(heads):
    if not heads:
        return "orig"
    if "기재정정" in heads or "첨부정정" in heads:
        return "amend"
    if set(heads) == {"첨부추가"}:
        return "attach_add"
    return "other"


def load():
    c = ro()
    rows = c.execute("SELECT rcept_no,pblntf_ty,corp_code,corp_name,corp_cls,report_nm,rcept_dt,rm FROM filing_index").fetchall()
    c.close()
    return rows


def market_timeline(rows):
    """회사별 거래소공시(I)의 (접수일, 접수번호, 시장) — rm 에 유/코/넥 가운데 하나만 있을 때."""
    tl = defaultdict(list)
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty != "I":
            continue
        mk = [k for k in "유코넥" if k in (rm or "")]
        if len(mk) == 1:
            tl[cc].append((dt, rno, {"유": "Y", "코": "K", "넥": "N"}[mk[0]]))
    for cc in tl:
        tl[cc].sort()
    return tl


def mkt_then(tl, cc, dt, rno):
    """(도구와 같은 뜻의 '그때 시장', 앞선 거래소공시가 있었나)"""
    lst = tl.get(cc)
    if not lst:
        return "?", False
    i = bisect_right(lst, (dt, rno, "~"))
    if i > 0:
        return lst[i - 1][2], True
    return lst[0][2], False


def d8(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def core_rows(rows, tl):
    out = []
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty != "B":
            continue
        heads, body, sub = my_split(nm)
        if body != "무상증자결정":
            continue
        m, before = mkt_then(tl, cc, dt, rno)
        out.append(dict(rno=rno, cc=cc, name=name or "", cls=cls or "", nm=nm, dt=dt, rm=rm or "", heads=heads, hk=my_kind(heads),
                        sub=sub, mkt=m, listed_before=before))
    return out


def cmd_schema():
    c = ro()
    for name, sql in c.execute("SELECT name, sql FROM sqlite_master WHERE type IN ('table','index')"):
        print(name, "::", (sql or "")[:400].replace("\n", " "))
    print("filing_index 행:", c.execute("SELECT COUNT(*) FROM filing_index").fetchone()[0])
    print("종류별:", c.execute("SELECT pblntf_ty, COUNT(*) FROM filing_index GROUP BY 1").fetchall())
    print("접수일 범위:", c.execute("SELECT MIN(rcept_dt), MAX(rcept_dt) FROM filing_index").fetchone())
    print("접수번호 중복:", c.execute("SELECT COUNT(*) - COUNT(DISTINCT rcept_no) FROM filing_index").fetchone()[0])
    c.close()


def cmd_count():
    rows = load()
    tl = market_timeline(rows)
    core = core_rows(rows, tl)
    hk = Counter(r["hk"] for r in core)
    orig = [r for r in core if r["hk"] in ("orig", "attach_add")]
    clean = [r for r in orig if not r["sub"] and r["mkt"] != "N"]
    yr = Counter(r["dt"][:4] for r in clean)
    mine = {
        "n_all": len(core), "n_orig": len(orig), "n_attach_add": hk.get("attach_add", 0), "n_amend": hk.get("amend", 0),
        "n_other_head": hk.get("other", 0), "amend_ratio": round(hk.get("amend", 0) / len(orig), 3),
        "n_sub_line": sum(1 for r in orig if r["sub"]), "n_clean": len(clean), "corps_clean": len({r["cc"] for r in clean}),
        "event_days_clean": len({(r["cc"], r["dt"]) for r in clean}), "yearly_clean": {y: yr.get(y, 0) for y in YEARS},
        "mkt_then_own_orig": dict(Counter(r["mkt"] for r in orig if not r["sub"])),
    }
    print("[내 셈] 본체(B · 몸통 '무상증자결정')")
    for k, v in mine.items():
        print("  %-20s %s" % (k, v))
    print("  머리표 조합:", Counter("+".join(r["heads"]) for r in core).most_common())
    print("  날 제목 종류:", Counter(my_squash(r["nm"]) for r in core).most_common(12))
    # SQL 로 한 번 더(쪼개기 없이 LIKE 만) — 세 번째 길
    c = ro()
    q = "SELECT COUNT(*) FROM filing_index WHERE pblntf_ty='B' AND replace(report_nm,' ','') LIKE ?"
    print("  [SQL] B · 제목에 '무상증자결정' 포함:", c.execute(q, ("%무상증자결정%",)).fetchone()[0],
          "· 그중 '유무상' 포함:", c.execute(q, ("%유무상증자결정%",)).fetchone()[0])
    print("  [SQL] B · 제목에 '무상증자' 포함(전부):", c.execute(q, ("%무상증자%",)).fetchone()[0])
    c.close()
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            o = json.load(f)
        theirs = o["subtypes"]["bonus_decide"]
        print("\n[대조] 항목 · 내 셈 · out json · 차이")
        bad = 0
        for k in ("n_all", "n_orig", "n_attach_add", "n_amend", "n_other_head", "amend_ratio", "n_sub_line", "n_clean", "corps_clean", "event_days_clean"):
            d = "같음" if mine[k] == theirs.get(k) else "다름"
            bad += d == "다름"
            print("  %-18s %-8s %-8s %s" % (k, mine[k], theirs.get(k), d))
        for y in YEARS:
            a, b = mine["yearly_clean"][y], theirs["yearly_clean"].get(y)
            d = "같음" if a == b else "다름"
            bad += d == "다름"
            print("  연도 %s            %-8s %-8s %s" % (y, a, b, d))
        a, b = mine["mkt_then_own_orig"], theirs.get("mkt_then_own_orig")
        print("  그때 시장           %s | %s | %s" % (a, b, "같음" if a == b else "다름"))
        bad += a != b
        ct = o.get("core_total", {})
        print("  core 합 n_clean     %s (out json core_total)" % ct.get("n_clean"))
        print("  어긋난 항목 수:", bad)


def cmd_eye(seeds):
    rows = load()
    tl = market_timeline(rows)
    orig = sorted([r for r in core_rows(rows, tl) if r["hk"] in ("orig", "attach_add")], key=lambda r: r["rno"])
    print("본체 원공시 %d행" % len(orig))
    seen = set()
    for sd in seeds:
        rnd = random.Random(sd)
        pick = rnd.sample(orig, 35)
        print("## seed %d — 35행" % sd)
        for r in sorted(pick, key=lambda x: x["dt"]):
            dup = "*" if r["rno"] in seen else " "
            seen.add(r["rno"])
            print(" %s%s %s %s %s cls=%s %-14s | %s | rm=%s" % (dup, r["rno"], r["dt"], r["mkt"], "앞I있음" if r["listed_before"] else "앞I없음",
                                                           r["cls"], r["name"][:14], r["nm"], r["rm"]))
    print("서로 다른 행:", len(seen))


def cmd_hunt():
    rows = load()
    pats = [
        ("무상증자", r"무상증자"), ("무상 뒤 낱말(증자 아님)", r"무상(?!증자|증여|감자)"), ("무증", r"무증"), ("자본전입·준비금", r"자본전입|준비금.*전입|잉여금.*전입"),
        ("무상신주·무상교부·무상주", r"무상신주|무상교부|무상주|무상배정"), ("신주배정", r"신주배정|배정기준일"), ("영문", r"(?i)bonus|free.?issue|capitali[sz]ation|stock.?dividend|stock.?split"),
        ("권리락·권배락", r"권리락|권배락"), ("주식배당", r"주식배당"), ("주식분할·액면분할", r"주식분할|액면분할"), ("주식병합·액면병합", r"주식병합|액면병합"),
        ("주식발행초과금", r"주식발행초과금|발행초과금"), ("증자결정(유상 아님)", r"(?<!유상)(?<!무상)증자결정"),
    ]
    by = {k: Counter() for k, _ in pats}
    cps = [(k, re.compile(p)) for k, p in pats]
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        s = my_squash(nm)
        for k, p in cps:
            if p.search(s):
                heads, body, sub = my_split(nm)
                by[k][(ty, body + ("  ‹자회사 줄›" if sub else ""))] += 1
    for k, _ in pats:
        c = by[k]
        print("\n## %s — 몸통 %d종 · 행 %d" % (k, len(c), sum(c.values())))
        for (ty, body), n in c.most_common(45):
            print("  %s %6d %s" % (ty, n, body))
        if len(c) > 45:
            print("  … 나머지 %d종 %d행" % (len(c) - 45, sum(n for _, n in c.most_common()[45:])))


def wd_between(a, b):
    """a 다음 날부터 b 까지의 평일 수"""
    n, d = 0, a.toordinal() + 1
    while d <= b.toordinal():
        if date.fromordinal(d).weekday() < 5:
            n += 1
        d += 1
    return n


def cmd_extra():
    rows = load()
    tl = market_timeline(rows)
    core = core_rows(rows, tl)
    orig = [r for r in core if r["hk"] in ("orig", "attach_add")]
    amend = [r for r in core if r["hk"] == "amend"]
    print("원공시 %d · 그때 시장 %s" % (len(orig), dict(Counter(r["mkt"] for r in orig))))
    q = [r for r in orig if r["mkt"] == "?"]
    print("그때 시장 '?' %d · 지금 corp_cls %s · rm %s" % (len(q), dict(Counter(r["cls"] for r in q)), dict(Counter(r["rm"] for r in q))))
    yk = [r for r in orig if r["mkt"] in ("Y", "K")]
    pre = [r for r in yk if not r["listed_before"]]
    post = [r for r in yk if r["listed_before"]]
    print("그때 Y/K %d(회사 %d) · 상장 전(앞선 거래소공시 없음) %d %s · 상장 뒤 %d(회사 %d · 시장 %s · 서로 다른 날짜 %d)" % (
        len(yk), len({r["cc"] for r in yk}), len(pre), dict(Counter(r["mkt"] for r in pre)), len(post), len({r["cc"] for r in post}),
        dict(Counter(r["mkt"] for r in post)), len({r["dt"] for r in post})))
    yr = Counter(r["dt"][:4] for r in post)
    print("상장 뒤 연도별:", " ".join("%s:%d" % (y[2:], yr.get(y, 0)) for y in YEARS))
    print("상장 전 예:", [(r["name"], r["dt"], r["mkt"]) for r in sorted(pre, key=lambda r: r["dt"])][:17])
    # 상장 전 판정의 약한 고리: '앞선 거래소공시가 없다'는 2016-01 색인 시작 직후에는 상장사도 해당될 수 있다
    early = [r for r in pre if r["dt"] < "20160401"]
    print("  그중 2016-01~03(색인 시작 직후라 '상장 전'으로 잘못 볼 수 있는 것):", [(r["name"], r["dt"]) for r in early])
    # 날짜 중복
    cd = Counter((r["cc"], r["dt"]) for r in yk)
    print("같은 회사·같은 날 본체 중복:", sum(1 for v in cd.values() if v > 1))
    # 같은 회사 30일 안 두 번 낸 원공시(다시 낸 것일 수 있다)
    bycc = defaultdict(list)
    for r in yk:
        bycc[r["cc"]].append(r)
    near = []
    for cc, lst in bycc.items():
        lst.sort(key=lambda r: r["dt"])
        for a, b in zip(lst, lst[1:]):
            g = (d8(b["dt"]) - d8(a["dt"])).days
            if g <= 60:
                near.append((a["name"], a["dt"], b["dt"], g))
    print("같은 회사 60일 안 원공시 두 번:", near)
    # 접수번호 날짜 ≠ 접수일
    print("접수번호 앞 8자리 ≠ 접수일:", sum(1 for r in orig if r["rno"][:8] != r["dt"]), "(원공시) ·", Counter((d8(r["dt"]) - d8(r["rno"][:8])).days for r in orig if r["rno"][:8] != r["dt"]))
    # K41 창
    k41 = [r for r in yk if "20230626" <= r["dt"] <= "20261110"]
    print("K41 창(2023-06-26~2026-11-10) 그때 Y/K %d · 상장 뒤 %d · 서로 다른 날짜 %d · 2023-06-01~ %d" % (
        len(k41), sum(1 for r in k41 if r["listed_before"]), len({r["dt"] for r in k41}), sum(1 for r in yk if r["dt"] >= "20230601")))
    print("2023-06-01 앞 그때 Y/K %d · 서로 다른 날짜 %d · 상장 뒤만 %d" % (
        sum(1 for r in yk if r["dt"] < "20230601"), len({r["dt"] for r in yk if r["dt"] < "20230601"}), sum(1 for r in post if r["dt"] < "20230601")))
    # 정정 → 원공시 붙이기(rm '정' 과 대조)
    print("원공시 가운데 rm 에 '정' 든 것:", sum(1 for r in orig if "정" in r["rm"]), "· 정정 행", len(amend), "· 정정 낸 회사", len({r["cc"] for r in amend}))
    # 이웃: 권리락·정지(I)
    ex, halt, ex_y_any = defaultdict(list), defaultdict(list), Counter()
    ex_all = []
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty != "I":
            continue
        heads, body, sub = my_split(nm)
        if my_kind(heads) not in ("orig", "attach_add"):
            continue
        if (body.startswith("권리락(") or body.startswith("권배락(")) and "무상증자" in body:
            mk = [k for k in "유코넥" if k in (rm or "")]
            ex[cc].append(dt)
            ex_all.append((cc, dt, "".join(mk), body))
            ex_y_any["".join(mk)] += 1
        if body.startswith("주권매매거래정지(무상증자") or body.startswith("매매거래정지및정지해제(중요내용공시)(무상증자"):
            halt[cc].append(dt)
    print("권리락·권배락(…무상증자…) 원공시 %d · 시장 %s · 몸통 %s" % (len(ex_all), dict(ex_y_any), Counter(b for _, _, _, b in ex_all).most_common(8)))
    for label, pool in (("코스닥(그때 K) 전부", [r for r in orig if r["mkt"] == "K"]), ("코스닥 · 상장 뒤", [r for r in post if r["mkt"] == "K"]),
                        ("코스피(그때 Y)", [r for r in orig if r["mkt"] == "Y"])):
        gaps, wds, same_halt = [], [], 0
        for r in pool:
            d0 = d8(r["dt"])
            later = sorted(x for x in ex.get(r["cc"], []) if 0 <= (d8(x) - d0).days <= 180)
            if later:
                gaps.append((d8(later[0]) - d0).days)
                wds.append(wd_between(d0, d8(later[0])))
            if r["dt"] in halt.get(r["cc"], []):
                same_halt += 1
        gaps.sort(); wds.sort()
        pc = lambda v, p: v[min(len(v) - 1, int(round(p * (len(v) - 1))))] if v else None
        print("  %s: 결정 %d · 권리락 이어짐 %d(%.1f%%) · 달력일 p5/p25/중앙/p75/p95 %s/%s/%s/%s/%s · 평일 수 중앙 %s · 같은 날 정지 %d(%.1f%%)" % (
            label, len(pool), len(gaps), 100.0 * len(gaps) / max(1, len(pool)), pc(gaps, .05), pc(gaps, .25), pc(gaps, .5), pc(gaps, .75), pc(gaps, .95),
            pc(wds, .5), same_halt, 100.0 * same_halt / max(1, len(pool))))
    # 되풀이
    per = Counter(r["cc"] for r in yk)
    print("되풀이: 회사 %d · 1번 %d · 2번 %d · 3번+ %d · 두 번 넘게 한 회사의 사건 %d · 12월 %d" % (
        len(per), sum(1 for v in per.values() if v == 1), sum(1 for v in per.values() if v == 2), sum(1 for v in per.values() if v >= 3),
        sum(v for v in per.values() if v >= 2), sum(1 for r in yk if r["dt"][4:6] == "12")))
    top = sorted(per.values(), reverse=True)
    print("상위 10개사 비중(그때 Y/K): %.3f · 상장 뒤만: %.3f" % (sum(top[:10]) / len(yk), sum(sorted(Counter(r["cc"] for r in post).values(), reverse=True)[:10]) / len(post)))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "count"
    if cmd == "schema":
        cmd_schema()
    elif cmd == "count":
        cmd_count()
    elif cmd == "eye":
        cmd_eye([int(x) for x in sys.argv[2:]] or [7, 13])
    elif cmd == "hunt":
        cmd_hunt()
    elif cmd == "extra":
        cmd_extra()
