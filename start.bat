@echo off
REM Wafir - one-click setup and start (Windows)
cd /d %~dp0
if not exist .venv (
  echo Creating Python environment...
  python -m venv .venv
)
call .venv\Scripts\activate
echo Installing packages (first time takes a few minutes)...
pip install -q -r requirements.txt
python -m playwright install chromium
if not exist .env (
  copy .env.example .env >nul
  echo.
  echo ==== Fill in your keys in .env, save it, then run start.bat again ====
  notepad .env
  exit /b
)
python server.py
