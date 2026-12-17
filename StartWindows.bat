@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || py -3.11 -m venv .venv || python -m venv .venv || goto missing
)
if exist ".venv\installed.txt" (
  fc /b requirements.txt .venv\installed.txt >nul && goto startapp
)
echo Installing StockSense and local OCR dependencies...
.venv\Scripts\python -m pip install -r requirements.txt || goto fail
copy /y requirements.txt .venv\installed.txt >nul
:startapp
echo Keep this window open. Press Ctrl+C to stop StockSense.
.venv\Scripts\python launch.py
if errorlevel 1 goto fail
exit /b
:missing
echo Install Python 3.12 x64 from python.org, then open StartWindows again.
:fail
pause
