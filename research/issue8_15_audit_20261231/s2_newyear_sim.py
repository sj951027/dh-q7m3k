# -*- coding: utf-8 -*-
"""이슈 #15 ① — 새해(연간 후보가 [작년, 재작년]으로 바뀌는 날) 뒤의 모의. 진짜 stage3 함수를 가짜 날짜·가짜 망·메모리 캐시로 부른다. 네트워크·캐시 쓰기 없음.

왜: 2027-01-01 부터 get_annual_metrics 는 2026·2025년 사업보고서를 차례로 묻는다. 2026년 것은 3월에야 나오므로 '2026 없음(013) → 2025' 가 정상 길이 된다.
    15a 는 '2026 조회 실패'에서 멈추므로, 믿을 만한 지난 013 답이 없는 회사는 2025 값이 캐시에 있어도 빈 값이 될 수 있다.

모의 구성(가정은 모두 여기 적는다)
  종목 목록: 최근 run 들을 12/30 부터 거꾸로 2027-01-04 부터의 평일에 하루씩 붙인다(하루하루 들고 나는 비율이 실제와 같다 · 쉬는 날은 무시).
  DART 답  : 진짜 재무 캐시에 있으면 그 답, 없으면 history.db 의 마지막 행(연도·연결/별도·분기)대로 만든 가짜 답.
  새 보고서: 2026 사업보고서·2027 1분기는 그 회사가 한 해 전에 같은 보고서를 처음 낸 날 + 1년에 나온다(dart_hist.db 의 공시 목록).
             12월 결산이 아닌 회사가 이미 낸 2026 사업보고서는 실제 접수일. 연결/별도는 2025 와 같다고 본다.
  실패율   : 재시도 세 번 뒤에도 실패한 요청의 비율(요청마다 독립). 망으로 나간 요청에만 건다. 난수 씨앗 5개의 평균.
  유효기간 : 정상 답 14일 · '자료 없음'(013) 72시간(--nodata-hours). 코드 기본은 12시간이지만 운영은 .env 로 72 다
             (patch_note/20260904_ops_fixes.md · 12/30 배치가 12/28·12/29 의 013 답을 다시 쓴 것으로 확인).
실행: python -X utf8 s2_newyear_sim.py --code 이름=폴더 [--code …] [--dates 20270105,…]   (첫 --code 가 '안 끊긴 날의 정답'을 만든다)
"""
import argparse, collections, hashlib, importlib.util, json, os, re, sqlite3, sys
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("DQ_ROOT") or HERE.parents[1])
ap = argparse.ArgumentParser()
ap.add_argument("--code", action="append", required=True); ap.add_argument("--dates", default="20270104,20270105,20270120,20270215,20270305,20270331")
ap.add_argument("--seeds", type=int, default=5); ap.add_argument("--calls-only", action="store_true"); ap.add_argument("--nodata-hours", default="72")
A = ap.parse_args(); sys.stdout.reconfigure(encoding="utf-8", errors="replace")
os.environ.update(DART_API_KEY="", DART_NO_CACHE="0", DART_NODATA_TTL_HOURS=A.nodata_hours); os.environ.pop("DART_FIN_TTL_DAYS", None)
ro = lambda p: sqlite3.connect(f"file:{Path(p).resolve().as_posix()}?mode=ro", uri=True)
OLD, NODATA = "20260001", [None, "013", "조회된 데이타가 없습니다."]

# ── 자료: 진짜 캐시 · 마지막 stage3 행 · 접수일
REAL, TS = {}, {}
for p in (ROOT / "dart_cache" / "fin").glob("*.json"):
    x = json.load(open(p, encoding="utf-8")); v = x["v"]
    if v[0]: v[0] = [i for i in v[0] if i.get("sj_div") in ("IS", "CIS", "CF", "", None)]      # 재무상태표 줄은 함수가 안 본다
    REAL[x["k"]] = v; TS[x["k"]] = x["ts"]
h = ro(ROOT / "history.db")
runs = collections.defaultdict(list); info = {}
for r, mk, t, c, ay, af, qp, qf, qa in h.execute("SELECT run_id, LOWER(market), ticker, corp_code, annual_year, annual_fs_div, q_period, q_fs_div, q_source_api FROM stage3_final WHERE corp_code IS NOT NULL ORDER BY run_id, market DESC, rowid"):
    c = str(c).split(".")[0].zfill(8); runs[str(r)].append(c); i = info.setdefault(c, {})
    if ay: i["a"] = af
    if qp: i["q"] = (qf, qa)
RUNS = sorted(runs)
filed = {}      # (회사, 종류, 결산연도, 결산월) → 첫 접수일
for f in ("dart_hist.db",):
    for kind, corp, nm, dt in ro(ROOT / "research" / "dart_history" / f).execute("SELECT kind, corp_code, report_nm, rcept_dt FROM filings WHERE kind IN ('A001','A003')"):
        m = re.search(r"\((\d{4})\.(\d\d)\)", nm)
        if m: k = (corp, kind, int(m[1]), int(m[2])); filed[k] = min(dt, filed.get(k, "9"))
fye = {}
for (corp, kind, y, m) in sorted(filed, key=lambda k: k[2]):
    if kind == "A001": fye[corp] = m
nxt = lambda s: str(int(s) + 10000)


def due(corp, year, code):
    """그 보고서가 나오는 날(YYYYMMDD). 옛 보고서는 OLD(늘 있음)."""
    if code == "11011" and year == 2026:
        m = fye.get(corp, 12)
        return filed.get((corp, "A001", 2026, m)) or nxt(filed.get((corp, "A001", 2025, m)) or "20260331")
    if year == 2027:
        return nxt(filed.get((corp, "A003", 2026, 3)) or "20260515") if code == "11013" else "99999999"
    return OLD


def item(fs):
    return [dict(fs_div=fs, sj_div=s, account_id="-", account_nm=n, thstrm_amount="200000000", frmtrm_amount="100000000", frmtrm_q_amount="100000000") for s, n in (("IS", "영업이익"), ("CF", "영업활동현금흐름"))]


FAKE = {f: [item(f), "000", "정상"] for f in ("CFS", "OFS")}


def answer(k, day):
    d = dict(a.split("=") for a in k.split("||")[1:]); c, y, code, fs = d["corp_code"], int(d["bsns_year"]), d["reprt_code"], d.get("fs_div")
    if due(c, y, code) > day: return NODATA
    if k in REAL: return REAL[k]
    i = info.get(c, {})
    if code == "11011": return FAKE[fs] if i.get("a") == fs and y >= 2025 else NODATA
    q = i.get("q")
    if not q: return NODATA
    if fs: return FAKE[fs] if q == (fs, "fnlttSinglAcntAll") else NODATA
    return FAKE[q[0]]


# ── 가짜 시계·망·캐시. 기다린 초(재시도 간격·요청 간격)는 clock 에 쌓는다.
class W: now = None; state = None; over = None; frac = 0.0; seed = 0; calls = 0; fails = 0; slept = 0.0


def cget(sub, kp):
    k = "||".join(kp); v = W.over.get(k) or W.state.get(k)
    return (v[0], W.now.timestamp() - v[1]) if v else None


def cput(sub, kp, v): W.over["||".join(kp)] = (v, W.now.timestamp())


def load(name, folder):
    sys.path.insert(0, str(folder)); s = importlib.util.spec_from_file_location("s3_" + name, Path(folder) / "stage3_fundamental_momentum_v2_6.py")
    S = importlib.util.module_from_spec(s); s.loader.exec_module(S); sys.path.pop(0)
    class CE(S.requests.exceptions.ConnectionError): pass
    class R:
        def __init__(self, v): self.v = v
        def json(self): return {"status": self.v[1], "message": self.v[2], "list": self.v[0]}
    def get(url, params=None, timeout=None):
        k = "||".join((url,) + tuple(f"{a}={b}" for a, b in sorted(params.items()) if a != "crtfc_key"))
        if W.frac and int(hashlib.md5(f"{W.seed}{k}".encode()).hexdigest(), 16) % 10000 < W.frac * 10000:
            W.fails += 1; raise CE("끊김")
        W.calls += 1; return R(answer(k, W.now.strftime("%Y%m%d")))
    S.requests = type("Q", (), {"get": staticmethod(get), "exceptions": S.requests.exceptions})
    def sleep(s): W.slept += s
    S.time = type("T", (), {"sleep": staticmethod(sleep), "time": staticmethod(lambda: W.now.timestamp())})
    S.datetime = type("D", (datetime,), {"now": classmethod(lambda c, tz=None: W.now)})
    S._drate = type("DR", (), {"wait": staticmethod(lambda: 0.0)}); S._dcache = type("DC", (), {"get_with_age": staticmethod(cget), "put": staticmethod(cput), "enabled": staticmethod(lambda: True)})
    return S


CODE = {n: load(n, Path(f).resolve()) for n, f in (c.split("=", 1) for c in A.code)}; first = next(iter(CODE))
one = lambda S, c: (S.get_annual_metrics(c, "k"), S.get_quarterly_yoy(c, "k"))
KEY = (("annual_year", "annual_fs_div"), ("q_period", "q_fs_div")); MSG = ("dart_annual_message", "dart_q_message")
key = lambda v, i: tuple(v[i][k] for k in KEY[i]); err = lambda v, i: "REQUEST_ERROR" in str(v[i][MSG[i]])
W.over = {}; T0 = datetime(2026, 12, 30, 20, 45)


def day_run(S, corps):
    W.calls = W.fails = 0; W.slept = 0.0
    return {c: one(S, c) for c in corps}


# ── (가) 검산: 실제 12월 run 을 같은 기계로 되풀이해 배치 로그의 '미스' 와 견준다
LOG = {"20261215": 110, "20261224": 173, "20261228": 440, "20261229": 242, "20261230": 98}      # logs/auto_run_*.log 'DART 재무 캐시: 적중 h / 미스 m' (두 시장 합)
W.state = {}; chk = {}; ncall = {}
for r in [r for r in RUNS if r >= "20261115"]:
    W.now = datetime.strptime(r + "2045", "%Y%m%d%H%M"); W.over = {}; day_run(CODE[first], runs[r]); W.state.update(W.over); ncall[r] = W.calls
print("013 유효기간", A.nodata_hours, "시간\n[가] 검산 — 모의 요청 수 / 로그의 미스:", {r: f"{ncall[r]}/{m}" for r, m in LOG.items()})
print("     12월 하루 평균 종목", round(sum(len(runs[r]) for r in ncall if r >= "20261201") / sum(r >= "20261201" for r in ncall)), "· 요청", round(sum(v for r, v in ncall.items() if r >= "20261201") / sum(r >= "20261201" for r in ncall)))

# ── 2027 하루씩 전진(안 끊긴 날들) — 목록은 거꾸로 붙인다
W.state = {k: (REAL[k], TS[k]) for k in REAL}      # 12/30 밤의 진짜 캐시에서 출발
dates = A.dates.split(","); D = datetime(2027, 1, 4, 20, 45); seq = []; back = RUNS[::-1]; snap = {}; W.over = {}
while D.strftime("%Y%m%d") <= max(dates + ["20270331"]):
    if D.weekday() < 5 and len(seq) < len(back):
        r = back[len(seq)]; W.now = D; ds = D.strftime("%Y%m%d")
        if ds in dates: snap[ds] = (dict(W.state), runs[r])
        W.over = {}; day_run(CODE[first], runs[r]); W.state.update(W.over); n26 = sum("bsns_year=2026" in k and "11011" in k for k in W.over); seq.append((ds, r, len(runs[r]), W.calls, n26))
    D += timedelta(1)
print("\n[가] 새해 하루 요청 수(안 끊긴 날 · 첫 코드 기준): 날짜 / 목록을 빌린 run / 종목 / 요청 / 그중 2026 사업보고서")
for s in seq:
    if s[0] in dates or s[0] <= "20270108": print("    ", s)
for a, b in (("20270104", "20270129"), ("20270201", "20270226"), ("20270301", "20270331")):
    x = [s for s in seq if a <= s[0] <= b]; print(f"     {a[4:6]}월 평균 종목 {sum(s[2] for s in x) / len(x):.0f} · 요청 {sum(s[3] for s in x) / len(x):.0f}(최대 {max(s[3] for s in x)}) · 그중 2026 사업보고서 {sum(s[4] for s in x) / len(x):.0f}")
big = max(len(v) for v in runs.values()); print(f"     상한 어림: 지금까지 가장 큰 목록 {big}종목 × 연간 2 = {big * 2}건 추가 → 분당 600건이면 {big * 2 / 600:.1f}분")
for d in ("20261230", "20270104", "20270305", "20270531", "20270601", "20270901", "20271201"): print("     분기 후보", d, CODE[first].build_quarterly_attempts(datetime.strptime(d, "%Y%m%d")))
if A.calls_only: sys.exit(0)


# ── (나) 끊긴 날: 1차 + 2차 시도(main 과 같은 규칙: 순차 · 0.3초 · 300초 · 연속 8 실패)
def second(S, corps, res):
    """main() 의 2차 시도를 그대로 옮긴 것. 돌려주는 값: (결과, 대상 수, 시도 수)."""
    bad = lambda v: any(err(v, i) for i in (0, 1)) or "REQUEST_ERROR" in str(v[0]["dart_ocf_message"])
    todo = [c for c in corps if bad(res[c])]; t0 = W.slept; streak = tried = 0; W.seed += 1000
    for c in todo:
        if W.slept - t0 > 300 or streak >= 8: break
        tried += 1; W.slept += 0.3; v = one(S, c)
        if bad(v): streak += 1
        else: res[c] = v; streak = 0
    return res, len(todo), tried


def tally(T, X, corps, i):
    n = collections.Counter()
    for c in corps:
        t, x = key(T[c], i), key(X[c], i)
        n["원래없음" if t[0] is None and x[0] is None else "맞음" if x == t else "빈값" if x[0] is None else "표시하고다름" if err(X[c], i) else "조용히다름"] += 1
    return n


COL = ("맞음", "원래없음", "빈값", "조용히다름", "표시하고다름")
fmt = lambda n, k: " · ".join(f"{c} {n[c] / k:.1f}".replace(".0", "") for c in COL)
Y26 = lambda c, fs="CFS": "||".join(("https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json", "bsns_year=2026", f"corp_code={c}", f"fs_div={fs}", "reprt_code=11011"))
print("\n[나] 끊긴 날 — 씨앗", A.seeds, "개 평균(100% 는 1개). 묶음: 013있음 = 14일 안에 '2026 연결 없음' 답을 받은 회사 · 새얼굴 = 그런 답이 없는 회사 · 2026있음 = 2026 보고서를 이미 받아 본 회사")
SUM = {}
for ds in dates:
    st, corps = snap[ds]; corps = list(dict.fromkeys(corps)); W.now = datetime.strptime(ds + "2045", "%Y%m%d%H%M"); now = W.now.timestamp()
    W.state = st; W.over = {}; W.frac = 0; T = day_run(CODE[first], corps)
    for n, S in CODE.items():
        W.over = {}; assert day_run(S, corps) == T, f"{ds} 안 끊긴 날인데 {n} 이 다르다"
    def grp(c):
        v = st.get(Y26(c)); o = st.get(Y26(c, "OFS"))
        if (v and v[0][1] == "000") or (o and o[0][1] == "000"): return "2026있음"
        return "013있음" if v and now - v[1] <= 14 * 86400 else "새얼굴"
    G = {c: grp(c) for c in corps}; cnt = collections.Counter(G.values())
    print(f"\n== {ds} · 종목 {len(corps)} · {dict(cnt)} · 정답의 연도 {dict(collections.Counter(key(T[c], 0)[0] for c in corps))} · 안 끊긴 날 전·후 같음")
    for fr in (0.05, 0.2, 1.0):
        for n, S in CODE.items():
            tot = [collections.Counter(), collections.Counter()]; tot2 = [collections.Counter(), collections.Counter()]; g = collections.defaultdict(collections.Counter); tm = todo = tried = 0; ks = 1 if fr == 1 else A.seeds
            blank_todo = 0
            for sd in range(ks):
                W.frac, W.seed, W.over = fr, sd, {}; X = day_run(S, corps); tm += W.slept / 2
                for i in (0, 1): tot[i] += tally(T, X, corps, i)
                for k in cnt: g[k] += tally(T, X, [c for c in corps if G[c] == k], 0)
                X2, a, b = second(S, corps, dict(X)); todo += a; tried += b
                for i in (0, 1): tot2[i] += tally(T, X2, corps, i)
            SUM[ds, fr, n] = (len(corps), cnt["새얼굴"], tot2[0]["빈값"] / ks, (tot2[0]["조용히다름"] + tot2[1]["조용히다름"]) / ks, tot2[1]["빈값"] / ks)
            print(f"  실패 {fr:>4.0%} {n:<5} 연간 1차 [{fmt(tot[0], ks)}] → 2차 뒤 [{fmt(tot2[0], ks)}] · 묶음별 빈값 " + " ".join(f"{k} {g[k]['빈값'] / ks:.1f}/{cnt[k]}" for k in sorted(cnt)))
            print(f"  {'':<16} 분기 1차 [{fmt(tot[1], ks)}] → 2차 뒤 [{fmt(tot2[1], ks)}] · 2차 대상 {todo / ks:.0f}(시도 {tried / ks:.0f}) · 1차에 기다린 시간 약 {tm / ks / 60:.0f}분")
print("\n[요약] 2차 시도 뒤 — 연간이 빈 회사 수(괄호: 조용히 옛 자료를 쓴 회사 수, 연간+분기) · 코드 " + " / ".join(CODE))
for ds in dates:
    x = SUM[ds, 0.2, first]; print(f"  {ds} 종목 {x[0]:>4} 새얼굴 {x[1]:>4} · " + " · ".join(f"실패 {fr:.0%}: " + " / ".join(f"{SUM[ds, fr, n][2]:.0f}({SUM[ds, fr, n][3]:.0f})" for n in CODE) for fr in (0.05, 0.2, 1.0)))
