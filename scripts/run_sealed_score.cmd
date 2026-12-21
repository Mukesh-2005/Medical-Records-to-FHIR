@echo off
rem The ONE sealed score. It asks you to type the sealed seed (hidden). Close the browser and other programs first: the validator needs about 3 GB free memory.
rem Everything it writes stays under the sealed_test folder named in paths.json; it prints counts only. If a step stops for low memory, close programs and run this file again.
cd /d "%~dp0.."
.venv\Scripts\python.exe tools\ood\sealed_score.py --source_b-only 1
pause
