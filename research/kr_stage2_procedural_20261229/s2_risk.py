# -*- coding: utf-8 -*-
"""s2_risk.py — 풀어 주면 진짜 지뢰가 얼마나 섞이나 (2026-12-29 · 연구 전용 · 외부 호출 0 · 주가·수익 안 읽음)

10년 색인으로 매달 말 코스닥 회사마다 '그날 stage2 가 보았을 상태'를 만들고, 다음 365일 안에 나쁜 제목이 새로 났는지 센다.
  상태(그날까지 365일 제목만): 통과(안전/주의) · 정지만으로 위험(사유별) · 그 밖의 위험
  결과: 상폐(정리매매·상폐 확정) / 관리(관리종목) / 정지(진짜 위험 정지) / 부실(회생·파산·부도·비적정·횡령 등) / 하나라도
  신뢰구간 = 회사 묶음 부트스트랩 2,000번.
사용: python -X utf8 s2_risk.py → out_s2.json
"""
import json
from collections import Counter, defaultdict
from proc_lib import *
from s3_impact import release

KINDS = ["상폐", "관리", "정지", "부실"]
MINE = re.compile(r"불성실공시법인지정|(감사|검토)보고서\)?(의)?(제출)?(지연|연기)|파산신청|부도발생|원리금(연체|미지급)|실질심사|채권은행등의관리절차")
MINE_NO = re.compile(r"미지정|해소|제외|취하|기각|자회사|종속회사|출자법인|피보증|제재면제|미해당")
RESUME_OK = re.compile(r"^주권매매거래정지해제\(.*(액면병합|주식병합|액면분할|주식분할).*변경상장")


def month_ends(a, b):
    y, m = int(a[:4]), int(a[4:6])
    out = []
    while True:
        d = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)).strftime("%Y%m%d")
        if d > b:
            return out
        out.append(d)
        y, m = y + (m == 12), m % 12 + 1


def state(w, lv):
    """창(앞 365일 제목) → (큰 상태, 사유 집합, 감자 흔적, 가려진 경고)"""
    dang = [x for x in w if lv[x[2]] == "위험"]
    warn = any(lv[x[2]] == "주의" for x in w)
    if not dang:
        return ("주의" if warn else "안전"), frozenset(), False, False
    rs = {halt_reason(x[2]) for x in dang}
    sq = [(x[0], A.squash(x[2])) for x in w]
    gam = any(("감자" in n or "자본감소" in n) for _, n in sq)
    mine = any(MINE.search(n) and not MINE_NO.search(n) for _, n in sq)
    if None in rs:
        return "그 밖의 위험", frozenset(), gam, mine
    if "병합·분할(전자등록)" in rs:
        rs = set(rs) - {"병합·분할(전자등록)"}
        lastb = max(x[0] for x in dang if halt_reason(x[2]) == "병합·분할(전자등록)")
        ok = [A.split_title(x[2])[1] for x in w if x[0] >= lastb and RESUME_OK.search(A.split_title(x[2])[1])]
        rs.add("전자등록 → " + ("감자 흔적" if gam else "재개 확인(액면병합)" if any("병합" in b for b in ok) else "재개 확인(액면분할)" if ok else "아직 모름(재개 전)"))
    return "정지만", frozenset(rs), gam, mine


def main():
    lv, tl0 = load()
    t2c, imax = ticker_map()
    bad, tl, last, alive, first_final = {}, {}, {}, {}, {}
    kinds = {}
    for cc, v in tl0.items():
        if any(SPAC.search(x[5]) for x in v[-1:]) or not v:
            continue
        b = []
        for x in v:
            key = (x[2], x[3])
            if key not in kinds:
                kinds[key] = bad_kinds(x[2], lv[x[2]], x[3])
            if kinds[key]:
                b.append((x[0], kinds[key]))
        bad[cc] = b
        first_final[cc] = min([d for d, k in b if "상폐" in k], default="99999999")
        alive[cc] = [(x[0], x[4]) for x in v]
        last[cc] = v[-1][0]
        tl[cc] = [x for x in v if lv[x[2]] != "없음" or re.search("감자|자본감소|정지해제|변경상장|유무상증자|병합|최대주주|불성실|파산|지연|연기", x[2]) or MINE.search(A.squash(x[2]))]
    months = month_ends("20161201", shift(imax, -365))
    rows = []
    for cc, v in tl.items():
        al = alive[cc]
        for d in months:
            if d >= first_final[cc]:
                break
            i = bisect.bisect_right(al, (d, "~"))
            if not i or al[i - 1][1] != "K" or gap(al[i - 1][0], d) > 200:
                continue
            w = window(v, d)
            st, rs, gam, mine = state(w, lv)
            rel = frozenset(x for x in ("R1", "R1a", "R2", "R3") if release(w, lv, x)) if st == "정지만" else frozenset()
            hi = shift(d, 365)
            ks = set()
            for bd, k in bad[cc]:
                if d < bd <= hi:
                    ks |= k
            rows.append((cc, d, st, rs, gam, mine, ks, rel, any(lv[x[2]] == "주의" for x in w)))

    def rate(sel):
        g = defaultdict(lambda: [0] * 6)
        for r in sel:
            x = g[r[0]]
            x[0] += 1
            for i, k in enumerate(KINDS):
                x[i + 1] += k in r[6]
            x[5] += bool(r[6])
        G = list(g.values())
        n = sum(x[0] for x in G)
        if not n:
            return None
        out = {"회사·달": n, "회사": len(G)}
        import numpy as np
        M = np.array(G, float)
        rs = np.random.default_rng(20261229)
        W = rs.multinomial(len(G), [1 / len(G)] * len(G), size=2000).astype(float)
        T = W @ M
        for i, k in enumerate(KINDS + ["하나라도"]):
            q = T[:, i + 1] / T[:, 0]
            out[k] = [round(100 * M[:, i + 1].sum() / n, 1), round(100 * float(np.quantile(q, .025)), 1), round(100 * float(np.quantile(q, .975)), 1)]
        out["난 회사 수(종류별)"] = {k: sum(1 for x in G if x[i + 1]) for i, k in enumerate(KINDS)}
        out["나쁜 일 난 회사"] = sum(1 for x in G if x[5])
        return out
    NAIVE = {"무상증자", "병합·분할(전자등록)", "액면병합", "액면분할", "주식배당", "현물배당", "회사분할", "합병·주식교환", "구주권 제출"}
    T = {}
    T["지금 통과 · 안전"] = [r for r in rows if r[2] == "안전"]
    T["지금 통과 · 주의"] = [r for r in rows if r[2] == "주의"]
    T["지금 통과 · 합"] = [r for r in rows if r[2] in ("안전", "주의")]
    T["지금 위험 · 정지 아닌 제목"] = [r for r in rows if r[2] == "그 밖의 위험"]
    H = [r for r in rows if r[2] == "정지만"]
    T["정지만 · 전체"] = H
    keys = Counter(k for r in H for k in r[3])
    for k, _ in keys.most_common():
        T["  사유 하나뿐: " + k] = [r for r in H if r[3] == {k}]
    T["감자(제목) 또는 감자 흔적"] = [r for r in H if (r[4] or "감자" in r[3]) and not (r[3] & BAD_HALT)]
    pre = lambda r: {"병합·분할(전자등록)" if k.startswith("전자등록") else k for k in r[3]}
    T["제목만 보고 다 풀기(순진한 목록)"] = [r for r in H if pre(r) <= NAIVE]
    for lab, rl in (("R1a 무상증자(유무상만 막음)", "R1a"), ("R1 무상증자(막는 낱말 전부)", "R1"), ("R2 = R1 + 액면분할(재개 확인)", "R2"), ("R3 = R2 + 액면병합(재개 확인)", "R3")):
        T[lab] = [r for r in H if rl in r[7]]
        T[lab + " · 가려진 경고 없음"] = [r for r in H if rl in r[7] and not r[5]]
    T["R2 가 더 푸는 것만(액면분할)"] = [r for r in H if "R2" in r[7] and "R1" not in r[7]]
    T["R3 가 더 푸는 것만(액면병합)"] = [r for r in H if "R3" in r[7] and "R2" not in r[7]]
    for q in ("R1a", "R1"):
        T[q + " 중 풀리면 안전"] = [r for r in H if q in r[7] and not r[8]]
        T[q + " 중 풀리면 주의"] = [r for r in H if q in r[7] and r[8]]
    T["R1a 에서 새 낱말이 막는 것"] = [r for r in H if "R1a" in r[7] and "R1" not in r[7]]
    T["무상증자 제목이지만 유무상증자"] = [r for r in H if r[3] == {"무상증자"} and "R1a" not in r[7]]
    res = {"달": [months[0], months[-1], len(months)], "회사·달": len(rows)}
    res["표"] = {k: rate(v) for k, v in T.items()}
    res["같은 달 통과와의 차이(%p · 하나라도)"] = {}
    import numpy as np
    pm, ps = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for r in T["지금 통과 · 합"]:
        pm[r[1]][0] += 1
        pm[r[1]][1] += bool(r[6])
    for lab in ("R1a 무상증자(유무상만 막음)", "R1 무상증자(막는 낱말 전부)", "R1a 중 풀리면 안전", "R1a 중 풀리면 주의", "R2 = R1 + 액면분할(재개 확인)", "R2 가 더 푸는 것만(액면분할)", "R3 가 더 푸는 것만(액면병합)", "무상증자 제목이지만 유무상증자"):
        g = defaultdict(lambda: [0, 0.0])
        for r in T[lab]:
            g[r[0]][0] += 1
            g[r[0]][1] += bool(r[6]) - pm[r[1]][1] / pm[r[1]][0]
        M = np.array(list(g.values()), float)
        W = np.random.default_rng(1229).multinomial(len(M), [1 / len(M)] * len(M), size=4000).astype(float) @ M
        q = 100 * W[:, 1] / W[:, 0]
        res["같은 달 통과와의 차이(%p · 하나라도)"][lab] = [round(float(100 * M[:, 1].sum() / M[:, 0].sum()), 1), round(float(np.quantile(q, .025)), 1), round(float(np.quantile(q, .975)), 1), len(M)]
    # 더 긴 상폐율: 그 기간이 다 지난 달만
    lng = {}
    for yrs in (1, 2, 3, 5):
        end = shift(imax, -365 * yrs)
        for lab in ("지금 통과 · 합", "R1a 무상증자(유무상만 막음)", "R1 무상증자(막는 낱말 전부)"):
            g = defaultdict(lambda: [0, 0])
            for r in T[lab]:
                if r[1] <= end:
                    g[r[0]][0] += 1
                    g[r[0]][1] += first_final[r[0]] <= shift(r[1], 365 * yrs)
            M = np.array(list(g.values()), float)
            W = np.random.default_rng(7).multinomial(len(M), [1 / len(M)] * len(M), size=2000).astype(float) @ M
            q = 100 * W[:, 1] / W[:, 0]
            lng[f"{yrs}년 · {lab}"] = [round(float(100 * M[:, 1].sum() / M[:, 0].sum()), 2), round(float(np.quantile(q, .025)), 2), round(float(np.quantile(q, .975)), 2), int((M[:, 1] > 0).sum()), len(M)]
    res["정리매매·상폐 확정 제목까지(%)"] = lng
    # R1 의 기간별
    for a0, b0 in (("2016", "2019"), ("2020", "2025")):
        for lab in ("지금 통과 · 합", "R1a 무상증자(유무상만 막음)", "R1 무상증자(막는 낱말 전부)"):
            o = rate([r for r in T[lab] if a0 <= r[1][:4] <= b0])
            lng[f"나쁜 제목 {a0}~{b0} · {lab}"] = o["하나라도"] + [o["나쁜 일 난 회사"], o["회사"]]
    (HERE / "out_s2.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(res["달"], res["회사·달"])
    for k, v in res["같은 달 통과와의 차이(%p · 하나라도)"].items():
        print("  차이", k, v)
    for k, v in lng.items():
        print("  ", k, v)
    for k, o in res["표"].items():
        if o:
            print(f"{k:42s} n={o['회사·달']:>6} 회사 {o['회사']:>4} | " + " ".join(f"{q} {o[q][0]}[{o[q][1]},{o[q][2]}]" for q in KINDS + ['하나라도']) + f" | 난 회사 {o['나쁜 일 난 회사']} {o['난 회사 수(종류별)']}")


if __name__ == "__main__":
    main()
