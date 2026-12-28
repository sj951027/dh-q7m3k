@echo off
title V2.6 Screener + Diversify
chcp 65001 > nul
rem [2026-07-26] force UTF-8 so emoji output does not crash with UnicodeEncodeError when AUTO redirects the log (cp949).
rem [2026-09-04] rem lines kept ASCII: non-ASCII text after chcp made cmd re-read a fragment ('6]' is not recognized...).
set PYTHONUTF8=1
rem [2026-09-13] collect non-zero exits per python step (summary at the end + telegram warning line)
set "FAILED="
if exist batch_failed.flag del batch_failed.flag
if exist deploy_ok.flag del deploy_ok.flag

cd /d "%~dp0"

rem [2026-08-22] weekday-intraday guard: block Mon-Fri 09:00-15:59 runs.
rem Intraday prices contaminate observation data (2026-08-21 incident).
rem Early morning (<09h) and weekend daytime stay allowed. Override: set FORCE_RUN=1
rem Fail-open design: sentinel defaults keep the run allowed if powershell fails.
set GUARD_DOW=9
set GUARD_HH=99
if not defined FORCE_RUN (
  for /f %%w in ('powershell -NoProfile -Command "[int](Get-Date).DayOfWeek"') do set GUARD_DOW=%%w
  for /f %%h in ('powershell -NoProfile -Command "(Get-Date).Hour"') do set GUARD_HH=%%h
)
set GUARD_BLOCK=0
if %GUARD_DOW% GEQ 1 if %GUARD_DOW% LEQ 5 if %GUARD_HH% GEQ 9 if %GUARD_HH% LEQ 15 set GUARD_BLOCK=1
if %GUARD_BLOCK% EQU 1 (
  echo [guard] Blocked: weekday intraday run - dow=%GUARD_DOW% hour=%GUARD_HH%.
  echo [guard] Market-hours prices contaminate observation data - see patch_note/20260821_intraday_run_cleanup.md
  echo [guard] Run after market close, or:  set FORCE_RUN=1  then re-run.
  exit /b 0
)

echo.
echo ========================================================================
echo   V2.6 Screener + Sector Diversify (Local Run)
echo ========================================================================
echo   Start: %DATE% %TIME%
echo ========================================================================
echo.
echo This runs the full screener and then the sector-diversified picks.
echo It can take 60-120 minutes. Please do not close this window.
echo.

set SCREENER_NO_SNAPSHOTS=1

echo.
echo ========================================================================
echo   [B track] daily_ohlcv FIRST (Phase2: screener reuses ohlcv prices)
echo   universe_ohlcv before screener - ensures ohlcv latest date == today
echo ========================================================================
python universe_ohlcv.py
if errorlevel 1 set "FAILED=%FAILED% universe_ohlcv"
python extra_ohlcv.py
if errorlevel 1 set "FAILED=%FAILED% extra_ohlcv"
rem [2026-10-07] earnings badge: fetch newly filed periodic reports (DART, non-fatal) - before run_and_diversify so today badges show today
python earnings_incr.py
if errorlevel 1 set "FAILED=%FAILED% earnings_incr"

echo.
echo ========================================================================
echo   [B track] market series + universe events (P2/P3 data layers, non-fatal)
echo ========================================================================
python market_series.py
if errorlevel 1 set "FAILED=%FAILED% market_series"
rem [2026-10-31] market investor flows (KRX, 11 groups, 20/60-day sums) -> docs/market_flows_obs.json. observation only, non-fatal, exit 0 always
python market_flows_obs.py
python universe_events.py
if errorlevel 1 set "FAILED=%FAILED% universe_events"

rem [2026-09-11] KIS investor flows BEFORE screener: supply source moved from Naver to KIS daily_flows
rem   (Naver item pages now redirect to stock.naver.com app page - no HTML table). Non-fatal: screener
rem   falls back to supply=0 if daily_flows is missing. Short/credit/loan stay in the Large section.
python kis_flows.py --universe all --sleep 0.1 --flows-db ..\dh-q7m3k-data\ohlcv.db --no-short
if errorlevel 1 set "FAILED=%FAILED% kis_flows_daily"

rem [2026-09-12] telegram moved to the end of this batch (after the Large push) so the pages linked
rem   in the message (_large_obs.html / _large_test.html) and the ls_t1 counts are already deployed.
rem   A gate-hold / degraded alert is still sent immediately inside run_and_diversify.py.
python run_and_diversify.py --defer-telegram
if errorlevel 1 set "FAILED=%FAILED% run_and_diversify"

set EXIT_CODE=%ERRORLEVEL%

if %EXIT_CODE% NEQ 0 (
    echo.
    echo ========================================================================
    echo   [FAIL] Something went wrong (exit code %EXIT_CODE%^)
    echo   Check the messages above. If it mentions DART_API_KEY,
    echo   set up your .env file (see .env.example^) and try again.
    echo ========================================================================
    echo.
    if not defined AUTO pause
    exit /b %EXIT_CODE%
)

echo.
echo ========================================================================
echo   [Large] universe + buyback + observe + flows + report (approx 8 min)
echo ========================================================================
python large_universe.py
if errorlevel 1 set "FAILED=%FAILED% large_universe"
python catalyst_large.py
if errorlevel 1 set "FAILED=%FAILED% catalyst_large"
python large_score.py
if errorlevel 1 set "FAILED=%FAILED% large_score"
python kis_flows.py --universe all --sleep 0.1 --flows-db ..\dh-q7m3k-data\ohlcv.db --no-daily --with-credit --with-loan
if errorlevel 1 set "FAILED=%FAILED% kis_flows_short"
python fetch_consensus.py
if errorlevel 1 set "FAILED=%FAILED% fetch_consensus"

echo.
echo ========================================================================
echo   [Large] build report (daily_ohlcv already updated above)
echo ========================================================================
python build_large_report.py
if errorlevel 1 set "FAILED=%FAILED% build_large_report"
python build_large_test.py
if errorlevel 1 set "FAILED=%FAILED% build_large_test"
python large_verdict.py
if errorlevel 1 set "FAILED=%FAILED% large_verdict"
rem [2026-09-17] past-day list tabs for model pages (docs/hist/*.json, display only, non-fatal)
python build_daily_lists.py
if errorlevel 1 set "FAILED=%FAILED% build_daily_lists"
rem [2026-09-18] model scoreboard (docs/scoreboard.json, display only, non-fatal)
python build_scoreboard.py
if errorlevel 1 set "FAILED=%FAILED% build_scoreboard"
rem [2026-10-21] paper account (cash-included simulation, docs/paper_account.json, display only, non-fatal, backfill label)
python paper_account.py
python data_health.py
rem [2026-09-24] lead track ld_a: monthly observation picks (first trading day only, gate inside, non-fatal)
python lead_observe.py
if errorlevel 1 set "FAILED=%FAILED% lead_observe"
python build_lead_page.py
if errorlevel 1 set "FAILED=%FAILED% build_lead_page"
rem [2026-10-24] v3 challenger v32a observation page (docs/v32a.html, display only, non-fatal)
python build_v32a_page.py
if errorlevel 1 set "FAILED=%FAILED% build_v32a_page"

echo.
echo ========================================================================
echo   [Large] Push docs/_large_obs.html to GitHub (Pages auto-deploy)
echo ========================================================================
rem [2026-09-13] push only when the completeness gate passed (deploy_ok.flag written by run_and_diversify.py).
rem   Before this, a gate hold was bypassed by this unconditional push (seen 2026-09-08).
if exist deploy_ok.flag (
  rem [2026-12-09] a failed final push becomes a failed step - telegram warning line - instead of a silent print
  rem [issue 17-3] mark_batch_done writes docs/batch_done.json so the outside watch can tell a finished batch from a stopped one
  python -c "import sys, run_and_diversify as r; r.mark_batch_done(); sys.exit(1 if r.git_push() is False else 0)"
  if errorlevel 1 set "FAILED=%FAILED% git_push"
) else (
  echo [Large] push skipped - deploy gate held ^(deploy_ok.flag absent^)
)

echo.
echo ========================================================================
echo   [Notify] Telegram - last step so every page in the message is live
echo ========================================================================
rem failed step names -> batch_failed.flag (notify_telegram.py turns it into a warning line)
if defined FAILED (
  >batch_failed.flag echo %FAILED%
) else (
  if exist batch_failed.flag del batch_failed.flag
)
rem telegram_pending.flag is written by run_and_diversify.py only when the run is deployable.
rem   On a gate hold it is absent (the hold alert was already sent) - send nothing here.
if exist telegram_pending.flag (
  python notify_telegram.py
  if errorlevel 1 echo [Notify] FAILED - telegram message was not delivered ^(see the lines above^)
  del telegram_pending.flag
) else (
  echo [Notify] skipped - no pending flag ^(gate hold alert already sent, or not deferred^)
  rem [issue 17-3] gate hold day: steps that failed after the hold alert are reported here
  if exist batch_failed.flag python notify_telegram.py --failed-only
)

echo.
echo ========================================================================
echo   [Heal] DART fundamentals backfill - cache warming only, no DB writes
echo ========================================================================
rem [2026-09-12] DART drops connections during stage3 and stays closed for the in-batch retry,
rem   but answers normally an hour later. This refills only the missing tickers into dart_cache
rem   so the NEXT run reads them. Frozen scores/rows are never rewritten.
python dart_backfill.py

echo.
echo ========================================================================
echo   [Cleanup] rotate old outputs + daily history.db backup (ohlcv weekly)
echo ========================================================================
python cleanup.py --yes --backup-db --backup-gap 1 --backup-keep 10
if exist deploy_ok.flag del deploy_ok.flag

echo.
echo ========================================================================
if defined FAILED (
  echo   [WARN] python steps with non-zero exit:%FAILED%
) else (
  echo   [OK] all python steps exited 0
)
echo ========================================================================

echo.
echo ========================================================================
echo   [OK] Done.  End: %DATE% %TIME%
echo ========================================================================
echo   Output:
echo     - latest_kospi_final.csv / latest_kosdaq_final.csv
echo     - diversified_picks_*.csv
echo ========================================================================
echo.
if not defined AUTO (
  echo Opening result folder...
  start "" "%~dp0"
  echo.
  echo Press any key to close this window.
  pause > nul
)

