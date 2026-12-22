@echo off
setlocal
cd /d "%~dp0"
if exist "D:\env\conda\python.exe" (
  "D:\env\conda\python.exe" -X utf8 main.py
) else (
  python -X utf8 main.py
)
if errorlevel 1 (
  echo Start failed. Check Python 3.10+ and Tkinter.
  pause
)
