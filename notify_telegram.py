#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
notify_telegram.py — 스크리너 완료 후 텔레그램으로 결과 알림
=============================================================
push가 끝난 뒤, 텔레그램으로 "완료 + 점수 적중도(IC) + TOP3 + 링크"를 보낸다.
PC/폰 어디서든 텔레그램 알림의 링크를 누르면 웹 대시보드로 바로 이동.

키(.env 에 두 줄):
    TELEGRAM_BOT_TOKEN=...
    TELEGRAM_CHAT_ID=...

토큰이 없으면 조용히 건너뛴다(에러 아님). 전송 실패해도 전체 작업은 계속.

단독 테스트:  python notify_telegram.py
"""

import html
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _esc(s):
    """[이슈 #17-2] 경고 글의 < > & 를 텔레그램 HTML 용으로 바꾼다 — 낱개 '<' 하나로 알림 전체가 400 으로 거절될 수 있다."""
    return html.escape(str(s), quote=False)


_TAG = re.compile(r"</?(?:b|i|u|s|a|pre|code|strong|em)(?:\s[^<>]*)?>")


def _plain(msg):
    """HTML 글 → 일반 글자(우리가 쓰는 태그만 떼고 &lt; 등을 되돌림). 텔레그램 길이 한도(4096) 안쪽으로 자른다."""
    return html.unescape(_TAG.sub("", str(msg)))[:4000]


# 대시보드/필터 주소 (네 GitHub Pages)
DASHBOARD_URL = "https://sj951027.github.io/dh-q7m3k/"
FILTER_URL = "https://sj951027.github.io/dh-q7m3k/filter.html"
# 대형 가치 트랙 관측 리포트 — 메인/필터 어디에도 링크하지 않는 비공개 경로(검증 전 관측 전용)
LARGE_OBS_URL = "https://sj951027.github.io/dh-q7m3k/_large_obs.html"
# [2026-08-09] v31g 링크 제거 — §11 첫 판정 기각(VERDICT_20260809.md). 페이지 파일은 보존.
# 저변동 트랙 lv_b 테스트 페이지 — 메인/필터 미링크 비공개 경로(검증 전 관측 전용)
LOWVOL_URL = "https://sj951027.github.io/dh-q7m3k/lowvol.html"
# 전체종목 트랙 wu_a 테스트 페이지 — 메인/필터 미링크 비공개 경로(검증 전 관측 전용)
WU_URL = "https://sj951027.github.io/dh-q7m3k/wu.html"
# 모멘텀 대조 모델 mom_a 테스트 페이지 — 메인/필터 미링크 비공개 경로(검증 전 관측 전용)
MOM_URL = "https://sj951027.github.io/dh-q7m3k/mom.html"
# 조용한 강자 qs_a 테스트 페이지 — 메인/필터 미링크 비공개 경로(검증 전 관측 전용)
#   2026-07-29 PREREGISTER_qs.md §6 개정으로 노출 허용(점수·판정 불변)
QS_URL = "https://sj951027.github.io/dh-q7m3k/qs.html"
# 대형 트랙 테스트 모델 ls_t1 점수 페이지 — 메인/필터 미링크 비공개 경로(테스트·검증 전)
LARGE_TEST_URL = "https://sj951027.github.io/dh-q7m3k/_large_test.html"
# 전 트랙 모델 리더보드 상세(§11 판정 + h1~h20 관측) — 2026-07-25 추가
LEADERBOARD_URL = "https://sj951027.github.io/dh-q7m3k/leaderboard.html"

TOP_N = 3   # 버킷별로 보여줄 상위 후보 수

# 버킷 → 표시 라벨 (정렬키가 '점수'가 아니라 '등급'임을 메시지에서 드러냄)
BUCKET_LABEL = {
    "BUY":  "🅰️ BUY · 매수후보",
    "WAIT": "🅱️ WAIT · 대기",
    "REF":  "▫️ 참고후보",
}


def _latest_v3(mkt):
    """v3_archive 에서 가장 최근 v3_{mkt}_*.csv 경로."""
    import glob
    files = sorted(glob.glob(str(HERE / "v3_archive" / f"v3_{mkt}_*.csv")))
    return files[-1] if files else None


def _picks_by_bucket(mkt, per_bucket=TOP_N):
    """버킷별 후보를 {bucket: [(이름, 점수, 등급), ...]} 로 반환.

    BUY / WAIT 버킷을 '각각' final_score_v3 내림차순으로 per_bucket개까지 담는다.
    (버킷 간 점수를 섞지 않으므로 '점수는 높은데 순위는 낮은' 오해가 사라진다.)
    OBSERVE/WATCH/EXCLUDE 는 절대 후보로 올리지 않음.

    v3 결과가 없거나 bucket 컬럼이 없으면 폴백을 'REF'(참고) 그룹 하나로 반환.
      폴백: latest_*_final.csv + 안전필터(이중적자·밸류트랩·주의·위험 제외).
    """
    import pandas as pd
    # 1) v3 우선 — 버킷별로 분리
    vf = _latest_v3(mkt)
    if vf:
        try:
            df = pd.read_csv(vf)
            df["final_score_v3"] = pd.to_numeric(df["final_score_v3"], errors="coerce")
            df = df.dropna(subset=["final_score_v3"])
            if "bucket" in df.columns:
                out = {}
                for bk in ["BUY", "WAIT"]:           # 표시 순서: BUY 먼저
                    part = df[df["bucket"] == bk].sort_values(
                        "final_score_v3", ascending=False).head(per_bucket)
                    rows = [(str(r["name"]), float(r["final_score_v3"]),
                             str(r.get("grade", ""))) for _, r in part.iterrows()]
                    if rows:
                        out[bk] = rows
                return out   # 둘 다 비면 {} (=오늘 후보 없음)
            # bucket 컬럼이 없는 옛 v3 파일이면 메인후보만 참고그룹으로
            if "main_candidate" in df.columns:
                df = df[df["main_candidate"] == True]  # noqa: E712
            df = df.sort_values("final_score_v3", ascending=False).head(per_bucket)
            rows = [(str(r["name"]), float(r["final_score_v3"]), str(r.get("grade", "")))
                    for _, r in df.iterrows()]
            return {"REF": rows} if rows else {}
        except Exception:
            pass
    # 2) 폴백: v2.6 final + 안전 필터 → 참고그룹
    try:
        df = pd.read_csv(HERE / f"latest_{mkt}_final.csv")
        if "ocf_pattern" in df.columns:
            df = df[~df["ocf_pattern"].isin(["이중적자", "밸류트랩의심"])]
        if "risk_level" in df.columns:
            df = df[~df["risk_level"].isin(["주의", "위험"])]
        df["final_score"] = pd.to_numeric(df["final_score"], errors="coerce")
        df = df.dropna(subset=["final_score"]).sort_values(
            "final_score", ascending=False).head(per_bucket)
        rows = [(str(r["name"]), float(r["final_score"]), "") for _, r in df.iterrows()]
        return {"REF": rows} if rows else {}
    except Exception:
        return {}


def _ic_line():
    """교정된 v3_ic_summary.json 에서 검증 IC 한 줄(표본 크기 포함, 정직하게)."""
    p = HERE / "docs" / "v3_ic_summary.json"
    if not p.exists():
        return "📊 검증 IC: 데이터 쌓는 중 (v3_backtest.py 미실행)"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        rows = d.get("new_final_score_v3") or []
        runs = d.get("active_runs") or []
        if not rows:
            return "📊 검증 IC: 데이터 쌓는 중"
        row = sorted(rows, key=lambda r: r.get("horizon", 0))[-1]  # 가장 긴 horizon
        ic, h, ndays = row.get("mean_IC"), row.get("horizon"), len(runs)
        if ic is None:
            return "📊 검증 IC: 데이터 쌓는 중"
        # §11: 1차 판정은 OOS 40거래일·h=20d. 그 전엔 단기·소표본이라 '관측중'으로만 표기
        #  (양호/약함 단정 금지 — 노이즈를 신호로 오인하지 않도록).
        PRELIM_DAYS = 40
        if ndays < PRELIM_DAYS:
            return (f"📊 검증 IC(v3, +{h}일) <b>{ic:+.3f}</b>\n"
                    f"   관측중(판정 전) · {ndays}/{PRELIM_DAYS}거래일 · 참고용")
        verdict = "양호" if ic > 0.02 else ("중립" if ic > -0.02 else "약함")
        return (f"📊 검증 IC(v3, +{h}일) <b>{ic:+.3f}</b>\n"
                f"   {verdict} · {ndays}거래일")
    except Exception:
        return "📊 검증 IC: 데이터 쌓는 중"


def _model_status_lines():
    """docs/leaderboard.json → 트랙별 선두 모델 현황(§11 정직 표기: n·CI·노이즈 라벨).
    2026-07-17: 종목 top3 나열(_picks_by_bucket) 대신 이걸 본문으로 사용(사용자 결정).
    데이터는 파이프라인 2.91단계(leaderboard.py)가 매일 갱신. 없거나 깨지면 비치명 스킵."""
    p = HERE / "docs" / "leaderboard.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("status") != "ok" or not d.get("models"):
            return ["📊 모델 현황: 리더보드 갱신 대기중(leaderboard.py)"]
        min_oos = d.get("min_oos", 40)
        by_track = {}
        for m in d["models"]:
            by_track.setdefault(m["track"], []).append(m)

        def metric(m):
            h20, h5 = m.get("h20") or {}, m.get("h5") or {}
            if h20.get("ic") is not None:
                return "h20", h20
            if h5.get("ic") is not None:
                return "h5", h5
            return None, None

        # 표시용 '계열' 분리: mom_* 은 lowvol 테이블을 빌려 쓰지만 정체성이 달라 따로 보여줌.
        FAMILY = [("v3", "🔵", "과매도 v3"), ("lowvol", "🟢", "저변동"),
                  ("mom", "🟠", "모멘텀"), ("wu", "🟣", "전체종목"),
                  ("large", "🏛️", "대형 가치(판정 60~120d)")]
        by_fam = {}
        for ms in by_track.values():
            for m in ms:
                fam = "mom" if str(m["model"]).startswith("mom") else m["track"]
                by_fam.setdefault(fam, []).append(m)

        def bar(oos):
            k = max(0, min(8, round(8 * oos / min_oos)))
            return "▓" * k + "░" * (8 - k)

        # 2026-08-12 사용자 결정: 선두 모델의 최신 run 유니버스 크기 병기.
        #   근거: lv 유니버스가 381→26으로 마르는 걸 표시로 알 수 없었음(8/12 발견).
        #   판정 표본이 얇아지는 걸 실시간 인지하는 용도 — 표시 전용, 실패해도 생략(비치명).
        def uni_size(model):
            try:
                import sqlite3
                con = sqlite3.connect(f"file:{Path(__file__).resolve().parent / 'history.db'}?mode=ro",
                                      uri=True)
                for tbl, mcol in (("v3_scores", "model_id"), ("lowvol_scores", "model_id"),
                                  ("wu_scores", "model_id"), ("large_final", None)):
                    try:
                        if mcol:
                            r = con.execute(
                                f"SELECT COUNT(*) FROM {tbl} WHERE {mcol}=? AND run_id="
                                f"(SELECT MAX(run_id) FROM {tbl} WHERE {mcol}=?)",
                                (model, model)).fetchone()
                            if r and r[0]:
                                con.close(); return r[0]
                        elif model == "ls_t1":
                            r = con.execute("SELECT COUNT(*) FROM large_final WHERE run_id="
                                            "(SELECT MAX(run_id) FROM large_final)").fetchone()
                            if r and r[0]:
                                con.close(); return r[0]
                    except Exception:
                        continue
                con.close()
            except Exception:
                pass
            return None

        # 2026-08-11 사용자 결정: '모델 관측 현황' 헤더 제거 — 제목 아래 리더보드 링크가 그 역할.
        out = []
        for fam, emoji, label in FAMILY:
            ms = by_fam.get(fam)
            if not ms:
                continue
            best, bh, bs = None, None, None
            for m in ms:
                h, s = metric(m)
                if s is None:
                    continue
                if best is None or s["ic"] > bs["ic"]:
                    best, bh, bs = m, h, s
            if best is None:
                m0 = max(ms, key=lambda m: m.get("oos_days", 0))
                u = uni_size(m0["model"])
                u_s = f" · uni {u}" if u else ""
                out.append(f"{emoji} {label} — <b>{m0['model']}</b> 관측 시작 · "
                           f"{bar(m0['oos_days'])} {m0['oos_days']}/{min_oos}일{u_s}")
                continue
            v = best.get("verdict", "노이즈")
            v_s = "" if v == "노이즈" else f" · {v}"
            u = uni_size(best["model"])
            u_s = f" · uni {u}" if u else ""
            out.append(
                f"{emoji} {label} — 선두 <b>{best['model']}</b> · {bar(best['oos_days'])} "
                f"{best['oos_days']}/{min_oos}일 · IC {bs['ic']:+.2f}({bh}·n{bs['n']}){u_s}{v_s}")
        out.append("※ 참고용 · 계열 간 IC 비교 금지 · 상세는 리더보드")
        return out
    except Exception:
        return ["📊 모델 현황: 리더보드 데이터 없음(비치명)"]


# ====================================================================================
# [2026-09-04] 텔레그램 요약 v2 — 리더보드 2안(쉬운 버전)과 같은 순서 (사용자 결정)
#   ① 지금 기준(정본 판정) → ② 돈(최근 1개월 시장대비) → ③ 판정 캘린더(D-day) → ④ 어제와 달라진 것
#   종전 _model_status_lines 는 보존(재활성화 가능). 표시 전용 · 비치명 · 판정/점수 무접촉.
#   버그 교정: 종전은 은퇴 모델(v31a)·h20 없는 모델(px_a, h5 n12)이 'IC 최대'로 선두에 뽑혔음.
# ====================================================================================
# 정본 판정(VERDICT 봉인) — 판정·은퇴 시 갱신(docs/leaderboard_full.html SEALED 맵과 동일하게 유지 — 2026-09-18 첫 화면 교체 후 인라인 맵은 _full 쪽)
SEALED_V2 = {"v30": "유의(8/09 정본)", "lv_b": "기움(8/29 정본)",
             "lv_a": "노이즈(8/29)", "mom_a": "노이즈(8/29)", "sm_a": "노이즈(9/01)",
             "sv_a": "기움(9/13 정본)", "le_a": "노이즈(9/13)", "mom_b": "역작동·은퇴(9/17 정본)", "qs_a": "노이즈(9/17 정본)",
             "px_a": "역작동·유의 아님(10/09 정본)"}
RETIRED_FALLBACK_V2 = {"v31a", "v31b", "v31c", "v31d", "v31f", "v31g",
                       "lv_c", "lv_d", "lv_a3", "lv_short", "hv_a", "wu_a", "wu_b", "mom_b"}   # 구 json 폴백
MONEY_MODELS_V2 = ["v30", "lv_b"]      # ② 돈 줄 대표(+ 판정 캘린더 선두 1개 자동 추가)

# [2026-09-12→09-30] 표시 순서. 9/12~9/29 는 lv_b 운용(첫 줄)이었고, 9/30 부터 사용자가 lv_b 를 운용하지 않는다.
#   live = 실제 운용 모델(빈 값 = 없음 → '← 운용 중' 표시 없음). live 가 있으면 항상 첫 줄, show 는 나머지 순서.
#   판정 라벨(기움/유의)은 그대로 병기한다 — 운용 여부와 §11 판정은 별개다. 아래는 registry 를 못 읽을 때의 폴백.
LIVE_MODEL_V3 = ""                      # 실제 운용 모델(없음)
REF_MODEL_V3 = "v30"                    # 참고(챔피언)
# [2026-09-30] 알림에 보여줄 모델 순서(registry "show"). live 가 비면(운용 모델 없음) '← 운용 중' 표시를 붙이지 않는다.
SHOW_V3 = ["v30", "le_a", "lv_b"]      # 폴백 표시 순서([2026-10-02] le_a 추가 — 사용자 결정)
# [2026-10-02] 성적표 줄에 쓰는 쉬운 말(리더보드 첫 화면과 같은 뜻) · 모델별 목록 페이지(맨 아래 링크).
PLAIN_VERDICT_V3 = {"유의": "효과 확인됨", "기움": "확정 못 함", "노이즈": "차이 없음", "역작동": "반대로 감"}
_PAGES = "https://sj951027.github.io/dh-q7m3k/"
MODEL_PAGE_V3 = {"v30": _PAGES + "filter.html", "lv_b": _PAGES + "lowvol.html", "le_a": _PAGES + "le.html",
                 "sv_a": _PAGES + "sv.html", "px_a": _PAGES + "px.html", "mom_a": _PAGES + "mom.html",
                 "lv_a": _PAGES + "lva.html", "ls_t1": _PAGES + "_large_test.html"}


def _model_names():
    """[2026-10-03] {모델 코드: '이름 코드'} — docs/scoreboard.json 의 이름(성적표 화면과 같은 표기). 못 읽으면 {}."""
    try:
        sb = json.loads((HERE / "docs" / "scoreboard.json").read_text(encoding="utf-8"))
        return {r.get("model"): (r.get("name") or r.get("model")) for r in sb.get("models", []) if r.get("model")}
    except Exception:
        return {}


def _scoreboard_row(mid, row):
    """성적표 한 줄(고정폭). row = docs/scoreboard.json 의 모델 행 또는 None. 순수 함수(tests/test_telegram_scoreboard.py).
    예: 'v30    +3.8%p · 38일 · 효과 확인됨' / 'px_a  결과 대기 · 결론 전'. 숫자는 리더보드 첫 화면과 같은 값."""
    try:
        v = ((row or {}).get("sealed") or {}).get("v")
        if not v:
            v = (SEALED_V2.get(mid) or "").split("(")[0].strip() or None
        plain = PLAIN_VERDICT_V3.get(v, "결론 전")
        fx = (row or {}).get("fix") or {}
        if fx.get("n") and fx.get("exc_mean") is not None:
            return f"{mid:<5} {float(fx['exc_mean']):+5.1f}%p · {int(fx['n'])}일 · {plain}"
        return f"{mid:<5} 결과 대기 · {plain}"
    except Exception:
        return None
MODEL_ICON_V3 = {"lv_b": "🧪", "v30": "🏆"}


def _run_id_v3():
    """표시용 데이터 날짜 = stage3_final 최신 run_id. 실패 시 오늘 날짜(종전 동작)."""
    try:
        import sqlite3
        con = sqlite3.connect(f"file:{HERE / 'history.db'}?mode=ro", uri=True)
        rid = con.execute("SELECT MAX(run_id) FROM stage3_final").fetchone()[0]
        con.close()
        if rid and len(str(rid)) == 8:
            return str(rid)
    except Exception:
        pass
    return datetime.now().strftime("%Y%m%d")


def _date_head_v3():
    """'9/11(금)' — 발송 시각이 아니라 데이터 날짜. 자정 넘김·주말 재실행에서 어긋나던 것 교정."""
    rid = _run_id_v3()
    try:
        d = datetime.strptime(rid, "%Y%m%d")
        return f"{d.month}/{d.day}({'월화수목금토일'[d.weekday()]})"
    except Exception:
        return rid


def _apply_registry():
    """[2026-09-06] docs/models_registry.json(정본 판정·은퇴 단일 소스)이 있으면 위 인라인 상수를 덮어쓴다.
    없거나 깨졌으면 인라인 폴백 그대로(비치명). 표시 전용."""
    global SEALED_V2, RETIRED_FALLBACK_V2, MONEY_MODELS_V2
    try:
        reg = json.loads((HERE / "docs" / "models_registry.json").read_text(encoding="utf-8"))
        ret = set((reg.get("retired") or {}).keys())
        sealed = {k: v.get("short") for k, v in (reg.get("sealed") or {}).items()
                  if v.get("short") and k not in ret}
        if sealed: SEALED_V2 = sealed
        if ret: RETIRED_FALLBACK_V2 = ret
        if reg.get("money"): MONEY_MODELS_V2 = list(reg["money"])
    except Exception:
        pass
    # [2026-09-30] 운용·표시 모델은 따로 읽는다(위 sealed 등에서 예외가 나도 이 부분은 적용되도록).
    try:
        reg = json.loads((HERE / "docs" / "models_registry.json").read_text(encoding="utf-8"))
        _apply_show(reg)
    except Exception:
        pass


def _apply_show(reg):
    """[2026-09-30] live(운용 모델, 빈 값=없음)·reference·show(표시 순서) → LIVE/REF/SHOW. live 가 있으면 항상 첫 줄,
    show 는 나머지 순서(리스트가 아니면 무시, 은퇴 모델 제외). 운용 모델을 바꿀 때는 live 한 줄만 고치면 된다."""
    global LIVE_MODEL_V3, REF_MODEL_V3, SHOW_V3
    if "live" in reg: LIVE_MODEL_V3 = str(reg["live"] or "")
    if reg.get("reference"): REF_MODEL_V3 = str(reg["reference"])
    show = reg.get("show")
    show = [str(x) for x in show if x] if isinstance(show, list) else [REF_MODEL_V3]
    rest = [m for m in show if m != LIVE_MODEL_V3 and m not in RETIRED_FALLBACK_V2]
    SHOW_V3 = ([LIVE_MODEL_V3] if LIVE_MODEL_V3 else []) + rest or [REF_MODEL_V3]


_apply_registry()


def _missed_run_days(hcon, ocon, skip=()):
    """[2026-10-15] 직전 run 과 이번 run 사이에 배치가 안 돈 거래일 목록(YYYYMMDD). 표시 전용.
    사건: 10/14 새벽 Windows 업데이트 재시작 뒤 로그인이 안 된 채라 20:10 배치가 통째로 건너뛰어졌는데(예약 = 로그인 시에만 실행),
    아무 알림이 없어 다음 날에야 알았다. 거래일 = 시세(daily_ohlcv)·코스피 지수(market_daily) 날짜의 합집합
    (배치가 돌면 그 사이 빠진 날 시세도 증분으로 채워진다). skip_dates.txt 에 적어 둔 날은 일부러 건너뛴 날이라 뺀다.
    직전 run 다음 날부터만 보므로 같은 빠진 날은 그다음 배치 한 번에만 알린다."""
    runs = [str(r[0]) for r in hcon.execute("SELECT DISTINCT run_id FROM runs ORDER BY run_id DESC LIMIT 2")]
    if len(runs) < 2:
        return []
    cur, prev = runs[0], runs[1]
    days = {str(r[0]) for r in ocon.execute("SELECT DISTINCT date FROM daily_ohlcv WHERE date>? AND date<?", (prev, cur))}
    try:
        days |= {str(r[0]) for r in ocon.execute(
            "SELECT DISTINCT date FROM market_daily WHERE series='KOSPI' AND date>? AND date<?", (prev, cur))}
    except Exception:
        pass
    return sorted(d for d in days if d not in set(skip))


def _skip_dates():
    p = HERE / "skip_dates.txt"
    try:
        return {ln.strip() for ln in p.read_text(encoding="utf-8-sig").splitlines() if ln.strip()} if p.exists() else set()
    except Exception:
        return set()


def _freshness_warnings():
    """[2026-09-09] 지수(market_daily KOSPI/KOSDAQ)·상장목록 캐시(listing_cache)가 시세(daily_ohlcv) 마지막 날짜보다
    뒤처지면 경고 문자열 목록. 실패 시 빈 목록(비치명). 판정·점수 무관, 텔레그램 표시 전용."""
    import sqlite3, json
    out = []
    px_last = None
    try:
        # [2026-10-15] 배치가 안 돈 거래일(직전 run ~ 이번 run 사이) — 그날 점수·판정 앵커가 영영 빈다
        hc = sqlite3.connect(f"file:{HERE / 'history.db'}?mode=ro", uri=True)
        oc = sqlite3.connect(f"file:{HERE / '..' / 'dh-q7m3k-data' / 'ohlcv.db'}?mode=ro", uri=True)
        missed = _missed_run_days(hc, oc, _skip_dates())
        hc.close(); oc.close()
        if missed:
            out.append(f"⚠️ 배치가 안 돈 거래일: {' · '.join(f'{d[4:6]}/{d[6:]}' for d in missed)} — 그날 점수·판정 앵커 없음"
                       f"(PC 재시작 뒤 로그인 안 됨 등 · 일부러 건너뛴 날이면 skip_dates.txt 에 적기)")
    except Exception:
        pass
    # [2026-10-18] 자료 건강 점검표(data_health.py) — 14갈래(시세·보충표·수급·공매도·대차·신용·PER/PBR·지수·컨센서스·공시·상장 변화·
    #   실적 수집·run)의 뒤처짐·건수 급감을 한 번에. 정상이면 줄 없음. 종전의 지수·수급 두 검사는 이 안에 포함된다(아래 폴백만 남김).
    covered = False
    try:
        import data_health
        out += data_health.telegram_lines()
        covered = True
    except Exception:
        covered = False
    try:
        odb = HERE / ".." / "dh-q7m3k-data" / "ohlcv.db"
        con = sqlite3.connect(f"file:{odb}?mode=ro", uri=True)
        px_last = con.execute("SELECT MAX(date) FROM daily_ohlcv").fetchone()[0]
        idx = dict(con.execute("SELECT series, MAX(date) FROM market_daily GROUP BY series").fetchall())
        con.close()
        stale = [f"{k} {v[4:6]}/{v[6:]}" for k, v in idx.items() if k in ("KOSPI", "KOSDAQ") and v and px_last and v < px_last]
        if stale and not covered:
            out.append(f"⚠️ 지수 시계열 정지: {' · '.join(stale)} (시세 {px_last[4:6]}/{px_last[6:]}) — 돈 표 코스피선 참고만")
    except Exception:
        pass
    try:
        # [2026-09-11] 수급 소스가 KIS daily_flows 로 바뀜 — 시세보다 뒤처지면 그날 수급 점수는 그날치 빠진 창 (점검표 폴백)
        con = sqlite3.connect(f"file:{HERE / '..' / 'dh-q7m3k-data' / 'ohlcv.db'}?mode=ro", uri=True)
        fl_last = con.execute("SELECT MAX(date) FROM daily_flows").fetchone()[0]
        con.close()
        if px_last and fl_last and fl_last < px_last and not covered:
            out.append(f"⚠️ KIS 수급 정지: {fl_last[4:6]}/{fl_last[6:]} (시세 {px_last[4:6]}/{px_last[6:]}) — 수급 점수는 그날치 빠진 창")
    except Exception:
        pass
    try:
        # [2026-12-05] 상장목록의 시총 칸이 빈 채로 온 날 — 종가×주식수로 대신 계산했음을 알린다(12/03·12/04 는 이틀 동안
        #   아무 알림 없이 외인 점수와 대형 유니버스가 틀렸다). 다 채웠으면 ⚠️ 없이(첫 줄 '이상 없음' 유지), 못 채운 것이 있으면 ⚠️.
        import listing_cache
        steps = listing_cache.marcap_blank_today()
        if steps:
            blank = max(int(v.get("n_blank", 0)) for v in steps.values())
            left = sum(int(v.get("n_left", 0)) for v in steps.values())
            if left:
                out.append(f"⚠️ 상장목록 시총 칸이 비어 옴 — {left}종목은 대신 계산도 못 함(외인 점수·대형 유니버스 확인)")
            else:
                out.append(f"상장목록 시총 칸이 비어 옴({blank}종목) → 종가×주식수로 대신 계산함")
    except Exception:
        pass
    try:
        lc = HERE / ".." / "dh-q7m3k-data" / "listing_cache.json"
        if lc.exists():
            d = json.loads(lc.read_text(encoding="utf-8"))
            src = str(d.get("source", ""))
            at = str(d.get("saved_at", ""))[:10].replace("-", "")
            if src.startswith("seed:") and len(src) >= 13:
                at = src[5:13]                      # 시드는 저장 시각이 아니라 시드 기준일(ohlcv 최신일)
            if src.startswith("seed") or (px_last and at and at < px_last):
                out.append(f"⚠️ 상장목록 예비 캐시 사용 중(기준 {at[4:6]}/{at[6:]}{', DB 시드' if src.startswith('seed') else ''}) — 목록을 새로 못 받음(까닭은 배치 로그)")
    except Exception:
        pass
    return out


def _uni_latest2(model):
    """대표 모델의 최신 run·직전 run 유니버스 크기 (표시 전용, 실패 시 None)."""
    try:
        import sqlite3
        con = sqlite3.connect(f"file:{HERE / 'history.db'}?mode=ro", uri=True)
        for tbl in ("v3_scores", "lowvol_scores", "wu_scores"):
            rows = con.execute(
                f"SELECT run_id, COUNT(*) FROM {tbl} WHERE model_id=? GROUP BY run_id "
                f"ORDER BY run_id DESC LIMIT 2", (model,)).fetchall()
            if rows:
                con.close()
                return rows[0][1], (rows[1][1] if len(rows) > 1 else None)
        con.close()
    except Exception:
        pass
    return None, None


def _model_status_lines_v2():
    p = HERE / "docs" / "leaderboard.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("status") != "ok" or not d.get("models"):
            return ["📊 모델 현황: 리더보드 갱신 대기중(leaderboard.py)"]
        min_oos = d.get("min_oos", 40)
        need = lambda m: 60 if m.get("track") == "large" else min_oos
        act = [m for m in d["models"]
               if not m.get("retired") and m["model"] not in RETIRED_FALLBACK_V2]
        by = {m["model"]: m for m in act}
        out = []

        # ① 지금 기준 — 정본 판정 + 유니버스 크기(8/12 사건: 고갈 감시)
        parts = []
        for mid in ("v30", "lv_b"):
            u, _ = _uni_latest2(mid)
            parts.append(f"<b>{mid}</b> {SEALED_V2.get(mid, '')}" + (f" · uni {u}" if u else ""))
        out.append("🏆 지금 기준: " + " · ".join(parts))

        # ③ 판정 캘린더(먼저 계산 — ②의 자동 추가 모델에 필요)
        wait = sorted([m for m in act if (m.get("oos_days") or 0) < need(m)],
                      key=lambda m: need(m) - (m.get("oos_days") or 0))
        reached = [m for m in act if (m.get("oos_days") or 0) >= need(m)
                   and m["model"] not in SEALED_V2]

        # ② 돈 — cross_sim trailing 최근 20거래일 vs 시장평균
        if MONEY_HOLD:
            out.append(MONEY_HOLD_LINE)
        rows_hold = MONEY_HOLD
        try:
            cs = json.loads((HERE / "docs" / "cross_sim.json").read_text(encoding="utf-8"))
            tr = cs.get("trailing") or {}
            rows = {} if MONEY_HOLD else {r["model"]: r for r in tr.get("rows", [])}
            b20 = (tr.get("bench") or {}).get("r20")
            money = list(MONEY_MODELS_V2) + [m["model"] for m in wait[:1]]
            mp = []
            for mid in money:
                r = rows.get(mid)
                if r and r.get("r20") is not None and b20 is not None:
                    mp.append(f"{mid} {r['r20'] - b20:+.1f}%p")
            if mp:
                out.append(f"💰 최근 1개월 시장대비: " + " · ".join(mp)
                           + f" (시장 {b20:+.1f}% · 상위20 따라사기·비용 0)")
        except Exception:
            pass

        cal = [f"<b>{m['model']}</b> D-{need(m) - (m.get('oos_days') or 0)}"
               + ("(h60)" if m.get("track") == "large" else "") for m in wait]
        if reached:
            cal = [f"<b>{m['model']}</b> 도달(판정 대기)" for m in reached] + cal
        out.append("📅 판정: " + (" · ".join(cal) if cal else "대기 중인 모델 없음"))

        # ④ 어제와 달라진 것 — leaderboard_history 마지막 2건 + 대표 유니버스 급감
        ev = []
        try:
            hist = json.loads((HERE / "docs" / "leaderboard_history.json").read_text(encoding="utf-8"))
            if isinstance(hist, list) and len(hist) >= 2:
                prev = {x["m"]: x for x in hist[-2].get("models", [])}
                for x in hist[-1].get("models", []):
                    mid = x["m"]
                    if mid not in by:
                        continue
                    q = prev.get(mid)
                    if not q:
                        continue
                    nd = 60 if x.get("t") == "large" else min_oos
                    if (q.get("o") or 0) < nd <= (x.get("o") or 0):
                        ev.append(f"{mid} 판정 표본 {nd}일 도달")
                    if q.get("v") != x.get("v") and mid not in SEALED_V2:
                        ev.append(f"{mid} 자동 라벨 {q.get('v')}→{x.get('v')}(참고)")
        except Exception:
            pass
        for mid in ("v30", "lv_b"):
            u, u0 = _uni_latest2(mid)
            if u and u0 and u < 0.5 * u0:
                ev.append(f"⚠️ {mid} 유니버스 {u0}→{u} 급감(판정 표본 얇아짐)")
        # [2026-09-09] 데이터 신선도 — 지수·상장목록이 시세보다 뒤처지면 알린다(조용히 낡는 것 방지, 표시 전용).
        try:
            for w in _freshness_warnings():
                ev.append(w)
        except Exception:
            pass
        out.append("🔔 달라진 것: " + (" · ".join(ev) if ev else "없음"))
        out.append("※ 계열 간 IC 비교 금지 · 판정 정본은 VERDICT 문서")
        return out
    except Exception:
        return ["📊 모델 현황: 리더보드 데이터 없음(비치명)"]


# [2026-10-20 밤 사용자 결정] 매일 알림은 짧게 — 성적표 블록은 링크(성적표 페이지·주간 리캡)로 대체하고, 판정 일정은 '판정 가능'이거나
#   CALENDAR_NEAR_DAYS 거래일 안으로 다가온 모델만 적는다(Astra 요청 시점을 놓치지 않게). 되돌리기: SCOREBOARD_DAILY_V3=True · CALENDAR_NEAR_DAYS=None.
SCOREBOARD_DAILY_V3 = False
CALENDAR_NEAR_DAYS = 3


LARGE_STATUS_MD = HERE / "research" / "large_verdict_status.md"   # 배치가 매일 다시 쓰는 대형 트랙 판정 상태(large_verdict.py)


def _large_h60_state(text=None):
    """[2026-11-27] 대형 트랙(ls_t1) h60 판정 상태를 상태 파일에서 읽는다 → (라벨, 창 닫힌 주간 앵커, 필요 수) 또는 None.
    왜: 판정 일정 줄이 대형 트랙을 '등록 뒤 60거래일'로만 봐서 11/11 부터 매일 "판정 가능"을 띄웠다. 실제 잣대는
    창 닫힌 주간 앵커 8개(large_verdict.py — 8개 미만이면 '대기')이고 11/27 기준 4/8 이었다. 표시 전용 — 판정은 large_verdict.py 가 한다.
    두 정의(전 유니버스·시장별) 가운데 적게 닫힌 쪽을 돌려준다. 파일이 없거나 못 읽으면 None(그러면 줄을 띄우지 않는다)."""
    try:
        s = LARGE_STATUS_MD.read_text(encoding="utf-8") if text is None else text
        m = re.search(r"^- \*\*h60: ([^*]+)\*\*(.*)$", s, re.M)
        if not m:
            return None
        pairs = [(int(a), int(b)) for a, b in re.findall(r"창 닫힌 주간 앵커 (\d+)/(\d+)", m.group(2))]
        if not pairs:
            return None
        a, b = min(pairs)
        return m.group(1).strip(), a, b
    except Exception:
        return None


def _status_lines_v3():
    """[2026-09-12] 섹션형 본문. 모델 줄(SHOW_V3 순서, 운용 모델 있으면 첫 줄) → 돈 → 판정 일정 → (있을 때만) 달라진 것.
    한 줄에 정보를 몰아넣지 않는다 — 폰에서 줄바꿈으로 접히던 것을 없애려는 것. 표시 전용."""
    p = HERE / "docs" / "leaderboard.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("status") != "ok" or not d.get("models"):
            # [2026-12-25 D104 · 이슈 #17-1] 여기서 바로 끝나면 아래 ④의 경고(자료 뒤처짐·배치 단계 실패·가치 자료 없음)가 통째로 빠지고
            #   제목이 '이상 없음'이 됐다 → ⚠️ 를 달고 경고 줄을 그대로 싣는다. 모델 목록이 없어도 나오는 줄만 나온다. 표시 전용.
            ev = _change_events_v3([], 40, lambda m: 40)
            return ["⚠️ 📊 모델 현황: 리더보드 갱신 대기중(leaderboard.py)"] + (["", "🔔 " + _esc(" · ".join(ev))] if ev else [])
        min_oos = d.get("min_oos", 40)
        need = lambda m: 60 if m.get("track") == "large" else min_oos
        act = [m for m in d["models"]
               if not m.get("retired") and m["model"] not in RETIRED_FALLBACK_V2]
        out = []

        # ① [2026-10-02] 성적표 — 리더보드 첫 화면·PTW '모델 성적'과 같은 숫자(docs/scoreboard.json:
        #   시장별 상위 10 · 40거래일 보유 · 같은 시장 평균 대비, 끝난 매수분만). 종전의 '모델 줄(종목 수·정본 라벨)'과
        #   '💰 최근 1개월(상위20·20일, 시장 대비 %p)'을 대체한다. 바꾼 이유: ① %p 가 '떨어졌다'로 읽혔다(실제론 시장보다 덜 오른 것)
        #   ② 첫 화면(상위10·40일)과 잣대가 달랐다 ③ 20일 성적은 다음 성적을 알려 주지 못했다(RESEARCH_model_rotation_20261002).
        #   유니버스 급감은 아래 ④의 ⚠️ 경고가 계속 본다. 성적표를 못 읽으면 종전 모델 줄로 폴백.
        sb_ok = not SCOREBOARD_DAILY_V3   # 꺼져 있으면 종전 모델 줄 폴백도 내지 않는다
        try:
            if not SCOREBOARD_DAILY_V3:
                raise LookupError("daily scoreboard block off")
            sb = json.loads((HERE / "docs" / "scoreboard.json").read_text(encoding="utf-8"))
            by = {r.get("model"): r for r in sb.get("models", [])}
            body = [x for x in (_scoreboard_row(mid, by.get(mid)) for mid in SHOW_V3) if x]
            if body and any(by.get(mid) for mid in SHOW_V3):
                out.append(f"📊 <b>성적표</b> (상위{sb.get('TOP', 10)}·{sb.get('H', 40)}일 보유, 시장 평균 대비 · 일수 = 끝난 매수일)")
                out.append("<pre>" + "\n".join(body) + "</pre>")
                sb_ok = True
        except Exception:
            pass
        if not sb_ok:
            for mid in SHOW_V3:
                u, _ = _uni_latest2(mid)
                line = f"{MODEL_ICON_V3.get(mid, '·')} <b>{mid}</b>"
                if u:
                    line += f" {u}종목"
                if SEALED_V2.get(mid):
                    line += f" · {SEALED_V2[mid]}"
                out.append(line)

        # ①-b [2026-10-20] 시장국면 A~D 한 줄(표시 전용) — "코스피 -13.0% 급락 뒤 7일째 · 코스닥 -0.4% 약세 2일째".
        #   근거: research/RESEARCH_entry_regime_deep_20261020.md(+Codex 독립 재현 일치). 관측이지 매수 신호가 아니다.
        rb = _regime_block()
        if rb:
            out.append("")
            out += rb

        # ③ 판정 캘린더(먼저 계산 — ②의 '판정 임박' 모델에 필요)
        #   [2026-11-27] 대형 트랙은 거래일 수로 세지 않는다 — 상태 파일의 h60 라벨이 '대기'가 아닐 때(창 닫힌 주간 앵커 8개)만
        #   '판정 가능'. 그 전에는 줄을 띄우지 않는다(_large_h60_state 머리말). 다른 트랙은 종전 그대로.
        _lg = _large_h60_state()
        _is_lg = lambda m: m.get("track") == "large"   # noqa: E731
        wait = sorted([m for m in act if not _is_lg(m) and (m.get("oos_days") or 0) < need(m)],
                      key=lambda m: need(m) - (m.get("oos_days") or 0))
        reached = [m for m in act if m["model"] not in SEALED_V2
                   and ((_lg is not None and _lg[0] != "대기") if _is_lg(m) else (m.get("oos_days") or 0) >= need(m))]
        soon = wait[0]["model"] if wait else None

        # ② [2026-10-02] '💰 최근 1개월' 블록은 매일 알림에서 뺐다(위 ① 주석). MONEY_DAILY_V3 를 True 로 바꾸면 종전대로 나온다.
        #   최근 20거래일 수익은 주간 리캡(notify_weekly)에서 실제 수익(%)으로 본다.
        if MONEY_HOLD and MONEY_DAILY_V3:
            out.append(""); out.append(MONEY_HOLD_LINE)
        try:
            if not MONEY_DAILY_V3:
                raise LookupError("daily money block off")
            cs = json.loads((HERE / "docs" / "cross_sim.json").read_text(encoding="utf-8"))
            tr = cs.get("trailing") or {}
            rows = {} if MONEY_HOLD else {r["model"]: r for r in tr.get("rows", [])}
            b20 = (tr.get("bench") or {}).get("r20")
            picks = [(m, "← 운용 중" if (LIVE_MODEL_V3 and m == LIVE_MODEL_V3) else "") for m in SHOW_V3]
            if soon and soon not in SHOW_V3:
                picks.append((soon, "← 판정 임박"))
            body = []
            for mid, tag in picks:
                r = rows.get(mid)
                if r and r.get("r20") is not None and b20 is not None:
                    body.append(f"{mid:<5} {r['r20'] - b20:+5.1f}%p" + (f"   {tag}" if tag else ""))
            if body:
                out.append("")
                out.append(f"💰 <b>최근 1개월</b> (시장 {b20:+.1f}%, 상위20 동일가중)")
                out.append("<pre>" + "\n".join(body) + "</pre>")
        except Exception:
            pass

        # ③ 표시 — 남은 일수가 같은 모델끼리 묶고 최대 3줄. 전체는 리더보드에.
        cal = []
        _nm = _model_names()   # [2026-10-03] 코드만 적지 않고 '이름 코드'로(예: 가격4팩터 px_a)
        if reached:
            cal.append("· " + " · ".join(_nm.get(m["model"], m["model"]) for m in reached) + " → <b>판정 가능</b>")
        grp = {}
        for m in wait:
            grp.setdefault(need(m) - (m.get("oos_days") or 0), []).append(m["model"])
        near = [x for x in sorted(grp) if CALENDAR_NEAR_DAYS is None or x <= CALENDAR_NEAR_DAYS]   # [2026-10-20 밤] 임박한 것만
        for dd in near[:(2 if reached else 3)]:   # 판정 가능 줄이 있으면 합쳐 3줄
            cal.append(f"· {' · '.join(_nm.get(x, x) for x in grp[dd])} → {dd}거래일 뒤")
        if cal:
            out.append("")
            out.append("📅 <b>판정 일정</b>")
            out += cal

        # ④ 달라진 것 — 있을 때만. '없음'을 매일 찍지 않는다.
        ev = _change_events_v3(act, min_oos, need)
        if ev:
            out.append("")
            out.append("🔔 " + _esc(" · ".join(ev)))
        return out
    except Exception:
        # [2026-11-07 Codex 4-2] 이 경로는 ⚠️ 가 없어 제목이 "✅ 이상 없음" 이 됐다 → 확인 필요로 표시(표시 전용, 임계값·게이트 무변경).
        return ["⚠️ 📊 모델 현황 만들기 실패(비치명) — 성적표 페이지에서 직접 확인"]


# [2026-10-02] 재무 결손 경고 기준 — **시장별** 결손률이 이 값 이상이면 알린다(전일 대비 조건 없음).
#   종전 기준(두 시장 합산 ≥10% 이면서 전일의 2배 이상)은 ① KOSDAQ 만 비는 날 합산하면 10% 아래로 희석되고
#   ② 연속으로 나쁜 날은 '전일의 2배' 조건에 걸려 조용했다. 2026-08-25~10-02 26 run 중 DART 차단으로 재무가 빈 9일 가운데
#   2일(8/31·9/11)만 울렸고, 10/02 저녁 배치(KOSDAQ 296종목 중 약 50개 결손)는 '이상 없음'으로 나갔다.
#   근거(history.db 같은 기간): 평소 시장별 결손 0~1.7%(최대 7/421), 차단일 KOSDAQ 11~27%(최소 47/416).
#   5% = 평소 최대의 약 3배, 차단일 최소의 절반 이하. 시장별 종목이 FIN_GAP_MIN_N 미만이면 판단하지 않는다(부분실행 등).
FIN_GAP_WARN = 0.05
FIN_GAP_MIN_N = 30


def _fin_gap_why(g, c, other=None):
    """[2026-12-20 D76] 결손 g 건 가운데 DART 연결 실패 c 건(None = 못 가름) → 경고 줄의 뒷부분. 표시 전용.
    왜: 12/15 KOSPI 3/55 가 "DART 연결 실패 추정"으로 나갔는데 실제로는 세 종목 모두 DART 에 자료가 없는 것이었다(연결 실패 0).
    '백필이 다음날 채움'은 연결 실패가 있을 때만 — 자료가 없는 종목은 백필이 못 채운다.
    [2026-12-20 저녁 D78] other = {오류 코드: 건수} — DART 가 '조회된 자료 없음'(013)이 아닌 다른 코드로 답한 결손 행. '자료 없음'에 섞지 않고 코드별로 따로 적는다
    (지금까지 그런 행은 0건 — 전 기간 결손 1,345행이 013 과 연결 실패 둘뿐. 한도 초과 같은 코드가 오면 '자료 없음'으로 잘못 읽히지 않게 하려는 것)."""
    froze = "재무 빈 채 점수 동결(품질점수 −2)"
    if c is None:
        return f"원인 미확인(DART 연결 실패 또는 자료 없음) · {froze}"
    g = int(g)
    c = max(0, min(int(c), g))
    oth = []
    left = g - c
    for code in sorted(other or {}):
        k = max(0, min(int((other or {})[code] or 0), left))
        if k:
            oth.append((str(code), k)); left -= k
    nodata = left
    if not oth:                                          # 종전 세 문구 그대로
        if c == 0:
            return f"DART 에 자료 없음 {g}(연결 실패 0) · {froze}"
        if c == g:
            return f"DART 연결 실패 {g} · {froze} · 백필이 다음날 채움"
        return f"DART 연결 실패 {c} · 자료 없음 {g - c} · {froze} · 연결 실패분은 백필이 다음날 채움"
    parts = ([f"연결 실패 {c}"] if c else []) + [("코드 없는 오류" if code == "?" else f"오류 코드 {code}") + f" {k}" for code, k in oth] + \
            ([f"자료 없음 {nodata}"] if nodata else [])
    tail = " · 연결 실패분은 백필이 다음날 채움" if c else ""
    return "DART " + " · ".join(parts) + f" · {froze}{tail}"


def _fin_gap_kinds(con, run_id):
    """[2026-12-20 저녁 D78] 재무 결손 행을 까닭별로 센다 → ({시장: 연결 실패 수}, {시장: {오류 코드: 건수}}). 읽기 전용.
    연결 실패 = 메시지 칸 셋 가운데 하나라도 REQUEST_ERROR(stage3 의 2차 시도와 같은 기준). 그 밖은 연간 메시지의 DART 상태 코드로 —
    013(조회된 자료 없음)이면 '자료 없음'(따로 세지 않는다 = 나머지), 다른 코드는 코드별로, 코드를 못 읽으면 '?'.
    칸이 없거나 조회가 실패하면 (None, None)(못 가름 — 경고 줄은 '원인 미확인'으로 나간다)."""
    import re
    try:
        rows = con.execute("SELECT LOWER(market), COALESCE(dart_annual_message,''), COALESCE(dart_q_message,''), COALESCE(dart_ocf_message,'') "
                           "FROM stage3_final WHERE run_id=? AND ocf_pattern='데이터없음'", (str(run_id),)).fetchall()
    except Exception:
        return None, None
    conn, other = {}, {}
    for mkt, a, q, o in rows:
        conn.setdefault(mkt, 0)
        if "REQUEST_ERROR" in f"{a}{q}{o}":
            conn[mkt] += 1
            continue
        m = re.search(r":\s*(\d{3})(?!\d)", str(a))
        code = m.group(1) if m else "?"
        if code != "013":
            other.setdefault(mkt, {})[code] = other.setdefault(mkt, {}).get(code, 0) + 1
    return conn, other


def _fin_gap_conn(con, run_id):
    """[2026-12-20 D76] {시장: 재무 결손 행 가운데 DART 연결 실패 수} — _fin_gap_kinds 의 첫째 값. 못 가르면 None."""
    return _fin_gap_kinds(con, run_id)[0]


def _fin_gap_lines(now, prev=None, conn=None, other=None):
    """{시장: (종목 수, 재무 결손 수)} → 경고 줄 리스트. 순수 함수(테스트: tests/test_fin_gap_warning.py). 표시 전용.
    conn = {시장: 그 가운데 DART 연결 실패 수} · other = {시장: {오류 코드: 건수}}(_fin_gap_kinds) — conn 이 None 이면 원인을 가르지 않는다.
    둘 다 경고가 뜨는 기준에는 쓰지 않는다."""
    out = []
    for mkt in sorted(now or {}):
        try:
            n, g = now[mkt]
            n, g = int(n or 0), int(g or 0)
            if n < FIN_GAP_MIN_N or g / n < FIN_GAP_WARN:
                continue
            p = (prev or {}).get(mkt)
            was = f", 전일 {int(p[1] or 0) / int(p[0]):.0%}" if p and p[0] else ""
            c = None if conn is None else conn.get(mkt, 0)      # 그 시장에 연결 실패 행이 없으면 0
            out.append(f"⚠️ 재무 결손 {str(mkt).upper()} {g}/{n} ({g / n:.0%}{was}) — {_fin_gap_why(g, c, (other or {}).get(mkt))}")
        except Exception:
            continue
    return out


def _input_coverage_warnings():
    """[2026-09-13] 핵심 입력이 통째로 사라진 날을 알린다 — 완전성 게이트는 행 수만 봐서(09-11 수급 0/979 통과)
    이 경우를 못 잡는다. **보류가 아니라 경고**: 보류는 화면 전체를 막는데 lv_b 는 수급을 안 쓴다.
    기준: 수급 확보율 < 전일의 절반 · 재무 결손률이 시장별 FIN_GAP_WARN 이상([2026-10-02] 위 주석). 표시 전용, 판정·점수 무관."""
    import sqlite3
    out = []
    try:
        con = sqlite3.connect(f"file:{HERE / 'history.db'}?mode=ro", uri=True)
        rows = con.execute(
            "SELECT run_id, COUNT(*), "
            "SUM(CASE WHEN supply_fetched IN (1,'1','True','true') THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN ocf_pattern='데이터없음' THEN 1 ELSE 0 END) "
            "FROM stage3_final GROUP BY run_id ORDER BY run_id DESC LIMIT 2").fetchall()
        # [2026-10-02] 재무 결손은 시장별로 본다(최신 run 과 그 전 run).
        by_mkt = {}
        if rows:
            ids = [str(r[0]) for r in rows]
            q = ("SELECT run_id, LOWER(market), COUNT(*), SUM(CASE WHEN ocf_pattern='데이터없음' THEN 1 ELSE 0 END) "
                 f"FROM stage3_final WHERE run_id IN ({','.join('?' * len(ids))}) GROUP BY run_id, LOWER(market)")
            for rid, mkt, n, g in con.execute(q, ids).fetchall():
                by_mkt.setdefault(str(rid), {})[mkt] = (n, g)
        conn, other = _fin_gap_kinds(con, rows[0][0]) if rows else (None, None)   # [2026-12-20 D76·D78] 연결 실패 / 오류 코드 / 자료 없음 가르기(문구만)
        con.close()
        if len(rows) == 2 and rows[0][1] and rows[1][1]:
            (r1, n1, s1, g1), (r0, n0, s0, g0) = rows
            sup1, sup0 = s1 / n1, s0 / n0
            if sup0 > 0 and sup1 < 0.5 * sup0:
                out.append(f"⚠️ 수급 확보 급감 {sup1:.0%} (전일 {sup0:.0%}) — v30 수급 성분 영향, lv_b 무관 · 로그의 'KIS daily_flows' 줄 확인")
        if rows:
            out += _fin_gap_lines(by_mkt.get(str(rows[0][0])), by_mkt.get(str(rows[1][0])) if len(rows) > 1 else None, conn, other)
    except Exception:
        pass
    return out


V3_ARCHIVE = HERE / "v3_archive"   # v3_rescore.py 가 그날 점수와 함께 남기는 보관 파일(value_source 칸)


VALUE_STATUS = "logs/valuation_status.json"              # (HERE 기준) fetch_valuation.py 가 남기는 시장별 결과(까닭·실제 자료 날짜). 없으면 까닭 없이 알린다
BACKUP_STATUS = "logs/backup_status.json"                # (HERE 기준) cleanup.py 가 남기는 지난 백업 결과. 없으면 줄 없음
MKT_KO = {"kospi": "코스피", "kosdaq": "코스닥"}


def _value_status(run_id):
    """그 run 의 시장별 수집 결과 {시장: {"used", "why"}}. 파일이 없거나 다른 run 것이면 {}."""
    try:
        d = json.loads((HERE / VALUE_STATUS).read_text(encoding="utf-8"))
        return d["markets"] if str(d.get("run_id")) == str(run_id) else {}
    except Exception:
        return {}


def _value_stale_warning(run_id=None):
    """[이슈 #17-4 나] 그날 값을 못 받아 앞 날짜 값으로 채점된 시장을 알린다. 휴장일 번호의 run 은 앞 날짜가 정상이라 뺀다."""
    try:
        rid = str(run_id or _run_id_v3())
        if rid in _skip_dates():
            return []
        by = {}
        for mkt, v in _value_status(rid).items():
            used = str(v.get("used") or "")
            if len(used) == 8 and used < rid:
                by.setdefault(used, []).append(MKT_KO.get(mkt, mkt))
        return [f"⚠️ 가치 자료가 {d[4:6]}/{d[6:]} 값({'·'.join(ms)})" for d, ms in sorted(by.items())]
    except Exception:
        return []


def _backup_warning():
    """[이슈 #18-3] 지난 배치의 DB 백업이 실패했으면 한 줄. 백업은 알림 뒤에 돌아 다음 배치에서 알린다."""
    try:
        d = json.loads((HERE / BACKUP_STATUS).read_text(encoding="utf-8"))
        if d.get("ok") is False:
            at = str(d.get("at", ""))
            return [f"⚠️ 지난 DB 백업 실패({at[4:6]}/{at[6:8]}) — 앞 백업은 그대로"]
    except Exception:
        pass
    return []


def _value_missing_warning(run_id=None):
    """[2026-11-29 D55 ③] 그날 v3 가 가치 자료 없이 채점됐으면 경고 한 줄(없으면 빈 목록). 표시 전용 — 점수·판정·보류 무관.
    왜: 2026-08-24 · 2026-11-23 두 날 KRX 로그인 실패로 가치 점수 0(v3)·ROE 중립값(lowvol)으로 채점됐는데 알림은 "이상 없음"이었다
    (8/24 는 석 달 뒤에야 알았다 — research/RESEARCH_frozen_repro_cause_20261129.md §4).
    기준: 그날 보관 파일 v3_{시장}_{run}.csv 의 value_source 가 전부 'UNAVAILABLE_OFFLINE'(v3_rescore.attach_valuation 이 가치 파일이 없을 때 찍는 값).
    [이슈 #17-4 가] 시장별로 본다 — 전에는 두 시장이 모두 비어야 떠서, 한 시장만 빠지면 까닭이 안 나왔다.
    보관 파일이 없거나 칸이 없으면 판단하지 않는다(경고 없음). 문구는 휴대폰에서 꺾이지 않게 짧게."""
    try:
        import csv
        rid = run_id or _run_id_v3()
        miss = []
        for mkt in ("kospi", "kosdaq"):
            p = V3_ARCHIVE / f"v3_{mkt}_{rid}.csv"
            if not p.exists():
                continue
            with open(p, encoding="utf-8-sig", newline="") as f:
                rd = csv.DictReader(f)
                if "value_source" not in (rd.fieldnames or []):
                    continue
                vals = [r.get("value_source") for r in rd]
            if vals and all(v == "UNAVAILABLE_OFFLINE" for v in vals):
                miss.append(mkt)
        if miss:
            st = _value_status(rid)
            why = sorted({str((st.get(m) or {}).get("why") or "") for m in miss} - {""})
            who = "두 시장" if len(miss) == 2 else MKT_KO[miss[0]]
            return [f"⚠️ 가치 자료 없음({' · '.join([who] + why)})"]
    except Exception:
        pass
    return []


KRX_PW_DUE_FILE = HERE / "krx_password_due.txt"   # 한 줄: YYYYMMDD(KRX 비밀번호를 바꾸거나 연장해야 하는 날). '#' 줄은 설명. 이 PC 에만 둔다(.gitignore)
KRX_PW_REMIND_DAYS = 3                              # 며칠 전부터 알릴지 — 금요일 배치 뒤 주말을 넘겨 월요일에 닿는 기한까지 덮는 값


def _krx_password_reminder(today=None, path=None):
    """[2026-11-29 사용자 요청] KRX 비밀번호 변경·연장 기한이 다가오면 한 줄(없으면 빈 목록). 표시 전용.
    왜: 2026-08-24 · 2026-11-23 의 KRX 로그인 실패(11/23 은 비밀번호 변경 요구)로 그날 점수가 가치 자료 없이 채점됐다 —
        기한 전에 알림이 뜨면 그날 연장해 막을 수 있다.
    기한은 파일에 사람이 적는다(이 코드는 KRX 에 접속하지 않는다). 연장하면 파일의 날짜를 새 기한으로 고친다.
    규칙: 남은 날 3·2 → 열쇠 표시만(첫 줄은 그대로) · 남은 날 1·0·지남 → ⚠️(첫 줄이 '확인 필요') ·
          금요일이고 남은 날이 3 이하면 ⚠️(주말엔 배치가 없어 그날이 마지막 알림).
    파일이 없거나 날짜를 못 읽으면 아무것도 안 띄운다. 문구는 휴대폰에서 꺾이지 않게 짧게."""
    try:
        p = Path(path) if path else KRX_PW_DUE_FILE
        if not p.exists():
            return []
        due = None
        for ln in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            ln = ln.split("#", 1)[0].strip().replace("-", "")
            if len(ln) == 8 and ln.isdigit():
                due = datetime.strptime(ln, "%Y%m%d").date(); break
        if due is None:
            return []
        t = today or datetime.now().date()
        left = (due - t).days
        if left > KRX_PW_REMIND_DAYS:
            return []
        md = f"{due.month}/{due.day}"
        if left < 0:
            return [f"⚠️ KRX 비밀번호 지남({md})"]
        if left == 0:
            return [f"⚠️ KRX 비밀번호 오늘({md})"]
        urgent = left <= 1 or t.weekday() == 4
        return [f"{'⚠️' if urgent else '🔑'} KRX 비밀번호 D-{left}({md})"]
    except Exception:
        return []


OBS_ONLY = {"fetch_consensus", "dart_events", "dart_backfill",
            "build_daily_lists", "build_scoreboard"}   # [2026-09-21] 표시 전용 산출물(날짜 탭·성적표)


def _failed_steps(files=("batch_failed.flag", "inner_failed.flag")):
    """실패한 단계 이름(중복 없이). batch_failed.flag = .bat 의 단계 · inner_failed.flag = run_and_diversify.py 안쪽 단계(이슈 #13)."""
    out = []
    for f in files:
        try:
            for n in (HERE / f).read_text(encoding="utf-8", errors="ignore").replace(",", " ").split():
                if n not in out:
                    out.append(n)
        except OSError:
            pass
    return out


def _change_events_v3(act, min_oos, need):
    """어제와 달라진 것 + 데이터 신선도 경고. v2 의 ④ 블록과 같은 규칙(표시 전용)."""
    by = {m["model"]: m for m in act}
    ev = []
    try:
        hist = json.loads((HERE / "docs" / "leaderboard_history.json").read_text(encoding="utf-8"))
        if isinstance(hist, list) and len(hist) >= 2:
            prev = {x["m"]: x for x in hist[-2].get("models", [])}
            for x in hist[-1].get("models", []):
                mid = x["m"]
                if mid not in by or not prev.get(mid):
                    continue
                q = prev[mid]
                nd = 60 if x.get("t") == "large" else min_oos
                if x.get("t") != "large" and (q.get("o") or 0) < nd <= (x.get("o") or 0):   # [2026-11-27] 대형 트랙은 거래일 수가 잣대가 아니다(주간 앵커 8개) — '도달' 알림 안 냄
                    ev.append(f"{mid} 판정 표본 {nd}일 도달")
                if q.get("v") != x.get("v") and mid not in SEALED_V2:
                    ev.append(f"{mid} 자동 라벨 {q.get('v')}→{x.get('v')}(참고)")
    except Exception:
        pass
    for mid in SHOW_V3:
        u, u0 = _uni_latest2(mid)
        if u and u0 and u < 0.5 * u0:
            ev.append(f"⚠️ {mid} 유니버스 {u0}→{u} 급감(판정 표본 얇아짐)")
    try:
        ev += _freshness_warnings()
    except Exception:
        pass
    try:
        ev += _input_coverage_warnings()     # [2026-09-13] 수급·재무 커버리지 급감(경고만)
    except Exception:
        pass
    ev += _value_missing_warning()           # [2026-11-29 D55 ③] 가치 자료 없이 채점된 날(안에서 예외를 삼킨다)
    ev += _value_stale_warning()             # [이슈 #17-4 나] 앞 날짜 값으로 채운 시장
    ev += _backup_warning()                  # [이슈 #18-3] 지난 백업 실패
    ev += _krx_password_reminder()           # [2026-11-29] KRX 비밀번호 기한 알림(파일 없으면 아무것도 안 함)
    # [2026-09-13] 배치 단계 실패(run_all_and_diversify.bat 이 종료코드를 모아 batch_failed.flag 에 씀)
    try:
        # [2026-09-16] 관측 전용 수집기(점수·추천·판정에 안 들어감)의 실패는 🔔 로만 알리고 첫 줄을 '확인 필요'로 바꾸지 않는다.
        #   09-16 첫 사례: fetch_consensus(네이버 구조 변경) 실패 감지가 작동해 첫 줄이 ⚠️ 가 됐는데, 스크리너 결과와는 무관.
        parts = _failed_steps()
        crit = [n for n in parts if n not in OBS_ONLY]; obs = [n for n in parts if n in OBS_ONLY]
        if crit:
            ev.append(f"⚠️ 배치 단계 실패: {' '.join(crit)} — 로그 확인")
        if obs:
            ev.append(f"관측 수집 실패(점수·추천 무관): {' '.join(obs)} — 다음 실행 때 재시도")
    except Exception:
        pass
    return ev


def _regime_ad_text(info):
    """[2026-10-20] A~D 국면 dict → '🧭 시장국면: 코스피 -13.0% 급락 뒤 7일째 · 코스닥 …'. 비거나 깨지면 None. 순수 함수(tests/test_regime_ad.py)."""
    try:
        import regime_ad
        s = regime_ad.line(info)
    except Exception:
        return None
    return f"🧭 시장국면: {s}" if s else None


def _regime_block():
    """[2026-10-20 밤] 시장 자리 블록 — [2026-12-07 D60] 먼저 🚦 '오늘 자리'(buy_context.signal_block), 그것이 비면
    docs/scoreboard.json 의 buy_context(칸별 과거 성적)로 종전 🧭 형식(2026-11-26 D49 짧은 네 줄 — buy_context.block),
    그것도 없으면 종전 한 줄(_regime_ad_text). 실패하면 None. 과거형·숫자만 — 매수 신호 아님."""
    info = None
    try:
        info = (json.loads((HERE / "docs" / "data.json").read_text(encoding="utf-8")) or {}).get("regime_ad")
    except Exception:
        info = None
    if not info:
        try:
            import regime_ad
            info = regime_ad.now()
        except Exception:
            info = None
    # [2026-12-07 사용자 승인 D60] 🚦 '오늘 자리' 한 덩어리가 🧭 두 덩어리를 대신한다(buy_context.signal_block — 코스피 20거래일
    #   등락 칸의 11년 고정 기록 · 성적표 🚦 카드와 같은 숫자). 코스피 값이 없어 비면 아래 종전 🧭 형식 → 한 줄 순으로 물러난다.
    ctx = {}
    try:
        ctx = (json.loads((HERE / "docs" / "scoreboard.json").read_text(encoding="utf-8")) or {}).get("buy_context") or {}
    except Exception:
        ctx = {}
    try:
        import buy_context as bc
        if info:
            ls = bc.signal_block(info, ctx)
            if ls:
                return ls
    except Exception:
        pass
    try:
        import buy_context as bc
        if info and ctx:
            ls = bc.block(info, ctx, years=ctx.get("years", "3년"))
            if ls:
                return ls
    except Exception:
        pass
    one = _regime_ad_text(info)
    return [one] if one else None


def build_message():
    # [2026-09-12] v3 레이아웃. 종전 v2(제목+리더보드 링크+한 줄 요약 4개+링크 3줄)는
    #   _model_status_lines_v2() 로 보존 — 되돌리려면 아래 lines 구성만 v2 로 바꾸면 된다.
    #   바뀐 점: ① 날짜를 데이터 기준(run_id)으로 ② 모델 줄은 SHOW_V3 순서(9/30~ v30 먼저, 운용 표시 없음)
    #   ③ 한 줄에 몰아넣지 않고 섹션 분리 ④ 링크 4개→2개(저변동 종목·리더보드)
    #   ⑤ '달라진 것: 없음' 줄 삭제(있을 때만 표시).
    # [2026-09-13] 첫 줄은 본문 경고(⚠️) 유무에 따른다 — 경고가 있는 날 '이상 없음'으로 나가던 것 교정.
    body = _status_lines_v3()
    while body and body[0] == "":   # [2026-10-20 밤] 성적표 블록이 빠지면서 생기는 앞 빈 줄 제거
        body.pop(0)
    warn = any("⚠️" in x for x in body)
    head = (f"⚠️ <b>스크리너 {_date_head_v3()}</b> · 확인 필요" if warn
            else f"✅ <b>스크리너 {_date_head_v3()}</b> · 이상 없음")
    lines = [head, ""] + body
    lines += [
        "",
        "🔎 " + " · ".join([f'<a href="{LEADERBOARD_URL}">성적표</a>']
                           + [f'<a href="{MODEL_PAGE_V3[m]}">{m} 목록</a>' for m in SHOW_V3 if m in MODEL_PAGE_V3]),
        "<i>매수 추천이 아닙니다 · 모델을 검증하는 기록입니다</i>",
    ]
    return "\n".join(lines)


def send(message=None):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("   ⏭  텔레그램 토큰이 없어 알림을 건너뜁니다 "
              "(.env에 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 추가 시 작동).")
        return False

    msg = message or build_message()
    # [2026-12-09] 잠깐 끊긴 것(접속 오류·429·5xx)은 두 번 더 해 본다(10초·30초 뒤). 400·401 같은 것은 다시 해도 같아 바로 끝낸다.
    # [이슈 #17-2] 400(글 모양 거절)이면 태그를 뺀 글로 딱 한 번 더 보낸다 — 알림이 통째로 사라지지 않게.
    import time as _time
    last = ""
    plain_tried = False
    for _wait in (0, 10, 30):
        if _wait:
            print(f"   ↻ 텔레그램 재시도({_wait}초 뒤) — 직전: {last}")
            _time.sleep(_wait)
        try:
            import requests
            r = requests.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                data={"chat_id": chat_id, "text": msg,
                      "parse_mode": "HTML",
                      "disable_web_page_preview": "true"},
                timeout=15)
            if r.status_code == 200 and r.json().get("ok"):
                print("   ✅ 텔레그램 알림 전송 완료")
                return True
            last = f"{r.status_code} {r.text[:200]}"
            if r.status_code == 400:
                print(f"   ↻ 글 모양이 거절돼 태그를 뺀 글로 한 번 더 — 직전: {last}")
                plain_tried = True
                r = requests.post(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    data={"chat_id": chat_id, "text": _plain(msg),
                          "disable_web_page_preview": "true"},
                    timeout=15)
                if r.status_code == 200 and r.json().get("ok"):
                    print("   ✅ 텔레그램 알림 전송 완료(일반 글자)")
                    return True
                last = f"{r.status_code} {r.text[:200]}"
                break
            if r.status_code not in (429, 500, 502, 503, 504):
                break
        except Exception as e:
            last = f"오류: {e}"
            if type(e).__name__ == "ReadTimeout":     # 요청은 갔는데 답이 늦은 것 — 이미 전송됐을 수 있어 같은 알림이 두 번 가지 않게 멈춘다
                last += " (보냈을 수 있어 다시 보내지 않음)"
                break
            if plain_tried:                           # 일반 글자는 한 번만
                break
    print(f"   ⚠️  텔레그램 전송 실패: {last}")
    return False


def _load_dotenv():
    """단독 실행 대응: .env 를 os.environ 에 로드(이미 있으면 안 덮음).
    [2026-09-14] 09-12 부터 .bat 이 이 스크립트를 배치 맨 끝에서 단독 실행하는데(--defer-telegram),
    run_and_diversify 가 실어 주던 .env 가 없어 09-14 배치에서 '토큰 없음'으로 알림이 건너뛰어졌다.
    notify_weekly._load_dotenv 와 같은 동작."""
    p = HERE / ".env"
    if not p.exists():
        return
    try:
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v
    except Exception:
        pass


# [2026-09-16] 모의계좌(cross_sim) 계산 오류 확인 — 신호 다음 날(매수 전) 하루 수익을 포함해 과대(연구 문서
#   research/RESEARCH_cross_sim_entry_lag_20260916.md). build_cross_sim 정정·검증 전까지 💰 줄은 숫자 대신 보류 안내만 보낸다.
MONEY_HOLD = False   # 2026-09-16 밤 정정 완료(build_cross_sim.simulate) → 해제
MONEY_DAILY_V3 = False   # [2026-10-02] 매일 알림의 '💰 최근 1개월' 블록 — 끔(성적표 줄로 대체)
MONEY_HOLD_LINE = "💰 최근 1개월 따라사기: 계산 오류 확인(매수 전 하루 수익 포함) — 정정 전까지 표시 보류"

def failed_only_message():
    """[이슈 #17-3 다] 배포 보류인 날 끝에 보내는 글 — .bat 의 실패 단계만(관측 전용 수집기는 뺀다). 없으면 None."""
    names = [n for n in _failed_steps(("batch_failed.flag",)) if n not in OBS_ONLY]
    if not names:
        return None
    return ("⚠️ <b>배포 보류한 날의 배치 단계 실패</b>\n\n"
            + "\n".join(f"• {_esc(n)}" for n in names) + "\n\n로그 확인")


def main():
    _load_dotenv()
    if "--failed-only" in sys.argv[1:]:
        msg = failed_only_message()
        if msg is None:
            return 0
        print("   " + _plain(msg).replace("\n", "\n   "))
        ok = send(message=msg)
        has = bool(os.environ.get("TELEGRAM_BOT_TOKEN", "").strip() and os.environ.get("TELEGRAM_CHAT_ID", "").strip())
        return 1 if (has and not ok) else 0
    print(f"\n{'━'*64}\n▶  텔레그램 알림\n{'━'*64}")
    print("   메시지 미리보기:\n")
    preview = re.sub(r"<[^>]+>", "", build_message())   # 콘솔엔 태그 빼고
    print("   " + preview.replace("\n", "\n   "))
    print()
    ok = send()
    # [2026-12-09] 토큰이 있는데 못 보냈으면 종료코드 1(.bat 로그에 실패 줄이 남는다). 토큰이 없어 건너뛴 것은 0.
    has = bool(os.environ.get("TELEGRAM_BOT_TOKEN", "").strip() and os.environ.get("TELEGRAM_CHAT_ID", "").strip())
    return 1 if (has and not ok) else 0


if __name__ == "__main__":
    sys.exit(main())
