# -*- coding: utf-8 -*-
"""diversified_pick_advisor.py — 상위 종목이 한쪽에 몰렸는지 말해 주고, 대안을 나란히 보여 주는 보조 도구.

순위를 바꾸거나 종목을 빼지 않는다. '그대로 TOP K' 는 언제나 입력 순서의 앞 K 개 그대로이고,
'분산 제안 TOP K' 는 그 옆에 놓는 참고안이다. 고르는 것은 사람이다.

    python -X utf8 diversified_pick_advisor.py --sample
    python -X utf8 diversified_pick_advisor.py --input candidates.json --k 5
    python -X utf8 diversified_pick_advisor.py --input candidates.json --k 5 --json
    python -X utf8 diversified_pick_advisor.py --input candidates.json --pick 000001,000005   # 직접 조합

입력 JSON (순서 = 기본 순위):
    {"candidates": [{"ticker": "000001", "name": "A", "score": 0.91, "bucket": "BUY", "sector": "반도체",
                     "themes": ["HBM"], "returns": {"20261103": 0.012, ...}}, ...],
     "held": ["000001", {"ticker": "000099", "name": "X", "sector": "반도체", "returns": {...}}]}
bucket 을 적으면 교체안은 BUY 안에서만 찾고, 안 나올 때만 WAIT 을 '참고' 한 줄로 따로 보여 준다.
returns 는 하루 수익률을 소수로 적는다(1.2% = 0.012). 날짜 없이 배열로 줄 때는 모든 종목의 길이가 같아야 한다.

이 모듈은 DB·네트워크·파일을 스스로 읽거나 쓰지 않는다(명령줄에서 --input 으로 준 파일만 읽는다).
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import asdict, dataclass
from itertools import combinations

import numpy as np

SCHEMA = 1
MAX_DAILY_MOVE = 0.35          # 가격 제한폭 ±30% 를 넘는 하루 수익률 = 자료 단절로 보고 그 날만 뺀다
UNKNOWN_SECTORS = {"", "미분류", "기타", "-", "nan", "none", "null"}
EPS = 1e-9
NOTE = ("최근 수익률이 같이 움직였는지만 본다. 앞으로의 수익이나 손실을 예측하지 않으며, "
        "분산안이 더 번다는 뜻이 아니다. 기본 순위와 점수는 바꾸지 않는다.")


@dataclass(frozen=True)
class Options:
    k: int = 5
    window: int = 60               # 최근 몇 거래일로 상관을 재나
    min_obs: int = 40              # 두 종목이 함께 거래된 날이 이보다 적으면 상관을 '모름'으로 둔다
    warn_corr: float = 0.60
    strong_corr: float = 0.75
    max_avg_loss: float = 0.10     # 평균 점수를 최대 몇 % 까지 포기하나
    max_swap_drop: float | None = 0.15   # 한 자리를 바꿀 때 그 자리 점수가 최대 몇 % 까지 낮아져도 되나(None = 안 봄)
    max_swaps: int | None = None   # 몇 자리까지 바꾸나(None = 제한 없음)
    weak_rank_limit: int | None = None   # 상관은 경고선 아래이고 업종·테마만 겹친 것을 풀 때 몇 위까지 내려가나(None = K 의 두 배)
    score_weight: float = 1.0      # 후보를 고를 때 평균 상관 0.01 과 평균 점수 1% 를 같은 값으로 친다

    def __post_init__(self):
        def whole(v):
            return isinstance(v, int) and not isinstance(v, bool)
        if not whole(self.k) or self.k < 1:
            raise ValueError("k 는 1 이상의 정수여야 한다")
        if not whole(self.window) or not whole(self.min_obs) or not 3 <= self.min_obs <= self.window:
            raise ValueError("3 <= min_obs <= window 인 정수여야 한다")
        if not 0 < self.warn_corr <= self.strong_corr <= 1:
            raise ValueError("0 < warn_corr <= strong_corr <= 1 이어야 한다")
        if not 0 <= self.max_avg_loss <= 1 or (self.max_swap_drop is not None and not 0 <= self.max_swap_drop <= 1):
            raise ValueError("점수 손실 상한은 0~1 사이 비율이다(10% = 0.10)")
        if self.max_swaps is not None and (not whole(self.max_swaps) or self.max_swaps < 0):
            raise ValueError("max_swaps 는 0 이상의 정수여야 한다")
        if self.weak_rank_limit is not None and (not whole(self.weak_rank_limit) or self.weak_rank_limit < 1):
            raise ValueError("weak_rank_limit 는 1 이상의 정수여야 한다")
        if not (math.isfinite(self.score_weight) and self.score_weight >= 0):
            raise ValueError("score_weight 는 0 이상이어야 한다")


# ───────────────────────── 입력 정리 ─────────────────────────
def _num(v):
    """유한한 수면 float, 아니면 None."""
    if v is None or isinstance(v, (bool, str)):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return f if math.isfinite(f) else None


def _sector(v):
    s = "" if v is None else str(v).strip()
    return None if s.lower() in UNKNOWN_SECTORS else s


def _day(v, who):
    """하루 수익률. 빈 값(None·NaN)은 그대로 비우되, 글자로 온 수를 조용히 버리지 않는다."""
    if v is None:
        return None
    if isinstance(v, (bool, str)):
        raise ValueError(f"{who}: 수익률이 수가 아니다 ({v!r})")
    return _num(v)


def _returns(raw, who):
    """수익률을 {날짜 또는 자리번호: 값 또는 None} 으로."""
    if raw is None:
        return "none", {}
    if isinstance(raw, dict):
        out = {}
        for d, v in raw.items():
            key = re.sub(r"[-./]", "", str(d).strip())
            if not re.fullmatch(r"\d{8}", key):
                raise ValueError(f"{who}: 날짜를 읽을 수 없다 ({d!r}) — YYYYMMDD 로 적는다")
            if key in out:
                raise ValueError(f"{who}: 같은 날짜가 두 번 있다 ({key})")
            out[key] = _day(v, who)
        return ("dated", out) if out else ("none", {})
    if isinstance(raw, (str, bytes)) or not hasattr(raw, "__iter__"):
        raise ValueError(f"{who}: returns 는 배열이나 {{날짜: 값}} 이어야 한다")
    seq = [_day(v, who) for v in raw]
    return ("list", dict(enumerate(seq))) if seq else ("none", {})


def _item(raw, where, need_score=True):
    if not isinstance(raw, dict):
        raise ValueError(f"{where}: 종목은 객체여야 한다")
    t = raw.get("ticker")
    if not isinstance(t, str) or not t.strip():
        raise ValueError(f"{where}: ticker 는 문자열이어야 한다 (숫자로 주면 앞자리 0 이 사라진다)")
    t = t.strip()
    score = _num(raw.get("score"))
    if need_score and score is None:
        raise ValueError(f"{where} {t}: score 가 수가 아니다")
    themes = raw.get("themes") or []
    if isinstance(themes, str):
        themes = [themes]
    if not isinstance(themes, (list, tuple, set)):
        raise ValueError(f"{where} {t}: themes 는 배열이어야 한다")
    kind, rets = _returns(raw.get("returns"), f"{where} {t}")
    bucket = raw.get("bucket")
    if bucket is not None and not isinstance(bucket, str):
        raise ValueError(f"{where} {t}: bucket 은 BUY·WAIT 같은 글자여야 한다")
    return {"ticker": t, "name": str(raw.get("name") or t).strip(), "score": score,
            "bucket": (bucket or "").strip().upper() or None, "sector": _sector(raw.get("sector")),
            "themes": sorted({x for x in (_sector(v) for v in themes) if x}), "kind": kind, "returns": rets}


class _Book:
    """후보 + 보유 종목, 그리고 둘씩의 상관·겹침 표. 번호 0..n-1 은 후보(입력 순서), 그 뒤는 보유."""

    def __init__(self, candidates, held, opt):
        self.opt, self.warnings = opt, []
        items = [_item(c, f"후보 {i + 1}위") for i, c in enumerate(candidates)]
        seen = set()
        for it in items:
            if it["ticker"] in seen:
                raise ValueError(f"후보에 같은 종목이 두 번 있다: {it['ticker']}")
            seen.add(it["ticker"])
        self.n = len(items)
        where = {it["ticker"]: it for it in items}
        held_items = {}
        if held is not None and not isinstance(held, (list, tuple)):
            raise ValueError("held 는 종목코드나 종목 객체의 배열이어야 한다")
        for i, h in enumerate(held or []):
            h = _item({"ticker": h} if isinstance(h, str) else h, f"보유 {i + 1}번", need_score=False)
            c = where.get(h["ticker"])
            if c:                                       # 후보에도 있으면 빈 칸을 후보 자료로 채운다
                h["name"] = c["name"] if h["name"] == h["ticker"] else h["name"]
                h["sector"], h["themes"] = h["sector"] or c["sector"], h["themes"] or c["themes"]
                h["kind"], h["returns"] = c["kind"], c["returns"]
            old = held_items.get(h["ticker"])           # 두 번 적혔으면 수익률이 있는 쪽을 쓴다
            if old is None or (not old["returns"] and h["returns"]):
                held_items[h["ticker"]] = h
        self.items = items + list(held_items.values())
        self.held = list(range(self.n, len(self.items)))
        self.held_tickers = set(held_items)
        self.bucketed = any(it["bucket"] for it in items)   # 하나라도 적혀 있으면 BUY 로 적힌 종목만 교체 후보다
        k = min(opt.k, self.n)
        self.pool = [j for j in range(k, self.n) if not self.bucketed or items[j]["bucket"] == "BUY"]
        self.weak_limit = opt.weak_rank_limit or 2 * opt.k
        blank = sum(it["bucket"] is None for it in items[k:])
        if self.bucketed and blank:
            self.warnings.append(f"{k + 1}위 아래에서 BUY/WAIT 표시가 없는 후보 {blank}개는 교체안에도 참고에도 쓰지 않았다")
        bare = [f"{i + 1}위 {it['name']}" for i, it in enumerate(items[:k]) if it["bucket"] is None]
        if self.bucketed and bare:
            self.warnings.append(f"상위 {k}개 가운데 BUY/WAIT 표시 없음: {' · '.join(bare)}")
        waits = [f"{i + 1}위 {it['name']}" for i, it in enumerate(items[:k]) if it["bucket"] == "WAIT"]
        if waits:
            self.warnings.append(f"상위 {k}개 가운데 WAIT(반전 미확인 대기): {' · '.join(waits)}")
        groups = [[it["score"] for it in items if it["bucket"] == b] for b in {it["bucket"] for it in items}]
        if any(b > a + EPS for sc in groups for a, b in zip(sc, sc[1:])):   # BUY → WAIT 순서로 적힌 목록은 버킷 안에서만 견준다
            self.warnings.append("입력 순서가 점수 순서와 다르다 — 입력 순서를 기본 순위로 그대로 썼다")
        self._matrix()
        self._pairs, self.unsure, self.far = {}, set(), set()
        # 쓸 만한 수익률이 없는 종목. 이런 종목과의 상관은 누구와도 못 잰다
        self.blind = [int(ok.sum()) < opt.min_obs or float(np.ptp(row[ok])) < 1e-12
                      for row, ok in ((row, np.isfinite(row)) for row in self.R)]
        lost = [self.items[h]["name"] for h in self.held if self.blind[h] and self.items[h]["ticker"] not in where]
        if lost:
            self.warnings.append(f"보유 종목 {'·'.join(lost)}: 쓸 수 있는 수익률이 없어 같이 움직이는지 못 쟀다")

    def _matrix(self):
        kinds = {it["kind"] for it in self.items} - {"none"}
        if len(kinds) > 1:
            raise ValueError("수익률을 날짜로 준 종목과 배열로 준 종목이 섞여 있다 — 한 가지로 맞춘다")
        if kinds == {"list"} and len({len(it["returns"]) for it in self.items if it["kind"] == "list"}) > 1:
            raise ValueError("날짜 없는 수익률은 길이가 모두 같아야 한다 — 다르면 {날짜: 값} 으로 준다")
        days = sorted({d for it in self.items for d in it["returns"]})[-self.opt.window:]
        self.asof = days[-1] if days and kinds == {"dated"} else None
        R = np.full((len(self.items), len(days)), np.nan)
        for i, it in enumerate(self.items):
            for j, d in enumerate(days):
                v = it["returns"].get(d)
                if v is not None:
                    R[i, j] = v
        seen = np.abs(R[np.isfinite(R) & (R != 0)])
        if seen.size and np.median(seen) > MAX_DAILY_MOVE:
            raise ValueError("수익률이 % 단위로 보인다 — 1.2% 는 0.012 로 준다")
        listed = {c["ticker"] for c in self.items[:self.n]}
        for i, it in enumerate(self.items):
            quiet = i >= self.n and it["ticker"] in listed   # 후보 쪽에서 이미 알렸다
            jump = np.abs(R[i]) > MAX_DAILY_MOVE        # NaN 비교는 False
            if jump.any():
                R[i, jump] = np.nan
                if not quiet:
                    self.warnings.append(f"{it['name']}: 하루 ±35% 를 넘는 수익률 {int(jump.sum())}일을 뺐다(가격 단절 의심)")
            ok = np.isfinite(R[i])
            if ok.any() and (R[i, ok] == 0).mean() > 0.5:
                R[i] = np.nan                           # 멈춘 종목은 상관이 0 에 가깝게 나와 '분산된 것처럼' 보인다
                if not quiet:
                    self.warnings.append(f"{it['name']}: 값이 움직이지 않은 날이 절반을 넘어 상관을 재지 않았다")
        self.R = R

    def pair(self, i, j):
        i, j = (i, j) if i < j else (j, i)
        if (i, j) in self._pairs:
            return self._pairs[i, j]
        a, b, o = self.items[i], self.items[j], self.opt
        same = a["ticker"] == b["ticker"]
        corr, n = None, 0                               # 같은 종목끼리는 재지 않는다(1.0 이 평균을 부풀린다)
        if not same and self.R.shape[1]:
            ok = np.isfinite(self.R[i]) & np.isfinite(self.R[j])
            n = int(ok.sum())
            if n >= o.min_obs:
                x, y = self.R[i, ok], self.R[j, ok]
                x, y = x - x.mean(), y - y.mean()
                den = math.sqrt(float(x @ x) * float(y @ y))
                if den > 1e-15:
                    corr = max(-1.0, min(1.0, float(x @ y) / den))
        level = None
        if corr is not None:
            shown = float(f"{corr:.2f}")                # 화면에 보이는 두 자리 값으로 견준다 — '0.60 인데 경고 아님'이 없게
            level = "strong" if shown >= o.strong_corr - EPS else "warn" if shown >= o.warn_corr - EPS else None
        sector = a["sector"] if a["sector"] and a["sector"] == b["sector"] else None
        themes = sorted(set(a["themes"]) & set(b["themes"]))
        r = {"same_ticker": same, "corr": corr, "n_days": n, "level": level, "same_sector": sector, "shared_themes": themes,
             "issue": bool(same or level or sector or themes)}
        self._pairs[i, j] = r
        return r

    # ── 묶음 하나의 겹침과 숫자 ──
    def links(self, sel):
        """고른 종목끼리 + 고른 종목과 보유 종목. 보유끼리는 보지 않는다.
        보유 종목이 고른 묶음 안에도 있으면 '이미 보유' 한 줄만 남긴다(나머지 쌍은 고른 종목끼리에서 이미 센다)."""
        mine = {self.items[i]["ticker"]: i for i in sel}
        return list(combinations(sorted(sel), 2)) + [(i, h) for i in sorted(sel) for h in self.held
                                                     if mine.get(self.items[h]["ticker"], i) == i]

    def counts(self, sel):
        ps = [self.pair(*x) for x in self.links(sel)]
        return {"held_same": sum(p["same_ticker"] for p in ps), "strong_pairs": sum(p["level"] == "strong" for p in ps),
                "warn_pairs": sum(p["level"] == "warn" for p in ps),
                "group_only_pairs": sum(p["issue"] and not p["same_ticker"] and p["level"] is None for p in ps)}

    def risk(self, sel):
        """(보유 중복+강경고, +경고, +업종·테마) 누적 쌍 수. 세 칸 모두 안 늘고 하나라도 줄어야 나아진 것이다."""
        c = self.counts(sel)
        a = c["held_same"] + c["strong_pairs"]
        return a, a + c["warn_pairs"], a + c["warn_pairs"] + c["group_only_pairs"]

    def mean_corr(self, sel, with_held=False):
        links = self.links(sel) if with_held else combinations(sorted(sel), 2)
        v = [p["corr"] for p in (self.pair(*x) for x in links) if p["corr"] is not None]
        return float(np.mean(v)) if v else None

    def metrics(self, sel):
        inner = [self.pair(*x)["corr"] for x in combinations(sorted(sel), 2)]
        outer = [p["corr"] for p in (self.pair(*x) for x in self.links(sel) if x[1] >= self.n) if not p["same_ticker"]]
        known = [c for c in inner if c is not None]
        held_known = [c for c in outer if c is not None]
        secs = [self.items[i]["sector"] for i in sel]
        return {"avg_score": float(np.mean([self.items[i]["score"] for i in sel])) if sel else None,
                "avg_corr": float(np.mean(known)) if known else None, "max_corr": max(known) if known else None,
                "avg_corr_with_held": self.mean_corr(sel, True) if held_known else None,
                "pairs": len(inner), "pairs_unknown": len(inner) - len(known),
                "held_pairs": len(outer), "held_pairs_unknown": len(outer) - len(held_known),
                "sector_count": len({s for s in secs if s}), "sector_unknown": sum(s is None for s in secs), **self.counts(sel)}


# ───────────────────────── 분산 제안 (단순 탐욕법) ─────────────────────────
def _usable(score):
    return score is not None and score > 0              # 0 이하(제외 표시 -999 포함)는 손실을 비율로 잴 수 없다


def _comparable(bk, j, rest):
    """후보 j 를 대안으로 견줘 볼 수 있나. 남는 종목 쪽에 자료가 없는 것은 j 탓이 아니므로 막지 않는다."""
    return (bk.items[j]["ticker"] not in bk.held_tickers and _usable(bk.items[j]["score"]) and not bk.blind[j]
            and all(bk.pair(j, x)["corr"] is not None for x in rest + bk.held if not bk.blind[x]))


def _seen(bk, orig):
    """어느 한 자리에라도 넣어 견줘 볼 수 있는 K 위 밖 후보."""
    return [j for j in bk.pool if any(_comparable(bk, j, [i for i in orig if i != out]) for out in _outs(bk, orig, orig))]


def _no_rise(a, b):
    return a is None or b is None or b <= a + EPS


def _outs(bk, cur, orig):
    """내보낼 수 있는 자리 — 겹친 쌍에서 순위가 낮은 쪽, 또는 보유 종목과 겹친 종목(원래 상위 K 안에서만)."""
    return sorted({i if j >= bk.n else max(i, j) for i, j in bk.links(cur) if bk.pair(i, j)["issue"]} & set(orig))


def _best_swap(bk, cur, orig, capped):
    """지금 묶음에서 겹침을 줄이는 한 자리 교체 중 가장 나은 것. 없으면 None.

    업종을 몰라 판단을 미룬 후보는 bk.unsure 에, 약한 겹침 하나를 풀기엔 순위가 너무 먼 후보는 bk.far 에 적어 둔다.
    capped=False 는 '상한이 없었다면 가장 덜 손해 보는 교체가 무엇인가'를 설명하려고만 쓴다.
    """
    o, it = bk.opt, bk.items
    risk0, mean0, held0 = bk.risk(cur), bk.mean_corr(cur), bk.mean_corr(cur, True)
    score0 = np.mean([it[i]["score"] for i in orig])
    best, best_key = None, None
    for out in _outs(bk, cur, orig):
        rest = [i for i in cur if i != out]
        by_sector = any(bk.pair(i, j)["same_sector"] for i, j in bk.links(cur) if out in (i, j))
        for j in bk.pool:
            if j in cur or not _comparable(bk, j, rest):
                continue
            new = sorted(rest + [j])
            risk = bk.risk(new)
            if risk == risk0 or any(b > a for a, b in zip(risk0, risk)):
                continue
            mean, held = bk.mean_corr(new), bk.mean_corr(new, True)
            if not (_no_rise(mean0, mean) and _no_rise(held0, held)):
                continue
            if by_sector and risk[:2] == risk0[:2] and it[j]["sector"] is None:
                bk.unsure.add(j)                        # 업종을 모르는 종목으로 '업종 겹침이 풀렸다'고 하지 않는다
                continue
            far = j + 1 > bk.weak_limit
            if far and risk[:2] == risk0[:2]:           # 줄어드는 것이 업종·테마 겹침뿐이면 멀리 내려가지 않는다
                bk.far.add(j)
                continue
            drop = (it[out]["score"] - it[j]["score"]) / it[out]["score"]
            loss = (score0 - np.mean([it[i]["score"] for i in new])) / score0
            if capped and (loss > o.max_avg_loss + EPS or (o.max_swap_drop is not None and drop > o.max_swap_drop + EPS)):
                continue
            # 강한 겹침을 똑같이 풀면 가까운 쪽 먼저 — 약한 겹침을 하나 더 풀려고 멀리 가지 않는다
            key = ((risk[:2], far, risk[2], round((held or 0.0) + o.score_weight * max(loss, 0.0), 12), j, -out) if capped
                   else (round(drop, 12), risk, j, -out))
            if best_key is None or key < best_key:
                best_key, best = key, {"out": out, "in": j, "drop": float(drop), "avg_loss": float(loss), "sel": new}
    return best


def _propose(bk, orig):
    cur, swaps = list(orig), []
    while bk.opt.max_swaps is None or len(swaps) < bk.opt.max_swaps:
        s = _best_swap(bk, cur, orig, True)
        if s is None:
            break
        swaps.append(s)
        cur = s["sel"]
    return cur, swaps


def _reference(bk, orig, limit=2):
    """교체안이 안 나온 날 따로 보여 줄 WAIT 종목. 상위 K·보유 종목 어느 것과도 안 겹치고, 상위 K 끼리보다 덜 닮은 것을 순위대로."""
    base, weak, out = bk.mean_corr(orig), bk.risk(orig)[:2] == (0, 0), []
    for j in range(len(orig), bk.n):
        if len(out) == limit or (weak and j + 1 > bk.weak_limit):
            break
        if bk.items[j]["bucket"] != "WAIT" or bk.items[j]["sector"] is None or not _comparable(bk, j, orig):
            continue
        pairs = [bk.pair(i, j) for i in orig + bk.held]
        corr = [p["corr"] for p in pairs[:len(orig)] if p["corr"] is not None]
        if 2 * len(corr) < len(orig) or any(bk.pair(x["i"], j)["issue"] or bk.pair(x["i"], j)["corr"] is None for x in out):
            continue                                    # 상위 K 의 절반도 못 견줬거나, 먼저 고른 참고 종목과 겹친다
        if any(p["issue"] for p in pairs) or not _no_rise(base, float(np.mean(corr))):
            continue
        out.append({"i": j, "corr": float(np.mean(corr)), "max": max(corr), "n": len(corr)})
    return out


WAIT_LABEL = "참고 · WAIT(반전 미확인 대기)"


def _say_reference(bk, orig, refs):
    who = " / ".join(f"[대기] {r['i'] + 1}위 {bk.items[r['i']]['name']}({bk.items[r['i']]['sector']}, 상위 {len(orig)}개{'' if r['n'] == len(orig) else ' 중 잰 ' + str(r['n']) + '개'}와 평균 상관 {_c(r['corr'])})"
                     for r in refs)
    return f"{WAIT_LABEL}: {who} — 교체안이 아니라 지켜볼 종목입니다."


# ───────────────────────── 말로 풀기 ─────────────────────────
def _ro(text):
    """숫자 뒤 '로/으로'. 0·3·6 으로 끝나면 '으로'."""
    return text + ("으로" if text[-1] in "036" else "로")


def _c(v):
    s = f"{v:.2f}"
    return "0.00" if s == "-0.00" else s


def _s(v, scale):
    s = f"{v:.2f}" if scale < 10 else f"{v:.1f}"
    return s.lstrip("-") if float(s) == 0 else s


def _gap(v, scale):
    """차이. 두 자리에서 0 으로 보이면 자리를 더 적는다."""
    d = 2 if scale < 10 else 1
    while d < 5 and float(f"{v:.{d}f}") == 0:
        d += 1
    return f"{v:.{d}f}"


def _names(bk, idx, limit=3):
    names = "·".join(bk.items[i]["name"] for i in idx[:limit])
    return names + (f" 외 {len(idx) - limit}" if len(idx) > limit else "")


def _who(bk, idx):
    idx = sorted(idx)
    return f"{'·'.join(str(i + 1) for i in idx)}위({_names(bk, idx)})"


def _issues(bk, sel):
    """겹친 쌍을 심한 것부터."""
    out = [(i, j, bk.pair(i, j)) for i, j in bk.links(sel) if bk.pair(i, j)["issue"]]
    grade = {"strong": 1, "warn": 2, None: 3}
    return sorted(out, key=lambda x: (0 if x[2]["same_ticker"] else grade[x[2]["level"]],
                                      -(x[2]["corr"] if x[2]["corr"] is not None else -2), x[0], x[1]))


def _say_pair(bk, i, j, p):
    if p["same_ticker"]:
        return f"{i + 1}위({bk.items[i]['name']})는 이미 보유 중인 종목입니다."
    who = (f"{i + 1}위({bk.items[i]['name']})는 보유 종목({bk.items[j]['name']})과" if j >= bk.n
           else f"상위 {i + 1}·{j + 1}위({bk.items[i]['name']}·{bk.items[j]['name']})는")
    group = (f"같은 업종({p['same_sector']})" if p["same_sector"]
             else f"같은 테마({p['shared_themes'][0]})" if p["shared_themes"] else None)
    if p["level"]:
        tail = f"최근 상관 {_ro(_c(p['corr']))} " + ("강하게 같이 흔들립니다." if p["level"] == "strong" else "같이 흔들립니다.")
        return f"{who} {group}에 {tail}" if group else f"{who} 업종은 달라도 {tail}" if _known_sectors(bk, i, j) else f"{who} {tail}"
    if p["corr"] is None:
        return f"{who} {group}입니다(상관은 자료가 모자라 못 쟀습니다)."
    return f"{who} {group}입니다(최근 상관 {_c(p['corr'])} — 경고선 {_c(bk.opt.warn_corr)} 아래)."


def _known_sectors(bk, i, j):
    return bool(bk.items[i]["sector"] and bk.items[j]["sector"])


def _say_change(label, a, b):
    """'평균 상관이 0.72 → 0.29로 줄고' — 겉보기 숫자가 같으면 '그대로'라고 한다."""
    if a is None or b is None:
        return None
    if _c(a) == _c(b):
        return f"{label}은 {_ro(_c(b))} 그대로이고"
    verb = "늘고" if b > a else "확 줄고" if a - b >= 0.2 else "줄고"
    return f"{label}이 {_c(a)} → {_ro(_c(b))} {verb}"


def _say_score(bk, a, b):
    """평균 점수 차이 한 토막."""
    scale = max(abs(a), abs(b))
    diff, pct = a - b, (a - b) / a * 100
    if abs(pct) < 0.05:
        return "평균 점수는 그대로예요."
    amount = f"{_gap(abs(diff), scale)}({abs(pct):.1f}%)"
    if diff < 0:
        return f"평균 점수는 오히려 {amount} 높아요."
    return f"평균 점수 차이는 {amount}{'뿐이에요' if pct < 2 else '입니다'}."


QUESTION = "{} 중 어느 쪽으로 보실래요?"


def _unknown(m):
    """못 잰 것을 한 토막으로. 없으면 빈 글자."""
    v = [f"상관 {m['pairs_unknown']}쌍" if m["pairs_unknown"] else "", f"보유 종목과의 상관 {m['held_pairs_unknown']}쌍" if m["held_pairs_unknown"] else "",
         f"업종 {m['sector_unknown']}개" if m["sector_unknown"] else ""]
    v = [x for x in v if x]
    return f" (자료가 모자라 모르는 것: {' · '.join(v)})" if v else ""


def _left_over(bk, i, j, p):
    """바꾼 뒤에도 남는 가장 심한 겹침."""
    if p["same_ticker"]:
        return f"이미 보유 중인 {i + 1}위({bk.items[i]['name']})가 남습니다."
    why = [f"같은 업종 {p['same_sector']}" if p["same_sector"] else f"같은 테마 {p['shared_themes'][0]}" if p["shared_themes"] else "",
           f"상관 {_c(p['corr'])}" if p["corr"] is not None else ""]
    return f"{bk.items[i]['name']}·{bk.items[j]['name']}{' 보유분' if j >= bk.n else ''} 쌍({', '.join(x for x in why if x)})이 남습니다."


def _message(bk, orig, new, swaps, status, relaxed, m0, m1):
    issues, unknown = _issues(bk, orig), _unknown(m0)
    cand = "BUY 후보" if bk.bucketed else "후보"
    keep = ["원래대로", "직접 조합"]
    if status == "empty":
        return ["오늘은 살펴볼 후보가 없습니다."], []
    if status == "unmeasured":
        what = f"상위 {len(orig)}개가 서로" if len(orig) > 1 else f"1위({bk.items[0]['name']})가 보유 종목과"
        return [f"{what} 겹치는지 판단할 자료가 모자랍니다.{unknown}", "겹치지 않는다는 뜻은 아니며, 분산안도 내지 못했습니다."], keep
    if status == "clean":
        if len(orig) == 1 and m0["avg_corr_with_held"] is not None:
            first = f"1위({bk.items[0]['name']})는 보유 종목과 크게 겹치지 않습니다(평균 상관 {_c(m0['avg_corr_with_held'])}).{unknown}"
        elif len(orig) == 1:
            first = f"1위({bk.items[0]['name']}) 하나만 봐서 서로 견줄 종목이 없습니다.{unknown}"
        else:
            first = (f"상위 {len(orig)}개는 {'잴 수 있는 범위에서는 ' if unknown else ''}크게 겹치지 않습니다"
                     f"(평균 상관 {_c(m0['avg_corr'])}, 가장 높은 쌍 {_c(m0['max_corr'])}).{unknown}")
        return [first, "굳이 바꿀 이유가 보이지 않아 분산안은 따로 내지 않았습니다."], keep

    first = _say_pair(bk, *issues[0])                   # 언제나 가장 심한 쌍부터
    said = 1
    if status == "proposal" and not {s["out"] for s in swaps} & set(issues[0][:2]):
        mine = next(x for x in issues if swaps[0]["out"] in x[:2])
        first, said = f"{first} {_say_pair(bk, *mine)}", 2
    first += (f" 겹치는 쌍이 {len(issues) - said}개 더 있습니다." if len(issues) > said else "") + unknown
    if status == "proposal":
        outs, ins = [s["out"] for s in swaps], [s["in"] for s in swaps]
        parts = [_say_change("평균 상관", m0["avg_corr"], m1["avg_corr"])]
        if any(j >= bk.n and i in outs for i, j, _ in issues):
            parts.append(_say_change("보유 종목까지 넣은 평균 상관", m0["avg_corr_with_held"], m1["avg_corr_with_held"]))
        a, b, ua, ub = m0["sector_count"], m1["sector_count"], m0["sector_unknown"], m1["sector_unknown"]
        if a == b and ua != ub:
            parts.append(f"업종은 {a}개 그대로이고(모르는 종목 {ua} → {ub}개)")
        elif a != b:
            parts.append(f"업종은 {a} → {b}개" + (f"(모름 {ua} → {ub}개)" if ua or ub else "") + ("로 줄고" if b < a else "가 되고"))
        what = ("BUY 안에서 " if bk.bucketed else "") + (f"{_who(bk, outs)} 대신 {_who(bk, ins)}로 바꾸면 " if len(swaps) <= 3 else
                f"{len(swaps)}자리를 바꾸면({outs[0] + 1}위 {bk.items[outs[0]]['name']} → {ins[0] + 1}위 {bk.items[ins[0]]['name']} 등) ")
        second = what + "".join(f"{x}, " for x in parts if x) + _say_score(bk, m0["avg_score"], m1["avg_score"])
        left = _issues(bk, new)
        if left:
            second += (f" 겹치는 쌍은 {len(issues)} → {len(left)}개로 줄지만" if len(left) < len(issues) else f" 겹치는 쌍 수는 {len(left)}개 그대로이고")
            second += f", 가장 심한 것으로 {_left_over(bk, *left[0])}"
        return [first, second], ["원래대로", "분산안", "직접 조합"]

    if status == "keep_score_gap":
        o = bk.opt
        seen = f"업종을 몰라 미룬 후보 {len(bk.unsure)}개를 빼면, " if bk.unsure else ""
        out, j = bk.items[relaxed["out"]], bk.items[relaxed["in"]]
        scale = max(abs(out["score"]), abs(j["score"]))
        over = (f"그 자리 점수가 {_s(out['score'], scale)} → {_ro(_s(j['score'], scale))} {relaxed['drop'] * 100:.1f}% 낮아집니다"
                f"(상한 {o.max_swap_drop * 100:g}%)" if o.max_swap_drop is not None and relaxed["drop"] > o.max_swap_drop + EPS
                else f"평균 점수가 {relaxed['avg_loss'] * 100:.1f}% 낮아집니다(상한 {o.max_avg_loss * 100:g}%)")
        second = f"{seen}{'BUY 안에서 ' if bk.bucketed else ''}겹친 쌍에서 순위가 낮은 쪽을 바꾸려면 {_who(bk, [relaxed['out']])} 대신 {_who(bk, [relaxed['in']])}까지 내려가야 하고, {over}. 여기선 그냥 상위권 그대로가 낫습니다."
    elif status == "keep_no_pool":
        second = f"다만 후보가 {bk.n}개뿐이라 바꿔 넣을 종목이 없습니다."
    elif status == "keep_no_buy":
        second = f"{len(orig) + 1}위부터는 매수(BUY) 후보가 없어 교체안은 내지 않았습니다."
    elif status == "keep_too_far":
        why = ("업종·테마만 겹쳤고 상관은 못 잰 쌍이 있지만" if any(p["corr"] is None for _, _, p in issues)
               else "상관은 경고선 아래이고 업종·테마만 겹친 약한 겹침이라")
        second = f"{why}, 이것을 풀자고 {bk.weak_limit}위보다 아래로 내려가지는 않았습니다. 여기선 그냥 상위권 그대로가 낫습니다."
    elif status == "keep_score_unusable":
        second = "상위권에 점수가 0 이하이거나 제외 표시인 종목이 있어 손실을 비율로 잴 수 없습니다. 분산안은 내지 않았습니다."
    elif status == "keep_swaps_off":
        second = "바꿀 수 있는 자리 수를 0 으로 두어 분산안은 내지 않았습니다."
    elif status == "keep_unmeasurable":
        second = (f"남은 {cand}는 모두 이미 보유 중이거나, 점수가 0 이하(제외 표시)이거나, 함께 거래된 날이 모자라 견줘 볼 수 없었습니다. "
                  "그래서 분산안을 내지 못했습니다.")
    else:
        pool, seen = len(bk.pool), len(_seen(bk, orig))
        second = (f"겹친 쌍에서 순위가 낮은 쪽을 바꿔 봤지만, 견줄 수 있는 {cand} {seen}개{f'(못 견준 {cand} {pool - seen}개)' if seen < pool else ''} 가운데 "
                  f"{'보유 종목까지 넣은 ' if bk.held else ''}평균 상관을 늘리지 않으면서 겹침을 줄이는 종목을 찾지 못했습니다. ")
        second += (f"그중 {len(bk.unsure)}개는 업종을 몰라 판단을 미뤘습니다." if bk.unsure else "여기선 그냥 상위권 그대로가 낫습니다.")
    if bk.far and status in ("keep_score_gap", "keep_no_better"):
        second += f" (업종·테마만 겹친 쌍을 풀자고 {bk.weak_limit}위보다 아래로 내려가지는 않았습니다.)"
    return [first, second], keep


# ───────────────────────── 결과 묶기 ─────────────────────────
def _r(v, d=4):
    return None if v is None else round(float(v), d) + 0.0


def _picks(bk, sel):
    return [{"rank": i + 1, "ticker": bk.items[i]["ticker"], "name": bk.items[i]["name"], "score": bk.items[i]["score"],
             "bucket": bk.items[i]["bucket"], "sector": bk.items[i]["sector"]} for i in sorted(sel)]


def _pair_json(bk, i, j, p):
    ci = None
    if p["corr"] is not None and p["n_days"] > 3 and abs(p["corr"]) < 1:
        z, h = math.atanh(p["corr"]), 1.96 / math.sqrt(p["n_days"] - 3)
        ci = [_r(math.tanh(z - h), 2), _r(math.tanh(z + h), 2)]
    other = bk.items[j]
    return {"a": {"rank": i + 1, "ticker": bk.items[i]["ticker"], "name": bk.items[i]["name"]},
            "b": {"rank": j + 1 if j < bk.n else None, "held": j >= bk.n, "ticker": other["ticker"], "name": other["name"]},
            "corr": _r(p["corr"]), "corr_ci95": ci, "n_days": p["n_days"], "level": "held" if p["same_ticker"] else p["level"],
            "same_sector": p["same_sector"], "shared_themes": p["shared_themes"]}


def _option(bk, label, sel, orig):
    return {"label": label, "same_as_original": sorted(sel) == sorted(orig), "picks": _picks(bk, sel),
            "metrics": {k: _r(v) if isinstance(v, float) else v for k, v in bk.metrics(sel).items()},
            "overlaps": [_pair_json(bk, *x) for x in _issues(bk, sel)]}


def _change(a, b):
    def d(key):
        x, y = a[key], b[key]
        return {"before": _r(x), "after": _r(y), "diff": None if x is None or y is None else _r(y - x)}
    score = d("avg_score")
    score["given_up"] = None if score["diff"] is None else _r(a["avg_score"] - b["avg_score"])
    score["given_up_pct"] = (_r((a["avg_score"] - b["avg_score"]) / a["avg_score"] * 100, 2)
                             if a["avg_score"] is not None and a["avg_score"] > 0 and b["avg_score"] is not None else None)
    return {"avg_corr": d("avg_corr"), "max_corr": d("max_corr"), "avg_corr_with_held": d("avg_corr_with_held"),
            "sector_count": {"before": a["sector_count"], "after": b["sector_count"], "diff": b["sector_count"] - a["sector_count"],
                             "unknown_before": a["sector_unknown"], "unknown_after": b["sector_unknown"]},
            "avg_score": score}


# 겹침이 있는데 교체안이 안 나온 날. 이때만 WAIT 참고 한 줄을 붙인다
REFERENCE_ON = {"keep_no_buy", "keep_too_far", "keep_score_gap", "keep_no_better", "keep_unmeasurable", "keep_score_unusable"}


def advise(candidates, held=None, pick=None, options=None, **kw):
    """후보 목록(입력 순서 = 기본 순위)을 받아 '그대로 / 분산안 / (있으면) 직접 조합'을 나란히 돌려준다. 입력은 바꾸지 않는다."""
    if options is not None and kw:
        raise ValueError("options 와 개별 설정을 같이 줄 수 없다")
    opt = options or Options(**kw)
    bk = _Book(list(candidates), held, opt)
    orig = list(range(min(opt.k, bk.n)))
    if 0 < bk.n < opt.k:
        bk.warnings.append(f"후보가 {bk.n}개라 상위 {opt.k}개 대신 {bk.n}개로 봤다")
    new, swaps, relaxed = orig, [], None
    if not orig:
        status = "empty"
    elif not _issues(bk, orig):
        status = "clean" if (bk.mean_corr(orig, len(orig) == 1) is not None or (len(orig) == 1 and not bk.held)) else "unmeasured"
    elif bk.n <= opt.k:
        status = "keep_no_pool"
    elif not all(_usable(bk.items[i]["score"]) for i in orig):
        status = "keep_score_unusable"
    elif not bk.pool:
        status = "keep_no_buy"
    elif opt.max_swaps == 0:
        status = "keep_swaps_off"
    else:
        new, swaps = _propose(bk, orig)
        if swaps:
            status = "proposal"
        else:
            relaxed = _best_swap(bk, orig, orig, False)
            status = ("keep_too_far" if bk.far and bk.risk(orig)[:2] == (0, 0) else "keep_score_gap" if relaxed else "keep_no_better" if _seen(bk, orig)
                      else "keep_unmeasurable")
    m0, m1 = bk.metrics(orig), bk.metrics(new)
    lines, choices = _message(bk, orig, new, swaps, status, relaxed, m0, m1)
    refs = _reference(bk, orig) if status in REFERENCE_ON else []
    question = QUESTION.format(" / ".join(choices)) if choices else None
    custom = None
    if pick is not None:
        custom = _custom(bk, pick, orig, m0)
    return {
        "schema": SCHEMA, "status": status, "asof": bk.asof, "n_candidates": bk.n, "k": len(orig), "settings": asdict(opt),
        "message": lines + ([question] if question else []) + ([_say_reference(bk, orig, refs)] if refs else []), "choices": choices,
        "reference_wait": [{**_picks(bk, [r["i"]])[0], "avg_corr_to_top": _r(r["corr"]), "max_corr_to_top": _r(r["max"]), "n_measured": r["n"]} for r in refs],
        "options": {"original": _option(bk, "원래대로", orig, orig), "diversified": _option(bk, "분산안", new, orig), "custom": custom},
        "change": _change(m0, m1),
        "swaps": [{"out_rank": s["out"] + 1, "out": bk.items[s["out"]]["ticker"], "in_rank": s["in"] + 1, "in": bk.items[s["in"]]["ticker"],
                   "score_drop_pct": _r(s["drop"] * 100, 2)} for s in swaps],
        "warnings": bk.warnings, "contains_held": bool(bk.held), "note": NOTE,
    }


def _custom(bk, pick, orig, m0):
    where = {bk.items[i]["ticker"]: i for i in range(bk.n)}
    pick = [str(t).strip() for t in pick]
    missing = [t for t in pick if t not in where]
    if missing or len(set(pick)) != len(pick) or not pick:
        raise ValueError("직접 조합: " + (f"후보에 없는 종목 {missing}" if missing else "종목이 비었거나 겹친다"))
    sel = [where[t] for t in pick]
    m = bk.metrics(sel)
    out = _option(bk, "직접 조합", sel, orig)
    out["change"] = _change(m0, m)
    parts = [f"직접 고르신 {len(sel)}개({_names(bk, sorted(sel), 5)})는"]
    parts.append("평균 상관은 잴 수 없고," if m["avg_corr"] is None else f"평균 상관 {_c(m['avg_corr'])}"
                 + (f"(원래 {_c(m0['avg_corr'])})," if m0["avg_corr"] is not None else "(원래는 잴 수 없음),"))
    scale = max(abs(m["avg_score"]), abs(m0["avg_score"]))
    parts.append(f"업종 {m['sector_count']}개(원래 {m0['sector_count']}개), 평균 점수 {_s(m['avg_score'], scale)}(원래 {_s(m0['avg_score'], scale)})입니다.")
    left = _issues(bk, sel)
    out["message"] = [" ".join(parts), _say_pair(bk, *left[0]) + (f" 겹치는 쌍이 {len(left) - 1}개 더 있습니다." if len(left) > 1 else "")
                      if left else "눈에 띄게 겹치는 쌍은 없습니다." if len(sel) == 1 or m["avg_corr"] is not None
                      else "겹치는지 판단할 자료가 모자랍니다."]
    out["message"][1] += _unknown(m)
    waits = [i for i in sorted(sel) if bk.items[i]["bucket"] == "WAIT"]
    if waits:
        out["message"].append(f"이 가운데 WAIT(반전 미확인 대기) 종목: {_who(bk, waits)}")
    return out


def render(result):
    """사람이 읽는 글. 브리핑 2~3줄 + 두 안의 종목 + 세 숫자."""
    out = list(result["message"])
    o, d, c = (result["options"][k] for k in ("original", "diversified", "custom"))
    if o["picks"]:
        def names(x):
            return " · ".join(f"{p['rank']}위 {p['name']}{'[대기]' if p['bucket'] == 'WAIT' else ''}" for p in x["picks"])
        out += ["", f"[원래대로] {names(o)}"]
        if not d["same_as_original"]:
            out.append(f"[분산안]   {names(d)}")
            ch, both = result["change"], ((o["metrics"]["avg_score"]), (d["metrics"]["avg_score"]))
            scale = max(map(abs, both))
            cr = ch["avg_corr"]
            out.append("[달라지는 것] 평균 상관 " + ("잴 수 없음" if cr["diff"] is None else f"{_c(cr['before'])} → {_c(cr['after'])}")
                       + f" | 업종 {ch['sector_count']['before']} → {ch['sector_count']['after']}개"
                       + f" | 평균 점수 {_s(both[0], scale)} → {_s(both[1], scale)}")
    if c:
        out += ["", *c["message"]]
    out += [f"※ {w}" for w in result["warnings"]]
    return "\n".join(out)


# ───────────────────────── 꾸민 예시 · 명령줄 ─────────────────────────
def sample_candidates(seed=7, days=60):
    """꾸민 자료(실제 종목 아님). A·B 는 같은 공통 움직임을 크게 나눠 갖는다."""
    rng = np.random.default_rng(seed)
    market, chips = rng.normal(0, .008, days), rng.normal(0, .02, days)
    spec = [("000001", "A", .91, "반도체·전자부품", .9, 1.0), ("000002", "B", .90, "반도체·전자부품", .9, 1.0),
            ("000003", "C", .895, "반도체·전자부품", .9, .9), ("000004", "D", .89, "반도체·전자부품", .9, .8),
            ("000005", "E", .88, "식료품", .5, 0.0), ("000006", "F", .84, "보험", .8, 0.0), ("000007", "G", .60, "통신", .4, 0.0)]
    return [{"ticker": t, "name": n, "score": s, "sector": sec,
             "returns": [round(float(x), 6) for x in b * market + c * chips + rng.normal(0, .009, days)]} for t, n, s, sec, b, c in spec]


def main(argv=None):
    p = argparse.ArgumentParser(description="상위 종목의 겹침을 말해 주고 대안을 나란히 보여 준다(순위는 안 바꾼다)")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--input", help="후보 JSON 파일 (- 는 표준 입력)")
    src.add_argument("--sample", action="store_true", help="꾸민 자료로 시연")
    p.add_argument("--k", type=int)
    p.add_argument("--held", help="보유 종목코드, 쉼표로")
    p.add_argument("--pick", help="직접 조합할 종목코드, 쉼표로")
    p.add_argument("--max-avg-loss", type=float, default=Options.max_avg_loss, help="평균 점수 손실 상한 비율 (기본 0.10)")
    p.add_argument("--max-swap-drop", type=float, default=Options.max_swap_drop, help="한 자리 점수 손실 상한 비율 (기본 0.15 · 음수 = 안 봄)")
    p.add_argument("--max-swaps", type=int)
    p.add_argument("--json", action="store_true", help="JSON 으로 출력")
    a = p.parse_args(argv)
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    try:
        if a.sample:
            data = {"candidates": sample_candidates()}
        elif a.input == "-":
            data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        else:
            with open(a.input, encoding="utf-8-sig") as f:
                data = json.load(f)
        if isinstance(data, list):
            data = {"candidates": data}
        if not isinstance(data, dict) or not isinstance(data.get("candidates"), list):
            raise ValueError("입력에 candidates 목록이 없다")

        def split(x):
            return [t.strip() for t in x.split(",") if t.strip()]
        held = data.get("held") or []
        if not isinstance(held, list):
            raise ValueError("held 는 배열이어야 한다")
        held = held + (split(a.held) if a.held else [])
        k = a.k if a.k is not None else (2 if a.sample else Options.k)
        res = advise(data["candidates"], held=held, pick=split(a.pick) if a.pick else None, k=k, max_avg_loss=a.max_avg_loss,
                     max_swap_drop=None if a.max_swap_drop < 0 else a.max_swap_drop, max_swaps=a.max_swaps)
    except (ValueError, OSError) as e:
        print(f"분산 선택기: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, ensure_ascii=False, indent=1, allow_nan=False) if a.json else render(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
