"""Independent P17 reproduction. No project imports; DBs opened mode=ro only.

Written before opening shadow_ops_portfolio.py / out_shadow / Claude values.
python -B -X utf8 research/handoff/code_20261129_ops_adoption_repro.py --write-reply
Without --write-reply prints JSON. Price cutoff is fixed, never today's date.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
CUTOFF = "20261127"
REG = {"lv_b": "20260625", "v30": "20260606"}
MARKETS = ("KOSPI", "KOSDAQ")
DILUTION = ("paid_in", "paid_bonus_mix", "cb", "bw", "eb")
REPLY = Path(__file__).with_name("REPLY_20261129_ops_adoption_repro.md")


def ro(path):
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    conn.execute("PRAGMA query_only=ON")
    return conn


def block_ci(rows, cost=0.0):
    groups = {}
    for r in rows:
        groups.setdefault(r["block"], []).append(r["excess"] - cost)
    if len(groups) < 2:
        return None
    # Draw whole blocks equally, then pool the anchors in the sampled blocks.
    blocks = list(groups.values())
    sums = np.array([sum(b) for b in blocks])
    ns = np.array([len(b) for b in blocks])
    ix = np.random.default_rng(7).integers(0, len(blocks), (4000, len(blocks)))
    values = sums[ix].sum(axis=1) / ns[ix].sum(axis=1)
    return np.quantile(values, [0.0125, 0.9875]).tolist()


def stats(rows, calendar):
    if not rows:
        raise ValueError("No completed anchors")
    origin = min(r["entry_i"] for r in rows)
    rows = [dict(r, block=(r["entry_i"] - origin) // 40) for r in rows]
    groups = {}
    for r in rows:
        groups.setdefault(r["block"], []).append(r)
    blocks = []
    for k, rs in sorted(groups.items()):
        blocks.append(dict(block=k, start=calendar[origin + 40*k],
                           end=calendar[min(origin + 40*k + 39, len(calendar)-1)],
                           n=len(rs), excess=float(np.mean([r["excess"] for r in rs]))))
    regimes = []
    for regime in ("상승", "하락", "횡보"):
        rs = [r for r in rows if r["regime"] == regime]
        if rs:
            regimes.append(dict(regime=regime, n=len(rs), cohorts=len({r["block"] for r in rs}),
                                excess=float(np.mean([r["excess"] for r in rs])), ci=block_ci(rs)))
    def regime_ok(cost):
        return len(regimes) >= 2 and all(
            r["cohorts"] >= 2 and r["excess"] - cost > 0 and r["ci"] is not None
            and r["ci"][0] - cost > -1 for r in regimes)
    gross = float(np.mean([r["excess"] for r in rows]))
    labels = []
    for cost in (.35, .5):
        ci = block_ci(rows, cost)
        pos = float(np.mean([r["excess"] > cost for r in rows]) * 100)
        if ci is None:
            label = "판정불가(블록<2)"
        elif ci[1] < 0:
            label = "운용 부적합"
        elif ci[0] <= 0:
            label = "운용 노이즈"
        elif len(blocks) < 4 or not regime_ok(cost) or gross-cost < 1 or pos < 60:
            label = "운용 기움"
        else:
            label = "운용 채택"
        labels.append(dict(cost=cost, net=gross-cost, ci=ci, positive=pos,
                           regime_ok=regime_ok(cost), label=label))
    return dict(n=len(rows), excess=gross,
                positive=float(np.mean([r["excess"] > 0 for r in rows])*100),
                cohorts=len(blocks), ci=block_ci(rows), blocks=blocks,
                regimes=regimes, labels=labels, rows=rows)


def compute():
    paths = [ROOT / "history.db", ROOT.parent / "dh-q7m3k-data" / "ohlcv.db"]
    before = [(p.stat().st_size, p.stat().st_mtime_ns) for p in paths]
    h, p = map(ro, paths)
    try:
        # Read only relevant dates, with prior trading days available for context.
        px = pd.read_sql_query("SELECT ticker,date,open,high,low,close,volume,"
                               "change_pct,is_suspended,market FROM daily_ohlcv "
                               "WHERE date BETWEEN '20260501' AND ?", p, params=[CUTOFF])
        idx = pd.read_sql_query("SELECT series,date,close FROM market_daily "
                                "WHERE series IN ('KOSPI','KOSDAQ') AND date BETWEEN '20260501' AND ?",
                                p, params=[CUTOFF])
        ev = pd.read_sql_query("SELECT ticker,rcept_dt,event_type FROM dart_events "
                               "WHERE rcept_dt BETWEEN '20260401' AND ?", p, params=[CUTOFF])
        stage = pd.read_sql_query("SELECT run_id,market,count(*) n FROM stage1_oversold "
                                  "WHERE run_id<=? GROUP BY run_id,market", h, params=[CUTOFF])
        med = stage.groupby("market").n.median()
        stage_grid = stage.pivot(index="run_id", columns="market", values="n").fillna(0)
        partial = set(stage_grid.index[(stage_grid < .3*med).any(axis=1)])
        scores = {}
        for model, table, col in [("lv_b", "lowvol_scores", "lowvol_score"),
                                  ("v30", "v3_scores", "final_score_v3")]:
            scores[model] = pd.read_sql_query(
                f"SELECT run_id,market,ticker,{col} score,frozen_at FROM {table} "
                "WHERE model_id=? AND run_id BETWEEN ? AND ?",
                h, params=[model, REG[model], CUTOFF])
    finally:
        h.close()
        p.close()
    assert before == [(p.stat().st_size, p.stat().st_mtime_ns) for p in paths]
    assert px.date.max() <= CUTOFF and idx.date.max() <= CUTOFF
    calendar = sorted(px.date.unique())
    day_i = {d: i for i, d in enumerate(calendar)}
    px.market = px.market.str.upper()
    piv = {c: px.pivot(index="date", columns="ticker", values=c).reindex(calendar)
           for c in ["close", "volume", "is_suspended", "open", "high", "low", "change_pct", "market"]}
    index = idx.pivot(index="date", columns="series", values="close").reindex(calendar)
    ev = ev[ev.event_type.isin(DILUTION)]
    ev_by_ticker = {t: np.array(sorted(g.rcept_dt)) for t, g in ev.groupby("ticker")}
    date_cache = {}

    def date_data(entry_i):
        if entry_i in date_cache:
            return date_cache[entry_i]
        exit_i = entry_i + 40
        start = piv["close"].iloc[entry_i]
        target = piv["close"].iloc[exit_i]
        tradable = (piv["volume"] > 0) & (piv["is_suspended"].fillna(0) != 1) & (piv["close"] > 0)
        ex = target.copy()
        fallback = {}
        for t in start.index[(start > 0) & ~tradable.iloc[exit_i]]:
            future = piv["close"][t].iloc[exit_i:][tradable[t].iloc[exit_i:]]
            if len(future):
                ex[t] = future.iloc[0]
                fallback[t] = ("resume", future.index[0])
            else:
                past = piv["close"][t].iloc[:exit_i+1].dropna()
                past = past[past > 0]
                ex[t] = past.iloc[-1] if len(past) else np.nan
                fallback[t] = ("last", past.index[-1] if len(past) else None)
        returns = (ex / start - 1) * 100
        assert returns[start > 0].notna().all()
        market_at_entry = piv["market"].iloc[entry_i]
        benchmark = {}
        for m in MARKETS:
            rs = returns[(start > 0) & (market_at_entry == m)]
            ir = (index.iloc[exit_i][m] / index.iloc[entry_i][m] - 1) * 100
            benchmark[m] = dict(mean=float(rs.mean()), median=float(rs.median()),
                                index=float(ir), n=len(rs))
        regime_num = float(np.mean([benchmark[m]["index"] for m in MARKETS]))
        regime = "상승" if regime_num >= 3 else "하락" if regime_num <= -3 else "횡보"
        unfilled = (~tradable.iloc[entry_i]) | (
            (piv["change_pct"].iloc[entry_i] >= .29) &
            (piv["close"].iloc[entry_i] == piv["high"].iloc[entry_i]))
        date = calendar[entry_i]
        floor = (pd.Timestamp(date) - pd.Timedelta(days=60)).strftime("%Y%m%d")
        banned = {t for t, ds in ev_by_ticker.items() if ((ds >= floor) & (ds <= date)).any()}
        result = dict(returns=returns, benchmark=benchmark, unfilled=unfilled,
                      banned=banned, fallback=fallback, regime=regime, regime_num=regime_num)
        date_cache[entry_i] = result
        return result

    output = dict(cutoff=CUTOFF, db_state=before, stage1_medians=med.to_dict(),
                  partial=sorted(partial), assumptions_version="blind-v1", models={})
    for model, score in scores.items():
        stamps = pd.to_datetime(score.frozen_at, utc=True)
        spans = stamps.groupby(score.run_id).agg(["min", "max"])
        double = set(spans.index[(spans["max"]-spans["min"]).dt.total_seconds() >= 3600])
        good = score[~score.run_id.isin(partial | double)].copy()
        good.market = good.market.str.upper()
        anchor_runs = {}
        for run in sorted(good.run_id.unique()):
            base_i = int(np.searchsorted(calendar, run, side="right")) - 1
            if base_i >= 0:
                anchor_runs[base_i] = run  # latest run on one trading-day anchor
        rows = []
        skipped = []
        for base_i, run in sorted(anchor_runs.items()):
            entry_i = base_i + 1
            if entry_i + 40 >= len(calendar):
                continue
            dd = date_data(entry_i)
            selected, filled, dropped = [], [], []
            day_scores = good[good.run_id == run]
            for m in MARKETS:
                eligible = day_scores[(day_scores.market == m) &
                                      ~day_scores.ticker.isin(dd["banned"])].dropna(subset=["score"])
                picks = eligible.sort_values(["score", "ticker"], ascending=[False, True]).head(10)
                for t in picks.ticker:
                    selected.append(t)
                    if t not in dd["returns"].index or bool(dd["unfilled"].get(t, True)):
                        dropped.append(dict(ticker=t, reason="missing/suspended/upper_close"))
                        continue
                    ret = float(dd["returns"][t])
                    b = dd["benchmark"][m]
                    filled.append(dict(ticker=t, market=m, return_pct=ret,
                                       excess=ret-b["mean"], median=ret-b["median"],
                                       index=ret-b["index"], exit_fallback=dd["fallback"].get(t)))
            if not filled:
                skipped.append(run)
                continue
            rows.append(dict(run=run, entry=calendar[entry_i], exit=calendar[entry_i+40],
                             entry_i=entry_i, fills=len(filled), selected=selected, dropped=dropped,
                             stocks=filled, excess=float(np.mean([s["excess"] for s in filled])),
                             median=float(np.mean([s["median"] for s in filled])),
                             index=float(np.mean([s["index"] for s in filled])),
                             regime=dd["regime"], regime_num=dd["regime_num"],
                             benchmark=dd["benchmark"]))
        output["models"][model] = dict(double=sorted(double), skipped=skipped,
            official=stats([r for r in rows if r["entry"] >= "20260917"], calendar),
            reference=stats(rows, calendar))
    return output


ASSUMPTIONS = """### 다. 글만으로 정한 해석과 한계

아래는 기존 구현 확인 전 정한 **독립 구현의 선택**이다. 사전등록을 고치거나 정본이라고 주장하지 않는다.

- 추천 run은 실제 동결 점수표의 run_id이며 등록일 이상만 쓴다. 비거래일 run은 직전 거래일로 대응하고, 같은 앵커에는 가장 늦은 run을 남긴다. 진입은 그 거래일의 다음 거래일 종가, 청산은 진입 인덱스+40이다.
- 부분실행은 market별 stage1 실제 행수가 마감일까지 전체 run 중앙값×0.3 미만(누락 시장은 0)이면 run 전체 제외. 이중실행은 **해당 모델 안** frozen_at 최대−최소 ≥60분이면 제외한다. 어느 중앙값 범위/동시각 여러 run 선택인지는 §1만으로 정해지지 않는다.
- 희석 배지를 먼저 제외한 후보에서 시장별 상위10을 고른다. 점수 동점은 ticker 오름차순. '상위10을 먼저 자른 뒤 희석을 빼기'인지, 동점 순서는 본문에 없다.
- dilution_60d의 사건 목록/60일 단위/양끝 포함은 본문에 없다. 유상증자·유무상혼합·CB·BW·EB(`paid_in, paid_bonus_mix, cb, bw, eb`)를 희석으로 보고, 접수일이 **진입일−60달력일 이상, 진입일 이하**이면 제외했다. 순수 무상증자·감자·자사주 처분은 제외 목록에 넣지 않았다. 접수일만 있어 당일 종가 전에 알았는지는 미확인이다.
- 진입 가격 없음·volume≤0·is_suspended=1은 미체결. 상한가 체결 불가의 원자료(호가/주문)가 없으므로 **등락률≥29%이고 종가=고가**를 보수적 대용으로 택했다. 이 수치는 등록 문서에 없으며 정확한 실제 체결 재현은 아니다. 미체결 종목을 다음 순위로 보충하지 않고 남은 체결분만 동일가중한다.
- 청산일 가격 없음·정지는 마감일 이내 첫 재개 거래 종가, 없으면 청산일까지 마지막 양수 종가로 계산한다. 표의 청산일은 예정일이며 실제 재개일은 코드 JSON의 exit_fallback에 남는다. 마감일 뒤 미래 가격은 읽거나 쓰지 않는다.
- '같은 시장 전 종목'은 **daily_ohlcv에 진입일 양수 종가가 있는 종목 전부**로 구현했다. 시장은 진입일 market을 쓰고, 정지·희석 종목도 벤치마크에는 포함한다. D05에 따라 대형 전용 daily_ohlcv_extra는 섞지 않았다. DB 미수록/사후 제거 종목까지 포함하는 완전한 역사적 상장집합인지는 확인 못 했다.
- 두 시장 체결 종목을 합쳐 동일가중(체결 수가 다르면 시장별 50:50이 아님). 시장별 벤치마크를 각 종목 수익에서 뺀 뒤 평균한다. 지수는 market_daily의 KOSPI/KOSDAQ이다.
- 블록·코호트는 각 창의 **첫 완결 유효 진입일**부터 거래일 인덱스 차를 40으로 나눈 구간이다. 국면별로는 전체 창의 같은 블록 번호를 유지한다. 블록별 동일확률 복원추출 뒤 그 안의 앵커를 모두 합쳐 평균한다(블록 평균을 동일가중하지 않음).
- 국면 조건은 관측된 국면이 2종 이상이고 **관측된 각 국면 모두** 코호트≥2·평균>0·블록 CI 하단>−1을 충족해야 한다고 읽었다. 국면별 비용 후 평균/CI도 병기 비용만큼 차감한다. 국면별 블록<2는 불충족이다.
- 10/18 각주는 §2 판정 CI·E에 0.5%를 한 번만 차감, 크기 조건은 net≥1.0으로 읽었다. 양(+) 비율도 비용 후 값을 사용했다. 0.35% 라벨은 요청한 참고 비교일 뿐 정본 판정이 아니다. 종료 시점의 코호트·국면 미충족이면 라벨 없이 판정불가라는 단서는 유지한다.
- 동결 점수만 읽었으며 stage3 ROE나 현재 재료로 재채점하지 않았다. 8/24 결손일은 게이트를 통과하면 그대로 포함했다. 11/23 진입분은 40일 미완결이라 이번 수익 표본에 들어가지 않는다.

### 동결 파일 감사의 눈가림 처리

기존 계산 파일을 읽으면 눈가림이 깨지므로 파일 변경 이력·함수 범위 확인은 **이 답 전체를 먼저 저장한 뒤** 수행하고 아래 추기에 적는다. 위 수치는 기존 구현이나 Claude 값으로 맞춘 결과가 아니다.
"""


def fmt(x):
    return "—" if x is None else f"{x:.4f}"


def ci_text(ci):
    return "산출 불가(블록<2)" if ci is None else f"[{ci[0]:.4f}, {ci[1]:.4f}]"


def report(data):
    lines = ["# REPLY — 운용 채택 §1 독립 재현(P17 · 2026-12-01)", "",
             "상태: **눈가림 독립 계산 완료**. 운영 파일·DB 변경 없음. 가격은 20261127 이하만 사용. 기존 구현·Claude 값·out_shadow를 열기 전에 이 답을 작성했다. 아래 라벨은 참고창 계산 검증용이며 2027-06 공식 판정이 아니다.", "",
             "재현: `python -B -X utf8 research/handoff/code_20261129_ops_adoption_repro.py` (JSON 표준출력, 쓰기 없음). 최초 답 생성에만 `--write-reply` 사용(기존 답이 있으면 거부). numpy/pandas 사용, 기존 저장소 모듈 import 없음.", "",
             "## 가. 공식 창 — 실측", "",
             "단위: 수익/초과/CI는 % 또는 %p, 양(+)은 %. 주 초과는 비용 전. 국면 근거는 두 지수의 40거래일 수익 평균.", "",
             "|모델|추천 run|진입|예정 청산|체결 수|주 초과|중앙값 대비|지수 대비|국면|지수 평균|",
             "|---|---|---|---|---:|---:|---:|---:|---|---:|"]
    for m, d in data["models"].items():
        for r in d["official"]["rows"]:
            lines.append(f"|{m}|{r['run']}|{r['entry']}|{r['exit']}|{r['fills']}|{fmt(r['excess'])}|{fmt(r['median'])}|{fmt(r['index'])}|{r['regime']}|{fmt(r['regime_num'])}|")
    lines += ["", "|모델|앵커|E gross|양(+) %|코호트|97.5% CI|", "|---|---:|---:|---:|---:|---|"]
    for m, d in data["models"].items():
        s = d["official"]
        lines.append(f"|{m}|{s['n']}|{fmt(s['excess'])}|{fmt(s['positive'])}|{s['cohorts']}|{ci_text(s['ci'])}|")
    lines += ["", "공식 창은 모델마다 블록 1개이므로 구간을 산출하거나 운용 라벨을 정할 수 없다. 진입 창이 끝난 것과 그 창의 모든 40일 보유가 끝난 것은 다르다.", "",
              "## 나. 참고창 — 계산 경로 점검, 판정 아님", "",
              "|모델|앵커|E gross|양(+) %|코호트|블록|97.5% CI gross|", "|---|---:|---:|---:|---:|---:|---|"]
    for m, d in data["models"].items():
        s = d["reference"]
        lines.append(f"|{m}|{s['n']}|{fmt(s['excess'])}|{fmt(s['positive'])}|{s['cohorts']}|{len(s['blocks'])}|{ci_text(s['ci'])}|")
    lines += ["", "40거래일 블록 복원추출 4,000회, numpy default_rng(seed=7), 1.25/98.75 분위수.", "",
              "|모델|블록(0부터)|진입 구간|완결 앵커 수|평균 초과 gross|", "|---|---:|---|---:|---:|"]
    for m, d in data["models"].items():
        for b in d["reference"]["blocks"]:
            lines.append(f"|{m}|{b['block']}|{b['start']}~{b['end']}|{b['n']}|{fmt(b['excess'])}|")
    lines += ["", "국면은 지수 평균≥+3 상승, ≤−3 하락, 그 사이 횡보.", "",
              "|모델|국면|앵커|코호트|평균 초과 gross|국면 CI gross|", "|---|---|---:|---:|---:|---|"]
    for m, d in data["models"].items():
        for r in d["reference"]["regimes"]:
            lines.append(f"|{m}|{r['regime']}|{r['n']}|{r['cohorts']}|{fmt(r['excess'])}|{ci_text(r['ci'])}|")
    lines += ["", "|모델|비용|E net|97.5% CI net|양(+) net %|국면 조건|§2 참고 라벨|", "|---|---:|---:|---|---:|---|---|"]
    for m, d in data["models"].items():
        for s in d["reference"]["labels"]:
            lines.append(f"|{m}|{fmt(s['cost'])}|{fmt(s['net'])}|{ci_text(s['ci'])}|{fmt(s['positive'])}|{'충족' if s['regime_ok'] else '미충족'}|{s['label']}|")
    lines += ["", "국면 표에서 0.35/0.5를 평균과 CI 양끝에 각각 빼면 비용 후 값이다. 참고창도 코호트 4개에는 못 미친다. 종료 조건에 대입하면 판정불가이며 위 표는 중간 §2 분기 확인이다.", "",
              "## 다. 해석·데이터 한계", "", ASSUMPTIONS, "",
              "실측 게이트: 부분실행 run = " + ", ".join(data["partial"]) + ". 시장별 stage1 중앙값 = " + json.dumps(data["stage1_medians"], ensure_ascii=False) + "."]
    for m, d in data["models"].items():
        lines.append(f"- {m} 이중실행 제외 = {', '.join(d['double']) or '없음'}; 전부 미체결로 제외 = {', '.join(d['skipped']) or '없음'}.")
    lines += ["", "## 질문(규칙 변경 제안 아님)", "",
              "희석 사건 목록/기간 단위·상한가 미체결 대용·동점/중복 run 선택·국면별 블록 원점이 등록 당시 어떤 뜻이었는지, 기존 구현과 문구가 어긋나면 설명이 필요하다. 현재 값을 근거로 문턱이나 라벨을 바꾸자는 요청은 아니다.", ""]
    return "\n".join(lines)


def postblind(data):
    """Added AFTER blind reply was saved. Read-only extraction: no module import/run.

    Original functions are extracted with AST; top-level mkdir and run/to_csv are
    never executed. This explicitly is a reconciliation, not independent evidence.
    """
    import ast
    import csv
    import io
    import types

    def extract(path, names, namespace):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
        assert len(funcs) == len(names)
        exec(compile(ast.Module(body=funcs, type_ignores=[]), str(path), "exec"), namespace)

    paths = [ROOT / "history.db", ROOT.parent / "dh-q7m3k-data" / "ohlcv.db"]
    before = [(p.stat().st_size, p.stat().st_mtime_ns) for p in paths]
    h, p = map(ro, paths)
    try:
        px = pd.read_sql_query("SELECT ticker,date,close,market,volume,is_suspended,high,change_pct "
                               "FROM daily_ohlcv WHERE date<=?", p, params=[CUTOFF])
        idf = pd.read_sql_query("SELECT series,date,close FROM market_daily WHERE date<=?",
                               p, params=[CUTOFF])
        events = pd.read_sql_query("SELECT ticker,rcept_dt,event_type,report_nm FROM dart_events "
                                  "WHERE rcept_dt<=?", p, params=[CUTOFF])
        cnt = pd.read_sql_query("SELECT run_id,count(*) n FROM stage1_oversold WHERE run_id<=? GROUP BY run_id",
                               h, params=[CUTOFF])
        excluded = set(cnt.loc[cnt.n < cnt.n.median()*.3, "run_id"])
        for table in ("v3_scores", "lowvol_scores", "wu_scores"):
            fa = pd.read_sql_query(f"SELECT run_id,model_id,frozen_at FROM {table} WHERE run_id<=?", h, params=[CUTOFF])
            fa["ts"] = pd.to_datetime(fa.frozen_at, utc=True, errors="coerce")
            span = fa.groupby(["run_id", "model_id"]).ts.agg(["min", "max"])
            excluded |= set(span.index.get_level_values(0)[(span["max"]-span["min"]).dt.total_seconds()>=3600])
        scores = {model: pd.read_sql_query(
            f"SELECT run_id,market,ticker,{col} score FROM {table} WHERE model_id=? AND run_id<=?",
            h, params=[model, CUTOFF]) for model, table, col in
            [("lv_b", "lowvol_scores", "lowvol_score"), ("v30", "v3_scores", "final_score_v3")]}
    finally:
        h.close()
        p.close()
    close = px.pivot_table(index="date", columns="ticker", values="close", aggfunc="last").sort_index()
    mktmap = px.groupby("ticker").market.last()
    idx = idf.pivot_table(index="date", columns="series", values="close").reindex(close.index)
    dates = list(close.index)
    dil_dates = sorted(idf.loc[idf.series == "KOSPI", "date"].unique())
    events = events[events.event_type.isin(DILUTION) & ~events.report_nm.fillna("").str.contains("정정")]
    def flags(asof):
        ds = [d for d in dil_dates if d <= asof]
        floor, end = ds[max(0, len(ds)-60)], ds[-1]
        return set(events.loc[(events.rcept_dt >= floor) & (events.rcept_dt <= end), "ticker"])
    lb = dict(np=np, pd=pd)
    extract(ROOT/"leaderboard.py", {"anchor", "dedupe_by_anchor"}, lb)
    ns = dict(np=np, pd=pd, lb=types.SimpleNamespace(ENTRY_LAG=1),
              dil=types.SimpleNamespace(load=flags), TOP_N=10, HOLD=40, BOOT=4000, SEED=7,
              ALPHA_FAMILY=.025, REGIME_TH=3.0, IDX_OF={"kospi":"KOSPI", "kosdaq":"KOSDAQ"})
    extract(ROOT/"research"/"shadow_ops_portfolio.py",
            {"last_px", "basket", "anchor_row", "block_boot", "cohorts"}, ns)
    colidx = {t:i for i,t in enumerate(close.columns)}
    mcols = {m: np.array([colidx[t] for t in close.columns if str(mktmap.get(t, "")).lower()==m])
             for m in ("kospi", "kosdaq")}
    cnp = close.to_numpy(float)
    didx = {d:i for i,d in enumerate(dates)}
    status = px.set_index(["date", "ticker"])
    current = {}
    for model, score in scores.items():
        keep = lb["dedupe_by_anchor"](score, didx, excluded, reg=REG[model])
        rows = []
        for run in sorted(keep):
            t = lb["anchor"](run, didx)
            if t + 41 >= len(dates):
                continue
            g = score[score.run_id == run]
            bk = ns["basket"](g, run)
            row = ns["anchor_row"](bk, t, close, cnp, colidx, mcols, idx)
            if row is None:
                continue
            be = ns["basket"](g, dates[t+1])
            changed = row if set(be) == set(bk) else ns["anchor_row"](be, t, close, cnp, colidx, mcols, idx)
            row.update(run_id=run, entry_i=t+1, basket=bk, entry_basket=be,
                       entry_basis_excess=changed["exc_mean"] if changed else None,
                       invalid_entries=[], real_fills=[], entry_events=[], blind_pick_difference=[])
            for tic, market in bk:
                if tic not in colidx or not np.isfinite(cnp[t+1, colidx[tic]]) or cnp[t+1,colidx[tic]]<=0:
                    continue
                row["real_fills"].append(tic)
                q = status.loc[(dates[t+1], tic)]
                if q.volume <= 0 or q.is_suspended == 1 or (q.change_pct >= .29 and q.close == q.high):
                    row["invalid_entries"].append(dict(ticker=tic, volume=int(q.volume),
                                                       change_pct=float(q.change_pct), suspended=int(q.is_suspended)))
            diff_tickers = {a for a,b in bk}^{a for a,b in be}
            for event in events[events.ticker.isin(diff_tickers) & (events.rcept_dt > run) & (events.rcept_dt<=dates[t+1])].itertuples():
                row["entry_events"].append(dict(ticker=event.ticker,date=event.rcept_dt,type=event.event_type))
            original_ind = next((x for x in data["models"][model]["reference"]["rows"] if x["entry"]==dates[t+1]), None)
            if original_ind:
                a = {x["ticker"] for x in original_ind["stocks"]}
                b = set(row["real_fills"])
                row["blind_pick_difference"] = dict(ind_only=sorted(a-b), source_only=sorted(b-a))
            suspended = {x["ticker"] for x in row["invalid_entries"] if x["volume"]<=0 or x["suspended"]==1}
            if suspended:
                fixed = ns["anchor_row"]([x for x in bk if x[0] not in suspended], t, close, cnp, colidx, mcols, idx)
                row["skip_suspension_excess"] = fixed["exc_mean"]
            else:
                row["skip_suspension_excess"] = row["exc_mean"]
            rows.append(row)
        current[model] = rows
    assert before == [(p.stat().st_size, p.stat().st_mtime_ns) for p in paths]

    # Claude's preserved CSV blocks are rounded to four decimals; retain tolerance.
    saved = {}
    content = (ROOT/"research/handoff/CLAUDE_20261129_ops_adoption_values.md").read_text(encoding="utf-8-sig")
    for model in REG:
        for window in ("official", "reference"):
            section = content.split(f"### {model} 앵커별({window})",1)[1].split("\n#",1)[0]
            csvlines = [l for l in section.splitlines() if l.startswith("run_id,") or (len(l)>8 and l[:8].isdigit() and l[8]==",")]
            saved[(model,window)] = list(csv.DictReader(io.StringIO("\n".join(csvlines))))
    demo_ci = ns["block_boot"]([1.0, 2.0], [0, 40])
    demo_cohorts = ns["cohorts"]([0, 40])
    demo_pass = demo_cohorts >= 2 and 1.5 > 0 and (np.isnan(demo_ci[0]) or demo_ci[0] > -1)
    return dict(current=current, saved={f"{m}/{w}":r for (m,w),r in saved.items()}, excluded=sorted(excluded),
                index_tail=idx.loc["20261126":"20261127", ["KOSPI","KOSDAQ"]].to_dict("index"),
                nan_ci_demo=dict(cohorts=demo_cohorts, ci_available=bool(np.isfinite(demo_ci[0])), accepted=bool(demo_pass)))


def comparison_report(data, post):
    """Append-only post-blind report; initial blind calculations remain unchanged."""
    import ast
    import hashlib
    import subprocess

    lines = ["", "## 추기 — 답을 쓴 뒤 열었음(2026-12-01)", "",
             "위 가·나·다와 질문까지 저장한 뒤 처음으로 Claude 값 파일과 동결 구현을 열었다. **독립 답의 수치를 기존 구현에 맞춰 덮어쓰지 않았다.** 아래는 사후 대조다. 기존 모듈은 import하지 않았고, AST로 읽기 전용 함수만 추출했다. `run()`·`OUT.mkdir()`·CSV 저장 코드는 실행하지 않았다.", "",
             "**결론: 숫자 완전 일치는 아니며, 문서와 구현 사이의 확인된 불일치가 있다.** 공식 창의 날짜·앵커 수 8·하락 국면·코호트 1·구간 산출 불가에는 이견이 없다. 참고창의 §2 분기(두 비용 모두 lv_b 운용 노이즈, v30 운용 기움)도 같다. 이는 공식 운용 판정이 아니다.", "",
             "### 1. 동결 파일 확인 — 실측", "",
             "|파일|등록 커밋과 현재 작업본 대조|", "|---|---|"]
    for file, commit in [("research/shadow_ops_portfolio.py", "4c2e33e"), ("dilution_flag.py", "196aa3f"), ("leaderboard.py", "e23ed95")]:
        old = subprocess.check_output(["git", "show", commit+":"+file], cwd=ROOT).replace(b"\r\n", b"\n")
        now = (ROOT/file).read_bytes().replace(b"\r\n", b"\n")
        if old == now:
            result = "내용 동일(CRLF/LF 정규화); SHA256 " + hashlib.sha256(now).hexdigest()[:16]
        else:
            def funcs(blob):
                return {n.name:ast.dump(n, include_attributes=False) for n in ast.parse(blob.decode("utf-8-sig")).body if isinstance(n,ast.FunctionDef)}
            a,b = funcs(old),funcs(now)
            changed = sorted(k for k in a.keys()|b.keys() if a.get(k)!=b.get(k))
            result = "달라진 함수 = " + ", ".join(changed)
        lines.append(f"|{file} ({commit})|{result}|")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    lines += ["", f"확인 HEAD `{head}`. `git log e23ed95..HEAD -- leaderboard.py`는 `8b33058` 한 건. 전체 diff는 main의 대형 ls_t1 전용 시세 합치기 12줄 추가·1줄 교체뿐이다. 돈 잣대가 쓰는 함수·상수는 변하지 않았다. 요청서의 동결 이력 설명은 맞다.", "",
              "### 2. 문구·구현 불일치와 실제 영향", "",
              "**(a) 진입 거래정지 제외가 구현되지 않음 — 실제 표본 영향 있음.** `shadow_ops_portfolio.py:91`은 진입 종가가 유한한 양수인지만 확인한다. `leaderboard.py:84`의 로더도 volume/is_suspended를 읽지 않는다. 아래 네 건은 DB의 volume=0·is_suspended=1인데 체결분에 포함됐다. 사전등록의 '거래정지=현금, 대체 없음'과 다르다.", "",
              "|모델|추천 run|진입|거래정지 종목|기존 초과|그 종목만 미체결 처리|차이 %p|", "|---|---|---|---|---:|---:|---:|"]
    for m, rows in post["current"].items():
        for r in rows:
            if r["skip_suspension_excess"] != r["exc_mean"]:
                tickers = ",".join(x["ticker"] for x in r["invalid_entries"] if x["volume"]<=0 or x["suspended"]==1)
                lines.append(f"|{m}|{r['run_id']}|{r['entry']}|{tickers}|{fmt(r['exc_mean'])}|{fmt(r['skip_suspension_excess'])}|{fmt(r['skip_suspension_excess']-r['exc_mean'])}|")
    v = post["current"]["v30"]
    raw = float(np.mean([r["exc_mean"] for r in v]))
    corrected = float(np.mean([r["skip_suspension_excess"] for r in v]))
    lines += ["", f"다른 가정은 그대로 두고 이 네 건만 제외하면 v30 참고 E {raw:.4f} → {corrected:.4f}(차이 {corrected-raw:+.4f}%p). 공식 창에는 해당 없음. 이는 영향 확인용 산술이며 운영 수정·새 판정이 아니다.", "",
              "상한가 미체결 검사도 없다. 독립 대용(등락률≥29%·종가=고가)에 걸린 것은 lv_b 101730@20260811·465770@20260818, v30 228340@20260811이다. 다만 일봉만으로 실제 주문이 불가능했는지는 **모름**이므로 이 3건을 확정 미체결 오류로 세지는 않았다.", "",
              "**(b) 희석 배지 기준일 불일치 — 이번 완결 표본의 종목 집합·값 영향은 0.** `basket(g,rid)`의 `dil.load(asof=rid)`(63~64행)는 추천 run 기준이다. 문서는 진입일 기준이다. 동결 함수의 호출 기준일만 진입일로 바꿔 대조했을 때 두 모델 완결 앵커의 종목 집합은 같았다(일부 정렬 순서만 변함). 따라서 이 불일치를 이번 공식 E 차이의 원인이라고 보지는 않는다.", "",
              "**(c) 국면별 블록의 원점을 새로 잡음 — 참고창 국면 조건에 영향.** 기존 구현은 국면으로 나눈 뒤 `cohorts`/`block_boot`를 다시 호출해 그 국면의 첫 진입일부터 40일 구간을 센다(108~125·171~174행). 독립 답은 전체 창의 공통 블록을 유지했다. 동일한 기존 앵커로 비교해도 v30 상승·횡보는 공통 블록 방식 각 2코호트, 기존 국면별 원점 방식 각 1코호트다. 전체 창 블록 CI 계산식은 일치한다. 등록 글만으로 국면별 원점을 바꿔도 되는지는 명확하지 않다.", "",
              "**(d) 국면 CI가 없는데 통과시킬 수 있음 — 코드 경계 사례에서 확인.** 174행은 `(np.isnan(glo) or glo > -1.0)`이다. 양의 앵커 둘을 40일 간격에 둔 사례 `[1,2]`, 진입 인덱스 `[0,40]`에서 코호트 2지만 `block_boot`는 len<3 때문에 CI 없음으로 반환한다. 기존 조건은 이 국면을 통과시킨다. '국면별 CI 하단>−1'과 다르다. 현재 관측 표에서는 이 경계 사례가 발생하지 않았다.", "",
              "추가 해석 차이: 기존은 조건을 충족하는 국면 **2종만 있으면** 통과시키고, 양(+) 비율·국면 평균/CI는 **비용 전** 값을 쓴다. 독립 답은 관측 국면 모두 충족·비용 후로 해석했다. 10/18 각주는 주 CI·E의 0.5 차감을 명확히 하지만 이 세부 적용 범위까지는 적지 않았다. 현 참고 라벨은 어느 쪽도 달라지지 않는다.", "",
              "### 3. 독립 답과 기존 값 차이의 출처", "",
              "- **게이트:** 기존 `build_gates`는 어느 모델에서든 같은 모델 내부 시각 차이≥60분이면 그 run을 모든 트랙에서 제외한다. 독립 답은 대상 모델 내부만 적용해서 lv_b의 20260703(진입 20260706) 1개가 더 남았다(61 대 60). 부분실행도 기존은 두 시장 합계, 독립은 시장별로 검사했다. 완료 표본에서 부분실행 차이는 없다.",
              "- **희석 기간·정정:** 동결 `dilution_flag.py`는 60**거래일**, 정정 공시 제외다. 독립 답의 60달력일·정정 포함은 글의 빠진 사양에 대한 선택이었다. 공식 lv_b 진입 20260921에서 독립은 194370, 기존은 097230을 체결한다. 194370의 20260626 CB 공시가 달력일 방식에서는 지났지만 60거래일 배지에는 남는다.",
              "- **동점:** 공식 lv_b 진입 20260918의 032640·097520은 같은 점수 1.4732142857142856이다. 독립 ticker 오름차순은 032640, 기존 score만 정렬은 097520을 고른다. 이 둘과 직전 희석 기간 차이가 공식 lv_b E 차이의 주된 원인이다. 사전등록은 동점 순서를 정하지 않았다.",
              "- **청산·시장 분모:** 기존은 양수 종가를 이전 방향으로만 찾고 시장도 ticker의 마지막 market을 쓴다. 독립은 정지 시 마감일 이내 재개 종가 우선·진입일 market을 썼다. 공식 창에서도 종목 구성은 같은데 시장 평균 대비 값만 조금 다른 행이 있다. 문서의 '재개 첫 종가 또는 마지막 가격'만으로 우선순위를 확정할 수 없다.", "",
              "### 4. 기존 동결 계산을 현재 DB에 적용한 값", "",
              "입력 가격·지수를 ≤20261127로 잘라 기존 함수에 전달했다. 기존 CLI를 그대로 실행하면 현재 마지막 가격을 쓰므로 실행하지 않았다. 아래는 사후 재현이며 눈가림 독립 값과 구분한다.", "",
              "|모델|창|기존 n|독립 E|Claude 보존 E*|현재 DB+기존 함수 E|기존 방식 97.5% CI gross|양(+) gross %|", "|---|---|---:|---:|---:|---:|---|---:|"]
    # Compute the existing block formula using independent stats with identical rows.
    for m, rows in post["current"].items():
        for w in ("official", "reference"):
            rs = [r for r in rows if w=="reference" or r["entry"] >= "20260917"]
            origin = min(r["entry_i"] for r in rs)
            brs = [dict(excess=r["exc_mean"], block=(r["entry_i"]-origin)//40) for r in rs]
            saved = post["saved"][m+"/"+w]
            lines.append(f"|{m}|{w}|{len(rs)}|{fmt(data['models'][m][w]['excess'])}|{fmt(float(np.mean([float(x['exc_mean']) for x in saved])))}|{fmt(float(np.mean([r['exc_mean'] for r in rs])))}|{ci_text(block_ci(brs))}|{fmt(float(np.mean([r['exc_mean']>0 for r in rs]))*100)}|")
    lines += ["", "*Claude 보존 E는 파일의 소수 넷째 자리 앵커 값을 다시 평균한 값이다. 원래 요약은 둘째 자리여서 4자리 정밀도의 원본이라고 보지 않는다.", "",
              "|모델|기존 블록 번호|완결 앵커 수|평균 초과 gross|", "|---|---:|---:|---:|"]
    for m, rows in post["current"].items():
        origin = min(r["entry_i"] for r in rows)
        groups = {}
        for r in rows:
            groups.setdefault((r["entry_i"]-origin)//40, []).append(r["exc_mean"])
        for k, vs in groups.items():
            lines.append(f"|{m}|{k}|{len(vs)}|{fmt(float(np.mean(vs)))}|")
    lines += ["", "### 5. 보존값과 현재 입력의 잔여 차이", "",
              "보존된 참고 앵커 133개 가운데 131개는 현재 입력+동결 함수로 주·보조·지수 국면 근거까지 반올림 허용오차 0.000051 이내 재현된다. 남은 것은 두 모델 모두 **20260929 run, 20260930 진입, 20261127 청산**이다. 이 차이는 독립 구현 해석을 모두 제거한 뒤에도 남는다.", "",
              "|모델|주 초과 차이|중앙값 대비 차이|지수 대비 차이|국면 근거 지수수익 차이|", "|---|---:|---:|---:|---:|"]
    for m, rows in post["current"].items():
        olds = {r["run_id"]:r for r in post["saved"][m+"/reference"]}
        for r in rows:
            old = olds[r["run_id"]]
            diffs = [r[k]-float(old[k]) for k in ("exc_mean", "exc_median", "exc_idx", "idx_ret")]
            if max(map(abs,diffs)) > .000051:
                lines.append(f"|{m} ({r['run_id']})|"+"|".join(fmt(x) for x in diffs)+"|")
    lines += ["", "위 차이는 **현재 함수 재현−11/29 보존값**이다. 현재 DB의 20261127 지수 종가는 KOSPI=4915.68, KOSDAQ=708.99. 같은 진입·청산의 두 지수 수익 평균은 보존값 −22.7403%에서 현재 −22.6390%로 달라졌다.", "",
              "**모름:** 당시 원시 가격/지수 스냅샷이 제공되지 않아 어떤 종목의 어느 날짜 수정종가가 재조정됐는지, 지수 차이가 어느 원시 행에서 생겼는지는 확정할 수 없다. 적어도 차이가 남는 수익 구간(20260930→20261127)은 특정했다. '수정주가 재조정 때문'이라고 단정하지 않는다. 이 항목을 닫으려면 11/29 계산 당시 원시 입력이 필요하다.", "",
              "### 6. 전체 앵커별 대조", "",
              "참고창 전체를 한 번씩 나열하며, 진입≥20260917 행이 공식 창 8개씩이다. `독립/기존 체결`은 각각 체결 수, Δ는 **독립−Claude 보존**(%p)이다. Δ보조는 중앙값/지수 순서. 기존 함수의 현재 입력 재현값은 별도 열이다. 모든 공통 행의 진입·청산일·국면 라벨은 일치한다. 기존 표에 없는 lv_b 한 행은 —로 표시한다.", "",
              "|모델|run|진입|독립/기존 체결|독립 주 초과|Claude 주 초과|현재+기존 주 초과|Δ주|Δ중앙값|Δ지수|Δ국면근거|", "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for m, md in data["models"].items():
        olds = {r["run_id"]:r for r in post["saved"][m+"/reference"]}
        currents = {r["run_id"]:r for r in post["current"][m]}
        for r in md["reference"]["rows"]:
            o, c = olds.get(r["run"]), currents.get(r["run"])
            if o:
                assert (r["entry"],r["exit"],r["regime"]) == (o["entry"],o["exit"],o["regime"])
                values = [r["excess"]-float(o["exc_mean"]),r["median"]-float(o["exc_median"]),
                          r["index"]-float(o["exc_idx"]),r["regime_num"]-float(o["idx_ret"])]
                lines.append(f"|{m}|{r['run']}|{r['entry']}|{r['fills']}/{o['n_filled']}|{fmt(r['excess'])}|{fmt(float(o['exc_mean']))}|{fmt(c['exc_mean'])}|"+"|".join(fmt(x) for x in values)+"|")
            else:
                lines.append(f"|{m}|{r['run']}|{r['entry']}|{r['fills']}/—|{fmt(r['excess'])}|—|—|—|—|—|—|")
    lines += ["", "### 확인 범위와 남은 질문", "",
              "- 요청한 두 DB는 mode=ro+query_only로 읽었고, 각 읽기 전후 파일 크기·수정시각이 동일함을 검사했다. 배치·수집기·운영 계산 CLI는 실행하지 않았다. Position-Tracker-Web는 열지 않았다.",
              "- 이 답과 재현 코드만 새로 작성했다. 기존의 `research/large_verdict_status.md` 수정·`.codex/` 미추적 상태는 작업 전부터 있던 것이다. REQUEST/PROMISES 등의 상태는 요청 제약에 따라 고치지 않았다.",
              "- 문서의 체결 규칙과 실제 계산의 불일치, 국면 원점·CI 없음 처리의 의미는 구현 담당자가 확인해야 한다. 이 검토는 수정 승인이나 재등록·라벨 변경 제안이 아니다.",
              "- 예상과 다른 점: 참고창 lv_b 앵커 수가 1개 더 나왔고, 명시된 거래정지 현금 처리가 기존 코드에는 없었다.",
              "- 겉보기 반례: 공식 창의 라벨 불가·참고 라벨이 같아도 계산이 완전히 일치한 것은 아니다.",
              "- 설계가 달라 직접 비교 못 하는 점: 달력일/거래일 배지, 동점 순서, 청산 우선순위, 국면 블록 원점. 차이를 가격 재조정으로 뭉뚱그리지 않았다.", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write-reply", action="store_true")
    parser.add_argument("--postblind-json", action="store_true", help="post-blind source-based comparison only")
    parser.add_argument("--append-comparison", action="store_true", help="append post-blind comparison once")
    args = parser.parse_args()
    data = compute()
    if args.append_comparison:
        original = REPLY.read_text(encoding="utf-8")
        if "## 추기 — 답을 쓴 뒤 열었음" in original:
            raise RuntimeError("Comparison already appended; existing reply preserved")
        post = postblind(data)
        addition = comparison_report(data, post)
        with REPLY.open("a", encoding="utf-8", newline="\n") as f:
            f.write(addition)
        print("Appended comparison:", REPLY)
        print("NaN CI boundary check:", post["nan_ci_demo"])
    elif args.postblind_json:
        print(json.dumps(postblind(data), ensure_ascii=False, allow_nan=False))
    elif args.write_reply:
        with REPLY.open("x", encoding="utf-8", newline="\n") as f:
            f.write(report(data))
        print(str(REPLY))
        print(json.dumps({m: {w: {k: d[w][k] for k in ("n", "excess", "positive", "cohorts", "ci")}
                              for w in ("official", "reference")} for m, d in data["models"].items()}, ensure_ascii=False))
    else:
        print(json.dumps(data, ensure_ascii=False, allow_nan=False))
