# -*- coding: utf-8 -*-
"""atlas_tables.py — out_atlas.json 의 숫자를 EVENT_ATLAS.md 의 표 자리(<!-- AUTO:이름 --> … <!-- /AUTO -->)에 끼워 넣는다.

손으로 옮겨 적다 틀리지 않게 표는 전부 여기서 만든다. 글(해석·순위)은 EVENT_ATLAS.md 에 손으로 쓴다.
DART 호출 0건 · 시세 DB 를 열지 않는다(out_atlas.json 만 읽는다).
사용: python -X utf8 atlas_build.py && python -X utf8 atlas_tables.py [--print]
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
D = json.load(open(os.path.join(HERE, "out_atlas.json"), encoding="utf-8"))
MD = os.path.join(HERE, "EVENT_ATLAS.md")
YEARS = [str(y) for y in range(2016, 2027)]
SHORT = {"g01_earnings": "① 잠정실적", "g02_bonus_issue": "② 무상증자", "g03_control_change": "③ 최대주주 변경", "g04_merger_split": "④ 합병·분할",
         "g05_equity_deal": "⑤ 타법인 주식", "g06_supply_cancel": "⑥ 공급계약 해지", "g07_bio_ip": "⑦ 임상·허가·특허·기술이전",
         "g08a_legal": "⑧-가 소송·횡령·배임", "g08b_distress": "⑧-나 감사의견·정지·상폐", "g09_treasury_direct": "⑨ 자사주 처분·직접 취득",
         "g10_third_party_rights": "⑩ 유상증자(3자배정)", "g00_known": "(이미 캔 다섯 축)", "g99_rest": "(나머지)",
         "known:trust_new": "신탁 체결*", "known:retire": "소각 결정*", "known:supply_new": "공급계약 체결*", "known:cb_issue": "CB 발행*",
         "known:capex": "시설투자*"}
FOCAL = [g for g in D["groups"] if not g.startswith(("g00", "g99"))]


def c(n):
    return "{:,}".format(n) if isinstance(n, int) else ("-" if n is None else str(n))


def pct(x):
    return "-" if x is None else "%.1f%%" % (100 * x)


def t_coverage():
    tot = D["total_rows"]
    L = ["| 묶음 | 배정된 행 | 비중 |", "|---|---:|---:|"]
    for g in FOCAL + ["g00_known", "g99_rest"]:
        n = D["assigned_rows"].get(g, 0)
        L.append("| %s | %s | %s |" % (SHORT[g], c(n), pct(n / tot)))
    L.append("| 분류 안 된 행 | %s | %s |" % (c(D["unassigned"]["rows"]), pct(D["unassigned"]["rows"] / tot)))
    L.append("| **합** | **%s** | 100%% |" % c(tot))
    return L


def t_summary():
    L = ["| 사건군 | 본체 행 | 원공시 | 정정 비율 | 깨끗한 원공시 | 회사 | (회사,날) | 2026 비중 | 상위 10개사 | 30일 안 재공시 | K41 창 안 | 같은 날 다른 단위 | 같은 날 K41 8종 |",
         "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for g in FOCAL:
        s = D["groups"][g]["core_total"]
        co, k = D["cooccur_same_day"][g], D["cooccur_with_k41"][g]
        L.append("| %s | %s | %s | %.2f | **%s** | %s | %s | %s | %s | %s | %s | %s (%s) | %s (%s) |" % (
            SHORT[g], c(s["n_all"]), c(s["n_orig"]), s["amend_ratio"], c(s["n_clean"]), c(s["corps_clean"]), c(s["event_days_clean"]),
            pct(s["share_2026"]), pct(s["top10_corp_share"]), c(s["repeat_within_30d"]), c(s["in_k41_window_clean"]),
            c(co["any_other_same_day"]), pct(co["any_other_share"]), c(k["same_day_any_k41"]), pct(k["share"])))
    return L


def t_yearly():
    L = ["| 사건군 | " + " | ".join(y[2:] for y in YEARS) + " | 합 |", "|---|" + "---:|" * (len(YEARS) + 1)]
    for g in FOCAL:
        y = D["groups"][g]["core_total"]["yearly_clean"]
        L.append("| %s | %s | %s |" % (SHORT[g], " | ".join(c(y[k]) for k in YEARS), c(sum(y.values()))))
    for k, st in D["groups"]["g00_known"]["subtypes"].items():
        if st["role"] == "core":
            y = st["yearly_clean"]
            L.append("| %s | %s | %s |" % (SHORT["known:" + k], " | ".join(c(y[q]) for q in YEARS), c(sum(y.values()))))
    return L


def t_cooccur():
    names = list(D["cooccur_same_day"])
    L = ["| 단위 | (회사,날) | 다른 단위 동반 | 가장 많이 겹친 셋 |", "|---|---:|---:|---|"]
    for u in names:
        row = D["cooccur_same_day"][u]
        tops = sorted(((v, n) for v, n in row.items() if v not in ("event_days", "any_other_same_day", "any_other_share")), key=lambda x: -x[1])[:3]
        L.append("| %s | %s | %s (%s) | %s |" % (SHORT[u], c(row["event_days"]), c(row["any_other_same_day"]), pct(row["any_other_share"]),
                                               " · ".join("%s %s" % (SHORT[v], c(n)) for v, n in tops)))
    return L


def t_core_subtypes():
    L = ["| 사건군 | 하위 종류(본체) | 종류 | 행 | 원공시 | 정정 비율 | 깨끗한 원공시 | 회사 | 2026 비중 |", "|---|---|---|---:|---:|---:|---:|---:|---:|"]
    for g in FOCAL:
        subs = D["groups"][g]["subtypes"]
        for k, s in subs.items():
            if s["role"] != "core":
                continue
            L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                SHORT[g], s["label"] or k, "·".join(sorted(s["by_ty"])), c(s["n_all"]), c(s["n_orig"]),
                "-" if s["amend_ratio"] is None else "%.2f" % s["amend_ratio"], c(s["n_clean"]), c(s["corps_clean"]), pct(s["share_2026"])))
        nrel = sum(1 for s in subs.values() if s["role"] == "related")
        nnoise = sum(1 for s in subs.values() if s["role"] == "noise")
        rel_rows = sum(s["n_all"] for s in subs.values() if s["role"] != "core")
        L.append("| %s | _(이웃·후속 %d종 · 섞이면 안 되는 것 %d종 — 합 %s행 · 상세는 `atlas/out_%s.json`)_ | | | | | | | |" % (SHORT[g], nrel, nnoise, c(rel_rows), g))
    return L


def t_rest():
    subs = D["groups"]["g99_rest"]["subtypes"]
    L = ["| 가족 | 종류 | 행 | 원공시 | 깨끗한 원공시 | 회사 | 2026 비중 |", "|---|---|---:|---:|---:|---:|---:|"]
    items = [(k, s) for k, s in subs.items() if s["role"] == "related"]
    items.sort(key=lambda x: -x[1]["n_all"])
    for k, s in items:
        L.append("| %s | %s | %s | %s | %s | %s | %s |" % (s["label"] or k, "·".join(sorted(s["by_ty"])), c(s["n_all"]), c(s["n_orig"]),
                                                       c(s["n_clean"]), c(s["corps_clean"]), pct(s["share_2026"])))
    L.append("| **합(가족 %d개)** | | **%s** | | | | |" % (len(items), c(sum(s["n_all"] for _, s in items))))
    return L


TABLES = {"coverage": t_coverage, "summary": t_summary, "yearly": t_yearly, "cooccur": t_cooccur, "core_subtypes": t_core_subtypes, "rest": t_rest}


def main():
    extra = [a for a in sys.argv[1:] if a != "--print"]
    if extra:        # 모르는 인자(--help 등)로는 아무것도 고치지 않는다
        print(__doc__)
        return 2
    if "--print" in sys.argv or not os.path.exists(MD):
        for name, fn in TABLES.items():
            print("\n### %s" % name)
            print("\n".join(fn()))
        return 0
    s = open(MD, encoding="utf-8").read()
    n = 0
    for name, fn in TABLES.items():
        pat = re.compile(r"(<!-- AUTO:%s -->\n).*?(<!-- /AUTO -->)" % name, re.S)
        if pat.search(s):
            s = pat.sub(lambda m: m.group(1) + "\n".join(fn()) + "\n" + m.group(2), s)
            n += 1
    open(MD, "w", encoding="utf-8", newline="\n").write(s)
    print("표 %d개를 EVENT_ATLAS.md 에 끼워 넣었다" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
