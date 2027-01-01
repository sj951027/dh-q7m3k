# -*- coding: utf-8 -*-
"""수급표(daily_flows) 종가의 1거래일 밀림 — 공통 계산. DB 는 읽기 전용으로만 연다 · 네트워크 없음.

밀림이 생기는 모양(실측): 수집일 거래량이 0 인 종목(대부분 거래정지)은 KIS 응답 30행에 '수집일 행'이 없고(행은 전 거래일부터), 종가 칸만
한 칸씩 앞의 것(다음 거래일 종가)이 들어 있다. 순매수 칸은 제 날짜다. 그래서 가격을 보지 않고도 흔적으로 찾는다:
  정상 응답 = 수집일 포함 30행(나이 0~29) · 밀린 응답 = 수집일 빠진 30행(나이 1~30)
  → 표에 남은 (종목, 받은 시각) 묶음의 최고 나이가 30 이면 밀린 응답이 쓴 묶음이다.
나이 = 받은 날(거래일 기준) − 행 날짜, 거래일 수."""
import bisect
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

WINDOW = 30                 # KIS 응답 한 번의 행 수(2026-12-01·12-08·12-30 응답 8,274건 모두 30행)
KIS_OPEN_HHMM = "1540"      # kis_flows 의 시간가드와 같은 값 — 이 시각 전에는 당일 조회가 막혀 있다
OFFICIAL_UNTIL = "20260910" # 이 날까지는 시세 DB 종가가 정규장 공식 종가다(그 뒤는 애프터마켓이 섞인다)
TOL = 0.5                   # 원 단위 값의 같음
MAX_HALTED = 300            # 하룻밤에 이보다 많은 종목이 밀림으로 보이면 정지가 아니라 수집 쪽 사정이다(실측 최대 129)
LEVEL = 0.12                # 배수가 바뀌었다고 보는 문턱(D74 와 같은 값 — 애프터마켓 차이의 99% 는 5.8% 안)
FIX_TABLE = "daily_flows_close_fix"
GUARD_MARK = "g"            # 가드가 채운 행의 받은 시각 끝에 붙는 표시


def default_db():
    return Path(__file__).resolve().parents[3] / "dh-q7m3k-data" / "ohlcv.db"


def open_ro(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)


def load_fixed(con):
    return pd.read_sql(f"SELECT ticker, date, fetched_at, old_close, new_close FROM {FIX_TABLE} ORDER BY applied_at", con) if has_table(con, FIX_TABLE) else None


def has_table(con, name):
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def asof_day(fetched_at, days):
    """받은 시각('YYYYMMDD_HHMM') → 그 응답의 기준 거래일(휴장일·15:40 전이면 직전 거래일)."""
    s = "".join(ch for ch in str(fetched_at) if ch.isdigit())
    i = bisect.bisect_right(days, s[:8]) - 1
    if i >= 0 and days[i] == s[:8] and s[8:12] and s[8:12] < KIS_OPEN_HHMM:
        i -= 1
    return days[i] if i >= 0 else None


def load_prices(con, start="20260401"):
    """시세표(보충표 포함): 거래일 달력·거래량·(복구 확인용) 종가."""
    q = "SELECT ticker, date, close AS px, volume AS vol FROM {} WHERE date >= ?"
    parts = [pd.read_sql(q.format(t), con, params=[start]) for t in ("daily_ohlcv", "daily_ohlcv_extra") if has_table(con, t)]
    return pd.concat(parts, ignore_index=True).drop_duplicates(["ticker", "date"])


def load_flows(con):
    return pd.read_sql("SELECT ticker, date, close, fetched_at FROM daily_flows", con)


def classify(flows, prices, fixed=None):
    """행마다 kind 를 붙인다.
      빈칸    종가가 비어 있음(밀릴 값이 없다)
      정상    정상 응답이 쓴 칸
      밀림    거래정지일에 받은 응답이 쓴 칸(종가 자리에 다음 거래일 값)
      제날짜  흔적은 같지만 시세표에 수집일 행 자체가 없고(상장폐지 등) 값이 제 날짜와 맞는 칸
      못가림  흔적은 같지만 확인이 안 되는 칸 — 시세표에 없는 종목 · 지난 기준일로 받은 묶음(나이 30 초과) · 하룻밤 전체가 밀려 보이는 날
      고침    복구 기록에 있고 지금 값이 복구한 값인 칸"""
    days = sorted(prices.date.unique())
    pos = {d: i for i, d in enumerate(days)}
    f = flows.reset_index(drop=True).copy()
    f["base"] = f.fetched_at.map({k: asof_day(k, days) for k in f.fetched_at.unique()})
    f["i"] = f.date.map(pos)
    if f.i.isna().any():
        raise ValueError(f"시세표에 없는 날짜의 수급 행이 있다({f.date[f.i.isna()].min()}~) — 나이를 셀 수 없으니 시세 적재부터 확인")
    f["age"] = f.base.map(pos) - f.i
    code = pd.Index(prices.ticker.unique())
    f["_t"] = code.get_indexer(f.ticker)                       # 시세표에 없는 종목은 -1
    f["_g"] = pd.factorize(f.ticker + "|" + f.fetched_at.astype(str))[0]
    # 시세를 (종목 × 거래일) 표로 펴 두고 번호로 찾는다
    vol, px = np.full((len(code) + 1, len(days) + 1), np.nan), np.full((len(code) + 1, len(days) + 1), np.nan)
    listed = np.zeros(vol.shape, bool)
    at = (code.get_indexer(prices.ticker), prices.date.map(pos).to_numpy())
    vol[at], px[at], listed[at] = prices.vol.to_numpy(float), prices.px.to_numpy(float), True
    day = f.i.fillna(len(days)).astype(int).to_numpy()
    f["vol"], f["vol_next"] = vol[f._t, day], vol[f._t, np.minimum(day + 1, len(days))]
    f["px"], f["px_next"] = px[f._t, day], px[f._t, np.minimum(day + 1, len(days))]
    on_base = listed[f._t, f.base.map(pos).fillna(len(days)).astype(int).to_numpy()]
    g = f.groupby("_g")
    oldest, newest = g.i.transform("min"), g.i.transform("max")
    last_group = f.fetched_at == f.fetched_at.where(f.close.notna(), "").groupby(f.ticker).transform("max")
    base_i = f.age + f.i
    trace = (base_i - oldest >= WINDOW) | (last_group & (newest < base_i))      # 둘째: 행이 30개가 안 되는 종목의 마지막 응답
    f["_own"] = ((f.close - f.px).abs() <= 1.01) & ((f.close - f.px_next).abs() > 1.01)
    f["_nex"] = ((f.close - f.px_next).abs() <= 1.01) & ((f.close - f.px).abs() > 1.01)
    n_own, n_nex = f.groupby("_g")._own.transform("sum"), f.groupby("_g")._nex.transform("sum")
    own, nex = (n_own >= 3) & (n_nex == 0), (n_nex >= 3) & (n_own == 0)
    crowd = f.ticker.where(trace & f.close.notna()).groupby(f.fetched_at).transform("nunique") > MAX_HALTED
    unsure = (base_i - oldest > WINDOW) | crowd | ~on_base
    f["kind"] = np.select([~trace | f.fetched_at.astype(str).str.endswith(GUARD_MARK), own, unsure & ~(nex & ~crowd)], ["정상", "제날짜", "못가림"], "밀림")
    f.loc[f.close.isna(), "kind"] = "빈칸"
    f["stored"] = f.close                                      # 응답이 쓴 값(고친 칸은 고치기 전 값)
    if fixed is not None and len(fixed):
        k = f.merge(fixed.drop_duplicates(["ticker", "date", "fetched_at"], keep="last"), on=["ticker", "date", "fetched_at"], how="left", indicator=True)
        hit = (k._merge == "both").to_numpy() & (((k.close - k.new_close).abs() <= 1e-9) | (k.close.isna() & k.new_close.isna())).to_numpy()
        f.loc[hit, "kind"], f.loc[hit, "stored"] = "고침", k.old_close.to_numpy()[hit]
    f = f.drop(columns=["_t", "_g", "_own", "_nex"])
    return f, days


def plan(f, witnesses=()):
    """밀린 칸마다 되돌릴 값. 반환 열: ticker, date, fetched_at, old_close, new_close, how, changed, settled …
      정지중    그날도 다음 날도 거래가 없다 → 이틀 종가가 같으므로 그대로
      안쪽      참값(그날) = 바로 앞 거래일 칸에 들어 있는 값(그 칸도 밀려 있으므로)
      옛사본    앞 칸이 없고, 밀리기 전 DB 사본에 정상 응답이 쓴 값이 있다
      시세표    앞 칸이 없고 9/10 까지이며, 시세표 종가(분할 배수를 맞춘)가 같은 구간의 안쪽 칸을 3칸 이상 전부 맞힌다
      비움      그 밖 — 틀린 값 대신 빈 칸(다시 받을 때까지)
      보류      안쪽인데 그 칸만 값의 수준이 12% 넘게 다르다(분할 기준이 바뀐 경계 등) — 손대지 않고 사람이 본다
    settled = 30행 창을 벗어나 다시 쓰이지 않는 칸. 고친 칸도 넣고 계산해야 두 번째 실행에서 판단이 바뀌지 않는다."""
    s = f[f.kind.isin(["밀림", "고침"])].sort_values(["ticker", "i"]).copy()
    prev = s[["ticker", "i", "stored"]].assign(i=lambda x: x.i + 1).rename(columns={"stored": "before"})
    s = s.merge(prev, on=["ticker", "i"], how="left")
    s["before"] = s.before.astype(float)                       # 밀린 칸이 하나도 없을 때도 숫자 열로
    s["block"] = s.before.isna().cumsum()
    traded = (s.px > 0) & (s.vol > 0)
    q = (s.before / s.px).where(traded)
    off = (q / q.groupby(s.block).transform("median") - 1).abs() > LEVEL
    still, inner = (s.vol == 0) & (s.vol_next == 0), s.before.notna()
    off &= (s.before - s.stored).abs() > TOL                     # 되돌려도 값이 같은 칸은 볼 것이 없다
    s["how"] = np.select([still, inner & off, inner], ["정지중", "보류", "안쪽"], "")
    s["new_close"] = np.where(s.how == "안쪽", s.before, np.where(s.how == "", np.nan, s.stored)).astype(float)
    for w in witnesses:                                        # (ticker, date) → 밀리기 전 정상 응답이 쓴 확정 종가
        v = w.reindex(pd.MultiIndex.from_frame(s[["ticker", "date"]])).to_numpy(float)
        ok = s.how.isin(["", "보류"]) & np.isfinite(v)
        s.loc[ok, "how"], s.loc[ok, "new_close"] = "옛사본", v[ok]
    good, k = price_fit(s, s.before, (s.how == "안쪽") & traded)
    ok = (s.how == "") & good & traded & (s.date <= OFFICIAL_UNTIL)
    s.loc[ok, "how"], s.loc[ok, "new_close"] = "시세표", (s.px * k).astype(float).round()[ok]
    s.loc[s.how == "", "how"] = "비움"
    s["settled"] = s.base != f.base.max()
    s["changed"] = (s.how != "보류") & ~(((s.new_close - s.stored).abs() <= TOL).fillna(False))
    s = s[s.kind == "밀림"]
    return s.rename(columns={"close": "old_close"})[["ticker", "date", "fetched_at", "old_close", "new_close", "how", "changed", "settled", "vol", "px", "block"]].reset_index(drop=True)


def price_fit(s, value, use):
    """구간마다 value 가 시세표 종가 × 한 배수와 3칸 이상 전부 맞나(공식 종가인 9/10 까지만). 반환 (맞는 구간의 행인가, 배수)."""
    use = use & (s.date <= OFFICIAL_UNTIL)
    k = (value / s.px).where(use).groupby(s.block).transform("median")
    hit = ((value - s.px * k).abs() <= TOL).where(use)
    return (hit.groupby(s.block).transform("min") == 1) & (use.groupby(s.block).transform("sum") >= 3), k


def witness_from_copy(path, start="20260401"):
    """옛 DB 사본에서 '정상 응답이 쓴 확정 칸'만 뽑는다(밀리기 전 값)."""
    con = open_ro(path)
    try:
        f, _ = classify(load_flows(con), load_prices(con, start))
    finally:
        con.close()
    ok = f[(f.kind == "정상") & (f.age > 0)]
    return ok.set_index(["ticker", "date"]).close
