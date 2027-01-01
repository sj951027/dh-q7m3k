# -*- coding: utf-8 -*-
"""DART 실호출 관문 — 이 시제품 폴더가 쓸 수 있는 호출은 통틀어 60건(1차 30 · 2차 30).

* 보내기 '전에' 장부(call_ledger.jsonl)에 적는다 → 실패한 호출도 센다.
* 받은 응답은 raw/ 에 남긴다(git 에 올리지 않음: 보고자 이름·생년월일·전화번호가 들어 있다).
  같은 요청은 raw/ 에서 읽고 호출하지 않는다.
* 재시도 없음. 운영 배치의 분당 600 상한과 섞이지 않게 호출 사이 1초를 쉰다.
* 인증키는 .env 의 DART_API_KEY 한 줄만 읽고, 장부·예외·출력 어디에도 남기지 않는다.
"""
import datetime as dt
import hashlib
import json
import os
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw"
LEDGER = HERE / "call_ledger.jsonl"
MAX_CALLS = 60          # 1차 30 + 2차(처음 보는 공시) 30 — 사용자 승인 2027-01-01
GAP_SEC = 1.0
BASE = "https://opendart.fss.or.kr/api/"


class BudgetExceeded(RuntimeError):
    pass


def used():
    if not LEDGER.exists():
        return 0
    return sum(1 for x in LEDGER.read_text(encoding="utf-8").splitlines() if '"event": "send"' in x)


def _key(env_path):
    k = os.environ.get("DART_API_KEY", "").strip()
    if k:
        return k
    for raw in Path(env_path).read_text(encoding="utf-8-sig").splitlines():
        if raw.strip().startswith("DART_API_KEY") and "=" in raw:
            return raw.split("=", 1)[1].strip().strip('"').strip("'")
    raise RuntimeError("DART_API_KEY 없음")


def _log(**row):
    with open(LEDGER, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def cache_path(endpoint, params):
    raw = endpoint + "?" + "&".join(f"{k}={params[k]}" for k in sorted(params))
    if endpoint == "document.xml":
        return RAW / f"doc_{params['rcept_no']}.zip"
    return RAW / f"{endpoint.split('.')[0]}_{hashlib.md5(raw.encode()).hexdigest()[:10]}.json"


def get(endpoint, params, env_path=None, session=None):
    """(bytes, 캐시적중?) — 캐시에 없으면 장부에 적고 한 번만 부른다."""
    fp = cache_path(endpoint, params)
    if fp.exists():
        return fp.read_bytes(), True
    n = used()
    if n >= MAX_CALLS:
        raise BudgetExceeded(f"DART 호출 상한 {MAX_CALLS}건에 닿음")
    key = _key(env_path)
    _log(event="send", n=n + 1, at=dt.datetime.now().isoformat(timespec="seconds"),
         endpoint=endpoint, params=params)
    time.sleep(GAP_SEC)
    t = time.monotonic()
    import requests
    try:
        r = (session or requests).get(BASE + endpoint, params={**params, "crtfc_key": key}, timeout=30)
        body, code = r.content, r.status_code
    except Exception as e:                     # 예외 글에 URL(키)이 들어갈 수 있어 종류만 남긴다
        _log(event="fail", n=n + 1, error=type(e).__name__)
        raise RuntimeError(f"DART 호출 실패: {type(e).__name__}") from None
    _log(event="recv", n=n + 1, http=code, bytes=len(body), sec=round(time.monotonic() - t, 2))
    RAW.mkdir(exist_ok=True)
    fp.write_bytes(body)
    return body, False
