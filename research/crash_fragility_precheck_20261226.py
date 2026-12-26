# -*- coding: utf-8 -*-
"""급락 선행 경보 사전 설계(PREDESIGN_crash_fragility_20261226.md) §8 선행 점검 1번 — 분할 왜곡 실측.

타깃(코스피 급락)과 예측 변수(흡수율)는 계산하지 않는다. 유니버스 구성만 센다.
읽기 전용: ohlcv_10y.db 를 mode=ro + PRAGMA query_only=ON 으로 연다. DB·기존 코드 무수정.

무엇을 재나
  10년 DB 는 종가가 수정주가이고 거래량은 분할·병합 미반영이다(pitfalls/data.md). 그래서 `종가×거래량`은
  '나중에 분할할 종목'의 분할 전 구간을 분할 비율만큼 낮게 잡는다(병합은 반대).
  (1) 가용성 유니버스(거래량 순위 미사용)의 크기와 상위 300 이 그 안에서 차지하는 몫
  (2) 분할 의심 사건(거래정지 뒤 거래량 수준이 계단처럼 바뀐 자리)을 찾아 `종가×거래량`을 고쳐 본 순위와
      고치지 않은 순위의 상위 300 겹침률 — 월초마다, 연도별로

고정값(진단용 어림 — 점수·판정과 무관): 창 120거래일 · 상위 300 · 종가 하한 1,000원(tenyr 와 같음) ·
  사건 문턱 = 평소 매일 거래되던 종목이 정지된 뒤, 거래량 중앙값이 3배 이상 또는 1/3 이하로 바뀌고(감도 2·5)
  그 수준이 재개 뒤 1년 가까이 이어진 자리(detect_events 의 ①~④). 고칠 때 쓰는 비율은 긴 창(120일 대 250일) 비.
한계: 정지가 없는 무상증자는 못 잡는다 · 비율은 거래량으로 추정한 값이라 실제 분할 비율과 다르다 ·
  DB 끝에서 85거래일 안의 사건은 못 잡는다 · 첫 판(조건 ①③ 없음)은 1,607건을 잡아 버렸다(대부분 가짜).
실행: python -X utf8 research/crash_fragility_precheck_20261226.py
"""
import sqlite3, sys, time
from pathlib import Path
import numpy as np, pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import tenyr  # 정리 유니버스 정적 조건(_is_universe)만 빌린다 — 복사 금지

OUT = Path(__file__).resolve().parent / "out_crash_fragility"
T = 120; N_TOP = 300; PEN = 1000.0; CUT_MAIN = "20260911"; SPLIT = tenyr.SPLIT
THRS = (3.0, 2.0, 5.0)  # 첫 값이 주 문턱


def load():
    con = sqlite3.connect(f"file:{tenyr.DB}?mode=ro", uri=True)
    con.execute("PRAGMA query_only=ON")
    px = pd.read_sql("SELECT ticker, date, close, volume FROM prices", con)
    meta = pd.read_sql("SELECT ticker, name, market FROM meta", con).set_index("ticker")
    con.close()
    close = px.pivot_table(index="date", columns="ticker", values="close", aggfunc="last").sort_index()
    close = close.where(close > 0)
    vol = px.pivot_table(index="date", columns="ticker", values="volume", aggfunc="last").reindex(close.index)
    tick = list(close.columns)
    mk = meta.market.reindex(tick); nm = meta.name.reindex(tick).fillna("")
    in_u = np.array([tenyr._is_universe(t, m, n) for t, m, n in zip(tick, mk, nm)])
    close = close.loc[:, in_u]; vol = vol.loc[:, in_u]
    return close, vol, meta


def detect_events(C, V, thr):
    """거래정지 뒤 거래량 수준이 계단처럼 바뀌고 그 수준이 오래 이어진 자리. 반환: (종목 열 j, 재개 행 r, 비율 f) 목록.
    조건(첫 판이 거래 뜸한 종목의 '거래 없는 날'과 테마 급등을 사건으로 잘못 잡아서 조였다 — 12/26):
      ① 정지 직전 60거래일에 거래량 0 인 날이 없다(평소 매일 거래되는 종목이어야 0 이 '정지'다)
      ② 정지 전 20거래일 대 재개 뒤 6~25거래일 거래량 중앙값 비 f 가 thr 이상 또는 1/thr 이하
      ③ 정지 전 120거래일 대 재개 뒤 26~275거래일(60일 이상 있어야 함) 중앙값 비도 같은 방향으로 thr/1.5 이상 — 일시 급등 제외
      ④ 정지 전후 수정 종가가 ±35% 안에서 이어진다"""
    nD, nT = C.shape
    ev = []
    for j in range(nT):
        c = C[:, j]; v = V[:, j]
        live = ~np.isnan(c)
        if live.sum() < 250:
            continue
        halt = live & (v == 0)
        if not halt.any():
            continue
        idx = np.flatnonzero(halt)
        ends = idx[np.r_[np.diff(idx) > 1, True]]
        starts = idx[np.r_[True, np.diff(idx) > 1]]
        for s, e in zip(starts, ends):
            r = e + 1
            if r + 85 >= nD or s - 120 < 0:
                continue
            w60 = v[s - 60:s]; c60 = c[s - 60:s]
            if np.isnan(c60).any() or (w60 == 0).any() or np.isnan(w60).any():
                continue
            pre = v[s - 20:s]; post = v[r + 5:r + 25]; post = post[(post > 0) & ~np.isnan(post)]
            pre_l = v[s - 120:s]; pre_l = pre_l[(pre_l > 0) & ~np.isnan(pre_l)]
            late = v[r + 25:min(nD, r + 275)]; late = late[(late > 0) & ~np.isnan(late)]
            if len(post) < 10 or len(late) < 60 or len(pre_l) < 60:
                continue
            f = np.median(post) / np.median(pre); f2 = np.median(late) / np.median(pre_l)
            if np.isnan(c[s - 1]) or np.isnan(c[r]) or abs(c[r] / c[s - 1] - 1) > 0.35:
                continue
            if (f >= thr and f2 >= thr / 1.5) or (f <= 1 / thr and f2 <= 1.5 / thr):
                ev.append((j, r, float(f2)))
    return ev


def multiplier(shape, ev):
    """M[t, j] = t 뒤에 오는 사건 비율의 곱 — `종가×거래량`에 곱하면 분할 뒤 기준으로 맞춘 값(어림)."""
    M = np.ones(shape)
    for j, r, f in ev:
        M[:r, j] *= f
    return M


def main():
    t0 = time.time()
    close, vol, meta = load()
    dates = list(close.index); tick = np.array(close.columns)
    C = close.values; V = vol.values
    V0 = np.where(np.isnan(V), 0.0, V)
    TV = C * V0
    print(f"정리 유니버스(정적 조건) {len(tick)} 종목 · 날 {len(dates)} · {dates[0]}~{dates[-1]} · {time.time()-t0:.0f}s")
    is_kospi = (meta.market.reindex(tick) == "KOSPI").values

    evs = {thr: detect_events(C, V, thr) for thr in THRS}
    Ms = {thr: multiplier(C.shape, evs[thr]) for thr in THRS}
    for thr in THRS:
        e = evs[thr]
        up = sum(1 for x in e if x[2] > 1); dn = len(e) - up
        print(f"사건 문턱 {thr:g}배: {len(e)}건(거래량 늘어난 쪽 {up} · 준 쪽 {dn}) · 종목 {len(set(x[0] for x in e))}")

    # 월초(그 달 첫 거래일) — 창은 전일까지 120거래일
    ms = [i for i in range(T, len(dates)) if dates[i][:6] != dates[i - 1][:6]]
    rows = []; drops = {}; top_sets = {}
    main_thr = THRS[0]
    ev_main = evs[main_thr]
    ev_by_j = {}
    for j, r, f in ev_main:
        ev_by_j.setdefault(j, []).append((r, f))
    for i in ms:
        w = slice(i - T, i)
        cw = C[w]; vw = V0[w]
        avail = ~np.isnan(cw).any(axis=0) & (vw > 0).all(axis=0) & (cw[-1] >= PEN)
        # 거래정지를 허용했을 때(가격만 있는 종목) — 참고
        avail_px = ~np.isnan(cw).any(axis=0) & (cw[-1] >= PEN)
        na = int(avail.sum())
        if na < N_TOP:
            continue
        a_idx = np.flatnonzero(avail)
        raw = np.median(TV[w][:, a_idx], axis=0)
        top_raw = set(a_idx[np.argsort(-raw)[:N_TOP]])
        top_sets[dates[i]] = top_raw
        row = dict(date=dates[i], year=dates[i][:4], half=("앞" if dates[i] < SPLIT else "뒤"), n_avail=na, n_avail_px=int(avail_px.sum()),
                   top_share=N_TOP / na * 100, cut300=float(np.sort(raw)[-N_TOP]), kospi_top=float(is_kospi[list(top_raw)].mean() * 100), kospi_avail=float(is_kospi[a_idx].mean() * 100))
        for thr in THRS:
            cor = np.median((TV[w] * Ms[thr][w])[:, a_idx], axis=0)
            top_cor = set(a_idx[np.argsort(-cor)[:N_TOP]])
            row[f"overlap_{thr:g}"] = len(top_raw & top_cor) / N_TOP * 100
            if thr == main_thr:
                drops[dates[i]] = (sorted(top_cor - top_raw), sorted(top_raw - top_cor))
        # 창 뒤에 사건이 남아 있는(=지금 값이 왜곡돼 있는) 종목 수
        fut = [j for j in a_idx if any(r >= i - T + 1 for r, f in ev_by_j.get(j, []))]
        row["n_future_ev"] = len(fut)
        row["n_future_ev_in_top"] = len([j for j in fut if j in top_raw])
        # 창 '안'에 사건이 낀 종목은 가용성 조건(거래량 0 없음)으로 이미 빠진다 — 건수 확인
        row["n_ev_inside_window"] = sum(1 for j in a_idx for r, f in ev_by_j.get(j, []) if i - T < r <= i - 1)
        rows.append(row)
    R = pd.DataFrame(rows)
    OUT.mkdir(exist_ok=True)
    R.to_csv(OUT / "precheck_overlap_monthly.csv", index=False, encoding="utf-8-sig")
    E = pd.DataFrame([dict(ticker=tick[j], name=meta.name.get(tick[j], ""), market=meta.market.get(tick[j], ""), resume=dates[r], factor=round(f, 2)) for j, r, f in ev_main])
    E.sort_values("resume").to_csv(OUT / "precheck_split_events.csv", index=False, encoding="utf-8-sig")

    Rm = R[R.date <= CUT_MAIN]
    pd.set_option("display.width", 220); pd.set_option("display.float_format", lambda x: f"{x:.1f}")
    agg = dict(월초수=("date", "size"), 가용종목=("n_avail", "mean"), 상위300몫=("top_share", "mean"),
               겹침3배=("overlap_3", "mean"), 겹침3배_최저=("overlap_3", "min"), 겹침2배=("overlap_2", "mean"), 겹침5배=("overlap_5", "mean"),
               뒤에사건남은종목=("n_future_ev", "mean"), 그중상위300=("n_future_ev_in_top", "mean"), 창안사건=("n_ev_inside_window", "sum"),
               코스피비중_상위300=("kospi_top", "mean"), 코스피비중_가용=("kospi_avail", "mean"))
    lines = []
    def p(s=""):
        print(s); lines.append(str(s))
    p(f"\n[주 표본: 월초 {Rm.date.min()}~{Rm.date.max()} · {len(Rm)}개 · 창 {T}일 · 상위 {N_TOP}]")
    p(Rm.groupby("year").agg(**agg).to_string())
    p("\n[앞(~2020) / 뒤(2021~)]")
    p(Rm.groupby("half").agg(**agg).to_string())
    p("\n[전체]")
    p(Rm.assign(g="전체").groupby("g").agg(**agg).to_string())
    worst = Rm.sort_values("overlap_3").head(8)
    p("\n[겹침률이 가장 낮은 월초 8개(3배 문턱)]")
    for _, x in worst.iterrows():
        inn, out = drops[x.date]
        nm_in = ", ".join(f"{meta.name.get(tick[j], tick[j])}" for j in inn[:12])
        p(f"  {x.date} 겹침 {x.overlap_3:.1f}% · 고치면 들어오는 {len(inn)}종목: {nm_in}")
    # 고친 순위 기준 상위 50 안인데 고치지 않으면 300 밖인 경우(대형주가 빠지는 자리)
    big = []
    for i in ms:
        d = dates[i]
        if d > CUT_MAIN or d not in drops:
            continue
        w = slice(i - T, i); inn, _ = drops[d]
        if not inn:
            continue
        cw = C[w]; vw = V0[w]
        avail = ~np.isnan(cw).any(axis=0) & (vw > 0).all(axis=0) & (cw[-1] >= PEN); a_idx = np.flatnonzero(avail)
        cor = np.median((TV[w] * Ms[main_thr][w])[:, a_idx], axis=0)
        rank = {a_idx[k]: n + 1 for n, k in enumerate(np.argsort(-cor))}
        for j in inn:
            if rank[j] <= 50:
                big.append((d, meta.name.get(tick[j], tick[j]), rank[j]))
    B = pd.DataFrame(big, columns=["date", "name", "rank_fixed"])
    p(f"\n[고친 순위 50위 안인데 고치지 않은 상위 300 에서 빠진 자리: {len(B)}개 월·종목]")
    if len(B):
        g = B.groupby("name").agg(월수=("date", "size"), 처음=("date", "min"), 끝=("date", "max"), 고친순위_최고=("rank_fixed", "min")).sort_values("월수", ascending=False)
        p(g.head(25).to_string())
    p(f"\n[사건 목록 상위(비율 큰 순) — 문턱 3배 · 전체 {len(E)}건]")
    p(E.reindex(E.factor.map(lambda f: abs(np.log(max(f, 1e-9)))).sort_values(ascending=False).index).head(25).to_string(index=False))

    # ── 알려진 액면분할(기억에 의존한 목록 — 날짜·비율은 DB 에서 확인되는 것만 믿는다)과 대조
    KNOWN = [("005930", "삼성전자 2018-05 50:1"), ("035720", "카카오 2021-04 5:1"), ("035420", "NAVER 2018-10 5:1"), ("090430", "아모레퍼시픽 2015-05 10:1"),
             ("002790", "아모레G 2015-05 10:1"), ("017670", "SK텔레콤 2021-11 5:1"), ("005300", "롯데칠성 2019-05 10:1"), ("086520", "에코프로 2024-04 5:1"),
             ("081660", "휠라홀딩스 2018-05 5:1"), ("204320", "HL만도 2018-05 5:1"), ("017810", "풀무원 2019 10:1"), ("004990", "롯데지주"), ("000650", "천일고속")]
    p("\n[알려진 분할 대조 — 탐지 여부와, 분할 전 12개 월초에 '고치지 않은' 상위 300 안이었나]")
    tl = list(tick)
    for tk, label in KNOWN:
        if tk not in tl:
            p(f"  {tk} {label}: 유니버스에 없음"); continue
        j = tl.index(tk)
        hits = [(dates[r], round(f, 1)) for jj, r, f in ev_main if jj == j]
        if hits:
            r0 = dates.index(hits[0][0])
            pre_ms = [i for i in ms if i <= r0 - 5][-12:]
            inn = sum(1 for i in pre_ms if dates[i] in top_sets and j in top_sets[dates[i]]); tot = len(pre_ms)
            p(f"  {tk} {label}: 탐지 {hits} · 분할 전 월초 {tot}개 중 상위 300 안 {inn}개")
        else:
            p(f"  {tk} {label}: 탐지 못 함")
    p("\n[300위 문턱(고치지 않은 `종가×거래량` 창 중앙값, 억원) — 연도 평균]")
    p((R[R.date <= CUT_MAIN].groupby("year").cut300.mean() / 1e8).round(1).to_string())
    (OUT / "precheck_summary.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"\n끝 {time.time()-t0:.0f}s · 산출 {OUT}")


if __name__ == "__main__":
    main()
