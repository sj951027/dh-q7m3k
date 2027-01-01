# -*- coding: utf-8 -*-
"""정규화 결과를 schema.sql 의 표에 넣는다. 연결은 부르는 쪽이 준다(이 폴더에서는 시험용 :memory: 만 쓴다)."""
import json
from pathlib import Path

SCHEMA = Path(__file__).resolve().parent.parent / "schema.sql"


def create(con):
    con.executescript(SCHEMA.read_text(encoding="utf-8"))


def _insert(con, table, row, conflict=""):
    cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
    vals = []
    for c in cols:
        v = row.get(c)
        vals.append(json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list, tuple)) else int(v) if isinstance(v, bool) else v)
    return con.execute(f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))}) {conflict}", vals).rowcount


def save(con, listing, result):
    """listing: list.json 한 줄 · result: pipeline.parse_filing 결과. 한 공시를 통째로 넣거나 하나도 안 넣는다.
    돌려주는 것: 새로 넣었거나 고쳤으면 True. 이미 해석된 공시는 건드리지 않고, 실패로 남은 공시만 다시 받은 결과로 바꾼다."""
    t, ver = result["title"], result["parser_ver"]
    with con:
        n = _insert(con, "filing", dict(
            rcept_no=result["rcept_no"], parser_ver=ver, rcept_dt=listing.get("rcept_dt"),
            available_date=result["available_date"], corp_code=listing.get("corp_code"),
            stock_code=listing.get("stock_code") or None, corp_cls=listing.get("corp_cls"), report_nm=t.raw, kind=t.kind,
            correction=t.correction, subsidiary=t.subsidiary, status=result["status"], error=result["error"],
            doc_sha256=result.get("doc_sha256"), fetched_at=result.get("fetched_at")),
            "ON CONFLICT(rcept_no,parser_ver) DO UPDATE SET status=excluded.status, error=excluded.error, "
            "doc_sha256=excluded.doc_sha256, fetched_at=excluded.fetched_at WHERE filing.status='FAILED'")
        if not n:
            return False
        if result["insider"]:
            _insert(con, "insider_report", result["insider"])
        for x in result["insider_tx"]:
            _insert(con, "insider_tx", x)
        for x in result["dilution"]:
            _insert(con, "dilution_event", x)
    return True


def _update(con, table, sets, keys, row):
    q = f"UPDATE {table} SET {','.join(f'{c}=?' for c in sets)} WHERE {' AND '.join(f'{c}=?' for c in keys)}"
    if con.execute(q, [row.get(c) for c in sets] + [row[c] for c in keys]).rowcount != 1:
        raise LookupError(f"{table}: 이을 행이 없음 {[row[c] for c in keys]}")


def save_links(con, linked=(), txs=()):
    """chain.link · chain.mark_cross_form 결과를 적는다. 짝은 나중에 들어온 공시로 바뀔 수 있어 저장 뒤에 따로, 다시 계산할 때마다 덮어쓴다."""
    with con:
        for f in linked:
            if f.get("chain_status") == "UNPARSED":
                continue
            f = dict(f, link_review=int(bool(f.get("needs_review"))), link_warnings=json.dumps(f["warnings"], ensure_ascii=False))
            if "person_key" in f:
                _update(con, "insider_report", ["chain_id", "chain_status", "link_review", "link_warnings"], ["rcept_no", "parser_ver"], f)
            else:
                _update(con, "dilution_event", ["chain_id", "chain_status", "link_review", "link_warnings"], ["rcept_no", "parser_ver", "seq"], f)
        for x in txs:
            _update(con, "insider_tx", ["duplicate_of", "duplicate_known_from", "duplicate_status"], ["tx_id", "parser_ver"], x)
