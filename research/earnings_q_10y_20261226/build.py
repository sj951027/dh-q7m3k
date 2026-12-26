# -*- coding: utf-8 -*-
"""연구용 분기 실적 표 earnings_q_10y 만들기 (2026-12-26 · 사용자 지시 · 연구 전용 · 수익 계산 없음 · 외부 호출 없음)

왜: 우측 꼬리 축 ①(실적 턴어라운드 — research/DESIGN_right_tail_track_20261220.md)과 P29 재검이 같이 쓸 11년 분기 표가 없었다.
무엇: 두 재무 DB(2015 사업~2022 3분기 · 2022 사업~2026 반기)를 합쳐 (종목, 연도, 보고서)마다 3개월 영업이익 · 전년 같은 분기 · 원본 접수일을 한 줄로.
안전: 입력 DB 는 mode=ro + PRAGMA query_only=ON 으로만 연다 · 운영 DB(earnings.db·ohlcv.db·history.db)는 열지 않는다 · 출력은 research/dart_history/earnings_q_10y.db(.gitignore).
분기값 계산식은 earnings_flag.quarter_values, 영업이익 줄 고르기는 earnings_incr.op_item/raw_from_items 를 불러 쓴다(복사 금지).

규칙(값을 수익과 붙이기 전에 고정)
 1 연결/별도: 수집 순서 그대로 연결(CFS)이 있으면 연결, 없으면 별도(OFS). 분기 차분은 기준이 같을 때만(quarter_values).
 2 원본 접수일 rcept_dt = 같은 (종목, 종류, 결산연월) 공시 가운데 제목에 '정정'·'연장' 이 없는 가장 이른 행의 rcept_dt.
   '[첨부추가]' 는 원본으로 본다(원본 행이 따로 없고 접수일이 마감일 무렵 — 메모 §2). '[기재정정]'·'[첨부정정]' 만 있으면 원본을 모르므로 뺀다.
 3 값의 접수일 value_dt = 재무 API 가 준 접수번호의 목록 rcept_dt 와 접수번호 앞 8자리 가운데 늦은 날(323990 은 목록 날짜가 2023~2025 인데 번호가 전부 20250828 이다).
 4 아는 날 avail_dt = 계산에 실제로 쓴 보고서들(이번 · 앞 분기 누적 · 전년 같은 분기)의 value_dt 와 rcept_dt 가운데 가장 늦은 날.
   strict_pit = 1 이면 avail_dt == rcept_dt — 원본 접수일에 이미 공개된 숫자만으로 만들어진 행. 0 이면 값에 뒤에 나온 정정본이 섞였다.
 5 12월 결산만(제목의 결산연월이 보고서와 맞는 것) · 결산말 < 원본 접수일 ≤ 결산말+130일.
 6 숫자를 믿을 수 없는 행은 뺀다(고쳐 넣지 않는다): unit_scale = 쓴 보고서의 자본총계가 그날까지 알려진 직전 보고서들(최대 4개)의 중앙값과 300배 넘게 다름(단위·통화 오류) ·
   op_ambiguous = 영업이익 후보 줄이 둘 이상이고 값이 다름(089860 은 영업수익이 잡힌다) · cum_unresolved = 3개월 칸에 누적이 적혔는데 차분할 앞 보고서가 없음 · prev_cumulative = 전년 3개월 칸에 누적이 적힘.
 7 이름이 dx_ 로 시작하는 칸은 진단용이다 — 접수일 뒤의 정보가 섞일 수 있어 사건을 고르거나 나누는 조건으로 쓰지 않는다(병기에만).
 8 못 만든 보고서는 excluded 표에 사유와 함께. 본 표 + excluded = 입력 보고서 수.
사용: python -X utf8 research/earnings_q_10y_20261226/build.py [--out 경로]
"""
import argparse, collections, csv, hashlib, json, os, re, sqlite3, statistics, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent; REPO = HERE.parents[1]
sys.path.insert(0, str(REPO)); sys.dont_write_bytecode = True
import earnings_flag as EF      # noqa: E402  quarter_values · _ORD · _PREV
import earnings_incr as EI      # noqa: E402  raw_from_items · in_filing_window · num

HIST = REPO / "research" / "dart_history"
SRC = (("10y", HIST / "dart_hist_2016_2022.db"), ("3y", HIST / "dart_hist.db"))
OUT = HIST / "earnings_q_10y.db"
KIND = {"Y": "A001", "H1": "A002", "Q1": "A003", "Q3": "A003"}; MM = {"Q1": "03", "H1": "06", "Q3": "09", "Y": "12"}
SCALE = 300.0      # 단위 오류는 1e3·1e6 배, 통화 바뀜은 약 1.1e3 배 — 정상적인 자본 변화는 이 폭에 못 미친다
UNIT_MANUAL = {("323350", 2024, "H1")}   # 첫 보고서라 견줄 앞 보고서가 없다 — 3개월 영업이익이 −203조 원으로 적힌 100만 배 오류(따로 짠 검토에서 찾음 · 적자 행이라 전환 사건과 무관)
EQUITY_IDS = ("ifrs-full_Equity", "ifrs_Equity")
Filing = collections.namedtuple("Filing", "kind stock ym name dt")


def open_ro(path):
    con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    con.execute("PRAGMA query_only=ON")
    return con


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def load_filings(sources=SRC):
    """두 공시 목록을 합친다 → {접수번호: Filing}. 정기보고서(A001~A003)만."""
    out = {}
    for _, p in sources:
        con = open_ro(p)
        for rc, kind, stock, nm, dt in con.execute("SELECT rcept_no, kind, stock_code, report_nm, rcept_dt FROM filings WHERE kind IN ('A001','A002','A003')"):
            m = re.search(r"\((\d{4})\.(\d{2})\)", nm or "")
            f = Filing(kind, stock, m.group(1) + m.group(2) if m else None, nm or "", dt)
            assert out.get(rc, f) == f, f"두 목록의 접수번호 {rc} 가 다르다"
            out[rc] = f
        con.close()
    return out


def equity_of(items):
    """재무상태표의 자본총계(계정 id 정확 일치 → 이름 정확 일치). 자본변동표의 같은 id 는 안 집는다."""
    bs = [i for i in items if i.get("sj_div") == "BS"]
    for i in bs:
        if i.get("account_id") in EQUITY_IDS:
            return EI.num(i.get("thstrm_amount"))
    for i in bs:
        if (i.get("account_nm") or "").replace(" ", "") == "자본총계":
            return EI.num(i.get("thstrm_amount"))
    return None


def load_reports(sources=SRC):
    """→ (rep {(종목, 연도, 보고서): 영업이익 원자료}, 못 읽은 것 {키: 사유}). rep 의 값은 quarter_values 가 읽는 모양 + 진단 칸."""
    rep, bad = {}, {}
    for tag, p in sources:
        con = open_ro(p)
        for stock, year, reprt, api, fs, rc, items in con.execute("SELECT stock_code, year, reprt, api, fs, rcept_no, items FROM reports WHERE status='000' ORDER BY stock_code, year, reprt, api, fs"):
            key = (stock, int(year), reprt)
            if api != "ALL":
                bad[key] = "single_api"; continue                   # 주요계정 API 로만 온 것 — 연결/별도·3개월 값이 불분명
            assert key not in rep and bad.get(key) in (None, "single_api"), f"같은 보고서가 두 번: {key}"
            items = json.loads(items); d = EI.raw_from_items(items, fs, rc)
            if d is None:
                bad[key] = "no_op_line"; continue
            assert d["rcept_no"] == rc
            nm = (EI.op_item(items).get("account_nm") or "").replace(" ", "")
            vals = {EI.num(i.get("thstrm_amount")) for i in items if i.get("sj_div") in ("IS", "CIS") and (i.get("account_id") == "dart_OperatingIncomeLoss" or (i.get("account_nm") or "").replace(" ", "") in ("영업이익", "영업이익(손실)", "영업손익", "영업손실"))}
            d.update(src=tag, op_nm=nm, equity=equity_of(items), op_multi=int(len(vals) > 1), loss_pos=int(nm == "영업손실" and (d["th"] or 0) > 0))
            rep[key] = d; bad.pop(key, None)
        con.close()
    return rep, bad


def index_filings(filings):
    """(종목, 종류, 결산연월) → dict(orig=원본 접수일|None, orig_attach, ext=연장 신고일|None, amend=첫 기재정정일|None)."""
    idx = {}
    for f in sorted(filings.values(), key=lambda f: f.dt):
        if not f.ym:
            continue
        e = idx.setdefault((f.stock, f.kind, f.ym), dict(orig=None, orig_attach=0, ext=None, amend=None))
        if "연장" in f.name:
            e["ext"] = e["ext"] or f.dt
        elif "정정" in f.name:
            if "기재정정" in f.name:
                e["amend"] = e["amend"] or f.dt
        elif e["orig"] is None:
            e["orig"], e["orig_attach"] = f.dt, int(f.name.startswith("[첨부추가]"))
    return idx


def value_date(filing, rcept_no):
    """값이 공개된 날 — 목록 날짜와 접수번호 날짜 가운데 늦은 쪽."""
    return max(filing.dt, rcept_no[:8])


def scale_bad(rep, vdt, k, asof, floor_year):
    """보고서 k 의 자본총계가 asof 까지 공개된 직전 보고서들(최대 4개)의 중앙값과 SCALE 배 넘게 다른가. 견줄 것이 없으면 False."""
    e = rep[k]["equity"]
    if not e:
        return False
    prior = []
    y, o = k[1], EF._ORD[k[2]]
    names = {v: n for n, v in EF._ORD.items()}
    while len(prior) < 4:
        y, o = (y, o - 1) if o > 1 else (y - 1, 4)
        if y < floor_year:
            break
        p = (k[0], y, names[o])
        if p in rep and rep[p]["equity"] and vdt.get(p, "99999999") <= asof:
            prior.append(abs(rep[p]["equity"]))
    if not prior:
        return False
    r = abs(e) / statistics.median(prior)
    return r > SCALE or r < 1 / SCALE


def used_sources(rep, key, full):
    """quarter_values 가 답을 내는 데 실제로 필요한 보고서들(이번 것 포함). 계산식을 옮겨 적지 않고, 보고서를 덜어 내며 같은 답이 나오는 가장 작은 묶음을 찾는다."""
    stock, year, reprt = key
    pr = (stock, year, EF._PREV[reprt]) if reprt in EF._PREV else None; py = (stock, year - 1, reprt)
    for extra in ((), (pr,), (py,), (pr, py)):
        if None in extra:
            continue
        sub = {k: rep[k] for k in (key,) + extra if k in rep}
        if EF.quarter_values(sub, stock, year, reprt) == full:
            return tuple(sub)
    raise AssertionError(f"근거 보고서를 못 찾음 {key}")


def build(rep, bad, filings):
    """→ (rows [dict], excluded [(키, 사유)]). 순수 함수 — 입력을 날짜로 자르면 '그날 알던 표'가 된다(verify.py 의 자르기 시험)."""
    idx = index_filings(filings); rows, exc = [], [(k, r) for k, r in bad.items()]
    vdt = {k: value_date(filings[d["rcept_no"]], d["rcept_no"]) for k, d in rep.items() if d["rcept_no"] in filings}

    def filing_ok(k):
        """값의 접수번호가 목록에 있고 종목·종류·결산연월이 맞는가 → (Filing|None, 사유)."""
        f = filings.get(rep[k]["rcept_no"])
        if f is None:
            return None, "value_not_in_list"
        if f.stock != k[0] or f.kind != KIND[k[2]]:
            return None, "value_mismatch"
        if f.ym != f"{k[1]}{MM[k[2]]}":
            return None, "non_dec"
        return f, None

    def own_q(k):
        return EF.quarter_values(rep, *k)[0] if k in rep else None

    for key in sorted(rep):
        x = rep[key]; stock, year, reprt = key
        f, why = filing_ok(key)
        if f is None:
            exc.append((key, why)); continue
        e = idx[(stock, f.kind, f.ym)]
        if e["orig"] is None:
            exc.append((key, "no_original")); continue
        if not EI.in_filing_window(f.ym, e["orig"]):
            exc.append((key, "window")); continue
        full = EF.quarter_values(rep, stock, year, reprt)
        if full[0] is None:
            q3 = rep.get((stock, year, "Q3"))
            exc.append((key, "no_values" if reprt != "Y" else "q4_no_q3" if q3 is None else "q4_fs_differs" if q3["fs"] != x["fs"] else "q4_blank")); continue
        used = used_sources(rep, key, full); dts = []
        why = None
        for k in used:
            g, w = filing_ok(k)
            if g is None:
                why = "src_" + w; break
            dts.append(vdt[k])
        if why:
            exc.append((key, why)); continue
        avail = max(dts + [e["orig"]]); q, qp = full
        prk = (stock, year, EF._PREV.get(reprt)); pr = rep.get(prk); py = rep.get((stock, year - 1, reprt))
        same_pr = bool(pr) and pr["fs"] == x["fs"]
        cum_eq = reprt in ("H1", "Q3") and x["th"] is not None and x["th"] == x["th_add"]
        prev_src = ("py" if (stock, year - 1, reprt) in used else "annual_minus_9m" if reprt == "Y" else "self_q" if x["fr_q"] is not None else "self_fr_add" if reprt == "Q1" else "cum_diff")
        why = ("op_ambiguous" if any(rep[k]["op_multi"] for k in used)
               else "unit_scale" if any(k in UNIT_MANUAL or scale_bad(rep, vdt, k, avail, year - 1) for k in used)
               else "cum_unresolved" if cum_eq and not (same_pr and pr["th_add"] is not None)
               else "prev_cumulative" if (prev_src == "self_q" and reprt in ("H1", "Q3") and x["fr_q"] and x["fr_q"] == x["fr_add"] and same_pr and pr["fr_add"] and vdt.get(prk, "99999999") <= avail) else None)
        if why:
            exc.append((key, why)); continue
        # 진단: 앞 보고서 누적 + 이번 3개월 ≠ 이번 누적
        mism = None
        if reprt in ("H1", "Q3") and same_pr and None not in (x["th"], x["th_add"], pr["th_add"]):
            alt = x["th_add"] - pr["th_add"]; mism = int(abs(alt - q) > max(2e6, 0.005 * max(abs(x["th_add"]), abs(pr["th_add"]))))
            alt_flip = int((alt > 0) != (q > 0)) if mism else 0
        else:
            alt_flip = None
        own = own_q((stock, year - 1, reprt)) if py and py["fs"] == x["fs"] else None
        rows.append(dict(ticker=stock, year=year, reprt=reprt, reprt_ord=EF._ORD[reprt], rcept_dt=e["orig"], q_op=q, q_op_prev=qp, equity=x["equity"],
                         fs=x["fs"], value_dt=vdt[key], avail_dt=avail, strict_pit=int(avail == e["orig"]), prev_src=prev_src,
                         q_src="cum_diff" if (reprt == "Y" or (cum_eq and prk in used and q != x["th"])) else "th",
                         used=",".join(f"{k[1]}{k[2]}" for k in used), rcept_no=x["rcept_no"], prev_fs=py["fs"] if py else None, ext_dt=e["ext"], orig_attach=e["orig_attach"],
                         f_loss_label_pos=int(any(rep[k]["loss_pos"] for k in used)),
                         f_prev_cum_unverified=int(prev_src == "self_q" and reprt in ("H1", "Q3") and bool(x["fr_q"]) and x["fr_q"] == x["fr_add"]),
                         dx_amend_dt=e["amend"], dx_sum_mismatch=mism, dx_sum_flip=alt_flip, dx_prev_own=own,
                         dx_prev_sign_conflict=(None if own is None else int((own > 0) != (qp > 0) or (own < 0) != (qp < 0))), src=x["src"]))
    return rows, exc


SCHEMA_TYPES = dict(year="INTEGER", reprt_ord="INTEGER", q_op="REAL", q_op_prev="REAL", equity="REAL", dx_prev_own="REAL", dx_amend_dt="TEXT", strict_pit="INTEGER", orig_attach="INTEGER")


def write(out, rows, exc, rep, meta):
    out = Path(out).resolve()
    assert out.name.startswith("earnings_q_10y"), "출력 이름은 earnings_q_10y*.db 만 — 운영 DB 를 덮지 않으려고"
    tmp = out.with_name(out.name + ".tmp"); tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp); cols = list(rows[0])
    con.execute(f"CREATE TABLE earnings_q_10y({', '.join(c + ' ' + SCHEMA_TYPES.get(c, 'INTEGER' if c.startswith(('f_', 'dx_')) else 'TEXT') for c in cols)}, PRIMARY KEY(ticker, year, reprt))")
    con.executemany(f"INSERT INTO earnings_q_10y VALUES({','.join('?' * len(cols))})", [tuple(r[c] for c in cols) for r in rows])
    con.execute("CREATE INDEX ix_eq10_dt ON earnings_q_10y(rcept_dt)")
    con.execute("CREATE TABLE excluded(ticker TEXT, year INTEGER, reprt TEXT, reason TEXT, PRIMARY KEY(ticker, year, reprt))")
    con.executemany("INSERT INTO excluded VALUES(?,?,?,?)", sorted((*k, r) for k, r in exc))
    rc = ("fs", "rcept_no", "th", "th_add", "fr", "fr_q", "fr_add", "op_nm", "src")
    con.execute("CREATE TABLE raw_op(ticker TEXT, year INTEGER, reprt TEXT, fs TEXT, rcept_no TEXT, th REAL, th_add REAL, fr REAL, fr_q REAL, fr_add REAL, op_nm TEXT, src TEXT, PRIMARY KEY(ticker, year, reprt))")
    con.executemany("INSERT INTO raw_op VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", [(*k, *(rep[k][c] for c in rc)) for k in sorted(rep)])
    con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)"); con.executemany("INSERT INTO meta VALUES(?,?)", sorted(meta.items()))
    con.commit(); con.close(); os.replace(tmp, out)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=str(OUT)); a = ap.parse_args(); t0 = time.time()
    names = [str(p) for _, p in SRC]
    with ThreadPoolExecutor(2) as ex:                       # 해시는 동시에(읽기만)
        before = dict(zip(names, ex.map(sha256, names)))
        filings = load_filings(); rep, bad = load_reports(); rows, exc = build(rep, bad, filings)
        after = dict(zip(names, ex.map(sha256, names)))
    assert len(rows) + len(exc) == len(rep) + len(bad), "본 표 + 빠짐 ≠ 입력"
    assert after == before, "입력 DB 가 바뀌었다"
    head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    write(a.out, rows, exc, rep, dict(built_at=time.strftime("%Y-%m-%d %H:%M:%S"), git_head=head, script_sha256=sha256(__file__), earnings_flag_sha256=sha256(EF.__file__), earnings_incr_sha256=sha256(EI.__file__),
                                      **{f"src_{t}_sha256": before[str(p)] for t, p in SRC}))
    print(f"입력 보고서 {len(rep) + len(bad):,} = 본 표 {len(rows):,} + 빠짐 {len(exc):,} · 공시 목록 {len(filings):,} · {time.time() - t0:.0f}s → {a.out}")
    print("빠짐 사유:", dict(collections.Counter(r for _, r in exc).most_common()))
    print("strict_pit:", dict(collections.Counter(r["strict_pit"] for r in rows)), "· 전년 분기 출처:", dict(collections.Counter(r["prev_src"] for r in rows)), "· 이번 분기 출처:", dict(collections.Counter(r["q_src"] for r in rows)))
    od = HERE / "out"; od.mkdir(exist_ok=True)
    with open(od / "anomalies.csv", "w", encoding="utf-8-sig", newline="") as fo:           # 숫자를 못 믿어 뺀 것 + 표시가 붙은 것(결손은 excluded 표에)
        w = csv.writer(fo, lineterminator="\n"); w.writerow(["ticker", "year", "reprt", "kind"])
        w.writerows(sorted([(*k, "뺌:" + r) for k, r in exc if r in ("unit_scale", "op_ambiguous", "cum_unresolved", "prev_cumulative", "no_op_line", "single_api", "window", "no_original", "src_non_dec")]
                           + [(r["ticker"], r["year"], r["reprt"], "표시:" + c) for r in rows for c in ("f_loss_label_pos", "f_prev_cum_unverified", "dx_sum_flip", "dx_prev_sign_conflict") if r[c]]))
    print("표시:", {c: sum(1 for r in rows if r[c]) for c in rows[0] if c.startswith(("f_", "dx_"))}, "· 자본총계 있음", sum(r["equity"] is not None for r in rows))


if __name__ == "__main__":
    main()
