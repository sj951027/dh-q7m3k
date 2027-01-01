# -*- coding: utf-8 -*-
"""정정·철회를 원본과 잇고(사슬), '그날 알 수 있던' 상태를 돌려준다. 두 서식에 겹친 거래를 표시한다.

원칙
* 정정본은 앞 판에 '더하는' 것이 아니라 '대신'하는 것이다.
* 어느 원본의 정정인지 하나로 정해지지 않으면 잇지 않고 AMBIGUOUS 로 남긴다(같은 날 유상증자를 두 건 내는 회사가 실제로 있다).
* 과거 시점 재현은 그 시점까지 접수된 판만 쓴다.
"""
import datetime as dt
from collections import defaultdict


def available_date(rcept_dt, rcept_no):
    """목록의 접수일. 장 마감 뒤 낸 것은 접수번호 날짜보다 접수일이 뒤일 수 있다 → 늦은 쪽.
    접수 '시각'은 API 에 없다 → 이 날짜의 장중에 알았다고 보지 말고 다음 거래일부터 쓴다."""
    return max(rcept_dt or "", rcept_no[:8])


_KIND_TO_INSTRUMENT = {"PAID_IN": "PAID_IN", "PAID_BONUS_MIX": "PAID_IN", "CB": "CB", "BW": "BW", "EB": "EB"}


def placeholder(result):
    """해석에 실패한 공시(pipeline 결과)를 사슬이 '있다는 것은 아는' 자리로 바꾼다 — 조용히 빠지지 않게."""
    t = result["title"]
    return dict(rcept_no=result["rcept_no"], filing_date=result["available_date"], corp_code=result["corp_code"], kind=t.kind,
                instrument=_KIND_TO_INSTRUMENT.get(t.kind), is_correction=bool(t.correction), action="UNPARSED", needs_review=True)


def _family(f):
    a = f.get("action") or ""
    if a == "UNPARSED":
        return f["kind"] if f["kind"] in ("REPRICE", "CONVERSION") else "ISSUE"
    return "REPRICE" if a.startswith("REPRICE") else "CONVERSION" if a == "CONVERSION_EXERCISE" else "ISSUE"


def _key(f):
    """같은 사슬이 될 수 있는 묶음 — 첫 제출일은 따로 맞춘다."""
    if "person_key" in f:
        return ("INSIDER", f["form"], f["corp_code"], f["person_key"])
    return ("DILUTION", _family(f), f["corp_code"], f["instrument"])


def _dates(f):
    return (f["rcept_no"][:8], f["filing_date"])


def link(filings, failed=()):
    """filings: parse 결과(filing_date = 접수일) · failed: 해석에 실패한 pipeline 결과.
    chain_id·chain_status 를 붙인 사본을 접수 순으로 돌려준다.
      ROOT 원본 · LINKED 원본이 하나로 정해짐 · LINKED_BY_ALLOTTEE 같은 날 여러 건이라 배정 대상자로 가름
      AMBIGUOUS 후보가 둘 이상(해석 못 한 원본 포함) · ORIGINAL_MISSING 수집분에 원본이 없음 · UNPARSED 해석 실패
    가격 조정·전환청구는 발행 결정과 다른 사슬이고, 한 공시의 여러 회차가 한 사슬이다(정정본은 공시 통째를 대신한다)."""
    items = list(filings) + [placeholder(r) for r in failed]
    unread = [f for f in items if f.get("action") == "UNPARSED" and not f["is_correction"]]
    out, roots = [], defaultdict(list)
    for f in sorted(items, key=lambda x: (max(_dates(x)), x["rcept_no"], x.get("seq") or 0)):
        f = dict(f, available_date=max(_dates(f)), warnings=list(f.get("warnings") or []))
        if f.get("action") == "UNPARSED":
            f.update(chain_id=None, chain_status="UNPARSED")
        elif f.get("action") == "CURRENT_TERMS":
            f.update(chain_id=None, chain_status="SUMMARY")
        elif not (f.get("is_correction") or _is_notice(f) or f.get("action") == "WITHDRAWN"):
            f.update(chain_id=f["rcept_no"], chain_status="ROOT")
            roots[_key(f)].append(f)
        elif _family(f) != "ISSUE":
            _link_event(f, roots[_key(f)])
        else:
            # 철회 공시는 '거두는 대상'의 날짜로 찾는다. 그 공시 자신이 정정됐을 때의 날짜로 찾으면 딴 발행을 거둔다
            first = f.get("withdraws_first_filed") if _is_notice(f) else f.get("orig_first_filed")
            cand = [r for r in roots[_key(f)] if first and first in _dates(r)]
            if f.get("series") is not None:
                cand = [r for r in cand if r.get("series") in (None, f["series"])]
            hidden = [u for u in unread if "person_key" not in f and first in _dates(u)
                      and (u["corp_code"], u["instrument"]) == (f["corp_code"], f["instrument"])]
            same = [r for r in cand if f.get("allottee_key") and r.get("allottee_key") == f["allottee_key"]]
            n = f.get("withdraws_count") or 1
            if n > 1 and len(cand) == n and not hidden:          # '2건 철회'이고 그날 원본이 꼭 2건 — 하나씩 거둔다
                f.update(chain_id=cand[f["seq"] - 1]["chain_id"], chain_status="LINKED")
            elif n > 1 and len(cand) < n:                        # 거둔다는 건수보다 원본이 적다
                f.update(chain_id=cand[0]["chain_id"] if len(cand) == 1 else None, chain_status="LINKED" if len(cand) == 1 else "ORIGINAL_MISSING",
                         needs_review=True)
            elif len(cand) == 1 and not hidden:
                f.update(chain_id=cand[0]["chain_id"], chain_status="LINKED")
                if f.get("allottee_key") and cand[0].get("allottee_key") not in (None, f["allottee_key"]):
                    f["needs_review"] = True             # 대상자가 바뀐 정정일 수도, 모르는 다른 건의 정정일 수도 있다
                    f["warnings"].append("ALLOTTEE_CHANGED")
            elif len(same) == 1:
                f.update(chain_id=same[0]["chain_id"], chain_status="LINKED_BY_ALLOTTEE")
            else:
                f.update(chain_id=None, chain_status="AMBIGUOUS" if cand or hidden else "ORIGINAL_MISSING", needs_review=True)
        out.append(f)
    return out


def _is_notice(f):
    """거래소 철회 공시(발행 결정의 정정본이 아니라 따로 낸 것)."""
    return bool(f.get("withdraws_first_filed")) or "WITHDRAWAL_TARGET_UNKNOWN" in (f.get("warnings") or [])


def _link_event(f, versions):
    """가격 조정·전환청구의 정정본. 거래소 정정 머리의 날짜가 '최초'인지 '직전 판'인지 실물로 확인하지 못했다
    → 원본과 앞선 정정본 모두와 맞춰 보고, 서로 다른 사슬이 걸리면 회차로 가르고, 그래도 둘이면 잇지 않는다."""
    first = f.get("orig_first_filed")
    hit = [r for r in versions if first and first in _dates(r) and r["rcept_no"] != f["rcept_no"]]
    ids = {r["chain_id"] for r in hit}
    if len(ids) > 1:
        ids = {r["chain_id"] for r in hit if r.get("series") == f.get("series")}
    if len(ids) == 1:
        f.update(chain_id=ids.pop(), chain_status="LINKED")
        versions.append(f)
    else:
        f.update(chain_id=None, chain_status="AMBIGUOUS" if hit else "ORIGINAL_MISSING", needs_review=True)


def _effective(linked, day, want):
    last, pending, loose = {}, {}, []                     # 사슬 → 마지막 공시의 기록들(한 공시에 회차가 여럿일 수 있다)

    def put(box, f):
        cur = box.get(f["chain_id"])
        box[f["chain_id"]] = cur + [f] if cur and cur[0]["rcept_no"] == f["rcept_no"] else [f]
    for f in linked:
        if f["available_date"] > day or f["chain_status"] == "SUMMARY" or not want(f):
            continue
        k = f["chain_id"]
        if k is None:
            loose.append(f)
        elif f.get("action") == "NEEDS_REVIEW" or (k in last and last[k][0].get("action") == "WITHDRAWN" and f.get("action") != "WITHDRAWN"):
            put(pending, f)                              # 확정하지 못한 판은 앞의 확정된 판을 지우지 않고, 철회된 발행을 되살리지도 않는다
        else:
            put(last, f)
            pending.pop(k, None)
    live = [dict(f, pending_review=k in pending) for k, v in last.items() for f in v if f.get("action") != "WITHDRAWN"]
    return live, loose + [f for v in pending.values() for f in v]


def as_of(linked, day):
    """day(YYYYMMDD)까지 접수된 것만으로 본 발행 결정·지분 보고 상태 → (유효한 판, 사람이 볼 것).
    철회된 사슬은 유효 목록에서 빠진다. 이어지지 않은 정정·해석 못 한 공시는 합계에 넣지 않고 따로 돌려준다."""
    return _effective(linked, day, lambda f: _family(f) == "ISSUE")


def events_as_of(linked, day):
    """가격 조정·전환청구의 유효한 판(정정본이 있으면 정정본만) → (유효한 것, 사람이 볼 것)."""
    return _effective(linked, day, lambda f: _family(f) != "ISSUE")


def _gap(a, b):
    return (dt.datetime.strptime(a, "%Y%m%d") - dt.datetime.strptime(b, "%Y%m%d")).days


def mark_cross_form(txs, trading_days=None, day=None, live=None):
    """같은 거래가 소유상황보고서(D002)와 대량보유보고서(D001)에 겹쳐 나온 것 → D001 쪽에 duplicate_of.
    * 장내매매의 변동일은 D002 가 결제일(체결 + 2거래일), D001 이 체결일이다. trading_days(정렬된 YYYYMMDD 목록)로
      맞추고, 달력에 없으면 맞추지 않고 DATE_BASIS_UNRESOLVED 를 단다.
    * live: 유효한 공시 번호들(as_of 결과). 주면 그 D002 만 짝으로 쓴다 — 정정 전 원본과 짝짓지 않게.
    * day: 그날까지 접수된 D002 만 짝으로 쓴다. duplicate_known_from = 그 D002 를 알게 된 날.
    * 줄 단위로 안 맞으면 하루 합계로 맞춰 본다(한쪽만 체결을 나눠 적는 경우). 그래도 안 맞거나, 앞뒤 7일 안에
      같은 수량이 있으면 CROSS_FORM_UNRESOLVED.
    duplicate_status: NONE · MATCHED · DAILY_SUM · UNRESOLVED · NO_CALENDAR"""
    days = sorted(trading_days or [])
    pos = {d: i for i, d in enumerate(days)}
    base = defaultdict(list)
    for t in txs:
        if t["form"] == "D002" and (day is None or t["available_date"] <= day) and (live is None or t["rcept_no"] in live):
            base[(t["corp_code"], t["person_key"], t["econ_class"], t["event_date"])].append(t)
    near = defaultdict(list)
    for k, v in base.items():
        for p in v:
            near[k[:3] + (p["qty_delta"],)].append(k[3] or "")
    out, groups = [], defaultdict(list)

    def unsure(t, status, flag):
        """짝이 있는지 모르는 것과 '짝이 없다'를 가른다 — 모르면 합계에 넣기 전에 사람이 본다."""
        t.update(duplicate_status=status, needs_review=True)
        t["flags"].append(flag)
    for t in txs:
        t = dict(t, flags=list(t["flags"]), duplicate_of=None, duplicate_known_from=None, duplicate_status="NONE")
        out.append(t)
        if t["form"] != "D001" or t["person_key"] is None:
            continue
        d = t["event_date"]
        if t["event_date_basis"] == "TRADE":
            i = pos.get(d)
            d = days[i + 2] if i is not None and i + 2 < len(days) else None
            if d is None:
                unsure(t, "NO_CALENDAR", "DATE_BASIS_UNRESOLVED")
                continue
        groups[(t["rcept_no"], t["corp_code"], t["person_key"], t["econ_class"], d)].append(t)

    def mark(t, twin, status="MATCHED"):
        t.update(duplicate_of=twin["tx_id"], duplicate_known_from=twin["available_date"], duplicate_status=status)
    for k, mine in groups.items():                       # D001 공시마다 짝 후보를 새로 편다(원본과 정정본이 서로 뺏지 않게)
        pool, rest = list(base.get(k[1:], [])), []
        for t in mine:
            twin = next((p for p in pool if p["qty_delta"] == t["qty_delta"]), None)
            if twin:
                pool.remove(twin)
                mark(t, twin)
            else:
                rest.append(t)
        if rest and pool:
            if None not in [x["qty_delta"] for x in rest + pool] and sum(x["qty_delta"] for x in rest) == sum(x["qty_delta"] for x in pool):
                last = max(pool, key=lambda p: p["available_date"])
                for t in rest:
                    mark(t, last, "DAILY_SUM")
                    t["flags"].append("DUPLICATE_BY_DAILY_SUM")
            else:
                for t in rest:
                    unsure(t, "UNRESOLVED", "CROSS_FORM_UNRESOLVED")
        elif rest:
            for t in rest:                               # 결제일 대신 체결일을 적는 등 며칠 어긋난 같은 거래일 수 있다
                if t["event_date"] and any(x and abs(_gap(x, t["event_date"])) <= 7 for x in near[k[1:4] + (t["qty_delta"],)]):
                    unsure(t, "UNRESOLVED", "CROSS_FORM_UNRESOLVED")
    return out
