@echo off
rem 매일 자동 갱신: 수집 → 차량·권리·실거래·사진 → 사이트 다시 만들기 → GitHub 푸시(Vercel 자동 배포)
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
.venv\Scripts\python photos.py >> "%LOG%" 2>&1
.venv\Scripts\python -c "import invest; invest.build(open_browser=False)" >> "%LOG%" 2>&1
rem 배포: 새 사이트 파일을 GitHub 에 올리면 Vercel 이 자동으로 다시 배포합니다
cd /d "%~dp0.."
git add auction-site/index.html auction-site/rows.json >> "%LOG%" 2>&1
if exist auction-site\photos git add -A auction-site/photos >> "%LOG%" 2>&1
git diff --cached --quiet
if errorlevel 1 (
  git commit -m "데이터 자동 갱신 %date%" >> "%LOG%" 2>&1
  git push origin main >> "%LOG%" 2>&1
) else (
  echo [배포 건너뜀] 바뀐 데이터 없음 >> "%LOG%"
)
echo ===== %date% %time% 끝 >> "%LOG%"
