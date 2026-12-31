# -*- coding: utf-8 -*-
"""이슈 #15 ① 새해 모의 — 독립 검토자가 s2_newyear_sim.py 를 쓰지 않고 새로 짠 것(네트워크 없음 · 읽기 전용 · 수익 없음).
사용: python -X utf8 s5_newyear_review.py long|top <코드 폴더> <이름>      자료(history.db · dart_cache) 위치 = DQ_ROOT, 없으면 이 저장소
  long = 1/4~1/12 배치가 내내 끊겨 새 답이 하나도 안 쌓였을 때, 각 날에 또 20%·100% 끊기면 맞던 연간 값이 비는 회사 수(2차 시도 뒤)
  top  = 1/4 에 끊겼을 때 12/30 v30 시장별 상위 10(20종목) 중 연간이 빈 수(1차만 · 10%·30%는 씨앗 40개 평균)
진짜 stage3 를 불러 시계·망·캐시만 메모리로 바꾼다. 결과: s5_out.txt
"""
import sys, os, json, sqlite3, random, collections
from datetime import datetime, timedelta
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
W = Path(os.environ.get("DQ_ROOT") or Path(__file__).resolve().parents[2]).resolve(); mode, folder, name = sys.argv[1], sys.argv[2], sys.argv[3]
os.environ.update(DART_NODATA_TTL_HOURS="72", DART_API_KEY="x", DART_NO_CACHE="0")
sys.path.insert(0, str(Path(folder).resolve()))
import stage3_fundamental_momentum_v2_6 as S
REAL = {}
for p in (W / "dart_cache" / "fin").glob("*.json"):
    x = json.loads(p.read_text(encoding="utf-8")); REAL[x["k"]] = (x["v"], p.stat().st_mtime, x["ts"])
drift = max(abs(a[1] - a[2]) for a in REAL.values())
con = sqlite3.connect(f"file:{(W/'history.db').as_posix()}?mode=ro", uri=True)
runs = collections.defaultdict(list); fs = {}
for r, m, t, c, ay, af, qp, qf, qa in con.execute("SELECT run_id,lower(market),ticker,corp_code,annual_year,annual_fs_div,q_period,q_fs_div,q_source_api FROM stage3_final WHERE corp_code IS NOT NULL ORDER BY run_id"):
    c = str(c).split(".")[0].zfill(8); runs[str(r)].append(c); d = fs.setdefault(c, {})
    if ay: d["a"] = af
    if qp: d["q"] = (qp, qf, qa)
R = ["20261230", "20261229", "20261228"]
class CE(S.requests.exceptions.ConnectionError): pass
N = {"now": None, "p": 0.0, "rng": random.Random(0), "calls": 0}; state = {k: (v, ts) for k, (v, _, ts) in REAL.items()}; over = {}
def mk(f): return [[dict(fs_div=f, sj_div=s, account_id="-", account_nm=n, thstrm_amount="200000000", frmtrm_amount="100000000", frmtrm_q_amount="100000000") for s, n in (("IS", "영업이익"), ("CF", "영업활동현금흐름"))], "000", "ok"]
ND = [None, "013", "없음"]
def ans(k):
    a = dict(x.split("=", 1) for x in k.split("||")[1:]); y, rc, c, f = a["bsns_year"], a["reprt_code"], a["corp_code"], a.get("fs_div")
    if k in REAL: return REAL[k][0]
    d = fs.get(c, {})
    if rc == "11011": return mk(f) if y == "2025" and d.get("a") == f else ND       # 2026 사업보고서: 캐시에 없으면 아직 없음
    q = d.get("q")
    if q and q[0] == f"{y} " + {"11013": "Q1", "11012": "H1", "11014": "Q3"}[rc]:
        if f and q[2] == "fnlttSinglAcntAll" and q[1] == f: return mk(f)
        if not f: return mk(q[1])
    return ND
def get(url, params=None, timeout=None):
    k = "||".join((url,) + tuple(f"{a}={b}" for a, b in sorted(params.items()) if a != "crtfc_key"))
    # 재시도 세 번을 한 묶음으로: 첫 시도에서 정하고 그 묶음 내내 같게
    if N.get("last") == k and N.get("n", 0) in (1, 2): N["n"] += 1; bad = N["bad"]
    else: bad = N["rng"].random() < N["p"]; N.update(last=k, n=1, bad=bad)
    if bad: raise CE("끊김")
    N["last"] = None; N["calls"] += 1; v = ans(k)
    return type("R", (), {"json": lambda s: {"status": v[1], "message": v[2], "list": v[0]}})()
S.requests = type("Q", (), {"get": staticmethod(get), "exceptions": S.requests.exceptions})
S.time = type("T", (), {"sleep": staticmethod(lambda s: None), "time": staticmethod(lambda: N["now"].timestamp())})
S.datetime = type("DT", (datetime,), {"now": classmethod(lambda c, tz=None: N["now"])})
S._drate = type("DR", (), {"wait": staticmethod(lambda: 0)})
def cg(sub, kp):
    k = "||".join(kp); v = over.get(k) or state.get(k); return (v[0], N["now"].timestamp() - v[1]) if v else None
S._dcache = type("DC", (), {"get_with_age": staticmethod(cg), "put": staticmethod(lambda sub, kp, v: over.__setitem__("||".join(kp), (v, N["now"].timestamp())))})
one = lambda c: (S.get_annual_metrics(c, "k"), S.get_quarterly_yoy(c, "k"))
E = lambda v: any("REQUEST_ERROR" in str(v[i][k]) for i, k in ((0, "dart_annual_message"), (0, "dart_ocf_message"), (1, "dart_q_message")))
if mode == "long":
    R = sorted(runs)[::-1]; D = datetime(2027, 1, 4, 20, 45); i = 0; out = []
    def blank(corps, T):
        res = []
        for p in (0.2, 1.0):
            n = 0; ks = 1 if p == 1 else 4
            for sd in range(ks):
                N["p"] = p; N["rng"] = random.Random(sd * 77 + 5); over.clear(); X = {c: one(c) for c in corps}; st = 0
                for c in [c for c in corps if E(X[c])]:
                    if st >= 8: break
                    v = one(c)
                    if E(v): st += 1
                    else: X[c] = v; st = 0
                n += sum(X[c][0]["annual_year"] is None and T[c][0]["annual_year"] is not None for c in corps)
            res.append(round(n / ks, 1))
        return res
    # 1/4~1/12 내내 끊긴 뒤(캐시에 새 답이 안 쌓임) 각 날에 또 끊기면
    while D <= datetime(2027, 1, 20, 23):
        if D.weekday() < 5:
            N["now"] = D; corps = list(dict.fromkeys(runs[R[i]])); i += 1
            N["p"] = 0; over.clear(); T = {c: one(c) for c in corps}; keep = dict(over); b = blank(corps, T)
            print(f"[{name}] {D:%m/%d} 종목 {len(corps)} · 앞날 모두 끊김 → 2차 뒤 연간 빈 회사 20% {b[0]} · 100% {b[1]}", flush=True)
            if D > datetime(2027, 1, 12, 23): state.update(keep)
        D += timedelta(1)
else:
    N["now"]=datetime(2027,1,4,20,45); top=[]
    for m in ("kospi","kosdaq"):
        q=con.execute("SELECT f.corp_code FROM v3_scores v JOIN stage3_final f ON f.run_id=v.run_id AND f.ticker=v.ticker AND lower(f.market)=lower(v.market) WHERE v.model_id='v30' AND v.run_id='20261230' AND lower(v.market)=? AND v.final_score_v3>-999 ORDER BY v.final_score_v3 DESC, v.ticker LIMIT 10",(m,)).fetchall(); top+=[str(x[0]).split(".")[0].zfill(8) for x in q]
    o=[]
    for p in (0,0.1,0.3,1.0):
        t=0; ks=1 if p in(0,1) else 40
        for sd in range(ks):
            N["p"]=p; N["rng"]=random.Random(sd); over.clear(); t+=sum(one(c)[0]["annual_year"] is None for c in top)
        o.append((p,t/ks))
    print(name,len(top),"상위20 연간 빈 수",o)
