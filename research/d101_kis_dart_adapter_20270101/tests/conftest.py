# -*- coding: utf-8 -*-
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from harness import guard  # noqa: E402


@pytest.fixture(autouse=True, scope="session")
def _no_network():
    """시험 전체에서 바깥 접속을 막는다."""
    guard.block_network()
