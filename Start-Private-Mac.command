#!/bin/bash
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt || { rm -rf .venv; echo "Не удалось установить. См. README.md"; read -n 1; exit 1; }
fi
.venv/bin/python private_main.py
