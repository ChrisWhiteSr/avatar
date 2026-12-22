@echo off
rem Windows asks for permission first, since the task belongs to the system.
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -Verb RunAs '%~f0'" & exit /b)
rem Stop the speech worker and give the graphics card back. Stopping the task alone leaves Python running.
powershell -NoProfile -Command "Stop-ScheduledTask AvatarSpeech; Start-Sleep 1; Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -match 'speech_worker\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
echo Speech is off. The avatar speaks with Kokoro on its own computer until you run speech-on.
if not defined SSH_CONNECTION pause
