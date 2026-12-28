# -*- coding: utf-8 -*-
"""v_g02_bonus_issue_b.py — 무상증자 갈래 독립 검증 2부(상장 전 판정 · 코스피 같은 날 줄 · 이웃 속의 숨은 정정 · 운영 규칙 대조)
atlas_lib 를 쓰지 않는다. 색인 읽기 전용 · DART 호출 0 · 시세 DB 를 열지 않는다.
  python -X utf8 atlas/v_g02_bonus_issue_b.py
"""
import os, re, sqlite3, sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import v_g02_bonus_issue as V  # 내 검증 스크립트(1부)의 쪼개기만 다시 쓴다

rows = V.load()
c = V.ro()
stock = dict(c.execute("SELECT rcept_no, COALESCE(stock_code,'') FROM filing_index WHERE pblntf_ty='B'"))
c.close()
tl = V.market_timeline(rows)
core = V.core_rows(rows, tl)
orig = [r for r in core if r["hk"] in ("orig", "attach_add")]

# 회사별 거래소공시 전부(시장 꼬리 유무와 무관)
I_by = defaultdict(list)
for rno, ty, cc, name, cls, nm, dt, rm in rows:
    if ty == "I":
        I_by[cc].append((dt, rno, rm or "", nm))
for cc in I_by:
    I_by[cc].sort()

print("== 1. 그때 시장 '?' 67건 — 정말 거래소공시가 한 번도 없는가 · 종목코드가 있는가")
q = [r for r in orig if r["mkt"] == "?"]
print("  건수 %d · 거래소공시(I)가 1건이라도 있는 회사의 것 %d · 종목코드 있는 것 %d" % (
    len(q), sum(1 for r in q if I_by.get(r["cc"])), sum(1 for r in q if stock.get(r["rno"], "").strip())))
for r in q:
    if I_by.get(r["cc"]) or stock.get(r["rno"], "").strip():
        print("   ", r["dt"], r["name"], "종목코드=", stock.get(r["rno"]), "I 수=", len(I_by.get(r["cc"], [])), I_by.get(r["cc"], [])[:2])

print("\n== 2. '상장 전' 판정 두 가지 — (가) 조사자: 첫 거래소공시 날짜 > 결정일  (나) 내 것: 앞선 시장 꼬리 거래소공시 없음(같은 날 뒤 번호는 뒤)")
yk = [r for r in orig if r["mkt"] in ("Y", "K")]
ga = [r for r in yk if (I_by[r["cc"]][0][0] if I_by.get(r["cc"]) else "99999999") > r["dt"]]
na = [r for r in yk if not r["listed_before"]]
print("  (가) %d · (나) %d · (나)에만 있는 것 %d" % (len(ga), len(na), len([r for r in na if r not in ga])))
for r in sorted(na, key=lambda r: r["dt"]):
    f = I_by[r["cc"]][0]
    gap = (V.d8(f[0]) - V.d8(r["dt"])).days
    tag = "가·나" if r in ga else "나만"
    # 결정 뒤 30일 안 권리락·정지 줄이 있었나(있으면 그때 이미 상장)
    near = [x for x in I_by[r["cc"]] if 0 <= (V.d8(x[0]) - V.d8(r["dt"])).days <= 40]
    print("   %s %s %-14s %s 종목코드=%s 지금=%s | 첫 I %s(+%d일) %s | 40일 안 I %d건 %s" % (
        tag, r["dt"], r["name"][:14], r["mkt"], stock.get(r["rno"]), r["cls"], f[0], gap, V.my_squash(f[3])[:28], len(near),
        [V.my_squash(x[3])[:16] for x in near[:3]]))

print("\n== 3. 색인 시작 직후(2016-01-04~) 효과: 상장 뒤로 본 것 가운데 첫 I 가 결정 '같은 날'인 것")
same = [r for r in yk if I_by.get(r["cc"]) and I_by[r["cc"]][0][0] == r["dt"]]
print("  %d건:" % len(same), [(r["name"], r["dt"], r["mkt"]) for r in same])

print("\n== 4. 코스피 결정 152건 — 같은 회사 같은 날·±1일 거래소공시 몸통(권리락일의 대용 줄이 있는가)")
for mk in ("Y", "K"):
    cnt, n_any = Counter(), 0
    pool = [r for r in orig if r["mkt"] == mk]
    for r in pool:
        seen = set()
        for dt, rno, rm, nm in I_by.get(r["cc"], []):
            if abs((V.d8(dt) - V.d8(r["dt"])).days) <= 1:
                h, b, s = V.my_split(nm)
                seen.add(b)
        n_any += bool(seen)
        for b in seen:
            cnt[b] += 1
    print("  [%s] 결정 %d · ±1일 안 거래소공시가 하나라도 있는 것 %d" % (mk, len(pool), n_any))
    for b, n in cnt.most_common(10):
        print("     %4d %s" % (n, b))

print("\n== 5. 코스피 결정 뒤 60일 안 '주주명부폐쇄…기준일설정'·'추가상장'·'신주' 류 줄")
cnt = Counter()
for r in [r for r in orig if r["mkt"] == "Y"]:
    seen = set()
    for dt, rno, rm, nm in I_by.get(r["cc"], []):
        g = (V.d8(dt) - V.d8(r["dt"])).days
        if 0 <= g <= 60:
            h, b, s = V.my_split(nm)
            if re.search(r"기준일|주주명부|추가상장|신주|권리락|권배락|무상", b):
                seen.add(b)
    for b in seen:
        cnt[b] += 1
print("  ", cnt.most_common(12))

print("\n== 6. 이웃 몸통 속에 숨은 정정·철회(머리표 없이 꼬리로 온 것) — 도구는 원공시로 센다")
hid = Counter()
for rno, ty, cc, name, cls, nm, dt, rm in rows:
    h, b, s = V.my_split(nm)
    if re.search(r"무상증자|주식배당|주식분할|주식병합|액면분할|액면병합|권리락|권배락", b) and re.search(r"정정|철회|부결|취소", b) and not h:
        hid[(ty, b)] += 1
for k, n in hid.most_common(30):
    print("  %s %4d %s" % (k[0], n, k[1]))

print("\n== 7. 운영 dart_events.py classify() 를 색인의 B 제목에 그대로 걸어 본다(코드를 읽어 옮긴 사본 — import 하지 않는다)")
EVENT_PATTERNS = [("유무상증자", "paid_bonus_mix"), ("유상증자", "paid_in"), ("무상증자", "bonus"), ("전환사채", "cb"), ("신주인수권부사채", "bw"),
                  ("교환사채", "eb"), ("감자", "reduction"), ("주식소각", "retire"), ("자기주식.{0,6}취득", "buyback"),
                  ("자기주식.{0,6}처분", "buyback_sell"), (r"주식\s*분할", "split"), (r"주식\s*병합", "merge")]


def op_classify(nm):
    for pat, typ in EVENT_PATTERNS:
        if re.search(pat, nm or ""):
            return typ
    return None


b_rows = [(rno, cc, nm, dt) for rno, ty, cc, name, cls, nm, dt, rm in rows if ty == "B"]
opb = [(rno, cc, nm, dt) for rno, cc, nm, dt in b_rows if op_classify(nm) == "bonus"]
core_set = {r["rno"] for r in core}
print("  색인 B 가운데 운영 규칙이 bonus 로 볼 행 %d · 내 본체(B '무상증자결정' 전 행 %d)와 차이: 운영에만 %d · 본체에만 %d" % (
    len(opb), len(core), len([1 for x in opb if x[0] not in core_set]), len(core_set - {x[0] for x in opb})))
print("  운영 규칙 bonus 가운데 정정 머리표가 붙은 행 %d (운영 표는 접수번호가 열쇠라 정정도 한 행으로 들어간다)" % sum(1 for x in opb if x[2].strip().startswith("[")))
win = [x for x in opb if "20230626" <= x[3] <= "20261110"]
core_by = {r["rno"]: r for r in core}
winyk = [x for x in win if core_by[x[0]]["mkt"] in ("Y", "K")]
print("  K41 창(2023-06-26~2026-11-10): 운영 규칙 bonus 행 %d · 그때 Y/K %d(원공시 %d · 정정 %d) · 종목코드 있는 것 %d(원공시 %d)" % (
    len(win), len(winyk), sum(1 for x in winyk if core_by[x[0]]["hk"] != "amend"), sum(1 for x in winyk if core_by[x[0]]["hk"] == "amend"),
    sum(1 for x in win if stock.get(x[0], "").strip()), sum(1 for x in win if stock.get(x[0], "").strip() and core_by[x[0]]["hk"] != "amend")))
k41o = [x for x in winyk if core_by[x[0]]["hk"] != "amend"]
print("  K41 창 그때 Y/K 원공시 %d · 서로 다른 날짜 %d · (회사,날) %d · 지금 corp_cls %s" % (
    len(k41o), len({x[3] for x in k41o}), len({(x[1], x[3]) for x in k41o}), dict(Counter(core_by[x[0]]["cls"] for x in k41o))))
print("  운영 규칙이 '주식\\s*분할'·'주식\\s*병합' 으로 볼 B 행:", Counter(op_classify(nm) for rno, cc, nm, dt in b_rows if op_classify(nm) in ("split", "merge")))
print("  (주식분할결정·주식병합결정은 거래소공시(I)라 운영 수집(pblntf_ty=B)에는 안 들어온다 — 위 숫자가 그것을 보여 준다)")

print("\n== 8. 호출량 산식 재확인")
ykr = {r["rno"] for r in yk}
am = [r for r in core if r["hk"] == "amend"]
ykcc = {r["cc"] for r in yk}
# 정정을 원공시에 붙이는 간단한 길: 같은 회사의 정정 행 가운데 그 회사가 Y/K 원공시를 가진 것
am_yk = [r for r in am if r["mkt"] in ("Y", "K")]
print("  그때 Y/K 원공시 %d · 그때 Y/K 정정 행 %d · 합 %d · 색인 B 본체 전 행 %d · 회사 수(Y/K) %d" % (len(yk), len(am_yk), len(yk) + len(am_yk), len(core), len(ykcc)))
print("  rm 에 '정' 든 Y/K 원공시 %d" % sum(1 for r in yk if "정" in r["rm"]))
print("  접수번호 날짜 ≠ 접수일 (Y/K 원공시):", sum(1 for r in yk if r["rno"][:8] != r["dt"]))
