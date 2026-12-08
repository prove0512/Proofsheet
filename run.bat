@echo off
rem Proofsheet 실행 (Windows, 개발용) — 처음 한 번: py -3.12 -m venv .venv && .venv\Scripts\pip install -r requirements.txt
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo 가상환경이 없어요. 먼저: py -3.12 -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt
  pause
  exit /b 1
)
.venv\Scripts\python.exe app.py %*
