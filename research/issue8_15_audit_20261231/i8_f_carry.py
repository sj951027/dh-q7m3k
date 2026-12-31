# -*- coding: utf-8 -*-
"""F. 패치를 넣은 뒤에도 남는 것 두 가지 — 읽기 전용, 수익 없음.
  ① 대형 표(large_final)는 그 종목이 마지막으로 stage3 에 들었던 날의 값을 들고 온다 → 패치 뒤에도 그 종목이 stage3 에 다시 들 때까지 옛 오독이 남는다. 최신 run 의 오독 행이 언제 값인가.
  ② 분기 칸이 '못 찾음' 이었던 행 가운데 앞선 보고서에서 영업외손익이 잡힌 회사: 고치면 값이 생기는가(캐시·dart_hist 의 응답으로)."""
import pandas as pd
from i8_common import *

h = history(); L = pd.read_sql("SELECT MAX(run_id) r FROM large_final", h).r[0]
g = pd.read_sql(f"SELECT run_id, ticker, name, marcap_rank rk, stage3_src_run src, quality_gate g FROM large_final WHERE run_id='{L}'", h); s = pd.read_sql("SELECT run_id src, ticker, annual_op_account_id a, q_op_account_id q FROM stage3_final", h)
m = g.merge(s, on=["src", "ticker"]); m = m[m.a.eq(NON) | m.q.eq(NON)]; m["묵은 달"] = m.src.str[:6]
print(f"[대형 최신 {L}] 오독 값을 든 행 {len(m)} (연간 {int(m.a.eq(NON).sum())}) · 그날 stage3 에서 온 행 {int((m.src == L).sum())} · 앞날 값을 들고 온 행 {int((m.src < L).sum())}"); print("  값이 온 달:", m["묵은 달"].value_counts().sort_index().to_dict(), "· 가장 오래된", m.src.min())
runs = sorted(pd.read_sql("SELECT DISTINCT run_id FROM large_final", h).run_id); al = pd.read_sql("SELECT run_id, ticker, stage3_src_run src FROM large_final", h).merge(s, on=["src", "ticker"]); al = al[al.a.eq(NON) | al.q.eq(NON)]
for back in (5, 10, 20, 40, 60):                       # 과거로 견줘 본 속도: back run 전에 오독 값을 들고 있던 종목 가운데 그 뒤 stage3 에 다시 든 비율
    r0 = runs[-1 - back]; x = al[al.run_id == r0].ticker; y = g.set_index("ticker").src.reindex(x); print(f"  {back} run 전({r0}) 오독 {len(x)}종목 가운데 그 뒤 stage3 에 다시 들어 값이 바뀔 수 있었던 종목 {int((y > r0).sum())}")

keep = []
for src, it in (("캐시", cache_responses()), ("dart_hist", hist_responses())):
    for api, corp, y, per, fs, items in it:
        if api != "ALL" or per == "Y": continue
        o = find(items, id_old)
        if (o or {}).get("account_id") != NON: continue
        e = find(items, id_exact); ro, rn = (S3._quarterly_from_op(z, y, per, fs, "ALL") if z else None for z in (o, e))
        if ro is None: keep.append(dict(출처=src, corp_code=corp, 보고서=f"{y} {per}", 표=fs, 새값나옴=rn is not None, 새_분기YoY=(rn or {}).get("quarterly_yoy_%"), 전년칸=[k for k in ("frmtrm_q_amount", "frmtrm_amount", "frmtrm_add_amount") if S3.parse_amount((e or {}).get(k)) is not None]))
k = pd.DataFrame(keep); k["캐시"] = k.출처.eq("캐시")
a = pd.read_sql("SELECT DISTINCT ticker, name, corp_code FROM stage3_final WHERE dart_q_status='not_found'", h); a["corp_code"] = a.corp_code.astype(str).str.split(".").str[0].str.zfill(8); z = k.merge(a, on="corp_code"); z = z[z.보고서.ge("2025")]
print(f"\n[분기] 영업외손익을 골라 YoY 를 못 낸 응답 {len(k)} (캐시 {int(k.캐시.sum())}) · 캐시 응답 가운데 새 규칙이면 값이 나옴 {int((k.캐시 & k.새값나옴).sum())}"); print(k[k.캐시].merge(a, on="corp_code", how="left").to_string(index=False)); print(" 분기 '못 찾음' 이 있던 회사의 dart_hist 응답:"); print(z[~z.캐시].groupby(["ticker", "name"]).agg(응답=("보고서", list), 새값=("새값나옴", list)).to_string())
