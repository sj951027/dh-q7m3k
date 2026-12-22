# -*- coding: utf-8 -*-
"""이슈 #9~#13 — 읽기 전용 크기 재기(개수·행 수만 · 수익 안 붙임).
실행: python -X utf8 research/issue_impact_audit_20261222/s3_issues_9_13.py
"""
import os, re, glob, sqlite3, collections
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(HERE, "out"); os.makedirs(OUT, exist_ok=True)
h = sqlite3.connect(f"file:{os.path.join(ROOT, 'history.db')}?mode=ro", uri=True)
o = sqlite3.connect(f"file:{os.path.abspath(os.path.join(ROOT, '..', 'dh-q7m3k-data', 'ohlcv.db'))}?mode=ro", uri=True)

# ------------------------------------------------------------------ #9 신용잔고
print("== #9 short_flows")
cols = [r[1] for r in o.execute("pragma table_info(short_flows)")]
print("   열:", cols)
sf = pd.read_sql("select date, count(*) n, sum(credit_bal_rate is not null) n_credit, sum(short_vol_ratio is not null) n_short from short_flows group by date order by date", o)
sf.to_csv(os.path.join(OUT, "i9_short_flows_by_date.csv"), index=False)
print("   날짜", len(sf), sf.date.min(), "~", sf.date.max(), "· 행", int(sf.n.sum()), "· 신용 값 있는 행", int(sf.n_credit.sum()))
big = sf[sf.n_credit >= 1000]
print("   신용이 1,000종목 넘게 있는 날:", len(big), "개", (big.date.min(), big.date.max()) if len(big) else "")
post = sf[sf.date >= "20260923"]
lost = post[post.n_credit < 1000]
print("   9/23 이후 거래일", len(post), "· 그중 신용이 1,000종목 미만인 날", len(lost), "· 그 날들의 (공매도 값 있는 행 − 신용 값 있는 행) 합 =", int((lost.n_short - lost.n_credit).sum()), "(지워진 행의 어림 — 그날 실제로 신용이 있었는지는 지금 DB 로는 못 본다)")
print("   가장 최근 10일:", sf.tail(10)[["date", "n", "n_credit"]].values.tolist())
print("   신용 창 바로 앞 5일:", sf[sf.date < big.date.min()].tail(5)[["date", "n", "n_credit"]].values.tolist() if len(big) else "")
print("   wu_scores(sv_b) run:", h.execute("select min(run_id),max(run_id),count(distinct run_id),count(*) from wu_scores where model_id='sv_b'").fetchall())

# ------------------------------------------------------------------ #10 단절 33종목
print("\n== #10 본 표 단절")
rows = o.execute("select ticker,date,close,change_pct from daily_ohlcv where date>='20260501' order by ticker,date").fetchall()
prev = {}; breaks = []
for t, d, c, chg in rows:
    p = prev.get(t)
    if p and p > 0 and c and c > 0 and chg is not None:
        imp = (c / p - 1) * 100; cg = chg * 100
        if abs(imp - cg) > 1.5:
            breaks.append((t, d, round(imp, 1), round(cg, 1)))
    prev[t] = c
ticks = sorted({b[0] for b in breaks}); bigset = {b[0] for b in breaks if abs(b[2] - b[3]) > 10}
print("   단절 자리", len(breaks), "· 종목", len(ticks), "(10%p 넘게", len(bigset), "· 1.5~10%p 만", len(set(ticks) - bigset), ")")
pd.DataFrame(breaks, columns=["ticker", "date", "implied_pct", "change_pct"]).to_csv(os.path.join(OUT, "i10_breaks.csv"), index=False)
qm = ",".join("?" * len(ticks))
print("   재적재하면 다시 쓰이는 daily_ohlcv 행:", o.execute(f"select count(*), min(date), max(date) from daily_ohlcv where ticker in ({qm})", ticks).fetchall(),
      "· 표 전체", o.execute("select count(*) from daily_ohlcv").fetchone()[0])
bd = collections.defaultdict(list)
for b in breaks:
    bd[b[0]].append(b[1])
# 각 표에서 단절 종목이 든 행(단절일 이후 252거래일 안이면 60~252일 창 값이 틀어질 수 있는 범위 — 여기선 '단절일 이후 run' 으로 센다)
dates = [r[0] for r in o.execute("select distinct date from daily_ohlcv order by date")]
for tbl, extra in (("stage1_oversold", ""), ("stage3_final", ""), ("v3_scores", " and model_id='v30'"), ("v3_scores", " and model_id='v32a'"),
                   ("lowvol_scores", " and model_id='lv_b'"), ("lowvol_scores", " and model_id='lv_e'"),
                   ("wu_scores", " and model_id='sv_a'"), ("wu_scores", " and model_id='le_a'"), ("large_final", ""), ("lead_picks", "")):
    try:
        cs = [r[1] for r in h.execute(f"pragma table_info({tbl})")]
        rc = "run_id" if "run_id" in cs else ("anchor" if "anchor" in cs else cs[0])
        q = pd.read_sql(f"select {rc} as run_id, ticker from {tbl} where ticker in ({qm}){extra}", h, params=ticks)
        q["ticker"] = q.ticker.astype(str).str.zfill(6)
        after = q[[str(r) >= min(bd[t]) for r, t in zip(q.run_id, q.ticker)]]
        tot = h.execute(f"select count(*) from {tbl} where 1=1{extra}").fetchone()[0]
        print(f"   {tbl}{extra}: 단절 종목 행 {len(q)} (단절일 이후 run 의 행 {len(after)} · 종목 {after.ticker.nunique()}) / 표 {tot}")
    except Exception as e:
        print("   ", tbl, extra, "ERR", str(e)[:80])


def top10_slots(tbl, col, model, lo, hi, desc=True):
    q = pd.read_sql(f"select run_id, market, ticker, {col} as s from {tbl} where model_id=? and run_id>=? and run_id<=?", h, params=(model, lo, hi))
    q["ticker"] = q.ticker.astype(str).str.zfill(6); q["market"] = q.market.str.lower()
    if tbl == "v3_scores":
        q = q[q.s > -999]
    q = q.sort_values(["s", "ticker"], ascending=[not desc, True])
    top = q.groupby(["run_id", "market"]).head(10)
    hit = top[top.ticker.isin(ticks)]
    if hit.empty:
        return len(top), 0, 0, []
    hit_after = hit[[str(r) >= min(bd[t]) for r, t in zip(hit.run_id, hit.ticker)]]
    return len(top), len(hit), len(hit_after), sorted(hit_after.ticker.unique())


for lab, a in (("v30 전체(6/02~12/22)", ("v3_scores", "final_score_v3", "v30", "20260602", "20261222")),
               ("v32a 창(10/26~12/21)", ("v3_scores", "final_score_v3", "v32a", "20261026", "20261221")),
               ("lv_b 전체", ("lowvol_scores", "lowvol_score", "lv_b", "20260101", "20261222")),
               ("lv_e 1차 창까지(~11/03)", ("lowvol_scores", "lowvol_score", "lv_e", "20260101", "20261103")),
               ("lv_e 2차 창(11/04~12/22 — 개수만)", ("lowvol_scores", "lowvol_score", "lv_e", "20261104", "20261222"))):
    n, k, ka, tk = top10_slots(*a)
    print(f"   상위 10 칸 — {lab}: 칸 {n} · 단절 종목이 든 칸 {k} · 그중 단절일 이후 {ka} · 종목 {tk}")
lg = pd.read_sql(f"select run_id, ticker from large_final where ticker in ({qm})", h, params=ticks)
print("   large_final 에 든 단절 종목:", sorted(lg.ticker.astype(str).str.zfill(6).unique()), "· 행", len(lg))

# ------------------------------------------------------------------ #11 · #13 로그
print("\n== #11 수급 수집 실패(로그)")
pat_prog = re.compile(r"\[(\d+)/(\d+)\].*실패 (\d+)")
pat_hold = re.compile(r"최신 수급일 보유 종목 (\d+)% < 90%")
pat_rc = re.compile(r"종료 코드 (-?\d+)")
r11 = []; r13 = []
for f in sorted(glob.glob(os.path.join(ROOT, "logs", "*_run_*.log"))):
    name = os.path.basename(f)
    if "SKIPPED" in name:
        continue
    try:
        lines = open(f, encoding="utf-8", errors="replace").read().splitlines()
    except Exception:
        continue
    finals = []; hold = None
    for i, ln in enumerate(lines):
        m = pat_prog.search(ln)
        if m and m.group(1) == m.group(2):
            finals.append((int(m.group(2)), int(m.group(3))))
        m = pat_hold.search(ln)
        if m:
            hold = int(m.group(1))
        m = pat_rc.search(ln)
        if m and m.group(1) != "0":
            r13.append((name, i + 1, ln.strip()[:160]))
    ok_line = any("이상 없음" in ln for ln in lines)
    for tot, fail in finals:
        r11.append(dict(log=name, total=tot, fail=fail, share=round(fail / tot, 4) if tot else 0, hold_warn=hold, said_ok=ok_line))
d11 = pd.DataFrame(r11); d11.to_csv(os.path.join(OUT, "i11_kis_fail_by_log.csv"), index=False, encoding="utf-8-sig")
print("   로그", d11.log.nunique(), "개 · 단계 끝 줄", len(d11))
bad = d11[d11.share > 0.05]
print("   실패 5% 넘는 단계:", len(bad), "· 로그", bad.log.nunique())
print(bad.to_string(index=False))
print("   '보유 < 90%' 경고가 찍힌 로그:", sorted(d11[d11.hold_warn.notna()].log.unique()))
print("   실패 비율 분포(단계 끝 줄): 0% ", int((d11.share == 0).sum()), "· 0~1%", int(((d11.share > 0) & (d11.share <= 0.01)).sum()),
      "· 1~5%", int(((d11.share > 0.01) & (d11.share <= 0.05)).sum()), "· 5% 초과", int((d11.share > 0.05).sum()))

print("\n== #13 안쪽 단계 종료 코드(로그)")
d13 = pd.DataFrame(r13, columns=["log", "line", "text"]); d13.to_csv(os.path.join(OUT, "i13_nonzero_exit.csv"), index=False, encoding="utf-8-sig")
print("   0 이 아닌 종료 코드 줄", len(d13), "· 로그", d13.log.nunique() if len(d13) else 0)
if len(d13):
    d13["step"] = d13.text.str.extract(r"(\S+\.py|\d+\.\d+단계[^:：]*)")[0]
    print(d13.groupby("text").size().sort_values(ascending=False).head(15).to_string())
    print("   로그 목록:", sorted(d13.log.unique()))

# ------------------------------------------------------------------ #12 성적표 — 본 표에 없는 뽑힘
print("\n== #12 상위 10 뽑힘 중 본 표에 시세가 없는 것(개수만)")
main_t = {r[0] for r in o.execute("select distinct ticker from daily_ohlcv")}
extra_t = {r[0] for r in o.execute("select distinct ticker from daily_ohlcv_extra")}
print("   본 표 종목", len(main_t), "· 보충표 종목", len(extra_t), "· 겹침", len(main_t & extra_t))
for tbl, col, model in (("lowvol_scores", "lowvol_score", "lv_b"), ("lowvol_scores", "lowvol_score", "lv_e"), ("lowvol_scores", "lowvol_score", "lv_a"),
                        ("v3_scores", "final_score_v3", "v30"), ("v3_scores", "final_score_v3", "v32a"),
                        ("wu_scores", "wu_score", "sv_a"), ("wu_scores", "wu_score", "le_a")):
    q = pd.read_sql(f"select run_id, market, ticker, {col} as s from {tbl} where model_id=?", h, params=(model,))
    q["ticker"] = q.ticker.astype(str).str.zfill(6); q["market"] = q.market.str.lower()
    if tbl == "v3_scores":
        q = q[q.s > -999]
    top = q.sort_values(["s", "ticker"], ascending=[False, True]).groupby(["run_id", "market"]).head(10)
    miss = top[~top.ticker.isin(main_t)]
    inx = miss[miss.ticker.isin(extra_t)]
    cells = top.groupby(["run_id", "market"]).size().shape[0]
    mc = miss.groupby(["run_id", "market"]).size()
    print(f"   {model}: 뽑힘 {len(top)}(칸 {cells}) · 본 표에 없음 {len(miss)} ({len(miss)/max(len(top),1):.1%}) · 그중 보충표에 있음 {len(inx)} · 시장별 {miss.market.value_counts().to_dict()}"
          f" · 빠지는 칸 {len(mc)} · 한 칸 최대 {int(mc.max()) if len(mc) else 0} · 5개 미만으로 줄어 버려지는 칸 {int((10 - mc > 0).sum() - (10 - mc >= 5).sum()) if len(mc) else 0}")
print("\ndone")
