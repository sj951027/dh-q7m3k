# -*- coding: utf-8 -*-
"""probe_lockup.py — 보호예수(의무보유) 해제 축 실측 정리 (tag probe_lockup · 2026-12-27)

재현 순서(웹 요청은 lockup_web.py 가 사이트별 상한·1.2초 간격·기록을 지킨다 — SEIBro 40회 상한):
  1) probe_lockup_s1.py            robots · 모바일 해제물량 화면
  2) probe_lockup_s2.py <url> ...  PC 메뉴(menuContents.xml) · 화면 정의(BIP_CNTS01045V.xml)
  3) probe_lockup_s3.py            내부 요청 재현(2016-01)
  4) probe_lockup_s4.py 20160101 20161231 1 cnt    한 해를 한 번에
  5) probe_lockup_s5.py            2017~2026 + 미래 + 등록일 기준
  6) probe_lockup_s6.py            가장 이른 날짜 · 등록일 기준 화면의 과거분
  7) probe_lockup_s7.py <검색어…>  공공데이터포털 검색
  8) probe_lockup_s8.py menu|search KIND 메뉴·제목 검색 / probe_lockup_s9.py KIND 의무보유현황(유가)
  9) probe_lockup_dart.py          DART 발행공시(C) 표본(예산 30 중 17 사용) · probe_lockup_idx.py 제목 색인 집계
 10) 이 파일                        raw/lockup/sb_list_*.xml 을 읽어 집계만(웹·DART 호출 0) -> out_probe_lockup.json
수익률·시세는 건드리지 않는다.
"""
import json, re, sqlite3, sys, statistics
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from lockup_seibro import parse_rows  # noqa

RAW = HERE / "raw" / "lockup"
out = {}

rows = []
for p in sorted(RAW.glob("sb_list_1_*_1_100000.xml")):
    rs = parse_rows(p.read_text(encoding="utf-8"))
    rows += rs
out["rows_total"] = len(rows)
LISTED = {"유가증권시장": "KOSPI", "코스닥시장": "KOSDAQ"}


def d(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


# 1) 파싱 성공률(핵심 칸)
need = ["SHOTN_ISIN", "REP_SECN_NM", "CALTOT_MART_TPCD", "FIRST_SAFEDP_DT", "RETURN_DT", "RETURN_QTY", "DUTY_SAFEDP_RACD"]
ok = 0
miss = Counter()
for r in rows:
    good = True
    for k in need:
        v = r.get(k, "")
        if not v or (k.endswith("_DT") and not re.fullmatch(r"\d{8}", v)) or (k == "RETURN_QTY" and not v.isdigit()):
            miss[k] += 1
            good = False
    ok += good
out["parse_ok"] = {"n": len(rows), "ok": ok, "pct": round(100 * ok / len(rows), 2), "missing_by_field": dict(miss)}
out["issu_qty_blank"] = sum(1 for r in rows if not r.get("ISSU_QTY"))
out["code_6digit"] = sum(1 for r in rows if re.fullmatch(r"[0-9A-Z]{6}", r.get("SHOTN_ISIN", "")))

# 2) 연도 x 시장
ym = defaultdict(Counter)
for r in rows:
    ym[r["RETURN_DT"][:4]][r["CALTOT_MART_TPCD"]] += 1
out["rows_by_year_market"] = {y: dict(c) for y, c in sorted(ym.items())}
out["market_total"] = dict(Counter(r["CALTOT_MART_TPCD"] for r in rows))
out["stock_kind_total"] = dict(Counter(r.get("SECN_KACD", "") for r in rows))
out["issu_form_total"] = dict(Counter(r.get("ISSU_FORM", "") for r in rows))
out["issu_form_2016"] = dict(Counter(r.get("ISSU_FORM", "") for r in rows if r["RETURN_DT"][:4] == "2016"))

# 3) 사유
out["reason_total"] = Counter(r["DUTY_SAFEDP_RACD"] for r in rows).most_common(40)
lst = [r for r in rows if r["CALTOT_MART_TPCD"] in LISTED]
out["reason_listed"] = Counter(r["DUTY_SAFEDP_RACD"] for r in lst).most_common(40)
out["rows_listed"] = len(lst)

# 4) 완전 중복 · 사건 단위(종목 x 반환일)
out["exact_dup_rows"] = len(rows) - len({json.dumps(r, sort_keys=True) for r in rows})
ev = defaultdict(list)
for r in lst:
    if r.get("SECN_KACD") == "보통주":
        ev[(r["SHOTN_ISIN"], r["RETURN_DT"])].append(r)
out["events_listed_common"] = len(ev)
ey = Counter(k[1][:4] for k in ev)
out["events_by_year"] = dict(sorted(ey.items()))
eym = defaultdict(Counter)
for k, v in ev.items():
    eym[k[1][:4]][LISTED[v[0]["CALTOT_MART_TPCD"]]] += 1
out["events_by_year_market"] = {y: dict(c) for y, c in sorted(eym.items())}
out["rows_per_event"] = dict(sorted(Counter(min(len(v), 6) for v in ev.values()).items()))
out["events_multi_reason"] = sum(1 for v in ev.values() if len({x["DUTY_SAFEDP_RACD"] for x in v}) > 1)

# 5) 규모: 반환주식수 합 / 총발행주식수(주의: 총발행주식수는 지금 값으로 보임 — 아래 6에서 확인)
ratio = []
for k, v in ev.items():
    q = sum(int(x["RETURN_QTY"]) for x in v)
    iq = [int(x["ISSU_QTY"]) for x in v if x.get("ISSU_QTY", "").isdigit() and int(x["ISSU_QTY"]) > 0]
    if iq:
        ratio.append((k, q / iq[0]))
rs_ = sorted(x for _, x in ratio)
def qt(p):
    return round(rs_[int(p * (len(rs_) - 1))], 4)
out["ratio_qty_over_issu(now)"] = {"n": len(rs_), "p10": qt(.1), "p25": qt(.25), "p50": qt(.5), "p75": qt(.75), "p90": qt(.9),
                                    "ge_1pct": sum(1 for x in rs_ if x >= .01), "ge_5pct": sum(1 for x in rs_ if x >= .05),
                                    "ge_10pct": sum(1 for x in rs_ if x >= .10), "gt_100pct": sum(1 for x in rs_ if x > 1)}
big = {k for k, x in ratio if x >= .05}
out["events_ge5pct_by_year"] = dict(sorted(Counter(k[1][:4] for k in big).items()))

# 6) 지금 값(스냅샷) 여부: 여러 해에 나오는 종목의 총발행주식수·이름이 해마다 같은가
by_code = defaultdict(lambda: defaultdict(set))
nm_code = defaultdict(set)
for r in lst:
    by_code[r["SHOTN_ISIN"]][r["RETURN_DT"][:4]].add(r.get("ISSU_QTY", ""))
    nm_code[r["SHOTN_ISIN"]].add(r["REP_SECN_NM"])
multi = {c: v for c, v in by_code.items() if len(v) >= 3}
const = sum(1 for c, v in multi.items() if len(set().union(*v.values())) == 1)
out["snapshot_check"] = {"codes_in_3plus_years": len(multi), "issu_qty_identical_all_years": const,
                         "codes_listed": len(by_code), "codes_with_2plus_names": sum(1 for v in nm_code.values() if len(v) > 1)}

# 7) 보유 기간(등록일 -> 반환일) 분포: 일정이 미리 정해지는가
gap = Counter()
gaps = []
for r in lst:
    try:
        g = (d(r["RETURN_DT"]) - d(r["FIRST_SAFEDP_DT"])).days
    except Exception:
        continue
    gaps.append(g)
    m = round(g / 30.44)
    gap["<1m" if g < 25 else "1m" if m <= 1 else "2~3m" if m <= 3 else "4~6m" if m <= 6 else "7~12m" if m <= 12
        else "13~24m" if m <= 24 else "25~36m" if m <= 36 else ">36m"] += 1
out["hold_gap_listed"] = {"n": len(gaps), "median_days": statistics.median(gaps), "buckets": dict(gap), "negative": sum(1 for g in gaps if g < 0)}
# 사유별 중앙 보유일
gr = defaultdict(list)
for r in lst:
    try:
        gr[r["DUTY_SAFEDP_RACD"]].append((d(r["RETURN_DT"]) - d(r["FIRST_SAFEDP_DT"])).days)
    except Exception:
        pass
out["hold_gap_by_reason"] = {k: {"n": len(v), "median": statistics.median(v),
                                 "exact_1y_or_6m_or_1m": sum(1 for g in v if any(abs(g - t) <= 3 for t in (30, 31, 91, 92, 182, 183, 365, 366, 730, 731, 1095, 1096)))}
                             for k, v in sorted(gr.items(), key=lambda kv: -len(kv[1]))[:15]}
# 잔량: 반환 뒤에도 남은 것(부분 반환) 비율
out["partial_return_rows_listed"] = sum(1 for r in lst if r.get("NRETURN_QTY", "0") not in ("", "0"))
# 요일(주말 반환?)
out["return_weekday_listed"] = dict(sorted(Counter(d(r["RETURN_DT"]).weekday() for r in lst).items()))

# 8) 미래(예정) · 등록일 기준 화면
fut = RAW / "sb_list_1_20261228_20271231_1_100000.xml"
out["future_return_rows(20261228~20271231)"] = len(parse_rows(fut.read_text(encoding="utf-8")))
reg = parse_rows((RAW / "sb_list_0_20261001_20261227_1_100000.xml").read_text(encoding="utf-8"))
out["reg_view_2026Q4"] = {"rows": len(reg), "with_return_dt": sum(1 for r in reg if r.get("RETURN_DT")),
                          "sample": reg[:3], "fields": sorted(reg[0].keys()) if reg else []}
last = max(r["RETURN_DT"] for r in rows)
out["latest_return_dt_seen"] = last

# 9) 상폐 회사가 남아 있는가: 2016~2017 반환 종목코드가 DART 제목 색인에서 corp_cls=E 로 나오는 수(색인은 읽기 전용 · 덜 찼을 수 있음)
try:
    con = sqlite3.connect("file:%s?mode=ro" % (HERE / "kr_events_pilot.db").as_posix(), uri=True)
    cls = {}
    for sc, cc, dt in con.execute("select stock_code, corp_cls, max(rcept_dt) from filing_index where stock_code<>'' group by stock_code"):
        cls[sc] = cc
    old = {r["SHOTN_ISIN"] for r in lst if r["RETURN_DT"][:4] in ("2016", "2017")}
    out["delisted_check_2016_17"] = {"codes": len(old), "found_in_index": sum(1 for c in old if c in cls),
                                     "latest_cls": dict(Counter(cls[c] for c in old if c in cls)),
                                     "scan_done": [list(x) for x in con.execute("select pblntf_ty,min(bgn),max(bgn),count(*) from scan_done group by 1")]}
except Exception as e:  # noqa
    out["delisted_check_2016_17"] = "ERR %r" % (e,)

# 9-2) '기타비상장'으로 찍힌 행 가운데 옛 상장사(지금 상폐)가 섞였는가 — 시장구분이 '지금 값'인지
try:
    unl = defaultdict(set)
    for r in rows:
        if r["CALTOT_MART_TPCD"] in ("기타비상장", "K-OTC"):
            unl[r["RETURN_DT"][:4]].add(r["SHOTN_ISIN"])
    res = {}
    for y in sorted(unl):
        cs = unl[y]
        hit = [c for c in cs if c in cls]
        res[y] = {"codes_unlisted_label": len(cs), "in_dart_index_with_stock_code": len(hit),
                  "cls": dict(Counter(cls[c] for c in hit))}
    out["unlisted_label_but_was_listed"] = res
    allold = {r["SHOTN_ISIN"] for r in rows if r["RETURN_DT"][:4] in ("2016", "2017", "2018")}
    out["all_codes_2016_18"] = {"codes": len(allold), "in_index": sum(1 for c in allold if c in cls),
                                "cls": dict(Counter(cls[c] for c in allold if c in cls))}
except Exception as e:  # noqa
    out["unlisted_label_but_was_listed"] = "ERR %r" % (e,)

# 9-3) KIND 의무보유현황(유가) — 종료일 기준 2016-01-01~2026-12-27 한 번(3000행 요청) + 기본(앞으로 끝나는 것)
def kind_rows(p):
    tx = p.read_bytes().decode("utf-8", "replace")
    o = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tx, flags=re.S):
        tds = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", x)).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.S)]
        if len(tds) >= 5 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", tds[3]):
            o.append(tds)
    return o
kh = kind_rows(RAW / "kind_prtdepo_2016-01-01_2026-12-27_3000.html")
kf = kind_rows(RAW / "kind_prtdepo___100.html")
out["kind_kospi"] = {"hist_rows": len(kh), "by_end_year": dict(sorted(Counter(r[3][:4] for r in kh).items())),
                     "distinct_company": len({r[1] for r in kh}), "stock_kind": dict(Counter(r[2] for r in kh)),
                     "future_rows": len(kf), "future_end_min_max": [min(r[3] for r in kf), max(r[3] for r in kf)] if kf else None,
                     "parse_ok_pct": round(100 * sum(1 for r in kh if r[1] and r[4].replace(",", "").isdigit()) / max(1, len(kh)), 1)}
sb_kospi = Counter(k[1][:4] for k, v in ev.items() if v[0]["CALTOT_MART_TPCD"] == "유가증권시장")
out["kind_vs_seibro_kospi_events_by_year"] = {y: {"kind_end_rows": out["kind_kospi"]["by_end_year"].get(y, 0), "seibro_return_events": sb_kospi.get(y, 0)} for y in sorted(sb_kospi)}

# 10) 웹 요청 집계
log = (HERE / "raw" / "lockup_web.log").read_text(encoding="utf-8").splitlines()
out["web_calls"] = dict(Counter(l.split("\t")[1] for l in log))
sb = [l.split("\t") for l in log if "sb_list_1_" in l and "_1_100000" in l]
out["seibro_year_calls"] = {"n": len(sb), "bytes": sum(int(x[5]) for x in sb), "sec": round(sum(float(x[6]) for x in sb), 1)}

(HERE / "out_probe_lockup.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=1))
