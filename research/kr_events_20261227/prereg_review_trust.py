# -*- coding: utf-8 -*-
"""prereg_review_trust.py — 사전등록 초안(PREREG_trust_contract_20261228.md)의 숫자를 독립 검토자가 따로 다시 센다 (2026-12-28 · 호출 0)

초안 쪽 스크립트(prereg_counts_trust.py)를 import 하지 않고 따로 짰다. 두 길로 센다:
  (가) 제목 색인 kr_events_pilot.db(filing_index) 에서 제목 글자만으로 — 파일럿 DB 를 거치지 않는 길
  (나) pilot_trust.db(event · filing_class · filing_fact · filing_link · filing_doc) 에서
읽는 것: 이 폴더의 pilot_trust.db · kr_events_pilot.db (둘 다 mode=ro + query_only).
안 하는 것: 바깥 호출 0 · 시세 DB(history.db · ohlcv*.db · ../dh-q7m3k-data) 안 엶 · 수익률·주가 없음 · 파일 안 씀(화면 출력만).
           lib.tenyr 는 이름 규칙 함수(_is_universe)만 빌린다 — import 만으로는 시세 DB 가 열리지 않는다(Panel 을 만들 때만 열림).
쓰는 법: python -X utf8 prereg_review_trust.py
"""
import bisect
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB_PILOT = HERE / "pilot_trust.db"
DB_INDEX = HERE / "kr_events_pilot.db"
BODY = "주요사항보고서(자기주식취득신탁계약체결결정)"

CONFIRM_END = "2023-05-31"      # 초안 ㉮ 의 끝
K41_START, K41_END = "2023-06-26", "2026-11-10"
PRICE_END = "2026-09-11"
SPLIT = "2020-01-01"

CHK = []                        # (이름, 초안 값, 다시 센 값)


def ro(p):
    c = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
    c.execute("PRAGMA query_only=ON")
    return c


def dd(s):
    return date(int(s[:4]), int(s[5:7]), int(s[8:10]))


def note(name, draft, mine):
    CHK.append((name, draft, mine))


def main():
    cp = ro(DB_PILOT)
    ci = ro(DB_INDEX)

    # ───────────────── (가) 색인에서 제목만으로 ─────────────────
    print("== (가) 제목 색인에서 따로 세기")
    idx = ci.execute("SELECT rcept_no, corp_code, report_nm, rcept_dt, rm, corp_cls FROM filing_index "
                     "WHERE pblntf_ty='B' AND report_nm LIKE '%자기주식취득신탁계약체결결정%'").fetchall()
    kinds = Counter(); win_dep = Counter()
    fmt_dt = lambda s: s if "-" in s else f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    idx_orig = {}
    for rno, corp, nm, dt, rm, cls in idx:
        nm = (nm or "").strip(); dt = fmt_dt(dt)
        if not nm.endswith(BODY):
            kinds["기타 꼴"] += 1; continue
        pre = nm[: -len(BODY)].strip()
        k = "원공시" if pre == "" else pre.strip("[]")
        kinds[k] += 1
        if k == "원공시":
            idx_orig[rno] = dt
        elif dt <= CONFIRM_END:
            win_dep[k] += 1
    n_b = sum(kinds.values())
    print(f"  B 제목 줄 {n_b} · 종류별 {dict(kinds)}")
    print(f"  확인용 창(~{CONFIRM_END}) 딸린 줄: {dict(win_dep)}")
    note("B 제목 줄", 4989, n_b)
    note("원공시/연장결정/기재정정/첨부추가/첨부정정", (2682, 1902, 251, 90, 64),
         tuple(kinds.get(k, 0) for k in ("원공시", "연장결정", "기재정정", "첨부추가", "첨부정정")))
    note("확인용 창 기재정정·연장결정·첨부정정 줄", (185, 1605, 53),
         tuple(win_dep.get(k, 0) for k in ("기재정정", "연장결정", "첨부정정")))

    # ───────────────── (나) 파일럿 DB 의 사건 표 ─────────────────
    print("== (나) pilot_trust.db 사건 표")
    rows = cp.execute(
        "SELECT e.root_rcept_no, e.subject_corp_code, e.subject_stock_code, e.event_dt, e.entry_basis, e.excl_reason, "
        "       f.report_nm_seen, f.corp_name_seen, f.corp_cls_seen, f.rm_seen, f.rcept_dt, c.prefix_kind, c.mkt_then "
        "FROM event e JOIN filing f ON f.rcept_no=e.root_rcept_no AND f.corp_code=e.root_corp_code "
        "JOIN filing_class c ON c.rcept_no=f.rcept_no AND c.corp_code=f.corp_code AND c.rule_ver='trust_v1' "
        "WHERE e.rule_ver='trust_v1'").fetchall()
    keys = ["root", "corp", "stock", "dt", "entry", "excl", "title", "name", "cls", "rm", "rdt", "prefix", "mkt"]
    R = [dict(zip(keys, r)) for r in rows]
    strict = dict(cp.execute("SELECT root_rcept_no, excl_reason FROM event WHERE rule_ver='trust_v1_strict'").fetchall())
    assert all(r["dt"] == r["rdt"] for r in R), "사건일 ≠ 뿌리 접수일인 행이 있다"
    clean = [r for r in R if r["excl"] == ""]
    print(f"  뿌리 {len(R)} · 뺀 이유 {dict(Counter(r['excl'] for r in R))} · entry {dict(Counter(r['entry'] for r in R))} · 뿌리 제목 {dict(Counter(r['prefix'] for r in R))}")
    print(f"  깨끗한 {len(clean)} · 회사 {len({r['corp'] for r in clean})} · 사건일 {len({r['dt'] for r in clean})}")
    note("뿌리(= entry_basis assumed_next_day 행)", 2772, sum(r["entry"] == "assumed_next_day" for r in R))
    note("코넥스 / 같은 날 둘째부터", (15, 17), (sum(r["excl"] == "konex" for r in R), sum(r["excl"] == "same_day_dup" for r in R)))
    note("깨끗한 사건 · 회사 · 사건일", (2740, 964, 1457), (len(clean), len({r["corp"] for r in clean}), len({r["dt"] for r in clean})))
    # 색인의 원공시 집합과 사건 표의 'orig' 뿌리 집합이 같은가(두 길 대조)
    ev_orig = {r["root"] for r in R if r["prefix"] == "orig"}
    print(f"  색인 원공시 ∖ 사건 뿌리 {len(set(idx_orig) - ev_orig)} · 사건 뿌리(orig) ∖ 색인 원공시 {len(ev_orig - set(idx_orig))}")
    note("색인 원공시 집합 = 사건 표 orig 뿌리 집합(차이 건수)", 0, len(set(idx_orig) ^ ev_orig))

    # 창
    def win(d):
        return "가" if d <= CONFIRM_END else "나" if d < K41_START else "다" if d <= K41_END else "라"
    W = defaultdict(list)
    for r in clean:
        W[win(r["dt"])].append(r)
    C = W["가"]
    print("  창별: " + " · ".join(f"{k} {len(W[k])}({min(x['dt'] for x in W[k])}~{max(x['dt'] for x in W[k])})" for k in "가나다라"))
    note("㉮ 확인용 / ㉯ 완충 / ㉰ K41 창 / ㉱ 뒤", (1612, 8, 1059, 61), tuple(len(W[k]) for k in "가나다라"))
    note("확인용을 6-25 까지 넓히면", 1620, len(C) + len(W["나"]))
    note("확인용 첫 접수일", "2016-01-06", min(r["dt"] for r in C))
    note("확인용 회사 · 사건일 · 달", (699, 888, 89), (len({r["corp"] for r in C}), len({r["dt"] for r in C}), len({r["dt"][:7] for r in C})))
    mk = Counter(r["mkt"] for r in C)
    print(f"  확인용 그때 시장 {dict(mk)}")
    note("확인용 코스닥 / 코스피", (1109, 503), (mk.get("K", 0), mk.get("Y", 0)))
    note("㉰ 중 접수일 ≤ 2026-09-11 · 그 뒤", (1012, 47), (sum(r["dt"] <= PRICE_END for r in W["다"]), sum(r["dt"] > PRICE_END for r in W["다"])))

    # 연도별 세 줄
    yrs = [str(y) for y in range(2016, 2024)]
    docs = {r[0] for r in cp.execute("SELECT rcept_no FROM filing_doc WHERE status='000'")}
    by = Counter(r["dt"][:4] for r in C)
    by_s = Counter(r["dt"][:4] for r in C if strict.get(r["root"]) == "")
    by_nd = Counter(r["dt"][:4] for r in C if r["root"] not in docs)
    print("  연도별 깨끗한:", [by[y] for y in yrs], "· 엄격판:", [by_s[y] for y in yrs], "· 원문 없음:", [by_nd[y] for y in yrs])
    note("확인용 연도별 깨끗한", (149, 158, 233, 161, 318, 172, 323, 98), tuple(by[y] for y in yrs))
    note("확인용 연도별 엄격판", (146, 152, 221, 153, 309, 161, 309, 97), tuple(by_s[y] for y in yrs))
    note("확인용 연도별 원문 없음", (90, 97, 155, 97, 204, 128, 239, 73), tuple(by_nd[y] for y in yrs))
    note("확인용 엄격판 합 · 재계약 의심", (1548, 64), (sum(by_s.values()), sum(strict.get(r["root"]) == "renewal_suspect" for r in C)))
    note("원문 없는 깨끗한 사건: 확인용 · 전체", (1083, 2056), (sum(by_nd.values()), sum(r["root"] not in docs for r in clean)))
    note("확인용 중 제목이 지금 [첨부추가]", 89, sum(r["prefix"] == "첨부추가" for r in C))

    # 앞/뒤
    a = [r for r in C if r["dt"] < SPLIT]; b = [r for r in C if r["dt"] >= SPLIT]
    f3 = lambda S: (len(S), len({r["dt"] for r in S}), len({r["dt"][:7] for r in S}))
    note("앞(~2019) 건·일·달", (701, 449, 48), f3(a)); note("뒤(2020~) 건·일·달", (911, 439, 41), f3(b))

    # 모양
    ym = Counter(r["dt"][:7] for r in C); per_day = Counter(r["dt"] for r in C)
    top_day = max(per_day, key=per_day.get)
    print(f"  가장 몰린 달 {ym.most_common(4)} · 하루 최대 {per_day[top_day]}({top_day}) · 3월 전체 {sum(r['dt'][5:7] == '03' for r in C)}")
    note("2020-03 한 달", 194, ym["2020-03"]); note("하루 최대(날짜)", (23, "2020-03-20"), (per_day[top_day], top_day))
    note("달력 3월 전체", 341, sum(r["dt"][5:7] == "03" for r in C))
    hist = defaultdict(list)
    for r in clean:
        hist[r["corp"]].append(r["dt"])
    re90 = re180 = 0
    for r in C:
        prev = [p for p in hist[r["corp"]] if p < r["dt"]]
        if prev:
            g = (dd(r["dt"]) - dd(max(prev))).days
            re90 += g <= 90; re180 += g <= 180
    note("같은 회사 앞 사건이 90일 안 · 180일 안", (120, 260), (re90, re180))
    note("확인용 중 지금 상폐(E)", 98, sum(r["cls"] == "E" for r in C))
    note("확인용 접수번호 앞 8자리 ≠ 접수일", 18, sum(r["root"][:8] != r["dt"].replace("-", "") for r in C))
    late = sum(r["root"][:8] > r["dt"].replace("-", "") for r in C)
    print(f"  (그중 접수번호 날짜가 접수일보다 뒤 {late} · 앞 {sum(r['root'][:8] < r['dt'].replace('-', '') for r in C)})")

    # 이름 규칙(시세 DB 는 안 연다)
    sys.path.insert(0, str(HERE.parent))
    try:
        from lib import tenyr
        out_u = sum(1 for r in C if not tenyr._is_universe(r["stock"] or "", "KOSPI" if r["mkt"] == "Y" else "KOSDAQ", r["name"] or ""))
        note("이름·코드 규칙으로 빠질 것(어림)", 45, out_u)
        print(f"  코드 없음 {sum(not r['stock'] for r in C)} · 코드 끝 ≠ 0 {sum(bool(r['stock']) and not r['stock'].endswith('0') for r in C)}")
    except Exception as ex:
        print("  (lib.tenyr 를 못 불러 이름 규칙 어림은 건너뜀:", repr(ex), ")")

    # 금액
    print("== 금액(뿌리 접수번호 밑 값)")
    fact = defaultdict(dict)
    for rno, src, field, vnum, flag in cp.execute(
            "SELECT rcept_no, src, field, val_num, flag FROM filing_fact WHERE field IN ('ctr_prc','aq_wtn_div_ostk','aq_wtn_div_ostk_rt')"):
        fact[rno][(src, field)] = (vnum, flag)
    n_doc = n_api = n_none = n_diff = n_api_unflag = 0
    for r in R:
        f = fact.get(r["root"], {})
        dv = f.get(("doc", "ctr_prc")); av = f.get(("api_latest", "ctr_prc"))
        if dv is not None and dv[0] is not None:
            r["amt"], r["src"] = float(dv[0]), "doc"; n_doc += 1
            if av is not None and av[0] is not None and abs(float(av[0]) - float(dv[0])) > 0.5 and av[1] == "rcept_eq_orig":
                n_diff += 1
        elif av is not None and av[0] is not None:
            r["amt"], r["src"] = float(av[0]), "api"; n_api += 1; n_api_unflag += av[1] != "rcept_eq_orig"
        else:
            r["amt"], r["src"] = None, "none"; n_none += 1
        for fld in ("aq_wtn_div_ostk", "aq_wtn_div_ostk_rt"):
            x = f.get(("doc", fld)) or f.get(("api_latest", fld))
            r[fld] = float(x[0]) if x and x[0] is not None else None
    print(f"  원문 {n_doc} · API {n_api} · 없음 {n_none} · 둘 다 있는데 다름 {n_diff} · API 값인데 '번호=원공시' 표시 없음 {n_api_unflag}")
    note("금액 출처: 원문 / API / 없음 / 둘 다 있는데 다름", (694, 2078, 0, 0), (n_doc, n_api, n_none, n_diff))
    share = {y: round(100 * sum(1 for r in C if r["dt"][:4] == y and r["src"] == "doc") / by[y]) for y in yrs}
    print(f"  확인용 연도별 원문 값 몫(%): {share}")
    note("원문 값 몫 2016 · 2023(%)", (40, 26), (share["2016"], share["2023"]))
    grp = defaultdict(list)
    for r in R:
        if r["excl"] in ("", "same_day_dup"):
            grp[(r["corp"], r["dt"])].append(r)
    bund = {k: v for k, v in grp.items() if len(v) > 1}
    note("같은 날 묶음: 전체 · 확인용 창", (16, 14), (len(bund), sum(1 for (c, d) in bund if d <= CONFIRM_END)))
    for r in C:
        r["day_amt"] = sum(x["amt"] for x in grp[(r["corp"], r["dt"])])
    v = [r["day_amt"] for r in C]
    note("절대 금액 칸(그날 합계): 20억 이하 / 사이 / 50억 이상", (641, 345, 626), (sum(x <= 2e9 for x in v), sum(2e9 < x < 5e9 for x in v), sum(x >= 5e9 for x in v)))
    both = sum(1 for r in C if (r["aq_wtn_div_ostk"] or 0) > 0 and (r["aq_wtn_div_ostk_rt"] or 0) > 0)
    note("보유 자기주식 주수·비율 둘 다 > 0 · 아닌 것", (1153, 459), (both, len(C) - both))

    # [첨부정정] 못 이은 줄
    print("== 딸린 줄 연결(확인용 창)")
    dep = cp.execute(
        "SELECT f.rcept_no, f.corp_code, f.rcept_dt, c.prefix_kind, coalesce(l.to_rcept_no,'') FROM filing f "
        "JOIN filing_class c ON c.rcept_no=f.rcept_no AND c.corp_code=f.corp_code AND c.rule_ver='trust_v1' AND c.event_kind='trust_new' "
        "LEFT JOIN filing_link l ON l.from_rcept_no=f.rcept_no AND l.rule_ver='trust_v1' "
        "WHERE f.pblntf_ty='B' AND c.prefix_kind='첨부정정' AND f.rcept_dt<=?", (CONFIRM_END,)).fetchall()
    unl = [x for x in dep if x[4] == ""]
    note("확인용 창 [첨부정정] 줄 · 못 이은 줄", (53, 18), (len(dep), len(unl)))
    # 못 이은 줄이 '제목만 바뀐 원공시'일 수 있는가 — 같은 회사의 바로 앞 신탁 줄(B)이 며칠 전 무엇이었나로 본다
    lines_by_corp = defaultdict(list)
    for rno, corp, dt, pk in cp.execute(
            "SELECT f.rcept_no, f.corp_code, f.rcept_dt, c.prefix_kind FROM filing f JOIN filing_class c ON c.rcept_no=f.rcept_no "
            "AND c.corp_code=f.corp_code AND c.rule_ver='trust_v1' AND c.event_kind='trust_new' WHERE f.pblntf_ty='B'"):
        lines_by_corp[corp].append((dt, rno, pk))
    near = Counter(); cand = []
    for rno, corp, dt, _, _ in unl:
        prev = sorted(x for x in lines_by_corp[corp] if (x[0], x[1]) < (dt, rno))
        if prev and (dd(dt) - dd(prev[-1][0])).days <= 7:
            near[f"바로 앞 줄이 7일 안({prev[-1][2]})"] += 1
        else:
            near["7일 안에 앞 줄 없음"] += 1; cand.append((rno, dt, prev[-1][2] if prev else None, (dd(dt) - dd(prev[-1][0])).days if prev else None))
    print(f"  못 이은 [첨부정정] {len(unl)}줄: {dict(near)}")
    print(f"  7일 안에 앞 줄이 없는 것(제목만 바뀐 원공시·연장일 수 있는 후보) {len(cand)}줄 · 회사·날짜로 {len({(c_[1]) for c_ in cand})}묶음: {cand}")

    # ───────────────── 검토자가 새로 센 것 ─────────────────
    print("== 검토자가 새로 센 것")
    # 1) 그때 시장을 '뒤' 공시에서 빌린 뿌리(미래 참조 후보) — 색인에서 다시 붙여 본다
    corp_set = {r["corp"] for r in R}
    ex = defaultdict(list)
    for corp, dt, rm in ci.execute("SELECT corp_code, rcept_dt, rm FROM filing_index WHERE pblntf_ty='I' AND rm<>''"):
        if corp in corp_set and any(ch in rm for ch in "유코넥"):
            ex[corp].append(fmt_dt(dt))
    for k in ex:
        ex[k].sort()
    def borrowed_later(r, strict_before):
        L = ex.get(r["corp"], [])
        i = bisect.bisect_left(L, r["dt"]) if strict_before else bisect.bisect_right(L, r["dt"])
        return i == 0                      # 앞(또는 같은 날까지)에 시장이 적힌 거래소공시가 하나도 없다
    for lab, S in (("뿌리 전체", R), ("확인용 깨끗한", C), ("확인용 창 코넥스 제외분", [r for r in R if r["excl"] == "konex" and r["dt"] <= CONFIRM_END])):
        print(f"  [{lab} {len(S)}] 앞 공시가 없어 뒤에서 빌린 것: 같은 날 포함 기준 {sum(borrowed_later(r, False) for r in S)} · 엄격히 앞 기준 {sum(borrowed_later(r, True) for r in S)}")
    # 2) H2 경계를 '과거 사건만'으로 낼 때 준비 기간 때문에 빠지는 수(달력 365일 안 앞 사건 60건 미만)
    days = sorted(r["dt"] for r in C)
    def n_prior(d, back=365):
        lo = (dd(d) - timedelta(days=back)).isoformat()
        return bisect.bisect_left(days, d) - bisect.bisect_left(days, lo)
    short = [r for r in C if n_prior(r["dt"]) < 60]
    print(f"  앞 365일 안 확인용 사건이 60건 미만인 사건 {len(short)}(마지막 {max(r['dt'] for r in short) if short else '-'}) → H2 에 들어갈 수 있는 상한 {len(C) - len(short)}"
          f" · 그 안 앞/뒤 {sum(r['dt'] < SPLIT for r in C if r not in short)}/{sum(r['dt'] >= SPLIT for r in C if r not in short)}")
    # 3) 확인용 사건 중 뒤에 정정이 붙은 것(rm '정') — 조건으로 안 쓰는지 볼 때의 크기
    print(f"  확인용 중 rm 에 '정' {sum('정' in (r['rm'] or '') for r in C)} · 금액을 원문에서 읽은 것 {sum(r['src'] == 'doc' for r in C)}")
    # 4) 확인된 '체결 제목의 연장' 11건이 어느 창인가(check_trust.md §4 의 접수번호)
    known = ["20170420000207", "20181113000676", "20181119000132", "20190422000029", "20220725000330", "20220916000126",
             "20220921000430", "20170920000240", "20190917000360", "20200820000222", "20220922000141"]
    cset = {r["root"] for r in C}
    print(f"  확인된 연장 11건 중 확인용 창의 깨끗한 사건 {sum(k in cset for k in known)} · 그중 원문 있음 {sum(k in cset and k in docs for k in known)}")
    # 4-1) 원문 없는 깨끗한 사건 2,056(DB) 대 재검 문서 2,019 의 차이 — 재검이 따로 받아 DB 에 안 넣은 원문(raw/check_trust) 몫인가
    extra_dir = HERE / "raw" / "check_trust"
    extra = {p.stem.replace("doc_", "") for p in extra_dir.glob("doc_*.json")} if extra_dir.exists() else set()
    all_clean = {r["root"] for r in clean}
    print(f"  raw/check_trust 원문 {len(extra)}건 · 그중 깨끗한 사건이면서 DB 에 원문이 없는 것 {len((extra & all_clean) - docs)}"
          f" → DB 기준 {sum(r['root'] not in docs for r in clean)} − 그 수 = {sum(r['root'] not in docs for r in clean) - len((extra & all_clean) - docs)}"
          f" · 확인용 창에서는 {len((extra & cset) - docs)}건이 이미 로컬에 있다(받을 것 {sum(by_nd.values()) - len((extra & cset) - docs)})")
    # 5) 같은 회사가 확인용 창과 K41 창 양쪽에 사건이 있는 수(표본 독립성 읽을 때)
    k41_corp = {r["corp"] for r in W["다"]}
    print(f"  확인용 회사 {len({r['corp'] for r in C})} 중 K41 창에도 사건이 있는 회사 {len({r['corp'] for r in C} & k41_corp)} · 그 회사들의 확인용 사건 {sum(r['corp'] in k41_corp for r in C)}")

    # ───────────────── 대조표 ─────────────────
    print("== 대조표(초안 숫자 대 다시 센 값)")
    bad = 0
    for name, d, m in CHK:
        same = (d == m); bad += not same
        print(f"  {'같음' if same else '**다름**'} · {name}: 초안 {d} / 다시 센 값 {m}")
    print(f"  → 대조 {len(CHK)}묶음 · 다른 것 {bad}")
    n_num = sum(len(d) if isinstance(d, tuple) else 1 for _, d, _ in CHK)
    print(f"  (낱개 숫자로 세면 {n_num}개)")
    cp.close(); ci.close()


if __name__ == "__main__":
    main()
