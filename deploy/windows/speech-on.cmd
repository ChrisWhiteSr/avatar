@echo off
rem Windows asks for permission first, since the task belongs to the system.
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -Verb RunAs '%~f0'" & exit /b)
rem Start the speech worker again. It is ready after about half a minute.
powershell -NoProfile -Command "Start-ScheduledTask AvatarSpeech"
echo Speech is starting. Give it about half a minute.
if not defined SSH_CONNECTION pause
