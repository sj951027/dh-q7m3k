# -*- coding: utf-8 -*-
"""s1_dissect.py — '정지' 제목만으로 위험이 된 종목·날 전수 해부 (2026-12-29 · 연구 전용 · 외부 호출 0 · 주가·수익 안 읽음)

① 되감기(후보 = stage1 composite_score 30 이상)에서 위험을 갈래로 나눈다 ② 정지만으로 위험인 것을 제목 사유별로 센다
③ '병합·분할(전자등록)' 제목의 진짜 사유(액면병합·액면분할·감자)를 앞뒤 공시로 푼다 ④ 앞 보고서의 20,077 과 맞춘다
사용: python -X utf8 s1_dissect.py  → out_s1.json
"""
import json
from collections import Counter, defaultdict
from proc_lib import *

RESUME = re.compile(r"^주권매매거래정지(해제|기간변경)\(.*(변경상장)")


def true_cause(v, day):
    """전자등록 정지 한 건의 진짜 사유(사후 판단 — 뒤 300일의 재개 제목이 먼저, 없으면 앞 200일의 결정 공시)"""
    for d2, _, nm, sub, *_ in v:
        if d2 < day or gap(day, d2) > 300 or sub:
            continue
        b = A.split_title(nm)[1]
        if b.startswith("주권매매거래정지") and ("변경상장" in b or "감자" in b):
            if "감자" in b:
                return "감자"
            if re.search("액면병합|주식병합", b):
                return "액면병합"
            if re.search("액면분할|주식분할", b):
                return "액면분할"
    seen = set()
    for d2, _, nm, sub, *_ in v:
        if d2 > day or gap(d2, day) > 200 or sub:
            continue
        b = A.split_title(nm)[1]
        for k, p in (("감자", "^감자결정"), ("액면병합", "^주식병합결정"), ("액면분할", "^주식분할결정"), ("회사분할", "분할결정")):
            if re.search(p, b) and "주식분할" not in b.replace("주식분할결정", "") and "철회" not in b:
                if k == "회사분할" and "주식분할" in b:
                    continue
                seen.add(k)
    if "감자" in seen:
        return "감자(재개 제목 없음)"
    if len(seen) == 1:
        return seen.pop() + "(재개 제목 없음)"
    return "못 정함" + ("(" + "+".join(sorted(seen)) + ")" if seen else "")


def main():
    lv, tl = load()
    t2c, imax = ticker_map()
    tl = {cc: [x for x in v if lv[x[2]] != "없음" or re.search("감자|병합|분할|정지", x[2])] for cc, v in tl.items()}
    h = ro(REPO / "history.db")
    cand = [(str(r), m, str(t).zfill(6), n or "") for r, m, t, n in h.execute("SELECT run_id, lower(market), ticker, name FROM stage1_oversold WHERE composite_score>=30") if str(r) <= imax]
    h.close()
    name = {}
    for r, m, t, n in cand:
        name[t] = n or name.get(t, "")
    last = max(r for r, *_ in cand)
    res = {"기간": [min(r for r, *_ in cand), last], "후보 종목·날": len(cand)}
    split, reason, first = Counter(), defaultdict(Counter), defaultdict(set)
    parts = defaultdict(Counter)
    rows = []
    memo = {}
    old_proc = 0
    for run, m, t, _ in cand:
        cc = t2c.get(t)
        w = [x for x in window(tl.get(cc, []), run) if lv[x[2]] == "위험"]
        if not w:
            split["통과"] += 1
            continue
        is_old = all(atlas_key(x[2]) in ("halt_proc", "halt_ext_proc") for x in w)
        old_proc += is_old
        if any(halt_reason(x[2]) is None for x in w):
            split["위험 · 정지 아닌 제목이 있음"] += 1
            continue
        split["위험 · 정지 제목만"] += 1
        rs = {halt_reason(x[2]) for x in w}
        fine = set()
        for x in w:
            r = halt_reason(x[2])
            if r == "병합·분할(전자등록)":
                k = (cc, x[0])
                if k not in memo:
                    memo[k] = true_cause(tl[cc], x[0])
                r = memo[k]
            fine.add(r)
        rows.append((run, m, t, frozenset(rs), frozenset(fine), is_old))
    res["위험 갈래"] = dict(split)
    res["앞 보고서 정의(atlas halt_proc·halt_ext_proc 만)로 센 수 — 20,077 이어야"] = old_proc

    def tab(idx, only=None):
        c, tk = Counter(), defaultdict(set)
        for r in rows:
            if only and r[0] != only:
                continue
            k = " + ".join(sorted(r[idx]))
            c[k] += 1
            tk[k].add(r[2])
        n = sum(c.values())
        return [[k, v, round(100 * v / n, 1), len(tk[k]), [name[t] for t in sorted(tk[k])][:8]] for k, v in c.most_common()]
    res["제목 그대로"] = tab(3)
    res["진짜 사유로 풀어서"] = tab(4)
    res["하루 " + last] = tab(4, last)
    # 한 종목·날에 사유가 여럿이면 가장 무거운 것 하나로(합이 100%)
    ORDER = ["상폐·관리·실질심사·개선기간", "회생·파산·부도", "감사·보고서·회계", "잠식", "풍문·투자자보호", "영업정지", "불성실공시", "분산요건", "사유 미기재", "기타", "감자", "못 정함", "공급계약", "우회상장", "영업양수도", "합병·주식교환", "SPAC 합병", "회사분할", "구주권 제출", "이익소각", "주식배당", "현물배당", "액면병합", "액면분할", "무상증자"]

    def top(fs):
        fs = {f.split("(")[0] if not f.startswith("병합·분할") else f for f in fs}
        return min(fs, key=lambda x: ORDER.index(x))
    out = {}
    for lab, day in (("전 기간", None), ("하루 " + last, last), ("앞 보고서의 20,077 만", "old"), ("앞 보고서 정의 · 하루 " + last, "old1")):
        c, tk, mk = Counter(), defaultdict(set), defaultdict(Counter)
        for r in rows:
            if (day in ("old", "old1") and not r[5]) or (day in (last, "old1") and r[0] != last):
                continue
            k = top(r[4])
            c[k] += 1
            tk[k].add(r[2])
            mk[k][r[1]] += 1
        out[lab] = {"합": sum(c.values()), "표": [[k, c[k], round(100 * c[k] / sum(c.values()), 1), len(tk[k]), dict(mk[k])] for k in sorted(c, key=lambda x: -c[x])]}
    out["없는 사유(0건)"] = [k for k in ORDER if k not in {x[0] for x in out["전 기간"]["표"]}]
    res["가장 무거운 사유 하나로"] = out
    # 전자등록 정지: 10년 사건 단위로 진짜 사유
    ev = {}
    for cc, v in tl.items():
        for day, rno, nm, sub, mkt, nme, hk in v:
            if mkt == "K" and hk != "amend" and A.split_title(nm)[1].startswith("주권매매거래정지(주식의병합"):
                ev[(cc, day)] = (day[:4], true_cause(v, day), nme)
    c, yr = Counter(), defaultdict(Counter)
    for y, k, _ in ev.values():
        c[k] += 1
        yr[y][k if "재개" in k else k.split("(")[0]] += 1
    res["전자등록 정지 사건(코스닥 · 2019-09~)"] = {"사건": len(ev), "진짜 사유": dict(c.most_common()), "연도별": {y: dict(yr[y]) for y in sorted(yr)}}
    res["memo_unknown"] = [[name.get(next((t for t, x in t2c.items() if x == cc), ""), cc), d, k] for (cc, d), k in memo.items() if k.startswith("못")]
    (HERE / "out_s1.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in res.items():
        print("##", k)
        if isinstance(v, list):
            for x in v[:45]:
                print("  ", x)
        elif k == "가장 무거운 사유 하나로":
            for a, b in v.items():
                print("  ", a, b if isinstance(b, list) else b["합"])
                for x in (b["표"] if isinstance(b, dict) else []):
                    print("      ", x)
        else:
            print("  ", json.dumps(v, ensure_ascii=False))


if __name__ == "__main__":
    main()
