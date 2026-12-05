@echo off
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONDONTWRITEBYTECODE=1
python "%~dp0sensor_dashboard.py"
if errorlevel 1 pause
