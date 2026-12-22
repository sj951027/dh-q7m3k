# -*- coding: utf-8 -*-
"""이슈 #8(영업외손익을 영업이익으로 읽음) — 읽기 전용 영향 계산.

하는 일(전부 메모리 안 · DB 는 mode=ro · 네트워크 없음 · 수익 안 붙임):
 1. dart_cache/fin 의 저장된 응답에서 '지금 코드가 집는 줄'과 '고친 뒤 집을 줄'을 같이 낸다.
    고친 것 = 1순위(account_id 낱말 일치)에서 id 에 'NonOperating' 이 든 줄을 건너뛴다(이슈 #8 최소 수정안의 한 꼴).
 2. v3_archive / v32a_archive(그날 얼린 점수의 원본 CSV)에 고친 재무 값을 넣어 품질·턴어라운드·제외를 다시 계산하고
    옛 점수 대 새 점수의 순위를 견준다. 운영 모듈은 순수 함수만 불러 쓴다(fetch·main 은 부르지 않는다).
 3. 대형 large_final 의 quality_gate 가 바뀌는 행 수.
실행: python -X utf8 research/issue_impact_audit_20261222/s2_issue8_recompute.py
"""
import os, sys, json, glob, sqlite3, collections, math
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(HERE, "out"); os.makedirs(OUT, exist_ok=True)
os.chdir(ROOT); sys.path.insert(0, ROOT)
os.environ.setdefault("DART_API_KEY", "")           # 키를 읽지 않는다(부르지 않으므로 필요 없음)
import stage3_fundamental_momentum_v2_6 as S3        # 순수 함수만: find_operating_profit · _quarterly_from_op · classify_pattern · calculate_ocf_score
import v3_rescore as V3                              # 순수 함수만: quality_score · turnaround_score · grade · bucket

NON = "dart_NonOperatingProfitLoss"
REPRT = {"Q1": "11013", "H1": "11012", "Q3": "11014", "Y": "11011"}


def fixed_find(items):
    """고친 꼴: 1순위 낱말 일치에서 NonOperating 이 든 id 는 건너뛴다. 나머지는 운영 코드와 같다."""
    if not items:
        return None
    for it in items:
        if not S3._is_is_like(it):
            continue
        aid = (it.get("account_id", "") or "")
        if "nonoperating" in aid.lower():
            continue
        if any(k.lower() in aid.lower() for k in S3._OP_ACCOUNT_ID_KEYWORDS):
            return it
    exact = ("영업이익", "영업손실", "영업이익(손실)", "영업손익")
    for it in items:
        if S3._is_is_like(it) and (it.get("account_nm") or "").strip() in exact:
            return it
    for it in items:
        if not S3._is_is_like(it):
            continue
        nm = it.get("account_nm", "") or ""
        if "영업이익" in nm or "영업손실" in nm or "영업손익" in nm:
            return it
    return None


# ---------------------------------------------------------------- 1. 캐시
cache = {}
for f in glob.glob(os.path.join(ROOT, "dart_cache", "fin", "*.json")):
    try:
        j = json.load(open(f, encoding="utf-8"))
    except Exception:
        continue
    k = j["k"].split("||"); api = k[0].rsplit("/", 1)[-1].replace(".json", "")
    p = dict(x.split("=", 1) for x in k[1:] if "=" in x)
    v = j["v"]
    if not (isinstance(v, list) and len(v) >= 2 and v[1] == "000" and v[0]):
        continue
    cache[(api, p.get("corp_code"), p.get("bsns_year"), p.get("reprt_code"), p.get("fs_div"))] = v[0]

cstat = collections.Counter(); cache_rows = []
for (api, corp, yr, rc, fs), items in cache.items():
    for fsv in ([fs] if api == "fnlttSinglAcntAll" else ["CFS", "OFS"]):
        its = items if api == "fnlttSinglAcntAll" else S3.filter_items_by_fs(items, fsv)
        if not its:
            continue
        old = S3.find_operating_profit(its)
        if not old:
            cstat[(api, yr, rc, "old_none")] += 1; continue
        mis = (old.get("account_id") == NON)
        cstat[(api, yr, rc, "misread" if mis else "ok")] += 1
        if mis:
            new = fixed_find(its)
            cache_rows.append(dict(api=api, corp_code=corp, year=yr, reprt=rc, fs=fsv,
                                   old_id=old.get("account_id"), old_amt=S3.amount_to_억(S3.parse_amount(old.get("thstrm_amount"))),
                                   new_id=(new or {}).get("account_id"), new_nm=(new or {}).get("account_nm"),
                                   new_amt=S3.amount_to_억(S3.parse_amount((new or {}).get("thstrm_amount"))) if new else None))
cdf = pd.DataFrame(cache_rows)
cdf.to_csv(os.path.join(OUT, "cache_misread.csv"), index=False, encoding="utf-8-sig")
print("== 1. 캐시(정상 응답)에서 지금 코드가 집는 줄")
for k, n in sorted(cstat.items()):
    print("  ", k, n)
if len(cdf):
    print("   오독 응답", len(cdf), "· 회사", cdf.corp_code.nunique(), "· 고친 뒤 집는 id 분포:", cdf.new_id.fillna("없음").value_counts().to_dict())
    d = cdf.dropna(subset=["old_amt", "new_amt"])
    print("   부호가 뒤집히는 응답:", int((np.sign(d.old_amt) != np.sign(d.new_amt)).sum()), "/", len(d))


def _f(x):
    try:
        x = float(x)
        return None if math.isnan(x) else x
    except Exception:
        return None


def _corp(x):
    s = str(x).strip()
    if s.endswith(".0"):
        s = s[:-2]
    return s.zfill(8)


_ann_memo, _q_memo = {}, {}


def resolve_annual(corp, year, fs, stored_latest):
    key = (corp, year, fs)
    if key not in _ann_memo:
        items = cache.get(("fnlttSinglAcntAll", corp, str(year), REPRT["Y"], fs))
        if not items:
            _ann_memo[key] = ("no_cache", None)
        else:
            old = S3.find_operating_profit(items)
            if not old or old.get("account_id") != NON:
                _ann_memo[key] = ("cache_differs", None)
            else:
                new = fixed_find(items)
                if not new:
                    _ann_memo[key] = ("fixed_not_found", None)
                else:
                    lo = S3.parse_amount(new.get("thstrm_amount")); pv = S3.parse_amount(new.get("frmtrm_amount"))
                    _ann_memo[key] = ("ok", dict(latest=S3.amount_to_억(lo), prev=S3.amount_to_억(pv), yoy=S3.calculate_yoy(lo, pv),
                                                 old_latest=S3.amount_to_억(S3.parse_amount(old.get("thstrm_amount")))))
    st, v = _ann_memo[key]
    if st == "ok" and stored_latest is not None and v["old_latest"] is not None and abs(v["old_latest"] - stored_latest) > 0.051:
        return "cache_amount_differs", None
    return st, v


def resolve_q(corp, q_period, fs, api):
    key = (corp, q_period, fs, api)
    if key in _q_memo:
        return _q_memo[key]
    try:
        yr, per = str(q_period).split()
    except Exception:
        _q_memo[key] = ("bad_period", None); return _q_memo[key]
    if api == "fnlttSinglAcnt":
        items = cache.get(("fnlttSinglAcnt", corp, yr, REPRT.get(per), None))
        items = S3.filter_items_by_fs(items, fs) if items else None
    else:
        items = cache.get(("fnlttSinglAcntAll", corp, yr, REPRT.get(per), fs))
    if not items:
        _q_memo[key] = ("no_cache", None)
    else:
        old = S3.find_operating_profit(items)
        if not old or old.get("account_id") != NON:
            _q_memo[key] = ("cache_differs", None)
        else:
            new = fixed_find(items)
            res = S3._quarterly_from_op(new, int(yr), per, fs, api) if new else None
            if not new:
                _q_memo[key] = ("fixed_not_found", None)
            elif not res:
                _q_memo[key] = ("fixed_amount_missing", None)
            else:
                _q_memo[key] = ("ok", dict(yoy=res["quarterly_yoy_%"], latest=res["q_latest_억"], basis=res["q_basis"]))
    return _q_memo[key]


def correct(df):
    """보관 CSV(또는 stage3 행) df 에 고친 값 열을 붙인다. 돌려주는 것: (새 df, 행별 상태 Series)."""
    d = df.copy()
    state = pd.Series("clean", index=d.index, dtype=object)
    am = d["annual_op_account_id"].astype(str).eq(NON); qm = d["q_op_account_id"].astype(str).eq(NON)
    for i in d.index[am | qm]:
        r = d.loc[i]; corp = _corp(r["corp_code"]); done, need = 0, 0
        ay = _f(r["annual_yoy_%"]); alat = _f(r["annual_latest_억"]); qy = _f(r["quarterly_yoy_%"])
        if am[i]:
            need += 1
            st, v = resolve_annual(corp, int(float(r["annual_year"])), str(r["annual_fs_div"]), alat)
            if st == "ok":
                done += 1; ay, alat = v["yoy"], v["latest"]
        if qm[i]:
            need += 1
            st, v = resolve_q(corp, r["q_period"], str(r["q_fs_div"]), str(r["q_source_api"]))
            if st == "ok":
                done += 1; qy = v["yoy"]
        state[i] = "full" if done == need else ("partial" if done else "none")
        if done == 0:
            continue
        pat, fund = S3.classify_pattern(ay, qy)
        osc, opat, ratio, _g = S3.calculate_ocf_score(alat, _f(r["ocf_latest_억"]), sector=r.get("sector"))
        d.at[i, "annual_yoy_%"] = np.nan if ay is None else ay
        d.at[i, "annual_latest_억"] = np.nan if alat is None else alat
        d.at[i, "quarterly_yoy_%"] = np.nan if qy is None else qy
        d.at[i, "earnings_pattern"] = pat; d.at[i, "fundamental_score"] = fund
        d.at[i, "ocf_pattern"] = opat; d.at[i, "ocf_score"] = osc
        d.at[i, "ocf_to_op_ratio"] = np.nan if ratio is None else ratio
    return d, state


def v3_score(df, spec):
    """v3_rescore.rescore 의 합산·제외 부분을 보관 CSV 의 성분(밸류·반전·수급·과매도는 그날 값 그대로)으로 다시 낸다.
    옮겨 적은 계산 — 운영 코드와 같은지는 아래 '재현' 줄(보관 CSV 의 final_score_v3 와 비교)로 확인한다."""
    d = df.copy().reset_index(drop=True)
    w = spec["w"]
    d["quality_score"] = V3.quality_score(d); d["turnaround_score"] = V3.turnaround_score(d)
    fk = V3._flag(d["falling_knife"]); risk = d["risk_level"].astype(str)
    hard = d["ocf_pattern"].isin(["이중적자"]); soft = d["ocf_pattern"].isin(["밸류트랩의심"])
    pen = (risk == "주의").astype(int) * spec["penalty_caution"] + soft.astype(int) * spec["penalty_soft_trap"]
    main = ~((risk == "주의") | (risk == "위험") | fk | hard | soft)
    liq = pd.Series(False, index=d.index)
    if spec.get("liquidity_cap_median", False):
        a = V3._num(d["amt_avg_1m_억"]); liq = ~(a <= a.median()); main = main & ~liq
    d["main_candidate"] = main
    fs = (d["value_score"] * w["value"] + d["quality_score"] * w["quality"] + d["turnaround_score"] * w["turnaround"]
          + d["reversal_score"] * w["reversal"] + d["supply_score_v2"] * w["supply"] + d["oversold_component"] * w["oversold"] + pen)
    d["final_score_v3"] = fs.round(1)
    hx = (risk == "위험") | fk | hard
    d.loc[hx, "final_score_v3"] = -999; d.loc[liq, "final_score_v3"] = -999
    d["grade"] = V3.grade(d, spec); d["bucket"] = V3.bucket(d, spec)
    return d


def topn(d, n):
    x = d[d["final_score_v3"] > -999].sort_values(["final_score_v3", "ticker"], ascending=[False, True]).head(n)
    return list(x["ticker"])


def spearman(a, b):
    ra, rb = pd.Series(a).rank(), pd.Series(b).rank()
    if ra.std() == 0 or rb.std() == 0:
        return np.nan
    return float(np.corrcoef(ra, rb)[0, 1])


# ---------------------------------------------------------------- 2. v3 다시 계산
rows = []; aff_slots = []
for model, adir, pat in (("v30", "v3_archive", "v3_*_*.csv"), ("v32a", "v32a_archive", "v32a_*_*.csv")):
    spec = V3.MODELS[model]
    for p in sorted(glob.glob(os.path.join(ROOT, adir, pat))):
        st = os.path.basename(p)[:-4].split("_"); rid, mkt = st[-1], st[-2]
        a = pd.read_csv(p, dtype={"ticker": str, "corp_code": str}, encoding="utf-8-sig")
        if a.empty or "annual_op_account_id" not in a.columns:
            continue
        a["ticker"] = a["ticker"].str.zfill(6)
        a = a.sort_values("ticker").reset_index(drop=True)
        old = v3_score(a, spec)
        repro = float((np.abs(old["final_score_v3"] - a["final_score_v3"]) < 0.051).mean())
        c, state = correct(a)
        new = v3_score(c, spec)
        am = a["annual_op_account_id"].astype(str).eq(NON); qm = a["q_op_account_id"].astype(str).eq(NON)
        dlt = (new["final_score_v3"] - old["final_score_v3"])
        chg = dlt.abs() > 0.051
        both = (old["final_score_v3"] > -999) & (new["final_score_v3"] > -999)
        t10o, t10n, t20o, t20n = topn(old, 10), topn(new, 10), topn(old, 20), topn(new, 20)
        misset = set(a.loc[am | qm, "ticker"])
        rows.append(dict(
            model=model, run_id=rid, market=mkt, n=len(a), repro_archive=round(repro, 4),
            n_annual_mis=int(am.sum()), n_q_mis=int(qm.sum()), n_any_mis=int((am | qm).sum()),
            n_full=int((state == "full").sum()), n_partial=int((state == "partial").sum()), n_none=int((state == "none").sum()),
            n_pattern_chg=int((old["earnings_pattern"] != new["earnings_pattern"]).sum()),
            n_ocfpat_chg=int((old["ocf_pattern"] != new["ocf_pattern"]).sum()),
            n_score_chg=int(chg.sum()), max_abs_delta=float(dlt[both].abs().max()) if both.any() else 0.0,
            med_abs_delta_changed=float(dlt[both & chg].abs().median()) if (both & chg).any() else 0.0,
            n_excl_out=int(((old["final_score_v3"] == -999) & (new["final_score_v3"] > -999)).sum()),
            n_excl_in=int(((old["final_score_v3"] > -999) & (new["final_score_v3"] == -999)).sum()),
            n_main_in=int((~old["main_candidate"] & new["main_candidate"]).sum()),
            n_main_out=int((old["main_candidate"] & ~new["main_candidate"]).sum()),
            n_buy_old=int((old["bucket"] == "BUY").sum()), n_buy_new=int((new["bucket"] == "BUY").sum()),
            n_bucket_chg=int((old["bucket"] != new["bucket"]).sum()), n_grade_chg=int((old["grade"] != new["grade"]).sum()),
            rho_all=round(spearman(old["final_score_v3"], new["final_score_v3"]), 5),
            rho_scored=round(spearman(old.loc[both, "final_score_v3"], new.loc[both, "final_score_v3"]), 5) if both.sum() > 2 else np.nan,
            top10_replaced=len(set(t10o) - set(t10n)), top20_replaced=len(set(t20o) - set(t20n)),
            top10_mis_old=len(set(t10o) & misset), top20_mis_old=len(set(t20o) & misset),
            top10_size=len(t10o)))
        for t in set(t10o) & misset:
            aff_slots.append((model, rid, mkt, t))
R = pd.DataFrame(rows)
R.to_csv(os.path.join(OUT, "v3_rank_impact_by_cell.csv"), index=False, encoding="utf-8-sig")

WIN = [("v30", "20260602", "20260807", "v30 1차 창 무렵(6/02~8/07 — 판정 8/09)"),
       ("v30", "20260810", "20261016", "v30 2차 창 무렵(8/10~10/16 — 판정 10/18)"),
       ("v30", "20261019", "20261130", "v30 10/19~11/30"),
       ("v30", "20261201", "20261222", "v30 12/01~12/22(분기 = 2026 Q3 — 캐시로 거의 다 고쳐 봄)"),
       ("v30", "20261026", "20261221", "v30 · v32a 판정 창(10/26~12/21)"),
       ("v32a", "20261026", "20261221", "v32a 판정 창(10/26~12/21)"),
       ("v32a", "20261201", "20261222", "v32a 12/01~12/22")]
summ = []
print("\n== 2. v3 순위 영향 (칸 = run × 시장)")
for model, a0, a1, lab in WIN:
    x = R[(R.model == model) & (R.run_id >= a0) & (R.run_id <= a1)]
    if x.empty:
        continue
    s = dict(label=lab, cells=len(x), runs=x.run_id.nunique(), rows=int(x.n.sum()),
             repro_archive=round(float((x.repro_archive * x.n).sum() / x.n.sum()), 4),
             mis_rows=int(x.n_any_mis.sum()), mis_share=round(float(x.n_any_mis.sum() / x.n.sum()), 4),
             resolved_full=int(x.n_full.sum()), resolved_partial=int(x.n_partial.sum()), unresolved=int(x.n_none.sum()),
             score_chg_rows=int(x.n_score_chg.sum()), score_chg_share=round(float(x.n_score_chg.sum() / x.n.sum()), 4),
             med_abs_delta=round(float(x.med_abs_delta_changed[x.n_score_chg > 0].median()), 2) if (x.n_score_chg > 0).any() else 0,
             max_abs_delta=round(float(x.max_abs_delta.max()), 1),
             rho_all_mean=round(float(x.rho_all.mean()), 4), rho_all_min=round(float(x.rho_all.min()), 4),
             rho_scored_mean=round(float(x.rho_scored.mean()), 4), rho_scored_min=round(float(x.rho_scored.min()), 4),
             top10_replaced_mean=round(float(x.top10_replaced.mean()), 3), top10_replaced_max=int(x.top10_replaced.max()),
             top10_cells_changed=int((x.top10_replaced > 0).sum()),
             top10_slots=int(x.top10_size.sum()), top10_slots_replaced=int(x.top10_replaced.sum()), top10_slots_mis=int(x.top10_mis_old.sum()),
             top20_replaced_mean=round(float(x.top20_replaced.mean()), 3), top20_replaced_max=int(x.top20_replaced.max()),
             excl_out=int(x.n_excl_out.sum()), excl_in=int(x.n_excl_in.sum()),
             main_in=int(x.n_main_in.sum()), main_out=int(x.n_main_out.sum()),
             bucket_chg=int(x.n_bucket_chg.sum()), buy_old=int(x.n_buy_old.sum()), buy_new=int(x.n_buy_new.sum()))
    summ.append(s)
    print("  ", json.dumps(s, ensure_ascii=False))
pd.DataFrame(summ).to_csv(os.path.join(OUT, "v3_rank_impact_summary.csv"), index=False, encoding="utf-8-sig")

last = R[R.run_id == R.run_id.max()]
print("\n   최신 run", R.run_id.max(), ":")
print(last[["model", "market", "n", "n_any_mis", "n_full", "n_score_chg", "rho_all", "rho_scored", "top10_replaced", "top20_replaced",
            "n_excl_out", "n_excl_in", "n_main_in", "n_main_out", "n_bucket_chg"]].to_string(index=False))
print("\n   고쳐 보지 못한 까닭(연간):", collections.Counter(v[0] for v in _ann_memo.values()))
print("   고쳐 보지 못한 까닭(분기):", collections.Counter(v[0] for v in _q_memo.values()))
print("   옛 상위 10 에 오독 종목이 든 칸(모델·run·시장·종목):", len(aff_slots), "· 종목 수", len({s[3] for s in aff_slots}))

# ---------------------------------------------------------------- 3. stage3_final 전체(패턴 재현 확인 + 옛 점수 final_score)
h = sqlite3.connect(f"file:{os.path.join(ROOT, 'history.db')}?mode=ro", uri=True)
cols = ['run_id', 'market', 'ticker', 'name', 'sector', 'corp_code', 'annual_year', '"annual_latest_억"', '"annual_yoy_%"', 'annual_fs_div',
        'annual_op_account_id', '"ocf_latest_억"', 'q_period', '"quarterly_yoy_%"', 'q_fs_div', 'q_source_api', 'q_op_account_id',
        'earnings_pattern', 'fundamental_score', 'ocf_score', 'ocf_pattern', 'ocf_to_op_ratio', 'final_score']
s3 = pd.read_sql(f"select {','.join(cols)} from stage3_final", h)
am = s3.annual_op_account_id.astype(str).eq(NON); qm = s3.q_op_account_id.astype(str).eq(NON)
print("\n== 3. stage3_final 전체", len(s3), "행 · run", s3.run_id.nunique())
print("   연간 오독 행", int(am.sum()), "종목", s3[am].ticker.nunique(), "· 분기 오독 행", int(qm.sum()), "종목", s3[qm].ticker.nunique(),
      "· 둘 중 하나", int((am | qm).sum()), "종목", s3[am | qm].ticker.nunique(), "· 둘 다", int((am & qm).sum()))
x = s3[am | qm]
# 옛 입력으로 운영 함수가 저장된 패턴을 돌려주는지(함수 사용법 확인)
ok1 = ok2 = 0
for _, r in x.iterrows():
    p_, f_ = S3.classify_pattern(_f(r["annual_yoy_%"]), _f(r["quarterly_yoy_%"]))
    o_ = S3.calculate_ocf_score(_f(r["annual_latest_억"]), _f(r["ocf_latest_억"]), sector=r["sector"])
    ok1 += (p_ == r["earnings_pattern"]); ok2 += (o_[1] == r["ocf_pattern"])
print("   옛 입력 → 저장된 패턴 재현: 실적 패턴", ok1, "/", len(x), "· 현금흐름 패턴", ok2, "/", len(x))
c3, st3 = correct(x)
print("   고쳐 본 상태:", st3.value_counts().to_dict())
res = c3[st3 != "none"]; base = x.loc[res.index]
print("   (고쳐 본", len(res), "행 중) 실적 패턴이 바뀜", int((res.earnings_pattern != base.earnings_pattern).sum()),
      "· 현금흐름 패턴이 바뀜", int((res.ocf_pattern != base.ocf_pattern).sum()),
      "· 옛 점수(final_score) 재료가 바뀜", int(((res.fundamental_score != base.fundamental_score) | (res.ocf_score != base.ocf_score)).sum()))
tr = pd.crosstab(base.ocf_pattern, res.ocf_pattern); tr.to_csv(os.path.join(OUT, "ocf_pattern_transition.csv"), encoding="utf-8-sig")
te = pd.crosstab(base.earnings_pattern, res.earnings_pattern); te.to_csv(os.path.join(OUT, "earnings_pattern_transition.csv"), encoding="utf-8-sig")
print("   현금흐름 패턴 옮겨 감(행=옛 · 열=새):\n", tr.to_string())
print("   실적 패턴 옮겨 감(행=옛 · 열=새):\n", te.to_string())
by = x.assign(state=st3).groupby(x.run_id.str[:6]).agg(rows=("ticker", "size"), tickers=("ticker", "nunique"),
                                                        full=("state", lambda s: int((s == "full").sum())),
                                                        partial=("state", lambda s: int((s == "partial").sum())),
                                                        none=("state", lambda s: int((s == "none").sum())))
tot = s3.groupby(s3.run_id.str[:6]).size().rename("all_rows")
by = by.join(tot); by["share"] = (by.rows / by.all_rows).round(4)
by.to_csv(os.path.join(OUT, "stage3_misread_by_month.csv"), encoding="utf-8-sig")
print("   달별:\n", by.to_string())
lst = x.groupby(["ticker", "name"]).agg(rows=("run_id", "size"), first=("run_id", "min"), last=("run_id", "max")).reset_index().sort_values("rows", ascending=False)
lst.to_csv(os.path.join(OUT, "misread_tickers.csv"), index=False, encoding="utf-8-sig")

# ---------------------------------------------------------------- 4. 대형 quality_gate (점수 ls_t1 은 이 열을 쓰지 않는다 — 개수만)
lg = pd.read_sql("select run_id, ticker, marcap_rank, ocf_to_op_ratio, quality_gate, stage3_src_run from large_final", h)
lg["ticker"] = lg.ticker.astype(str).str.zfill(6)
src = x.assign(state=st3.values, ratio_new=c3["ocf_to_op_ratio"].values)[["run_id", "ticker", "state", "ratio_new", "annual_op_account_id"]]
src = src[src.annual_op_account_id.astype(str).eq(NON)].rename(columns={"run_id": "stage3_src_run"})
m = lg.merge(src, on=["stage3_src_run", "ticker"], how="inner")
print("\n== 4. 대형 large_final", len(lg), "행 · run", lg.run_id.nunique(), "— 품질 게이트의 재료(OCF÷영업이익)가 연간 오독 행에서 온 것:", len(m), "행 · 종목", m.ticker.nunique(),
      "· run 당 평균", round(len(m) / lg.run_id.nunique(), 1))
mm = m[m.state.isin(["full", "partial"])].copy()
rn = pd.to_numeric(mm.ratio_new, errors="coerce")
gate_new = ((rn >= 0.7) & (rn <= 5.0)).astype(float).where(rn.notna())
g_old = mm.quality_gate
flip = ~((gate_new == g_old) | (gate_new.isna() & g_old.isna()))
print("   고쳐 본", len(mm), "행 중 게이트 값이 달라지는 행", int(flip.sum()),
      "(통과→미통과", int(((g_old == 1) & (gate_new == 0)).sum()), "· 미통과→통과", int(((g_old == 0) & (gate_new == 1)).sum()),
      "· 값↔자료없음", int((g_old.isna() != gate_new.isna()).sum()), ")")
lr = lg.run_id.max(); ml = m[m.run_id == lr]
print("   최신 run", lr, ": 유니버스", int((lg.run_id == lr).sum()), "행 중 오독 재료", len(ml), "행")
json.dump(dict(summary=summ, cache=dict((str(k), v) for k, v in cstat.items())), open(os.path.join(OUT, "issue8_summary.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("\ndone →", OUT)
