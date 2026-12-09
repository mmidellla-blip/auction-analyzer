#!/bin/bash
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then echo "먼저 1_setup.command 를 실행하세요."; read; exit 1; fi
.venv/bin/python auction.py
