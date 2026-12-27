@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
py -3.12 -c "import struct,sys;sys.exit(struct.calcsize('P')!=8)" >nul 2>nul
if errorlevel 1 (
  echo Установите Python 3.12 x64 с Python Launcher. См. README.md
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" py -3.12 -m venv .venv
if errorlevel 1 goto failed
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
if exist "wheels\sherpa_onnx_core-2.0.4-py3-none-win_amd64.whl" (
  .venv\Scripts\python.exe -m pip install --no-index --find-links=wheels -r requirements.txt
) else (
  .venv\Scripts\python.exe -m pip install -r requirements.txt
)
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m scripts.setup_models
if errorlevel 1 goto failed
pause
exit /b 0
:failed
echo Установка прервана. Проверьте сообщение выше и README.md
pause
exit /b 1
