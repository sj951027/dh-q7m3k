# -*- coding: utf-8 -*-
"""점검표의 'DB 백업' 줄(약속 P38) — 꾸민 파일 목록과 임시 폴더만. 실제 백업 폴더·.env·DB 는 읽지 않는다.

계약:
  A. 정상(직전 거래일 백업 · 주 1회 시세 백업)은 조용하다. 연휴·주말은 세지 않는다. 배치가 백업했어야 할 날이 지나갔으면 알린다.
  B. 파일은 이름이 정확히 맞는 것만(.part·dart_hist·0바이트·앞날 날짜 제외). 폴더를 못 열거나 파일이 없으면 '없음'.
  C. 폴더를 찾는 길은 cleanup.py 와 같고, 경로는 어디에도 안 나오고, 환경변수를 바꿔 놓지 않는다.
  D. 다른 갈래의 줄은 그대로 · 되감기에는 없음 · 텔레그램에서는 맨 끝 · 지난 백업 실패 기록이 있으면 텔레그램에는 안 겹친다.
  E. 간격 값이 배치·cleanup 의 실제 값과 같다.
실행: python tests/test_backup_age.py   (다른 폴더의 코드를 시험하려면 환경 변수 SF_ROOT)
"""
import inspect
import os
import re
import sys
import tempfile
from pathlib import Path

REPO = Path(os.environ.get("SF_ROOT") or Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(REPO))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import cleanup  # noqa: E402
import data_health as dh  # noqa: E402

fails = 0


def check(name, cond, info=""):
    global fails
    try:
        ok = bool(cond() if callable(cond) else cond)
    except Exception as e:
        ok, info = False, f"{type(e).__name__}: {e}"
    print(("  ✓ " if ok else "  ✗ ") + name + ("" if ok else f"  ({str(info)[:200]})"))
    fails += not ok


H, O = (lambda d: (f"history_{d}.db.gz", 130_000_000)), (lambda d: (f"ohlcv_full_{d}.db.gz", 150_000_000))
CAL = [f"202612{d:02d}" for d in (14, 15, 16, 17, 18, 21, 22, 23, 24, 28, 29, 30)]   # 12/25 휴장
R = lambda files, ref, mode="full", today=None: dh.backup_row(files, mode, ref, [d for d in CAL if d <= ref], today or ref)
W = lambda row: dh.backup_warning(row)

print("A. 며칠 전인가")
r = lambda: R([H("20261222"), H("20261223"), O("20261222")], "20261224")
check("직전 거래일 백업 = 정상 · 줄에 날짜와 며칠 전인지", lambda: r()["status"] == "ok" and W(r()) == [] and "history 마지막 12/23(1거래일 전)" in r()["note"] and "ohlcv 마지막 12/22(2거래일 전)" in r()["note"])
check("같은 날 배치 뒤에 다시 보면 0거래일 전", lambda: "12/24(0거래일 전)" in R([H("20261224"), O("20261222")], "20261224")["note"])
check("휴장(12/25)·주말은 세지 않음 — 12/28 배치에 12/24 백업은 1거래일 전", lambda: R([H("20261224"), O("20261222")], "20261228")["status"] == "ok" and R([H("20261224"), O("20261222")], "20261228")["lag"] == 1)
r2 = lambda: R([H("20261222"), O("20261222")], "20261224")
check("하루 빠짐(12/23 배치가 백업 못 함) → 한 줄 · 자정 넘긴 이름도 같은 셈", lambda: r2()["status"] == "lag" and len(W(r2())) == 1 and "2거래일 전 · 백업 1번 빠짐" in W(r2())[0])
check("주 1회 시세 백업: 7일째 배치 때는 아직 정상(그 배치가 알림 뒤에 만든다)", lambda: R([H("20261221"), O("20261215")], "20261222")["status"] == "ok")
check("일부러 건너뛴 날(skip_dates.txt)은 빠진 백업으로 세지 않는다 · 며칠 전인지는 그대로", lambda: (lambda x: x["status"] == "ok" and "2거래일 전" in x["note"])(dh.backup_row([H("20261222"), O("20261222")], "full", "20261224", CAL[:9], "20261224", {"20261223"})))
check("  그 배치도 못 만들었으면 다음 날 알림 · history 는 멀쩡", lambda: R([H("20261222"), O("20261215")], "20261223")["status"] == "lag" and "ohlcv 마지막 12/15(6거래일 전 · 백업 1번 빠짐)" in W(R([H("20261222"), O("20261215")], "20261223"))[0])
check("  7일째가 휴장이면 그다음 거래일까지 기다린다(12/18 + 7 = 12/25 → 12/28)", lambda: R([H("20261224"), O("20261218")], "20261228")["status"] == "ok" and R([H("20261228"), O("20261218")], "20261229")["status"] == "lag")
check("시세 백업을 껐거나(off) 값이 이상하면 history 만 본다", lambda: all(R([H("20261223")], "20261224", m)["status"] == "ok" and "ohlcv" not in R([H("20261223")], "20261224", m)["note"] for m in ("off", "ful")))
check("core 로 바꾸면 core 파일을 본다", lambda: R([H("20261223"), ("ohlcv_core_20261222.db.gz", 9)], "20261224", "core")["status"] == "ok" and R([H("20261223"), O("20261222")], "20261224", "core")["status"] == "missing")

print("B. 파일 고르기 · 없음")
junk = [("dart_hist.db", 9), ("dart_hist_2016_2022.db", 9), ("history_20261224.db.gz.part", 9), ("history_20261224.db.gz", 0), ("history_20991231.db.gz", 9), ("xhistory_20261224.db.gz", 9), ("ohlcv_core_20261224.db.gz", 9), ("history_20261224 (1).db.gz", 9)]
check("다른 파일이 섞여도 결과가 같다", lambda: R(junk + [H("20261223"), O("20261222")], "20261224") == r())
check("그런 것만 있으면 없음", lambda: R(junk, "20261224")["status"] == "missing" and "history 없음 · ohlcv 없음" in W(R(junk, "20261224"))[0])
check("폴더를 못 엶 → 한 줄", lambda: W(R(None, "20261224")) == ["⚠️ DB 백업 확인: 백업 폴더를 못 엶"])
check("문구에 < > & 없음(텔레그램 HTML)", lambda: not any(c in x for row in (R(None, "20261224"), R(junk, "20261224"), r2()) for x in W(row) for c in "<>&"))

print("C. 폴더 찾기")
KEYS = ("BACKUP_DIR", "BACKUP_OHLCV", "OHLCV_DB"); keep = {k: os.environ.pop(k, None) for k in KEYS}; here = cleanup.HERE
with tempfile.TemporaryDirectory() as td:
    T = Path(td); cleanup.HERE = T; sec = T / "비밀 폴더"
    put = lambda d: (d.mkdir(exist_ok=True), [(d / n).write_bytes(b"x") for n, _ in (H("20261223"), O("20261222"))])
    B = lambda: dh.backup_branch("20261224", [d for d in CAL if d <= "20261224"])
    try:
        check("폴더가 없으면 못 엶(예외 없음)", lambda: B()["note"] == "백업 폴더를 못 엶")
        put(T / "backup"); check("아무 설정이 없으면 backup/", lambda: B()["status"] == "ok" and "ohlcv 마지막" in B()["note"])
        (T / ".env").write_text("BACKUP_DIR='" + str(sec) + "'\nOHLCV_DB=x\nBACKUP_OHLCV=off\nOTHER_KEY=never\n", encoding="utf-8")
        check(".env 의 폴더(아직 없음) → 못 엶 · 경로가 줄에 안 나옴", lambda: B()["note"] == "백업 폴더를 못 엶" and "비밀" not in str(B()) + str(W(B())))
        put(sec); check(".env 의 폴더와 off 설정을 따른다", lambda: B()["status"] == "ok" and "ohlcv" not in B()["note"])
        check("환경변수를 바꿔 놓지 않는다", lambda: not any(k in os.environ for k in KEYS + ("OTHER_KEY",)))
        os.environ["BACKUP_DIR"] = str(T / "backup"); check("실제 환경변수가 .env 보다 먼저 · 값 그대로 남음", lambda: (B()["status"], os.environ["BACKUP_DIR"]) == ("ok", str(T / "backup")))
        check("만들거나 바꾼 파일 없음", lambda: sorted(p.name for p in T.iterdir()) == sorted([".env", "backup", "비밀 폴더"]))
    finally:
        cleanup.HERE = here
        for k in KEYS:
            os.environ.pop(k, None)
            if keep[k] is not None:
                os.environ[k] = keep[k]

print("D. 점검표·텔레그램에 끼우기")
BAD = {k: {"last": "20261224", "n_last": 100, "n_hist": [100] * 10} for k, *_ in dh.BRANCHES}
for k in ("dart", "uni_events", "extra", "valuation"):
    BAD[k] = {"last": None, "n_last": None, "n_hist": []}
real = {k: getattr(dh, k, None) for k in ("collect", "backup_branch", "_skip_dates", "BACKUP_STATUS")}
with tempfile.TemporaryDirectory() as td:
    dh.collect = lambda asof=None, **k: (BAD, "20261224", CAL[:9]); dh._skip_dates = lambda: set(); dh.BACKUP_STATUS = Path(td) / "backup_status.json"
    dh.backup_branch = lambda ref, cal, skip=(): r2()
    plain = dh.assess(BAD, "20261224", CAL[:9]); pw = dh.warning_lines(plain, "20261224")
    try:
        rows, ref, warns = dh.run()
        check("앞 갈래의 줄·경고는 그대로 · 맨 끝에 한 줄만 는다", lambda: rows[:-1] == plain and rows[-1]["key"] == "backup" and warns[:-1] == pw and warns[-1].startswith("⚠️ DB 백업"))
        check("표에도 한 행", lambda: dh.to_markdown(rows, ref, "t").replace(dh.to_markdown(plain, ref, "t").split("\n\n정상 지연")[0], "").count("| DB 백업 | 20261222 | 2(1) |") == 1)
        check("되감기에는 없다", lambda: dh.run(asof="20261224_2359")[0] == plain)
        check("자료 경고 4줄이 그대로 앞에 남고 백업은 '1건 더'로", lambda: len(pw) == 4 and dh.telegram_lines()[:4] == pw and "1건 더" in dh.telegram_lines()[4])
        for k in ("extra", "valuation"): BAD[k] = dict(BAD["ohlcv"])
        check("자리가 있으면 텔레그램에 그대로", lambda: dh.telegram_lines()[-1].startswith("⚠️ DB 백업"))
        dh.BACKUP_STATUS.write_text('{"ok": false, "at": "20261223_2150"}', encoding="utf-8")
        check("지난 백업 실패 기록이 있으면 텔레그램에는 안 겹친다 · 점검표에는 남는다", lambda: not any("백업" in x for x in dh.telegram_lines()) and any("백업" in x for x in dh.run()[2]))
        dh.BACKUP_STATUS.write_text('{"ok": true}', encoding="utf-8"); check("성공 기록이면 종전대로 낸다(기록은 성공인데 파일이 사라진 경우)", lambda: any("백업" in x for x in dh.telegram_lines()))
        dh.backup_branch = real["backup_branch"]; imp = cleanup._load_dotenv_backup_keys
        cleanup._load_dotenv_backup_keys = lambda: 1 / 0
        try:
            check("백업 점검이 죽어도 다른 줄은 나온다", lambda: len(dh.run()[0]) == len(plain) + 1 and "점검 실패(ZeroDivisionError)" in dh.run()[2][-1])
        finally:
            cleanup._load_dotenv_backup_keys = imp
    finally:
        for k, v in real.items():
            setattr(dh, k, v)

print("E. 다른 파일과 맞물린 값")
bat = (REPO / "run_all_and_diversify.bat").read_text(encoding="utf-8", errors="replace"); cl = (REPO / "cleanup.py").read_text(encoding="utf-8"); nt = (REPO / "notify_telegram.py").read_text(encoding="utf-8")
check("간격 = 배치의 --backup-gap · cleanup 의 ohlcv_gap_days", lambda: dh.BACKUP_GAP == {"history": int(re.search(r"cleanup\.py .*--backup-gap (\d+)", bat)[1]), "ohlcv": inspect.signature(cleanup.backup_db).parameters["ohlcv_gap_days"].default})
check("파일 이름 꼴 = cleanup 이 만드는 이름", lambda: all(s in cl for s in ('f"history_{dt.date.today():%Y%m%d}.db.gz"', 'f"ohlcv_full_{dt.date.today():%Y%m%d}.db.gz"', 'f"ohlcv_core_{dt.date.today():%Y%m%d}.db.gz"')))
check("실패 기록 파일 = logs/backup_status.json (cleanup·notify 쪽에 있으면 같은 이름)", lambda: real["BACKUP_STATUS"] == dh.HERE / "logs" / "backup_status.json" and all("backup_status.json" in s for s in (cl, nt) if "BACKUP_STATUS" in s))
check("run() 이 skip_dates 를 넘긴다", lambda: "backup_branch(ref, cal, _skip_dates())" in inspect.getsource(dh.run))
check("배치 순서: 점검표 → 알림 → 백업", lambda: bat.index("python data_health.py") < bat.index("python notify_telegram.py") < bat.index("python cleanup.py"))
check("실패 기록을 쓰는 코드가 있으면 그것을 알리는 줄도 있다(없으면 겹침 막기가 알림을 지운다)", lambda: "backup_status.json" not in cl or "_backup_warning()" in nt)

print("\n" + (f"❌ 실패 {fails}건" if fails else "✅ test_backup_age 통과"))
sys.exit(1 if fails else 0)
