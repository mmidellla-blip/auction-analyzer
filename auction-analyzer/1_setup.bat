@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 필요한 프로그램을 설치합니다. 5분 정도 걸립니다...
where py >nul 2>nul && (set PY=py) || (set PY=python)
%PY% --version || (echo. & echo 파이썬이 없습니다. python.org 에서 설치하고, 설치 첫 화면에서 "Add python.exe to PATH" 를 꼭 체크하세요. & pause & exit /b)
%PY% -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install playwright requests pillow
.venv\Scripts\python -m playwright install chromium
echo.
echo 설치 완료. 이제 "2_run.bat" 을 더블클릭하세요.
pause
