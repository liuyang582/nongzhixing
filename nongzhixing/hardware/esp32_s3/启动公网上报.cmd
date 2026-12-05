@echo off
chcp 65001 >nul
set PYTHONUTF8=1
python -B "%~dp0cloud_sensor_relay.py"
if errorlevel 1 pause
