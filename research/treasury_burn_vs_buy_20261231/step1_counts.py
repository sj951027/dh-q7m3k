# -*- coding: utf-8 -*-
"""step1_counts.py — '사기만 한 결정' 과 '소각까지 간 결정' 을 가를 수 있는지 세기 (2026-12-31)

여는 것(읽기 전용): research/kr_events_20261227 의 atlas_cache.db(제목 색인 사본) · pilot_retire.db · pilot_trust.db · raw/*/tsstkAqDecsn*.json
안 여는 것: 시세 DB 전부 · 바깥 호출 0건. 수익률·주가 없음.
돌리는 법: python -X utf8 research/treasury_burn_vs_buy_20261231/step1_counts.py   → out/step1.json · 화면
"""
import bisect, datetime as dt, glob, json, re, sqlite3, statistics
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent; KR = HERE.parent / "kr_events_20261227"; OUT = HERE / "out"; OUT.mkdir(exist_ok=True)
K41_0 = "20230626"; BINS = (30, 90, 180, 365)


def ro(n):
    c = sqlite3.connect(f"file:{(KR / n).as_posix()}?mode=ro", uri=True); c.execute("PRAGMA query_only=ON"); return c


D = lambda s: dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))
gap = lambda a, b: (D(b) - D(a)).days


def load():
    A = ro("atlas_cache.db")
    q = "select rno,cc,name,max(dt,substr(rno,1,8)),mkt from t join body using(bid) where body.ty=? and body.body {} and hk in('orig','attach_add') and sub=0 and mkt in('Y','K') order by 4,1"
    buy = A.execute(q.format("='자기주식취득결정'"), ("B",)).fetchall()
    # 소각 결정 전부(깨끗한 것 + 우선주·상환주 등 뺀 것까지) — '소각이 붙었나' 는 넓게 본다
    can_all = A.execute("select rno,cc,dt from t join body using(bid) where body.ty='I' and body.body like '%주식소각결정%' and hk in('orig','attach_add') and sub=0").fetchall()
    last = A.execute("select max(dt) from t").fetchone()[0]
    R = ro("pilot_retire.db")
    ev = R.execute("select root_rcept_no,subject_corp_code,replace(event_dt,'-','') from event where rule_ver='retire_r1' and excl_reason=''").fetchall()
    f = defaultdict(dict)
    for r, k, n, t in R.execute("select rcept_no,field,val_num,val_text from filing_fact where src='doc' and field in('source','acq_mth','pct_ostk')"): f[r][k] = n if k == "pct_ostk" else t
    T = ro("pilot_trust.db").execute("select root_rcept_no,subject_corp_code,replace(event_dt,'-','') from event where excl_reason=''").fetchall()
    return buy, can_all, last, ev, f, T


def link(days, cdays, last):
    """산 날 d 뒤에 같은 회사의 소각 결정이 언제 나왔나. '같은 날' / N일 안 / 365일 뒤 / 없음(365일 다 지켜봄) / 없음(아직 365일 안 지남)."""
    out = Counter()
    for cc, d in days:
        L = cdays.get(cc, []); k = bisect.bisect_left(L, d)
        if k < len(L) and L[k] == d: out["같은 날"] += 1; continue
        g = gap(d, L[k]) if k < len(L) else None
        if g is not None and g <= 365: out[next(f"뒤 {a + 1}~{b}일" for a, b in zip((0,) + BINS, BINS) if g <= b)] += 1
        elif gap(d, last) < 365: out["없음 — 아직 365일 안 지남"] += 1
        else: out["365일 뒤에 있음" if g is not None else "끝까지 없음"] += 1
    return dict(out)


def main():
    buy, can_all, last, ev, f, T = load(); res = {}
    cdays = defaultdict(set); [cdays[cc].add(d) for _, cc, d in can_all]; cdays = {k: sorted(v) for k, v in cdays.items()}
    bd = sorted({(cc, d) for _, cc, _, d, _ in buy}, key=lambda x: x[1]); td = sorted({(cc, d) for _, cc, d in T}, key=lambda x: x[1])
    res["색인 끝 날짜"] = last
    res["직접 취득 원공시(유·코)"] = len(buy); res["직접 취득 (회사,날)"] = len(bd); res["신탁 체결 (회사,날)"] = len(td); res["소각 결정 원공시(넓게)"] = len(can_all); res["깨끗한 소각 사건"] = len(ev)
    win = lambda L, a, b: [x for x in L if a <= x[1] <= b]
    W = {"전체": ("0", "9"), "2016-01~2023-06-25": ("20160101", "20230625"), "2023-06-26~2025-12": (K41_0, "20251231"), "2026": ("20260101", "9")}
    res["직접 취득 → 소각"] = {k: dict(n=len(win(bd, *w)), **link(win(bd, *w), cdays, last)) for k, w in W.items()}
    res["신탁 체결 → 소각"] = {k: dict(n=len(win(td, *w)), **link(win(td, *w), cdays, last)) for k, w in W.items()}
    res["직접 취득 연도별 [사건, 같은 날 소각]"] = {y: [sum(d[:4] == y for _, d in bd), sum(d[:4] == y and d in cdays.get(cc, []) for cc, d in bd)] for y in map(str, range(2016, 2027))}

    # 거꾸로: 깨끗한 소각 사건에서 앞 365일의 '사는 결정'(직접+신탁)이 몇 개인가 → 어느 매입분을 없앤 것인지 하나로 정해지나
    bb = defaultdict(list); [bb[cc].append((d, "직접")) for cc, d in bd]; [bb[cc].append((d, "신탁")) for cc, d in td]
    back = defaultdict(Counter)
    for r, cc, d in ev:
        near = [k for x, k in bb.get(cc, []) if 0 <= gap(x, d) <= 365]; same = [k for x, k in bb.get(cc, []) if x == d]
        lab = "같은 날 결정 있음" if same else ("앞 365일 결정 0개" if not near else "앞 365일 결정 1개" if len(near) == 1 else "앞 365일 결정 2개 이상")
        back[f[r].get("source", "?")][lab] += 1; back["합"][lab] += 1
    res["소각 사건 ← 앞의 사는 결정(원문 취득 갈래별)"] = {k: dict(v) for k, v in back.items()}

    # 목적 칸이 있는 소수 표본으로 대조: '같은 날 소각 공시' 가 '소각하려고 산다' 를 얼마나 맞히나
    idx = {r: (cc, d) for r, cc, _, d, _ in buy}; pp = {}
    for p in glob.glob(str(KR / "raw/*/tsstkAqDecsn*.json")):
        for x in (json.load(open(p, encoding="utf-8")).get("list") or []): pp[x["rcept_no"]] = x
    tab = Counter(); eg = []
    for r, x in pp.items():
        if r not in idx: tab["색인 원공시와 안 이어짐(정정본 번호 등)"] += 1; continue
        cc, d = idx[r]; a = "목적에 소각" if re.search("소각|소멸", x.get("aq_pp") or "") else "목적에 소각 없음"; b = "같은 날 소각 공시" if d in cdays.get(cc, []) else "같은 날 소각 공시 없음"
        tab[f"{a} · {b}"] += 1
        if (a == "목적에 소각") != (b == "같은 날 소각 공시"): eg.append([r, x["corp_name"], (x.get("aq_pp") or "")[:60], b])
    res["목적 칸 대조(치우친 표본 — 회사 " + str(len({x['corp_code'] for x in pp.values()})) + "곳)"] = dict(tab); res["어긋난 예"] = eg[:12]

    # 규모: 소각 주식 수 ÷ 발행 주식 수(= 시총 대비 크기와 같은 뜻) — 분포만
    bs = set(bd); ts = set(td)
    def dist(v): v = sorted(v); return dict(n=len(v), 하위25=round(v[len(v) // 4], 2), 중앙=round(statistics.median(v), 2), 상위25=round(v[3 * len(v) // 4], 2)) if v else dict(n=0)
    res["소각 비율 % (발행 주식 수 대비)"] = {"직접 취득과 같은 날": dist([f[r]["pct_ostk"] for r, c, d in ev if (c, d) in bs and "pct_ostk" in f[r]]), "신탁 체결과 같은 날": dist([f[r]["pct_ostk"] for r, c, d in ev if (c, d) in ts and "pct_ostk" in f[r]]),
                                        "사는 결정과 다른 날": dist([f[r]["pct_ostk"] for r, c, d in ev if (c, d) not in bs | ts and "pct_ostk" in f[r]])}
    body = [(r, c, d) for r, c, d in ev if d <= "20251231"]
    res["얼린 소각 사전등록(2016~2025 본체)과 겹침"] = {"본체 사건": len(body), "직접 취득과 같은 날": sum((c, d) in bs for _, c, d in body), "신탁 체결과 같은 날": sum((c, d) in ts for _, c, d in body)}
    # 측정하려는 '매입만' 표본: 접수일에 아는 것만으로 정의(같은 날 소각 공시 없음)
    main_ = [(c, d) for c, d in bd if d < K41_0 and d not in cdays.get(c, [])]
    nxt = [next((gap(d, x) for x in cdays.get(c, []) if x > d), 9999) for c, d in main_]
    res["매입만(2016-01~2023-06-25 · 같은 날 소각 공시 없음)"] = {"사건": len(main_), "회사": len({c for c, _ in main_}), "사건일": len({d for _, d in main_}), "뒤 180일(약 120거래일) 안에 소각 결정": sum(g <= 180 for g in nxt), "뒤 365일 안": sum(g <= 365 for g in nxt)}
    json.dump(res, open(OUT / "step1.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1); print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
