# -*- coding: utf-8 -*-
"""s3_impact.py — 규칙별로 풀리는 종목·날, 풀린 뒤 난 나쁜 제목, 2026년 같은 때 비교, 상위권 사례 (2026-12-29 · 연구 전용)

외부 호출 0 · 주가·수익 칸을 읽지 않는다. history.db 에서 읽는 것: 후보 여부 · 과매도 점수(3단계 40점 컷 · lv_e 40~70 확인용) · 1개월 평균 거래대금(5억 하한 확인용) · lv_e/v30 의 '순위'(SQL 안에서 순위로 바꿔 받는다 · 점수 값은 안 꺼낸다).
규칙(그날까지 365일 제목만 쓴다):
  R1 무상증자   : 위험 제목이 전부 '주권매매거래정지(무상증자)' · 창 안에 막는 낱말(BLOCK)이 하나도 없음 ← 패치 C 와 같은 규칙
  R1a          : 막는 낱말이 '유무상증자' 하나뿐인 첫 초안(견주기용)
  R2 +액면분할  : R1 에 더해 전자등록 정지도 허용 — 단 그 뒤에 '정지해제(액면분할 주권 변경상장)'이 있고 창 안에 '감자/자본감소/병합' 글자가 없을 때
  R3 +액면병합  : 위와 같되 '정지해제(액면병합·주식병합 … 변경상장)' 도 인정(감자 글자는 여전히 없어야)
  N  제목만     : 절차성처럼 보이는 제목이면 다 푼다(견주기용)
사용: python -X utf8 s3_impact.py → out_s3.json
"""
import json
from collections import Counter, defaultdict
from proc_lib import *

BONUS = "주권매매거래정지(무상증자)"
ELEC = "주권매매거래정지(주식의병합,분할등전자등록변경,말소)"
RES_SPLIT = "주권매매거래정지해제(액면분할주권변경상장)"
RES_CONS = {"주권매매거래정지해제(액면병합주권변경상장)", "주권매매거래정지해제(주식병합(무액면주식)주권변경상장)"}
# 막는 낱말: 한 묶음의 낱말이 모두 든 제목이 창에 하나라도 있으면 예외를 쓰지 않는다. '유무상증자' 밖은 10년 결과를 본 뒤 더했다(사후 선택).
BLOCK = (("유무상증자",), ("감자",), ("자본감소",), ("최대주주변경",), ("불성실공시법인지정",), ("파산신청",), ("보고서", "지연"), ("보고서", "연기"))
NAIVE = {"무상증자", "병합·분할(전자등록)", "액면병합", "액면분할", "주식배당", "현물배당", "회사분할", "합병·주식교환", "구주권 제출"}
MINE = re.compile(r"불성실공시법인지정|(감사|검토)보고서\)?(의)?(제출)?(지연|연기)|파산신청|부도발생|원리금(연체|미지급)|실질심사|채권은행등의관리절차")
MINE_NO = re.compile(r"미지정|해소|제외|취하|기각|자회사|종속회사|출자법인|피보증|제재면제|미해당")


def norm(nm):
    n = nm.replace(" ", "")
    return n[6:] if n.startswith("[기재정정]") else n


def release(w, lv, rule):
    """위험이던 회사가 규칙으로 풀리나. w = 앞 365일 [(날, 번호, 제목, …)]"""
    dang = [x for x in w if lv[x[2]] == "위험"]
    if not dang:
        return False
    if rule == "N":
        return all(halt_reason(x[2]) in NAIVE for x in dang)
    sq = [(x[0], norm(x[2])) for x in w]
    flat = ["".join(x[2].split()) for x in w]
    blocked = any("유무상증자" in n for n in flat) if rule == "R1a" else any(all(k in n for k in ws) for n in flat for ws in BLOCK)
    gam = any("감자" in n or "자본감소" in n for _, n in sq)
    byung = any("주식병합" in n or "액면병합" in n for _, n in sq)
    for x in dang:
        n = norm(x[2])
        if n == BONUS and not blocked:
            continue
        if n == ELEC and rule in ("R2", "R3") and not gam and not blocked:
            if not byung and any(d >= x[0] and b == RES_SPLIT for d, b in sq):
                continue
            if rule == "R3" and any(d >= x[0] and (b in RES_CONS or b == RES_SPLIT) for d, b in sq):
                continue
        return False
    return True


def after(w, lv):
    return "주의" if any(lv[x[2]] == "주의" for x in w) else "안전"


def main():
    lv, tl0 = load()
    t2c, imax = ticker_map()
    tl = {cc: [x for x in v if lv[x[2]] != "없음" or re.search("감자|자본감소|유무상증자|정지|병합|최대주주|불성실|파산|지연|연기", x[2]) or MINE.search(A.squash(x[2]))] for cc, v in tl0.items()}
    bad = {cc: [(x[0], bad_kinds(x[2], lv[x[2]], x[3]), " ".join(x[2].split())) for x in v if bad_kinds(x[2], lv[x[2]], x[3])] for cc, v in tl0.items()}
    iname = {cc: v[-1][5] for cc, v in tl0.items()}
    h = ro(REPO / "history.db")
    cand = [(str(r), m, str(t).zfill(6), o, a) for r, m, t, o, a in h.execute('SELECT run_id, lower(market), ticker, oversold_score, "amt_avg_1m_억" FROM stage1_oversold WHERE composite_score>=30') if str(r) <= imax]
    rk = {}
    for tb, mid, col in (("lowvol_scores", "lv_e", "lowvol_score"), ("v3_scores", "v30", "final_score_v3")):
        for r, m, t, k in h.execute(f"SELECT run_id, lower(market), ticker, RANK() OVER (PARTITION BY run_id, market ORDER BY {col} DESC) FROM {tb} WHERE model_id=? AND {col} IS NOT NULL", (mid,)):
            if k <= 30:
                rk[(mid, str(r), m, str(t).zfill(6))] = k
    h.close()
    last = max(c[0] for c in cand)
    res, nm = {"기간": [min(c[0] for c in cand), last]}, lambda t: iname.get(t2c.get(t), t)
    RULES = ["R1", "R1a", "R2", "R3", "N"]
    tot = {r: Counter() for r in RULES}
    day1 = {r: [] for r in RULES}
    tk = {r: defaultdict(list) for r in RULES}
    base = Counter()
    base_t = defaultdict(list)
    lve_uni = Counter()
    seen_pass = defaultdict(list)
    safe_yumu = Counter()
    for run, m, t, o, a in cand:
        cc = t2c.get(t)
        w = window(tl.get(cc, []), run)
        base["후보"] += 1
        s3 = o is not None and float(o) >= 40                       # 3단계 MIN_OVERSOLD_SCORE
        uni = s3 and a is not None and float(o) < 70 and float(a) >= 5
        d = any(lv[x[2]] == "위험" for x in w)
        if run == last:
            base["하루 후보"] += 1
            base["하루 통과"] += not d
            lve_uni["하루 지금 통과 중 lv_e 점수·유동성 범위"] += (not d) and uni
        if not d:
            base["통과"] += 1
            base["통과 " + m] += 1
            base_t[t].append(run)
            if after(w, lv) == "안전" and any("유무상증자" in x[2].replace(" ", "") for x in w):
                safe_yumu["종목·날"] += 1
                safe_yumu[t] = 1
            continue
        for r in RULES:
            if release(w, lv, r):
                L = after(w, lv)
                mine = any(MINE.search(A.squash(x[2])) and not MINE_NO.search(A.squash(x[2])) for x in w)
                tot[r].update({"종목·날": 1, L: 1, m: 1, "가려진 경고": int(mine), "lv_e 범위": int(uni), "3단계": int(s3)})
                tk[r][t].append(run)
                if run == last:
                    day1[r].append([t, nm(t), L, "경고" if mine else "", "lv_e 범위" if uni else "", "3단계까지" if s3 else ""])
    res["바탕"] = dict(base) | dict(lve_uni)
    res["지금 '안전'인데 유무상증자(주주배정 유상 + 무상) 결정이 있는 종목·날"] = [safe_yumu["종목·날"], len(safe_yumu) - 1]
    res["규칙별"] = {}
    for r in RULES:
        c = tot[r]
        # 풀린 첫날 뒤 되감기 끝까지 나쁜 제목
        hit = []
        for t, rs in tk[r].items():
            b = [x for x in bad.get(t2c[t], []) if rs[0] < x[0] <= imax]
            if b:
                hit.append([t, nm(t), rs[0], b[0][0], b[0][2]])
        res["규칙별"][r] = {"종목·날": c["종목·날"], "통과 대비 +%": round(100 * c["종목·날"] / base["통과"], 2), "종목": len(tk[r]), "풀리면 안전": c["안전"], "풀리면 주의": c["주의"], "코스피": c["kospi"], "가려진 경고": c["가려진 경고"], "3단계까지": c["3단계"], "lv_e 범위": c["lv_e 범위"], "하루 3단계까지": sum(bool(x[5]) for x in day1[r]),
                          "하루 " + last: len(day1[r]), "하루 lv_e 범위": sum(bool(x[4]) for x in day1[r]), "하루 안전": sum(x[2] == "안전" for x in day1[r]), "그 뒤 나쁜 제목": [len(hit), hit]}
    res["하루 목록"] = {r: day1[r] for r in ("R1", "R1a", "R2")}
    # 통과 코스닥의 같은 창 비교: 첫 통과일 뒤 나쁜 제목이 난 종목 비율
    kb = [t for t, rs in base_t.items()]
    res["견줄 바탕(되감기 창 · 통과 종목 첫 통과일 뒤 나쁜 제목)"] = [sum(any(base_t[t][0] < x[0] <= imax for x in bad.get(t2c.get(t), [])) for t in kb), len(kb)]

    # 2026년 같은 때 비교 — 매달 말 상태 → 180일(12~6월 말) · 90일(~9월 말)
    alive = {cc: [(x[0], x[4]) for x in v] for cc, v in tl0.items() if v and not SPAC.search(v[-1][5])}
    coh = {}
    for lab, mons, hz in (("2026 · 180일", ["20260131", "20260228", "20260331", "20260430", "20260531", "20260626"], 180), ("2026 · 90일", ["20260430", "20260531", "20260630", "20260731", "20260831", "20260925"], 90), ("2020~2025 · 180일", [f"{y}{m}" for y in range(2020, 2026) for m in ("0331", "0630")], 180)):
        g = defaultdict(lambda: [0, 0, set(), set(), 0])
        for cc, al in alive.items():
            for d in mons:
                i = bisect.bisect_right(al, (d, "~"))
                if not i or al[i - 1][1] != "K" or gap(al[i - 1][0], d) > 200:
                    continue
                w = window(tl[cc], d)
                hb = [b for b in bad[cc] if d < b[0] <= shift(d, hz)]
                hitb, hits = bool(hb), any("우려" not in b[2] for b in hb)
                if not any(lv[x[2]] == "위험" for x in w):
                    ks = ["통과", "통과 · " + after(w, lv)]
                else:
                    r1, r2, r3 = (release(w, lv, r) for r in ("R1", "R2", "R3"))
                    ks = ["R1 무상증자"] if r1 else ["R2 가 더 푸는 것(액면분할)"] if r2 else ["R3 가 더 푸는 것(액면병합)"] if r3 else []
                    if not ks and release(w, lv, "N"):
                        ks = ["제목만 보고 풀면 더 풀리는 것(감자·합병 등)"]
                for k in ks:
                    x = g[k]
                    x[0] += 1
                    x[1] += hitb
                    x[4] += hits
                    x[2].add(cc)
                    if hitb:
                        x[3].add(cc)
        coh[lab] = {k: {"회사·달": v[0], "나쁜 제목 %": round(100 * v[1] / v[0], 1), "우려 안내를 빼면 %": round(100 * v[4] / v[0], 1), "회사": len(v[2]), "난 회사": len(v[3])} for k, v in sorted(g.items())}
    res["같은 때 비교"] = coh

    # 상위권에 있다가 정지 제목 때문에 사라진 종목(순위만)
    ex = []
    runs = sorted({c[0] for c in cand})
    mk = {t: m for _, m, t, *_ in cand}
    here = defaultdict(set)
    for run, m, t, *_ in cand:
        here[run].add((m, t))
    dang_runs = defaultdict(set)
    for run, m, t, *_ in cand:
        if any(lv[x[2]] == "위험" for x in window(tl.get(t2c.get(t), []), run)):
            dang_runs[t].add(run)
    for r in ("R1", "R2", "R3"):
        for t, rs in tk[r].items():
            if (r == "R3" and t in tk["R2"]) or (r == "R2" and t in tk["R1"]):
                continue
            mine_runs = [x for x in runs if (mk[t], t) in here[x]]          # 이 종목이 후보였던 날만
            j = mine_runs.index(rs[0])                  # 풀릴 수 있게 된 첫날 → 후보이면서 '위험'이던 날이 이어지는 첫날까지(후보가 아니던 날은 막힌 날로 치지 않는다)
            while j > 0 and mine_runs[j - 1] in dang_runs[t]:
                j -= 1
            i = runs.index(mine_runs[j])
            for mid in ("lv_e", "v30"):
                b = [(rk[(mid, x, mk[t], t)], x) for x in runs[max(0, i - 20):i] if (mid, x, mk[t], t) in rk]
                if b:
                    ex.append([r, mid, t, nm(t), "앞 20거래일 최고 순위", min(b)[0], min(b)[1], "막힌 첫날", runs[i], "막힌 후보일 수", len(dang_runs[t])])
    res["하루 평균(147일)"] = {r: {k: round(tot[r][k] / len(runs), 1) for k in ("종목·날", "3단계", "lv_e 범위")} for r in RULES}
    dec = [x for x in runs if x >= "20261201"]
    res["12월 하루 평균"] = {r: round(sum(x in dec for v in tk[r].values() for x in v) / len(dec), 1) for r in RULES}
    res["상위 30 안에 있다가 막힌 종목"] = sorted(ex, key=lambda x: (x[0], x[1], x[5]))
    (HERE / "out_s3.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in res.items():
        print("##", k)
        if isinstance(v, dict):
            for a, b in v.items():
                print("  ", a, json.dumps(b, ensure_ascii=False)[:3500])
        elif isinstance(v, list) and v and isinstance(v[0], list):
            for x in v:
                print("  ", x)
        else:
            print("  ", v)


if __name__ == "__main__":
    main()
