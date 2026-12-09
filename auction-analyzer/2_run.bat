@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
if exist .venv\win_ca.pem set REQUESTS_CA_BUNDLE=%~dp0.venv\win_ca.pem
if not exist .venv\Scripts\python.exe (echo 먼저 "1_setup.bat" 을 실행하세요. & pause & exit /b)
.venv\Scripts\python auction.py
