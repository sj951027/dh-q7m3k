# -*- coding: utf-8 -*-
"""이슈 #15 ① 실측을 12/30 run 까지 새로 낸다 — 12/26 의 m1_fin_fallback.py 를 그대로 불러 돌리고(산출은 이 폴더), 12/24 뒤 새 사례만 덧붙여 센다.
읽기 전용 · 수익 안 붙임 · 네트워크 없음.   실행: python -X utf8 s1_fin_fallback_1230.py > s1_out.txt
"""
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("DQ_ROOT") or HERE.parents[1])
os.environ["DQ_ROOT"] = str(ROOT)
SRC = ROOT / "research" / "data_quality_patch_20261226" / "m1_fin_fallback.py"
g = {"__file__": str(HERE / "m1_fin_fallback.py"), "__name__": "m1"}      # HERE 만 이 폴더로 — 목록 csv 가 12/26 폴더를 덮지 않게
exec(compile(SRC.read_text(encoding="utf-8"), str(SRC), "exec"), g)

d, new = g["d"], g["d"].run_id > "20261224"
print("\n== 12/24 뒤에 더해진 run 만")
print("run 별 행", d[new].groupby("run_id").size().to_dict())
for lab, m in (("되돌아간 연간", g["rev"]), ("되돌아간 분기(엄밀)", g["qrev"]), ("잠깐 OFS(연간)", g["flick"]), ("잠깐 OFS(분기)", g["qf"]),
               ("REQUEST_ERROR 가 남은 행", g["anyerr"]), ("그날 물어본 가장 새 분기보다 옛 분기", g["notop"]), ("연간 값이 빈 행", ~g["hv"])):
    print(f"  {lab}: {int((m & new).sum())}행 · {d[m & new].ticker.nunique()}종목")
e = d[~g["hv"] & new]
print("  연간 값이 빈 행의 메시지:", e.dart_annual_message.str.replace(r"^\d{4} ", "", regex=True).value_counts().to_dict())
c = d.run_id.map(lambda r: r[:6])
print("\n== 달마다 행 수 · 되돌아간 연간 · 되돌아간 분기 · REQUEST_ERROR 행")
print(g["pd"].DataFrame({"행": c.groupby(c).size(), "연간": g["rev"].groupby(c).sum(), "분기": g["qrev"].groupby(c).sum(), "실패표시": g["anyerr"].groupby(c).sum()}).to_string())
# 분기만 비고 연간은 있는 행 — 고친 뒤 '분기만 실패'가 이 모양이 된다. notify 의 재무 결손 알림은 ocf_pattern='데이터없음' 만 센다.
qonly = d.q_period.isna() & g["hv"]
print("\n분기만 빈 행(연간은 있음):", int(qonly.sum()), "행 · 그중 결손 알림이 세는 행(ocf_pattern='데이터없음')", int((qonly & d.ocf_pattern.eq("데이터없음")).sum()))
