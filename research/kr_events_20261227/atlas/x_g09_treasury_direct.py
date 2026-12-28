# -*- coding: utf-8 -*-
"""x_g09_treasury_direct.py — 자기주식 처분/직접 취득 추가 집계 (2026-12-28)

색인 사본(atlas_cache.db · mode=ro)만 읽는다. DART 호출 0 · 시세 DB 안 엶 · 수익률 계산 없음.
실행(작업 폴더에서): python -X utf8 atlas/x_g09_treasury_direct.py
결과: atlas/out_x_g09_treasury_direct.json
"""
import bisect, json, os, re, sys
from collections import Counter, defaultdict
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import atlas_lib as A  # noqa: E402

G = A.load_rules(os.path.join(HERE, "rules_g09_treasury_direct.json"))
K = A.load_rules(os.path.join(HERE, "rules_g00_known.json"))
cl = A.classify(G)
kn = A.classify(K)
OUT = {}

K41_LO, K41_HI = "20230626", "20261110"   # K41 창(EVENT_AFTER_20261110 §0 · 시세 시작~11/10)


def d8(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def win(dt):
    return "before" if dt < K41_LO else ("k41" if dt <= K41_HI else "after")


def orig(rs):
    return [r for r in rs if r["hk"] in ("orig", "attach_add")]


# ---------- 1. 창별 건수(K41 창 / 그 앞 / 그 뒤) ----------
sec = {}
for key in ("dp_decide", "aq_decide"):
    rs = cl[key]
    o = orig(rs)
    clean = A.clean_orig(rs)
    yk = [r for r in clean if r["mkt"] in ("Y", "K")]
    k41def = [r for r in rs if r["hk"] == "orig" and r["mkt"] in ("Y", "K")]   # K41 식: 제목이 '[' 로 시작하지 않음 + 유·코
    d = {
        "n_orig": len(o), "n_clean": len(clean), "n_clean_YK": len(yk), "n_unknown_mkt_in_clean": sum(1 for r in clean if r["mkt"] == "?"),
        "unknown_mkt_cls": dict(Counter(r["cls"] for r in clean if r["mkt"] == "?")),
        "clean_by_window": dict(Counter(win(r["dt"]) for r in clean)),
        "cleanYK_by_window": dict(Counter(win(r["dt"]) for r in yk)),
        "cleanYK_event_days_by_window": dict(Counter(win(dt) for (_, dt) in {(r["cc"], r["dt"]) for r in yk})),
        "k41def_by_window": dict(Counter(win(r["dt"]) for r in k41def)),
        "cleanYK_corps_by_window": {w: len({r["cc"] for r in yk if win(r["dt"]) == w}) for w in ("before", "k41", "after")},
        "cleanYK_yearly_Y": {y: sum(1 for r in yk if r["dt"][:4] == y and r["mkt"] == "Y") for y in A.YEARS},
        "cleanYK_yearly_K": {y: sum(1 for r in yk if r["dt"][:4] == y and r["mkt"] == "K") for y in A.YEARS},
        "cleanYK_before_yearly": {y: sum(1 for r in yk if r["dt"][:4] == y and win(r["dt"]) == "before") for y in A.YEARS[:8]},
        "rno_date_ne_rcept_dt_in_clean": sum(1 for r in clean if r["rno"][:8] != r["dt"]),
        "corps_all_rows": len({r["cc"] for r in rs}),          # 구조화 API 호출 수(회사당 1회)
        "corps_orig": len({r["cc"] for r in o}),
        "monthly_clean": {"%02d" % m: sum(1 for r in clean if int(r["dt"][4:6]) == m) for m in range(1, 13)},
        "ym_top8_clean": Counter(r["dt"][:6] for r in clean).most_common(8),
        "heads_all": dict(Counter(r["heads"] or "(없음)" for r in rs)),
        "rm_jeong_in_orig": sum(1 for r in o if "정" in (r["rm"] or "")),
    }
    # 같은 회사·같은 날 원공시가 둘 이상
    per = Counter((r["cc"], r["dt"]) for r in clean)
    d["same_day_groups_ge2"] = sum(1 for v in per.values() if v >= 2)
    d["same_day_extra_rows"] = sum(v - 1 for v in per.values() if v >= 2)
    # 회사별 반복
    pc = Counter(r["cc"] for r in yk)
    d["corp_repeat"] = {"1": sum(1 for v in pc.values() if v == 1), "2-4": sum(1 for v in pc.values() if 2 <= v <= 4),
                        "5-9": sum(1 for v in pc.values() if 5 <= v <= 9), "10+": sum(1 for v in pc.values() if v >= 10)}
    d["events_from_corps_ge5"] = sum(v for v in pc.values() if v >= 5)
    d["top5_corps"] = [(next(r["name"] for r in yk if r["cc"] == c), n) for c, n in pc.most_common(5)]
    # 앞 사건(같은 회사·같은 종류)과의 간격
    bycc = defaultdict(list)
    for r in yk:
        bycc[r["cc"]].append(r["dt"])
    gaps = []
    for c, ds in bycc.items():
        ds = sorted(set(ds))
        gaps += [(d8(b) - d8(a)).days for a, b in zip(ds, ds[1:])]
    d["gap_prev_same_type_days"] = {"n": len(gaps), "le30": sum(1 for g in gaps if g <= 30), "le90": sum(1 for g in gaps if g <= 90),
                                    "le370": sum(1 for g in gaps if g <= 370)}
    # 정정 사슬: 원공시 뒤, 같은 회사 다음 원공시 전(또는 400일 안)에 정정·첨부·기타 머리표가 붙은 원공시
    seq = defaultdict(list)
    for r in rs:
        seq[r["cc"]].append(r)
    n_chain_next, n_chain_400 = 0, 0
    chain_year = Counter()
    for c, lst in seq.items():
        lst.sort(key=lambda r: (r["dt"], r["rno"]))
        os_ = [r for r in lst if r["hk"] in ("orig", "attach_add")]
        am = [r for r in lst if r["hk"] not in ("orig", "attach_add")]
        amd = sorted(x["dt"] for x in am)
        for i, r in enumerate(os_):
            nxt = os_[i + 1]["dt"] if i + 1 < len(os_) else "99999999"
            j = bisect.bisect_left(amd, r["dt"])
            if j < len(amd):
                if (d8(amd[j]) - d8(r["dt"])).days <= 400:
                    n_chain_400 += 1
                if amd[j] <= nxt:   # 다음 원공시 날까지(같은 날 포함)
                    n_chain_next += 1
                    chain_year[r["dt"][:4]] += 1
    d["orig_with_later_amend_400d"] = n_chain_400
    d["orig_with_later_amend_before_next_orig"] = n_chain_next
    d["chain_before_next_by_year"] = {y: chain_year.get(y, 0) for y in A.YEARS}
    sec[key] = d
OUT["windows_and_structure"] = sec

# ---------- 2. 같은 회사·같은 날 동시 발생 ----------
con = A.con()
BODY = {b[0]: (b[1], b[2]) for b in A.bodies()}


def day_index(rs):
    ix = defaultdict(set)
    for r in rs:
        ix[r["cc"]].add(r["dt"])
    return ix


def near(ix, cc, dt, lo, hi):
    """ix[cc] 에 dt+lo..dt+hi(달력일) 안의 날이 있는가."""
    ds = ix.get(cc)
    if not ds:
        return False
    if lo == 0 and hi == 0:
        return dt in ds
    t = d8(dt)
    return any(lo <= (d8(x) - t).days <= hi for x in ds)


def body_rows(ty, pat):
    bids = [b[0] for b in A.bodies() if b[1] in ty and re.search(pat, b[2])]
    return A.clean_orig(A.fetch(bids))


others = {
    "trust_new(B·파일럿 축)": A.clean_orig(kn.get("trust_new", [])),
    "trust_end(B)": A.clean_orig(kn.get("trust_end", [])),
    "retire 주식소각결정(I·파일럿 축)": A.clean_orig(kn.get("retire", [])),
    "supply_new 공급계약 체결(I)": A.clean_orig(kn.get("supply_new", [])),
    "cb_issue CB 발행(B)": A.clean_orig(kn.get("cb_issue", [])),
    "capex 시설투자(I)": A.clean_orig(kn.get("capex", [])),
    "EB 교환사채권발행결정(B)": body_rows(["B"], r"^교환사채권발행결[정의]"),
    "주식매수선택권행사(I)": body_rows(["I"], r"^주식매수선택권행사"),
    "유상증자결정(B)": body_rows(["B"], r"^유상증자결[정의]$"),
    "타법인주식취득결정(B·I)": body_rows(["B", "I"], r"^타법인주식및출자증권취득결정"),
    "타법인주식처분결정(B·I)": body_rows(["B", "I"], r"^타법인주식및출자증권처분결정"),
    "회사합병결정(B)": body_rows(["B"], r"^회사합병결정"),
    "현금현물배당결정(I)": body_rows(["I"], r"^현금현물배당결정|^현금배당결정"),
    "영업(잠정)실적(I)": body_rows(["I"], r"^(연결재무제표기준)?영업\(?잠정\)?실적"),
    "무상증자결정(B)": body_rows(["B"], r"^무상증자결[정의]$"),
    "dp_decide(자기)": A.clean_orig(cl["dp_decide"]),
    "aq_decide(자기)": A.clean_orig(cl["aq_decide"]),
}
oix = {k: day_index(v) for k, v in others.items()}
co = {}
for key in ("dp_decide", "aq_decide"):
    clean = A.clean_orig(cl[key])
    ev = sorted({(r["cc"], r["dt"]) for r in clean})
    d = {"event_days": len(ev)}
    for name, ix in oix.items():
        if name.startswith(key):
            continue
        d[name] = {"same_day": sum(1 for c, t in ev if near(ix, c, t, 0, 0)),
                   "pm7d": sum(1 for c, t in ev if near(ix, c, t, -7, 7)),
                   "prev30d": sum(1 for c, t in ev if near(ix, c, t, -30, -1)),
                   "next30d": sum(1 for c, t in ev if near(ix, c, t, 1, 30))}
    # 이미 캔 다섯 축 중 하나라도 같은 날
    five = [k for k in oix if any(s in k for s in ("trust_new", "retire", "supply_new", "cb_issue", "capex"))]
    d["any_of_known5_same_day"] = sum(1 for c, t in ev if any(near(oix[k], c, t, 0, 0) for k in five))
    # 창별 같은 날: 소각·신탁 체결·EB
    for nm in ("retire 주식소각결정(I·파일럿 축)", "trust_new(B·파일럿 축)", "EB 교환사채권발행결정(B)"):
        d[nm]["same_day_by_window"] = dict(Counter(win(t) for c, t in ev if near(oix[nm], c, t, 0, 0)))
        d[nm]["same_day_by_year"] = {y: sum(1 for c, t in ev if t[:4] == y and near(oix[nm], c, t, 0, 0)) for y in A.YEARS}
    # 같은 날 같이 나온 다른 제목 몸통 상위(원공시 · 전 종류) — 무엇이 붙어 나오는지 전수
    evset = set(ev)
    cnt = Counter()
    ccs = sorted({c for c, _ in ev})
    for i in range(0, len(ccs), 500):
        part = ccs[i:i + 500]
        q = "SELECT cc, dt, bid, hk FROM t WHERE cc IN (%s)" % ",".join("?" * len(part))
        seen = set()
        for cc, dt, bid, hk in con.execute(q, part):
            if hk in ("orig", "attach_add") and (cc, dt) in evset and (cc, dt, bid) not in seen:
                seen.add((cc, dt, bid))
                cnt[bid] += 1
    d["same_day_top_bodies"] = [("%s:%s" % BODY[b], n) for b, n in cnt.most_common(22)]
    co[key] = d
OUT["cooccurrence"] = co

# ---------- 3. 운영 dart_events.classify() 가 이 제목을 잡는가(규칙을 글자 그대로 옮겨 적용 — 운영 모듈은 import 하지 않는다) ----------
EVENT_PATTERNS = [("유무상증자", "paid_bonus_mix"), ("유상증자", "paid_in"), ("무상증자", "bonus"), ("전환사채", "cb"), ("신주인수권부사채", "bw"),
                  ("교환사채", "eb"), ("감자", "reduction"), ("주식소각", "retire"), ("자기주식.{0,6}취득", "buyback"),
                  ("자기주식.{0,6}처분", "buyback_sell"), (r"주식\s*분할", "split"), (r"주식\s*병합", "merge")]


def op_classify(nm):
    for pat, typ in EVENT_PATTERNS:
        if re.search(pat, nm or ""):
            return typ
    return None


opc = {}
for key in ("dp_decide", "aq_decide", "dp_trust"):
    opc[key] = dict(Counter(str(op_classify(r["nm"])) for r in cl.get(key, []) if r["ty"] == "B"))
OUT["op_classify_on_B_rows"] = opc
# 운영 표가 buyback_sell 로 잡는 B 제목 가운데 내 core 가 아닌 것
bs_other = Counter()
for bid, ty, body, n, corps, y0, y1 in A.bodies():
    if ty == "B" and re.search("자기주식.{0,6}처분", body) and body != "자기주식처분결정":
        bs_other[body] += n
OUT["op_buyback_sell_other_B_bodies"] = dict(bs_other)

# ---------- 4. 자회사 줄(I) — 연도별 · 자회사 줄이 아닌 I 행 ----------
subs = {}
for key in ("sub_dp", "sub_aq", "sub_trust_new", "sub_trust_end", "sub_trust_ext"):
    rs = cl.get(key, [])
    o = orig(rs)
    subs[key] = {"rows": len(rs), "orig": len(o), "orig_sub1": sum(1 for r in o if r["sub"]), "orig_sub0": sum(1 for r in o if not r["sub"]),
                 "yearly_orig": {y: sum(1 for r in o if r["dt"][:4] == y) for y in A.YEARS},
                 "parents": len({r["cc"] for r in o}),
                 "sub0_examples": [(r["dt"], r["name"], r["nm"].strip(), r["rm"]) for r in o if not r["sub"]][:8]}
OUT["subsidiary_lines_I"] = subs

# ---------- 5. 철회·취소가 본체 뒤 며칠 만에 나왔나 ----------
wd = []
dpix = defaultdict(list)
for r in orig(cl["dp_decide"]):
    dpix[r["cc"]].append(r["dt"])
for r in orig(cl.get("dp_withdraw", [])):
    prev = sorted(x for x in dpix.get(r["cc"], []) if x <= r["dt"])
    wd.append((r["dt"], r["name"], r["nm"].strip(), (d8(r["dt"]) - d8(prev[-1])).days if prev else None))
OUT["dp_withdraw_gap_from_last_dp"] = wd

# ---------- 6. 거래소 '취득 한도 확대' 안내 날짜(체제 표시용) ----------
OUT["mkt_notice_dates"] = sorted((r["dt"], r["mkt"], r["heads"], r["nm"].strip()) for r in cl.get("mkt_notice", []))

# ---------- 7. 이미 받아 둔 구조화 API 응답(raw/ · 12/27 실측·검증 표본)에서 '목적·방법' 칸 — 원문이 있어야 아는 것의 실례 ----------
#   새 호출 없음: 로컬 파일만 읽는다. 표본은 회사 35곳(정정·연장 많은 순 10 + 옛 회사 25)이라 전체 비율이 아니다.
import glob

RAW = [os.path.join(os.path.dirname(HERE), "raw", d) for d in ("probe_buyback_struct", "verify_buyback_struct")]
PP = [("임직원 보상(상여·성과급·포상·격려·RSU·스톡그랜트·우리사주·복지기금)", r"상여|성과급|포상|격려|인센티브|보상|RSU|스톡그랜트|우리사주|복지기금|임직원|근속|출연"),
      ("주식매수선택권 행사 교부", r"주식매수선택권|스톡옵션"),
      ("교환사채 발행(교환 대상)", r"교환사채"),
      ("자금 마련(운영자금·재무구조·유동성·투자재원)", r"운영자금|재무구조|유동성|투자재원|자금|차입금|현금"),
      ("제휴·인수 대가·주식 교환", r"제휴|인수|교환|합병|취득대금|지분|투자유치|전략적"),
      ("유통 주식 늘리기·거래 활성화", r"유통|유동주식|거래활성화|주식분산")]


def pp_kind(s):
    s = A.squash(s or "")
    for name, pat in PP:
        if re.search(pat, s):
            return name
    return "그 밖·못 가림"


def num(s):
    s = (s or "").replace(",", "").strip()
    return float(s) if re.fullmatch(r"-?\d+(\.\d+)?", s) else 0.0


st = {"dp": {"files": 0, "status013": 0, "rows": 0, "purpose": Counter(), "method_main": Counter(), "purpose_examples": []},
      "aq": {"files": 0, "status013": 0, "rows": 0, "purpose": Counter(), "method": Counter(), "purpose_examples": []}}
for folder in RAW:
    for p in sorted(glob.glob(os.path.join(folder, "tsstkDpDecsn_*.json")) + glob.glob(os.path.join(folder, "tsstkAqDecsn_*.json"))):
        kind = "dp" if "tsstkDpDecsn_" in os.path.basename(p) else "aq"
        with open(p, encoding="utf-8") as f:
            js = json.load(f)
        st[kind]["files"] += 1
        if js.get("status") != "000":
            st[kind]["status013"] += 1
            continue
        for row in js.get("list", []):
            st[kind]["rows"] += 1
            if kind == "dp":
                st[kind]["purpose"][pp_kind(row.get("dp_pp"))] += 1
                m = {"시장": num(row.get("dp_m_mkt")), "시간외": num(row.get("dp_m_ovtm")), "장외": num(row.get("dp_m_otc")), "기타": num(row.get("dp_m_etc"))}
                st[kind]["method_main"][max(m, key=m.get) if any(m.values()) else "(수량 칸 없음)"] += 1
                if len(st[kind]["purpose_examples"]) < 12 and st[kind]["rows"] % 9 == 1:
                    st[kind]["purpose_examples"].append(A.squash(row.get("dp_pp"))[:40])
            else:
                s = A.squash(row.get("aq_pp"))
                st[kind]["purpose"]["소각" if "소각" in s else ("주가 안정·주주가치" if re.search("주가|주주", s) else ("임직원 보상" if re.search("임직원|상여|성과|보상|RSU", s) else "그 밖"))] += 1
                st[kind]["method"][A.squash(row.get("aq_mth"))[:14]] += 1
                if len(st[kind]["purpose_examples"]) < 10 and st[kind]["rows"] % 6 == 1:
                    st[kind]["purpose_examples"].append(s[:40])
for k in st:
    for c in ("purpose", "method_main", "method"):
        if c in st[k]:
            st[k][c] = st[k][c].most_common()
OUT["local_raw_api_purpose_sample"] = st

with open(os.path.join(HERE, "out_x_g09_treasury_direct.json"), "w", encoding="utf-8") as f:
    json.dump(OUT, f, ensure_ascii=False, indent=1)
print(json.dumps(OUT, ensure_ascii=False, indent=1))
