# -*- coding: utf-8 -*-
"""적재 시점 가드(시제품 · 아직 어디에도 연결하지 않았다). kis_flows.upsert_flows 에 넘기기 직전의 행을 검사한다.

밀린 응답이면 종가만 붙잡는다. 이미 확정된 날짜는 있던 종가와 받은 시각을 그대로 둔다. 확정된 값이 없는 날짜는 같은 응답의
바로 앞 거래일 칸에 든 값(= 그날 종가)으로 채우고 받은 시각 끝에 g 를 붙인다. 그럴 근거가 없으면 비운다.
순매수 칸은 제 날짜가 맞으므로 언제나 새 값을 쓴다. 정상 응답은 받은 행을 그대로 돌려준다(0-diff).

붙이는 자리(kis_flows.main 의 일별 수급 반복문 — 운영 코드는 이 PR 에서 고치지 않는다):
    guard = CloseGuard(con, date)                             # 반복문 앞 · date = 그 함수의 기준일 변수(--date 포함)
    rows = guard.filter(tk, parse_rows(...))                  # 기존 parse_rows 줄
    print(guard.summary())                                    # 반복문 뒤"""
OK, SHIFTED, SUSPECT = "정상", "밀림", "의심"
MARK = "g"
WARN_SHARE = 0.10           # 붙잡은 종목이 이보다 많으면 정지가 아니라 수집 쪽 사정을 의심(평소 4%쯤)
MIN_HITS = 3                # 값으로 가릴 때 필요한 칸 수(반대 증거는 0이어야 한다)


def _digits(x):
    return "".join(ch for ch in str(x or "") if ch.isdigit())


def confirmed(day, value):
    """받은 날이 그 날짜보다 뒤인 값만 확정이다(당일 행의 종가는 다음 날 바뀐다)."""
    return value is not None and value[0] is not None and _digits(value[1])[:8] > day


def compare(rows, existing):
    """새 종가가 이미 확정된 종가와 (제 날짜로 맞는 칸, 다음 거래일 값과 맞는 칸). 두 날 종가가 같은 칸은 세지 않는다."""
    days = sorted(r["date"] for r in rows)
    nxt = dict(zip(days, days[1:]))
    known = {d: v[0] for d, v in existing.items() if confirmed(d, v)}
    own = nex = 0
    for r in rows:
        a, b, c = known.get(r["date"]), known.get(nxt.get(r["date"])), r.get("close")
        if a is None or b is None or c is None or a == b:
            continue
        own += c == a
        nex += c == b
    return own, nex


def check(rows, existing, base_day, listed):
    """base_day = 이번 수집의 기준 거래일 · listed = 그날 시세표에 이 종목 행이 있나(거래정지는 거래량 0 으로 행이 있다)."""
    if not rows or base_day is None:
        return OK
    own, nex = compare(rows, existing)
    aligned, moved = own >= MIN_HITS and nex == 0, nex >= MIN_HITS and own == 0
    if max(r["date"] for r in rows) >= base_day:
        return SUSPECT if moved else OK
    if listed or moved:
        return SHIFTED
    return OK if aligned else SUSPECT       # 시세표에도 없는 종목(상장폐지 등): 값이 제 날짜와 맞을 때만 통과


def hold_close(rows, existing, refill):
    """refill = 같은 응답 안에서 한 칸 되밀어 채워도 되나(밀림이 분명하고 제 날짜라는 증거가 하나도 없을 때)."""
    days = sorted(r["date"] for r in rows)
    older = dict(zip(days[1:], days))
    got = {r["date"]: r.get("close") for r in rows}
    out = []
    for r in rows:
        d = r["date"]
        if confirmed(d, existing.get(d)):
            out.append({**r, "close": existing[d][0], "fetched_at": existing[d][1]})
        elif refill and got.get(older.get(d)) is not None:
            out.append({**r, "close": got[older[d]], "fetched_at": f"{r['fetched_at']}{MARK}"})
        else:
            out.append({**r, "close": None})
    return out


class CloseGuard:
    def __init__(self, con, date=None):
        """date = 이번 수집의 기준일(YYYYMMDD). 시세표보다 앞선 지난 날이면 그날을 그대로 기준으로 쓴다."""
        self.con = con
        names = {n for (n,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.tables = [t for t in ("daily_ohlcv", "daily_ohlcv_extra") if t in names]
        newest = self._last_day("99999999")
        self.base_day = self._last_day(date or "99999999")
        self.follow = date is None or newest is None or date >= newest     # 시세표가 뒤처졌으면 응답에서 본 새 날짜를 따라간다
        self._listed = None
        self.held = {SHIFTED: [], SUSPECT: []}
        self.seen = 0

    def _last_day(self, date):
        days = [self.con.execute(f"SELECT MAX(date) FROM {t} WHERE date<=?", (date,)).fetchone()[0] for t in self.tables]
        return max((d for d in days if d), default=None)

    def _on_base(self, ticker):
        if self._listed is None:
            self._listed = {t for name in self.tables for (t,) in
                            self.con.execute(f"SELECT ticker FROM {name} WHERE date=?", (self.base_day,))}
        return ticker in self._listed

    def filter(self, ticker, rows):
        self.seen += 1
        if not rows:
            return rows
        newest = max(r["date"] for r in rows)
        if self.follow and (self.base_day is None or newest > self.base_day):
            self.base_day, self._listed = newest, None
        existing = {d: (c, at) for d, c, at in
                    self.con.execute("SELECT date, close, fetched_at FROM daily_flows WHERE ticker=?", (ticker,))}
        verdict = check(rows, existing, self.base_day, self._on_base(ticker))
        if verdict == OK:
            return rows
        self.held[verdict].append(ticker)
        return hold_close(rows, existing, verdict == SHIFTED and compare(rows, existing)[0] == 0)

    def summary(self):
        a, b = len(self.held[SHIFTED]), len(self.held[SUSPECT])
        text = f"   종가 밀림 가드: {self.seen}종목 중 밀린 응답 {a} · 의심 {b} — 종가만 붙잡음(수급은 적재)"
        if self.seen and (a + b) / self.seen > WARN_SHARE:
            text += f"\n   ⚠️  붙잡은 종목이 {(a + b) / self.seen:.0%} — 정지 종목으로 보기엔 많다. KIS 가 그날 행을 아직 안 냈는지 확인"
        return text
