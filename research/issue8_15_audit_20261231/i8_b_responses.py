# -*- coding: utf-8 -*-
"""B. 재무 응답 전수 — 지금 규칙의 낱말이 닿는 계정 id 전부(집힌 줄만이 아니라 모든 줄), 정확 일치로 바꿀 때 달라지는 응답, 이름으로 집힌 수상한 줄, 현금흐름 쪽 부분 일치.
한계: dart_hist 두 DB 는 받을 때 정해진 계정만 남긴 것이라 '이름 일부 일치' 는 운영 캐시(응답 전체)에서만 온전히 본다."""
import collections, sys
import pandas as pd
from i8_common import *

C = collections.Counter; SRC = {"cache": ("캐시", lambda: cache_responses()), "new": ("2022~2026", lambda: hist_responses()), "old": ("2015~2022", lambda: hist_responses(HIST_OLD))}
part = sys.argv[1]; src, it = SRC[part]; NM = ("영업이익", "영업손실", "영업손익")
n, pick, diff, sus, opids, opnm, ocf, ocfsus, odd, rate = C(), C(), [], [], C(), C(), C(), [], C(), C()
ocfids = C()
brief = lambda i: (i.get("sj_div"), i.get("account_id"), i.get("account_nm"), S3.amount_to_억(S3.parse_amount(i.get("thstrm_amount"))))
for api, corp, y, per, fs, items in it():
    for f in ([fs] if api == "ALL" else ["CFS", "OFS"]):
        its = items if api == "ALL" else S3.filter_items_by_fs(items, f)
        if not its: continue
        n[api] += 1; key = dict(출처=src, api=api, corp_code=corp, 연도=y, 기간=per, 표=f)
        for i in its:
            a, nm, sj = i.get("account_id"), i.get("account_nm") or "", i.get("sj_div")
            if a is not None and (a != a.strip() or (a not in EXACT and a.strip().lower() in {e.lower() for e in EXACT})): odd[a] += 1
            if S3._is_is_like(i):
                if id_old(a or ""): opids[a] += 1
                elif any(w in nm for w in NM): opnm[(a or "(id 없음)", nm.strip())] += 1
            if sj == "CF" and any(k.lower() in (a or "").lower() for k in S3._OCF_ACCOUNT_ID_KEYWORDS): ocfids[a] += 1
        o, e, now = find(its, id_old), find(its, id_exact), S3.find_operating_profit(its)
        n["코드=옛 규칙"] += now is o; n["코드=정확 일치"] += now is e; rate[y, (o or {}).get("account_id") == NON] += 1
        by = "-" if not e else "id" if id_exact(e.get("account_id") or "") else "이름 정확" if (e.get("account_nm") or "").strip() in NAMES else "이름 일부"
        pick[by, (e or {}).get("account_id") or ("(못 찾음)" if not e else "(id 없음)")] += 1
        if o is not e: diff.append({**key, "옛id": o.get("account_id"), "옛이름": o.get("account_nm"), "새id": (e or {}).get("account_id"), "새이름": (e or {}).get("account_nm"), "새방법": by, "옛_억": brief(o)[3], "새_억": brief(e)[3] if e else None})
        std = (e or {}).get("account_id") in (None, "", "-표준계정코드 미사용-")
        nm = (e or {}).get("account_nm") or ""
        if e and ((by == "이름 일부") or (by != "id" and not std) or (by == "id" and not any(w in nm.replace(" ", "") for w in NM))):
            sus.append({**key, "방법": by, "id": e.get("account_id"), "이름": nm, "억": brief(e)[3], "같은 표의 다른 이익 줄": str([brief(i)[1:] for i in its if S3._is_is_like(i) and i is not e and ("영업" in (i.get("account_nm") or "") or id_old(i.get("account_id") or ""))][:5])})
        c = S3.find_operating_cash_flow(its)
        if c:
            ci = c.get("account_id") or "(id 없음)"; ocf[ci] += 1; cn = (c.get("account_nm") or "").replace(" ", "")
            if ci not in ("ifrs-full_CashFlowsFromUsedInOperatingActivities", "ifrs_CashFlowsFromUsedInOperatingActivities"):
                others = [brief(i)[1:] for i in its if i.get("sj_div") == "CF" and i is not c and "영업활동" in (i.get("account_nm") or "").replace(" ", "")]
                ocfsus.append({**key, "id": ci, "이름": c.get("account_nm"), "억": brief(c)[3], "다른 영업활동 줄": str(others[:5])})
print(f"[{src}] 응답 {dict(n)}")
print(" 손익계산서 줄 가운데 옛 낱말이 든 id 전부:", dict(opids.most_common()))
print(" 앞뒤 공백·대소문자만 다른 영업이익 id:", dict(odd) or "없음")
print(" 새 규칙이 집는 길:", {f"{a} · {b}": v for (a, b), v in pick.most_common()})
d = pd.DataFrame(diff); d.to_csv(OUT / f"b_changed_{part}.csv", index=False, encoding="utf-8-sig")
if len(d): print(f" 달라지는 응답 {len(d)} · 회사 {d.corp_code.nunique()} · 옛 id {d.옛id.value_counts().to_dict()} · 새 방법 {d.새방법.value_counts().to_dict()} · 새로 못 찾음 {int(d.새이름.isna().sum())} · 부호 반대 {int((d.옛_억 * d.새_억 < 0).sum())}")
else: print(" 달라지는 응답 0")
print(" 영업외손익을 집는 비율(연도별 응답):", {y: f"{rate[y, True]}/{rate[y, True] + rate[y, False]}" for y in sorted({k[0] for k in rate})})
s = pd.DataFrame(sus); s.to_csv(OUT / f"b_suspect_op_{part}.csv", index=False, encoding="utf-8-sig"); print(f" 따로 볼 영업이익 줄 {len(s)}"); print(s.groupby(["방법", "id", "이름"], dropna=False).size().to_string() if len(s) else "")
c = pd.DataFrame(ocfsus); c.to_csv(OUT / f"b_suspect_ocf_{part}.csv", index=False, encoding="utf-8-sig"); print(" 영업현금흐름이 집는 id:", dict(ocf.most_common())); print(" 현금흐름표 줄 가운데 낱말이 든 id 전부:", dict(ocfids.most_common()))
print(c.groupby(["id", "이름"]).size().sort_values(ascending=False).head(60).to_string() if len(c) else "")
if part == "cache": print(" 이름에 영업이익·손실·손익이 든, 낱말 없는 id 의 줄(응답 전체가 남은 캐시):"); print(pd.Series(opnm).groupby(level=1).sum().sort_values(ascending=False).head(60).to_string())
