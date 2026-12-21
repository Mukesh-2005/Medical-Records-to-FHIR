@echo off
rem Official FHIR validator on every bundle (the fax versions too, when the run has them) of one run folder under the runs folder (paths.json):   scripts\run_validate.cmd pipeline_runs_31
rem Close the browser and other programs first: it needs about 3 GB free memory. It stops by itself under 1.5 GB free.
if "%~1"=="" (echo usage: scripts\run_validate.cmd RUN_FOLDER_NAME & exit /b 1)
cd /d "%~dp0.."
for /f "delims=" %%i in ('.venv\Scripts\python.exe tools\paths_cli.py runs') do set RUNS=%%i
set R=%RUNS%\%~1
set FAX=
if exist "%R%\fax" set FAX=::%R%\fax
.venv\Scripts\python.exe tools\guarded_run.py --report "%R%\validate_report.json" --min-free-mb 1536 "validate::src/run.py::--validate-only::%R%\dev::%R%\own_clean::%R%\spliced::%R%\whit%FAX%"
echo.
echo Finished or stopped. Tell Claude to read %R%\validate_report.json
pause
