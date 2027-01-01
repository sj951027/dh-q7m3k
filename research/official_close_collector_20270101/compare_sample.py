# -*- coding: utf-8 -*-
"""표본 30종목 1회 대조 — 수집기가 통과시킨 값이 정말 정규장 공식 종가인가. 운영 DB 는 mode=ro 로만 연다.

  python -X utf8 compare_sample.py pick     표본을 고정한다(out/sample.csv — 받기 전에. 시세를 받지 않는다)
  python -X utf8 compare_sample.py fetch    한 번 받아 data/ 에 둔다(git 에 안 올림 · 순차 · 1초 쉼)
  python -X utf8 compare_sample.py base     기준가만 다시 받는다(처음엔 시가를 같이 안 받아 한 번 더 받았다)
  python -X utf8 compare_sample.py judge    받아 둔 것으로 대조한다(네트워크 없음) → out/

**2026-11-03 뒤는 묻지도 읽지도 않는다**(lv_e 2차 판정 창 11/04~). 야후·네이버 일봉은 끝 날짜를 11/03 으로 주고, 끝 날짜를 못 주는 기준가는
11/03 뒤의 봉이 든 쪽을 건너뛰고, 그래도 섞이면 저장 전에 버린다. DB 조회도 모두 date <= 11/03 이다. 저변동 목록·점수는 표본 고르기에 쓰지 않았다.

정답: daily_flows.close(KIS) 가운데 그 날짜보다 뒤에 다시 받아진 행. 정답도 완전하지 않아 세 가지를 따로 세고 본표에서 뺀다 —
① 기준 다름: DB 시가 ≠ 네이버 시가(그 사이 권리락·분할) · 9/14 전은 정답 ÷ 네이버 종가가 1 이 아닌 한 배수로 5칸 넘게 이어짐(차이 0.1% 안)
  · 9/14 부터는 정답이 '수정 전' 기준가와 같고 그 시가가 일봉 시가와 다름 ② 밀림: 정답이 다음 거래일 종가와 같은 칸이 3칸 넘게 이어지고, 그날 야후 값을 기준가(9/14 전은 DB 종가)가 따로 받쳐 줌(check_flows_shift.py)
③ 범위 밖: 정답이 그날 네이버 저가~고가 밖(장외까지 합친 범위라 정규장 종가일 수 없다 — 기준이 다르거나 틀린 값). 빼지 않은 숫자도 같이 적는다. 정답은 2026-04-28 부터만 있다 — 그 앞(3/27 · 4/1 포함)의 통과·격리는 검증된 것이 아니다."""
import csv
import random
import sqlite3
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import collect  # noqa: E402
import guard  # noqa: E402
import sources  # noqa: E402
import store  # noqa: E402

OHLCV = HERE.parents[2] / "dh-q7m3k-data" / "ohlcv.db"
OUT, DATA = HERE / "out", HERE / "data"
START, END = "20260316", "20261103"           # 야후가 종가를 통째로 틀린 날(3/27 · 4/1 — v5.65 실측)을 넣으려고 3월부터
NOW = datetime(2026, 11, 3, 20, 30)           # 그날 저녁에 돌린 것으로 친다
HARD = [("203400", "병합 조정이 야후에 빠짐(v5.65)"), ("241820", "권리락 6%(v5.65)"), ("089150", "권리락 5%(v5.65)"), ("247540", "권리락 1.5%(이번 확인)")]


def db():
    return sqlite3.connect(OHLCV.as_uri() + "?mode=ro", uri=True)


def pick():
    q = f"""SELECT o.ticker, o.market, o.date, o.close, o.volume, f.close AS off FROM daily_ohlcv o JOIN daily_flows f USING(ticker, date)
            WHERE o.date BETWEEN '{guard.AFTER_MARKET}' AND '{END}' AND o.close > 0 AND o.volume > 0 AND f.close > 0
              AND substr(replace(f.fetched_at, '-', ''), 1, 8) > o.date"""
    con = db()
    x = pd.read_sql(q, con)
    con.close()
    x["gap"] = (x.close / x.off - 1).abs()
    x["amt"] = x.off * x.volume
    g = x.groupby("ticker").agg(market=("market", "first"), n=("date", "size"), gap=("gap", "mean"), amt=("amt", "median"))
    g = g[(g.n >= 30) & (g.amt >= 5e8) & ~g.index.isin([h[0] for h in HARD])].sort_index()
    act = g[g.gap < 0.12].sort_values("gap", ascending=False).head(8)           # 평균 12% 넘는 차이는 장외가 아니라 배수 차이로 본다
    rows = [(t, r.market, "장외 활발", f"DB 종가와 평균 {r.gap:.1%} 차이") for t, r in act.iterrows()]
    rng, rest = random.Random(20270101), g.drop(act.index)
    for mk in ("KOSPI", "KOSDAQ"):
        m = rest[rest.market == mk].sort_values("amt", ascending=False)
        for k, part in enumerate(np.array_split(m.index.to_numpy(), 3)):        # 거래대금 세 층에서 셋씩
            rows += [(t, mk, mk, f"거래대금 {'상중하'[k]}층") for t in sorted(rng.sample(list(part), 3))]
    con = db()
    for t, w in HARD:
        mk = con.execute("SELECT max(market) FROM (SELECT market, ticker FROM daily_ohlcv UNION ALL SELECT market, ticker FROM daily_ohlcv_extra) WHERE ticker=?", (t,)).fetchone()[0]
        rows.append((t, mk or "", "까다로운 종목", w))
    con.close()
    OUT.mkdir(exist_ok=True)
    with open(OUT / "sample.csv", "w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["ticker", "market", "group", "why"])
        w.writerows(rows)
    print(f"표본 {len(rows)}종목 →", OUT / "sample.csv")


def sample():
    return list(csv.DictReader(open(OUT / "sample.csv", encoding="utf-8")))


def fetch():
    DATA.mkdir(exist_ok=True)
    http, t0 = sources.Http(pause=1.0), time.time()
    got = {"yahoo": [], "naver": []}
    for s in sample():
        t = s["ticker"]
        for name, fn in (("naver", lambda: sources.naver(http, t, START, END)), ("yahoo", lambda: sources.yahoo(http, t, START, END, s["market"]))):
            try:
                df = fn()
                got[name].append(df.assign(ticker=t))
            except sources.Blocked:
                raise
            except sources.SourceError as e:
                print("못 받음", t, e)
    for k in ("yahoo", "naver"):
        pd.concat(got[k]).rename_axis("date").to_csv(DATA / f"{k}.csv")
    print(f"요청 {http.count}건 · {time.time() - t0:.0f}초")
    fetch_base()


def fetch_base():
    http, t0, got = sources.Http(pause=1.0), time.time(), []
    # 11/03 뒤의 봉은 묻지 않는다: 오늘까지의 평일 수(≥ 실제 봉 수)만큼을 통째로 건너뛴 쪽부터. 2027-01-01 수집 때는 12/30 까지 봉 수를 세어 20개씩 3쪽부터 받았다
    after = len(pd.bdate_range("2026-11-04", datetime.now().date()))
    skip = -(-after // 60)
    size, first = -(-after // skip), skip + 1
    for s in sample():
        try:
            b = sources.naver_base(http, s["ticker"], pages=range(first, first + 2), size=size)
            got += [(s["ticker"], d, *v) for d, v in b.items() if d < END]       # 11/03 의 기준가는 11/04 봉에서 나온다 — 버린다
        except sources.Blocked:
            raise
        except sources.SourceError as e:
            print("기준가 못 받음", s["ticker"], e)
    pd.DataFrame(got, columns=["ticker", "date", "base", "base_open"]).to_csv(DATA / "base.csv", index=False)
    print(f"기준가 요청 {http.count}건 · {time.time() - t0:.0f}초 · {len({g[0] for g in got})}종목")


def v565(y, n):
    """PTW v5.65 `daily_bars.combine` 의 규칙(범위 0.3% · 3일 넘으면 네이버)으로 고른 종가 — 비교용."""
    y = y.reindex(n.index)
    lo, hi = n.low * 0.997, n.high * 1.003
    inside = (y.close >= lo) & (y.close <= hi) & (y.low >= lo) & (y.high <= hi)
    bad = ~pd.Series(np.where(n.low <= 0, (y.close / n.close - 1).abs() <= 0.01, inside), index=n.index).astype(bool)
    return n.close if int(bad.iloc[:-1].sum()) > 3 else y.close.where(~bad, n.close)


def judge():
    meta = {s["ticker"]: s for s in sample()}
    rd = lambda k: pd.read_csv(DATA / f"{k}.csv", dtype={"ticker": str, "date": str})
    Y, N, B = (dict(list(rd(k).set_index("date").groupby("ticker"))) for k in ("yahoo", "naver", "base"))
    empty = sources._frame({})
    con = db()
    marks = ",".join("?" * len(meta))
    f = pd.read_sql(f"SELECT ticker, date, close AS truth FROM daily_flows WHERE ticker IN ({marks}) AND date <= '{END}' AND close > 0 AND substr(replace(fetched_at, '-', ''), 1, 8) > date", con, params=list(meta))
    o = pd.read_sql(f"SELECT ticker, date, open AS db_open, close AS db_close FROM (SELECT * FROM daily_ohlcv UNION ALL SELECT * FROM daily_ohlcv_extra) WHERE ticker IN ({marks}) AND date BETWEEN '{START}' AND '{END}'", con, params=list(meta)).drop_duplicates(["ticker", "date"])
    con.close()
    recs, judged, plain = [], {}, {}
    for t in meta:
        n, y = N[t][sources.COLS], Y[t][sources.COLS] if t in Y else empty
        base = dict(zip(B[t].index, zip(B[t].base, B[t].base_open))) if t in B else {}
        judged[t], plain[t] = guard.judge(y, n, base, NOW), guard.judge(y, n, {}, NOW)
        old = v565(y, n)
        for r, p in zip(judged[t], plain[t]):
            recs.append(dict(ticker=t, date=r.date, ok=r.ok, reason=r.reason, close=r.close, source=r.source, level=r.level, open=r.open, yahoo=r.yahoo, naver=r.naver,
                             base=r.base, ok_nobase=p.ok, close_nobase=p.close, reason_nobase=p.reason, v565=old.get(r.date)))
    x = pd.DataFrame(recs).merge(f, how="left", on=["ticker", "date"]).merge(o, how="left", on=["ticker", "date"])
    x = x.merge(pd.concat([v[["low", "high"]].assign(ticker=t) for t, v in N.items()]).reset_index(), on=["ticker", "date"], how="left").sort_values(["ticker", "date"])
    x = x.merge(rd("base").rename(columns={"base": "raw_base"}), on=["ticker", "date"], how="left")
    near = lambda a, b: (a - b).abs() <= guard.WON
    late, halted = x.date >= guard.AFTER_MARKET, x.low <= 0
    same_scale = x.truth.notna() & (near(x.open, x.db_open) | (halted & (x.db_open == 0)))
    raw_truth = late & near(x.truth, x.raw_base) & x.raw_base.notna() & ~halted & ~near(x.base_open, x.open)
    nxt = x.groupby("ticker").yahoo.shift(-1)
    witness = near(x.yahoo, x.base) | (~late & near(x.yahoo, x.db_close))
    hit = near(x.truth, nxt) & ~near(x.truth, x.yahoo) & witness
    shifted = hit & (hit.groupby([x.ticker, (hit != hit.groupby(x.ticker).shift()).cumsum()]).transform("sum") >= 3)
    outside = ~halted & ((x.truth < x.low - guard.WON) | (x.truth > x.high + guard.WON))
    q = (x.truth / x.naver).where((x.date < guard.AFTER_MARKET) & ((x.truth - x.naver).abs() > guard.WON))
    step = (q / q.groupby(x.ticker).shift() - 1).abs() > 0.001
    block = (step | (q.isna() != q.isna().groupby(x.ticker).shift())).cumsum()
    other = q.notna() & (q.groupby([x.ticker, block]).transform("size") >= 5)
    x["why_not"] = np.select([x.truth.isna(), ~same_scale | other | raw_truth, shifted, outside], ["정답 없음", "기준 다름", "정답이 하루 밀림", "정답이 범위 밖"], "")
    for t, g in x[x.why_not.isin(["", "기준 다름"])].groupby("ticker"):        # 정지일은 시가가 없다 — 정답이 앞 봉과 같은 값이면 그 봉의 기준을 따른다
        last = None
        for i, r in g.iterrows():
            if r.low <= 0 and last is not None and last[1] == "기준 다름" and abs(last[0] - r.truth) <= guard.WON:
                x.loc[i, "why_not"] = "기준 다름"
            last = (r.truth, x.loc[i, "why_not"])
    x["comparable"] = x.why_not == ""
    eq = lambda c, g: (g[c] - g.truth).abs() <= guard.WON
    L = ["# 표본 대조 결과 (compare_sample.py judge 가 만든 파일)", "",
         f"구간 {START}~{END} · 표본 {len(meta)}종목 · 봉 {len(x)}칸 · 정답(다시 받아진 KIS 종가)은 {x.date[x.truth.notna()].min()} 부터 · 견줄 수 있는 칸 {int(x.comparable.sum())}",
         f"2027-01-01 에 한 번 받은 값이다(야후·네이버 일봉 60건 + 기준가 90건 · 1건에 약 1.05초). '그날 저녁에 야후 값이 다 들어와 있나'는 이 표로 알 수 없다.", ""]
    for lab, g in (("9/14 전", x[x.date < guard.AFTER_MARKET]), ("9/14 부터", x[x.date >= guard.AFTER_MARKET])):
        c = g[g.comparable]
        L += [f"## {lab} — 봉 {len(g)}칸 · 통과 {int(g.ok.sum())}({g.ok.mean():.0%}) · 견줄 수 있는 칸 {len(c)} · 둘 다인 칸 {int((g.ok & g.comparable).sum())}", "", "본표에서 뺀 칸: " + " · ".join(f"{k} {v}" for k, v in Counter(g.why_not[g.why_not != ""]).most_common()), "",
              "| 무엇 | 값이 있는 칸 | 정답과 같음 | 비율 | 틀린 칸의 최대 차이 |", "|---|---|---|---|---|"]
        for name, col, sel in (("야후 그대로", "yahoo", c), ("네이버 종가 그대로", "naver", c), ("스크리너 DB 종가(지금)", "db_close", c), ("네이버 기준가(다음 날 확인값)", "base", c),
                               ("v5.65 규칙", "v565", c), ("**수집기 통과값**(기준가 없이)", "close_nobase", c[c.ok_nobase]), ("**수집기 통과값**(기준가까지)", "close", c[c.ok])):
            v = sel[sel[col].notna()]
            k = eq(col, v)
            worst = ((v[col] / v.truth - 1).abs()[~k]).max() if (~k).any() else 0
            L.append(f"| {name} | {len(v)} | {int(k.sum())} | {k.mean():.2%} | {worst:.2%} |" if len(v) else f"| {name} | 0 | — | — | — |")
        for name, ok, col in (("기준가까지", "ok", "close"), ("기준가 없이", "ok_nobase", "close_nobase")):
            r = g[g[ok] & g.truth.notna()]
            odd = Counter(w or "**남음**" for w in r.why_not[~eq(col, r)])
            L += ["", f"하나도 빼지 않으면({name}): 통과값 {int(eq(col, r).sum())}/{len(r)} = 정답 · 어긋난 칸의 까닭: " + (" · ".join(f"{k} {v}" for k, v in odd.most_common()) or "없음")]
        bad = c[c.yahoo.notna() & ~eq("yahoo", c)]
        L += ["", f"야후가 틀린 {len(bad)}칸 가운데 격리하거나 바른 값으로 바꾼 칸: 기준가 없이 {int((~bad.ok_nobase | eq('close_nobase', bad)).sum())} · 기준가까지 {int((~bad.ok | eq('close', bad)).sum())}",
              "격리 이유(기준가까지): " + (" · ".join(f"{k} {v}" for k, v in Counter(g.reason[~g.ok]).most_common()) or "없음"),
              f"맞는 야후 값인데 격리한 칸: {int((eq('yahoo', c) & ~c.ok).sum())}", "통과 경로: " + " · ".join(f"{a}/{b} {n}" for (a, b), n in Counter(zip(g.source[g.ok], g.level[g.ok])).most_common()), ""]
    L += ["9/14 전의 세 줄(네이버 · DB · 수집기)은 같은 값이라 서로 독립된 증거가 아니다. 'v5.65 규칙'은 157일 창 기준이고 창 길이에 따라 달라진다(독립 검토: 86~98%) — 틀린 칸은 v5.65 도 '비공식'으로 표시하는 칸이다.", ""]
    L += ["## 종목별", "", "'실제 장외 차이' = 9/14 부터 네이버 종가가 정규장 종가(기준가 × 시가 비율)와 벌어진 정도의 평균.", "",
          "| 종목 | 무리 | 봉 | 통과(9/14~) | 격리 | 통과값 = 정답 | 격리 이유 | 실제 장외 차이 |", "|---|---|---|---|---|---|---|---|"]
    for t, s in meta.items():
        g = x[x.ticker == t]
        c, post = g[g.ok & g.comparable], g[g.date >= guard.AFTER_MARKET]
        gap = (post.naver / (post.raw_base * post.open / post.base_open) - 1).abs().mean()
        L.append(f"| {t} | {s['group']} | {len(g)} | {int(g.ok.sum())}({int(post.ok.sum())}/{len(post)}) | {int((~g.ok).sum())} | {int(eq('close', c).sum())}/{len(c)} | {' · '.join(f'{k} {v}' for k, v in Counter(g.reason[~g.ok]).most_common()) or '—'} | {f'{gap:.2%}' if gap == gap else '—'} |")
    share = x[(x.date >= guard.AFTER_MARKET) & x.yahoo.notna() & (x.open.notna())].groupby("date").apply(lambda g: ((g.yahoo - g.naver).abs() < 0.01).mean(), include_groups=False)
    L += ["", f"하루에 야후 = 네이버 종가인 비율(9/14 부터): 최저 {share.min():.0%} · 중앙 {share.median():.0%} · 최고 {share.max():.0%} (의심 문턱 {guard.SAME_SHARE:.0%})"]
    vol = x.merge(pd.concat([v[["volume"]].assign(ticker=t) for t, v in Y.items()]).reset_index().rename(columns={"volume": "yv"}), on=["ticker", "date"]).merge(
        pd.concat([v[["volume"]].assign(ticker=t) for t, v in N.items()]).reset_index().rename(columns={"volume": "nv"}), on=["ticker", "date"])
    vol = vol[vol.ok & (vol.nv > 0) & (vol.source == "yahoo")]
    L += [f"통과한 야후 봉의 거래량이 네이버와 1% 안으로 같은 비율: {((vol.yv / vol.nv - 1).abs() <= guard.VOL_TOL).mean():.2%} (n={len(vol)})"]
    L += ["", "## 임시 DB 에 두 번 쌓아 보기", ""]
    mem = DATA / "compare_tmp.db"
    mem.unlink(missing_ok=True)
    k = store.connect(mem)
    for i, at in enumerate(("20261103_203000", "20261103_213000")):
        r = [store.merge(k, t, judged[t], at) for t in meta]
        L.append(f"- {i + 1}번째: 새로 쌓음 {sum(a for a, _, _ in r)} · 격리 {sum(b for _, b, _ in r)} · 이음 상태 {dict(Counter(s for *_, s in r))} · 다툼 {k.execute('SELECT count(*) FROM disputes').fetchone()[0]}")
    k.close()
    mem.unlink()
    (OUT / "RESULT_TABLES.md").write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")
    odd = x[(x.ok & x.truth.notna() & (x.date >= guard.AFTER_MARKET) & ~eq("close", x)) | (~x.ok & (x.date >= guard.AFTER_MARKET))]
    odd[["ticker", "date", "ok", "reason", "close", "source", "yahoo", "naver", "base", "truth", "why_not"]].to_csv(OUT / "odd_cells.csv", index=False, lineterminator="\n")
    print("\n".join(L))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    {"pick": pick, "fetch": fetch, "base": fetch_base, "judge": judge}[sys.argv[1]]()
