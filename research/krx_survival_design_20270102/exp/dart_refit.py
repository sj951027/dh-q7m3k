# -*- coding: utf-8 -*-
"""B. DART 분모를 고친 BPS/EPS 대 저장된 KRX 값(2026-11-03). 기준은 SPEC.md §B.
  python dart_refit.py collect   DART 호출(상한 5,000 · 받은 것은 다시 안 부른다)
  python dart_refit.py eval      대조(네트워크 차단) → out/dart.json
  python dart_refit.py diag      EPS 가 틀린 종목의 재무제표 주당이익을 더 받는다(합격 계산과 무관)"""
import csv
import json
import re
import sys

import numpy as np
import pandas as pd

import common as C
import dart_client as D

DAY = C.LAST
LN = np.log


def corp_map():
    with open(C.MAIN / "dart_cache/corp_code.csv", encoding="utf-8-sig") as f:
        return {r["stock_code"].strip().zfill(6): r["corp_code"].zfill(8) for r in csv.DictReader(f) if r["stock_code"].strip()}


def num(s):
    """'1,234' · '(1,234)' · '△1,234' · '-' → float/None"""
    s = re.sub(r"[\s,원주]", "", str(s or ""))
    neg = s.startswith(("-", "△", "▲", "(", "−"))
    s = s.strip("-△▲()−")
    try:
        return (-1 if neg else 1) * float(s)
    except ValueError:
        return None


# ------------------------------------------------------------ 저장된 재무제표(1차) + 새로 받은 것
def pick(items, sj, *ids, col="thstrm_amount"):
    for a in ids:
        for x in items:
            if x.get("account_id") == a and x.get("sj_div") in sj:
                v = num(x.get(col))
                if v is not None:
                    return v
    return None


EQ = ("ifrs-full_EquityAttributableToOwnersOfParent", "ifrs-full_Equity")
NI = ("ifrs-full_ProfitLossAttributableToOwnersOfParent", "ifrs-full_ProfitLoss")


def fin(items, fs, rc):
    return {"fs": fs, "rcept": str(rc)[:8], "equity": pick(items, ("BS",), *EQ), "total": pick(items, ("BS",), EQ[1]), "prev_equity": pick(items, ("BS",), *EQ, col="frmtrm_amount"),
            "ni": pick(items, ("IS", "CIS"), *NI), "ni_total": pick(items, ("IS", "CIS"), NI[1]), "prev_ni": pick(items, ("IS", "CIS"), *NI, col="frmtrm_amount")}


def stored_fin():
    c = C.connect(C.DARTDB)
    best = {}
    for t, fs, rc, it in c.execute("SELECT stock_code,fs,rcept_no,items FROM reports WHERE year=2025 AND reprt='Y' AND api='ALL' AND status='000'"):
        if str(rc)[:8] <= C.LAST and not (t in best and best[t]["fs"] == "CFS"):
            best[t] = fin(json.loads(it or "[]"), fs, rc)
    c.close()
    return best


def api_fin(corp, year, call):
    """재무제표 API(연결 → 별도). call=False 면 저장된 응답만 본다."""
    for fs in ("CFS", "OFS"):
        r = look("fnlttSinglAcntAll", corp, year, fs, call)
        if r and r["status"] == "000" and r["list"]:
            rc = r["list"][0].get("rcept_no", "")
            if rc[:8] <= C.LAST:
                return {**fin(r["list"], fs, rc), "eps_fs": eps_stmt(r["list"]), "eps_all": eps_total(r["list"])}
    return None


def eps_stmt(items):
    """재무제표의 기본주당이익 — 표준코드, 없으면 이름."""
    v = pick(items, ("IS", "CIS"), "ifrs-full_BasicEarningsLossPerShare")
    if v is None:
        for x in items:
            n = (x.get("account_nm") or "").replace(" ", "")
            if x.get("sj_div") in ("IS", "CIS") and "주당" in n and "희석" not in n and "우선" not in n and num(x.get("thstrm_amount")) is not None:
                return num(x["thstrm_amount"])
    return v


def eps_total(items):
    """(잠근 뒤 더한 참고) 재무제표의 전체 기본주당이익 — 표준코드가 없으면 계속영업 + 중단영업. 둘 다 없으면 eps_stmt."""
    v = pick(items, ("IS", "CIS"), "ifrs-full_BasicEarningsLossPerShare")
    if v is not None:
        return v
    a, b = (pick(items, ("IS", "CIS"), f"ifrs-full_BasicEarningsLossPerShareFrom{k}Operations") for k in ("Continuing", "Discontinued"))
    return a + b if a is not None and b is not None else eps_stmt(items)


def look(api, corp, year, fs=None, call=False):
    f = D.RAW / api / f"{corp}_{year}{'_' + fs if fs else ''}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    return D.get(api, corp, year, fs) if call else None


# ------------------------------------------------------------ DART 표 읽기
def shares(r):
    """주식의 총수 현황 → 발행·자기주식(합계/보통주). 접수일이 11/03 뒤면 없음."""
    if not r or r["status"] != "000" or not r["list"] or r["list"][0]["rcept_no"][:8] > C.LAST:
        return None
    L = [x for x in r["list"] if (x.get("se") or "").replace(" ", "") != "비고"]
    tot = [x for x in L if "합계" in (x.get("se") or "").replace(" ", "")]
    kinds = [x for x in L if x not in tot]
    s = lambda X, k: sum(num(x.get(k)) or 0 for x in X)
    com = [x for x in kinds if re.search("보통|의결권(이)?있는", (x.get("se") or "").replace(" ", ""))][:1]
    iss, tr = (s(tot[:1], "istc_totqy"), s(tot[:1], "tesstk_co")) if s(tot[:1], "istc_totqy") > 0 else (s(kinds, "istc_totqy"), s(kinds, "tesstk_co"))
    return {"issued": iss or None, "treasury": tr, "issued_c": s(com, "istc_totqy") or None, "treasury_c": s(com, "tesstk_co"), "stlm": (L[0].get("stlm_dt") or "").replace("-", ""), "rc_sh": r["list"][0]["rcept_no"][:8]}


def alot(r, col="thstrm"):
    """배당에 관한 사항의 주당순이익: (연결) → (별도) → 머리말 없는 것. 반환 (값, 어느 줄)."""
    if not r or r["status"] != "000" or not r["list"] or r["list"][0]["rcept_no"][:8] > C.LAST:
        return None, None
    for tag in ("(연결)주당순이익", "(별도)주당순이익", "주당순이익"):
        for pref in (False, True):
            for x in r["list"]:
                se = (x.get("se") or "").replace(" ", "")
                if tag in se and ("우선" in (x.get("stock_knd") or "")) == pref and num(x.get(col)) is not None:
                    return num(x[col]), tag
    return None, None


# ------------------------------------------------------------ 모으기
def targets():
    v = C.valuation(DAY, DAY)
    m = corp_map()
    v["corp"] = v.ticker.map(m)
    return v[((v.bps > 0) | (v.eps > 0)) & v.corp.notna()].copy()


def eps_targets(v, F):
    ni = v.ticker.map(lambda t: (F.get(t) or {}).get("ni") or 0)
    return v[(v.eps > 0) | (ni > 0)]


def collect():
    v, F = targets(), stored_fin()
    print("대상", len(v), flush=True)
    bad = D.run([("stockTotqySttus", c, 2025, None) for c in v.corp])
    print("주식수", D.used(), "실패", len(bad), flush=True)
    bad += D.run([("alotMatter", c, 2025, None) for c in eps_targets(v, F).corp])
    print("배당표", D.used(), "실패", len(bad), flush=True)
    # 12월 결산이 아닌 회사(2025 보고서의 결산일로 안다) + 2025 보고서가 없는 회사 → 2026 사업연도
    st = {c: shares(look("stockTotqySttus", c, 2025)) for c in v.corp}
    non = [c for c in v.corp if st[c] is None or st[c]["stlm"][4:6] != "12"]
    print("2026 사업연도도 볼 회사", len(non), flush=True)
    bad += D.run([("stockTotqySttus", c, 2026, None) for c in non])
    new = [c for c in non if shares(look("stockTotqySttus", c, 2026))]
    bad += D.run([("alotMatter", c, 2026, None) for c in new])
    for c in new:
        api_fin(c, 2026, True)
    for t, c in zip(v.ticker, v.corp):                            # 저장된 재무제표가 없는 종목
        if t not in F and c not in new:
            api_fin(c, 2025, True)
    print("재무", D.used(), flush=True)
    # 배당표에 주당순이익이 없는 회사 → 재무제표의 기본주당이익
    e = eps_targets(v, F)
    miss = [c for c in e.corp if alot(look("alotMatter", c, 2026 if c in new else 2025))[0] is None]
    print("배당표에 주당순이익 없음", len(miss), flush=True)
    for c in miss:
        api_fin(c, 2026 if c in new else 2025, True)
    print("끝", D.used(), "실패", bad[:10], flush=True)


# ------------------------------------------------------------ 표 만들기
def now_common():
    """11/03 까지 받은 행으로 본 지금 보통주·같은 회사 전체 상장주식수."""
    p = C.prices("20261001", DAY).dropna(subset=["shares"]).sort_values("date").drop_duplicates("ticker", keep="last")
    fam = p.assign(f=p.ticker.str[:5]).groupby("f").shares.sum()
    return dict(zip(p.ticker, p.shares.astype(float))), fam.to_dict()


def events():
    c = C.connect(C.OHLCV)
    e = pd.read_sql("SELECT ticker,rcept_dt,event_type FROM dart_events WHERE rcept_dt BETWEEN '20250101' AND ?", c, params=(C.LAST,))
    c.close()
    return e


def factor(now, base, ev, stlm):
    """결산기말 → 지금 보통주 배수. 정수배(1.5% 안)면 그 정수배 · 아니면 무상/감자 공시만 있을 때 그 비율 · 그 밖은 1."""
    if not (now and base):
        return 1.0, None
    r = now / base
    if abs(LN(r)) < LN(1.02):
        return 1.0, None
    m = float(round(r)) if r > 1 else 1 / round(1 / r)
    if m != 1 and abs(r / m - 1) <= .015:
        return m, "정수배"
    k = set(ev.event_type[ev.rcept_dt >= f"{int(stlm) - 300:08d}"]) if len(ev) else set()    # 결산 석 달 전 공시부터(결산 뒤에 신주가 오는 것 포함)
    if k & {"bonus", "reduction"} and not k & {"paid_in", "paid_bonus_mix"}:
        return r, "무상·감자"
    return 1.0, None


# ---- 판 3(잠근 뒤 더한 참고): 병합·분할 배수를 공시 원문의 '1주당 가액' 에서 읽는다 ----
def par_split(text):
    """주식병합·분할 결정 원문 → (주식 수 배수, 신주 상장 예정일). 정정본은 마지막에 나오는 결정 본문을 쓴다."""
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<style.*?</style>", " ", text)))
    a = re.findall(r"1주당 ?가액 ?\(원\) ([\d,.]+) ([\d,.]+)", t)
    b = re.findall(r"신주권? ?상장 ?예정일 (\d{4})[-.년 ]+(\d{1,2})[-.월 ]+(\d{1,2})", t)
    if not a or not num(a[-1][0]) or not num(a[-1][1]):
        return None, None
    return num(a[-1][0]) / num(a[-1][1]), ("%s%02d%02d" % (b[-1][0], int(b[-1][1]), int(b[-1][2])) if b else None)


def cand3(d):
    """원문을 볼 종목 — KRX 값을 쓰지 않고 주식 수 비로만 고른다."""
    r = d.now_c / d.issued_c
    return d[(d.k_kind != "정수배") & ((r < .7) | (r > 1.5) | r.isna())]


def notices(corp):
    L = look2("list", f"{corp}_I")
    return sorted([x for x in (L or {}).get("list", []) if re.search("주식(병합|분할)결정", x["report_nm"]) and "철회" not in x["report_nm"] and "자회사" not in x["report_nm"]], key=lambda x: x["rcept_no"])


def look2(api, name):
    f = D.RAW / api / f"{name}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def collect3():
    from concurrent.futures import ThreadPoolExecutor
    m = corp_map()
    d = table()
    q = [m[t] for t in cand3(d).ticker]

    def safe(f):
        def g(x):
            try:
                f(x)
            except D.Stop as e:
                return str(e)
        return g
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(safe(lambda c: D.listing(c, "20250901", C.LAST)), q))
        docs = [n[-1]["rcept_no"] for c in q if (n := notices(c))]
        print("후보", len(q), "원문", len(docs), "호출", D.used(), flush=True)
        list(ex.map(safe(D.document), docs))
    print("호출", D.used())


def factor3(t, corp, stlm, now, base):
    """(사건 배수, 단위 배수, 까닭). DART 표의 주식 수가 지금보다 500배 넘게 크면 단위가 틀린 것으로 보고 1,000·100만 배를 되돌린다."""
    if now and base and base / now > 500:
        return None, 1000.0 ** -round(LN(base / now) / LN(1000)), "DART 표 단위"
    n = notices(corp)
    x = look2("doc", n[-1]["rcept_no"]) if n else None
    k, day = par_split(x["text"]) if x else (None, None)
    return (k, 1.0, "공시 병합·분할") if k and day and stlm < day <= C.LAST else (None, 1.0, None)


def june(s, r25, f25, al25):
    """(잠근 뒤 더한 참고) 6월 결산이면 2025 보고서로 낸 값 — KRX 가 11/03 에 아직 옛 보고서를 쓰고 있었다."""
    o = shares(r25)
    if not s or s["stlm"][:6] != "202606" or not o or not f25 or not o["issued"]:
        return {"b_jun": None, "e_jun": None}
    return {"b_jun": f25["equity"] / (o["issued"] - (o["treasury"] or 0)), "e_jun": alot(al25)[0]}


def table():
    v, F = targets(), stored_fin()
    now, fam = now_common()
    ev = {t: x for t, x in events().groupby("ticker")}
    rows = []
    for t, c, mk, kb, ke in zip(v.ticker, v.corp, v.market, v.bps, v.eps):
        s26 = shares(look("stockTotqySttus", c, 2026))
        y = 2026 if s26 else 2025
        s = s26 or shares(look("stockTotqySttus", c, 2025))
        api = api_fin(c, y, False)
        f = api if y == 2026 else (F.get(t) or api)
        al = look("alotMatter", c, y)
        ep, src = alot(al)
        fs_eps = (api or {}).get("eps_fs")
        if ep is None and fs_eps is not None:
            ep, src = fs_eps, "재무제표"
        k, kind = factor(now.get(t), (s or {}).get("issued_c"), ev.get(t, pd.DataFrame()), (s or {}).get("stlm") or "20251231")
        k3, unit, kind3 = factor3(t, c, (s or {}).get("stlm") or "20251231", now.get(t), (s or {}).get("issued_c"))
        rows.append({"k3": 1.0 if kind3 == "DART 표 단위" else (k3 or k), "unit": unit, "k3_kind": kind3, "ticker": t, "market": mk, "bps": kb, "eps": ke, "year": y, **(s or {}), **{a: b for a, b in (f or {}).items() if a not in ("eps_fs", "eps_all")}, "e_dart": ep, "e_src": src, "e_prev": alot(al, "frmtrm")[0], "e_fs": fs_eps, "e_all": (api or {}).get("eps_all"), **june(s, look("stockTotqySttus", c, 2025), F.get(t), look("alotMatter", c, 2025)),
                     "k": k, "k_kind": kind, "now_c": now.get(t), "now_f": fam.get(t[:5])})
    d = pd.DataFrame(rows)
    for c in d.columns.difference(["ticker", "market", "fs", "rcept", "stlm", "rc_sh", "e_src", "k_kind", "k3_kind"]):
        d[c] = pd.to_numeric(d[c])
    return d


def main():
    C.block_network()
    d = table()
    eq, ni, iss, tr = d.equity, d.ni, d.issued, d.treasury.fillna(0)
    div = lambda a, b: a / b.where(b > 0)
    B = {"PR22 방식(지금 상장주식수)": div(eq, d.now_f), "자기주식만 뺌": div(eq, d.now_f - tr), "결산기말 주식만 씀": div(eq, iss), "판1(결산기말 − 자기주식)": div(eq, iss - tr)}
    B["판2(+ 주식 수 사건)"] = B["판1(결산기말 − 자기주식)"] / d.k
    B["판3(+ 공시 원문 배수 · 단위)"] = B["판1(결산기말 − 자기주식)"] / d.k3 / d.unit
    E = {"PR22 방식(순이익÷지금 상장주식수)": div(ni, d.now_f), "순이익÷기말 보통주 유통": div(ni, d.issued_c - d.treasury_c.fillna(0)), "판1(DART 기재 주당순이익)": d.e_dart}
    E["판2(+ 주식 수 사건)"] = d.e_dart / d.k
    E["판3(+ 공시 원문 배수 · 단위)"] = d.e_dart / d.k3
    R = {"day": DAY, "dart_calls_at_eval": D.used(), "n_targets": len(d), "BPS": {k: C.err(C.won(x), d.bps) for k, x in B.items()}, "EPS": {k: C.err(C.won(x), d.eps) for k, x in E.items()}}
    b1, e1 = C.won(B["판1(결산기말 − 자기주식)"]), C.won(E["판1(DART 기재 주당순이익)"])
    d["b1"], d["e1"], d["b2"], d["e2"] = b1, e1, C.won(B["판2(+ 주식 수 사건)"]), C.won(E["판2(+ 주식 수 사건)"])
    d["b3"], d["e3"] = C.won(B["판3(+ 공시 원문 배수 · 단위)"]), C.won(E["판3(+ 공시 원문 배수 · 단위)"])
    R["gate"] = {"BPS": [R["BPS"]["판1(결산기말 − 자기주식)"]["within_1pct"], .95], "EPS": [R["EPS"]["판1(DART 기재 주당순이익)"]["within_1pct"], .95]}
    R["gate"]["pass"] = {k: R["gate"][k][0] >= .95 for k in ("BPS", "EPS")}
    # 잠근 뒤 더한 참고: 결산 뒤 보통주 수가 ±2% 안에서 그대로인 종목만 · KRX 7/06 값과의 대조
    r = d.now_c / d.issued_c
    same = d[(r - 1).abs() <= .02]
    v7 = C.valuation("20260706", "20260706").set_index("ticker")
    k4 = d.k3.where((d.k_kind != "무상·감자") | (d.k3_kind == "공시 병합·분할"), 1.0)
    b4 = d.b_jun.where(d.b_jun.notna(), B["판1(결산기말 − 자기주식)"] / k4 / d.unit)
    e4 = d.e_jun.where(d.e_jun.notna(), d.e_all.where(d.e_all.notna(), d.e_dart) / k4)
    fx = pd.Series(C.won(d.e_all.where(d.e_all.notna(), d.e_dart)), index=d.index)
    R["posthoc"] = {"known_fixes_upper_biased": {"BPS": C.err(C.won(b4), d.bps), "EPS": C.err(C.won(e4), d.eps), "same_shares_EPS_stmt": C.err(fx[same.index], same.eps), "june_n": int(d.b_jun.notna().sum())},
                    "same_shares": {"BPS": C.err(same.b1, same.bps), "EPS": C.err(same.e1, same.eps)}, "changed_or_unknown": {"BPS": C.err(d.b1.drop(same.index), d.bps.drop(same.index)), "EPS": C.err(d.e1.drop(same.index), d.eps.drop(same.index))},
                    "vs_krx_20260706": {"BPS": C.err(d.b1, d.ticker.map(v7.bps)), "EPS": C.err(d.e1, d.ticker.map(v7.eps))}}
    R["by_market"] = {m: {"BPS": C.err(x.b1, x.bps), "EPS": C.err(x.e1, x.eps)} for m, x in d.groupby("market")}
    R["inputs"] = {"year2026": int((d.year == 2026).sum()), "non_dec": int((d.stlm.fillna("20251231").str[4:6] != "12").sum()), "no_shares": int(iss.isna().sum()), "no_equity": int(eq.isna().sum()), "treasury_pos": int((tr > 0).sum()), "treasury_gt5pct": int((tr / iss > .05).sum()),
                   "fs": d.fs.value_counts().to_dict(), "eps_src": d[d.eps > 0].e_src.fillna("없음").value_counts().to_dict(), "k_kind": d.k_kind.value_counts().to_dict(), "k3_kind": d.k3_kind.value_counts().to_dict()}
    near = lambda x, w: (pd.Series(C.won(x), index=d.index) / w - 1).abs() <= .01
    # 남은 오차 자동 분류 — 위에서부터 먼저 맞는 것
    def classify(miss, rules):
        out, left = {}, miss.copy()
        lab = pd.Series(None, index=d.index, dtype=object)
        for n, c in rules:
            h = left & c.fillna(False)
            out[n], left = int(h.sum()), left & ~h
            lab[h] = n
        lab[left] = "설명 안 됨"
        out["설명 안 됨"] = int(left.sum())
        return out, lab
    mb = (d.bps > 0) & ~((d.b1 / d.bps - 1).abs() <= .01)
    me = (d.eps > 0) & ~((d.e1 / d.eps - 1).abs() <= .01)
    com = d.issued_c - d.treasury_c.fillna(0)
    R["bps_causes"], d["cb"] = classify(mb, [("자료 없음", d.b1.isna() | (~(d.b1 > 0) & (d.unit == 1))), ("DART 표의 주식 수 단위가 틀림(판 3 으로 맞음)", (d.unit != 1) & near(d.b3, d.bps)), ("결산 뒤 분할·병합·무상·감자(판 2 로 맞음)", near(B["판2(+ 주식 수 사건)"], d.bps)), ("결산 뒤 병합·분할과 증자가 겹침(판 3 으로 맞음)", near(d.b3, d.bps)), ("KRX 가 자기주식을 안 뺀 값과 같음", near(div(eq, iss), d.bps)),
        ("지금 상장주식수로 나눈 값과 같음(결산 뒤 증자·소각)", near(div(eq, d.now_f), d.bps) | near(div(eq, d.now_f - tr), d.bps)), ("보통주로만 나눈 값과 같음", near(div(eq, com), d.bps) | near(div(eq, d.issued_c), d.bps)), ("자본총계(비지배 포함)로 맞음", near(div(d.total, iss - tr), d.bps)),
        ("직전 연도 자본으로 맞음", near(div(d.prev_equity, iss - tr), d.bps) | near(div(d.prev_equity, iss), d.bps)), ("설명 안 됨(보고서 접수가 5월 뒤)", (d.rcept >= "20260501") & (d.stlm.str[4:6] == "12")), ("12월 결산이 아님", d.stlm.str[4:6] != "12")])
    R["eps_causes"], d["ce"] = classify(me, [("자료 없음(DART 에 값이 없거나 0 이하)", ~(d.e1 > 0)), ("결산 뒤 분할·병합·무상·감자(판 2 로 맞음)", near(E["판2(+ 주식 수 사건)"], d.eps)), ("결산 뒤 병합·분할과 증자가 겹침(판 3 으로 맞음)", near(d.e3, d.eps)), ("배당표 값이 재무제표의 전체 주당이익과 다름(중단영업 빠짐 등 — 재무제표 값은 맞음)", near(d.e_all, d.eps) | near(d.e_all / d.k3, d.eps) | near(d.e_all / d.k, d.eps)),
        ("순이익 ÷ 기말 유통 보통주로 맞음", near(div(ni, com), d.eps)), ("순이익 ÷ 기말 전체 주식으로 맞음", near(div(ni, iss - tr), d.eps) | near(div(ni, iss), d.eps)), ("순이익 ÷ 지금 상장주식수로 맞음", near(div(ni, d.now_f), d.eps)), ("직전 연도 값으로 맞음", near(d.e_prev, d.eps)),
        ("설명 안 됨(보고서 접수가 5월 뒤)", (d.rcept >= "20260501") & (d.stlm.str[4:6] == "12")), ("12월 결산이 아님", d.stlm.str[4:6] != "12")])
    def top(got, want, lab):
        x = d.assign(rel=d[got] / d[want] - 1)
        x = x[(x[want] > 0) & (x[got] > 0)]
        x = x.loc[x.rel.abs().sort_values(ascending=False).index[:10]]
        return [{"ticker": r.ticker, "rel_err": round(r.rel, 3), "auto": getattr(r, lab), "stlm": r.stlm, "rcept": r.rcept, "k": round(r.k, 4), "now/base": round(r.now_c / r.issued_c, 4) if r.now_c == r.now_c and r.issued_c else None, "treasury_ratio": round(r.treasury / r.issued, 4)} for r in x.itertuples()]
    R["top10"] = {"BPS 판3": top("b3", "bps", "cb"), "EPS 판3": top("e3", "eps", "ce"), "BPS": top("b1", "bps", "cb"), "EPS": top("e1", "eps", "ce")}
    # ROE
    kr = d.eps / d.bps.where(d.bps > 0)
    def roe(x):
        x = x.where(x.isna() | (x > 0), 0.0)
        ok = x.notna() & kr.notna()
        a, b = x[ok], kr[ok]
        pa, pb = a.rank(pct=True), b.rank(pct=True)
        pos = (a > 0) & (b > 0)
        rel = (a[b > 0] / b[b > 0] - 1).abs()
        n = int((kr > 0).sum())
        return {"n": int(ok.sum()), "missing": int((kr.notna() & ~ok).sum()), "spearman_all": round(float(a.corr(b, method="spearman")), 5), "n_profit": int(pos.sum()), "spearman_profit": round(float(a[pos].corr(b[pos], method="spearman")), 5), "within_1pct": round(float((rel <= .01).sum() / n), 4), "within_5pct": round(float((rel <= .05).sum() / n), 4),
                "within_0.5pp_all": round(float(((a - b).abs() <= .005).mean()), 4), "zero_flag_differs": int(((a > 0) != (b > 0)).sum()), "pct_rank_diff": {q: round(float((pa - pb).abs().quantile(p)), 4) for q, p in (("p50", .5), ("p90", .9), ("p95", .95), ("p99", .99), ("max", 1))}}
    R["roe"] = {"DART 순이익 ÷ 자본": roe(ni / eq.where(eq > 0)), "판1 EPS ÷ 판1 BPS": roe(pd.Series(np.where(d.eps.eq(0) & d.e1.isna(), 0, e1), index=d.index) / pd.Series(b1, index=d.index).where(lambda s: s > 0)),
                "by_market": {m: roe((ni / eq.where(eq > 0)).where(d.market == m))["spearman_all"] for m in ("KOSPI", "KOSDAQ")}}
    C.save("dart.json", R)
    d.to_pickle(D.RAW / "table.pkl")                                # 원값 — git 제외
    return R


def diag():
    """EPS 가 틀린 종목(오차 큰 순)의 재무제표를 더 받는다 — 상한까지만."""
    d = pd.read_pickle(D.RAW / "table.pkl")
    m = corp_map()
    x = d[(d.eps > 0) & ~((d.e3 / d.eps - 1).abs() <= .01) & ((d.b3 / d.bps - 1).abs() <= .01) & d.e_fs.isna()]   # 주식 수 쪽은 맞는데 EPS 만 틀린 종목
    x = x.loc[(x.e1 / x.eps - 1).abs().sort_values(ascending=False).index]
    print("재무제표 주당이익을 더 볼 종목", len(x))
    for t, y in zip(x.ticker, x.year):
        try:
            api_fin(m[t], int(y), True)
        except D.Stop as e:
            print(e)
            break
    print("호출", D.used())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    w = sys.argv[1]
    print(json.dumps(main(), ensure_ascii=False, indent=1, default=str) if w == "eval" else {"collect": collect, "collect3": collect3, "diag": diag}[w]() or "")
