# -*- coding: utf-8 -*-
"""동결 점수 재현 불가의 원인 조사 (2026-11-29) — 메모 RESEARCH_frozen_repro_cause_20261129.md
전부 읽기 전용. 진짜 history.db·ohlcv.db 는 mode=ro 로만 열고, --full 재적재는 작업 폴더의 사본에서만 돈다.
쓰는 법: python research/frozen_repro_cause_20261129.py a|b|c|d|e   (a 먼저 — b·e 는 a 가 만든 full_cmp.pkl 을 읽는다)
작업 폴더 = 환경변수 FROZEN_REPRO_WORK(없으면 시스템 임시 폴더) — 사본 574MB + 풀어 놓은 백업 약 1.4GB 가 생기니 끝나면 지운다.
백업 폴더 = 환경변수 SCREENER_BACKUP_DIR (c·d 단계에만 필요 — history_YYYYMMDD.db.gz · ohlcv_full_YYYYMMDD.db.gz).
단계: a 사본에서 --full → 원본과 행 대조 · b 다른 행의 모양 · c 시세 DB 백업 대 지금 · d 8/24 ROE·stage3 백업 대조 · e 로그인 실패일·가치 칸·어림 순위 상관."""
import os, sys, tempfile
WORK = os.environ.get("FROZEN_REPRO_WORK") or os.path.join(tempfile.gettempdir(), "frozen_repro_20261129")
os.makedirs(WORK, exist_ok=True)
BACKUP = os.environ.get("SCREENER_BACKUP_DIR", "")
STEP = sys.argv[1] if len(sys.argv) > 1 else ""

if STEP == "a":
    # K45 '--full 차이' 원인 찾기 A: 사본 DB 에서 --full 재적재 → 원본 동결 점수와 행 단위 대조. 원본은 읽기 전용.
    import os, shutil, sqlite3, sys, time
    import numpy as np, pandas as pd
    R = r"C:\Users\SAMSUNG\Documents\GitHub\dh-q7m3k"
    S = WORK
    SRC = os.path.join(R, "history.db"); CP = os.path.join(S, "hist_copy.db")
    t0 = time.time()
    if not os.path.exists(CP):
        src = sqlite3.connect("file:" + SRC.replace("\\", "/") + "?mode=ro", uri=True)
        dst = sqlite3.connect(CP); src.backup(dst); dst.close(); src.close()
        print(f"사본 만듦 {os.path.getsize(CP)/1e6:.0f}MB · {time.time()-t0:.0f}s")
    old = pd.read_sql("SELECT run_id, market, ticker, model_id, lowvol_score, n_universe, frozen_at FROM lowvol_scores",
                      sqlite3.connect("file:" + SRC.replace("\\", "/") + "?mode=ro", uri=True))
    os.chdir(R); sys.path.insert(0, R)
    import lowvol_score as lv
    lv.DB = CP; lv.OHLCV_DB = r"C:\Users\SAMSUNG\Documents\GitHub\dh-q7m3k-data\ohlcv.db"
    lv.run(mode_full=True)
    new = pd.read_sql("SELECT run_id, market, ticker, model_id, lowvol_score, n_universe FROM lowvol_scores", sqlite3.connect(CP))
    key = ["run_id", "market", "ticker", "model_id"]
    for d in (old, new):
        d["run_id"] = d.run_id.astype(str)
    m = old.merge(new, on=key, how="outer", suffixes=("_o", "_n"), indicator=True)
    m.to_pickle(os.path.join(S, "full_cmp.pkl"))
    print("\n행: 원본", len(old), "· 재적재", len(new), "· 양쪽", (m._merge == "both").sum(), "· 원본에만", (m._merge == "left_only").sum(), "· 재적재에만", (m._merge == "right_only").sum())
    b = m[m._merge == "both"].copy()
    b["d"] = (b.lowvol_score_n - b.lowvol_score_o)
    b["diff"] = b.d.abs() > 1e-9
    b["nuni_diff"] = b.n_universe_o != b.n_universe_n
    print("점수 다른 행", int(b["diff"].sum()), "· run", b[b["diff"]].run_id.nunique(), "· 유니버스 크기(n_universe)까지 다른 행", int((b["diff"] & b.nuni_diff).sum()), "· 점수는 같은데 n_universe 만 다른 행", int((~b["diff"] & b.nuni_diff).sum()))
    print("\n== 모델별")
    g = b.groupby("model_id").agg(행=("diff", "size"), 다른행=("diff", "sum"), 다른run=("run_id", lambda s: s[b.loc[s.index, "diff"]].nunique()), 전체run=("run_id", "nunique"),
                                  평균절대차=("d", lambda s: s[b.loc[s.index, "diff"]].abs().mean()), 최대절대차=("d", lambda s: s.abs().max()))
    print(g.to_string())
    print("\n== 원본에만/재적재에만 (모델별)")
    print(m[m._merge != "both"].groupby(["_merge", "model_id"], observed=True).size().to_string())
    print("\n== 월별: 다른 행이 있는 run 수 / 전체 run 수 (모델별 다른 행 수)")
    b["ym"] = b.run_id.str[:6]
    rr = b.groupby("ym").apply(lambda x: pd.Series({"run": x.run_id.nunique(), "다른run": x[x["diff"]].run_id.nunique(), **{mm: int(x[(x.model_id == mm) & x["diff"]].shape[0]) for mm in sorted(b.model_id.unique())}}), include_groups=False)
    print(rr.to_string())


if STEP == "b":
    # K45 원인 찾기 B: 다른 행의 모양(어느 run·시장·얼마나) + 8월 하루 + 등록일 전/후.
    import os, sqlite3
    import numpy as np, pandas as pd
    S = WORK
    m = pd.read_pickle(os.path.join(S, "full_cmp.pkl"))
    m["d"] = m.lowvol_score_n - m.lowvol_score_o; m["diff"] = m.d.abs() > 1e-9
    m["fz"] = m.frozen_at.str[:10].str.replace("-", "")
    print("== lv_a·lv_b·sm_a 가 달라진 run")
    x = m[m["diff"] & m.model_id.isin(["lv_a", "lv_b", "sm_a"])]
    print(x.groupby(["run_id", "market", "model_id"]).agg(n=("d", "size"), 평균절대차=("d", lambda s: s.abs().mean()), 동결=("fz", "first")).to_string())
    e = m[m.model_id == "lv_e"].copy()
    print("\n== lv_e: 동결 날짜가 run 날짜와 같은가(같으면 그날 배치가 매긴 것, 다르면 뒤에 한꺼번에 채운 것)")
    e["same_day"] = e.fz == e.run_id
    print(e.groupby("same_day").agg(행=("diff", "size"), 다른행=("diff", "sum"), run=("run_id", "nunique"), 다른run=("run_id", lambda s: s[e.loc[s.index, "diff"]].nunique())).to_string())
    print("동결 날짜별 run 수(위 5):", e.groupby("fz").run_id.nunique().sort_values(ascending=False).head(5).to_dict())
    print("\n== lv_e: 그날 매긴 run 가운데 달라진 것 (run·시장별 — 전체 행/다른 행/최대 절대차)")
    s = e[e.same_day].groupby(["run_id", "market"]).agg(n=("diff", "size"), 다른=("diff", "sum"), 최대=("d", lambda v: v.abs().max()), 중앙=("d", lambda v: v[v.abs() > 1e-9].abs().median())).reset_index()
    s = s[s.다른 > 0]
    print(s.to_string(index=False))
    print("그날 매긴 run", e[e.same_day].run_id.nunique(), "개 중 달라진 run", s.run_id.nunique(), "개 · 다른 행", int(s.다른.sum()))
    # 상위 10 이 바뀌나(판정은 순위 상관이지만 표시·돈 잣대는 상위 10)
    def top10(df, col):
        return set(df.nlargest(10, col).ticker)
    chg = []
    for (rid, mk), g in e[e.same_day].groupby(["run_id", "market"]):
        a, b = top10(g, "lowvol_score_o"), top10(g, "lowvol_score_n")
        if a != b:
            chg.append((rid, mk, len(a - b)))
    print("\n그날 매긴 lv_e 에서 상위 10 구성이 달라지는 (run, 시장):", len(chg), "건", chg[:12])
    r2 = e[e.same_day & (e.run_id >= "20261104")]
    print("\n== lv_e 2차 창(20261104~) 안: run", r2.run_id.nunique(), "· 행", len(r2), "· 다른 행", int(r2["diff"].sum()), "· 다른 run", r2[r2["diff"]].run_id.nunique())
    from scipy.stats import spearmanr
    rows = []
    for (rid, mk), g in r2.groupby(["run_id", "market"]):
        if g["diff"].any():
            rows.append((rid, mk, len(g), int(g["diff"].sum()), spearmanr(g.lowvol_score_o, g.lowvol_score_n)[0]))
    print(pd.DataFrame(rows, columns=["run", "시장", "n", "다른행", "원본↔재계산 순위상관"]).to_string(index=False))


if STEP == "c":
    # K45 원인 찾기 C: 시세 DB 백업본(11/17·11/24)과 지금을 견줘, 지난 날짜의 거래량·주식 수가 나중에 바뀌는지 본다. 전부 읽기 전용(백업은 임시 폴더에 풀어서).
    import gzip, os, shutil, sqlite3, time
    import pandas as pd
    S = WORK
    BK = BACKUP
    NOW = r"C:\Users\SAMSUNG\Documents\GitHub\dh-q7m3k-data\ohlcv.db"
    ro = lambda p: sqlite3.connect("file:" + p.replace("\\", "/") + "?mode=ro", uri=True)
    def unz(name):
        out = os.path.join(S, name[:-3])
        if not os.path.exists(out):
            t = time.time()
            with gzip.open(os.path.join(BK, name), "rb") as f, open(out, "wb") as g:
                shutil.copyfileobj(f, g, 1 << 24)
            print(f"풀기 {name} → {os.path.getsize(out)/1e6:.0f}MB {time.time()-t:.0f}s")
        return out
    cur = pd.read_sql("SELECT ticker, date, volume, shares, close, fetched_at FROM daily_ohlcv WHERE date >= '20260501'", ro(NOW))
    for tag in ("20261117", "20261124"):
        p = unz(f"ohlcv_full_{tag}.db.gz")
        old = pd.read_sql("SELECT ticker, date, volume, shares, close, fetched_at FROM daily_ohlcv WHERE date >= '20260501'", ro(p))
        m = old.merge(cur, on=["ticker", "date"], how="outer", suffixes=("_o", "_n"), indicator=True)
        past = m[m.date <= tag]
        b = past[past._merge == "both"]
        dv = b[(b.volume_o != b.volume_n) & ~(b.volume_o.isna() & b.volume_n.isna())]
        ds = b[(b.shares_o != b.shares_n) & ~(b.shares_o.isna() & b.shares_n.isna())]
        dc = b[(b.close_o != b.close_n) & ~(b.close_o.isna() & b.close_n.isna())]
        print(f"\n===== 백업 {tag} 대 지금 (날짜 20260501~{tag}) — 양쪽 {len(b):,}행 · 지금에만 {int((past._merge=='right_only').sum()):,} · 백업에만 {int((past._merge=='left_only').sum()):,}")
        print(f"거래량 바뀐 행 {len(dv):,}({dv.ticker.nunique()}종목) · 주식 수 바뀐 행 {len(ds):,}({ds.ticker.nunique()}종목) · 종가 바뀐 행 {len(dc):,}({dc.ticker.nunique()}종목) · 다시 받은 행(fetched_at 다름) {int((b.fetched_at_o != b.fetched_at_n).sum()):,}")
        if len(dv):
            print("  거래량 바뀐 날짜 분포(끝 8):", dv.groupby("date").size().tail(8).to_dict())
            ex = dv.assign(r=dv.volume_n / dv.volume_o).sort_values("date").tail(5)[["ticker", "date", "volume_o", "volume_n", "r"]]
            print(ex.to_string(index=False))
        if len(ds):
            print("  주식 수 바뀐 날짜 분포(처음 4·끝 6):", dict(list(ds.groupby("date").size().head(4).items()) + list(ds.groupby("date").size().tail(6).items())))
            g = ds.groupby("ticker").agg(행=("date", "size"), 첫날=("date", "min"), 끝날=("date", "max"), 옛=("shares_o", "last"), 새=("shares_n", "last"))
            g["비"] = g.새 / g.옛
            print("  종목별(행 많은 순 8):"); print(g.sort_values("행", ascending=False).head(8).to_string())
            print("  주식 수 변화 비율 분포:", g.비.describe()[["min", "25%", "50%", "75%", "max"]].round(3).to_dict())
        ro_ = past[past._merge == "right_only"]
        if len(ro_):
            print("  지금에만 있는 행(뒤늦게 채워진 지난 날짜) 날짜 분포(끝 8):", ro_.groupby("date").size().tail(8).to_dict(), "· 종목", ro_.ticker.nunique())


if STEP == "d":
    # K45 원인 찾기 D: ① 8/24 는 ROE 없이 매긴 날인가(ROE 를 비우고 다시 매겨 동결 점수와 맞는지) ② history.db 백업(11/16)과 지금의 stage3_final 을 견줘 지난 run 의 어떤 칸이 바뀌는지.
    import gzip, os, shutil, sqlite3, sys, time
    import numpy as np, pandas as pd
    S = WORK
    R = r"C:\Users\SAMSUNG\Documents\GitHub\dh-q7m3k"
    BK = BACKUP
    ro = lambda p: sqlite3.connect("file:" + p.replace("\\", "/") + "?mode=ro", uri=True)
    con = ro(os.path.join(R, "history.db"))
    os.chdir(R); sys.path.insert(0, R)
    import lowvol_score as lv

    print("== ① run 별 ROE 칸이 찬 비율(8월 중순~말) — stage3_final 지금 값")
    print(pd.read_sql("SELECT run_id, COUNT(*) n, SUM(roe_value IS NOT NULL) roe, SUM(realized_vol IS NOT NULL) rv FROM stage3_final WHERE run_id BETWEEN '20260817' AND '20260831' GROUP BY run_id", con).to_string(index=False))
    def rescore(rid, blank=()):
        df = pd.read_sql(f"SELECT market, run_id, ticker, oversold_score, \"amt_avg_1m_억\", realized_vol, roe_value, \"return_1w_%\" FROM stage3_final WHERE run_id='{rid}'", con)
        for c in blank: df[c] = np.nan
        out = []
        for mk, sub in df.groupby("market"):
            for mid in ("lv_b", "lv_a"):
                u = lv.MODELS[mid]["uni"]
                uni = sub[(sub.oversold_score >= u[0]) & (sub.oversold_score < u[1]) & (sub["amt_avg_1m_억"] >= u[2])].copy()
                if len(uni) < 10: continue
                uni["s"] = lv.score_run(uni, lv.MODELS[mid]["factors"]).values
                out.append(uni.dropna(subset=["s"])[["market", "ticker", "s"]].assign(model_id=mid))
        return pd.concat(out)
    fz = pd.read_sql("SELECT market, ticker, model_id, lowvol_score FROM lowvol_scores WHERE run_id='20260824' AND model_id IN ('lv_a','lv_b')", con)
    for name, blank in (("지금 칸 그대로", ()), ("ROE 를 비우고", ("roe_value",)), ("1주 수익을 비우고", ("return_1w_%",))):
        r = rescore("20260824", blank).merge(fz, on=["market", "ticker", "model_id"], how="outer")
        d = (r.s - r.lowvol_score).abs()
        print(f"8/24 다시 매기기 — {name}: 행 {len(r)} · 동결 점수와 다른 행 {int((d > 1e-9).sum())} · 짝 없는 행 {int(d.isna().sum())}")
    import glob
    print("8/24 로그의 KRX 줄:", [l.strip()[:90] for f in glob.glob(os.path.join(R, "logs", "*20260824*")) for l in open(f, encoding="utf-8", errors="ignore") if "KRX" in l and ("로그인" in l or "실패" in l)][:6] or "로그 없음/줄 없음")

    print("\n== ② history.db 백업 11/16 대 지금 — 지난 run(≤20261116)의 stage3_final 칸이 바뀌었나")
    name = "history_20261116.db.gz"; old_p = os.path.join(S, name[:-3])
    if not os.path.exists(old_p):
        t = time.time()
        with gzip.open(os.path.join(BK, name), "rb") as f, open(old_p, "wb") as g: shutil.copyfileobj(f, g, 1 << 24)
        print(f"풀기 {os.path.getsize(old_p)/1e6:.0f}MB {time.time()-t:.0f}s")
    ocon = ro(old_p)
    cols_now = [r[1] for r in con.execute("PRAGMA table_info(stage3_final)")]; cols_old = [r[1] for r in ocon.execute("PRAGMA table_info(stage3_final)")]
    common = [c for c in cols_now if c in cols_old and c not in ("run_id", "market", "ticker")]
    print("칸 수: 지금", len(cols_now), "· 백업", len(cols_old), "· 백업 뒤 새로 생긴 칸:", [c for c in cols_now if c not in cols_old])
    q = 'SELECT * FROM stage3_final WHERE run_id >= \'20260901\' AND run_id <= \'20261116\''
    a = pd.read_sql(q, ocon); b = pd.read_sql(q, con)
    k = ["run_id", "market", "ticker"]
    m = a.merge(b, on=k, how="outer", suffixes=("_o", "_n"), indicator=True)
    print("행: 백업", len(a), "· 지금", len(b), "· 백업에만", int((m._merge == "left_only").sum()), "· 지금에만", int((m._merge == "right_only").sum()))
    bb = m[m._merge == "both"]
    rows = []
    for c in common:
        x, y = bb[c + "_o"], bb[c + "_n"]
        if pd.api.types.is_numeric_dtype(x) and pd.api.types.is_numeric_dtype(y):
            ne = ~((x == y) | (x.isna() & y.isna()) | ((x - y).abs() < 1e-9))
        else:
            ne = ~((x.astype(str) == y.astype(str)) | (x.isna() & y.isna()))
        if ne.sum():
            rows.append((c, int(ne.sum()), bb.loc[ne, "run_id"].nunique(), int((x.isna() & y.notna())[ne].sum()), bb.loc[ne, "run_id"].min(), bb.loc[ne, "run_id"].max()))
    print(pd.DataFrame(rows, columns=["칸", "바뀐 행", "run 수", "빈칸→값", "첫 run", "끝 run"]).sort_values("바뀐 행", ascending=False).to_string(index=False) if rows else "바뀐 칸 없음")
    lvcols = ["oversold_score", "amt_avg_1m_억", "realized_vol", "roe_value", "return_1w_%", "vs_SMA20_%", "return_1m_%", "vol_1w_vs_1m_ratio"]
    print("lowvol 이 읽는 칸 가운데 바뀐 것:", [r[0] for r in rows if r[0] in lvcols] or "없음")


if STEP == "e":
    # K45 원인 찾기 E: ① KRX 로그인이 실패한 날 전부(로그) ② run 별 ROE·가치 칸 채움 ③ 8/24 의 v3 가치 점수 ④ lv_e 동결 점수 대 재계산 점수의 순위 상관 차(어림 IC).
    import glob, os, re, sqlite3
    import numpy as np, pandas as pd
    from scipy.stats import spearmanr
    S = WORK
    R = r"C:\Users\SAMSUNG\Documents\GitHub\dh-q7m3k"
    ro = lambda p: sqlite3.connect("file:" + p.replace("\\", "/") + "?mode=ro", uri=True)
    con = ro(os.path.join(R, "history.db"))

    print("== ① 로그에서 KRX 로그인 결과(날짜별 마지막 실행 기준)")
    res = {}
    for f in sorted(glob.glob(os.path.join(R, "logs", "*_run_2026*.log"))):
        d = re.search(r"_run_(\d{8})", os.path.basename(f)).group(1)
        txt = open(f, encoding="utf-8", errors="ignore").read()
        ok = "KRX 로그인 성공" in txt or "KRX 로그인 완료" in txt; fail = "KRX 로그인 실패" in txt
        res.setdefault(d, []).append("성공" if ok and not fail else "실패" if fail and not ok else "실패 뒤 성공" if ok and fail else "줄 없음")
    fails = {d: v for d, v in res.items() if any("실패" in x for x in v)}
    print("로그 있는 날", len(res), "(", min(res), "~", max(res), ") · 실패가 찍힌 날:", fails)
    print("'줄 없음'인 날 수:", sum(1 for v in res.values() if all(x == "줄 없음" for x in v)))

    print("\n== ② run 별 ROE 칸 채움 비율이 낮은 run(60% 미만) — stage3_final 지금 값")
    cov = pd.read_sql("SELECT run_id, COUNT(*) n, SUM(roe_value IS NOT NULL) roe, SUM(realized_vol IS NOT NULL) rv FROM stage3_final GROUP BY run_id", con)
    cov["roe_pct"] = (cov.roe / cov.n * 100).round(0)
    print(cov[cov.roe_pct < 60].to_string(index=False))
    print("전체 run", len(cov), "· 9월 이후 run 중 최저 ROE 채움:", cov[cov.run_id >= "20260901"].sort_values("roe_pct").head(3)[["run_id", "n", "roe", "roe_pct"]].values.tolist())

    print("\n== ③ v3_scores 8/24 앞뒤 — 가치 성분이 있었나")
    vc = [r[1] for r in con.execute("PRAGMA table_info(v3_scores)")]
    print("v3_scores 칸:", vc)
    s3 = [r[1] for r in con.execute("PRAGMA table_info(stage3_final)")]
    valc = [c for c in s3 if c.lower() in ("per", "pbr", "value_score", "eps", "bps", "roe_gate") or "value" in c.lower()]
    print("stage3 가치 관련 칸:", valc)
    q = "SELECT run_id, COUNT(*) n, " + ", ".join(f'SUM("{c}" IS NOT NULL) "{c}"' for c in valc) + " FROM stage3_final WHERE run_id IN ('20260821','20260824','20260825','20261120','20261123','20261124') GROUP BY run_id"
    print(pd.read_sql(q, con).to_string(index=False))
    try:
        oc = ro(r"C:\Users\SAMSUNG\Documents\GitHub\dh-q7m3k-data\ohlcv.db")
        print("valuation_daily 날짜별 행:", pd.read_sql("SELECT date, COUNT(*) n FROM valuation_daily WHERE date IN ('20260821','20260824','20260825','20261120','20261123','20261124') GROUP BY date", oc).values.tolist())
    except Exception as e:
        print("valuation_daily 확인 실패:", e)

    print("\n== ④ lv_e: 동결 점수 대 재계산 점수 — 20거래일 뒤 수익과의 순위 상관(어림 — 공식 IC 정의와 다름: 신호일 종가→20거래일 뒤 종가, 시장별 계산 뒤 평균)")
    m = pd.read_pickle(os.path.join(S, "full_cmp.pkl"))
    e = m[(m.model_id == "lv_e") & (m.frozen_at.str[:10].str.replace("-", "") == m.run_id)].copy()
    px = pd.read_sql("SELECT ticker, date, close FROM daily_ohlcv WHERE date >= '20260801'", oc)
    P = px.pivot_table(index="date", columns="ticker", values="close", aggfunc="last").sort_index(); P = P.where(P > 0)
    dates = list(P.index); di = {d: i for i, d in enumerate(dates)}
    rows = []
    for (rid, mk), g in e.groupby(["run_id", "market"]):
        i = di.get(rid)
        if i is None or i + 20 >= len(dates): continue
        f = (P.iloc[i + 20] / P.iloc[i] - 1).reindex(g.ticker).values
        ok = ~np.isnan(f)
        if ok.sum() < 20: continue
        rows.append((rid, mk, spearmanr(g.lowvol_score_o.values[ok], f[ok])[0], spearmanr(g.lowvol_score_n.values[ok], f[ok])[0], int(ok.sum())))
    T = pd.DataFrame(rows, columns=["run", "mkt", "ic_frozen", "ic_recalc", "n"])
    D = T.groupby("run")[["ic_frozen", "ic_recalc"]].mean()
    D["d"] = D.ic_recalc - D.ic_frozen
    rng = np.random.default_rng(7)
    bs = [rng.choice(D.d.values, len(D)).mean() for _ in range(4000)]
    print(f"20일이 끝난 run {len(D)}개({D.index.min()}~{D.index.max()}) · 동결 {D.ic_frozen.mean():+.4f} · 재계산 {D.ic_recalc.mean():+.4f} · 차(재계산−동결) {D.d.mean():+.5f} [{np.percentile(bs,2.5):+.5f}, {np.percentile(bs,97.5):+.5f}] · 가장 큰 하루 차 {D.d.abs().max():.4f}")

