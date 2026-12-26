@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title LectureAI
if not exist "system\python\python.exe" (
  echo Распакуйте весь архив перед запуском. Папка system должна лежать рядом с START.cmd.
  pause
  exit /b 1
)
system\python\python.exe -X utf8 -B -u system\portable.py
if errorlevel 1 pause
