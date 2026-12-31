# -*- coding: utf-8 -*-
"""과거 배치 로그·DB 를 지금 HEAD 의 코드에 넣어 '그날 울렸을까'를 센다 — 읽기 전용. 로그에서는 정해진 문구만 뽑는다(성과 숫자는 읽지 않음).
실행: python -B -X utf8 research/alert_gaps_20261231/replay_past.py   (1분 안팎)"""
import contextlib
import io
import re
import sqlite3
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
import data_health as H  # noqa: E402
import kis_flows as K  # noqa: E402
import leaderboard as lb  # noqa: E402

LOGS = sorted(p for p in (REPO / "logs").glob("*_run_2*.log") if "SKIPPED" not in p.name)
PAT = {"kis": re.compile(r"^\s+\[(\d+)/\1\] \d+s · 신규 \d+ · 재기록 \d+ · 실패 (\d+)"),
       "health": re.compile(r"^  (보충표\(대형 136\)|수급\(KIS\)|수급\(보충표 종목\)|공매도|대차잔고|신용잔고)\s+\d{8}\s.*건수 (\d+)/(\d+)"),
       "inner": re.compile(r"⚠️  (.+?) 종료 코드 (-?\d+)"), "warn": re.compile(r"\[WARN\] python steps with non-zero exit:(.*)"),
       "token": re.compile(r"텔레그램 토큰이 없어"), "tgfail": re.compile(r"텔레그램 전송 실패|\[Notify\] FAILED"), "stop": re.compile(r"\[FAIL\] Something went wrong"),
       "push": re.compile(r"push 실패"), "ok": re.compile(r"\[OK\] all python steps exited 0"), "clean": re.compile(r"✅ 스크리너 \d+/\d+\(.\) · 이상 없음")}
KEY = {"보충표(대형 136)": "extra", "수급(KIS)": "flows", "수급(보충표 종목)": "flows_extra", "공매도": "short", "대차잔고": "loan", "신용잔고": "credit"}


def scan(p):
    out = []
    for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
        out += [(k, m.groups()) for k, r in PAT.items() if (m := r.search(ln))]
    return p.stem, out


def logs():
    with ThreadPoolExecutor(4) as ex:
        L = dict(ex.map(scan, LOGS))
    get = lambda k: [(d, v) for d, xs in L.items() for kk, v in xs if kk == k]
    print(f"[로그] {len(L)}개 ({min(x[-13:-5] for x in L)}~{max(x[-13:-5] for x in L)})")
    kis = [(d, int(n), int(f)) for d, (n, f) in get("kis") if int(n) >= 2000]
    with contextlib.redirect_stdout(io.StringIO()):
        hit = [x for x in kis if K.fail_rc(x[2], x[1], "x")]
    print(f"\n#11 KIS 단계 {len(kis)}번을 지금 fail_rc(5%)에 넣음 → 울림 {[(d, f'{f}/{n}') for d, n, f in hit]} · 나머지의 최대 실패율 {max(f / n for d, n, f in kis if (d, n, f) not in hit):.2%}")
    hl = [(d, KEY[a], int(b), int(c)) for d, (a, b, c) in get("health")]
    low = [(d, k, f"{a}/{b}") for d, k, a, b in hl if b and a < H.count_floor(k, b) * b]
    print(f"    점검표 {len({d for d, *_ in hl})}개 로그의 건수를 지금 기준에 넣음 → 울림 {low}")
    ex = [(a, b) for _, k, a, b in hl if k == "extra"]
    print(f"#12 보충표 건수 {len(ex)}번 가운데 평소의 90% 밑(패치 기준) {sum(a < .9 * b for a, b in ex)}번")
    c18 = [k for d, xs in L.items() if "20261118_2010" in d for k, _ in xs]
    print(f"    11/18 당시: '이상 없음' {'clean' in c18} · 'all python steps exited 0' {'ok' in c18}")
    print(f"\n#13 안쪽 단계의 0 아닌 종료: {Counter(re.sub(r'^.*?: ', '', v[0]) + ' → ' + v[1] for _, v in get('inner'))}")
    print(f"    .bat 이 모은 실패: {[(d[-13:-5], v[0].strip()) for d, v in get('warn')]}")
    print(f"\n#17 토큰을 못 읽어 안 나간 날 {[d[-13:-5] for d, _ in get('token')]} · 전송 실패 {len(get('tgfail'))} · 중간에 멈춘 배치 {len(get('stop'))} · push 실패 {sorted({d[-13:-5] for d, _ in get('push')})}")


def cells():
    """#12 — 상위 10 칸 가운데 매수일(t+1) 시세가 본 표에 없는 수 / 보충표를 합친 뒤 없는 수. 가격 값은 쓰지 않고 있는지만 본다."""
    def rd(sql, db, *a):
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            return pd.read_sql(sql, c, params=a)
        finally:
            c.close()
    M = {"lv_b": ("lowvol_scores", "lowvol_score"), "lv_a": ("lowvol_scores", "lowvol_score"), "lv_e": ("lowvol_scores", "lowvol_score"), "mom_a": ("lowvol_scores", "lowvol_score"), "sm_a": ("lowvol_scores", "lowvol_score"),
         "v30": ("v3_scores", "final_score_v3"), "v32a": ("v3_scores", "final_score_v3"), "sv_a": ("wu_scores", "wu_score"), "le_a": ("wu_scores", "wu_score"), "qs_a": ("wu_scores", "wu_score"), "px_a": ("wu_scores", "wu_score")}
    top = lambda t, c: rd(f"SELECT run_id,market,ticker,model_id FROM (SELECT run_id,market,ticker,model_id,ROW_NUMBER() OVER (PARTITION BY model_id,run_id,market ORDER BY {c} DESC) rn FROM {t} "
                          f"WHERE {c} IS NOT NULL AND model_id IN ({','.join(repr(m) for m in M if M[m][0] == t)})) WHERE rn<=10", REPO / "history.db")
    has = lambda t: rd(f"SELECT ticker,date FROM {t} WHERE date>='20260601' AND close>0", lb.OHLCV_DB)
    with ThreadPoolExecutor(3) as ex:
        a, b = ex.submit(has, "daily_ohlcv"), ex.submit(has, "daily_ohlcv_extra")
        S = pd.concat([f.result() for f in [ex.submit(top, *x) for x in sorted(set(M.values()))]]); a, b = a.result(), b.result()
    days = sorted(a.date.unique()); nxt = dict(zip(days, days[1:]))
    S["run_id"] = S.run_id.astype(str); S = S[S.run_id.isin(nxt) & (S.run_id >= S.model_id.map(lb.REG_DATE).fillna("20260601"))]
    k = S.ticker.astype(str).str.zfill(6) + S.run_id.map(nxt); main = set(a.ticker + a.date); both = main | set(b.ticker + b.date)
    S["no_main"], S["no_both"] = ~k.isin(main), ~k.isin(both)
    g = S.groupby("model_id").agg(칸=("ticker", "size"), 본표에_없음=("no_main", "sum"), 합친_뒤에도_없음=("no_both", "sum"))
    print("\n#12 상위 10 칸의 매수일 시세(칸 수만 · 이중실행 등 게이트는 안 거름)\n" + g.sort_values("본표에_없음", ascending=False).to_string())


if __name__ == "__main__":
    logs(); cells()
