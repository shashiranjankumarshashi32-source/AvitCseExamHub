@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  py -3.12 -m venv .venv || goto fail
)
set "PY=.venv\Scripts\python.exe"
"%PY%" -m pip install -r requirements.txt || goto fail
if not exist .env (
  "%PY%" manage.py configure || goto fail
)
"%PY%" manage.py init || goto fail
"%PY%" manage.py bank || goto fail
"%PY%" manage.py admin || goto fail
echo Database and admin ready.
echo Next run start_windows.bat with Docker Desktop open.
pause
exit /b 0
:fail
echo Setup stopped. Review the message above and README.md.
pause
exit /b 1
