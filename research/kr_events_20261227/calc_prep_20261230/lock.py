# -*- coding: utf-8 -*-
"""lock.py — 시세 결합 잠금. 시세를 읽는 길은 common.load_real(token) 하나이고, token 은 require() 만 만든다.

열리는 조건(전부): ① --price-join ② 사용자가 만든 UNLOCK.json(정한 승인 글 · 승인 날짜 ≥ 판정문 날짜) ③ 오늘 ≥ 2027-01-04 ④ lv_e 2차 창 판정문 파일이 있음(내용은 안 읽음)
⑤ 등록 때의 규칙·표본 지문 그대로 + 얼린 코드·사건 DB 그대로 ⑥ 평일 배치 시간(19:55~22:40) 아님 ⑦ 순서: 눈금·건수 → 문서에 표시 적기 → 신탁 결합 → 소각 결합 · 눈금과 건수 어느 쪽도 '멈춤'이 아님
⑧ 결합은 한 번만(실행 기록과 결과 파일 둘 다 본다) ⑨ 눈금·건수 때와 같은 시세 DB(지문).
불러오기만 해도 봉인된다: 이 프로세스의 바깥 연결과 시세·운영 DB 열기(sqlite3.connect · ATTACH)를 막는다. 풀린 뒤에도 ohlcv_10y.db 하나만 열린다.
한계: 이 폴더의 스크립트로 돌릴 때의 실수를 막는 장치다. 이 모듈보다 먼저 열어 둔 연결이나 다른 스크립트가 시세를 여는 것은 못 막는다(그렇게 만든 시세판을 Mkt 에 넣는 것은 막는다)."""
import datetime as dt, hashlib, json, os, re, socket, sqlite3, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent; KR = HERE.parent; REPO = KR.parents[1]
PRICE_DB = (REPO / ".." / "dh-q7m3k-data" / "ohlcv_10y.db").resolve()
UNLOCK, RUNS, OUT = HERE / "UNLOCK.json", HERE / "runs.jsonl", HERE / "out"
NOT_BEFORE = dt.date(2027, 1, 4); PHRASE = "lv_e 2차 창 판정이 끝났고 신탁·소각 시세 결합을 승인한다"
PREREG = {"trust": KR / "PREREG_trust_contract_20261228.md", "retire": KR / "PREREG_buyback_cancel_20261228.md"}
_COMMON = [HERE / "lock.py", HERE / "common.py", REPO / "research/lib/tenyr.py", REPO / "research/lib/event_day.py", KR / "out_prereg_freeze.json"]
FILES = {"trust": _COMMON + [HERE / "trust_calc.py", KR / "pilot_trust.db", KR / "kr_events_pilot.db"], "retire": _COMMON + [HERE / "retire_calc.py", KR / "prereg_counts_retire.py", KR / "pilot_retire.db", KR / "kr_events_pilot.db"]}
# 등록 커밋(2026-12-28 밤)의 값 — 규칙 §1~§10 과 표본 목록. 이것과 다르면 얼리지도 열지도 않는다
REGISTERED = {"trust": "aae4f143a52ef0cbeba114e99e48d6a91eb0fda071007005a27005e7d0a81ebb", "retire": "49ff6c69ef1bea9bc7748a6445f5f345f098e920dd831806428929bc3ae7337b", "sample": "0eb2f492e8b6e858288950f7721ed00de8a7a6f07c8095ec97175013c0e86dd5"}
STAGES = ("calibrate", "count", "join", "aux")
MEMO = "보완 메모(trust-H2-hold-20261230)"      # 'H2 만 보류' 규칙(사용자 확정 12/30)은 등록 글에 없던 것이라, 눈금을 재기 전에 신탁 사전등록 끝의 보완 메모에 이 글자 그대로 적혀 있어야 한다


class Locked(RuntimeError):
    pass


# ── 봉인 ──
_real_connect = getattr(sqlite3.connect, "_real", sqlite3.connect); _open_db = None
_BLOCK = re.compile(r"ohlcv|history[^/\\]*\.db|dh-q7m3k-data|position|earnings", re.I)


def _connect(database, *a, **k):
    s = os.fsdecode(database) if isinstance(database, (bytes, os.PathLike)) else str(database)
    if _BLOCK.search(s) and not (_open_db and s == _open_db):
        raise Locked("잠김 — 시세·운영 DB 를 열 수 없다: " + Path(s.split("?")[0]).name)
    c = _real_connect(database, *a, **k)
    c.set_authorizer(lambda act, x, *r: sqlite3.SQLITE_DENY if act == sqlite3.SQLITE_ATTACH and _BLOCK.search(str(x)) else sqlite3.SQLITE_OK); return c


_connect._real = _real_connect


def _no_net(*a, **k):
    raise Locked("바깥 연결 금지")


def seal():
    sqlite3.connect = _connect; sqlite3.dbapi2.connect = _connect
    for o, n in ((socket.socket, "connect"), (socket.socket, "connect_ex"), (socket, "create_connection"), (socket, "getaddrinfo")):
        setattr(o, n, _no_net)


# ── 지문 ──
def sha(p):
    """글 파일은 줄바꿈(CRLF/LF)을 맞춘 뒤 — 다시 꺼내기만 해도 달라지지 않게."""
    p = Path(p)
    if p.suffix in (".py", ".json", ".md"):
        return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def rules_sha(p):
    """사전등록의 규칙 부분(§1~§10)만. §11(결과 자리)과 문서 끝은 나중에 채우게 돼 있어 뺀다."""
    t = Path(p).read_text(encoding="utf-8").replace("\r\n", "\n"); a, b = t.find("\n## 1."), t.find("\n## 11.")
    if not 0 < a < b:
        raise Locked("사전등록 문서에서 §1~§10 을 못 찾음: " + Path(p).name)
    return hashlib.sha256(t[a:b].encode()).hexdigest()


def registered():
    """등록 때와 다른 것의 목록."""
    bad = [f"사전등록 규칙({a})이 등록 때와 다르다" for a, p in PREREG.items() if rules_sha(p) != REGISTERED[a]]
    return bad + ([] if sha(KR / "out_prereg_freeze.json") == REGISTERED["sample"] else ["확정 표본 목록이 등록 때와 다르다"])


def manifest(axis):
    return HERE / f"code_manifest_{axis}.json"


def fingerprint(axis):
    return {(str(p.relative_to(REPO)).replace("\\", "/") if REPO in p.parents else p.name): sha(p) for p in FILES[axis]}


def runs():
    if not RUNS.exists(): return []
    out = []
    for n, x in enumerate(RUNS.read_text(encoding="utf-8").splitlines(), 1):
        if x.strip():
            try: out.append(json.loads(x))
            except ValueError: raise Locked(f"실행 기록 {RUNS.name} {n}번째 줄이 깨졌다 — 지우지 말고 사용자에게 알린다") from None
    return out


def log_run(**k):
    with open(RUNS, "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(at=dt.datetime.now().isoformat(timespec="seconds"), **k), ensure_ascii=False) + "\n")


def joined(axis):
    """진짜 결합 값이 나온 적이 있나 — 기록이나 결과 파일 어느 하나라도."""
    return (OUT / f"{axis}_join.json").exists() or any(r["axis"] == axis and r["stage"] == "join" and r["status"] == "done" for r in runs())


def freeze(axis, reason=None, verify=True):
    """코드 얼리기(축마다). 그 축의 결합 값이 나온 뒤에는 못 한다. 이미 돌린 단계가 있으면 사유가 필요하고, 눈금·건수부터 다시 한다."""
    if joined(axis): raise Locked(f"{axis} 결합 값이 나온 뒤에는 코드를 다시 얼릴 수 없다")
    if registered(): raise Locked(" / ".join(registered()))
    used = any(r["axis"] == axis and r["stage"] in STAGES for r in runs())
    if used and not reason: raise Locked("이미 돌린 단계가 있다 — 다시 얼리려면 사유(--reason)를 적는다")
    if verify and not __import__(axis + "_calc").selfcheck(): raise Locked("자체 점검이 어긋난다")
    m = manifest(axis); old = json.loads(m.read_text(encoding="utf-8"))["files"] if m.exists() else {}; f = fingerprint(axis)
    m.write_text(json.dumps(dict(made=dt.datetime.now().isoformat(timespec="seconds"), reason=reason, files=f), ensure_ascii=False, indent=1), encoding="utf-8")
    if used: log_run(axis=axis, stage="freeze", status="done", code=sha(m), reason=reason, changed=sorted(k for k in f if old.get(k) != f[k]))
    return f


def tag(axis, stage):
    """그 단계 결과 파일의 짧은 지문 — 사전등록 문서에 적는 표시. 예: trust-calibrate:1a2b3c4d"""
    return f"{axis}-{stage}:{sha(OUT / f'{axis}_{stage}.json')[:8]}"


# ── 열쇠 ──
class Token:
    def __init__(self, key, axis, stage, code, price=None):
        if key is not _KEY:
            raise Locked("token 은 require() 로만 만든다")
        self.axis, self.stage, self.code, self.price = axis, stage, code, price


_KEY = object()


def allow(M, axis, stage):
    """진짜 시세판이면 지금 단계의 열쇠로 연 것인지 본다(꾸민 판은 열쇠가 없다)."""
    t = getattr(M, "token", None)
    if t is not None and (t.axis, t.stage) != (axis, stage):
        raise Locked(f"이 시세판은 {t.axis}/{t.stage} 용으로 열었다 — {axis}/{stage} 에 쓸 수 없다")


def _unlock(now):
    """승인 파일과 판정문. 까닭 목록."""
    try:
        u = json.loads(UNLOCK.read_text(encoding="utf-8-sig"))
    except OSError:
        return ["사용자 승인 파일 UNLOCK.json 이 없다"]
    except ValueError:
        return ["UNLOCK.json 을 못 읽는다(형식)"]
    if not isinstance(u, dict): return ["UNLOCK.json 의 형식이 다르다"]
    why = [] if u.get("approved_by") == "user" and u.get("phrase") == PHRASE else ["UNLOCK.json 의 approved_by·phrase 가 정한 글과 다르다"]
    v = str(u.get("lv_e_w2_verdict", "")); m = re.fullmatch(r"VERDICT_(\d{8})_lv_e_w2\.md", v); lo = NOT_BEFORE.strftime("%Y%m%d")
    if not (m and lo <= m.group(1) <= now.strftime("%Y%m%d") and (REPO / v).is_file()):
        return why + ["lv_e 2차 창 판정문(VERDICT_YYYYMMDD_lv_e_w2.md)이 저장소 루트에 없다"]
    try:
        d = dt.date.fromisoformat(str(u.get("approved_date")))
    except ValueError:
        return why + ["승인 날짜가 날짜가 아니다"]
    return why + ([] if m.group(1) <= d.strftime("%Y%m%d") <= now.strftime("%Y%m%d") else ["승인 날짜가 판정문보다 앞이거나 앞날이다"])


def check(axis, stage, flag=False, now=None, resume=None):
    """풀 수 없는 까닭 전부(빈 목록이면 통과). 시세를 열지 않는다."""
    now = now or dt.datetime.now(); why = []
    if axis not in PREREG or stage not in STAGES:
        return [f"모르는 단계: {axis}/{stage}"]
    R = runs()
    if not flag: why.append("--price-join 표시가 없다")
    why += _unlock(now)
    if now.date() < NOT_BEFORE: why.append(f"오늘({now:%Y-%m-%d})이 {NOT_BEFORE} 앞이다")
    if now.weekday() < 5 and (19, 55) <= (now.hour, now.minute) <= (22, 40): why.append("평일 배치 시간(19:55~22:40)")
    env = os.environ.get("OHLCV_10Y_DB")
    if not PRICE_DB.is_file() or (env and Path(env).resolve() != PRICE_DB): why.append("시세 DB 가 정한 자리의 10년판이 아니다")
    if axis == "trust" and MEMO not in PREREG[axis].read_text(encoding="utf-8").partition("\n## 11.")[2]: why.append(f"신탁 사전등록 §11 뒤(문서 끝)에 '{MEMO}' 가 아직 없다")
    why += registered(); code, m = None, manifest(axis)
    if not m.exists():
        why.append(f"코드를 얼리지 않았다({m.name} 없음)")
    else:
        want, got = json.loads(m.read_text(encoding="utf-8"))["files"], fingerprint(axis); bad = sorted(k for k in set(want) | set(got) if want.get(k) != got.get(k)); code = sha(m)
        if bad: why.append("얼린 뒤 바뀐 것: " + ", ".join(bad))
    done = lambda s: any(r["axis"] == axis and r["stage"] == s and r["status"] == "done" and r["code"] == code for r in R)
    if stage in ("join", "aux"):
        doc = PREREG[axis].read_text(encoding="utf-8")
        for s in ("calibrate", "count"):
            f = OUT / f"{axis}_{s}.json"
            if not done(s) or not f.exists(): why.append(f"{axis} {s} 를 지금 코드로 끝내지 않았다"); continue
            if tag(axis, s) not in doc: why.append(f"사전등록 문서에 '{tag(axis, s)}' 를 아직 안 적었다(§11 제목 아래나 문서 끝)")
            j = json.loads(f.read_text(encoding="utf-8")); m = j.get("metric", {})
            if (axis, s) == ("trust", "calibrate") and not (set(m) == {"up5", "T4", "x40"} and j.get("h2_hold") is m["x40"]["stop"] and j.get("stop") is (m["up5"]["stop"] or m["T4"]["stop"] or any(z["broken"] for z in m.values()))): why.append("신탁 눈금 파일의 멈춤·보류 표시가 지표 값과 안 맞는다")
            if j.get("stop") is not False: why.append({"calibrate": "눈금 시험이 '멈춤'이다 — 방법을 다시 적어야 한다", "count": "표본 부족 — 판정하지 않고 멈춘다"}[s])
    if axis == "retire" and stage in ("join", "aux") and not joined("trust"): why.append("신탁 결합이 먼저다")
    if stage == "aux" and not (done("join") and (OUT / f"{axis}_join.json").exists()): why.append(f"{axis} 주 계산이 먼저다")
    if stage == "join":
        if joined(axis): why.append("진짜 결합은 한 번뿐이다(값이 이미 있다)")
        elif any(r["axis"] == axis and r["stage"] == "join" for r in R) and not resume: why.append("결합이 도중에 끊긴 기록이 있다 — 사유(--resume)를 적어야 다시 돈다")
    return why


def same_price(axis, stage, price):
    """눈금·건수(와 결합) 때의 시세 DB 와 같은가."""
    if stage not in ("join", "aux"): return True
    code = sha(manifest(axis)); return {r.get("price") for r in runs() if r["axis"] == axis and r["status"] == "done" and r["code"] == code and r["stage"] in ("calibrate", "count", "join")} == {price}


def require(axis, stage, flag=False, resume=None):
    global _open_db
    seal(); why = check(axis, stage, flag, resume=resume)
    if why:
        raise Locked("시세 결합 잠김 — " + " / ".join(why))
    price = sha(PRICE_DB)
    if not same_price(axis, stage, price):
        raise Locked("시세 결합 잠김 — 시세 DB 가 눈금·건수를 잰 뒤 바뀌었다")
    code = sha(manifest(axis)); log_run(axis=axis, stage=stage, status="started", code=code, price=price, resume=resume)
    _open_db = f"file:{PRICE_DB}?mode=ro"
    return Token(_KEY, axis, stage, code, price)


def finish(token):
    log_run(axis=token.axis, stage=token.stage, status="done", code=token.code, price=token.price)


seal()
if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--freeze"] and len(a) >= 2 and a[1] in PREREG:
        print(json.dumps(freeze(a[1], " ".join(a[3:]) if a[2:3] == ["--reason"] else None), ensure_ascii=False, indent=1))
    else:
        for x in PREREG:
            for s in STAGES:
                print(x, s, "|", " / ".join(check(x, s, flag="--price-join" in a)) or "열 수 있음")
