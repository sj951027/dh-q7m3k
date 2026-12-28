# -*- coding: utf-8 -*-
"""실패한 단계가 알림까지 가는 길(이슈 #13 · #17 · #11) — 가짜 단계·가짜 전송만. 네트워크·운영 DB·실제 텔레그램은 건드리지 않는다.

계약:
  A. run_and_diversify: 안쪽 단계가 0 아닌 코드로 끝나면 inner_failed.flag 에 이름이 남는다 · 종료코드와 배포 게이트는 그대로 ·
     지난 목록은 지워진다 · 목록을 못 써도 배치는 끝까지 간다 · 배포 전에 멈추는 길마다 알림 정확히 한 번.
  B. notify_telegram: 안쪽 실패가 '배치 단계 실패' 줄로 · 관측 수집기는 제목을 안 바꿈 · 배치 실패만 있던 날의 문구는 그대로.
  C. 경고 글의 < & 를 바꾼다 · 400 이면 일반 글자로 한 번만 더.
  D. 가치 자료: 빠진 시장 이름·까닭 · 앞 날짜 값으로 채운 시장 · 지난 백업 실패.
  E. 배포 보류인 날의 --failed-only.  F. 배치 파일의 올리기·알림 블록(cmd 로 실제 실행).
  G. kis_flows: 실패 비율 5% 이상이면 종료코드 2.  H. PC 밖 감시: 끝 표식이 없으면 '끝까지 못 감'.
실행: python tests/test_alert_exit_codes.py   (다른 폴더의 코드를 시험하려면 환경 변수 SF_ROOT)
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
REPO = Path(os.environ.get("SF_ROOT") or Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(REPO))
fails = 0


def check(name, cond):
    """cond 는 값 또는 함수. 함수가 예외를 내면 실패로 센다(고치기 전 코드에서도 끝까지 돌게)."""
    global fails
    info = ""
    try:
        ok = bool(cond() if callable(cond) else cond)
    except Exception as e:
        ok, info = False, f"  ({type(e).__name__}: {str(e)[:80]})"
    print(("  ✓ " if ok else "  ✗ ") + name + info)
    fails += not ok


def quiet(fn, *a, **k):
    b = io.StringIO()
    with contextlib.redirect_stdout(b):
        r = fn(*a, **k)
    return r, b.getvalue()


# ─────────────────────────────────────────── A
print("A. run_and_diversify — 가짜 단계")
SRC = (REPO / "run_and_diversify.py").read_text(encoding="utf-8")
STEPS = sorted(set(re.findall(r'run_script\(\["([\w.]+\.py)"', SRC)))
STEP = """import json, os, sys
with open('ran.txt', 'a', encoding='utf-8') as f: f.write(json.dumps([os.path.basename(sys.argv[0])] + sys.argv[1:]) + '\\n')
bad = json.load(open('bad.json', encoding='utf-8'))
key = os.path.basename(sys.argv[0])[:-3] + (':' + sys.argv[sys.argv.index('--model') + 1] if '--model' in sys.argv else '')
sys.exit(bad.get(key, 0))
"""
NT = "def send(message=None):\n    open('sent.txt', 'a', encoding='utf-8').write((message or 'NORMAL') + '\\n@@\\n')\n    return True\n"
KEY = "0123456789abcdef0123456789abcdef01234567"


def rad(bad=None, prep=None, key=KEY, missing=()):
    d = Path(tempfile.mkdtemp(prefix="rad_"))
    try:
        shutil.copy2(REPO / "run_and_diversify.py", d)
        for s in STEPS:
            if s not in missing:
                (d / s).write_text(STEP, encoding="utf-8")
        (d / "notify_telegram.py").write_text(NT, encoding="utf-8")
        (d / "bad.json").write_text(json.dumps(bad or {}), encoding="utf-8")
        if prep:
            prep(d)
        env = {**os.environ, "DART_API_KEY": key, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
        p = subprocess.run([sys.executable, "run_and_diversify.py", "--defer-telegram"], cwd=d, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        rd = lambda f: (d / f).read_text(encoding="utf-8") if (d / f).is_file() else None
        return {"rc": p.returncode, "out": p.stdout + p.stderr, "flag": rd("inner_failed.flag"), "ok": (d / "deploy_ok.flag").is_file(),
                "pending": (d / "telegram_pending.flag").is_file(), "sent": [x for x in (rd("sent.txt") or "").split("\n@@\n") if x], "ran": (rd("ran.txt") or "").splitlines()}
    finally:
        shutil.rmtree(d, ignore_errors=True)


CASES = {
    "평소": {},
    "저변동": dict(bad={"lowvol_score": 1}),
    "여럿": dict(bad={"freeze_scores": 1, "build_wu_filter:px_a": 1, "dart_events": 1}),
    "지난목록": dict(prep=lambda d: (d / "inner_failed.flag").write_text("old_step", encoding="utf-8")),
    "못씀": dict(bad={"lowvol_score": 1}, prep=lambda d: (d / "inner_failed.flag").mkdir()),
    "보류": dict(bad={"v3_daily": 1, "wu_score": 1}),
    "키없음": dict(key=""),
    "파일없음": dict(missing=("diversify_picks.py",)),
    "스크리너없음": dict(missing=("run_all_v2_6.py",)),
    "알림죽음": dict(key="", prep=lambda d: (d / "notify_telegram.py").write_text("def send(message=None):\n    raise RuntimeError('boom')\n", encoding="utf-8")),
    "스크리너": dict(bad={"run_all_v2_6": 3}),
    "예외": dict(prep=lambda d: (d / "deploy_ok.flag").mkdir()),
}
with ThreadPoolExecutor(6) as ex:
    A = dict(zip(CASES, ex.map(lambda k: rad(**CASES[k]), CASES)))
a = A["평소"]
check(f"평소 날: 단계 {len(a['ran'])}개가 모두 돌고 실패 목록 없음 · 종료코드 0 · 배포 정상", len(a["ran"]) >= 30 and a["flag"] is None and a["rc"] == 0 and a["ok"] and a["pending"] and not a["sent"])
a = A["저변동"]
check("lowvol_score 가 1 로 끝남 → 목록에 이름", a["flag"] == "lowvol_score")
check("  …종료코드 0·배포 게이트·뒤 단계는 그대로(표시 전용)", a["rc"] == 0 and a["ok"] and a["pending"] and len(a["ran"]) == len(A["평소"]["ran"]))
check("여러 단계 · 모델 이름까지 구분", (A["여럿"]["flag"] or "").split() == ["freeze_scores", "build_wu_filter:px_a", "dart_events"])
check("지난 실행의 목록은 지워진다", A["지난목록"]["flag"] is None and A["지난목록"]["rc"] == 0)
check("목록을 못 지우고 못 써도 배치는 끝까지 간다", A["못씀"]["rc"] == 0 and A["못씀"]["ok"] and len(A["못씀"]["ran"]) == len(A["평소"]["ran"]))
a = A["보류"]
check("배포 보류 날: 보류 알림 한 번에 그 밖의 실패 단계도 적힌다", len(a["sent"]) == 1 and "배포 보류" in a["sent"][0] and "wu_score" in a["sent"][0] and "v3_daily" not in a["sent"][0] and not a["ok"])
for k, w in (("키없음", "DART 키"), ("파일없음", "diversify_picks.py"), ("스크리너없음", "run_all_v2_6.py"), ("예외", "PermissionError" if os.name == "nt" else "Error")):
    check(f"배포 전에 멈춤({k}) → 알림 정확히 한 번 · 까닭 · 종료코드 1", len(A[k]["sent"]) == 1 and w in A[k]["sent"][0] and A[k]["rc"] == 1)
check("중단 알림에 오류 원문(경로)을 싣지 않는다", len(A["예외"]["sent"]) == 1 and "deploy_ok" not in A["예외"]["sent"][0] and "rad_" not in A["예외"]["sent"][0])
check("중단 알림이 죽어도 종료코드 1 그대로", A["알림죽음"]["rc"] == 1 and "중단 알림 단계 오류" in A["알림죽음"]["out"] and "Traceback" not in A["알림죽음"]["out"])
check("스크리너 실패는 종전 알림 한 번만(겹치지 않음) · 종료코드 3", len(A["스크리너"]["sent"]) == 1 and "스크리너 실패" in A["스크리너"]["sent"][0] and A["스크리너"]["rc"] == 3)

# ─────────────────────────────────────────── B · C · D
import notify_telegram as nt
KEEP = {k: getattr(nt, k) for k in ("HERE", "V3_ARCHIVE", "_freshness_warnings", "_input_coverage_warnings", "_krx_password_reminder", "_run_id_v3", "_uni_latest2")}
KEEP2 = {}
VS, BS = "logs/valuation_status.json", "logs/backup_status.json"          # 쓰는 쪽(fetch_valuation·cleanup)과 읽는 쪽이 같은 자리를 봐야 한다
T = Path(tempfile.mkdtemp(prefix="nt_"))
try:
    (T / "docs").mkdir(); (T / "logs").mkdir(); (T / "arc").mkdir()
    nt.HERE, nt.V3_ARCHIVE = T, T / "arc"
    nt._freshness_warnings = nt._input_coverage_warnings = lambda: []
    nt._krx_password_reminder = lambda *a, **k: []
    nt._run_id_v3 = lambda: "20990102"; nt._uni_latest2 = lambda m: (None, None)
    (T / "docs" / "leaderboard.json").write_text('{"status": "pending"}', encoding="utf-8")
    ev = lambda: nt._change_events_v3([], 40, lambda m: 40)

    def flags(batch=None, inner=None):
        for f, v in (("batch_failed.flag", batch), ("inner_failed.flag", inner)):
            (T / f).unlink(missing_ok=True)
            if v is not None:
                (T / f).write_text(v, encoding="utf-8")

    print("B. 실패 줄")
    flags(); check("실패 없음 → 줄 없음", lambda: ev() == [])
    flags(batch=" large_score kis_flows_short\n")
    check("배치 단계만 실패한 날의 문구는 종전 그대로", lambda: ev() == ["⚠️ 배치 단계 실패: large_score kis_flows_short — 로그 확인"])
    flags(inner="lowvol_score"); check("안쪽 단계 실패 → 경고 줄 · 제목 '확인 필요'", lambda: ev() == ["⚠️ 배치 단계 실패: lowvol_score — 로그 확인"] and "확인 필요" in nt.build_message().split("\n")[0])
    flags(inner="dart_events"); check("dart_events 만 실패 → 제목을 안 바꾸는 줄", lambda: len(ev()) == 1 and "dart_events" in ev()[0] and "⚠️" not in ev()[0])
    flags(batch=" large_score\n", inner="wu_score large_score"); check("둘 다 있으면 합치고 겹친 이름은 한 번", lambda: ev() == ["⚠️ 배치 단계 실패: large_score wu_score — 로그 확인"])
    flags()

    print("C. 글 모양")
    nt._freshness_warnings = lambda: ["⚠️ 산출 상태: 생성일 20261223 < 기준 20261224 & 확인"]
    m = nt.build_message()
    check("경고 글의 < & 를 바꾼다", "&lt; 기준 20261224 &amp; 확인" in m)
    check("우리가 쓴 태그 밖에는 낱개 < 가 없다", "<" not in re.sub(r"</?(?:b|i|a|pre)(?:\s[^<>]*)?>", "", m))
    lb = T / "docs" / "leaderboard.json"
    lb.write_text(json.dumps({"status": "ok", "min_oos": 40, "models": [{"model": "v30", "track": "v3", "oos_days": 40, "verdict": "유의"}]}), encoding="utf-8")
    m = nt.build_message()
    check("리더보드가 정상인 날(평소 길)도 바꾼다", "갱신 대기" not in m and "만들기 실패" not in m and "&lt; 기준 20261224 &amp; 확인" in m and "<" not in re.sub(r"</?(?:b|i|a|pre)(?:\s[^<>]*)?>", "", m))
    lb.write_text('{"status": "pending"}', encoding="utf-8")
    nt._freshness_warnings = lambda: []
    import requests
    import time as _t
    real, rs, envs = requests.post, _t.sleep, {k: os.environ.get(k) for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")}

    class Resp:
        def __init__(self, c): self.status_code, self.text = c, "x"
        def json(self): return {"ok": self.status_code == 200}

    def send(seq, msg="<b>제목</b> 1 &lt; 2"):
        calls, it, waits = [], iter(seq), []

        def post(url, data=None, timeout=None):
            calls.append(data); v = next(it)
            if isinstance(v, Exception):
                raise v
            return Resp(v)
        requests.post = post; _t.sleep = waits.append
        r, _ = quiet(nt.send, message=msg)
        return r, calls, waits
    try:
        os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"] = "TEST", "0"
        r = send([400, 200])
        check("400 → 태그 없는 글로 한 번 더 → 보냄", r[0] is True and len(r[1]) == 2 and "parse_mode" not in r[1][1] and r[1][1]["text"] == "제목 1 < 2")
        r = send([400, 400, 200]); check("또 400 → 거기서 끝(딱 한 번만 더)", r[0] is False and len(r[1]) == 2)
        r = send([400, requests.exceptions.ConnectionError("c"), 200]); check("일반 글자에서 접속 오류 → 거기서 끝", r[0] is False and len(r[1]) == 2 and r[2] == [])
        r = send([400, 503, 200]); check("일반 글자에서 503 → 거기서 끝", r[0] is False and len(r[1]) == 2)
        r = send([401, 200]); check("401 은 종전대로 바로 끝", r[0] is False and len(r[1]) == 1)
        r = send([502, 400, 200]); check("502 → 400 → 일반 글자", r[0] is True and len(r[1]) == 3 and r[2] == [10])
        r = send([400, 200], msg="가" * 5000); check("너무 긴 글 때문에 400 이어도 잘라서 보낸다", r[0] is True and len(r[1][1]["text"]) <= 4096)

        print("E. 배포 보류인 날의 끝 알림")

        def only(batch, ok=True):
            flags(batch=batch, inner="wu_score")
            sent, env_read, old, av, ld = [], [], nt.send, sys.argv, nt._load_dotenv
            nt.send = lambda message=None: sent.append(message if env_read else "토큰을 읽기 전에 보냄") or ok
            nt._load_dotenv = lambda: env_read.append(1); sys.argv = ["notify_telegram.py", "--failed-only"]
            try:
                rc, _ = quiet(nt.main)
            finally:
                nt.send, sys.argv, nt._load_dotenv = old, av, ld
            return rc, sent
        r = only(" large_score\n")
        check("실패 단계가 있으면 그 이름만 한 번(안쪽 단계는 보류 알림이 이미 적었다)", r[0] == 0 and len(r[1]) == 1 and r[1][0] and "large_score" in r[1][0] and "wu_score" not in r[1][0] and "이상 없음" not in r[1][0])
        r = only(" fetch_consensus\n"); check("관측 전용 수집기만 실패 → 보내지 않는다", r == (0, []))
        r = only(" large_score\n", ok=False); check("못 보내면 종료코드 1", r[0] == 1 and len(r[1]) == 1)
        r = only(None); check("없으면 보내지 않는다", r == (0, []))
        flags()
    finally:
        requests.post, _t.sleep = real, rs
        for k, v in envs.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    print("D. 가치 자료 · 백업")

    def arc(rid, **v):
        for mk, x in v.items():
            (T / "arc" / f"v3_{mk}_{rid}.csv").write_text("ticker,value_source\n" + "".join(f"{i:06d},{x}\n" for i in range(3)), encoding="utf-8")
    N, Y = "UNAVAILABLE_OFFLINE", "PYKRX"
    arc("20990101", kospi=N, kosdaq=Y); arc("20990102", kospi=Y, kosdaq=N); arc("20990103", kospi=N, kosdaq=N); arc("20990104", kospi=Y, kosdaq=Y)
    W = nt._value_missing_warning
    st = lambda rid, **m: (T / VS).write_text(json.dumps({"run_id": rid, "markets": m}), encoding="utf-8")
    check("코스피만 빠짐 → 이름", lambda: W("20990101") == ["⚠️ 가치 자료 없음(코스피)"])
    check("코스닥만 빠짐 → 이름", lambda: W("20990102") == ["⚠️ 가치 자료 없음(코스닥)"])
    check("둘 다 빠짐", lambda: W("20990103") == ["⚠️ 가치 자료 없음(두 시장)"])
    check("평소 날 → 없음", lambda: W("20990104") == [])
    st("20990103", kospi={"used": None, "why": "점검 화면 추정"}, kosdaq={"used": None, "why": "점검 화면 추정"})
    check("까닭이 있으면 같이(겹치면 한 번)", lambda: W("20990103") == ["⚠️ 가치 자료 없음(두 시장 · 점검 화면 추정)"])
    check("다른 날의 까닭은 안 섞인다", lambda: W("20990102") == ["⚠️ 가치 자료 없음(코스닥)"])
    st("20990104", kospi={"used": "20990104", "why": ""}, kosdaq={"used": "20990103", "why": "빈 표"})
    check("한 시장이 앞 날짜 값 → 그 시장과 실제 날짜", lambda: nt._value_stale_warning("20990104") == ["⚠️ 가치 자료가 01/03 값(코스닥)"])
    st("20990104", kospi={"used": "20990104", "why": ""}, kosdaq={"used": "20990104", "why": ""})
    check("평소 날 → 없음", lambda: nt._value_stale_warning("20990104") == [])
    st("20990104", kospi={"used": "20990103", "why": ""}, kosdaq={"used": "20990103", "why": ""})
    (T / "skip_dates.txt").write_text("20990104\n", encoding="utf-8")
    check("휴장일 번호의 run 은 앞 날짜가 정상 → 없음", lambda: nt._value_stale_warning("20990104") == [])
    (T / VS).write_text("깨짐", encoding="utf-8")
    check("결과 파일이 깨져도 예외 없음", lambda: nt._value_stale_warning("20990104") == [] and len(W("20990103")) == 1)
    b = lambda s: (T / BS).write_text(s, encoding="utf-8")
    b('{"ok": false, "at": "20981231_2150"}'); check("지난 백업 실패 → 한 줄(본문에도)", lambda: nt._backup_warning() == ["⚠️ 지난 DB 백업 실패(12/31) — 앞 백업은 그대로"] and "백업 실패" in nt.build_message())
    b('{"ok": true, "at": "20981231_2150"}'); check("성공 → 없음", lambda: nt._backup_warning() == [])
    (T / BS).unlink(); check("파일 없음 → 없음", lambda: nt._backup_warning() == [])
    rd_ = lambda f: (REPO / f).read_text(encoding="utf-8")
    check("읽는 자리 = 쓰는 자리(패치 2 가 아직 없으면 쓰는 쪽은 건너뜀)", lambda: (nt.VALUE_STATUS, nt.BACKUP_STATUS) == (VS, BS)
          and ("STATUS_PATH" not in rd_("fetch_valuation.py") or 'os.path.join("logs", "valuation_status.json")' in rd_("fetch_valuation.py"))
          and ("BACKUP_STATUS" not in rd_("cleanup.py") or 'HERE / "logs" / "backup_status.json"' in rd_("cleanup.py")))
    nt._run_id_v3 = lambda: "20990102"
    check("빠진 시장이 본문에 실리고 제목이 '확인 필요'", lambda: "가치 자료 없음(코스닥)" in nt.build_message() and "확인 필요" in nt.build_message().split("\n")[0])
    nt._run_id_v3 = lambda: "20990104"; (T / "skip_dates.txt").unlink()
    st("20990104", kospi={"used": "20990104", "why": ""}, kosdaq={"used": "20990103", "why": "빈 표"})
    check("앞 날짜 값도 본문에 실린다", lambda: "가치 자료가 01/03 값(코스닥)" in nt.build_message())
    ntsrc = (REPO / "notify_telegram.py").read_text(encoding="utf-8")
    check("상장목록 예비 캐시 줄이 원인을 단정하지 않는다", "서버 복구 대기" not in ntsrc)
finally:
    for k, v in {**KEEP, **KEEP2}.items():
        setattr(nt, k, v)
    shutil.rmtree(T, ignore_errors=True)

# ─────────────────────────────────────────── F
print("F. 배치 파일의 올리기·알림 블록")
bat = (REPO / "run_all_and_diversify.bat").read_bytes()
check("ASCII 만", all(c < 128 for c in bat))
if os.name == "nt":
    s = bat.decode("ascii").replace("\r\n", "\n")
    blk = s[s.index("if exist deploy_ok.flag (\n"):s.index("[Heal]")].rsplit("\necho.\n", 1)[0]

    def runbat(failed, hold):
        d = Path(tempfile.mkdtemp(prefix="bat_"))
        try:
            (d / "run_and_diversify.py").write_text("def L(s): open('calls.txt','a').write(s+'\\n')\ndef mark_batch_done(): L('mark')\ndef git_push(): L('push')\n", encoding="utf-8")
            (d / "notify_telegram.py").write_text("import sys\nopen('calls.txt','a').write('notify '+' '.join(sys.argv[1:])+'\\n')\n", encoding="utf-8")
            if not hold:
                (d / "deploy_ok.flag").write_text("ok"); (d / "telegram_pending.flag").write_text("p")
            (d / "b.bat").write_bytes(("@echo off\n" + (f'set "FAILED= {failed}"\n' if failed else 'set "FAILED="\n') + blk + "\necho END\n").replace("\n", "\r\n").encode("ascii"))
            env = {k: v for k, v in os.environ.items() if k.upper() != "NODEFAULTCURRENTDIRECTORYINEXEPATH"}
            env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
            p = subprocess.run(["cmd", "/d", "/c", "b.bat"], cwd=d, env=env, capture_output=True, text=True, errors="replace")
            c = (d / "calls.txt").read_text().splitlines() if (d / "calls.txt").exists() else []
            return [x.strip() for x in c], "END" in p.stdout
        finally:
            shutil.rmtree(d, ignore_errors=True)
    with ThreadPoolExecutor(4) as ex:
        F = list(ex.map(lambda a: runbat(*a), [("", False), ("large_score", False), ("large_score", True), ("", True)]))
    head = s[s.index("python universe_ohlcv.py\n"):s.index("set EXIT_CODE=")] + s[s.index("python large_universe.py\n"):s.index("[Large] build report")].rsplit("\necho.\n", 1)[0]

    def runhead(codes, push="None"):
        """수집·대형 단계 줄을 실제 cmd 로 돌려 FAILED 에 모이는 이름을 본다(가짜 파이썬 파일이 정한 코드로 끝난다)."""
        d = Path(tempfile.mkdtemp(prefix="hd_"))
        try:
            for f in set(re.findall(r"python ([\w]+\.py)", head)):
                (d / f).write_text(f"import sys\nif sys.argv[1:2] != ['-m']: sys.exit({codes!r}.get({f[:-3]!r} + ('_short' if '--no-daily' in sys.argv else '_daily' if '--no-short' in sys.argv else ''), 0))\n", encoding="utf-8")
            (d / "r.py").write_text(f"def mark_batch_done(): pass\ndef git_push(): return {push}\n", encoding="utf-8")
            (d / "deploy_ok.flag").write_text("ok")
            tail = blk[:blk.index("rem telegram_pending.flag")].replace("run_and_diversify as r", "r")
            (d / "b.bat").write_bytes(('@echo off\nset "FAILED="\n' + head + "\n" + tail + "\necho END[%FAILED%]\n").replace("\n", "\r\n").encode("ascii"))
            env = {k: v for k, v in os.environ.items() if k.upper() != "NODEFAULTCURRENTDIRECTORYINEXEPATH"}; env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
            p = subprocess.run(["cmd", "/d", "/c", "b.bat"], cwd=d, env=env, capture_output=True, text=True, errors="replace")
            f = d / "batch_failed.flag"
            return (f.read_text().split() if f.exists() else []), "END[" in p.stdout
        finally:
            shutil.rmtree(d, ignore_errors=True)
    with ThreadPoolExecutor(3) as ex:
        Q = list(ex.map(lambda a: runhead(*a), [({},), ({"universe_ohlcv": 3, "kis_flows_daily": 2, "kis_flows_short": 2},), ({}, "False")]))
    check("수집 단계가 모두 0 → 실패 목록 없음", Q[0] == ([], True))
    check("새 종료코드 3(시세)·2(KIS 앞·뒤)가 실패 목록에 모인다", Q[1] == (["universe_ohlcv", "kis_flows_daily", "kis_flows_short"], True))
    check("마지막 올리기 실패도 모인다", Q[2] == (["git_push"], True))
    check("평소 날: 끝 표식 → 올리기 → 평소 알림", F[0] == (["mark", "push", "notify"], True))
    check("실패가 있는 평소 날: 알림은 종전대로 한 번", F[1][0].count("notify") == 1 and F[1][1])
    check("보류 날 + 실패 → --failed-only 한 번 · 올리기·표식 없음", F[2] == (["notify --failed-only"], True))
    check("보류 날 + 실패 없음 → 아무것도 안 보냄", F[3] == ([], True))
rv = {}
exec(compile("import json, time\nfrom pathlib import Path\n" + (re.search(r"def mark_batch_done\(\):.*?(?=\n\n\ndef )", SRC, re.S) or re.match("", "")).group(0), "m", "exec"), rv)
with tempfile.TemporaryDirectory() as d:
    (Path(d) / "docs").mkdir(); rv["HERE"] = Path(d)
    check("끝 표식을 쓴다", lambda: (rv["mark_batch_done"](), abs(json.loads((Path(d) / "docs" / "batch_done.json").read_text(encoding="utf-8"))["epoch"] - datetime.now().timestamp()) < 60)[1])
    rv["HERE"] = Path(d) / "nope"
    check("못 써도 예외 없음", lambda: quiet(rv["mark_batch_done"])[0] is None)

# ─────────────────────────────────────────── G
print("G. kis_flows 실패 비율")
G = r'''
import os, sys, time
sys.path.insert(0, os.environ["T_REPO"]); sys.stdout.reconfigure(encoding="utf-8")
import kis_flows as K
nf, mode = int(os.environ["T_FAIL"]), os.environ["T_MODE"]
os.environ["KIS_APP_KEY"] = os.environ["KIS_APP_SECRET"] = "x"
tk = [(f"{i:06d}", "n") for i in range(100)]
K.load_env = lambda *a: None; K.get_token = lambda *a: "t"; K.load_all_tickers = lambda include_extras=True: ("r", tk); time.sleep = lambda s: None
def bad(t):
    if int(t) < nf: raise RuntimeError("boom")
def rows(t, *a): bad(t); return t
K.fetch_rows = rows; K.parse_rows = lambda r, f: r
def up(con, t, r): con.execute("CREATE TABLE IF NOT EXISTS got(t)"); con.execute("INSERT INTO got VALUES(?)", (t,)); con.commit(); return 1, 0
K.upsert_flows = up
def cs(t, *a): bad(t); return {"20990101": {}}
K.collect_short = cs; K.upsert_short = lambda con, t, d, f: up(con, t, d)
sys.argv = ["kis_flows.py", "--universe", "all", "--sleep", "0", "--flows-db", "f.db"] + (["--no-short", "--force-daily"] if mode == "daily" else ["--no-daily", "--with-credit", "--with-loan"])
src = open(K.__file__, encoding="utf-8").read(); tail = src[src.index('if __name__ == "__main__":'):]
exec(compile(tail, "tail", "exec"), {**vars(K), "__name__": "__main__"})
'''


def kis(a):
    mode, nf = a
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        e = {**os.environ, "T_REPO": str(REPO), "T_FAIL": str(nf), "T_MODE": mode, "PYTHONUTF8": "1"}
        p = subprocess.run([sys.executable, "-c", G], cwd=d, env=e, capture_output=True, text=True, encoding="utf-8", errors="replace")
        c = sqlite3.connect(Path(d) / "f.db")
        try:
            n = c.execute("SELECT COUNT(*) FROM got").fetchone()[0]
        except sqlite3.Error:
            n = 0
        c.close()
        return p.returncode, n
with ThreadPoolExecutor(6) as ex:
    keys = [(m, n) for m in ("daily", "short") for n in (0, 1, 4, 5, 17, 100)]
    K = dict(zip(keys, ex.map(kis, keys)))
for m, ko in (("daily", "일별 수급"), ("short", "공매도·신용·대차")):
    check(f"{ko}: 실패 0·1·4% → 0", all(K[(m, n)][0] == 0 for n in (0, 1, 4)))
    check(f"{ko}: 실패 5·17·100% → 2", all(K[(m, n)][0] == 2 for n in (5, 17, 100)))
    check(f"{ko}: 받은 종목은 어느 경우든 그대로 적재", all(K[(m, n)][1] == 100 - n for n in (0, 1, 4, 5, 17, 100)))

# ─────────────────────────────────────────── H
print("H. PC 밖 감시")
sp = importlib.util.spec_from_file_location("bw", REPO / ".github" / "scripts" / "batch_watch_decide.py")
bw = importlib.util.module_from_spec(sp); sp.loader.exec_module(bw)
E = lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=timezone(timedelta(hours=9))).timestamp()
D = lambda now, last, done, skip=(): bw.decide(E(now), E(last) if last else None, skip, E(done) if done else None)["verdict"]
NOW = "2026-12-29 08:00"
check("첫 올리기만 있고 표식은 앞 배치 것 → 끝까지 못 감", lambda: D(NOW, "2026-12-28 20:42", "2026-12-24 21:03") == "unfinished")
check("둘 다 있음 → 정상", lambda: D(NOW, "2026-12-28 21:10", "2026-12-28 21:09") == "ok")
check("올리기도 없음 → 종전대로 미실행", lambda: D(NOW, "2026-12-24 21:03", "2026-12-24 21:02") == "missed")
check("표식이 아직 없는 저장소 → 종전 규칙 그대로", lambda: D(NOW, "2026-12-28 20:42", None) == "ok")
check("skip 날짜는 종전대로", lambda: D(NOW, "2026-12-24 21:03", "2026-12-24 21:02", {"20261228"}) == "skip_listed")
check("다음 날 아침 다시 돌려 끝난 것은 정상", lambda: D("2026-12-29 13:00", "2026-12-29 08:30", "2026-12-29 08:29") == "ok")


def watch_main(done_age_days):
    """임시 git 저장소에서 감시 스크립트를 처음부터 끝까지 돌린다(지금 = 배치 다음 날 08:00 으로 고정)."""
    d = Path(tempfile.mkdtemp(prefix="bw_"))
    cwd, env, tm = os.getcwd(), os.environ.get("GITHUB_OUTPUT"), bw._time
    try:
        (d / "docs").mkdir(); rv["HERE"] = d; rv["mark_batch_done"]()
        f = d / "docs" / "batch_done.json"; j = json.loads(f.read_text(encoding="utf-8")); j["epoch"] = int(E("2026-12-28 21:09") - done_age_days * 86400); f.write_text(json.dumps(j), encoding="utf-8")
        ge = {**os.environ, "GIT_AUTHOR_DATE": "2026-12-28T20:42:00+09:00", "GIT_COMMITTER_DATE": "2026-12-28T20:42:00+09:00"}
        for a in (["init", "-q"], ["add", "docs"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "commit", "-qm", "Auto update 2026-12-28 20:42"]):
            subprocess.run(["git"] + a, cwd=d, env=ge, capture_output=True)
        os.chdir(d); os.environ["GITHUB_OUTPUT"] = str(d / "o.txt")
        bw._time = type("T", (), {"time": staticmethod(lambda: E("2026-12-29 08:00"))})
        quiet(bw.main)
        return dict(x.split("=", 1) for x in (d / "o.txt").read_text(encoding="utf-8").splitlines())["verdict"]
    finally:
        os.chdir(cwd); bw._time = tm
        os.environ.pop("GITHUB_OUTPUT", None) if env is None else os.environ.__setitem__("GITHUB_OUTPUT", env)
        shutil.rmtree(d, ignore_errors=True)


check("끝에서 끝까지: 배치가 쓴 표식을 감시가 읽는다 — 앞 배치 것이면 '끝 표식 없음' · 그날 것이면 정상", lambda: (watch_main(4), watch_main(0)) == ("unfinished", "ok"))
check("감시 파일에 '끝까지 못 감' 알림 단계가 있다", "outputs.verdict == 'unfinished'" in (REPO / ".github" / "workflows" / "batch_watch.yml").read_text(encoding="utf-8"))

print("\n" + (f"❌ 실패 {fails}건" if fails else "✅ test_alert_exit_codes 통과"))
sys.exit(1 if fails else 0)
