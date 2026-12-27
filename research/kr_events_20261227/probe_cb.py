# -*- coding: utf-8 -*-
"""probe_cb.py — kr_events_10y 타당성 실측: CB(전환사채) 발행/리픽싱/소각/전환 정밀 분류 (연구용 · 2026-12-27)

쓰는 법:  PYTHONIOENCODING=utf-8 python -X utf8 probe_cb.py <단계> [...]
  titles  색인(filing_index, 읽기 전용)에서 CB 관련 제목 나열 + 제목 규칙표 + 연도별 건수 + 정정 비율   (DART 0건)
  struct  cvbdIsDecsn(전환사채권 발행결정 구조화 API) 회사 8곳 — 2016년분·칸·회사당 1회·날짜 간격         (DART 9건)
  corr    구조화 API 의 '마지막 정정본' 값 vs 색인의 첫 원공시 원문 값 — 정정으로 조건이 바뀐 비율         (DART ≤35건)
  refix   '전환가액의조정' 원문 40건 파서                                                               (DART 40건)
  conv    '전환청구권행사' 원문 30건 파서                                                               (DART 30건)
  buyback 옛 거래소 서식 '전환사채 발행후 만기전 사채취득' 원문 30건 — 취득 사유·처리 방법(소각/재매각)          (DART 30건)
  issue_cached  corr 에서 받은 발행결정 원문으로 발행결정 파서·콜옵션 글귀 확인                              (DART 0건)
  misc    만기전취득(B·I)·자기전환사채매도·매수선택권 원문 2건씩 머리 부분 저장                          (DART 8건)
  dump <rcept_no> [줄]   원문 한 건을 글자로 찍는다(파서 만들 때 보기용)
결과는 out_probe_cb.json 에 단계별로 합쳐 쓴다. 원문·응답은 raw/probe_cb/ 에 캐시(다시 돌려도 호출 0).
수익률·시세는 다루지 않는다. 운영 DB 는 열지 않는다.
"""
import os, sys, re, json, sqlite3, random
from datetime import date
from pathlib import Path
from collections import Counter, defaultdict

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["KR_DART_TAG"] = "probe_cb"
os.environ["KR_DART_BUDGET"] = "240"
import kr_dart  # noqa: E402

RAW = HERE / "raw" / "probe_cb"
RAW.mkdir(parents=True, exist_ok=True)
OUT = HERE / "out_probe_cb.json"
DB = HERE / "kr_events_pilot.db"
SEED = 20261227


def ro():
    return sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)


def load_out():
    return json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}


def save(stage, obj):
    cur = load_out()
    cur[stage] = obj
    OUT.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")


def cached_api(key, name, **params):
    p = RAW / (key + ".json")
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    js = kr_dart.api(name, **params)
    p.write_text(json.dumps(js, ensure_ascii=False), encoding="utf-8")
    return js


def cached_doc(rcept_no):
    p = RAW / ("doc_%s.json" % rcept_no)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    files = kr_dart.document(rcept_no)
    p.write_text(json.dumps(files, ensure_ascii=False), encoding="utf-8")
    return files


# ───────────────────────── 제목 규칙표 ─────────────────────────
TASK_KW = ["전환사채", "전환가액", "전환청구", "만기전", "만기 전", "자기전환사채", "매수선택권", "콜옵션"]
EXTRA_KW = ["신주인수권부사채", "교환사채", "행사가액", "교환가액", "신주인수권행사", "교환청구", "사채취득", "조기상환",
            "사채권취득", "전환", "사채"]
PREFIX = re.compile(r"^(\[[^\]]*\]\s*)+")

# 위에서부터 먼저 맞는 것이 이긴다. 제목에서 머리표([기재정정] 등)와 공백을 뺀 뒤 맞춘다.
RULES = [
    # ── 열쇠말엔 걸리지만 CB 사건이 아닌 것(먼저 걸러 낸다)
    ("x_pref_convert",      r"우선주|전환주식|종류주식"),                          # 전환우선주·상환전환우선주의 전환·가액조정·콜옵션
    ("x_stock_option",      r"주식매수선택권"),                                   # 임직원 스톡옵션
    ("x_inquiry",           r"조회공시|풍문또는보도"),
    ("x_lawsuit",           r"소송등|가처분"),
    ("x_other_co_bond",     r"주권관련사채권"),                                   # 남의 회사 CB 를 사고판 공시
    # ── CB
    ("cb_buyback_early",    r"자기전환사채만기전취득결정"),                       # 새 서식 · 2024-12~
    ("cb_buyback_early_krx", r"전환사채\(해외전환사채포함\)발행후만기전사채취득"),  # 거래소공시(I) 옛 서식 · 2016~ 계속
    ("cb_resale",           r"자기전환사채매도결정"),                             # 새 서식 · 2022-07~
    ("cb_resale_free",      r"(전환사채|CB).*(재매각|매도|처분)|만기전취득한.*사채.*(재매각|처분)"),  # 자율공시 제목(서식 없던 때)
    ("cb_cancel_free",      r"전환사채.*소각"),
    ("cb_call_exercise",    r"전환사채매수선택권행사"),                           # 제3자의…행사 / …행사자지정
    ("cb_withdraw",         r"전환사채.*(철회|취소|불성립|미발행)"),
    ("cb_issue",            r"전환사채권?발행(결정|결의)"),
    ("cb_price_set",        r"전환사채전환가액결정"),
    ("refix_mixed_krx",     r"전환가액ㆍ신주인수권행사가액ㆍ교환가액의조정"),      # 코스피 서식 — CB/BW/EB 는 본문 '구분' 칸
    ("cb_refix",            r"전환가액의?조정"),
    ("conv_mixed_krx",      r"전환청구권ㆍ신주인수권ㆍ교환청구권행사"),            # 코스피 서식(2024-12~) — 본문 '구분' 칸
    ("cb_convert",          r"전환청구권행사"),
    ("cb_other",            r"전환사채|전환가액|전환청구"),
    # ── BW·EB(같이 걸리는 이웃 — 참고용)
    ("bw_eb_buyback_early", r"자기(신주인수권부사채|교환사채)만기전취득결정"),
    ("bw_eb_buyback_krx",   r"(신주인수권부사채|교환사채)\(해외[^)]*\)발행후만기전사채취득"),
    ("bw_eb_resale",        r"자기(신주인수권부사채|교환사채)매도결정"),
    ("bw_eb_call",          r"(신주인수권부사채|교환사채)매수선택권행사"),
    ("bw_issue",            r"신주인수권부사채권?발행(결정|결의)"),
    ("eb_issue",            r"교환사채권?발행(결정|결의)"),
    ("bw_refix",            r"(신주인수권)?행사가액의?조정"),
    ("eb_refix",            r"교환가액의?조정"),
    ("bw_exercise",         r"신주인수권행사"),
    ("eb_exchange",         r"교환청구권행사"),
]
RULES_C = [(k, re.compile(p)) for k, p in RULES]
SUB = re.compile(r"(자회사|종속회사|자회사등)의주요경영사항")


def norm_title(nm):
    m = PREFIX.match(nm.strip())
    marks = re.findall(r"\[([^\]]*)\]", m.group(0)) if m else []
    base = re.sub(r"\s+", "", PREFIX.sub("", nm.strip()))
    return base, marks


def strip_round(base):
    """제목 끝의 회차 표시 '(제8회차)' '(10회차CB)' 만 뗀다 — 나열할 때 한 줄로 모으려고."""
    return re.sub(r"\(제?\d+회차?[A-Za-z]*\)$", "(회차)", base)


def classify(base):
    for k, rx in RULES_C:
        if rx.search(base):
            return k + ("_sub" if SUB.search(base) else "")
    return None


def like_any(kws):
    return " or ".join("report_nm like '%%%s%%'" % k for k in kws)


def stage_titles():
    con = ro()
    scan = defaultdict(list)
    for ty, bgn in con.execute("select pblntf_ty,bgn from scan_done"):
        scan[ty].append(bgn)
    cover = {ty: {"months": len(v), "min": min(v), "max": max(v)} for ty, v in scan.items()}
    cnt = Counter(); first = {}; last = {}
    year = defaultdict(Counter); year_orig = defaultdict(Counter); corr = defaultdict(Counter); cls = defaultdict(Counter)
    corps = defaultdict(set)
    un = Counter(); n_task = 0; n_task_un = 0; n_task_x = 0
    extra_un = Counter()
    for ty, nm, dt, cc, corp in con.execute(
            "select pblntf_ty,report_nm,rcept_dt,corp_cls,corp_code from filing_index where " + like_any(TASK_KW + EXTRA_KW)):
        base, marks = norm_title(nm)
        is_task = any(k.replace(" ", "") in base for k in TASK_KW)
        kind = classify(base)
        if not is_task:
            if kind is None:
                extra_un[(ty, strip_round(base))] += 1
                continue
            if not kind.startswith(("bw", "eb", "refix", "conv")):
                continue
        else:
            n_task += 1
        k = (ty, strip_round(base), kind)
        cnt[k] += 1
        first[k] = min(first.get(k, dt), dt); last[k] = max(last.get(k, dt), dt)
        if kind is None:
            un[k] += 1; n_task_un += 1
            continue
        if is_task and kind.startswith("x_"):
            n_task_x += 1
        year[kind][dt[:4]] += 1
        cls[kind][cc] += 1
        corps[kind].add(corp)
        is_corr = any("정정" in m for m in marks)
        corr[kind]["정정" if is_corr else "원"] += 1
        if not is_corr:
            year_orig[kind][dt[:4]] += 1
        for m in marks:
            corr[kind]["mark:" + m] += 1
    titles = [{"ty": ty, "title": b, "n": n, "first": first[(ty, b, kd)], "last": last[(ty, b, kd)], "kind": kd}
              for (ty, b, kd), n in sorted(cnt.items(), key=lambda x: -x[1])]
    res = {"scan_cover": cover, "n_task_kw_rows": n_task, "n_task_unmatched": n_task_un, "n_task_not_cb(x_)": n_task_x,
           "unmatched_share": round(n_task_un / max(n_task, 1), 5),
           "titles": titles,
           "unmatched": [{"ty": t, "title": b, "n": n} for (t, b, _k), n in un.most_common()],
           "extra_kw_unclassified_top": [{"ty": t, "title": b, "n": n} for (t, b), n in extra_un.most_common(60)],
           "by_year": {k: dict(sorted(v.items())) for k, v in sorted(year.items())},
           "by_year_orig": {k: dict(sorted(v.items())) for k, v in sorted(year_orig.items())},
           "by_corr": {k: dict(v) for k, v in sorted(corr.items())},
           "by_cls": {k: dict(v) for k, v in sorted(cls.items())},
           "n_corps": {k: len(v) for k, v in sorted(corps.items())},
           "rules": RULES}
    save("titles", res)
    print("범위", cover)
    for t in titles:
        if t["n"] >= 15 or t["kind"] is None:
            print(t["ty"], t["n"], t["first"], t["last"], t["kind"], t["title"])
    print("과제 열쇠말 행", n_task, "규칙 밖", n_task_un, "비율", res["unmatched_share"], "CB 아님(x_)", n_task_x)
    print("-- 연도별(전체)")
    for k, v in res["by_year"].items():
        print(k, sum(v.values()), v)
    print("-- 정정/원")
    for k, v in res["by_corr"].items():
        print(k, v)
    print("-- 시장")
    for k, v in res["by_cls"].items():
        print(k, v)
    print("-- 회사 수", res["n_corps"])
    print("-- 넓은 열쇠말에만 걸리고 규칙 밖(위 40)")
    for x in res["extra_kw_unclassified_top"][:40]:
        print("  ", x["ty"], x["n"], x["title"])


# ───────────────────────── 구조화 API ─────────────────────────
def kdate(s):
    m = re.search(r"(\d{4})\D+(\d{1,2})\D+(\d{1,2})", s or "")
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def rdate(rcept_no):
    return date(int(rcept_no[:4]), int(rcept_no[4:6]), int(rcept_no[6:8]))


def med(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else None


def pick_companies(con):
    q = """select corp_code, corp_name, corp_cls, min(rcept_dt), max(rcept_dt), count(*)
           from filing_index where pblntf_ty='B' and replace(report_nm,' ','') like '%전환사채권발행결정%'
           group by corp_code"""
    rows = con.execute(q).fetchall()
    # 고정 선택(색인이 2025-06 까지만 찼을 때 고른 8곳 — 다시 돌려도 같게 corp_code 를 박아 둔다)
    fixed = ["00100258", None]
    cand = sorted([r for r in rows if r[3][:4] == "2016" and r[4][:4] >= "2023"])
    only16 = sorted([r for r in rows if r[3][:4] == "2016" and r[2] == "E"])
    pick = only16[:2] + [r for r in cand if r[2] == "Y"][:2] + [r for r in cand if r[2] == "K"][:4]
    # 캐시가 있으면 캐시된 회사가 정답(첫 실행 때의 선택)
    cached = sorted(p.stem[5:] for p in RAW.glob("cvbd_0*.json"))
    if len(cached) >= 8:
        by = {r[0]: r for r in rows}
        pick = [by[c] for c in cached if c in by]
    return pick


def stage_struct():
    con = ro()
    pick = pick_companies(con)
    out = []
    keys_all = Counter()
    gaps = defaultdict(list)
    n_api_corr = 0; lag_corr = []
    for cc, nm, cls, d0, d1, n_idx in pick:
        js = cached_api("cvbd_%s" % cc, "cvbdIsDecsn", corp_code=cc, bgn_de="20160101", end_de="20261227")
        lst = js.get("list") or []
        idx = con.execute("""select rcept_no, report_nm, rcept_dt from filing_index where corp_code=? and pblntf_ty='B'
                             and replace(report_nm,' ','') like '%전환사채권발행결정%' order by rcept_no""", (cc,)).fetchall()
        idx_no = {r[0] for r in idx}
        idx_corr = {r[0] for r in idx if "정정" in r[1]}
        api_no = {it.get("rcept_no") for it in lst}
        for it in lst:
            for k, v in it.items():
                if v not in (None, "", "-"):
                    keys_all[k] += 1
            b, p, c0, c1, s = kdate(it.get("bddd")), kdate(it.get("pymd")), kdate(it.get("cvrqpd_bgd")), kdate(it.get("cvrqpd_edd")), kdate(it.get("sbd"))
            r = rdate(it["rcept_no"])
            if b and p:
                gaps["결정→납입(일)"].append((p - b).days)
            if p and c0:
                gaps["납입→전환가능(일)"].append((c0 - p).days)
            if b:
                gaps["결정→API행 접수일(일)"].append((r - b).days)
            if it["rcept_no"] in idx_corr:
                n_api_corr += 1
                if b:
                    lag_corr.append((r - b).days)
        years = Counter((it.get("rcept_no") or "")[:4] for it in lst)
        out.append({"corp_code": cc, "corp_name": nm, "cls": cls, "status": js.get("status"),
                    "api_rows": len(lst), "api_years": dict(sorted(years.items())),
                    "idx_rows": len(idx), "idx_orig_rows": len(idx) - len(idx_corr), "idx_corr_rows": len(idx_corr),
                    "api_in_idx": len(api_no & idx_no), "api_not_in_idx": len(api_no - idx_no),
                    "api_rows_that_are_corr": len(api_no & idx_corr),
                    "idx_orig_not_in_api": len((idx_no - api_no) - idx_corr),
                    "idx_corr_not_in_api": len((idx_no - api_no) & idx_corr)})
        o = out[-1]
        print(nm, cls, js.get("status"), "api", o["api_rows"], o["api_years"], "| 색인 원", o["idx_orig_rows"], "정정", o["idx_corr_rows"],
              "| api행 중 정정본", o["api_rows_that_are_corr"], "색인 원공시인데 api 에 없음", o["idx_orig_not_in_api"])
    js = cached_api("cvbd_nocorp_201603", "cvbdIsDecsn", bgn_de="20160301", end_de="20160331")
    nocorp = {"status": js.get("status"), "msg": js.get("message")}
    total = sum(o["api_rows"] for o in out)
    fill = {k: round(v / max(total, 1), 3) for k, v in sorted(keys_all.items())}
    gsum = {k: {"n": len(v), "min": min(v), "med": med(v), "max": max(v), "share_0": round(sum(1 for x in v if x == 0) / len(v), 3),
                "share_gt30": round(sum(1 for x in v if x > 30) / len(v), 3)} for k, v in gaps.items()}
    res = {"companies": out, "no_corp_call": nocorp, "field_fill_rate": fill, "n_rows": total,
           "n_rows_2016": sum(o["api_years"].get("2016", 0) for o in out),
           "api_rows_that_are_corr": n_api_corr,
           "sum_idx_orig": sum(o["idx_orig_rows"] for o in out), "sum_idx_corr": sum(o["idx_corr_rows"] for o in out),
           "corr_row_lag_days(결정→정정본 접수)": {"n": len(lag_corr), "med": med(lag_corr), "max": max(lag_corr) if lag_corr else None},
           "gaps": gsum}
    save("struct", res)
    print("회사 지정 없이:", nocorp)
    print("행", total, "그중 2016", res["n_rows_2016"], "| api 행이 정정본인 것", n_api_corr, "| 색인 원", res["sum_idx_orig"], "정정", res["sum_idx_corr"])
    print("정정본 행의 결정→접수 지연", res["corr_row_lag_days(결정→정정본 접수)"])
    for k, v in gsum.items():
        print(k, v)
    print("칸 채움률:", fill)


# ───────────────────────── 원문 → 글자 ─────────────────────────
def doc_text(files):
    """원문 zip 안 가장 큰 파일을 글자로. 표의 행은 한 줄, 칸은 ' | ' 로 잇는다."""
    if not files:
        return ""
    name = max(files, key=lambda n: len(files[n]))
    x = files[name]
    x = re.sub(r"(?is)<(script|style).*?</\1>", "", x)
    x = re.sub(r"\s+", " ", x)          # 원문은 칸 안에서도 줄이 바뀐다 — 먼저 한 줄로
    x = re.sub(r"(?i)</(td|th|te|tu)>", " | ", x)
    x = re.sub(r"(?i)</(tr|p|table|title)>|<br\s*/?>", "\n", x)
    x = re.sub(r"<[^>]+>", "", x)
    x = (x.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
         .replace("&quot;", '"').replace("&cr;", " "))
    lines = [re.sub(r"[ \t\u3000]+", " ", l).strip() for l in x.split("\n")]
    return "\n".join(l for l in lines if l and l.strip("| ") != "")


NUM = r"-?\d[\d,]*(?:\.\d+)?"


def to_num(s):
    try:
        return float(s.replace(",", ""))
    except Exception:
        return None


def cells(line):
    return [c.strip() for c in line.split("|") if c.strip() != ""]


def nums_in(c):
    out = []
    for x in c:
        x = re.sub(r"(원|주|%)$", "", x.strip())
        if re.fullmatch(NUM, x):
            out.append(to_num(x))
    return out


# ───────────────────────── 파서: 전환가액의 조정 ─────────────────────────
def parse_refix(t):
    """조정 전·후 가액(첫 회차), 회차 수, 전환가능 주식 수 전·후, 조정 사유 분류, 적용일, (코스피 서식) 구분."""
    r = {"before": None, "after": None, "n_rounds": 0, "shares_before": None, "shares_after": None,
         "reason": None, "reason_src": None, "reason_raw": None, "apply_dt": None, "gubun": None}
    lines = t.split("\n")
    m = re.search(r"1\.\s*구분\s*\|\s*([^|\n]+)", t)
    if m:
        r["gubun"] = m.group(1).strip()
    pairs = []
    for i, l in enumerate(lines):
        if re.search(r"조정\s*전\s*(전환|행사|교환)?\s*가액", l) and re.search(r"조정\s*후\s*(전환|행사|교환)?\s*가액", l):
            for l2 in lines[i + 1:i + 15]:
                c = cells(l2)
                n = nums_in(c)
                if len(c) >= 2 and len(n) >= 2 and n[-1] > 0 and n[-2] > 0 and not re.search(r"조정|사유|주식수", l2):
                    pairs.append((n[-2], n[-1]))
                else:
                    break
            break
    if pairs:
        r["before"], r["after"] = pairs[0]
        r["n_rounds"] = len(pairs)
    for i, l in enumerate(lines):
        if re.search(r"조정\s*전[^|]{0,25}가능\s*주식", l):
            for l2 in lines[i + 1:i + 6]:
                n = nums_in(cells(l2))
                if len(n) >= 3:
                    r["shares_before"], r["shares_after"] = n[-2], n[-1]
                    break
            break
    m = re.search(r"조정\s*사유\s*\|\s*([^\n]{1,600})", t)
    raw = m.group(1).strip(" |") if m else None
    r["reason_raw"] = raw[:200] if raw else None
    m2 = re.search(r"기타 투자판단[^|\n]*\|\s*([^\n]{1,600})", t)
    etc = m2.group(1) if m2 else ""

    def cls(s):
        if re.search(r"시가\s*하락|주가\s*하락|시가.{0,8}하회|시가를 하회하|주가.{0,6}하회|주가 변동|시가변동|시가 변동", s) and not re.search(r"시가를? ?하회하는 (발행|가액으로)", s):
            return "시가하락"
        if re.search(r"시가\s*상승|주가\s*상승|상향\s*조정", s):
            return "시가상승(상향)"
        if re.search(r"유상증자|무상증자|주식배당|감자|자본감소|병합|분할|합병|낮은.{0,10}발행|하회하는 (발행|가액으로)|준비금|전환사채.{0,10}발행|신주.{0,6}발행", s):
            return "자본변동(증자·감자·병합 등)"
        return None
    if raw:
        k = cls(raw)
        if k:
            r["reason"], r["reason_src"] = k, "사유 칸"
    if r["reason"] is None and etc:
        k = cls(etc)
        if k:
            r["reason"], r["reason_src"] = k, "기타 칸"
    if r["reason"] is None and r["before"] and r["after"] and re.search(r"가중\s*산술\s*평균\s*주가\s*[:：]?\s*\d", t):
        r["reason"] = "시가하락" if r["after"] < r["before"] else "시가상승(상향)"
        r["reason_src"] = "추정(조정방법에 평균주가 숫자 + 방향)"
    if r["reason"] is None and raw:
        r["reason"], r["reason_src"] = "기타/못 가름", "사유 칸"
    m = re.search(r"조정가액\s*적용일\s*\|\s*(\d{4})\D{1,3}(\d{1,2})\D{1,3}(\d{1,2})", t)
    if m:
        r["apply_dt"] = "%s%02d%02d" % (m.group(1), int(m.group(2)), int(m.group(3)))
    return r


# ───────────────────────── 파서: 전환청구권 행사 ─────────────────────────
def parse_conv(t):
    """행사 주식 수 누계, 발행주식총수, 대비 %, 일별 내역(행 수·가장 이른 상장 예정일·전환가액), 일별 합 = 누계 여부."""
    r = {"shares": None, "total_shares": None, "pct": None, "list_dt": None, "price": None, "n_rows": 0,
         "sum_match": None, "remain": None, "gubun": None}
    m = re.search(r"1\.\s*구분\s*\|\s*([^|\n]+)", t)
    if m:
        r["gubun"] = m.group(1).strip()
    m = re.search(r"행사\s*주식\s*수\s*누계[^|\n]*\|\s*(%s)" % NUM, t)
    if m:
        r["shares"] = to_num(m.group(1))
    m = re.search(r"발행주식\s*총수\s*\(주\)[^|\n]*\|\s*(%s)" % NUM, t)
    if m:
        r["total_shares"] = to_num(m.group(1))
    m = re.search(r"발행주식\s*총수\s*대비\s*\(%%\)[^|\n]*\|\s*(%s)" % NUM, t)
    if m:
        r["pct"] = to_num(m.group(1))
    tot = 0.0; dts = []; prices = []
    for l in t.split("\n"):
        c = cells(l)
        if len(c) >= 5 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", c[0]) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", c[-1]):
            n = nums_in(c[1:-1])
            if len(n) >= 2:
                tot += n[-1]; prices.append(n[-2])
            dts.append(c[-1])
    if dts:
        r["list_dt"] = min(dts).replace("-", "")
        r["n_rows"] = len(dts)
        r["price"] = prices[0] if prices else None
        if r["shares"]:
            r["sum_match"] = abs(tot - r["shares"]) < 1.5
    return r


# ───────────────────────── 파서: 발행결정 원문(정정 비교용) ─────────────────────────
def parse_issue(t):
    r = {"round": None, "amount": None, "price": None, "pay_dt": None, "conv_from": None}
    m = re.search(r"사채의 종류\s*\|\s*회차\s*\|\s*([^|\n]+)", t)
    if m:
        r["round"] = m.group(1).strip()
    m = re.search(r"사채의 권면(?:\(전자등록\))?총액\s*\(원\)\s*\|\s*(%s)" % NUM, t)
    if m:
        r["amount"] = to_num(m.group(1))
    m = re.search(r"전환가액\s*\(원/주\)\s*\|\s*(%s)" % NUM, t)
    if m:
        r["price"] = to_num(m.group(1))
    m = re.search(r"\d+\.\s*납입일\s*\|\s*([^|\n]+)", t)
    if m and kdate(m.group(1)):
        r["pay_dt"] = kdate(m.group(1)).isoformat()
    m = re.search(r"전환청구기간\s*\|\s*시작일\s*\|\s*([^|\n]+)", t)
    if m and kdate(m.group(1)):
        r["conv_from"] = kdate(m.group(1)).isoformat()
    return r


def stage_corr():
    """구조화 API 행이 '정정본'인 것 → 같은 회사·결의일 근처의 첫 원공시 원문을 받아 조건을 견준다."""
    con = ro()
    rng = random.Random(SEED)
    cands = []
    for p in sorted(RAW.glob("cvbd_0*.json")):
        js = json.loads(p.read_text(encoding="utf-8"))
        cc = p.stem[5:]
        idx = con.execute("""select rcept_no, report_nm, rcept_dt from filing_index where corp_code=? and pblntf_ty='B'
                             and replace(report_nm,' ','') like '%전환사채권발행결정%' order by rcept_no""", (cc,)).fetchall()
        corr = {r[0] for r in idx if "정정" in r[1]}
        orig = [r for r in idx if "정정" not in r[1]]
        for it in js.get("list") or []:
            if it["rcept_no"] in corr and kdate(it.get("bddd")):
                b = kdate(it["bddd"])
                near = [o for o in orig if 0 <= (rdate(o[0]) - b).days <= 7]
                cands.append((it, near))
    rng.shuffle(cands)
    res = []; calls = 0
    for it, near in cands:
        if len(res) >= 25 or calls >= 35:
            break
        found = None
        for o in near[:3]:
            new = not (RAW / ("doc_%s.json" % o[0])).exists()
            try:
                t = doc_text(cached_doc(o[0]))
            except kr_dart.BudgetError as e:
                print("예산 끝:", e); break
            calls += 1 if new else 0
            p = parse_issue(t)
            if p["round"] and re.sub(r"\D", "", p["round"]) == re.sub(r"\D", "", it.get("bd_tm") or ""):
                found = (o, p); break
        row = {"corp": it["corp_name"], "api_rcept_no": it["rcept_no"], "round": it.get("bd_tm"), "bddd": it.get("bddd"),
               "n_orig_near": len(near), "matched": bool(found)}
        if found:
            o, p = found
            fa, fp = to_num(it.get("bd_fta") or ""), to_num(it.get("cv_prc") or "")
            fpay = kdate(it.get("pymd")); fcv = kdate(it.get("cvrqpd_bgd"))
            row.update({"orig_rcept_no": o[0], "days_orig_to_final": (rdate(it["rcept_no"]) - rdate(o[0])).days,
                        "amount_orig": p["amount"], "amount_final": fa, "price_orig": p["price"], "price_final": fp,
                        "pay_orig": p["pay_dt"], "pay_final": fpay.isoformat() if fpay else None,
                        "conv_from_orig": p["conv_from"], "conv_from_final": fcv.isoformat() if fcv else None})
            row["chg_amount"] = None if (p["amount"] is None or fa is None) else (p["amount"] != fa)
            row["chg_price"] = None if (p["price"] is None or fp is None) else (p["price"] != fp)
            row["chg_pay"] = None if (p["pay_dt"] is None or fpay is None) else (p["pay_dt"] != fpay.isoformat())
            row["pay_shift_days"] = (fpay - date.fromisoformat(p["pay_dt"])).days if (p["pay_dt"] and fpay) else None
            row["chg_any"] = any(row[k] for k in ("chg_amount", "chg_price", "chg_pay") if row[k] is not None)
        res.append(row)
        print(row)
    mt = [r for r in res if r["matched"]]

    def cnt(k):
        v = [r[k] for r in mt if r.get(k) is not None]
        return [sum(1 for x in v if x), len(v)]
    summ = {"n_api_rows_that_are_corr": len(cands), "n_tried": len(res), "n_matched": len(mt),
            "chg_any": cnt("chg_any"), "chg_amount": cnt("chg_amount"), "chg_price": cnt("chg_price"), "chg_pay": cnt("chg_pay"),
            "pay_shift_days_med(바뀐 것)": med([r["pay_shift_days"] for r in mt if r.get("chg_pay")]),
            "pay_shift_days_max": max([r["pay_shift_days"] for r in mt if r.get("chg_pay")] or [None], key=lambda x: (x is not None, x)),
            "days_orig_to_final_med": med([r["days_orig_to_final"] for r in mt]),
            "by_corp": dict(Counter(r["corp"] for r in mt)), "rows": res}
    save("corr", summ)
    print({k: v for k, v in summ.items() if k != "rows"})
    print("DART 호출(이 tag 누계):", kr_dart.used())


# ───────────────────────── 표본 뽑기 + 파서 돌리기 ─────────────────────────
def sample_by_year(con, kinds, n, quota=None):
    """정정 아닌 원공시만 · 연도별로 고르게 n 건(고정 씨앗). quota = {kind: 건수} 면 종류별 몫을 먼저 채운다."""
    rows = []
    for no, nm, cls, rn, dt in con.execute(
            "select rcept_no, corp_name, corp_cls, report_nm, rcept_dt from filing_index where pblntf_ty='I' and (" +
            like_any(["전환가액", "전환청구", "청구권", "만기전"]) + ")"):
        base, marks = norm_title(rn)
        k = classify(base)
        if k in kinds and not any("정정" in m for m in marks):
            rows.append((no, nm, cls, rn, dt, k))
    pop = Counter(r[5] for r in rows)
    out = []
    for kind in kinds:
        q = (quota or {}).get(kind)
        if q is None:
            continue
        by = defaultdict(list)
        for r in rows:
            if r[5] == kind:
                by[r[4][:4]].append(r)
        rng = random.Random(SEED + len(kind))
        for y in by:
            by[y].sort(); rng.shuffle(by[y])
        ys = sorted(by); i = 0; got = 0
        while got < q and any(by[y] for y in ys):
            y = ys[i % len(ys)]
            if by[y]:
                out.append(by[y].pop()); got += 1
            i += 1
    return sorted(out, key=lambda r: r[4]), dict(pop)


def run_parser(stage, kinds, quota, parser, need, drop=("reason_raw",)):
    con = ro()
    samp, pop = sample_by_year(con, kinds, sum(quota.values()), quota)
    res = []
    for no, nm, cls, rn, dt, kind in samp:
        try:
            files = cached_doc(no)
        except kr_dart.BudgetError as e:
            print("예산 끝:", e)
            break
        t = doc_text(files)
        p = parser(t) if t else {}
        ok = bool(t) and all(p.get(k) is not None for k in need)
        res.append({"rcept_no": no, "corp": nm, "cls": cls, "title": rn, "dt": dt, "kind": kind, "doc_chars": len(t), "ok": ok, **p})
        print(dt, no, nm, cls, kind, "OK" if ok else "FAIL", {k: v for k, v in p.items() if k not in drop})
    meta = ("rcept_no", "corp", "cls", "title", "dt", "kind", "doc_chars", "ok")
    keys = sorted({k for r in res for k in r if k not in meta})
    field = {k: sum(1 for r in res if r.get(k) is not None) for k in keys}
    summ = {"population_orig_by_kind": pop, "n": len(res), "n_doc_empty": sum(1 for r in res if r["doc_chars"] == 0),
            "n_ok": sum(1 for r in res if r["ok"]), "need": need, "field_hits": field,
            "ok_by_kind": {k: [sum(1 for r in res if r["kind"] == k and r["ok"]), sum(1 for r in res if r["kind"] == k)] for k in kinds},
            "ok_by_year": {y: [sum(1 for r in res if r["dt"][:4] == y and r["ok"]), sum(1 for r in res if r["dt"][:4] == y)]
                           for y in sorted({r["dt"][:4] for r in res})},
            "rows": res}
    save(stage, summ)
    print(stage, "모집단(원공시)", pop, "표본", len(res), "성공", summ["n_ok"], "빈 원문", summ["n_doc_empty"])
    print("칸별", field)
    print("종류별", summ["ok_by_kind"], "연도별", summ["ok_by_year"])
    print("DART 호출(이 tag 누계):", kr_dart.used())
    return summ


def stage_refix():
    s = run_parser("refix", ["cb_refix", "refix_mixed_krx"], {"cb_refix": 33, "refix_mixed_krx": 7}, parse_refix,
                   ["before", "after", "reason"])
    rows = s["rows"]
    c = Counter(r.get("reason") for r in rows)
    src = Counter(r.get("reason_src") for r in rows)
    d = Counter("하향" if (r.get("after") and r.get("before") and r["after"] < r["before"]) else
                ("상향" if (r.get("after") and r.get("before") and r["after"] > r["before"]) else "같음/모름") for r in rows)
    g = Counter(r.get("gubun") for r in rows if r["kind"] == "refix_mixed_krx")
    lag = [(date(int(r["dt"][:4]), int(r["dt"][4:6]), int(r["dt"][6:])) - date(int(r["apply_dt"][:4]), int(r["apply_dt"][4:6]), int(r["apply_dt"][6:]))).days
           for r in rows if r.get("apply_dt")]
    extra = {"reason_dist": dict(c), "reason_src": dict(src), "dir_dist": dict(d), "krx_mixed_gubun": dict(g),
             "multi_round_docs": sum(1 for r in rows if (r.get("n_rounds") or 0) > 1),
             "filing_minus_apply_days": {"n": len(lag), "min": min(lag) if lag else None, "med": med(lag), "max": max(lag) if lag else None,
                                         "share_filed_after_apply": round(sum(1 for x in lag if x > 0) / len(lag), 3) if lag else None}}
    print(extra)
    cur = load_out(); cur["refix"].update(extra)
    OUT.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")


def stage_conv():
    s = run_parser("conv", ["cb_convert", "conv_mixed_krx"], {"cb_convert": 25, "conv_mixed_krx": 5}, parse_conv,
                   ["shares", "pct", "list_dt"])
    rows = s["rows"]
    lag = [(date(int(r["list_dt"][:4]), int(r["list_dt"][4:6]), int(r["list_dt"][6:])) - date(int(r["dt"][:4]), int(r["dt"][4:6]), int(r["dt"][6:]))).days
           for r in rows if r.get("list_dt")]
    pct = sorted(r["pct"] for r in rows if r.get("pct") is not None)
    extra = {"listing_minus_filing_days": {"n": len(lag), "min": min(lag) if lag else None, "med": med(lag), "max": max(lag) if lag else None},
             "pct": {"n": len(pct), "min": pct[0] if pct else None, "med": med(pct), "max": pct[-1] if pct else None,
                     "share_ge1": round(sum(1 for x in pct if x >= 1) / len(pct), 3) if pct else None},
             "sum_match": [sum(1 for r in rows if r.get("sum_match")), sum(1 for r in rows if r.get("sum_match") is not None)],
             "krx_mixed_gubun": dict(Counter(r.get("gubun") for r in rows if r["kind"] == "conv_mixed_krx"))}
    print(extra)
    cur = load_out(); cur["conv"].update(extra)
    OUT.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")


def stage_misc():
    con = ro()
    out = {}
    for kind in ["cb_buyback_early", "cb_buyback_early_krx", "cb_resale", "cb_call_exercise"]:
        rows = []
        for no, nm, rn, dt in con.execute("select rcept_no, corp_name, report_nm, rcept_dt from filing_index where " +
                                          like_any(["만기전", "자기전환사채", "전환사채매수선택권"]) + " order by rcept_no"):
            base, marks = norm_title(rn)
            if classify(base) == kind and not marks:
                rows.append((no, nm, rn, dt))
        rng = random.Random(SEED); rng.shuffle(rows)
        out[kind] = []
        for no, nm, rn, dt in rows[:2]:
            try:
                t = doc_text(cached_doc(no))
            except kr_dart.BudgetError as e:
                print("예산 끝:", e); break
            i = t.find(re.sub(r"주요사항보고서\(|\)$", "", norm_title(rn)[0])[:6])
            body = t.split("\n")
            # 표지(회사명·대표이사…)를 건너뛰고 본문 번호 줄부터
            st = next((j for j, l in enumerate(body) if re.match(r"1\.\s", l)), 0)
            head = "\n".join(l[:220] for l in body[st:st + 40])
            out[kind].append({"rcept_no": no, "corp": nm, "title": rn, "dt": dt, "chars": len(t), "head": head})
            print("=====", kind, no, nm, dt, len(t)); print(head)
    save("misc", out)
    print("DART 호출(이 tag 누계):", kr_dart.used())


# ───────────────────────── 파서: 만기 전 취득(거래소공시 옛 서식) ─────────────────────────
def parse_buyback(t):
    """취득한 권면총액·취득금액·취득일·취득 뒤 잔액, 취득 사유(풋옵션/콜옵션/합의), 처리 방법(소각·말소/재매각/미정)."""
    r = {"face": None, "paid": None, "acq_dt": None, "remain": None, "why": None, "plan": None, "why_raw": None}
    m = re.search(r"취득한 사채의 권면(?:\(전자등록\))?\s*총액[^|\n]*\|\s*(%s)" % NUM, t)
    if m:
        r["face"] = to_num(m.group(1))
    m = re.search(r"사채 취득금액[^|\n]*\|\s*(%s)" % NUM, t)
    if m:
        r["paid"] = to_num(m.group(1))
    m = re.search(r"취득일자\s*\|\s*(\d{4})-(\d{2})-(\d{2})", t)
    if m:
        r["acq_dt"] = "".join(m.groups())
    m = re.search(r"취득후 사채의 권면(?:\(전자등록\))?\s*총액[^|\n]*\|\s*(%s|-)" % NUM, t)
    if m:
        r["remain"] = 0.0 if m.group(1) == "-" else to_num(m.group(1))
    m = re.search(r"만기전 취득사유 및 향후 처리방법\s*\|\s*([^\n]{1,500})", t)
    raw = m.group(1).strip(" |") if m else None
    r["why_raw"] = raw[:200] if raw else None
    if raw:
        raw0, raw = raw, re.sub(r"\s+", "", raw)      # '조기 상환 청구' 처럼 띄어 쓴 것 때문에 붙여서 본다
        if re.search(r"매도청구|콜옵션|calloption|매수선택권|발행회사.{0,6}(중도|조기)상환", raw, re.I):
            r["why"] = "콜옵션(매도청구권)"
        elif re.search(r"(합의|협의)", raw) and not re.search(r"풋옵션|putoption|청구권", raw, re.I):
            r["why"] = "합의·기타 사유"
        elif re.search(r"조기상환|풋옵션|putoption|상환청구|중도상환", raw, re.I):
            r["why"] = "풋옵션(사채권자 조기상환청구)"
        else:
            r["why"] = "못 가름"
        a = bool(re.search(r"소각|말소", raw)); b = bool(re.search(r"재매각|매각|보유|미정|추후|결정", raw))
        r["plan"] = "소각·말소" if (a and not b) else ("재매각·보유·미정" if (b and not a) else ("둘 다 적음" if (a and b) else "안 적음"))
    return r


def stage_buyback():
    s = run_parser("buyback", ["cb_buyback_early_krx"], {"cb_buyback_early_krx": 30}, parse_buyback,
                   ["face", "acq_dt", "why", "plan"], drop=())
    rows = s["rows"]
    lag = [(date(int(r["dt"][:4]), int(r["dt"][4:6]), int(r["dt"][6:])) - date(int(r["acq_dt"][:4]), int(r["acq_dt"][4:6]), int(r["acq_dt"][6:]))).days
           for r in rows if r.get("acq_dt")]
    extra = {"why_dist": dict(Counter(r.get("why") for r in rows)), "plan_dist": dict(Counter(r.get("plan") for r in rows)),
             "filing_minus_acq_days": {"n": len(lag), "min": min(lag) if lag else None, "med": med(lag), "max": max(lag) if lag else None}}
    print(extra)
    cur = load_out(); cur["buyback"].update(extra)
    OUT.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")


def stage_issue_cached():
    """corr 단계에서 받아 둔 발행결정 원공시 원문(캐시)으로 발행결정 파서 성공률 + 콜옵션·리픽싱 글귀 유무(DART 0건)."""
    cur = load_out()
    nos = sorted({r["orig_rcept_no"] for r in cur.get("corr", {}).get("rows", []) if r.get("orig_rcept_no")})
    res = []
    for no in nos:
        p = RAW / ("doc_%s.json" % no)
        if not p.exists():
            continue
        t = doc_text(json.loads(p.read_text(encoding="utf-8")))
        q = parse_issue(t)
        q["has_call"] = bool(re.search(r"매도청구권|call\s*option|콜옵션|매수선택권", t, re.I))
        q["has_put"] = bool(re.search(r"조기상환청구권|put\s*option", t, re.I))
        q["has_refix_floor"] = bool(re.search(r"최저\s*조정가액", t))
        q["has_price_refix"] = bool(re.search(r"시가.{0,6}하락.{0,30}조정|가중산술평균주가.{0,80}낮은 경우", t))
        res.append({"rcept_no": no, **q})
    n = len(res)
    summ = {"n": n, "field_hits": {k: sum(1 for r in res if r.get(k)) for k in
                                   ("round", "amount", "price", "pay_dt", "conv_from", "has_call", "has_put", "has_refix_floor", "has_price_refix")},
            "by_year_call": {y: [sum(1 for r in res if r["rcept_no"][:4] == y and r["has_call"]), sum(1 for r in res if r["rcept_no"][:4] == y)]
                             for y in sorted({r["rcept_no"][:4] for r in res})},
            "rows": res}
    save("issue_cached", summ)
    print({k: v for k, v in summ.items() if k != "rows"})


def stage_dump():
    no = sys.argv[2]; n = int(sys.argv[3]) if len(sys.argv) > 3 else 80
    t = doc_text(cached_doc(no))
    print("\n".join(t.split("\n")[:n]))
    print("...(%d 줄 · %d 자)" % (t.count("\n") + 1, len(t)), "호출 누계", kr_dart.used())


if __name__ == "__main__":
    st = sys.argv[1] if len(sys.argv) > 1 else "titles"
    {"titles": stage_titles, "struct": stage_struct, "corr": stage_corr, "refix": stage_refix, "conv": stage_conv,
     "misc": stage_misc, "dump": stage_dump, "buyback": stage_buyback, "issue_cached": stage_issue_cached}[st]()
