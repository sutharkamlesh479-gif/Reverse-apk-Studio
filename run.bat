@echo off
title APK Agent Studio
where python >nul 2>nul
if %errorlevel%==0 (
  python "%~dp0run.py" %*
) else (
  py "%~dp0run.py" %*
)
pause
