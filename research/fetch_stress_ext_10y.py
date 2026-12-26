# -*- coding: utf-8 -*-
"""급락 선행 경보 축 ① 자료 수집 — VIX · VIX3M (CBOE 공식 CSV) + 대조용 FRED(VIXCLS · VXVCLS).

새 DB `../dh-q7m3k-data/stress_ext_10y.db` 에만 쓴다. 기존 DB(ohlcv_10y · macro_10y · ohlcv)는 열지 않는다.
저장 관례는 `research/fetch_macro_10y.py` 와 같다: 제공처 현지 날짜 그대로 · 빈 값은 행을 만들지 않음(채우기 없음) ·
응답 sha256·받은 시각·주소를 meta 에 · 인증·키 없음. 요청에는 일반 이름의 User-Agent 만 싣는다.
대상 파일이 이미 있으면 덮어쓰지 않는다. 평일 20:10~22:30(KST)에는 돌지 않는다.

  python -X utf8 research/fetch_stress_ext_10y.py --collect     # 받아서 새 DB 를 만든다(사용자가 시킬 때만)
  python -X utf8 research/fetch_stress_ext_10y.py --check       # 네트워크 없이 DB 만 읽어 품질 표를 낸다
"""
import sys, io, csv, json, hashlib, sqlite3, datetime, urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DB = REPO / ".." / "dh-q7m3k-data" / "stress_ext_10y.db"
OUT = Path(__file__).resolve().parent / "out_crash_fragility"
START = "2014-01-01"
UA = "Mozilla/5.0 (research-fetch)"
CBOE = "https://cdn.cboe.com/api/global/us_indices/daily_prices/{}_History.csv"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}&cosd={}&coed={}"
SRC = [("VIX_CBOE", "cboe", "VIX"), ("VIX3M_CBOE", "cboe", "VIX3M"), ("VIX_FRED", "fred", "VIXCLS"), ("VIX3M_FRED", "fred", "VXVCLS")]


def blocked_now():
    n = datetime.datetime.now()
    return n.weekday() < 5 and (20, 10) <= (n.hour, n.minute) <= (22, 30)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read(), dict(r.headers), r.geturl()


def parse_cboe(raw):
    rows = []; bad = 0
    rd = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    for x in rd:
        try:
            m, d, y = x["DATE"].strip().split("/")
            rows.append((f"{y}{int(m):02d}{int(d):02d}", float(x["CLOSE"])))
        except Exception:
            bad += 1
    return rows, bad


def parse_fred(raw):
    rows = []; empty = 0
    rd = csv.reader(io.StringIO(raw.decode("utf-8-sig"))); next(rd)
    for d, v in rd:
        v = v.strip()
        if v in ("", "."):
            empty += 1; continue
        rows.append((d.replace("-", ""), float(v)))
    return rows, empty


def collect():
    if blocked_now():
        sys.exit("평일 20:10~22:30 에는 받지 않는다.")
    if DB.exists():
        sys.exit(f"이미 있다 — 덮어쓰지 않는다: {DB}")
    today = datetime.date.today().isoformat()
    got = {}
    for key, kind, sym in SRC:
        url = CBOE.format(sym) if kind == "cboe" else FRED.format(sym, START, today)
        raw, hdr, final = get(url)
        rows, skipped = (parse_cboe if kind == "cboe" else parse_fred)(raw)
        rows = [r for r in rows if r[0] >= START.replace("-", "")]
        got[key] = dict(rows=rows, url=url, final_url=final, sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw), skipped=skipped,
                        last_modified=hdr.get("Last-Modified"), http_date=hdr.get("Date"), fetched_at=datetime.datetime.now().astimezone().isoformat(timespec="seconds"))
        print(f"{key}: {len(rows)}행 · {rows[0][0]}~{rows[-1][0]} · 빈/못 읽은 줄 {skipped} · Last-Modified {hdr.get('Last-Modified')} · Date {hdr.get('Date')}")
    con = sqlite3.connect(str(DB))
    con.execute("CREATE TABLE series_daily(series TEXT NOT NULL, date TEXT NOT NULL CHECK(length(date)=8), close REAL NOT NULL, source TEXT, fetched_at TEXT, PRIMARY KEY(series,date))")
    con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
    for key, g in got.items():
        con.executemany("INSERT INTO series_daily VALUES(?,?,?,?,?)", [(key, d, v, g["url"], g["fetched_at"]) for d, v in g["rows"]])
        con.execute("INSERT INTO meta VALUES(?,?)", (f"series:{key}", json.dumps({k: v for k, v in g.items() if k != "rows"}, ensure_ascii=False)))
    con.execute("INSERT INTO meta VALUES(?,?)", ("run", json.dumps(dict(start=START, date_semantics="provider-local date as published", no_fill=True, no_authentication=True,
                                                                      purpose="research only — PREDESIGN_crash_fragility_20261226 axis 1"), ensure_ascii=False)))
    con.commit(); con.close()
    print(f"새 DB: {DB}")


def check():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True); con.execute("PRAGMA query_only=ON")
    lines = []
    def p(s=""):
        print(s); lines.append(str(s))
    p("[integrity] " + con.execute("PRAGMA integrity_check").fetchone()[0])
    S = {}
    for (key,) in con.execute("SELECT DISTINCT series FROM series_daily ORDER BY 1"):
        r = con.execute("SELECT date, close FROM series_daily WHERE series=? ORDER BY date", (key,)).fetchall()
        S[key] = dict(r)
        m = json.loads(con.execute("SELECT value FROM meta WHERE key=?", (f"series:{key}",)).fetchone()[0])
        nonpos = sum(1 for _, v in r if v <= 0)
        wk = sum(1 for d, _ in r if datetime.date(int(d[:4]), int(d[4:6]), int(d[6:])).weekday() >= 5)
        p(f"{key}: {len(r)}행 · {r[0][0]}~{r[-1][0]} · 0 이하 {nonpos} · 주말 날짜 {wk} · 빈/못 읽은 줄 {m['skipped']} · sha256 {m['sha256'][:16]}… · {m['bytes']}B · Last-Modified {m['last_modified']} · 받은 때 {m['fetched_at']}")
    for a, b in (("VIX_CBOE", "VIX_FRED"), ("VIX3M_CBOE", "VIX3M_FRED")):
        A, B = S[a], S[b]; both = sorted(set(A) & set(B))
        diff = [(d, A[d], B[d]) for d in both if abs(A[d] - B[d]) > 0.005]
        onlyA = sorted(set(A) - set(B)); onlyB = sorted(set(B) - set(A))
        p(f"\n[대조 {a} ↔ {b}] 겹치는 날 {len(both)} · 값 다른 날(>0.005) {len(diff)} · CBOE 에만 {len(onlyA)} · FRED 에만 {len(onlyB)}")
        if diff:
            p("  다른 날(최대 10): " + ", ".join(f"{d} {x:.2f}/{y:.2f}" for d, x, y in diff[:10]))
        if onlyA:
            p("  CBOE 에만(최대 15): " + ", ".join(onlyA[:15]) + (" …" if len(onlyA) > 15 else ""))
        if onlyB:
            p("  FRED 에만(최대 15): " + ", ".join(onlyB[:15]) + (" …" if len(onlyB) > 15 else ""))
    v, m3 = S["VIX_CBOE"], S["VIX3M_CBOE"]
    both = sorted(set(v) & set(m3))
    p(f"\n[VIX·VIX3M 같은 날짜] {len(both)}일 · VIX 에만 {len(set(v)-set(m3))} · VIX3M 에만 {len(set(m3)-set(v))}")
    con.close()
    OUT.mkdir(exist_ok=True)
    (OUT / "vix_fetch_check.txt").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    if "--collect" in sys.argv:
        collect()
    if "--check" in sys.argv or "--collect" in sys.argv:
        check()
    if len(sys.argv) == 1:
        print(__doc__)
