# -*- coding: utf-8 -*-
"""batch_check.py — 배치 뒤 점검(읽기 전용 · 약 3분 · 화면 출력만)

2026-12-16 배치 점검 때 임시 폴더에서 쓰던 `chk1216.py` 를 옮긴 것(2026-12-20 · 사용자 요청). 바꾼 것은 머리뿐이다:
날짜를 손으로 고치던 줄을 인자로 받고(없으면 시세 표의 마지막 날), 경로를 이 파일 위치 기준으로 잡는다
(저장소 = 이 파일의 두 단계 위 폴더 — 폴더 이름이 무엇이든 · 시세 DB = 환경변수 OHLCV_DB, 없으면 이웃 폴더 `../dh-q7m3k-data/ohlcv.db` — `leaderboard.py` 와 같은 규칙).

  python -X utf8 research/batch_check.py            # 시세 표의 마지막 거래일 + 그 앞 4거래일
  python -X utf8 research/batch_check.py 20261218   # 그날까지의 5거래일

보는 것: A 시세 DB 표별 최근 행 수 · B history 표별 행 수(직전 4일 범위를 5% 넘게 벗어나면 ***) · C 빈칸 비율이 커진 칸 ·
D 모델별 행 수 · E 가격·수급(전날과 같은 종가 · 하루 30.5% 넘게 움직인 종목 · 수급 없는 종목 · stage1 가격 불일치) ·
F 시장 점수 · G 대형(종가 빈칸 · 상위 300/500 드나듦) · H 로그(끝 줄 · 예비 경로 · 404 · 실패 줄).
주의: '하루 30.5% 넘게 움직인 종목'은 DB 종가 기준이다 — 2026-09-14 부터 DB 종가는 공식 종가가 아니라 그 때문에 걸릴 수 있다(`pitfalls/data.md`).
     history.db 의 stage 표는 run_id 색인이 없어 C 가 느리다. 배치가 도는 시간(평일 20:10~)에는 끝난 것을 확인한 뒤에 돌린다.
"""
import sqlite3, os, re, sys, collections
from pathlib import Path
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
REPO = Path(__file__).resolve().parent.parent
OHLCV = Path(os.environ.get('OHLCV_DB', str(REPO.parent / 'dh-q7m3k-data' / 'ohlcv.db')))
def ro(p):
    return sqlite3.connect('file:' + Path(p).resolve().as_posix() + '?mode=ro', uri=True)
o = ro(OHLCV); h = ro(REPO / 'history.db')
S = lambda q, *a: o.execute(q, a).fetchall()
H = lambda q, *a: h.execute(q, a).fetchall()
END = sys.argv[1] if len(sys.argv) > 1 else '99999999'
D = sorted(r[0] for r in S('select distinct date from daily_ohlcv where date<=? order by date desc limit 5', END))
if len(D) < 5:
    sys.exit(f'거래일이 5개 미만이다: {D}')
T = D[-1]; P = D[-2]
print('점검 날짜', D)
print('== A. 시세 DB 표별 최근 날짜 행수')
for (t,) in S("select name from sqlite_master where type='table' order by name"):
    cols = [c[1] for c in o.execute(f'pragma table_info("{t}")')]
    d = next((c for c in ('date', 'trade_date', 'ymd', 'bas_dd', 'asof') if c in cols), None)
    if d:
        print(' ', t, S(f'select {d},count(*) from "{t}" group by {d} order by {d} desc limit 5'))
print('== B. history 표별 행수(D 순서) — 오늘 값이 직전 4일 범위를 5% 넘게 벗어나면 ***')
for (t,) in H("select name from sqlite_master where type='table' order by name"):
    cols = [c[1] for c in h.execute(f'pragma table_info("{t}")')]
    if 'run_id' not in cols:
        continue
    n = [H(f'select count(*) from "{t}" where run_id=?', d)[0][0] for d in D]
    if any(n):
        lo, hi = min(n[:4]), max(n[:4])
        print(' ', t, n, '***' if n[4] < lo * .95 or n[4] > hi * 1.05 else '')
print('== C. 빈칸 비율이 최근 4일보다 5%p 이상 커진 칸')
for t in ('stage1_oversold', 'stage2_filtered', 'stage3_final', 'v3_scores', 'lowvol_scores', 'wu_scores', 'large_universe', 'large_final'):
    cols = [c[1] for c in h.execute(f'pragma table_info("{t}")')]; out = []
    for c in cols:
        r = []
        for d in D:
            n, k = h.execute(f'select count(*), sum(case when "{c}" is null or "{c}"=\'\' then 1 else 0 end) from "{t}" where run_id=?', (d,)).fetchone()
            r.append((k or 0) / n if n else None)
        if None not in r and r[4] - max(r[:4]) >= .05:
            out.append((c, [round(x, 2) for x in r]))
    print(' ', t, out or '이상 없음')
print('== D. 모델별 행수')
for t in ('v3_scores', 'lowvol_scores', 'wu_scores'):
    cols = [c[1] for c in h.execute(f'pragma table_info("{t}")')]
    m = next(c for c in ('model_id', 'model', 'model_version') if c in cols)
    for (i,) in H(f'select distinct {m} from {t} where run_id>=? order by 1', D[0]):
        print(' ', i, [H(f'select count(*) from {t} where run_id=? and {m}=?', d, i)[0][0] for d in D])
print('== E. 가격·수급')
main = {d: dict(S('select ticker,close from daily_ohlcv where date=?', d)) for d in D}
ext = {d: dict(S('select ticker,close from daily_ohlcv_extra where date=?', d)) for d in D}
sus = dict(S('select ticker,is_suspended from daily_ohlcv where date=?', T))
vol = dict(S('select ticker,volume from daily_ohlcv where date=?', T))
for a, b in ((D[2], P), (P, T)):
    k = main[a].keys() & main[b].keys()
    print('  전날과 같은 종가', b, sum(main[a][x] == main[b][x] for x in k), '/', len(k))
big = [(t, main[P][t], c) for t, c in main[T].items() if main[P].get(t) and abs(c / main[P][t] - 1) > .305]
print('  하루 30.5% 넘게 움직인 종목', big)
f = {d: {r[0] for r in S('select ticker from daily_flows where date=?', d)} for d in D}
miss = (main[T].keys() | ext[T].keys()) - f[T]
print('  수급', {d: len(f[d]) for d in D}, '오늘 시세 있고 수급 없는', len(miss), '그중 거래 있는 것', [t for t in miss if vol.get(t) and not sus.get(t)][:20])
rows = H('select ticker,name,price from stage1_oversold where run_id=?', T)
bad = [(t, n, p, main[T][t], sus.get(t)) for t, n, p in rows if t in main[T] and abs(float(p) - main[T][t]) > .5]
print('  stage1 가격 불일치', len(bad), '/', len(rows), '거래중인 것', [b for b in bad if not b[4]])
print('  시세표에 아예 없는 stage1', [(t, n) for t, n, p in rows if t not in main[T] and t not in ext[T]][:10])
for t in ('stage3_final', 'large_final'):
    k = {r[0] for r in H(f'select ticker from {t} where run_id=?', T)}
    print('  ', t, '중 수급 없는 종목', sorted(k & miss)[:15])
print('== F. 시장 점수')
c = ['regime_score', 'regime_kospi_score', 'regime_fx_score', 'regime_flow_score', 'foreign_kospi_5d_raw_억', 'foreign_proxy_success', 'foreign_proxy_total']
for d in D:
    for m in ('kospi', 'kosdaq'):
        print(' ', d, m, h.execute('select distinct ' + ','.join(f'"{x}"' for x in c) + ' from stage1_oversold where run_id=? and lower(market)=?', (d, m)).fetchall())
print('  시장별 수:', [(d, H('select lower(market),count(*) from stage1_oversold where run_id=? group by 1', d), H('select lower(market),count(*) from stage3_final where run_id=? group by 1', d)) for d in D])
print('== G. 대형')
for t in ('large_universe', 'large_final'):
    print(' ', t, '종가 빈칸', H(f'select run_id,sum(close is null),count(*) from {t} where run_id>=? group by run_id', D[0]))
for N in (300, 500):
    s = {d: {r[0] for r in H('select ticker from large_universe where run_id=? and marcap_rank<=?', d, N)} for d in D}
    print('  상위', N, '어제→오늘 들어옴', s[T] - s[P], '나감', s[P] - s[T], '| ' + D[2] + '→오늘 들어옴', s[T] - s[D[2]], '나감', s[D[2]] - s[T])
print('== H. 로그 비교(끝 줄·예비 줄)')
for d in D:
    p = str(REPO / 'logs' / f'auto_run_{d}_2010.log')
    if not os.path.exists(p):
        print(' ', d, '로그 없음'); continue
    x = open(p, encoding='utf-8', errors='replace').read()
    pat = ['대상 구성:[^\n]*', '외인 proxy[^\n]*', '최신일 보유[^\n]*', '예비[^\n]*', '404[^\n]*', 'Traceback', r'실패 [1-9]\d*[^\n]*', '캐시[^\n]*목록[^\n]*', r'\[OK\][^\n]*', '부분[^\n]*실패[^\n]*']
    print(' ', d, len(x))
    for q in pat:
        for v, n in collections.Counter(re.findall(q, x)).most_common(4):
            print('     ', n, v[:170])
