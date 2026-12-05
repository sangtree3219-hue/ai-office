@echo off
REM Job Tracker app: opens the result page (http://127.0.0.1:8125) with a refresh button.
REM Nothing is collected until you press the button on the page.
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
start "" pythonw "%~dp0scripts\app_server.py"
