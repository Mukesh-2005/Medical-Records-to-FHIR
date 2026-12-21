@echo off
rem The ONE sealed re-score with the fixed answer key. Scoring only: no pipeline, no validator, no seed, nothing is typed.
rem Reads the sealed packets, pool and runs_28 outputs under the sealed_test folder named in paths.json; writes gold_facts_v2.json beside each
rem old key and sealed_rescore.txt in runs_28. It prints counts only. It stops, and scores nothing new, if the old key does not repeat the
rem recorded sealed figures (found 53.0%, precision 73.6%). It is light (no pipeline, no validator); close the browser and other programs first anyway.
cd /d "%~dp0.."
.venv\Scripts\python.exe tools\ood\sealed_rescore.py
pause
