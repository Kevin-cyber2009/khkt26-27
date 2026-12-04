@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Khong tim thay moi truong .venv.
  echo Tao moi truong: py -3.12 -m venv .venv
  echo Cai thu vien: .venv\Scripts\python.exe -m pip install -r requirements.txt
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -c "import pyautogui" >nul 2>&1
if errorlevel 1 (
  echo Thieu pyautogui trong .venv.
  echo Cai bang lenh: .venv\Scripts\python.exe -m pip install pyautogui
  pause
  exit /b 1
)
".venv\Scripts\python.exe" app.py
