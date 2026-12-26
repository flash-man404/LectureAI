@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" (
  echo Сначала запустите install.cmd
  pause
  exit /b 1
)
.venv\Scripts\python.exe run.py --managed
if errorlevel 1 pause
