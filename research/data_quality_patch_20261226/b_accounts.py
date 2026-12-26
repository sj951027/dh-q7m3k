# -*- coding: utf-8 -*-
"""B·D. 재무 응답 전수 — 지금 코드가 집는 계정 id · 두 수정안(정확 일치 / NonOperating 만 제외) 비교 · '바뀌어야 할 것만 바뀌나'.
2015~2022 분은 dart_hist_2016_2022.db 가 있을 때만(환경변수 DQ_HIST_OLD 로 경로 지정)."""
import collections
import pandas as pd
from common08 import *

C = collections.Counter
old_db = os.environ.get("DQ_HIST_OLD") or ROOT / "research" / "dart_history" / "dart_hist_2016_2022.db"
SRC = (("캐시(배치)", cache_responses()), ("dart_hist 2022~2026", hist_responses()), ("dart_hist 2015~2022", hist_responses(old_db)))
picked, n, code_is, newpick, sj, years, ocf, blind, namewrong, contin, twoid = C(), C(), C(), C(), C(), C(), C(), C(), C(), C(), C()
diff = []
for src, it in SRC:
    for api, corp, y, per, fs, items in it:
        for f in ([fs] if api == "ALL" else ["CFS", "OFS"]):
            its = items if api == "ALL" else S3.filter_items_by_fs(items, f)
            if not its: continue
            o, e, x, now = find(its, id_old), find(its, id_exact), find(its, id_skip_non), S3.find_operating_profit(its)
            n[src] += 1; oid = (o or {}).get("account_id") or ("(찾지 못함)" if not o else "(id 없음)")
            how = "-" if not o else ("id" if id_old(o.get("account_id") or "") else "이름")
            picked[(src, how, oid)] += 1; years[(src, y)] += oid == NON
            code_is[(src, "옛 규칙과 같음", now is o)] += 1; code_is[(src, "정확 일치와 같음", now is e)] += 1
            if e is not x: n["두 안이 다름"] += 1
            for rule, r, ok in (("옛", o, id_old), ("새", e, id_exact)):       # 이름에 '계속영업·중단영업'이 든 줄을 집었나
                if r and any(w in (r.get("account_nm") or "") for w in ("계속영업", "중단영업")):
                    contin[(rule, "id 로" if ok(r.get("account_id") or "") else "이름으로", src, corp, y, per, f, r.get("account_id"), r.get("account_nm"))] += 1
            twoid[(src, sum(S3._is_is_like(i) and id_exact(i.get("account_id") or "") for i in its) > 1)] += 1
            if o is not e:
                diff.append(dict(출처=src, corp_code=corp, 연도=y, 기간=per, 표=f, 옛id=oid, 옛이름=(o or {}).get("account_nm"), 새id=(e or {}).get("account_id"), 새이름=(e or {}).get("account_nm"),
                                 옛금액=S3.amount_to_억(S3.parse_amount((o or {}).get("thstrm_amount"))), 새금액=S3.amount_to_억(S3.parse_amount((e or {}).get("thstrm_amount")))))
            if e and id_exact(e.get("account_id") or ""):       # id 를 모르는 회사라면 이름만으로도 같은 줄을 집을까
                b = find([dict(i, account_id="") for i in its], id_exact); same = b is not None and b.get("account_nm") == e.get("account_nm") and b.get("thstrm_amount") == e.get("thstrm_amount")
                blind[(src, same)] += 1
                if not same: namewrong[(src, e.get("account_nm"), (b or {}).get("account_nm"))] += 1
            c = S3.find_operating_cash_flow(its)
            if c: ocf[(src, c.get("account_id"), "CF")] += 1
print("응답 수:", dict(n)); print("\n지금 코드(HEAD)가 집는 줄:")
p = pd.DataFrame([dict(출처=k[0], 방법=k[1], 계정id=k[2], 응답=v) for k, v in picked.items()]).sort_values(["출처", "응답"], ascending=[True, False])
p.to_csv(OUT / "b_picked_ids.csv", index=False, encoding="utf-8-sig"); print(p.to_string(index=False))
d = pd.DataFrame(diff); d.to_csv(OUT / "b_changed_responses.csv", index=False, encoding="utf-8-sig")
print(f"\n정확 일치로 바꾸면 달라지는 응답 {len(d)} · 옛 id 별 {d.옛id.value_counts().to_dict()} · 새 id 별 {d.새id.fillna('없음').value_counts().to_dict()}")
print("  새 이름:", d.새이름.value_counts().to_dict()); print("  새로 못 찾음:", int(d.새이름.isna().sum()), "· 회사", d.corp_code.nunique())
a = d.dropna(subset=["옛금액", "새금액"]); print("  부호가 반대:", int((a.옛금액 * a.새금액 < 0).sum()), "/", len(a)); print("  연도별:", {k: v for k, v in years.items() if v})
print("두 안(정확 일치 / NonOperating 만 제외)이 다른 응답:", n["두 안이 다름"])
print("DQ_ROOT 의 코드:", {f"{k[0]} · {k[1]} · {k[2]}": v for k, v in code_is.items()})
print("id 를 지우고 이름만으로 골라도 같은 줄:", dict(blind)); print("  다른 줄(id 로 집은 이름 → 이름만으로 집은 이름):", namewrong.most_common(12))
print("이름에 '계속영업·중단영업'이 든 줄을 집은 응답:", dict(contin) or 0); print("영업이익 id 줄이 둘 이상인 응답:", {k[0]: v for k, v in twoid.items() if k[1]} or 0)
print("\n영업현금흐름이 집는 id:"); [print("  ", k[:2], v) for k, v in ocf.most_common()]
