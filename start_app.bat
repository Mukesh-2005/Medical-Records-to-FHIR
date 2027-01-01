@echo off
cd /d %~dp0
set FHIR_PATHS=D:\FHIR\paths_local.json
.\.venv\Scripts\python.exe -m streamlit run app.py
pause