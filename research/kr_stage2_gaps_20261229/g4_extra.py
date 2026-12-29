# -*- coding: utf-8 -*-
"""g4_extra.py — 보고서에 적은 나머지 건수: 투자유의안내 · 교환사채 · 자회사 유상증자 · 글자 변형 (2026-12-29 · 연구 전용 · 외부 호출 0 · 주가·수익 안 읽음)
사용: python -X utf8 g4_extra.py → out_g4.json
"""
import unicodedata
from gaps_lib import *


def main():
    lv, tl = load()
    t2c, imax = ticker_map()
    act = [a for a in actual() if a[0] <= imax]
    last = max(a[0] for a in act)
    R = {}

    def count(name, pick):
        k = {cc: [x for x in v if pick(x)] for cc, v in tl.items()}
        c, n = Counter(), set()
        for run, m, t, nm, rl in act:
            if window(k.get(t2c[t], []), run):
                c.update({"종목·날": 1, rl: 1, m: 1, "마지막 날": run == last, "안전 종목": 0})
                n.add((t, rl))
        R[name] = {"10년 행": sum(map(len, k.values()))} | dict(c) | {"종목": len({t for t, _ in n}), "안전 종목": sum(r == "안전" for _, r in n)}
    count("투자유의안내(지금 안 걸리는 것)", lambda x: lv[x[2]] == "없음" and "투자유의안내" in flat(x[2]))
    count("교환사채권발행결정", lambda x: lv[x[2]] == "없음" and "교환사채권발행결정" in flat(x[2]))
    w1 = {cc: [x for x in v if lv[x[2]] == "주의"] for cc, v in tl.items()}
    c = Counter()
    for run, m, t, nm, rl in act:
        w = window(w1.get(t2c[t], []), run) if rl == "주의" else []
        c["자회사 유상증자만으로 주의"] += bool(w) and all(x[3] and "유상증자" in flat(x[2]) for x in w)
    R["주의"] = dict(c)
    # 글자 변형: 글자·숫자만 남기면 낱말이 있는데 지금은 안 걸리는 제목
    hard = lambda s: re.sub(r"[^0-9A-Za-z가-힣]", "", unicodedata.normalize("NFKC", s))
    miss = Counter()
    kws = [k.replace(" ", "") for k in S.DANGER_KEYWORDS + S.WARNING_KEYWORDS]
    for nm in lv:
        h, raw = hard(nm), nm.replace(" ", "")
        miss["점·공백 때문에 비껴간 제목"] += any(k in h and k not in raw for k in kws)
    miss["본 제목 종류"] = len(lv)
    yumu = Counter(A.split_title(x[2])[1] for v in tl.values() for x in v if re.search(r"유무상|무유상|유상(및|과|와)?무상|무상(및|과|와)?유상", hard(x[2])))
    R["글자 변형"] = dict(miss) | {"유무상 꼴 제목": yumu.most_common()}
    (HERE / "out_g4.json").write_text(json.dumps(R, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(R, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
