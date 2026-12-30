@echo off
rem The sealed set, step by step (docs/sealed_set_guide.md). The OWNER runs this; Claude never does on the sealed set.
rem   scripts\sealed.cmd new ^| join ^| check ^| ours ^| validate ^| cost ^| llm ^| score   [folder of the set]
rem Free, on a finished set, numbers only:  scripts\sealed.cmd errors ^| accepted ^| agree ^| ab   [folder of the set]
rem Shows names, on your own screen only:  scripts\sealed.cmd wrong   [folder of the set]
rem The second, small set (docs\llm_reader_design.md): scripts\sealed.cmd freeze, then
rem   scripts\sealed.cmd check ^| ours ^| combined ^| validate ^| score ^| wrong   "<folder>" small     (combined is PAID, at most $0.50)
rem Without a folder it uses final_set under the sealed_test folder named in paths.json.
cd /d "%~dp0.."
set PYTHONDONTWRITEBYTECODE=1
set PYTHONIOENCODING=utf-8
set PY=.venv\Scripts\python.exe
set SET=%~2
if "%SET%"=="" for /f "delims=" %%i in ('%PY% tools\paths_cli.py sealed_test') do set SET=%%i\final_set
if "%OLD%"=="" set OLD=%USERPROFILE%\Downloads\project-3-fhir-pipeline-main
if "%~1"=="freeze" goto freeze
if /i "%~3"=="small" goto small
if not "%~3"=="" (echo The third word can only be: small & exit /b 2)
if "%~1"=="new" goto key
if "%~1"=="join" goto key
if "%~1"=="check" goto key
if "%~1"=="ours" goto ours
if "%~1"=="validate" goto validate
if "%~1"=="cost" goto cost
if "%~1"=="llm" goto llm
if "%~1"=="score" goto score
if "%~1"=="errors" goto errors
if "%~1"=="accepted" goto accepted
if "%~1"=="ab" goto ab
if "%~1"=="agree" goto agree
if "%~1"=="wrong" goto wrong
echo Give a step: new, join, check, ours, validate, cost, llm, score, errors, accepted, wrong, agree or ab
exit /b 2
:key
%PY% tools\ood\sealed_key.py %~1 --set "%SET%"
exit /b %errorlevel%
:ours
%PY% tools\ood\sealed_key.py lock --set "%SET%"
if errorlevel 1 exit /b 1
%PY% src\run.py "%SET%" --out "%SET%_results\ours" --no-validate --resume
exit /b %errorlevel%
:validate
%PY% src\run.py --validate-only "%SET%_results\ours"
exit /b %errorlevel%
:cost
%PY% tools\compare_llm\run_sealed_llm.py --set "%SET%" --old "%OLD%" --dry-run
exit /b %errorlevel%
:llm
%PY% tools\compare_llm\run_sealed_llm.py --set "%SET%" --old "%OLD%"
exit /b %errorlevel%
:score
%PY% tools\ood\sealed_compare.py --set "%SET%"
exit /b %errorlevel%
:errors
%PY% tools\ood\sealed_errors.py --set "%SET%"
exit /b %errorlevel%
:accepted
%PY% tools\ood\llm_versions.py accepted --set "%SET%"
exit /b %errorlevel%
:ab
%PY% tools\ood\llm_versions.py ab --set "%SET%" --old "%OLD%"
exit /b %errorlevel%
:agree
%PY% tools\ood\llm_versions.py agree --set "%SET%" --old "%OLD%"
exit /b %errorlevel%
:wrong
%PY% tools\ood\llm_versions.py wrong --set "%SET%"
exit /b %errorlevel%
:freeze
%PY% tools\ood\sealed_set2.py freeze
exit /b %errorlevel%
:small
if "%~1"=="new" goto key
if "%~1"=="join" goto key
if "%~1"=="check" goto small_check
if "%~1"=="ours" goto small_ours
if "%~1"=="combined" goto small_combined
if "%~1"=="validate" goto small_validate
if "%~1"=="score" goto small_score
if "%~1"=="wrong" goto small_score
echo For a small set give: check, ours, combined, validate, score or wrong
exit /b 2
:small_check
%PY% tools\ood\sealed_small.py check --set "%SET%"
exit /b %errorlevel%
:small_ours
%PY% tools\ood\sealed_set2.py ready --step ours --set "%SET%"
if errorlevel 1 exit /b 1
%PY% src\run.py "%SET%" --out "%SET%_results\ours" --no-validate --resume
exit /b %errorlevel%
:small_combined
%PY% tools\ood\sealed_set2.py ready --step combined --set "%SET%"
if errorlevel 1 exit /b 1
%PY% src\run.py "%SET%" --out "%SET%_results\combined" --no-validate --resume --llm --need-llm --llm-cap 0.50
exit /b %errorlevel%
:small_validate
%PY% tools\ood\sealed_set2.py ready --step validate --set "%SET%"
if errorlevel 1 exit /b 1
echo 1 of 2: rules only
%PY% src\run.py --validate-only "%SET%_results\ours"
echo 2 of 2: combined version
%PY% src\run.py --validate-only "%SET%_results\combined"
exit /b %errorlevel%
:small_score
%PY% tools\ood\sealed_set2.py %~1 --set "%SET%"
exit /b %errorlevel%
