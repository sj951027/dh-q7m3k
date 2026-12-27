# -*- coding: utf-8 -*-
"""probe_retire.py — kr_events_20261227 · 축 '자기주식 소각 결정' 실측 (연구용 · 2026-12-27)

수익률·주가는 보지 않는다. 사건 수·연도 분포·원문 파싱 성공률·오분류만 센다.
DART 는 kr_dart 로만 부르고(tag=probe_retire · 예산 220), 받은 것은 raw/probe_retire/ 에 남겨 다시 돌릴 때 호출이 0이다.

단계:
  python -X utf8 probe_retire.py api      # (3) 구조화 API tsstkAqDecsn · crDecsn — 취득 목적 칸 · 2016 년분 · 회사당 1회
  python -X utf8 probe_retire.py titles   # (1) 색인(filing_index)에서 제목 '소각' 연도·달·시장별 건수
  python -X utf8 probe_retire.py docs     # (2)(4)(5) 원문 표본 40건 안팎 파싱
  python -X utf8 probe_retire.py report   # out_probe_retire.json 로 묶기
"""
import os
import sys
import json
import re
import sqlite3
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["KR_DART_TAG"] = "probe_retire"
os.environ["KR_DART_BUDGET"] = "220"
import kr_dart  # noqa: E402

RAW = HERE / "raw" / "probe_retire"
RAW.mkdir(parents=True, exist_ok=True)
OUT = HERE / "out_probe_retire.json"
DB = HERE / "kr_events_pilot.db"
SEED = 20261227
SAMPLE_YEARS = ["2016", "2019", "2022", "2024", "2026"]
PER_YEAR = 8
PER_YEAR2 = 12


def ro():
    return sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)


def load_out():
    return json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}


def save_out(key, val):
    o = load_out()
    o[key] = val
    OUT.write_text(json.dumps(o, ensure_ascii=False, indent=1), encoding="utf-8")


def cached_api(name, **params):
    fn = RAW / ("%s_%s.json" % (name, "_".join("%s" % v for v in params.values())))
    if fn.exists():
        return json.loads(fn.read_text(encoding="utf-8"))
    js = kr_dart.api(name, **params)
    fn.write_text(json.dumps(js, ensure_ascii=False), encoding="utf-8")
    return js


def cached_doc(rcept_no):
    fn = RAW / ("doc_%s.json" % rcept_no)
    if fn.exists():
        return json.loads(fn.read_text(encoding="utf-8"))
    files = kr_dart.document(rcept_no)
    fn.write_text(json.dumps(files, ensure_ascii=False), encoding="utf-8")
    return files


# ---------------------------------------------------------------- (3) 구조화 API
API_CORPS = [("00126380", "삼성전자"), ("00121932", "미원상사"), ("00580199", "메디톡스"),
             ("00106641", "기아"), ("00164742", "현대자동차"), ("00390365", "토비스"),
             ("01029394", "에코마케팅(E)")]


def stage_api():
    res = {"corps": [], "notes": []}
    con = ro()
    scan_max = con.execute("SELECT MAX(end) FROM scan_done WHERE pblntf_ty='B'").fetchone()[0]
    for cc, nm in API_CORPS:
        js = cached_api("tsstkAqDecsn", corp_code=cc, bgn_de="20160101", end_de="20261227")
        rows = js.get("list") or []
        yrs = {}
        pp = {}
        for r in rows:
            y = r["rcept_no"][:4]
            yrs[y] = yrs.get(y, 0) + 1
            k = (r.get("aq_pp") or "").strip()
            pp[k] = pp.get(k, 0) + 1
        # 색인(B 제목)과 대조 — 스캔이 끝난 범위 안에서만
        idx = [x[0] for x in con.execute(
            "SELECT rcept_no FROM filing_index WHERE corp_code=? AND report_nm LIKE '%자기주식취득결정%' AND rcept_dt<=?", (cc, scan_max))]
        api_in = [r["rcept_no"] for r in rows if r["rcept_no"][:8] <= scan_max]
        res["corps"].append({
            "corp_code": cc, "name": nm, "status": js.get("status"), "n_rows": len(rows),
            "by_year": dict(sorted(yrs.items())), "aq_pp_values": pp,
            "n_retire_purpose": sum(v for k, v in pp.items() if "소각" in k),
            "fields": sorted(rows[0].keys()) if rows else [],
            "index_titles_in_scan": len(idx), "api_rows_in_scan": len(api_in),
            "api_not_in_index": sorted(set(api_in) - set(idx))[:5], "index_not_in_api": sorted(set(idx) - set(api_in))[:8],
            "n_index_not_in_api": len(set(idx) - set(api_in)),
            "first_row": rows[0] if rows else None,
        })
    # 회사 지정 없이 / 2015 이전 시작
    j1 = cached_api("tsstkAqDecsn", bgn_de="20240101", end_de="20240131")
    res["notes"].append({"no_corp_code": {"status": j1.get("status"), "message": j1.get("message")}})
    j2 = cached_api("tsstkAqDecsn", corp_code="00126380", bgn_de="20100101", end_de="20151231")
    res["notes"].append({"samsung_2010_2015": {"status": j2.get("status"), "message": j2.get("message"),
                                               "rcept": [r["rcept_no"] for r in (j2.get("list") or [])]}})
    # 감자결정 구조화 API(crDecsn) — 감자 방법·사유 칸이 있는가
    cr = con.execute("SELECT corp_code, corp_name, COUNT(*) FROM filing_index WHERE report_nm LIKE '%감자결정%' "
                     "AND rcept_dt>='2022' GROUP BY 1 ORDER BY 3 DESC LIMIT 3").fetchall()
    res["crDecsn"] = []
    for cc, nm, n in cr:
        js = cached_api("crDecsn", corp_code=cc, bgn_de="20160101", end_de="20261227")
        rows = js.get("list") or []
        res["crDecsn"].append({"corp_code": cc, "name": nm, "status": js.get("status"), "n_rows": len(rows),
                               "fields": sorted(rows[0].keys()) if rows else [],
                               "cr_mth": [r.get("cr_mth") for r in rows][:6], "cr_rs": [r.get("cr_rs") for r in rows][:6]})
    save_out("api", res)
    print(json.dumps(res, ensure_ascii=False, indent=1)[:6000])
    print("used", kr_dart.used())


# ---------------------------------------------------------------- (1) 제목 건수
def norm_title(t):
    """머리말([기재정정] 등)을 떼고 본 제목만."""
    pre = re.findall(r"^\s*((?:\[[^\]]+\])*)", t)[0]
    return pre, t[len(pre):].strip()


def title_class(t):
    """제목 → (종류, 원/정정/기타 머리말). 제목 끝에 공백이 붙어 오는 서식이 있다 — 공백을 없애고 본다."""
    pre, base = norm_title(t)
    b = re.sub(r"\s+", "", base)
    if "소각" not in b:
        return None
    sub = "자회사" in b or "종속회사" in b
    if b.startswith("주식소각결정") and not sub:
        kind = "retire_decision_rcps_suffix" if ("상환" in b or "우선주" in b) else "retire_decision"
    elif b.startswith("주식소각결정") and sub:
        kind = "retire_decision_subsidiary"
    elif "사채" in b or "신주인수권" in b:
        kind = "other_bond_retire"          # CB·BW 소각 — 이 축이 아니다(CB 축)
    elif "상환" in b and "우선주" in b:
        kind = "other_rcps"
    else:
        kind = "other_retire_title"
    return kind, ("corr" if "정정" in pre else ("other_prefix" if pre else "orig"))


def stage_titles():
    con = ro()
    scans = {t: (n, a, b) for t, n, a, b in con.execute("SELECT pblntf_ty, COUNT(*), MIN(bgn), MAX(end) FROM scan_done GROUP BY 1")}
    rows = con.execute("SELECT rcept_no, pblntf_ty, corp_code, corp_name, stock_code, corp_cls, report_nm, rcept_dt "
                       "FROM filing_index WHERE report_nm LIKE '%소각%'").fetchall()
    raw_titles = {}
    by = {}
    by_cls = {}
    by_month = {}
    corps = set()
    dup_day = {}
    for rc, ty, cc, nm, sc, cls, t, dt in rows:
        raw_titles[(ty, t)] = raw_titles.get((ty, t), 0) + 1
        k = title_class(t)
        if not k:
            continue
        key = "%s|%s" % k
        y = dt[:4]
        by.setdefault(y, {}).setdefault(key, 0)
        by[y][key] += 1
        if k == ("retire_decision", "orig"):
            by_cls.setdefault(y, {}).setdefault(cls, 0)
            by_cls[y][cls] += 1
            by_month[dt[:6]] = by_month.get(dt[:6], 0) + 1
            corps.add(cc)
            dup_day[(cc, dt)] = dup_day.get((cc, dt), 0) + 1
    # ---- 같은 회사·같은 날 주요사항보고(B)와의 겹침 (K41 과 겹치는 범위 · 감자와 섞임)
    orig = [(rc, cc, dt, cls, t) for rc, ty, cc, nm, sc, cls, t, dt in rows if title_class(t) == ("retire_decision", "orig")]
    bmap = {}
    for cc, dt, t in con.execute("SELECT corp_code, rcept_dt, report_nm FROM filing_index WHERE pblntf_ty='B' AND "
                                 "(report_nm LIKE '%자기주식%' OR report_nm LIKE '%감자%')"):
        bmap.setdefault((cc, dt), []).append(re.sub(r"\s+", "", t))
    ov = {}
    for rc, cc, dt, cls, t in orig:
        y = dt[:4]
        b = bmap.get((cc, dt), [])
        tags = set()
        for x in b:
            if "자기주식취득결정" in x: tags.add("same_day_direct_buy")
            if "신탁계약체결" in x: tags.add("same_day_trust_sign")
            if "신탁계약해지" in x: tags.add("same_day_trust_end")
            if "자기주식처분" in x: tags.add("same_day_dispose")
            if "감자결정" in x: tags.add("same_day_capital_reduction")
        if not tags: tags.add("no_same_day_B_treasury")
        if dt >= "20230601" and dt <= "20261130" and (tags & {"same_day_direct_buy", "same_day_trust_sign"}):
            tags.add("in_K41_window_and_K41_type")
        if dt >= "20230601" and dt <= "20261130": tags.add("in_K41_window")
        for g in tags:
            ov.setdefault(g, {}).setdefault(y, 0); ov[g][y] += 1
            ov[g]["all"] = ov[g].get("all", 0) + 1
    # ---- 정정 사슬: 원공시 뒤 같은 회사의 [정정]주식소각결정까지 걸린 날 (소각 예정일이 뒤에 정해지는 흔적)
    from datetime import date as _d
    corr_rows = sorted((cc, dt) for rc, ty, cc, nm, sc, cls, t, dt in rows if title_class(t) == ("retire_decision", "corr"))
    o_by = {}
    for rc, cc, dt, cls, t in orig: o_by.setdefault(cc, []).append(dt)
    lags = []
    for cc, dt in corr_rows:
        prev = [x for x in o_by.get(cc, []) if x <= dt]
        if prev:
            a = max(prev); lags.append((_d(int(dt[:4]), int(dt[4:6]), int(dt[6:])) - _d(int(a[:4]), int(a[4:6]), int(a[6:]))).days)
    lags.sort()
    rm_flag = {}
    for rc, ty, cc, nm, sc, cls, t, dt in rows:
        pass
    rm_cnt = dict(con.execute("SELECT rm, COUNT(*) FROM filing_index WHERE pblntf_ty='I' AND replace(report_nm,' ','')='주식소각결정' GROUP BY 1").fetchall())
    kind_tot = {}
    for rc, ty, cc, nm, sc, cls, t, dt in rows:
        k = title_class(t)
        if k: kind_tot["%s|%s" % k] = kind_tot.get("%s|%s" % k, 0) + 1
    trailing = sum(1 for rc, ty, cc, nm, sc, cls, t, dt in rows if t != t.strip() or "  " in t)
    months = sorted(by_month.values())
    res = {
        "scan_done": scans,
        "raw_titles_top": sorted([[ty, t, n] for (ty, t), n in raw_titles.items()], key=lambda x: -x[2])[:40],
        "by_year": dict(sorted(by.items())),
        "orig_by_year_cls": dict(sorted(by_cls.items())),
        "orig_total": sum(by_month.values()), "orig_distinct_corps": len(corps),
        "orig_same_corp_same_day_extra": sum(v - 1 for v in dup_day.values() if v > 1),
        "orig_month_min_med_max": [months[0], months[len(months) // 2], months[-1]] if months else None,
        "orig_by_month": dict(sorted(by_month.items())),
        "kind_totals": kind_tot, "n_titles_with_retire_word": len(rows), "n_titles_with_padding_spaces": trailing,
        "orig_rm_flag": rm_cnt,
        "same_day_B_overlap": ov,
        "corr_lag_days": {"n": len(lags), "p25": lags[len(lags) // 4] if lags else None, "median": lags[len(lags) // 2] if lags else None,
                          "p75": lags[3 * len(lags) // 4] if lags else None, "max": lags[-1] if lags else None,
                          "n_corr_without_prior_orig_in_window": len(corr_rows) - len(lags)},
    }
    save_out("titles", res)
    print(json.dumps({k: v for k, v in res.items() if k != "orig_by_month"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    st = sys.argv[1] if len(sys.argv) > 1 else "report"
    if st == "api":
        stage_api()
    elif st == "titles":
        stage_titles()
    elif st == "docs":
        from probe_retire_docs import stage_docs
        stage_docs()
    else:
        print(json.dumps(load_out(), ensure_ascii=False, indent=1)[:3000])
