# -*- coding: utf-8 -*-
"""shadow_kis_valuation.py — KIS 현재가의 PER/PBR/EPS/BPS 를 하루 한 번 따로 쌓는다 (2026-12-25 · D101 · 관측 전용)

왜: KRX(pykrx)가 막히면 가치 자료가 비어 대형 점수·v3 가치 점수·저변동 ROE 가 빠진다. KIS 값으로 옮길 수 있는지 KRX 값과
    견주려면 KIS 값이 쌓여 있어야 하는데, KIS 는 '지금 값'만 주고 지난 날짜를 주지 않는다 → 미리 쌓는다.
무엇: 종목마다 '주식현재가 시세'(FHKST01010100 · KRX 기준 J) 1회 → ../dh-q7m3k-data/shadow_kis_valuation/kis_val_YYYYMMDD.csv
    칸: base_date, ticker, ok(1/0), per, pbr, eps, bps, price, stac_month(결산월), err, fetched_at
    KIS 종가 ÷ BPS·EPS 는 여기서 쌓지 않는다 — 재료(daily_flows · valuation_daily)가 DB 에 남아 언제든 계산된다.
분리: 점수·판정·화면·알림 어디에서도 읽지 않는다. DB 는 읽기 전용(mode=ro)으로 종목 목록만 읽는다. 저장소 안에는 아무것도 쓰지 않는다
    (예외 하나: 토큰이 만료 직전이면 kis_flows.get_token 이 평소처럼 kis_token.json 을 갱신한다).
안전: 어떤 실패든 종료 코드 0 · 전체 시간 상한(DEADLINE_S) · 그래도 안 끝나면 감시 타이머가 강제로 끝낸다 · 연속 실패 STOP_AFTER_FAILS 번이면 멈춘다.
켜기: 저장소 루트에 빈 파일 shadow_kis_on.flag 를 만들면 run_auto_logged.bat 이 배치·알림·백업이 다 끝난 뒤 부른다. 지우면 꺼진다.
실행(수동): python shadow_kis_valuation.py [--limit 5] [--out-dir 경로] [--force]
    같은 날 다시 돌리면 실패한 종목만 다시 받아 합친다."""
import csv
import os
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / ".." / "dh-q7m3k-data"
OUT_DIR = DATA / "shadow_kis_valuation"
TR_PRICE = "FHKST01010100"
URL_PATH = "/uapi/domestic-stock/v1/quotations/inquire-price"
INTERVAL_S = 0.15          # 호출 사이 최소 간격 — 초당 6.7회 이하(공지 한도 초당 18회 · 같은 계좌를 PTW 도 쓴다)
TIMEOUT_S = 10
DEADLINE_S = 20 * 60       # 수집 상한 — 넘으면 받은 것까지만 저장
WATCHDOG_S = 25 * 60       # 그래도 안 끝나면 프로세스를 끝낸다(종료 코드 0)
STOP_AFTER_FAILS = 30
FIELDS = ["per", "pbr", "eps", "bps"]
COLS = ["base_date", "ticker", "ok", *FIELDS, "price", "stac_month", "err", "fetched_at"]


def num(v):
    """'1,234.5' → 1234.5 · 빈 값·깨진 값 → None. (순수)"""
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def parse(j):
    """응답 JSON → (값 dict, 오류 글). 네 칸이 모두 숫자여야 성공(0 은 정상 값 — KIS 가 준 그대로 둔다). (순수)"""
    if not isinstance(j, dict):
        return {}, "응답 형식 다름"
    if str(j.get("rt_cd")) != "0":
        return {}, f"rt_cd={j.get('rt_cd')} {str(j.get('msg1') or '').strip()[:60]}"
    o = j.get("output") or {}
    v = {k: num(o.get(k)) for k in FIELDS}
    v["price"] = num(o.get("stck_prpr"))
    v["stac_month"] = str(o.get("stac_month") or "").strip()
    miss = [k for k in FIELDS if v[k] is None]
    return v, ("빈 칸: " + ",".join(miss) if miss else "")


def last_session(now, holidays=()):
    """지금 KIS 현재가가 가리키는 거래일(YYYYMMDD). 평일 16시 뒤 = 오늘, 09시 전 = 어제부터 거슬러 주말·휴장일을 뺀 첫 날. (순수)"""
    d = now.date() if now.hour >= 9 or now.weekday() >= 5 else now.date() - timedelta(days=1)
    while d.weekday() >= 5 or d.strftime("%Y%m%d") in holidays:
        d -= timedelta(days=1)
    return d.strftime("%Y%m%d")


def why_skip(now, base, holidays=()):
    """지금 받으면 base(시세 표 마지막 날)의 값이라고 할 수 없는 때면 까닭을 돌려준다. 괜찮으면 ''. (순수)
    장중 = 값이 움직인다 · 시세 표가 직전 거래일이 아님 = 그날 시세 수집 실패나 적어 두지 않은 휴장일(어느 날 값인지 모른다 → 안 받는 쪽)."""
    if not base:
        return "시세 표에 날짜가 없음"
    if now.weekday() < 5 and 9 <= now.hour < 16 and now.strftime("%Y%m%d") not in holidays:
        return "평일 장중 — 값이 움직인다"
    want = last_session(now, holidays)
    return "" if base == want else f"시세 표 마지막 날({base})이 직전 거래일({want})이 아님"


def read_holidays(path=HERE / "skip_dates.txt"):
    """배치가 쓰는 휴장일 목록(한 줄 YYYYMMDD). 없으면 빈 집합."""
    try:
        return {x.strip()[:8] for x in Path(path).read_text(encoding="utf-8", errors="ignore").splitlines() if x.strip()[:8].isdigit()}
    except OSError:
        return set()


def universe(db):
    """시세 본표 + 보충표의 최근 5거래일 종목(읽기 전용 — 마지막 날이 일부만 적재돼도 빠지지 않게). 반환 (마지막 날, [종목코드])."""
    import sqlite3
    con = sqlite3.connect(f"file:{Path(db).resolve().as_posix()}?mode=ro", uri=True, timeout=10)
    try:
        base, out = con.execute("SELECT MAX(date) FROM daily_ohlcv").fetchone()[0], []
        for t in ("daily_ohlcv", "daily_ohlcv_extra"):
            if not con.execute("SELECT 1 FROM sqlite_master WHERE name=?", (t,)).fetchone():
                continue
            days = [r[0] for r in con.execute(f"SELECT DISTINCT date FROM {t} ORDER BY date DESC LIMIT 5")]
            if days:
                have = set(out)
                out += [r[0] for r in con.execute(f"SELECT ticker, MAX(close*COALESCE(shares,0)) v FROM {t} WHERE date>=? GROUP BY ticker ORDER BY v DESC, ticker", (days[-1],)) if r[0] not in have]
        return base, out
    finally:
        con.close()


def load_done(path):
    """같은 날 파일이 있으면 (성공한 행 {종목: 행}, 불렀지만 실패한 종목 집합)."""
    if not path.exists():
        return {}, set()
    with open(path, encoding="utf-8-sig", newline="") as f:
        R = list(csv.DictReader(f))
    return {r["ticker"]: r for r in R if r.get("ok") == "1"}, {r["ticker"] for r in R if r.get("ok") != "1" and not str(r.get("err")).startswith("안 부름")}


def save(path, rows):
    """임시 파일에 쓰고 바꿔치기 — 중간에 끊겨도 반쪽 파일이 남지 않는다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def collect(tickers, base, fetch, deadline, sleep=time.sleep, clock=time.time, checkpoint=None):
    """fetch(종목) → JSON. 종목마다 한 행(실패·안 부른 것도 남긴다). '초당 거래건수' 면 1초 쉬고 한 번 더.
    연속 실패는 접속·KIS 오류만 센다(값 칸이 빈 종목은 그 종목 사정). checkpoint(행들): 500종목마다 불러 중간 저장."""
    rows, streak, stop = [], 0, ""
    for i, tk in enumerate(tickers, 1):
        if not stop and clock() > deadline:
            stop = "시간 상한"
        if not stop and streak >= STOP_AFTER_FAILS:
            stop = f"연속 실패 {STOP_AFTER_FAILS}번"
        v, err = {}, ("안 부름: " + stop if stop else "")
        if not stop:
            for attempt in (1, 2):
                sleep(INTERVAL_S)
                try:
                    v, err = parse(fetch(tk))
                except Exception as e:                       # 오류 글에는 종류만 — 주소·키가 섞이지 않게
                    v, err = {}, type(e).__name__
                if attempt == 1 and "초당" in err:
                    sleep(1.0)
                    continue
                break
            streak = streak + 1 if err and not v else 0
        rows.append({"base_date": base, "ticker": tk, "ok": 0 if err else 1, **{k: v.get(k) for k in [*FIELDS, "price", "stac_month"]},
                     "err": err, "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")})
        if i % 500 == 0 and not stop:
            print(f"  [{i}/{len(tickers)}] 성공 {sum(r['ok'] for r in rows)}", flush=True)
            if checkpoint:
                checkpoint(rows)
    return rows, stop


def kis_fetcher():
    """기존 kis_flows 의 키·토큰 길을 그대로 쓴다(그 파일은 고치지 않는다). 반환: 종목 → 응답 JSON."""
    import requests
    import kis_flows as kf
    kf.load_env(HERE / ".env")
    key, sec = os.environ.get("KIS_APP_KEY", "").strip(), os.environ.get("KIS_APP_SECRET", "").strip()
    if not (key and sec):
        raise RuntimeError("KIS 키 없음")
    token = kf.get_token(key, sec, HERE / "kis_token.json")
    s = requests.Session()
    head = {"content-type": "application/json", "authorization": f"Bearer {token}", "appkey": key, "appsecret": sec, "tr_id": TR_PRICE, "custtype": "P"}
    return lambda tk: s.get(kf.BASE + URL_PATH, headers=head, params={"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": tk}, timeout=TIMEOUT_S).json()


def run(argv=None, fetch=None, now=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="앞에서 N종목만(시험용)")
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    ap.add_argument("--db", default=os.environ.get("OHLCV_DB", str(DATA / "ohlcv.db")))
    ap.add_argument("--force", action="store_true", help="장중·날짜 불일치여도 받는다(시험용)")   # --limit·--force 는 이름에 _test 가 붙은 파일에 쓴다(진짜 기록과 안 섞이게)
    a = ap.parse_args(argv)
    t0 = time.time()
    now = now or datetime.now()
    print(f"[shadow] 시작 {now:%Y-%m-%d %H:%M:%S}")
    base, tickers = universe(a.db)
    hol = read_holidays()
    skip = why_skip(now, base, hol)
    if skip and not a.force:
        print(f"[shadow] 건너뜀 — {skip}")
        return
    path = Path(a.out_dir) / f"kis_val_{base}{'_test' if a.limit or a.force else ''}.csv"
    if a.limit:
        tickers = tickers[:a.limit]
    done, failed = load_done(path)
    todo = sorted((t for t in tickers if t not in done), key=lambda t: t in failed)      # 안 부른 종목 먼저, 실패했던 종목은 뒤로
    deadline = t0 + DEADLINE_S
    if now.hour < 9 and now.weekday() < 5 and now.strftime("%Y%m%d") not in hol:          # 새벽에 돌면 장이 열리기 전에 멈춘다
        deadline = min(deadline, t0 + (now.replace(hour=9, minute=0, second=0, microsecond=0) - now).total_seconds())
    print(f"[shadow] 기준일 {base} · 대상 {len(tickers)} · 이미 받은 것 {len(done)} · 부를 것 {len(todo)}", flush=True)
    if not todo:
        return
    rows, stop = collect(todo, base, fetch or kis_fetcher(), deadline, checkpoint=lambda r: save(path, [*done.values(), *r]))
    save(path, [*done.values(), *rows])
    bad = [r for r in rows if not r["ok"]]
    kinds = {}
    for r in bad:
        kinds[r["err"]] = kinds.get(r["err"], 0) + 1
    print(f"[shadow] 저장 {path.name} · 이번 성공 {len(rows) - len(bad)} · 실패 {len(bad)} · {time.time() - t0:.0f}초" + (f" · 중단: {stop}" if stop else ""))
    for k, n in sorted(kinds.items(), key=lambda x: -x[1])[:5]:
        print(f"    실패 {n}: {k}")


def _give_up():
    """감시 타이머 — 까닭을 한 줄 남기고 끝낸다(받은 것은 500종목마다 저장돼 있다)."""
    try:
        print(f"[shadow] {WATCHDOG_S:.0f}초가 지나도 안 끝나 강제로 끝냄(배치와 무관)", flush=True)
    finally:
        os._exit(0)


def guarded(argv=None):
    """무슨 일이 있어도 0 을 돌려준다(SystemExit·KeyboardInterrupt 포함)."""
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        w = threading.Timer(WATCHDOG_S, _give_up)
        w.daemon = True
        w.start()
        run(argv)
        w.cancel()
    except BaseException as e:
        try:
            print(f"[shadow] 실패(배치와 무관): {type(e).__name__}" + (f" — {str(e)[:80]}" if isinstance(e, RuntimeError) else ""))
        except BaseException:
            pass
    return 0


if __name__ == "__main__":
    guarded()
    try:
        sys.stdout.flush()
    except BaseException:
        pass
    os._exit(0)
