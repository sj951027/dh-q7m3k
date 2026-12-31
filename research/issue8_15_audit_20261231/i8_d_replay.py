# -*- coding: utf-8 -*-
"""D. 최근 네 run 을 재무 캐시로 다시 돌린다(네트워크 없음) — stage3 의 get_annual_metrics · get_quarterly_yoy 를 그대로 부르고 _request_json 만 캐시 읽기로 바꿔 끼운다.
옛 규칙이면 저장값이 그대로 나오는가 · 새 규칙에서 달라지는 종목이 오독 종목뿐인가 · 지금 폴더(DQ_ROOT)의 코드는 어느 쪽인가. 캐시가 그 뒤 바뀌었거나 지워져 재현이 안 되는 종목은 따로 센다.
사용: python -X utf8 i8_d_replay.py            다른 날은 환경변수 DQ_RUNS=20270105,20270106
패치를 넣은 뒤 쌓인 run 에도 쓴다 — 저장값이 어느 규칙으로 쌓였는지 먼저 가리고, 오독 종목은 저장된 id 가 아니라 '옛 규칙으로 다시 읽은 id' 로 고른다
     (12/26 d_replay.py 는 저장된 id 로 골라, 적용 뒤에는 멀쩡해도 '오독 표시 0 · 두 목록이 같음 False' 가 나온다)."""
import datetime as dt
import pandas as pd
from i8_common import *

RUNS = os.environ.get("DQ_RUNS", ",".join(RUNS4)).split(","); raw, mt = {}, {}
for f in glob.glob(str(ROOT / "dart_cache" / "fin" / "*.json")):
    j = json.load(open(f, encoding="utf-8")); raw[j["k"]] = j["v"]; mt[j["k"]] = float(j.get("ts") or 0)
miss, used = [], []
def from_cache(url, params, **kw):
    k = "||".join([url] + [f"{a}={b}" for a, b in sorted(params.items()) if a != "crtfc_key"])
    if k not in raw: miss.append(k); return None, "캐시없음", ""
    used.append(k); return tuple(raw[k])
S3._request_json, S3.REQUEST_SLEEP = from_cache, 0; code = S3.find_operating_profit; keep = []
def diff(a, b, keys):
    return pd.concat([(pd.to_numeric(a[k], errors="coerce") - pd.to_numeric(b[k], errors="coerce")).abs().gt(0.051) | (a[k].isna() != b[k].isna()) if pd.api.types.is_numeric_dtype(b[k]) else a[k].fillna("").astype(str) != b[k].fillna("").astype(str) for k in keys], axis=1).any(axis=1)
for RUN in RUNS:
    class Fixed(dt.datetime):
        @classmethod
        def now(cls, tz=None): return cls(int(RUN[:4]), int(RUN[4:6]), int(RUN[6:]), 20, 30)
    S3.datetime = Fixed
    s = pd.read_sql(f"SELECT * FROM stage3_final WHERE run_id='{RUN}'", history()); keys = [k for k in list(S3.empty_annual()) + list(S3.empty_quarterly()) if k in s.columns and "message" not in k]
    res, gap, late = {}, pd.Series(False, index=s.index), pd.Series(False, index=s.index); end = dt.datetime(int(RUN[:4]), int(RUN[4:6]), int(RUN[6:]), 22, 30).timestamp()
    for lab, fn in (("옛", lambda i: find(i, id_old)), ("새", lambda i: find(i, id_exact)), ("코드", code)):
        S3.find_operating_profit = fn; rows = []
        for i, c in s.corp_code.items():
            miss.clear(); used.clear(); c = str(c).split(".")[0].zfill(8); rows.append({**S3.get_annual_metrics(c, ""), **S3.get_quarterly_yoy(c, "")}); gap[i] |= bool(miss); late[i] |= any(mt[k] > end for k in used)
        res[lab] = pd.DataFrame(rows, index=s.index)[keys]
    flag = res["옛"].annual_op_account_id.eq(NON) | res["옛"].q_op_account_id.eq(NON); saved = s.annual_op_account_id.eq(NON) | s.q_op_account_id.eq(NON)
    dold, dnew, d1 = diff(res["옛"], s, keys), diff(res["새"], s, keys), diff(res["새"], res["옛"], keys); base = "옛" if dold.sum() <= dnew.sum() else "새"; d0 = dold if base == "옛" else dnew; ok = ~d0
    print(f"run {RUN}: {len(s)}종목 · 견준 칸 {len(keys)}개 · 캐시에 없던 호출이 있는 종목 {int(gap.sum())} · 그 뒤 새로 받은 응답을 쓴 종목 {int(late.sum())}")
    print(f"  저장값은 {base} 규칙으로 쌓였다 — 그 규칙으로 다시 돌려 저장값과 같음 {int(ok.sum())}/{len(s)} · 재현 안 됨 {int(d0.sum())} (캐시 없음 {int((d0 & gap).sum())} · 그 뒤 갱신 {int((d0 & ~gap & late).sum())} · 까닭 모름 {int((d0 & ~gap & ~late).sum())}) · 재현 안 된 오독 종목 {int((d0 & flag).sum())} · 저장값에 남은 영업외손익 {int(saved.sum())}종목")
    print(f"  재현된 종목 안에서: 옛/새 규칙이 다름 {int((d1 & ok).sum())} · 오독 표시 {int((flag & ok).sum())} · 같은 목록 {bool(((d1 == flag) | ~ok).all())} · 오독 아닌데 달라짐 {int((d1 & ~flag & ok).sum())} · 오독인데 그대로 {int((~d1 & flag & ok).sum())}")
    print(f"  재현 안 된 종목 안에서(지금 캐시로): 옛/새 규칙이 다름 {int((d1 & ~ok).sum())} · 오독 표시 {int((flag & ~ok).sum())}")
    fx = [k for k in keys if k.startswith(("ocf", "dart_ocf")) or k in ("annual_year", "annual_fs_div", "q_period", "q_basis", "q_fs_div", "q_source_api")]; print(f"  현금흐름·고른 보고서 칸이 달라진 종목 {int(diff(res['새'], res['옛'], fx).sum())} · 폴더의 코드 = 옛 규칙 {not diff(res['코드'], res['옛'], keys).any()} · = 새 규칙 {not diff(res['코드'], res['새'], keys).any()}")
    keep.append(res["새"].assign(run_id=RUN, ticker=s.ticker, name=s["name"], 재현=ok)[flag])
K = pd.concat(keep)

# 고쳐 쓴 값(i8_c_scores)이 stage3 함수를 그대로 돌린 값과 같은가 — 서로 다른 길의 대조
p = OUT / "c_recent_before_after_v30.csv"
if p.exists() and set(RUNS) == set(RUNS4):
    c = pd.read_csv(p, encoding="utf-8-sig", dtype={"run_id": str, "ticker": str}); K["ticker"] = K.ticker.str.zfill(6); m = K[K.재현].merge(c, on=["run_id", "ticker"], how="outer", indicator=True); b = m[m._merge.eq("both")]
    near2 = lambda x, y: ((pd.to_numeric(b[x]) - pd.to_numeric(b[y])).abs() < 0.051) | (b[x].isna() & b[y].isna()); ok = near2("annual_yoy_%", "연간새") & near2("quarterly_yoy_%", "분기새") & near2("annual_latest_억", "연간억새")
    print(f"\nC 의 고친 값과 대조(재현된 오독 행): 짝 {len(b)} · 연간 YoY·분기 YoY·연간 영업이익이 모두 같음 {int(ok.sum())} · 한쪽에만 {m._merge.ne('both').sum()}", b[~ok][["run_id", "ticker", "annual_yoy_%", "연간새", "quarterly_yoy_%", "분기새", "상태"]].to_dict("records"))
K.to_csv(OUT / ("d_new_values.csv" if RUNS == list(RUNS4) else f"d_new_values_{RUNS[-1]}.csv"), index=False, encoding="utf-8-sig")      # 다른 날 확인용은 따로 남긴다
