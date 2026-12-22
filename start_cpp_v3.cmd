@echo off
setlocal
cd /d "%~dp0CP33-CPP-Helper" || goto missing
if not exist ".venvs\cpp\Scripts\python.exe" goto missing
if not exist "repos\RanaRun\webui_server.py" goto missing
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "NO_PROXY=127.0.0.1,localhost"
title CP33 - local CPP - stop tasks before closing this window
echo CPP service: http://127.0.0.1:5000
echo Stop tasks in the web UI before closing this window.
cd /d "%~dp0CP33-CPP-Helper\repos\RanaRun" || goto missing
"%~dp0CP33-CPP-Helper\.venvs\cpp\Scripts\python.exe" webui_server.py --host 127.0.0.1 --port 5000
if errorlevel 1 pause
exit /b
:missing
echo Run prepare_cpp_v3.cmd in the package directory first.
pause
exit /b 1
