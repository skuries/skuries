@echo off
chcp 65001 >nul
cd /d "%~dp0"
start "" .venv\Scripts\pythonw.exe run_all.py
echo 봇을 켰어요.
timeout /t 3 >nul
