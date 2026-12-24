# 2026.12.21 — 12/24(KRX 점검일)를 결손일로 등록 · 그날 저변동 점수를 다시 쓰지 않게 막는다 (D95 · 판정·점수 0-diff)

## 무엇이 바뀌었나
- `lowvol_score.py`: 다시 쓰지 않는 run(`PROTECTED_RUNS`)에 `20261224` 를 더했다(집합 한 항목 + 주석). `--run 20261224`·`--full`·증분 어느 길로도 그날 행은 지우지도 새로 쓰지도 않는다.
- `research/lib/verdict_util.py`: 결손일 표(`MISSING_DAYS`)에 `20261224` — v3 "가치 점수 없이 채점" · lowvol "ROE 없이(중립값) 채점" · large "그날 미적재 — 복구 뒤 뒤늦게 적재(D94)".
- 사본: `research/frozen_snapshots/lowvol_scores_20261224.csv`(655행) · `v3_scores_20261224.csv`(692행) — `history.db` 를 읽기 전용으로 열어 그대로 뽑았다.
- `tests/test_lowvol_score_rules.py` 한 줄(12/24 가 보호 목록에 있는지) · `VERDICT_CHECKLIST.md` 3-1 에 12/24.

## 왜
- 12/24 배치 때 KRX 정보데이터 사이트(data.krx.co.kr)가 점검 화면(503)을 돌려줬다(로그 `logs/auto_run_20261224_2010.log` 55·203·266행 — 로그인 실패가 아니다 · 비밀번호 기한과 무관).
  - `valuation_daily` 12/24 행 0 → `large_score` 가 가치 파일이 없어 멈춤 → `large_final` 에 12/24 run 없음.
  - `stage3_final.roe_value` 12/24 346행 전부 빈 칸 → lv_e·lv_b 147행 모두 ROE 없이(중립값) 채점 · v3 는 가치 점수 없이 채점.
- 8/24·11/23 과 같은 종류다. 11/23 때는 사흘 뒤 배치가 그날 ROE 칸을 뒤늦게 채워, 다시 계산하면 점수가 달라지는 상태가 됐다(D50·D51). 같은 일이 생기기 전에 막는다.
- 판정 동결 중이지만 사용자가 예외로 승인했다(D95 — "실시간 상태 보호와 결손 기록"). 12/24 는 lv_e 2차 창 안의 앵커다.

## 어떻게 + 검증
- 점수는 다시 계산하지 않았다 — `lowvol_score.py` 를 돌리지 않았고 DB 는 읽기만 했다. 사본은 지금 DB 값 그대로다(sha256 앞 16자 lowvol 88f18d1d8961f2c2 · v3 7f30600565182ac7).
- `python -m py_compile lowvol_score.py research/lib/verdict_util.py` 통과 · 세 파일 모두 CRLF 유지.
- `tests/test_verdict_util.py`: 전에는 "보관 파일에서 찾은 결손일이 표에 없다: ['20261224']" 로 실패 → 통과(결손일 ['20260824', '20261123', '20261224']).
- `tests/test_lowvol_score_rules.py` 30개 통과(spec_hash 골든 포함 — 모델 정의 불변).
- `python tests/run_tests.py` 전체 통과.

## 영향 범위
- **판정·점수 0-diff**: 얼린 점수·모델 정의·판정 계산은 그대로다. 달라지는 것은 ① 앞으로 12/24 저변동 행이 다시 계산되지 않는다는 것 ② 판정 도구가 12/24 를 결손일로 알리고 '뺀 값'을 요구한다는 것.
- 새 저변동 모델을 나중에 백필해도 12/24 행은 생기지 않는다(보호 run 은 새 모델 백필도 건너뛴다 — 8/24·11/23 과 같다).
- 남은 것: 대형 12/24 뒤늦은 적재(D94 — KRX 복구 뒤 사용자가 시킬 때) → 적재하면 결손일 표 'large' 문구에 날짜.
