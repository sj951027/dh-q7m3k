# -*- coding: utf-8 -*-
"""호출 상한 관문 — 실제 네트워크를 부르지 않는다."""
import json

import dart_gate as g
import pytest


class Fake:
    def __init__(self, fail=False):
        self.n, self.fail = 0, fail

    def get(self, url, params, timeout):
        self.n += 1
        if self.fail:
            raise OSError("https://x/?crtfc_key=" + params["crtfc_key"])
        return type("R", (), dict(content=b"ok", status_code=200))()


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(g, "RAW", tmp_path / "raw")
    monkeypatch.setattr(g, "LEDGER", tmp_path / "ledger.jsonl")
    monkeypatch.setattr(g, "GAP_SEC", 0)
    monkeypatch.setattr(g, "MAX_CALLS", 2)
    monkeypatch.setenv("DART_API_KEY", "SECRET-KEY")
    return tmp_path


def test_cap_cache_and_secret(box):
    f = Fake()
    assert g.get("list.json", dict(a="1"), session=f) == (b"ok", False)
    assert g.get("list.json", dict(a="1"), session=f) == (b"ok", True)        # 캐시 — 세지 않는다
    g.get("list.json", dict(a="2"), session=f)
    with pytest.raises(g.BudgetExceeded):
        g.get("list.json", dict(a="3"), session=f)
    assert f.n == 2 and "SECRET-KEY" not in (box / "ledger.jsonl").read_text(encoding="utf-8")


def test_failed_call_counts_and_hides_key(box):
    with pytest.raises(RuntimeError) as e:
        g.get("list.json", dict(a="1"), session=Fake(fail=True))
    assert "SECRET-KEY" not in str(e.value) and g.used() == 1


def test_this_prototype_stayed_within_thirty():
    L = [json.loads(x) for x in (g.HERE / "call_ledger.jsonl").read_text(encoding="utf-8").splitlines()]
    assert sum(x["event"] == "send" for x in L) <= 30 and not any("crtfc_key" in json.dumps(x) for x in L)
