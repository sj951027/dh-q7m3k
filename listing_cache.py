# -*- coding: utf-8 -*-
"""
listing_cache.py — FDR StockListing 예비 캐시 (2026-09-08 사건 대응)
=====================================================================
왜: 2026-09-08 20:10 `FinanceDataReader.StockListing('KRX'/'KOSPI'/'KOSDAQ')` 이 HTTP 404 를 내자
    universe_ohlcv(시세 수집)·스크리너 유니버스·대형 트랙 유니버스가 전부 무너져 그날 측정이 통째로 날아갔다
    (stage1 75/20행 → 완전성 게이트 배포 보류, lowvol/wu 적재 0, 9/08 시세 미수집).
    상장 목록은 하루 사이에 거의 안 바뀌므로 **성공한 날의 목록을 저장해 두고, 실패한 날엔 그걸 쓴다.**

동작:
  save(market, rows)  성공 시 저장 — rows: [{code, name, market, shares, marcap, sector}] (없는 값은 None)
  load(market)        → (rows, saved_at) 또는 (None, None). market: 'KRX'(전체) | 'KOSPI' | 'KOSDAQ'
  seed_from_db()      캐시가 없을 때 1회 — ohlcv.db 최신일(종목·시장·주식수·종가) + history.db 이름 + sector_cache.json 으로 만든다.

파일: ../dh-q7m3k-data/listing_cache.json (레포 밖, raw 데이터 격리 원칙과 동일). 형식:
  {"saved_at": "YYYY-MM-DD HH:MM:SS", "source": "fdr"|"seed", "rows": [...]}   — 시장별 파일이 아니라 KRX 전체 1개.
정상인 날엔 save() 한 줄만 더 도는 것이라 산출 0-diff. 실패한 날에만 load() 경로를 탄다.
"""
import json
import os
import sqlite3
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DH_DATA_DIR", os.path.join(HERE, "..", "dh-q7m3k-data"))
CACHE_PATH = os.environ.get("LISTING_CACHE", os.path.join(DATA_DIR, "listing_cache.json"))
OHLCV_DB = os.environ.get("OHLCV_DB", os.path.join(DATA_DIR, "ohlcv.db"))
HISTORY_DB = os.path.join(HERE, "history.db")
SECTOR_CACHE = os.path.join(HERE, "sector_cache.json")

_FIELDS = ("code", "name", "market", "shares", "marcap", "sector")


def _norm(r):
    d = {k: r.get(k) for k in _FIELDS}
    d["code"] = str(d["code"] or "").strip().zfill(6)
    d["market"] = str(d["market"] or "").strip().upper()
    d["name"] = (str(d["name"]).strip() if d.get("name") is not None else "") or ""
    for k in ("shares", "marcap"):
        try:
            d[k] = int(float(d[k])) if d[k] is not None and d[k] == d[k] else None
        except Exception:
            d[k] = None
    d["sector"] = (str(d["sector"]).strip() if d.get("sector") else "") or ""
    return d


def save(market, rows, source="fdr"):
    """성공한 목록을 저장. market='KRX' 면 전체 교체, 'KOSPI'/'KOSDAQ' 면 그 시장 행만 교체(다른 시장 행 보존).
    실패해도 예외 없음(비치명)."""
    try:
        rows = [_norm(r) for r in rows if str(r.get("code", "")).strip()]
        if len(rows) < 100:          # 비정상 목록은 저장 안 함(빈 캐시로 덮어쓰기 방지)
            return False
        market = str(market).upper()
        if market == "KRX":
            merged = rows
        else:
            old, _ = load("KRX")
            keep = [r for r in (old or []) if r["market"] != market]
            merged = keep + [dict(r, market=market) for r in rows]
        os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
        tmp = CACHE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                       "source": source, "rows": merged}, f, ensure_ascii=False)
        os.replace(tmp, CACHE_PATH)
        return True
    except Exception as e:
        print(f"   ⚠️ listing_cache 저장 실패(비치명): {e}")
        return False


def load(market="KRX"):
    """→ (rows, saved_at). 없으면 (None, None)."""
    try:
        with open(CACHE_PATH, encoding="utf-8") as f:
            d = json.load(f)
        rows = [_norm(r) for r in d.get("rows", [])]
        market = str(market).upper()
        if market != "KRX":
            rows = [r for r in rows if r["market"] == market]
        return (rows if rows else None), d.get("saved_at")
    except Exception:
        return None, None


# ─── [2026-12-05] 상장목록의 시총 칸이 비어 올 때의 대비 ───────────────────────────────
# 사건: FDR 목록이 12/02 밤 404 에서 돌아온 뒤 12/03·12/04 배치 시간(20:1x~20:4x)에 받은 목록은 시총(Marcap)이
#   전부 비어 있었다(주식 수는 정상 · 12/02 밤과 12/05 아침에는 시총도 정상 — 까닭 모름). 그 결과
#   ① 스크리너의 '시총 상위 10 외국인 수급'이 엉뚱한 10종목으로 계산돼 외인 점수가 +2/+1 → 0 이 됐고
#      (종합 30점 컷에서 stage2 후보가 줄었으나 그 종목들은 과매도 40점 미만이라 stage3·점수에는 영향 없었다) ② 대형 트랙 유니버스가 '유효 0개'로 이틀 0행이었다.
# 대비: 시총이 빈 종목만 종가×주식수로 채운다(목록의 종가 → 없으면 ohlcv.db 최신 종가). 시총이 멀쩡한 날엔 아무것도 안 바뀐다.
MARCAP_FLAG = os.path.join(DATA_DIR, "listing_marcap_blank.json")


def _pos(v):
    """양수인 유한 실수면 그 값, 아니면 None."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if (f == f and f > 0 and f != float("inf")) else None


def latest_close_shares(ohlcv_db=None):
    """ohlcv.db 본 표 + 보충표의 '각 표 최신일' 종가·주식수 → {ticker: (close, shares)}. 읽기 전용, 실패하면 {}."""
    out = {}
    try:
        p = os.path.abspath(ohlcv_db or OHLCV_DB).replace("\\", "/")
        con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        try:
            for tb in ("daily_ohlcv_extra", "daily_ohlcv"):          # 본 표를 뒤에 읽어 겹치면 본 표가 이긴다
                if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tb,)).fetchone():
                    continue
                last = con.execute(f"SELECT MAX(date) FROM {tb}").fetchone()[0]
                for t, c, s in con.execute(f"SELECT ticker, close, shares FROM {tb} WHERE date=?", (last,)):
                    out[str(t).zfill(6)] = (c, s)
        finally:
            con.close()
    except Exception:
        return {}
    return out


def fill_marcap(codes, marcap, close=None, shares=None, step="", ohlcv_db=None, note=True):
    """시총이 빈(빈 값·0 이하) 종목만 종가×주식수로 채운다. 멀쩡한 값은 건드리지 않는다.
    순서: ① 목록의 종가×주식수 ② ohlcv.db 최신 종가 × (목록 주식수, 없으면 DB 주식수). 그래도 없으면 None.
    반환: (시총 list — 못 채운 자리는 None, 정보 {n_total, n_blank, n_listing, n_db, n_left}).
    빈 것이 하나라도 있었으면 그날 표식 파일(MARCAP_FLAG)에 적는다 — 텔레그램이 읽는다(note=False 면 안 적음)."""
    n = len(codes)
    close = list(close) if close is not None else [None] * n
    shares = list(shares) if shares is not None else [None] * n
    out, info = [], {"n_total": n, "n_blank": 0, "n_listing": 0, "n_db": 0, "n_left": 0}
    db = None
    for code, m, c, s in zip(codes, marcap, close, shares):
        v = _pos(m)
        if v is not None:
            out.append(v); continue
        info["n_blank"] += 1
        c1, s1 = _pos(c), _pos(s)
        if c1 is not None and s1 is not None:
            out.append(c1 * s1); info["n_listing"] += 1; continue
        if db is None:
            db = latest_close_shares(ohlcv_db)
        dc, ds = db.get(str(code).zfill(6), (None, None))
        c2, s2 = _pos(dc), (s1 if s1 is not None else _pos(ds))
        if c2 is not None and s2 is not None:
            out.append(c2 * s2); info["n_db"] += 1
        else:
            out.append(None); info["n_left"] += 1
    if info["n_blank"] and note:
        _note_marcap_blank(step, info)
    return out, info


def _note_marcap_blank(step, info):
    """표식 파일에 오늘 날짜로 덧붙인다(같은 날 여러 단계가 적는다). 실패해도 예외 없음."""
    try:
        today = datetime.now().strftime("%Y%m%d")
        d = {}
        if os.path.exists(MARCAP_FLAG):
            with open(MARCAP_FLAG, encoding="utf-8") as f:
                d = json.load(f)
        if d.get("date") != today:
            d = {"date": today, "steps": {}}
        d["steps"][str(step or "?")] = dict(info, at=datetime.now().strftime("%H:%M"))
        tmp = MARCAP_FLAG + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, MARCAP_FLAG)
    except Exception:
        pass


def marcap_blank_today(today=None):
    """오늘 표식이 있으면 {단계: 정보}, 없으면 {}."""
    try:
        with open(MARCAP_FLAG, encoding="utf-8") as f:
            d = json.load(f)
        return d.get("steps", {}) if d.get("date") == (today or datetime.now().strftime("%Y%m%d")) else {}
    except Exception:
        return {}


def seed_from_db(force=False):
    """캐시가 없을 때 DB 로 만든다(네트워크 0). 이름은 history.db(stage1_oversold 최신·large_universe)에서,
    업종은 sector_cache.json 에서. 이름 없는 종목은 '' (스크리너의 금융/리츠 이름 필터는 그 종목엔 안 걸림)."""
    if not force and load("KRX")[0]:
        return 0
    con = sqlite3.connect(f"file:{OHLCV_DB}?mode=ro", uri=True)
    last = con.execute("SELECT MAX(date) FROM daily_ohlcv").fetchone()[0]
    rows = con.execute(
        "SELECT ticker, market, shares, close FROM daily_ohlcv WHERE date=?", (last,)).fetchall()
    con.close()
    names = {}
    try:
        h = sqlite3.connect(f"file:{HISTORY_DB}?mode=ro", uri=True)
        for t, n in h.execute("SELECT ticker, name FROM large_universe WHERE name IS NOT NULL AND name<>''"):
            names[str(t).zfill(6)] = n
        for t, n in h.execute(
                "SELECT ticker, name FROM stage1_oversold WHERE name IS NOT NULL AND name<>'' "
                "ORDER BY run_id"):          # 뒤에 올수록 최신 → 최신 이름이 남음
            names[str(t).zfill(6)] = n
        h.close()
    except Exception as e:
        print(f"   ⚠️ 이름 소스(history.db) 읽기 실패(비치명): {e}")
    sectors = {}
    try:
        with open(SECTOR_CACHE, encoding="utf-8") as f:
            sectors = {str(k).zfill(6): str(v) for k, v in json.load(f).items()}
    except Exception:
        pass
    out = []
    for t, mkt, shares, close in rows:
        code = str(t).zfill(6)
        marcap = int(float(shares) * float(close)) if shares and close else None
        out.append({"code": code, "name": names.get(code, ""), "market": mkt,
                    "shares": shares, "marcap": marcap, "sector": sectors.get(code, "")})
    ok = save("KRX", out, source=f"seed:{last}")
    print(f"   💾 listing_cache 시드 — 기준일 {last}, {len(out)}종목, 이름 {sum(1 for r in out if r['name'])}개"
          + ("" if ok else " (저장 실패)"))
    return len(out) if ok else 0


if __name__ == "__main__":
    import sys
    if "--seed" in sys.argv:
        seed_from_db(force="--force" in sys.argv)
    rows, at = load("KRX")
    print(f"listing_cache: {CACHE_PATH} · {len(rows) if rows else 0}종목 · saved_at {at}")
