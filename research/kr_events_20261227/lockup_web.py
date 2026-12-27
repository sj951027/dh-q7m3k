# -*- coding: utf-8 -*-
"""lockup_web.py — probe_lockup 전용 웹 요청 도구(로그인·키 없음). SEIBro 는 합쳐 40회 상한, 1.2초 간격.
호출마다 raw/lockup_web.log 에 한 줄. 본문은 raw/lockup/ 에 저장(.gitignore)."""
import json, time, hashlib
from pathlib import Path
import requests

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw" / "lockup"
RAW.mkdir(parents=True, exist_ok=True)
LOG = HERE / "raw" / "lockup_web.log"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
CAP = {"seibro": 40, "kind": 25, "datago": 12, "other": 12}
S = requests.Session()
S.headers.update({"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})


def _count(site):
    if not LOG.exists():
        return 0
    return sum(1 for l in LOG.read_text(encoding="utf-8").splitlines() if l.split("\t")[1] == site)


def site_of(url):
    if "seibro.or.kr" in url:
        return "seibro"
    if "kind.krx.co.kr" in url:
        return "kind"
    if "data.go.kr" in url:
        return "datago"
    return "other"


def fetch(url, name, method="GET", data=None, headers=None, enc=None):
    site = site_of(url)
    n = _count(site)
    if n >= CAP[site]:
        raise RuntimeError("web cap reached: %s %d" % (site, n))
    time.sleep(1.2)
    t0 = time.time()
    try:
        r = S.request(method, url, data=data, headers=headers or {}, timeout=30)
        st, body = r.status_code, r.content
        if enc:
            text = body.decode(enc, "replace")
        else:
            r.encoding = r.apparent_encoding if "charset" not in r.headers.get("content-type", "").lower() else r.encoding
            text = r.text
    except Exception as e:  # noqa
        st, body, text = -1, b"", "ERR %r" % (e,)
    (RAW / name).write_bytes(body)
    with LOG.open("a", encoding="utf-8") as f:
        f.write("%s\t%s\t%s\t%s\t%s\t%d\t%.2f\t%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), site, method, url[:200],
                st, len(body), time.time() - t0, name))
    return st, text


def counts():
    return {s: _count(s) for s in CAP}
