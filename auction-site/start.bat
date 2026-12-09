@echo off
chcp 65001 >nul
cd /d "%~dp0"
where node >nul 2>nul || (echo Node.js 가 없습니다. nodejs.org 에서 설치하세요. & pause & exit /b)
start "" http://localhost:3000
node server.js
pause
