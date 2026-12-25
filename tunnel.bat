@echo off
REM Permanent address (recommended): use start_wafir.bat with ngrok instead of this file.
REM This quick Cloudflare tunnel gives a NEW address every time.
cloudflared tunnel --url http://localhost:5000
