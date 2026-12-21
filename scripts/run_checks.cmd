@echo off
rem Full rerun, one packet at a time, stopping safely below 1.5 GB free:   scripts\run_checks.cmd pipeline_runs_32
rem Writes the step list for the run folder (all packets named through paths.json), then runs it. Run it again to go on after a stop: finished packets are skipped.
if "%~1"=="" (echo usage: scripts\run_checks.cmd RUN_FOLDER_NAME & exit /b 1)
cd /d "%~dp0.."
for /f "delims=" %%i in ('.venv\Scripts\python.exe tools\paths_cli.py runs') do set RUNS=%%i
.venv\Scripts\python.exe tools\make_steps.py "%~1"
.venv\Scripts\python.exe tools\guarded_run.py --report "%RUNS%\%~1\report.json" --min-free-mb 1536 --steps-file "%RUNS%\%~1\steps.txt"
echo.
echo Finished or stopped. Tell Claude to read %RUNS%\%~1\report.json
pause
