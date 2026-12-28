# -*- coding: utf-8 -*-
"""v_g02_bonus_issue_d.py — 무상증자 갈래 독립 검증 4부(조사자의 707건 정의를 그대로 따라 센 숫자 · 표본 속 못 사는 것)
atlas_lib 를 쓰지 않는다. 색인 읽기 전용 · DART 호출 0 · 시세 DB 를 열지 않는다.
  python -X utf8 atlas/v_g02_bonus_issue_d.py
"""
import os, random, sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import v_g02_bonus_issue as V

rows = V.load()
tl = V.market_timeline(rows)
core = V.core_rows(rows, tl)
orig = sorted([r for r in core if r["hk"] in ("orig", "attach_add")], key=lambda r: r["rno"])
first_I = {}
for rno, ty, cc, name, cls, nm, dt, rm in rows:
    if ty == "I" and (cc not in first_I or dt < first_I[cc]):
        first_I[cc] = dt
yk = [r for r in orig if r["mkt"] in ("Y", "K")]
trad = [r for r in yk if first_I.get(r["cc"], "99999999") <= r["dt"]]      # 조사자 정의: 첫 거래소공시 날짜 ≤ 결정일
yr = Counter(r["dt"][:4] for r in trad)
tc = Counter(r["cc"] for r in trad)
print("그때 Y/K %d · 상장 뒤(첫 거래소공시 ≤ 결정일) %d · 회사 %d · 시장 %s · 서로 다른 날짜 %d" % (
    len(yk), len(trad), len(tc), dict(Counter(r["mkt"] for r in trad)), len({r["dt"] for r in trad})))
print("연도별:", " ".join("%s:%d" % (y[2:], yr.get(y, 0)) for y in V.YEARS), "· 최대 연도 비중 %.3f · 2026 비중 %.3f" % (max(yr.values()) / len(trad), yr["2026"] / len(trad)))
print("2016~2025 %d · 상위 10개사 비중 %.3f · 2023-06-01 앞 %d(서로 다른 날짜 %d) · 뒤 %d" % (
    sum(1 for r in trad if r["dt"] < "20260101"), sum(sorted(tc.values(), reverse=True)[:10]) / len(trad),
    sum(1 for r in trad if r["dt"] < "20230601"), len({r["dt"] for r in trad if r["dt"] < "20230601"}), sum(1 for r in trad if r["dt"] >= "20230601")))
print("12월 %d(%.3f) · 되풀이 회사의 사건 %d(%.3f)" % (
    sum(1 for r in trad if r["dt"][4:6] == "12"), sum(1 for r in trad if r["dt"][4:6] == "12") / len(trad),
    sum(v for v in tc.values() if v >= 2), sum(v for v in tc.values() if v >= 2) / len(trad)))
# 같은 날짜에 몰린 정도(사건일 수가 사건 수보다 얼마나 적은가)
dd = Counter(r["dt"] for r in trad)
print("하루에 2건 넘게 몰린 날 %d · 가장 많은 날 %s" % (sum(1 for v in dd.values() if v >= 2), dd.most_common(3)))

# 표본(seed 7 · 13 각 35행)에서 '사건 본체는 맞지만 그때 살 수 없던 것'
trad_set = {r["rno"] for r in trad}
seen = {}
for sd in (7, 13):
    for r in random.Random(sd).sample(orig, 35):
        seen[r["rno"]] = r
k = Counter()
for r in seen.values():
    if r["mkt"] == "?":
        k["비상장(거래소공시 없음)"] += 1
    elif r["mkt"] == "N":
        k["코넥스"] += 1
    elif r["rno"] not in trad_set:
        k["상장 전"] += 1
    else:
        k["그때 상장(Y/K)"] += 1
print("표본 서로 다른 %d행:" % len(seen), dict(k), "· 제목이 '무상증자결정'이 아닌 것", sum(1 for r in seen.values() if "무상증자결정" not in V.my_squash(r["nm"]) or "유무상" in r["nm"]))
