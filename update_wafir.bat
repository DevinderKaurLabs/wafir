@echo off
REM Wafir - get the latest code from GitHub into this folder.
REM Keeps your .env (keys), your data folder and your Python environment.
cd /d "%~dp0"
echo Downloading the latest Wafir from GitHub...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
 "$ErrorActionPreference='Stop';" ^
 "$zip = Join-Path $env:TEMP 'wafir-latest.zip'; $dir = Join-Path $env:TEMP 'wafir-latest';" ^
 "Invoke-WebRequest 'https://github.com/DevinderKaurLabs/wafir/archive/refs/heads/main.zip' -OutFile $zip;" ^
 "if (Test-Path $dir) { Remove-Item $dir -Recurse -Force };" ^
 "Expand-Archive $zip $dir -Force;" ^
 "$src = Join-Path $dir 'wafir-main';" ^
 "robocopy $src '%~dp0.' /E /XD data .venv .git /XF .env /NFL /NDL /NJH /NJS | Out-Null;" ^
 "Write-Host 'Updated. Your .env and data folder were kept.'"
if errorlevel 8 (echo Something went wrong copying the files.) else (echo Now run start.bat as usual.)
pause
