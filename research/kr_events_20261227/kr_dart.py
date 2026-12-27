# -*- coding: utf-8 -*-
"""kr_dart.py — kr_events_20261227 전용 OpenDART 호출 도구 (연구용 · 2026-12-27)

모든 실측·파일럿 스크립트는 DART 를 **이 모듈로만** 부른다.
  * 키는 저장소의 .env 를 기존 로더(catalyst_insider.load_env)로 읽어 환경변수로만 쓴다 — 출력·기록하지 않는다.
  * 속도: 여러 프로세스가 같이 돌아도 합쳐서 분당 MAX_PER_MIN(기본 240) — 잠금 파일로 지킨다(DART 분당 600 상한의 40%).
  * 기록: 호출마다 calls.log 에 한 줄(시각·tag·api·키를 뺀 인자·status) — 호출량 집계의 원본.
  * 예산: tag 별 상한(KR_DART_BUDGET, 기본 150) · 오늘 합계 상한(DAY_CAP 20,000 — 하루 한도 약 4만의 절반).
  * 020(한도 초과)이 오면 STOP 파일을 만들고 그 뒤 모든 호출을 거부한다.
  * 평일 19:55~22:40 에는 부르지 않는다(배치 시간).
운영 코드·운영 DB 를 건드리지 않는다. 저장은 이 폴더 안에만.

쓰는 법:
    import os, sys; sys.path.insert(0, r"<repo>/research/kr_events_20261227")
    os.environ["KR_DART_TAG"]="probe_x"; os.environ["KR_DART_BUDGET"]="150"
    import kr_dart
    js = kr_dart.api("list", bgn_de="20160101", end_de="20160131", pblntf_detail_ty="I001", page_no=1, page_count=100)
    files = kr_dart.document("20160104000123")      # {파일이름: 본문 문자열}
    print(kr_dart.used())                            # 이 tag 가 쓴 호출 수
"""
import contextlib
import io
import json
import os
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
LOG = HERE / "calls.log"
LOCK = HERE / "rate.lock"
STOP = HERE / "STOP_020"
MAX_PER_MIN = float(os.environ.get("KR_DART_MAX_PER_MIN", "300"))
DAY_CAP = int(os.environ.get("KR_DART_DAY_CAP", "20000"))
BASE = "https://opendart.fss.or.kr/api/"

_key = None


class BudgetError(RuntimeError):
    pass


def _load_key():
    global _key
    if _key is None:
        sys.path.insert(0, str(REPO))
        with contextlib.redirect_stdout(io.StringIO()):
            from catalyst_insider import load_env
            load_env()
        _key = os.environ.get("DART_API_KEY", "").strip()
        if not _key:
            raise RuntimeError("DART_API_KEY 없음")
    return _key


def _tag():
    return os.environ.get("KR_DART_TAG", "untagged")


_cache = {"n": 0, "day": 0, "mine": 0, "tag": None}


def _counts():
    """(오늘 합계, 이 tag 합계) — 기록 파일을 100번에 한 번만 다시 읽고 그 사이는 이 프로세스 몫만 더한다."""
    c = _cache
    if c["tag"] == _tag() and c["n"] % 100 != 0:
        return c["day"], c["mine"]
    day, mine = _counts_file()
    c.update(day=day, mine=mine, tag=_tag())
    return day, mine


def _counts_file():
    if not LOG.exists():
        return 0, 0
    today = datetime.now().strftime("%Y-%m-%d")
    tag = _tag()
    day = mine = 0
    with open(LOG, encoding="utf-8") as f:
        for line in f:
            p = line.split("\t")
            if len(p) < 3:
                continue
            if p[0].startswith(today):
                day += 1
            if p[1] == tag:
                mine += 1
    return day, mine


def used():
    return _counts()[1]


def _in_batch_window():
    n = datetime.now()
    return n.weekday() < 5 and (19, 55) <= (n.hour, n.minute) <= (22, 40)


def _rate_wait():
    """프로세스 사이 합산 속도 제한 — 잠금 파일에 '다음 호출 가능 시각'을 적는다."""
    import msvcrt
    gap = 60.0 / MAX_PER_MIN
    LOCK.touch(exist_ok=True)
    with open(LOCK, "r+b") as f:
        for _ in range(600):
            try:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                time.sleep(0.05)
        else:
            raise RuntimeError("rate.lock 을 못 잡음")
        try:
            f.seek(1)
            raw = f.read(32).strip()
            try:
                nxt = float(raw) if raw else 0.0
            except ValueError:
                nxt = 0.0
            now = time.time()
            start = max(now, nxt)
            f.seek(1)
            f.write(("%-31.3f" % (start + gap)).encode())
            f.flush()
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    if start > now:
        time.sleep(start - now)


def _log(api_name, params, status):
    _cache["n"] += 1; _cache["day"] += 1; _cache["mine"] += 1
    safe = {k: v for k, v in params.items() if k != "crtfc_key"}
    with open(LOG, "a", encoding="utf-8") as f:
        f.write("%s\t%s\t%s\t%s\t%s\n" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), _tag(), api_name,
                                         json.dumps(safe, ensure_ascii=False), status))


def _guard():
    if STOP.exists():
        raise BudgetError("STOP_020 파일이 있다 — DART 한도 초과가 한 번 왔다. 더 부르지 않는다.")
    if _in_batch_window():
        raise BudgetError("평일 배치 시간(19:55~22:40) — 부르지 않는다.")
    day, mine = _counts()
    budget = int(os.environ.get("KR_DART_BUDGET", "150"))
    if mine >= budget:
        raise BudgetError("tag %s 예산 %d 건을 다 썼다." % (_tag(), budget))
    if day >= DAY_CAP:
        raise BudgetError("오늘 합계 상한 %d 건에 닿았다." % DAY_CAP)


def api(name, **params):
    """JSON API 한 번. name 예: 'list', 'elestock', 'majorstock', 'tsstkAqDecsn', 'cvbdIsDecsn' …
    돌려주는 것: dict(status, message, list …). 000 정상 · 013 자료 없음. 020 이면 STOP 을 세우고 예외."""
    import requests
    _guard()
    key = _load_key()
    q = dict(params)
    q["crtfc_key"] = key
    last = None
    for attempt in range(3):
        _rate_wait()
        try:
            r = requests.get(BASE + name + ".json", params=q, timeout=25)
            js = r.json()
            st = str(js.get("status", ""))
        except Exception as e:      # 연결 실패
            last = "REQUEST_ERROR:" + type(e).__name__
            _log(name, params, last)
            time.sleep(2 * (attempt + 1))
            continue
        _log(name, params, st)
        if st == "020":
            STOP.write_text(datetime.now().isoformat(), encoding="utf-8")
            raise BudgetError("DART 020(요청 제한) — 멈춘다.")
        if st in ("800", "900", "901") and attempt < 2:
            time.sleep(3 * (attempt + 1))
            continue
        return js
    raise RuntimeError("DART 연결 실패: %s" % last)


def document(rcept_no):
    """공시 원문(document.xml — zip). {파일이름: 문자열}. 원문이 없으면 {} (status 는 calls.log 에)."""
    import requests
    _guard()
    key = _load_key()
    _rate_wait()
    try:
        r = requests.get(BASE + "document.xml", params={"crtfc_key": key, "rcept_no": rcept_no}, timeout=40)
    except Exception as e:
        _log("document", {"rcept_no": rcept_no}, "REQUEST_ERROR:" + type(e).__name__)
        return {}
    body = r.content
    if body[:2] != b"PK":        # zip 이 아니면 오류 xml(status 가 들어 있다)
        txt = body[:300].decode("utf-8", "replace")
        st = "ERR"
        import re
        m = re.search(r"<status>(\d+)</status>", txt)
        if m:
            st = m.group(1)
        _log("document", {"rcept_no": rcept_no}, st)
        if st == "020":
            STOP.write_text(datetime.now().isoformat(), encoding="utf-8")
            raise BudgetError("DART 020(요청 제한) — 멈춘다.")
        return {}
    _log("document", {"rcept_no": rcept_no, "bytes": len(body)}, "000")
    out = {}
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        for n in z.namelist():
            raw = z.read(n)
            for enc in ("utf-8", "euc-kr", "cp949"):
                try:
                    out[n] = raw.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            else:
                out[n] = raw.decode("utf-8", "replace")
    return out


def html_to_rows(xml_text):
    """원문(DART 전용 xml/html)에서 표의 행을 뽑는다 — [[칸, 칸, …], …]. 간단한 정규식 방식(파싱 난이도 실측용)."""
    import re
    import html as _h
    rows = []
    for tr in re.findall(r"<TR[^>]*>(.*?)</TR>", xml_text, flags=re.S | re.I):
        cells = re.findall(r"<T[DHEU][^>]*>(.*?)</T[DHEU]>", tr, flags=re.S | re.I)
        cells = [re.sub(r"\s+", " ", _h.unescape(re.sub(r"<[^>]+>", " ", c))).strip() for c in cells]
        if cells:
            rows.append(cells)
    return rows


def day_total():
    return _counts()[0]
