@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title SiteAudit Local
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"

rem Keep this batch file ASCII-only so cmd.exe parses it correctly on any Windows code page.
rem Chinese startup / mobile URL / certificate instructions are printed by scripts\run_server.py.

set "PY_CMD="
where py >nul 2>nul
if not errorlevel 1 (
  py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" >nul 2>nul
  if not errorlevel 1 set "PY_CMD=py -3"
)
if not defined PY_CMD (
  where python >nul 2>nul
  if not errorlevel 1 (
    python -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" >nul 2>nul
    if not errorlevel 1 set "PY_CMD=python"
  )
)
if not defined PY_CMD (
  echo.
  echo [ERROR] Python 3.11 or newer was not found.
  echo Please install Python 3.11 / 3.12 and check "Add python.exe to PATH".
  echo Download: https://www.python.org/downloads/windows/
  echo.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/3] Creating virtual environment .venv ...
  %PY_CMD% -m venv .venv
  if errorlevel 1 goto :fail
) else (
  echo [1/3] Virtual environment is ready.
)

set "VPY=.venv\Scripts\python.exe"
echo [2/3] Checking dependencies ...
"%VPY%" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto :fail

if not exist "templates\check_record_template.docx" (
  echo Generating Word template ...
  "%VPY%" scripts\build_word_template.py
  if errorlevel 1 goto :fail
)
if not exist "static\mobile\icons\icon-192.png" (
  echo Generating PWA icons ...
  "%VPY%" scripts\generate_pwa_icons.py
)

echo [3/3] Starting SiteAudit Local ...
"%VPY%" scripts\run_server.py
if errorlevel 1 goto :fail
exit /b 0

:fail
echo.
echo [ERROR] Startup failed. See the messages above.
echo Common causes: Python 3.11+ missing; no network on first dependency install; port 8000 or 8443 already in use.
echo.
pause
exit /b 1
