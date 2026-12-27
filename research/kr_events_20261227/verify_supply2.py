# -*- coding: utf-8 -*-
"""verify_supply2.py — 호출 0. 색인만: '깨끗한 원공시' 안에 섞인 사건 아닌 제목 · [첨부추가] 중복 · 실측자 분류기와의 차이 · 눈으로 볼 5건."""
import os, sys, json, re, sqlite3
from pathlib import Path
from collections import Counter, defaultdict
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import probe_supply as ps
con = sqlite3.connect("file:%s?mode=ro" % (HERE / "kr_events_pilot.db").as_posix(), uri=True)
idx, _ = ps.index_counts(con)
C = [r for r in idx if r["ty"] == "I" and r["kind"] == "sign" and not r["corr"] and not r["subsid"] and not r["sub2"]]
print("prober clean now:", len(C), Counter(r["cls"] for r in C).most_common())
print("by year:", dict(sorted(Counter(r["dt"][:4] for r in C).items())))


def norm(t):
    return re.sub(r"[^0-9A-Za-z가-힣\[\]\(\)]", "", t)


STD = {"단일판매공급계약체결", "단일판매공급계약체결(자율공시)"}
non = [r for r in C if re.sub(r"\[[^\]]+\]", "", norm(r["nm"])) not in STD]
print("\n표준 제목이 아닌 '깨끗한 원공시':", len(non))
cnt = Counter(re.sub(r"\[[^\]]+\]", "", norm(r["nm"])) for r in non)
for k, v in cnt.most_common(40):
    print("  %4d  %s" % (v, k))
bad_kw = ("진행", "미이행", "철회", "정지", "안내", "지연", "변경", "종료", "취소", "연장", "해제", "풍문", "조회", "미확정", "경과")
bad = [r for r in non if any(k in norm(r["nm"]) for k in bad_kw)]
print("그중 진행·미이행·변경 등 낱말이 든 것:", len(bad), "· 연도:", dict(sorted(Counter(r["dt"][:4] for r in bad).items())))
print("표준 아닌 것의 점 문자 꼴:", Counter((re.search(r"단일판매(.{0,2}?)공급", r["nm"]) or [None, "?"])[1] for r in non).most_common())
std_dots = Counter((re.search(r"단일판매(.{0,2}?)공급", r["nm"]) or [None, "?"])[1] for r in C if r not in non[:0] and re.sub(r"\[[^\]]+\]", "", norm(r["nm"])) in STD)
print("표준 제목의 점 문자 꼴:", std_dots.most_common())

# [첨부추가]
add = [r for r in C if "첨부추가" in r["nm"]]
print("\n[첨부추가] 가 '깨끗한 원공시'에 든 건수:", len(add), dict(sorted(Counter(r["dt"][:4] for r in add).items())))
by_corp = defaultdict(list)
for r in idx:
    by_corp[r["corp_code"]].append(r)
same_day = prior30 = 0
ex = []
for r in add:
    oth = [x for x in by_corp[r["corp_code"]] if x["rcept_no"] != r["rcept_no"] and x["kind"] == "sign"]
    sd = [x for x in oth if x["dt"] == r["dt"]]
    pr = [x for x in oth if x["dt"] < r["dt"] and int(r["dt"]) - int(x["dt"]) < 10000]
    if sd: same_day += 1
    elif pr: prior30 += 1
    if len(ex) < 6: ex.append((r["rcept_no"], r["corp_name"], r["nm"], [(x["rcept_no"], x["nm"][:30]) for x in sd][:2]))
print("  같은 회사·같은 날 다른 체결 공시가 있는 것:", same_day, "· 없고 1년 안 앞선 것만 있는 것:", prior30)
for e in ex: print("  ", e)

# 내 분류기와 실측자 분류기의 차이(자회사 낱말)
sub_only_mine = [r for r in C if ("자회사" in norm(r["nm"]) or "종속회사" in norm(r["nm"]))]
print("\n실측자 '깨끗한'에 남은 자회사·종속회사 제목:", len(sub_only_mine), Counter(re.sub(r"\[[^\]]+\]", "", norm(r["nm"])) for r in sub_only_mine).most_common(5))

# 같은 회사·같은 날 원공시+정정
cd = defaultdict(list)
for r in idx:
    cd[(r["corp_code"], r["dt"])].append(r)
print("깨끗한 원공시 중 같은 날 같은 회사 체결 정정이 있는 것:", sum(1 for r in C if any(x["corr"] and x["kind"] == "sign" for x in cd[(r["corp_code"], r["dt"])])))

# 눈으로 5건 + 유보 줄
js = json.loads((HERE / "out_verify_supply.json").read_text(encoding="utf-8"))
eye = js["eye"]
shown = 0
for rn, e in eye.items():
    if e["grp"] in ("orig", "orig_q1") and shown < 5 and rn[:4] in ("2016", "2017", "2019", "2023", "2025") and (shown != 0 or rn[:4] == "2016"):
        shown += 1
        print("\n==", rn, e["dt"], e["corp"], "|", e["nm"]); print("   parsed:", e["parsed"])
        for row in e["rows"][:14]:
            print("   ", [c[:38] for c in row[:5]])
print("\n유보 줄(원공시 표본 전체):")
for rn, e in eye.items():
    if e["grp"] in ("orig", "orig_q1"):
        w = [[c[:30] for c in row[:4]] for row in e["rows"] if "유보" in row[0]]
        print("  ", rn, w)
print("\n해지 사유 못 읽은 옛 서식 줄:")
for rn, e in eye.items():
    if e["grp"] == "cancel" and rn[:4] in ("2016", "2017"):
        print("  ", rn, [[c[:28] for c in row[:3]] for row in e["rows"] if "해지" in row[0]][:6])
