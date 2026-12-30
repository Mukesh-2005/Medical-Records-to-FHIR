@echo off
rem A real, PAID test of the LLM reader on ONE practice page (dev packet_02, page 2): about 1 cent. The OWNER runs it.
rem It asks for the key (nothing is shown) and for "yes". It cannot pass $0.15, even if a reply has to be asked for twice.
cd /d "%~dp0.."
set PYTHONDONTWRITEBYTECODE=1
set PYTHONIOENCODING=utf-8
set PY=.venv\Scripts\python.exe
for /f "delims=" %%i in ('%PY% tools\ood\one_page.py') do set PDF=%%i
if "%PDF%"=="" (echo The practice page could not be made & exit /b 1)
for /f "delims=" %%i in ('%PY% tools\paths_cli.py runs') do set RUNS=%%i
%PY% src\run.py "%PDF%" --out "%RUNS%\llm_one_page\run" --no-validate --llm --need-llm --llm-cap 0.15
exit /b %errorlevel%
