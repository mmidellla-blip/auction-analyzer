@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
if exist .venv\win_ca.pem set REQUESTS_CA_BUNDLE=%~dp0.venv\win_ca.pem
if not exist .venv\Scripts\python.exe (echo 먼저 "1_setup.bat" 을 실행하세요. & pause & exit /b)
echo 최근 1주일 매각결과를 받아옵니다. (5~10분)
.venv\Scripts\python collect_results.py
.venv\Scripts\python dashboard.py
echo 차량 정보와 권리분석용 이해관계인 정보를 받습니다. (처음엔 오래 걸리고, 다음부터는 새 사건만)
.venv\Scripts\python vehicles.py
.venv\Scripts\python rights.py
.venv\Scripts\python market.py
echo 물건 사진을 받습니다. (새 사건만, 400건까지)
.venv\Scripts\python photos.py
.venv\Scripts\python invest.py
if not "%1"=="auto" pause
