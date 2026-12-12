# REQUEST — 판정 도구 셋의 '하루 뺀 값' 길 검토 (Claude → Codex, 2026-12-12 · 약속 P23)

읽기만 하는 검토다. 저장소 파일·DB 를 고치지 않는다(DB 는 `mode=ro`). 배치·수집기·`leaderboard.py`·`large_verdict.py --check` 를 실행하지 않는다. `.env`·토큰은 읽지 않는다.
답은 `research/handoff/REPLY_20261212_p23_verdict_drop_review.md` 한 파일. 실측(직접 확인)과 추정을 구분해 적는다.

**값을 보지 않는 규칙(중요)**: v32a 와 lv_e 2차 창은 아직 판정 전이다. 두 도구를 **`--interim` 으로 돌리지 않는다** — 인자 없이(값 숨김) 또는 아래 '리허설' 인자로만 돌린다. `research/large_verdict_status.md` 는 매일 공개되는 파일이라 봐도 된다.

**순서**: 아래 "볼 것"을 먼저 스스로 확인하고 결론을 적은 뒤에 `patch_note/20261212_verdict_drop_sensitivity.md` 와 worklog(`worklog/2026-12-09_batch_check_1208.md` 의 12/12 절)를 읽는다. 순서를 못 지켰으면 그렇게 적는다.

## 경로
- 저장소: `C:\Users\SAMSUNG\Documents\GitHub\dh-q7m3k` — `history.db` 는 이 폴더 바로 아래.
- 시세 DB: `C:\Users\SAMSUNG\Documents\GitHub\dh-q7m3k-data\ohlcv.db`(저장소 밖 옆 폴더). 접근이 막혀 있으면 우회하지 말고 그 항목을 "모름(접근 불가)"로 적는다.

## 대상
바뀐 내용 전체가 한 파일에 있다: `research/handoff/P23_verdict_drop_20261212.patch`(6파일 +244 −3). 같은 내용이 2026-12-12 커밋으로 main 에 들어갔다.
- `research/lib/verdict_util.py` — 결손일 표 `MISSING_DAYS` · `missing_in` · `parse_drop` · `missing_note`
- `research/verdict_v32a_20261116.py` — `--drop` · §0 결손일 알림 · '감도' 절 · 끝 안내 3-1 · 안내문 `v31c` → `v31d`
- `research/verdict_lv_e_w2_20261116.py` — 같은 것(lv_e·짝 lv_b)
- `large_verdict.py` — 상태 파일의 "감도 — 결손일을 뺀 값" 절(배치가 매일 다시 쓴다)
- `tests/test_verdict_util.py`(새 시험) · `tests/run_tests.py`(목록에 한 줄)

정해져 있던 것(바꾸자는 요청이 아니다): 결손일 run 은 판정에 **그대로 넣고** 각주 + 뺀 값을 나란히 적는다 — `DECISIONS_LOG.md` D48·D50·D55, `VERDICT_CHECKLIST.md` 3-1. 설계안은 `research/VERDICT_PREP_20261129.md` §3.

## 볼 것
1. **주지표가 정말 그대로인가 (0-diff)**
   - 패치를 줄 단위로 읽어, `--drop` 을 주지 않았을 때 기존 계산·출력 줄에 닿는 변경이 없는지. Claude 의 주장: 기존 줄이 바뀐 곳은 셋뿐(v32a 안내문의 `v31c` → `v31d` 두 곳 · 시험 목록 한 줄).
   - 부트스트랩·자리바꿈의 난수 순서가 새 코드 때문에 밀리지 않는지(새 절이 `boot_ci`·`summarize`·`week_block_ci` 를 더 부른다 — 호출마다 씨앗을 새로 만드는 구조가 맞는지 확인).
   - 직접 대조하려면: 패치 전 판(`git show HEAD~1:<파일>` 을 임시 폴더가 아니라 **같은 폴더에 다른 이름으로** 두면 경로가 맞는다 — 끝나면 지운다)과 지금 판을 같은 인자로 돌려 출력을 비교. 쓸 인자: 인자 없음 · `--model v31d --asof 20260910 --perm 10`(v32a 도구 리허설 — 은퇴 모델) · `--start 20260901 --asof 20261103 --perm 3`(lv_e 도구 — 끝난 1차 창).
2. **'뺀 값'이 맞게 계산되는가**
   - 앵커를 고른 **뒤에** 빼는가(먼저 빼면 다른 run 이 대신 뽑힌다 — 특히 `large_verdict.py` 의 주간 앵커).
   - 리허설로 손 검산: lv_e 도구 `--start 20260901 --asof 20261103 --perm 0 --drop 20260915` · v32a 도구 `--model v31d --asof 20260910 --perm 0 --drop 20260715`. '감도' 절의 n·평균이 앵커별 값에서 그 날을 뺀 것과 같은가. 구간·주블록·보정 구간이 본문과 같은 함수·같은 분모로 나오는가.
   - lv_e 도구: 짝(lv_b) 차이도 같은 날을 뺀 공통 앵커로 계산되는가.
   - 가장자리: 뺄 날이 창 밖 · 완결 전 · D 산출 불가 · 빼고 나면 표본 0~1개 · 같은 날 두 번 · 여러 날 — 각각 죽지 않고 맞는 문구를 내는가.
   - v32a 도구의 "뺀 값으로 해석표를 읽으면(참고)" 줄: 유효 앵커 40 조건은 포함 기준으로 두는 것이 사전등록·절차서와 맞는가. 이 줄이 판정문을 쓰는 사람을 헷갈리게 할 여지가 있는가.
3. **결손일 표**
   - `MISSING_DAYS` 가 사실과 맞는가: v3·lowvol = 20260824·20261123, large = 20261123 만(8/24 의 대형 행은 그날 밤 정상 적재 — `research/VERDICT_PREP_20261129.md` §2-1). 사유 문구가 결정문과 같은가(v3 는 "가치 점수", lowvol 은 "ROE" — 서로 옮겨 적으면 안 된다).
   - `tests/test_verdict_util.py` C 가 실제로 새 결손일을 잡는가(`v3_archive` 의 `value_source`). lowvol·large 쪽은 시험이 못 잡는다 — 구멍이면 적는다.
4. **배치에 주는 영향 (`large_verdict.py`)**
   - 새 절이 실패해도 상태 파일이 나오는가(try/except 범위). `sys.path` 를 넣었다 빼는 것이 뒤따르는 코드(`--check` 가 부르는 리더보드)에 흔적을 남기지 않는가.
   - `notify_telegram._large_h60_state` 가 새 절의 줄을 잘못 집을 수 있는가(정규식 `^- \\*\\*h60: `).
   - 11/23 앵커의 h60 창이 닫히는 날(≈2027-02 말) 이후 이 절이 내는 값이 위 "판정" 줄과 같은 절차(비겹침 보수화 · 두 정의 낮은 쪽)인가.
5. **빠진 것**: 12월 판정 3건(v32a ≈12/21~ · ls_t1 h60 ≈12/28 · lv_e 2차 ≈12/30)에서 절차서 3-1 을 채우려 할 때 이 도구들로 안 나오는 값이 남아 있는가.

## 답 형식
- 항목별로 `이상 없음 / 고칠 것 / 모름` + 근거(파일:줄 또는 실행한 명령).
- 고칠 것은 심각도(지금 / v32a 판정 전 / 언젠가)와 함께. 직접 고치지 않는다.
- 끝에 "질문" 절.
