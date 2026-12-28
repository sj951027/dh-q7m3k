# -*- coding: utf-8 -*-
"""v_g05_equity_deal_c.py — g05 독립 검증 보조 2(2026-12-28): 이웃(related) 몇 종의 행 수 · 자율공시 비중 · rm 정 비중 · 되풀이 회사.
atlas_lib 미사용 · DART 호출 0 · 시세 DB 안 엶.   python -X utf8 atlas/v_g05_equity_deal_c.py
"""
import json, os, re, sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import v_g05_equity_deal as V

rows = V.load()
th = json.load(open(V.OUT, encoding="utf-8"))["subtypes"]


def n(f):
    return sum(1 for r in rows if f(r))


chk = [
    ("x_ftc_acq", lambda r: r["ty"] == "B" and r["body"] == V.BASE_T + "취득결정"),
    ("x_ftc_disp", lambda r: r["ty"] == "B" and r["body"] == V.BASE_T + "처분결정"),
    ("holdco_in", lambda r: r["ty"] == "I" and r["body"].startswith("지주회사의자회사편입") and not r["body"].startswith("지주회사의자회사편입탈퇴")),
    ("holdco_out", lambda r: r["ty"] == "I" and r["body"].startswith("지주회사의자회사탈퇴")),
    ("holdco_inout", lambda r: r["ty"] == "I" and (r["body"].startswith("지주회사의자회사편입탈퇴") or r["body"].startswith("외국지주회사의자회사편입탈퇴"))),
    ("affil_change", lambda r: r["ty"] == "I" and r["body"].startswith("계열회사변경")),
    ("old_asset_deal", lambda r: r["ty"] in ("B", "I") and r["body"].startswith("중요한자산양수도결정")),
]
print("## 이웃·noise 몇 종 — 행 수(내 것/조사자)")
for k, f in chk:
    print("  %-14s %d / %d %s" % (k, n(f), th[k]["n_all"], "" if n(f) == th[k]["n_all"] else "★다름(앞선 규칙이 먼저 가져간 행일 수 있음)"))
# 주권관련사채권·유형자산은 철회류가 먼저 가져가므로 합으로 견준다
sb = n(lambda r: r["ty"] in ("B", "I") and (r["body"].startswith("주권관련사채권의취득결정") or r["body"].startswith("주권관련사채권의처분결정")
                                             or r["body"] in ("주권관련사채권양수결정", "주권관련사채권양도결정") or re.search(r"주권관련사채권.*(철회|취소|해지|해제)", r["body"])))
print("  주권관련사채권 합 %d / %d" % (sb, th["sbond_acq"]["n_all"] + th["sbond_disp"]["n_all"] + th["sbond_cancel"]["n_all"]))
tg = n(lambda r: r["ty"] in ("B", "I") and re.search(r"^유형자산(취득|양수|처분|양도)결정|유형자산(취득|처분|양수|양도).*(철회|취소|해제|해지)", r["body"]))
print("  유형자산 합 %d / %d" % (tg, th["tang_acq"]["n_all"] + th["tang_disp"]["n_all"] + th["tang_cancel"]["n_all"]))

core = [(V.my_core(r["ty"], r["body"]), r) for r in rows]
core = [(k, r) for k, r in core if k]
print("\n## 깨끗한 원공시(자회사 줄·코넥스 뺌) 가운데 자율공시 · rm 정")
for kk in ("acq_i", "disp_i", "acq_b", "disp_b"):
    rs = [r for k, r in core if k == kk and r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] != "넥"]
    au = sum(r["auto"] for r in rs)
    jj = sum(1 for r in rs if "정" in r["rm"])
    yr = Counter(r["dt"][:4] for r in rs if r["auto"])
    print("  %s %d · 자율 %d(%.1f%%) · rm 정 %d(%.1f%%) · 자율 연도별 %s" % (kk, len(rs), au, 100.0 * au / len(rs), jj, 100.0 * jj / len(rs), dict(sorted(yr.items()))))

print("\n## 되풀이 — 유·코 깨끗한 취득 원공시(acq_i+acq_b) 회사별")
c = Counter(r["cc"] for k, r in core if k in ("acq_i", "acq_b", "acq_i_mjr") and r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] in ("유", "코"))
tot = sum(c.values())
print("  회사 %d · 건 %d · 10건 이상 회사 %d(건 %d · %.1f%%) · 1건뿐인 회사 %d · 상위 15: %s" % (
    len(c), tot, sum(1 for v in c.values() if v >= 10), sum(v for v in c.values() if v >= 10), 100.0 * sum(v for v in c.values() if v >= 10) / tot,
    sum(1 for v in c.values() if v == 1), sorted(c.values(), reverse=True)[:15]))
nm = {}
for k, r in core:
    nm[r["cc"]] = r["name"]
print("  상위 15개사 이름(지금 값):", [(nm[cc], v) for cc, v in c.most_common(15)])

# ── 놓친 이웃: 원공시 기준 건수 ──
print("\n## 규칙 밖 이웃 — 원공시(머리표 없음·첨부추가) 기준")
def norig(f):
    rs = [r for r in rows if f(r) and r["hk"] in ("orig", "attach_add")]
    return len(rs), len([r for r in rs if not r["sub"] and r["mkt"] in ("유", "코")]), len({r["cc"] for r in rs})
print("  부동산투자회사증권취득·처분(I):", norig(lambda r: r["ty"] == "I" and r["body"].startswith(("부동산투자회사증권취득", "부동산투자회사증권처분"))))
print("  출자법인의 해산·부도·회생(I):", norig(lambda r: r["ty"] == "I" and r["body"].startswith("출자법인")))
free = re.compile(r"^(투자판단관련주요경영사항|기타(주요)?경영사항|수시공시의무관련사항)")
deal = re.compile(r"(지분|주식|출자|구주|경영권|자회사|종속회사|계열회사|법인).{0,12}(취득|인수|매입|양수|매각|처분|양도|투자|설립)|주식매매계약|주식양수도|M&A|인수.{0,6}(계약|결정|양해각서|MOU)|매각.{0,6}(계약|결정|양해각서|MOU|우선협상)")
own = re.compile(r"최대주주|자기주식|자사주|주식매수청구|주식매수선택권|스톡옵션|가처분|신주인수권|전환사채|유상증자|특허|임상|공급계약|소송|보호예수|타법인|주권관련")
sold = re.compile(r"M&A|회생|공개매각|인수예정자|매각주간사|채권단")
f_all = lambda r: r["ty"] == "I" and free.search(r["body"]) and deal.search(r["body"]) and not own.search(r["body"])
print("  자유 제목 · 지분·법인 거래 낱말(전부):", norig(f_all))
print("  └ 그중 회사 자신이 팔리는 쪽으로 읽히는 것(M&A 공고·회생·공개매각 등):", norig(lambda r: f_all(r) and sold.search(r["body"])))
print("  └ 나머지(남의 회사 지분을 사고판 것일 수 있는 것):", norig(lambda r: f_all(r) and not sold.search(r["body"])))
