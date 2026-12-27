@echo off
rem Starts the site on this computer. The first run sets it up and needs the internet.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe python -m venv .venv || exit /b 1
.venv\Scripts\python.exe -c "import streamlit, python_calamine, pptx, xlsxwriter" 2>nul || .venv\Scripts\python.exe -m pip install -r requirements.txt || exit /b 1
rem Registers you open are kept in the saved folder here, so you can come back to them. Delete this line to switch that off.
set "SOURCING_SAVE=%~dp0saved"
.venv\Scripts\python.exe -m streamlit run app.py
