# -*- coding: utf-8 -*-
"""D. 최신 run 을 재무 캐시로 다시 돌려 본다(네트워크 없음) — 옛 규칙이면 저장된 값이 그대로 나오고, 새 규칙이면 오독 종목만 달라지는가.
stage3 의 get_annual_metrics · get_quarterly_yoy 를 그대로 부르고 _request_json 만 캐시 파일 읽기로 바꿔 끼운다. 이어서 전 run 에서 '오독으로 표시되지 않은 행이 고치면 달라질 수 있는가'를 본다."""
import datetime as dt
import pandas as pd
from common08 import *

RUN = os.environ.get("DQ_RUN") or "20261224"; raw = {}      # 적용한 날 다시 돌릴 때는 DQ_RUN 에 그날 run_id
for f in glob.glob(str(ROOT / "dart_cache" / "fin" / "*.json")):
    j = json.load(open(f, encoding="utf-8")); raw[j["k"]] = j["v"]
miss = []
def from_cache(url, params, **kw):
    k = "||".join([url] + [f"{a}={b}" for a, b in sorted(params.items()) if a != "crtfc_key"])
    if k not in raw: miss.append(k); return None, "캐시없음", ""
    return tuple(raw[k])
class Fixed(dt.datetime):
    @classmethod
    def now(cls, tz=None): return cls(int(RUN[:4]), int(RUN[4:6]), int(RUN[6:]), 20, 30)
S3._request_json, S3.REQUEST_SLEEP, S3.datetime = from_cache, 0, Fixed

s = pd.read_sql(f"SELECT * FROM stage3_final WHERE run_id='{RUN}'", history()); keys = [k for k in list(S3.empty_annual()) + list(S3.empty_quarterly()) if k in s.columns and "message" not in k]
flag = s.annual_op_account_id.eq(NON) | s.q_op_account_id.eq(NON); code = S3.find_operating_profit; res = {}
for lab, fn in (("옛 규칙", lambda i: find(i, id_old)), ("새 규칙", lambda i: find(i, id_exact)), ("DQ_ROOT 의 코드", code)):
    S3.find_operating_profit = fn; miss.clear()
    res[lab] = pd.DataFrame([{**S3.get_annual_metrics(str(c).split(".")[0].zfill(8), ""), **S3.get_quarterly_yoy(str(c).split(".")[0].zfill(8), "")} for c in s.corp_code])[keys]; res[lab, "miss"] = len(miss)
def diff(a, b):
    return pd.concat([(pd.to_numeric(a[k], errors="coerce") - pd.to_numeric(b[k], errors="coerce")).abs().gt(0.051) | (a[k].isna() != b[k].isna()) if pd.api.types.is_numeric_dtype(b[k]) else a[k].fillna("").astype(str) != b[k].fillna("").astype(str) for k in keys], axis=1).any(axis=1)
d0, d1 = diff(res["옛 규칙"], s), diff(res["새 규칙"], res["옛 규칙"])
print(f"최신 run {RUN} {len(s)}종목 · 견준 칸 {len(keys)}개 · 캐시에 없던 호출 {res['옛 규칙', 'miss']}/{res['새 규칙', 'miss']}")
print(f"  옛 규칙 재현: 저장값과 같은 종목 {int((~d0).sum())}/{len(s)}", s[d0][["ticker", "name", "dart_annual_status", "dart_q_status"]].to_dict("records")[:10])
print(f"  새 규칙에서 달라진 종목 {int(d1.sum())} · 오독 표시 종목 {int(flag.sum())} · 두 목록이 같음 {bool((d1 == flag).all())}")
print("  DQ_ROOT 의 코드 = 옛 규칙", not diff(res["DQ_ROOT 의 코드"], res["옛 규칙"]).any(), "· = 새 규칙", not diff(res["DQ_ROOT 의 코드"], res["새 규칙"]).any())
ocf = [k for k in keys if k.startswith("ocf") or k.startswith("dart_ocf")]; print("  현금흐름 칸이 달라진 종목:", int((res["옛 규칙"][ocf].fillna("").astype(str) != res["새 규칙"][ocf].fillna("").astype(str)).any(axis=1).sum()))
print("  고른 보고서(연도·분기·표)가 달라진 종목:", int((res["옛 규칙"][["annual_year", "annual_fs_div", "q_period", "q_fs_div", "q_source_api"]].astype(str) != res["새 규칙"][["annual_year", "annual_fs_div", "q_period", "q_fs_div", "q_source_api"]].astype(str)).any(axis=1).sum()))

# 전 run: 오독 표시가 없는 분기 칸 중, 더 앞서 시도한 보고서에 영업외손익 줄이 1순위로 잡혔던 것(금액이 안 나와 넘어간 경우 — 고치면 보고서가 바뀔 수 있다)
bad = {(c, y, p) for a, c, y, p, f, it in [*cache_responses(), *hist_responses()] if a == "ALL" and p != "Y" and (find(it, id_old) or {}).get("account_id") == NON}
a = pd.read_sql("SELECT run_id, ticker, corp_code, q_period FROM stage3_final WHERE COALESCE(q_op_account_id,'')<>'" + NON + "'", history()); memo, hit = {}, 0
for (ym, c, q), n in a.groupby([a.run_id.str[:6], "corp_code", a.q_period.fillna("-")]).size().items():
    tries = [f"{y} {p}" for y, p in S3.build_quarterly_attempts(dt.datetime(int(ym[:4]), int(ym[4:]), 15))]; ahead = tries[:tries.index(q)] if q in tries else tries
    hit += n * any((str(c).split(".")[0].zfill(8), int(t.split()[0]), t.split()[1]) in bad for t in ahead)
print(f"전 run: 분기 칸이 오독으로 표시되지 않은 {len(a):,}행 중 앞선 보고서에 영업외손익이 잡혔던 행 {hit}")
