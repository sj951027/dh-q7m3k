# -*- coding: utf-8 -*-
"""v_g04_merger_split_b.py — g04 독립 검증 둘째 묶음 (2026-12-28) · 색인 원본만(mode=ro) · DART 0 · 시세 안 엶.

  python -X utf8 atlas/v_g04_merger_split_b.py bforms     # B 의 원제목 꼴 전부(낱말 없이도 놓친 본체가 있는지)
  python -X utf8 atlas/v_g04_merger_split_b.py ibare      # 거래소공시(I)에 꼬리 없이 올라온 본체 제목
  python -X utf8 atlas/v_g04_merger_split_b.py dup        # 한 사건이 두 줄(보고서 꼴 + 맨 제목 · 같은 날 여러 장)
  python -X utf8 atlas/v_g04_merger_split_b.py listed     # 상장 일반 사건일 다시 세기(다른 방법)
  python -X utf8 atlas/v_g04_merger_split_b.py small      # 소규모합병 승인 줄 ↔ 합병결정 간격
  python -X utf8 atlas/v_g04_merger_split_b.py ops        # 운영 dart_events.py 정규식을 '읽어서 옮긴 것'으로 겹침 확인
"""
import os, re, sys
from collections import Counter, defaultdict
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import v_g04_merger_split as V


def d(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:]))


def cmd_bforms():
    rows = V.load()
    cnt = Counter()
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty == "B":
            cnt[V.cut(nm)[1]] += 1
    print("B 원제목 꼴 %d종 · 행 %d" % (len(cnt), sum(cnt.values())))
    for s, n in cnt.most_common():
        print("%6d %s" % (n, s))


def cmd_ibare():
    rows = V.load()
    tl = V.market_timeline(rows)
    want = {"회사합병결정", "회사분할결정", "회사분할합병결정", "주식교환이전결정", "영업양도결정", "영업양수결정", "회사합병결정(정정신고)",
            "회사합병결정(자율공시)", "회사분할결정(자율공시)"}
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty != "I":
            continue
        heads, s = V.cut(nm)
        if s in want:
            print(rno, dt, V.mkt_then(tl, cc, dt, rno), cls, (name or "")[:14], "|", nm, "| rm=", rm)


def cmd_dup():
    rows = V.load()
    tl = V.market_timeline(rows)
    cr = V.core_rows(rows)
    for k in V.KEYS:
        orig = [r for r in cr[k] if r["hk"] in ("orig", "attach")]
        by = defaultdict(list)
        for r in orig:
            by[(r["cc"], r["dt"])].append(r)
        multi = {kk: v for kk, v in by.items() if len(v) > 1}
        both = sum(1 for v in multi.values() if any(x["s"].startswith("주요사항보고서(") for x in v) and any(not x["s"].startswith("주요사항보고서(") for x in v))
        print("%s: 원공시 %d · (회사,날) %d · 같은 날 2장 이상 (회사,날) %d(남는 장 %d) · 그중 보고서 꼴+맨 제목 %d" % (
            k, len(orig), len(by), len(multi), sum(len(v) - 1 for v in multi.values()), both))
        # 같은 회사가 30일 안에 다시 낸 원공시(같은 거래의 재공시 가능성)
        per = defaultdict(list)
        for kk in by:
            per[kk[0]].append(kk[1])
        near = 0
        for cc, ds in per.items():
            ds.sort()
            for a, b in zip(ds, ds[1:]):
                if 0 < (d(b) - d(a)).days <= 30:
                    near += 1
        print("   같은 회사 1~30일 안 다음 (회사,날) %d" % near)


def listed_window(rows):
    """회사별 유·코 거래소공시 첫 날·마지막 날."""
    w = {}
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty != "I":
            continue
        ks = [k for k in ("유", "코") if k in (rm or "")]
        if len(ks) != 1 or "넥" in (rm or ""):
            continue
        a, b = w.get(cc, (dt, dt))
        w[cc] = (min(a, dt), max(b, dt))
    return w


def spac_corps(rows):
    """SPAC 으로 볼 회사: 이름에 스팩·기업인수목적 이 있거나, '기업인수목적회사의…' 제목을 낸 적이 있거나, SPAC 정지 제목이 있는 회사."""
    s = set()
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        n = name or ""
        if "스팩" in n or "기업인수목적" in n:
            s.add(cc)
        elif ty == "I":
            t = V._WS.sub("", nm)
            if "기업인수목적회사" in t or "SPAC" in t:
                s.add(cc)
    return s


def cmd_listed():
    rows = V.load()
    tl = V.market_timeline(rows)
    w = listed_window(rows)
    sp = spac_corps(rows)
    cr = V.core_rows(rows)
    print("SPAC 으로 본 회사 %d" % len(sp))
    for k in V.KEYS:
        orig = [r for r in cr[k] if r["hk"] in ("orig", "attach")]
        cat = Counter()
        days = set()
        days_mk = Counter()
        yr = Counter()
        for r in orig:
            m = V.mkt_then(tl, r["cc"], r["dt"], r["rno"])
            if "공" in r["rm"]:
                cat["공정위 줄"] += 1
            elif m == "?":
                cat["거래소공시 없는 회사"] += 1
            elif m == "넥":
                cat["코넥스"] += 1
            elif r["cc"] in sp:
                cat["SPAC"] += 1
            else:
                a, b = w.get(r["cc"], (None, None))
                inside = a is not None and a <= r["dt"] and (d(r["dt"]) - d(b)).days <= 120
                if not inside:
                    cat["상장 창 밖"] += 1
                else:
                    cat["상장 일반"] += 1
                    if (r["cc"], r["dt"]) not in days:
                        days.add((r["cc"], r["dt"]))
                        days_mk[m] += 1
                        yr[r["dt"][:4]] += 1
        print("%s: %s" % (k, dict(cat)))
        print("   상장 일반 (회사,날) %d · 회사 %d · 시장 %s · 연도 %s" % (len(days), len({x[0] for x in days}), dict(days_mk), " ".join("%s:%d" % (y[2:], yr.get(y, 0)) for y in V.YEARS)))


def cmd_small():
    rows = V.load()
    tl = V.market_timeline(rows)
    cr = V.core_rows(rows)
    md = defaultdict(list)
    for r in cr["merger"]:
        if r["hk"] in ("orig", "attach"):
            md[r["cc"]].append(r["dt"])
    pat = re.compile(r"(소규모|간이)합병.*(승인|이사회)|합병승인이사회|합병의?이사회승인")
    gaps, none = [], 0
    n = 0
    mk = Counter()
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        if ty != "I":
            continue
        heads, s = V.cut(nm)
        if V.kind(heads) not in ("orig", "attach") or not pat.search(s) or s.startswith("주권매매거래정지") or "종속회사의주요경영사항" in s or "자회사의주요경영사항" in s:
            continue
        n += 1
        mk[V.mkt_then(tl, cc, dt, rno)] += 1
        prev = [x for x in md.get(cc, []) if x <= dt and (d(dt) - d(x)).days <= 120]
        if not prev:
            none += 1
        else:
            gaps.append((d(dt) - d(max(prev))).days)
    gaps.sort()
    q = lambda p: gaps[int(len(gaps) * p)] if gaps else None
    print("소규모·간이합병 승인 줄(자기 회사 · 원공시) %d · 시장 %s · 앞 120일 안 합병결정 있음 %d · 없음 %d" % (n, dict(mk), len(gaps), none))
    print("  간격(날) 10%%=%s · 중앙=%s · 90%%=%s · 0~7일 %d" % (q(0.1), q(0.5), q(0.9), sum(1 for g in gaps if g <= 7)))


def cmd_ops():
    """dart_events.py 의 EVENT_PATTERNS 를 그 파일에서 '글자로' 읽어(임포트하지 않는다) core·이웃 제목에 건다."""
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(V.HERE))), "dart_events.py"), encoding="utf-8").read()
    m = re.search(r"EVENT_PATTERNS\s*=\s*\[(.*?)\n\]", src, re.S)
    body = m.group(1)
    pats = re.findall(r"\(\s*r?[\"'](.+?)[\"']\s*,\s*[\"'](\w+)[\"']", body)
    print("운영 규칙 %d개: %s" % (len(pats), [(p, e) for p, e in pats]))
    rows = V.load()
    cr = V.core_rows(rows)
    hit = Counter()
    for k in V.KEYS:
        for r in cr[k]:
            for p, e in pats:
                if re.search(p, r["nm"]) or re.search(p, V._WS.sub("", r["nm"])):
                    hit[(k, e)] += 1
                    break
    print("core 7,582행에 운영 규칙이 잡는 것: %s" % dict(hit))
    # 이웃(영업양수도·자회사 줄)도
    nb = Counter()
    for rno, ty, cc, name, cls, nm, dt, rm in rows:
        s = V._WS.sub("", nm)
        if re.search(r"회사합병결정|회사분할결정|회사분할합병결정|주식교환이전결정|영업양도결정|영업양수결정", s):
            for p, e in pats:
                if re.search(p, nm) or re.search(p, s):
                    nb[(e, V.cut(nm)[1])] += 1
                    break
            else:
                nb["안 잡힘"] += 1
    print("본체·자회사 줄·영업양수도 제목 전부: %s" % dict(nb))


if __name__ == "__main__":
    {"bforms": cmd_bforms, "ibare": cmd_ibare, "dup": cmd_dup, "listed": cmd_listed, "small": cmd_small, "ops": cmd_ops}[sys.argv[1]]()
