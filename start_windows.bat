@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" goto fail
docker info >nul 2>&1 || goto webonly
docker image inspect examhub-judge:v2 >nul 2>&1
if errorlevel 1 (
  docker build -f judge/Dockerfile -t examhub-judge:v2 . || goto webonly
)
start "ExamHub judge" "%COMSPEC%" /k .venv\Scripts\python.exe judge_service.py
timeout /t 4 /nobreak >nul
"%PY%" smoke_judge.py || goto webonly
goto web
:webonly
echo Grader not verified. You can preview the portal but do not conduct an exam.
:web
echo Open http://127.0.0.1:5000 or http://127.0.0.1:5000/admin/login
"%PY%" run.py
pause
exit /b 0
:fail
echo Run setup_windows.bat first.
pause
exit /b 1
