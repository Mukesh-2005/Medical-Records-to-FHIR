@echo off
rem Counts only: what the old and the new sealed answer keys hold (rows by kind, rows with no date, unclear and unmatched dates, unfound).
rem Scores nothing, runs nothing, writes nothing; it prints no fact name, date, value or page text. Safe to run at any time.
cd /d "%~dp0.."
.venv\Scripts\python.exe tools\ood\sealed_key_counts.py
pause
