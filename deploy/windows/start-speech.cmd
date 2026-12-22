@echo off
rem Runs the speech worker and starts it again if it stops, for example when the graphics card was full.
cd /d "%~dp0"
set "HF_HUB_CACHE=%CD%"
if exist models set "HF_HUB_CACHE=%CD%\models"
set "HF_HUB_OFFLINE=1"
set "PYTHONUNBUFFERED=1"
set "PYTHONIOENCODING=utf-8"
set "TQDM_DISABLE=1"
set "PATH=%CD%\.venv\Lib\site-packages\torch\lib;%PATH%"
:again
if exist worker.log move /y worker.log worker.previous.log >nul
.venv\Scripts\python.exe speech_worker.py base.en >worker.log 2>&1
rem wait 30 seconds (timeout.exe needs a console)
ping -n 31 127.0.0.1 >nul
goto again
