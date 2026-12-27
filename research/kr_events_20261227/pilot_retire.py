# -*- coding: utf-8 -*-
"""pilot_retire.py — kr_events_20261227 · 축 '자기주식 소각 결정' 전수 파일럿 (연구용 · 2026-12-27)

수익률·주가는 보지 않는다. 시세 DB 를 열지 않는다. 사건 수·연도 분포·오분류·호출량·시간·용량만.
DART 는 kr_dart 로만(tag=pilot_retire · 예산 2100). 받은 원문은 raw/retire/ 에 남기고, 앞 실측이
raw/probe_retire/ · raw/verify_retire/ 에 받아 둔 것은 다시 부르지 않고 옮겨 쓴다.

단계:
  python -X utf8 pilot_retire.py fetch    # 원문 받기(이어 받기 · 한 번에 최대 8분)
  python -X utf8 pilot_retire.py build    # 파싱 → pilot_retire.db 적재(schema.sql 그대로) → 집계 → out_pilot_retire.json · pilot_retire.md
  python -X utf8 pilot_retire.py eye N    # 눈 대조용: 종류별로 N건씩 원문 줄을 찍는다

검증자(verify_retire.md) 정정 반영:
  ① 제목은 공백·가운뎃점을 지운 뒤 '주식소각결정' 시작(본인 회사) · 꼬리 '(…)' 허용 · '(철회)'는 따로
  ② 상환(전환)우선주 = '보통주 칸이 비고 종류주식만 있음'(기타 칸 낱말로 붙이지 않는다)
  ③ 규모 = 원공시 원문의 소각 주식 수 ÷ 발행주식총수(정정본 값은 정정본 번호 밑에만)
  ④ 자회사의 주요경영사항은 사건에서 빼고 딸린 줄
  ⑤ 공시 때 시장 = rm 의 유/코/넥(코넥스 제외)
  ⑥ 같은 회사가 30일 안에 다시 낸 것 표시
"""
import os
import sys
import re
import json
import time
import shutil
import sqlite3
import hashlib
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["KR_DART_TAG"] = "pilot_retire"
os.environ["KR_DART_BUDGET"] = "2100"
import kr_dart  # noqa: E402

RAW = HERE / "raw" / "retire"
OLD = [HERE / "raw" / "probe_retire", HERE / "raw" / "verify_retire"]
IDX = HERE / "kr_events_pilot.db"
DB = HERE / "pilot_retire.db"
OUT = HERE / "out_pilot_retire.json"
MD = HERE / "pilot_retire.md"
FLOG = HERE / "out_pilot_retire_fetchlog.json"
RULE = "retire_r1"
PARSER = "retire_p1"
RUN_ID = "pilot_retire_index_I_20261227"
LAW_DT = "20260306"
K41_KW = ["자기주식취득결정", "자기주식취득신탁계약체결결정", "자기주식처분결정", "자기주식취득신탁계약해지결정",
          "감자결정", "유상증자결정", "전환사채권발행결정", "무상증자결정"]
K41_WIN = ("20230601", "20261130")

NUM = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
DATE = re.compile(r"(20\d\d)\s*[-.년/]\s*(\d{1,2})\s*[-.월/]\s*(\d{1,2})")


def now_z():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ro():
    return sqlite3.connect("file:%s?mode=ro" % IDX.as_posix(), uri=True)


def squash(s):
    return re.sub(r"[\s·ㆍ・‧]", "", s or "")


def num(s):
    m = NUM.search(s or "")
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def dt(s):
    m = DATE.search(s or "")
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    except ValueError:
        return None


def D8(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def iso(s):
    return "%s-%s-%s" % (s[:4], s[4:6], s[6:8])


# ---------------------------------------------------------------- 제목 가르기 (①)
def split_title(t):
    s = squash(t)
    pre = []
    while s.startswith("["):
        j = s.find("]")
        if j < 0:
            break
        pre.append(s[1:j])
        s = s[j + 1:]
    return pre, s


def classify_title(report_nm, rm):
    pre, body = split_title(report_nm)
    if "주식소각결정" not in body:
        return None
    is_sub = ("자회사" in body) or ("종속회사" in body)
    starts = body.startswith("주식소각결정")
    suffix = body[len("주식소각결정"):] if starts else ""
    if not pre:
        pk = "orig"
    elif pre[0] in ("기재정정", "첨부정정", "첨부추가", "연장결정", "정정명령부과"):
        pk = pre[0]
    else:
        pk = "기타"
    is_wd = int("철회" in suffix)
    rcps_title = ("상환" in suffix and "우선주" in suffix) and not is_sub
    if is_sub:
        ek = "retire_sub"
    elif not starts:
        ek = "none"
    elif is_wd:
        ek = "retire_withdraw"
    elif rcps_title:
        ek = "retire_rcps"
    else:
        ek = "retire"
    mkt = "Y" if "유" in (rm or "") else "K" if "코" in (rm or "") else "N" if "넥" in (rm or "") else ""
    return {"pre": pre, "body": body, "prefix_kind": pk, "prefix_raw": "".join("[%s]" % p for p in pre), "suffix_raw": suffix,
            "is_sub": int(is_sub), "is_withdraw": is_wd, "is_vol": int("자율공시" in body), "event_kind": ek,
            "mkt_then": mkt, "mkt_src": "rm" if mkt else ""}


def load_set(con):
    rows = con.execute("SELECT rcept_no, corp_code, corp_name, stock_code, corp_cls, report_nm, rcept_dt, rm, first_seen_at, seen_mode, pblntf_ty "
                       "FROM filing_index WHERE pblntf_ty='I' AND report_nm LIKE '%소각%' ORDER BY rcept_no").fetchall()
    out = []
    for r in rows:
        c = classify_title(r[5], r[7])
        if c is None:
            continue
        out.append({"rcept_no": r[0], "corp_code": r[1], "corp_name": r[2], "stock_code": (r[3] or "").strip(), "corp_cls": r[4],
                    "report_nm": r[5], "rcept_dt": r[6], "rm": r[7] or "", "first_seen_at": r[8], "seen_mode": r[9], "ty": r[10], **c})
    return out


# ---------------------------------------------------------------- 원문 받기
def raw_path(rc):
    return RAW / ("doc_%s.json" % rc)


def log_status():
    """calls.log 에서 document 호출의 마지막 상태(접수번호별)."""
    st = {}
    with open(kr_dart.LOG, encoding="utf-8") as f:
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) < 5 or p[2] != "document":
                continue
            m = re.search(r'"rcept_no": "(\d{14})"', p[3])
            if m:
                st[m.group(1)] = p[4]
    return st


def stage_fetch(limit_sec=480):
    RAW.mkdir(parents=True, exist_ok=True)
    con = ro()
    S = load_set(con)
    st = log_status()
    t0 = time.time()
    reused = fetched = had = retry = 0
    stopped = None
    for x in S:
        rc = x["rcept_no"]
        fn = raw_path(rc)
        if fn.exists():
            # 빈 것인데 그 까닭이 연결 실패였으면 다시 받는다
            if fn.stat().st_size <= 2 and st.get(rc, "").startswith(("REQUEST_ERROR", "ERR")):
                fn.unlink(); retry += 1
            else:
                had += 1
                continue
        src = next((o / fn.name for o in OLD if (o / fn.name).exists()), None)
        if src is not None and not (src.stat().st_size <= 2 and st.get(rc, "").startswith(("REQUEST_ERROR", "ERR"))):
            shutil.copy2(src, fn)
            reused += 1
            continue
        if time.time() - t0 > limit_sec:
            stopped = "time"
            break
        try:
            files = kr_dart.document(rc)
        except kr_dart.BudgetError as e:
            stopped = "budget: %s" % e
            break
        fn.write_text(json.dumps(files, ensure_ascii=False), encoding="utf-8")
        fetched += 1
    n_have = sum(1 for x in S if raw_path(x["rcept_no"]).exists())
    rec = {"at": now_z(), "sec": round(time.time() - t0, 1), "fetched": fetched, "reused_from_probe": reused, "already": had,
           "retry": retry, "stopped": stopped, "have": n_have, "need": len(S), "tag_used": kr_dart.used(), "day_total": kr_dart.day_total()}
    log = json.loads(FLOG.read_text(encoding="utf-8")) if FLOG.exists() else []
    log.append(rec)
    FLOG.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(rec, ensure_ascii=False))


# ---------------------------------------------------------------- 파서
def parse(files):
    """원문 → 칸. 정정 공시는 앞에 정정표, 뒤에 고친 본문 — 같은 이름의 번호 항목은 '마지막 것'을 쓴다."""
    rows = []
    for k in sorted(files):
        rows += kr_dart.html_to_rows(files[k])
    o = {"n_rows": len(rows)}
    last = None
    for r in rows:
        c0 = squash(r[0])
        numbered = bool(re.match(r"^\d+\.", c0))
        if c0.startswith("3.정정사유") or c0 == "정정사유":
            o["corr_reason"] = r[-1][:300]
        if "정정관련공시서류제출일" in c0:
            o["corr_submit_dt"] = dt(r[-1])
        if numbered:
            last = c0
        if numbered and "소각할주식의종류와수" in c0:
            o["n_ostk"] = num(r[-1]) if len(r) > 1 else None; last = "N"
            o["n_ostk_seen"] = True
        elif numbered and "발행주식총수" in c0:
            o["tot_ostk"] = num(r[-1]) if len(r) > 1 else None; last = "T"
        elif c0.startswith("종류주식") and last == "N":
            o["n_estk"] = num(r[-1]) if len(r) > 1 else None
        elif c0.startswith("종류주식") and last == "T":
            o["tot_estk"] = num(r[-1]) if len(r) > 1 else None
        elif numbered and "1주당가액" in c0:
            o["par"] = num(r[-1])
        elif numbered and "소각예정금액" in c0:
            o["amount"] = num(r[-1])
        elif numbered and "취득예정기간" in c0:
            o["acq_bgn"] = dt(r[-1]); last = "P"
        elif c0.startswith("종료일") and last == "P":
            o["acq_end"] = dt(r[-1])
        elif numbered and "소각할주식의취득방법" in c0:
            o["acq_mth"] = r[-1][:200]
        elif re.match(r"^\d+\.소각예정일", c0):
            o["retire_dt"] = dt(r[-1]); o["retire_dt_raw"] = r[-1][:60]
        elif numbered and "이사회결의일" in c0:
            o["board_dt"] = dt(r[-1])
        elif re.match(r"^\d+\.기타투자판단", c0):
            o["etc"] = r[-1]
        elif c0 in ("자회사인", "종속회사인") and len(r) > 1 and "sub_row" not in o:
            o["sub_row"] = r[1][:120]
    for k in ("n_ostk", "n_estk", "tot_ostk", "tot_estk"):
        if o.get(k) is not None and o[k] <= 0:
            o[k] = None
    etc = squash(o.get("etc", ""))
    mth = squash(o.get("acq_mth", ""))
    no_cap = bool(re.search(r"자본금(의|은|이)?(감소|변동)(는|은|가|이)?없", etc)) or "자본금의감소없" in etc or "자본금감소는없" in etc \
        or bool(re.search(r"자본금(은|이|의)?감소(하지|되지)(않|아니)", etc)) or bool(re.search(r"자본금및자본준비금의감소(는|은)?없", etc))
    law343 = "343조" in etc
    profit = "배당가능이익" in etc or "이익잉여금" in etc or "이익소각" in etc
    redeem_word = ("상환" in etc and ("우선주" in etc or "상환주" in etc)) or "상환" in mth
    capred = ("감자" in etc or "438조" in etc or "자본감소" in etc) and not no_cap and not law343
    o["flags"] = {"no_cap": no_cap, "law343": law343, "profit": profit, "redeem_word": redeem_word, "capred": capred}
    # ---- 종류 (②): 보통주 칸이 비고 종류주식만 있으면 상환(전환)우선주
    if not rows:
        kind = "no_doc"
    elif not o.get("n_ostk") and o.get("n_estk"):
        # 보통주 칸이 비고 종류주식만: 상환 낱말이 있으면 상환(전환)우선주 상환, 없으면 '우선주 자기주식' 소각(전수에서 새로 나온 갈래)
        kind = "redeemable_pref" if redeem_word else "pref_treasury"
    elif o.get("n_ostk"):
        if capred:
            kind = "capital_reduction"
        elif no_cap or law343 or profit:
            kind = "profit_retire"
        else:
            kind = "unknown_common"
    else:
        kind = "parse_fail"
    o["kind"] = kind
    # 옛 낱말 규칙(실측자 코드)으로 붙였을 때의 종류 — 오분류 비교용
    o["kind_wordrule"] = ("redeemable_pref" if redeem_word else "capital_reduction" if capred
                          else "profit_retire" if (no_cap or law343 or profit) else "unknown")
    # ---- 새로 사서 소각 / 이미 가진 것
    held_kw = bool(re.search(r"기취득|기보유|보유(중인|중|하고있는)?자기주식|旣|이미취득", mth))
    buy_kw = bool(re.search(r"장내|장외|신탁|공개매수", mth))
    if held_kw and o.get("acq_bgn") and buy_kw:
        src = "mixed"
    elif held_kw:
        src = "held"
    elif o.get("acq_bgn"):
        src = "new_buy"
    elif "acq_mth" in o and not buy_kw:
        src = "held"
    else:
        src = "unknown"
    o["source"] = src
    if o.get("n_ostk") and o.get("tot_ostk"):
        o["pct_ostk"] = round(100.0 * o["n_ostk"] / o["tot_ostk"], 4)
    return o


def load_doc(rc):
    fn = raw_path(rc)
    if not fn.exists():
        return None
    return json.loads(fn.read_text(encoding="utf-8"))


def doc_meta(rc, files, st):
    fn = raw_path(rc)
    body = "".join("%s\n%s" % (k, files[k]) for k in sorted(files)).encode("utf-8")
    ok = bool(files)
    status = "000" if ok else (st.get(rc) if st.get(rc) and st.get(rc) != "000" else "EMPTY")
    return {"fetched_at": datetime.fromtimestamp(fn.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "status": status, "sha256": hashlib.sha256(body).hexdigest() if ok else "", "bytes": len(body) if ok else 0}


# ---------------------------------------------------------------- 집계 도구
def med(v):
    v = sorted(v)
    return v[len(v) // 2] if v else None


def qtl(v):
    v = sorted(v)
    if not v:
        return None
    return {"n": len(v), "min": v[0], "p25": v[len(v) // 4], "median": v[len(v) // 2], "p75": v[3 * len(v) // 4], "max": v[-1]}


def cnt(it):
    d = {}
    for x in it:
        d[x] = d.get(x, 0) + 1
    return dict(sorted(d.items(), key=lambda kv: str(kv[0])))


FIELDS = [("n_ostk", "주", "소각할 보통주 수"), ("n_estk", "주", "소각할 종류주식 수"), ("tot_ostk", "주", "발행 보통주 총수"),
          ("tot_estk", "주", "발행 종류주식 총수"), ("pct_ostk", "%", "n_ostk/tot_ostk*100 (그 공시 원문 값)"), ("par", "원", "1주당 가액"),
          ("amount", "원", "소각예정금액(잣대가 회사마다 다름)"), ("acq_bgn", "날짜", "취득 예정 시작일"), ("acq_end", "날짜", "취득 예정 종료일"),
          ("acq_mth", "글", "취득방법 칸"), ("retire_dt", "날짜", "소각 예정일"), ("board_dt", "날짜", "이사회결의일"),
          ("kind", "글", "profit_retire/redeemable_pref/capital_reduction/unknown_common/parse_fail"),
          ("source", "글", "held/new_buy/mixed/unknown"), ("corr_reason", "글", "정정사유"), ("sub_row", "글", "자회사 이름이 든 줄")]
NUMF = {"n_ostk", "n_estk", "tot_ostk", "tot_estk", "pct_ostk", "par", "amount"}


# ---------------------------------------------------------------- build
def stage_build():
    t0 = time.time()
    con = ro()
    S = load_set(con)
    st = log_status()
    by_rc = {x["rcept_no"]: x for x in S}
    fit = []          # 스키마가 안 맞는 곳
    skipped = {}      # 건너뛴 행 수

    # ---- 파싱
    for x in S:
        files = load_doc(x["rcept_no"])
        x["has_raw"] = files is not None
        x["doc"] = doc_meta(x["rcept_no"], files, st) if files is not None else None
        x["p"] = parse(files) if files else {"n_rows": 0, "kind": "no_doc", "kind_wordrule": "no_doc", "flags": {}, "source": "unknown"}

    own = [x for x in S if not x["is_sub"] and x["event_kind"] != "none"]
    sub = [x for x in S if x["is_sub"]]
    orig = [x for x in own if x["prefix_kind"] == "orig"]
    amend = [x for x in S if x["prefix_kind"] in ("기재정정", "첨부정정", "정정명령부과")]
    attach = [x for x in S if x["prefix_kind"] == "첨부추가"]
    # [첨부추가] 19건은 같은 회사의 맨제목 원공시가 같은 날에 없다(실측) — 제목만 바뀐 원공시로 보고 원공시와 같이 다룬다
    orig = sorted(orig + [x for x in attach if not x["is_sub"] and x["event_kind"] != "none"], key=lambda x: x["rcept_no"])

    # ---- 정정 → 원공시 연결(억지로 잇지 않는다)
    origs_by = {}
    for x in S:
        if x["prefix_kind"] in ("orig", "첨부추가"):
            origs_by.setdefault((x["corp_code"], x["is_sub"]), []).append(x)
    links = []
    resolved = {}
    for a in sorted(amend, key=lambda x: x["rcept_no"]):
        pool = [o for o in origs_by.get((a["corp_code"], a["is_sub"]), [])
                if o["rcept_no"] < a["rcept_no"] and o["rcept_dt"] <= a["rcept_dt"] and (D8(a["rcept_dt"]) - D8(o["rcept_dt"])).days <= 460]
        method = "chain_walk"
        cands = pool
        if len(cands) > 1:
            sd = a["p"].get("corr_submit_dt")
            if sd:
                c2 = [o for o in cands if iso(o["rcept_dt"]) == sd]
                if c2:
                    cands, method = c2, "submit_dt_field"
        if len(cands) > 1:
            # 발행주식총수·액면이 같은 원공시만(정정이 안 바꾸는 칸)
            c2 = [o for o in cands if o["p"].get("tot_ostk") and o["p"].get("tot_ostk") == a["p"].get("tot_ostk")
                  and (o["p"].get("n_ostk") == a["p"].get("n_ostk") or o["p"].get("amount") == a["p"].get("amount")
                       or o["p"].get("board_dt") == a["p"].get("board_dt"))]
            if c2:
                cands, method = c2, "same_fields"
        n = len(cands)
        to = cands[0]["rcept_no"] if n == 1 else ""
        kind = "withdraws" if a["is_withdraw"] else "amends"
        links.append({"from": a["rcept_no"], "kind": kind, "to": to, "method": method, "n": n, "prefix": a["prefix_kind"], "is_sub": a["is_sub"]})
        a["link_to"] = to; a["link_n"] = n
        if to:
            resolved[a["rcept_no"]] = to
    amended_later = {}
    for l in links:
        if l["to"]:
            amended_later.setdefault(l["to"], []).append(l["from"])

    # ---- 자회사 줄 → 그 자회사 본인의 공시(이름 맞춤 · sub_mirror)
    own_by_dt = {}
    for x in own:
        own_by_dt.setdefault(x["rcept_dt"], []).append(x)
    sub_links = []
    for s in sub:
        row = s["p"].get("sub_row", "")
        nm = squash(row)
        nm = re.sub(r"\(주\)|㈜|주식회사", "", nm)
        s["sub_name"] = nm
        c = []
        if nm and s["prefix_kind"] == "orig":
            for dd in range(-3, 4):
                d2 = (D8(s["rcept_dt"]).toordinal() + dd)
                d2 = date.fromordinal(d2).strftime("%Y%m%d")
                for o in own_by_dt.get(d2, []):
                    if o["prefix_kind"] in ("orig", "첨부추가") and re.sub(r"\(주\)|㈜|주식회사", "", squash(o["corp_name"])) == nm and o["corp_code"] != s["corp_code"]:
                        c.append(o)
        s["mirror_n"] = len(c)
        if s["prefix_kind"] == "orig":
            sub_links.append({"from": s["rcept_no"], "to": c[0]["rcept_no"] if len(c) == 1 else "", "n": len(c), "name": nm})

    # ---- 사건 만들기: 본인 회사 원공시 전부(뺀 것은 이유와 함께) + 원공시를 못 찾은 정정
    prev_dt = {}
    seen_day = {}
    events = []
    for x in sorted(orig, key=lambda x: x["rcept_no"]):
        p = x["p"]
        key = (x["corp_code"], x["rcept_dt"])
        seen_day.setdefault(key, []).append(x["rcept_no"])
    for x in sorted(orig, key=lambda x: x["rcept_no"]):
        p = x["p"]
        key = (x["corp_code"], x["rcept_dt"])
        dup = len(seen_day[key]) > 1
        if x["is_withdraw"]:
            ex = "withdraw_title"
        elif x["mkt_then"] == "N":
            ex = "konex"
        elif not x["has_raw"]:
            ex = "not_fetched"
        elif p["kind"] == "no_doc":
            ex = "no_doc"
        elif p["kind"] == "parse_fail" or (p["kind"] not in ("redeemable_pref", "pref_treasury") and not p.get("tot_ostk")):
            ex = "parse_fail"
        elif p["kind"] == "redeemable_pref" or x["event_kind"] == "retire_rcps":
            ex = "rcps"
        elif p["kind"] == "pref_treasury":
            ex = "pref_treasury"
        elif p["kind"] != "profit_retire":
            ex = "other_kind:" + p["kind"]
        elif dup and seen_day[key][0] != x["rcept_no"]:
            ex = "same_day_dup"
        else:
            ex = ""
        gap = None
        if x["corp_code"] in prev_dt:
            gap = (D8(x["rcept_dt"]) - D8(prev_dt[x["corp_code"]])).days
        if not x["is_withdraw"]:
            if gap is None or gap > 0:
                prev_dt[x["corp_code"]] = x["rcept_dt"]
        sameB = [squash(r[0]) for r in con.execute(
            "SELECT report_nm FROM filing_index WHERE corp_code=? AND rcept_dt=? AND pblntf_ty='B'", (x["corp_code"], x["rcept_dt"]))]
        sameB_orig = [b for b in sameB if not b.startswith("[")]
        k41 = sorted({k for k in K41_KW for b in sameB_orig if k in b})
        events.append({"x": x, "excl": ex, "dup_group": ("%s:%s" % key) if dup else "", "gap_prev": gap,
                       "refile_30d": gap is not None and 0 < gap <= 30, "k41": k41,
                       "after_law": x["rcept_dt"] >= LAW_DT, "amended_later": len(amended_later.get(x["rcept_no"], []))})
    ev_amend = [a for a in amend if not a["is_sub"] and a["event_kind"] != "none" and a.get("link_n") == 0]

    # ================================================================ DB 적재(schema.sql 그대로)
    if DB.exists():
        DB.unlink()
    db = sqlite3.connect(DB.as_posix())
    db.executescript((HERE / "schema.sql").read_text(encoding="utf-8"))
    ins = {"filing": 0, "filing_class": 0, "filing_link": 0, "filing_doc": 0, "filing_fact": 0, "event": 0, "fact_field": 0}
    rej = {}

    def put(table, sql, args):
        try:
            db.execute(sql, args)
            ins[table] = ins.get(table, 0) + 1
            return True
        except sqlite3.Error as e:
            k = "%s: %s" % (table, str(e)[:90])
            rej.setdefault(k, {"n": 0, "example": None})
            rej[k]["n"] += 1
            if rej[k]["example"] is None:
                rej[k]["example"] = [str(a)[:60] for a in args]
            return False

    fs = sorted(x["first_seen_at"] for x in S)
    db.execute("INSERT INTO ledger_run(run_id, started_at, finished_at, mode, source, scope, n_selected, n_new, n_existing, n_calls) VALUES(?,?,?,?,?,?,?,?,?,?)",
               (RUN_ID, fs[0], fs[-1], "backfill", "dart_list",
                "I 2016-01-04~2026-12-24 · 제목에 '주식소각결정'(공백 지움) · 공용 색인 kr_events_pilot.db 에서 옮김", len(S), len(S), 0, 0))
    created = now_z()
    for x in S:
        put("filing", "INSERT INTO filing(rcept_no, corp_code, pblntf_ty, stock_code_seen, corp_name_seen, corp_cls_seen, report_nm_seen, rm_seen, rcept_dt, first_seen_at, seen_mode, run_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (x["rcept_no"], x["corp_code"], x["ty"], x["stock_code"], x["corp_name"] or "", x["corp_cls"], x["report_nm"], x["rm"], iso(x["rcept_dt"]),
             x["first_seen_at"], x["seen_mode"], RUN_ID))
    for x in S:
        put("filing_class", "INSERT INTO filing_class(rcept_no, corp_code, rule_ver, title_norm, axis, event_kind, prefix_kind, prefix_raw, suffix_raw, is_sub_filing, is_voluntary, is_withdraw, mkt_then, mkt_src, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (x["rcept_no"], x["corp_code"], RULE, "주식소각결정", "retire", x["event_kind"], x["prefix_kind"], x["prefix_raw"],
             x["suffix_raw"] if not x["is_sub"] else x["body"][len("주식소각결정"):], x["is_sub"], x["is_vol"], x["is_withdraw"], x["mkt_then"], x["mkt_src"], created))
    for l in links:
        put("filing_link", "INSERT INTO filing_link(from_rcept_no, link_kind, to_rcept_no, method, n_candidates, rule_ver, created_at) VALUES(?,?,?,?,?,?,?)",
            (l["from"], l["kind"], l["to"], l["method"], l["n"], RULE, created))
    for l in sub_links:
        put("filing_link", "INSERT INTO filing_link(from_rcept_no, link_kind, to_rcept_no, method, n_candidates, rule_ver, created_at) VALUES(?,?,?,?,?,?,?)",
            (l["from"], "sub_mirror", l["to"], "name_match", l["n"], RULE, created))
    for x in S:
        if x["doc"]:
            d = x["doc"]
            put("filing_doc", "INSERT INTO filing_doc(rcept_no, fetched_at, status, sha256, bytes) VALUES(?,?,?,?,?)",
                (x["rcept_no"], d["fetched_at"], d["status"], d["sha256"], d["bytes"]))
    for f, u, n in FIELDS:
        put("fact_field", "INSERT INTO fact_field(axis, field, unit, note) VALUES(?,?,?,?)", ("retire", f, u, n))
    for x in S:
        p = x["p"]
        if p["kind"] == "no_doc":
            continue
        for f, u, n in FIELDS:
            v = p.get(f)
            if v is None or v == "":
                continue
            if f in NUMF:
                put("filing_fact", "INSERT INTO filing_fact(rcept_no, parser_ver, src, seq, axis, field, val_num, val_text, flag, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (x["rcept_no"], PARSER, "doc", 0, "retire", f, float(v), None, "", created))
            else:
                put("filing_fact", "INSERT INTO filing_fact(rcept_no, parser_ver, src, seq, axis, field, val_num, val_text, flag, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (x["rcept_no"], PARSER, "doc", 0, "retire", f, None, str(v), "", created))
    known = now_z()
    for e in events:
        x = e["x"]
        put("event", "INSERT INTO event(event_id, rule_ver, event_kind, root_rcept_no, root_corp_code, subject_corp_code, subject_stock_code, subject_code_src, event_dt, known_at, entry_basis, dup_group, excl_reason, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("%s:%s#0" % (x["rcept_no"], x["corp_code"]), RULE, "retire", x["rcept_no"], x["corp_code"], x["corp_code"], x["stock_code"],
             "seen" if x["stock_code"] else "", iso(x["rcept_dt"]), known, "assumed_next_day", e["dup_group"], e["excl"], known))
    for a in ev_amend:
        put("event", "INSERT INTO event(event_id, rule_ver, event_kind, root_rcept_no, root_corp_code, subject_corp_code, subject_stock_code, subject_code_src, event_dt, known_at, entry_basis, dup_group, excl_reason, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("%s:%s#0" % (a["rcept_no"], a["corp_code"]), RULE, "retire", a["rcept_no"], a["corp_code"], a["corp_code"], a["stock_code"],
             "seen" if a["stock_code"] else "", iso(a["rcept_dt"]), known, "assumed_next_day", "", "pre_window_amend", known))
    db.commit()
    # 스키마 스스로 점검
    chk = {
        "v_run_check": db.execute("SELECT run_id, n_new, n_rows FROM v_run_check").fetchall(),
        "v_event_dup_suspect": db.execute("SELECT count(*) FROM v_event_dup_suspect").fetchone()[0],
        "v_orig_candidates": db.execute("SELECT event_kind, count(*) FROM v_orig_candidates GROUP BY 1").fetchall(),
        "event_clean_db": db.execute("SELECT count(*) FROM event WHERE rule_ver=? AND excl_reason=''", (RULE,)).fetchone()[0],
        "v_event_fact_pct_rows": db.execute("SELECT count(*) FROM v_event_fact f JOIN event e USING(event_id, rule_ver) WHERE f.field='pct_ostk' AND e.excl_reason=''").fetchone()[0],
        "tables": {t: db.execute("SELECT count(*) FROM %s" % t).fetchone()[0] for t in
                   ("ledger_run", "filing", "filing_class", "filing_link", "filing_doc", "fact_field", "filing_fact", "event")},
    }
    # 덧붙이기 전용이 실제 자료에서도 듣는지 한 번
    try:
        db.execute("UPDATE event SET excl_reason='x' WHERE rowid IN (SELECT rowid FROM event LIMIT 1)")
        chk["append_only_update_blocked"] = False
    except sqlite3.Error:
        chk["append_only_update_blocked"] = True
    db.rollback()
    db.close()

    # ================================================================ 집계
    clean = [e for e in events if e["excl"] == ""]
    res = {"made_at": now_z(), "rule_ver": RULE, "parser_ver": PARSER}
    res["titles"] = {
        "n_all": len(S),
        "by_group": cnt("%s|%s" % (x["prefix_kind"], x["event_kind"]) for x in S),
        "own_orig": len(orig), "own_amend": sum(1 for a in amend if not a["is_sub"]), "attach_added": len(attach),
        "sub_all": len(sub), "sub_orig": sum(1 for s in sub if s["prefix_kind"] == "orig"),
        "suffix_titles": cnt(x["suffix_raw"] for x in own if x["suffix_raw"]),
    }
    res["docs"] = {
        "have_raw": sum(1 for x in S if x["has_raw"]), "need": len(S),
        "status": cnt(x["doc"]["status"] for x in S if x["doc"]),
        "no_doc_by_prefix": cnt(x["prefix_kind"] for x in S if x["doc"] and x["doc"]["status"] != "000"),
        "raw_bytes_dir": sum(f.stat().st_size for f in RAW.glob("*.json")) if RAW.exists() else 0,
        "raw_files": len(list(RAW.glob("*.json"))) if RAW.exists() else 0,
        "avg_doc_bytes": round(sum(x["doc"]["bytes"] for x in S if x["doc"]) / max(1, sum(1 for x in S if x["doc"] and x["doc"]["bytes"]))),
    }
    # 파싱 성공률(원문이 온 것 중)
    def core_ok(p):
        return bool((p.get("n_ostk") or p.get("n_estk")) and (p.get("tot_ostk") or p.get("tot_estk")) and p.get("board_dt"))
    got = [x for x in S if x["p"]["kind"] != "no_doc"]
    res["parse"] = {
        "n_with_doc": len(got),
        "core_ok": sum(1 for x in got if core_ok(x["p"])),
        "core_ok_orig": "%d/%d" % (sum(1 for x in orig if core_ok(x["p"])), sum(1 for x in orig if x["p"]["kind"] != "no_doc")),
        "fail_list": [[x["rcept_no"], x["corp_name"], x["prefix_kind"], x["event_kind"], x["p"]["kind"], x["p"]["n_rows"],
                       {k: x["p"].get(k) for k in ("n_ostk", "n_estk", "tot_ostk", "board_dt")}] for x in got if not core_ok(x["p"])][:60],
        "field_cov_orig": {f: sum(1 for x in orig if x["p"].get(f) not in (None, "")) for f, _, _ in FIELDS[:12]},
        "kind_all_orig": cnt(x["p"]["kind"] for x in orig),
        "kind_vs_wordrule_orig": cnt("%s|word:%s" % (x["p"]["kind"], x["p"]["kind_wordrule"]) for x in orig),
        "pref_treasury_list": [[x["rcept_no"], x["corp_name"], x["rcept_dt"], x["mkt_then"]] for x in orig if x["p"]["kind"] == "pref_treasury"],
        "common_with_redeem_word": [[x["rcept_no"], x["corp_name"], x["rcept_dt"]] for x in orig
                                    if x["p"]["kind"] in ("profit_retire", "unknown_common", "capital_reduction") and x["p"]["flags"].get("redeem_word")],
        "board_ne_rcept_orig": sum(1 for x in orig if x["p"].get("board_dt") and x["p"]["board_dt"].replace("-", "") != x["rcept_dt"]),
    }
    # 깔때기
    res["funnel"] = {
        "titles_all": len(S), "minus_sub": len(sub), "minus_amend_own": sum(1 for a in amend if not a["is_sub"]),
        "attach_added_counted_as_orig": sum(1 for a in attach if not a["is_sub"]),
        "own_orig_incl_attach_added": len(orig), "excl": cnt(e["excl"] for e in events if e["excl"]), "clean": len(clean),
        "cross": {"konex_then": sum(1 for x in orig if x["mkt_then"] == "N"),
                  "rcps_all(incl konex)": sum(1 for x in orig if x["p"]["kind"] == "redeemable_pref" or x["event_kind"] == "retire_rcps"),
                  "rcps_in_konex": sum(1 for x in orig if x["mkt_then"] == "N" and (x["p"]["kind"] == "redeemable_pref" or x["event_kind"] == "retire_rcps")),
                  "rcps_title_suffix_orig": sum(1 for x in orig if x["event_kind"] == "retire_rcps"),
                  "same_day_groups": sum(1 for k, v in seen_day.items() if len(v) > 1)},
        "event_rows_pre_window_amend": len(ev_amend),
    }
    yrs = [str(y) for y in range(2016, 2027)]
    res["clean_by_year"] = {y: sum(1 for e in clean if e["x"]["rcept_dt"][:4] == y) for y in yrs}
    res["orig_by_year"] = {y: sum(1 for x in orig if x["rcept_dt"][:4] == y) for y in yrs}
    res["rcps_by_year"] = {y: sum(1 for e in events if e["excl"] == "rcps" and e["x"]["rcept_dt"][:4] == y) for y in yrs}
    res["clean_by_mkt"] = cnt(e["x"]["mkt_then"] for e in clean)
    res["clean_law"] = {"before_20260306": sum(1 for e in clean if not e["after_law"]), "after": sum(1 for e in clean if e["after_law"]),
                        "y2026_before": sum(1 for e in clean if not e["after_law"] and e["x"]["rcept_dt"][:4] == "2026")}
    pct = [e["x"]["p"]["pct_ostk"] for e in clean if e["x"]["p"].get("pct_ostk") is not None]
    res["pct"] = {"n": len(pct), "q": qtl(pct), "lt_0p1": sum(1 for v in pct if v < 0.1), "ge_1": sum(1 for v in pct if v >= 1.0),
                  "ge_100_suspect": sum(1 for v in pct if v >= 100),
                  "by_year_median": {y: med([e["x"]["p"]["pct_ostk"] for e in clean if e["x"]["rcept_dt"][:4] == y and e["x"]["p"].get("pct_ostk") is not None]) for y in yrs},
                  "lt_0p1_by_year": {y: sum(1 for e in clean if e["x"]["rcept_dt"][:4] == y and e["x"]["p"].get("pct_ostk") is not None and e["x"]["p"]["pct_ostk"] < 0.1) for y in yrs},
                  "ge_1_by_year": {y: sum(1 for e in clean if e["x"]["rcept_dt"][:4] == y and (e["x"]["p"].get("pct_ostk") or 0) >= 1.0) for y in yrs}}
    res["source_by_year"] = {y: cnt(e["x"]["p"]["source"] for e in clean if e["x"]["rcept_dt"][:4] == y) for y in yrs}
    res["source_all"] = cnt(e["x"]["p"]["source"] for e in clean)
    res["size_cov_clean"] = {f: sum(1 for e in clean if e["x"]["p"].get(f) not in (None, "")) for f in
                             ("n_ostk", "tot_ostk", "pct_ostk", "amount", "retire_dt", "board_dt", "acq_mth", "acq_bgn")}
    res["retire_dt_missing_by_source"] = cnt(e["x"]["p"]["source"] for e in clean if not e["x"]["p"].get("retire_dt"))
    lag = [(date.fromisoformat(e["x"]["p"]["retire_dt"]) - D8(e["x"]["rcept_dt"])).days for e in clean if e["x"]["p"].get("retire_dt")]
    res["lag_rcept_to_retire_days"] = {"q": qtl(lag), "negative": sum(1 for v in lag if v < 0)}
    res["k41_same_day"] = {
        "clean_any": sum(1 for e in clean if e["k41"]), "clean_none": sum(1 for e in clean if not e["k41"]),
        "by_kind": cnt(k for e in clean for k in e["k41"]),
        "in_window_clean": sum(1 for e in clean if K41_WIN[0] <= e["x"]["rcept_dt"] <= K41_WIN[1]),
        "in_window_any": sum(1 for e in clean if e["k41"] and K41_WIN[0] <= e["x"]["rcept_dt"] <= K41_WIN[1]),
        "buy_or_trust_only": sum(1 for e in clean if any(k in ("자기주식취득결정", "자기주식취득신탁계약체결결정") for k in e["k41"])),
    }
    res["refile"] = {"clean_refile_30d": sum(1 for e in clean if e["refile_30d"]),
                     "clean_refile_90d": sum(1 for e in clean if e["gap_prev"] is not None and 0 < e["gap_prev"] <= 90),
                     "clean_first_of_corp": sum(1 for e in clean if e["gap_prev"] is None),
                     "refile_30d_by_year": {y: sum(1 for e in clean if e["refile_30d"] and e["x"]["rcept_dt"][:4] == y) for y in yrs}}
    res["scope"] = {"clean_corps": len({e["x"]["corp_code"] for e in clean}), "clean_event_days": len({e["x"]["rcept_dt"] for e in clean}),
                    "max_per_corp": max(cnt(e["x"]["corp_code"] for e in clean).values()) if clean else 0,
                    "max_per_day": max(cnt(e["x"]["rcept_dt"] for e in clean).values()) if clean else 0,
                    "clean_no_stock_code": sum(1 for e in clean if not e["x"]["stock_code"]),
                    "clean_now_delisted_E": sum(1 for e in clean if e["x"]["corp_cls"] == "E"),
                    "clean_amended_later": sum(1 for e in clean if e["amended_later"]),
                    "clean_attach_added_title": sum(1 for e in clean if e["x"]["prefix_kind"] == "첨부추가")}
    la = [l for l in links if l["kind"] in ("amends", "withdraws")]
    res["links"] = {
        "amend_n": len(la), "one": sum(1 for l in la if l["n"] == 1), "zero": sum(1 for l in la if l["n"] == 0), "multi": sum(1 for l in la if l["n"] > 1),
        "own": {"n": sum(1 for l in la if not l["is_sub"]), "one": sum(1 for l in la if not l["is_sub"] and l["n"] == 1),
                "zero": sum(1 for l in la if not l["is_sub"] and l["n"] == 0), "multi": sum(1 for l in la if not l["is_sub"] and l["n"] > 1)},
        "method_of_one": cnt(l["method"] for l in la if l["n"] == 1),
        "attach_added_same_day_plain_orig": sum(1 for a in attach if any(o["rcept_dt"] == a["rcept_dt"] and o["prefix_kind"] == "orig"
                                                                      for o in origs_by.get((a["corp_code"], a["is_sub"]), []))),
        "multi_list": [[l["from"], by_rc[l["from"]]["corp_name"], l["n"]] for l in la if l["n"] > 1],
        "zero_by_year": cnt(by_rc[l["from"]]["rcept_dt"][:4] for l in la if l["n"] == 0),
        "sub_mirror": {"n": len(sub_links), "one": sum(1 for l in sub_links if l["n"] == 1), "zero": sum(1 for l in sub_links if l["n"] == 0),
                       "multi": sum(1 for l in sub_links if l["n"] > 1), "name_found": sum(1 for l in sub_links if l["name"])},
    }
    # 정정이 무엇을 고치나(원공시가 딱 1건으로 이어진 정정) · 철회
    chg = {"n": 0, "n_ostk_changed": 0, "retire_dt_filled": 0, "retire_dt_changed": 0, "amount_changed": 0, "reason_withdraw": 0}
    dn = []
    wd_list = []
    for a in amend:
        if a["is_sub"]:
            continue
        r = squash(a["p"].get("corr_reason", ""))
        if "철회" in r or "취소" in r or a["is_withdraw"]:
            chg["reason_withdraw"] += 1
            wd_list.append([a["rcept_no"], a["corp_name"], a["report_nm"].strip(), (a["p"].get("corr_reason") or "")[:80], a.get("link_to", "")])
        if not a.get("link_to") or a["p"]["kind"] == "no_doc":
            continue
        o = by_rc[a["link_to"]]["p"]
        chg["n"] += 1
        if o.get("n_ostk") and a["p"].get("n_ostk") and o["n_ostk"] != a["p"]["n_ostk"]:
            chg["n_ostk_changed"] += 1
            dn.append(round(100.0 * (a["p"]["n_ostk"] / o["n_ostk"] - 1), 2))
        if not o.get("retire_dt") and a["p"].get("retire_dt"):
            chg["retire_dt_filled"] += 1
        if o.get("retire_dt") and a["p"].get("retire_dt") and o["retire_dt"] != a["p"]["retire_dt"]:
            chg["retire_dt_changed"] += 1
        if o.get("amount") and a["p"].get("amount") and o["amount"] != a["p"]["amount"]:
            chg["amount_changed"] += 1
    chg["n_ostk_change_pct"] = qtl(dn)
    chg["withdraw_list"] = wd_list[:20]
    res["amend_changes"] = chg
    res["pct_same_day_sum_note"] = "같은 날 두 건은 수량이 서로 다른 별개 결정(새로 삼 + 가진 것) — 사건은 앞 것 1건만 세고 규모는 앞 것 값. 더할지는 사전등록이 정한다"
    res["same_day_dups"] = [[k[0], k[1], v, [by_rc[r]["p"].get("n_ostk") for r in v], [by_rc[r]["p"].get("n_estk") for r in v],
                             [by_rc[r]["p"].get("source") for r in v]] for k, v in seen_day.items() if len(v) > 1]
    res["other_kind_list"] = [[e["x"]["rcept_no"], e["x"]["corp_name"], e["excl"], e["x"]["p"].get("n_ostk"), (e["x"]["p"].get("etc") or "")[:160]]
                              for e in events if e["excl"].startswith("other_kind") or e["excl"] == "parse_fail"][:60]
    res["schema"] = {"inserted": ins, "rejected": rej, "skipped": skipped, "check": chk, "fit_issues": fit}
    flog = json.loads(FLOG.read_text(encoding="utf-8")) if FLOG.exists() else []
    res["cost"] = {"calls_tag": kr_dart.used(), "day_total": kr_dart.day_total(),
                   "fetch_sec": round(sum(r["sec"] for r in flog), 1), "fetched": sum(r["fetched"] for r in flog),
                   "reused_from_probe": sum(r["reused_from_probe"] for r in flog),
                   "build_sec": round(time.time() - t0, 1), "db_bytes": DB.stat().st_size,
                   "raw_bytes": res["docs"]["raw_bytes_dir"]}
    # 사건 목록(수익률 없음 — 다음 단계·독립 재검용)
    res["events"] = [{"rcept_no": e["x"]["rcept_no"], "corp_code": e["x"]["corp_code"], "corp": e["x"]["corp_name"], "stock_code": e["x"]["stock_code"],
                      "rcept_dt": e["x"]["rcept_dt"], "mkt_then": e["x"]["mkt_then"], "excl": e["excl"], "kind": e["x"]["p"]["kind"],
                      "source": e["x"]["p"]["source"], "n_ostk": e["x"]["p"].get("n_ostk"), "n_estk": e["x"]["p"].get("n_estk"),
                      "tot_ostk": e["x"]["p"].get("tot_ostk"), "pct_ostk": e["x"]["p"].get("pct_ostk"), "retire_dt": e["x"]["p"].get("retire_dt"),
                      "board_dt": e["x"]["p"].get("board_dt"), "refile_30d": e["refile_30d"], "gap_prev": e["gap_prev"], "k41": e["k41"],
                      "dup_group": e["dup_group"], "amended_later": e["amended_later"]} for e in events]
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    brief = {k: v for k, v in res.items() if k != "events"}
    print(json.dumps(brief, ensure_ascii=False, indent=1))


def stage_eye(n=6, which=None):
    import random
    res = json.loads(OUT.read_text(encoding="utf-8"))
    rng = random.Random(77)
    groups = {}
    for e in res["events"]:
        groups.setdefault(e["excl"] or "clean", []).append(e)
    for g, lst in groups.items():
        if which and not g.startswith(which):
            continue
        print("=" * 30, g, len(lst))
        for e in rng.sample(lst, min(n, len(lst))):
            files = load_doc(e["rcept_no"]) or {}
            print("--", e["rcept_no"], e["corp"], e["rcept_dt"], e["mkt_then"], "kind", e["kind"], "src", e["source"], "pct", e["pct_ostk"])
            for k in sorted(files):
                for r in kr_dart.html_to_rows(files[k]):
                    c0 = squash(r[0])
                    if re.match(r"^(1|2|5|6|7|11)\.", c0) or c0.startswith(("종류주식", "종료일")):
                        print("   ", [c[:230] for c in r])


if __name__ == "__main__":
    a = sys.argv[1] if len(sys.argv) > 1 else ""
    if a == "fetch":
        stage_fetch(int(sys.argv[2]) if len(sys.argv) > 2 else 480)
    elif a == "build":
        stage_build()
    elif a == "eye":
        stage_eye(int(sys.argv[2]) if len(sys.argv) > 2 else 6, sys.argv[3] if len(sys.argv) > 3 else None)
    else:
        print(__doc__)
