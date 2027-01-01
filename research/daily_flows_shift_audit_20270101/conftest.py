# -*- coding: utf-8 -*-
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parents[1]):       # 이 폴더의 모듈 · 저장소 루트의 진짜 kis_flows
    sys.path.insert(0, str(p))
