# -*- coding: utf-8 -*-
"""probe_capex.py — '신규시설투자등' 축 타당성 실측 (kr_events_20261227 · tag probe_capex · 예산 200)

하는 일
  A. 제목 색인(kr_events_pilot.db · 읽기 전용)에서 '시설투자' 제목을 종류·연도·시장별로 센다(호출 0).
     비슷한 제목(유형자산양수결정·유형자산취득결정·타법인주식및출자증권취득결정)도 같이 세어 구분한다.
  B. 원문 표본(원공시 연 N건 + 정정 + 자율공시 + 자회사)을 받아 파서 성공률·문턱 분포·정정 내용을 잰다.
     받은 원문은 raw/capex/ 에 두고 다시 돌리면 호출 없이 읽는다.
수익률·주가는 계산하지 않는다. 시세 DB 를 열지 않는다. 운영 코드·DB 를 건드리지 않는다.

실행: PYTHONIOENCODING=utf-8 python -X utf8 probe_capex.py [--index-only] [--per-year 5] [--corr 20] [--auto 8] [--sub 8]
결과: out_probe_capex.json
"""
import argparse
import collections
import html
import json
import os
import random
import re
import sqlite3
import statistics
import sys
import time
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["KR_DART_TAG"] = "probe_capex"
os.environ["KR_DART_BUDGET"] = "200"
import kr_dart  # noqa: E402

DB = HERE / "kr_events_pilot.db"
RAW = HERE / "raw" / "capex"
OUT = HERE / "out_probe_capex.json"
SEED = 20261227

PREFIX_RE = re.compile(r"^((?:\[[^\]]+\])*)(.*)$")


def norm(s):
    return re.sub(r"\s+", "", s or "")


def classify(report_nm):
    """제목 → (묶음, 딸린 꼴, 머리표). 묶음: capex / tangible_acq / equity_acq / other"""
    n = norm(report_nm)
    m = PREFIX_RE.match(n)
    prefix, body = m.group(1), m.group(2)
    if "시설투자" in body:
        if "자회사" in body or "종속회사" in body:
            sub = "sub"
        elif "자율공시" in body:
            sub = "auto"
        elif body == "신규시설투자등":
            sub = "plain"
        else:
            sub = "etc"
        return "capex", sub, prefix
    if "유형자산양수" in body:
        return "tangible_acq_B", ("sub" if "자회사" in body else "plain"), prefix
    if "유형자산취득" in body:
        return "tangible_acq_I", ("sub" if "자회사" in body else "auto" if "자율" in body else "plain"), prefix
    if "타법인주식및출자증권취득" in body:
        return "equity_acq", ("sub" if "자회사" in body else "auto" if "자율" in body else "plain"), prefix
    return "other", "", prefix


# ---------------------------------------------------------------- 원문 파서
def cells(doc_text):
    """원문(html 꼴) → 칸 글자 목록. style·script 는 버린다."""
    t = re.sub(r"(?is)<(style|script)[^>]*>.*?</\1>", " ", doc_text)
    t = re.sub(r"(?is)<br\s*/?>", "\n", t)
    t = re.sub(r"<[^>]+>", "\x00", t)
    t = html.unescape(t).replace("\xa0", " ")
    out = []
    for c in t.split("\x00"):
        c = c.strip()
        if c:
            out.append(c)
    return out


def _num(s):
    s = norm(s).replace(",", "")
    m = re.match(r"^-?\d+(\.\d+)?$", s)
    return float(s) if m else None


def _date(s):
    m = re.search(r"(\d{4})\s*[-.년/]\s*(\d{1,2})\s*[-.월/]\s*(\d{1,2})", s or "")
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    except ValueError:
        return None


def _after(cs, ncs, start, pred, span=1):
    """start 뒤에서 pred(공백 뺀 칸) 가 참인 첫 칸의 다음 칸(들)."""
    for i in range(start, len(cs)):
        if pred(ncs[i]):
            return cs[i + 1:i + 1 + span], i
    return [], -1


def parse(doc_text):
    """신규시설투자등 원문 → dict. 못 뽑은 칸은 None."""
    cs = cells(doc_text)
    ncs = [norm(c) for c in cs]
    r = dict(kind=None, amount=None, equity=None, pct=None, large=None, purpose=None, start=None, end=None,
             board_date=None, is_corr=False, corr_orig_date=None, corr_reason=None, corr_items=[], subsidiary=None,
             n_cells=len(cs))
    # 본문 시작 = 마지막 '1.투자구분'(정정 공시는 앞에 정정 전·후 표가 있다)
    starts = [i for i, c in enumerate(ncs) if re.match(r"^1\.?투자구분", c)]
    body = starts[-1] if starts else 0
    r["has_form"] = bool(starts)
    # 정정 머리
    if any(c.startswith("정정신고") for c in ncs[:12]) or any(re.match(r"^1\.?정정관련공시서류$", c) for c in ncs[:20]):
        r["is_corr"] = True
        v, _ = _after(cs, ncs, 0, lambda c: re.match(r"^2\.?정정관련공시서류제출일", c) is not None)
        r["corr_orig_date"] = _date(v[0]) if v else None
        v, _ = _after(cs, ncs, 0, lambda c: re.match(r"^3\.?정정사유", c) is not None)
        r["corr_reason"] = v[0][:200] if v else None
        # 정정항목: '정정후' 칸 뒤부터 본문 앞까지 3칸씩(항목·전·후) — 항목 이름만 모은다
        try:
            j = ncs.index("정정후")
            seg = cs[j + 1:(body - 1 if starts else len(cs))]
            r["corr_items"] = [norm(seg[k])[:30] for k in range(0, len(seg) - 2, 3)]
        except ValueError:
            pass
    if starts:
        v, _ = _after(cs, ncs, body, lambda c: re.match(r"^1\.?투자구분", c) is not None)
        r["kind"] = v[0][:60] if v else None
    v, _ = _after(cs, ncs, body, lambda c: c.startswith("투자금액(원)"))
    r["amount"] = _num(v[0]) if v else None
    v, _ = _after(cs, ncs, body, lambda c: c.startswith("자기자본(원)"))
    r["equity"] = _num(v[0]) if v else None
    v, _ = _after(cs, ncs, body, lambda c: c.startswith("자기자본대비(%)"))
    r["pct"] = _num(v[0]) if v else None
    v, _ = _after(cs, ncs, body, lambda c: c.startswith("대규모법인여부"))
    r["large"] = norm(v[0]) if v else None
    v, _ = _after(cs, ncs, body, lambda c: re.match(r"^\d\.?투자목적", c) is not None)
    r["purpose"] = v[0][:200] if v else None
    v, i = _after(cs, ncs, body, lambda c: re.match(r"^\d\.?투자기간", c) is not None, span=4)
    if v:
        nv = [norm(x) for x in v]
        if nv and nv[0].startswith("시작일") and len(v) >= 4:
            r["start"], r["end"] = _date(v[1]), _date(v[3])
            r["start_raw"], r["end_raw"] = v[1][:30], v[3][:30]
        else:      # 옛 꼴: 한 칸에 '2016-01-01 ~ 2016-12-31'
            ds = re.findall(r"\d{4}\s*[-.년/]\s*\d{1,2}\s*[-.월/]\s*\d{1,2}", v[0])
            if ds:
                r["start"] = _date(ds[0]); r["end"] = _date(ds[1]) if len(ds) > 1 else None
            r["start_raw"] = v[0][:40]
    v, _ = _after(cs, ncs, body, lambda c: re.match(r"^\d\.?이사회결의일", c) is not None)
    r["board_date"] = _date(v[0]) if v else None
    v, _ = _after(cs, ncs, 0, lambda c: c in ("자회사명", "-회사명", "회사명") or c.startswith("자회사인"))
    r["subsidiary"] = v[0][:40] if v else None
    return r


CORE = ("amount", "equity", "pct", "purpose", "start", "end")


def get_doc(rcept_no):
    """캐시 → 없으면 DART. (본문 문자열, 새로 불렀는지)"""
    RAW.mkdir(parents=True, exist_ok=True)
    hit = sorted(RAW.glob("%s__*" % rcept_no))
    if hit:
        return "\n".join(p.read_text(encoding="utf-8") for p in hit), False
    files = kr_dart.document(rcept_no)
    for n, t in files.items():
        safe = re.sub(r"[^0-9A-Za-z._-]", "_", n)     # zip 안 이름에 역슬래시가 붙어 오는 옛 공시가 있다
        (RAW / ("%s__%s" % (rcept_no, safe))).write_text(t, encoding="utf-8")
    if not files:
        (RAW / ("%s__EMPTY" % rcept_no)).write_text("", encoding="utf-8")
    return "\n".join(files.values()), True


# ---------------------------------------------------------------- A. 색인
def index_part(con):
    res = {}
    res["scan_done"] = {ty: dict(months=n, first=a, last=b) for ty, n, a, b in
                        con.execute("select pblntf_ty,count(*),min(bgn),max(end) from scan_done group by 1")}
    rows = con.execute(
        "select rcept_no,pblntf_ty,corp_code,corp_name,stock_code,corp_cls,report_nm,rcept_dt,rm from filing_index "
        "where report_nm like '%시설투자%' or report_nm like '%유형자산양수%' or report_nm like '%유형자산취득%' "
        "or report_nm like '%타법인주식및출자증권취득%' or replace(report_nm,' ','') like '%시설투자%'").fetchall()
    recs = []
    for no, ty, cc, cn, sc, cls, nm, dt, rm in rows:
        g, sub, pre = classify(nm)
        recs.append(dict(rcept_no=no, ty=ty, corp_code=cc, corp_name=cn, stock_code=sc, cls=cls, nm=norm(nm), dt=dt,
                         rm=rm, group=g, sub=sub, prefix=pre))
    res["title_shapes"] = collections.Counter((r["ty"] + " " + r["nm"]) for r in recs).most_common(60)
    # 연도 × 묶음 × 원/정정
    tab = collections.defaultdict(lambda: collections.Counter())
    for r in recs:
        key = "%s/%s/%s" % (r["group"], r["sub"], "orig" if not r["prefix"] else "corr" if "정정" in r["prefix"] else "attach")
        tab[key][r["dt"][:4]] += 1
    res["by_year"] = {k: dict(sorted(v.items())) for k, v in sorted(tab.items())}
    cap = [r for r in recs if r["group"] == "capex"]
    res["capex_total"] = len(cap)
    res["capex_by_cls_year"] = {}
    t2 = collections.defaultdict(collections.Counter)
    for r in cap:
        if not r["prefix"]:
            t2[r["cls"]][r["dt"][:4]] += 1
    res["capex_orig_by_cls_year"] = {k: dict(sorted(v.items())) for k, v in sorted(t2.items())}
    res["capex_prefix"] = collections.Counter(r["prefix"] or "(원공시)" for r in cap).most_common()
    res["capex_rm"] = collections.Counter((r["rm"] or "") for r in cap).most_common(12)
    orig = [r for r in cap if not r["prefix"]]
    corr = [r for r in cap if "정정" in r["prefix"]]
    res["capex_orig"] = len(orig); res["capex_corr"] = len(corr)
    # rm 칸의 '정' = "이 공시 뒤에 정정신고가 있다"(DART 안내) — 지금 시점의 꼬리표라 색인을 받은 날의 상태다
    res["rm_has_jeong"] = dict(orig="%d/%d" % (sum(1 for r in orig if "정" in (r["rm"] or "")), len(orig)),
                               corr="%d/%d" % (sum(1 for r in corr if "정" in (r["rm"] or "")), len(corr)))
    oy = collections.defaultdict(lambda: [0, 0])
    for r in orig:
        oy[r["dt"][:4]][0] += 1; oy[r["dt"][:4]][1] += int("정" in (r["rm"] or ""))
    res["orig_rm_jeong_by_year"] = {y: "%d/%d" % (v[1], v[0]) for y, v in sorted(oy.items())}
    res["capex_etc_titles"] = collections.Counter(r["nm"] for r in cap if r["sub"] == "etc").most_common()
    res["capex_orig_by_month"] = dict(sorted(collections.Counter(r["dt"][4:6] for r in orig).items()))
    res["corr_per_orig"] = round(len(corr) / len(orig), 4) if orig else None
    # 회사 단위
    by_corp = collections.defaultdict(list)
    for r in cap:
        by_corp[r["corp_code"]].append(r)
    oc = collections.Counter(r["corp_code"] for r in orig)
    res["corps_with_orig"] = len(oc)
    res["orig_per_corp_dist"] = dict(sorted(collections.Counter(min(v, 6) for v in oc.values()).items()))
    res["no_stock_code_orig"] = sum(1 for r in orig if not (r["stock_code"] or "").strip())
    # 같은 회사·같은 날 원공시 두 건 이상
    sd = collections.Counter((r["corp_code"], r["dt"]) for r in orig)
    res["same_corp_same_day_orig_extra"] = sum(v - 1 for v in sd.values() if v > 1)
    # 정정이 한 번이라도 뒤따른 원공시(어림 — 같은 회사에서 원공시 뒤, 다음 원공시 전에 온 정정)
    followed = 0; n_corr_linked = 0; orphan_corr = 0; lag_days = []
    for cc, lst in by_corp.items():
        lst.sort(key=lambda r: r["rcept_no"])
        cur = None; cur_has = False
        for r in lst:
            if not r["prefix"]:
                if cur is not None and cur_has:
                    followed += 1
                cur, cur_has = r, False
            elif "정정" in r["prefix"]:
                if cur is None:
                    orphan_corr += 1
                else:
                    n_corr_linked += 1
                    if not cur_has:
                        d0 = date(int(cur["dt"][:4]), int(cur["dt"][4:6]), int(cur["dt"][6:]))
                        d1 = date(int(r["dt"][:4]), int(r["dt"][4:6]), int(r["dt"][6:]))
                        lag_days.append((d1 - d0).days)
                    cur_has = True
        if cur is not None and cur_has:
            followed += 1
    res["orig_followed_by_corr_approx"] = followed
    res["orig_followed_share_approx"] = round(followed / len(orig), 4) if orig else None
    res["corr_without_prior_orig_in_index"] = orphan_corr
    if lag_days:
        ls = sorted(lag_days)
        res["first_corr_lag_days"] = dict(n=len(ls), median=ls[len(ls) // 2], p25=ls[len(ls) // 4], p75=ls[3 * len(ls) // 4],
                                          within_7d=sum(1 for x in ls if x <= 7), over_180d=sum(1 for x in ls if x > 180))
    return res, cap


# ---------------------------------------------------------------- B. 표본
def pick_sample(cap, per_year, n_corr, n_auto, n_sub):
    rnd = random.Random(SEED)
    plain_o = collections.defaultdict(list)
    for r in cap:
        if r["sub"] == "plain" and not r["prefix"]:
            plain_o[r["dt"][:4]].append(r)
    sample = []
    for y in sorted(plain_o):
        lst = sorted(plain_o[y], key=lambda r: r["rcept_no"])
        for r in rnd.sample(lst, min(per_year, len(lst))):
            sample.append(("orig", r))
    for label, pred, n in (("corr", lambda r: r["sub"] == "plain" and "정정" in r["prefix"], n_corr),
                           ("auto", lambda r: r["sub"] == "auto" and not r["prefix"], n_auto),
                           ("sub", lambda r: r["sub"] == "sub" and not r["prefix"], n_sub)):
        lst = sorted([r for r in cap if pred(r)], key=lambda r: r["rcept_no"])
        # 연도 고르게: 연도별로 섞어 돌아가며 뽑는다
        byy = collections.defaultdict(list)
        for r in lst:
            byy[r["dt"][:4]].append(r)
        for y in byy:
            rnd.shuffle(byy[y])
        got = []
        while len(got) < n and any(byy.values()):
            for y in sorted(byy):
                if byy[y] and len(got) < n:
                    got.append(byy[y].pop())
        sample += [(label, r) for r in got]
    return sample


def sample_part(sample):
    out = []; new_calls = 0; t0 = time.time(); stopped = None; sizes = []
    for label, r in sample:
        try:
            txt, new = get_doc(r["rcept_no"])
        except kr_dart.BudgetError as e:
            stopped = str(e); break
        new_calls += int(new)
        sizes.append(len(txt.encode("utf-8")))
        p = parse(txt) if txt else dict(empty=True)
        p.update(label=label, rcept_no=r["rcept_no"], dt=r["dt"], cls=r["cls"], corp_name=r["corp_name"], nm=r["nm"], rm=r["rm"])
        # 딸린 점검
        if p.get("amount") and p.get("equity") and p.get("pct") is not None:
            calc = p["amount"] / p["equity"] * 100 if p["equity"] else None
            p["pct_calc"] = round(calc, 2) if calc is not None else None
            p["pct_ok"] = calc is not None and abs(calc - p["pct"]) <= max(0.15, 0.01 * abs(p["pct"]))
        if p.get("board_date"):
            d = p["board_date"].replace("-", "")
            p["board_to_rcept_days"] = (date(int(r["dt"][:4]), int(r["dt"][4:6]), int(r["dt"][6:])) -
                                        date(int(d[:4]), int(d[4:6]), int(d[6:]))).days
        if p.get("start"):
            d = p["start"].replace("-", "")
            p["start_minus_rcept_days"] = (date(int(d[:4]), int(d[4:6]), int(d[6:])) -
                                           date(int(r["dt"][:4]), int(r["dt"][4:6]), int(r["dt"][6:]))).days
        out.append(p)
    return out, dict(new_calls=new_calls, secs=round(time.time() - t0, 1), stopped=stopped,
                     doc_bytes_median=int(statistics.median(sizes)) if sizes else None,
                     doc_bytes_mean=int(statistics.mean(sizes)) if sizes else None)


def summarize(ps):
    res = {}
    for label in ("orig", "corr", "auto", "sub"):
        g = [p for p in ps if p["label"] == label]
        if not g:
            continue
        s = dict(n=len(g), empty=sum(1 for p in g if p.get("empty")))
        for f in CORE + ("kind", "board_date", "large"):
            s["ok_" + f] = sum(1 for p in g if p.get(f) not in (None, ""))
        s["all_core"] = sum(1 for p in g if all(p.get(f) not in (None, "") for f in CORE))
        s["all_core_but_end"] = sum(1 for p in g if all(p.get(f) not in (None, "") for f in CORE if f != "end"))
        s["pct_checked"] = sum(1 for p in g if "pct_ok" in p)
        s["pct_ok"] = sum(1 for p in g if p.get("pct_ok"))
        by_year = collections.defaultdict(lambda: [0, 0])
        for p in g:
            by_year[p["dt"][:4]][0] += 1
            by_year[p["dt"][:4]][1] += int(all(p.get(f) not in (None, "") for f in CORE))
        s["all_core_by_year"] = {y: "%d/%d" % (v[1], v[0]) for y, v in sorted(by_year.items())}
        pcts = sorted(p["pct"] for p in g if p.get("pct") is not None)
        if pcts:
            s["pct_dist"] = dict(n=len(pcts), min=pcts[0], p25=pcts[len(pcts) // 4], median=pcts[len(pcts) // 2],
                                 p75=pcts[3 * len(pcts) // 4], max=pcts[-1],
                                 lt5=sum(1 for x in pcts if x < 5), b5_10=sum(1 for x in pcts if 5 <= x < 10),
                                 b10_20=sum(1 for x in pcts if 10 <= x < 20), b20_50=sum(1 for x in pcts if 20 <= x < 50),
                                 ge50=sum(1 for x in pcts if x >= 50), ge100=sum(1 for x in pcts if x >= 100))
        s["large"] = collections.Counter(p.get("large") for p in g if not p.get("empty")).most_common()
        s["below10_detail"] = [(p["rcept_no"], p["cls"], p["corp_name"], p["pct"], p.get("large")) for p in g
                               if p.get("pct") is not None and p["pct"] < 10]
        s["equity_nonpos"] = sum(1 for p in g if p.get("equity") is not None and p["equity"] <= 0)
        lags = sorted(p["board_to_rcept_days"] for p in g if "board_to_rcept_days" in p)
        if lags:
            s["board_to_rcept_days"] = dict(n=len(lags), same_day=sum(1 for x in lags if x == 0), d1=sum(1 for x in lags if x == 1),
                                            d2_7=sum(1 for x in lags if 2 <= x <= 7), over7=sum(1 for x in lags if x > 7),
                                            neg=sum(1 for x in lags if x < 0), max=lags[-1])
        st = sorted(p["start_minus_rcept_days"] for p in g if "start_minus_rcept_days" in p)
        if st:
            s["start_minus_rcept_days"] = dict(n=len(st), before_filing=sum(1 for x in st if x < 0),
                                               more_than_30d_before=sum(1 for x in st if x < -30), min=st[0], median=st[len(st) // 2])
        dur = []
        for p in g:
            if p.get("start") and p.get("end"):
                a, b = p["start"].replace("-", ""), p["end"].replace("-", "")
                dur.append((date(int(b[:4]), int(b[4:6]), int(b[6:])) - date(int(a[:4]), int(a[4:6]), int(a[6:]))).days)
        if dur:
            dur.sort()
            s["duration_days"] = dict(n=len(dur), median=dur[len(dur) // 2], le30=sum(1 for x in dur if x <= 30),
                                      over365=sum(1 for x in dur if x > 365), neg=sum(1 for x in dur if x < 0))
        if label == "corr":
            s["is_corr_detected"] = sum(1 for p in g if p.get("is_corr"))
            s["orig_date_found"] = sum(1 for p in g if p.get("corr_orig_date"))
            items = collections.Counter()
            cat = collections.Counter()
            for p in g:
                its = p.get("corr_items") or []
                for it in set(its):
                    items[it] += 1
                j = "".join(its)
                a = "금액" in j or "자기자본대비" in j
                b = "기간" in j or "종료일" in j or "시작일" in j
                cat["금액+기간" if a and b else "금액만" if a else "기간만" if b else "그 밖(기타 참고사항·목적 등)" if its else "항목 못 읽음"] += 1
            s["corr_items"] = items.most_common(15)
            s["corr_category"] = cat.most_common()
            lag = []
            for p in g:
                if p.get("corr_orig_date"):
                    a = p["corr_orig_date"].replace("-", "")
                    lag.append((date(int(p["dt"][:4]), int(p["dt"][4:6]), int(p["dt"][6:])) - date(int(a[:4]), int(a[4:6]), int(a[6:]))).days)
            if lag:
                lag.sort()
                s["corr_lag_days_from_orig"] = dict(n=len(lag), median=lag[len(lag) // 2], within7=sum(1 for x in lag if x <= 7),
                                                    over365=sum(1 for x in lag if x > 365), max=lag[-1])
        res[label] = s
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index-only", action="store_true")
    ap.add_argument("--per-year", type=int, default=5)
    ap.add_argument("--corr", type=int, default=22)
    ap.add_argument("--auto", type=int, default=8)
    ap.add_argument("--sub", type=int, default=8)
    a = ap.parse_args()
    con = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    idx, cap = index_part(con)
    result = dict(made_at=time.strftime("%Y-%m-%d %H:%M:%S"), seed=SEED, index=idx)
    if not a.index_only:
        sample = pick_sample(cap, a.per_year, a.corr, a.auto, a.sub)
        ps, run = sample_part(sample)
        result["sample_run"] = run
        result["sample_summary"] = summarize(ps)
        result["sample_rows"] = ps
    result["dart_calls_used_by_tag"] = kr_dart.used()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    brief = {k: v for k, v in result.items() if k != "sample_rows"}
    print(json.dumps(brief, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
