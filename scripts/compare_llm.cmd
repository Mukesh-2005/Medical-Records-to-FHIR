@echo off
rem THE PAID RUN of docs/compare_llm_rule.md (20 notes, then packet_02; one $1.50 stop), then the scores. The owner runs it; set ANTHROPIC_API_KEY in this window first (never in a file).
rem   scripts\compare_llm.cmd            (old project: %USERPROFILE%\Downloads\project-3-fhir-pipeline-main; or give its folder as the first argument)
cd /d "%~dp0.."
set OLD=%~1
if "%OLD%"=="" set OLD=%USERPROFILE%\Downloads\project-3-fhir-pipeline-main
.venv\Scripts\python.exe tools\compare_llm\run_old_stage3.py --old "%OLD%" --run
for /f "delims=" %%i in ('.venv\Scripts\python.exe tools\paths_cli.py runs') do set RUNS=%%i
for /f "delims=" %%i in ('.venv\Scripts\python.exe tools\paths_cli.py dev_ood') do set DEV=%%i
set OUT=%RUNS%\compare_llm
if not exist "%OUT%\notes_llm.json" (echo Nothing to score: the notes did not finish. & pause & exit /b 1)
.venv\Scripts\python.exe tools\ood\score_notes_llm.py --llm "%OUT%\notes_llm.json" > "%OUT%\scores.txt"
if not exist "%OUT%\llm" (echo The packet did not finish: only the notes are scored. >> "%OUT%\scores.txt" & goto show)
set ONE=%OUT%\packets
if not exist "%ONE%\packet_02\answer_key.json" xcopy /e /i /q "%DEV%\packets\packet_02" "%ONE%\packet_02" >nul
for %%F in ("%RUNS%\pipeline_runs_49_m1\dev" "%OUT%\llm" "%OUT%\llm_printed_only") do (
  echo.
  echo ===== %%~F
  .venv\Scripts\python.exe tools\ood\score_facts.py --packets "%ONE%" --facts "%%~F" --gold gold_facts_v2.json
  .venv\Scripts\python.exe tools\ood\score_distinct.py --packets "%ONE%" --facts "%%~F"
) >> "%OUT%\scores.txt"
:show
type "%OUT%\scores.txt"
echo.
echo Saved in %OUT%\scores.txt ; tokens and cost per note and page in %OUT%\tokens.csv
pause
