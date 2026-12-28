# -*- coding: utf-8 -*-
"""x_g03_control_change.py — 최대주주 변경 갈래의 추가 집계 (2026-12-28)

제목 색인(atlas_cache.db · 읽기 전용)만 쓴다. DART 호출 0 · 시세 DB 를 열지 않는다 · 수익률을 계산하지 않는다.
  A. 양수도계약 체결 → 최대주주변경 까지 날짜 차 · 체결 뒤 해제·취소로 끝나는 비율(같은 회사 · 날짜만으로 이은 것)
  B. 담보제공계약: 정정이 원공시보다 많은 까닭을 제목·날짜로 보이는 만큼(회사별 정정 수 · 공시 사이 간격 · 사슬 나이)
  C. 같은 회사·같은 날 겹침: 이미 캔 다섯 축(g00) · 이웃 · 색인 전체의 같은 날 몸통 상위
  D. 본체 앞뒤의 희석 공시(유상증자·CB·BW·EB 결정 — 운영 classify 가 잡는 것) · 거래정지·상폐 줄
  E. 본체의 회사별 반복 · 유가 서식(소유주식변동신고서 변경시)과의 짝
  F. 운영 dart_events.EVENT_PATTERNS(글자 그대로 옮긴 사본 — import 하지 않는다: 그 모듈이 .env 로더를 부른다)에 이 갈래 제목이 걸리는지
실행(이 폴더의 위 폴더에서): python -X utf8 atlas/x_g03_control_change.py
"""
import bisect, json, os, re, statistics, sys
from collections import Counter, defaultdict
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import atlas_lib as A  # noqa: E402

G = A.load_rules(os.path.join(HERE, "rules_g03_control_change.json"))
G0 = A.load_rules(os.path.join(HERE, "rules_g00_known.json"))
CL = A.classify(G)
CL0 = A.classify(G0)
OUT = {}


def d(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def gap(a, b):
    return (d(b) - d(a)).days


def orig(rs):
    return [r for r in rs if r["hk"] in ("orig", "attach_add")]


def by_corp(rs):
    m = defaultdict(list)
    for r in rs:
        m[r["cc"]].append(r["dt"])
    for k in m:
        m[k].sort()
    return m


def first_on_or_after(lst, dt, strict=False):
    if not lst:
        return None
    i = bisect.bisect_right(lst, dt) if strict else bisect.bisect_left(lst, dt)
    return lst[i] if i < len(lst) else None


def last_before(lst, dt, strict=True):
    if not lst:
        return None
    i = bisect.bisect_left(lst, dt) if strict else bisect.bisect_right(lst, dt)
    return lst[i - 1] if i > 0 else None


def q(xs):
    xs = sorted(xs)
    if not xs:
        return None
    qs = statistics.quantiles(xs, n=4) if len(xs) >= 4 else [xs[0], statistics.median(xs), xs[-1]]
    return {"n": len(xs), "p25": qs[0], "p50": statistics.median(xs), "p75": qs[2], "max": xs[-1]}


def bucket(xs, edges):
    """edges=[(이름, lo, hi)] 닫힌 구간."""
    c = Counter()
    for x in xs:
        for nm, lo, hi in edges:
            if lo <= x <= hi:
                c[nm] += 1
                break
        else:
            c["그 밖"] += 1
    return {nm: c.get(nm, 0) for nm, _, _ in edges} | ({"그 밖": c["그 밖"]} if c.get("그 밖") else {})


MAXDT = max(r["dt"] for rs in CL.values() for r in rs)
OUT["index_last_date_in_group"] = MAXDT

CHG_O = orig(CL["chg"])                       # 본체 원공시(코넥스 포함) — 잇기용
CHG_C = A.clean_orig(CL["chg"])               # 본체 깨끗한 원공시
chg_by = by_corp(CHG_O)
cancel_by = by_corp(orig(CL["spa_cancel"]) + orig(CL.get("ff_cancel", [])))
cancel_std_by = by_corp(orig(CL["spa_cancel"]))
sign_by = by_corp(orig(CL["spa_sign"]))
EDGES = [("같은 날", 0, 0), ("1~7일", 1, 7), ("8~30일", 8, 30), ("31~60일", 31, 60), ("61~90일", 61, 90),
         ("91~180일", 91, 180), ("181~365일", 181, 365)]


# ───────── A. 계약 체결 → 최대주주변경 / 해제·취소 ─────────
def episodes(sign_rows, W, cancel_map):
    res = Counter()
    g_chg, g_can = [], []
    resign_before = 0
    amend_by = by_corp([r for r in CL["spa_sign"] if r["hk"] == "amend"])
    n_amend_in = []
    for r in sign_rows:
        c, s = r["cc"], r["dt"]
        nc = first_on_or_after(chg_by.get(c), s)
        nx = first_on_or_after(cancel_map.get(c), s, strict=True)
        ns = first_on_or_after(sign_by.get(c), s, strict=True)
        gc = gap(s, nc) if nc else None
        gx = gap(s, nx) if nx else None
        in_c = gc is not None and gc <= W
        in_x = gx is not None and gx <= W
        followable = gap(s, MAXDT) >= W
        if in_c and (not in_x or gc <= gx):
            res["변경이 먼저"] += 1
            g_chg.append(gc)
            end = nc
            if ns and ns < nc:
                resign_before += 1
        elif in_x:
            res["해제·취소가 먼저"] += 1
            g_can.append(gx)
            end = nx
        else:
            res["둘 다 없음(%d일 안)" % W] += 1
            if not followable:
                res["  그중 아직 %d일이 안 지남" % W] += 1
            end = None
        if end:
            am = amend_by.get(c, [])
            n_amend_in.append(bisect.bisect_right(am, end) - bisect.bisect_left(am, s))
    n = len(sign_rows)
    full = [r for r in sign_rows if gap(r["dt"], MAXDT) >= W]
    return {"n_sign": n, "outcome": dict(res),
            "share_chg_first": round(res["변경이 먼저"] / n, 3), "share_cancel_first": round(res["해제·취소가 먼저"] / n, 3),
            "n_sign_followable": len(full),
            "gap_sign_to_chg": {"quart": q(g_chg), "bucket": bucket(g_chg, EDGES)},
            "gap_sign_to_cancel": {"quart": q(g_can), "bucket": bucket(g_can, EDGES)},
            "chg_first_but_another_sign_between": resign_before,
            "amend_rows_between_sign_and_end": {"mean": round(statistics.mean(n_amend_in), 2) if n_amend_in else None,
                                                "share_ge1": round(sum(1 for x in n_amend_in if x >= 1) / len(n_amend_in), 3) if n_amend_in else None}}


SIGN_C = A.clean_orig(CL["spa_sign"])
OUT["A_spa_sign_to_chg"] = {
    "note": "같은 회사의 날짜만으로 이었다. 변경의 까닭(이 계약인지 · 유상증자·담보권 실행 등 다른 것인지)은 제목으로 알 수 없다.",
    "W365_cancel_std+freeform": episodes(SIGN_C, 365, cancel_by),
    "W365_cancel_std_only": episodes(SIGN_C, 365, cancel_std_by),
    "W180_cancel_std+freeform": episodes(SIGN_C, 180, cancel_by),
}
# 따라갈 수 있는(365일이 지난) 체결만
SIGN_F = [r for r in SIGN_C if gap(r["dt"], MAXDT) >= 365]
OUT["A_spa_sign_to_chg"]["W365_followable_only"] = episodes(SIGN_F, 365, cancel_by)
# 연도별 결과(365일 · 따라갈 수 있는 것)
yr = defaultdict(Counter)
for r in SIGN_F:
    c, s = r["cc"], r["dt"]
    nc = first_on_or_after(chg_by.get(c), s)
    nx = first_on_or_after(cancel_by.get(c), s, strict=True)
    gc = gap(s, nc) if nc else 10 ** 6
    gx = gap(s, nx) if nx else 10 ** 6
    k = "chg" if gc <= 365 and gc <= gx else ("cancel" if gx <= 365 else "none")
    yr[s[:4]][k] += 1
OUT["A_spa_sign_to_chg"]["yearly_followable"] = {y: dict(v) for y, v in sorted(yr.items())}

# 거꾸로: 본체 가운데 앞 365일 안에 '체결'류가 있던 비율(코스닥 본체만 — 체결 표준 제목은 코스닥 서식)
lead_sets = {"spa_sign": sign_by, "ctrl_sign": by_corp(orig(CL["ctrl_sign"])), "ff_deal": by_corp(orig(CL.get("ff_deal", []))),
             "pledge_sign": by_corp(orig(CL["pledge_sign"])), "tender_file": by_corp(orig(CL["tender_file"]))}
rev = {}
for mk, rows in (("K", [r for r in CHG_C if r["mkt"] == "K"]), ("Y", [r for r in CHG_C if r["mkt"] == "Y"])):
    one = {"n_chg": len(rows)}
    anyc = 0
    for nm, mp in lead_sets.items():
        k = 0
        for r in rows:
            p = last_before(mp.get(r["cc"]), r["dt"], strict=False)
            if p and gap(p, r["dt"]) <= 365:
                k += 1
        one["앞 365일 안 " + nm] = k
    for r in rows:
        if any((lambda p: p and gap(p, r["dt"]) <= 365)(last_before(mp.get(r["cc"]), r["dt"], strict=False))
               for nm, mp in lead_sets.items() if nm in ("spa_sign", "ctrl_sign", "ff_deal", "tender_file")):
            anyc += 1
    one["앞 365일 안 체결·경영권계약·자유제목 거래·공개매수 중 하나"] = anyc
    rev[mk] = one
OUT["A_reverse_chg_with_prior_contract"] = rev

# 경영권 변경 계약 체결 → 변경
CTRL_C = A.clean_orig(CL["ctrl_sign"])
gs = []
for r in CTRL_C:
    nc = first_on_or_after(chg_by.get(r["cc"]), r["dt"])
    if nc and gap(r["dt"], nc) <= 365:
        gs.append(gap(r["dt"], nc))
sd = {(r["cc"], r["dt"]) for r in SIGN_C}
OUT["A_ctrl_sign"] = {"n": len(CTRL_C), "chg_within_365": len(gs), "gap": {"quart": q(gs), "bucket": bucket(gs, EDGES)},
                      "same_day_as_spa_sign": sum(1 for r in CTRL_C if (r["cc"], r["dt"]) in sd)}

# ───────── B. 담보제공계약 — 정정이 많은 까닭(제목·날짜로 보이는 만큼) ─────────
PL = CL["pledge_sign"]
pl_o, pl_a = orig(PL), [r for r in PL if r["hk"] == "amend"]
per_o, per_a = Counter(r["cc"] for r in pl_o), Counter(r["cc"] for r in pl_a)
corps = set(per_o) | set(per_a)
am_per = sorted((per_a.get(c, 0) for c in corps), reverse=True)
first_o = {c: min(r["dt"] for r in pl_o if r["cc"] == c) for c in per_o}
age = [gap(first_o[r["cc"]], r["dt"]) for r in pl_a if r["cc"] in first_o and r["dt"] >= first_o[r["cc"]]]
alld = by_corp(PL)
gaps = [gap(a, b) for c, lst in alld.items() for a, b in zip(lst, lst[1:])]
GE = [("같은 날", 0, 0), ("1~7일", 1, 7), ("8~35일", 8, 35), ("36~100일", 36, 100), ("101~200일", 101, 200), ("201~400일", 201, 400), ("401일~", 401, 10 ** 6)]
dayc = Counter((r["cc"], r["dt"]) for r in pl_a)
# 정정이 붙은 날의 달 분포(만기 연장이 몰리는 달이 있는지)
OUT["B_pledge"] = {
    "n_orig": len(pl_o), "n_amend": len(pl_a), "corps": len(corps),
    "corps_with_amend_but_no_orig_in_index": sum(1 for c in corps if c not in per_o),
    "amend_rows_of_corps_without_orig": sum(per_a[c] for c in corps if c not in per_o),
    "amend_per_corp": {"0": sum(1 for x in am_per if x == 0), "1~5": sum(1 for x in am_per if 1 <= x <= 5),
                       "6~20": sum(1 for x in am_per if 6 <= x <= 20), "21~50": sum(1 for x in am_per if 21 <= x <= 50),
                       "51~": sum(1 for x in am_per if x > 50), "max": am_per[0], "median": statistics.median(am_per)},
    "top10_corp_share_of_amend": round(sum(am_per[:10]) / len(pl_a), 3),
    "top50_corp_share_of_amend": round(sum(am_per[:50]) / len(pl_a), 3),
    "amend_heads": Counter(r["heads"] for r in pl_a).most_common(5),
    "amend_yearly": dict(sorted(Counter(r["dt"][:4] for r in pl_a).items())),
    "orig_yearly_all": dict(sorted(Counter(r["dt"][:4] for r in pl_o).items())),
    "amend_age_since_first_orig_days": {"quart": q(age), "share_over_365": round(sum(1 for x in age if x > 365) / len(age), 3),
                                        "share_over_730": round(sum(1 for x in age if x > 730) / len(age), 3)},
    "gap_between_consecutive_filings_same_corp": {"quart": q(gaps), "bucket": bucket(gaps, GE)},
    "amend_days_with_2plus_rows": sum(1 for v in dayc.values() if v >= 2), "amend_corp_days": len(dayc),
    "rows_on_days_with_2plus": sum(v for v in dayc.values() if v >= 2),
}
# 담보 체결 원공시가 본체(변경) 뒤 며칠 만에 나오는가 — 인수 직후 담보대출인지
pl_c = A.clean_orig(PL)
after = []
for r in pl_c:
    p = last_before(chg_by.get(r["cc"]), r["dt"], strict=False)
    if p:
        after.append(gap(p, r["dt"]))
aft_b = bucket(after, [("같은 날", 0, 0), ("1~30일", 1, 30), ("31~90일", 31, 90), ("91~365일", 91, 365), ("366일~", 366, 10 ** 6)])
nxt = []
for r in pl_c:
    nc = first_on_or_after(chg_by.get(r["cc"]), r["dt"], strict=True)
    if nc and gap(r["dt"], nc) <= 365:
        nxt.append(gap(r["dt"], nc))
pc_by = by_corp(orig(CL["pledge_cancel"]))
nxc = sum(1 for r in pl_c if (lambda x: x and gap(r["dt"], x) <= 365)(first_on_or_after(pc_by.get(r["cc"]), r["dt"], strict=True)))
OUT["B_pledge"]["clean_orig"] = len(pl_c)
OUT["B_pledge"]["days_since_last_chg_of_same_corp"] = {"no_prior_chg_in_index": len(pl_c) - len(after), "bucket": aft_b}
OUT["B_pledge"]["chg_within_365_after_pledge_sign"] = {"n": len(nxt), "share": round(len(nxt) / len(pl_c), 3), "quart": q(nxt)}
OUT["B_pledge"]["pledge_cancel_within_365_after_pledge_sign"] = {"n": nxc, "share": round(nxc / len(pl_c), 3)}
# 비교: 양수도 체결의 정정
sa = [r for r in CL["spa_sign"] if r["hk"] == "amend"]
sper = sorted(Counter(r["cc"] for r in sa).values(), reverse=True)
OUT["B_spa_sign_amend"] = {"n_amend": len(sa), "corps": len(sper), "top10_share": round(sum(sper[:10]) / len(sa), 3),
                           "median_per_corp": statistics.median(sper), "max": sper[0]}

# ───────── C. 같은 회사·같은 날 겹침 ─────────
def daykeys(rs):
    return {(r["cc"], r["dt"]) for r in rs}


core_days = daykeys(CHG_C)
C = {"n_chg_event_days": len(core_days), "g00": {}, "neighbors": {}}
for st in G0["subtypes"]:
    k = st["key"]
    C["g00"][k] = len(core_days & daykeys(orig(CL0.get(k, []))))
C["g00"]["any_of_five_core"] = len(core_days & set().union(*[daykeys(orig(CL0.get(st["key"], []))) for st in G0["subtypes"] if st["role"] == "core"]))
for k in ("spa_sign", "spa_cancel", "pledge_sign", "pledge_cancel", "ctrl_sign", "own_chg", "shell_chg", "mgr_in", "ceo_chg", "tender_file", "tender_result", "ff_deal"):
    C["neighbors"][k] = len(core_days & daykeys(orig(CL.get(k, []))))
# g00 과 이웃(양수도 체결)의 겹침도
sign_days = daykeys(SIGN_C)
C["spa_sign_days_x_g00"] = {st["key"]: len(sign_days & daykeys(orig(CL0.get(st["key"], [])))) for st in G0["subtypes"]}
# 색인 전체에서 본체와 같은 날 나온 몸통 상위
con = A.con()
bname = {b[0]: (b[1], b[2]) for b in A.bodies()}
co = Counter()
days_with_other = 0
for cc, dt in core_days:
    seen = set()
    for bid, hk in con.execute("SELECT bid, hk FROM t WHERE cc=? AND dt=?", (cc, dt)):
        ty, body = bname[bid]
        if body == "최대주주변경" or hk not in ("orig", "attach_add"):
            continue
        seen.add(ty + ":" + body)
    if seen:
        days_with_other += 1
    co.update(seen)
C["chg_days_with_any_other_orig_filing"] = days_with_other
C["top_same_day_bodies"] = co.most_common(30)
OUT["C_same_day"] = C

# ───────── D. 본체 앞뒤의 희석 공시 · 거래정지·상폐 줄 ─────────
def rows_of(pat, tys):
    p = re.compile(pat)
    bids = [b[0] for b in A.bodies() if b[1] in tys and p.search(b[2])]
    return A.fetch(bids)


dil = {
    "유상증자결정(B)": by_corp(orig(rows_of(r"^유상증자결정$", {"B"}))),
    "CB·BW·EB 발행결정(B)": by_corp(orig(rows_of(r"^(전환사채권?|신주인수권부사채권?|교환사채권?)발행결[정의]$", {"B"}))),
    "회사합병결정(B)": by_corp(orig(rows_of(r"^회사합병결정$", {"B"}))),
    "3자배정 증자 발행결과(I)": by_corp(orig(rows_of(r"^증권발행결과.*제3자배정유상증자", {"I"}))),
}
halt = {
    "주권매매거래정지(모든 사유 · 해제·기간변경 제외)": by_corp(orig(rows_of(r"^주권매매거래정지(\(|$)", {"I"}))),
    "상장폐지·실질심사·관리종목 줄": by_corp(orig(rows_of(r"상장폐지|상장적격성실질심사|관리종목지정", {"I"}))),
    "횡령배임혐의발생·사실확인": by_corp(orig(rows_of(r"^횡령배임(혐의발생|사실확인)", {"I"}))),
    "회생절차개시신청(B)": by_corp(orig(rows_of(r"^회생절차개시신청", {"B"}))),
}


def near(rows, mp, lo, hi):
    k = 0
    for r in rows:
        lst = mp.get(r["cc"])
        if not lst:
            continue
        t = d(r["dt"])
        i = bisect.bisect_left(lst, "%04d%02d%02d" % ((t.fromordinal(t.toordinal() + lo)).timetuple()[:3]))
        if i < len(lst) and (d(lst[i]) - t).days <= hi:
            k += 1
    return k


D = {"n_chg_clean": len(CHG_C)}
for nm, mp in dil.items():
    D[nm] = {"앞 60일~당일": near(CHG_C, mp, -60, 0), "앞 180일~당일": near(CHG_C, mp, -180, 0), "당일~뒤 60일": near(CHG_C, mp, 0, 60)}
anyd = 0
for r in CHG_C:
    if any(near([r], mp, -60, 60) for nm, mp in dil.items() if nm.startswith(("유상", "CB"))):
        anyd += 1
D["유상증자·CB·BW·EB 결정이 ±60일 안(운영 희석 제외 창과 겹칠 수 있는 본체)"] = anyd
for nm, mp in halt.items():
    D[nm] = {"앞 30일~당일": near(CHG_C, mp, -30, 0), "당일~뒤 30일": near(CHG_C, mp, 0, 30), "당일~뒤 365일": near(CHG_C, mp, 0, 365)}
D["by_market"] = {}
for mk in ("K", "Y"):
    rows = [r for r in CHG_C if r["mkt"] == mk]
    D["by_market"][mk] = {"n": len(rows),
                          "유상증자결정 앞 180일~당일": near(rows, dil["유상증자결정(B)"], -180, 0),
                          "거래정지 당일~뒤 30일": near(rows, halt["주권매매거래정지(모든 사유 · 해제·기간변경 제외)"], 0, 30),
                          "상폐·실질심사·관리 줄 당일~뒤 365일": near(rows, halt["상장폐지·실질심사·관리종목 줄"], 0, 365),
                          "지금 상폐(E)": sum(1 for r in rows if r["cls"] == "E")}
OUT["D_dilution_and_halt_near_chg"] = D

# ───────── E. 본체의 반복 · 유가 서식 짝 ─────────
pc = Counter(r["cc"] for r in CHG_C)
rep = [gap(a, b) for c, lst in by_corp(CHG_C).items() for a, b in zip(lst, lst[1:])]
own_days = daykeys(orig(CL["own_chg"]))
chg_y = [r for r in CHG_C if r["mkt"] == "Y"]
own_by = by_corp(orig(CL["own_chg"]))
OUT["E_repeat_and_kospi_pair"] = {
    "chg_per_corp": {"1": sum(1 for v in pc.values() if v == 1), "2": sum(1 for v in pc.values() if v == 2),
                     "3~4": sum(1 for v in pc.values() if 3 <= v <= 4), "5~": sum(1 for v in pc.values() if v >= 5), "max": max(pc.values())},
    "gap_to_previous_chg_same_corp": {"quart": q(rep), "bucket": bucket(rep, [("같은 날", 0, 0), ("1~30일", 1, 30), ("31~180일", 31, 180), ("181~365일", 181, 365), ("366일~", 366, 10 ** 6)])},
    "first_chg_only_per_365d_window": sum(1 for c, lst in by_corp(CHG_C).items() for i, x in enumerate(lst) if i == 0 or gap(lst[i - 1], x) > 365),
    "kospi_chg": len(chg_y), "kospi_chg_same_day_own_chg": sum(1 for r in chg_y if (r["cc"], r["dt"]) in own_days),
    "kospi_chg_own_chg_within_pm7d": near(chg_y, own_by, -7, 7),
    "own_chg_orig": len(orig(CL["own_chg"])), "own_chg_same_day_as_chg": len(own_days & daykeys(CHG_O)),
    "amend_lag_note": "정정은 원공시와 접수번호로 이어지지 않는다(색인에 원공시 번호 칸이 없다) — 회사·날짜로만 어림.",
}
# 본체 정정: 같은 회사 직전 본체 원공시와의 간격
am = [r for r in CL["chg"] if r["hk"] == "amend"]
lag = []
for r in am:
    p = last_before(chg_by.get(r["cc"]), r["dt"], strict=False)
    if p:
        lag.append(gap(p, r["dt"]))
OUT["E_repeat_and_kospi_pair"]["chg_amend"] = {"n": len(am), "no_prior_orig": len(am) - len(lag),
                                              "lag_from_last_orig": {"quart": q(lag), "bucket": bucket(lag, [("같은 날", 0, 0), ("1~7일", 1, 7), ("8~30일", 8, 30), ("31~180일", 31, 180), ("181일~", 181, 10 ** 6)])}}

# ───────── F. 운영 classify 사본에 걸리는가 ─────────
EVENT_PATTERNS = [("유무상증자", "paid_bonus_mix"), ("유상증자", "paid_in"), ("무상증자", "bonus"), ("전환사채", "cb"), ("신주인수권부사채", "bw"),
                  ("교환사채", "eb"), ("감자", "reduction"), ("주식소각", "retire"), (r"자기주식.{0,6}취득", "buyback"), (r"자기주식.{0,6}처분", "buyback_sell"),
                  (r"주식\s*분할", "split"), (r"주식\s*병합", "merge")]
F = {}
for k, rs in CL.items():
    hit = Counter()
    for r in rs:
        for pat, typ in EVENT_PATTERNS:
            if re.search(pat, r["nm"] or ""):
                hit[typ] += 1
                break
    if hit:
        F[k] = dict(hit)
OUT["F_ops_classify_hits"] = {"hits_by_subtype": F, "note": "운영 수집기는 주요사항보고(B)만 받는다 — 이 갈래의 표준 제목은 전부 거래소공시(I)·지분공시(D)라 종류부터 다르다.",
                              "group_rows_by_ty": dict(Counter(r["ty"] for rs in CL.values() for r in rs))}

# ───────── G. 본체의 '까닭' 어림(같은 회사 앞뒤 제목만으로 · 위에서부터 먼저 걸린 것) · 계약 체결의 진입 가능성 ─────────
spac = by_corp(rows_of(r"기업인수목적회사", {"I", "B"}))
issue = by_corp(orig(rows_of(r"^증권발행결과|^유상증자또는주식관련사채등의발행결과", {"I"})))
deal = by_corp(orig(CL["spa_sign"]) + orig(CL["ctrl_sign"]) + orig(CL.get("ff_deal", [])))
tres = by_corp(orig(CL["tender_result"]))
merge = dil["회사합병결정(B)"]
cause, cause_y = Counter(), defaultdict(Counter)
for r in CHG_C:
    one = [r]
    if near(one, spac, -30, 30):
        k = "1 스팩 합병 줄이 ±30일 안"
    elif near(one, issue, -3, 3):
        k = "2 증자·사채 발행결과가 ±3일 안"
    elif (lambda p: p and gap(p, r["dt"]) <= 365)(last_before(deal.get(r["cc"]), r["dt"], strict=False)):
        k = "3 앞 365일 안에 양수도·경영권 계약 체결"
    elif near(one, tres, -7, 7):
        k = "4 공개매수 결과가 ±7일 안"
    elif near(one, merge, -180, 0):
        k = "5 앞 180일 안에 회사합병결정"
    elif near(one, dil["유상증자결정(B)"], -180, 0):
        k = "6 앞 180일 안에 유상증자결정(발행결과 줄 없음)"
    else:
        k = "7 실마리 없음(상속·증여·장내매매·담보권 실행 등은 제목에 안 보임)"
    cause[k] += 1
    cause_y[k][r["dt"][:4]] += 1
OUT["G_chg_cause_proxy"] = {"n": len(CHG_C), "count": dict(sorted(cause.items())),
                            "by_market": {mk: dict(sorted(Counter(
                                ("1" if near([r], spac, -30, 30) else "2" if near([r], issue, -3, 3) else
                                 "3" if (lambda p: p and gap(p, r["dt"]) <= 365)(last_before(deal.get(r["cc"]), r["dt"], strict=False)) else "4~7")
                                for r in CHG_C if r["mkt"] == mk).items())) for mk in ("K", "Y")},
                            "yearly": {k: {y: v.get(y, 0) for y in A.YEARS} for k, v in sorted(cause_y.items())}}
hl = halt["주권매매거래정지(모든 사유 · 해제·기간변경 제외)"]
dl = halt["상장폐지·실질심사·관리종목 줄"]
G_ent = {}
for nm, rows in (("chg(본체)", CHG_C), ("spa_sign(양수도 체결)", SIGN_C), ("ctrl_sign", CTRL_C), ("pledge_sign", pl_c)):
    n = len(rows)
    G_ent[nm] = {"n": n,
                 "거래정지 줄 당일~뒤 5일": near(rows, hl, 0, 5), "거래정지 줄 앞 30일~앞 1일": near(rows, hl, -30, -1),
                 "거래정지 줄 당일~뒤 30일": near(rows, hl, 0, 30),
                 "상폐·실질심사·관리 줄 앞 365일~당일": near(rows, dl, -365, 0), "상폐·실질심사·관리 줄 당일~뒤 365일": near(rows, dl, 0, 365),
                 "유상증자·CB·BW·EB 결정 ±60일": sum(1 for r in rows if near([r], dil["유상증자결정(B)"], -60, 60) or near([r], dil["CB·BW·EB 발행결정(B)"], -60, 60)),
                 "유상증자·CB·BW·EB 결정 같은 날": sum(1 for r in rows if near([r], dil["유상증자결정(B)"], 0, 0) or near([r], dil["CB·BW·EB 발행결정(B)"], 0, 0)),
                 "임시주총 소집결의 ±30일": near(rows, by_corp(orig(rows_of(r"^주주총회소집결의", {"I"}))), -30, 30),
                 "지금 상폐(E)": sum(1 for r in rows if r["cls"] == "E")}
OUT["G_entry_feasibility"] = G_ent
# 체결의 연도별 · 회사별 반복
sc = Counter(r["cc"] for r in SIGN_C)
OUT["G_spa_sign_repeat"] = {"per_corp": {"1": sum(1 for v in sc.values() if v == 1), "2": sum(1 for v in sc.values() if v == 2), "3~": sum(1 for v in sc.values() if v >= 3), "max": max(sc.values())}}

with open(os.path.join(HERE, "out_x_g03_control_change.json"), "w", encoding="utf-8") as f:
    json.dump(OUT, f, ensure_ascii=False, indent=1)
print(json.dumps({k: OUT[k] for k in OUT if k.startswith("G_")} if "--g" in sys.argv else OUT, ensure_ascii=False, indent=1))
