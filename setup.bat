@echo off
chcp 65001 >nul
cd /d "%~dp0"

where py >/dev/null 2>nul
if errorlevel 1 (
  echo 파이썬이 없어서 설치할게요. 잠시 기다려 주세요...
  winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
  echo.
  echo 설치가 끝났으면 이 창을 닫고 setup.bat 를 다시 실행해 주세요.
  pause
  exit /b
)

if not exist .venv (
  echo 준비 중...
  py -3 -m venv .venv
)
.venv\Scripts\python -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo 설치 실패. 인터넷 연결을 확인하세요.
  pause
  exit /b
)
.venv\Scripts\python setup.py
pause
