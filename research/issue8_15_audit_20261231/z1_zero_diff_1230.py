# -*- coding: utf-8 -*-
"""12/26 의 z1_zero_diff_stage3.py(15a 전후 대조)를 12/30 run · 다음 날(12/31) · 새해 첫 배치(2027-01-04) 시각으로 다시 돌린다.
본체는 고치지 않고 run 과 날짜 글자만 바꾼 임시 사본을 돌린다. 네트워크 없음 · 캐시 읽기만.
실행: python -X utf8 z1_zero_diff_1230.py --base <고치기 전 폴더> --new <고친 뒤 폴더>   (캐시·DB 는 저장소 루트의 것)
읽는 법: 0-diff 는 ①·③ 이다. 새해 날짜의 ⑤ 는 '고치기 전엔 맞다가 비는 회사' — s2_newyear_sim.py 가 다루는 새해 문제라 여기서 걸릴 수 있다.
"""
import argparse, os, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("DQ_ROOT") or HERE.parents[1])
ap = argparse.ArgumentParser(); ap.add_argument("--base", required=True); ap.add_argument("--new", required=True)
A = ap.parse_args()
s = (ROOT / "research" / "data_quality_patch_20261226" / "z1_zero_diff_stage3.py").read_text(encoding="utf-8")
for a, b in (('"20261224"', '"20261230"'), ('"202612282030"', '"202701042030"'), ('"202612252030"', '"202612312030"')):
    assert a in s; s = s.replace(a, b)
with tempfile.TemporaryDirectory() as t:
    p = Path(t) / "z1_1230.py"; p.write_text(s, encoding="utf-8")
    r = subprocess.run([sys.executable, "-X", "utf8", str(p), "--base", A.base, "--new", A.new, "--cache", str(ROOT / "dart_cache"), "--db", str(ROOT / "history.db")])
sys.exit(r.returncode)
