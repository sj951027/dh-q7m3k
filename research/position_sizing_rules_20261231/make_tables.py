# -*- coding: utf-8 -*-
"""REPORT.md 의 표를 산출물에서 그대로 옮긴다: <!--표:이름--> … <!--/표--> 사이를 바꿔 쓴다. 손으로 옮긴 숫자를 없애려는 것."""
import json
import re
from pathlib import Path

import pandas as pd

H = Path(__file__).resolve().parent
C = pd.read_csv(H / "out_cells.csv").set_index(["model", "규칙", "cost"]); D = pd.read_csv(H / "out_diff.csv").set_index(["model", "규칙", "cost"]); A = pd.read_csv(H / "out_adds.csv"); X = pd.read_csv(H / "out_post_diff.csv").set_index(["model", "규칙"]); J = json.loads((H / "out_verdict.json").read_text(encoding="utf-8"))
M = .005; JU = ("v30 대리", "lv_e 대리"); ALL = JU + ("mom_a", "무작위"); m = "−"
f = lambda x, p=1: f"{x:+.{p}f}".replace("-", m) if round(x, p) != 0 else f"{0:.{p}f}"
g = lambda x, p=1: f"{x:.{p}f}".replace("-", m)
ci = lambda r, a, l, h, p=1: f"{f(r[a], p)} [{f(r[l], p)}, {f(r[h], p)}]"
NM = {"1회 n10": "한 번에 100%", "2회 간격5 n10": "2회로 나눔", "3회 간격5 n10": "3회로 나눔", "무제한 n5": "무제한(20%씩)", "상한10% n5": "살 때 10% 까지", "상한15% n5": "살 때 15% 까지", "상한20% n5": "살 때 20% 까지", "물타기없음 n10": "물타기 없음", "브레이크ON n10": "−10% 이내만 · 한도 10%", "초과허용 한도10% n10": "−10% 초과 허용 · 한도 10%", "초과허용 한도없음 n10": "−10% 초과 허용 · 한도 없음", "처음부터100% n10": "(참고) 처음부터 100% 매수"}
MAIN = {"분할": ["2회 간격5 n10", "3회 간격5 n10"], "상한": ["상한10% n5", "상한15% n5", "상한20% n5"], "물타기": ["브레이크ON n10", "초과허용 한도10% n10", "초과허용 한도없음 n10"]}
BASE = {"분할": "1회 n10", "상한": "무제한 n5", "물타기": "물타기없음 n10"}


def judge():
    o = ["| 축 | 규칙 | 목록 | 이득 %p/년 [95%] | 보정 구간 | 앞반 / 뒤반 | 방어(MDD) %p [95%] | 최악 손실 배수 [95%] |", "|---|---|---|---|---|---|---|---|"]
    for ax, ks in MAIN.items():
        for k in ks:
            for q in JU:
                r = D.loc[(q, k, M)]; w = C.loc[(q, k, M), "최악기여"] / C.loc[(q, BASE[ax], M), "최악기여"]
                o.append(f"| {ax} | {NM[k]} | {q} | {ci(r, '이득', '하', '상')} | [{f(r['하보정'])}, {f(r['상보정'])}] | {f(r['앞반'])} / {f(r['뒤반'])} | {ci(r, '방어', '방어하', '방어상')} | {g(w, 2)}배 [{g(r['최악배수하'], 2)}, {g(r['최악배수상'], 2)}] |")
    return o


def cells(ax, extra=()):
    def _():
        o = ["| 목록 | 규칙 | 평균 투자 비중 | 연복리 [95%] | MDD [95%] | 단일 종목 최악 손실 [95%] | 하위 1% 평균 |", "|---|---|---:|---|---|---|---:|"]
        for q in JU:
            for k in [BASE[ax]] + MAIN[ax] + list(extra):
                r = C.loc[(q, k, M)]; o.append(f"| {q} | {NM[k]} | {g(r['투자비중'], 0)}% | {ci(r, '연복리', '연복리하', '연복리상')}% | {ci(r, 'MDD', 'MDD하', 'MDD상', 0)}% | {ci(r, '최악기여', '최악하', '최악상')}%p | {f(r['하위1퍼'])}%p |")
        return o
    return _


def pivot(ks, names=None, col=("이득", "하", "상"), p=1):
    def _():
        o = ["| 규칙 | v30 대리 | lv_e 대리 | mom_a(참고) | 무작위(참고) |", "|---|---|---|---|---|"]
        for i, k in enumerate(ks):
            o.append(f"| {names[i] if names else NM.get(k, k)} | " + " | ".join(ci(D.loc[(q, k, M)], *col, p) for q in ALL) + " |")
        return o
    return _


def cost():
    o = ["| 규칙 | 목록 | 비용 0 | 0.35% | **0.50%** | 1.00% |", "|---|---|---|---|---|---|"]
    for ks in MAIN.values():
        for k in ks:
            for q in JU:
                o.append(f"| {NM[k]} | {q} | " + " | ".join(ci(D.loc[(q, k, c)], "이득", "하", "상") for c in (0, .0035, .005, .01)) + " |")
    return o


def adds():
    o = ["| 목록 | 닿은 선 | 건수 | 산 뒤 수익 [95%] | 중앙값 | 같은 기간 유니버스 대비 [95%] | 하위 5% |", "|---|---|---:|---|---:|---|---:|"]
    for _, r in A.iterrows():
        o.append(f"| {r['목록']} | {r['선'].replace('-', m)} | {int(r['건수']):,} | {ci(r, '수익', '수익하', '수익상')}% | {f(r['중앙'])}% | {ci(r, '시장대비', '시장하', '시장상')}%p | {f(r['하위5퍼'], 0)}% |")
    return o


def worst():
    o = ["| 규칙 | v30 대리 | lv_e 대리 | mom_a(참고) | 무작위(참고) |", "|---|---|---|---|---|"]
    for k, n in (("물타기없음 n10", "물타기 없음(70% 투자)"), ("브레이크ON n10", "−10% 이내만 · 떨어진 종목에"), ("브레이크ON 고루 n10", "　같은 돈을 전 종목에 고루"), ("초과허용 한도없음 n10", "−10% 초과 · 한도 없음 · 떨어진 종목에"), ("초과허용 한도없음 고루 n10", "　같은 돈을 전 종목에 고루"), ("처음부터100% n10", "처음부터 100% 매수")):
        o.append(f"| {n} | " + " | ".join(f"{f(C.loc[(q, k, M), '최악기여'])}%p (투자 {g(C.loc[(q, k, M), '투자비중'], 0)}%)" for q in ALL) + " |")
    return o


def post(ks, names):
    def _():
        o = ["| 규칙 | v30 대리: 이득 · 방어 | lv_e 대리: 이득 · 방어 | mom_a(참고): 이득 · 방어 |", "|---|---|---|---|"]
        for k, n in zip(ks, names):
            o.append(f"| {n} | " + " | ".join(f"{ci(X.loc[(q, k)], '이득', '하', '상')} · {ci(X.loc[(q, k)], '방어', '방어하', '방어상')}" for q in ALL[:3]) + " |")
        return o
    return _


T = {"판단": judge, "분할": cells("분할"), "상한": cells("상한"), "물타기": cells("물타기", ("처음부터100% n10",)), "비용": cost, "물타기한번": adds, "최악": worst,
     "시작40": post(sum(MAIN.values(), []), [NM[k] for k in sum(MAIN.values(), [])]),
     "사후": post([f"상시{c}% n5" for c in (10, 15, 20)] + [f"깊은선{c}% n10" for c in (15, 20, 25)] + ["깊은선25% 고루 n10"], [f"늘 지키는 상한 {c}% · 5종목" for c in (10, 15, 20)] + [f"물타기 {m}{c}% 에서 한 번만" for c in (15, 20, 25)] + [f"　{m}25% 때 같은 돈을 전 종목에 고루"]),
     "네목록": pivot(sum(MAIN.values(), [])),
     "분할감도": pivot([f"{a}회 간격{b}" + f" n{n}" for a in (2, 3) for b, n in ((1, 10), (10, 10), (5, 5), (5, 20))], [f"{a}회 · {b}일 간격 · {n}종목" for a in (2, 3) for b, n in ((1, 10), (10, 10), (5, 5), (5, 20))]),
     "상한감도": pivot([f"{a}{c}% n{n}" for a, n in (("상한", 3), ("상한", 10), ("상시", 5), ("상시", 10)) for c in (10, 15, 20)], [f"{'살 때만' if a == '상한' else '늘 지킴(5일마다 팔아 맞춤)'} {c}% · {n}종목" for a, n in (("상한", 3), ("상한", 10), ("상시", 5), ("상시", 10)) for c in (10, 15, 20)]),
     "물타기감도": pivot([f"{w} {x}" for w in ("브레이크ON", "초과허용 한도10%", "초과허용 한도없음") for x in ("n5", "n20", "크기1배 n10", "고루 n10", "n10@-90")] + ["브레이크ON 종목비중10% n10"],
                    [f"{w} · {x}" for w in ("−10% 이내", "−10% 초과·한도 10%", "−10% 초과·한도 없음") for x in ("5종목", "20종목", "한 번에 처음 금액만큼", "같은 돈을 전 종목에 고루", "폐지 종목 끝값 −90%")] + ["−10% 이내 · 그 종목 비중이 10% 될 때까지"])}

if __name__ == "__main__":
    p = H / "REPORT.md"; s = p.read_text(encoding="utf-8"); used = set()

    def sub(x):
        used.add(x[1]); return f"<!--표:{x[1]}-->\n" + "\n".join(T[x[1]]()) + "\n<!--/표-->"
    s = re.sub(r"<!--표:(.+?)-->.*?<!--/표-->", sub, s, flags=re.S); p.write_text(s, encoding="utf-8", newline="\n"); print("채운 표", sorted(used), "안 쓴 표", sorted(set(T) - used)); print(J["축결론"], J["전체"])
