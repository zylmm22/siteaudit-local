#!/usr/bin/env bash
# Linux / macOS 开发环境启动脚本；Windows 11 用户请双击 start.bat
set -e
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if [ ! -x ".venv/bin/python" ]; then
  "$PY" -m venv .venv
fi
.venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt
if [ ! -f "templates/check_record_template.docx" ]; then
  .venv/bin/python scripts/build_word_template.py
fi
exec .venv/bin/python app.py
