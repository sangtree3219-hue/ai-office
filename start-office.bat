@echo off
rem AI office (Windows): double-click to start the server without a window, opens http://127.0.0.1:8126
cd /d "%~dp0app"
set PYTHONIOENCODING=utf-8
if exist "..\.venv\Scripts\pythonw.exe" (
  start "" "..\.venv\Scripts\pythonw.exe" server.py
) else (
  start "" pythonw server.py
)
