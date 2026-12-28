# -*- coding: utf-8 -*-
"""v_g04_merger_split_e.py — g04 독립 검증 다섯째 묶음 (2026-12-28) · 색인 원본만(mode=ro) · DART 0 · 시세 안 엶.

  python -X utf8 atlas/v_g04_merger_split_e.py spaclate   # 'SPAC소멸합병' 정지는 정말 뒷단계뿐인가(같은 날 합병결정이 있는 것)
  python -X utf8 atlas/v_g04_merger_split_e.py appraisal  # 규칙 밖 '주식매수청구권 행사결과' 줄이 본체 뒤에 붙는가
  python -X utf8 atlas/v_g04_merger_split_e.py chance     # '같은 날 다른 상장사도 합병결정' 의 우연 기대치(날짜 섞기 · 시세 아님)
"""
import os, random, re, sys
from collections import Counter, defaultdict
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import v_g04_merger_split as V
import v_g04_merger_split_b as B
import v_g04_merger_split_c as C


def d(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:]))


def cmd_spaclate():
    rows = V.load()
    cr = V.core_rows(rows)
    md = defaultdict(list)
    for r in cr["merger"]:
        if r["hk"] in ("orig", "attach"):
            md[r["cc"]].append(r["dt"])
    gaps = []
    none = 0
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty != "I":
            continue
        heads, s = V.cut(nm)
        if V.kind(heads) not in ("orig", "attach") or not s.startswith("주권매매거래정지(SPAC소멸합병"):
            continue
        prev = [x for x in md.get(cc, []) if x <= dt]
        if not prev:
            none += 1
        else:
            gaps.append((d(dt) - d(max(prev))).days)
    b = Counter("0일" if g == 0 else "1~30" if g <= 30 else "31~120" if g <= 120 else "121~365" if g <= 365 else "365+" for g in gaps)
    gaps.sort()
    print("SPAC소멸합병 정지 원공시 %d · 앞선 합병결정 없음 %d · 가장 가까운 앞 합병결정과의 간격 %s · 중앙 %s" % (
        len(gaps) + none, none, dict(b), gaps[len(gaps) // 2] if gaps else None))


def cmd_appraisal():
    rows = V.load()
    cr = V.core_rows(rows)
    core_days = defaultdict(list)
    for k in V.KEYS:
        for r in cr[k]:
            if r["hk"] in ("orig", "attach"):
                core_days[r["cc"]].append((r["dt"], k))
    n = 0
    hit = Counter()
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty != "I":
            continue
        heads, s = V.cut(nm)
        if V.kind(heads) not in ("orig", "attach") or "주식매수청구권행사결과" not in s:
            continue
        if re.search(r"합병|교환", s):
            continue   # 조사자 규칙(progress)이 이미 잡는 것
        n += 1
        near = [k for x, k in core_days.get(cc, []) if 0 <= (d(dt) - d(x)).days <= 200]
        hit[near[-1] if near else "앞 200일 안 본체 없음"] += 1
    print("규칙 밖 '주식매수청구권행사결과' 원공시 %d · 앞 200일 안 본체: %s" % (n, dict(hit)))


def cmd_chance():
    rows = V.load()
    tl = V.market_timeline(rows)
    w = B.listed_window(rows)
    sp = B.spac_corps(rows)
    cr = V.core_rows(rows)
    ev = C.listed_general(rows, cr, "merger", tl, w, sp)
    days = [dt for (cc, dt) in ev]
    byday = Counter(days)
    obs = sum(1 for x in days if byday[x] > 1)
    # 같은 해 안에서, 그 해에 B 주요사항보고가 한 건이라도 접수된 날들 가운데 아무 날로 다시 뽑는다(날짜만 섞는다).
    bdays = defaultdict(set)
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty == "B":
            bdays[dt[:4]].add(dt)
    bdays = {y: sorted(v) for y, v in bdays.items()}
    rnd = random.Random(7)
    sims = []
    for _ in range(500):
        fake = [rnd.choice(bdays[x[:4]]) for x in days]
        c = Counter(fake)
        sims.append(sum(1 for x in fake if c[x] > 1))
    sims.sort()
    print("상장 일반 합병 (회사,날) %d · 같은 날 다른 상장사도 합병결정: 실제 %d(%.1f%%) · 날짜를 섞었을 때 중앙 %d(%.1f%%) [5%%~95%%: %d~%d]" % (
        len(days), obs, 100.0 * obs / len(days), sims[250], 100.0 * sims[250] / len(days), sims[25], sims[475]))


if __name__ == "__main__":
    {"spaclate": cmd_spaclate, "appraisal": cmd_appraisal, "chance": cmd_chance}[sys.argv[1]]()
