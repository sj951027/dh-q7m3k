# -*- coding: utf-8 -*-
"""배치의 올리기·알림 길(2026-12-09 패치노트 2026.12.5) — 임시 저장소·가짜 전송만. 실제 저장소·텔레그램으로는 아무것도 보내지 않는다.

계약:
  A. run_and_diversify.git_push: 반환 True(올림)/None(올릴 것 없음)/False(못 올림) · 커밋에는 docs/ 만 —
     사용자가 미리 올려 둔(staged) 다른 파일은 커밋하지 않고 그대로 남긴다 · 새 파일·지운 파일도 docs/ 안이면 올라간다.
  B. notify_telegram.send: 접속 오류·429·5xx 는 10초·30초 뒤 두 번 더 · 401 과 응답 시간 초과(보냈을 수 있음)는 다시 보내지 않는다 ·
     400 은 태그를 뺀 글로 한 번만 더(이슈 #17-2 — 상세 시험은 test_alert_exit_codes.py).
     notify_telegram.main: 토큰이 있는데 못 보냈으면 1 · 보냈거나 토큰이 없어 건너뛰면 0.
  C. 스크리너가 실패하면 run_and_diversify 가 실패 알림을 한 번 보내고 종료코드를 그대로 돌려준다.
실행: python tests/test_batch_alert_paths.py
"""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
fails = 0


def check(name, cond):
    global fails
    print(("  ✓ " if cond else "  ✗ ") + name)
    if not cond:
        fails += 1


def g(args, cwd):
    return subprocess.run(["git"] + args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def quiet(fn, *a, **k):
    b = io.StringIO()
    with contextlib.redirect_stdout(b):
        r = fn(*a, **k)
    return r, b.getvalue()


print("A. git_push — 임시 저장소")
T = tempfile.mkdtemp(prefix="gp_")
try:
    bare, work = os.path.join(T, "remote.git"), os.path.join(T, "work")
    g(["init", "--bare", "-b", "main", bare], T)
    os.makedirs(os.path.join(work, "docs"))
    g(["init", "-b", "main"], work)
    for kv in (("user.email", "t@example.invalid"), ("user.name", "t"), ("core.autocrlf", "false"), ("commit.gpgsign", "false")):
        g(["config", kv[0], kv[1]], work)
    shutil.copy2(REPO / "run_and_diversify.py", work)
    W = lambda f, s: Path(work, f).write_text(s, encoding="utf-8")
    for f, s in (("docs/a.json", "1"), ("docs/old.json", "o"), ("README.md", "r"), (".gitignore", ".env\n__pycache__/\n")):
        W(f, s)
    g(["add", "-A"], work); g(["commit", "-m", "init"], work); g(["remote", "add", "origin", bare], work); g(["push", "-u", "origin", "main"], work)
    sys.path.insert(0, work)
    import run_and_diversify as rad
    check("모듈이 임시 폴더의 사본이다(실제 저장소에 쓰지 않음)", os.path.normcase(str(rad.HERE)) == os.path.normcase(work))
    count = lambda: g(["rev-list", "--count", "HEAD"], work).stdout.strip()
    last_files = lambda: sorted(g(["show", "--name-only", "--format=", "HEAD"], work).stdout.split())
    synced = lambda: g(["rev-parse", "HEAD"], work).stdout == g(["rev-parse", "origin/main"], work).stdout
    r, out = quiet(rad.git_push)
    check("바뀐 것 없음 → None", r is None and count() == "1")
    W("README.md", "r2"); g(["add", "README.md"], work)
    r, out = quiet(rad.git_push)
    check("docs 밖만 올려 둠 → None(커밋하지 않음)", r is None and count() == "1")
    W("docs/a.json", "2")
    r, out = quiet(rad.git_push)
    check("docs 변경 + 올려 둔 README → True · 커밋에는 docs 만", r is True and last_files() == ["docs/a.json"] and synced())
    check("README 는 올려 둔 채로 남는다", g(["diff", "--cached", "--name-only"], work).stdout.split() == ["README.md"])
    check("뺀 파일 안내 줄", "자동 커밋에서 뺍니다" in out and "README.md" in out)
    W("docs/new.json", "n"); os.makedirs(os.path.join(work, "docs", "hist")); W("docs/hist/h.json", "h"); os.remove(os.path.join(work, "docs", "old.json"))
    W("docs/한글.json", "k")
    r, out = quiet(rad.git_push)
    lf = g(["-c", "core.quotepath=false", "show", "--name-only", "--format=", "HEAD"], work).stdout.split()
    check("docs 의 새 파일·하위 폴더·지운 파일·한글 이름도 올라간다", r is True and sorted(lf) == sorted(["docs/hist/h.json", "docs/new.json", "docs/old.json", "docs/한글.json"]) and synced())
    check("한글 이름 docs 파일을 'docs 밖'으로 잘못 세지 않는다", "1개는 자동 커밋에서" in out)
    check("작업 폴더에 docs 변경이 남지 않는다", g(["status", "--porcelain", "--", "docs"], work).stdout.strip() == "")
    g(["remote", "set-url", "origin", os.path.join(T, "nowhere.git")], work)
    W("docs/a.json", "3")
    r, out = quiet(rad.git_push)
    check("push 실패 → False", r is False and "push 실패" in out)
    r, out = quiet(rad.git_push)
    check("원격이 계속 안 되면 새 변경이 없어도 False(올리지 못한 커밋이 남아 있음 — 조용히 넘어가지 않는다)", r is False and "올리지 못한 커밋" in out)
    g(["remote", "set-url", "origin", bare], work)
    r, out = quiet(rad.git_push)
    check("원격이 돌아오면 새 변경이 없어도 남은 커밋을 올린다 → True", r is True and synced() and "올리지 못한 커밋 1개" in out)
    r, out = quiet(rad.git_push)
    check("다 올라간 뒤에는 다시 None", r is None)
    sys.path.remove(work)

    print("C. 스크리너 실패 → 실패 알림 한 번 + 종료코드 그대로")
    c = os.path.join(T, "c"); os.makedirs(c)
    shutil.copy2(REPO / "run_and_diversify.py", c)
    Path(c, "run_all_v2_6.py").write_text("import sys\nsys.exit(3)\n", encoding="utf-8")
    Path(c, "notify_telegram.py").write_text(
        "def send(message=None):\n    open('sent.txt', 'a', encoding='utf-8').write((message or 'NORMAL') + '\\n@@\\n')\n    return True\n", encoding="utf-8")
    env = {**os.environ, "DART_API_KEY": "0123456789abcdef0123456789abcdef01234567", "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    p = subprocess.run([sys.executable, "run_and_diversify.py", "--defer-telegram"], cwd=c, env=env, capture_output=True)
    sent = Path(c, "sent.txt").read_text(encoding="utf-8") if Path(c, "sent.txt").exists() else ""
    check("종료코드가 스크리너 것 그대로(3)", p.returncode == 3)
    check("실패 알림이 정확히 한 번 · 문구", sent.count("@@") == 1 and sent.startswith("⚠️ 스크리너 실패 — 오늘 결과 없음") and "종료코드 3" in sent)
    check("올리기·평소 알림 깃발은 만들지 않는다", not Path(c, "deploy_ok.flag").exists() and not Path(c, "telegram_pending.flag").exists())
    Path(c, "notify_telegram.py").write_text("def send(message=None):\n    raise RuntimeError('boom')\n", encoding="utf-8")
    p = subprocess.run([sys.executable, "run_and_diversify.py", "--defer-telegram"], cwd=c, env=env, capture_output=True)
    check("알림이 죽어도 종료코드는 그대로", p.returncode == 3)
finally:
    def _rm_ro(fn, path, _exc):                      # 윈도우: git 이 만든 읽기 전용 파일은 권한을 풀어야 지워진다
        try:
            os.chmod(path, 0o700); fn(path)
        except Exception:
            pass
    shutil.rmtree(T, onerror=_rm_ro)

print("B. notify_telegram.send — 가짜 전송")
sys.path.insert(0, str(REPO))
import notify_telegram as nt
import requests
import time as _t

sleeps, calls = [], []
_real_sleep, _real_post = _t.sleep, requests.post
_env = {k: os.environ.get(k) for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")}


class Resp:
    def __init__(self, code, ok=False):
        self.status_code, self._ok, self.text = code, ok, "x"

    def json(self):
        return {"ok": self._ok}


def run(seq):
    it = iter(seq)

    def post(url, data=None, timeout=None):
        calls.append(1)
        v = next(it)
        if isinstance(v, Exception):
            raise v
        return v
    calls.clear(); sleeps.clear(); requests.post = post
    r, out = quiet(nt.send, message="t")
    return r, len(calls), list(sleeps), out


try:
    _t.sleep = lambda s: sleeps.append(s)
    os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"] = "TEST", "0"
    r, n, sl, o = run([Resp(200, True)])
    check("성공 → True · 한 번 · 기다림 없음", r is True and n == 1 and sl == [])
    r, n, sl, o = run([Resp(401)])
    check("401 → False · 한 번(다시 보내지 않음)", r is False and n == 1 and sl == [] and "전송 실패: 401" in o)
    r, n, sl, o = run([Resp(400), Resp(400)])
    check("400 → 일반 글자로 한 번 더 → 그래도 400 이면 False · 두 번 · 기다림 없음", r is False and n == 2 and sl == [])
    r, n, sl, o = run([Resp(502), requests.exceptions.ConnectionError("c"), Resp(200, True)])
    check("502 → 접속 오류 → 성공: True · 세 번 · 10초·30초", r is True and n == 3 and sl == [10, 30])
    r, n, sl, o = run([Resp(500), Resp(429), Resp(503)])
    check("5xx·429 세 번 → False · 세 번", r is False and n == 3 and "전송 실패: 503" in o)
    r, n, sl, o = run([requests.exceptions.ReadTimeout("slow")])
    check("응답 시간 초과 → 다시 보내지 않는다(이미 갔을 수 있음 — 같은 알림 두 번 방지)", r is False and n == 1 and sl == [] and "다시 보내지 않음" in o)
    r, n, sl, o = run([requests.exceptions.ConnectTimeout("c"), Resp(200, True)])
    check("접속 시간 초과는 다시 해 본다", r is True and n == 2 and sl == [10])
    _send, _ld, _bm = nt.send, nt._load_dotenv, nt.build_message
    try:
        nt._load_dotenv = lambda: None; nt.build_message = lambda: "m"
        nt.send = lambda message=None: False
        check("main: 토큰 있는데 못 보냄 → 1", quiet(nt.main)[0] == 1)
        nt.send = lambda message=None: True
        check("main: 보냄 → 0", quiet(nt.main)[0] == 0)
        del os.environ["TELEGRAM_BOT_TOKEN"]; nt.send = lambda message=None: False
        check("main: 토큰 없어 건너뜀 → 0", quiet(nt.main)[0] == 0)
    finally:
        nt.send, nt._load_dotenv, nt.build_message = _send, _ld, _bm
    check("토큰 없으면 전송 시도 자체가 없다", run([Resp(200, True)])[:2] == (False, 0))
finally:
    _t.sleep, requests.post = _real_sleep, _real_post
    for k, v in _env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print("\n" + ("❌ 실패 %d" % fails if fails else "✅ test_batch_alert_paths 통과"))
sys.exit(1 if fails else 0)
