# -*- coding: utf-8 -*-
"""g1_words.py — 지금 규칙이 '없음'으로 넘기는 치명 낱말을 묶음별로 센다 (2026-12-29 · 연구 전용 · 외부 호출 0 · 주가·수익 안 읽음)

① 10년 색인에 그런 제목이 몇 행 있나 ② 실제로 통과한 종목·날(stage2_filtered · 147일)에 몇 번 끼어 있었나(본인 회사 / 자회사 줄 · 열린 상태 / 풀린 뒤)
③ 10년 월말 상태(회사 수로 센다): 지금 규칙으로 통과인데 그 묶음이 있던 회사가 1년 안에 나쁜 공시를 낸 비율
'열린 상태' = 그 묶음의 마지막 제목이 나쁜 쪽. '풀린 뒤' = 마지막 제목이 푸는 쪽(대상 제외 · 상장유지 · 기각 · 취하 · 해제 …). 같은 날 둘 다 있으면 풀린 것으로 본다.
사용: python -X utf8 g1_words.py → out_g1.json
"""
from gaps_lib import *

FAM = {  # 묶음: (나쁜 제목, 푸는 제목) — 몸통(split_title)에 건다. 조회공시(풍문)는 따로 둔다
    "실질심사 계열": (r"실질심사|실질성심사|젹격성|기업심사위원회|개선기간|(상장공시|시장)위원회", r"대상제외|제외결정|상장유지|미해당|미진행|해소"),
    "파산": (r"^파산신청|^파산선고", r"기각|취하|각하|취소"),
    "부도·지급정지·은행거래": (r"부도발생|부도설|지급정지|당좌|은행거래|부도등발생", r"해소|해제|부인"),
    "원리금 연체·미지급": (r"원리금(연체|미지급)", r"사유해소"),
    "채권은행 관리절차": (r"채권은행등의관리절차|채권단", r"해제|종료|중단|졸업"),
    "회생(‘회생절차’ 아닌 글자)": (r"회생(?!절차)", r"종결"),
    "감사의견(거절·비적정·한정)": (r"의견거절|비적정|의견한정|한정의견", r"해소|적정의견"),
    "자본전액잠식": (r"자본전액잠식", r"해소"),
    "정리매매·상장폐지(오타)": (r"정리매매|상장페지|상폐", r"보류|해소"),
    "회계위반·검찰고발": (r"회계처리(기준)?위반|증권선물위원회", r"무혐의|무죄|불기소"),
    "해산사유": (r"해산사유", r"철회|해소"),
    "투자주의 환기종목": (r"환기종목", r"해제|미진행"),
    "영업정지·생산중단·거래중단": (r"^영업정지|^생산중단|거래중단", r"재개|해제"),
    "횡령·배임 등(현 낱말 밖)": (r"구속|기소|가장납입", r"무혐의|무죄|불기소"),
}
FAM = {k: (re.compile(a), re.compile(b)) for k, (a, b) in FAM.items()}
OTHERCO = re.compile(r"출자법인|피보증|타법인|계약회사")
ASK = re.compile(r"^조회공시")


def fam_of(body):
    return [k for k, (p, _) in FAM.items() if p.search(body)]


def state_of(w, fam):
    """창에 있는 그 묶음 제목 → None / 'open' / 'closed' (본인 회사 것만)"""
    v = [(x[0], x[1], bool(FAM[fam][1].search(b))) for x, b in w if fam in fam_of(b)]
    if not v:
        return None
    d = max(x[0] for x in v)
    return "closed" if any(c for a, _, c in v if a == d) else "open"


def main():
    lv, tl0 = load()
    t2c, imax = ticker_map()
    body = {nm: A.split_title(nm)[1] for nm in lv}
    kind = {nm: fam_of(b) if lv[nm] == "없음" else [] for nm, b in body.items()}
    R = {"색인 끝": imax}
    # ① 색인 행
    T = defaultdict(lambda: Counter())
    vari = defaultdict(Counter)
    words = ["지급정지", "회생신청", "당좌거래정지", "은행거래정지", "부도발생", "의견거절", "비적정", "자본전액잠식", "파산신청", "파산선고", "실질심사", "실질성심사", "개선기간", "기업심사위원회", "채권은행등의관리절차", "원리금연체", "원리금미지급"]
    W = {w: Counter() for w in words}
    for v in tl0.values():
        for x in v:
            for k in kind[x[2]]:
                who = "자회사·남의 회사" if x[3] or OTHERCO.search(body[x[2]]) else "조회공시" if ASK.search(body[x[2]]) else "본인"
                T[k][who] += 1
                if who == "본인":
                    T[k]["푸는 제목" if FAM[k][1].search(body[x[2]]) else "나쁜 제목"] += 1
                    vari[k][body[x[2]][:70]] += 1
            n = flat(x[2])
            for w in words:
                if w in n:
                    W[w][lv[x[2]]] += 1
    R["① 10년 색인 — 지금 '없음'인 제목 행"] = {k: dict(T[k]) | {"몸통 종류": len(vari[k]), "많은 것": vari[k].most_common(4)} for k in FAM}
    R["낱말별 10년 행(지금 등급별)"] = {w: dict(c) for w, c in W.items()}
    # ② 실제 통과
    own = {cc: [(x, body[x[2]]) for x in v if kind[x[2]] and not x[3] and not OTHERCO.search(body[x[2]]) and not ASK.search(body[x[2]])] for cc, v in tl0.items()}
    sub = {cc: [(x, body[x[2]]) for x in v if kind[x[2]] and (x[3] or OTHERCO.search(body[x[2]]))] for cc, v in tl0.items()}
    s3, lve, v30 = stage3_keys(), model_keys("lowvol_scores", "lv_e"), model_keys("v3_scores", "v30")
    act = [a for a in actual() if a[0] <= imax]
    R["실제 통과"] = {"종목·날": len(act), "일": len({a[0] for a in act}), "종목": len({a[2] for a in act}), "안전": sum(a[4] == "안전" for a in act)}
    P, names = defaultdict(Counter), defaultdict(lambda: defaultdict(Counter))
    for run, m, t, nm, rl in act:
        cc = t2c.get(t)
        lo = shift(run, -365)
        w = [z for z in own.get(cc, []) if lo <= z[0][0] <= run]
        ws = [z for z in sub.get(cc, []) if lo <= z[0][0] <= run]
        for k in FAM:
            if any(k in fam_of(b) for _, b in ws):
                P[k]["자회사·남의 회사만 있음" if state_of(w, k) is None else "자회사 줄도 있음"] += 1
            st = state_of(w, k)
            if not st:
                continue
            P[k].update({"종목·날": 1, rl: 1, m: 1, st: 1, st + "·" + rl: 1, "3단계": (run, t) in s3, "lv_e 채점": (run, t) in lve, "v30 채점": (run, t) in v30, st + "·3단계": (run, t) in s3})
            names[k][t + " " + tl0[cc][-1][5]].update({st: 1, rl: 1, m: 1})
    R["② 실제 통과한 종목·날에 끼어 있던 것"] = {k: dict(P[k]) | {"종목": len(names[k])} for k in FAM}
    R["② 종목별"] = {k: {n: dict(c) for n, c in sorted(names[k].items(), key=lambda z: -z[1]["open"])} for k in FAM}
    # ③ 10년 월말 상태
    alive = {cc: [(x[0], x[4]) for x in v] for cc, v in tl0.items() if v and not SPAC.search(v[-1][5])}
    dang = {cc: sorted(x[0] for x in tl0[cc] if lv[x[2]] == "위험") for cc in alive}
    warn = {cc: sorted(x[0] for x in tl0[cc] if lv[x[2]] == "주의") for cc in alive}
    bad = {cc: [(x[0], bad_kinds(x[2], lv[x[2]], x[3])) for x in tl0[cc] if bad_kinds(x[2], lv[x[2]], x[3])] for cc in alive}
    fin = {cc: min([d for d, k in bad[cc] if "상폐" in k], default="99999999") for cc in alive}
    has = lambda v, lo, hi: bisect.bisect_right(v, hi) > bisect.bisect_left(v, lo)
    months = []
    for y in range(2016, 2026):
        for m in range(1, 13):
            d = shift(f"{y + (m == 12)}{m % 12 + 1:02d}01", -1)
            if "20161231" <= d <= shift(imax, -365):
                months.append(d)
    G = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))
    for cc, al in alive.items():
        for d in months:
            if d >= fin[cc]:
                break
            i = bisect.bisect_right(al, (d, "~"))
            if not i or al[i - 1][1] not in "KY" or gap(al[i - 1][0], d) > 200:
                continue
            lo = shift(d, -365)
            if has(dang[cc], lo, d):
                continue
            hi = shift(d, 365)
            ks = set().union(*[k for b, k in bad[cc] if d < b <= hi]) if bad[cc] else set()
            mk = "유가" if al[i - 1][1] == "Y" else "코스닥"
            w = [z for z in own[cc] if lo <= z[0][0] <= d]
            tags = ["통과 전체"]
            for k in FAM:
                st = state_of(w, k)
                if st:
                    tags += [f"{k} · {'열린 상태' if st == 'open' else '풀린 뒤'}"]
            for tg in tags:
                for mm in (mk, "합"):
                    x = G[(tg, mm)][cc]
                    x[0] += 1
                    x[1] += bool(ks)
                    x[2] += "상폐" in ks
    import numpy as np
    out = {}
    for (tg, mm), g in sorted(G.items()):
        M = np.array(list(g.values()), float)
        Wt = np.random.default_rng(20261229).multinomial(len(M), [1 / len(M)] * len(M), size=2000).astype(float) @ M
        q = 100 * Wt[:, 1] / Wt[:, 0]
        out[f"{tg} | {mm}"] = {"회사·달": int(M[:, 0].sum()), "회사": len(M), "나쁜 공시 %": round(100 * M[:, 1].sum() / M[:, 0].sum(), 1), "95%": [round(float(np.quantile(q, .025)), 1), round(float(np.quantile(q, .975)), 1)], "난 회사": int((M[:, 1] > 0).sum()), "정리매매 %": round(100 * M[:, 2].sum() / M[:, 0].sum(), 1), "정리매매 회사": int((M[:, 2] > 0).sum())}
    R["③ 10년 월말 — 지금 규칙으로 통과인 회사의 1년 안 나쁜 공시"] = out
    (HERE / "out_g1.json").write_text(json.dumps(R, ensure_ascii=False, indent=1), encoding="utf-8")
    for a, b in R.items():
        print("##", a)
        for k, v in (b.items() if isinstance(b, dict) else [("", b)]):
            print("  ", k, json.dumps(v, ensure_ascii=False)[:900])


if __name__ == "__main__":
    main()
