@echo off
rem Free, numbers only: which page of the second sealed set was not sent to the LLM and why, and the missed facts by page, kind and scan. The OWNER runs it.
rem   scripts\set2_missed.cmd   [folder of the set]
cd /d "%~dp0.."
set PYTHONDONTWRITEBYTECODE=1
set PYTHONIOENCODING=utf-8
set PY=.venv\Scripts\python.exe
set SET=%~1
if "%SET%"=="" for /f "delims=" %%i in ('%PY% tools\paths_cli.py sealed_test') do set SET=%%i\set_2
%PY% tools\ood\set2_missed.py --set "%SET%"
exit /b %errorlevel%
