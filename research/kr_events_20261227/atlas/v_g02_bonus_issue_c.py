# -*- coding: utf-8 -*-
"""v_g02_bonus_issue_c.py — 무상증자 갈래 독립 검증 3부(코스피 정지 줄 · 코스닥 기준일 줄 · 이웃 숫자 재확인 · 권리락 거꾸로 잇기)
atlas_lib 를 쓰지 않는다. 색인 읽기 전용 · DART 호출 0 · 시세 DB 를 열지 않는다.
  python -X utf8 atlas/v_g02_bonus_issue_c.py
"""
import os, sys
from collections import Counter, defaultdict
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import v_g02_bonus_issue as V

rows = V.load()
tl = V.market_timeline(rows)
core = V.core_rows(rows, tl)
orig = [r for r in core if r["hk"] in ("orig", "attach_add")]
I_by = defaultdict(list)          # cc → [(dt, body, hk, rm, sub)]
body_n = Counter()
for rno, ty, cc, name, cls, nm, dt, rm in rows:
    if ty == "I":
        h, b, s = V.my_split(nm)
        I_by[cc].append((dt, b, V.my_kind(h), rm or "", s))
        body_n[b] += 1


def ymd(d):
    return "%04d%02d%02d" % (d.year, d.month, d.day)


def has(cc, dt, body, shift=0):
    t = ymd(V.d8(dt) + timedelta(days=shift))
    return any(x[0] == t and x[1] == body for x in I_by.get(cc, []))


HALT_Y = "매매거래정지및정지해제(중요내용공시)"
REC = "주주명부폐쇄기간또는기준일설정"
print("== 1. 코스피 결정과 '%s'(꼬리 없는 제목) — 색인 전체 %d행" % (HALT_Y, body_n[HALT_Y]))
per = Counter(r["cc"] for r in orig if r["mkt"] in ("Y", "K"))
for mk in ("Y", "K"):
    pool = [r for r in orig if r["mkt"] == mk]
    same = [r for r in pool if has(r["cc"], r["dt"], HALT_Y)]
    plc = {s: sum(1 for r in pool if has(r["cc"], r["dt"], HALT_Y, s)) for s in (-28, -14, -7, 7, 14, 28)}
    rep = [r for r in pool if per[r["cc"]] >= 3]
    one = [r for r in pool if per[r["cc"]] == 1]
    print("  [%s] 결정 %d · 같은 날 %d(%.1f%%) · 다른 날에 같은 줄이 있을 비율(날짜를 옮겨 본 것) %s" % (
        mk, len(pool), len(same), 100.0 * len(same) / len(pool), plc))
    print("       세 번 넘게 한 회사의 결정 %d 중 같은 날 %d · 한 번만 한 회사의 결정 %d 중 같은 날 %d" % (
        len(rep), sum(1 for r in rep if r in same), len(one), sum(1 for r in one if r in same)))
    yr = Counter(r["dt"][:4] for r in pool)
    ys = Counter(r["dt"][:4] for r in same)
    print("       연도별 같은 날/결정:", " ".join("%s:%d/%d" % (y[2:], ys.get(y, 0), yr.get(y, 0)) for y in V.YEARS))
print("  '…(중요내용공시)(무상증자10%이상)' 제목 행:", [(dt, rm) for cc in I_by for dt, b, hk, rm, s in I_by[cc] if b == HALT_Y + "(무상증자10%이상)"])
print("  '주권매매거래정지(무상증자)' 원공시의 rm:", Counter(rm for cc in I_by for dt, b, hk, rm, s in I_by[cc] if b.startswith("주권매매거래정지(무상증자") and hk != "amend"))

print("\n== 2. 코스닥 결정과 '%s'(꼬리 없는 제목) — 색인 전체 %d행" % (REC, body_n[REC]))
for mk in ("K", "Y"):
    pool = [r for r in orig if r["mkt"] == mk]
    same = sum(1 for r in pool if has(r["cc"], r["dt"], REC))
    plc = {s: sum(1 for r in pool if has(r["cc"], r["dt"], REC, s)) for s in (-28, -14, -7, 7, 14, 28)}
    print("  [%s] 결정 %d · 같은 날 %d(%.1f%%) · 날짜를 옮겨 본 것 %s" % (mk, len(pool), same, 100.0 * same / len(pool), plc))

print("\n== 3. 이웃 숫자 재확인(내 쪼개기 · 원공시=머리표 없음+첨부추가 · 깨끗=자회사 줄·코넥스 뺌)")


def tally(pred, ty="I"):
    n = am = o = cl = 0
    yr = Counter()
    for rno, t, cc, name, cls, nm, dt, rm in rows:
        if t != ty:
            continue
        h, b, s = V.my_split(nm)
        if not pred(b):
            continue
        n += 1
        k = V.my_kind(h)
        if k == "amend":
            am += 1
        elif k in ("orig", "attach_add"):
            o += 1
            m, _ = (("N" if "넥" in (rm or "") else "Y" if "유" in (rm or "") else "K" if "코" in (rm or "") else "?"), 0) if ty == "I" else V.mkt_then(tl, cc, dt, rno)
            if not s and m != "N":
                cl += 1
                yr[dt[:4]] += 1
    return n, o, am, cl, yr


for label, pred, ty in (
        ("유무상증자결정(B)", lambda b: b == "유무상증자결정", "B"),
        ("주식분할결정(I · ^주식분할결정 · 철회 꼬리 뺌)", lambda b: b.startswith("주식분할결정") and "철회" not in b, "I"),
        ("주식병합결정(I · ^주식병합결정 · 철회 꼬리 뺌)", lambda b: b.startswith("주식병합결정") and "철회" not in b, "I"),
        ("주식배당결정(I)", lambda b: b.startswith("주식배당결정"), "I"),
        ("배당락(주식배당)(I)", lambda b: b == "배당락(주식배당)", "I"),
        ("주권매매거래정지(무상증자…)(I)", lambda b: b.startswith("주권매매거래정지(무상증자") or b.startswith(HALT_Y + "(무상증자"), "I"),
        ("권리락(…무상증자)(I)", lambda b: b.startswith("권리락(") and "무상증자" in b and "유상증자" not in b, "I")):
    n, o, am, cl, yr = tally(pred, ty)
    print("  %-40s 행 %d · 원공시 %d · 정정 %d(비율 %.2f) · 깨끗 %d · 연도별 %s" % (
        label, n, o, am, am / o if o else 0, cl, " ".join("%s:%d" % (y[2:], yr.get(y, 0)) for y in V.YEARS)))

print("\n== 4. 거꾸로: 코스닥 권리락·권배락(무상) 원공시 → 앞 180일 안 같은 회사의 결정(B)")
dec = defaultdict(list)
for rno, ty, cc, name, cls, nm, dt, rm in rows:
    if ty == "B":
        h, b, s = V.my_split(nm)
        if b in ("무상증자결정", "유무상증자결정"):
            dec[cc].append((dt, b, V.my_kind(h)))
res = Counter()
tot = 0
for cc in I_by:
    for dt, b, hk, rm, s in I_by[cc]:
        if hk == "amend" or "코" not in rm:
            continue
        if not ((b.startswith("권리락(") or b.startswith("권배락(")) and "무상증자" in b):
            continue
        tot += 1
        prev = [(d, bb, k) for d, bb, k in dec.get(cc, []) if 0 <= (V.d8(dt) - V.d8(d)).days <= 180]
        if any(bb == "무상증자결정" and k != "amend" for d, bb, k in prev):
            res["무상증자결정 원공시"] += 1
        elif any(bb == "유무상증자결정" and k != "amend" for d, bb, k in prev):
            res["유무상증자결정 원공시"] += 1
        elif prev:
            res["정정본만"] += 1
        else:
            res["앞선 결정 없음"] += 1
print("  코스닥 권리락·권배락(무상) 원공시 %d → %s" % (tot, dict(res)))
print("  (180일 창에서 무상·유무상 둘 다 있으면 무상 쪽으로 센다 — 조사자 540/88/1/0 과 견줄 것)")

print("\n== 5. 2016 년 꼬리 없는 권리락·권배락")
print("  ", Counter((b, dt[:4], rm) for cc in I_by for dt, b, hk, rm, s in I_by[cc] if b in ("권리락", "권배락")).most_common())
