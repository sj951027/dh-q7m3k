# -*- coding: utf-8 -*-
"""t1_first_known.py — 잠정실적 공정공시 '처음 알려진 날' 표 (2026-12-29 · 연구 전용)

하는 일: 10년 공시 제목 색인에서 잠정실적 원공시를 뽑아, 분기 실적 표(earnings_q_10y)의 정기보고서 접수일과 맞댄다.
지키는 것: 외부 호출 0 · 시세 DB 를 열지 않음 · 수익 계산 없음 · 입력 DB 는 전부 mode=ro + query_only · 출력은 이 폴더에만.
분류 규칙은 kr_events_20261227/atlas/rules_g01_earnings.json 을 atlas_lib 로 그대로 부른다(복사 없음).

표(first_known.db)
  prelim    잠정실적 원공시 한 줄씩(자회사 줄·코넥스 뺌). 분기는 제목에 없어 '접수일 바로 앞 분기 말'로 추정(cal_year·cal_q).
  company_q (corp_code, 추정 분기)마다 첫 접수일 — 색인만으로 만든 값.
  report_link 정기보고서 한 줄(earnings_q_10y 의 키)마다 결산말 < 잠정 접수일 <= min(정기보고서 원본 접수일, 다음 분기 말) 인 잠정실적을 붙인 것. K59 후속은 이 표를 쓴다.
누수 칸
  first_dt        기준(연결/별도)을 안 가린 가장 이른 날. 월별 매출이나 별도 숫자일 수 있다.
  same_dt         표의 fs 와 **같은 기준**의 잠정실적이 처음 나온 날. '이미 알려진 실적'은 이 칸으로 가른다. same_lead_cal = 정기보고서까지 달력일.
  known_before    1 = 같은 기준 잠정실적이 정기보고서보다 앞 · monthly_pit 아님 · 분기 말 뒤 5일 이상. same_dt 그날 알 수 있는 조건만 썼다(접수일까지의 정보 없음).
  scope_match     1 = 첫날(first_dt)에 나온 것이 같은 기준이다.
  아래 셋은 정기보고서 접수일이 돼야 정해지는 값 — 접수일 진입의 병기·진단에만 쓰고, 잠정실적 날에 진입하는 조건으로 쓰지 않는다.
  r_last_dt       정기보고서 접수일보다 앞선 것 가운데 마지막 날(없으면 빈칸).
  r_n_days        그 사이 잠정실적을 낸 서로 다른 날 수.
  r_amend         첫날~접수일에 정정된 잠정실적이 있다.
  monthly_pit     첫날보다 앞선 네 분기 창 가운데 두 창 이상에서 접수일이 3일 이상이던 회사(그때 알 수 있던 것만).
  dx_monthly_full 전 기간을 보고 고른 월별형 회사(진단용 — 뒤의 정보가 섞인다. 거르는 조건으로 쓰지 않는다).
사용: python -X utf8 t1_first_known.py
"""
import bisect, datetime as dt, json, sqlite3, statistics, sys
from collections import Counter, defaultdict
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
RES = HERE.parent
KR = RES / "kr_events_20261227"
HIST = RES / "dart_history"
sys.path.insert(0, str(KR))
import atlas_lib as A  # noqa: E402

OUT_DB = HERE / "first_known.db"
OUT_JSON = HERE / "out_t1.json"
MONTH_END = {"Q1": (3, 31), "H1": (6, 30), "Q3": (9, 30), "Y": (12, 31)}
Q_OF = {1: "Q1", 2: "H1", 3: "Q3", 4: "Y"}


def ro(p):
    c = sqlite3.connect(f"{Path(p).resolve().as_uri()}?mode=ro", uri=True)
    c.execute("PRAGMA query_only=ON")
    return c


def d(s):
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def ymd(x):
    return x.strftime("%Y%m%d")


def cal_quarter(day):
    """접수일 바로 앞의 분기 말 → (연도, 분기 번호). 12월 결산을 가정한 추정."""
    q = (day.month - 1) // 3
    return (day.year - 1, 4) if q == 0 else (day.year, q)


def qend(y, q):
    m, dd = MONTH_END[Q_OF[q]]
    return dt.date(y, m, dd)


def window_dup(link, by_cc):
    """창에 든 모든 공시로 센다(첫 공시만이 아니라)."""
    seen = Counter()
    for r in link:
        if r["first_dt"]:
            end = ymd(dt.date(r["year"], *MONTH_END[r["reprt"]]))
            y, q = (r["year"] + 1, 1) if r["reprt"] == "Y" else (r["year"], {"Q1": 2, "H1": 3, "Q3": 4}[r["reprt"]])
            cap = min(r["report_dt"], ymd(qend(y, q)))
            seen.update(p["rno"] for p in by_cc[r["corp_code"]] if end < p["known"] <= cap)
    return sum(n > 1 for n in seen.values())


def quant(xs):
    xs = sorted(xs)
    if not xs:
        return None
    pick = lambda p: xs[min(len(xs) - 1, int(p * len(xs)))]
    return {"n": len(xs), "p10": pick(.1), "p25": pick(.25), "median": statistics.median(xs), "p75": pick(.75), "p90": pick(.9)}


def pct(a, b):
    return round(100 * a / b, 1) if b else None


def main():
    res = {}
    # ---- 1. 색인 → 잠정실적 행 ----
    g = A.load_rules(str(KR / "atlas" / "rules_g01_earnings.json"))
    cl = A.classify(g)
    core = [dict(r, scope=s) for k, s in (("prelim_consol", "CFS"), ("prelim_sep", "OFS")) for r in cl[k]]
    idx = ro(KR / "kr_events_pilot.db")
    tick = {cc: (s or "").strip() for cc, s in idx.execute("SELECT DISTINCT corp_code, stock_code FROM filing_index")}
    bdays = sorted(x for (x,) in idx.execute("SELECT DISTINCT rcept_dt FROM filing_index WHERE pblntf_ty='I'") if d(x).weekday() < 5)
    idx.close()
    hist = {}
    for f in ("dart_hist_2016_2022.db", "dart_hist.db"):
        c = ro(HIST / f)
        for cc, s in c.execute("SELECT DISTINCT corp_code, stock_code FROM reports"):
            assert hist.get(cc, s) == s, (cc, s)
            hist[cc] = s
        c.close()
    tk = lambda cc: hist.get(cc) or tick.get(cc) or None

    orig = [r for r in core if r["hk"] in ("orig", "attach_add")]
    amend = [r for r in core if r["hk"] == "amend"]
    clean = A.clean_orig(core)
    win = lambda rs, a, b: sum(a <= r["dt"] <= b for r in rs)
    steps = {}
    for nm, a, b in (("전체 2016-01~2026-12", "20160101", "20261231"), ("요청 표본 2016-01~2023-03", "20160101", "20230331"), ("2016~2023 달력 전체", "20160101", "20231231")):
        steps[nm] = {"본체 행(정정 포함)": win(core, a, b), "정정": win(amend, a, b), "원공시": win(orig, a, b),
                     "원공시 중 자회사 줄": win([r for r in orig if r["sub"]], a, b),
                     "원공시 중 코넥스(자회사 줄 아님)": win([r for r in orig if not r["sub"] and r["mkt"] == "N"], a, b),
                     "깨끗한 원공시": win(clean, a, b),
                     "(회사,날)": len({(r["cc"], r["dt"]) for r in clean if a <= r["dt"] <= b}),
                     "회사": len({r["cc"] for r in clean if a <= r["dt"] <= b})}
    res["steps"] = steps
    res["yearly_clean"] = dict(sorted(Counter(r["dt"][:4] for r in clean).items()))
    res["rcept_no_date_differs"] = sum(r["rno"][:8] != r["dt"] for r in clean)

    # ---- 2. 추정 분기 · 회사·분기 첫날 ----
    cq = defaultdict(list)
    for r in clean:
        r["known"] = max(r["dt"], r["rno"][:8])          # 접수번호 날짜가 더 늦으면 늦은 쪽(누수 막기)
        r["cy"], r["cq"] = cal_quarter(d(r["known"]))
        cq[(r["cc"], r["cy"], r["cq"])].append(r)
    ndays = {k: len({r["known"] for r in v}) for k, v in cq.items()}
    per = defaultdict(list)
    for (cc, y, q), n in ndays.items():
        per[cc].append(n)
    monthly_full = {cc for cc, v in per.items() if statistics.median(v) >= 3}

    def monthly_pit(cc, y, q):
        n = 0
        for _ in range(4):
            y, q = (y, q - 1) if q > 1 else (y - 1, 4)
            n += ndays.get((cc, y, q), 0) >= 3
        return int(n >= 2)

    res["company_quarter"] = {"전체": len(cq), "요청 표본": sum(min(r["known"] for r in v) <= "20230331" for v in cq.values()),
                              "하루만 낸 것": sum(n == 1 for n in ndays.values()), "이틀": sum(n == 2 for n in ndays.values()), "사흘 이상": sum(n >= 3 for n in ndays.values()),
                              "월별형 회사(전 기간 기준)": len(monthly_full)}
    res["yearly_company_quarter"] = dict(sorted(Counter(min(r["known"] for r in v)[:4] for v in cq.values()).items()))

    # ---- 3. 정기보고서와 맞대기 ----
    eq = ro(HIST / "earnings_q_10y.db")
    rep = [dict(zip(("ticker", "year", "reprt", "rcept_dt", "fs", "strict_pit", "q_op", "q_op_prev"), x)) for x in
           eq.execute("SELECT ticker, year, reprt, rcept_dt, fs, strict_pit, q_op, q_op_prev FROM earnings_q_10y")]
    eq.close()
    t2c = defaultdict(set)
    for cc in {r[0] for r in hist.items()}:
        t2c[hist[cc]].add(cc)
    assert all(len(v) == 1 for v in t2c.values()), "종목코드 하나에 회사 둘"
    by_cc, am_cc, chg = defaultdict(list), defaultdict(list), defaultdict(list)
    for r in clean:
        by_cc[r["cc"]].append(r)
    for r in amend:
        if not r["sub"]:
            am_cc[r["cc"]].append(max(r["dt"], r["rno"][:8]))
    for r in A.clean_orig(cl["chg30_over"]):
        chg[r["cc"]].append(max(r["dt"], r["rno"][:8]))
    mkt_tl = defaultdict(list)
    for cc, day, m in A.con().execute("SELECT cc, dt, mkt FROM t WHERE ty='I' AND mkt IN ('Y','K','N') ORDER BY cc, dt, rno"):
        mkt_tl[cc].append((day, m))

    def market_asof(cc, day):
        tl = mkt_tl.get(cc)
        if not tl:
            return "?"
        i = bisect.bisect_right(tl, (day, "~"))
        return tl[i - 1][1] if i else tl[0][1]

    def bgap(a, b):
        """a 다음 날부터 b 까지의 평일 공시일 수(거래일 대용 — 시세 DB 를 안 열어 거래소 공시가 있던 평일로 셈)."""
        return bisect.bisect_right(bdays, b) - bisect.bisect_right(bdays, a)

    link = []
    for e in rep:
        cc = next(iter(t2c[e["ticker"]]))
        end = ymd(dt.date(e["year"], *MONTH_END[e["reprt"]]))
        R = e["rcept_dt"]
        ny, nq = (e["year"], {"Q1": 2, "H1": 3, "Q3": 4}[e["reprt"]]) if e["reprt"] != "Y" else (e["year"] + 1, 1)
        cap = min(R, ymd(qend(ny, nq)))                    # 다음 분기 공시가 섞이지 않게
        hit = [r for r in by_cc.get(cc, ()) if end < r["known"] <= cap]
        row = dict(ticker=e["ticker"], corp_code=cc, year=e["year"], reprt=e["reprt"], report_dt=R, fs=e["fs"], strict_pit=e["strict_pit"],
                   mkt=market_asof(cc, R), first_dt=None, first_rcept_no=None, first_title=None, lead_cal=None, lead_bday=None, days_after_qend=None, scope_match=None,
                   same_dt=None, same_rcept_no=None, same_lead_cal=None, same_lead_bday=None, known_before=0, monthly_pit=None,
                   r_last_dt=None, r_n_days=0, r_amend=None, dx_monthly_full=int(cc in monthly_full), chg30_dt=None)
        c30 = [x for x in chg.get(cc, ()) if end < x <= R]
        if e["reprt"] == "Y" and c30:
            row["chg30_dt"] = min(c30)
        if hit:
            hit.sort(key=lambda r: (r["known"], r["rno"]))
            f = hit[0]
            days = sorted({r["known"] for r in hit})
            y, q = cal_quarter(d(f["known"]))
            before = [x for x in days if x < R]
            row.update(first_dt=f["known"], first_rcept_no=f["rno"], first_title=" ".join(f["nm"].split()), r_last_dt=before[-1] if before else None, r_n_days=len(days),
                       lead_cal=(d(R) - d(f["known"])).days, lead_bday=bgap(f["known"], R),
                       scope_match=int(any(r["scope"] == e["fs"] for r in hit if r["known"] == f["known"])),
                       r_amend=int(any(f["known"] <= x <= R for x in am_cc.get(cc, ()))),
                       monthly_pit=monthly_pit(cc, y, q), days_after_qend=(d(f["known"]) - d(end)).days)
            same = [r for r in hit if r["scope"] == e["fs"]]
            if same:
                s = same[0]
                row.update(same_dt=s["known"], same_rcept_no=s["rno"], same_lead_cal=(d(R) - d(s["known"])).days, same_lead_bday=bgap(s["known"], R))
                row["known_before"] = int(row["same_lead_cal"] > 0 and not row["monthly_pit"] and (d(s["known"]) - d(end)).days >= 5)
        row["_turn"] = int(e["q_op_prev"] < 0 < e["q_op"]) if None not in (e["q_op"], e["q_op_prev"]) else 0
        link.append(row)

    def cover(rs):
        has = [r for r in rs if r["first_dt"]]
        ahead = [r for r in has if r["lead_cal"] > 0]
        return {"정기보고서": len(rs), "먼저 알려짐": len(ahead), "먼저 알려짐 %": pct(len(ahead), len(rs)), "같은 날": len(has) - len(ahead),
                "앞선 달력일": quant([r["lead_cal"] for r in ahead]), "앞선 평일": quant([r["lead_bday"] for r in ahead]),
                "7일 이상 앞 %": pct(sum(r["lead_cal"] >= 7 for r in ahead), len(rs)), "14일 이상 앞 %": pct(sum(r["lead_cal"] >= 14 for r in ahead), len(rs)),
                "하루만 낸 것": sum(r["r_n_days"] == 1 for r in ahead), "첫날이 같은 기준": sum(r["scope_match"] for r in ahead), "사이에 정정": sum(r["r_amend"] for r in ahead),
                "known_before": sum(r["known_before"] for r in rs), "known_before %": pct(sum(r["known_before"] for r in rs), len(rs)),
                "known_before 앞선 달력일": quant([r["same_lead_cal"] for r in rs if r["known_before"]]), "known_before 앞선 평일": quant([r["same_lead_bday"] for r in rs if r["known_before"]]),
                "known_before 14일 이상 앞 %": pct(sum(r["known_before"] and r["same_lead_cal"] >= 14 for r in rs), len(rs))}

    P1 = lambda r: r["year"] <= 2022
    T = lambda r: r["_turn"] and r["reprt"] != "Y" and r["strict_pit"] == 1
    G = {"전체 2016~2026반기": lambda r: True, "새 표본(2016~2022 회계연도)": P1, "2023 회계연도부터": lambda r: not P1(r),
         "새 표본 1~3분기": lambda r: P1(r) and r["reprt"] != "Y", "새 표본 4분기": lambda r: P1(r) and r["reprt"] == "Y",
         "새 표본 유가": lambda r: P1(r) and r["mkt"] == "Y", "새 표본 코스닥": lambda r: P1(r) and r["mkt"] == "K",
         "K59 틀: 1~3분기·strict 전체 기간": lambda r: r["reprt"] != "Y" and r["strict_pit"] == 1,
         "K59 틀: 흑자 전환(가격 거름 전) 전체": lambda r: r["_turn"] and r["reprt"] != "Y" and r["strict_pit"] == 1,
         "K59 틀: 흑자 전환(가격 거름 전) 새 표본": lambda r: T(r) and P1(r),
         "K59 틀: 흑자 전환 · 접수일 2023-12-31 까지": lambda r: T(r) and r["report_dt"] <= "20231231"}
    res["coverage"] = {k: cover([r for r in link if f(r)]) for k, f in G.items()}
    res["coverage_by_year"] = {y: {k: v for k, v in cover([r for r in link if r["year"] == y]).items() if k in ("정기보고서", "먼저 알려짐", "먼저 알려짐 %")} | {"앞선 달력일 중앙": (cover([r for r in link if r["year"] == y])["앞선 달력일"] or {}).get("median")} for y in range(2016, 2027)}
    y4 = [r for r in link if r["reprt"] == "Y" and P1(r)]
    res["q4_channels_new_sample"] = {"4분기 보고서": len(y4), "잠정실적이 먼저": sum(bool(r["first_dt"]) and r["lead_cal"] > 0 for r in y4),
                                     "손익구조 30% 공시가 먼저": sum(bool(r["chg30_dt"]) and r["chg30_dt"] < r["report_dt"] for r in y4),
                                     "둘 중 하나라도 먼저": sum((bool(r["first_dt"]) and r["lead_cal"] > 0) or (bool(r["chg30_dt"]) and r["chg30_dt"] < r["report_dt"]) for r in y4)}
    used = {r["first_rcept_no"] for r in link if r["first_dt"]}
    linked_cq = {(r["corp_code"], r["year"], {"Q1": 1, "H1": 2, "Q3": 3, "Y": 4}[r["reprt"]]) for r in link if r["first_dt"]}
    miss = [(k, v) for k, v in cq.items() if k not in linked_cq]
    rep_keys = {(r["corp_code"], r["year"], {"Q1": 1, "H1": 2, "Q3": 3, "Y": 4}[r["reprt"]]) for r in link}
    res["unlinked_company_quarters"] = {"전체 회사·분기": len(cq), "붙은 것": len(cq) - len(miss), "안 붙음": len(miss),
                                        "분기 표에 그 보고서가 없음": sum(k not in rep_keys for k, v in miss), "보고서는 있으나 잠정이 접수일 뒤": sum(k in rep_keys for k, v in miss)}

    # 요청 표본(접수일 2023-03-31 까지)의 회사·분기를 갈라 본다
    exc = {}
    e2 = ro(HIST / "earnings_q_10y.db")
    for t, y, rp, why in e2.execute("SELECT ticker, year, reprt, reason FROM excluded"):
        exc[(t, y, rp)] = why
    e2.close()
    by_key = {(r["corp_code"], r["year"], r["reprt"]): r for r in link}
    req, why = Counter(), Counter()
    for (cc, y, q), v in cq.items():
        if min(r["known"] for r in v) > "20230331":
            continue
        req["회사·분기"] += 1
        r = by_key.get((cc, y, Q_OF[q]))
        if r is None:
            req["붙일 정기보고서가 표에 없음"] += 1
            why["2015년 4분기(표는 2016 1분기부터)" if (y, q) == (2015, 4) else "표에서 뺀 행: " + exc[(tk(cc), y, Q_OF[q])] if (tk(cc), y, Q_OF[q]) in exc else "재무 자료에 그 보고서가 없음"] += 1
        elif not r["first_dt"]:
            req["정기보고서보다 늦음"] += 1
        else:
            req["먼저" if r["lead_cal"] > 0 else "같은 날"] += 1
    n = req["회사·분기"] - req["붙일 정기보고서가 표에 없음"]
    res["request_sample_company_q"] = dict(req) | {"맞댈 수 있는 것 가운데 먼저 %": pct(req["먼저"], n), "못 붙은 까닭": dict(why.most_common())}

    # ---- 4. 저장 ----
    if OUT_DB.exists():
        OUT_DB.unlink()
    o = sqlite3.connect(OUT_DB)
    o.execute("CREATE TABLE prelim(rcept_no TEXT PRIMARY KEY, corp_code TEXT, ticker TEXT, corp_name TEXT, rcept_dt TEXT, known_dt TEXT, scope TEXT, mkt TEXT, cal_year INT, cal_q INT, in_request_window INT, title TEXT)")
    o.executemany("INSERT INTO prelim VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", [(r["rno"], r["cc"], tk(r["cc"]), r["name"], r["dt"], r["known"], r["scope"], r["mkt"], r["cy"], r["cq"], int(r["dt"] <= "20230331"), " ".join(r["nm"].split())) for r in clean])
    o.execute("CREATE TABLE company_q(corp_code TEXT, ticker TEXT, cal_year INT, cal_q INT, first_dt TEXT, first_rcept_no TEXT, title TEXT, n_days INT, monthly_pit INT, dx_monthly_full INT, PRIMARY KEY(corp_code, cal_year, cal_q))")
    for (cc, y, q), v in cq.items():
        f = min(v, key=lambda r: (r["known"], r["rno"]))
        o.execute("INSERT INTO company_q VALUES(?,?,?,?,?,?,?,?,?,?)", (cc, tk(cc), y, q, f["known"], f["rno"], " ".join(f["nm"].split()), ndays[(cc, y, q)], monthly_pit(cc, y, q), int(cc in monthly_full)))
    cols = [k for k in link[0] if k != "_turn"]
    o.execute("CREATE TABLE report_link(%s, PRIMARY KEY(ticker, year, reprt))" % ", ".join(cols))
    o.executemany("INSERT INTO report_link VALUES(%s)" % ",".join("?" * len(cols)), [[r[c] for c in cols] for r in link])
    o.commit()
    res["rows"] = {t: o.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("prelim", "company_q", "report_link")}
    res["prelim_without_ticker"] = o.execute("SELECT COUNT(*) FROM prelim WHERE ticker IS NULL").fetchone()[0]
    res["join_check"] = {"report_link 키가 earnings_q_10y 와 같은 수": len(link) == len(rep), "첫날 > 정기보고서 접수일": sum(bool(r["first_dt"]) and r["first_dt"] > r["report_dt"] for r in link),
                         "한 잠정실적이 보고서 둘의 창에 듦": window_dup(link, by_cc), "쓰인 첫 공시 수": len(used)}
    o.close()

    # ---- 5. 3년 DB 의 공시 목록과 행 단위 대조(2023-04-03~2026-10-02) ----
    c = ro(HIST / "dart_hist.db")
    h = {x for (x,) in c.execute("SELECT rcept_no FROM filings WHERE kind='I002' AND replace(report_nm,' ','') LIKE '%영업(잠정)실적(공정공시)%' AND replace(report_nm,' ','') NOT LIKE '%(공정공시)(월별)%' AND replace(report_nm,' ','') NOT LIKE '%(공정공시)(monthly)%'")}
    c.close()
    i = {r["rno"] for k in ("prelim_consol", "prelim_sep") for r in cl[k] if "20230403" <= r["dt"] <= "20261002"}   # 정정·자회사 줄 포함 · 월별 뺌 · 시장 안 거름
    res["row_check_vs_dart_hist"] = {"3년 DB": len(h), "색인": len(i), "둘 다": len(h & i), "3년 DB 에만": len(h - i), "색인에만": len(i - h)}
    OUT_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
