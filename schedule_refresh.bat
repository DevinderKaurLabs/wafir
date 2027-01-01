@echo off
REM Wafir - run refresh_prices.bat every day at 09:00 (and as soon as the laptop is on, if it was off).
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
 "$bat = Join-Path '%~dp0' 'refresh_prices.bat';" ^
 "$a = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument ('/c \"' + $bat + '\"');" ^
 "$t = New-ScheduledTaskTrigger -Daily -At 9am;" ^
 "$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 1);" ^
 "Register-ScheduledTask -TaskName 'Wafir price refresh' -Action $a -Trigger $t -Settings $s -Force | Out-Null;" ^
 "Write-Host 'Scheduled: Wafir price refresh, every day at 09:00.'"
pause
