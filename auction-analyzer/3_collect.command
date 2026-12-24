#!/bin/bash
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then echo "먼저 1_setup.command 를 실행하세요."; read; exit 1; fi
echo "최근 1주일 매각결과를 받아옵니다. (5~10분)"
.venv/bin/python collect_results.py
.venv/bin/python dashboard.py
echo "차량 정보와 권리분석용 이해관계인 정보를 받습니다. (처음엔 오래 걸리고, 다음부터는 새 사건만)"
.venv/bin/python vehicles.py
.venv/bin/python rights.py
.venv/bin/python market.py
.venv/bin/python photos.py
.venv/bin/python invest.py
