# -*- coding: utf-8 -*-
"""v_g04_merger_split_c.py — g04 독립 검증 셋째 묶음 (2026-12-28) · 색인 원본만(mode=ro) · DART 0 · 시세 안 엶.

  python -X utf8 atlas/v_g04_merger_split_c.py heads    # 머리표 낱낱 · [첨부추가] 줄의 접수번호 날짜와 접수일 · [첨부정정] 수
  python -X utf8 atlas/v_g04_merger_split_c.py bare     # 맨 제목(공정위 줄)의 그때 시장
  python -X utf8 atlas/v_g04_merger_split_c.py spac     # 'SPAC 합병은 결정 날 전부 정지' 가 돌려 말하기인지
  python -X utf8 atlas/v_g04_merger_split_c.py halt     # 내 '상장 일반' 묶음으로 결정 날 정지·정정 비율 다시
  python -X utf8 atlas/v_g04_merger_split_c.py pair     # 같은 날 다른 회사도 같은 종류를 냄(한 거래 두 줄 어림)
  python -X utf8 atlas/v_g04_merger_split_c.py other    # 본체 제목이 아닌 길로 같은 사건이 올라오는지(해산사유 · 지주회사 · 전자등록 정지)
"""
import os, re, sys
from collections import Counter, defaultdict
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import v_g04_merger_split as V
import v_g04_merger_split_b as B


def d(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:]))


def cmd_heads():
    rows = V.load()
    cr = V.core_rows(rows)
    for k in V.KEYS:
        hc = Counter("+".join(r["heads"]) or "(없음)" for r in cr[k])
        att = [r for r in cr[k] if r["hk"] == "attach"]
        same = sum(1 for r in att if r["rno"][:8] == r["dt"])
        allo = [r for r in cr[k] if r["hk"] in ("orig", "attach")]
        same_all = sum(1 for r in allo if r["rno"][:8] == r["dt"])
        print("%s 머리표: %s" % (k, dict(hc)))
        print("   [첨부추가] %d 가운데 접수번호 앞 8자리 = 접수일 %d · 원공시 전체 %d 가운데 %d" % (len(att), same, len(allo), same_all))


def cmd_bare():
    rows = V.load()
    tl = V.market_timeline(rows)
    w = B.listed_window(rows)
    cr = V.core_rows(rows)
    for k in V.KEYS:
        bare = [r for r in cr[k] if r["hk"] in ("orig", "attach") and not r["s"].startswith("주요사항보고서(")]
        mk = Counter(V.mkt_then(tl, r["cc"], r["dt"], r["rno"]) for r in bare)
        inside = []
        for r in bare:
            a, b = w.get(r["cc"], (None, None))
            if a and a <= r["dt"] <= b:
                inside.append((r["name"], r["dt"], r["cls"]))
        print("%s 맨 제목 원공시 %d · 그때 시장 %s · 유·코 거래소공시 첫~마지막 날 사이 %d %s" % (k, len(bare), dict(mk), len(inside), inside[:6]))


def cmd_spac():
    rows = V.load()
    cr = V.core_rows(rows)
    admin = defaultdict(list)     # 회사별 '기업인수목적회사의…' 운영 공시 날짜
    halt = set()
    namesp = set()
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if "스팩" in (name or "") or "기업인수목적" in (name or ""):
            namesp.add(cc)
        if ty != "I":
            continue
        s = V.cut(nm)[1]
        if s.startswith("기업인수목적회사의"):
            admin[cc].append(dt)
        if s.startswith("주권매매거래정지(SPAC합병(예비심사청구대상"):
            halt.add((cc, dt))
    orig = [r for r in cr["merger"] if r["hk"] in ("orig", "attach")]
    # 독립 정의: 그 날 앞 3년 안에 SPAC 운영 공시가 있거나 지금 이름이 SPAC 인 회사가 낸 합병결정
    a = [r for r in orig if r["cc"] in namesp or any(x <= r["dt"] and (d(r["dt"]) - d(x)).days <= 1100 for x in admin.get(r["cc"], []))]
    with_h = [r for r in a if (r["cc"], r["dt"]) in halt]
    no_h = [r for r in a if (r["cc"], r["dt"]) not in halt]
    print("독립 정의 SPAC 합병결정 원공시 %d · 같은 날 정지 제목 있음 %d · 없음 %d" % (len(a), len(with_h), len(no_h)))
    # 없음 가운데: 앞서 정지가 붙은 합병결정이 이미 있었던 회사(= 합병을 끝낸 뒤의 일반 회사일 수 있음)
    first_halt = {}
    for cc, dt in halt:
        first_halt[cc] = min(first_halt.get(cc, dt), dt)
    later = [r for r in no_h if r["cc"] in first_halt and first_halt[r["cc"]] < r["dt"]]
    never = [r for r in no_h if r["cc"] not in first_halt]
    before = [r for r in no_h if r["cc"] in first_halt and first_halt[r["cc"]] > r["dt"]]
    print("  없음 %d = 앞서 정지 붙은 합병이 있던 회사 %d · 정지가 한 번도 없는 회사 %d · 정지보다 앞선 합병결정 %d" % (len(no_h), len(later), len(never), len(before)))
    for r in sorted(never + before, key=lambda x: x["dt"])[:40]:
        print("   ", r["dt"], r["cls"], r["name"][:18], "|", r["nm"], "| 운영 공시 수", len(admin.get(r["cc"], [])))
    print("정지 %d 가운데 독립 정의에 든 것 %d" % (len(halt), sum(1 for h in halt if any((r["cc"], r["dt"]) == h for r in a))))


def listed_general(rows, cr, k, tl, w, sp):
    out = {}
    for r in cr[k]:
        if r["hk"] not in ("orig", "attach") or "공" in r["rm"]:
            continue
        m = V.mkt_then(tl, r["cc"], r["dt"], r["rno"])
        if m not in ("유", "코") or r["cc"] in sp:
            continue
        a, b = w.get(r["cc"], (None, None))
        if a is None or a > r["dt"] or (d(r["dt"]) - d(b)).days > 120:
            continue
        out.setdefault((r["cc"], r["dt"]), m)
    return out


def cmd_halt():
    rows = V.load()
    tl = V.market_timeline(rows)
    w = B.listed_window(rows)
    sp = B.spac_corps(rows)
    cr = V.core_rows(rows)
    kq = defaultdict(set)   # 코스닥식 정지 (회사 → 날)
    ys = defaultdict(set)   # 유가식 정지및해제
    wd = defaultdict(set)   # 철회·취소·해제
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty != "I":
            continue
        heads, s = V.cut(nm)
        if V.kind(heads) not in ("orig", "attach"):
            continue
        if s.startswith("주권매매거래정지("):
            kq[cc].add(dt)
        elif s.startswith("매매거래정지및정지해제"):
            ys[cc].add(dt)
        if re.search(r"(합병|회사분할|물적분할|인적분할|분할합병|주식교환|포괄적교환).*(철회|취소|해제)", s) and not s.startswith("주권매매거래정지") and "주식분할" not in s:
            wd[cc].add(dt)
    for k in ("merger", "split", "stock_exch"):
        ev = listed_general(rows, cr, k, tl, w, sp)
        am = defaultdict(list)
        for r in cr[k]:
            if r["hk"] == "amend":
                am[r["cc"]].append(r["dt"])
        res = Counter()
        for (cc, dt), m in ev.items():
            res[(m, "n")] += 1
            if any(0 <= (d(x) - d(dt)).days <= 1 for x in kq.get(cc, ())):
                res[(m, "코식 정지")] += 1
            if any(0 <= (d(x) - d(dt)).days <= 1 for x in ys.get(cc, ())):
                res[(m, "유식 정지및해제")] += 1
            if any(0 <= (d(x) - d(dt)).days <= 540 for x in wd.get(cc, ())):
                res[(m, "540일 안 철회")] += 1
            if any(1 <= (d(x) - d(dt)).days <= 365 for x in am.get(cc, ())):
                res[(m, "1년 안 정정")] += 1
        print(k, {"%s/%s" % kk: v for kk, v in sorted(res.items())})


def cmd_pair():
    rows = V.load()
    tl = V.market_timeline(rows)
    w = B.listed_window(rows)
    sp = B.spac_corps(rows)
    cr = V.core_rows(rows)
    for k in ("merger", "split_merger", "stock_exch"):
        ev = listed_general(rows, cr, k, tl, w, sp)
        byday = Counter(dt for (cc, dt) in ev)
        shared = sum(1 for (cc, dt) in ev if byday[dt] > 1)
        print("%s: 상장 일반 (회사,날) %d · 같은 날 다른 상장사도 같은 종류 %d(%.1f%%) · 그런 날 %d" % (
            k, len(ev), shared, 100.0 * shared / max(1, len(ev)), sum(1 for v in byday.values() if v > 1)))


def cmd_other():
    rows = V.load()
    tl = V.market_timeline(rows)
    cr = V.core_rows(rows)
    core_days = defaultdict(set)
    for k in V.KEYS:
        for r in cr[k]:
            core_days[r["cc"]].add(r["dt"])
    grp = {"해산사유발생(B)": lambda ty, s: ty == "B" and s in ("해산사유발생", "주요사항보고서(해산사유발생)"),
           "주권매매거래정지(주식의병합,분할등전자등록…)(I)": lambda ty, s: ty == "I" and s.startswith("주권매매거래정지(주식의병합"),
           "지주회사의자회사편입/탈퇴(I)": lambda ty, s: ty == "I" and re.match(r"(외국)?지주회사의자회사(편입|탈퇴)", s) is not None,
           "M&A 낱말(I)": lambda ty, s: ty == "I" and "M&A" in s}
    for name, f in grp.items():
        n = no = near = 0
        mk = Counter()
        for rno, ty, cc, nm_, cls, nm, dt, rm in rows:
            heads, s = V.cut(nm)
            if not f(ty, s):
                continue
            n += 1
            if V.kind(heads) not in ("orig", "attach"):
                continue
            no += 1
            mk[V.mkt_then(tl, cc, dt, rno)] += 1
            if any(abs((d(x) - d(dt)).days) <= 365 for x in core_days.get(cc, ())):
                near += 1
        print("%s: 행 %d · 원공시 %d · 그때 시장 %s · 같은 회사 앞뒤 1년 안에 본체 네 가지가 있음 %d" % (name, n, no, dict(mk), near))


if __name__ == "__main__":
    {"heads": cmd_heads, "bare": cmd_bare, "spac": cmd_spac, "halt": cmd_halt, "pair": cmd_pair, "other": cmd_other}[sys.argv[1]]()
