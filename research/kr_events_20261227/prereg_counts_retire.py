# -*- coding: utf-8 -*-
"""prereg_counts_retire.py — 자기주식 소각 결정 사전등록 초안(PREREG_buyback_cancel_20261228.md)에 적은 건수를 다시 세는 스크립트 (2026-12-28)

무엇을 하나: 로컬 DB 두 개(pilot_retire.db · kr_events_pilot.db)와 out_pilot_retire.json 을 **읽기 전용**으로 열어
            사건 수·연도별·창별·규모(소각 주식 수 ÷ 발행주식총수) 분포·같은 날 다른 공시 동반·되풀이·정정 붙은 수를 센다.
무엇을 안 하나: **수익률·주가 없음.** 시세 DB(history.db · ohlcv*.db · ../dh-q7m3k-data/)를 열지 않는다. 네트워크·DART 호출 0건.
               kr_dart.py 를 import 하지 않는다. 어떤 파일도 쓰지 않는다(결과는 화면에만).
거래일 달력: 시세 DB 를 못 여니 색인의 **거래소공시(I) 접수 날짜**로 대리 달력을 만든다(평일 가운데 I 공시가 MIN_I 건 이상인 날).
            이것은 어림이다 — 본 계산에서는 시세 DB 의 달력으로 다시 센다.
돌리는 법: python -X utf8 prereg_counts_retire.py
"""
import datetime as dt
import json
import sqlite3
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
RULE = "retire_r1"
MAIN = ("2016-01-01", "2025-12-31")          # 본체(확인용) 창
LAW = "2026-03-06"                            # 개정 상법 시행일(원문 인용 — 급증의 원인이라는 것은 추정)
K41_WIN = ("2023-06-26", "2026-11-10")        # K41 이 수익을 본 창(EVENT_AFTER_20261110 §0)
PRICE_END = "2026-09-11"                      # 시세를 쓰는 끝(D102 — 이 축에 쓸지는 결정 필요)
FLOOR = 0.1                                   # 단수주 바닥(%) — 제안값
K41_KW = ["자기주식취득결정", "자기주식취득신탁계약체결결정", "자기주식처분결정", "자기주식취득신탁계약해지결정",
          "감자결정", "유상증자결정", "전환사채권발행결정", "무상증자결정"]
FIN_KW = ['금융', '은행', '증권', '보험', '캐피탈', '캐피털', '카드', '손해보험', '생명', '화재', '저축', '여신', '신탁', '리츠', 'REIT',
          '부동산투자', '스팩', 'SPAC']       # research/lib/tenyr.py 의 FIN_KW 를 글자 그대로 옮김(import 하면 시세 DB 경로가 따라온다)
FIN_TICKERS = {'055550', '001450'}
MIN_I = 30                                    # 대리 달력: 그날 I 공시가 이 수 이상이면 거래일로 본다
GAP = 40                                      # 같은 회사 되풀이 간격(거래일) — 제안값


def ro(name):
    c = sqlite3.connect(f"file:{(HERE / name).as_posix()}?mode=ro", uri=True)
    c.execute("PRAGMA query_only=ON")
    return c


def q(vals, ps=(0, 10, 25, 50, 75, 90, 100)):
    v = sorted(vals)
    if not v:
        return {}
    out = {}
    for p in ps:
        k = (len(v) - 1) * p / 100
        lo, hi = int(k), min(int(k) + 1, len(v) - 1)
        out[p] = round(v[lo] + (v[hi] - v[lo]) * (k - lo), 3)
    return out


def show(title, obj):
    print(f"\n## {title}")
    if isinstance(obj, dict):
        for k, v in obj.items():
            print(f"  {k}: {v}")
    else:
        print(f"  {obj}")


def main():
    P = ro("pilot_retire.db")
    X = ro("kr_events_pilot.db")
    J = json.load(open(HERE / "out_pilot_retire.json", encoding="utf-8"))

    # ───── 1. 깔때기 — 색인(제목)에서 따로 세고 DB 의 사건 표와 맞춘다
    rows = X.execute("SELECT rcept_no, corp_code, corp_name, stock_code, corp_cls, report_nm, rcept_dt, rm FROM filing_index "
                     "WHERE pblntf_ty='I' AND replace(replace(report_nm,' ',''),'ㆍ','') LIKE '%주식소각결정%'").fetchall()
    def norm(s): return s.replace(" ", "").replace("ㆍ", "").replace("·", "")
    tit = Counter()
    for r in rows:
        t = norm(r[5]); sub = "자회사" in t or "종속회사" in t
        pre = t[1:t.index("]")] if t.startswith("[") else "orig"
        tit[("sub" if sub else "own", pre)] += 1
    own_orig = tit[("own", "orig")] + tit[("own", "첨부추가")]
    ev = P.execute("SELECT event_id, root_rcept_no, subject_corp_code, subject_stock_code, event_dt, entry_basis, excl_reason, dup_group "
                   "FROM event WHERE rule_ver=?", (RULE,)).fetchall()
    excl = Counter(e[6] or "(깨끗)" for e in ev)
    clean = [e for e in ev if e[6] == ""]
    show("1. 깔때기 [색인 제목 + pilot_retire.db event]", {
        "제목에 주식소각결정(I)": len(rows), "제목 갈래(자회사 여부·머리표)": dict(tit),
        "본인 회사 원공시(맨제목+첨부추가)": own_orig, "event 행": len(ev), "뺀 이유별": dict(excl),
        "깨끗한 사건": len(clean), "회사 수": len({e[2] for e in clean}), "사건일 수": len({e[4] for e in clean}),
        "진입 기준": dict(Counter(e[5] for e in clean)),
        "json 과 같은가(clean·회사·사건일)": (J["funnel"]["clean"], J["scope"]["clean_corps"], J["scope"]["clean_event_days"]),
        "접수번호 앞 8자리 = 사건일": sum(1 for e in clean if e[1][:8] == e[4].replace("-", "")),
    })

    # ───── 2. 사건마다 붙는 값(전부 뿌리 원공시 원문 값 src='doc')
    fact = defaultdict(dict)
    for rn, f, vn, vt, src in P.execute("SELECT rcept_no, field, val_num, val_text, src FROM filing_fact WHERE parser_ver='retire_p1'"):
        assert src == "doc"
        fact[rn][f] = vn if vn is not None else vt
    fil = {r[0]: r for r in P.execute("SELECT rcept_no, corp_name_seen, corp_cls_seen, rm_seen, stock_code_seen FROM filing")}
    mkt = {r[0]: r[1] for r in P.execute("SELECT rcept_no, mkt_then FROM filing_class WHERE rule_ver=?", (RULE,))}
    amended = {r[0] for r in P.execute("SELECT to_rcept_no FROM filing_link WHERE link_kind='amends' AND to_rcept_no<>''")}

    # 같은 날 B 원공시(K41 8종) — 색인에서 따로 센다
    bidx = defaultdict(list)
    for cc, d, nm in X.execute("SELECT corp_code, rcept_dt, report_nm FROM filing_index WHERE pblntf_ty='B'"):
        t = norm(nm)
        if not t.startswith("["):
            bidx[(cc, d)].append(t)

    # 같은 날 같은 회사의 다른 공시(B·I 전부 · 정정 아닌 것) — 실적·배당·밸류업이 같이 나왔나(사건일에 알 수 있는 정보)
    OTHER_KW = {"실적": ("잠정)실적", "손익구조"), "배당": ("배당결정",), "밸류업": ("기업가치제고",)}
    oidx = defaultdict(list)
    for cc, d, nm in X.execute("SELECT corp_code, rcept_dt, report_nm FROM filing_index WHERE pblntf_ty IN ('B','I')"):
        t = norm(nm)
        if not t.startswith("[") and "주식소각결정" not in t:
            oidx[(cc, d)].append(t)

    E = []
    for e in clean:
        rn, cc, code, d = e[1], e[2], e[3], e[4]
        f = fact[rn]; name = fil[rn][1]
        ks = sorted({k for k in K41_KW for b in bidx.get((cc, d.replace("-", "")), []) if k in b})
        oth = oidx.get((cc, d.replace("-", "")), [])
        ok_ = sorted({g for g, kws in OTHER_KW.items() for b in oth if any(k in b for k in kws)})
        fin = (code in FIN_TICKERS) or any((k in name.upper()) if k in ("SPAC", "REIT") else (k in name) for k in FIN_KW)
        E.append(dict(rn=rn, cc=cc, code=code, d=d, y=d[:4], pct=f.get("pct_ostk"), src=f.get("source"), mth=f.get("acq_mth"),
                      n_estk=f.get("n_estk"), board=f.get("board_dt"), k41=ks, mkt=mkt[rn], cls_now=fil[rn][2], name=name,
                      fin=fin, amended=rn in amended, rm_jeong="정" in (fil[rn][3] or ""), oth=ok_, n_oth=len(oth)))
    E.sort(key=lambda x: (x["d"], x["rn"]))
    years = [str(y) for y in range(2016, 2027)]
    inwin = lambda x, w: w[0] <= x["d"] <= w[1]
    M = [x for x in E if inwin(x, MAIN)]                                   # 본체 2016~2025
    Y26a = [x for x in E if "2026-01-01" <= x["d"] < LAW]; Y26b = [x for x in E if x["d"] >= LAW]

    show("2. 연도별·창별 [event + filing_fact]", {
        "연도별 깨끗한 사건": {y: sum(1 for x in E if x["y"] == y) for y in years},
        "본체 2016~2025": len(M), "2016~2022": sum(1 for x in M if x["y"] <= "2022"), "2023~2025": sum(1 for x in M if x["y"] >= "2023"),
        "2026 전체": len(Y26a) + len(Y26b), "2026-01-01~03-05": len(Y26a), "2026-03-06~": len(Y26b),
        "2026-03-06 앞 전체": sum(1 for x in E if x["d"] < LAW),
        "그때 시장(전체)": dict(Counter(x["mkt"] for x in E)), "그때 시장(본체)": dict(Counter(x["mkt"] for x in M)),
        "지금 상장 아님 E(전체 / 본체)": (sum(1 for x in E if x["cls_now"] == "E"), sum(1 for x in M if x["cls_now"] == "E")),
        "마지막 사건일": E[-1]["d"],
        "K41 창(2023-06-26~2026-11-10) 안 전체": sum(1 for x in E if inwin(x, K41_WIN)),
        "본체 중 K41 창 안 / 밖": (sum(1 for x in M if inwin(x, K41_WIN)), sum(1 for x in M if not inwin(x, K41_WIN))),
    })
    mon = Counter(x["d"][:7] for x in E if x["y"] in ("2024", "2025", "2026"))
    show("2-b. 달별(2024~2026) — 2026 경계를 어디에 둘지 볼 재료", {y: [mon.get(f"{y}-{m:02d}", 0) for m in range(1, 13)] for y in ("2024", "2025", "2026")})
    show("2-c. 1/1~3/5 건수(해마다)", {y: sum(1 for x in E if x["y"] == y and x["d"][5:] <= "03-05") for y in years})

    # ───── 3. 규모(소각 보통주 ÷ 발행 보통주 · 원공시 원문 값)
    def band(p):
        for hi, nm in ((0.1, "<0.1"), (0.5, "0.1~0.5"), (1, "0.5~1"), (2, "1~2"), (5, "2~5")):
            if p < hi:
                return nm
        return "≥5"
    order = ["<0.1", "0.1~0.5", "0.5~1", "1~2", "2~5", "≥5"]
    def bands(L): c = Counter(band(x["pct"]) for x in L); return {k: c.get(k, 0) for k in order}
    show("3. 규모 pct_ostk(%) [filing_fact · src=doc · 뿌리 번호]", {
        "값 있음(전체)": sum(1 for x in E if x["pct"] is not None), "분위(전체)": q([x["pct"] for x in E]),
        "분위(본체)": q([x["pct"] for x in M]), "분위(2026-03-06~)": q([x["pct"] for x in Y26b]),
        "칸(전체)": bands(E), "칸(본체)": bands(M), "칸(2016~2022)": bands([x for x in M if x["y"] <= "2022"]),
        "칸(2023~2025)": bands([x for x in M if x["y"] >= "2023"]), "칸(2026-01-01~03-05)": bands(Y26a), "칸(2026-03-06~)": bands(Y26b),
        "1% 이상(전체 / 본체)": (sum(1 for x in E if x["pct"] >= 1), sum(1 for x in M if x["pct"] >= 1)),
        "0.1% 미만(전체 / 본체 / 3-6 뒤)": (sum(1 for x in E if x["pct"] < FLOOR), sum(1 for x in M if x["pct"] < FLOOR), sum(1 for x in Y26b if x["pct"] < FLOOR)),
        "본체 0.1% 미만 목록": [(x["d"], x["name"], round(x["pct"], 4)) for x in M if x["pct"] < FLOOR],
        "우선주도 같이 소각(전체 / 본체)": (sum(1 for x in E if x["n_estk"]), sum(1 for x in M if x["n_estk"])),
        "본체 3분위 경계(33.3·66.7 백분위)": q([x["pct"] for x in M], ps=(33.333, 66.667)),
    })

    # ───── 4. 같은 날 K41 8종 동반
    def kk(L):
        c = Counter(k for x in L for k in x["k41"])
        return {"하나라도": sum(1 for x in L if x["k41"]), "없음": sum(1 for x in L if not x["k41"]), **{k: c.get(k, 0) for k in K41_KW}}
    combo = Counter(" + ".join(x["k41"]) or "(없음)" for x in M)
    show("4. 같은 날 K41 8종(B 원공시) 동반 [색인 B × event]", {
        "전체": kk(E), "본체": kk(M), "2016~2022": kk([x for x in M if x["y"] <= "2022"]), "2023~2025": kk([x for x in M if x["y"] >= "2023"]),
        "2026": kk(Y26a + Y26b), "K41 창 안(전체)": kk([x for x in E if inwin(x, K41_WIN)]),
        "본체 ∧ K41 창 안": kk([x for x in M if inwin(x, K41_WIN)]),
        "본체 조합(많은 순)": dict(combo.most_common(12)),
        "json 과 같은가(any·none)": (J["k41_same_day"]["clean_any"], J["k41_same_day"]["clean_none"]),
    })
    grp = lambda x: ("취득·신탁체결" if any(k in ("자기주식취득결정", "자기주식취득신탁계약체결결정") for k in x["k41"]) else
                     "그 밖 6종만" if x["k41"] else "단독")
    show("4-b. 묶음 × 취득 갈래(본체)", {g: dict(Counter(x["src"] for x in M if grp(x) == g)) | {"계": sum(1 for x in M if grp(x) == g)}
                                        for g in ("단독", "취득·신탁체결", "그 밖 6종만")})
    show("4-c. 묶음 × 연도(본체)", {g: [sum(1 for x in M if grp(x) == g and x["y"] == y) for y in years[:-1]] for g in ("단독", "취득·신탁체결", "그 밖 6종만")})

    # ───── 5. 취득 갈래·취득방법
    show("5. 가진 것 / 새로 삼 [filing_fact source·acq_mth]", {
        "전체": dict(Counter(x["src"] for x in E)), "본체": dict(Counter(x["src"] for x in M)),
        "2026": dict(Counter(x["src"] for x in Y26a + Y26b)),
        "취득방법 칸(전체 — 낱말 묶음)": dict(Counter(("기취득" if ("기취득" in (x["mth"] or "") or "보유" in (x["mth"] or "")) else
                                                    "장내매수" if "장내" in (x["mth"] or "") else "공개매수" if "공개매수" in (x["mth"] or "") else "그 밖")
                                                   for x in E)),
        "연도별 새로 삼(본체)": {y: sum(1 for x in M if x["y"] == y and x["src"] == "new_buy") for y in years[:-1]},
    })

    # ───── 6. 사건일에는 모르는 표시(조건 금지 — 건수만)
    show("6. 조건으로 쓰면 안 되는 표시의 건수", {
        "뒤에 정정 붙음(전체 / 본체)": (sum(1 for x in E if x["amended"]), sum(1 for x in M if x["amended"])),
        "rm 에 '정'(전체 / 본체)": (sum(1 for x in E if x["rm_jeong"]), sum(1 for x in M if x["rm_jeong"])),
        "이사회결의일 ≠ 접수일(전체 / 본체)": (sum(1 for x in E if x["board"] and x["board"] != x["d"]), sum(1 for x in M if x["board"] and x["board"] != x["d"])),
    })

    # ───── 7. 금융·코드(tenyr 정리 유니버스에 걸리는 수 — 이름·코드는 '지금' 값)
    show("7. tenyr 정리 유니버스 낱말에 걸리는 사건(이름은 지금 값 — 어림)", {
        "금융 낱말·코드(전체 / 본체 / 본체 단독)": (sum(1 for x in E if x["fin"]), sum(1 for x in M if x["fin"]), sum(1 for x in M if x["fin"] and not x["k41"])),
        "본체 금융 회사별(많은 순)": dict(Counter(x["name"] for x in M if x["fin"]).most_common(15)),
        "코드 끝이 0 아님(전체 / 본체)": (sum(1 for x in E if not x["code"].endswith("0")), sum(1 for x in M if not x["code"].endswith("0"))),
        "코드 빈 것": sum(1 for x in E if not x["code"]),
    })

    # ───── 8. 대리 거래일 달력(I 공시 날짜) → 되풀이·2026 에서 잴 수 있는 수
    cnt = dict(X.execute("SELECT rcept_dt, count(*) FROM filing_index WHERE pblntf_ty='I' GROUP BY 1"))
    wd = lambda s: dt.date(int(s[:4]), int(s[4:6]), int(s[6:])).weekday()
    cal = sorted(d for d, n in cnt.items() if wd(d) < 5 and n >= MIN_I)
    low = sorted((d, n) for d, n in cnt.items() if wd(d) < 5 and n < MIN_I)
    pos = {d: i for i, d in enumerate(cal)}
    import bisect
    def t_of(d):                                    # 사건일 t = 접수일이 거래일이면 그날, 아니면 다음 첫 거래일(on_or_next)
        i = bisect.bisect_left(cal, d.replace("-", ""))
        return i if i < len(cal) else None
    end_i = pos[PRICE_END.replace("-", "")]
    per_year = Counter(d[:4] for d in cal)
    show("8. 대리 달력(어림 — 시세 DB 안 엶)", {
        "거래일로 본 날 수": len(cal), "처음·끝": (cal[0], cal[-1]), "해마다": dict(sorted(per_year.items())),
        f"평일인데 I 공시 {MIN_I}건 미만이라 뺀 날 수": len(low), "그 가운데 건수 큰 순 5": sorted(low, key=lambda z: -z[1])[:5],
        "주말인데 I 공시 있는 날 수": sum(1 for d in cnt if wd(d) >= 5),
        "시세 끝(2026-09-11)이 달력에 있나": PRICE_END.replace("-", "") in pos,
    })
    for x in E:
        x["t"] = t_of(x["d"])
    def spaced(L, gap):                              # research/lib/event_day.spaced 와 같은 규칙: i > last + 1 + gap 이어야 새 사건
        keep = []; last = {}
        for x in sorted(L, key=lambda z: (z["t"], z["rn"])):
            if x["cc"] not in last or x["t"] > last[x["cc"]] + 1 + gap:
                keep.append(x); last[x["cc"]] = x["t"]
        return keep
    solo = [x for x in M if not x["k41"]]
    solo_f = [x for x in solo if x["pct"] >= FLOOR]
    # 간격은 공시만으로 정한다: 그 회사의 깨끗한 소각 사건 전체(동반·규모 무관 · 2016~2026)를 날짜순으로 놓고 남길 자리를 정한 뒤 표본 조건을 건다
    keep = {g: {x["rn"] for x in spaced(E, g)} for g in (GAP, 60, 120, 10**6)}
    main_s = [x for x in solo_f if x["rn"] in keep[GAP]]
    main_nf = [x for x in main_s if not x["fin"]]
    def yr(L): return {y: sum(1 for x in L if x["y"] == y) for y in years[:-1]}
    def days(L): return len({x["t"] for x in L})
    def months(L): return len({x["d"][:7] for x in L})
    show("9. 주 표본 깔때기(시세 결합 전 · 되풀이는 대리 달력)", {
        "본체 2016~2025": len(M),
        "− 같은 날 K41 8종 동반": len(M) - len(solo), "= 단독": len(solo),
        f"− 규모 {FLOOR}% 미만": len(solo) - len(solo_f), "= 단독·바닥 통과": len(solo_f),
        f"− 같은 회사 앞 사건 진입 뒤 {GAP}거래일 안": len(solo_f) - len(main_s), "= 주 표본(금융 포함)": len(main_s),
        "  그 가운데 금융 낱말": len(main_s) - len(main_nf), "= 주 표본(금융 뺌 — tenyr 유니버스 어림)": len(main_nf),
        "연도별(금융 포함)": yr(main_s), "연도별(금융 뺌)": yr(main_nf),
        "사건일 수·달 수(금융 포함)": (days(main_s), months(main_s)), "사건일 수·달 수(금융 뺌)": (days(main_nf), months(main_nf)),
        "회사 수(금융 포함 / 뺌)": (len({x["cc"] for x in main_s}), len({x["cc"] for x in main_nf})),
        "앞 2016~2022 / 뒤 2023~2025(금융 뺌)": (sum(1 for x in main_nf if x["y"] <= "2022"), sum(1 for x in main_nf if x["y"] >= "2023")),
        "K41 창 안 / 밖(금융 뺌)": (sum(1 for x in main_nf if inwin(x, K41_WIN)), sum(1 for x in main_nf if not inwin(x, K41_WIN))),
        "가진 것 / 새로 삼(금융 뺌)": dict(Counter(x["src"] for x in main_nf)),
        "그때 시장(금융 뺌)": dict(Counter(x["mkt"] for x in main_nf)),
        "규모 칸(금융 뺌)": bands(main_nf), "규모 분위(금융 뺌)": q([x["pct"] for x in main_nf]),
        "규모 3분위 경계(금융 뺌)": q([x["pct"] for x in main_nf], ps=(33.333, 66.667)),
        "1% 이상(금융 뺌)": sum(1 for x in main_nf if x["pct"] >= 1),
        "지금 상장 아님 E(금융 뺌)": sum(1 for x in main_nf if x["cls_now"] == "E"),
        "하루 사건 수 분포(금융 뺌)": dict(sorted(Counter(Counter(x["t"] for x in main_nf).values()).items())),
    })
    b3 = lambda L: {"<1": sum(1 for x in L if x["pct"] < 1), "1~3": sum(1 for x in L if 1 <= x["pct"] < 3), "≥3": sum(1 for x in L if x["pct"] >= 3)}
    def oc(L):
        c = Counter(g for x in L for g in x["oth"])
        return {"실적": c.get("실적", 0), "배당": c.get("배당", 0), "밸류업": c.get("밸류업", 0),
                "셋 중 하나라도": sum(1 for x in L if x["oth"]), "셋 다 없음": sum(1 for x in L if not x["oth"]),
                "같은 날 다른 B·I 원공시가 아예 없음": sum(1 for x in L if x["n_oth"] == 0)}
    show("9-a. 주 표본(금융 뺌)의 규모 세 칸 · 같은 날 실적·배당·밸류업 공시 [색인 B·I × event]", {
        "규모 세 칸(1%·3% 경계)": b3(main_nf), "세 칸 × 앞(2016~2022)": b3([x for x in main_nf if x["y"] <= "2022"]),
        "세 칸 × 뒤(2023~2025)": b3([x for x in main_nf if x["y"] >= "2023"]),
        "같은 날 다른 공시(주 표본)": oc(main_nf), "같은 날 다른 공시(본체 전체 774)": oc(M),
        "주 표본 달별 사건 수(1~12월 합)": [sum(1 for x in main_nf if int(x["d"][5:7]) == m) for m in range(1, 13)],
        "사건 20건 이상인 해(금융 뺌)": [y for y in years[:-1] if sum(1 for x in main_nf if x["y"] == y) >= 20],
        "2016~2024 만(2025 뺌)": sum(1 for x in main_nf if x["y"] <= "2024"),
    })
    # 감도용 건수: 간격 규칙만 다르게 · 동반 포함
    all_f = [x for x in M if x["pct"] >= FLOOR]
    show("9-b. 병기 표본의 건수(금융 뺌 · 대리 달력)", {
        "간격 규칙 없이(단독·바닥)": sum(1 for x in solo_f if not x["fin"]),
        "간격 60 / 120": (sum(1 for x in solo_f if x["rn"] in keep[60] and not x["fin"]), sum(1 for x in solo_f if x["rn"] in keep[120] and not x["fin"])),
        "동반 포함 전체(바닥·간격 40)": sum(1 for x in all_f if x["rn"] in keep[GAP] and not x["fin"]),
        "동반만 — 취득·신탁체결(바닥·간격 40)": sum(1 for x in all_f if grp(x) == "취득·신탁체결" and x["rn"] in keep[GAP] and not x["fin"]),
        "동반만 — 그 밖 6종만(바닥·간격 40)": sum(1 for x in all_f if grp(x) == "그 밖 6종만" and x["rn"] in keep[GAP] and not x["fin"]),
        "회사의 첫 소각 공시만(단독·바닥)": sum(1 for x in solo_f if x["rn"] in keep[10**6] and not x["fin"]),
        "단독·바닥·간격 40 ∧ 1% 이상": sum(1 for x in main_nf if x["pct"] >= 1),
        "단독·바닥·간격 40 ∧ 가진 것": sum(1 for x in main_nf if x["src"] == "held"),
    })

    # ───── 10. 따로 떼는 창(2026) — 시세 끝까지 잴 수 있는 수(접수일 기준 · 대리 달력)
    def measurable(L, h):                            # 진입 t+1 · 끝 t+1+h 가 시세 끝 안
        return sum(1 for x in L if x["t"] is not None and x["t"] + 1 + h <= end_i)
    def last_ok(h):
        i = end_i - 1 - h
        return cal[i] if i >= 0 else None
    Y26 = Y26a + Y26b
    solo26 = [x for x in Y26 if not x["k41"] and x["pct"] >= FLOOR]
    show("10. 2026 창 — 시세를 2026-09-11 까지만 쓸 때 잴 수 있는 사건(어림)", {
        "2026 깨끗한 사건": len(Y26), "그 가운데 단독·바닥 통과": len(solo26),
        "보유 h 별 마지막 사건일(대리 달력)": {h: last_ok(h) for h in (5, 20, 40, 60)},
        "전체 — h=5/20/40/60": [measurable(Y26, h) for h in (5, 20, 40, 60)],
        "1/1~3/5 — h=5/20/40/60": [measurable(Y26a, h) for h in (5, 20, 40, 60)],
        "3/6~ — h=5/20/40/60": [measurable(Y26b, h) for h in (5, 20, 40, 60)],
        "단독·바닥 — 1/1~3/5 · 3/6~ (h=40)": (measurable([x for x in solo26 if x["d"] < LAW], 40), measurable([x for x in solo26 if x["d"] >= LAW], 40)),
        "단독·바닥·간격 40 — 2026 전체 (h=40)": measurable([x for x in solo26 if x["rn"] in keep[GAP]], 40),
        "2026-09-11 뒤 접수(수익을 아예 못 잼)": sum(1 for x in Y26 if x["d"] > PRICE_END),
        "본체에서 h=60 을 못 재는 사건": len(M) - measurable(M, 60),
    })

    # ───── 11. 같은 날 두 건(8쌍) · 되풀이
    dups = J["same_day_dups"]
    show("11. 같은 날 두 건 · 되풀이 [event dup · json]", {
        "같은 날 둘째 건(event excl same_day_dup)": excl.get("same_day_dup", 0),
        "쌍별(날짜 · 남긴 수량 · 뺀 수량 · 갈래)": [(d[1], d[3], d[5]) for d in dups],
        "본체 안 쌍 / 뺀 쪽이 더 큰 쌍": (sum(1 for d in dups if d[1] <= "20251231"), sum(1 for d in dups if d[3][1] > d[3][0])),
        "30일 안 재공시(json)": J["refile"]["clean_refile_30d"], "90일 안(json)": J["refile"]["clean_refile_90d"],
        "회사의 첫 공시(json)": J["refile"]["clean_first_of_corp"],
        "회사당 사건 수 분포(본체)": dict(sorted(Counter(Counter(x["cc"] for x in M).values()).items())),
    })
    P.close(); X.close()
    print("\n끝 — 수익률·주가 계산 없음 · 쓴 파일 없음 · 연 DB: pilot_retire.db · kr_events_pilot.db (둘 다 mode=ro)")


if __name__ == "__main__":
    main()
