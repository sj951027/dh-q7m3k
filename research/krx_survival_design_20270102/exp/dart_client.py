# -*- coding: utf-8 -*-
"""이 실험 전용 OpenDART 호출 도구 — 상한 5,000회 · 분당 300 · 응답은 raw/ 에 저장(git 제외)해 두 번 부르지 않는다.
키는 본 저장소의 기존 로더(catalyst_insider.load_env)로 환경변수에만 올린다 — 출력·기록하지 않는다.
020(한도 초과)이 오면 그 자리에서 멈춘다. 모든 네트워크 시도(재시도 포함)를 calls.log 에 한 줄씩 적고 그것을 센다."""
import contextlib
import io
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw"
LOG = RAW / "calls.log"
CAP = 5000                                                      # 사용자가 정한 상한 — 시도 수 기준
GAP = 60 / 300
BASE = "https://opendart.fss.or.kr/api/"
KEEP_ALL = ("ifrs-full_Equity", "ifrs-full_EquityAttributableToOwnersOfParent", "ifrs-full_ProfitLoss", "ifrs-full_ProfitLossAttributableToOwnersOfParent", "ifrs-full_IssuedCapital")
_lock, _next, _stop = threading.Lock(), [0.0], threading.Event()
_key = None


class Stop(RuntimeError):
    pass


def main_repo():
    p = Path(os.environ.get("DHQ_MAIN", HERE.parents[3] / "dh-q7m3k"))
    return p


def _load():
    global _key
    if _key is None:
        sys.path.insert(0, str(main_repo()))
        with contextlib.redirect_stdout(io.StringIO()):
            from catalyst_insider import load_env
            load_env()
        _key = os.environ.get("DART_API_KEY", "").strip()
        if not _key:
            raise Stop("DART_API_KEY 없음")
    return _key


def used():
    return sum(1 for _ in open(LOG, encoding="utf-8")) if LOG.exists() else 0


_n = [None]


def _slot(tag):
    """상한 확인 + 속도 간격 + 기록을 한 잠금 안에서(스레드가 여럿이어도 5,000 을 넘지 않는다)."""
    with _lock:
        if _stop.is_set():
            raise Stop("멈춤")
        if _n[0] is None:
            _n[0] = used()
        if _n[0] >= CAP:
            _stop.set()
            raise Stop(f"상한 {CAP}회")
        n = datetime.now()
        if n.weekday() < 5 and (19, 55) <= (n.hour, n.minute) <= (22, 40):
            raise Stop("평일 배치 시간")
        t = max(time.monotonic(), _next[0])
        _next[0] = t + GAP
        _n[0] += 1
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{n:%Y-%m-%d %H:%M:%S}\t{tag}\n")
    d = t - time.monotonic()
    if d > 0:
        time.sleep(d)


def get(api, corp, year, fs=None, reprt="11011"):
    """저장된 응답이 있으면 그것을, 없으면 한 번 부른다. 저장하는 상태는 000·013 뿐(일시 오류는 저장하지 않는다)."""
    f = RAW / api / f"{corp}_{year}{'_' + fs if fs else ''}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    p = {"corp_code": corp, "bsns_year": str(year), "reprt_code": reprt, **({"fs_div": fs} if fs else {})}
    last = None
    for k in range(3):
        _slot(f"{api}\t{corp}\t{year}\t{fs or '-'}")
        try:
            js = requests.get(BASE + api + ".json", params={**p, "crtfc_key": _load()}, timeout=20).json()
        except (requests.RequestException, ValueError) as e:
            last = type(e).__name__                             # 예외 문구에는 주소(키)가 들어갈 수 있어 이름만 남긴다
            time.sleep(2 * (k + 1))
            continue
        st = js.get("status")
        if st == "020":
            _stop.set()
            raise Stop("020 한도 초과")
        if st in ("000", "013"):
            d = {"status": st, "list": js.get("list", [])}
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, f)
            return d
        last = st
        time.sleep(2 * (k + 1))
    return {"status": f"ERR:{last}", "list": []}


def run(jobs, workers=4):
    """jobs: [(api, corp, year, fs)]. 실패한 것만 모아 돌려준다."""
    RAW.mkdir(exist_ok=True)
    bad = []

    def one(j):
        try:
            r = get(*j)
            if r["status"].startswith("ERR"):
                bad.append((j, r["status"]))
        except Stop as e:
            bad.append((j, str(e)))
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(one, jobs))
    return bad
