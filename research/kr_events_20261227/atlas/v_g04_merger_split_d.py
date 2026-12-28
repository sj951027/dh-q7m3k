# -*- coding: utf-8 -*-
"""v_g04_merger_split_d.py — g04 독립 검증 넷째 묶음 (2026-12-28) · 색인 원본만(mode=ro) · DART 0 · 시세 안 엶.

  python -X utf8 atlas/v_g04_merger_split_d.py late     # 분할결정 뒤 30~300일 안에 따라오는 제목(인적/물적을 뒤늦게 가를 실마리가 있는지)
  python -X utf8 atlas/v_g04_merger_split_d.py calls    # 호출량 산식 다시(첨부정정은 원문이 안 올 수 있다)
  python -X utf8 atlas/v_g04_merger_split_d.py kb20     # SPAC 인데 같은 날 정지가 없던 1건
"""
import os, re, sys
from collections import Counter, defaultdict
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import v_g04_merger_split as V
import v_g04_merger_split_b as B
import v_g04_merger_split_c as C


def d(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:]))


def cmd_late():
    rows = V.load()
    tl = V.market_timeline(rows)
    w = B.listed_window(rows)
    sp = B.spac_corps(rows)
    cr = V.core_rows(rows)
    by = defaultdict(list)   # 회사 → [(날, 제목 몸통)] 거래소공시 원공시
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty != "I":
            continue
        heads, s = V.cut(nm)
        if V.kind(heads) in ("orig", "attach"):
            by[cc].append((dt, s))
    marks = [("전자등록 변경 정지(주식의병합,분할…)", re.compile(r"^주권매매거래정지\(주식의병합")),
             ("정지 해제 — 감자 주권 변경상장", re.compile(r"^주권매매거래정지해제\(.*감자")),
             ("정지 해제 — 액면분할·병합 변경상장", re.compile(r"^주권매매거래정지해제\(.*액면")),
             ("주주명부폐쇄·기준일", re.compile(r"^주주명부폐쇄")),
             ("임시주주총회 결과", re.compile(r"^임시주주총회결과")),
             ("지주회사 자회사 편입", re.compile(r"지주회사의자회사편입")),
             ("최대주주 변경", re.compile(r"^최대주주변경")),
             ("감자결정(자기 회사 B 가 아니라 I 안내)", re.compile(r"감자"))]
    for k in ("split", "merger"):
        ev = C.listed_general(rows, cr, k, tl, w, sp)
        for mk in ("유", "코"):
            sub = [(cc, dt) for (cc, dt), m in ev.items() if m == mk]
            res = Counter()
            for cc, dt in sub:
                for label, pat in marks:
                    if any(30 <= (d(x) - d(dt)).days <= 300 and pat.search(s) for x, s in by.get(cc, ())):
                        res[label] += 1
            print("%s · %s · 사건일 %d: %s" % (k, mk, len(sub), {a: "%d(%.0f%%)" % (b, 100.0 * b / len(sub)) for a, b in res.items()}))
    # 연도별: 코스닥 분할 가운데 '전자등록 변경 정지'가 30~300일 안에 따라온 수(전자증권 2019-09 이후에만 그 제목이 있다)
    ev = C.listed_general(rows, cr, "split", tl, w, sp)
    pat = marks[0][1]
    yr, yr_all = Counter(), Counter()
    for (cc, dt), m in ev.items():
        if m != "코":
            continue
        yr_all[dt[:4]] += 1
        if any(30 <= (d(x) - d(dt)).days <= 300 and pat.search(s) for x, s in by.get(cc, ())):
            yr[dt[:4]] += 1
    print("코스닥 분할 · 연도별 (따라옴/전체): " + " ".join("%s:%d/%d" % (y[2:], yr.get(y, 0), yr_all.get(y, 0)) for y in V.YEARS))
    # 그 정지 제목의 연도 분포
    c = Counter()
    for cc, lst in by.items():
        for dt, s in lst:
            if pat.search(s):
                c[dt[:4]] += 1
    print("전자등록 변경 정지 제목 연도 분포: " + " ".join("%s:%d" % (y[2:], c.get(y, 0)) for y in V.YEARS))


def cmd_calls():
    rows = V.load()
    tl = V.market_timeline(rows)
    cr = V.core_rows(rows)
    tot = Counter()
    for k in V.KEYS:
        c = Counter()
        for r in cr[k]:
            if "공" in r["rm"]:
                continue
            if V.mkt_then(tl, r["cc"], r["dt"], r["rno"]) not in ("유", "코"):
                continue
            h = r["heads"]
            if not h:
                c["맨 원공시"] += 1
            elif "첨부정정" in h:
                c["첨부정정"] += 1
            elif "기재정정" in h:
                c["기재정정"] += 1
            elif set(h) == {"첨부추가"}:
                c["첨부추가"] += 1
            else:
                c["그 밖"] += 1
        tot.update(c)
        print(k, dict(c))
    print("합(그때 유·코 · 공정위 줄 뺌 · 상장 창은 안 봄):", dict(tot))
    allc = Counter()
    for k in V.KEYS:
        for r in cr[k]:
            allc["첨부정정" if "첨부정정" in r["heads"] else "그 밖"] += 1
    print("core 7,582행 전체:", dict(allc))


def cmd_kb20():
    rows = V.load()
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if name and "케이비제20호" in name and "20220501" <= dt <= "20220701":
            print(rno, dt, ty, name, "|", nm, "|", rm)


if __name__ == "__main__":
    {"late": cmd_late, "calls": cmd_calls, "kb20": cmd_kb20}[sys.argv[1]]()
