# 저녁 배치 옆에 붙이는 법 (1/4 이후 · 아직 아무것도 붙이지 않았다)

**언제**: 1/4 배치와 lv_e 2차 판정(P07)이 끝나고 사용자가 승인한 뒤. 그 전에는 손으로도 돌리지 않는다.
**원칙**: 점수·판정·화면은 이 DB 를 읽지 않는다. 배치가 다 끝난 뒤에 따로 돌고, 실패해도 배치의 종료코드는 그대로다.

## 1. 손으로 며칠 (코드 변경 없음)

그날 배치 로그에 `[OK] Done.  End:` 가 찍힌 뒤에 돌린다. 30종목이면 요청 90건쯤, 1분 반쯤 걸린다.

```powershell
python -X utf8 research\official_close_collector_20270101\collect.py --db ..\dh-q7m3k-data\official_close.db --tickers research\official_close_collector_20270101\out\sample.csv
```

```powershell
python -X utf8 research\official_close_collector_20270101\collect.py --db ..\dh-q7m3k-data\official_close.db --report
```

볼 것
- **그날 봉이 들어왔나**: 야후의 오늘 값이 저녁에 차 있는지는 아직 재지 못했다. `missing_yahoo`·`unfinished` 가 그날 날짜에 몰리면 아직 안 들어온 것이고, 다음 날 실행이 채운다.
- **다음 날 확정되나**: `official_close.confirmed_at` 이 채워지고 `disputes` 가 비어 있어야 한다.
- 종료코드: 0 정상 · 1 못 받은 종목 있음(야후만 못 받은 것 포함) · 2 하루 전체가 장외 가격으로 의심됨 · 3 거절당하거나 연달아 실패해 중단 · 4 잘못된 인자나 예상 못 한 오류.
- **`쌓인 값과 이을 수 없음`(link_unclear)** 이 뜨는 종목: 이틀 잇달아 권리락처럼 배수가 한 번에 둘 바뀐 것이다. 저절로 풀리지 않는다. 공시로 배수를 확인하고 `--adjust 종목 날짜 배수 "사유"` 를 배수마다 한 번씩 적는다(그 날짜 **앞**의 값에 곱한다).
- **`jump_over_limit`**: 병합·분할 재개일이면 며칠 안에 네이버가 과거를 고쳐 저절로 풀린다. 안 풀리면 공시를 보고 `--release 종목 날짜 "사유"`.

## 2. 배치 뒤에 자동으로 (한 줄)

`run_auto_logged.bat` 에는 이미 같은 꼴의 줄이 있다(`shadow_kis_on.flag`). 그 바로 아래에 한 줄을 더한다. ASCII 만, CRLF 유지.

```bat
if exist "%~dp0official_close_on.flag" python -X utf8 "%~dp0research\official_close_collector_20270101\collect.py" --db "%~dp0..\dh-q7m3k-data\official_close.db" --tickers "%~dp0official_close_tickers.csv" >> "logs\official_close_%TS%.log" 2>&1
```

- 켜기 = 저장소 루트에 빈 파일 `official_close_on.flag` · 끄기 = 그 파일 삭제. 되돌리기 = 그 줄 삭제.
- `test_nothing_in_the_repo_uses_this_folder` 는 `official_close_on.flag` 가 든 이 한 줄만 예외로 둔다 — 다른 꼴로 붙이면 시험이 실패한다.
- 다음 줄의 `exit /b %BATCH_RC%` 는 그대로 둔다. 배치의 종료코드는 이 단계 **앞에서** 이미 저장돼 있다.
- 이 단계는 배치·알림·백업이 끝난 뒤라 **그날 점수와 텔레그램에는 닿지 않는다.** 대신 이 단계가 도는 동안은 배치 창이 열려 있다.
- `official_close.db` 는 지금 백업 대상이 아니다. 계속 쌓기로 하면 `cleanup.py` 의 백업에 넣을지 따로 정한다.

## 3. 점수 0-diff 확인

이 단계가 운영 DB 를 바꾸지 않았다는 것을 파일 해시로 보인다. 배치가 끝난 뒤, 수집기를 돌리기 **앞과 뒤**에 각각 실행해 두 값이 같은지 본다(그 사이 다른 작업이 없어야 한다).

```powershell
Get-FileHash history.db, ..\dh-q7m3k-data\ohlcv.db -Algorithm SHA256 | Format-Table Hash, Path -Wrap
```

운영 코드에서 바뀐 것이 `run_auto_logged.bat` 한 줄뿐인지 본다.

```powershell
git diff --stat -- "*.py" "*.bat"
```

전체 시험을 돌린다(점수 골든 포함).

```powershell
python tests/run_tests.py
```

셋이 모두 통과하면 0-diff 다: DB 가 같고, 점수 코드가 같고, 골든이 같다.

## 4. 종목을 늘리기 전에 정할 것

| 종목 수 | 요청(종목당 3건) | 1초 쉴 때 걸리는 시간(실측 1건 1.05초로 어림) |
|---|---|---|
| 30 | 90 | 1분 반 |
| 300 | 900 | 16분 |
| 2,622(전 종목) | 7,866 | **2시간 20분** — 지금 방식으로는 저녁에 끝내기 어렵다 |

- `--max` 기본값은 30 이다. 늘리면 야후·네이버가 막을 수 있는지는 **재지 않았다.** 한 번에 늘리지 말고 30 → 100 → 300 으로 며칠씩 본다. 거절(401·403·429)을 만나면 수집기가 그 자리에서 멈춘다.
- 네이버 요청을 시세 DB(`daily_ohlcv`)로 대신해 줄이는 것은 권하지 않는다. 그 표는 지난 행의 수정주가 기준이 섞여 있어(단절 42종목 — D128) 배수를 재는 자로 쓸 수 없다.

## 5. 쓰는 쪽에서 지킬 것

- 지금 기준으로 이은 값은 `store.adjusted(con, 종목)` 로 읽는다. `official_close.close` 는 처음 받은 날의 값이라, 분할이 끼면 그대로 이어 붙이면 안 된다.
- 빈 날은 '모름'이다. DB 종가로 몰래 메우지 않는다 — 메우면 장외 가격이 다시 섞인다.
- 점수 입력이나 판정 종가를 이 값으로 바꾸는 것은 새 모델·새 사전등록의 일이다(`DECISIONS_PENDING.md` 22번 (b)(c) — 사용자 결정 대기).
