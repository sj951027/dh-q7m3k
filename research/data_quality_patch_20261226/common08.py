# -*- coding: utf-8 -*-
"""이슈 #8 실측 스크립트 셋이 같이 쓰는 것 — 재무 응답 읽기(캐시 · dart_hist.db) · 옛/새 계정 고르기. 전부 읽기 전용 · 네트워크 없음.

저장소 루트 = 환경변수 DQ_ROOT, 없으면 이 파일에서 두 칸 위. 결과는 이 파일이 있는 폴더의 out08/ 에 쓴다(환경변수 DQ_OUT 로 바꿈).
"""
import glob, importlib.util, json, os, sqlite3, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("DQ_ROOT") or HERE.parents[1]).resolve()
OUT = Path(os.environ.get("DQ_OUT") or HERE / "out08"); OUT.mkdir(parents=True, exist_ok=True)
os.environ["DART_API_KEY"] = ""                    # 키를 읽지 않는다(네트워크 함수는 부르지 않는다)
os.chdir(ROOT); sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import stage3_fundamental_momentum_v2_6 as S3       # noqa: E402

NON = "dart_NonOperatingProfitLoss"
OLD_WORDS = ("profitlossfromoperatingactivities", "operatingincomeloss", "operatingprofitloss")     # HEAD 56045fa 의 낱말(소문자)
EXACT = ("dart_OperatingIncomeLoss", "ifrs-full_ProfitLossFromOperatingActivities", "ifrs_ProfitLossFromOperatingActivities")
NAMES = ("영업이익", "영업손실", "영업이익(손실)", "영업손익")
REPRT = {"11013": "Q1", "11012": "H1", "11014": "Q3", "11011": "Y"}


def id_old(a): return any(w in a.lower() for w in OLD_WORDS)
def id_exact(a): return a in EXACT                                                  # 안 1: 정확 일치
def id_skip_non(a): return "nonoperating" not in a.lower() and id_old(a)            # 안 2: NonOperating 만 뺌


def find(items, id_ok):
    """find_operating_profit 과 같은 순서(id → 이름 정확 → 이름 일부) — id 규칙만 바꿔 끼운다."""
    rows = [i for i in items or [] if S3._is_is_like(i)]
    for i in rows:
        if id_ok(i.get("account_id") or ""): return i
    for i in rows:
        if (i.get("account_nm") or "").strip() in NAMES: return i
    for i in rows:
        if any(w in (i.get("account_nm") or "") for w in ("영업이익", "영업손실", "영업손익")): return i
    return None


def cache_responses():
    """운영 재무 캐시의 정상 응답: (api, corp, year, period, fs, items)"""
    for f in glob.glob(str(ROOT / "dart_cache" / "fin" / "*.json")):
        try:
            j = json.load(open(f, encoding="utf-8")); v = j["v"]
        except Exception:
            continue
        if not (isinstance(v, list) and len(v) >= 2 and v[1] == "000" and v[0]): continue
        k = j["k"].split("||"); p = dict(x.split("=", 1) for x in k[1:] if "=" in x)
        yield ("ALL" if "SinglAcntAll" in k[0] else "SINGLE", p["corp_code"], int(p["bsns_year"]), REPRT[p["reprt_code"]], p.get("fs_div"), v[0])


def hist_responses(db=None):
    db = Path(db or ROOT / "research" / "dart_history" / "dart_hist.db")
    if not db.exists(): return
    c = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    for corp, y, r, api, fs, it in c.execute("SELECT corp_code, year, reprt, api, fs, items FROM reports WHERE status='000' AND kept>0"):
        yield (api, corp, int(y), r, fs if api == "ALL" else None, json.loads(it))
    c.close()


def history(): return sqlite3.connect(f"file:{(ROOT / 'history.db').as_posix()}?mode=ro", uri=True)
