# -*- coding: utf-8 -*-
"""pilot_retire_recheck.py — 깨끗한 사건 수의 따로 짠 재계산(호출 0 · 수익률 없음).

pilot_retire.py 의 파서·제목 규칙·시장 판별을 쓰지 않는다:
  * 제목: 정규식 한 줄(공백 지움 → [첨부추가]? + 주식소각결정 + 꼬리 괄호 허용, 자회사·철회 제외)
  * 시장: rm 이 아니라 접수번호 9번째 자리(8 코스피 · 9 코스닥 · 6 코넥스)
  * 숫자: 표를 행으로 나누지 않고, 태그를 지운 글 전체에서 '1.소각할주식의종류와수 … 2.발행주식총수 …' 를 정규식으로
  * 종류: 보통주 수 > 0 이면 보통주 소각(낱말 안 봄)
결과를 out_pilot_retire.json 의 사건 목록과 접수번호 단위로 맞대 본다.
"""
import re
import sys
import json
import html
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw" / "retire"
con = sqlite3.connect("file:%s?mode=ro" % (HERE / "kr_events_pilot.db").as_posix(), uri=True)
TITLE = re.compile(r"^(\[첨부추가\])?주식소각결정(\([^)]*\))*$")
BODY = re.compile(r"1\.소각할주식의종류와수보통주식\(주\)(.*?)종류주식\(주\)(.*?)2\.발행주식총수보통주식\(주\)(.*?)종류주식\(주\)(.*?)3\.")


def n(s):
    m = re.search(r"\d[\d,]*", s)
    return int(m.group(0).replace(",", "")) if m else 0


rows = con.execute("SELECT rcept_no, corp_code, report_nm, rcept_dt FROM filing_index WHERE pblntf_ty='I' AND report_nm LIKE '%소각%' ORDER BY rcept_no").fetchall()
cand = []
for rc, cc, t, d in rows:
    t2 = re.sub(r"\s", "", t)
    if TITLE.match(t2) and "자회사" not in t2 and "철회" not in t2:
        cand.append((rc, cc, d))
stat = {"title_orig": len(cand), "konex": 0, "no_match": 0, "common0_class_only": 0, "common_pos": 0}
keep = {}
nomatch = []
for rc, cc, d in cand:
    if rc[8] == "6":
        stat["konex"] += 1
        continue
    files = json.loads((RAW / ("doc_%s.json" % rc)).read_text(encoding="utf-8"))
    txt = re.sub(r"\s", "", html.unescape(re.sub(r"<[^>]+>", "", "".join(files[k] for k in sorted(files)))))
    m = BODY.search(txt)
    if not m:
        stat["no_match"] += 1; nomatch.append(rc)
        continue
    a, b, c, e = (n(x) for x in m.groups())
    if a > 0 and c > 0:
        stat["common_pos"] += 1
        keep.setdefault((cc, d), []).append((rc, round(100.0 * a / c, 4)))
    else:
        stat["common0_class_only"] += 1
mine = {k: v[0] for k, v in keep.items()}          # 같은 회사·같은 날은 앞 것 하나
stat["common_pos_unique_corp_day"] = len(mine)
o = json.loads((HERE / "out_pilot_retire.json").read_text(encoding="utf-8"))
main_clean = {e["rcept_no"]: e for e in o["events"] if not e["excl"]}
main_unknown = {e["rcept_no"] for e in o["events"] if e["excl"].startswith("other_kind")}
mine_rc = {v[0]: v[1] for v in mine.values()}
only_mine = sorted(set(mine_rc) - set(main_clean))
only_main = sorted(set(main_clean) - set(mine_rc))
pct_diff = [rc for rc in set(mine_rc) & set(main_clean) if abs(mine_rc[rc] - main_clean[rc]["pct_ostk"]) > 1e-3]
stat.update({"main_clean": len(main_clean), "both": len(set(mine_rc) & set(main_clean)), "only_recheck": only_mine, "only_main": only_main,
             "only_recheck_explained_as_unknown_common": sorted(set(only_mine) & main_unknown), "pct_mismatch": pct_diff, "no_match_list": nomatch[:20]})
(HERE / "out_pilot_retire_recheck.json").write_text(json.dumps(stat, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(stat, ensure_ascii=False, indent=1))
