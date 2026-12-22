@echo off
setlocal
cd /d "%~dp0"
set "REV=72a901e07fb5386495575f85012c725d4b352f59"
if exist CP33-CPP-Helper goto verify
git clone -c core.autocrlf=false --no-checkout --no-tags https://github.com/zzy2670/CP33-CPP-Helper.git CP33-CPP-Helper || goto fail
git -C CP33-CPP-Helper checkout --detach %REV% || goto fail
:verify
cd CP33-CPP-Helper || goto fail
git rev-parse HEAD | findstr /x /i "%REV%" >nul || goto fail
git apply --reverse --check ..\cpp-v3.patch 2>nul && goto deps
git diff --quiet HEAD || goto fail
git apply --check ..\cpp-v3.patch || goto fail
git apply ..\cpp-v3.patch || goto fail
:deps
where uv.exe >nul 2>&1
if errorlevel 1 goto standard
if not exist .venvs\cpp\Scripts\python.exe uv venv --python 3.12 .venvs\cpp
if not exist .venvs\cpp\Scripts\python.exe goto fail
uv pip install --only-binary :all: --python .venvs\cpp\Scripts\python.exe -r repos\RanaRun\requirements.txt || goto fail
goto done
:standard
if not exist .venvs\cpp\Scripts\python.exe py -3.12 -m venv .venvs\cpp
if not exist .venvs\cpp\Scripts\python.exe goto fail
.venvs\cpp\Scripts\python.exe -m pip install --only-binary :all: -r repos\RanaRun\requirements.txt || goto fail
:done
echo Ready. Open the desktop app and start CPP service.
pause
exit /b 0
:fail
echo Setup failed. Check Git, Python 3.12 and the existing repository version. No reset was performed.
pause
exit /b 1
