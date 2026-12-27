"""실제 DB·실제 백업 폴더(이름·크기만)로 전후 대조 + 지난 배치 로그의 백업 이름으로 헛경보 되짚기. 경로는 안 찍는다.
사용: 환경 변수 BACKUP_DIR 에 백업 폴더를 넣고  python -X utf8 zero_diff_health.py <임시 작업 폴더>"""
import glob, json, os, re, sqlite3, subprocess, sys
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8"); HERE = Path(__file__).resolve().parent; RL = HERE.parents[2]; S = Path(sys.argv[1]).resolve(); S.mkdir(exist_ok=True); D = RL.parent / "dh-q7m3k-data"
os.environ.update(OHLCV_DB=str(D / "ohlcv.db"), HISTORY_DB=str(RL / "history.db"), EARNINGS_DB=str(D / "earnings.db"), MARKET_FLOWS_DB=str(D / "market_flows_10y.db"))
BD = os.environ["BACKUP_DIR"]
def clones(W, patch, new):
    """작업 폴더에 고치기 전(base)·후 사본을 만든다(있으면 그대로 쓴다)."""
    for x in ("base", new):
        if not (W / x).exists():
            subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(HERE.parents[2]), str(W / x)], check=True)
            if x == new: subprocess.run(["git", "apply", str(HERE / patch)], cwd=W / x, check=True)
clones(S, "patch38_backup_age.diff", "A")
def load(x):
    for m in ("data_health", "cleanup", "universe_events"): sys.modules.pop(m, None)
    sys.path.insert(0, str(S / x)); import data_health as m; sys.path.pop(0)
    m.SECTOR_CACHE = RL / "sector_cache.json"; m.SKIP_DATES = RL / "skip_dates.txt"; return m
b = load("base"); r0, ref0, w0 = b.run(); t0 = b.telegram_lines()
bb = {a: b.run(asof=a) for a in ("20261006_2359", "20260911_2359", "20261118_2359")}
a = load("A")
sys.path.insert(0, str(S / "A")); r1, ref1, w1 = a.run(); t1 = a.telegram_lines()
print("지금: 앞 갈래 행", "같음" if r1[:-1] == r0 else "다름", len(r0), "→", len(r1), "| 경고", "같음" if w1 == w0 else "다름", "| 텔레그램", "같음" if t1 == t0 else "다름")
print("되감기 셋:", ["같음" if a.run(asof=k) == v else "다름" for k, v in bb.items()])
now = "2026-12-27 00:00"; m0, m1 = b.to_markdown(r0, ref0, now).split("\n"), a.to_markdown(r1, ref1, now).split("\n"); print("표 글 차이:", [x for x in m1 if x not in m0], [x for x in m0 if x not in m1])
jl = lambda r, w: json.dumps(r, ensure_ascii=False); print("경로 흔적:", any(s in jl(r1, w1) + str(w1) for s in [BD, Path(BD).parent.name, os.environ["USERNAME"]]))
con = sqlite3.connect(f"file:{D/'ohlcv.db'}?mode=ro", uri=True); cal = [str(x[0]) for x in con.execute("SELECT DISTINCT date FROM daily_ohlcv WHERE date>='20261001' ORDER BY 1")]
made = {"h": [], "o": []}; bad = []; n = 0; lags = {}
for f in sorted(glob.glob(str(RL / "logs" / "auto_run_*_*.log"))):
    d = re.search(r"auto_run_(\d{8})", f)[1]; t = open(f, encoding="utf-8", errors="replace").read()
    if d >= "20261020" and "SKIPPED" not in f:                # 매일 백업은 10/19 배치부터
        files = [(f"history_{x}.db.gz", 1) for x in made["h"][-10:]] + [(f"ohlcv_full_{x}.db.gz", 1) for x in made["o"][-2:]]
        r = a.backup_row(files, "full", d, [c for c in cal if c <= d], d); n += 1; lags[r["note"].split("ohlcv")[1].split("(")[1].split("거")[0]] = lags.get(r["note"].split("ohlcv")[1].split("(")[1].split("거")[0], 0) + 1
        if r["status"] != "ok" or r["lag"] != 1: bad.append((d, r["note"]))
    made["h"] += re.findall(r"DB 백업: history_(\d{8})", t); made["o"] += re.findall(r"ohlcv_full_(\d{8})", t)
print(f"지난 배치 {n}일 되짚기: 경고이거나 history 지연이 1이 아닌 날 {len(bad)} {bad[:5]} · ohlcv 지연(거래일) 분포 {dict(sorted(lags.items()))}")
