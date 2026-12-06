# REQUEST — 12/05 변경 셋 점검: 시총 칸 대비·토큰 재시도 코드 · 12/04 다시 적재 · 결정 장 줄이기 (Claude → Codex, 2026-12-06 작성)

읽기만 하는 점검이다. 저장소 파일·DB 를 고치지 않는다(DB 는 `mode=ro`). 수집기·배치·배포를 실행하지 않는다. `.env`·토큰은 읽지 않는다.
답은 `research/handoff/REPLY_20261206_dec05_review.md` 한 파일. 실측(직접 확인)과 추정을 구분해 적는다.
**언제**: 12/07(월) 배치 **전에** 한다(사용자 결정 — 배치 전에 고칠 것을 찾으려는 것). 12/07 배치 로그는 아직 없다 — 실제 작동 확인은 Claude 가 배치 뒤에 따로 한다. **12/07(월) 20:10 배치 시작 전에 끝낸다**(평일 20:10~22:30 은 DB 를 열지 않는다). 일요일 20:00 주간 리캡(1~2분)과 겹치면 그동안만 DB 조회를 쉰다.
**순서**: 아래 "볼 것"을 먼저 스스로 확인하고 결론을 적은 뒤에 worklog 두 건(`worklog/2026-12-05_marcap_blank_flows_fail.md` · `worklog/2026-12-05_decisions_room.md`)과 패치노트 `patch_note/20261205_marcap_blank_token_retry.md` 를 읽는다(Claude 의 설명을 먼저 보면 독립 확인이 아니다). 순서를 못 지켰으면 그렇게 적는다.

## 경로
- 저장소: `C:\Users\SAMSUNG\Documents\GitHub\dh-q7m3k` — `history.db` 는 이 폴더 바로 아래.
- 시세·수급 DB: `C:\Users\SAMSUNG\Documents\GitHub\dh-q7m3k-data\ohlcv.db`(저장소 밖 옆 폴더). 접근이 막혀 있으면 우회하지 말고 그 항목을 "모름(접근 불가)"로 적는다.
- 포지션 트래커(`..\Position-Tracker-Web`)는 대상이 아니다. 열지 않는다.

## 대상 커밋 (main)
- `3ea9ed3` 시총 칸 빈 날 대비 · KIS 토큰 재시도 · 12/04 v30·v32a 다시 적재(D58) · 공개 페이지 바로잡기
- `c0b53b2` 결정 장 자리 내기(D59) — 문서만

## 볼 것
1. **코드(`3ea9ed3` 의 `listing_cache.py` · `large_universe.py` · `screener_fdr_v2_6.py` · `kis_flows.py` · `notify_telegram.py`)**
   - 가. 시총이 멀쩡한 날 결과가 고치기 전과 같은가(외인 proxy 10종목 · 대형 유니버스 순위). 시총 칸이 일부만 빈 날·종가나 주식수도 빈 날에 엉뚱한 값이 들어갈 길이 있는가. `fill_marcap` 의 DB 대체(본 표·보충표의 '각 표 최신일')가 날짜가 다른 두 표를 섞어 문제를 낼 수 있는가.
   - 나. **월요일 배치에서 터질 길**: 배치 순서(`run_all_and_diversify.bat`)대로 따라가며 이 수정이 다른 단계와 부딪칠 곳이 있는가 — 예: 표식 파일(`../dh-q7m3k-data/listing_marcap_blank.json`)이 없을 때·지난 날짜일 때 · `listing_cache` 를 부르는 단계가 예비 캐시(`../dh-q7m3k-data/listing_cache.json`)를 덮어쓰는 순서 · `large_universe.py` 의 종료코드 1 이 배치의 `FAILED` 목록·텔레그램 첫 줄로 이어지는지. 12/03·12/04 로그(`logs/auto_run_20261203_2010.log` · `logs/auto_run_20261204_2010.log`)의 상황을 고친 코드에 넣으면 어떻게 됐을지도 읽어서 따라가 본다(실행하지 않는다).
   - 나-2. Claude 가 12/07 배치 뒤에 볼 항목(`worklog/2026-12-05_decisions_room.md` '다음 세션 시작점' 1 — 이 문서는 '볼 것'을 다 본 뒤에 읽는다)이 이 수정의 작동을 확인하기에 충분한가. 빠진 확인 항목이 있으면 적는다.
   - 다. 토큰 재시도: 접속 실패 → 재시도 → '1분당 1회' 거절로 이어질 때 기다림이 맞게 이어지는가 · 모두 실패하면 예외가 단계 실패로 잡히는가(배치의 `FAILED` 목록).
   - 라. `large_universe.py` 가 유효 종목 500 미만이면 종료코드 1 로 끝나는데, 그 뒤 `catalyst_large.py`·`large_score.py` 가 **전날 run 을 다시 채점해 다시 쓰는 길**이 남아 있다(결정 대기 19 — `DECISIONS_PENDING.md`). 실제 위험(값이 달라질 수 있는 재료 — 자사주 공시·가치 CSV·수급)과, 같은 모양의 길이 다른 단계(저변동·wu·리더보드 등 '최신 run' 을 고르는 스크립트)에도 있는지.
2. **12/04 다시 적재(D58 — `DECISIONS_LOG.md` D58 절, 정정 포함)**
   - `history.db`: 바뀐 것이 정한 범위뿐인가 — `v3_scores` 12/04 의 v30·v32a 650행 · `stage3_final` 12/04 수급 네 칸 · 12/03·12/04 의 시장 점수 칸 · 12/04 옛 v2.6 수급 점수와 stage1·stage2 수급 네 칸, 그 합계 칸. 전 값 사본(`research/frozen_snapshots/v3_scores_20261204_before_fix.csv` · `stage3_supply_20261204_before_fix.csv` · `legacy_regime_supply_20261203_04_before_fix.csv`)과 견줘 그 밖의 행·칸이 달라진 곳이 없는가.
   - 12/04 의 v30·v32a 점수가 지금 코드(`v3_rescore.py` → `shadow_run.py`)와 지금 `stage3_final` 로 다시 계산한 값과 같은가. 12/04 밖 날짜의 동결 점수가 그대로인가.
   - 이 처리가 v32a 판정(≈12/21 — `PROMISES.md` P04·P28)과 lv_e 2차 창(P07)에서 빠질 구멍이 있는가.
3. **결정 장 줄이기(`c0b53b2` — 문서)**: 기계 대조(글자 같음)는 끝났다. 사람 눈이 필요한 것만 본다 — `DECISIONS.md` 의 D23·D26·D29·D33·D34·D35·D38·D39 에서 지운 조항(각 절의 '장에서 뺀 것', `DECISIONS_LOG.md` 끝 '옮긴 원문 — 2026-12-05')이 **정말 끝났거나 정본에 그대로 있는가**. 지금도 지켜야 하는 제한이 장에서 빠졌으면 짚는다.
4. **기록의 정확성**: 위를 다 본 뒤 worklog 두 건·패치노트를 읽고, 사실과 다른 문장·확인 없이 단정한 문장을 짚는다.

## 답 형식
- 항목별로 `이상 없음 / 고칠 것 / 모름` + 근거(파일:줄 또는 실행한 조회).
- 고칠 것은 심각도(지금 / 판정 전 / 언젠가)와 함께. 직접 고치지 않는다.
- 끝에 "질문" 절.
