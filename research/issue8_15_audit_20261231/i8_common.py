# -*- coding: utf-8 -*-
"""이슈 #8 실측(12/31)이 같이 쓰는 것 — 12/26 의 common08.py 를 불러 쓰고 결과만 이 폴더 out_i8/ 에 쓴다. 전부 읽기 전용 · 네트워크 없음."""
import os
import sys
from pathlib import Path

HERE8 = Path(__file__).resolve().parent
OLD26 = Path(os.environ.get("DQ_ROOT") or HERE8.parents[1]).resolve() / "research" / "data_quality_patch_20261226"
os.environ.setdefault("DQ_OUT", str(HERE8 / "out_i8"))
sys.path.insert(0, str(OLD26))
from common08 import *          # noqa: E402,F401,F403  (S3 · find · id_old · id_exact · cache_responses · hist_responses · history · ROOT · OUT · NON · EXACT · NAMES)

HIST_OLD = ROOT / "research" / "dart_history" / "dart_hist_2016_2022.db"      # noqa: F405
RUNS4 = ("20261224", "20261228", "20261229", "20261230")
