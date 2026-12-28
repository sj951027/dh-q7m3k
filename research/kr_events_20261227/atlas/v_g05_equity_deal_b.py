# -*- coding: utf-8 -*-
"""v_g05_equity_deal_b.py — g05 독립 검증 보조(2026-12-28): '공시 때 이미 거래정지 중' 가늠 · 같은 날 다중 원공시 · rm '정' 점검.
v_g05_equity_deal.py 의 load()/my_core 를 쓴다(atlas_lib 미사용). DART 호출 0 · 시세 DB 안 엶.
  python -X utf8 atlas/v_g05_equity_deal_b.py
"""
import datetime as dtm, os, re, sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import v_g05_equity_deal as V


def d(s):
    return dtm.date(int(s[:4]), int(s[4:6]), int(s[6:8]))


rows = V.load()
core = [(V.my_core(r["ty"], r["body"]), r) for r in rows]
core = [(k, r) for k, r in core if k]

# 1) 정지 시작·해제 공시(제목) — 사유별 '해제 공시가 따라붙는 비율'부터 본다
halt, rel = defaultdict(list), defaultdict(list)
for r in rows:
    if r["ty"] != "I" or r["hk"] not in ("orig", "attach_add"):
        continue
    b = r["body"]
    if b.startswith("주권매매거래정지해제"):
        rel[r["cc"]].append(d(r["dt"]))
    elif b.startswith("주권매매거래정지") and not b.startswith("주권매매거래정지기간변경"):
        halt[r["cc"]].append((d(r["dt"]), re.sub(r"^주권매매거래정지\(?", "", b)[:22]))
for cc in halt:
    halt[cc].sort()
for cc in rel:
    rel[cc].sort()

# 사유별: 정지 시작 뒤 30일 안에 해제 공시가 있는 비율(짧은 정지는 해제 공시가 따로 없을 수 있다)
by_reason = defaultdict(lambda: [0, 0])
for cc, lst in halt.items():
    for dd, why in lst:
        by_reason[why][0] += 1
        if any(0 <= (x - dd).days <= 30 for x in rel.get(cc, [])):
            by_reason[why][1] += 1
print("## 정지 사유별 — 시작 공시 수 · 30일 안 해제 공시가 있는 비율(상위 25)")
for why, (n, k) in sorted(by_reason.items(), key=lambda kv: -kv[1][0])[:25]:
    print("  %5d  %5.1f%%  %s" % (n, 100.0 * k / n, why))

LONG = re.compile(r"상장폐지|실질심사|감사의견|의견거절|회생절차|파산|횡령|배임|자본잠식|관리종목|감사보고서|사업보고서미제출|반기보고서|분기보고서|부도|투자자보호|기업심사|개선기간|상장적격성|주된영업")
print("\n## 공시일에 '오래 가는 사유의 정지 시작 뒤 해제 공시 없음' — 제목만의 가늠(유·코 본줄 원공시)")
for kk in ("acq_b", "acq_i", "disp_b", "disp_i"):
    rs = [r for k, r in core if k == kk and r["hk"] in ("orig", "attach_add") and not r["sub"] and r["mkt"] in ("유", "코")]
    n_any, n_long, why_c = 0, 0, Counter()
    for r in rs:
        dd = d(r["dt"])
        hs = [(x, w) for x, w in halt.get(r["cc"], []) if x < dd and (dd - x).days <= 730]
        if not hs:
            continue
        # 가장 가까운 앞 '오래 가는 사유' 정지
        hl = [(x, w) for x, w in hs if LONG.search(w)]
        if hl:
            x, w = hl[-1]
            if not any(x <= y <= dd for y in rel.get(r["cc"], [])):
                n_long += 1
                why_c[w[:16]] += 1
        x, w = hs[-1]
        if not any(x <= y <= dd for y in rel.get(r["cc"], [])):
            n_any += 1
    print("  %s %d건 · 아무 사유 %d(%.1f%%) · 오래 가는 사유만 %d(%.1f%%) %s" % (kk, len(rs), n_any, 100.0 * n_any / len(rs), n_long, 100.0 * n_long / len(rs), why_c.most_common(5)))

# 2) rm '정' — 원공시에만 붙는가, 정정본에도 붙는가
print("\n## rm 에 '정' 이 붙은 비율(머리표 종류별)")
for kk in ("acq_i", "disp_i", "acq_b", "disp_b"):
    c = defaultdict(lambda: [0, 0])
    for k, r in core:
        if k == kk:
            c[r["hk"]][0] += 1
            c[r["hk"]][1] += int("정" in r["rm"])
    print("  %s %s" % (kk, {h: "%d/%d" % (v[1], v[0]) for h, v in c.items()}))

# 3) 정정 사슬: 같은 회사·같은 종류에서 원공시 하나에 정정이 몇 번 붙는가(정정 ÷ 정정 붙은 원공시)
for kk in ("acq_i", "disp_i", "acq_b", "disp_b"):
    o = sum(1 for k, r in core if k == kk and r["hk"] in ("orig", "attach_add"))
    oj = sum(1 for k, r in core if k == kk and r["hk"] in ("orig", "attach_add") and "정" in r["rm"])
    a = sum(1 for k, r in core if k == kk and r["hk"] == "amend")
    print("  %s 원공시 %d · 뒤에 정정 붙은 원공시(rm 정) %d(%.1f%%) · 정정 %d → 정정 붙은 원공시 하나에 평균 %.2f번" % (kk, o, oj, 100.0 * oj / o, a, a / oj if oj else 0))

# 4) 호출량 산식 재셈
def cnt(keys, f):
    return sum(1 for k, r in core if k in keys and f(r))


isorig = lambda r: r["hk"] in ("orig", "attach_add")
I_K, B_K = ("acq_i", "disp_i", "acq_i_mjr", "disp_i_mjr"), ("acq_b", "disp_b")
print("\n## 호출량: I 원공시 %d · B 원공시 %d · I 전체 %d · B 전체 %d" % (cnt(I_K, isorig), cnt(B_K, isorig), cnt(I_K, lambda r: True), cnt(B_K, lambda r: True)))
print("   B 회사 수(전체 행 기준): 양수 %d · 양도 %d · 둘 합쳐 서로 다른 회사 %d" % (
    len({r["cc"] for k, r in core if k == "acq_b"}), len({r["cc"] for k, r in core if k == "disp_b"}), len({r["cc"] for k, r in core if k in B_K})))
print("   B 깨끗한 원공시 %d 중 rm 정 %d" % (
    sum(1 for k, r in core if k in B_K and isorig(r) and r["mkt"] != "넥"), sum(1 for k, r in core if k in B_K and isorig(r) and r["mkt"] != "넥" and "정" in r["rm"])))
