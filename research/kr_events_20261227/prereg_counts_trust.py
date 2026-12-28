# -*- coding: utf-8 -*-
"""prereg_counts_trust.py — 사전등록 초안(PREREG_trust_contract_20261228.md)에 적은 건수를 로컬 자료에서 다시 센다 (2026-12-28)

읽는 것: 이 폴더의 pilot_trust.db(mode=ro + query_only) · out_pilot_trust.json(대조용).
안 하는 것: 바깥 호출 0 · 시세 DB(history.db · ohlcv*.db · ../dh-q7m3k-data) 안 엶 · 수익률·주가 없음 · 파일 안 씀(화면 출력만).
세는 것: 사건 수 · 연도별 · 창별 · 계약 금액 분포의 건수 · 원문 유무 · 재계약 의심 · 보유 자기주식 칸이 찬 건수(주식 수 역산 가능 여부).
실행: python -X utf8 prereg_counts_trust.py
"""
import json
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = HERE / "pilot_trust.db"
OUT_PILOT = HERE / "out_pilot_trust.json"

# 창 경계(달력 날짜 · 접수일 기준) — 초안 §2 와 같은 값
K41_START, K41_END = "2023-06-26", "2026-11-10"   # K41 이 쓴 운영 시세 구간 [넘겨받음 — EVENT_AFTER_RESULT_20261110.md]
DART_EVENTS_START = "2023-06-01"                  # 운영 dart_events 표의 시작 [넘겨받음 — EVENT_AFTER_20261110.md §0]
CONFIRM_END = "2023-05-31"                        # 확인용 표본의 끝(초안 주 사양)
SPLIT = "2020-01-01"                              # 확인용 표본의 앞/뒤
PRICE_END = "2026-09-11"                          # 시세를 쓰는 끝(D102 꼴)

sys.path.insert(0, str(HERE.parent))               # research/ — lib.tenyr 의 이름 규칙만 빌린다(시세 DB 는 열지 않는다)


def con_ro():
    c = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    c.execute("PRAGMA query_only=ON")
    return c


def d2(s):
    return date(int(s[:4]), int(s[5:7]), int(s[8:10]))


def pct(a, b):
    return f"{a}/{b} ({100.0 * a / b:.1f}%)" if b else f"{a}/0"


def q(vals, p):
    """분위(가장 가까운 순위 — 선형 보간 없음)."""
    v = sorted(vals)
    if not v:
        return None
    k = min(len(v) - 1, max(0, int(round(p * (len(v) - 1)))))
    return v[k]


def main():
    con = con_ro()
    out = {}

    # ── 1. 제목 깔때기 ────────────────────────────────────────────────
    print("== 1. 제목 깔때기 (filing × filing_class trust_v1)")
    rows = con.execute(
        "SELECT f.pblntf_ty, c.event_kind, c.prefix_kind, count(*) FROM filing f JOIN filing_class c "
        "ON c.rcept_no=f.rcept_no AND c.corp_code=f.corp_code WHERE c.rule_ver='trust_v1' GROUP BY 1,2,3").fetchall()
    b_kind = Counter(); n_b = n_i = 0
    for ty, ek, pk, n in rows:
        if ty == "B":
            b_kind[pk] += n; n_b += n
        else:
            n_i += n
    print(f"  B 제목 줄 {n_b} · I(본체 밖) {n_i} · B 종류별 {dict(b_kind)}")
    out["title_rows_B"] = n_b; out["title_rows_I"] = n_i; out["B_by_prefix"] = dict(b_kind)

    # ── 2. 사건 표 ───────────────────────────────────────────────────
    print("== 2. 사건 표 (event)")
    ev = con.execute(
        "SELECT e.event_id, e.rule_ver, e.root_rcept_no, e.subject_corp_code, e.subject_stock_code, e.event_dt, "
        "       e.entry_basis, e.excl_reason, c.prefix_kind, c.mkt_then, f.corp_name_seen, f.corp_cls_seen, f.rm_seen "
        "FROM event e JOIN filing f ON f.rcept_no=e.root_rcept_no AND f.corp_code=e.root_corp_code "
        "JOIN filing_class c ON c.rcept_no=e.root_rcept_no AND c.corp_code=e.root_corp_code AND c.rule_ver='trust_v1'").fetchall()
    cols = ["event_id", "rule_ver", "root", "corp", "stock", "dt", "entry", "excl", "prefix", "mkt", "name", "cls_now", "rm"]
    E = [dict(zip(cols, r)) for r in ev]
    v1 = [e for e in E if e["rule_ver"] == "trust_v1"]
    st = {e["root"]: e["excl"] for e in E if e["rule_ver"] == "trust_v1_strict"}
    print(f"  trust_v1 뿌리 {len(v1)} · 뺀 이유 {dict(Counter(e['excl'] for e in v1))} · entry_basis {dict(Counter(e['entry'] for e in v1))}")
    print(f"  뿌리 제목 종류 {dict(Counter(e['prefix'] for e in v1))}")
    clean = [e for e in v1 if e["excl"] == ""]
    for e in clean:
        e["strict_ok"] = (st.get(e["root"]) == "")
        e["renew"] = (st.get(e["root"]) == "renewal_suspect")
    n_clean = len(clean)
    print(f"  깨끗한 사건 {n_clean} · 회사 {len({e['corp'] for e in clean})} · 사건일 {len({e['dt'] for e in clean})} · "
          f"그때 시장 {dict(Counter(e['mkt'] for e in clean))}")
    print(f"  엄격판 {sum(e['strict_ok'] for e in clean)} · 재계약 의심 {sum(e['renew'] for e in clean)}")
    print(f"  깨끗한 사건 중 제목이 원공시 {sum(e['prefix'] == 'orig' for e in clean)} · 지금 [첨부추가] {sum(e['prefix'] == '첨부추가' for e in clean)}")
    by_y = Counter(e["dt"][:4] for e in clean); by_ys = Counter(e["dt"][:4] for e in clean if e["strict_ok"])
    print("  연도별 깨끗한:", " ".join(f"{y}:{by_y[y]}" for y in sorted(by_y)))
    print("  연도별 엄격판:", " ".join(f"{y}:{by_ys[y]}" for y in sorted(by_ys)))
    out.update(roots=len(v1), clean=n_clean, clean_by_year=dict(sorted(by_y.items())), strict=sum(e["strict_ok"] for e in clean),
               strict_by_year=dict(sorted(by_ys.items())), firms=len({e["corp"] for e in clean}), event_days=len({e["dt"] for e in clean}))

    # ── 3. 창 ────────────────────────────────────────────────────────
    print("== 3. 창별 (접수일 기준 · 깨끗한 사건)")

    def win(e):
        d = e["dt"]
        if d <= CONFIRM_END:
            return "가_확인용(~2023-05-31)"
        if d < K41_START:
            return "나_완충(2023-06-01~06-25)"
        if d <= K41_END:
            return "다_K41창(2023-06-26~2026-11-10)"
        return "라_뒤(2026-11-11~)"

    for e in clean:
        e["win"] = win(e)
    wc = Counter(e["win"] for e in clean); ws = Counter(e["win"] for e in clean if e["strict_ok"])
    for k in sorted(wc):
        sub = [e for e in clean if e["win"] == k]
        print(f"  {k}: {wc[k]} (엄격판 {ws[k]}) · 회사 {len({e['corp'] for e in sub})} · 사건일 {len({e['dt'] for e in sub})} · "
              f"달 {len({e['dt'][:7] for e in sub})} · 첫 {min(e['dt'] for e in sub)} · 끝 {max(e['dt'] for e in sub)}")
    front = sum(1 for e in clean if e["dt"] < K41_START)
    k41_seen40 = sum(1 for e in clean if K41_START <= e["dt"] <= PRICE_END)
    print(f"  K41 앞 전체(~2023-06-25) {front} · K41 창 안 중 접수일 ≤ {PRICE_END} {k41_seen40} · 그 뒤(시세 못 씀) "
          f"{sum(1 for e in clean if e['dt'] > PRICE_END)}")
    out["windows"] = dict(wc); out["windows_strict"] = dict(ws); out["front_all"] = front

    C = [e for e in clean if e["win"].startswith("가_")]
    n_c = len(C)
    out["confirm_n"] = n_c
    print(f"== 4. 확인용 표본 {n_c}건 안")
    cy = Counter(e["dt"][:4] for e in C); cys = Counter(e["dt"][:4] for e in C if e["strict_ok"])
    print("  연도별:", " ".join(f"{y}:{cy[y]}" for y in sorted(cy)))
    print("  연도별 엄격판:", " ".join(f"{y}:{cys[y]}" for y in sorted(cys)))
    a = [e for e in C if e["dt"] < SPLIT]; b = [e for e in C if e["dt"] >= SPLIT]
    print(f"  앞(<{SPLIT}) {len(a)}건·사건일 {len({e['dt'] for e in a})}·달 {len({e['dt'][:7] for e in a})} / "
          f"뒤 {len(b)}건·사건일 {len({e['dt'] for e in b})}·달 {len({e['dt'][:7] for e in b})}")
    print(f"  그때 시장 {dict(Counter(e['mkt'] for e in C))} · 지금 상폐(E) {sum(e['cls_now'] == 'E' for e in C)} · "
          f"제목이 지금 [첨부추가] {sum(e['prefix'] == '첨부추가' for e in C)} · 재계약 의심 {sum(e['renew'] for e in C)}")
    mm = Counter(e["dt"][5:7] for e in C)
    print("  달력 월별:", " ".join(f"{m}:{mm[m]}" for m in sorted(mm)))
    dd = Counter(e["dt"] for e in C)
    print(f"  하루 사건 수: 1건인 날 {sum(v == 1 for v in dd.values())} · 2~4건 {sum(2 <= v <= 4 for v in dd.values())} · "
          f"5건 이상 {sum(v >= 5 for v in dd.values())} · 최대 {max(dd.values())}({max(dd, key=dd.get)})")
    ym = Counter(e["dt"][:7] for e in C)
    top = ym.most_common(5)
    print(f"  가장 몰린 달 다섯: {top} · 상위 다섯 달 몫 {100.0 * sum(v for _, v in top) / n_c:.1f}%")
    diff_no = sum(1 for e in clean if e["root"][:8] != e["dt"].replace("-", ""))
    diff_no_c = sum(1 for e in C if e["root"][:8] != e["dt"].replace("-", ""))
    print(f"  접수번호 앞 8자리 ≠ 접수일: 깨끗한 전체 {diff_no} · 확인용 {diff_no_c}")
    out.update(confirm_by_year=dict(sorted(cy.items())), confirm_front=len(a), confirm_back=len(b),
               confirm_firms=len({e["corp"] for e in C}), confirm_days=len(dd), confirm_months=len(ym),
               confirm_strict=sum(e["strict_ok"] for e in C), confirm_renew=sum(e["renew"] for e in C))

    # 같은 회사 재사건(달력 일수 — 거래일은 시세를 안 열어 못 센다)
    by_corp = defaultdict(list)
    for e in clean:
        by_corp[e["corp"]].append(e["dt"])
    re90 = re180 = 0
    for e in C:
        prev = [p for p in by_corp[e["corp"]] if p < e["dt"]]
        if prev:
            gap = (d2(e["dt"]) - d2(max(prev))).days
            re90 += gap <= 90; re180 += gap <= 180
    print(f"  같은 회사의 앞 깨끗한 사건이 달력 90일 안 {re90} · 180일 안 {re180}")
    out["confirm_re90"] = re90

    # ── 5. 계약 금액(원공시 시점 값) ───────────────────────────────────
    print("== 5. 계약 금액 (filing_fact.ctr_prc — 뿌리 접수번호 밑의 값만)")
    fact = defaultdict(dict)
    for rno, src, field, vnum, vtext, flag in con.execute(
            "SELECT rcept_no, src, field, val_num, val_text, flag FROM filing_fact "
            "WHERE field IN ('ctr_prc','ctr_pd_bgd','ctr_pd_edd','aq_wtn_div_ostk','aq_wtn_div_ostk_rt','pp_class')"):
        fact[rno][(src, field)] = (vnum, vtext, flag)
    n_doc = n_api = n_none = n_both_diff = n_api_noflag = 0
    for e in v1:
        f = fact.get(e["root"], {})
        dv = f.get(("doc", "ctr_prc")); av = f.get(("api_latest", "ctr_prc"))
        if dv and dv[0] is not None:
            e["amt"], e["amt_src"] = dv[0], "doc"; n_doc += 1
            if av and av[0] is not None and av[2] == "rcept_eq_orig" and abs(av[0] - dv[0]) > 0.5:
                n_both_diff += 1
        elif av and av[0] is not None:
            e["amt"], e["amt_src"] = av[0], "api"; n_api += 1
            n_api_noflag += (av[2] != "rcept_eq_orig")
        else:
            e["amt"], e["amt_src"] = None, "none"; n_none += 1
        # 기간·보유 자기주식(같은 우선순위)
        for fld in ("ctr_pd_bgd", "ctr_pd_edd", "aq_wtn_div_ostk", "aq_wtn_div_ostk_rt"):
            x = f.get(("doc", fld)) or f.get(("api_latest", fld))
            e[fld] = (x[0] if fld.startswith("aq_") else x[1]) if x else None
    print(f"  뿌리 {len(v1)}: 원문 값 {n_doc} · API(번호 = 원공시) 값 {n_api} · 값 없음 {n_none} · "
          f"둘 다 있는데 다름 {n_both_diff} · API 값인데 '번호 = 원공시' 표시 없음 {n_api_noflag}")
    out["amount_src_roots"] = dict(doc=n_doc, api=n_api, none=n_none, both_diff=n_both_diff)

    # 같은 날 묶음: 남긴 1건 금액 대 그날 합계
    grp = defaultdict(list)
    for e in v1:
        if e["excl"] in ("", "same_day_dup"):
            grp[(e["corp"], e["dt"])].append(e)
    bundles = {k: v for k, v in grp.items() if len(v) > 1}
    for e in clean:
        g = grp[(e["corp"], e["dt"])]
        e["amt_day"] = sum(x["amt"] for x in g if x["amt"] is not None)
    n_b_c = sum(1 for (c, d) in bundles if d <= CONFIRM_END)
    print(f"  같은 회사·같은 날 묶음 {len(bundles)}개(뺀 줄 {sum(len(v) - 1 for v in bundles.values())}) · 확인용 창 안 {n_b_c}개 · "
          f"남긴 1건 금액 < 그날 합계인 묶음 {sum(1 for k, v in bundles.items() if [x for x in v if x['excl'] == ''][0]['amt'] < sum(x['amt'] for x in v))}")

    def amt_stats(S, key, label):
        v = [e[key] for e in S if e[key] is not None]
        eok = 1e8
        print(f"  [{label}] n {len(v)} · 중앙 {statistics.median(v) / eok:.0f}억 · 10%선 {q(v, .1) / eok:.0f}억 · 1/3선 {q(v, 1 / 3) / eok:.0f}억 · "
              f"2/3선 {q(v, 2 / 3) / eok:.0f}억 · 90%선 {q(v, .9) / eok:.0f}억 · 10억 미만 {sum(x < 1e9 for x in v)} · "
              f"10억 {sum(x == 1e9 for x in v)} · 20억 이하 {sum(x <= 2e9 for x in v)} · 20억 초과~50억 미만 {sum(2e9 < x < 5e9 for x in v)} · "
              f"50억 이상 {sum(x >= 5e9 for x in v)} · 100억 이상 {sum(x >= 1e10 for x in v)} · 1억 미만 {sum(x < 1e8 for x in v)}")
        return v

    amt_stats(clean, "amt", "깨끗한 전체 · 남긴 1건 금액")
    amt_stats(C, "amt", "확인용 · 남긴 1건 금액")
    vc = amt_stats(C, "amt_day", "확인용 · 그날 합계")
    for lab, S in (("확인용 앞", a), ("확인용 뒤", b)):
        amt_stats(S, "amt_day", lab + " · 그날 합계")
    rnd = Counter(int(x // 1e8) for x in vc)
    print("  확인용에서 가장 흔한 금액(억): " + " ".join(f"{k}억×{n}" for k, n in rnd.most_common(8)))
    print("  확인용 연도별 중앙(억): " + " ".join(
        f"{y}:{statistics.median([e['amt_day'] for e in C if e['dt'][:4] == y]) / 1e8:.0f}" for y in sorted(cy)))
    src_c = Counter(e["amt_src"] for e in C)
    print(f"  확인용 금액 출처: {dict(src_c)} · 연도별 원문 몫: " + " ".join(
        f"{y}:{100.0 * sum(1 for e in C if e['dt'][:4] == y and e['amt_src'] == 'doc') / cy[y]:.0f}%" for y in sorted(cy)))
    out["confirm_amount"] = dict(median=statistics.median(vc), lt_1e9=sum(x < 1e9 for x in vc), ge_1e10=sum(x >= 1e10 for x in vc),
                                 t1=q(vc, 1 / 3), t2=q(vc, 2 / 3))

    # 계약 기간
    def dur(e):
        try:
            return (d2(e["ctr_pd_edd"]) - d2(e["ctr_pd_bgd"])).days
        except Exception:
            return None
    du = [dur(e) for e in C]; du_ok = [x for x in du if x is not None]
    print(f"  확인용 계약 기간: 읽힘 {len(du_ok)} · 200일 이하 {sum(x <= 200 for x in du_ok)} · 201~370일 {sum(200 < x <= 370 for x in du_ok)} · "
          f"370일 초과 {sum(x > 370 for x in du_ok)} · 0 이하(오타) {sum(x <= 0 for x in du_ok)}")

    # ── 6. 원문 유무(연장 가르기에 필요한 것) ──────────────────────────
    print("== 6. 원문 유무 (filing_doc status 000)")
    docs = {r[0] for r in con.execute("SELECT rcept_no FROM filing_doc WHERE status='000'")}
    has_all = sum(1 for e in clean if e["root"] in docs); has_c = sum(1 for e in C if e["root"] in docs)
    print(f"  깨끗한 전체: 원문 있음 {has_all} · 없음 {n_clean - has_all} / 확인용: 있음 {has_c} · 없음 {n_c - has_c}")
    print("  확인용 연도별 원문 없음: " + " ".join(f"{y}:{sum(1 for e in C if e['dt'][:4] == y and e['root'] not in docs)}" for y in sorted(cy)))
    out["docs_missing_all"] = n_clean - has_all; out["docs_missing_confirm"] = n_c - has_c

    # ── 7. 보유 자기주식 칸 → 발행주식 수 역산 가능한가(건수만) ────────────
    print("== 7. '계약 전 보유 자기주식' 주수·비율 칸 (확인용)")
    both = [e for e in C if (e["aq_wtn_div_ostk"] or 0) > 0 and (e["aq_wtn_div_ostk_rt"] or 0) > 0]
    print(f"  주수·비율 둘 다 0 보다 큼 {pct(len(both), n_c)} · 비율 ≥ 1% {sum(e['aq_wtn_div_ostk_rt'] >= 1 for e in both)} · "
          f"비율 < 0.1% {sum(e['aq_wtn_div_ostk_rt'] < 0.1 for e in both)} · 칸이 비었거나 0 {n_c - len(both)}")
    print("  연도별 둘 다 있음: " + " ".join(f"{y}:{sum(1 for e in both if e['dt'][:4] == y)}/{cy[y]}" for y in sorted(cy)))
    out["confirm_shares_derivable"] = len(both)

    # ── 8. 시세 결합 뒤 빠질 것의 어림(이름·코드만 — 시세 DB 는 안 연다) ────
    print("== 8. 정리 유니버스 이름 규칙으로 본 어림 (lib.tenyr._is_universe · 지금 이름·지금 코드)")
    try:
        from lib import tenyr
        def in_u(e):
            return tenyr._is_universe(e["stock"] or "", "KOSPI" if e["mkt"] == "Y" else "KOSDAQ", e["name"] or "")
        nu = sum(1 for e in C if not in_u(e))
        print(f"  확인용 {n_c} 중 이름·코드 규칙으로 빠질 것 {nu}(코드 없음 {sum(1 for e in C if not e['stock'])} · "
              f"코드 끝이 0 아님 {sum(1 for e in C if e['stock'] and not e['stock'].endswith('0'))}) → 남는 것 {n_c - nu}")
        out["confirm_name_rule_out"] = nu
    except Exception as ex:                                   # 어림 한 줄이라 실패해도 나머지는 그대로
        print("  (lib.tenyr 를 못 불러 건너뜀:", repr(ex), ")")

    # ── 9. [첨부정정]·[연장결정] 줄(확인용 창) ─────────────────────────
    print("== 9. 딸린 줄(확인용 창 · B)")
    dep = con.execute(
        "SELECT c.prefix_kind, count(*), sum(CASE WHEN l.to_rcept_no<>'' THEN 1 ELSE 0 END) FROM filing f "
        "JOIN filing_class c ON c.rcept_no=f.rcept_no AND c.corp_code=f.corp_code AND c.rule_ver='trust_v1' "
        "LEFT JOIN filing_link l ON l.from_rcept_no=f.rcept_no AND l.rule_ver='trust_v1' "
        "WHERE f.pblntf_ty='B' AND c.prefix_kind IN ('기재정정','첨부정정','연장결정') AND f.rcept_dt<=? GROUP BY 1", (CONFIRM_END,)).fetchall()
    for pk, n, nl in dep:
        print(f"  {pk}: {n}줄 · 뿌리에 이은 것 {nl}")

    # ── 10. 파일럿 산출물과 대조 ─────────────────────────────────────
    print("== 10. out_pilot_trust.json 과 대조")
    P = json.loads(OUT_PILOT.read_text(encoding="utf-8"))["events"]
    chk = [
        ("제목 줄(B)", P["title_rows"], n_b), ("원공시", P["orig"], b_kind.get("orig")), ("뿌리", P["roots"], len(v1)),
        ("깨끗한 사건", P["clean"], n_clean), ("엄격판", P["strict"], out["strict"]), ("재계약 의심", P["renewal_suspect"], sum(e["renew"] for e in clean)),
        ("연도별 깨끗한", P["clean_by_year"], out["clean_by_year"]), ("연도별 엄격판", P["strict_by_year"], out["strict_by_year"]),
        ("K41 창 안", P["k41"]["clean_in"], wc["다_K41창(2023-06-26~2026-11-10)"]), ("K41 앞", P["k41"]["clean_before"], front),
        ("K41 뒤", P["k41"]["clean_after"], wc["라_뒤(2026-11-11~)"]),
        ("금액 중앙", P["amount"]["median"], statistics.median([e["amt"] for e in clean])),
        ("10억 미만", P["amount"]["lt_1e9"], sum(e["amt"] < 1e9 for e in clean)), ("100억 이상", P["amount"]["ge_1e10"], sum(e["amt"] >= 1e10 for e in clean)),
        ("금액 읽은 뿌리", P["amount_read_at_orig"][0], len(v1) - n_none),
    ]
    bad = 0
    for name, pv, mv in chk:
        same = (pv == mv)
        bad += (not same)
        print(f"  {'같음' if same else '다름'} · {name}: 파일럿 {pv if not isinstance(pv, dict) else '(표)'} / 다시 센 값 {mv if not isinstance(mv, dict) else '(표)'}")
    print(f"  → 다른 항목 {bad}개 / {len(chk)}")
    out["recheck_diff"] = bad
    print("== 요약(json)")
    print(json.dumps(out, ensure_ascii=False))
    con.close()


if __name__ == "__main__":
    main()
