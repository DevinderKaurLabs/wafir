# Wafir - ONE command for every day:  .\start_wafir.ps1   (or double-click start_wafir.bat)
# First run: installs ngrok and asks for your ngrok token once. After that it just starts.
# It finds your permanent ngrok address, saves it in .env, and shows the Twilio and Muse addresses.
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

function Say($text, $color = "Cyan") { Write-Host $text -ForegroundColor $color }

# 1. ngrok installed?  (only the first time)
if (-not (Get-Command ngrok -ErrorAction SilentlyContinue)) {
    Say "Installing ngrok (first time only)..."
    winget install --id ngrok.ngrok -e --accept-source-agreements --accept-package-agreements
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                [System.Environment]::GetEnvironmentVariable("Path", "User")
    if (-not (Get-Command ngrok -ErrorAction SilentlyContinue)) {
        Say "ngrok was installed. Close this window, open PowerShell again and run .\start_wafir.ps1" "Yellow"
        exit 1
    }
}

# 2. ngrok token saved?  (only the first time; it is stored by ngrok, never in Wafir)
$hasToken = $false
try {
    $check = (ngrok config check 2>&1) | Out-String
    if ($check -match "at\s+(.+\.yml)") {
        $cfg = $Matches[1].Trim()
        if ((Test-Path $cfg) -and (Select-String -Path $cfg -Pattern "authtoken" -Quiet)) { $hasToken = $true }
    }
} catch { }
if (-not $hasToken) {
    Say "First time: paste your ngrok authtoken (from dashboard.ngrok.com > Your Authtoken)." "Yellow"
    $secure = Read-Host "ngrok token" -AsSecureString
    $token = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
    ngrok config add-authtoken $token | Out-Null
    Remove-Variable token
}

# 3. Start the tunnel in its own window (keep it open)
Get-Process ngrok -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Process ngrok -ArgumentList "http 5000" -WindowStyle Minimized
Say "Starting your permanent address..."
$url = $null
for ($i = 0; $i -lt 30 -and -not $url; $i++) {
    Start-Sleep -Seconds 1
    try {
        $t = Invoke-RestMethod -Uri "http://127.0.0.1:4040/api/tunnels" -TimeoutSec 2
        $url = ($t.tunnels | Where-Object { $_.public_url -like "https://*" } | Select-Object -First 1).public_url
    } catch { }
}
if (-not $url) { Say "ngrok did not start. Check the ngrok window for the message." "Red"; exit 1 }

# 4. Save it in .env (Wafir uses it for Twilio checks and the petrol chart link)
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
$envText = @(Get-Content .env)
$old = ($envText | Select-String -Pattern '^PUBLIC_BASE_URL=(.*)$').Matches | ForEach-Object { $_.Groups[1].Value.Trim() }
if ($envText -match '^PUBLIC_BASE_URL=') {
    $envText = $envText -replace '^PUBLIC_BASE_URL=.*', "PUBLIC_BASE_URL=$url"
} else {
    $envText += "PUBLIC_BASE_URL=$url"
}
$envText | Set-Content .env

Write-Host ""
Say "=========================================================" "Green"
Say " Your permanent Wafir address:  $url" "Green"
Say "   Twilio webhook :  $url/whatsapp" "Green"
Say "   Muse connector :  $url/mcp" "Green"
Say "   Petrol chart   :  $url/petrol" "Green"
Say "=========================================================" "Green"
if ($old -and $old -ne $url) {
    Say "The address is NEW (was $old). Update Twilio and Muse ONE time with the lines above." "Yellow"
} else {
    Say "Same address as before: nothing to update in Twilio or Muse." "Green"
}
Write-Host ""

# 5. Start Wafir (WhatsApp + Muse connector). Close this window to stop.
if (Test-Path .venv\Scripts\Activate.ps1) { . .\.venv\Scripts\Activate.ps1 }
python server.py
