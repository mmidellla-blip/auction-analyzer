#!/bin/bash
cd "$(dirname "$0")"
echo "필요한 프로그램을 설치합니다. 5분 정도 걸립니다..."
if ! command -v python3 >/dev/null; then echo "파이썬이 없습니다. python.org 에서 설치하세요."; read; exit 1; fi
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install playwright requests pillow
.venv/bin/python -m playwright install chromium
echo; echo "설치 완료. 이제 2_run.command 를 더블클릭하세요."; read
