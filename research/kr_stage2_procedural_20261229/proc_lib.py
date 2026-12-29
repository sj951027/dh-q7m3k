# -*- coding: utf-8 -*-
"""proc_lib.py — stage2 '정지' 제목 해부 공용 도구 (2026-12-29 · 연구 전용)

지키는 것: 외부 호출 0(requests 를 막는다) · 시세 DB(ohlcv.db)를 열지 않는다 · 수익·주가 칸을 읽지 않는다 · 운영 파일과 앞 폴더는 읽기만.
등급은 옮겨 적지 않고 운영 함수 check_risk_keywords 를 그대로 부른다.
"""
import bisect, csv, datetime as dt, re, sqlite3, sys
from collections import defaultdict
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
KR = REPO / "research" / "kr_events_20261227"
sys.path[:0] = [str(REPO), str(KR)]
import requests  # noqa: E402


def _blocked(*a, **k):
    raise RuntimeError("외부 호출 금지")


requests.get = requests.post = requests.Session.request = _blocked
import atlas_lib as A  # noqa: E402
import stage2_risk_filter_v2_6 as S  # noqa: E402

G8 = A.load_rules(str(KR / "atlas" / "rules_g08b_distress.json"))
SPAC = re.compile(r"기업인수목적|스팩|SPAC", re.I)


def ro(p):
    c = sqlite3.connect(f"{Path(p).resolve().as_uri()}?mode=ro", uri=True)
    c.execute("PRAGMA query_only=ON")
    return c


def shift(ymd, n):
    return (dt.datetime.strptime(ymd, "%Y%m%d") + dt.timedelta(days=n)).strftime("%Y%m%d")


def gap(a, b):
    return (dt.datetime.strptime(b, "%Y%m%d") - dt.datetime.strptime(a, "%Y%m%d")).days


def level(nm, mod=S):
    r = mod.check_risk_keywords([{"report_nm": nm, "rcept_dt": "", "rcept_no": "x"}])
    return "위험" if r["danger_count"] else "주의" if r["warning_count"] else "지움" if r["fp_avoided_count"] else "없음"


# ---- 정지 제목 하나의 사유(제목에 적힌 그대로 · 앞의 것이 이긴다) ----
#   부실 낱말을 먼저 본다: '상장폐지사유발생, 주식의병합…' 처럼 섞인 제목이 절차성으로 새지 않게.
REASONS = [
    ("자진상폐", r"자진상장폐지"),
    ("상폐·관리·실질심사·개선기간", r"상장폐지|상장페지|관리종목|실질심사|실질성심사|젹격성|개선기간|개선계획|상장유지|기업심사위원회|정리매매|계속사업손실|계속기업"),
    ("회생·파산·부도", r"회생|파산|부도|은행관리"),
    ("감사·보고서·회계", r"감사|보고서|회계처리"),
    ("영업정지", r"영업정지"),
    ("잠식", r"잠식"),
    ("풍문·투자자보호", r"풍문|투자자보호|보도|조회"),
    ("불성실공시", r"불성실|공시번복"),
    ("지정자문인(코넥스)", r"지정자문인"),
    ("분산요건", r"분산요건"),
    ("감자", r"감자|자본감소"),
    ("무상증자", r"무상증자"),
    ("병합·분할(전자등록)", r"주식의병합|전자등록변경"),
    ("액면병합", r"액면병합|주식병합"),
    ("액면분할", r"액면분할|주식분할"),
    ("주식배당", r"주식배당"),
    ("현물배당", r"현물배당"),
    ("우회상장", r"우회상장"),
    ("SPAC 합병", r"SPAC"),
    ("합병·주식교환", r"합병|주식교환|주식이전"),
    ("회사분할", r"분할"),
    ("영업양수도", r"영업양|영업양수"),
    ("구주권 제출", r"구주권"),
    ("공급계약", r"단일판매|공급계약"),
    ("이익소각", r"이익소각"),
]
REASONS = [(k, re.compile(p)) for k, p in REASONS]


def halt_reason(nm):
    """'거래정지'가 든 위험 제목 → 사유. 정지 제목이 아니면 None."""
    n = A.squash(nm)
    if "거래정지" not in n:
        return None
    b = A.split_title(nm)[1]
    m = re.match(r"^주권매매거래정지(기간변경)?(\(.*)?$", b)
    if m and not m.group(2):
        return "사유 미기재"
    for k, p in REASONS:
        if p.search(b):
            return k
    return "기타"


OTHER_KW = [k.replace(" ", "") for k in S.DANGER_KEYWORDS if "거래정지" not in k]


def load():
    """색인 전부 → 회사별 시간표[(접수일, 접수번호, 제목, 자회사줄, 시장, 이름, 머리표종류)]"""
    con = A.con()
    lv = {nm: level(nm) for (nm,) in con.execute("SELECT DISTINCT nm FROM t")}
    tl = defaultdict(list)
    for cc, day, rno, nm, sub, mkt, name, hk in con.execute("SELECT cc, dt, rno, nm, sub, mkt, name, hk FROM t"):
        tl[cc].append((day, rno, nm, sub, mkt, name, hk))
    for v in tl.values():
        v.sort()
    return lv, tl


def window(v, day, n=365):
    lo = bisect.bisect_left(v, (shift(day, -n),))
    hi = bisect.bisect_right(v, (day, "\uffff"))
    return v[lo:hi]


def ticker_map():
    t2c = {}
    idx = ro(KR / "kr_events_pilot.db")
    for cc, s, _ in idx.execute("SELECT corp_code, stock_code, MAX(rcept_dt) FROM filing_index WHERE stock_code<>'' GROUP BY corp_code, stock_code ORDER BY 3"):
        t2c[s.strip()] = cc
    imax = idx.execute("SELECT MAX(rcept_dt) FROM filing_index").fetchone()[0]
    idx.close()
    for r in csv.DictReader(open(REPO / "dart_cache" / "corp_code.csv", encoding="utf-8-sig")):
        t2c[r["stock_code"].zfill(6)] = r["corp_code"]
    return t2c, imax


# ---- 나쁜 일(결과) 정의 — 제목 기준, 본인 회사 것만 ----
SUBKEY = {}


def atlas_key(nm):
    if nm not in SUBKEY:
        SUBKEY[nm] = A.match_body(G8, "I", A.split_title(nm)[1]) or A.match_body(G8, "B", A.split_title(nm)[1])
    return SUBKEY[nm]


PROC_REASONS = {"무상증자", "병합·분할(전자등록)", "액면병합", "액면분할", "주식배당", "현물배당", "우회상장", "SPAC 합병", "합병·주식교환", "회사분할", "영업양수도", "구주권 제출", "공급계약", "이익소각", "감자", "자진상폐"}
BAD_HALT = {"상폐·관리·실질심사·개선기간", "회생·파산·부도", "감사·보고서·회계", "영업정지", "잠식", "풍문·투자자보호"}
NEUTRAL = {"warn_pref", "third_party", "vol_delist", "dissolve", "halt_proc", "halt_ext_proc", "resume_proc"}


def bad_kinds(nm, lv, sub=0):
    """제목 하나 → 결과 종류 집합 {'상폐','관리','정지','부실'} (빈 집합 = 나쁜 일 아님)"""
    if sub:
        return frozenset()
    n, k = A.squash(nm), atlas_key(nm)
    out = set()
    if k == "delist_final":
        out.add("상폐")
    if k in NEUTRAL:
        return frozenset(out)
    if lv == "위험" and "관리종목" in n and "우선주" not in n and "해소" not in n:
        out.add("관리")
    r = halt_reason(nm)
    if lv == "위험" and r in BAD_HALT and "해소" not in n:
        out.add("정지")
    if (lv == "위험" and r is None and not re.search(r"해소|종결|기각|취하|출자법인|피보증|종속회사|자회사|우선주|해외증권|자진상장폐지|이전상장", n)) or k in ("rehab_apply", "bankr_apply", "default", "audit_nonclean", "self_flag", "delist_final"):
        out.add("부실")
    return frozenset(out)
