# -*- coding: utf-8 -*-
"""네이버 일봉 3,000개 한도 우회(naver_count_fix.py) — 가짜 서버만. 네트워크·운영 DB 를 건드리지 않는다.

가짜 서버는 2026-12-31 에 실측한 대로 답한다: count 가 한도(3,000)를 넘으면 403 · requestType=0 은 가장 최근 count 개 · requestType=2 는 startTime 까지의 count 개.
계약:
  A. 한도가 없던 서버에서 **원래 도구의 함수**가 내던 표와 한 칸도 다르지 않다(값·칸·형·날짜 인덱스·창 첫날의 등락률).
  B. 어떤 요청도 3,000개를 넘지 않는다. 매일 증분은 작게 한 번만 묻는다.
  C. 막힘(403)·서버 오류·연결 실패는 오류로 올라가 수집기가 '오류'로 적는다. 정말 자료가 없는 종목만 '자료 없음'.
  D. apply() 는 여러 번 불러도 같고, 가짜 도구면 조용히 지나가고, 도구 구조가 바뀌었으면 경고하고 원래 방식으로 둔다.
  E. 부르는 곳 셋(수집 · 스크리너 폴백 · 사후 검증)에 끼워져 있다.
실행: python tests/test_naver_count_fix.py   (다른 폴더의 코드를 시험하려면 환경 변수 SF_ROOT)
"""
import contextlib
import io
import os
import re
import sys
import types
from datetime import datetime
from pathlib import Path

REPO = Path(os.environ.get("SF_ROOT") or Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(REPO))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import pandas as pd  # noqa: E402
import requests  # noqa: E402
import FinanceDataReader as fdr  # noqa: E402
from FinanceDataReader.naver import data as nd  # noqa: E402

fails = 0


def check(name, cond, info=""):
    global fails
    try:
        ok = bool(cond() if callable(cond) else cond)
    except Exception as e:
        ok, info = False, f"{type(e).__name__}: {e}"
    print(("  ✓ " if ok else "  ✗ ") + name + ("" if ok else f"  ({str(info)[:200]})"))
    fails += not ok


ORIGINAL = nd._naver_data_reader
try:
    import naver_count_fix as F
except ImportError:
    print("  ✗ naver_count_fix.py 가 없음"); print("\n❌ 실패 1건"); sys.exit(1)
import universe_ohlcv as U  # noqa: E402

TODAY = pd.Timestamp(datetime.now().date())
DAYS = pd.bdate_range(end=TODAY, periods=8000)


def series(n, drop=()):
    return [f"{d:%Y%m%d}|{1000 + i % 37}|{1100 + i % 37}|{900 + i % 37}|{1000 + (i * 7) % 211}|{i % 5 * 100}" for i, d in enumerate(DAYS[-n:]) if i not in drop]


DATA = {"LONG": series(8000), "MID": series(900), "NEW": series(6), "ONE": series(1), "EDGE": series(3000), "EDGE1": series(3001), "GAP": series(900, drop=set(range(700, 760))), "NONE": []}
DATA["000001"], DATA["000002"] = DATA["MID"], []                       # 도구의 정식 입구는 여섯 자리 코드만 네이버로 보낸다


class Server:
    def __init__(self, limit=3000, status=200, raise_=None, stuck=False, page2=None):          # page2: 이어받는 요청에만 '403' 또는 빈 응답 'empty'
        self.limit, self.status, self.raise_, self.stuck, self.page2, self.asked, self.kw = limit, status, raise_, stuck, page2, [], []

    def get(self, url, params=None, **kw):
        self.kw.append(kw)
        p = dict(params or {})
        if not p:                                                    # 원래 도구는 주소에 붙여 묻는다
            p = dict(x.split("=") for x in url.split("?")[1].split("&"))
        n = int(p["count"]); self.asked.append(n)
        if self.raise_:
            raise self.raise_
        code = self.status if self.status != 200 else (403 if self.limit and n > self.limit else 200)
        rows = DATA.get(p["symbol"], [])
        if len(self.asked) > 1 and self.page2:
            code, rows = (403, rows) if self.page2 == "403" else (code, [])
        if str(p.get("requestType")) == "2" and not self.stuck:
            rows = [x for x in rows if x[:8] <= p["startTime"]]
        text = "" if code != 200 else "<chartdata>\n" + "\n".join(f'<item data="{x}" />' for x in rows[-n:]) + "\n</chartdata>"
        return types.SimpleNamespace(status_code=code, text=text)


@contextlib.contextmanager
def serve(srv):
    keep = requests.get
    requests.get = srv.get
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            yield srv
    finally:
        requests.get = keep


def both(sym, start, end=None):
    """(한도 없던 때 원래 도구의 표, 한도 있는 지금 우회의 표, 우회가 보낸 요청 수들)."""
    s, e = pd.Timestamp(start), pd.Timestamp(end) if end is not None else pd.Timestamp(datetime.now())
    with serve(Server(limit=None)):
        a = ORIGINAL(sym, s, e)
    with serve(Server()) as v:
        b = F.read(sym, s, e)
    return a, b, v.asked


def same(a, b):
    pd.testing.assert_frame_equal(a, b, check_freq=False, check_exact=True)
    return True


print("A. 원래 도구와 같은 표")
day = lambda k: DAYS[-k]
CASES = [("매일 증분(7일)", "LONG", TODAY - pd.Timedelta(days=7)), ("3년", "LONG", TODAY - pd.Timedelta(days=1100)), ("한도 바로 앞(2,990일째부터)", "LONG", day(2990)),
         ("한도 바로 뒤(3,000일째부터 — 전날이 다음 장에 있다)", "LONG", day(3000)), ("3,001일째부터", "LONG", day(3001)), ("두 장 경계(5,999일째)", "LONG", day(5999)),
         ("상장 6일째 종목을 1년 창으로", "NEW", TODAY - pd.Timedelta(days=370)), ("오늘 상장", "ONE", TODAY - pd.Timedelta(days=7)), ("상장한 지 꼭 3,000일", "EDGE", "1990-01-01"), ("꼭 3,001일", "EDGE1", "1990-01-01"),
         ("가운데가 비어 있는 종목의 빈 곳 바로 뒤부터", "GAP", DAYS[-900:][760]), ("시작일이 주말", "MID", next(d for d in pd.date_range(TODAY - pd.Timedelta(days=60), periods=7) if d.weekday() == 6))]
for name, sym, st in CASES:
    def one():
        a, b, asked = both(sym, st)
        return same(a, b) and len(b) > 0 and max(asked) <= 3000
    check(name, one)
check("8,000일 전부 — 원래 도구가 주던 최근 6,000일은 같고, 그 앞도 잘리지 않는다", lambda: (lambda a, b, q: len(a) == 6000 and len(b) == 8000 and same(a.iloc[1:], b.iloc[-5999:]) and max(q) <= 3000)(*both("LONG", "1980-01-01")))
check("끝 날짜로 자르기", lambda: same(*both("LONG", day(500), day(300))[:2]) and len(both("LONG", day(500), day(300))[1]) == 201)
check("창 첫날의 등락률이 빈 칸이 아니다(전날 종가를 받아서 계산)", lambda: both("LONG", TODAY - pd.Timedelta(days=7))[1]["Change"].notna().all() and both("LONG", day(3000))[1]["Change"].notna().all())

print("B. 요청 크기")
check("매일 증분은 한 번 · 20개 이하", lambda: (lambda q: len(q) == 1 and q[0] <= 20)(both("LONG", TODAY - pd.Timedelta(days=7))[2]))
check("3년은 한 번", lambda: len(both("LONG", TODAY - pd.Timedelta(days=1100))[2]) == 1)
check("8,000일은 세 번으로 나눔 · 모두 3,000 이하", lambda: (lambda q: len(q) == 3 and max(q) <= 3000)(both("LONG", "1980-01-01")[2]))


def broken(**kw):
    """이어받기가 잘못될 때 (오류 글, 보낸 요청 수) — 오류 없이 끝나면 글이 빈다."""
    with serve(Server(**kw)) as v:
        try:
            F.read("LONG", pd.Timestamp("1980-01-01"), TODAY); return "", len(v.asked)
        except RuntimeError as e:
            return str(e), len(v.asked)


check("서버가 같은 장만 되풀이하면 끝없이 돌지 않고 오류", lambda: broken(stuck=True)[1] == 2 and "이어받기 실패" in broken(stuck=True)[0])
check("둘째 장이 막히거나 비면 잘린 표가 아니라 오류", lambda: "403" in broken(page2="403")[0] and "이어받기 실패" in broken(page2="empty")[0])
with serve(Server()) as v:
    F.read("LONG", pd.Timestamp("1980-01-01"), TODAY)
check("기다리는 시간에 상한이 있다", lambda: all(k.get("timeout") for k in v.kw))

print("C. 막힘과 자료 없음")


def fetch(srv, sym="000001", patched=True):
    nd._naver_data_reader = ORIGINAL
    with serve(srv):
        if patched:
            return U.fetch_ohlcv(sym, f"{TODAY - pd.Timedelta(days=7):%Y-%m-%d}", f"{TODAY:%Y-%m-%d}")
        return fdr.DataReader(sym, f"{TODAY - pd.Timedelta(days=7):%Y-%m-%d}")


check("(되짚기) 원래 도구는 막히면 빈 표를 준다 — 이번 일의 꼴", lambda: len(fetch(Server(), patched=False)) == 0)
check("지금 한도에서 수집기가 시세를 받는다", lambda: len(fetch(Server())) >= 5)
check("한도가 더 줄어 막히면 '오류 · HTTP 403' 으로 적힌다(자료 없음이 아님)", lambda: (lambda x: x[0] == "ERR" and "403" in x[1])(fetch(Server(limit=1))))
check("서버 오류 500 · 연결 실패도 오류", lambda: fetch(Server(status=500))[0] == "ERR" and fetch(Server(raise_=requests.exceptions.ConnectionError("down")))[0] == "ERR")
check("정말 자료가 없는 종목은 종전대로 None", lambda: fetch(Server(), "000002") is None)

print("D. 끼우기")
nd._naver_data_reader = ORIGINAL
check("두 번 끼워도 같다", lambda: F.apply() and F.apply() and nd._naver_data_reader is F.read)
with serve(Server()):
    q = fdr.DataReader("000002", "2026-01-01")
check("끼운 뒤 도구의 정식 입구(DataReader)로도 우회를 탄다 — 없는 종목은 빈 표", lambda: len(q) == 0)
DATA["005930"] = DATA["LONG"]
with serve(Server()):
    q = fdr.DataReader("005930", f"{TODAY - pd.Timedelta(days=7):%Y-%m-%d}")
check("  있는 종목은 값이 온다", lambda: len(q) >= 5 and list(q.columns) == ["Open", "High", "Low", "Close", "Volume", "Change"])
real = sys.modules["FinanceDataReader"]; sys.modules["FinanceDataReader"] = types.SimpleNamespace(DataReader=None)
check("시험용 가짜 도구면 아무것도 안 하고 False", lambda: F.apply() is False)
sys.modules["FinanceDataReader"] = real
nd._naver_data_reader = ORIGINAL; hold = nd.__dict__.pop("_naver_data_reader"); buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    r = F.apply()
nd._naver_data_reader = hold
check("도구의 구조가 바뀌면 경고하고 원래 방식으로 둔다", lambda: r is False and "우회를 못 끼움" in buf.getvalue())

print("E. 부르는 곳")
src = lambda n: (REPO / n).read_text(encoding="utf-8")
check("수집 · 스크리너 폴백 · 사후 검증에 끼워져 있다", lambda: all(re.search(r"import FinanceDataReader as fdr[^\n]*\n(?:[^\n]*\n){0,2}?\s*naver_count_fix\.apply\(\)|import naver_count_fix\s+naver_count_fix\.apply\(\)", src(n)) for n in ("universe_ohlcv.py", "screener_fdr_v2_6.py", "validate_scores.py")))

print("\n" + (f"❌ 실패 {fails}건" if fails else "✅ test_naver_count_fix 통과"))
sys.exit(1 if fails else 0)
