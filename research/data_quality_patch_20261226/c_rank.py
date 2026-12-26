# -*- coding: utf-8 -*-
"""C. 고친 재무 값으로 점수를 다시 계산해 옛/새 순위를 견준다 — 수익·판정 값은 읽지도 계산하지도 않는다.

입력 = 그날 얼린 원본(v3_archive · v32a_archive · stage3_final). 바꾸는 것 = 영업외손익이 들어간 칸의 영업이익·YoY 와 거기서 나오는 패턴·품질·턴어라운드·현금흐름 점수뿐.
고친 값의 출처 = 운영 재무 캐시 → 없으면 dart_hist.db. **옛 규칙으로 그 응답을 다시 읽어 저장된 옛 금액과 전년 금액이 그대로 나올 때만** 쓴다.
  dart_hist 의 분기 응답에는 전년 동기 3개월 값(frmtrm_q_amount)이 빠진 것이 많다 → 두 길로 채운다: ㉠ 누적 전년값의 차(H1−Q1 · Q1 은 누적=3개월) ㉡ 전년 같은 보고서의 당기값.
  옛 줄(영업외손익)에서 저장된 전년값을 재현한 길만 새 줄(영업이익)에 쓴다. 옛 줄로 확인할 재료가 없으면 새 줄에서 ㉠과 ㉡이 같을 때만 쓴다('두 길이 일치').
"""
import collections, math
import numpy as np, pandas as pd
from common08 import *
import v3_rescore as V3      # DQ_ROOT 의 것 — 순수 함수만

C = collections.Counter; amt = S3.parse_amount; ok_ = S3.amount_to_억
def fl(x):
    try: x = float(x); return None if math.isnan(x) else x
    except Exception: return None
def corp8(x): return str(x).strip().removesuffix(".0").zfill(8)
def near(a, b): return a is not None and b is not None and abs(a - b) < 0.051


# ---------- 재무 응답
CACHE = {(a, c, y, p, f): it for a, c, y, p, f, it in cache_responses()}
HIST = {(a, c, y, p, f): it for a, c, y, p, f, it in hist_responses()}
PREVQ = {"H1": "Q1", "Q3": "H1"}


def prev_ways(corp, y, per, fs, item, rule):
    """전년 동기 3개월 값을 얻는 길들 — [(이름, 원 단위 값)]. item = 이번 보고서에서 고른 줄, rule = 그 줄을 고른 규칙(영업외손익 줄이면 옛 규칙)."""
    out = []; v = S3.first_amount(item, ["frmtrm_q_amount", "frmtrm_amount"])[0]
    if v is not None: out.append(("응답의 전년값", v))
    acc = amt(item.get("frmtrm_add_amount"))
    if acc is not None and per == "Q1": out.append(("누적 전년값", acc))
    if acc is not None and per in PREVQ:
        b = rule(HIST.get(("ALL", corp, y, PREVQ[per], fs))); b = amt(b.get("frmtrm_add_amount")) if b else None
        if b is not None: out.append(("누적 전년값", acc - b))
    b = rule(HIST.get(("ALL", corp, y - 1, per, fs))); b = amt(b.get("thstrm_amount")) if b else None
    if b is not None: out.append(("전년 보고서", b))
    return out


def rule_non(items): return next((i for i in items or [] if S3._is_is_like(i) and i.get("account_id") == NON), None)
def rule_new(items): return find(items, id_exact)


memo = {}
def fix_annual(corp, y, fs, lat, prv):
    k = ("A", corp, y, fs, lat, prv)
    if k not in memo:
        why = "응답 없음"; memo[k] = None
        for src, D in (("캐시", CACHE), ("dart_hist", HIST)):
            it = D.get(("ALL", corp, y, "Y", fs))
            if not it: continue
            o, e = find(it, id_old), rule_new(it)
            if not (o and o.get("account_id") == NON and near(ok_(amt(o.get("thstrm_amount"))), lat) and (prv is None or near(ok_(amt(o.get("frmtrm_amount"))), prv))): why = "옛 금액이 저장값과 다름"; continue
            l, p = amt(e.get("thstrm_amount")), amt(e.get("frmtrm_amount"))
            memo[k] = (src, ok_(l), ok_(p), S3.calculate_yoy(l, p), e.get("account_nm")); break
        if memo[k] is None: memo[k] = (why,)
    return memo[k]


def fix_q(corp, per, fs, lat, prv, yoy):
    k = ("Q", corp, per, fs, lat, prv, yoy)
    if k not in memo:
        y, p = per.split(); y = int(y); why = "응답 없음"; memo[k] = None
        for src, D in (("캐시", CACHE), ("dart_hist", HIST)):
            it = D.get(("ALL", corp, y, p, fs))
            if not it: continue
            o, e = find(it, id_old), rule_new(it)
            if not (o and o.get("account_id") == NON and near(ok_(amt(o.get("thstrm_amount"))), lat)): why = "옛 금액이 저장값과 다름"; continue
            ol, el = amt(o.get("thstrm_amount")), amt(e.get("thstrm_amount")); why = "전년 동기 값을 확인 못 함"
            new = dict(prev_ways(corp, y, p, fs, e, rule_new))
            for way, v in prev_ways(corp, y, p, fs, o, rule_non):
                if near(ok_(v), prv) and S3.calculate_yoy(ol, v) == yoy and way in new:
                    ny = S3.calculate_yoy(el, new[way])
                    if ny is None: why = "새 줄의 YoY 가 안 나옴"; continue
                    memo[k] = (src + "·" + way, ok_(el), ok_(new[way]), ny, e.get("account_nm")); break
            u, v = new.get("누적 전년값"), new.get("전년 보고서")
            if memo[k] is None and near(ok_(u), ok_(v)) and S3.calculate_yoy(el, u) is not None:      # 옛 줄로는 확인할 재료가 없지만 새 줄의 두 길이 서로 같음
                memo[k] = (src + "·두 길이 일치", ok_(el), ok_(u), S3.calculate_yoy(el, u), e.get("account_nm"))
            if memo[k]: break
        if memo[k] is None: memo[k] = (why,)
    return memo[k]


FIN = ["annual_latest_억", "annual_yoy_%", "quarterly_yoy_%", "earnings_pattern", "fundamental_score", "ocf_pattern", "ocf_score", "ocf_to_op_ratio"]
srcs = C()
def correct(d, count=False):
    """(고친 df, 행별 상태) — 온전/일부/못함/해당없음"""
    d = d.copy(); st = pd.Series("해당없음", index=d.index)
    A, Q = d.annual_op_account_id.eq(NON), d.q_op_account_id.eq(NON); new = {}
    for r in d[A | Q].to_dict("index").items():
        i, r = r; c = corp8(r["corp_code"]); need = done = 0; al, ay, qy = fl(r["annual_latest_억"]), fl(r["annual_yoy_%"]), fl(r["quarterly_yoy_%"]); nm = None
        if A[i]:
            need += 1; v = fix_annual(c, int(float(r["annual_year"])), r["annual_fs_div"], al, fl(r["annual_prev_억"])); srcs[("연간", v[0])] += count
            if len(v) > 1: done += 1; al, ay = v[1], v[3]
        if Q[i]:
            need += 1; v = fix_q(c, r["q_period"], r["q_fs_div"], fl(r["q_latest_억"]), fl(r["q_prev_억"]), qy); srcs[("분기 " + r["q_period"], v[0])] += count
            if len(v) > 1: done += 1; qy = v[3]
        st[i] = "온전" if done == need else "일부" if done else "못함"
        if done:
            p, f = S3.classify_pattern(ay, qy); os_, op, ra, _ = S3.calculate_ocf_score(al, fl(r["ocf_latest_억"]), sector=r.get("sector")); new[i] = (al, ay, qy, p, f, op, os_, ra)
    if new:
        n = pd.DataFrame.from_dict(new, orient="index", columns=FIN)
        for c in FIN:
            x = d[c].astype(object); x[n.index] = n[c]; d[c] = x if c in ("earnings_pattern", "ocf_pattern") else pd.to_numeric(x, errors="coerce").astype(float)
    return d, st


def score(a, spec):
    """v3_rescore.rescore 의 합산·제외 부분(가치·반전·수급·과매도 성분은 그날 값 그대로). 옛 값으로 보관 점수가 재현되는지 아래에서 확인한다."""
    d = a.copy(); w = spec["w"]; num = V3._num
    d["quality_score"], d["turnaround_score"] = V3.quality_score(d), V3.turnaround_score(d)
    risk, fk = d.risk_level.astype(str), V3._flag(d.falling_knife); hard, soft = d.ocf_pattern.eq("이중적자"), d.ocf_pattern.eq("밸류트랩의심")
    out = pd.Series(False, index=d.index)
    if spec.get("liquidity_cap_median"): m = num(d["amt_avg_1m_억"]); out = ~(m <= m.median())
    d["main_candidate"] = ~(risk.isin(["주의", "위험"]) | fk | hard | soft | out)
    fs = (d.value_score * w["value"] + d.quality_score * w["quality"] + d.turnaround_score * w["turnaround"] + d.reversal_score * w["reversal"] + d.supply_score_v2 * w["supply"]
          + d.oversold_component * w["oversold"] + (risk == "주의") * spec["penalty_caution"] + soft * spec["penalty_soft_trap"])
    d["final_score_v3"] = fs.round(1).mask(risk.eq("위험") | fk | hard | out, -999)
    d["grade"] = V3.grade(d, spec); d["bucket"] = V3.bucket(d, spec)
    return d


def ranks(d, col):
    x = d[d[col] > -999].sort_values([col, "ticker"], ascending=[False, True]); return pd.Series(range(1, len(x) + 1), index=x.ticker)


def compare(o, n, col, base):
    """한 칸(run × 시장)의 옛/새 순위 비교"""
    ro, rn = ranks(o, col), ranks(n, col); t = {k: (set(ro.index[:k]), set(rn.index[:k])) for k in (10, 20)}
    keep = [x for x in ro.index[:10] if x in rn.index]; mv = [abs(int(rn[x]) - int(ro[x])) for x in keep]; both = (o[col] > -999) & (n[col] > -999); dl = (n[col] - o[col])
    base.update(점수있음=len(ro), 상위10교체=len(t[10][0] - t[10][1]), 상위20교체=len(t[20][0] - t[20][1]), 상위10이동평균=np.mean(mv) if mv else 0, 상위10이동최대=max(mv, default=0),
                순위상관_전체=o[col].rank().corr(n[col].rank()), 순위상관_점수있음=o.loc[both, col].rank().corr(n.loc[both, col].rank()), 점수바뀜=int((dl.abs() > 0.05).sum()), 최대점수차=float(dl[both].abs().max()) if both.any() else 0,
                제외에서나옴=int(((o[col] <= -999) & (n[col] > -999)).sum()), 제외로들어감=int(((o[col] > -999) & (n[col] <= -999)).sum()))
    return base


# ---------- v30 · v32a
need = ["run_id", "market", "ticker", "name", "sector", "corp_code", "risk_level", "falling_knife", "amt_avg_1m_억", "annual_year", "annual_latest_억", "annual_prev_억", "annual_yoy_%", "annual_fs_div", "annual_op_account_id",
        "ocf_latest_억", "q_period", "q_latest_억", "q_prev_억", "quarterly_yoy_%", "q_fs_div", "q_op_account_id", "earnings_pattern", "fundamental_score", "ocf_pattern", "ocf_score", "ocf_to_op_ratio",
        "value_score", "value_source", "quality_score", "turnaround_score", "reversal_score", "supply_score_v2", "oversold_component", "final_score_v3", "grade", "bucket"]
cells, latest, repro, LAST = [], [], C(), None
for model, folder in (("v30", "v3_archive"), ("v32a", "v32a_archive")):
    for p in sorted((ROOT / folder).glob("*.csv")):
        a = pd.read_csv(p, encoding="utf-8-sig", usecols=lambda c: c in need, dtype={"ticker": str, "corp_code": str, "run_id": str, "annual_op_account_id": str, "q_op_account_id": str})
        a["ticker"] = a.ticker.str.zfill(6); rid, mk = p.stem.split("_")[-1], p.stem.split("_")[-2]; spec = V3.MODELS[model]
        o = score(a, spec); c, st = correct(a, count=model == "v30"); n = score(c, spec)
        repro[model, "행"] += len(a); repro[model, "점수 재현"] += int(((o.final_score_v3 - a.final_score_v3).abs() < 0.051).sum()); repro[model, "등급·버킷 재현"] += int(((o.grade == a.grade) & (o.bucket == a.bucket)).sum())
        cells.append(compare(o, n, "final_score_v3", dict(점수=model, run_id=rid, 시장=mk, 행=len(a), 오독=int((st != "해당없음").sum()), 온전=int((st == "온전").sum()), 일부=int((st == "일부").sum()), 못함=int((st == "못함").sum()),
              등급바뀜=int((o.grade != n.grade).sum()), 버킷바뀜=int((o.bucket != n.bucket).sum()), BUY옛=int(o.bucket.eq("BUY").sum()), BUY새=int(n.bucket.eq("BUY").sum()),
              메인후보들어옴=int((~o.main_candidate & n.main_candidate).sum()), 메인후보나감=int((o.main_candidate & ~n.main_candidate).sum()))))
        if rid == "20261224":
            ro, rn = ranks(o, "final_score_v3"), ranks(n, "final_score_v3"); m = o.annual_op_account_id.eq(NON) | o.q_op_account_id.eq(NON)
            for i in o.index[m]:
                x, y = o.loc[i], n.loc[i]; A = fix_annual(corp8(x.corp_code), int(float(x.annual_year)), x.annual_fs_div, fl(x["annual_latest_억"]), fl(x["annual_prev_억"])) if x.annual_op_account_id == NON else None
                Q = fix_q(corp8(x.corp_code), x.q_period, x.q_fs_div, fl(x["q_latest_억"]), fl(x["q_prev_억"]), fl(x["quarterly_yoy_%"])) if x.q_op_account_id == NON else None
                latest.append({"모델": model, "시장": mk, "종목코드": x.ticker, "종목": x["name"], "상태": st[i], "연간_옛_억": x["annual_latest_억"], "연간_새_억": A[1] if A and len(A) > 1 else x["annual_latest_억"], "분기_옛_억": x["q_latest_억"],
                    "분기_새_억": Q[1] if Q and len(Q) > 1 else x["q_latest_억"], "연간YoY_옛": x["annual_yoy_%"], "연간YoY_새": y["annual_yoy_%"], "분기YoY_옛": x["quarterly_yoy_%"], "분기YoY_새": y["quarterly_yoy_%"], "실적패턴_옛": x.earnings_pattern, "실적패턴_새": y.earnings_pattern,
                    "현금패턴_옛": x.ocf_pattern, "현금패턴_새": y.ocf_pattern, "점수_옛": x.final_score_v3, "점수_새": y.final_score_v3, "순위_옛": ro.get(x.ticker), "순위_새": rn.get(x.ticker), "등급_옛": x.grade, "등급_새": y.grade})
print("옛 값 → 보관 점수 재현:", {f"{k[0]} {k[1]}": v for k, v in repro.items()})

# ---------- stage3 옛 점수(final_score) · 대형 품질 게이트
cols = ["run_id", "market", "ticker", "sector", "corp_code"] + need[9:27] + ["final_score"]
s = pd.read_sql("SELECT " + ",".join(f'"{c}"' for c in cols) + " FROM stage3_final", history()); s["ticker"] = s.ticker.str.zfill(6)
sc, sst = correct(s)
same = [(S3.classify_pattern(fl(a), fl(b))[0] == p) for a, b, p in s.loc[sst != "해당없음", ["annual_yoy_%", "quarterly_yoy_%", "earnings_pattern"]].itertuples(index=False)]
print("저장된 실적 패턴 재현(오독 행):", sum(same), "/", len(same)); print("stage3 오독 행 상태:", sst.value_counts().to_dict())
sc["final_score"] = (s.final_score - s.fundamental_score.fillna(0) - s.ocf_score.fillna(0) + sc.fundamental_score.fillna(0) + sc.ocf_score.fillna(0)).round(1)
for (r, mk), g in s.groupby(["run_id", "market"]):
    cells.append(compare(g, sc.loc[g.index], "final_score", dict(점수="stage3", run_id=r, 시장=mk, 행=len(g), 오독=int((sst[g.index] != "해당없음").sum()), 온전=int((sst[g.index] == "온전").sum()), 일부=int((sst[g.index] == "일부").sum()), 못함=int((sst[g.index] == "못함").sum()))))
R = pd.DataFrame(cells).round(4); R.to_csv(OUT / "c_cells.csv", index=False, encoding="utf-8-sig")


def summ(g):
    n = g.행.sum()
    return pd.Series(dict(칸=len(g), 행=n, 오독=g.오독.sum(), 온전=g.온전.sum(), 일부=g.일부.sum(), 못함=g.못함.sum(), 점수바뀜=g.점수바뀜.sum(), 점수바뀜비율=round(g.점수바뀜.sum() / n, 4), 상위10교체_평균=round(g.상위10교체.mean(), 3), 상위10교체_최대=g.상위10교체.max(),
        상위10_바뀐칸=int((g.상위10교체 > 0).sum()), 상위10이동_평균=round(g.상위10이동평균.mean(), 2), 상위10이동_최대=g.상위10이동최대.max(), 상위20교체_평균=round(g.상위20교체.mean(), 3), 상위20교체_최대=g.상위20교체.max(), 순위상관_평균=round(g.순위상관_전체.mean(), 4), 순위상관_최저=round(g.순위상관_전체.min(), 4),
        점수있는것만_상관평균=round(g.순위상관_점수있음.mean(), 4), 제외에서나옴=g.제외에서나옴.sum(), 제외로들어감=g.제외로들어감.sum(), 등급바뀜=g.등급바뀜.sum(), 버킷바뀜=g.버킷바뀜.sum(), 메인들어옴=g.메인후보들어옴.sum(), 메인나감=g.메인후보나감.sum(), BUY옛=g.BUY옛.sum(), BUY새=g.BUY새.sum(), 최대점수차=g.최대점수차.max()))
R["달"] = R.run_id.str[:6]
T = pd.concat([R.groupby(["점수", "달"]).apply(summ).reset_index(), R.assign(달="전체").groupby(["점수", "달"]).apply(summ).reset_index(), R[R.run_id == "20261224"].assign(달="최신 20261224").groupby(["점수", "달"]).apply(summ).reset_index(),
               R[(R.점수 == "v30") & (R.run_id >= "20260916")].assign(달="돈 잣대 창 20260916~").groupby(["점수", "달"]).apply(summ).reset_index()])      # 진입 2026-09-17~ (PREREGISTER_ops_adoption §1) · 건수·순위만
T.to_csv(OUT / "c_summary.csv", index=False, encoding="utf-8-sig"); print(T.set_index(["점수", "달"]).T.to_string())
print("\n고친 값의 출처(v30 행):"); [print("  ", k, v) for k, v in sorted(srcs.items()) if v]
K = C(); z = s[s.q_op_account_id.isin(EXACT) & s.q_period.notna()].drop_duplicates(["corp_code", "q_period", "q_fs_div", "q_prev_억"])      # 길의 정확도: 오독이 아닌 행에서 저장된 전년값과 견줌
for r in z[["corp_code", "q_period", "q_fs_div", "q_latest_억", "q_prev_억"]].itertuples(index=False):
    y, per = r[1].split(); i = find(HIST.get(("ALL", corp8(r[0]), int(y), per, r[2])), id_old)
    if not i or not near(ok_(amt(i.get("thstrm_amount"))), r[3]): continue
    w = {a: ok_(b) for a, b in prev_ways(corp8(r[0]), int(y), per, r[2], i, rule_new)}
    if near(w.get("누적 전년값"), w.get("전년 보고서")): w["두 길이 일치"] = w["누적 전년값"]
    for a, b in w.items(): K[a, "맞음" if near(b, r[4]) else "다름"] += 1
print("전년값을 얻는 길의 정확도(오독 아닌 회사·보고서):", {f"{a} {b}": v for (a, b), v in sorted(K.items())})
e = sst[sst != "해당없음"]; print("\nstage3 달별 상태:\n", pd.crosstab(s.run_id[e.index].str[:6], e).to_string())
f = e.index[e != "못함"]
print("현금흐름 패턴(행=옛 · 열=새, 고쳐 본 행):\n", pd.crosstab(s.ocf_pattern[f], sc.ocf_pattern[f]).to_string()); print("실적 패턴:\n", pd.crosstab(s.earnings_pattern[f], sc.earnings_pattern[f]).to_string())
pd.DataFrame(latest).to_csv(OUT / "c_latest_before_after.csv", index=False, encoding="utf-8-sig")

lg = pd.read_sql("SELECT run_id, ticker, ocf_to_op_ratio r, quality_gate g, stage3_src_run src FROM large_final", history()); lg["ticker"] = lg.ticker.str.zfill(6)
m = lg.merge(pd.DataFrame(dict(src=s.run_id, ticker=s.ticker, A=s.annual_op_account_id.eq(NON), nr=sc.ocf_to_op_ratio, st=sst, al=s["annual_latest_억"], nl=sc["annual_latest_억"])), on=["src", "ticker"], how="inner"); m = m[m.A]
fixed = m.al.ne(m.nl) | m.st.eq("온전"); ng = pd.Series(np.where(m.nr.isna(), np.nan, m.nr.between(0.7, 5.0)), index=m.index)
ch = fixed & ~((ng == m.g) | (ng.isna() & m.g.isna())); L = lg.run_id.max()
print(f"\n대형 large_final {len(lg):,}행 · run {lg.run_id.nunique()} — 품질 게이트 재료가 오독인 행 {len(m)}({m.ticker.nunique()}종목) · 고쳐 본 {int(fixed.sum())} · 게이트가 달라지는 행 {int(ch.sum())}",
      f"(통과→미통과 {int((ch & m.g.eq(1) & ng.eq(0)).sum())} · 미통과→통과 {int((ch & m.g.eq(0) & ng.eq(1)).sum())} · 값→자료없음 {int((ch & m.g.notna() & ng.isna()).sum())} · 자료없음→값 {int((ch & m.g.isna()).sum())}) · 최신 run {L}: 재료 오독 {int((m.run_id == L).sum())} · 달라짐 {int((ch & (m.run_id == L)).sum())}")
