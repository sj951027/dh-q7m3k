# patch_note/ — 변경 이력 (2026-08-16 도입)

**현재 버전: 2026.12.29** (버전 = 최신 패치노트의 버전)

> **역할 분담**: 지식 문서(PROJECT_KNOWLEDGE 등)는 "현재 상태·설계 결정"의 정본,
> `patch_note/`는 "무엇이 언제 왜 어떻게 바뀌었나"의 이력. 연구 산출물은 research/ (별개).
> 프로그램 파악 시 지식 문서 + 최근 패치노트를 함께 읽는다.

## 작성 규칙

- **버전 체계(CalVer)**: `연도.월.차수` (예: 2026.08.1 → 08.2 → …, 9월 첫 변경은 2026.09.1).
  ⚠ v숫자 형식 금지 — v2.6(엔진)·v3(트랙)·v30(모델)·PTW v5.x와 이름공간 충돌.
  버전은 노트 제목(H1)에 병기하고, 이 README의 '현재 버전'을 함께 갱신한다.
  모델 스펙은 model_id가, 엔진은 v2.6이 각자 버전 관리 — 이 버전은 운영·표시·파이프라인의 시점만 담당.
- **파일명**: `YYYYMMDD_주제.md` (예: `20260812_lowvol_gate_stage1.md`). 같은 날 여러 건이면
  주제로 분리하거나 한 파일에 절로 묶기 — 세션 단위 1파일이 기본.
- **작성 시점**: 코드·표시·파이프라인·운영 설정이 바뀌는 세션의 마지막에 1건.
  연구만 한 세션(research/만 생성)은 생략 가능 — RESEARCH_*.md가 그 역할.
- **필수 항목** (PTW 템플릿 차용):
  1. **그래서 뭐가 바뀌나** — 사용자 눈에 보이는 변화 한두 줄
  2. **왜 바꿨나** — 문제·근거 (사건이면 원인 분석 포함)
  3. **어떻게** — 바뀐 파일 목록 + 핵심 구현 + 검증 방법(0-diff·py_compile·실렌더 등)
  4. **영향 범위** — 점수·판정에 영향 있는지 (없으면 "판정·점수 0-diff" 명시)
- 소급 작성은 하지 않는다(2026-08-11 이전 이력은 코드 주석·VERDICT·git이 담당).
  단 도입 주간(08-11~15)은 시작 사료로 백필돼 있음.

- [20261231_naver_count_limit.md](20261231_naver_count_limit.md) — **2026.12.29** 네이버 일봉이 3,000개 넘는 요청을 막은 것을 우회(P70 · D130) — 필요한 만큼만 나눠 받는다 · 수집·스크리너 폴백·사후 검증 세 곳 · 판정·점수 0-diff
- [20261230_price_krx_scoreboard_extra.md](20261230_price_krx_scoreboard_extra.md) — **2026.12.28** 시세·KRX 실패를 종료코드·알림으로(P58 ②-a) · 백업 폴더의 남은 `.part` 정리 · 성적표·따라사기에 보충표 합치기(P59 12a) — **화면의 참고 성적과 줄 순서가 2027-01-04 배치부터 바뀜** · 판정·점수 0-diff
- [20261229_holidays_2027.md](20261229_holidays_2027.md) — **2026.12.27** 2027년 평일 휴장일 15일을 `skip_dates.txt` 에 더함(P47 ③) — 그날 배치를 건너뜀 · 코드 무변경 · 판정·점수 0-diff
- [20261228_alerts_backup.md](20261228_alerts_backup.md) — **2026.12.26** 조용한 실패 패치 첫 묶음(P58 · D119): 안쪽 단계 실패·배포 전 중단·KIS 실패 5% 이상을 알림으로 · 배치 끝 표식 · 열리는 것이 확인된 백업만 남김 · 판정·점수 0-diff
- [20261225_silent_failure_display.md](20261225_silent_failure_display.md) — **2026.12.25** 실패한 날이 "이상 없음"으로 나가던 길 셋 막기(D104 · 이슈 #11 표시 부분 · #17-1 · #18-1) — 리더보드 갱신 대기 날에도 경고를 실음 · 시세가 멈춘 날 ⚠️ · KIS 건수 기준 50% → 90% · 판정·점수 0-diff
- [20261225_shadow_kis_valuation.md](20261225_shadow_kis_valuation.md) — **2026.12.24** KIS 현재가 PER/PBR/EPS/BPS 나란히 쌓기 준비(D101) — 배치·알림·백업 뒤 · 스위치 파일이 있을 때만(지금 꺼짐 · 12/28 P50 확인 뒤 켬) · 판정·점수 0-diff
- [20261224_krx_nologin.md](20261224_krx_nologin.md) — **2026.12.23** KRX 를 로그인 없이 조회한다(P50 · D100) — 회원 정보 파기·비로그인 전환 공지 · pykrx 의 자동 로그인 두 길을 `krx_public.py` 하나로 막음 · 12/23 저장값과 모두 같음 · 판정·점수 0-diff
- [20261224_lve_window2_date.md](20261224_lve_window2_date.md) — **2026.12.22** 공개 화면·문서의 lv_e 2차 창 날짜를 ≈12/30 → ≈1/4 로(장부 P07) · 이 목록에 없던 8~10월 노트 64건 채움 · 표시·문서 전용 · 판정·점수 0-diff
- [20261224_krx_maintenance_missing_day.md](20261224_krx_maintenance_missing_day.md) — **2026.12.21** 12/24(KRX 점검일)를 결손일로 등록 · 그날 저변동 점수를 다시 쓰지 않게 막고 사본(D95 — 판정 동결 중 예외) · 판정·점수 0-diff
- [20261222_issue9_short_flows_credit_keep.md](20261222_issue9_short_flows_credit_keep.md) — **2026.12.20** 신용잔고가 30거래일 뒤 매일 지워지던 것을 막는다(이슈 #9 · D88 — 판정 동결 중 예외) · `kis_flows.upsert_short` 한 함수: 신용 세 칸만 새 값이 비면 있던 값을 지킨다 · DB 사본 전후 대조 공매도·대차 0-diff · 신용 유실 3,137행 → 0 · 판정·점수 0-diff · 12/23 배치 뒤 확인(P44)
- [20261221_dart_status_backfill_extra_readjust.md](20261221_dart_status_backfill_extra_readjust.md) — **2026.12.19** DART 요청 제한(020)을 재시도하고 캐시에 넣지 않는다(재시도 목록의 '1020' 은 오타였다 · 이슈 #6) · `dart_backfill.py` 가 연결 실패를 메시지 칸에서 가른다 — 연속 실패 중단이 이제 걸린다(이슈 #5) · 보충표 수집기가 수정주가 재조정을 감지해 전 기간을 다시 받는다 + `--tickers`(이슈 #7). 평소 날 0-diff · **판정·점수 0-diff**
- [20261220_fin_gap_wording_official_close.md](20261220_fin_gap_wording_official_close.md) — **2026.12.17** 텔레그램 재무 결손 경고가 '연결 실패'와 '자료 없음'을 갈라 적는다(D76 · 기준 5%·30종목 그대로) · v32a 공식 종가 병기 스크립트(D74 · P34 — 판정 도구는 그대로) · 배치 점검 스크립트 `research/batch_check.py`. 판정·점수 0-diff. · **2026.12.18(같은 날 저녁 추기)** 검토 뒤 보완 다섯: 공식 종가 스크립트가 다시 안 받아진 수급표 행을 빈 칸으로(D77) · 비율 칸에 조정/튐 표시 · 경고 문구의 '자료 없음'은 013 만, 다른 코드는 따로(D78) · 값 막힘 자동 시험 · `batch_check.py` 경로. 판정·점수 0-diff.
- [20261215_large_fallback_close.md](20261215_large_fallback_close.md) — **2026.12.15** FDR 목록 404 날 대형 유니버스가 본 시세 표 종가만 읽어 상위 500 중 52종목의 종가가 비던 것(12/15) → 보충표의 같은 날 종가로도 채움. 평소 날 0-diff · **판정·점수 0-diff** · **(같은 날 추기 · 2026.12.16)** 같은 404 날 외국인 상위 10 을 낡은 내장 목록 대신 저장해 둔 대형 목록에서 뽑음(코스닥 시장 점수가 1점 틀렸다 — 9/08·12/02·12/15 기록은 그대로 둠)
- [20261214_data_health_earn_query.md](20261214_data_health_earn_query.md) — **2026.12.13** 자료 점검의 실적 증분 수집 갈래가 '행이 저장된 날'만 봐서, 수집은 돌았는데 새 보고서가 없던 12/14 에 '2거래일 뒤처짐'(텔레그램 제목 '확인 필요')으로 잘못 알림 → 수집기가 조회에 성공한 날(`earnings_meta.last_end`)도 본다. 수집이 정말 멈추면 그대로 경고. **판정·점수 0-diff(표시만)** · **(같은 날 추기 · 2026.12.14)** 상장 변화 갈래도 같은 구멍을 미리 막음 — 표를 만드는 계산을 다시 해 보고 적을 변화가 없던 날은 정상으로 침(수집기는 그대로)
- [20261212_capacity_structure.md](20261212_capacity_structure.md) — **2026.12.12** 지식 장·결정 장 용량을 구조로 푼다(P33 · D71): 매 세션 읽는 장에는 살아 있는 것만 — 지식 장은 색인 줄 근거 칸을 비우고 닫은 축 16개는 이름만(`knowledge/closed.md`) · 결정 장은 한 분야 결정 16행을 `decisions/` 주제 파일로 · 장부 시험 [7]·[8] · 세션 끝 감시 · 기억 없는 시험 20문항(보강 뒤 바꾼 뒤 0/42·0/42). **판정·점수 0-diff(문서·문서 검사만)**
- [20261212_verdict_tools_late_days.md](20261212_verdict_tools_late_days.md) — **2026.12.11** 판정 도구 보완 2차(P32 · 절차서 3-2): 사후 적재일 알림 · v32a `--before-fix`(12/04 를 고치기 전 사본 점수로 낸 참고 묶음) · 대형 상태 파일에 사후 적재일을 뺀 일간 값 · 감도 절을 본문과 같은 칸으로 · 판정 문서의 독립 계산 주체를 보조 세션으로(D70). 주지표 계산 줄 불변. **판정·점수 0-diff**
- [20261212_lowvol_full_guard.md](20261212_lowvol_full_guard.md) — **2026.12.10** `lowvol_score.py --full` 은 점수가 이미 있으면 멈춘다(D67 · K45): 확인 인자 `--i-know-frozen-scores-change` 를 줘야 돌고 빈 표(최초 백필)는 그대로. 평소 배치·`--run` 은 그대로(DB 사본 대조). **판정·점수 0-diff**
- [20261212_signal_half_wording.md](20261212_signal_half_wording.md) — **2026.12.9** 텔레그램 🚦 코스닥 단서 줄의 '뿐'은 절반에 못 미칠 때만(D68 ← D65): 60%·83% 에 '뿐'이 붙던 것을 숫자만으로. **판정·점수 0-diff(표시만)**
- [20261212_verdict_drop_sensitivity.md](20261212_verdict_drop_sensitivity.md) — **2026.12.8** 판정 도구 셋에 '하루 뺀 값' 길(P23 · 절차서 3-1): v32a·lv_e 도구 `--drop 날짜`(앵커를 고른 뒤 뺀 감도 절) · 창 안 결손일 알림 · 대형 상태 파일에 결손일 감도 절 · 결손일 표와 시험. 주지표 계산 줄 불변(전후 대조에서 기존 줄 그대로). **판정·점수 0-diff**
- [20261209_telegram_signal_wording.md](20261209_telegram_signal_wording.md) — **2026.12.7** 텔레그램 🚦 문구 개선(D65 · GitHub 이슈 2): 코스피 첫 줄에 행동 라벨(관망/진입 유리/진입 주의 — 코스닥엔 없음) · '두 달 뒤 시장 상승 67% (37/55)' · 코스닥 단서 두 줄 · 상황 줄·판단 줄·칸 이름 줄 삭제. 숫자·통계 정의 그대로 · 판정·점수 0-diff(표시만)
- [20261209_telegram_two_markets.md](20261209_telegram_two_markets.md) — **2026.12.6** 텔레그램 🚦 시장 블록을 코스피·코스닥 두 덩어리로(D62 · GitHub 이슈 1): 코스닥은 자기 등락의 색·칸 이름·자기 과거 기록 — 판단 줄·과매도 줄은 코스피에만 · 0~10 점수 없음. 판정·점수 0-diff(표시만)
- [20261209_silent_failure_paths.md](20261209_silent_failure_paths.md) — **2026.12.5** 실패한 날 조용히 넘어가던 길 다섯 곳 막기: 스크리너 실패 알림 · 텔레그램 재시도와 종료코드 · 마지막 올리기 실패를 실패 단계로 · 자동 커밋을 docs 로 한정 · 미실행 감시 알림 `--fail` + 연말 휴장일 세 줄. 판정·점수 0-diff(알림·올리기 길만)
- [20261207_telegram_signal_block.md](20261207_telegram_signal_block.md) — **2026.12.4** 텔레그램 시장 줄을 🧭 두 덩어리(0~10 점수·칸 이름·과거 기록 12줄)에서 🚦 '오늘 자리' 한 덩어리(급락 뒤 / 급등 뒤 / 둘 다 아님 + 과거형 한 줄 + 근거 숫자)로 — 0~10 점수가 '20거래일 전 대비 자리'라 지수가 빠진 날 거꾸로 움직여 헷갈렸다(D60 · 결정 대기 7 닫음) · 숫자는 성적표 🚦 카드와 같은 11/8 고정값(시험이 대조). 판정·점수 0-diff(표시만)
- [20261205_marcap_blank_token_retry.md](20261205_marcap_blank_token_retry.md) — **2026.12.3** 상장목록의 시총 칸이 빈 채로 온 날(12/03·12/04 — 외인 점수 0 · 대형 0행) 대비: 빈 종목만 종가×주식수로 채움 · 대형 유효 종목이 모자라면 실패 처리 · KIS 토큰 요청 접속 실패 재시도(12/04 수급 미수집) · 텔레그램 안내 줄 · **12/04 v30·v32a 다시 적재(D58)** · 표시용 시장 점수·옛 수급 점수 바로잡고 공개 페이지 다시 올림. 시총 멀쩡한 날 0-diff
- [20261202_listing_fallback_mix.md](20261202_listing_fallback_mix.md) — **2026.12.2** FDR 목록 404 날 예비 목록이 본 시세 표에 148종목을 섞음(보충표 멈춤 · wu 유니버스 936 → 1,020) → 본 표 정리 · 예비 경로를 '어제까지의 본 표 종목'으로 좁힘 · 12/02 le_a·qs_a·px_a·lv_e 다시 적재(D56). 평소 날 0-diff
- [20261201_batch_watch_due_day.md](20261201_batch_watch_due_day.md) — **2026.12.1** 배치 밖 미실행 감시를 '지금 기준'에서 '볼 날 기준'으로(12/01 13:47 가짜 경고 — GitHub 예약이 14시간 20분 늦게 돎 · 금요일 감시는 토요일에 돌아 건너뛰고 있었다) — `.github/workflows/batch_watch.yml`·`.github/scripts/batch_watch_decide.py`·시험 23항목 · 판정·점수 0-diff
- [20261129_protect_0824_value_missing_alert.md](20261129_protect_0824_value_missing_alert.md) — **2026.11.28** lowvol 8/24 동결 점수 보호(11/23 과 같은 방식 — 그날도 KRX 로그인 실패였다) · 가치 자료 없이 채점된 날 텔레그램 ⚠️(D55) — `lowvol_score.py` 재적재 길·`notify_telegram.py` 문구만, 평소 배치 0-diff · v30 2차 창 판정문 추기(라벨 불변) · **KRX 비밀번호 기한 알림**(기한 파일 `krx_password_due.txt` — 3일 전부터 🔔 줄에)
- [20261127_telegram_lines_large_ready.md](20261127_telegram_lines_large_ready.md) — **2026.11.27** 텔레그램 🧭 긴 줄을 둘로(휴대폰에서 여전히 꺾임 — D54 가 D49 형식을 고침) · "ls_t1 → 판정 가능"은 주간 앵커 8개가 찰 때만(11/11 부터 틀린 안내였다) — `buy_context.py`·`notify_telegram.py` 문구만, 판정·점수 0-diff
- [20261127_pitfalls_split.md](20261127_pitfalls_split.md) — **2026.11.26** 함정 장을 '항상 한 줄' + 주제별 파일 넷(`pitfalls/`)으로 나눔(D52 · 원문 25줄 글자 그대로 · 4,891B → 3,230B) · 검사 장치 [6]·세션 끝 검사에 주제 파일 반영 · **결정 장 자리 내기(D53)**: 대기 목록 14묶음 → `DECISIONS_PENDING.md` 글자 그대로 · D46~D52 를 이력 절 제목 그대로 한 줄씩(15,000B → 13,758B) · 문서·검사 장치만, 판정·점수 0-diff
- [20261126_lowvol_protected_run.md](20261126_lowvol_protected_run.md) — **2026.11.25** lowvol 11/23 동결 점수를 다시 쓰지 못하게(D51) — `lowvol_score.py` 재적재 길만(`PROTECTED_RUNS`), 평소 배치 0-diff · 그날 점수 사본 `research/frozen_snapshots/` · `--full` 은 다른 날 점수도 바꾼다는 것 실측
- [20261126_telegram_compass_short.md](20261126_telegram_compass_short.md) — **2026.11.24** 텔레그램 🧭 시장 줄을 짧은 네 줄로(D49 · 긴 줄이 꺾여 들쭉날쭉하던 것) — `buy_context.py` 문구만, 숫자 그대로 · **배포 실패 알림 손질**(전송 실패를 실패로 · 문구에서 원인 단정 뺌 — Codex 점검) · 절차서 3-1 에 lowvol 11/23(D50) · 판정·점수 0-diff
- [20261125_deploy_pages_action_versions.md](20261125_deploy_pages_action_versions.md) — **2026.11.23** 페이지 배포 설정: **올리기와 배포 사이 20초 대기**(이걸로 고쳐짐 — 11/25 23:21 성공, 공개 페이지 11/25 확인) + 도구 버전 네 줄 올림(이것만으로는 안 고쳐짐) — 11/24~25 "Found 0 artifact(s)" 거듭 실패 대응 · 배포 실패 텔레그램 알림 + 시험 스위치(`test_alert`) · 11/26 자동 배포로 재확인 · 판정·점수 0-diff
- [20261121_knowledge_cards_move.md](20261121_knowledge_cards_move.md) — **2026.11.22** 지식 장 옛 행 25개(12월 판정 3건과 무관한 것)를 카드로 옮김(D45 · 원문 글자 그대로, 색인 한 줄만 남김 · 23,665B → 20.6KB) · 지식 검사가 카드 링크도 봄 — 판정·점수 0-diff(문서만)
- [20261116_verdict_tools_prep.md](20261116_verdict_tools_prep.md) — **2026.11.21** 12월 판정 3건의 도구 준비(결과 전): ls_t1 경계 테스트 30개 · v32a 판정 도구(D20·해석표·체결 한도·자리바꿈, 40개 전엔 값 숨김) · lv_e 2차 창 도구(창 시작 20261104·시총 5분위 감도) · 공용 `research/lib/verdict_util.py` · 리허설 대조 차이 0 · `large_verdict.py` 표에 계산분 병기(전후 차이 0 줄) · 판정·점수 0-diff
- [20261116_large_verdict_two_definitions.md](20261116_large_verdict_two_definitions.md) — **2026.11.20** 대형 ls_t1 판정: 순위 상관을 전 유니버스·시장별 평균 두 가지로 각각 판정해 낮은 쪽 라벨(D44) · `large_verdict.py` 에 `pooled_ic`·`label_one`·`combine`·감도·참고 줄 · 전후 비교 시장별 줄 6개 같음·라벨 '대기' 불변 · 점수·다른 모델 0-diff
- [20261115_decisions_log.md](20261115_decisions_log.md) — **2026.11.19** 결정 이력 `DECISIONS_LOG.md`(D40~ 원문) · 기준표 · 결정 번호 검사(묶음 안 번호·이력까지) · 문제 알림(자리 부족·이력 훼손·사용자에게 알리기) — 문서·검사 장치·테스트만, 판정·점수 0-diff
- [20261115_promises_checklist_guard.md](20261115_promises_checklist_guard.md) — **2026.11.17·18** (18 = 같은 날 오후: 분야 안내 `WHERE.md`·결론 카드 양식·시험 묶음·원리 비교 메모·검사 장치 세 자리 번호) 약속 장부 `PROMISES.md`·판정 절차서 `VERDICT_CHECKLIST.md` + 감시 장치 저녁 읽기 전용 알림·약속 기한 알림 + 배치 시간 규칙 변경(D39: 배치 종료 확인 뒤엔 작업 가능) + 대형 페이지 낡은 문구 1곳(판정·점수 0-diff)
- [20261113_audit_followup.md](20261113_audit_followup.md) — **2026.11.16** 기록 점검 후속: 배치가 되돌린 공개 문구 3곳을 생성 코드(`build_dashboard.py`·`build_large_report.py`)에서 고침 + `wu.html` 문구(표시 전용, 판정·점수 0-diff)
- [20261113_knowledge_archive.md](20261113_knowledge_archive.md) — **2026.11.15** 지식 층 구조 개선: 보관소 `KNOWLEDGE_ARCHIVE.md`(압축 = 옮기기) · 세션 시작 알림에 다음 ID·판정 도래·답 없는 Codex 요청·결정 대기 수 · 기대 기록 `research/FORECASTS.md` · 함정 2건 CLAUDE.md 승격 · 세 장 정리(11/13) — 판정·점수 0-diff
- [20261110_lve_page.md](20261110_lve_page.md) — **2026.11.14** lv_e 관측 페이지 `docs/lve.html` 신설(lowvol.html 틀 · 날짜 탭 `hist/lv_e.json` · 배치 2.87d · 성적표 링크) — 운용 목록은 lv_b 그대로, 표시 전용 0-diff
- [20261108_scoreboard_pending.md](20261108_scoreboard_pending.md) — **2026.11.8** 성적표 기록 칸 확정/쌓인/보유 중 구분(끝 날짜 9/4 혼동) · 회색 숫자 옆 "표본 부족, 색 없음" · 기록 칸 잘림 수정 — `pending` 키 추가뿐, 판정·점수 0-diff
- [20261108_knowledge_guard.md](20261108_knowledge_guard.md) — **2026.11.13** 지식 세 층 자동 감시 hook(`.claude/settings.json` SessionStart·Stop → `tests/knowledge_guard.py`): 시작 때 세 장 검사·정리 주기·정리할 거리, 끝날 때 기록 층만 바뀌면 한 번 막음(`지식 층: 변경 없음` 선언으로 통과) — 0.3초·읽기 전용·오류는 통과
- [20261108_signal_board_codex.md](20261108_signal_board_codex.md) — **2026.11.12** 🚦 카드 문구·표시 오류 개정(Codex 검토 9건 반영: 조합 아님 명시·모델 다섯 상태·업종 자료 없음·게이트 등호 제거·코스닥 병기, 375px 420px) + 지식 세 장 정정(lv_e 돈 조건 범위·스냅샷 완료·국면 용어 표·ID) + 검사 보강(원장 읽기 → 빠진 모델 5개 보강) — 표시 전용 0-diff
- [20261108_knowledge_layers.md](20261108_knowledge_layers.md) — **2026.11.11** 지식 세 층 구조: `KNOWLEDGE.md`(확정 결론)·`DECISIONS.md`(사용자 결정)·`PITFALLS.md`(함정) + `research/lib/tenyr.py`(11년 대리 공통 틀, 기존 결과 0-diff) + 테스트 2건 + CLAUDE.md 읽기 순서·마무리 7·8 — 문서·테스트만, 점수·판정·배치 무변경
- [20261108_signal_board.md](20261108_signal_board.md) — **2026.11.10** 🚦 오늘 한 줄 카드(모델×장세×업종 세 등불, 조합 문장, 모의 계좌 각주) 성적표·v30 목록 상단 — `docs/signal_board.js` 표시 전용, 규칙은 결과 전 고정(SIGNAL_BOARD_20261108), 11년 칸별 근거 · 변동성 축 닫음 · 판정·점수 0-diff
- [20261108_scoreboard_readability.md](20261108_scoreboard_readability.md) — **2026.11.9** Codex 사용성 검토 2차 반영: 자료 적음 배지 · 평가 완료/평가 대기 · 추천일 · 휴대폰 세로 배치(표시 전용, 0-diff)
- [20261108_sector_badge_lists.md](20261108_sector_badge_lists.md) — **2026.11.7** 업종 낙폭 사실 배지(v30·lv_b 목록, '20일↓ −21.7%' · 경고 아님 · `build_sector_dd.py` → `docs/sector_dd.json`, 배치 2.75단계) · 업종 캐시 날짜별 스냅샷(`../dh-q7m3k-data/sector_snapshots/`) · 세 목록 이름(화면 권고10 · 성적표 상위10 · 모의 계좌)과 오늘 차이 수(권고 상자·성적표 도움말) — 표시·자료 전용, 판정·점수 0-diff
- [20261107_usability_codex_batch.md](20261107_usability_codex_batch.md) — **2026.11.6** Codex 사용성 검토 반영 17건(표시·문구 전용): 작은 표본 비율 숨김을 작은 표 전부에 · 참고 구간 최저/최고 부호색 · v30 2차 창 판정 병기(성적표 상세+공통 상태 줄) · 상세 줄 나눔(40일 완료/참고 기록/보유분 평균) · 판정 쉬운 말 통일 · 안전필터 → '재무 위험 조건 제외' · 375px 버튼 2열 · 배지 뜻 · 알림 문구 3줄(현황 실패 ⚠️·표본 대기·모의 수익)
- [20261107_scoreboard_readability.md](20261107_scoreboard_readability.md) — **2026.11.5** 성적표 읽기 혼동 4건(표시 전용): 시장 수익 병기+'덜 잃음/더 벌음' · 목록 10개 미만/겹치지 않는 창 1 미만은 비율 회색 '참고 불가' · lv_e 아래 표시 기준 안내 · '이긴 비율'→'시장보다 나은 목록 비율'. 판정·점수 0-diff.
- [20261107_midterm_fixes.md](20261107_midterm_fixes.md) — **2026.11.4** Codex 중간점검 반영: 반반 계좌 목록별 예산 절반(가중치 dict, list 경로 0-diff) · 수급 상태 날짜 일치·창 달력 행 합산·열 누락 None · 점검표 산출 상태(계좌 0장·생성일) · 돈 관측표 만기 결손 = 마지막 유효가. 13장 0-diff·테스트 통과. 판정·점수 0-diff.
- [20261107_calendar_window.md](20261107_calendar_window.md) — **2026.11.3** 운영 검토 F2·F4: 모의 계좌 달력을 본표 거래일로 고정(보충표의 본표 밖 날짜 제외) · 수급 20·60일 창을 거래일 달력으로 검사(결손일 있으면 null+기록). 14계좌·수급 JSON 0-diff·테스트 통과. 판정·점수 0-diff.
- [20261107_health_flows_partial.md](20261107_health_flows_partial.md) — **2026.11.2** 운영 검토 F1·F5·F3: 수급 한쪽만 갱신 → partial·점검표 시장별 lag · 되감기 시각 형식 통일(미래 적재 혼입 차단) · 산출물 상태 갈래 2개(19갈래)·모의 계좌 JSON 원자적 쓰기. 기존 17갈래 0-diff·테스트 통과. 판정·점수 0-diff.
- [20261107_paper_mix_account.md](20261107_paper_mix_account.md) — **2026.11.1** 모의 계좌 14장째 정적 반반 `mix_v30_lvb_5050`(E3 비교군, 관측 계약 §3; 기존 13장 0-diff) + 판정 스크립트 돈 관측표 ⑩. 판정·점수 0-diff.
- [20261103_earnings_recent_badge.md](20261103_earnings_recent_badge.md) — **2026.10.49** 목록 페이지 '정기보고서 접수 N일' 표시(관측·가중 0, 열 `earn_recent_20d`; Codex 구현·Claude 검증, 테스트 통과). 판정·점수 0-diff.
- [20261101_paper_settle_days.md](20261101_paper_settle_days.md) — **2026.10.48** 모의 계좌 매도대금 T+2 결제 감도 키 `total_ret_settle2`(기본 경로 0-diff; le_a −20.1→−19.2 · sv_a −11.9→−11.4 병기). 판정·점수 0-diff.
- [20261101_data_health_market_flows.md](20261101_data_health_market_flows.md) — **2026.10.47** 자료 점검표 17번째 갈래 '시장 수급(KRX)'(J14). 표시·점수 무관.
- [20261031_market_flows_obs_hardening.md](20261031_market_flows_obs_hardening.md) — **2026.10.46** 수급 일일 갱신 단계 보강(자식 프로세스 300s 제한·저장 전 보존식 검사·수량 NULL 보존·revision·로그인 ID 출력 차단·창 완전성·원자적 JSON) + 모의 계좌 보충표 병합 (종목,날짜) 우선·실패 시 raise. Codex 검토 반영. 표시·점수 0-diff.
- [20261031_paper_cost100_extra_prices.md](20261031_paper_cost100_extra_prices.md) — **2026.10.45** 모의 계좌 비용 1.0% 감도 키(기존 키 0-diff) + 보충 시세표 daily_ohlcv_extra 합치기(lv_b 뽑힘 9% 가 현금이 되던 것 정정, lv_b −6.8 → −7.7 · 스위치 −7.0 → −8.0, 11/2 배치부터). 판정·점수 0-diff.
- [20261031_market_flows_obs.md](20261031_market_flows_obs.md) — **2026.10.44** 시장 수급(KRX 투자자별 11구분) 11년 수집(`market_flows_10y.db`) + 배치 일일 갱신·`docs/market_flows_obs.json`(관측·가중 0, 표시 미반영). 연구: 외국인 추종 닫음·연기금 보류. 판정·점수 0-diff.
- [20261030_paper_tradable_newlisting_fix.md](20261030_paper_tradable_newlisting_fix.md) — **2026.10.43** 모의 계좌: 상장 첫날 종목(등락률 NULL)이 있으면 진입 가능 표가 bool 이 못 되어 배치 단계가 비치명 실패하던 것 수정(`paper_engine.tradable_mask`, 열 합집합). 옛 식과 2,660열 전부 같음 · 판정·점수 0-diff.
- [20261030_paper_switch_e3.md](20261030_paper_switch_e3.md) — **2026.10.42** 모의 계좌 E3 '국면 스위치 계좌' 1장(`switch_v30_lvb`: 앵커일 코스피 A 칸이면 v30 상위 10, 그 밖 lv_b 상위 10 — `paper_engine.switch_picks`). 기존 12계좌 0-diff · 판정·점수 0-diff · 표시 무변경.
- [20261030_paper_account_v2.md](20261030_paper_account_v2.md) — **2026.10.41** 모의 계좌 2판: 모델 계좌 5장(lv_b·le_a·lv_e·sv_a·sv_b) + 전 계좌 상폐 −90%·비용 0.35% 감도(`paper_engine.simulate(gone=…)`·`paper_account.model_picks`). 기존 7계좌 0-diff · 판정·점수 0-diff. 자리바꿈·돈 기준 탭은 다음.
- [20261024_notify_verdict_skip_on_fallback.md](20261024_notify_verdict_skip_on_fallback.md) — **2026.10.40** 판정 도달 알림: 정확한 유효 앵커 셈을 못 한 날은 알림·완료 기록 건너뜀(옛 셈이 많게 세 일찍 알릴 수 있던 것). 0-diff.
- [20261024_notify_verdict_fix.md](20261024_notify_verdict_fix.md) — **2026.10.39** 판정 도달 알림: 셈을 leaderboard 유효 앵커와 같게(전 모델 하루 늦던 것) · 전송 성공 때만 '완료' 기록. 점수·판정 0-diff.
- [20261024_v32a_review_fixes.md](20261024_v32a_review_fixes.md) — **2026.10.38** Codex 커밋 점검 반영: v32a 페이지 첫 적재 실패 수정 · 바구니(−999 제외)·결측·시장 쌍 규칙 고정 · 판정 알림에 lv_e·sv_b·v32a. 점수·판정 0-diff.
- [20261024_v32a_register.md](20261024_v32a_register.md) — **2026.10.37** v3 챌린저 v32a(한산한 과매도) 등록·배선(관측, v3 분모 7→8) + 관측 페이지 `docs/v32a.html`. v30 0-diff(325셀).
- [20261023_buy_context_10y.md](20261023_buy_context_10y.md) — **2026.10.36** 🧭 통계를 10년 DB 기준으로(폐지 포함·수정주가 + 운영 DB 이어 붙임, 지수 10년 이력). 표시 전용, 0-diff.
- [20261021_paper_account_batch.md](20261021_paper_account_batch.md) — **2026.10.35** 모의 계좌 배치 연결(비치명, 사후 라벨). 0-diff.
- [20261021_market_context.md](20261021_market_context.md) — **2026.10.34** 거래일별 시장 상황 이력 `docs/market_context.json`(regime_ad.history, PTW 조회용). 0-diff.
- [20261020_paper_account_v1.md](20261020_paper_account_v1.md) — **2026.10.33** 모의 계좌 1판 `paper_account.py`(계좌 7장 되감기 적재 · 배치 미연결 · 사후 라벨). 0-diff.
- [20261020_buy_context_telegram.md](20261020_buy_context_telegram.md) — **2026.10.32** 🧭 '이만큼 빠졌던 때 과거엔 어땠나' 3줄(시장 전체 기준, buy_context.py) · 텔레그램 매일 알림 짧게(성적표 블록 off·판정 일정 임박만) · 성적표 페이지 여섯 칸 표 · 모의 계좌 엔진 뼈대 paper_engine.py. 표시 전용, 0-diff.
- [20261020_regime_ad_display.md](20261020_regime_ad_display.md) — **2026.10.31** A~D 진입 국면 표시(regime_ad.py · data.json `regime_ad` · 텔레그램 🧭 줄 · 성적표 A~D 병기 · PTW v5.45). 표시 전용, 0-diff.
- [20261020_batch_watch_delay.md](20261020_batch_watch_delay.md) — **2026.10.30** 배치 밖 감시 가짜 ⚠️ 수정(GitHub 예약 5h43m 지연 → '14시간 안 자동 push' 규칙, 배치일 = 지금−6h, 예약 23:27). 0-diff.
- [20261018_review2.md](20261018_review2.md) — **2026.10.29** 2차 검토 반영: 점검표 갈래별 격리(표 하나 없어도 그 갈래만) · ohlcv core 백업 주 1회 가드. 0-diff.
- [20261018_codex_review_fixes.md](20261018_codex_review_fixes.md) — **2026.10.28** Codex 커밋 점검 반영: 배치 감시는 'Auto update' 커밋만 인정 · 점검표 보충표 종목 수급 갈래(10/10 되감기 ⚠️ 재현) · 운용 채택 비용 각주 문구 교정. 0-diff.
- [20261018_index_backup_sector.md](20261018_index_backup_sector.md) — **2026.10.27** history.db 인덱스 3개(이득 작음, 무해) · history.db 매일 백업(ohlcv 주 1회) · 점검표 업종 갈래(커버 90% 기준). 0-diff.
- [20261018_data_health.md](20261018_data_health.md) — **2026.10.26** 자료 건강 점검표 `data_health.py`(14갈래 뒤처짐·건수 급감 → 텔레그램 ⚠️ + `docs/data_health.md`, 과거 사고 되감기 시험 통과). 배치 1줄. 점수·판정 0-diff.
- [20261018_batch_watch_ops_note.md](20261018_batch_watch_ops_note.md) — **2026.10.25** 배치 밖 미실행 감지(GitHub Actions `batch_watch.yml`, 평일 23:10 KST · docs/ push 날짜로 판단 · Secrets 는 사용자 등록) · 운용 채택 사전등록 비용 표기 해석 각주(판정 = 0.5% 차감본) · v30 2차 창 판정문 초안(노이즈 · 확정 전). 점수·판정 0-diff.
- [20261015_missed_run_alert.md](20261015_missed_run_alert.md) — **2026.10.24** 배치가 안 돈 거래일을 텔레그램으로 알림 · 표시 전용 · 점수·판정 0-diff
- [20261011_kis_flows_extra_targets.md](20261011_kis_flows_extra_targets.md) — **2026.10.23** 보충표 136종목의 수급(daily_flows)이 9/11 에서 조용히 멈추던 것 수정 · 수집 전용 · 점수·판정 코드 0-diff
- [20261009_earnings_incr_hardening.md](20261009_earnings_incr_hardening.md) — **2026.10.22** 실적 증분 수집 보강: 실패한 보고서 재시도 큐 · 호출·시간 상한 · 수집 전용 · 점수·순위·판정 0-diff
- [20261009_earnings_mcap_refix.md](20261009_earnings_mcap_refix.md) — **2026.10.19 → 같은 날 2차 2026.10.21** 실적 악화 배지: 병합·분할 종목의 시총을 접수 시점 값으로 바로잡음 · 표시 전용 자료 · 점수·순위·판정 0-diff
- [20261009_px_a_verdict.md](20261009_px_a_verdict.md) — **2026.10.20** px_a §11 판정 정본: 역작동(유의 아님) · 미채택 · 판정 기록·표시 라벨 · 점수·적재 코드 0-diff
- [20261007_earnings_incr.md](20261007_earnings_incr.md) — **2026.10.18** 실적 악화 배지: 정기보고서 증분 수집을 배치에 붙임 · 수집 전용 · 점수·순위·판정 0-diff
- [20261007_extra_ohlcv_targets.md](20261007_extra_ohlcv_targets.md) — **2026.10.17** 대형 보충표(daily_ohlcv_extra)가 조용히 멈추던 것 수정 · 수집 전용 · 점수·순위·판정 0-diff
- [20261004_earnings_badge_review_fixes.md](20261004_earnings_badge_review_fixes.md) — **2026.10.16** 실적 악화 배지 독립 검토 반영(접수일을 접수번호로·12월 결산만·같은 연결/별도 기준·극단값/오래된 시세 제외·낡은 자료 경고) + 용량 정리(은퇴 모델 보관 폴더 압축 이동).
- [20261004_earnings_drop_badge.md](20261004_earnings_drop_badge.md) — **2026.10.15** 실적 악화 60거래일 배지 📉(표시 전용, 화면 8개 · `earnings_flag.py` · `earnings.db`). 배치 DART 호출 추가 없음. 11월 중순 전 증분 수집 필요(미구현).
- [20261003_scoreboard_v2_minimal.md](20261003_scoreboard_v2_minimal.md) — **2026.10.14** 성적표 v2(C안, 최소 글자): 첫 표 재배치 · 꾸준함 · 국면별 40일 초과(돈) · 용어 · 판정·점수 0-diff
- [20261003_codex_review_fixes.md](20261003_codex_review_fixes.md) — **2026.10.13** Codex 독립 검토(REPLY_20261003_three_projects_review) 반영: 스크리너 쪽 확인된 6건 수정 · 판정·점수 0-diff
- [20261003_scoreboard_form_ensemble.md](20261003_scoreboard_form_ensemble.md) — **2026.10.12** 성적표: 묶음 줄 · 지금 형세 칸 · 국면별 기록 · 판정·점수 0-diff
- [20261003_large_verdict_script.md](20261003_large_verdict_script.md) — **2026.10.11** ls_t1 §9 판정 스크립트 `large_verdict.py` · 판정·점수 0-diff
- [20261003_large_extra_ohlcv.md](20261003_large_extra_ohlcv.md) — **2026.10.10** 대형 트랙 전용 시세 보충표 `daily_ohlcv_extra` · 점수식 0-diff · 다른 트랙 판정 0-diff
- [20261003_large_pages_flows.md](20261003_large_pages_flows.md) — **2026.10.9** 대형 화면 2개: 수급 열 이름·순서 통일 + 관측 리포트의 빈 수급 칸 고침 · 판정·점수 0-diff
- [20261003_table_common_columns.md](20261003_table_common_columns.md) — **2026.10.8** 종목 표의 공통 열 이름 맞추기 + 수급 4열 순서 · 판정·점수 0-diff
- [20261003_display_terms_common.md](20261003_display_terms_common.md) — **2026.10.7** 말 대조표 적용: 공통 메뉴·상태 줄·용어 풀이 + '시험 기록' 표기 · 판정·점수 0-diff
- [20261002_scoreboard_by_market_terms.md](20261002_scoreboard_by_market_terms.md) — **2026.10.5** 성적표 시장별 분해 · 상태 표시 정정 · 말 대조표 초안 · 판정·점수 0-diff · **2026.10.6(10/03 추가 절)** 사용자 결정 3건 반영 · 판정·점수 0-diff
- [20261002_telegram_format_screens_skip.md](20261002_telegram_format_screens_skip.md) — **2026.10.3** 텔레그램 형식 · 화면 문구 정리 · 휴장일 건너뛰기 · 판정·점수 0-diff · **2026.10.4(추가 절)** 남겨 둔 화면 과제 처리 · 판정·점수 0-diff
- [20261002_telegram_fin_gap.md](20261002_telegram_fin_gap.md) — **2026.10.2** 텔레그램 재무 결손 경고 기준 · 판정·점수 0-diff
- [20261002_dart_rate_limit.md](20261002_dart_rate_limit.md) — **2026.10.1** DART 호출 속도 상한 · 판정·점수 0-diff
- [20260930_audit_fixes.md](20260930_audit_fixes.md) — **2026.09.29** 오늘 변경분 전수 점검 후 수정 · 판정·점수 0-diff
- [20260930_r3m_rank_telegram.md](20260930_r3m_rank_telegram.md) — **2026.09.28** 3개월↓순위 컬럼(v30·le_a) · 텔레그램 '운용 중' 표시 제거 · 판정·점수 0-diff
- [20260930_v30_obs_audit.md](20260930_v30_obs_audit.md) — **2026.09.27** v30 관측 공식 F1~F4: 화면에서 제거 · 계산은 유지 · 점검 수정 · 판정·점수 0-diff
- [20260930_v30_obs_formulas.md](20260930_v30_obs_formulas.md) — **2026.09.26** v30 페이지에 관측 공식 F1~F4 순위 컬럼·설명 추가 · 판정·점수 0-diff
- [20260930_tabs_px.md](20260930_tabs_px.md) — **2026.09.25** 날짜 탭 확장: px_a(px.html) · 판정·점수 0-diff
- [20260924_lead_track_ld_a.md](20260924_lead_track_ld_a.md) — **2026.09.24** lead 트랙 신설 · ld_a 월간 관측 적재 등록 · 판정·점수 0-diff · 표시 없음
- [20260922_close_revision_detail.md](20260922_close_revision_detail.md) — **2026.09.23** 종가 정정 감시에 종목별 상세 기록 추가(측정만·실패 격리) · 판정·점수·적재 동작 0-diff
- [20260922_leaderboard_full_numeric.md](20260922_leaderboard_full_numeric.md) — **2026.09.22** 전체 리더보드(leaderboard_full.html) 자동 판정 라벨 → 숫자만 · 판정·점수 0-diff · 표시 전용
- [20260921_close_revision_monitor.md](20260921_close_revision_monitor.md) — **2026.09.21** 종가 정정 감시(측정만) + 미결 2건의 상태 정리 · 판정·점수·적재 동작 0-diff
- [20260921_tabs_mom_lva.md](20260921_tabs_mom_lva.md) — **2026.09.20** 날짜 탭 확장: mom_a(mom.html) · lv_a(lva.html) · 판정·점수 0-diff
- [20260921_regime_index_source.md](20260921_regime_index_source.md) — **2026.09.19** 시장 레짐이 멈춘 지수를 쓰던 문제 + 지수 테이블 자동 정정 · 평소 결과 0-diff
- [20260921_audit_hardening.md](20260921_audit_hardening.md) — **2026.09.18** 전수 점검: 표시 전용 단계의 실패 신호 + PTW 연동 표기 · 판정·점수 0-diff
- [20260920_index_fallback_env.md](20260920_index_fallback_env.md) — **2026.09.17** 지수 예비 경로(.env 미로드) 수정 + 9/17~18 지수 정정 · 판정·점수 0-diff
- [20260918_scoreboard.md](20260918_scoreboard.md) — **2026.09.16** 모델 성적표 페이지(docs/scoreboard.html) 신설 · 판정·점수 0-diff
- [20260917_daily_list_tabs_more.md](20260917_daily_list_tabs_more.md) — **2026.09.15** 날짜 탭 확장: sv_a · ls_t1 · mom_b(기록용 페이지) · 판정·점수 0-diff
- [20260917_daily_list_tabs.md](20260917_daily_list_tabs.md) — **2026.09.14** 모델 페이지 '지난 날짜 리스트' 탭 (lv_b·v30) · 판정·점수 0-diff
- [20260917_verdict_mom_b_qs_a.md](20260917_verdict_mom_b_qs_a.md) — **2026.09.13** §11 판정: mom_b 역작동(유의)·은퇴 · qs_a 노이즈 · 판정 정본 VERDICT_20260917_mom_b_qs_a.md · 다른 모델 점수 0-diff
- [20260916_cross_sim_fix.md](20260916_cross_sim_fix.md) — **2026.09.12** 모의계좌(cross_sim) 정정: 보유 상태 기준 계산으로 교체 · 보류 해제 · 판정·점수 0-diff
- [20260916_cross_sim_hold.md](20260916_cross_sim_hold.md) — **2026.09.11** 모의계좌(cross_sim) 계산 오류 확인 → 돈 표·텔레그램 💰 줄 보류 · 판정·점수 0-diff
- [20260914_large_page_flows5d.md](20260914_large_page_flows5d.md) — **2026.09.10** 대형 트랙 테스트 페이지: 외인·기관 5일 수급 열 + 관측용 필터 바 · 판정·점수 0-diff
- [20260914_telegram_env_push_account.md](20260914_telegram_env_push_account.md) — **2026.09.9** 배치 끝 텔레그램이 '토큰 없음'으로 건너뛴 버그 · push 계정 분리 · 판정·점수 0-diff
- [20260913_filter_supply_archive_fix.md](20260913_filter_supply_archive_fix.md) — **2026.09.8** 재실행 시 latest CSV 미갱신 버그(수급 0 표시) · v30 페이지 운영 권고 상자·권고10 배지 · 판정·점수 0-diff
- [20260913_batch_window_weekday.md](20260913_batch_window_weekday.md) — **2026.09.7** 배치 금지 시간대를 '평일'로 한정 · 판정·점수 0-diff
- [20260913_gate_push_wording.md](20260913_gate_push_wording.md) — **2026.09.6** 게이트 보류 후 push 차단 · 배치 실패 수집 · 페이지/알림 문구 정정 · 백필 시간 상한 · 판정·점수 0-diff
- [20260912_telegram_order_gitignore.md](20260912_telegram_order_gitignore.md) — **2026.09.5** 텔레그램(순서·문안) · DART 재무 백필 · 저장소/백업 정리 · 판정·점수 0-diff
- [20260911_supply_kis.md](20260911_supply_kis.md) — **2026.09.4** 네이버 수급 크롤링 소멸 · 수급 소스 KIS daily_flows 교체 · 판정 규약 무변경, 점수는 소스 교체분만 변화
- [20260908_listing_fallback.md](20260908_listing_fallback.md) — **2026.09.2** FDR 상장목록 404 사건 · 예비 캐시 폴백 · 판정·점수 0-diff · **2026.09.3(9/09 추가 절)** 점검
- [20260906_ops_registry.md](20260906_ops_registry.md) — **2026.09.1** 운영 권고(OPS_GUIDE) · 유니버스 고갈 칩 · 판정 레지스트리 단일화 · v30 W2b 사전등록 · 표시·문서 전용 · 판정·점수 0-diff
- [20260905_dilution_badge.md](20260905_dilution_badge.md) — 희석 공시 60거래일 배지 (표시 전용 · 점수·순위·유니버스 0-diff)
- [20260904_telegram_v2.md](20260904_telegram_v2.md) — 텔레그램 완료 알림 v2 (리더보드 2안과 같은 순서)
- [20260904_retire7.md](20260904_retire7.md) — 판정 완료 모델 7개 은퇴(적재 중지·행 보존) + 리더보드 은퇴 플래그
- [20260904_leaderboard_v2.md](20260904_leaderboard_v2.md) — 리더보드 2안(쉬운 버전) 이식 + v30/lv_b 짝비교 연구
- [20260904_ops_fixes.md](20260904_ops_fixes.md) — 운영 정비 4건: DART 캐시 TTL · .bat ASCII · compute_ic 게이트 통일 · ohlcv 수정주가 단절 교정
- [20260901_verdicts_sma_wu_lve_reg.md](20260901_verdicts_sma_wu_lve_reg.md) — 3차 판정(sm_a·wu_a·wu_b) 확정 + lv_e 등록
- [20260830_dart_events_collector.md](20260830_dart_events_collector.md) — DART 공시 이벤트 수집기 신설 (관측 축적)
- [20260830_backup_env_fix.md](20260830_backup_env_fix.md) — 백업 오프사이트 경로(.env BACKUP_DIR) 실동작 수정
- [20260829_verdict_confirm_crosssim_gate.md](20260829_verdict_confirm_crosssim_gate.md) — **2026.08.6** lowvol 판정 정본 확정 + 공통창 신모델 게이트 교정
- [20260829_lowvol_verdict_lv_e_preregister.md](20260829_lowvol_verdict_lv_e_preregister.md) — **2026.08.5** lowvol §11 판정 + lv_e 사전등록 초안
- [20260822_weekday_intraday_guard.md](20260822_weekday_intraday_guard.md) — 평일 장중 실행 가드 (run_all_and_diversify.bat)
- [20260821_intraday_run_cleanup.md](20260821_intraday_run_cleanup.md) — 장중 캐치업 실행 오염 정리 (+ 8/17 skip_once 미작동 사후 기록)
- [20260817_holiday_skip_once.md](20260817_holiday_skip_once.md) — 휴장일 1회성 스킵 장치 (skip_once.flag)
- [20260816_crosssim_readability.md](20260816_crosssim_readability.md) — **2026.08.4** 모의계좌 직관화(누적 %p) · 표시 기준 명문화 · 버전 체계
- [20260814_leaderboard_redesign_crosssim.md](20260814_leaderboard_redesign_crosssim.md) — **2026.08.3** 리더보드 재설계 · 공통 잣대 모의계좌 · lv_a 열람
- [20260812_gate_incident_fix.md](20260812_gate_incident_fix.md) — **2026.08.2** [사건] lowvol 게이트 오탐·freeze 침묵 실패 수정 + 6일 유실 복구
- [20260811_display_cleanup_px_wiring.md](20260811_display_cleanup_px_wiring.md) — **2026.08.1** 표시 정리 · px_a 관측 페이지 · lowvol 신고가 필터
