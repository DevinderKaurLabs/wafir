@echo off
REM Double-click every day. First time it installs ngrok and asks for your ngrok token once.
cd /d %~dp0
powershell -NoExit -ExecutionPolicy Bypass -File "%~dp0start_wafir.ps1"
