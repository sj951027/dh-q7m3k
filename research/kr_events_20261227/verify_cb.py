# -*- coding: utf-8 -*-
"""verify_cb.py — probe_cb(전환사채 축) 답을 다른 표본으로 다시 확인 (연구용 · 2026-12-27 · tag verify_cb · DART 예산 70)

쓰는 법:  PYTHONIOENCODING=utf-8 python -X utf8 verify_cb.py <idx|struct|docs|show <rcept_no> [줄]>
  idx     색인만(DART 0건): 범위 · 실측자 규칙과 무관한 단순 LIKE 로 건수 재계산 · 제목 변형 · 같은 사건 두 서식 · 코스피 전환청구
  struct  cvbdIsDecsn 새 회사 5곳(2016~2017 공시가 있는 곳) — '마지막 정정본만' 주장 재확인
  docs    실측자가 안 쓴 접수번호로 파서 재확인(리픽싱·전환청구·만기 전 취득·발행결정·정정본)
수익률·시세는 다루지 않는다. 운영 DB 는 열지 않는다.
"""
import os, sys, re, json, sqlite3, random
from pathlib import Path
from collections import Counter, defaultdict
from datetime import date

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import probe_cb as P            # 파서·규칙을 그대로 쓴다(이 import 가 tag 를 probe_cb 로 바꾸므로 아래에서 되돌린다)
os.environ["KR_DART_TAG"] = "verify_cb"
os.environ["KR_DART_BUDGET"] = "70"
import kr_dart  # noqa: E402

RAW = HERE / "raw" / "verify_cb"
RAW.mkdir(parents=True, exist_ok=True)
OUT = HERE / "out_verify_cb.json"
DB = HERE / "kr_events_pilot.db"
SEED = 7719
USED_BY_PROBE = {p.stem[4:] for p in (HERE / "raw" / "probe_cb").glob("doc_*.json")}
PROBE_CORPS = {p.stem[5:] for p in (HERE / "raw" / "probe_cb").glob("cvbd_0*.json")}


def ro():
    return sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)


def save(stage, obj):
    cur = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    cur[stage] = obj
    OUT.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")


def doc(no):
    p = RAW / ("doc_%s.json" % no)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    f = kr_dart.document(no)
    p.write_text(json.dumps(f, ensure_ascii=False), encoding="utf-8")
    return f


def is_corr(nm):
    return "정정" in (P.PREFIX.match(nm.strip()).group(0) if P.PREFIX.match(nm.strip()) else "")


def stage_idx():
    con = ro()
    res = {}
    cov = defaultdict(list)
    for ty, bgn in con.execute("select pblntf_ty,bgn from scan_done"):
        cov[ty].append(bgn)
    res["cover"] = {ty: [len(v), min(v), max(v)] for ty, v in cov.items()}
    print("범위", res["cover"])
    print("색인 행", con.execute("select pblntf_ty,count(*),min(rcept_dt),max(rcept_dt) from filing_index group by 1").fetchall())
    print("rcept_no 중복", con.execute("select count(*)-count(distinct rcept_no) from filing_index").fetchone())

    # 1) 단순 LIKE(공백만 뗌)로 다시 세기 — 실측자의 RULES 를 쓰지 않는다
    simple = {
        "cb_issue(B)": ("B", "%전환사채권발행결정%", None),
        "cb_issue(I 포함 전부)": (None, "%전환사채권발행결정%", None),
        "cb_refix(I 전환가액의조정)": ("I", "%전환가액의조정%", None),
        "refix_mixed(I 안내공시)": ("I", "%전환가액ㆍ신주인수권행사가액ㆍ교환가액의조정%", None),
        "cb_convert(I 전환청구권행사)": ("I", "%전환청구권행사%", None),
        "conv_mixed(I)": ("I", "%전환청구권ㆍ신주인수권ㆍ교환청구권행사%", None),
        "buyback_krx(I)": ("I", "%전환사채(해외전환사채포함)발행후만기전사채취득%", None),
        "buyback_new(자기전환사채만기전취득결정)": (None, "%자기전환사채만기전취득결정%", None),
        "resale_new(자기전환사채매도결정)": (None, "%자기전환사채매도결정%", None),
        "call(전환사채매수선택권행사)": (None, "%전환사채매수선택권행사%", None),
    }
    res["simple"] = {}
    for k, (ty, pat, _) in simple.items():
        q = "select report_nm, rcept_dt, pblntf_ty, corp_cls, corp_code from filing_index where replace(report_nm,' ','') like ?"
        a = [pat]
        if ty:
            q += " and pblntf_ty=?"; a.append(ty)
        rows = con.execute(q, a).fetchall()
        n = len(rows); nc = sum(1 for r in rows if is_corr(r[0]))
        yr = Counter(r[1][:4] for r in rows); yro = Counter(r[1][:4] for r in rows if not is_corr(r[0]))
        tys = Counter(r[2] for r in rows); cls = Counter(r[3] for r in rows)
        first = min(r[1] for r in rows) if rows else None
        res["simple"][k] = {"n": n, "orig": n - nc, "corr_pct": round(100 * nc / max(n, 1), 1), "first": first,
                            "by_year": dict(sorted(yr.items())), "by_year_orig": dict(sorted(yro.items())),
                            "ty": dict(tys), "cls": dict(cls), "corps": len({r[4] for r in rows})}
        print(k, n, "원", n - nc, "정정%", res["simple"][k]["corr_pct"], "첫", first, dict(tys), dict(cls), "회사", res["simple"][k]["corps"])
        print("    ", dict(sorted(yr.items())))
        if k.startswith("cb_issue(B)"):
            print("    원:", dict(sorted(yro.items())))
    # 정정 머리표 종류(발행결정)
    marks = Counter()
    for (nm,) in con.execute("select report_nm from filing_index where pblntf_ty='B' and replace(report_nm,' ','') like '%전환사채권발행결정%'"):
        m = P.PREFIX.match(nm.strip())
        marks[m.group(0).strip() if m else ""] += 1
    res["issue_marks"] = dict(marks.most_common())
    print("발행결정 머리표", marks.most_common(12))

    # 2) 실측자 규칙 다시 돌리기 + x_ 로 걸러진 것 가운데 CB 사건처럼 보이는 제목
    xs = Counter(); cb_other = Counter(); kinds = Counter()
    for ty, nm in con.execute("select pblntf_ty, report_nm from filing_index where " + P.like_any(P.TASK_KW)):
        base, _ = P.norm_title(nm)
        k = P.classify(base)
        kinds[k] += 1
        if k and k.startswith("x_") and "전환사채" in base:
            xs[(k, ty, P.strip_round(base))] += 1
        if k and k.startswith("cb_other"):
            cb_other[(ty, P.strip_round(base))] += 1
    res["kinds_rerun"] = {str(k): v for k, v in kinds.most_common()}
    print("규칙 재실행 합", sum(kinds.values()), {str(k): v for k, v in kinds.most_common()})
    print("-- x_ 로 빠졌지만 제목에 '전환사채'가 있는 것(위 25)")
    for (k, ty, b), n in xs.most_common(25):
        print("  ", k, ty, n, b[:90])
    res["x_with_cb"] = [[k, ty, b, n] for (k, ty, b), n in xs.most_common(60)]
    res["x_with_cb_total"] = sum(xs.values())
    print("  합", sum(xs.values()))
    print("-- cb_other 위 25")
    for (ty, b), n in cb_other.most_common(25):
        print("  ", ty, n, b[:90])
    res["cb_other_top"] = [[ty, b, n] for (ty, b), n in cb_other.most_common(40)]

    # 3) 과제 열쇠말 밖의 제목 변형(빠질 수 있는 것)
    var = {}
    for kw in ["CB", "전환권", "전환가격", "사채취득", "사채권취득", "조기상환", "만기전", "사채소각", "사채상환", "사채만기",
               "풋옵션", "콜옵션", "매도청구권", "전환사모사채", "해외전환", "발행결과", "납입"]:
        c = Counter()
        for ty, nm in con.execute("select pblntf_ty, report_nm from filing_index where report_nm like ?", ("%" + kw + "%",)):
            base, _ = P.norm_title(nm)
            if P.classify(base) is None or not any(k.replace(" ", "") in base for k in P.TASK_KW):
                c[(ty, P.strip_round(base), P.classify(base))] += 1
        var[kw] = [[ty, b, str(k), n] for (ty, b, k), n in c.most_common(12)]
        print("== 변형 '%s' (과제 열쇠말 밖 또는 규칙 밖) 합 %d" % (kw, sum(c.values())))
        for (ty, b, k), n in c.most_common(8):
            print("    ", ty, n, k, b[:100])
    res["variants"] = var

    # 4) 같은 사건이 두 서식으로: 새 서식(B 자기전환사채만기전취득결정) vs 옛 거래소 서식(I) — 같은 회사 ±3일
    newf = con.execute("""select corp_code, rcept_dt, pblntf_ty, report_nm from filing_index
                          where replace(report_nm,' ','') like '%자기전환사채만기전취득결정%'""").fetchall()
    oldf = defaultdict(list)
    for cc, dt in con.execute("""select corp_code, rcept_dt from filing_index where pblntf_ty='I'
                                 and replace(report_nm,' ','') like '%전환사채(해외전환사채포함)발행후만기전사채취득%'"""):
        oldf[cc].append(dt)

    def d(s):
        return date(int(s[:4]), int(s[4:6]), int(s[6:]))
    n_new_orig = 0; dup = 0; ty_new = Counter()
    for cc, dt, ty, nm in newf:
        ty_new[ty] += 1
        if is_corr(nm) or ty != "B":
            continue
        n_new_orig += 1
        if any(abs((d(x) - d(dt)).days) <= 3 for x in oldf.get(cc, [])):
            dup += 1
    res["dup_buyback_two_forms"] = {"new_form_by_ty": dict(ty_new), "new_B_orig": n_new_orig, "has_old_form_within_3d": dup}
    print("만기 전 취득 새 서식", dict(ty_new), "B 원공시", n_new_orig, "그중 ±3일 안에 옛 거래소 서식도 있음", dup)
    # 옛 서식 2025~2026 가운데 ±3일 안에 새 서식이 같이 있는 비율
    newby = defaultdict(list)
    for cc, dt, ty, nm in newf:
        newby[cc].append(dt)
    o25 = [(cc, dt) for cc, v in oldf.items() for dt in v if dt >= "20250101"]
    both = sum(1 for cc, dt in o25 if any(abs((d(x) - d(dt)).days) <= 3 for x in newby.get(cc, [])))
    res["old_form_2025on"] = {"n": len(o25), "with_new_form_3d": both}
    print("옛 서식 2025~ 행", len(o25), "±3일 안에 새 서식도 있음", both)

    # 재매각: 새 서식(B) vs 자율공시(I) 같은 회사 ±3일
    rs_new = con.execute("select corp_code, rcept_dt from filing_index where pblntf_ty='B' and replace(report_nm,' ','') like '%자기전환사채매도결정%'").fetchall()
    rs_free = defaultdict(list)
    for cc, dt, nm in con.execute("select corp_code, rcept_dt, report_nm from filing_index where pblntf_ty='I' and report_nm like '%전환사채%' and (report_nm like '%재매각%' or report_nm like '%매도%' or report_nm like '%처분%')"):
        rs_free[cc].append(dt)
    b2 = sum(1 for cc, dt in rs_new if any(abs((d(x) - d(dt)).days) <= 3 for x in rs_free.get(cc, [])))
    res["dup_resale_two_forms"] = {"new_B_rows": len(rs_new), "with_free_3d": b2}
    print("재매각 새 서식 B 행", len(rs_new), "±3일 안에 자율공시도", b2)

    # 5) 코스피 전환청구: 코스닥 서식 '전환청구권행사'의 시장 구분·연도
    rows = con.execute("""select corp_cls, substr(rcept_dt,1,4), count(*) from filing_index where pblntf_ty='I'
                          and replace(report_nm,' ','') like '%전환청구권행사%' and replace(report_nm,' ','') not like '%ㆍ%' group by 1,2""").fetchall()
    t = defaultdict(dict)
    for c, y, n in rows:
        t[c][y] = n
    res["convert_by_cls_year"] = t
    for c in t:
        print("전환청구(코스닥 서식)", c, sum(t[c].values()), dict(sorted(t[c].items())))
    rows = con.execute("""select corp_cls, substr(rcept_dt,1,4), count(*) from filing_index where pblntf_ty='I'
                          and replace(report_nm,' ','') like '%전환가액의조정%' group by 1,2""").fetchall()
    t2 = defaultdict(dict)
    for c, y, n in rows:
        t2[c][y] = n
    for c in t2:
        print("전환가액의조정", c, sum(t2[c].values()), dict(sorted(t2[c].items())))
    res["refix_by_cls_year"] = t2
    # 2016년 달별(낮은 이유) — 코스닥 전환가액의조정 · 만기전취득
    for nmk, pat in [("전환가액의조정", "%전환가액의조정%"), ("만기전취득(옛)", "%전환사채(해외전환사채포함)발행후만기전사채취득%"),
                     ("전환청구권행사", "%전환청구권행사%")]:
        m = con.execute("""select substr(rcept_dt,1,6), count(*) from filing_index where pblntf_ty='I' and replace(report_nm,' ','') like ?
                           and rcept_dt between '20160101' and '20170630' group by 1 order by 1""", (pat,)).fetchall()
        print("달별", nmk, m)
        res["monthly_" + nmk] = m
    # I 종류 전체 달별 건수 2016(색인 자체가 덜 찬 것인지)
    m = con.execute("select substr(rcept_dt,1,6), count(*) from filing_index where pblntf_ty='I' and rcept_dt between '20160101' and '20170630' group by 1 order by 1").fetchall()
    print("I 전체 달별", m)
    res["monthly_I_all"] = m

    # 6) 겹침 창: 2023-06~2026-11 · B · 원공시 · '전환사채'
    tot = 0; non = 0; kk = Counter()
    for (nm,) in con.execute("select report_nm from filing_index where pblntf_ty='B' and rcept_dt between '20230601' and '20261130' and report_nm like '%전환사채%'"):
        if is_corr(nm):
            continue
        base, _ = P.norm_title(nm)
        tot += 1
        isissue = "전환사채권발행결정" in base
        kk[P.classify(base)] += 1
        non += 0 if isissue else 1
    res["overlap_window"] = {"n": tot, "non_issue": non, "pct": round(100 * non / max(tot, 1), 1), "kinds": {str(k): v for k, v in kk.items()}}
    print("겹침 창 B 원공시 '전환사채'", tot, "발행 아님", non, res["overlap_window"]["pct"], dict(kk))
    # 상장사만(E 제외)
    tot2 = non2 = 0
    for nm, cls in con.execute("select report_nm, corp_cls from filing_index where pblntf_ty='B' and rcept_dt between '20230601' and '20261130' and report_nm like '%전환사채%'"):
        if is_corr(nm) or cls not in ("Y", "K"):
            continue
        tot2 += 1; non2 += 0 if "전환사채권발행결정" in P.norm_title(nm)[0] else 1
    res["overlap_window_listed"] = {"n": tot2, "non_issue": non2, "pct": round(100 * non2 / max(tot2, 1), 1)}
    print("  상장(Y·K)만", tot2, non2, res["overlap_window_listed"]["pct"])
    save("idx", res)


def stage_idx2():
    con = ro()
    res = {}

    def d(s):
        return date(int(s[:4]), int(s[4:6]), int(s[6:]))
    # (a) cb_issue 로 분류됐지만 B '전환사채권발행결정'이 아닌 제목
    c = Counter()
    for ty, nm in con.execute("select pblntf_ty, report_nm from filing_index where " + P.like_any(P.TASK_KW)):
        base, _ = P.norm_title(nm)
        if P.classify(base) == "cb_issue" and not (ty == "B" and "전환사채권발행결정" in base):
            c[(ty, P.strip_round(base))] += 1
    res["cb_issue_nonstandard"] = {"n": sum(c.values()), "top": [[ty, b, n] for (ty, b), n in c.most_common(25)]}
    print("(a) cb_issue 인데 B 표준 제목이 아닌 행", sum(c.values()))
    for (ty, b), n in c.most_common(25):
        print("    ", ty, n, b[:110])
    # (b) 과제 열쇠말(전환사채 등)이 없어 집계에서 빠진 CB 사건 제목 — 'CB' 약어 등
    c = Counter(); ex = defaultdict(Counter)
    for ty, nm in con.execute("select pblntf_ty, report_nm from filing_index where report_nm like '%CB%' or report_nm like '%사채%' or report_nm like '%전환%'"):
        base, _ = P.norm_title(nm)
        if any(k.replace(" ", "") in base for k in P.TASK_KW):
            continue
        k = P.classify(base)
        if k and k.startswith("cb_"):
            c[k] += 1; ex[k][P.strip_round(base)] += 1
    res["cb_kind_without_task_kw"] = dict(c)
    print("(b) 규칙은 cb_* 인데 과제 열쇠말이 없어 표에서 빠진 행", dict(c))
    for k in ex:
        print("    ", k, ex[k].most_common(4))
    # 'CB' 약어가 든 제목 중 규칙 밖(None) — 무엇인가
    c2 = Counter()
    for ty, nm in con.execute("select pblntf_ty, report_nm from filing_index where report_nm like '%CB%'"):
        base, _ = P.norm_title(nm)
        if P.classify(base) is None:
            c2[re.sub(r"\(.*$", "", base)] += 1
    res["CB_abbrev_unclassified"] = dict(c2.most_common(15))
    print("    'CB' 약어 제목 가운데 규칙 밖:", c2.most_common(10))
    # 증권발행결과(자율공시) 계열 — 회차/CB/전환사채가 든 것
    n_all = con.execute("select count(*) from filing_index where pblntf_ty='I' and replace(report_nm,' ','') like '%증권발행결과(자율공시)%'").fetchone()[0]
    n_cb = con.execute("""select count(*) from filing_index where pblntf_ty='I' and replace(report_nm,' ','') like '%증권발행결과(자율공시)%'
                          and (report_nm like '%CB%' or report_nm like '%전환사채%')""").fetchone()[0]
    n_round = con.execute("""select count(*) from filing_index where pblntf_ty='I' and replace(report_nm,' ','') like '%증권발행결과(자율공시)%'
                          and report_nm like '%회차%'""").fetchone()[0]
    yr = con.execute("""select substr(rcept_dt,1,4), count(*) from filing_index where pblntf_ty='I' and replace(report_nm,' ','') like '%증권발행결과(자율공시)%' group by 1""").fetchall()
    res["issue_result_free"] = {"all": n_all, "with_CB_or_전환사채": n_cb, "with_회차": n_round, "by_year": yr}
    print("    증권발행결과(자율공시) 전체", n_all, "· CB/전환사채 든 것", n_cb, "· 회차 든 것", n_round, yr)
    # (c) 만기 전 취득: 새 서식(B) 원공시와 옛 서식(I)이 같은 회사에서 ±N일
    newf = [(cc, dt) for cc, dt, nm in con.execute("""select corp_code, rcept_dt, report_nm from filing_index where pblntf_ty='B'
                 and replace(report_nm,' ','') like '%자기전환사채만기전취득결정%'""") if not is_corr(nm)]
    oldf = defaultdict(list)
    for cc, dt in con.execute("""select corp_code, rcept_dt from filing_index where pblntf_ty='I'
                                 and replace(report_nm,' ','') like '%전환사채(해외전환사채포함)발행후만기전사채취득%' and rcept_dt>='20241101'"""):
        oldf[cc].append(dt)
    out = {}
    for w in (0, 3, 10, 30, 60):
        out[w] = sum(1 for cc, dt in newf if any(0 <= (d(x) - d(dt)).days <= w for x in oldf.get(cc, [])))
    cls_new = Counter(r[0] for r in con.execute("""select corp_cls from filing_index where pblntf_ty='B'
                 and replace(report_nm,' ','') like '%자기전환사채만기전취득결정%' and report_nm not like '%정정%'"""))
    k_new = [(cc, dt) for cc, dt in newf]
    corp_both = len({cc for cc, _ in newf} & set(oldf))
    res["buyback_two_forms"] = {"new_B_orig": len(newf), "old_follows_within_days": out, "new_cls": dict(cls_new),
                                "corps_new": len({cc for cc, _ in newf}), "corps_in_both": corp_both}
    print("(c) 새 서식 B 원공시", len(newf), dict(cls_new), "· 옛 서식이 0~N일 뒤 같은 회사에:", out, "· 두 서식 다 낸 회사", corp_both, "/", len({cc for cc, _ in newf}))
    # 2025~ 옛 서식을 내는 회사의 시장
    print("    옛 서식 2025~ 시장", con.execute("""select corp_cls, count(*) from filing_index where pblntf_ty='I'
                 and replace(report_nm,' ','') like '%전환사채(해외전환사채포함)발행후만기전사채취득%' and rcept_dt>='20250101' group by 1""").fetchall())
    # (d) 겹침 창에서 '전환사채'가 든 B 원공시 가운데 cb_issue 로 간 비표준 제목
    c3 = Counter()
    for (nm,) in con.execute("select report_nm from filing_index where pblntf_ty='B' and rcept_dt between '20230601' and '20261130' and report_nm like '%전환사채%'"):
        base, _ = P.norm_title(nm)
        if not is_corr(nm) and "전환사채권발행결정" not in base:
            c3[(P.classify(base), P.strip_round(base))] += 1
    res["overlap_nonissue_titles"] = [[str(k), b, n] for (k, b), n in c3.most_common(12)]
    print("(d) 겹침 창 · 발행결정 글자가 없는 B 원공시 제목:")
    for (k, b), n in c3.most_common(12):
        print("    ", n, k, b[:100])
    # (e) 상폐(E) 회사 몫 — 사건 종류별 · 원공시
    for nmk, ty, pat in [("발행결정", "B", "%전환사채권발행결정%"), ("전환가액의조정", "I", "%전환가액의조정%"), ("전환청구권행사", "I", "%전환청구권행사%")]:
        r = con.execute("select corp_cls, count(*) from filing_index where pblntf_ty=? and replace(report_nm,' ','') like ? and report_nm not like '%정정%' group by 1", (ty, pat)).fetchall()
        tot = sum(x[1] for x in r)
        print("(e)", nmk, "원공시 시장", {a: "%d(%.0f%%)" % (b, 100 * b / tot) for a, b in r})
        res["cls_orig_" + nmk] = r
    # (f) 같은 회사·같은 날 전환가액의조정 원공시가 둘 이상(회차별로 따로 냄 → 사건 수 ≠ 행 수)
    r = con.execute("""select n, count(*) from (select corp_code, rcept_dt, count(*) n from filing_index where pblntf_ty='I'
                       and replace(report_nm,' ','') like '%전환가액의조정%' and report_nm not like '%정정%' group by 1,2) group by 1""").fetchall()
    print("(f) 전환가액의조정 원공시 — (회사,날) 묶음 크기 분포", r)
    res["refix_same_day"] = r
    r = con.execute("""select n, count(*) from (select corp_code, rcept_dt, count(*) n from filing_index where pblntf_ty='B'
                       and replace(report_nm,' ','') like '%전환사채권발행결정%' and report_nm not like '%정정%' group by 1,2) group by 1""").fetchall()
    print("    발행결정 원공시 — (회사,날) 묶음 크기 분포", r)
    res["issue_same_day"] = r
    save("idx2", res)


# ───────────────────────── 구조화 API: 새 회사 5곳 ─────────────────────────
def stage_struct():
    con = ro()
    rows = con.execute("""select corp_code, corp_name, corp_cls, min(rcept_dt), max(rcept_dt), count(*),
                                 sum(case when report_nm like '%정정%' then 1 else 0 end)
                          from filing_index where pblntf_ty='B' and replace(report_nm,' ','') like '%전환사채권발행결정%'
                          group by corp_code""").fetchall()
    cand = sorted(r for r in rows if r[0] not in PROBE_CORPS and r[3][:4] in ("2016", "2017") and 3 <= r[5] <= 14)
    rng = random.Random(SEED); rng.shuffle(cand)
    pick = [r for r in cand if r[2] == "E"][:2] + [r for r in cand if r[2] == "K"][:2] + [r for r in cand if r[2] == "Y"][:1]
    out = []; tot = tot16 = totcorr = 0
    for cc, nm, cls, d0, d1, n, ncorr in pick:
        p = RAW / ("cvbd_%s.json" % cc)
        if p.exists():
            js = json.loads(p.read_text(encoding="utf-8"))
        else:
            js = kr_dart.api("cvbdIsDecsn", corp_code=cc, bgn_de="20160101", end_de="20261227")
            p.write_text(json.dumps(js, ensure_ascii=False), encoding="utf-8")
        lst = js.get("list") or []
        idx = con.execute("""select rcept_no, report_nm from filing_index where corp_code=? and pblntf_ty='B'
                             and replace(report_nm,' ','') like '%전환사채권발행결정%' order by rcept_no""", (cc,)).fetchall()
        idx_corr = {r[0] for r in idx if is_corr(r[1])}; idx_all = {r[0] for r in idx}
        api_no = [it["rcept_no"] for it in lst]
        rounds = Counter((it.get("bd_tm"), it.get("bddd")) for it in lst)
        o = {"corp": nm, "cls": cls, "status": js.get("status"), "api_rows": len(lst),
             "api_1617": sum(1 for x in api_no if x[:4] in ("2016", "2017")),
             "idx_orig": len(idx_all) - len(idx_corr), "idx_corr": len(idx_corr),
             "api_rows_corr": sum(1 for x in api_no if x in idx_corr), "api_not_in_idx": sum(1 for x in api_no if x not in idx_all),
             "idx_orig_not_in_api": len((idx_all - set(api_no)) - idx_corr), "idx_corr_not_in_api": len((idx_all - set(api_no)) & idx_corr),
             "dup_round_rows": sum(v - 1 for v in rounds.values() if v > 1),
             "api_rcept": api_no, "idx": [[r[0], r[1]] for r in idx]}
        out.append(o); tot += len(lst); tot16 += o["api_1617"]; totcorr += o["api_rows_corr"]
        print(nm, cls, js.get("status"), {k: v for k, v in o.items() if k not in ("api_rcept", "idx", "corp", "cls", "status")})
        for r in idx:
            print("     ", r[0], "API" if r[0] in api_no else "   ", r[1])
    print("합: API 행", tot, "2016~17", tot16, "정정본 행", totcorr, "| 호출 누계", kr_dart.used())
    save("struct", {"companies": out, "api_rows": tot, "api_rows_1617": tot16, "api_rows_corr": totcorr})


# ───────────────────────── 원문 파서: 새 표본 ─────────────────────────
def pick(con, where_ty, like, n, years=None, corr=False, extra_ok=None, seed=0):
    rows = []
    for no, nm, cls, rn, dt in con.execute(
            "select rcept_no, corp_name, corp_cls, report_nm, rcept_dt from filing_index where pblntf_ty=? and replace(report_nm,' ','') like ? order by rcept_no",
            (where_ty, like)):
        if no in USED_BY_PROBE or is_corr(rn) != corr:
            continue
        if years and dt[:4] not in years:
            continue
        if extra_ok and not extra_ok(rn):
            continue
        rows.append((no, nm, cls, rn, dt))
    rng = random.Random(SEED + seed); rng.shuffle(rows)
    # 회사가 겹치지 않게
    seen = set(); out = []
    for r in rows:
        if r[1] in seen:
            continue
        seen.add(r[1]); out.append(r)
        if len(out) >= n:
            break
    return out


def stage_docs():
    con = ro()
    res = {}
    plan = [
        ("refix_1617", "I", "%전환가액의조정%", 5, ("2016", "2017"), False, P.parse_refix, ["before", "after", "reason"], lambda rn: "ㆍ" not in rn),
        ("refix_1826", "I", "%전환가액의조정%", 5, ("2019", "2021", "2023", "2025", "2026"), False, P.parse_refix, ["before", "after", "reason"], lambda rn: "ㆍ" not in rn),
        ("refix_kospi", "I", "%전환가액ㆍ신주인수권행사가액ㆍ교환가액의조정%", 4, None, False, P.parse_refix, ["before", "after", "reason"], None),
        ("conv_1617", "I", "%전환청구권행사%", 5, ("2016", "2017"), False, P.parse_conv, ["shares", "pct", "list_dt"], lambda rn: "ㆍ" not in rn),
        ("conv_1826", "I", "%전환청구권행사%", 4, ("2018", "2020", "2022", "2024", "2026"), False, P.parse_conv, ["shares", "pct", "list_dt"], lambda rn: "ㆍ" not in rn),
        ("conv_kospi", "I", "%전환청구권ㆍ신주인수권ㆍ교환청구권행사%", 3, None, False, P.parse_conv, ["shares", "pct", "list_dt"], None),
        ("buyback_1617", "I", "%전환사채(해외전환사채포함)발행후만기전사채취득%", 4, ("2016", "2017"), False, P.parse_buyback, ["face", "acq_dt", "why", "plan"], None),
        ("buyback_1826", "I", "%전환사채(해외전환사채포함)발행후만기전사채취득%", 6, ("2018", "2020", "2022", "2024", "2025", "2026"), False, P.parse_buyback, ["face", "acq_dt", "why", "plan"], None),
        ("issue_1617", "B", "%전환사채권발행결정%", 6, ("2016", "2017"), False, P.parse_issue, ["round", "amount", "price", "pay_dt", "conv_from"], None),
        ("issue_1826", "B", "%전환사채권발행결정%", 8, ("2018", "2019", "2020", "2021", "2022", "2023", "2024", "2025", "2026"), False, P.parse_issue, ["round", "amount", "price", "pay_dt", "conv_from"], None),
        ("refix_corr", "I", "%전환가액의조정%", 2, None, True, P.parse_refix, ["before", "after", "reason"], None),
        ("conv_corr", "I", "%전환청구권행사%", 3, None, True, P.parse_conv, ["shares", "pct", "list_dt"], None),
        ("issue_corr", "B", "%전환사채권발행결정%", 3, None, True, P.parse_issue, ["round", "amount", "price", "pay_dt", "conv_from"], None),
    ]
    stop = False
    for i, (name, ty, like, n, years, corr, parser, need, ok) in enumerate(plan):
        rows = pick(con, ty, like, n, years, corr, ok, seed=i)
        out = []
        for no, nm, cls, rn, dt in rows:
            try:
                f = doc(no)
            except kr_dart.BudgetError as e:
                print("예산 끝:", e); stop = True; break
            t = P.doc_text(f)
            p = parser(t) if t else {}
            good = bool(t) and all(p.get(k) is not None for k in need)
            out.append({"rcept_no": no, "corp": nm, "cls": cls, "title": rn, "dt": dt, "chars": len(t), "ok": good, **p})
            print(name, dt, no, nm, cls, "OK" if good else "FAIL", {k: v for k, v in p.items() if k not in ("reason_raw", "why_raw")})
        res[name] = {"n": len(out), "ok": sum(1 for r in out if r["ok"]), "empty": sum(1 for r in out if r["chars"] == 0), "rows": out}
        print("  →", name, res[name]["ok"], "/", res[name]["n"], "빈 원문", res[name]["empty"])
        if stop:
            break
    save("docs", res)
    print("호출 누계", kr_dart.used())


def stage_extra():
    """(1) 정정 공시로 낸 '발행 철회'(중앙첨단소재 20191107000335)를 구조화 API 가 어떻게 주는가  (2) 발행결정 정정본 5건 더 — 철회·전 항목 '-' 비율."""
    con = ro()
    cc = con.execute("select corp_code from filing_index where rcept_no='20191107000335'").fetchone()[0]
    p = RAW / ("cvbd_%s.json" % cc)
    if p.exists():
        js = json.loads(p.read_text(encoding="utf-8"))
    else:
        js = kr_dart.api("cvbdIsDecsn", corp_code=cc, bgn_de="20160101", end_de="20261227")
        p.write_text(json.dumps(js, ensure_ascii=False), encoding="utf-8")
    idx = con.execute("""select rcept_no, report_nm from filing_index where corp_code=? and pblntf_ty='B'
                         and replace(report_nm,' ','') like '%전환사채권발행결정%' order by rcept_no""", (cc,)).fetchall()
    api = {it["rcept_no"]: it for it in (js.get("list") or [])}
    print("중앙첨단소재 API 행", len(api), "색인", len(idx))
    for no, nm in idx:
        it = api.get(no)
        print("   ", no, nm[:40], "| API:", (it.get("bd_tm"), it.get("bd_fta"), it.get("cv_prc"), it.get("pymd"), it.get("bddd")) if it else "없음")
    rows = pick(con, "B", "%전환사채권발행결정%", 8, None, True, None, seed=12)     # seed 12 = docs 단계 issue_corr 와 같은 순서 → 앞 3건은 캐시
    out = []
    for no, nm, cls, rn, dt in rows:
        try:
            t = P.doc_text(doc(no))
        except kr_dart.BudgetError as e:
            print("예산 끝:", e); break
        q = P.parse_issue(t)
        m = re.search(r"최초제출일\s*[:：]?\s*(\d{4})\D+(\d{1,2})\D+(\d{1,2})", t)
        first = "%s%02d%02d" % (m.group(1), int(m.group(2)), int(m.group(3))) if m else None
        wd = bool(re.search(r"철회|취소|미납입|불성립", t[:1500]))
        allblank = q["amount"] is None and q["price"] is None
        out.append({"rcept_no": no, "corp": nm, "dt": dt, "first_filed": first, "withdraw_words_in_head": wd, "all_blank": allblank, **q})
        print("   정정본", dt, no, nm, rn[:12], "최초제출", first, "| 철회 글귀", wd, "| 값 비어 있음", allblank, q)
    save("extra", {"withdraw_corr_api": {"api_rows": len(api), "idx": [[a, b, a in api] for a, b in idx],
                                         "api_row_for_withdrawn": api.get("20191107000335")}, "issue_corr_docs": out})
    print("호출 누계", kr_dart.used())


def stage_show():
    no = sys.argv[2]; n = int(sys.argv[3]) if len(sys.argv) > 3 else 70
    p = RAW / ("doc_%s.json" % no)
    if not p.exists():
        print("캐시 없음 — 받지 않는다"); return
    t = P.doc_text(json.loads(p.read_text(encoding="utf-8")))
    ls = t.split("\n")
    print("\n".join(l[:260] for l in ls[:n]))
    print("...(%d 줄 · %d 자)" % (len(ls), len(t)))


if __name__ == "__main__":
    st = sys.argv[1] if len(sys.argv) > 1 else "idx"
    {"idx": stage_idx, "idx2": stage_idx2, "struct": stage_struct, "docs": stage_docs, "extra": stage_extra, "show": stage_show}[st]()
