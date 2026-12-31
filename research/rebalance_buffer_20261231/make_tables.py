# -*- coding: utf-8 -*-
"""out_*.csv → REPORT.md 의 표. REPORT.md 안 `<!--표:이름-->` 와 `<!--/표-->` 사이를 새로 채운다(숫자를 손으로 옮기지 않는다)."""
import json
import re

import pandas as pd

import lib_rb as B

L, LD, R, RD = (pd.read_csv(B.HERE / f"out_{x}.csv") for x in ("L_cells", "L_diff", "R_cells", "R_diff"))
s = lambda x, n=1: f"{x:+.{n}f}".replace("-", "−")
RU = ["전량", "맞춤", "버퍼×2", "버퍼×3", "버퍼×5"]; MO = ["v30 대리", "lv_e 대리", "mom_a"]


def pick(D, **k):
    for a, v in k.items():
        D = D[D[a] == v]
    return D


def lab(ru, n):
    m = B.RULES[ru]; return f"{ru} (Top {n}{'' if m == 0 else f' / {n*max(m,1)}'})"


def diff(D, m, n, ru, k, base, cost=B.MAIN):
    d = pick(D, model=m, N=n, rule=ru, k=k, base=base, cost=cost)
    if not len(d):
        return "기준"
    d = d.iloc[0]; return f"{s(d.차)} [{s(d.하)}, {s(d.상)}]"


def big(C, D, m, k, ns=B.NS, rn=RU):
    o = ["| 규칙 (진입 / 유지) | 연 회전율 | 연 비용 | 비용 합 | 비용 뒤 연수익 [95%] | MDD | 샤프 [95%] | 맞춤과의 차 [95%] |", "|---|---:|---:|---:|---|---:|---|---|"]
    for n in ns:
        for ru in rn:
            c = pick(C, model=m, N=n, rule=ru, k=k, cost=B.MAIN).iloc[0]
            o.append(f"| {lab(ru, n)} | {c.회전율:,.0f}% | {c.연비용:.1f}% | {c.비용합:.0f}% | {s(c.연수익)}% [{s(c.연수익하)}, {s(c.연수익상)}] | {s(c.MDD)}% | {s(c.샤프,2)} [{s(c.샤프하,2)}, {s(c.샤프상,2)}] | {diff(D, m, n, ru, k, '맞춤')} |")
    return "\n".join(o)


def period():
    o = ["| 모델 | 규칙 | 5일 | 10일 | 20일 | 40일 |", "|---|---|---|---|---|---|"]
    for m in MO:
        for ru in ("맞춤", "버퍼×3"):
            o.append(f"| {m} | {ru} | " + " | ".join((lambda c: f"{s(c.연수익)}% (비용 {c.연비용:.1f}%)")(pick(L, model=m, N=10, rule=ru, k=k, cost=B.MAIN).iloc[0]) for k in B.KS) + " |")
        o.append(f"| {m} | **차** | " + " | ".join(diff(LD, m, 10, "버퍼×3", k, "맞춤") for k in B.KS) + " |")
    return "\n".join(o)


def cost():
    o = ["| 모델 | 비용 0 | 0.35% | **0.50%** | 1.00% |", "|---|---|---|---|---|"]
    return "\n".join(o + [f"| {m} | " + " | ".join(diff(LD, m, 10, "버퍼×3", 20, "맞춤", c) for c in B.COSTS) + " |" for m in MO])


def why():
    o = ["| 모델 | 규칙 | 점검 때 들고 있던 종목 가운데 판 비율 | 판 것 가운데 **그날 후보에서 아예 빠진 것** |", "|---|---|---:|---:|"]
    for C, ms in ((L, MO), (R, ["v30", "lv_e", "mom_a"])):
        for m in ms:
            for ru in ("맞춤", "버퍼×3", "버퍼×5"):
                c = pick(C, model=m, N=10, rule=ru, k=20, cost=B.MAIN).iloc[0]; o.append(f"| {m}{'(실제 목록)' if C is R else ''} | {ru} | {c.청산/c.점검보유*100:.0f}% | {c.목록이탈청산/c.청산*100:.0f}% |")
    return "\n".join(o)


def verdict():
    J = json.loads((B.HERE / "out_L_verdict.json").read_text(encoding="utf-8")); y = lambda x: "✓" if x in (True, "True") else "✗"
    o = ["| 조건 | " + " | ".join(MO) + " |", "|---|---|---|---|"]; f = lambda t, g: o.append(f"| {t} | " + " | ".join(g(J[m]) for m in MO) + " |")
    f("A 주 칸 차이 98.33% 하단 > 0", lambda v: f"{y(v['A'])} {s(v['주칸차'],2)} [{s(v['주칸98'][0],2)}, {s(v['주칸98'][1],2)}]"); f("B 이웃 9칸 중 7칸 이상 +", lambda v: f"{y(v['B'])} {v['B_수']}칸"); f("C 앞반·뒤반 모두 +", lambda v: f"{y(v['C'])} {s(v['앞반'],2)} / {s(v['뒤반'],2)}")
    f("D MDD 2%p 넘게 안 나빠짐", lambda v: f"{y(v['D'])} {s(v['MDD차'])}%p"); f("**E 지금 방식 대리(40일 전량)보다 +**", lambda v: f"{y(v['E'])} {s(v['E_차'])} [{s(v['E95'][0])}, {s(v['E95'][1])}]"); f("**F 유니버스 동일가중 이상**", lambda v: f"{y(v['F'])} {s(v['F_차'])} [{s(v['F95'][0])}, {s(v['F95'][1])}]")
    return "\n".join(o)


def nstock():
    o = ["| 모델 | 40일 맞춤 · 5종목 | 10종목 | 20종목 |", "|---|---|---|---|"]
    return "\n".join(o + [f"| {m} | " + " | ".join((lambda c: f"{s(c.연수익)}% · MDD {s(c.MDD,0)}% · 샤프 {s(c.샤프,2)}")(pick(L, model=m, N=n, rule="맞춤", k=40, cost=B.MAIN).iloc[0]) for n in B.NS) + " |" for m in MO])


def direct():
    o = ["| 모델 | 규칙 | 5종목 | 10종목 | 20종목 |", "|---|---|---|---|---|"]
    return "\n".join(o + [f"| {m} | {ru} | " + " | ".join(diff(LD, m, n, ru, 40, "전량") for n in B.NS) + " |" for m in MO for ru in RU[2:]])


def overlap():
    J = json.loads((B.HERE / "out_R_info.json").read_text(encoding="utf-8"))["대리겹침"]; o = ["| 실제 모델 | 상위 10 겹침 | 상위 50 겹침 |", "|---|---:|---:|"]
    return "\n".join(o + [f"| {m} | {J[m + ' 상위10']*100:.0f}% | {J[m + ' 상위50']*100:.0f}% |" for m in ("v30", "lv_e", "mom_a")])


T = dict(직접=direct, 겹침=overlap, 판단=verdict, 왜=why, 주기=period, 비용=cost, 종목수=nstock, v30=lambda: big(L, LD, MO[0], 20), lve=lambda: big(L, LD, MO[1], 20), mom=lambda: big(L, LD, MO[2], 20),
         실v30=lambda: big(R, RD, "v30", 20, (10,)), 실lve=lambda: big(R, RD, "lv_e", 20, (10,)), 실mom=lambda: big(R, RD, "mom_a", 20, (10,)))
if __name__ == "__main__":
    p = B.HERE / "REPORT.md"; t = p.read_text(encoding="utf-8"); used = re.findall(r"<!--표:(.+?)-->", t); assert set(used) <= set(T), used
    t = re.sub(r"(<!--표:(.+?)-->\n).*?(<!--/표-->)", lambda m: m[1] + T[m[2]]() + "\n" + m[3], t, flags=re.S); p.write_text(t, encoding="utf-8", newline="\n"); print("채운 표", used)
