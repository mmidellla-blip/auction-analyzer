@echo off
rem 매일 자동 갱신: 수집 → 차량·권리·실거래 → 사이트 다시 만들기 → Vercel 배포
rem 기록은 results\auto_update.log 에 남습니다. (작업 스케줄러가 매일 0시에 실행)
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
if exist .venv\win_ca.pem set REQUESTS_CA_BUNDLE=%~dp0.venv\win_ca.pem
set LOG=%~dp0results\auto_update.log
echo ===== %date% %time% 시작 >> "%LOG%"
.venv\Scripts\python collect_results.py >> "%LOG%" 2>&1
.venv\Scripts\python -c "import dashboard; dashboard.build(open_browser=False)" >> "%LOG%" 2>&1
.venv\Scripts\python vehicles.py >> "%LOG%" 2>&1
.venv\Scripts\python rights.py >> "%LOG%" 2>&1
.venv\Scripts\python market.py >> "%LOG%" 2>&1
.venv\Scripts\python -c "import invest; invest.build(open_browser=False)" >> "%LOG%" 2>&1
cd /d "%~dp0..\auction-site"
if exist .vercel\project.json (
  call npx vercel --prod --yes >> "%LOG%" 2>&1
) else (
  echo [배포 건너뜀] auction-site 폴더에서 'npx vercel login' 과 'npx vercel link' 를 먼저 한 번 하세요. >> "%LOG%"
)
echo ===== %date% %time% 끝 >> "%LOG%"
