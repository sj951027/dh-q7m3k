# -*- coding: utf-8 -*-
"""
cleanup.py — 산출물 보존정책 정리 v2
====================================================
원칙: "백테스트/비교에 필요한 원본"은 영구 보존, "재현 가능한 중간 산출물"만 회전.
영구 삭제가 아니라 _trash/{정리일자}/ 로 '이동'한다(DART 캐시만 예외 — 100% 재현 가능 캐시라 직접 삭제).

영구 보존 (절대 건드리지 않음):
    history.db            ← 모든 점수·관측팩터의 원본 (백테스트의 근간)
    v3_archive/           ← v3 점수의 유일한 영구 기록 (compute_ic·대시보드·텔레그램이 읽음)
    v31a~d_archive/       ← 챌린저의 '그날 얼린' OOS 기록 (실험 감사용)
    docs/                 ← GitHub Pages 대시보드 (filter.html이 docs/latest_*_*.csv를 fetch)
    latest_*_final.csv    ← 루트 최신본 (텔레그램·catalyst가 읽음)
    price_cache/ · sector_cache.json · .env · 코드 일체

회전 (보관일 지난 것만 _trash/ 이동 — 값은 전부 history.db에 이미 적재됨):
    valuation_* / v3_*_final_* / diversified_picks_*   기본 7일   (--days)
    catalyst_*                                         기본 30일  (--catalyst-days)
                                                       └ catalyst_observe --full 재백필 여지 때문에 길게
    archive/YYYYMMDD/  (해당 run이 DB에 있는 날짜만)    기본 14일  (--archive-days)
    snapshots/YYYYMMDD/                                기본 7일   (--snap-days)

직접 삭제 (재현 가능한 캐시 — 필요해지면 자동 재수집됨):
    dart_cache/fin/*.json 중 mtime이 오래된 것          기본 30일  (--dart-days, --no-dart로 끔)
    dart_cache/**/*.tmp.* 잔재                          즉시

부가:
    --backup-db        history.db → backup/history_YYYYMMDD.db.gz (최근 4개 유지)

사용:
    python cleanup.py                # 미리보기 → y/n 확인 후 실행
    python cleanup.py --yes          # 확인 없이 바로
    python cleanup.py --dry-run      # 미리보기만
    python cleanup.py --yes --backup-db    # 정리 + DB 백업 (주 1회 권장)
    python cleanup.py --empty-trash  # _trash/ 통째로 영구 삭제
"""
import argparse
import datetime as dt
import glob
import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRASH = HERE / "_trash"
DATE_RE = re.compile(r"(\d{8})")

# 루트 회전 대상: (glob 패턴, 보관일 키)
ROOT_PATTERNS = [
    ("valuation_kospi_*.csv", "days"),
    ("valuation_kosdaq_*.csv", "days"),
    ("v3_kospi_final_*.csv", "days"),
    ("v3_kosdaq_final_*.csv", "days"),
    ("diversified_picks_*.csv", "days"),
    ("large_universe_*.csv", "days"),              # 대형 트랙 1단계 산출 (DB 적재됨 → 7일)
    ("catalyst_kospi_*.csv", "catalyst_days"),
    ("catalyst_kosdaq_*.csv", "catalyst_days"),
    ("catalyst_large_*.csv", "catalyst_days"),     # 대형 자사주 스캔 (large_final 반영 → 30일)
]

# 이중 안전장치: 어떤 경우에도 건드리면 안 되는 이름/디렉터리
PROTECT_NAMES = {
    "latest_kospi_final.csv", "latest_kosdaq_final.csv",
    "history.db", "sector_cache.json", ".env",
}
PROTECT_DIR_PARTS = {"v3_archive", "docs", "price_cache", "_trash", "backup",
                     "v31a_archive", "v31b_archive", "v31c_archive", "v31d_archive"}


def _file_date(name):
    m = DATE_RE.search(name)
    if not m:
        return None
    try:
        return dt.datetime.strptime(m.group(1), "%Y%m%d").date()
    except ValueError:
        return None


def _size_mb(paths):
    total = 0
    for p in paths:
        if p.is_dir():
            total += sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
        elif p.is_file():
            total += p.stat().st_size
    return total / 1048576


def db_run_ids():
    """history.db의 stage3_final에 존재하는 run_id 집합. DB 없으면 빈 집합."""
    db = HERE / "history.db"
    if not db.exists():
        return set()
    try:
        con = sqlite3.connect(db)
        rows = con.execute("SELECT DISTINCT run_id FROM stage3_final").fetchall()
        con.close()
        return {str(r[0]) for r in rows}
    except Exception:
        return set()


def collect_root(args):
    """루트 CSV 회전 대상 (path, date) 리스트."""
    targets = []
    for pat, key in ROOT_PATTERNS:
        keep = getattr(args, key)
        cutoff = dt.date.today() - dt.timedelta(days=keep)
        for p in glob.glob(str(HERE / pat)):
            path = Path(p)
            if path.name in PROTECT_NAMES:
                continue
            if PROTECT_DIR_PARTS & set(path.parts):
                continue
            d = _file_date(path.name)
            if d is None or d >= cutoff:
                continue
            targets.append((path, d))
    return sorted(targets, key=lambda x: x[1])


def collect_date_dirs(base_name, keep_days, require_db=False, runs=None):
    """archive/ 또는 snapshots/ 의 날짜 폴더 회전 대상."""
    base = HERE / base_name
    if not base.exists():
        return [], []
    cutoff = dt.date.today() - dt.timedelta(days=keep_days)
    targets, held = [], []
    for child in sorted(base.iterdir()):
        if not child.is_dir():
            continue
        d = _file_date(child.name)
        if d is None or d >= cutoff:
            continue
        if require_db and runs is not None and child.name not in runs:
            held.append(child)          # DB에 없는 run → 유일본일 수 있어 보류
            continue
        targets.append((child, d))
    return targets, held


def collect_dart(args):
    """dart_cache/fin 의 오래된 캐시 + tmp 잔재."""
    base = HERE / "dart_cache"
    old, tmps = [], []
    if args.no_dart or not base.exists():
        return old, tmps
    cutoff = dt.datetime.now().timestamp() - args.dart_days * 86400
    fin = base / "fin"
    if fin.exists():
        for p in fin.glob("*.json"):
            try:
                if p.stat().st_mtime < cutoff:
                    old.append(p)
            except OSError:
                pass
    for p in base.rglob("*.tmp.*"):
        tmps.append(p)
    return old, tmps


def _load_dotenv_backup_keys():
    """(2026-08-30) .env 의 BACKUP_DIR/BACKUP_OHLCV/OHLCV_DB 를 os.environ 에 반영.
    cleanup.py 는 .bat 에서 단독 프로세스로 실행돼 .env 가 자동 로드되지 않았음(실측:
    .env 에 BACKUP_DIR=OneDrive 지정돼 있었지만 백업이 로컬 backup/ 에 쌓임).
    이미 설정된 실제 환경변수가 있으면 그것이 우선. 실패는 비치명(로컬 backup/ 폴백)."""
    envf = HERE / ".env"
    if not envf.exists():
        return
    try:
        for line in envf.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip(); v = v.strip().strip('"').strip("'")
            if k in ("BACKUP_DIR", "BACKUP_OHLCV", "OHLCV_DB") and k not in os.environ:
                os.environ[k] = v
    except Exception:
        pass


BACKUP_STATUS = HERE / "logs" / "backup_status.json"   # 지난 백업 결과 — 텔레그램이 다음 배치에서 읽는다(백업은 알림 뒤에 돈다)
BACKUP_FAILED = []                                      # 이번 실행에서 실패한 백업 이름
PART_KEEP_S = 12 * 3600                                 # 백업 폴더의 .part 가 이보다 오래됐으면 지난 실행이 남긴 것으로 본다(초)
BACKUP_WAIT_S = 60                                      # DB 가 다른 프로그램의 쓰기로 잠겨 있을 때 기다리는 상한(초) — 넘으면 실패로 친다


def _sha(fh):
    h = hashlib.sha256()
    for b in iter(lambda: fh.read(1 << 20), b""):
        h.update(b)
    return h.hexdigest()


def verified_backup(src, out, must_have):
    """[이슈 #18-3] 열리는 것이 확인된 백업만 out 이름으로 남긴다. 확인에 실패하면 예외 — 만들던 것만 지우고 앞 백업은 그대로.
    ① SQLite 백업 기능으로 사본(쓰기 중이어도 어긋나지 않음) ② 사본에 quick_check · must_have 표에 행이 있는지
    ③ 압축 → 다시 풀어 사본과 지문(sha256) 대조 — 지문이 같으면 ②의 결과가 푼 파일에도 그대로 성립한다
    ④ 백업 폴더에 .part 로 옮겨 지문 재확인 → 이름 바꾸기. ①~③ 은 이 PC 임시 폴더에서 한다(동기화 폴더에 중간 파일을 안 남김)."""
    part = out.with_name(out.name + ".part")
    for old in Path(tempfile.gettempdir()).glob("dh_backup_*"):       # 도중에 꺼진 지난 실행이 남긴 사본(하루 넘은 것만)
        try:
            if time.time() - old.stat().st_mtime > 86400:
                shutil.rmtree(old, ignore_errors=True)
        except OSError:
            pass
    tmpd = Path(tempfile.mkdtemp(prefix="dh_backup_"))
    try:
        snap, gz = tmpd / "snap.db", tmpd / "snap.db.gz"
        s = sqlite3.connect(f"{Path(src).resolve().as_uri()}?mode=ro", uri=True)
        d = sqlite3.connect(snap)
        until = time.monotonic() + BACKUP_WAIT_S

        def waiting(status, remaining, total):          # 잠겨 있으면 backup() 은 끝없이 다시 해 본다 → 상한에서 멈춘다
            if time.monotonic() > until and status != sqlite3.SQLITE_DONE:
                raise TimeoutError(f"DB 가 {BACKUP_WAIT_S}초 넘게 잠겨 있음")
        try:
            s.backup(d, progress=waiting)
        finally:
            d.close(); s.close()
        c = sqlite3.connect(snap)
        try:
            r = c.execute("PRAGMA quick_check(1)").fetchone()[0]
            if r != "ok":
                raise RuntimeError(f"quick_check: {str(r)[:80]}")
            if not c.execute(f"SELECT 1 FROM {must_have} LIMIT 1").fetchone():
                raise RuntimeError(f"{must_have} 표가 비어 있음")
        finally:
            c.close()
        with open(snap, "rb") as f_in, gzip.open(gz, "wb", compresslevel=6) as f_out:
            shutil.copyfileobj(f_in, f_out, 1 << 20)
        with open(snap, "rb") as a, gzip.open(gz, "rb") as b:
            if _sha(a) != _sha(b):
                raise RuntimeError("압축을 푼 내용이 사본과 다름")
        shutil.copyfile(gz, part)
        with open(gz, "rb") as a, open(part, "rb") as b:
            if _sha(a) != _sha(b):
                raise RuntimeError("백업 폴더에 쓴 내용이 다름")
        for k in range(5):                              # 동기화 프로그램이 잠깐 잡고 있으면 조금 뒤 다시
            try:
                os.replace(part, out)
                break
            except PermissionError:
                if k == 4:
                    raise
                time.sleep(2)
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass


def _prune(paths, keep):
    """오래된 백업 지우기. 새 백업이 확인된 뒤에만 부른다. 못 지워도 백업 실패가 아니다(다음에 다시)."""
    for p in paths[:-keep]:
        try:
            p.unlink()
            print(f"   🗑  오래된 백업 삭제: {p.name}")
        except OSError as e:
            print(f"   ℹ️  오래된 백업을 못 지움(다음에 다시): {p.name} — {type(e).__name__}")


def _sweep_parts(bdir):
    """[P58] 옮기는 도중 강제로 꺼졌거나 다른 프로그램이 잡고 있어 백업 폴더에 남은 중간 파일(.part)을 치운다. 확인을 마치지 못한
    파일이라 백업으로 쓸 수 없다. verified_backup 이 만드는 이름만, 12시간 넘은 것만(지금 쓰는 중인 것은 건드리지 않되 다음 날 배치에서는
    치워지게). 못 지워도 백업 실패가 아니다(다음에 다시)."""
    try:
        parts = sorted(p for pat in ("history_*.db.gz.part", "ohlcv_full_*.db.gz.part") for p in bdir.glob(pat))
    except OSError:                                     # 폴더 읽기가 잠깐 실패해도 백업은 해 본다
        return
    for p in parts:
        try:
            if time.time() - p.stat().st_mtime > PART_KEEP_S:
                p.unlink()
                print(f"   🗑  남은 중간 파일 삭제: {p.name}")
        except OSError as e:
            print(f"   ℹ️  남은 중간 파일을 못 지움(다음에 다시): {p.name} — {type(e).__name__}")


def _note_backup(ok):
    """백업 결과를 남긴다(못 써도 비치명). 시작할 때 ok=False 로 먼저 적어, 도중에 꺼지면 실패로 남게 한다."""
    try:
        BACKUP_STATUS.parent.mkdir(exist_ok=True)
        BACKUP_STATUS.write_text(json.dumps({"ok": bool(ok), "at": f"{dt.datetime.now():%Y%m%d_%H%M}", "failed": BACKUP_FAILED}), encoding="utf-8")
    except Exception as e:
        print(f"   ⚠️  백업 결과 파일을 못 씀(비치명): {type(e).__name__}")


def backup_db(keep=4, min_gap_days=7, ohlcv_gap_days=7):
    """history.db gzip 백업 + ohlcv 재생성불가 테이블 덤프. 매일 호출해도 안전 —
    최신 백업이 min_gap_days 이내면 건너뜀(주 1회 유지). keep=4 → 약 한 달치 보존.
    (2026-07-11: .bat 매일 호출용 가드 + BACKUP_DIR 환경변수 지원 — .env 에
     BACKUP_DIR=OneDrive 등 동기화 폴더를 지정하면 오프사이트 백업이 자동화됨.)
    [2026-10-18] 배치가 --backup-gap 1 --backup-keep 10 으로 불러 history.db 는 **매일**(최대 하루 손실), ohlcv 전체 사본은
    ohlcv_gap_days(7)로 **주 1회 그대로**(수백 MB 라 매일은 과함 — 시세는 다시 받을 수 있다)."""
    _load_dotenv_backup_keys()
    src = HERE / "history.db"
    if not src.exists():
        print("   ⚠️  history.db 없음 — 백업 생략")
        BACKUP_FAILED.append("history")
        _note_backup(False)
        return
    bdir = Path(os.environ.get("BACKUP_DIR", "").strip() or (HERE / "backup"))
    bdir.mkdir(parents=True, exist_ok=True)
    _sweep_parts(bdir)                                  # 백업을 건너뛰는 날에도 치운다
    olds = sorted(bdir.glob("history_*.db.gz"))
    if olds:
        try:
            last = dt.datetime.strptime(olds[-1].stem.split("_")[1].split(".")[0], "%Y%m%d").date()
            if (dt.date.today() - last).days < min_gap_days:
                print(f"   ⏭  DB 백업 건너뜀 — 최신 백업 {last} ({min_gap_days}일 이내)")
                return
        except Exception:
            pass  # 이름 파싱 실패 시 안전하게 백업 진행
    out = bdir / f"history_{dt.date.today():%Y%m%d}.db.gz"
    _note_backup(False)                                 # 끝까지 가면 맨 아래에서 덮어쓴다
    try:
        verified_backup(src, out, "stage3_final")
        print(f"   💾 DB 백업: {out.name} ({out.stat().st_size/1048576:.1f} MB) · 열림 확인")
        _prune(sorted(bdir.glob("history_*.db.gz")), keep)
    except Exception as e:
        BACKUP_FAILED.append("history")
        print(f"   ⚠️  DB 백업 실패 — 앞 백업은 그대로 둠: {type(e).__name__}: {str(e)[:120]}")
    mode = os.environ.get("BACKUP_OHLCV", "full").strip().lower()
    # [2026-10-18] ohlcv 전체 사본은 따로 주 1회 가드(history 가 매일이 돼도 여기는 그대로)
    olds_o = sorted(bdir.glob(f"ohlcv_{mode}_*.db.gz")) if mode in ("full", "core") else []
    if olds_o:   # full·core 둘 다 주 1회 가드(검토 9)
        try:
            last_o = dt.datetime.strptime(olds_o[-1].stem.split("_")[2].split(".")[0], "%Y%m%d").date()
            if (dt.date.today() - last_o).days < ohlcv_gap_days:
                print(f"   ⏭  ohlcv {mode} 백업 건너뜀 — 최신 {last_o} ({ohlcv_gap_days}일 이내)")
                mode = "skip"
        except Exception:
            pass
    if mode == "full":
        backup_ohlcv_full(bdir, keep=2)   # 전체 사본(주 1회, ~수백MB) — 복원 최단
    elif mode == "core":
        backup_ohlcv_core(bdir, keep=keep)  # 재생성불가 테이블만(몇 MB) — 경량
    elif mode not in ("off", "skip"):
        BACKUP_FAILED.append("ohlcv")
        print(f"   ⚠️  BACKUP_OHLCV 값을 모름({mode}) — full/core/off 가운데 하나여야 함. 시세 DB 백업 안 함")
    # "off" 면 생략
    _note_backup(not BACKUP_FAILED)


def backup_ohlcv_full(bdir, keep=2):
    """ohlcv.db 전체를 sqlite 백업 API 로 정합하게 복제 후 gzip (2026-07-11).
    ⚠️ 단순 파일복사는 쓰기 중이면 malformed 사본이 나올 수 있음(실측) —
    Connection.backup() 은 페이지 단위 정합 복제라 안전. keep=2(용량 고려). 열림 확인은 verified_backup."""
    ohlcv = Path(os.environ.get("OHLCV_DB", "").strip()
                 or (HERE / ".." / "dh-q7m3k-data" / "ohlcv.db"))
    if not ohlcv.exists():
        BACKUP_FAILED.append("ohlcv")
        print(f"   ⚠️  ohlcv.db 없음({ohlcv}) — 전체 백업 생략")
        return
    out = bdir / f"ohlcv_full_{dt.date.today():%Y%m%d}.db.gz"
    try:
        verified_backup(ohlcv, out, "daily_ohlcv")
        print(f"   💾 ohlcv 전체 백업: {out.name} ({out.stat().st_size/1048576:.1f} MB) · 열림 확인")
        _prune(sorted(bdir.glob("ohlcv_full_*.db.gz")), keep)
    except Exception as e:
        BACKUP_FAILED.append("ohlcv")
        print(f"   ⚠️  ohlcv 전체 백업 실패(비치명) — 앞 백업은 그대로 둠: {e}")


def backup_ohlcv_core(bdir, keep=4):
    """ohlcv.db 중 '재생성 불가' 테이블만 작은 sqlite 로 덤프 후 gzip (2026-07-11, §26-5).
    시세(daily_ohlcv)는 FDR 로 재생성 가능해 제외 — 아래 테이블은 소실 시 복구 불가:
      daily_flows(KIS 30일 윈도)·short_flows·valuation_daily(CSV 7일 회전)·
      universe_events·market_daily. 몇 MB 수준이라 부담 없음. 없는 테이블은 건너뜀."""
    ohlcv = Path(os.environ.get("OHLCV_DB", "").strip()
                 or (HERE / ".." / "dh-q7m3k-data" / "ohlcv.db"))
    if not ohlcv.exists():
        BACKUP_FAILED.append("ohlcv")
        print(f"   ⚠️  ohlcv.db 없음({ohlcv}) — 핵심테이블 백업 생략")
        return
    import sqlite3
    tables = ["daily_flows", "short_flows", "valuation_daily",
              "universe_events", "market_daily"]
    tmp = bdir / f"_t_ohlcv_core_{dt.date.today():%Y%m%d}.db"
    out = bdir / f"ohlcv_core_{dt.date.today():%Y%m%d}.db.gz"
    try:
        if tmp.exists():
            tmp.unlink()
        dst = sqlite3.connect(tmp)
        dst.execute("ATTACH DATABASE ? AS src", (str(ohlcv),))
        copied = []
        for t in tables:
            try:
                row = dst.execute(
                    "SELECT 1 FROM src.sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()
                if not row:
                    continue
                dst.execute(f"CREATE TABLE {t} AS SELECT * FROM src.{t}")
                copied.append(t)
            except Exception as te:  # 손상 테이블 하나가 전체 덤프를 못 막게(테이블별 내성)
                dst.execute(f"DROP TABLE IF EXISTS {t}")
                print(f"   ⚠️  {t} 덤프 실패 건너뜀: {te}")
        dst.commit()
        dst.close()
        if not copied:
            tmp.unlink()
            BACKUP_FAILED.append("ohlcv")
            print("   ⚠️  ohlcv 핵심테이블 없음 — 덤프 생략")
            return
        with open(tmp, "rb") as f_in, gzip.open(out, "wb", compresslevel=6) as f_out:
            shutil.copyfileobj(f_in, f_out)
        tmp.unlink()
        print(f"   💾 ohlcv 핵심 백업: {out.name} ({out.stat().st_size/1048576:.1f} MB, "
              f"{len(copied)}테이블: {','.join(copied)})")
        olds = sorted(bdir.glob("ohlcv_core_*.db.gz"))
        for p in olds[:-keep]:
            p.unlink()
            print(f"   🗑  오래된 백업 삭제: {p.name}")
    except Exception as e:
        BACKUP_FAILED.append("ohlcv")
        print(f"   ⚠️  ohlcv 핵심 백업 실패(비치명): {e}")
        try:
            dst.close(); tmp.unlink(missing_ok=True)
        except (OSError, NameError, sqlite3.Error):
            pass


def empty_trash():
    if not TRASH.exists():
        print("_trash/ 가 없습니다. 비울 것 없음.")
        return
    n = sum(1 for _ in TRASH.rglob("*") if _.is_file())
    shutil.rmtree(TRASH)
    print(f"_trash/ 영구 삭제 완료 (파일 {n}개).")


def move_to_trash(path, sub=""):
    dest_dir = TRASH / dt.date.today().strftime("%Y%m%d") / sub
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / path.name
    if target.exists():
        target = dest_dir / f"{path.stem}_{dt.datetime.now():%H%M%S}{path.suffix}"
    shutil.move(str(path), str(target))


def main():
    ap = argparse.ArgumentParser(description="산출물 보존정책 정리 v2")
    ap.add_argument("--days", type=int, default=7, help="루트 CSV 보관일 (기본 7)")
    ap.add_argument("--catalyst-days", type=int, default=30, help="catalyst CSV 보관일 (기본 30)")
    ap.add_argument("--archive-days", type=int, default=14, help="archive/날짜 보관일 (기본 14)")
    ap.add_argument("--snap-days", type=int, default=7, help="snapshots/날짜 보관일 (기본 7)")
    ap.add_argument("--dart-days", type=int, default=30, help="DART fin 캐시 보관일 (기본 30)")
    ap.add_argument("--no-dart", action="store_true", help="DART 캐시 정리 건너뜀")
    ap.add_argument("--backup-db", action="store_true", help="history.db gzip 백업 (최근 4개 유지)")
    ap.add_argument("--backup-gap", type=int, default=7, help="[2026-10-18] history.db 백업 최소 간격(일), 배치는 1")
    ap.add_argument("--backup-keep", type=int, default=4, help="[2026-10-18] history.db 백업 보존 개수, 배치는 10")
    ap.add_argument("--yes", action="store_true", help="확인 없이 바로 실행")
    ap.add_argument("--dry-run", action="store_true", help="미리보기만")
    ap.add_argument("--empty-trash", action="store_true", help="_trash/ 영구 삭제")
    args = ap.parse_args()

    if args.empty_trash:
        empty_trash()
        return

    if args.backup_db and not args.dry_run:
        try:
            backup_db(keep=args.backup_keep, min_gap_days=args.backup_gap)
        except Exception as e:                          # 백업 폴더를 못 여는 날(동기화 드라이브가 안 붙음 등) — 정리는 계속, 다음 알림에 실패 줄
            BACKUP_FAILED.append("folder")
            print(f"   ⚠️  백업 폴더를 쓸 수 없음 — 백업 없이 정리만: {type(e).__name__}")
            _note_backup(False)

    runs = db_run_ids()
    root_t = collect_root(args)
    arch_t, arch_held = collect_date_dirs("archive", args.archive_days,
                                          require_db=True, runs=runs)
    snap_t, _ = collect_date_dirs("snapshots", args.snap_days)
    dart_old, dart_tmp = collect_dart(args)

    print("\n보존 정책: history.db / v3_archive / v31*_archive / docs / latest_* / price_cache = 영구")
    print(f"회전 기준: 루트CSV {args.days}일 · catalyst {args.catalyst_days}일 · "
          f"archive {args.archive_days}일 · snapshots {args.snap_days}일 · DART캐시 {args.dart_days}일\n")

    if arch_held:
        print(f"⏸  보류(이동 안 함): DB(stage3_final)에 run_id가 없는 archive 날짜 "
              f"{[d.name for d in arch_held]} — 유일본일 수 있음\n")

    groups = [
        ("루트 CSV", [p for p, _ in root_t], "root"),
        ("archive/날짜 폴더", [p for p, _ in arch_t], "archive"),
        ("snapshots/날짜 폴더", [p for p, _ in snap_t], "snapshots"),
    ]
    any_work = False
    for label, items, _ in groups:
        if items:
            any_work = True
            print(f"이동 대상 — {label}: {len(items)}개 ({_size_mb(items):.1f} MB)")
            for p in items[:8]:
                print(f"   {p.relative_to(HERE)}")
            if len(items) > 8:
                print(f"   … 외 {len(items)-8}개")
    if dart_old or dart_tmp:
        any_work = True
        print(f"직접 삭제 — DART 캐시: 오래된 {len(dart_old)}개 ({_size_mb(dart_old):.1f} MB)"
              f" + tmp 잔재 {len(dart_tmp)}개")

    if not any_work:
        print("정리할 것이 없습니다. 깨끗합니다.")
        return

    if args.dry_run:
        print("\n[dry-run] 실제로는 아무것도 옮기지/지우지 않았습니다.")
        return

    if not args.yes:
        ans = input("\n위 항목을 정리할까요? (y/n) ").strip().lower()
        if ans != "y":
            print("취소했습니다.")
            return

    for p, _ in root_t:
        move_to_trash(p)
    for p, _ in arch_t:
        move_to_trash(p, sub="archive")
    for p, _ in snap_t:
        move_to_trash(p, sub="snapshots")
    deleted = 0
    for p in dart_old + dart_tmp:
        try:
            p.unlink()
            deleted += 1
        except OSError:
            pass

    print(f"\n완료: _trash/ 이동 {len(root_t)+len(arch_t)+len(snap_t)}건, "
          f"DART 캐시 삭제 {deleted}건.")
    print("되돌리기: _trash/ 에서 도로 꺼내면 됨. 완전 비우기: python cleanup.py --empty-trash")


if __name__ == "__main__":
    main()
    sys.exit(1 if BACKUP_FAILED else 0)
